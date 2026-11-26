#!/usr/bin/env python3
"""Capture and regenerate byte-identical SWSC evidence from pinned inputs."""

import argparse
from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib


VERSION = 1
MAX_METADATA = 12 << 20
MAX_INPUT_METADATA = 4 << 20
BUFFER = 1 << 20
BUILD_FILES = {"Cargo.toml", "Cargo.lock", "rust-toolchain.toml"}
VERIFIER_FILES = ("regen.py", "regen_observations.py", "campaign.py", "hsf_result.py")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def json_object(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON field: {key}")
            result[key] = value
        return result

    def bad_constant(value):
        raise ValueError(f"invalid JSON constant: {value}")

    result = json.loads(raw, object_pairs_hook=unique, parse_constant=bad_constant)
    if not isinstance(result, dict):
        raise ValueError("expected a JSON object")
    return result


def hex_value(value, width=64):
    return type(value) is str and re.fullmatch(rf"[0-9a-f]{{{width}}}", value) is not None


def plain_uint(value, limit=1 << 64):
    return type(value) is int and 0 <= value < limit


def shape(value, expected, label):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError(f"{label}: unexpected or missing fields")


def safe_path(path, *, directory=False):
    raw = Path(path).absolute()
    if ".." in raw.parts:
        raise ValueError(f"parent traversal is not permitted: {path}")
    parent = Path(raw.anchor)
    for part in raw.parts[1:-1]:
        parent /= part
        if not stat.S_ISDIR(parent.lstat().st_mode):
            raise ValueError(f"expected ordinary directory in path: {parent}")
    if directory and not stat.S_ISDIR(raw.lstat().st_mode):
        raise ValueError(f"expected ordinary directory: {raw}")
    return raw


def child(root, relative):
    if (
        not isinstance(relative, str) or not relative or "\\" in relative
        or any(part in ("", ".", "..") for part in relative.split("/"))
        or "\x00" in relative
    ):
        raise ValueError(f"expected safe relative file path: {relative!r}")
    return safe_path(root / relative)


def fingerprint(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def regular(path):
    path = safe_path(path)
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        original = os.fstat(fd)
        if not stat.S_ISREG(original.st_mode):
            raise ValueError(f"expected ordinary file: {path}")
        yield handle
        if fingerprint(original) != fingerprint(os.fstat(fd)) or (
            fingerprint(original) != fingerprint(path.lstat())
        ):
            raise ValueError(f"input changed during read: {path}")


def read_small(path, limit=MAX_METADATA):
    with regular(path) as handle:
        raw = handle.read(limit + 1)
        if len(raw) > limit:
            raise ValueError(f"metadata exceeds limit: {path}")
        return raw


def hash_file(path, output=None):
    checksum = hashlib.sha256()
    length = 0
    with regular(path) as reader:
        while data := reader.read(BUFFER):
            checksum.update(data)
            length += len(data)
            if output is not None:
                output.write(data)
    return checksum.hexdigest(), length


def write_file(path, payload):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "wb") as output:
        output.write(payload)
        output.flush()
        os.fsync(output.fileno())


def appeared(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def install_directory(staging, output):
    # Unlike os.rename(), RENAME_NOREPLACE also rejects an occupied empty directory.
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise OSError("renameat2 is required for exclusive output publication")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(staging), -100, os.fsencode(output), 1) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), output)
    sync_directory(output.parent)


def match_file(path, expected, label):
    observed, length = hash_file(path)
    if observed != expected:
        raise ValueError(f"{label} SHA-256 mismatch")
    return length


