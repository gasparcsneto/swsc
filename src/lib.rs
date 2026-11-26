//! Scenario validation and reproducible manifest publication for SWSC 2.0.

mod artifact;
pub mod engine;
pub mod hsf_stream;
pub mod routing;
mod scenario;
pub mod stream;

use serde::Serialize;
use std::fs::File;
use std::io::Read;
use std::path::Path;

pub use artifact::{publish_manifest, TOOLCHAIN};
pub use scenario::{Budgets, ValidatedScenario};

pub const SCHEMA_VERSION: u64 = 1;
pub const MAX_SCENARIO_BYTES: usize = 4 * 1024 * 1024;

pub type Result<T> = std::result::Result<T, String>;

/// Parse and validate scenario metadata and logical budgets without
/// constructing a graph or allocating the reserved resources.
pub fn parse_scenario(input: &[u8]) -> Result<ValidatedScenario> {
    if input.len() > MAX_SCENARIO_BYTES {
        return Err(format!("scenario input exceeds {MAX_SCENARIO_BYTES} bytes"));
    }
    scenario::parse(input)
}

/// Read at most one byte beyond the scenario size limit before rejecting it.
pub fn read_scenario(path: &Path) -> Result<ValidatedScenario> {
    let file = File::open(path).map_err(|error| format!("{}: {error}", path.display()))?;
    let mut input = Vec::new();
    file.take((MAX_SCENARIO_BYTES + 1) as u64)
        .read_to_end(&mut input)
        .map_err(|error| format!("{}: {error}", path.display()))?;
    parse_scenario(&input).map_err(|error| format!("{}: {error}", path.display()))
}

fn canonical_json(value: &impl Serialize) -> Result<Vec<u8>> {
    let mut value =
        serde_json::to_value(value).map_err(|error| format!("serialize JSON: {error}"))?;
    value.sort_all_objects();
    let mut value = serde_json::to_vec(&value).map_err(|error| format!("encode JSON: {error}"))?;
    value.push(b'\n');
    Ok(value)
}
