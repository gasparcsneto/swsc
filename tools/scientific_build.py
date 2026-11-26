#!/usr/bin/env python3
"""Build SWSC from an attested Rust snapshot using fresh, digest-checked offline inputs."""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

from regen import (
    BUILD_FILES, appeared, canonical, child, export_blobs, hash_bytes, hash_file,
    install_directory, json_object, read_small, regular, safe_path, source_files, sync_directory, write_file,
)

TOOLCHAIN = "1.85.1"
TARGET = "x86_64-unknown-linux-gnu"
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
CACHE_NAMESPACE = "index.crates.io-1949cf8c6b5b557f"


def copy_checked(original, output, expected):
    with output.open("xb") as destination:
        actual, size = hash_file(original, destination)
    if actual != expected:
        raise ValueError(f"unexpected SHA-256 for {original}")
    return size


def source_snapshot(source, snapshot, receipt_path, receipt_sha, commit):
    blobs = export_blobs((receipt_path, receipt_sha), commit)
    if source_files(source) != blobs.keys() or not BUILD_FILES <= blobs.keys():
        raise ValueError("supplied Rust closure differs from the source receipt")
    paths = {}
    snapshot.mkdir(mode=0o700)
    for name, expected in sorted(blobs.items()):
        raw = read_small(child(source, name))
        git_id = hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()
        if git_id != expected:
            raise ValueError(f"Git blob mismatch: {name}")
        output = snapshot / name
        output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_file(output, raw)
        paths[name] = {"git_blob": git_id, "sha256": hash_bytes(raw)}
    return paths


def registry_inputs(snapshot, seed, cargo_home):
    lock_path = snapshot / "Cargo.lock"
    lock = tomllib.loads(read_small(lock_path).decode())
    packages = lock["package"]
    if lock["version"] != 4 or not isinstance(packages, list):
        raise ValueError("expected Cargo.lock v4")
    registry = seed / "registry"
    index = safe_path(registry / "index" / CACHE_NAMESPACE, directory=True)
    archives = cargo_home / "registry" / "cache" / CACHE_NAMESPACE
    archives.mkdir(mode=0o700, parents=True)
    index_copy = cargo_home / "registry" / "index" / CACHE_NAMESPACE
    index_copy.mkdir(mode=0o700, parents=True)
    write_file(index_copy / "config.json", read_small(index / "config.json"))
    seen = set()
    components = []
    for package in packages:
        name = package["name"]
        version = package["version"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name) or not re.fullmatch(r"[a-zA-Z0-9.+-]+", version):
            raise ValueError("unsafe Cargo component name or version")
        if (name, version) in seen:
            raise ValueError("duplicate Cargo component")
        seen.add((name, version))
        component = {"name": name, "version": version, "dependencies": sorted(package.get("dependencies", []))}
        source = package.get("source")
        if source is None and name == "swsc" and "checksum" not in package:
            component["source"] = "attested_workspace"
        elif source == REGISTRY and re.fullmatch(r"[0-9a-f]{64}", package.get("checksum", "")):
            archive = f"{name}-{version}.crate"
            component.update({
                "source": source,
                "archive_sha256": package["checksum"],
                "archive_bytes": copy_checked(registry / "cache" / CACHE_NAMESPACE / archive,
                                              archives / archive, package["checksum"]),
            })
            lower = name.lower()
            key = {1: f"1/{lower}", 2: f"2/{lower}", 3: f"3/{lower[0]}/{lower}"}.get(
                len(lower), f"{lower[:2]}/{lower[2:4]}/{lower}"
            )
            destination = index_copy / ".cache" / key
            if not appeared(destination):
                destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                write_file(destination, read_small(index / ".cache" / key, 32 << 20))
        else:
            raise ValueError(f"unsupported dependency: {name} {version}")
        components.append(component)
    if sum(p["source"] == "attested_workspace" for p in components) != 1:
        raise ValueError("expected exactly one attestable workspace package")
    return {"schema_version": 1, "scope": "Cargo.lock dependency closure, including target-conditional components",
            "components": sorted(components, key=lambda item: (item["name"], item["version"]))}


def command(args, cwd, env, timeout):
    return subprocess.run(args, cwd=cwd, env=env, text=True, check=True, capture_output=True,
                          timeout=timeout).stdout.strip()


