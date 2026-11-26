//! Experimental byte-preserving storage codec for evidence logs.

use sha2::{Digest, Sha256};
use std::env;
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufReader, BufWriter, ErrorKind, Read, Write};
use std::path::{Path, PathBuf};

const MAGIC: &[u8; 8] = b"SWSCWC\x01\n";
const BLOCK_BYTES: usize = 256 * 1024;
const ENCODED: u8 = 1;
const RAW: u8 = 2;
const FOOTER: u8 = 0;
const LITERAL: u8 = 0;
const MANUAL_SEQUENCE: u8 = 128;

const REASONS: &[&[u8]] = &[
    b"no_route",
    b"injection_full",
    b"admission_full",
    b"closed",
    b"stale_session",
    b"stale_epoch",
    b"response_queue_full",
    b"memory_object",
    b"wrong_memory_owner",
    b"memory_bounds",
    b"policy_denied",
    b"replay_unavailable",
    b"replay_duplicate",
    b"replay_too_old",
];
const PORTS: &[&[u8]] = &[
    b"north",
    b"east",
    b"south",
    b"west",
    b"injection",
    b"response_injection",
];

#[derive(Clone, Copy)]
enum Field {
    Tile,
    From,
    To,
    Cycle,
    Arrival,
    Completion,
    Due,
    Reason,
    Port,
}

impl Field {
    fn label(self) -> &'static [u8] {
        match self {
            Self::Tile => b",\"tile\":",
            Self::From => b",\"from\":",
            Self::To => b",\"to\":",
            Self::Cycle => b",\"cycle\":",
            Self::Arrival => b",\"arrival_cycle\":",
            Self::Completion => b",\"completion_cycle\":",
            Self::Due => b",\"due_cycle\":",
            Self::Reason => b",\"reason\":",
            Self::Port => b",\"port\":",
        }
    }

    fn is_cycle(self) -> bool {
        matches!(
            self,
            Self::Cycle | Self::Arrival | Self::Completion | Self::Due
        )
    }

    fn dictionary(self) -> Option<&'static [&'static [u8]]> {
        match self {
            Self::Reason => Some(REASONS),
            Self::Port => Some(PORTS),
            _ => None,
        }
    }
}

#[derive(Clone, Copy)]
struct Layout {
    phase: Option<&'static [u8]>,
    kind: &'static [u8],
    fields: &'static [Field],
}

use Field::*;

const LAYOUTS: [Layout; 21] = [
    Layout {
        phase: Some(b"ingress"),
        kind: b"offered",
        fields: &[],
    },
    Layout {
        phase: Some(b"ingress"),
        kind: b"admitted",
        fields: &[Tile],
    },
    Layout {
        phase: Some(b"ingress"),
        kind: b"refused",
        fields: &[Reason],
    },
    Layout {
        phase: Some(b"ingress"),
        kind: b"pending_admission",
        fields: &[Tile],
    },
    Layout {
        phase: Some(b"arbitration"),
        kind: b"granted",
        fields: &[From, To, Arrival],
    },
    Layout {
        phase: Some(b"arrival"),
        kind: b"arrived",
        fields: &[From, To],
    },
    Layout {
        phase: Some(b"destination"),
        kind: b"ejected",
        fields: &[Tile],
    },
    Layout {
        phase: Some(b"destination"),
        kind: b"service_started",
        fields: &[Tile, Completion],
    },
    Layout {
        phase: Some(b"destination"),
        kind: b"delivered",
        fields: &[Tile],
    },
    Layout {
        phase: Some(b"destination"),
        kind: b"dropped",
        fields: &[Tile, Reason],
    },
    Layout {
        phase: Some(b"destination"),
        kind: b"offered",
        fields: &[],
    },
    Layout {
        phase: Some(b"destination"),
        kind: b"admitted",
        fields: &[Tile],
    },
    Layout {
        phase: Some(b"destination"),
        kind: b"refused",
        fields: &[Reason],
    },
    Layout {
        phase: None,
        kind: b"delivered",
        fields: &[Tile, Cycle],
    },
    Layout {
        phase: None,
        kind: b"refused",
        fields: &[Cycle, Reason],
    },
    Layout {
        phase: None,
        kind: b"dropped",
        fields: &[Tile, Cycle, Reason],
    },
    Layout {
        phase: None,
        kind: b"pending_admission",
        fields: &[Tile, Due],
    },
    Layout {
        phase: None,
        kind: b"queued",
        fields: &[Tile, Port],
    },
    Layout {
        phase: None,
        kind: b"in_transit",
        fields: &[From, To, Arrival],
    },
    Layout {
        phase: None,
        kind: b"reception",
        fields: &[Tile],
    },
    Layout {
        phase: None,
        kind: b"in_service",
        fields: &[Tile, Due],
    },
];

