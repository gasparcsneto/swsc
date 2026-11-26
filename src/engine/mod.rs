//! Deterministic packet transitions with explicitly supplied routes.

mod hsf;
pub use hsf::*;
mod memory;
mod offers;
mod state;
mod streaming;
pub use memory::*;
mod validate;

pub(crate) use validate::topology;

use serde::{Deserialize, Serialize};
use std::fs::File;

use crate::routing::{RouteTable, UnroutedOffer};
use crate::Result;

use offers::Offers;

pub use crate::scenario::{MAX_ATTEMPTS, MAX_CYCLES};

#[derive(Debug)]
pub struct EngineConfig {
    pub width: u64,
    pub height: u64,
    pub links: Vec<Link>,
    pub injection_slots: u64,
    pub directional_slots: u64,
    pub reception_slots: u64,
    pub ingress_cycles: u64,
    pub service_cycles: u64,
    pub horizon_cycles: u64,
}

#[derive(Debug, Clone, Copy)]
pub struct Link {
    pub from: u64,
    pub to: u64,
    pub bytes_per_cycle: u64,
    pub latency_cycles: u64,
}

#[derive(Debug, Clone)]
pub struct Offer {
    pub cycle: u64,
    pub source: u64,
    pub destination: u64,
    pub bytes: u64,
    /// Empty denotes no route. Other paths include both endpoints.
    pub route: Vec<u64>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum InputPort {
    North,
    East,
    South,
    West,
    Injection,
    ResponseInjection,
}

impl InputPort {
    const ALL: [Self; 6] = [
        Self::North,
        Self::East,
        Self::South,
        Self::West,
        Self::Injection,
        Self::ResponseInjection,
    ];

    fn index(self) -> usize {
        self as usize
    }

    fn direction(width: u64, from: u64, to: u64) -> Option<Self> {
        if from % width == to % width && from / width == to / width + 1 {
            Some(Self::North)
        } else if from / width == to / width && from % width + 1 == to % width {
            Some(Self::East)
        } else if from % width == to % width && from / width + 1 == to / width {
            Some(Self::South)
        } else if from / width == to / width && from % width == to % width + 1 {
            Some(Self::West)
        } else {
            None
        }
    }