def build(args, stage, expected):
    source = stage / "source"
    cargo_home = stage / "cargo-home"
    target_dir = stage / "target"
    home = stage / "home"
    home.mkdir(mode=0o700)
    for parent in stage.parents:
        for name in ("config", "config.toml"):
            if appeared(parent / ".cargo" / name):
                raise ValueError("build staging ancestors contain Cargo configuration")
    files = source_snapshot(safe_path(args.source, directory=True), source, args.source_receipt,
                            args.receipt_sha256, args.commit)
    lock_inventory = registry_inputs(source, safe_path(args.cache, directory=True), cargo_home)
    selector = tomllib.loads(read_small(source / "rust-toolchain.toml").decode())["toolchain"]["channel"]
    if selector != TOOLCHAIN or platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("this build profile requires Linux x86-64 and Rust 1.85.1")
    rust = safe_path(args.toolchain, directory=True)
    executables = {
        "cargo": rust / "bin" / "cargo", "rustc": rust / "bin" / "rustc",
        "cc": Path("/usr/bin/cc").resolve(strict=True), "ld": Path("/usr/bin/ld").resolve(strict=True),
    }
    environment = {
        "PATH": "/usr/bin:/bin", "HOME": str(home), "CARGO_HOME": str(cargo_home),
        "CARGO_NET_OFFLINE": "true", "CARGO_INCREMENTAL": "0", "LC_ALL": "C", "TZ": "UTC",
        "SOURCE_DATE_EPOCH": "0", "RUSTC": str(executables["rustc"]),
        "CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER": str(executables["cc"]),
        "CARGO_ENCODED_RUSTFLAGS": f"--remap-path-prefix={stage}=/swsc-build\x1f--remap-path-prefix={rust}=/rust-toolchain",
    }
    if "=" in str(stage) or "=" in str(rust) or "\x1f" in str(stage) or "\x1f" in str(rust):
        raise ValueError("unsupported remap prefix")
    tool_report = {}
    for key, executable in executables.items():
        version = command([str(executable), "-vV" if key == "rustc" else "--version"],
                          source, environment, 30)
        tool_report[key] = {"sha256": hash_file(executable)[0], "version": version}
    if (
        not tool_report["rustc"]["version"].startswith(f"rustc {TOOLCHAIN} ")
        or f"host: {TARGET}" not in tool_report["rustc"]["version"].splitlines()
        or not tool_report["cargo"]["version"].startswith(f"cargo {TOOLCHAIN} ")
    ):
        raise ValueError("unexpected compiler or Cargo version")
    if expected is not None and tool_report != expected.get("toolchain"):
        raise ValueError("native tools or Rust executables differ from the pinned build")
    cargo_args = ["build", "--offline", "--locked", "--release", "--target", TARGET, "--bin", "swsc"]
    command([str(executables["cargo"]), *cargo_args, "--target-dir", str(target_dir)],
            source, environment, args.timeout)
    candidate = target_dir / TARGET / "release" / "swsc"
    publication = stage / "publication"
    publication.mkdir(mode=0o700)
    binary_sha, binary_bytes = hash_file(candidate)
    binary = publication / "swsc"
    copy_checked(candidate, binary, binary_sha)
    binary.chmod(0o500)
    with regular(binary) as handle:
        os.fsync(handle.fileno())
    sbom = canonical(lock_inventory)
    write_file(publication / "sbom.json", sbom)
    manifest = {
        "schema_version": 1, "profile": "p2-build-linux-x86_64-gnu-v1",
        "source_commit": args.commit, "source_receipt_sha256": args.receipt_sha256,
        "source_files": files, "target": TARGET, "toolchain": tool_report, "cargo_args": cargo_args,
        "environment": {
            "locale": "C", "timezone": "UTC", "source_date_epoch": 0, "incremental": False,
            "remap_destinations": ["/swsc-build", "/rust-toolchain"],
        },
        "sbom_sha256": hash_bytes(sbom),
        "binary": {"name": "swsc", "sha256": binary_sha, "bytes": binary_bytes},
    }
    if expected is not None and canonical(manifest) != canonical(expected):
        raise ValueError("build differs from the pinned manifest")
    write_file(publication / "manifest.json", canonical(manifest))
    sync_directory(publication)
    return publication, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "source-receipt", "cache", "toolchain", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("commit", "receipt-sha256"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--expected-manifest", type=Path)
    parser.add_argument("--expected-manifest-sha256")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", args.commit) or args.timeout <= 0:
            raise ValueError("expected lowercase Git commit SHA and positive timeout")
        expected = None
        if args.expected_manifest is not None or args.expected_manifest_sha256 is not None:
            if args.expected_manifest is None or args.expected_manifest_sha256 is None:
                raise ValueError("provide both expected manifest path and its external SHA-256")
            raw = read_small(args.expected_manifest)
            if hash_bytes(raw) != args.expected_manifest_sha256:
                raise ValueError("expected manifest SHA-256 mismatch")
            expected = json_object(raw)
            if canonical(expected) != raw:
                raise ValueError("expected build manifest must be canonical")
        output = safe_path(args.output)
        if appeared(output):
            raise ValueError("output already exists")
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".scientific-build-") as temporary:
            publication, manifest = build(args, Path(temporary), expected)
            install_directory(publication, output)
        print(manifest["binary"]["sha256"])
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as error:
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr.strip()[-4000:], file=sys.stderr)
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
