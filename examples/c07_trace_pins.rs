//! Hash or reproduce indexed C07 input traces without running a simulation.

use sha2::{Digest, Sha256};
use std::fmt::Write as _;
use std::io::{self, BufWriter, Write};
use std::{env, process};

const LOADS: [u64; 4] = [1, 5, 10, 25];
const OFFER_END: u64 = 11_000;
const WARM_END: u64 = 1_000;
const DESTINATION_XOR: u64 = 0xD1B54A32D192ED03;
const PROJECTION_DOMAIN: &str = "SWSC C07 H-S2 offer projection v1\n";
const HEADER: [&str; 2] = [
    "{\"record\":\"header\",\"schema_version\":1}\n",
    "{\"record\":\"header\",\"schema_version\":2}\n",
];

struct SplitMix64(u64);

impl SplitMix64 {
    fn below(&mut self, upper: u64) -> u64 {
        let limit = ((1_u128 << 64) % u128::from(upper)) as u64;
        loop {
            self.0 = self.0.wrapping_add(0x9E3779B97F4A7C15);
            let mut word = self.0;
            word = (word ^ (word >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
            word = (word ^ (word >> 27)).wrapping_mul(0x94D049BB133111EB);
            word ^= word >> 31;
            if word <= u64::MAX - limit {
                return word % upper;
            }
        }
    }
}

#[derive(Clone, Copy)]
enum Pattern {
    Uniform,
    Hotspot,
    MemoryHalf,
}

impl Pattern {
    fn destination(self, rng: &mut SplitMix64, side: u64, source: u64) -> u64 {
        let total = side * side;
        let hotspot = (side / 2) * (side + 1);
        match self {
            Self::MemoryHalf => {
                let rank = rng.below(total / 2);
                side * (rank / (side / 2)) + side / 2 + rank % (side / 2)
            }
            Self::Hotspot if source != hotspot => {
                if rng.below(2) == 0 {
                    return hotspot;
                }
                let mut rank = rng.below(total - 2);
                for excluded in [source.min(hotspot), source.max(hotspot)] {
                    rank += u64::from(rank >= excluded);
                }
                rank
            }
            _ => {
                let rank = rng.below(total - 1);
                rank + u64::from(rank >= source)
            }
        }
    }

    fn label(self) -> &'static str {
        match self {
            Self::Uniform | Self::MemoryHalf => "uniform",
            Self::Hotspot => "hotspot",
        }
    }
}

#[derive(Clone, Copy)]
enum Size {
    Bytes32,
    Bytes128,
    Protected,
}

impl Size {
    fn label(self) -> &'static str {
        match self {
            Self::Bytes32 | Self::Protected => "032",
            Self::Bytes128 => "128",
        }
    }

    fn family(self, pattern: Pattern) -> &'static str {
        match (self, pattern) {
            (Self::Protected, _) => "hs2",
            (_, Pattern::MemoryHalf) => "hp1",
            _ => "mesh",
        }
    }
}

struct Wire {
    size: Size,
    id: String,
    digest: Sha256,
    projection: Option<Sha256>,
    bytes: usize,
}

impl Wire {
    fn write(
        &mut self,
        raw: &str,
        selection: Option<&str>,
        out: &mut impl Write,
    ) -> io::Result<()> {
        self.digest.update(raw.as_bytes());
        self.bytes += raw.len();
        if selection.is_some() {
            out.write_all(raw.as_bytes())?;
        }
        Ok(())
    }

    fn offer(
        &mut self,
        offer: [u64; 4],
        buffer: &mut String,
        selection: Option<&str>,
        out: &mut impl Write,
    ) -> io::Result<()> {
        let [id, cycle, source, dest] = offer;
        buffer.clear();
        if matches!(self.size, Size::Protected) {
            writeln!(
                buffer,
                "{{\"bytes\":32,\"cycle\":{cycle},\"destination\":{dest},\"id\":{id},\"ingress\":{source},\"operation\":{{\"command\":{{\"type\":\"write\",\"value\":{id}}},\"object\":{dest},\"offset\":0,\"size\":16}},\"response_bytes\":null,\"source\":{source}}}"
            )
            .unwrap();
        } else {
            let bytes = if matches!(self.size, Size::Bytes32) {
                32
            } else {
                128
            };
            writeln!(
                buffer,
                "{{\"bytes\":{bytes},\"cycle\":{cycle},\"destination\":{dest},\"id\":{id},\"source\":{source}}}"
            )
            .unwrap();
        }
        self.write(buffer, selection, out)?;
        if let Some(projection) = &mut self.projection {
            buffer.clear();
            writeln!(buffer, "[{id},{cycle},{source},{dest},32]").unwrap();
            projection.update(buffer.as_bytes());
        }
        Ok(())
    }
}