    fn opposite(self) -> Self {
        match self {
            Self::North => Self::South,
            Self::East => Self::West,
            Self::South => Self::North,
            Self::West => Self::East,
            Self::Injection | Self::ResponseInjection => self,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Arrival,
    Destination,
    Ingress,
    Arbitration,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Refusal {
    NoRoute,
    AdmissionFull,
    InjectionFull,
    ResponseQueueFull,
    MemoryBounds,
    MemoryObject,
    WrongMemoryOwner,
    PolicyDenied,
    ReplayUnavailable,
    Closed,
    StaleSession,
    StaleEpoch,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DropReason {
    Closed,
    StaleSession,
    StaleEpoch,
    PolicyDenied,
    ReplayDuplicate,
    ReplayTooOld,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "type", deny_unknown_fields)]
pub enum ControlAction {
    Reset { tile: u64 },
    Restore { tile: u64 },
    Revoke { epoch: u64 },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Control {
    pub cycle: u64,
    pub action: ControlAction,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct ControlEvent {
    pub control: Control,
    pub id: u64,
    pub sequence: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case", tag = "type")]
pub enum EventKind {
    Offered,
    PendingAdmission {
        tile: u64,
    },
    Admitted {
        tile: u64,
    },
    Refused {
        reason: Refusal,
    },
    Granted {
        from: u64,
        to: u64,
        arrival_cycle: u64,
    },
    Arrived {
        from: u64,
        to: u64,
    },
    Ejected {
        tile: u64,
    },
    ServiceStarted {
        tile: u64,
        completion_cycle: u64,
    },
    Delivered {
        tile: u64,
    },
    Dropped {
        tile: u64,
        reason: DropReason,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Event {
    pub cycle: u64,
    pub phase: Phase,
    pub packet: u64,
    pub sequence: u64,
    pub kind: EventKind,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case", tag = "state")]
pub enum PacketState {
    PendingAdmission {
        tile: u64,
        due_cycle: u64,
    },
    Queued {
        tile: u64,
        port: InputPort,
    },
    InTransit {
        from: u64,
        to: u64,
        arrival_cycle: u64,
    },
    Reception {
        tile: u64,
    },
    InService {
        tile: u64,
        due_cycle: u64,
    },
    Delivered {
        tile: u64,
        cycle: u64,
    },
    Refused {
        cycle: u64,
        reason: Refusal,
    },
    Dropped {
        tile: u64,
        cycle: u64,
        reason: DropReason,
    },
}

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Counts {
    pub offered: u64,
    pub admitted: u64,
    pub refused: u64,
    pub pending_admission: u64,
    pub delivered: u64,
    pub dropped: u64,
    pub in_flight: u64,
}

#[derive(Debug, Serialize)]
pub struct EngineResult {
    pub events: Vec<Event>,
    pub controls: Vec<ControlEvent>,
    /// The index is the stable offer ID.
    pub packets: Vec<PacketState>,
    pub counts: Counts,
    pub last_progress_cycle: Option<u64>,
    pub horizon_cycles: u64,
}

impl EngineResult {
    /// Serialize both logs and the final accounting in canonical JSON.
    pub fn canonical_json(&self) -> Result<Vec<u8>> {
        crate::canonical_json(self)
    }
}

/// Execute the 2.1 transition engine in the exclusive interval `[0, horizon)`.
/// The physical route map, timing parameters and sequence of external offers
/// remain immutable throughout the execution.
pub fn run(config: &EngineConfig, offers: &[Offer]) -> Result<EngineResult> {
    run_with_controls(config, offers, &[])
}

/// Execute the engine with synthetic endpoint generation and epoch changes.
/// This API exercises control precedence without applying HSF authorization.
pub fn run_with_controls(
    config: &EngineConfig,
    offers: &[Offer],
    controls: &[Control],
) -> Result<EngineResult> {
    let topology = validate::validate(config, offers)?;
    let agenda = validate::control_agenda(config, controls, 0)?;
    state::Simulation::new(config, Offers::Explicit(offers), topology, agenda, None)?
        .run()
        .map(|(engine, _)| engine)
}

pub(crate) fn run_planned(
    config: &EngineConfig,
    offers: &[UnroutedOffer],
    routes: &RouteTable,
) -> Result<EngineResult> {
    let topology = validate::validate_planned(config, offers)?;
    state::Simulation::new(
        config,
        Offers::Planned(offers, routes),
        topology,
        Vec::new(),
        None,
    )?
    .run()
    .map(|(engine, _)| engine)
}

/// Trusted input prepared and route-validated by the HSF trace reader.
#[derive(Clone, Copy)]
pub(crate) struct HsfStreamOffer {
    pub(crate) offer: UnroutedOffer,
    pub(crate) operation: MemoryOperation,
    pub(crate) origin: HsfStreamOrigin,
    pub(crate) response_bytes: Option<u64>,
}

#[derive(Clone, Copy)]
pub(crate) enum HsfStreamOrigin {
    Ingress(u64),
    Replay(usize),
}

pub(crate) struct HsfPrepared {
    memory: memory::Memory,
    security: hsf::HsfState,
    agenda: Vec<(usize, Control)>,
    epoch: u64,
    response_slots: Option<u64>,
}

pub(crate) fn prepare_hsf_stream(
    config: &EngineConfig,
    objects: &[MemoryObject],
    settings: &HsfConfig,
) -> Result<HsfPrepared> {
    if config
        .width
        .checked_mul(config.height)
        .is_none_or(|tiles| tiles > crate::routing::MAX_ROUTING_TILES as u64)
    {
        return Err("HSF stream routing geometry exceeds 256 tiles".into());
    }
    let memory = memory::Memory::prepare_streaming(objects, config, settings.response_slots)?;
    let security = hsf::HsfState::new(config.width * config.height, objects, settings)?;
    let epoch = settings.initial_epoch;
    let agenda = validate::control_agenda(config, &settings.controls, epoch)?;
    Ok(HsfPrepared {
        memory,
        security,
        agenda,
        epoch,
        response_slots: settings.response_slots,
    })
}

pub(crate) struct HsfStreamingInput<'a> {
    pub(crate) prepared: HsfPrepared,
    pub(crate) stamps: &'a mut File,
}

pub(crate) fn run_hsf_stream<'a>(
    config: &'a EngineConfig,
    routes: &'a RouteTable,
    source: &'a mut dyn Iterator<Item = Result<HsfStreamOffer>>,
    sink: &'a mut dyn StreamSink,
    mut hsf: HsfStreamingInput<'a>,
) -> Result<StreamSummary> {
    let topology = validate::validate(config, &[])?;
    let epoch = hsf.prepared.epoch;
    let agenda = std::mem::take(&mut hsf.prepared.agenda);
    let stream = streaming::Streaming::new_hsf(config, routes, source, sink, hsf)?;
    state::Simulation::new(config, Offers::Explicit(&[]), topology, agenda, None)?
        .with_epoch(epoch)
        .run_streaming(stream)
}

/// Compute serialization, link reuse and arrival using checked cycle arithmetic.
pub fn link_timing(start: u64, bytes: u64, bandwidth: u64, latency: u64) -> Result<(u64, u64)> {
    if bytes == 0 || bandwidth == 0 || latency == 0 {
        return Err("link timing: bytes, bandwidth and latency must be positive".into());
    }
    let serialization = bytes.div_ceil(bandwidth);
    let reuse = cycle_after(start, serialization, "link reuse")?;
    let arrival = cycle_after(reuse, latency - 1, "link arrival")?;
    Ok((reuse, arrival))
}

fn cycle_after(cycle: u64, delta: u64, field: &str) -> Result<u64> {
    cycle
        .checked_add(delta)
        .ok_or_else(|| format!("{field} cycle: overflow"))
}

pub(crate) use streaming::StreamSink;
pub use streaming::StreamSummary;

pub(crate) fn run_stream(
    config: &EngineConfig,
    routes: &crate::routing::RouteTable,
    source: &mut dyn Iterator<Item = Result<crate::routing::UnroutedOffer>>,
    sink: &mut dyn StreamSink,
) -> Result<StreamSummary> {
    let topology = validate::topology(config)?;
    let stream = streaming::Streaming::new(config, routes, source, sink)?;
    state::Simulation::new(
        config,
        offers::Offers::Explicit(&[]),
        topology,
        Vec::new(),
        None,
    )?
    .run_streaming(stream)
}
