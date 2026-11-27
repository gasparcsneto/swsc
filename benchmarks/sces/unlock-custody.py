"""SCES iPhone custody fallback and cold restore with synthetic data only."""

import contextlib
import errno
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import shutil
import stat
import subprocess
import sys
import tempfile
import time

WORK = Path(__file__).resolve().parent
CODE = WORK / "repo" / "tools"
BIN = WORK / "target" / "release" / "sces"
ENV = {
    "HOME": str(WORK),
    "LC_ALL": "C",
    "PATH": os.environ["PATH"],
    "PYTHONDONTWRITEBYTECODE": "1",
}
CATALOG_PIN = hashlib.sha256(b"SWSC unlock A synthetic catalog v1").hexdigest()
PASSWORD = b"synthetic test fixture only 2.6"
PK_PASSWORD = b"synthetic recipient only"
OAEP = [
    "-pkeyopt", "rsa_padding_mode:oaep",
    "-pkeyopt", "rsa_oaep_md:sha256",
    "-pkeyopt", "rsa_mgf1_md:sha256",
]
SYS_PY = sys.executable
SOURCE_SHA = "2b18b10340f84f2c42d835ca2d12e1f8e0a733a4"


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def run(args, *, good=True, **kwargs):
    result = subprocess.run(
        [str(part) for part in args],
        env=ENV,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **kwargs,
    )
    if (result.returncode == 0) != good:
        # Report only the failing subcommand. Never include captured stdout/stderr.
        raise ValueError(f"unexpected status {result.returncode}: {str(args[0])}")
    return result.stdout


def python_tool(name, *args, good=True):
    return run([SYS_PY, "-B", CODE / name, *args], good=good)


@contextlib.contextmanager
def pk_password_fd():
    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, PK_PASSWORD + b"\n")
        os.close(write_fd)
        write_fd = -1
        yield read_fd
    finally:
        if write_fd >= 0:
            os.close(write_fd)
        os.close(read_fd)


def pty_command(args, prompts, passwords, *, source=None, good=True):
    argv = [SYS_PY, "-B", CODE / "sces_key_backup.py", *args, "--password-tty"]
    pid, fd = pty.fork()
    if pid == 0:
        if source is not None:
            os.dup2(source.fileno(), 0)
        os.execve(SYS_PY, [str(arg) for arg in argv], ENV)
    output = bytearray()
    cursor = 0
    deadline = time.monotonic() + 20

    def read():
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            raise TimeoutError("unexpected tty prompt delay")
        try:
            data = os.read(fd, 4096)
        except OSError as e:
            if e.errno != errno.EIO:
                raise
            return False
        output.extend(data)
        return bool(data)

    try:
        for prompt, password in zip(prompts, passwords, strict=True):
            while prompt not in output[cursor:]:
                if not read():
                    raise ValueError("subprocess terminated before expected tty prompt")
            cursor = len(output)
            os.write(fd, password + b"\n")
        while read():
            pass
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, 9)
        os.waitpid(pid, 0)
        raise
    finally:
        os.close(fd)
    _, status = os.waitpid(pid, 0)
    assert (os.waitstatus_to_exitcode(status) == 0) == good
    for password in (*passwords, PASSWORD, PK_PASSWORD):
        assert password not in output


def submit_artifact(producer, spool, key, contents, ref_prefix):
    source = producer / f"{ref_prefix}.bin"
    source.write_bytes(contents)
    raw = run([BIN, "pack", producer / "cas", source]).decode().strip()
    assert raw == sha(source)
    draft_file = producer / "cas" / "drafts" / f"{raw}.json"
    draft = json.loads(draft_file.read_bytes())
    state = producer / "state"

    def receipt(command, *args):
        return json.loads(python_tool("sces_receipts.py", "--state", state, command, *args))

    def seal(kind, src, out, plain_sha):
        python_tool("sces_crypto.py", f"seal-{kind}", "--key", key,
                    "--source", src, "--output", out, "--expected-sha256", plain_sha)
        return (sha(out), out.stat().st_size)

    receipt("register", "--draft", draft_file)
    mapping = {}
    cipher_total = 0
    for row in draft["segments"]:
        stored = row["stored_sha256"]
        logical_id = f"{ref_prefix}-segment-{row['index']}"
        output = spool / logical_id
        digest, size = seal("object", producer / "cas" / "objects" / f"{stored}.zst", output, stored)
        receipt("reserve", "--raw-sha256", raw, "--stored-sha256", stored,
                "--ciphertext-sha256", digest, "--ciphertext-bytes", size)
        confirmed = receipt("confirm", "--stored-sha256", stored, "--readback", output,
                            "--remote-ref", logical_id)
        assert confirmed["status"] == "confirmed"
        mapping[logical_id] = str(output)
        cipher_total += size
    prepared = producer / f"{ref_prefix}-prepared.json"
    response = receipt("finalize", "--raw-sha256", raw, "--output", prepared)
    manifest = response["manifest_sha256"]
    assert manifest == sha(prepared) and response["objects"] == len(mapping)
    final_id = f"{ref_prefix}-index"
    final_file = spool / final_id
    final_digest, size = seal("index", prepared, final_file, manifest)
    receipt("reserve-final", "--raw-sha256", raw, "--manifest-sha256", manifest,
            "--ciphertext-sha256", final_digest, "--ciphertext-bytes", size)
    final = receipt("confirm-final", "--raw-sha256", raw,
                    "--expected-ciphertext-sha256", final_digest,
                    "--expected-ciphertext-bytes", size, "--readback", final_file,
                    "--remote-ref", final_id)
    assert final["status"] == "delivered"
    return {
        "raw_sha": raw, "raw_bytes": len(contents), "manifest_sha": manifest,
        "sealed_sha": final_digest, "index": final_file, "mapping": mapping,
        "cipher_bytes": cipher_total + size,
    }


