use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};

use serde::Serialize;
use sha2::{Digest, Sha256};

use crate::{canonical_json, Budgets, Result, ValidatedScenario, SCHEMA_VERSION};

pub const TOOLCHAIN: &str = "1.85.1";

#[derive(Serialize)]
struct Manifest<'a, T> {
    schema_version: u64,
    commit: &'a str,
    toolchain: &'a str,
    scenario_sha256: String,
    scenario: &'a T,
    budgets: &'a Budgets,
}

/// Publish a versioned reproduction manifest in a single same-directory rename.
/// All fallible validation, serialization and writing precede the rename.
pub fn publish_manifest(scenario: &ValidatedScenario, commit: &str, output: &Path) -> Result<()> {
    validate_commit(commit)?;
    let scenario_bytes = scenario.canonical_json()?;
    let manifest = Manifest {
        schema_version: SCHEMA_VERSION,
        commit,
        toolchain: TOOLCHAIN,
        scenario_sha256: format!("{:x}", Sha256::digest(&scenario_bytes)),
        scenario: scenario.manifest_scenario(),
        budgets: scenario.budgets(),
    };
    let contents = canonical_json(&manifest)?;
    write_atomic_with(output, |file| {
        file.write_all(&contents).map_err(|error| error.to_string())
    })
}

pub(crate) fn validate_commit(commit: &str) -> Result<()> {
    if commit.len() != 40
        || !commit
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    {
        return Err("commit: expected a lowercase 40-digit hexadecimal Git SHA".into());
    }
    Ok(())
}

pub(crate) fn write_atomic_with<T>(
    output: &Path,
    write: impl FnOnce(&mut File) -> Result<T>,
) -> Result<T> {
    atomic_with(output, false, write)
}

pub(crate) fn write_private_atomic_with<T>(
    output: &Path,
    write: impl FnOnce(&mut File) -> Result<T>,
) -> Result<T> {
    atomic_with(output, true, write)
}

fn atomic_with<T>(
    output: &Path,
    private: bool,
    write: impl FnOnce(&mut File) -> Result<T>,
) -> Result<T> {
    let contextual = |error: io::Error| format!("{}: {error}", output.display());
    let directory = output
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let (mut temporary, mut file) =
        Temporary::create(directory, output, private).map_err(contextual)?;
    let value = write(&mut file)?;
    file.sync_all().map_err(contextual)?;
    drop(file);
    fs::rename(&temporary.path, output).map_err(contextual)?;
    temporary.published = true;
    Ok(value)
}

struct Temporary {
    path: PathBuf,
    published: bool,
}

impl Temporary {
    fn create(directory: &Path, output: &Path, private: bool) -> io::Result<(Self, File)> {
        let mut options = OpenOptions::new();
        options.write(true).create_new(true);
        if private {
            #[cfg(unix)]
            {
                use std::os::unix::fs::OpenOptionsExt;
                options.mode(0o600);
            }
            #[cfg(not(unix))]
            return Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "private HSF output staging requires Unix file permissions",
            ));
        }
        for attempt in 0..128_u32 {
            let path = directory.join(format!(".swsc-{}-{attempt}.tmp", std::process::id()));
            if path.file_name() == output.file_name() {
                continue;
            }
            match options.open(&path) {
                Ok(file) => {
                    return Ok((
                        Self {
                            path,
                            published: false,
                        },
                        file,
                    ));
                }
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
                Err(error) => return Err(error),
            }
        }
        Err(io::Error::new(
            io::ErrorKind::AlreadyExists,
            "no free temporary filename",
        ))
    }
}

impl Drop for Temporary {
    fn drop(&mut self) {
        if !self.published {
            let _ = fs::remove_file(&self.path);
        }
    }
}
