//! Pinned offer traces and atomically published streaming results.

use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Read, Seek, SeekFrom, Write};
use std::path::Path;

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::artifact::{validate_commit, write_atomic_with};
use crate::engine::{self, EngineConfig, Event, PacketState, StreamSink, StreamSummary};
use crate::routing::{RoutePlanner, RoutingMode, UnroutedOffer};
use crate::{Result, ValidatedScenario};

/// The trace wire version is independent of the scenario and manifest versions.
pub const TRACE_SCHEMA_VERSION: u64 = 1;
const LINE_LIMIT: usize = 1024;
const IO_BUFFER_BYTES: usize = 64 * 1024;

pub(crate) struct StreamConfig {
    pub engine: EngineConfig,
    pub mode: RoutingMode,
    pub failed_tiles: Vec<u64>,
    pub limits: TraceLimits,
}

#[derive(Clone, Copy)]
pub(crate) struct TraceLimits {
    pub tiles: u64,
    pub duration: u64,
    pub max_packet_bytes: u64,
    pub attempt_limit: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct TraceHeader {
    record: String,
    schema_version: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct TraceOffer {
    cycle: u64,
    source: u64,
    destination: u64,
    id: u64,
    bytes: u64,
}

#[derive(Serialize)]
#[serde(tag = "record", rename_all = "snake_case")]
enum OutputRow<'a> {
    Header {
        schema_version: u64,
        commit: &'a str,
        scenario_sha256: &'a str,
        trace_sha256: &'a str,
    },
    Event {
        event: Event,
    },
    Terminal {
        packet: u64,
        state: PacketState,
    },
    Footer {
        #[serde(flatten)]
        summary: StreamSummary,
    },
}

/// Read and verify a pinned trace twice and atomically publish its simulation.
/// A failure preserves the previously published result.
pub fn publish_run(
    scenario: &ValidatedScenario,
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
    if output == trace_path
        || std::fs::canonicalize(output)
            .ok()
            .zip(std::fs::canonicalize(trace_path).ok())
            .is_some_and(|(output, trace)| output == trace)
    {
        return Err("stream output must differ from its input trace".into());
    }
    let mut source =
        File::open(trace_path).map_err(|error| format!("{}: {error}", trace_path.display()))?;
    publish_from(scenario, &mut source, trace_sha256, output, commit)
}

fn publish_from(
    scenario: &ValidatedScenario,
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
    let planner = RoutePlanner::new(&config, mode, &failed_tiles)?;
    planner.verify_dependencies()?;
    let mut routes = planner.route_builder()?;
    let preflight = {
        let mut reader = TraceReader::new(
            BufReader::with_capacity(IO_BUFFER_BYTES, &mut *source),
            limits,
        )?;
        while let Some(offer) = reader.next_offer()? {
            routes.plan(offer.source, offer.destination)?;
        }
        reader.checked_digest(trace_sha256)?
    };
    let table = routes.finish();
    let config = planner.execution_config(&config);
    source
        .seek(SeekFrom::Start(0))
        .map_err(|error| format!("trace rewind: {error}"))?;

    let scenario_sha256 = format!("{:x}", Sha256::digest(scenario.canonical_json()?));
    write_atomic_with(output, |staged| {
        let mut writer = JsonLines(BufWriter::with_capacity(IO_BUFFER_BYTES, staged));
        let mut reader = TraceReader::new(
            BufReader::with_capacity(IO_BUFFER_BYTES, &mut *source),
            limits,
        )?;
        writer.write(OutputRow::Header {
            schema_version: TRACE_SCHEMA_VERSION,
            commit,
            scenario_sha256: &scenario_sha256,
            trace_sha256,
        })?;
        let summary = engine::run_stream(&config, &table, &mut reader, &mut writer)?;
        if reader.checked_digest(trace_sha256)? != preflight || summary.counts.offered != preflight
        {
            return Err("trace changed after preflight: offer count differs".into());
        }
        writer.write(OutputRow::Footer { summary })?;
        writer
            .0
            .flush()
            .map_err(|error| format!("stream output flush: {error}"))?;
        Ok(summary)
    })
}

struct JsonLines<W>(W);

impl<W: Write> JsonLines<W> {
    fn write(&mut self, row: OutputRow<'_>) -> Result<()> {
        serde_json::to_writer(&mut self.0, &row)
            .map_err(|error| format!("stream output record: {error}"))?;
        self.0
            .write_all(b"\n")
            .map_err(|error| format!("stream output line: {error}"))
    }
}

impl<W: Write> StreamSink for JsonLines<W> {
    fn event(&mut self, event: Event) -> Result<()> {
        self.write(OutputRow::Event { event })
    }

    fn terminal(&mut self, packet: u64, state: PacketState) -> Result<()> {
        self.write(OutputRow::Terminal { packet, state })
    }
}

struct TraceReader<R> {
    reader: R,
    line: Vec<u8>,
    digest: Sha256,
    limits: TraceLimits,
    next_id: u64,
    previous: Option<(u64, u64)>,
    eof: bool,
}

impl<R: BufRead> TraceReader<R> {
    fn new(reader: R, limits: TraceLimits) -> Result<Self> {
        let mut reader = Self {
            reader,
            line: Vec::with_capacity(LINE_LIMIT),
            digest: Sha256::new(),
            limits,
            next_id: 0,
            previous: None,
            eof: false,
        };
        if !reader.read_line()? {
            return Err("trace: missing header".into());
        }
        let header: TraceHeader = serde_json::from_slice(&reader.line)
            .map_err(|error| format!("trace header: {error}"))?;
        if header.record != "header" || header.schema_version != TRACE_SCHEMA_VERSION {
            return Err("trace header: expected record header and schema_version 1".into());
        }
        Ok(reader)
    }