struct Lane {
    load: u64,
    pattern: Pattern,
    rng: SplitMix64,
    wires: Vec<Wire>,
    offered: u64,
    warmup: u64,
}

fn lane(
    side: u64,
    seed: u64,
    load: u64,
    pattern: Pattern,
    selection: Option<&str>,
    out: &mut impl Write,
) -> io::Result<Lane> {
    let sizes: &[Size] = match (side, pattern) {
        (_, Pattern::MemoryHalf) => &[Size::Bytes32],
        (8, Pattern::Uniform) => &[Size::Bytes32, Size::Bytes128, Size::Protected],
        _ => &[Size::Bytes32, Size::Bytes128],
    };
    let mut wires = Vec::new();
    for &size in sizes {
        let family = size.family(pattern);
        let pattern = pattern.label();
        let packet = size.label();
        let id = format!("{family}-n{side:02}-{pattern}-l{load:02}-b{packet}-s{seed:02}");
        if selection.is_some_and(|selected| selected != id) {
            continue;
        }
        let protected = matches!(size, Size::Protected);
        let mut wire = Wire {
            size,
            id,
            digest: Sha256::new(),
            projection: protected.then(|| Sha256::new_with_prefix(PROJECTION_DOMAIN.as_bytes())),
            bytes: 0,
        };
        wire.write(HEADER[usize::from(protected)], selection, out)?;
        wires.push(wire);
    }
    Ok(Lane {
        load,
        pattern,
        rng: SplitMix64(seed ^ DESTINATION_XOR),
        wires,
        offered: 0,
        warmup: 0,
    })
}

fn trace_seed(
    side: u64,
    seed: u64,
    memory_half: bool,
    selection: Option<&str>,
    out: &mut impl Write,
) -> io::Result<usize> {
    let conditions = if memory_half {
        vec![(5, Pattern::MemoryHalf)]
    } else {
        LOADS
            .into_iter()
            .flat_map(|load| [(load, Pattern::Uniform), (load, Pattern::Hotspot)])
            .collect()
    };
    let mut lanes = Vec::new();
    for (load, pattern) in conditions {
        let candidate = lane(side, seed, load, pattern, selection, out)?;
        if !candidate.wires.is_empty() {
            lanes.push(candidate);
        }
    }
    if lanes.is_empty() {
        return Ok(0);
    }
    let mut offers = SplitMix64(seed);
    let mut buffer = String::with_capacity(256);
    let mut wire_count = 0;
    let x_limit = if memory_half { side / 2 } else { side };
    for cycle in 0..OFFER_END {
        for y in 0..side {
            for x in 0..x_limit {
                let draw = offers.below(100);
                let source = y * side + x;
                for lane in &mut lanes {
                    if draw >= lane.load {
                        continue;
                    }
                    let destination = lane.pattern.destination(&mut lane.rng, side, source);
                    for wire in &mut lane.wires {
                        wire.offer(
                            [lane.offered, cycle, source, destination],
                            &mut buffer,
                            selection,
                            out,
                        )?;
                    }
                    lane.offered += 1;
                    lane.warmup += u64::from(cycle < WARM_END);
                }
            }
        }
    }
    for lane in lanes {
        wire_count += lane.wires.len();
        if selection.is_some() {
            continue;
        }
        for wire in lane.wires {
            let projection = wire.projection.map_or_else(
                || "-".to_owned(),
                |digest| format!("{:x}", digest.finalize()),
            );
            writeln!(
                out,
                "{}\t{}\t{}\t{}\t{:x}\t{}",
                wire.id,
                lane.offered,
                lane.warmup,
                wire.bytes,
                wire.digest.finalize(),
                projection
            )?;
        }
    }
    Ok(wire_count)
}

fn run() -> io::Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let selection = match args.as_slice() {
        [] => None,
        [flag, id] if flag == "--trace" => Some(id.as_str()),
        _ => return Err(io::Error::other("usage: c07_trace_pins [--trace GROUP_ID]")),
    };
    let stdout = io::stdout();
    let mut out = BufWriter::new(stdout.lock());
    let mut wires = 0;
    for side in [8, 16] {
        for seed in 0..30 {
            wires += trace_seed(side, seed, false, selection, &mut out)?;
            if side == 16 {
                wires += trace_seed(side, seed, true, selection, &mut out)?;
            }
        }
    }
    if wires != if selection.is_some() { 1 } else { 1_110 } {
        return Err(io::Error::other("C07 trace group coverage differs"));
    }
    out.flush()
}

fn main() {
    if let Err(error) = run() {
        eprintln!("C07 trace pins: {error}");
        process::exit(1);
    }
}
