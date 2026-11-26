//! Pinned HSF traces, bounded replay lookup, and atomic result publication.

use std::collections::BTreeMap;
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufRead, BufReader, BufWriter, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::artifact::{validate_commit, write_private_atomic_with};
use crate::engine::{
    self, Commit, ControlEvent, Event, HsfConfig, HsfStreamOffer, HsfStreamOrigin,
    HsfStreamingInput, MemoryObject, MemoryOperation, PacketState, StreamSink, StreamSummary,
    RESPONSE_ID_BASE,
};
use crate::routing::{RoutePlanner, UnroutedOffer};
use crate::stream::{StreamConfig, TraceLimits};
use crate::{Result, ValidatedScenario, MAX_SCENARIO_BYTES};

pub const HSF_TRACE_SCHEMA_VERSION: u64 = 2;
const POLICY_SCHEMA_VERSION: u64 = 1;
const LINE_LIMIT: usize = 1024;
const IO_BUFFER_BYTES: usize = 64 * 1024;
const INDEX_ENTRY_BYTES: u64 = 16;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PolicyFile {
    schema_version: u64,
    objects: Vec<MemoryObject>,
    hsf: HsfConfig,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct TraceHeader {
    record: String,
    schema_version: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct OriginalRow {
    id: u64,
    cycle: u64,
    ingress: u64,
    destination: u64,
    bytes: u64,
    operation: MemoryOperation,
    response_bytes: Option<u64>,
    #[serde(rename = "source")]
    _claimed_source: Option<u64>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ReplayRow {
    id: u64,
    cycle: u64,
    replay_of: u64,
}

#[derive(Deserialize)]
#[serde(untagged)]
enum TraceRow {
    Original(OriginalRow),
    Replay(ReplayRow),
}

#[derive(Serialize)]
struct ResponseOffer {
    cycle: u64,
    source: u64,
    destination: u64,
    bytes: u64,
}

#[derive(Serialize)]
#[serde(tag = "record", rename_all = "snake_case")]
enum OutputRow<'a> {
    Header {
        schema_version: u64,
        commit: &'a str,
        scenario_sha256: &'a str,
        policy_sha256: &'a str,
        trace_sha256: &'a str,
    },
    Event {
        event: Event,
    },
    Terminal {
        packet: u64,
        state: PacketState,
    },
    Control {
        control: ControlEvent,
    },
    Commit {
        commit: Commit,
    },
    Confirmation {
        request_id: u64,
        cycle: u64,
    },
    Response {
        request_id: u64,
        packet: u64,
        offer: ResponseOffer,
    },
    Footer {
        #[serde(flatten)]
        summary: StreamSummary,
    },
}

/// Simulate a pinned HSF trace using a trusted, bounded policy sidecar.
/// Only the successful, hash-checked execution publishes a result.
pub fn publish_hsf_run(
    scenario: &ValidatedScenario,
    policy_path: &Path,
    trace_path: &Path,
    trace_sha256: &str,
    output: &Path,
    commit: &str,
) -> Result<StreamSummary> {
    validate_commit(commit)?;
    if trace_sha256.len() != 64
        || !trace_sha256
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    {
        return Err("trace-sha256: expected 64 lowercase hexadecimal digits".into());
    }
    reject_alias(output, trace_path, "trace")?;
    reject_alias(output, policy_path, "policy")?;
    let (policy, policy_sha256) = read_policy(policy_path)?;
    let mut trace =
        File::open(trace_path).map_err(|error| format!("{}: {error}", trace_path.display()))?;
    publish_from(
        scenario,
        &policy,
        &policy_sha256,
        &mut trace,
        trace_sha256,
        output,
        commit,
    )
}

fn reject_alias(output: &Path, input: &Path, name: &str) -> Result<()> {
    if output == input
        || fs::canonicalize(output)
            .ok()
            .zip(fs::canonicalize(input).ok())
            .is_some_and(|(output, input)| output == input)
    {
        return Err(format!(
            "HSF stream output must differ from its input {name}"
        ));
    }
    Ok(())
}

fn read_policy(path: &Path) -> Result<(PolicyFile, String)> {
    let contextual = |error: io::Error| format!("{}: {error}", path.display());
    let mut raw = Vec::new();
    File::open(path)
        .map_err(contextual)?
        .take((MAX_SCENARIO_BYTES + 1) as u64)
        .read_to_end(&mut raw)
        .map_err(contextual)?;
    if raw.len() > MAX_SCENARIO_BYTES {
        return Err(format!(
            "{}: HSF policy exceeds {MAX_SCENARIO_BYTES} bytes",
            path.display()
        ));
    }
    let policy: PolicyFile =
        serde_json::from_slice(&raw).map_err(|error| format!("{}: {error}", path.display()))?;
    if policy.schema_version != POLICY_SCHEMA_VERSION {
        return Err("HSF policy: expected schema_version 1".into());
    }
    Ok((policy, format!("{:x}", Sha256::digest(&raw))))
}

fn publish_from(
    scenario: &ValidatedScenario,
    policy: &PolicyFile,
    policy_sha256: &str,
    source: &mut (impl Read + Seek),
    trace_sha256: &str,
    output: &Path,
    commit: &str,
) -> Result<StreamSummary> {
    let StreamConfig {
        engine: config,
        mode,
        failed_tiles,
        limits,
    } = scenario.streaming_config()?;
    let prepared = engine::prepare_hsf_stream(&config, &policy.objects, &policy.hsf)?;
    let planner = RoutePlanner::new(&config, mode, &failed_tiles)?;
    planner.verify_dependencies_with_responses(policy.hsf.response_slots.is_some())?;
    let mut routes = planner.route_builder()?;
    let mut sources = BTreeMap::new();
    for context in &policy.hsf.contexts {
        if sources.insert(context.id, context.source).is_some() {
            return Err("HSF policy: duplicate ingress identifier".into());
        }
    }
    let mut originals = OriginalSpool::new(output)?;
    let preflight = {
        let mut reader = HsfTrace::new(
            BufReader::with_capacity(IO_BUFFER_BYTES, &mut *source),
            limits,
            &sources,
            &mut originals,
            true,
        )?;
        while let Some(offer) = reader.next_offer()? {
            routes.plan(offer.offer.source, offer.offer.destination)?;
            if offer.response_bytes.is_some() {
                if policy.hsf.response_slots.is_none() {
                    return Err("HSF trace asks for a response while responses are disabled".into());
                }
                routes.plan(offer.offer.destination, offer.offer.source)?;
            }
        }
        reader.checked_digest(trace_sha256)?
    };
    let routes = routes.finish();
    let config = planner.execution_config(&config);
    source
        .seek(SeekFrom::Start(0))
        .map_err(|error| format!("HSF trace rewind: {error}"))?;
    let mut stamps = PrivateFile::create(output, "stamps")?;
    let scenario_sha256 = format!("{:x}", Sha256::digest(scenario.canonical_json()?));
    write_private_atomic_with(output, |staged| {
        let mut writer = JsonLines(BufWriter::with_capacity(IO_BUFFER_BYTES, staged));
        let mut reader = HsfTrace::new(
            BufReader::with_capacity(IO_BUFFER_BYTES, &mut *source),
            limits,
            &sources,
            &mut originals,
            false,
        )?;
        writer.write(OutputRow::Header {
            schema_version: HSF_TRACE_SCHEMA_VERSION,
            commit,
            scenario_sha256: &scenario_sha256,
            policy_sha256,
            trace_sha256,
        })?;
        let summary = engine::run_hsf_stream(
            &config,
            &routes,
            &mut reader,
            &mut writer,
            HsfStreamingInput {
                prepared,
                stamps: stamps.file(),
            },
        )?;
        if reader.checked_digest(trace_sha256)? != preflight
            || summary
                .request_counts
                .is_none_or(|counts| counts.offered != preflight)
        {
            return Err("HSF trace differs from preflight: request count differs".into());
        }
        writer.write(OutputRow::Footer { summary })?;
        writer
            .0
            .flush()
            .map_err(|error| format!("HSF output flush: {error}"))?;
        Ok(summary)
    })
}

struct JsonLines<W>(W);

impl<W: Write> JsonLines<W> {
    fn write(&mut self, row: OutputRow<'_>) -> Result<()> {
        serde_json::to_writer(&mut self.0, &row)
            .map_err(|error| format!("HSF output record: {error}"))?;
        self.0
            .write_all(b"\n")
            .map_err(|error| format!("HSF output line: {error}"))
    }
}

impl<W: Write> StreamSink for JsonLines<W> {
    fn event(&mut self, event: Event) -> Result<()> {
        self.write(OutputRow::Event { event })
    }

    fn terminal(&mut self, packet: u64, state: PacketState) -> Result<()> {
        self.write(OutputRow::Terminal { packet, state })
    }

    fn control(&mut self, control: ControlEvent) -> Result<()> {
        self.write(OutputRow::Control { control })
    }

    fn commit(&mut self, commit: Commit) -> Result<()> {
        self.write(OutputRow::Commit { commit })
    }

    fn confirmation(&mut self, request_id: u64, cycle: u64) -> Result<()> {
        self.write(OutputRow::Confirmation { request_id, cycle })
    }

    fn response(&mut self, request_id: u64, offer: UnroutedOffer) -> Result<()> {
        let packet = RESPONSE_ID_BASE
            .checked_add(request_id)
            .ok_or("HSF response packet ID overflow")?;
        self.write(OutputRow::Response {
            request_id,
            packet,
            offer: ResponseOffer {
                cycle: offer.cycle,
                source: offer.source,
                destination: offer.destination,
                bytes: offer.bytes,
            },
        })
    }
}

struct HsfTrace<'a, R> {
    input: R,
    line: Vec<u8>,
    digest: Sha256,
    limits: TraceLimits,
    sources: &'a BTreeMap<u64, u64>,
    originals: &'a mut OriginalSpool,
    preflight: bool,
    next_id: u64,
    previous: Option<(u64, u64)>,
    eof: bool,
}

impl<'a, R: BufRead> HsfTrace<'a, R> {
    fn new(
        input: R,
        limits: TraceLimits,
        sources: &'a BTreeMap<u64, u64>,
        originals: &'a mut OriginalSpool,
        preflight: bool,
    ) -> Result<Self> {
        let mut reader = Self {
            input,
            line: Vec::with_capacity(LINE_LIMIT),
            digest: Sha256::new(),
            limits,
            sources,
            originals,
            preflight,
            next_id: 0,
            previous: None,
            eof: false,
        };
        if !reader.read_line()? {
            return Err("HSF trace: missing header".into());
        }
        let header: TraceHeader = serde_json::from_slice(&reader.line)
            .map_err(|error| format!("HSF trace header: {error}"))?;
        if header.record != "header" || header.schema_version != HSF_TRACE_SCHEMA_VERSION {
            return Err("HSF trace header: expected record header and schema_version 2".into());
        }
        Ok(reader)
    }

    fn next_offer(&mut self) -> Result<Option<HsfStreamOffer>> {
        if self.eof || !self.read_line()? {
            self.eof = true;
            return Ok(None);
        }
        let id = self.next_id;
        let contextual = |error: String| format!("HSF trace offer {id}: {error}");
        let row: TraceRow =
            serde_json::from_slice(&self.line).map_err(|error| contextual(error.to_string()))?;

        let (row_id, cycle, original, origin, original_line) = match row {
            TraceRow::Original(original) => (
                original.id,
                original.cycle,
                original,
                None,
                Some(self.line.as_slice()),
            ),
            TraceRow::Replay(replay) => {
                if replay.replay_of >= id {
                    return Err(contextual(
                        "replay must refer to an earlier original".into(),
                    ));
                }
                let original = self
                    .originals
                    .original(replay.replay_of)
                    .map_err(contextual)?;
                if replay.cycle <= original.cycle {
                    return Err(contextual(
                        "replay must occur after the original cycle".into(),
                    ));
                }
                let reference = usize::try_from(replay.replay_of)
                    .map_err(|_| contextual("replay ID does not fit index".into()))?;
                (replay.id, replay.cycle, original, Some(reference), None)
            }
        };

        if row_id != id || id >= self.limits.attempt_limit {
            return Err(contextual(
                "nonconsecutive ID or attempt limit exhausted".into(),
            ));
        }
        let source = *self
            .sources
            .get(&original.ingress)
            .ok_or_else(|| contextual("unknown trusted ingress".into()))?;
        let key = (cycle, source);
        if self.previous.is_some_and(|previous| key < previous) {
            return Err(contextual(
                "decreasing cycle or trusted source order".into(),
            ));
        }
        if cycle >= self.limits.duration {
            return Err(contextual("cycle outside offer duration".into()));
        }
        if source >= self.limits.tiles || original.destination >= self.limits.tiles {
            return Err(contextual(
                "trusted source or destination outside geometry".into(),
            ));
        }
        let valid_bytes = 1..=self.limits.max_packet_bytes;
        if !valid_bytes.contains(&original.bytes)
            || original
                .response_bytes
                .is_some_and(|bytes| !valid_bytes.contains(&bytes))
        {
            return Err(contextual(
                "request or response bytes outside scenario limits".into(),
            ));
        }
        if self.preflight {
            self.originals
                .record(id, original_line)
                .map_err(contextual)?;
        }
        self.next_id = id.checked_add(1).ok_or("HSF trace offer ID overflow")?;
        self.previous = Some(key);
        Ok(Some(HsfStreamOffer {
            offer: UnroutedOffer {
                cycle,
                source,
                destination: original.destination,
                bytes: original.bytes,
            },
            operation: original.operation,
            origin: origin.map_or(
                HsfStreamOrigin::Ingress(original.ingress),
                HsfStreamOrigin::Replay,
            ),
            response_bytes: original.response_bytes,
        }))
    }

    fn read_line(&mut self) -> Result<bool> {
        self.line.clear();
        loop {
            let chunk = self
                .input
                .fill_buf()
                .map_err(|error| format!("HSF trace read: {error}"))?;
            if chunk.is_empty() {
                return if self.line.is_empty() {
                    Ok(false)
                } else {
                    Err("HSF trace: incomplete last line, expected LF".into())
                };
            }
            let newline = chunk.iter().position(|&byte| byte == b'\n');
            let take = newline.map_or(chunk.len(), |position| position + 1);
            if take > LINE_LIMIT - self.line.len() {
                return Err(format!("HSF trace: line exceeds {LINE_LIMIT} bytes"));
            }
            self.line.extend_from_slice(&chunk[..take]);
            self.input.consume(take);
            if newline.is_some() {
                self.digest.update(&self.line);
                return Ok(true);
            }
        }
    }

    fn checked_digest(&self, expected: &str) -> Result<u64> {
        if !self.eof {
            return Err("HSF trace: expected end of file".into());
        }
        let observed = format!("{:x}", self.digest.clone().finalize());
        if observed != expected {
            return Err(format!(
                "HSF trace sha256 mismatch: expected {expected}, got {observed}"
            ));
        }
        Ok(self.next_id)
    }
}

impl<R: BufRead> Iterator for HsfTrace<'_, R> {
    type Item = Result<HsfStreamOffer>;

    fn next(&mut self) -> Option<Self::Item> {
        self.next_offer().transpose()
    }
}

