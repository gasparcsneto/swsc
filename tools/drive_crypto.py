"""Bounded, versioned lossless envelopes for SWSC evidence storage.

The operator supplies a private 32-byte binary master key. Per-purpose HMAC
subkeys separate opaque names from authenticated encryption. The envelope
contains a public version, declared plaintext length and fresh 96-bit nonce;
Zstandard level 1 data is encrypted with AES-256-GCM. The caller's context is
authenticated but not serialized in the envelope.
"""

from __future__ import annotations

import hmac
import os
from pathlib import Path
import re
import selectors
import stat
import struct
import subprocess
import sys
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAX_PLAIN = 32 << 20
# Leaves room for Zstandard's incompressible-data expansion and the envelope.
MAX_SEALED = MAX_PLAIN + (1 << 20)
MAX_CONTEXT = 4096
MAGIC = b"SWSCGCM\x01"
HEADER = struct.Struct(">8sI12s")
TAG_SIZE = 16
DOMAIN = b"SWSC Drive storage v1\0"
DARWIN_DECOMPRESS_SECONDS = 60
DARWIN_REAP_SECONDS = 5
PIPE_CHUNK = 64 << 10


def load_key(path: str | Path) -> bytes:
    """Read an owned private file without following a final symlink."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    with os.fdopen(os.open(path, flags), "rb") as source:
        details = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(details.st_mode)
            or details.st_uid != os.geteuid()
            or details.st_mode & 0o077
            or details.st_size != 32
        ):
            raise ValueError("key must be an owned private file containing exactly 32 bytes")
        key = source.read(33)
        after = os.fstat(source.fileno())
        if len(key) != 32 or (
            details.st_mode, details.st_uid, details.st_size, details.st_mtime_ns, details.st_ctime_ns
        ) != (
            after.st_mode, after.st_uid, after.st_size, after.st_mtime_ns, after.st_ctime_ns
        ):
            raise ValueError("key file changed while reading")
        return key


def _subkey(key: bytes, purpose: bytes) -> bytes:
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("expected a 32-byte master key")
    return hmac.digest(key, DOMAIN + purpose, "sha256")


def object_id(key: bytes, raw_sha256: str) -> str:
    """Name one raw digest without disclosing that digest to the backend."""
    if not isinstance(raw_sha256, str) or re.fullmatch(r"[0-9a-f]{64}", raw_sha256) is None:
        raise ValueError("expected a canonical lowercase SHA-256")
    return hmac.digest(_subkey(key, b"object names"), bytes.fromhex(raw_sha256), "sha256").hex()


def _aad(context: bytes, header: bytes) -> bytes:
    if not isinstance(context, bytes) or not 1 <= len(context) <= MAX_CONTEXT:
        raise ValueError("expected a bounded nonempty envelope context")
    return DOMAIN + header + context


def seal(key: bytes, context: bytes, plaintext: bytes, *, timeout=None) -> bytes:
    """Compress a bounded plaintext block, then authenticate and encrypt it."""
    if not isinstance(plaintext, bytes) or len(plaintext) > MAX_PLAIN:
        raise ValueError("plaintext exceeds the envelope limit")
    cipher = AESGCM(_subkey(key, b"AES-256-GCM"))
    nonce = os.urandom(12)
    header = HEADER.pack(MAGIC, len(plaintext), nonce)
    aad = _aad(context, header)
    compressed = subprocess.run(
        ["zstd", "-q", "-1", "--single-thread", "--check", "-c"],
        input=plaintext, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=timeout,
    ).stdout
    if HEADER.size + len(compressed) + TAG_SIZE > MAX_SEALED:
        raise ValueError("compressed envelope exceeds the storage limit")
    return header + cipher.encrypt(nonce, compressed, aad)


def _decompress(compressed: bytes, size: int) -> bytes:
    command = ["zstd", "-q", "-d", "--check", "-M64MiB", "-c"]
    if sys.platform == "darwin":
        return _decompress_darwin(command, compressed, size)

    # A Linux memory file feeds zstd without a disk pathname or a second pipe
    # that can deadlock while stdout is waiting to drain.
    flags = os.MFD_CLOEXEC
    with os.fdopen(os.memfd_create("swsc-zstd-input", flags), "w+b") as source:
        source.write(compressed)
        source.seek(0)
        with subprocess.Popen(
            command, stdin=source,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ) as process:
            return _read_bounded(process, size)


def _decompress_darwin(command: list[str], compressed: bytes, size: int) -> bytes:
    # One thread services both nonblocking pipes. There is no writer to join
    # if setup, I/O or the child wait is interrupted.
    deadline = time.monotonic() + DARWIN_DECOMPRESS_SECONDS
    # Retain the handle even if Popen initialization is interrupted after fork
    # while it is reading the child's exec status.
    process = subprocess.Popen.__new__(subprocess.Popen)
    try:
        process.__init__(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, bufsize=0)
        return _exchange_darwin(process, compressed, size, deadline)
    finally:
        try:
            if getattr(process, "pid", None) is not None:
                _reap_darwin(process)
        finally:
            try:
                if getattr(process, "stdin", None) is not None:
                    process.stdin.close()
            finally:
                if getattr(process, "stdout", None) is not None:
                    process.stdout.close()


def _reap_darwin(process: subprocess.Popen) -> None:
    deadline = time.monotonic() + DARWIN_REAP_SECONDS
    interrupted = None
    while True:
        try:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=max(0, deadline - time.monotonic()))
            break
        except KeyboardInterrupt as error:
            interrupted = error
            if time.monotonic() >= deadline:
                raise
    if interrupted is not None:
        raise interrupted


def _exchange_darwin(process: subprocess.Popen, compressed: bytes, size: int,
                     deadline: float) -> bytes:
    pending = memoryview(compressed)
    plaintext = bytearray()
    with selectors.DefaultSelector() as selector:
        for pipe, event in ((process.stdin, selectors.EVENT_WRITE),
                            (process.stdout, selectors.EVENT_READ)):
            os.set_blocking(pipe.fileno(), False)
            selector.register(pipe, event)

        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(process.args, DARWIN_DECOMPRESS_SECONDS)
            for key, event in selector.select(remaining):
                try:
                    if event == selectors.EVENT_WRITE:
                        pending = pending[os.write(key.fd, pending[:PIPE_CHUNK]):]
                        if not pending:
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                    else:
                        chunk = os.read(key.fd, min(PIPE_CHUNK, size + 1 - len(plaintext)))
                        if chunk:
                            plaintext.extend(chunk)
                            if len(plaintext) > size:
                                raise ValueError("decompressed block exceeds its declared size")
                        else:
                            selector.unregister(key.fileobj)
                except BlockingIOError:
                    continue
                except BrokenPipeError as error:
                    raise ValueError("Zstandard did not consume the compressed block") from error

    if process.wait(timeout=max(0, deadline - time.monotonic())) != 0 or len(plaintext) != size:
        raise ValueError("invalid compressed block or incorrect plaintext length")
    return bytes(plaintext)


def _read_bounded(process: subprocess.Popen, size: int) -> bytes:
    try:
        plaintext = process.stdout.read(size + 1)
        if len(plaintext) > size:
            raise ValueError("decompressed block exceeds its declared size")
        if process.wait() != 0 or len(plaintext) != size:
            raise ValueError("invalid compressed block or incorrect plaintext length")
        return plaintext
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def unseal(key: bytes, context: bytes, ciphertext: bytes, max_plain: int) -> bytes:
    """Authenticate the complete envelope before bounded decompression."""
    if type(max_plain) is not int or not 0 <= max_plain <= MAX_PLAIN:
        raise ValueError("invalid caller limit for plaintext")
    if not isinstance(ciphertext, bytes) or not HEADER.size + TAG_SIZE <= len(ciphertext) <= MAX_SEALED:
        raise ValueError("invalid envelope length")
    header = ciphertext[:HEADER.size]
    version, size, nonce = HEADER.unpack(header)
    if version != MAGIC or size > max_plain:
        raise ValueError("invalid envelope version or declared plaintext length")
    cipher = AESGCM(_subkey(key, b"AES-256-GCM"))
    try:
        compressed = cipher.decrypt(nonce, ciphertext[HEADER.size:], _aad(context, header))
    except InvalidTag as error:
        raise ValueError("envelope authentication failed") from error
    return _decompress(compressed, size)
