use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use swsc::{publish_manifest, read_scenario, Result};

const USAGE: &str = "Usage:\n  swsc validate --scenario PATH\n  swsc publish --scenario PATH --output PATH --commit SHA40";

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
    let publish = match command.as_deref().and_then(|word| word.to_str()) {
        Some("validate") => false,
        Some("publish") => true,
        Some("--help" | "-h") if args.next().is_none() => {
            println!("{USAGE}");
            return Ok(());
        }
        _ => return Err(USAGE.into()),
    };
    let mut scenario = None;
    let mut output = None;
    let mut commit = None;
    while let Some(flag) = args.next() {
        let destination = match flag.to_str() {
            Some("--scenario") => &mut scenario,
            Some("--output") if publish => &mut output,
            Some("--commit") if publish => &mut commit,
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
    if publish {
        let output = required(output, "--output")?;
        let commit = required(commit, "--commit")?;
        let commit = commit.to_str().ok_or("commit: expected UTF-8")?;
        publish_manifest(&scenario, commit, Path::new(&output))?;
    }
    Ok(())
}

fn required(value: Option<OsString>, flag: &str) -> Result<OsString> {
    value.ok_or_else(|| format!("missing option {flag}\n{USAGE}"))
}