// Every trace position has a fixed-width index entry. An entry of length zero
// designates a replay. Actual original records stay packed in a second file.
struct OriginalSpool {
    index: PrivateFile,
    payload: PrivateFile,
    payload_end: u64,
}

impl OriginalSpool {
    fn new(output: &Path) -> Result<Self> {
        Ok(Self {
            index: PrivateFile::create(output, "index")?,
            payload: PrivateFile::create(output, "originals")?,
            payload_end: 0,
        })
    }

    fn record(&mut self, id: u64, original: Option<&[u8]>) -> Result<()> {
        let length = original.map_or(0, |line| line.len() as u64);
        let offset = self.payload_end;
        if let Some(line) = original {
            let end = offset
                .checked_add(length)
                .ok_or("HSF spool payload offset overflow")?;
            let payload = self.payload.file();
            payload
                .seek(SeekFrom::Start(offset))
                .and_then(|_| payload.write_all(line))
                .map_err(|error| format!("HSF spool payload write: {error}"))?;
            self.payload_end = end;
        }
        let index_offset = id
            .checked_mul(INDEX_ENTRY_BYTES)
            .ok_or("HSF spool index overflow")?;
        let index = self.index.file();
        let mut entry = [0; INDEX_ENTRY_BYTES as usize];
        entry[..8].copy_from_slice(&offset.to_le_bytes());
        entry[8..].copy_from_slice(&length.to_le_bytes());
        index
            .seek(SeekFrom::Start(index_offset))
            .and_then(|_| index.write_all(&entry))
            .map_err(|error| format!("HSF spool index write: {error}"))
    }