fn tag(phase: Option<&[u8]>, kind: &[u8]) -> Option<u8> {
    Some(match (phase, kind) {
        (Some(b"ingress"), b"offered") => 1,
        (Some(b"ingress"), b"admitted") => 2,
        (Some(b"ingress"), b"refused") => 3,
        (Some(b"ingress"), b"pending_admission") => 4,
        (Some(b"arbitration"), b"granted") => 5,
        (Some(b"arrival"), b"arrived") => 6,
        (Some(b"destination"), b"ejected") => 7,
        (Some(b"destination"), b"service_started") => 8,
        (Some(b"destination"), b"delivered") => 9,
        (Some(b"destination"), b"dropped") => 10,
        (Some(b"destination"), b"offered") => 11,
        (Some(b"destination"), b"admitted") => 12,
        (Some(b"destination"), b"refused") => 13,
        (None, b"delivered") => 14,
        (None, b"refused") => 15,
        (None, b"dropped") => 16,
        (None, b"pending_admission") => 17,
        (None, b"queued") => 18,
        (None, b"in_transit") => 19,
        (None, b"reception") => 20,
        (None, b"in_service") => 21,
        _ => return None,
    })
}

const EVENT_PREFIX: &[u8] = b"{\"record\":\"event\",\"event\":{\"cycle\":";
const TERMINAL_PREFIX: &[u8] = b"{\"record\":\"terminal\",\"packet\":";
const PHASE: &[u8] = b",\"phase\":\"";
const PACKET: &[u8] = b",\"packet\":";
const SEQUENCE: &[u8] = b",\"sequence\":";
const KIND: &[u8] = b",\"kind\":{\"type\":\"";
const STATE: &[u8] = b",\"state\":{\"state\":\"";
const EVENT_END: &[u8] = b"}}}\n";
const TERMINAL_END: &[u8] = b"}}\n";

struct Parsed {
    tag: u8,
    packet: u64,
    event: Option<(u64, u64)>,
    fields: [u64; 3],
}

fn prefix(input: &mut &[u8], prefix: &[u8]) -> Option<()> {
    *input = input.strip_prefix(prefix)?;
    Some(())
}

fn token<'a>(input: &mut &'a [u8]) -> Option<&'a [u8]> {
    let end = input.iter().position(|byte| *byte == b'"')?;
    let (word, rest) = input.split_at(end);
    *input = &rest[1..];
    Some(word)
}

fn decimal(input: &mut &[u8]) -> Option<u64> {
    let mut rest = *input;
    let first = *rest.first()?;
    if first == b'0' {
        if rest.get(1).is_some_and(u8::is_ascii_digit) {
            return None;
        }
        *input = &rest[1..];
        return Some(0);
    }
    if !first.is_ascii_digit() {
        return None;
    }
    let mut value = 0u64;
    while let Some((&byte, tail)) = rest.split_first() {
        if !byte.is_ascii_digit() {
            break;
        }
        value = value.checked_mul(10)?.checked_add(u64::from(byte - b'0'))?;
        rest = tail;
    }
    *input = rest;
    Some(value)
}

fn parse_row(mut line: &[u8]) -> Option<Parsed> {
    let (phase, packet, event) = if prefix(&mut line, EVENT_PREFIX).is_some() {
        let cycle = decimal(&mut line)?;
        prefix(&mut line, PHASE)?;
        let phase = token(&mut line)?;
        prefix(&mut line, PACKET)?;
        let packet = decimal(&mut line)?;
        prefix(&mut line, SEQUENCE)?;
        let sequence = decimal(&mut line)?;
        prefix(&mut line, KIND)?;
        (Some(phase), packet, Some((cycle, sequence)))
    } else {
        prefix(&mut line, TERMINAL_PREFIX)?;
        let packet = decimal(&mut line)?;
        prefix(&mut line, STATE)?;
        (None, packet, None)
    };
    let tag = tag(phase, token(&mut line)?)?;
    let layout = LAYOUTS[usize::from(tag) - 1];
    let mut fields = [0; 3];
    for (value, field) in fields.iter_mut().zip(layout.fields) {
        prefix(&mut line, field.label())?;
        *value = if let Some(dictionary) = field.dictionary() {
            prefix(&mut line, b"\"")?;
            let word = token(&mut line)?;
            dictionary.iter().position(|entry| *entry == word)? as u64
        } else {
            decimal(&mut line)?
        };
    }
    let trailer = if event.is_some() {
        EVENT_END
    } else {
        TERMINAL_END
    };
    (line == trailer).then_some(Parsed {
        tag,
        packet,
        event,
        fields,
    })
}