def main():
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=WORK, prefix="synthetic-only-") as path:
        home = Path(path)
        producer = home / "producer"
        store = home / "fixture-transit"
        owner = home / "owner"
        for root in (producer, store, owner):
            root.mkdir(mode=0o700)
        key = producer / "fixture.key"
        python_tool("sces_crypto.py", "keygen", key)
        raw_a = bytes(32) * (9 * (1 << 20) // 32) + bytes(range(256)) * 333
        raw_b = b"swsc-fixture-cold-recovery-v1\n" * 1024
        artifacts = [submit_artifact(producer, store, key, content, f"test-{i}")
                     for i, content in enumerate((raw_a, raw_b))]
        identity = owner / "recipient-private.pem"
        public = owner / "recipient-public.pem"
        transported = store / "rsa-transit.oaep"
        with pk_password_fd() as fd:
            run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072",
                 "-aes-256-cbc", "-pass", f"fd:{fd}", "-out", identity], pass_fds=(fd,))
        with pk_password_fd() as fd:
            run(["openssl", "pkey", "-in", identity, "-passin", f"fd:{fd}", "-pubout",
                 "-out", public], pass_fds=(fd,))
        run(["openssl", "pkeyutl", "-encrypt", "-pubin", "-inkey", public,
             "-in", key, "-out", transported, *OAEP])
        transport_pin = sha(transported)
        assert transported.stat().st_size == 384 and sha(transported) == transport_pin

        # Only the synthetic producer is removed. Cold recovery has no source or SQLite cache.
        shutil.rmtree(producer)
        backup_path = store / "backup.sceskb"
        with pk_password_fd() as fd:
            proc = subprocess.Popen([
                "openssl", "pkeyutl", "-decrypt", "-inkey", str(identity),
                "-passin", f"fd:{fd}", "-in", str(transported), *OAEP,
            ], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, pass_fds=(fd,))
            try:
                pty_command(["seal", "--source", "-", "--output", backup_path,
                             "--catalog-sha256", CATALOG_PIN],
                            [b"Senha de", b"Confirme a"], [PASSWORD, PASSWORD],
                            source=proc.stdout)
                proc.stdout.close()
                assert proc.wait(timeout=5) == 0
            finally:
                proc.stdout.close()
                proc.stderr.close()
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        assert backup_path.stat().st_size == 125
        shutil.rmtree(owner)
        recovered_key = home / "recovered.key"
        options = ["open", "--source", backup_path, "--output", recovered_key,
                   "--catalog-sha256", CATALOG_PIN, "--ciphertext-sha256", sha(backup_path)]
        pty_command(options, [b"Senha de"], [b"synthetic wrong password only"], good=False)
        assert not recovered_key.exists()
        pty_command(options, [b"Senha de"], [PASSWORD])
        assert stat.S_IMODE(recovered_key.stat().st_mode) == 0o600
        for i, art in enumerate(artifacts):
            dest = home / f"cold-{i}"
            mapping = home / f"mapping-{i}.json"
            mapping.write_text(json.dumps(art["mapping"]))
            base = ["--binary", BIN, "--key", recovered_key, "--index", art["index"],
                    "--mapping", mapping, "--sealed-sha256", art["sealed_sha"],
                    "--manifest-sha256", art["manifest_sha"], "--raw-sha256", art["raw_sha"]]
            result = json.loads(python_tool("sces_restore.py", *base, "--out", dest))
            assert result["status"] == "restored"
            raw = dest / "restored.bin"
            assert sha(raw) == art["raw_sha"]
            assert raw.read_bytes() == (raw_a if i == 0 else raw_b)
            if i == 0:
                negative_dest = home / "cold-negative"
                cipher = Path(next(iter(art["mapping"].values())))
                encrypted = cipher.read_bytes()
                cipher.write_bytes(bytes([encrypted[0] ^ 1]) + encrypted[1:])
                python_tool("sces_restore.py", *base, "--out", negative_dest, good=False)
                assert not (negative_dest / "restored.bin").exists()
                cipher.write_bytes(encrypted)
        report = {
            "scope": "synthetic Linux test on original VM, no iPhone or remote storage",
            "source_revision": SOURCE_SHA,
            "sces_binary_sha256": sha(BIN),
            "fixtures": len(artifacts),
            "segments": sum(len(art["mapping"]) for art in artifacts),
            "raw_bytes": sum(art["raw_bytes"] for art in artifacts),
            "sces_cipher_bytes": sum(art["cipher_bytes"] for art in artifacts),
            "backup_bytes": backup_path.stat().st_size,
            "rsa_wrap_bytes": transported.stat().st_size,
            "raw_sha256": [art["raw_sha"] for art in artifacts],
            "negative_tests": ["incorrect password", "corrupted SCES object"],
            "producer_cache_reused": False,
            "producer_fixture_directory_removed_before_restore": True,
            "real_secret_accessed": False,
            "real_storage_changed": False,
            "iphone_validated": False,
            "independent_environment_validated": False,
        }
        print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
