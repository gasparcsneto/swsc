//! Local SCES v1 writer and verifier. Transfers operate on its immutable files.

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::env;
use std::fmt::Display;
use std::fs::{self, DirBuilder, File, Metadata, OpenOptions};
use std::io::{self, ErrorKind, Read, Write};
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};

const RAW_BLOCK: usize = 9 << 20;
const STORED_LIMIT: usize = 10 << 20;
const MANIFEST_LIMIT: usize = 8 << 20;
const MAX_SEGMENTS: usize = 32_768;
const VERSION: u32 = 1;
const CODEC: &str = "zstd-l1";

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    schema_version: u32,
    codec: String,
    raw_sha256: String,
    raw_bytes: u64,
    segments: Vec<Segment>,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Segment {
    index: usize,
    raw_sha256: String,
    raw_bytes: usize,
    stored_sha256: String,
    stored_bytes: usize,
}

fn invalid(message: impl Display) -> io::Error {
    io::Error::new(ErrorKind::InvalidData, message.to_string())
}

fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn valid_sha(digest: &str) -> bool {
    digest.len() == 64
        && digest
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn validate_manifest(manifest: &Manifest, expected: &str) -> io::Result<()> {
    if manifest.schema_version != VERSION || manifest.codec != CODEC {
        return Err(invalid("unsupported SCES manifest version or codec"));
    }
    if !valid_sha(expected) || manifest.raw_sha256 != expected {
        return Err(invalid("manifest does not bind the requested SHA-256"));
    }
    if manifest.raw_bytes > RAW_BLOCK as u64 * MAX_SEGMENTS as u64
        || manifest.segments.len() as u64 != manifest.raw_bytes.div_ceil(RAW_BLOCK as u64)
    {
        return Err(invalid("invalid SCES manifest size or segment count"));
    }
    let mut remaining = manifest.raw_bytes;
    for (index, segment) in manifest.segments.iter().enumerate() {
        let size = remaining.min(RAW_BLOCK as u64);
        if segment.index != index
            || segment.raw_bytes as u64 != size
            || segment.stored_bytes == 0
            || segment.stored_bytes > STORED_LIMIT
            || !valid_sha(&segment.raw_sha256)
            || !valid_sha(&segment.stored_sha256)
        {
            return Err(invalid(format!("invalid SCES segment at position {index}")));
        }
        remaining -= size;
    }
    Ok(())
}

fn parent(path: &Path) -> &Path {
    path.parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."))
}

fn require_dir(path: &Path) -> io::Result<()> {
    if fs::symlink_metadata(path)?.is_dir() {
        Ok(())
    } else {
        Err(invalid(format!("expected directory: {}", path.display())))
    }
}

fn dir_sync(path: &Path) -> io::Result<()> {
    File::open(path)?.sync_all()
}

fn create_private_dir(path: &Path) -> io::Result<()> {
    if let Err(error) = require_dir(path) {
        if error.kind() != ErrorKind::NotFound {
            return Err(error);
        }
        DirBuilder::new().recursive(true).mode(0o700).create(path)?;
        require_dir(path)?;
        dir_sync(parent(path))?;
    }
    Ok(())
}

fn unchanged(a: &Metadata, b: &Metadata) -> bool {
    a.is_file()
        && b.is_file()
        && (
            a.dev(),
            a.ino(),
            a.len(),
            a.mtime(),
            a.mtime_nsec(),
            a.ctime(),
            a.ctime_nsec(),
        ) == (
            b.dev(),
            b.ino(),
            b.len(),
            b.mtime(),
            b.mtime_nsec(),
            b.ctime(),
            b.ctime_nsec(),
        )
}

fn open_regular(path: &Path) -> io::Result<(File, Metadata)> {
    let path_meta = fs::symlink_metadata(path)?;
    if !path_meta.is_file() {
        return Err(invalid(format!(
            "expected a regular file: {}",
            path.display()
        )));
    }
    let file = File::open(path)?;
    let actual = file.metadata()?;
    if !unchanged(&path_meta, &actual) {
        return Err(invalid(format!(
            "file changed before opening: {}",
            path.display()
        )));
    }
    Ok((file, actual))
}

fn require_unchanged(file: &File, path: &Path, before: &Metadata) -> io::Result<()> {
    if !unchanged(before, &file.metadata()?) || !unchanged(before, &fs::symlink_metadata(path)?) {
        return Err(invalid(format!(
            "file changed while reading: {}",
            path.display()
        )));
    }
    Ok(())
}

fn read_bounded(path: &Path, cap: usize) -> io::Result<Vec<u8>> {
    let (mut reader, before) = open_regular(path)?;
    if before.len() > cap as u64 {
        return Err(invalid(format!(
            "file exceeds its size bound: {}",
            path.display()
        )));
    }
    let mut data = Vec::with_capacity(before.len() as usize);
    Read::by_ref(&mut reader)
        .take(cap as u64 + 1)
        .read_to_end(&mut data)?;
    require_unchanged(&reader, path, &before)?;
    if data.len() as u64 != before.len() || data.len() > cap {
        return Err(invalid(format!(
            "wrong local file length: {}",
            path.display()
        )));
    }
    Ok(data)
}

fn read_manifest(path: &Path, expected: &str) -> io::Result<Manifest> {
    let data = read_bounded(path, MANIFEST_LIMIT)?;
    let manifest: Manifest = serde_json::from_slice(&data).map_err(invalid)?;
    validate_manifest(&manifest, expected)?;
    Ok(manifest)
}

fn check_space(directory: &Path, need: u64) -> io::Result<()> {
    let output = Command::new("df")
        .args(["-B1", "--output=avail", "--"])
        .arg(directory)
        .env("LC_ALL", "C")
        .output()?;
    let available = std::str::from_utf8(&output.stdout)
        .ok()
        .and_then(|text| text.lines().nth(1))
        .and_then(|line| line.trim().parse::<u64>().ok());
    if !output.status.success() || available.is_none() {
        return Err(io::Error::other("cannot measure available storage bytes"));
    }
    if available.is_some_and(|bytes| bytes < need) {
        return Err(io::Error::new(
            ErrorKind::StorageFull,
            format!("insufficient free staging space for {need} bytes"),
        ));
    }
    Ok(())
}

fn zstd(input: &[u8], arguments: &[&str], max_output: usize) -> io::Result<Vec<u8>> {
    let mut child = Command::new("zstd")
        .args(arguments)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let mut stdin = child.stdin.take().expect("piped stdin");
    let stdout = child.stdout.take().expect("piped stdout");
    let mut data = Vec::new();

    let (reading, sending) = std::thread::scope(|scope| {
        let send = scope.spawn(move || stdin.write_all(input));
        let reading = stdout.take(max_output as u64 + 1).read_to_end(&mut data);
        if reading.is_err() || data.len() > max_output {
            let _ = child.kill();
        }
        let sending = send
            .join()
            .map_err(|_| io::Error::other("Zstandard input worker failed"))
            .and_then(|result| result);
        (reading, sending)
    });
    let status = child.wait()?;
    reading?;
    if data.len() > max_output {
        return Err(invalid("Zstandard output exceeds the segment bound"));
    }
    if !status.success() {
        return Err(invalid(format!("Zstandard rejected the segment: {status}")));
    }
    sending?;
    Ok(data)
}

static NEXT_TEMP: AtomicU64 = AtomicU64::new(0);

struct Temporary(PathBuf);

impl Drop for Temporary {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

fn temporary(dir: &Path) -> io::Result<(Temporary, File)> {
    loop {
        let name = format!(
            ".sces-{}-{}.tmp",
            std::process::id(),
            NEXT_TEMP.fetch_add(1, Ordering::Relaxed),
        );
        let path = dir.join(name);
        match OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&path)
        {
            Ok(file) => return Ok((Temporary(path), file)),
            Err(error) if error.kind() == ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(error),
        }
    }
}

fn publish_file(
    temporary: &Temporary,
    target: &Path,
    verify_existing: impl FnOnce() -> io::Result<()>,
) -> io::Result<()> {
    match fs::hard_link(&temporary.0, target) {
        Ok(()) => (),
        Err(error) if error.kind() == ErrorKind::AlreadyExists => verify_existing()?,
        Err(error) => return Err(error),
    }
    dir_sync(parent(target))
}

fn publish_bytes(target: &Path, bytes: &[u8]) -> io::Result<()> {
    let verify_existing = || {
        if read_bounded(target, bytes.len())? != bytes {
            return Err(invalid(format!(
                "refusing to replace: {}",
                target.display()
            )));
        }
        Ok(())
    };
    match fs::symlink_metadata(target) {
        Ok(_) => {
            verify_existing()?;
            return dir_sync(parent(target));
        }
        Err(error) if error.kind() == ErrorKind::NotFound => (),
        Err(error) => return Err(error),
    }
    check_space(parent(target), bytes.len() as u64)?;
    let (staging, mut file) = temporary(parent(target))?;
    file.write_all(bytes)?;
    file.sync_all()?;
    publish_file(&staging, target, verify_existing)
}

fn manifest_bytes(manifest: &Manifest) -> io::Result<Vec<u8>> {
    let mut bytes = serde_json::to_vec(manifest).map_err(invalid)?;
    bytes.push(b'\n');
    if bytes.len() > MANIFEST_LIMIT {
        return Err(invalid("SCES manifest exceeds its size bound"));
    }
    Ok(bytes)
}

fn pack(store: &Path, source: &Path) -> io::Result<String> {
    let (mut reader, before) = open_regular(source)?;
    if before.len() > RAW_BLOCK as u64 * MAX_SEGMENTS as u64 {
        return Err(invalid("source exceeds the maximum SCES artifact size"));
    }
    create_private_dir(store)?;
    for part in ["objects", "drafts", "manifests"] {
        create_private_dir(&store.join(part))?;
    }
    let mut overall = Sha256::new();
    let mut segments = Vec::new();
    let mut remaining = before.len();
    let mut buffer = vec![0; before.len().min(RAW_BLOCK as u64) as usize];
    while remaining != 0 {
        let count = remaining.min(RAW_BLOCK as u64) as usize;
        let data = &mut buffer[..count];
        reader.read_exact(data)?;
        overall.update(&*data);
        let stored = zstd(
            data,
            &["-q", "-1", "--single-thread", "--check", "-c"],
            STORED_LIMIT,
        )?;
        let stored_sha256 = sha(&stored);
        publish_bytes(
            &store.join("objects").join(format!("{stored_sha256}.zst")),
            &stored,
        )?;
        segments.push(Segment {
            index: segments.len(),
            raw_sha256: sha(data),
            raw_bytes: count,
            stored_sha256,
            stored_bytes: stored.len(),
        });
        remaining -= count as u64;
    }
    require_unchanged(&reader, source, &before)?;
    let digest = format!("{:x}", overall.finalize());
    let manifest = Manifest {
        schema_version: VERSION,
        codec: CODEC.to_owned(),
        raw_sha256: digest.clone(),
        raw_bytes: before.len(),
        segments,
    };
    publish_bytes(
        &store.join("drafts").join(format!("{digest}.json")),
        &manifest_bytes(&manifest)?,
    )?;
    Ok(digest)
}

fn verify_objects(store: &Path, manifest: &Manifest, mut target: impl Write) -> io::Result<()> {
    require_dir(&store.join("objects"))?;
    let mut full = Sha256::new();
    for entry in &manifest.segments {
        let path = store
            .join("objects")
            .join(format!("{}.zst", entry.stored_sha256));
        let stored = read_bounded(&path, entry.stored_bytes).map_err(|error| {
            io::Error::new(
                error.kind(),
                format!("SCES segment {}: {error}", entry.index),
            )
        })?;
        if stored.len() != entry.stored_bytes || sha(&stored) != entry.stored_sha256 {
            return Err(invalid(format!(
                "stored SHA-256 or length differs for segment {}",
                entry.index
            )));
        }
        let raw = zstd(
            &stored,
            &["-q", "-d", "--check", "-M32MiB", "-c"],
            entry.raw_bytes,
        )?;
        if raw.len() != entry.raw_bytes || sha(&raw) != entry.raw_sha256 {
            return Err(invalid(format!(
                "raw SHA-256 or length differs for segment {}",
                entry.index
            )));
        }
        full.update(&raw);
        target.write_all(&raw)?;
    }
    if format!("{:x}", full.finalize()) != manifest.raw_sha256 {
        return Err(invalid("full artifact SHA-256 differs from the manifest"));
    }
    target.flush()
}

fn final_manifest(store: &Path, digest: &str) -> io::Result<Manifest> {
    require_dir(store)?;
    require_dir(&store.join("manifests"))?;
    read_manifest(
        &store.join("manifests").join(format!("{digest}.json")),
        digest,
    )
}

fn publish(store: &Path, digest: &str) -> io::Result<()> {
    require_dir(store)?;
    let drafts = store.join("drafts");
    let manifest = match require_dir(&drafts)
        .and_then(|()| read_manifest(&drafts.join(format!("{digest}.json")), digest))
    {
        Ok(draft) => draft,
        Err(error) if error.kind() == ErrorKind::NotFound => {
            verify_objects(store, &final_manifest(store, digest)?, io::sink())?;
            return dir_sync(&store.join("manifests"));
        }
        Err(error) => return Err(error),
    };
    verify_objects(store, &manifest, io::sink())?;
    let final_dir = store.join("manifests");
    require_dir(&final_dir)?;
    publish_bytes(
        &final_dir.join(format!("{digest}.json")),
        &manifest_bytes(&manifest)?,
    )
}

fn verify_output(output: &Path, manifest: &Manifest) -> io::Result<()> {
    let (mut existing, before) = open_regular(output)?;
    let mut hasher = Sha256::new();
    if before.len() == manifest.raw_bytes {
        io::copy(&mut existing, &mut hasher)?;
        require_unchanged(&existing, output, &before)?;
    }
    if before.len() != manifest.raw_bytes
        || format!("{:x}", hasher.finalize()) != manifest.raw_sha256
    {
        return Err(invalid(format!(
            "refusing to replace: {}",
            output.display()
        )));
    }
    Ok(())
}

fn restore_file(store: &Path, manifest: &Manifest, output: &Path) -> io::Result<()> {
    let dir = parent(output);
    require_dir(dir)?;
    let check_existing = || verify_output(output, manifest);
    match fs::symlink_metadata(output) {
        Ok(_) => {
            check_existing()?;
            verify_objects(store, manifest, io::sink())?;
            return dir_sync(dir);
        }
        Err(error) if error.kind() == ErrorKind::NotFound => (),
        Err(error) => return Err(error),
    }
    check_space(dir, manifest.raw_bytes)?;
    let (staging, mut file) = temporary(dir)?;
    verify_objects(store, manifest, &mut file)?;
    file.sync_all()?;
    publish_file(&staging, output, check_existing)
}

fn run() -> io::Result<()> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    if let [command, store, source] = args.as_slice() {
        if command == "pack" {
            let digest = pack(Path::new(store), Path::new(source))?;
            return writeln!(io::stdout().lock(), "{digest}");
        }
    }
    if let [command, store, digest, rest @ ..] = args.as_slice() {
        let digest = digest.to_str().filter(|digest| valid_sha(digest));
        if let Some(digest) = digest {
            let store = Path::new(store);
            match (command.to_str(), rest) {
                (Some("publish"), []) => return publish(store, digest),
                (Some("verify"), []) => {
                    return verify_objects(store, &final_manifest(store, digest)?, io::sink())
                }
                (Some("restore"), [destination]) => {
                    let manifest = final_manifest(store, digest)?;
                    return if destination == "-" {
                        verify_objects(store, &manifest, io::stdout().lock())
                    } else {
                        restore_file(store, &manifest, Path::new(destination))
                    };
                }
                _ => (),
            }
        }
    }
    Err(io::Error::new(
        ErrorKind::InvalidInput,
        "usage: sces pack STORE SOURCE | sces publish STORE SHA256 | sces verify STORE SHA256 | sces restore STORE SHA256 DEST",
    ))
}