fn append_varint(output: &mut Vec<u8>, mut value: u128) {
    while value >= 128 {
        output.push((value as u8 & 127) | 128);
        value >>= 7;
    }
    output.push(value as u8);
}

fn varint(input: &mut &[u8]) -> io::Result<u128> {
    let mut number = 0u128;
    for shift in (0..70).step_by(7) {
        let (&byte, tail) = input
            .split_first()
            .ok_or_else(|| invalid("truncated varint"))?;
        *input = tail;
        number |= u128::from(byte & 127) << shift;
        if byte < 128 {
            if (shift > 0 && byte == 0) || number >= 1u128 << 65 {
                return Err(invalid("noncanonical or overflowing varint"));
            }
            return Ok(number);
        }
    }
    Err(invalid("varint is too long"))
}

fn read_unsigned(input: &mut &[u8]) -> io::Result<u64> {
    u64::try_from(varint(input)?).map_err(|_| invalid("field exceeds u64"))
}

fn delta(value: u64, previous: u64) -> u128 {
    if value >= previous {
        u128::from(value - previous) * 2
    } else {
        u128::from(previous - value) * 2 - 1
    }
}

fn read_delta(input: &mut &[u8], previous: u64) -> io::Result<u64> {
    let number = varint(input)?;
    let magnitude = (number >> 1) as i128;
    let change = if number & 1 == 0 {
        magnitude
    } else {
        -magnitude - 1
    };
    u64::try_from(i128::from(previous) + change).map_err(|_| invalid("delta field overflow"))
}

struct RowState {
    cycle: u64,
    packet: u64,
    sequence: Option<u64>,
}

impl Default for RowState {
    fn default() -> Self {
        Self {
            cycle: 0,
            packet: 0,
            sequence: Some(0),
        }
    }
}

fn encode_block(raw: &[u8], mut complete_from_start: bool, output: &mut Vec<u8>) {
    let mut state = RowState::default();
    output.clear();
    for row in raw.split_inclusive(|byte| *byte == b'\n') {
        let ends_line = row.last() == Some(&b'\n');
        let parsed = if complete_from_start && ends_line {
            parse_row(row)
        } else {
            None
        };
        complete_from_start = ends_line;
        let Some(parsed) = parsed else {
            output.push(LITERAL);
            append_varint(output, row.len() as u128);
            output.extend_from_slice(row);
            continue;
        };
        if let Some((cycle, sequence)) = parsed.event {
            let explicit = state.sequence != Some(sequence);
            output.push(parsed.tag | if explicit { MANUAL_SEQUENCE } else { 0 });
            append_varint(output, delta(cycle, state.cycle));
            if explicit {
                append_varint(output, u128::from(sequence));
            }
            state.cycle = cycle;
            state.sequence = sequence.checked_add(1);
        } else {
            output.push(parsed.tag);
        }
        append_varint(output, delta(parsed.packet, state.packet));
        state.packet = parsed.packet;
        let layout = LAYOUTS[usize::from(parsed.tag) - 1];
        for (&field, value) in layout.fields.iter().zip(parsed.fields) {
            append_varint(
                output,
                if field.is_cycle() {
                    delta(value, state.cycle)
                } else {
                    u128::from(value)
                },
            );
        }
    }
}