    fn original(&mut self, id: u64) -> Result<OriginalRow> {
        let index_offset = id
            .checked_mul(INDEX_ENTRY_BYTES)
            .ok_or("HSF spool index overflow")?;
        let index = self.index.file();
        let mut offset = [0; 8];
        let mut length = [0; 8];
        index
            .seek(SeekFrom::Start(index_offset))
            .and_then(|_| index.read_exact(&mut offset))
            .and_then(|_| index.read_exact(&mut length))
            .map_err(|error| format!("HSF spool index read: {error}"))?;
        let offset = u64::from_le_bytes(offset);
        let length = u64::from_le_bytes(length);
        if length == 0 {
            return Err("replay may only refer to an original request".into());
        }
        if length > LINE_LIMIT as u64
            || offset
                .checked_add(length)
                .is_none_or(|end| end > self.payload_end)
        {
            return Err("HSF spool index outside payload bounds".into());
        }
        let mut buffer = [0; LINE_LIMIT];
        let line = &mut buffer[..length as usize];
        let payload = self.payload.file();
        payload
            .seek(SeekFrom::Start(offset))
            .and_then(|_| payload.read_exact(line))
            .map_err(|error| format!("HSF spool payload read: {error}"))?;
        serde_json::from_slice(line).map_err(|error| format!("HSF spool record: {error}"))
    }
}