fn main() -> ExitCode {
    if let Err(error) = run() {
        eprintln!("sces: {error}");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Fixture(PathBuf);

    impl Fixture {
        fn new() -> Self {
            loop {
                let candidate = env::temp_dir().join(format!(
                    "swsc-sces-test-{}-{}",
                    std::process::id(),
                    NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
                ));
                match DirBuilder::new().mode(0o700).create(&candidate) {
                    Ok(()) => return Self(candidate),
                    Err(error) if error.kind() == ErrorKind::AlreadyExists => continue,
                    Err(error) => panic!("create fixture: {error}"),
                }
            }
        }
    }

    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn ordered_manifest_roundtrip_and_content_deduplication() {
        let fixture = Fixture::new();
        let source = fixture.0.join("source");
        let mut file = File::create(&source).unwrap();
        file.set_len(2 * RAW_BLOCK as u64).unwrap();
        io::Seek::seek(&mut file, io::SeekFrom::End(0)).unwrap();
        file.write_all(b"tail").unwrap();
        drop(file);

        let store = fixture.0.join("store");
        let digest = pack(&store, &source).unwrap();
        let draft_path = store.join("drafts").join(format!("{digest}.json"));
        let draft_bytes = fs::read(&draft_path).unwrap();
        let draft = read_manifest(&draft_path, &digest).unwrap();
        assert_eq!(draft.segments.len(), 3);
        assert_ne!(draft.segments[0].index, draft.segments[1].index);
        assert_eq!(
            draft.segments[0].stored_sha256,
            draft.segments[1].stored_sha256
        );
        assert_eq!(fs::read_dir(store.join("objects")).unwrap().count(), 2);
        assert!(final_manifest(&store, &digest).is_err());
        assert_eq!(pack(&store, &source).unwrap(), digest);
        assert_eq!(fs::read(&draft_path).unwrap(), draft_bytes);

        publish(&store, &digest).unwrap();
        publish(&store, &digest).unwrap();
        assert_eq!(
            fs::read(store.join("manifests").join(format!("{digest}.json"))).unwrap(),
            draft_bytes
        );
        let manifest = final_manifest(&store, &digest).unwrap();
        let output = fixture.0.join("output");
        restore_file(&store, &manifest, &output).unwrap();
        assert_eq!(fs::read(&output).unwrap(), fs::read(&source).unwrap());
        let conflict = fixture.0.join("conflict");
        fs::write(&conflict, b"other contents").unwrap();
        assert!(restore_file(&store, &manifest, &conflict).is_err());
        assert_eq!(fs::read(&conflict).unwrap(), b"other contents");
    }

    #[test]
    fn publication_and_restore_reject_missing_and_corrupt_segments() {
        let fixture = Fixture::new();
        let source = fixture.0.join("source");
        fs::write(&source, b"evidence").unwrap();
        let store = fixture.0.join("store");
        let digest = pack(&store, &source).unwrap();
        let draft = read_manifest(
            &store.join("drafts").join(format!("{digest}.json")),
            &digest,
        )
        .unwrap();
        let segment = &draft.segments[0];
        let object = store
            .join("objects")
            .join(format!("{}.zst", segment.stored_sha256));
        let saved = fixture.0.join("saved-object");
        fs::rename(&object, &saved).unwrap();
        assert!(publish(&store, &digest).is_err());
        assert!(final_manifest(&store, &digest).is_err());
        fs::write(&object, vec![0; segment.stored_bytes]).unwrap();
        assert!(publish(&store, &digest).is_err());
        assert!(final_manifest(&store, &digest).is_err());
        fs::rename(&saved, &object).unwrap();
        publish(&store, &digest).unwrap();

        let manifest = final_manifest(&store, &digest).unwrap();
        let output = fixture.0.join("output");
        fs::write(&object, vec![0; segment.stored_bytes]).unwrap();
        assert!(verify_objects(&store, &manifest, io::sink()).is_err());
        assert!(restore_file(&store, &manifest, &output).is_err());
        assert!(!output.exists());
        assert_eq!(fs::read(&source).unwrap(), b"evidence");
    }

    #[test]
    fn invalid_segment_order_duplicate_index_and_resource_bounds() {
        let digest = sha(b"digest");
        let entry = |index, raw_bytes| Segment {
            index,
            raw_sha256: digest.clone(),
            raw_bytes,
            stored_sha256: digest.clone(),
            stored_bytes: 1,
        };
        let mut manifest = Manifest {
            schema_version: VERSION,
            codec: CODEC.to_owned(),
            raw_sha256: digest.clone(),
            raw_bytes: RAW_BLOCK as u64 + 1,
            segments: vec![entry(0, RAW_BLOCK), entry(1, 1)],
        };
        validate_manifest(&manifest, &digest).unwrap();
        manifest.segments.swap(0, 1);
        assert!(validate_manifest(&manifest, &digest).is_err());
        manifest.segments.swap(0, 1);
        manifest.segments[1].index = 0;
        assert!(validate_manifest(&manifest, &digest).is_err());
        manifest.segments[1].index = 1;
        manifest.segments[1].stored_bytes = STORED_LIMIT + 1;
        assert!(validate_manifest(&manifest, &digest).is_err());
        manifest.raw_bytes = u64::MAX;
        assert!(validate_manifest(&manifest, &digest).is_err());

        let compressed = zstd(&[0; 1024], &["-q", "-1", "-c"], 1024).unwrap();
        assert!(zstd(&compressed, &["-q", "-d", "-c"], 16).is_err());
    }

    #[test]
    fn empty_artifact_roundtrip() {
        let fixture = Fixture::new();
        let source = fixture.0.join("empty");
        File::create(&source).unwrap();
        let store = fixture.0.join("store");
        let digest = pack(&store, &source).unwrap();
        assert_eq!(digest, sha(b""));
        publish(&store, &digest).unwrap();
        let manifest = final_manifest(&store, &digest).unwrap();
        assert!(manifest.segments.is_empty());
        let output = fixture.0.join("output");
        restore_file(&store, &manifest, &output).unwrap();
        assert_eq!(fs::metadata(output).unwrap().len(), 0);
    }
}