fn decode_row(
    input: &mut &[u8],
    output: &mut Vec<u8>,
    state: &mut RowState,
    raw_length: usize,
) -> io::Result<()> {
    let (&code, rest) = input
        .split_first()
        .ok_or_else(|| invalid("missing row tag"))?;
    *input = rest;
    if code == LITERAL {
        let size =
            usize::try_from(varint(input)?).map_err(|_| invalid("literal length overflow"))?;
        if size == 0 || size > input.len() || size > raw_length - output.len() {
            return Err(invalid("invalid literal length"));
        }
        let (literal, tail) = input.split_at(size);
        output.extend_from_slice(literal);
        *input = tail;
        return Ok(());
    }

    let tag = usize::from(code & !MANUAL_SEQUENCE);
    let layout = tag
        .checked_sub(1)
        .and_then(|index| LAYOUTS.get(index))
        .ok_or_else(|| invalid("unknown row tag"))?;
    let explicit = code & MANUAL_SEQUENCE != 0;
    if let Some(phase) = layout.phase {
        state.cycle = read_delta(input, state.cycle)?;
        let sequence = if explicit {
            read_unsigned(input)?
        } else {
            state
                .sequence
                .ok_or_else(|| invalid("implicit sequence overflow"))?
        };
        state.sequence = sequence.checked_add(1);
        state.packet = read_delta(input, state.packet)?;
        output.extend_from_slice(EVENT_PREFIX);
        write!(output, "{}", state.cycle)?;
        output.extend_from_slice(PHASE);
        output.extend_from_slice(phase);
        output.push(b'"');
        output.extend_from_slice(PACKET);
        write!(output, "{}", state.packet)?;
        output.extend_from_slice(SEQUENCE);
        write!(output, "{sequence}")?;
        output.extend_from_slice(KIND);
    } else {
        if explicit {
            return Err(invalid("terminal cannot carry a sequence"));
        }
        state.packet = read_delta(input, state.packet)?;
        output.extend_from_slice(TERMINAL_PREFIX);
        write!(output, "{}", state.packet)?;
        output.extend_from_slice(STATE);
    }
    output.extend_from_slice(layout.kind);
    output.push(b'"');
    for &field in layout.fields {
        output.extend_from_slice(field.label());
        if let Some(dictionary) = field.dictionary() {
            let code = usize::try_from(varint(input)?)
                .map_err(|_| invalid("dictionary index overflow"))?;
            let word = dictionary
                .get(code)
                .ok_or_else(|| invalid("unknown dictionary code"))?;
            output.push(b'"');
            output.extend_from_slice(word);
            output.push(b'"');
        } else {
            let value = if field.is_cycle() {
                read_delta(input, state.cycle)?
            } else {
                read_unsigned(input)?
            };
            write!(output, "{value}")?;
        }
    }
    output.extend_from_slice(if layout.phase.is_some() {
        EVENT_END
    } else {
        TERMINAL_END
    });
    Ok(())
}

fn decode_block(mut input: &[u8], expected: usize, output: &mut Vec<u8>) -> io::Result<()> {
    output.clear();
    let mut state = RowState::default();
    while !input.is_empty() {
        decode_row(&mut input, output, &mut state, expected)?;
        if output.len() > expected {
            return Err(invalid("block expands beyond declared length"));
        }
    }
    if output.len() != expected {
        return Err(invalid("decoded block length mismatch"));
    }
    Ok(())
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(ErrorKind::InvalidData, message)
}

#[derive(Default)]
struct StreamIntegrity {
    blocks: u64,
    length: u64,
    digest: Sha256,
}

impl StreamIntegrity {
    fn add(&mut self, block: &[u8]) -> io::Result<()> {
        self.blocks = self
            .blocks
            .checked_add(1)
            .ok_or_else(|| invalid("block count overflow"))?;
        self.length = self
            .length
            .checked_add(block.len() as u64)
            .ok_or_else(|| invalid("stream length overflow"))?;
        self.digest.update(block);
        Ok(())
    }

    fn footer(self) -> [u8; 48] {
        let mut bytes = [0; 48];
        bytes[..8].copy_from_slice(&self.blocks.to_le_bytes());
        bytes[8..16].copy_from_slice(&self.length.to_le_bytes());
        bytes[16..].copy_from_slice(&self.digest.finalize());
        bytes
    }
}

fn read_bytes<const N: usize>(input: &mut impl Read) -> io::Result<[u8; N]> {
    let mut bytes = [0; N];
    input.read_exact(&mut bytes)?;
    Ok(bytes)
}