struct PrivateFile {
    file: Option<File>,
    path: Option<PathBuf>,
}

impl PrivateFile {
    fn create(output: &Path, purpose: &str) -> Result<Self> {
        let directory = output
            .parent()
            .filter(|parent| !parent.as_os_str().is_empty())
            .unwrap_or_else(|| Path::new("."));
        let mut options = OpenOptions::new();
        options.read(true).write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        for attempt in 0..128 {
            let path = directory.join(format!(
                ".swsc-hsf-{purpose}-{}-{attempt}.tmp",
                std::process::id()
            ));
            if path.file_name() == output.file_name() {
                continue;
            }
            match options.open(&path) {
                Ok(file) => {
                    let mut scratch = Self {
                        file: Some(file),
                        path: Some(path),
                    };
                    if cfg!(unix) {
                        // The descriptor keeps the file alive even if the process is interrupted.
                        fs::remove_file(scratch.path.as_ref().expect("new scratch path present"))
                            .map_err(|error| format!("unlink HSF {purpose} scratch file: {error}"))?;
                        scratch.path = None;
                    }
                    return Ok(scratch);
                }
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
                Err(error) => return Err(format!("create HSF {purpose} scratch file: {error}")),
            }
        }
        Err(format!("no free HSF {purpose} scratch filename"))
    }