def validate_spec(spec):
    shape(spec, {"schema_version", "id", "profile", "provenance", "inputs", "experiment"}, "spec")
    if not plain_uint(spec["schema_version"]) or spec["schema_version"] != VERSION:
        raise ValueError("unsupported spec schema")
    if not isinstance(spec["id"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", spec["id"]):
        raise ValueError("invalid run ID")
    if spec["profile"] not in ("baseline", "hsf"):
        raise ValueError("unsupported regeneration profile")
    provenance = spec["provenance"]
    shape(provenance, {"source_commit", "wire_commit", "binary_sha256", "rustc_vv",
                       "cargo_version", "source_files"}, "provenance")
    if not all(hex_value(provenance[name], 40) for name in ("source_commit", "wire_commit")):
        raise ValueError("source and wire commits must be lowercase Git hashes")
    if not hex_value(provenance["binary_sha256"]):
        raise ValueError("invalid simulator binary SHA-256")
    if any(not isinstance(provenance[name], str) or not provenance[name].strip()
           or len(provenance[name]) > 4096 for name in ("rustc_vv", "cargo_version")):
        raise ValueError("invalid toolchain evidence")
    files = provenance["source_files"]
    if not isinstance(files, dict) or not BUILD_FILES <= files.keys() or not (files.keys() - BUILD_FILES):
        raise ValueError("source closure requires manifests, lockfile, toolchain and Rust files")
    for name, expected in files.items():
        if not hex_value(expected) or (
            name not in BUILD_FILES
            and not re.fullmatch(r"src/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_.-]+\.rs", name)
        ):
            raise ValueError(f"invalid source closure entry: {name}")

    inputs = spec["inputs"]
    shape(inputs, {"scenario", "trace", "policy"}, "inputs")
    for name, entry in inputs.items():
        if name == "policy" and spec["profile"] == "baseline":
            if entry is not None:
                raise ValueError("baseline does not take an HSF policy")
            continue
        shape(entry, {"path", "sha256"}, name)
        if not isinstance(entry["path"], str) or not hex_value(entry["sha256"]):
            raise ValueError(f"invalid {name} path or SHA-256")

    experiment = spec["experiment"]
    shape(experiment, {"traffic_seed", "fault_seed", "generator", "horizon", "offered",
                       "measurement", "header_bytes", "classification", "source_evidence"}, "experiment")
    generator = experiment["generator"]
    shape(generator, {"algorithm", "version"}, "generator")
    if (
        generator["algorithm"] != "splitmix64" or not plain_uint(generator["version"])
        or generator["version"] != 1
    ):
        raise ValueError("unsupported traffic generator identity")
    for name in ("traffic_seed", "fault_seed", "horizon", "offered", "header_bytes"):
        if not plain_uint(experiment[name]):
            raise ValueError(f"invalid experiment field: {name}")
    if not 1 <= experiment["horizon"] <= 1 << 32 or experiment["offered"] > 1 << 24:
        raise ValueError("experiment exceeds horizon or offered limits")
    if experiment["header_bytes"] > 65536:
        raise ValueError("invalid packet header size")
    measurement = experiment["measurement"]
    if measurement is not None and (
        not isinstance(measurement, list) or len(measurement) != 2
        or any(not plain_uint(edge) for edge in measurement)
        or not 0 <= measurement[0] < measurement[1] <= experiment["horizon"]
    ):
        raise ValueError("invalid measurement interval")
    for name in ("classification", "source_evidence"):
        if not isinstance(experiment[name], str) or not experiment[name].strip():
            raise ValueError(f"empty experiment field: {name}")
    return spec


def hash_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def configuration_for(spec, bundle):
    bundle = safe_path(bundle, directory=True)
    paths = {}
    for name, entry in spec["inputs"].items():
        if entry is not None:
            paths[name] = child(bundle, entry["path"])
    scenario_raw = read_small(paths["scenario"], MAX_INPUT_METADATA)
    if hash_bytes(scenario_raw) != spec["inputs"]["scenario"]["sha256"]:
        raise ValueError("scenario SHA-256 mismatch")
    scenario = json_object(scenario_raw)
    shape(scenario, {"schema_version", "geometry", "tiles", "links", "queues",
                     "max_packet_bytes", "routing", "faults", "timing", "traffic", "policy"}, "scenario")
    if type(scenario["schema_version"]) is not int or scenario["schema_version"] != VERSION:
        raise ValueError("unsupported scenario schema")
    timing = scenario["timing"]
    shape(timing, {"duration_cycles", "drain_cycles", "ingress_cycles", "service_cycles"}, "timing")
    experiment = spec["experiment"]
    if (
        any(not plain_uint(timing[name]) for name in timing)
        or timing["duration_cycles"] + timing["drain_cycles"] != experiment["horizon"]
    ):
        raise ValueError("scenario horizon differs from experiment")
    traffic = scenario["traffic"]
    shape(traffic, {"traffic_seed", "fault_seed", "algorithm", "algorithm_version", "pattern",
                    "load_numerator", "load_denominator", "packet_bytes", "attempt_limit"}, "traffic")
    if (
        any(not plain_uint(traffic[name]) or traffic[name] != experiment[name]
            for name in ("traffic_seed", "fault_seed"))
        or traffic["algorithm"] != experiment["generator"]["algorithm"]
        or not plain_uint(traffic["algorithm_version"])
        or traffic["algorithm_version"] != experiment["generator"]["version"]
        or not plain_uint(traffic["attempt_limit"])
        or experiment["offered"] > traffic["attempt_limit"]
    ):
        raise ValueError("scenario seeds, generator or offered limit differ from experiment")
    embedded = scenario["policy"]
    shape(embedded, {"mode", "initial_epoch", "replay", "contexts", "objects", "rules", "revocations"},
          "embedded policy")
    if (
        embedded != {"mode": "baseline", "initial_epoch": 0, "replay": None,
                     "contexts": [], "objects": [], "rules": [], "revocations": []}
        or not plain_uint(embedded["initial_epoch"])
        or scenario["queues"].get("response") is not None
    ):
        raise ValueError("wire scenario must use the baseline envelope")

    policy = None
    if "policy" in paths:
        policy_raw = read_small(paths["policy"], MAX_INPUT_METADATA)
        if hash_bytes(policy_raw) != spec["inputs"]["policy"]["sha256"]:
            raise ValueError("policy SHA-256 mismatch")
        policy = json_object(policy_raw)
        shape(policy, {"schema_version", "objects", "hsf"}, "HSF policy")
        if not plain_uint(policy["schema_version"]) or policy["schema_version"] != VERSION:
            raise ValueError("unsupported HSF policy schema")
        settings = policy["hsf"]
        shape(settings, {"initial_epoch", "contexts_per_destination", "replay_window",
                         "contexts", "rules", "controls", "response_slots"}, "HSF settings")
        if not isinstance(settings["controls"], list):
            raise ValueError("invalid HSF control list")

    # Rust normalizes all configuration lists before computing the wire hash.
    # This envelope has no embedded policy lists or response queue to normalize.
    normalized = {
        **scenario,
        "tiles": sorted(scenario["tiles"], key=lambda item: item["id"]),
        "links": sorted(scenario["links"], key=lambda item: (item["from"], item["to"])),
        "faults": {
            "tiles": sorted(scenario["faults"]["tiles"]),
            "links": sorted(scenario["faults"]["links"], key=lambda item: (item["from"], item["to"])),
        },
    }
    # The Rust schema uses optional response and replay keys.
    normalized["queues"] = {"response": None, **scenario["queues"]}
    return paths, {"scenario": normalized, "policy": policy}


def result_header(spec, configuration):
    header = {
        "schema_version": 2 if spec["profile"] == "hsf" else 1,
        "commit": spec["provenance"]["wire_commit"],
        "scenario_sha256": hash_bytes(canonical(configuration["scenario"])),
        "trace_sha256": spec["inputs"]["trace"]["sha256"],
    }
    if spec["profile"] == "hsf":
        header["policy_sha256"] = spec["inputs"]["policy"]["sha256"]
    return header


def observations_for(path, trace, spec, configuration, header):
    from regen_observations import observe

    experiment = spec["experiment"]
    controls = configuration["policy"]["hsf"]["controls"] if configuration["policy"] is not None else None
    with regular(path), regular(trace):
        result = observe(path, trace, header, experiment["horizon"], experiment["offered"], controls,
                         measurement=experiment["measurement"], header_bytes=experiment["header_bytes"])
    return result


def verifier_identity():
    tools = Path(__file__).absolute().parent
    return {
        "verifier_schema_version": VERSION,
        "verifier_sha256": {f"tools/{name}": hash_file(tools / name)[0] for name in VERIFIER_FILES},
    }


def manifest_for(spec, configuration, observations, provenance, verifier):
    result_keys = ("counts", "event_count", "terminal_count", "global", "cohort", "throughput")
    audit_keys = ("sequenced_sha256", "terminal_sha256", "commit_sha256", "effect_sha256",
                  "response_sha256", "confirmation_sha256")
    return {
        "schema_version": VERSION,
        "spec": spec,
        "provenance": provenance,
        "configuration": configuration,
        "observations": observations,
        "state": {key: observations.get(key) for key in result_keys},
        "audit": {**verifier, **{key: observations.get(key) for key in audit_keys}},
    }


def capture(spec_path, original, bundle, output, source, binary, *,
            source_attestation=None, timeout=900):
    spec = validate_spec(json_object(read_small(spec_path)))
    verifier = verifier_identity()
    original, output = safe_path(original), safe_path(output)
    if appeared(output):
        raise FileExistsError(f"manifest output already exists: {output}")
    paths, configuration = configuration_for(spec, bundle)
    header = result_header(spec, configuration)
    with tempfile.TemporaryDirectory(prefix=".regen-capture-", dir=output.parent) as temporary:
        workspace = Path(temporary)
        _, provenance = attest_source(source, workspace, spec, source_attestation, timeout)
        pinned = copy_binary(binary, workspace, spec["provenance"]["binary_sha256"])
        scenario_path = freeze_input(paths["scenario"], workspace / "scenario-input.json",
                                     spec["inputs"]["scenario"]["sha256"], "scenario")
        published = publish_scenario(pinned, scenario_path, header, workspace, timeout)
        check_published(published, configuration, spec, provenance)
        if "policy" in paths:
            policy = freeze_input(paths["policy"], workspace / "policy-input.json",
                                  header["policy_sha256"], "policy")
            check_policy(pinned, scenario_path, policy, header["commit"], workspace, timeout)
        observations = observations_for(original, paths["trace"], spec, configuration, header)
        verify_live_bundle(paths, spec)
    if verifier_identity() != verifier:
        raise ValueError("verification tools changed during capture")
    payload = canonical(manifest_for(spec, configuration, observations, provenance, verifier))
    if len(payload) > MAX_METADATA:
        raise ValueError("captured manifest exceeds metadata limit")
    with tempfile.TemporaryDirectory(prefix=".regen-manifest-", dir=output.parent) as temporary:
        staging = Path(temporary) / "manifest.json"
        write_file(staging, payload)
        os.link(staging, output, follow_symlinks=False)
        sync_directory(output.parent)
    return hash_bytes(payload)


def freeze_input(path, destination, expected, label):
    raw = read_small(path, MAX_INPUT_METADATA)
    if hash_bytes(raw) != expected:
        raise ValueError(f"{label} SHA-256 mismatch")
    write_file(destination, raw)
    return destination


def verify_live_bundle(paths, spec):
    for name, path in paths.items():
        match_file(path, spec["inputs"][name]["sha256"], name)


def source_files(root):
    files = set(BUILD_FILES)

    def walk(directory, prefix):
        for entry in directory.iterdir():
            mode = entry.lstat().st_mode
            name = f"{prefix}/{entry.name}"
            if stat.S_ISDIR(mode):
                walk(entry, name)
            elif stat.S_ISREG(mode) and entry.suffix == ".rs":
                files.add(name)
            else:
                raise ValueError(f"ordinary Rust source required: {name}")

    walk(safe_path(root / "src", directory=True), "src")
    return files


def controlled_env(toolchain=None):
    # Use the operator's existing cargo cache, but exclude environment overrides
    # of the toolchain, target, compiler wrappers and flags.
    allowed = {"PATH", "HOME", "CARGO_HOME", "RUSTUP_HOME", "TMPDIR", "LD_LIBRARY_PATH"}
    env = {key: value for key, value in os.environ.items() if key in allowed}
    env.update({"LC_ALL": "C", "CARGO_NET_OFFLINE": "true"})
    if toolchain is not None:
        env["RUSTUP_TOOLCHAIN"] = toolchain
    return env


def command_output(args, cwd, timeout, *, env=None):
    process = subprocess.run(
        args, cwd=cwd, env=env, timeout=timeout, check=False,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if process.returncode:
        diagnosis = process.stderr.strip()[-2000:] or process.stdout.strip()[-2000:]
        raise ValueError(f"{Path(args[0]).name} {args[1]} failed: {diagnosis}")
    return process.stdout.strip()


def lock_dependencies(path):
    lock = tomllib.loads(read_small(path).decode())
    if type(lock.get("version")) is not int or not isinstance(lock.get("package"), list):
        raise ValueError("invalid Cargo.lock schema")
    packages = []
    for package in lock["package"]:
        name, version = package.get("name"), package.get("version")
        source, checksum = package.get("source"), package.get("checksum")
        if any(not isinstance(value, str) or not value for value in (name, version)):
            raise ValueError("invalid package name or version in Cargo.lock")
        if source is None:
            if checksum is not None:
                raise ValueError("local Cargo.lock package has unexpected checksum")
        elif not isinstance(source, str) or not source.startswith("registry+") or not hex_value(checksum):
            raise ValueError("Cargo.lock dependency requires a pinned registry checksum")
        packages.append({"name": name, "version": version, "source": source, "checksum": checksum})
    if not packages or len({(p["name"], p["version"], p["source"]) for p in packages}) != len(packages):
        raise ValueError("missing or duplicate Cargo.lock packages")
    return sorted(packages, key=lambda item: (item["name"], item["version"], item["source"] or ""))


def checkout_blobs(source, commit, timeout):
    env = controlled_env()
    # Ignore local object replacement refs. The pinned object, not the working
    # tree or a replace ref, supplies the expected blob IDs.
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    head = command_output(
        ["git", "rev-parse", "--verify", "HEAD^{commit}"], source, timeout, env=env,
    )
    if head != commit:
        raise ValueError("source Git HEAD differs from pinned source commit")
    tree = command_output(
        ["git", "ls-tree", "-rz", "--full-tree", commit], source, timeout, env=env,
    )
    blobs = {}
    for entry in tree.split("\x00"):
        if not entry:
            continue
        metadata, separator, name = entry.partition("\t")
        if not separator:
            raise ValueError("malformed Git tree entry")
        if name not in BUILD_FILES and name != "src" and not name.startswith("src/"):
            continue
        mode, kind, oid = metadata.split()
        if mode not in ("100644", "100755") or kind != "blob" or not hex_value(oid, 40):
            raise ValueError(f"source Git tree does not contain an ordinary blob: {name}")
        blobs[name] = oid
    return blobs


def export_blobs(attestation, commit):
    if attestation is None:
        raise ValueError("materialized source requires an externally pinned source attestation")
    path, expected = attestation
    if not hex_value(expected):
        raise ValueError("invalid external source attestation SHA-256")
    raw = read_small(path)
    if hash_bytes(raw) != expected:
        raise ValueError("external source attestation SHA-256 mismatch")
    receipt = json_object(raw)
    shape(receipt, {"schema_version", "source_commit", "blobs"}, "source attestation")
    if (
        not plain_uint(receipt["schema_version"]) or receipt["schema_version"] != VERSION
        or receipt["source_commit"] != commit or not isinstance(receipt["blobs"], dict)
        or any(not hex_value(blob, 40) for blob in receipt["blobs"].values())
    ):
        raise ValueError("source attestation disagrees with pinned source commit or blob format")
    return receipt["blobs"]


def attest_source(source, workspace, spec, attestation, timeout):
    source = safe_path(source, directory=True)
    metadata = source / ".git"
    commit = spec["provenance"]["source_commit"]
    if appeared(metadata):
        if metadata.is_symlink():
            raise ValueError("source Git metadata cannot be a symlink")
        blobs = checkout_blobs(source, commit, timeout)
        if attestation is not None and blobs != export_blobs(attestation, commit):
            raise ValueError("source attestation differs from checkout Git tree")
    else:
        blobs = export_blobs(attestation, commit)
    files = spec["provenance"]["source_files"]
    if source_files(source) != files.keys() or blobs.keys() != files.keys():
        raise ValueError("source closure does not match the pinned file set and Git tree")
    snapshot = workspace / "source"
    snapshot.mkdir(mode=0o700)
    for name, expected in sorted(files.items()):
        raw = read_small(child(source, name))
        if hash_bytes(raw) != expected:
            raise ValueError(f"source closure SHA-256 mismatch: {name}")
        git_blob = hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()
        if git_blob != blobs[name]:
            raise ValueError(f"source closure Git blob mismatch: {name}")
        destination = snapshot / name
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_file(destination, raw)

    configuration = tomllib.loads(read_small(snapshot / "rust-toolchain.toml").decode())
    toolchain = configuration.get("toolchain", {}).get("channel")
    if not isinstance(toolchain, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", toolchain):
        raise ValueError("expected a numeric pinned Rust toolchain")
    env = controlled_env(toolchain)
    rustup = shutil.which("rustup", path=env.get("PATH"))
    if rustup is not None and any(
        path is not None and os.path.samefile(path, rustup)
        for path in (shutil.which(name, path=env.get("PATH")) for name in ("rustc", "cargo"))
    ):
        installed = command_output([rustup, "toolchain", "list"], snapshot, timeout, env=env)
        names = [line.split()[0] for line in installed.splitlines() if line.strip()]
        if not any(name == toolchain or name.startswith(toolchain + "-") for name in names):
            raise ValueError("pinned Rust toolchain is not installed offline")
    rustc = command_output(["rustc", "-vV"], snapshot, timeout, env=env)
    cargo = command_output(["cargo", "--version"], snapshot, timeout, env=env)
    expected = spec["provenance"]
    if (
        not rustc.startswith(f"rustc {toolchain} ")
        or not cargo.startswith(f"cargo {toolchain} ")
        or rustc != expected["rustc_vv"].strip()
        or cargo != expected["cargo_version"].strip()
    ):
        raise ValueError("installed Rust toolchain versions disagree with pinned evidence")
    return snapshot, {
        "source_tree": {"source_commit": commit, "blobs": blobs},
        "dependencies": lock_dependencies(snapshot / "Cargo.lock"),
        "environment": {
            "toolchain": toolchain, "rustc_vv": rustc, "cargo_version": cargo,
            "build_args": ["build", "--offline", "--locked", "--release", "--bin", "swsc"],
        },
    }


def copy_binary(binary, workspace, expected):
    if not os.stat(safe_path(binary), follow_symlinks=False).st_mode & stat.S_IXUSR:
        raise ValueError("provided simulator binary is not executable")
    snapshot = workspace / "swsc"
    fd = os.open(snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o700)
    with os.fdopen(fd, "wb") as output:
        observed, _ = hash_file(binary, output)
        if observed != expected:
            raise ValueError("simulator binary SHA-256 mismatch")
        output.flush()
        os.fchmod(output.fileno(), 0o500)
        os.fsync(output.fileno())
    return snapshot


def build_binary(source, workspace, provenance, expected, timeout):
    environment = controlled_env(provenance["environment"]["toolchain"])
    target = workspace / "target"
    args = provenance["environment"]["build_args"]
    command_output(["cargo", *args, "--target-dir", str(target)], source, timeout, env=environment)
    return copy_binary(target / "release" / "swsc", workspace, expected)


def publish_scenario(binary, scenario, header, workspace, timeout):
    output = workspace / "scenario-published.json"
    command_output([
        str(binary), "publish", "--scenario", str(scenario),
        "--output", str(output), "--commit", header["commit"],
    ], workspace, timeout, env=controlled_env())
    normalized = json_object(read_small(output))
    if (
        normalized.get("commit") != header["commit"]
        or normalized.get("scenario_sha256") != header["scenario_sha256"]
    ):
        raise ValueError("pinned binary scenario publication disagrees with input")
    return normalized


def check_policy(binary, scenario, policy, wire_commit, workspace, timeout):
    # The HSF CLI provisions and validates the full sidecar before it reads
    # offers. An empty trace authenticates this envelope without replaying the run.
    trace = workspace / "policy-probe.trace"
    payload = canonical({"record": "header", "schema_version": 2})
    write_file(trace, payload)
    command_output([
        str(binary), "hsf-stream", "--scenario", str(scenario), "--policy", str(policy),
        "--trace", str(trace), "--trace-sha256", hash_bytes(payload),
        "--output", str(workspace / "policy-probe.jsonl"), "--commit", wire_commit,
    ], workspace, timeout, env=controlled_env())


def check_published(published, configuration, spec, provenance):
    if (
        canonical(published.get("scenario")) != canonical(configuration["scenario"])
        or published.get("toolchain") != provenance["environment"]["toolchain"]
        or published.get("budgets", {}).get("horizon_cycles") != spec["experiment"]["horizon"]
    ):
        raise ValueError("pinned binary scenario, toolchain or horizon disagrees with input")


def read_manifest(path, expected_sha):
    if not hex_value(expected_sha):
        raise ValueError("invalid external manifest SHA-256")
    raw = read_small(path)
    if hash_bytes(raw) != expected_sha:
        raise ValueError("external manifest SHA-256 mismatch")
    manifest = json_object(raw)
    shape(manifest, {"schema_version", "spec", "provenance", "configuration",
                     "observations", "state", "audit"}, "manifest")
    if (
        type(manifest["schema_version"]) is not int or manifest["schema_version"] != VERSION
        or canonical(manifest) != raw
    ):
        raise ValueError("unsupported or noncanonical regeneration manifest")
    validate_spec(manifest["spec"])
    for section in ("provenance", "configuration", "observations", "state", "audit"):
        if not isinstance(manifest[section], dict):
            raise ValueError(f"expected manifest object: {section}")
    observations = manifest["observations"]
    if not hex_value(observations.get("sha256")) or not plain_uint(observations.get("bytes")):
        raise ValueError("invalid expected result size or SHA-256")
    return manifest


def verify_existing(output, report):
    output = safe_path(output, directory=True)
    if set(child.name for child in output.iterdir()) != {"result.jsonl", "report.json"}:
        raise ValueError("existing output is not a complete regeneration directory")
    for path in (output, output / "report.json", output / "result.jsonl"):
        entry = path.lstat()
        if entry.st_uid != os.geteuid() or entry.st_mode & 0o077:
            raise ValueError(f"existing regeneration path is not private: {path}")
    if read_small(output / "report.json") != canonical(report):
        raise ValueError("existing output report differs from expected regeneration")
    observed, size = hash_file(output / "result.jsonl")
    if (observed, size) != (report["result_sha256"], report["result_bytes"]):
        raise ValueError("existing output result differs from pinned bytes")


def finalize(publication, report):
    result_path = publication / "result.jsonl"
    os.chmod(result_path, 0o600, follow_symlinks=False)
    with regular(result_path) as result:
        os.fsync(result.fileno())
    write_file(publication / "report.json", canonical(report))
    sync_directory(publication)


def rebuild(manifest_path, expected_sha, bundle, source, output, *, binary=None,
            source_attestation=None, diagnostic_output=None, timeout=900):
    manifest = read_manifest(manifest_path, expected_sha)
    verifier = verifier_identity()
    if any(manifest["audit"].get(key) != value for key, value in verifier.items()):
        raise ValueError("verification tool versions or bytes disagree with pinned manifest")
    spec = manifest["spec"]
    output = safe_path(output)
    if diagnostic_output is not None:
        diagnostic_output = safe_path(diagnostic_output)
        if diagnostic_output == output or appeared(diagnostic_output):
            raise ValueError("diagnostic output must be a separate, unoccupied path")
        if output.parent.stat().st_dev != diagnostic_output.parent.stat().st_dev:
            raise ValueError("diagnostic output must be on the publication filesystem")
    paths, configuration = configuration_for(spec, bundle)
    if canonical(configuration) != canonical(manifest["configuration"]):
        raise ValueError("bundle configuration differs from manifest")
    header = result_header(spec, configuration)
    expected = manifest["observations"]
    report = {
        "schema_version": VERSION,
        "id": spec["id"], "profile": spec["profile"],
        "manifest_sha256": expected_sha,
        "source_commit": spec["provenance"]["source_commit"],
        "wire_commit": spec["provenance"]["wire_commit"],
        "binary_sha256": spec["provenance"]["binary_sha256"],
        "result_sha256": expected["sha256"], "result_bytes": expected["bytes"],
        "verification": "byte_exact",
        "verifier_identity_sha256": hash_bytes(canonical(verifier)),
    }
    with tempfile.TemporaryDirectory(prefix=".regen-work-", dir=output.parent) as temporary:
        workspace = Path(temporary)
        frozen_source, provenance = attest_source(source, workspace, spec, source_attestation, timeout)
        if canonical(provenance) != canonical(manifest["provenance"]):
            raise ValueError("dependencies or toolchain evidence differs from manifest")
        if appeared(output):
            if binary is not None:
                match_file(safe_path(binary), spec["provenance"]["binary_sha256"], "simulator binary")
            verify_live_bundle(paths, spec)
            verify_existing(output, report)
            return output

        pinned_sha = spec["provenance"]["binary_sha256"]
        pinned = (copy_binary(binary, workspace, pinned_sha) if binary is not None
                  else build_binary(frozen_source, workspace, provenance, pinned_sha, timeout))
        scenario = freeze_input(paths["scenario"], workspace / "scenario-input.json",
                                spec["inputs"]["scenario"]["sha256"], "scenario")
        published = publish_scenario(pinned, scenario, header, workspace, timeout)
        check_published(published, configuration, spec, provenance)
        publication = workspace / "publication"
        publication.mkdir(mode=0o700)
        result_path = publication / "result.jsonl"
        command = [
            str(pinned), "hsf-stream" if spec["profile"] == "hsf" else "stream",
            "--scenario", str(scenario), "--trace", str(paths["trace"]),
            "--trace-sha256", header["trace_sha256"], "--output", str(result_path),
            "--commit", header["commit"],
        ]
        if spec["profile"] == "hsf":
            policy = freeze_input(paths["policy"], workspace / "policy-input.json",
                                  header["policy_sha256"], "policy")
            command.extend(("--policy", str(policy)))
        with regular(paths["trace"]):
            command_output(command, workspace, timeout, env=controlled_env())
        observations = observations_for(result_path, paths["trace"], spec, configuration, header)
        regenerated = manifest_for(spec, configuration, observations, provenance, verifier)
        verify_live_bundle(paths, spec)
        if verifier_identity() != verifier:
            raise ValueError("verification tools changed during regeneration")
        if canonical(regenerated) != canonical(manifest):
            if diagnostic_output is not None:
                diagnostic = {
                    **report,
                    "verification": "divergent",
                    "expected_result_sha256": expected["sha256"],
                    "expected_result_bytes": expected["bytes"],
                    "result_sha256": observations["sha256"],
                    "result_bytes": observations["bytes"],
                    "observation_fields_changed": sorted(
                        key for key in expected.keys() | observations.keys()
                        if canonical(expected.get(key)) != canonical(observations.get(key))
                    ),
                }
                finalize(publication, diagnostic)
                install_directory(publication, diagnostic_output)
            raise ValueError("regenerated bytes or observations differ from pinned manifest")
        finalize(publication, report)
        try:
            install_directory(publication, output)
        except FileExistsError:
            verify_existing(output, report)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="mode", required=True)
    for mode in ("capture", "rebuild"):
        command = subparsers.add_parser(mode)
        command.add_argument("--source", type=Path, required=True)
        command.add_argument("--bundle", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        command.add_argument("--timeout-seconds", type=float, default=900)
        command.add_argument("--binary", type=Path, required=mode == "capture")
        command.add_argument("--source-attestation", type=Path)
        command.add_argument("--source-attestation-sha256")
        if mode == "capture":
            command.add_argument("--spec", type=Path, required=True)
            command.add_argument("--original", type=Path, required=True)
        else:
            command.add_argument("--manifest", type=Path, required=True)
            command.add_argument("--manifest-sha256", required=True)
            command.add_argument("--diagnostic-output", type=Path)
    args = parser.parse_args()
    if not 0 < args.timeout_seconds <= 86400:
        parser.error("timeout must be positive and no greater than 86400 seconds")
    attestation = None
    if args.source_attestation is not None or args.source_attestation_sha256 is not None:
        if args.source_attestation is None or not hex_value(args.source_attestation_sha256):
            parser.error("source attestation requires both the path and external SHA-256")
        attestation = (args.source_attestation, args.source_attestation_sha256)
    try:
        if args.mode == "capture":
            print(capture(args.spec, args.original, args.bundle, args.output, args.source,
                          args.binary, source_attestation=attestation, timeout=args.timeout_seconds))
        else:
            print(rebuild(args.manifest, args.manifest_sha256, args.bundle, args.source,
                          args.output, binary=args.binary, source_attestation=attestation,
                          diagnostic_output=args.diagnostic_output, timeout=args.timeout_seconds))
    except KeyboardInterrupt:
        print("regen: interrupted", file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as error:
        print(f"regen: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