fn encode(mut input: impl Read, mut output: impl Write) -> io::Result<()> {
    output.write_all(MAGIC)?;
    let mut integrity = StreamIntegrity::default();
    let mut at_line_start = true;
    let mut raw = Vec::with_capacity(BLOCK_BYTES);
    let mut compressed = Vec::with_capacity(BLOCK_BYTES);
    loop {
        raw.clear();
        (&mut input)
            .take(BLOCK_BYTES as u64)
            .read_to_end(&mut raw)?;
        if raw.is_empty() {
            break;
        }
        encode_block(&raw, at_line_start, &mut compressed);
        at_line_start = raw.last() == Some(&b'\n');
        let (mode, stored) = if compressed.len() < raw.len() {
            (ENCODED, compressed.as_slice())
        } else {
            (RAW, raw.as_slice())
        };
        output.write_all(&[mode])?;
        output.write_all(&(raw.len() as u32).to_le_bytes())?;
        output.write_all(&(stored.len() as u32).to_le_bytes())?;
        output.write_all(&Sha256::digest(&raw))?;
        output.write_all(stored)?;
        integrity.add(&raw)?;
    }
    output.write_all(&[FOOTER])?;
    output.write_all(&integrity.footer())
}

fn decode(mut input: impl Read, mut output: impl Write) -> io::Result<()> {
    if &read_bytes::<8>(&mut input)? != MAGIC {
        return Err(invalid("unsupported evidence codec magic or version"));
    }
    let mut integrity = StreamIntegrity::default();
    let mut stored = Vec::with_capacity(BLOCK_BYTES);
    let mut decoded = Vec::with_capacity(BLOCK_BYTES);
    loop {
        let [mode] = read_bytes(&mut input)?;
        if mode == FOOTER {
            if read_bytes::<48>(&mut input)? != integrity.footer() {
                return Err(invalid("stream size, order or SHA-256 mismatch"));
            }
            if (&mut input).take(1).read_to_end(&mut Vec::new())? != 0 {
                return Err(invalid("trailing bytes after footer"));
            }
            return Ok(());
        }
        if mode != RAW && mode != ENCODED {
            return Err(invalid("unknown block mode"));
        }
        let length = u32::from_le_bytes(read_bytes(&mut input)?) as usize;
        let storage = u32::from_le_bytes(read_bytes(&mut input)?) as usize;
        if length == 0
            || length > BLOCK_BYTES
            || storage == 0
            || (mode == RAW && storage != length)
            || (mode == ENCODED && storage >= length)
        {
            return Err(invalid("invalid block lengths"));
        }
        let expected_digest = read_bytes::<32>(&mut input)?;
        stored.resize(storage, 0);
        input.read_exact(&mut stored)?;
        let raw = if mode == RAW {
            stored.as_slice()
        } else {
            decode_block(&stored, length, &mut decoded)?;
            decoded.as_slice()
        };
        if Sha256::digest(raw)[..] != expected_digest {
            return Err(invalid("block SHA-256 mismatch"));
        }
        integrity.add(raw)?;
        output.write_all(raw)?;
    }
}

type Codec = fn(&mut dyn Read, &mut dyn Write) -> io::Result<()>;

fn run_encode(input: &mut dyn Read, output: &mut dyn Write) -> io::Result<()> {
    encode(input, output)
}

fn run_decode(input: &mut dyn Read, output: &mut dyn Write) -> io::Result<()> {
    decode(input, output)
}

struct Temporary(PathBuf);

