#!/usr/bin/env python3
"""Seal one SCES master key for offline recovery with an owner-held passphrase."""

import argparse
import getpass
import hashlib
import hmac
import os
from pathlib import Path
import re
import resource
import struct
import sys
import warnings

from cryptography.exceptions import InvalidTag, UnsupportedAlgorithm
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from drive_crypto import load_key
from drive_archive import read_regular
from sces_crypto import _publish
from sces_receipts import state_directory

PASSWORD_VARIABLE = b"SWSC_SCES_BACKUP_PASSPHRASE"
MAGIC = b"SWSC-KB\0"
# Envelope v1, Argon2id v0x13, AES-256-GCM, RFC 9106 low-memory profile.
PROFILE = (MAGIC, 1, 1, 1, 3, 4, 65_536)
HEADER = struct.Struct(">8sBBBBBI16s12s32s")
KEY_BYTES = 32
ENVELOPE_BYTES = HEADER.size + KEY_BYTES + 16


def pin(value):
    if re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("expected lowercase SHA-256")
    return bytes.fromhex(value)


def derive(password, salt):
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

    if not 24 <= len(password) <= 512:
        raise ValueError("password length outside envelope policy")
    return Argon2id(
        salt=salt, length=32, iterations=PROFILE[4], lanes=PROFILE[5],
        memory_cost=PROFILE[6],
    ).derive(password)


def seal(master, password, catalog_pin):
    if len(master) != KEY_BYTES or len(catalog_pin) != 32:
        raise ValueError("invalid key or catalog pin size")
    salt = os.urandom(16)
    nonce = os.urandom(12)
    header = HEADER.pack(*PROFILE, salt, nonce, catalog_pin)
    return header + AESGCM(derive(password, salt)).encrypt(nonce, master, header)


def open_envelope(envelope, password, catalog_pin):
    if len(envelope) != ENVELOPE_BYTES:
        raise ValueError("invalid backup size")
    header = envelope[:HEADER.size]
    *profile, salt, nonce, anchored_catalog = HEADER.unpack(header)
    if tuple(profile) != PROFILE or not hmac.compare_digest(anchored_catalog, catalog_pin):
        raise ValueError("invalid backup profile or catalog")
    return AESGCM(derive(password, salt)).decrypt(nonce, envelope[HEADER.size:], header)


def password_from_terminal(confirm):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("Senha de recuperação: ").encode("utf-8")
        if confirm:
            repeated = getpass.getpass("Confirme a senha de recuperação: ").encode("utf-8")
            if not hmac.compare_digest(password, repeated):
                raise ValueError("password confirmation failed")
    return password


class PrivateParser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "Argumentos inválidos. Veja --help.\n")


def main():
    parser = PrivateParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("seal", "open"):
        operation = sub.add_parser(mode)
        operation.add_argument("--source", type=Path, required=True)
        operation.add_argument("--output", type=Path, required=True)
        operation.add_argument("--catalog-sha256", required=True)
        operation.add_argument("--password-tty", action="store_true")
        if mode == "open":
            operation.add_argument("--ciphertext-sha256", required=True)
    args = parser.parse_args()
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        password = os.environb.pop(PASSWORD_VARIABLE, None)
        catalog_pin = pin(args.catalog_sha256)
        output = args.output.absolute()
        state_directory(output.parent)
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        if args.mode == "seal":
            if args.source == Path("-"):
                master = sys.stdin.buffer.read(KEY_BYTES + 1)
                if len(master) != KEY_BYTES:
                    raise ValueError("invalid input key length")
            else:
                master = load_key(args.source)
        else:
            with read_regular(args.source) as handle:
                envelope = handle.read(ENVELOPE_BYTES + 1)
            if not hmac.compare_digest(hashlib.sha256(envelope).digest(), pin(args.ciphertext_sha256)):
                raise ValueError("backup digest mismatch")
        if args.password_tty:
            password = password_from_terminal(args.mode == "seal")
        if password is None:
            raise ValueError("private password binding unavailable")
        if args.mode == "seal":
            data = seal(master, password, catalog_pin)
        else:
            data = open_envelope(envelope, password, catalog_pin)
        _publish(output, data)
    except (InvalidTag, UnsupportedAlgorithm, ImportError, ValueError, OSError, EOFError,
            getpass.GetPassWarning, KeyboardInterrupt):
        parser.exit(1, "Operação SCES recusada. Verifique os vínculos privados, os pins e o destino.\n")
    print("Arquivo SCES verificado e gravado com acesso privado.")


if __name__ == "__main__":
    main()
