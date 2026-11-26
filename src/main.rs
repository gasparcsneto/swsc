use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use swsc::{publish_manifest, read_scenario, Result};

const USAGE: &str = "Usage:\n  swsc validate --scenario PATH\n  swsc publish --scenario PATH --output PATH --commit SHA40\n  swsc stream --scenario PATH --trace PATH --trace-sha256 SHA64 --output PATH --commit SHA40\n  swsc hsf-stream --scenario PATH --policy PATH --trace PATH --trace-sha256 SHA64 --output PATH --commit SHA40";

fn main() -> ExitCode {
    if let Err(error) = run() {
        eprintln!("swsc: {error}");
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}

fn run() -> Result<()> {
    let mut args = std::env::args_os().skip(1);
    let command = args.next();
    let command = match command.as_deref().and_then(|word| word.to_str()) {
        Some("validate") => Command::Validate,
        Some("publish") => Command::Publish,
        Some("stream") => Command::Stream,
        Some("hsf-stream") => Command::HsfStream,
        Some("--help" | "-h") if args.next().is_none() => {
            println!("{USAGE}");
            return Ok(());
        }
        _ => return Err(USAGE.into()),
    };
    let mut scenario = None;
    let mut output = None;
    let mut commit = None;
    let mut trace = None;
    let mut trace_hash = None;
    let mut policy = None;
    while let Some(flag) = args.next() {
        let destination = match flag.to_str() {
            Some("--scenario") => &mut scenario,
            Some("--output") if command != Command::Validate => &mut output,
            Some("--commit") if command != Command::Validate => &mut commit,
            Some("--trace") if command.streams() => &mut trace,
            Some("--trace-sha256") if command.streams() => &mut trace_hash,
            Some("--policy") if command == Command::HsfStream => &mut policy,
            _ => {
                return Err(format!(
                    "unknown option {}\n{USAGE}",
                    flag.to_string_lossy()
                ))
            }
        };
        let value = args
            .next()
            .ok_or_else(|| format!("missing value for {}", flag.to_string_lossy()))?;
        if destination.replace(value).is_some() {
            return Err(format!("duplicate option {}", flag.to_string_lossy()));
        }
    }

    let scenario_path = PathBuf::from(required(scenario, "--scenario")?);
    let scenario = read_scenario(&scenario_path)?;
    if command == Command::Validate {
        return Ok(());
    }
    let output = required(output, "--output")?;
    let commit = required(commit, "--commit")?;
    let commit = commit.to_str().ok_or("commit: expected UTF-8")?;
    let output = Path::new(&output);
    if command == Command::Publish {
        return publish_manifest(&scenario, commit, output);
    }
    if output == scenario_path
        || std::fs::canonicalize(output)
            .ok()
            .zip(std::fs::canonicalize(&scenario_path).ok())
            .is_some_and(|(output, scenario)| output == scenario)
    {
        return Err("stream output must differ from its input scenario".into());
    }
    let trace = required(trace, "--trace")?;
    let trace_hash = required(trace_hash, "--trace-sha256")?;
    let trace_hash = trace_hash.to_str().ok_or("trace-sha256: expected UTF-8")?;
    if command == Command::HsfStream {
        let policy = required(policy, "--policy")?;
        return swsc::hsf_stream::publish_hsf_run(
            &scenario,
            Path::new(&policy),
            Path::new(&trace),
            trace_hash,
            output,
            commit,
        )
        .map(|_| ());
    }
    swsc::stream::publish_run(&scenario, Path::new(&trace), trace_hash, output, commit).map(|_| ())
}

#[derive(PartialEq, Eq)]
enum Command {
    Validate,
    Publish,
    Stream,
    HsfStream,
}

impl Command {
    fn streams(&self) -> bool {
        matches!(self, Self::Stream | Self::HsfStream)
    }
}

fn required(value: Option<OsString>, flag: &str) -> Result<OsString> {
    value.ok_or_else(|| format!("missing option {flag}\n{USAGE}"))
}