fn output_parent(destination: &Path) -> &Path {
    destination
        .parent()
        .filter(|dir| !dir.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."))
}

impl Temporary {
    fn create(destination: &Path) -> io::Result<(Self, File)> {
        let parent = output_parent(destination);
        let mut options = OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        for attempt in 0..128 {
            let path = parent.join(format!(
                ".swsc-evidence-codec-{}-{attempt}.tmp",
                std::process::id()
            ));
            if path.file_name() == destination.file_name() {
                continue;
            }
            match options.open(&path) {
                Ok(file) => return Ok((Self(path), file)),
                Err(error) if error.kind() == ErrorKind::AlreadyExists => {}
                Err(error) => return Err(error),
            }
        }
        Err(io::Error::new(
            ErrorKind::AlreadyExists,
            "no codec staging path available",
        ))
    }
}

impl Drop for Temporary {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

fn reject_alias(input: &Path, destination: &Path, file: &File) -> io::Result<()> {
    if fs::canonicalize(input)
        .ok()
        .zip(fs::canonicalize(destination).ok())
        .is_some_and(|(source, output)| source == output)
    {
        return Err(invalid("codec source and destination must differ"));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if let Ok(target) = fs::metadata(destination) {
            let source = file.metadata()?;
            if (source.dev(), source.ino()) == (target.dev(), target.ino()) {
                return Err(invalid("codec source and destination must differ"));
            }
        }
    }
    Ok(())
}

fn publish(input: &mut dyn Read, destination: &Path, codec: Codec) -> io::Result<()> {
    let (stage, mut file) = Temporary::create(destination)?;
    // Acquire the directory handle before attempting publication.
    let parent = File::open(output_parent(destination))?;
    {
        let mut output = BufWriter::new(&mut file);
        codec(input, &mut output)?;
        output.flush()?;
    }
    file.sync_all()?;
    drop(file);
    // Linking is atomic and fails if another writer already owns this name.
    fs::hard_link(&stage.0, destination)?;
    fs::remove_file(&stage.0)?;
    parent.sync_all()
}

fn execute(codec: Codec, input: &Path, output: &Path) -> io::Result<()> {
    let input_from_stdin = input == Path::new("-");
    let output_to_stdout = output == Path::new("-");
    let mut source: Box<dyn Read> = if input_from_stdin {
        Box::new(io::stdin().lock())
    } else {
        let file = File::open(input)?;
        if !output_to_stdout {
            reject_alias(input, output, &file)?;
        }
        Box::new(BufReader::new(file))
    };
    if output_to_stdout {
        let mut destination = BufWriter::new(io::stdout().lock());
        codec(&mut source, &mut destination)?;
        destination.flush()
    } else {
        publish(&mut source, output, codec)
    }
}

fn main() -> io::Result<()> {
    let mut args = env::args_os().skip(1);
    let codec: Codec = match args.next().as_deref().and_then(|mode| mode.to_str()) {
        Some("encode") => run_encode,
        Some("decode") => run_decode,
        _ => {
            return Err(invalid(
                "usage: evidence_codec encode|decode SOURCE DESTINATION",
            ))
        }
    };
    let input = args.next().ok_or_else(|| invalid("missing source path"))?;
    let output = args
        .next()
        .ok_or_else(|| invalid("missing destination path"))?;
    if args.next().is_some() {
        return Err(invalid("unexpected codec arguments"));
    }
    execute(codec, Path::new(&input), Path::new(&output))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn packed(input: &[u8]) -> Vec<u8> {
        let mut binary = Vec::new();
        encode(input, &mut binary).unwrap();
        binary
    }

    fn restored(input: &[u8]) -> io::Result<Vec<u8>> {
        let mut raw = Vec::new();
        decode(input, &mut raw)?;
        Ok(raw)
    }

    const EVENT: &[u8] =
        b"{\"record\":\"event\",\"event\":{\"cycle\":2,\"phase\":\"ingress\",\"packet\":15,\"sequence\":0,\"kind\":{\"type\":\"offered\"}}}\n";

    #[test]
    fn preserves_templates_opaque_rows_and_split_records_byte_for_byte() {
        let mut source = EVENT.repeat(2000);
        source.extend_from_slice(b" { \"opaque\": true }\n");
        source.extend(std::iter::repeat_n(b'x', 2 * BLOCK_BYTES));
        source.extend_from_slice(b"\n");
        source.extend_from_slice(b"{\"record\":\"event\",\"event\":{\"cycle\":0,\"phase\":\"ingress\",\"packet\":18446744073709551615,\"sequence\":18446744073709551615,\"kind\":{\"type\":\"offered\"}}}\n");
        source.extend_from_slice(EVENT);
        source.extend_from_slice(b"{\"record\":\"terminal\",\"packet\":0,\"state\":{\"state\":\"queued\",\"tile\":1,\"port\":\"east\"}}\n");
        source.extend_from_slice(b"\0last bytes without LF");
        let wire = packed(&source);
        assert_eq!(restored(&wire).unwrap(), source);
        assert_eq!(packed(&source), wire);
        assert_eq!(wire[8], ENCODED);
        assert_eq!(restored(&packed(&[])).unwrap(), b"");
    }

    #[test]
    fn rejects_corruption_version_truncation_and_appended_bytes() {
        let wire = packed(&EVENT.repeat(32));
        for offset in [6, 8, 9, 13, 17, 49, wire.len() - 1] {
            let mut corrupt = wire.clone();
            corrupt[offset] ^= 128;
            assert!(restored(&corrupt).is_err(), "offset {offset}");
        }
        for stop in [0, 7, 8, 17, 48, wire.len() - 1] {
            assert!(restored(&wire[..stop]).is_err(), "stop {stop}");
        }
        let mut appended = wire;
        appended.push(0);
        assert!(restored(&appended).is_err());
    }

    #[test]
    fn rejects_malformed_tokens_and_overflow_without_exceeding_block_bound() {
        let mut output = Vec::new();
        for bad in [
            &[LITERAL, 0][..],
            &[LITERAL, 9, 1],
            &[LITERAL, 128, 0],
            &[LITERAL, 255, 255, 255, 255, 255, 255, 255, 255, 255, 127],
            &[127],
            &[MANUAL_SEQUENCE + 14, 0],
            &[1, 1, 0],
            &[1, 0, 1],
            &[3, 0, 0, 100],
            &[1, 0, 0],
        ] {
            assert!(decode_block(bad, 1, &mut output).is_err(), "{bad:?}");
        }
        let mut number = Vec::new();
        append_varint(&mut number, u128::from(u64::MAX) + 1);
        assert!(read_unsigned(&mut number.as_slice()).is_err());
        let mut integrity = StreamIntegrity {
            blocks: u64::MAX,
            ..StreamIntegrity::default()
        };
        assert!(integrity.add(b"a").is_err());
    }

    fn block_end(wire: &[u8], start: usize) -> usize {
        let size = u32::from_le_bytes(wire[start + 5..start + 9].try_into().unwrap());
        start + 41 + size as usize
    }

    #[test]
    fn independently_decodable_blocks_keep_whole_stream_order() {
        let mut source = vec![b'x'; BLOCK_BYTES];
        source.extend_from_slice(&EVENT.repeat(3000));
        let wire = packed(&source);
        let first = block_end(&wire, MAGIC.len());
        let second = block_end(&wire, first);
        assert_eq!(wire[first], ENCODED);
        let length = u32::from_le_bytes(wire[first + 1..first + 5].try_into().unwrap());
        let mut isolated = Vec::new();
        decode_block(&wire[first + 41..second], length as usize, &mut isolated).unwrap();
        assert_eq!(isolated, &source[BLOCK_BYTES..2 * BLOCK_BYTES]);
        let mut reordering = MAGIC.to_vec();
        reordering.extend_from_slice(&wire[first..second]);
        reordering.extend_from_slice(&wire[MAGIC.len()..first]);
        reordering.extend_from_slice(&wire[second..]);
        assert!(restored(&reordering).is_err());
    }

    struct TestDir(PathBuf);

    impl Drop for TestDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn failed_publication_preserves_old_bytes_and_allows_retry_at_unused_path() {
        let path = env::temp_dir().join(format!(
            "swsc-codec-transaction-test-{}",
            std::process::id()
        ));
        fs::create_dir(&path).unwrap();
        let directory = TestDir(path);
        let source = directory.0.join("source");
        let output = directory.0.join("result");
        let existing = directory.0.join("existing");
        let prior = b"preserved previous result";
        let wire = packed(EVENT);
        fs::write(&existing, prior).unwrap();
        fs::write(&source, &wire[..wire.len() - 1]).unwrap();
        assert!(execute(run_decode, &source, &output).is_err());
        assert!(!output.exists());
        assert_eq!(fs::read_dir(&directory.0).unwrap().count(), 2);

        fs::write(&source, wire).unwrap();
        let collision = execute(run_decode, &source, &existing).unwrap_err();
        assert_eq!(collision.kind(), ErrorKind::AlreadyExists);
        assert_eq!(fs::read(&existing).unwrap(), prior);
        assert_eq!(fs::read_dir(&directory.0).unwrap().count(), 2);

        execute(run_decode, &source, &output).unwrap();
        let repeated = execute(run_decode, &source, &output).unwrap_err();
        assert_eq!(repeated.kind(), ErrorKind::AlreadyExists);
        assert_eq!(fs::read(&output).unwrap(), EVENT);
        assert_eq!(fs::read_dir(&directory.0).unwrap().count(), 3);

        assert!(execute(run_encode, &source, &source).is_err());
        #[cfg(unix)]
        {
            let alias = directory.0.join("alias");
            fs::hard_link(&source, &alias).unwrap();
            assert!(execute(run_decode, &source, &alias).is_err());
        }
    }
}
