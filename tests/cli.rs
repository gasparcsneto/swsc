use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use serde_json::Value;
use std::sync::atomic::{AtomicUsize, Ordering};

struct TempDir(PathBuf);

impl TempDir {
    fn new() -> std::io::Result<Self> {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        loop {
            let id = NEXT.fetch_add(1, Ordering::Relaxed);
            let path =
                std::env::temp_dir().join(format!("swsc-cli-test-{}-{id}", std::process::id()));
            match fs::create_dir(&path) {
                Ok(()) => return Ok(Self(path)),
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(error) => return Err(error),
            }
        }
    }

    fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const COMMIT: &str = "0123456789abcdef0123456789abcdef01234567";

fn launch(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_swsc"))
        .args(args)
        .output()
        .expect("run swsc CLI")
}

fn path_str(path: &Path) -> &str {
    path.to_str().expect("UTF-8 temporary path")
}

fn validate(scenario_path: &Path) -> Output {
    launch(&["validate", "--scenario", path_str(scenario_path)])
}

fn publish(scenario_path: &Path, output_path: &Path, commit: &str) -> Output {
    launch(&[
        "publish",
        "--scenario",
        path_str(scenario_path),
        "--output",
        path_str(output_path),
        "--commit",
        commit,
    ])
}

fn assert_success(output: Output) {
    assert!(
        output.status.success(),
        "CLI failed with {}: {}",
        output.status,
        String::from_utf8_lossy(&output.stderr)
    );
}

fn assert_failure(output: Output, field: &str) {
    let diagnostic = String::from_utf8_lossy(&output.stderr);
    assert_eq!(
        output.status.code(),
        Some(1),
        "expected rejection of {field:?}: {diagnostic}"
    );
    assert!(
        diagnostic.contains(field),
        "expected a diagnostic about {field:?}, got {diagnostic:?}"
    );
}

fn scenario() -> Value {
    serde_json::json!({
        "schema_version": 1,
        "geometry": {"width": 1, "height": 1},
        "tiles": [{"id": 0, "kind": "compute"}],
        "links": [],
        "queues": {"admission": 1, "injection": 1, "directional": 1,
                   "reception": 1, "service": 1, "response": null},
        "max_packet_bytes": 32,
        "routing": "xy",
        "faults": {"tiles": [], "links": []},
        "timing": {"duration_cycles": 10, "drain_cycles": 0,
                   "ingress_cycles": 0, "service_cycles": 0},
        "traffic": {"traffic_seed": 0, "fault_seed": 0, "algorithm": "splitmix64",
                    "algorithm_version": 1, "pattern": "uniform", "load_numerator": 0,
                    "load_denominator": 100, "packet_bytes": 32, "attempt_limit": 0},
        "policy": {"mode": "baseline", "initial_epoch": 0, "replay": null,
                   "contexts": [], "objects": [], "rules": [], "revocations": []}
    })
}

fn mesh(width: u64, height: u64) -> Value {
    let mut value = scenario();
    value["geometry"] = serde_json::json!({"width": width, "height": height});
    let mut tiles = Vec::new();
    let mut links = Vec::new();
    for y in 0..height {
        for x in 0..width {
            let from = y * width + x;
            tiles.push(serde_json::json!({"id": from, "kind": "compute"}));
            let neighbors = [
                x.checked_sub(1).map(|nx| y * width + nx),
                (x + 1 < width).then_some(from + 1),
                y.checked_sub(1).map(|ny| ny * width + x),
                (y + 1 < height).then_some(from + width),
            ];
            for to in neighbors.into_iter().flatten() {
                links.push(serde_json::json!({
                    "from": from, "to": to, "bytes_per_cycle": 16, "latency_cycles": 2
                }));
            }
        }
    }
    value["tiles"] = Value::Array(tiles);
    value["links"] = Value::Array(links);
    value
}

fn write_scenario(directory: &TempDir, value: &Value) -> std::path::PathBuf {
    let path = directory.path().join("scenario.json");
    fs::write(&path, serde_json::to_vec(value).unwrap()).unwrap();
    path
}

fn assert_invalid(directory: &TempDir, value: &Value, field: &str) {
    assert_failure(validate(&write_scenario(directory, value)), field);
}

#[test]
fn accepts_minimal_and_maximum_geometry_and_adjacent_scalar_limits() {
    let scratch = TempDir::new().unwrap();
    assert_success(validate(&write_scenario(&scratch, &scenario())));
    assert_success(validate(&write_scenario(&scratch, &mesh(64, 64))));

    let mut boundary = scenario();
    boundary["max_packet_bytes"] = 65_536.into();
    boundary["traffic"]["packet_bytes"] = 65_536.into();
    boundary["traffic"]["attempt_limit"] = (1u64 << 24).into();
    boundary["timing"]["duration_cycles"] = (1u64 << 32).into();
    boundary["queues"]["injection"] = 256.into();
    assert_success(validate(&write_scenario(&scratch, &boundary)));

    for (pointer, over_limit, field) in [
        ("/max_packet_bytes", 65_537u64, "max_packet_bytes"),
        ("/traffic/attempt_limit", (1 << 24) + 1, "attempt_limit"),
        ("/timing/duration_cycles", (1 << 32) + 1, "cycles"),
        ("/queues/injection", 257, "injection"),
    ] {
        let mut invalid = boundary.clone();
        *invalid.pointer_mut(pointer).unwrap() = over_limit.into();
        assert_invalid(&scratch, &invalid, field);
    }
}

#[test]
fn rejects_aggregate_slots_even_when_each_queue_is_in_range() {
    let scratch = TempDir::new().unwrap();
    let mut value = mesh(64, 64);
    value["queues"]["directional"] = 64.into();
    let source = write_scenario(&scratch, &value);
    let result = scratch.path().join("manifest.json");
    assert_success(publish(&source, &result, COMMIT));
    let manifest: Value = serde_json::from_slice(&fs::read(result).unwrap()).unwrap();
    assert_eq!(manifest["budgets"]["total_queue_slots"], 1 << 20);
    assert_eq!(manifest["budgets"]["max_buffered_packet_bytes"], 1 << 25);

    value["queues"]["directional"] = 65.into();
    assert_invalid(&scratch, &value, "slots");
}

#[test]
fn rejects_bad_versions_dimensions_and_arithmetic() {
    let scratch = TempDir::new().unwrap();
    for (pointer, replacement, field) in [
        ("/schema_version", 2u64, "schema_version"),
        ("/geometry/width", 0, "width"),
        ("/geometry/height", 65, "height"),
        ("/geometry/width", u64::MAX, "width"),
        ("/queues/injection", 0, "injection"),
        ("/queues/admission", 2, "admission"),
        ("/queues/service", 2, "service"),
        ("/max_packet_bytes", 0, "max_packet_bytes"),
        ("/traffic/load_denominator", 0, "load_denominator"),
        ("/traffic/load_numerator", 101, "load_numerator"),
    ] {
        let mut invalid = scenario();
        *invalid.pointer_mut(pointer).unwrap() = replacement.into();
        assert_invalid(&scratch, &invalid, field);
    }

    let mut overflow = scenario();
    overflow["timing"]["duration_cycles"] = (1u64 << 32).into();
    overflow["timing"]["drain_cycles"] = u64::MAX.into();
    assert_invalid(&scratch, &overflow, "cycles");

    let mut unknown_field = scenario();
    unknown_field["typo"] = true.into();
    assert_invalid(&scratch, &unknown_field, "typo");
}

#[test]
fn rejects_duplicate_ids_incomplete_links_and_asymmetric_up_down_fault() {
    let scratch = TempDir::new().unwrap();
    let mut duplicate_tile = mesh(2, 1);
    duplicate_tile["tiles"][1]["id"] = 0.into();
    assert_invalid(&scratch, &duplicate_tile, "tiles");

    let mut missing_link = mesh(2, 1);
    missing_link["links"].as_array_mut().unwrap().pop();
    assert_invalid(&scratch, &missing_link, "links");

    let mut duplicate_link = mesh(2, 1);
    duplicate_link["links"][1] = duplicate_link["links"][0].clone();
    assert_invalid(&scratch, &duplicate_link, "links");

    let mut non_neighbor = mesh(3, 1);
    non_neighbor["links"][0]["to"] = 2.into();
    assert_invalid(&scratch, &non_neighbor, "links");

    for (field, value, diagnostic) in [
        ("bytes_per_cycle", 0, "bytes_per_cycle"),
        ("latency_cycles", 0, "latency_cycles"),
        ("latency_cycles", -1, "scenario"),
    ] {
        let mut invalid = mesh(2, 1);
        invalid["links"][0][field] = value.into();
        assert_invalid(&scratch, &invalid, diagnostic);
    }

    let mut asymmetric_failure = mesh(2, 1);
    asymmetric_failure["routing"] = "up_down".into();
    asymmetric_failure["faults"]["links"] = serde_json::json!([{"from": 0, "to": 1}]);
    assert_invalid(&scratch, &asymmetric_failure, "faults");
    asymmetric_failure["faults"]["links"] =
        serde_json::json!([{"from": 0, "to": 1}, {"from": 1, "to": 0}]);
    assert_success(validate(&write_scenario(&scratch, &asymmetric_failure)));
}

#[test]
fn publishes_identical_manifests_and_verifiable_scenario_digest() {
    use sha2::{Digest, Sha256};

    let scratch = TempDir::new().unwrap();
    let value = mesh(2, 2);
    let source = write_scenario(&scratch, &value);
    let result = scratch.path().join("manifest.json");
    let repeat = scratch.path().join("repeat.json");
    assert_success(publish(&source, &result, COMMIT));
    assert_success(publish(&source, &repeat, COMMIT));
    let original = fs::read(&result).unwrap();
    assert_eq!(original, fs::read(&repeat).unwrap());

    let mut permuted = value;
    permuted["tiles"].as_array_mut().unwrap().reverse();
    permuted["links"].as_array_mut().unwrap().reverse();
    fs::write(&source, serde_json::to_vec_pretty(&permuted).unwrap()).unwrap();
    assert_success(publish(&source, &repeat, COMMIT));
    assert_eq!(original, fs::read(&repeat).unwrap());

    let manifest: Value = serde_json::from_slice(&original).unwrap();
    assert_eq!(manifest["schema_version"], 1);
    assert_eq!(manifest["commit"], COMMIT);
    assert_eq!(manifest["toolchain"], "1.85.1");
    assert_eq!(manifest["budgets"]["tile_count"], 4);
    assert_eq!(manifest["budgets"]["directed_link_count"], 8);
    assert_eq!(manifest["budgets"]["horizon_cycles"], 10);
    assert_eq!(manifest["budgets"]["replay_bitmap_bits"], 0);
    let mut hashed = serde_json::to_vec(&manifest["scenario"]).unwrap();
    hashed.push(b'\n');
    assert_eq!(
        manifest["scenario_sha256"],
        format!("{:x}", Sha256::digest(hashed))
    );
}

#[test]
fn preserves_existing_manifest_on_failed_publish() {
    let scratch = TempDir::new().unwrap();
    let valid = write_scenario(&scratch, &scenario());
    let result = scratch.path().join("manifest.json");
    let previous = b"previous complete artifact\n";
    fs::write(&result, previous).unwrap();

    assert_failure(publish(&valid, &result, "bad"), "commit");
    assert_eq!(fs::read(&result).unwrap(), previous);

    let mut invalid = scenario();
    invalid["queues"]["injection"] = 0.into();
    let invalid_source = write_scenario(&scratch, &invalid);
    assert_failure(publish(&invalid_source, &result, COMMIT), "injection");
    assert_eq!(fs::read(&result).unwrap(), previous);

    fs::write(&invalid_source, b"invalid JSON\n").unwrap();
    assert_failure(publish(&invalid_source, &result, COMMIT), "scenario");
    assert_eq!(fs::read(&result).unwrap(), previous);

    assert_success(publish(
        &write_scenario(&scratch, &scenario()),
        &result,
        COMMIT,
    ));
    assert_ne!(fs::read(&result).unwrap(), previous);
}

#[test]
fn does_not_leave_staging_file_after_publication_failure() {
    let scratch = TempDir::new().unwrap();
    let valid = write_scenario(&scratch, &scenario());
    let result = scratch.path().join("manifest.json");
    fs::create_dir(&result).unwrap();
    let protected = result.join("saved");
    fs::write(&protected, b"protected directory content").unwrap();

    assert_failure(publish(&valid, &result, COMMIT), "manifest.json");
    assert_eq!(fs::read(protected).unwrap(), b"protected directory content");
    assert_eq!(fs::read_dir(scratch.path()).unwrap().count(), 2);
}

fn hsf_scenario() -> Value {
    let mut value = mesh(2, 1);
    value["tiles"][1]["kind"] = "memory".into();
    value["policy"] = serde_json::json!({
        "mode": "hsf",
        "initial_epoch": 0,
        "replay": {"contexts_per_destination": 1, "window": 1},
        "contexts": [{"id": 0, "source": 0, "domain": 1, "generation": 0, "destinations": [1]}],
        "objects": [{"id": 0, "tile": 1, "size_bytes": 8}],
        "rules": [{"domain": 1, "object": 0, "operation": "write", "start_byte": 0, "end_byte": 8,
                   "start_epoch": 0, "end_epoch": 1}],
        "revocations": []
    });
    value
}

#[test]
fn validates_hsf_scope_ranges_and_replay_limits() {
    let scratch = TempDir::new().unwrap();
    let mut boundary = hsf_scenario();
    boundary["policy"]["replay"]["window"] = 1024.into();
    assert_success(validate(&write_scenario(&scratch, &boundary)));

    for (pointer, replacement, field) in [
        ("/policy/replay/window", 0u64, "window"),
        ("/policy/replay/window", 1025, "window"),
        (
            "/policy/replay/contexts_per_destination",
            257,
            "contexts_per_destination",
        ),
        ("/policy/contexts/0/source", 2, "source"),
        ("/policy/rules/0/end_byte", 9, "rule"),
        ("/policy/rules/0/end_byte", u64::MAX, "rule"),
        ("/policy/rules/0/start_epoch", 1, "epoch"),
    ] {
        let mut invalid = boundary.clone();
        *invalid.pointer_mut(pointer).unwrap() = replacement.into();
        assert_invalid(&scratch, &invalid, field);
    }

    let mut invalid = boundary.clone();
    invalid["policy"]["replay"] = Value::Null;
    assert_invalid(&scratch, &invalid, "replay");

    let mut second_context = boundary["policy"]["contexts"][0].clone();
    second_context["id"] = 1.into();
    let mut invalid = boundary.clone();
    invalid["policy"]["contexts"]
        .as_array_mut()
        .unwrap()
        .push(second_context);
    assert_invalid(&scratch, &invalid, "contexts per destination");

    let mut invalid = boundary;
    invalid["policy"]["revocations"] =
        serde_json::json!([{"cycle": 5, "epoch": 1}, {"cycle": 5, "epoch": 2}]);
    assert_invalid(&scratch, &invalid, "revocations.cycle");
}

#[test]
fn enforces_aggregate_replay_bitmap_budget() {
    let scratch = TempDir::new().unwrap();
    let mut value = mesh(64, 64);
    value["policy"]["mode"] = "hsf".into();
    value["policy"]["replay"] = serde_json::json!({"contexts_per_destination": 256, "window": 64});
    let source = write_scenario(&scratch, &value);
    let result = scratch.path().join("manifest.json");
    assert_success(publish(&source, &result, COMMIT));
    let manifest: Value = serde_json::from_slice(&fs::read(result).unwrap()).unwrap();
    assert_eq!(manifest["budgets"]["replay_bitmap_bits"], 1 << 26);

    value["policy"]["replay"]["window"] = 65.into();
    assert_invalid(&scratch, &value, "replay");
}

#[test]
fn validates_input_file_budget_before_processing() {
    let scratch = TempDir::new().unwrap();
    let path = scratch.path().join("scenario.json");
    let mut padded_json = serde_json::to_vec(&scenario()).unwrap();
    padded_json.resize(4 * 1024 * 1024, b' ');
    fs::write(&path, &padded_json).unwrap();
    assert_success(validate(&path));

    padded_json.push(b' ');
    fs::write(&path, &padded_json).unwrap();
    assert_failure(validate(&path), "scenario input exceeds");
}

#[test]
fn stream_output_cannot_alias_input_scenario_or_trace() {
    use sha2::{Digest, Sha256};

    let scratch = TempDir::new().unwrap();
    let scenario = write_scenario(&scratch, &scenario());
    let original_scenario = fs::read(&scenario).unwrap();
    let trace = scratch.path().join("trace.jsonl");
    let trace_bytes = b"{\"record\":\"header\",\"schema_version\":1}\n";
    fs::write(&trace, trace_bytes).unwrap();
    let trace_digest = format!("{:x}", Sha256::digest(trace_bytes));

    let stream = |scenario: &Path, output: &Path| {
        launch(&[
            "stream",
            "--scenario",
            path_str(scenario),
            "--trace",
            path_str(&trace),
            "--trace-sha256",
            &trace_digest,
            "--output",
            path_str(output),
            "--commit",
            COMMIT,
        ])
    };

    let alias_dir = scratch.path().join("alias");
    fs::create_dir(&alias_dir).unwrap();
    let scenario_alias = alias_dir.join("../scenario.json");
    let trace_alias = alias_dir.join("../trace.jsonl");

    assert_failure(stream(&scenario, &scenario), "input scenario");
    assert_failure(stream(&scenario, &scenario_alias), "input scenario");
    assert_failure(stream(&scenario, &trace), "input trace");
    assert_failure(stream(&scenario, &trace_alias), "input trace");

    #[cfg(unix)]
    {
        let symlink = alias_dir.join("scenario-link.json");
        std::os::unix::fs::symlink(&scenario, &symlink).unwrap();
        assert_failure(stream(&symlink, &scenario), "input scenario");
        assert_failure(stream(&scenario, &symlink), "input scenario");
        assert!(fs::symlink_metadata(&symlink).unwrap().is_symlink());
    }

    assert_eq!(fs::read(scenario).unwrap(), original_scenario);
    assert_eq!(fs::read(trace).unwrap(), trace_bytes);
}