    fn file(&mut self) -> &mut File {
        self.file.as_mut().expect("scratch descriptor present")
    }
}

impl Drop for PrivateFile {
    fn drop(&mut self) {
        drop(self.file.take());
        if let Some(path) = &self.path {
            let _ = fs::remove_file(path);
        }
    }
}

#[cfg(test)]
mod tests {
    use std::io::Cursor;

    use serde_json::json;

    use super::{publish_from, PolicyFile};
    use crate::parse_scenario;
    use sha2::{Digest, Sha256};
    use std::fs;
    use std::io::{self, Read, Seek, SeekFrom};

    struct ChangedAfterRewind {
        raw: Cursor<Vec<u8>>,
        replacement: Vec<u8>,
    }

    impl Read for ChangedAfterRewind {
        fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
            self.raw.read(buffer)
        }
    }

    impl Seek for ChangedAfterRewind {
        fn seek(&mut self, position: SeekFrom) -> io::Result<u64> {
            *self.raw.get_mut() = std::mem::take(&mut self.replacement);
            self.raw.seek(position)
        }
    }

    #[test]
    fn changed_second_pass_preserves_existing_result_and_cleans_spools() {
        let scenario = include_str!("../tests/fixtures/minimal.json")
            .replace("\"attempt_limit\": 0", "\"attempt_limit\": 1");
        let scenario = parse_scenario(scenario.as_bytes()).unwrap();
        let policy: PolicyFile = serde_json::from_value(json!({
            "schema_version": 1,
            "objects": [{"id": 9, "owner": 0, "size_bytes": 8, "initial_value": 0}],
            "hsf": {
                "initial_epoch": 0, "contexts_per_destination": 1, "replay_window": 4,
                "contexts": [{"id": 5, "source": 0, "domain": 2, "generation": 0, "destinations": [0]}],
                "rules": [{"domain": 2, "object": 9, "operation": "write",
                           "start_byte": 0, "end_byte": 8, "start_epoch": 0, "end_epoch": 1}],
                "controls": [], "response_slots": null
            }
        })).unwrap();
        let trace = |value| {
            format!(
                "{}\n{}\n",
                json!({"record": "header", "schema_version": 2}),
                json!({"id": 0, "cycle": 0, "ingress": 5, "destination": 0, "bytes": 32,
                       "operation": {"object": 9, "offset": 0, "size": 8,
                                     "command": {"type": "write", "value": value}}}),
            )
            .into_bytes()
        };
        let original = trace(10);
        let digest = format!("{:x}", Sha256::digest(&original));
        let mut input = ChangedAfterRewind {
            raw: Cursor::new(original),
            replacement: trace(11),
        };
        let directory =
            std::env::temp_dir().join(format!("swsc-hsf-rewind-{}", std::process::id()));
        fs::create_dir(&directory).unwrap();
        let output = directory.join("result.jsonl");
        fs::write(&output, b"previous complete result\n").unwrap();
        let error = publish_from(
            &scenario,
            &policy,
            &"0".repeat(64),
            &mut input,
            &digest,
            &output,
            &"1".repeat(40),
        )
        .unwrap_err();

        let preserved = fs::read(&output).unwrap();
        let files = fs::read_dir(&directory).unwrap().count();
        fs::remove_file(output).unwrap();
        fs::remove_dir(directory).unwrap();
        assert!(error.contains("trace sha256 mismatch"), "{error}");
        assert_eq!(preserved, b"previous complete result\n");
        assert_eq!(files, 1);
    }
}