    fn next_offer(&mut self) -> Result<Option<UnroutedOffer>> {
        if self.eof || !self.read_line()? {
            self.eof = true;
            return Ok(None);
        }
        let id = self.next_id;
        let offer: TraceOffer = serde_json::from_slice(&self.line)
            .map_err(|error| format!("trace offer {id}: {error}"))?;
        if offer.id != id || id >= self.limits.attempt_limit {
            return Err(format!(
                "trace offer {id}: nonconsecutive ID or attempt limit exhausted"
            ));
        }
        let key = (offer.cycle, offer.source);
        if self.previous.is_some_and(|previous| key < previous) {
            return Err(format!(
                "trace offer {id}: decreasing cycle or source order"
            ));
        }
        if offer.cycle >= self.limits.duration {
            return Err(format!("trace offer {id}: cycle outside offer duration"));
        }
        if offer.source >= self.limits.tiles || offer.destination >= self.limits.tiles {
            return Err(format!(
                "trace offer {id}: source or destination outside geometry"
            ));
        }
        if !(1..=self.limits.max_packet_bytes).contains(&offer.bytes) {
            return Err(format!(
                "trace offer {id}: packet bytes outside scenario limits"
            ));
        }
        self.next_id = id.checked_add(1).ok_or("trace offer ID overflow")?;
        self.previous = Some(key);
        Ok(Some(UnroutedOffer {
            cycle: offer.cycle,
            source: offer.source,
            destination: offer.destination,
            bytes: offer.bytes,
        }))
    }

    fn read_line(&mut self) -> Result<bool> {
        self.line.clear();
        loop {
            let chunk = self
                .reader
                .fill_buf()
                .map_err(|error| format!("trace read: {error}"))?;
            if chunk.is_empty() {
                return if self.line.is_empty() {
                    Ok(false)
                } else {
                    Err("trace: incomplete last line, expected LF".into())
                };
            }
            let lf = chunk.iter().position(|&byte| byte == b'\n');
            let take = lf.map_or(chunk.len(), |position| position + 1);
            if take > LINE_LIMIT - self.line.len() {
                return Err(format!("trace: line exceeds {LINE_LIMIT} bytes"));
            }
            self.line.extend_from_slice(&chunk[..take]);
            self.reader.consume(take);
            if lf.is_some() {
                self.digest.update(&self.line);
                return Ok(true);
            }
        }
    }

    fn checked_digest(&self, expected: &str) -> Result<u64> {
        if !self.eof {
            return Err("trace: expected end of file".into());
        }
        let observed = format!("{:x}", self.digest.clone().finalize());
        if observed != expected {
            return Err(format!(
                "trace sha256 mismatch: expected {expected}, got {observed}"
            ));
        }
        Ok(self.next_id)
    }
}

impl<R: BufRead> Iterator for TraceReader<R> {
    type Item = Result<UnroutedOffer>;

    fn next(&mut self) -> Option<Self::Item> {
        self.next_offer().transpose()
    }
}

#[cfg(test)]
mod tests {
    use std::fs;
    use std::io::{self, Cursor, Read, Seek, SeekFrom};

    use sha2::{Digest, Sha256};

    use super::publish_from;
    use crate::parse_scenario;

    struct ChangedAfterRewind {
        data: Cursor<Vec<u8>>,
        changed: Vec<u8>,
    }

    impl Read for ChangedAfterRewind {
        fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
            self.data.read(buffer)
        }
    }

    impl Seek for ChangedAfterRewind {
        fn seek(&mut self, position: SeekFrom) -> io::Result<u64> {
            *self.data.get_mut() = std::mem::take(&mut self.changed);
            self.data.seek(position)
        }
    }

    #[test]
    fn second_pass_hash_prevents_publish_even_with_valid_known_pair() {
        let scenario_text = include_str!("../tests/fixtures/minimal.json")
            .replace("\"attempt_limit\": 0", "\"attempt_limit\": 1");
        let scenario = parse_scenario(scenario_text.as_bytes()).unwrap();
        let trace = concat!(
            "{\"record\":\"header\",\"schema_version\":1}\n",
            "{\"bytes\":8,\"cycle\":0,\"destination\":0,\"id\":0,\"source\":0}\n",
        );
        let mut input = ChangedAfterRewind {
            data: Cursor::new(trace.as_bytes().to_vec()),
            changed: trace.replace("\"bytes\":8", "\"bytes\":9").into_bytes(),
        };
        let directory =
            std::env::temp_dir().join(format!("swsc-stream-test-{}", std::process::id()));
        fs::create_dir(&directory).unwrap();
        let output = directory.join("result.jsonl");
        fs::write(&output, b"prior\n").unwrap();
        let error = publish_from(
            &scenario,
            &mut input,
            &format!("{:x}", Sha256::digest(trace)),
            &output,
            "0000000000000000000000000000000000000000",
        )
        .unwrap_err();
        assert!(error.contains("trace sha256 mismatch"), "{error}");
        assert_eq!(fs::read(&output).unwrap(), b"prior\n");
        assert_eq!(fs::read_dir(&directory).unwrap().count(), 1);
        fs::remove_dir_all(directory).unwrap();
    }
}
