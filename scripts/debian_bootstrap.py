#!/usr/bin/env python3
"""Prepare a private, pinned Debian Research Edition toolchain and Cargo seed."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import signal
import ssl
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

if sys.version_info < (3, 11):
    print("BLOCKED — Python 3.11+ is required", file=sys.stderr)
    raise SystemExit(2)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from scientific_build import TARGET, TOOLCHAIN, registry_inputs
from regen import canonical, safe_path, sync_directory


BASE = "809f33243f27d70edadeef9563ea34a828236ff7"
SOURCE = "787740ebe6dd2b03b870bc03944b0ae4eafd9740"
ORIGIN = "https://github.com/gasparcsneto/swsc.git"
CANDIDATE = Path("benchmarks/c07/binary-candidate")
LOCK_SHA = "b5a55d87e9f857a07a54c03d22d8b776f0b6645ba094106451101e3a5cf29201"
REFERENCE = {
    "manifest.json": "3fb112b4b41166529c953b67dc56dd516911f68cc38cbf092bd8f09dec741dc8",
    "candidate-qa.json": "81c57e3695d476e4d736abc27a8ac2233f9db115bc8c5bbfff5b8059a9052140",
    "sbom.json": "f347626fa31b201d647c66196e8878c50753cc8fa0a9bc15a7fe97a80f815359",
}
DIST = "https://static.rust-lang.org/dist/2025-03-18"
PACKAGES = {
    "rustc": "92a5c532b9e87912190128704e0d65825912e3b08a6ee9203c4068d6d1df62c4",
    "cargo": "7373132c13e394755d15f01bda4374af59b4daef01b12a83cb3df3f3be38e289",
    "rust-std": "0aaeffba85359503f874315cd08e0ae8490275d14b41470d36d4fa57fd085916",
}
NATIVE_PACKAGES = {
    "gcc": "4:14.2.0-1",
    **dict.fromkeys(("gcc-14", "gcc-14-x86-64-linux-gnu", "libgcc-14-dev", "libgcc-s1"), "14.2.0-19"),
    **dict.fromkeys(("binutils", "binutils-x86-64-linux-gnu"), "2.44-3"),
    **dict.fromkeys(("libc6", "libc-bin", "libc6-dev"), "2.41-12+deb13u4"),
}
GIB = 1 << 30
MIN_INODES = 10_000
MAX_ARCHIVE = 128 << 20


class Blocked(Exception):
    """A known prerequisite or integrity check failed."""


def require(ok, reason):
    if not ok:
        raise Blocked(reason)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tool(args, cwd, env, *, allowed=(0,), timeout=60):
    """Run only stock setup tools. Never include their raw diagnostics in the receipt."""
    child = subprocess.Popen([str(arg) for arg in args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        output, _ = child.communicate(timeout=timeout)
    except BaseException:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait(timeout=5)
        raise
    require(child.returncode in allowed, f"{Path(args[0]).name} failed (status {child.returncode})")
    return child.returncode, output


def git(repo, env, *args, allowed=(0,)):
    return tool(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", repo, *args],
                repo, env, allowed=allowed)


def check_checkout(repo, env, report):
    _, output = git(repo, env, "rev-parse", "HEAD")
    head = output.decode().strip()
    require(re.fullmatch(r"[0-9a-f]{40}", head), "invalid checkout SHA")
    report["checkout"] = head
    _, output = git(repo, env, "remote", "get-url", "origin")
    require(output.decode().strip() == ORIGIN, "origin must resolve to the official HTTPS repository")
    _, filters = git(repo, env, "config", "--name-only", "--get-regexp", r"^filter\..*\.(clean|process)$",
                     allowed=(0, 1))
    require(not filters, "checkout has a Git filter capable of running a program")
    _, output = git(repo, env, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none")
    require(not output, "checkout is dirty")
    for ancestor, tip, message in (
        (BASE, head, "checkout predates the approved base"),
        (head, "refs/remotes/origin/main", "checkout is absent from fetched origin/main"),
    ):
        status, _ = git(repo, env, "merge-base", "--is-ancestor", ancestor, tip, allowed=(0, 1, 128))
        require(status == 0, message)


def check_space(path, reserve, report):
    volume = os.statvfs(path)
    space = volume.f_bavail * volume.f_frsize
    report["space"] = {"available_bytes": space, "available_inodes": volume.f_favail,
                       "reserve_bytes": reserve}
    require(space >= reserve + 2 * GIB, "need 2 GiB of scratch above the configured reserve")
    require(volume.f_favail >= MIN_INODES, "insufficient free inodes")


def check_platform():
    require(sys.platform == "linux" and platform.machine() == "x86_64", "Debian amd64 is required")
    require(Path("/etc/os-release").is_file(), "missing Debian OS metadata")
    os_release = platform.freedesktop_os_release()
    require(os_release.get("ID") == "debian" and os_release.get("VERSION_ID") == "13",
            "Debian 13 is required")
    require(os.geteuid() != 0, "run as an ordinary user")


def check_host(run, env, reserve, report):
    require(tool(["dpkg", "--print-architecture"], run, env)[1].strip() == b"amd64",
            "Debian package architecture differs")
    require(hasattr(tarfile, "data_filter"), "Python needs the tarfile data filter")
    import sqlite3
    with sqlite3.connect(":memory:") as db:
        require(db.execute("SELECT 1").fetchone() == (1,), "SQLite preflight failed")
    zstd = tool(["zstd", "--version"], run, env)[1].decode().strip()
    require(re.search(r"\bv?1\.5\.7\b", zstd), "Zstandard 1.5.7 is required by the reference bench")
    memories = Path("/proc/meminfo").read_text()
    available = re.search(r"^MemAvailable:\s+(\d+)\s+kB$", memories, re.MULTILINE)
    report["host"] = {"platform": "Debian 13 amd64", "python": platform.python_version(),
                      "sqlite": sqlite3.sqlite_version, "zstd": "1.5.7",
                      "memory_available_kib": int(available[1]) if available else None}
    require(available is not None and int(available[1]) >= 1 << 20,
            "need at least 1 GiB of available memory for preparation")
    check_space(run, reserve, report)


def read_pins(repo):
    refs = {}
    for name, expected in REFERENCE.items():
        content = (repo / CANDIDATE / name).read_bytes()
        require(hashlib.sha256(content).hexdigest() == expected, f"reference SHA-256 differs for {name}")
        refs[name] = json.loads(content)
    manifest = refs["manifest.json"]
    require(manifest["source_commit"] == SOURCE and manifest["target"] == TARGET,
            "scientific source or target differs")
    return manifest, refs["candidate-qa.json"], refs["sbom.json"]


def check_executable(path, name, pins, cwd, env):
    pinned = pins[name]
    require(path.is_file() and digest(path) == pinned["sha256"], f"{name} executable SHA-256 differs")
    args = ["-vV"] if name == "rustc" else ["--version"]
    version = tool([path, *args], cwd, env)[1].decode().strip()
    require(version == pinned["version"], f"{name} version differs")


def check_native(run, env, manifest, qa, report):
    form = "${Package}\t${Architecture}\t${db:Status-Status}\t${Version}\n"
    _, records = tool(["dpkg-query", "-W", "-f=" + form, *NATIVE_PACKAGES], run, env, allowed=(0, 1))
    installed = {}
    for line in records.decode().splitlines():
        name, architecture, status, version = line.split("\t")
        if status == "installed" and architecture == "amd64":
            installed[name] = version
    report["native_packages"] = {name: installed.get(name) for name in NATIVE_PACKAGES}
    different = [name for name, expected in NATIVE_PACKAGES.items() if expected != installed.get(name)]
    require(not different, "native package pins differ: " + ", ".join(different))
    for name in ("cc", "ld"):
        check_executable(Path("/usr/bin", name).resolve(), name, manifest["toolchain"], run, env)
    for name, pin in qa["direct_native_dependencies"].items():
        require(name in ("ld-linux-x86-64.so.2", "libc.so.6", "libgcc_s.so.1"), "unknown library pin")
        library = Path("/usr/lib/x86_64-linux-gnu", name)
        require(library.stat().st_size == pin["bytes"] and digest(library) == pin["sha256"],
                f"native library differs: {name}")


def frozen_source(repo, env, destination, manifest):
    destination.mkdir(mode=0o700)
    require(manifest["source_files"]["Cargo.lock"]["sha256"] == LOCK_SHA, "reference lock pin differs")
    for name, pin in manifest["source_files"].items():
        relative = Path(name)
        require(not relative.is_absolute() and ".." not in relative.parts, "unsafe frozen source path")
        _, content = git(repo, env, "show", f"{SOURCE}:{name}")
        require(hashlib.sha256(content).hexdigest() == pin["sha256"], f"frozen source differs: {name}")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Blocked("Rust installer download was redirected")


def download(package, archive):
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(
        context=ssl.create_default_context()))
    count = 0
    with opener.open(f"{DIST}/{package}.tar.xz", timeout=30) as source, archive.open("xb") as output:
        while block := source.read(1 << 20):
            count += len(block)
            require(count <= MAX_ARCHIVE, "Rust installer exceeds the download bound")
            output.write(block)


def install_component(component, expected, run, target, env, reserve, report):
    check_space(run, reserve, report)
    package = f"{component}-{TOOLCHAIN}-{TARGET}"
    archive = run / "downloads" / f"{package}.tar.xz"
    download(package, archive)
    observed = digest(archive)
    report.setdefault("downloads", {})[component] = observed
    require(observed == expected, f"{component} installer SHA-256 differs")
    extraction = run / f"extract-{component}"
    extraction.mkdir(mode=0o700)
    with tarfile.open(archive, "r:xz") as source:
        source.extractall(extraction, filter="data")
    installer = extraction / package / "install.sh"
    tool(["/bin/sh", installer, f"--prefix={target}", "--disable-ldconfig"], extraction, env, timeout=180)


def populate_cache(work, source, rust, seed, env, sbom, existing_seed=None):
    # Both Cargo's cwd and the source are inside this private hierarchy.
    for parent in (source, *source.parents):
        for name in ("config", "config.toml"):
            require(not os.path.lexists(parent / ".cargo" / name), "Cargo configuration on a source ancestor")
    cargo = [rust / "bin/cargo"]
    config = {**env, "RUSTC": str(rust / "bin/rustc"), "CARGO_REGISTRIES_CRATES_IO_PROTOCOL": "sparse"}
    manifest = ["--manifest-path", source / "Cargo.toml"]
    if existing_seed is None:
        staging_seed = work / "fetched-cache"
        staging_seed.mkdir(mode=0o700)
        proxies = {name: os.environ[name] for name in ("http_proxy", "https_proxy", "HTTP_PROXY",
                   "HTTPS_PROXY", "no_proxy", "NO_PROXY") if name in os.environ}
        try:
            tool([*cargo, "fetch", "--locked", *manifest], source,
                 {**config, **proxies, "CARGO_HOME": str(staging_seed)}, timeout=240)
        except Blocked as error:
            raise Blocked("locked Cargo fetch from crates.io failed") from error
    else:
        staging_seed = safe_path(existing_seed, directory=True)
    inventory = registry_inputs(source, staging_seed, seed)
    require(canonical(inventory) == canonical(sbom), "dependency inventory differs from the frozen SBOM")
    config["CARGO_HOME"] = str(seed)
    tool([*cargo, "metadata", "--offline", "--locked", "--format-version", "1", *manifest],
         source, config, timeout=60)
    require(digest(source / "Cargo.lock") == LOCK_SHA, "Cargo.lock changed")
    return len(inventory["components"]) - 1


def save_report(path, report):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    sync_directory(path.parent)


def prepare(repo, root, reserve, existing_seed=None):
    with workspace(root) as run:
        report = {"status": "IN_PROGRESS", "approved_base": BASE, "source": SOURCE, "lock_sha256": LOCK_SHA,
                  "rust_version": TOOLCHAIN, "rust_target": TARGET,
                  "utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        receipt = run / "report.json"
        save_report(receipt, report)
        stage = "checkout"
        handoff = run / "environment.sh"
        try:
            home = run / "home"
            home.mkdir(mode=0o700)
            env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "LC_ALL": "C", "TZ": "UTC",
                   "TMPDIR": str(run), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                   "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1",
                   "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": ""}
            check_checkout(repo, env, report)
            stage = "host"
            check_host(run, env, reserve, report)
            stage = "native"
            manifest, qa, sbom = read_pins(repo)
            check_native(run, env, manifest, qa, report)
            stage = "source"
            source = run / "source"
            frozen_source(repo, env, source, manifest)
            stage = "toolchain"
            (run / "downloads").mkdir(mode=0o700)
            rust = run / "toolchain"
            for component, expected in PACKAGES.items():
                install_component(component, expected, run, rust, env, reserve, report)
            for name in ("rustc", "cargo"):
                check_executable(rust / "bin" / name, name, manifest["toolchain"], run, env)
            stage = "cargo"
            check_space(run, reserve, report)
            seed = run / "seed-cache"
            report["verified_registry_archives"] = populate_cache(run, source, rust, seed, env, sbom,
                                                                  existing_seed)
            check_space(run, reserve, report)
            stage = "handoff"
            temporary = run / "environment.tmp"
            with temporary.open("x", encoding="utf-8") as stream:
                stream.write(f"export SWSC_RUST_TOOLCHAIN={shlex.quote(str(rust))}\n"
                             f"export SWSC_SEED_CACHE={shlex.quote(str(seed))}\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, handoff)
            report.update(status="READY", offline_resolved=True,
                          handoff={"SWSC_RUST_TOOLCHAIN": "toolchain", "SWSC_SEED_CACHE": "seed-cache",
                                   "file": "environment.sh"})
        except KeyboardInterrupt:
            report.update(status="BLOCKED", stage=stage, reason="interrupted")
        except Blocked as error:
            report.update(status="BLOCKED", stage=stage, reason=str(error))
        except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.SubprocessError) as error:
            # Exception strings from paths, endpoints, Cargo and installers stay private.
            report.update(status="BLOCKED", stage=stage, reason=type(error).__name__)
        if report["status"] != "READY":
            handoff.unlink(missing_ok=True)
        save_report(receipt, report)
        return run, report


@contextmanager
def workspace(root):
    require(".." not in root.parts, "bootstrap state path contains parent traversal")
    ancestor = root
    while not os.path.lexists(ancestor):
        ancestor = ancestor.parent
    safe_path(ancestor, directory=True)
    root.mkdir(mode=0o700, exist_ok=True, parents=True)
    safe_path(root, directory=True)
    status = root.stat()
    require(status.st_uid == os.geteuid() and stat.S_IMODE(status.st_mode) == 0o700,
            "bootstrap state directory must belong to the operator with mode 0700")
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    lock = os.open(root / "bootstrap.lock", flags, 0o600)
    try:
        require(stat.S_ISREG(os.fstat(lock).st_mode), "bootstrap lock is not a regular file")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Blocked("a bootstrap attempt is already active") from error
        yield Path(tempfile.mkdtemp(prefix="attempt-", dir=root))
    finally:
        os.close(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path.home() / ".local/state/swsc-debian-bootstrap")
    parser.add_argument("--reserve-gib", type=int, default=4)
    parser.add_argument("--seed-cache", type=Path, help="validate and copy an existing Cargo seed")
    args = parser.parse_args()
    os.umask(0o077)
    previous = signal.signal(signal.SIGTERM, signal.getsignal(signal.SIGINT))
    try:
        check_platform()
        require(args.reserve_gib >= 1, "reserve must be positive")
        repo = ROOT
        root = args.state.expanduser().absolute()
        require(not root.resolve().is_relative_to(repo), "bootstrap state must be outside the checkout")
        seed = args.seed_cache.expanduser().absolute() if args.seed_cache else None
        run, report = prepare(repo, root, args.reserve_gib * GIB, seed)
        print(f"{report['status']} — {run / 'report.json'}")
        if report["status"] != "READY":
            print(f"{report['stage']}: {report['reason']}", file=sys.stderr)
            return 2
        print(f". {shlex.quote(str(run / 'environment.sh'))}")
        return 0
    except (Blocked, KeyboardInterrupt, OSError, ValueError) as error:
        reason = str(error) if isinstance(error, Blocked) else type(error).__name__
        print(f"BLOCKED — {reason}", file=sys.stderr)
        return 2
    finally:
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    raise SystemExit(main())
