use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use crate::routing::{
    RouteBuilder, RoutePlanner, RoutingMode, UnroutedOffer, MAX_ROUTED_HOPS, MAX_ROUTED_OFFERS,
};
use crate::scenario::{MAX_PACKET_BYTES, MAX_QUEUE_SLOTS, MAX_SLOTS_PER_QUEUE};
use crate::{canonical_json, Result};

use super::hsf::{HsfConfig, HsfState};
use super::offers::Offers;
use super::{validate, Counts, EngineConfig, EngineResult, PacketState, Refusal};

/// The high bit distinguishes generated response IDs from external requests.
pub const RESPONSE_ID_BASE: u64 = 1 << 63;
const MAX_SYMBOLIC_SEGMENTS: usize = 1 << 20;

#[derive(Debug, Clone, Copy, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryObject {
    pub id: u64,
    pub owner: u64,
    pub size_bytes: u64,
    pub initial_value: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case", tag = "type", from = "MemoryCommandFields")]
pub enum MemoryCommand {
    Read,
    Write { value: u64 },
}

// Struct variants make the reader reject payload fields on a read command.
#[derive(Deserialize)]
#[serde(rename_all = "snake_case", tag = "type", deny_unknown_fields)]
enum MemoryCommandFields {
    Read {},
    Write { value: u64 },
}

impl From<MemoryCommandFields> for MemoryCommand {
    fn from(fields: MemoryCommandFields) -> Self {
        match fields {
            MemoryCommandFields::Read {} => Self::Read,
            MemoryCommandFields::Write { value } => Self::Write { value },
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryOperation {
    pub object: u64,
    pub offset: u64,
    pub size: u64,
    pub command: MemoryCommand,
}

#[derive(Debug, Clone, Copy)]
pub struct MemoryOffer {
    pub cycle: u64,
    pub source: u64,
    pub destination: u64,
    pub bytes: u64,
    pub operation: MemoryOperation,
    pub response_bytes: Option<u64>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct ValueSegment {
    pub start: u64,
    pub end: u64,
    pub value: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case", tag = "type")]
pub enum MemoryEffect {
    Read { segments: Vec<ValueSegment> },
    Write { value: u64 },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Commit {
    pub request_id: u64,
    pub cycle: u64,
    pub tile: u64,
    pub operation: MemoryOperation,
    pub effect: MemoryEffect,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Response {
    pub id: u64,
    pub request_id: u64,
    pub source: u64,
    pub destination: u64,
    pub bytes: u64,
    pub state: PacketState,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case", tag = "status")]
pub enum Knowledge {
    Unknown,
    Confirmed { response_id: u64, cycle: u64 },
}

#[derive(Debug, Serialize)]
pub struct MemoryResult {
    /// The state array represents external requests. Events and counts
    /// include generated responses.
    pub engine: EngineResult,
    pub commits: Vec<Commit>,
    pub responses: Vec<Response>,
    /// Indexed by the original request ID.
    pub knowledge: Vec<Knowledge>,
    pub request_counts: Counts,
    pub response_counts: Counts,
}

impl MemoryResult {
    pub fn canonical_json(&self) -> Result<Vec<u8>> {
        canonical_json(self)
    }

    /// Resolve what the requester learned from an accepted response.
    pub fn confirmed_commit(&self, request_id: u64) -> Option<&Commit> {
        let index = usize::try_from(request_id).ok()?;
        if !matches!(self.knowledge.get(index), Some(Knowledge::Confirmed { .. })) {
            return None;
        }
        self.commits
            .iter()
            .find(|commit| commit.request_id == request_id)
    }
}

/// Execute scratchpad requests and optional independently routed responses.
pub fn run_memory(
    config: &EngineConfig,
    mode: RoutingMode,
    failed_tiles: &[u64],
    objects: &[MemoryObject],
    offers: &[MemoryOffer],
    response_slots: Option<u64>,
) -> Result<MemoryResult> {
    run_memory_profile(
        config,
        mode,
        failed_tiles,
        objects,
        offers,
        response_slots,
        None,
    )
}

pub(super) fn run_memory_profile(
    config: &EngineConfig,
    mode: RoutingMode,
    failed_tiles: &[u64],
    objects: &[MemoryObject],
    offers: &[MemoryOffer],
    response_slots: Option<u64>,
    hsf: Option<(&HsfConfig, HsfState)>,
) -> Result<MemoryResult> {
    if offers.len() > MAX_ROUTED_OFFERS || objects.len() > MAX_ROUTED_OFFERS {
        return Err("memory: offer or object count exceeds routed profile limit".into());
    }
    let topology = validate::validate(config, &[])?;
    validate_response_slots(config, topology.len(), response_slots)?;
    let router = RoutePlanner::new(config, mode, failed_tiles)?;
    router.verify_dependencies_with_responses(response_slots.is_some())?;
    for (id, offer) in offers.iter().enumerate() {
        if offer.cycle >= config.horizon_cycles {
            return Err(format!(
                "memory offer {id}: cycle outside exclusive horizon"
            ));
        }
    }
    let mut routes = router.route_builder()?;
    let (requests, mut memory) =
        Memory::prepare(&mut routes, topology.len(), objects, offers, response_slots)?;
    let routes = routes.finish();
    let active_config = router.execution_config(config);
    let topology = validate::validate_planned(&active_config, &requests)?;
    let (agenda, epoch) = match hsf {
        Some((settings, state)) => {
            memory.hsf = Some(state);
            (
                validate::control_agenda(config, &settings.controls, settings.initial_epoch)?,
                settings.initial_epoch,
            )
        }
        None => (Vec::new(), 0),
    };
    let (engine, memory_output) = super::state::Simulation::new(
        config,
        Offers::Planned(&requests, &routes),
        topology,
        agenda,
        Some(memory),
    )?
    .with_epoch(epoch)
    .run()?;
    let memory_output = memory_output.ok_or("memory: missing result")?;
    Ok(MemoryResult {
        engine,
        commits: memory_output.commits,
        responses: memory_output.responses,
        knowledge: memory_output.knowledge,
        request_counts: memory_output.request_counts,
        response_counts: memory_output.response_counts,
    })
}

fn validate_response_slots(config: &EngineConfig, tiles: usize, slots: Option<u64>) -> Result<()> {
    let Some(slots) = slots else { return Ok(()) };
    if !(1..=MAX_SLOTS_PER_QUEUE).contains(&slots) {
        return Err("memory response_slots: outside 1..=256".into());
    }
    let local = config.injection_slots + config.reception_slots + 2 + slots;
    let total = tiles as u64 * local + config.links.len() as u64 * config.directional_slots;
    if total > MAX_QUEUE_SLOTS {
        return Err("memory response slots: aggregate exceeds 2^20".into());
    }
    Ok(())
}

struct Scratchpad {
    object: MemoryObject,
    segments: Vec<ValueSegment>,
}

pub(super) struct Memory {
    objects: BTreeMap<u64, Scratchpad>,
    pub(super) operations: Vec<MemoryOperation>,
    pub(super) hsf: Option<HsfState>,
    pub(super) reply_offers: Vec<Option<UnroutedOffer>>,
    pub(super) response_slots: usize,
    commits: Vec<Commit>,
    knowledge: Vec<Knowledge>,
    live_segments: usize,
    captured_segments: usize,
}

pub(super) struct MemoryOutput {
    commits: Vec<Commit>,
    responses: Vec<Response>,
    knowledge: Vec<Knowledge>,
    request_counts: Counts,
    response_counts: Counts,
}

impl Memory {
    fn prepare(
        routes: &mut RouteBuilder<'_>,
        tile_count: usize,
        objects: &[MemoryObject],
        offers: &[MemoryOffer],
        response_slots: Option<u64>,
    ) -> Result<(Vec<UnroutedOffer>, Self)> {
        let mut memory = Self::from_objects(objects, tile_count, response_slots)?;
        let mut total_hops = 0_usize;
        let mut requests = Vec::new();
        let mut reply_offers = Vec::new();
        let mut operations = Vec::new();
        for offer in offers {
            let request = routed(
                routes,
                offer.cycle,
                offer.source,
                offer.destination,
                offer.bytes,
                &mut total_hops,
            )?;
            let reply = match offer.response_bytes {
                Some(bytes) if response_slots.is_some() => Some(routed(
                    routes,
                    0,
                    offer.destination,
                    offer.source,
                    bytes,
                    &mut total_hops,
                )?),
                Some(_) => {
                    return Err(
                        "memory offer asks for response while responses are disabled".into(),
                    )
                }
                None => None,
            };
            requests.push(request);
            reply_offers.push(reply);
            operations.push(offer.operation);
        }
        memory.operations = operations;
        memory.reply_offers = reply_offers;
        memory.knowledge = vec![Knowledge::Unknown; offers.len()];
        Ok((requests, memory))
    }

    pub(super) fn prepare_streaming(
        objects: &[MemoryObject],
        config: &EngineConfig,
        response_slots: Option<u64>,
    ) -> Result<Self> {
        let tile_count = validate::validate(config, &[])?.len();
        validate_response_slots(config, tile_count, response_slots)?;
        Self::from_objects(objects, tile_count, response_slots)
    }

    fn from_objects(
        objects: &[MemoryObject],
        tile_count: usize,
        response_slots: Option<u64>,
    ) -> Result<Self> {
        if objects.len() > MAX_ROUTED_OFFERS {
            return Err("memory: object count exceeds routed profile limit".into());
        }
        let mut scratchpads = BTreeMap::new();
        for &object in objects {
            if object.owner >= tile_count as u64 || object.size_bytes == 0 {
                return Err(format!(
                    "memory object {}: invalid owner or size",
                    object.id
                ));
            }
            let segments = vec![ValueSegment {
                start: 0,
                end: object.size_bytes,
                value: object.initial_value,
            }];
            if scratchpads
                .insert(object.id, Scratchpad { object, segments })
                .is_some()
            {
                return Err(format!("memory object {}: duplicate id", object.id));
            }
        }
        Ok(Self {
            objects: scratchpads,
            operations: Vec::new(),
            hsf: None,
            reply_offers: Vec::new(),
            response_slots: response_slots.unwrap_or(0) as usize,
            commits: Vec::new(),
            knowledge: Vec::new(),
            live_segments: objects.len(),
            captured_segments: 0,
        })
    }

    pub(super) fn validate_operation(
        &self,
        id: usize,
        destination: u64,
    ) -> std::result::Result<(), Refusal> {
        self.validate_operation_for(self.operations[id], destination)
    }

    pub(super) fn validate_operation_for(
        &self,
        operation: MemoryOperation,
        destination: u64,
    ) -> std::result::Result<(), Refusal> {
        let object = self
            .objects
            .get(&operation.object)
            .ok_or(Refusal::MemoryObject)?;
        if destination != object.object.owner {
            return Err(Refusal::WrongMemoryOwner);
        }
        let capacity = object.object.size_bytes;
        if operation.size == 0
            || operation.offset > capacity
            || operation.size > capacity - operation.offset
        {
            return Err(Refusal::MemoryBounds);
        }
        Ok(())
    }

    pub(super) fn commit(&mut self, request: usize, tile: u64, cycle: u64) -> Result<()> {
        self.commits
            .try_reserve(1)
            .map_err(|error| format!("memory commit allocation: {error}"))?;
        let commit = self.commit_operation(request, tile, cycle, self.operations[request])?;
        self.commits.push(commit);
        Ok(())
    }

    pub(super) fn commit_operation(
        &mut self,
        request: usize,
        tile: u64,
        cycle: u64,
        operation: MemoryOperation,
    ) -> Result<Commit> {
        let range_end = operation
            .offset
            .checked_add(operation.size)
            .ok_or("memory commit range overflow")?;
        let scratchpad = self
            .objects
            .get_mut(&operation.object)
            .ok_or("memory commit object missing")?;
        let effect = match operation.command {
            MemoryCommand::Read => {
                let captured = scratchpad.read(operation.offset, range_end)?;
                let new_count = self
                    .captured_segments
                    .checked_add(captured.len())
                    .ok_or("memory read segment counter overflow")?;
                check_segments(self.live_segments, new_count)?;
                self.captured_segments = new_count;
                MemoryEffect::Read { segments: captured }
            }
            MemoryCommand::Write { value } => {
                let replacement = scratchpad.overlay(operation.offset, range_end, value)?;
                let unmodified = self
                    .live_segments
                    .checked_sub(scratchpad.segments.len())
                    .ok_or("memory write segment counter underflow")?;
                let next_live = unmodified
                    .checked_add(replacement.len())
                    .ok_or("memory write segment counter overflow")?;
                check_segments(next_live, self.captured_segments)?;
                self.live_segments = next_live;
                scratchpad.segments = replacement;
                MemoryEffect::Write { value }
            }
        };
        Ok(Commit {
            request_id: request as u64,
            cycle,
            tile,
            operation,
            effect,
        })
    }

    pub(super) fn confirm(&mut self, request: usize, cycle: u64) {
        self.knowledge[request] = Knowledge::Confirmed {
            response_id: response_id(request),
            cycle,
        };
    }

    pub(super) fn finish(
        self,
        request_states: &[PacketState],
        response_states: &[Option<PacketState>],
        totals: Counts,
    ) -> Result<MemoryOutput> {
        let mut responses = Vec::new();
        responses
            .try_reserve_exact(response_states.iter().flatten().count())
            .map_err(|error| format!("response result allocation: {error}"))?;
        let mut response_counts = Counts::default();
        let mut request_counts = Counts::default();
        for &state in request_states {
            count_terminal(state, &mut request_counts)?;
        }
        for (request, &state) in response_states.iter().enumerate() {
            if let Some(state) = state {
                count_terminal(state, &mut response_counts)?;
                let reply = self.reply_offers[request]
                    .as_ref()
                    .ok_or("response state without plan")?;
                responses.push(Response {
                    source: reply.source,
                    destination: reply.destination,
                    bytes: reply.bytes,
                    id: response_id(request),
                    request_id: request as u64,
                    state,
                });
            }
        }
        check_totals(totals, request_counts, response_counts)?;
        Ok(MemoryOutput {
            commits: self.commits,
            responses,
            knowledge: self.knowledge,
            request_counts,
            response_counts,
        })
    }
}

pub(super) fn response_id(request: usize) -> u64 {
    // The memory profile bounds external request positions to 65,536.
    RESPONSE_ID_BASE + request as u64
}

fn count_terminal(state: PacketState, count: &mut Counts) -> Result<()> {
    use super::state::increment;

    increment(&mut count.offered, "memory class offered")?;
    match state {
        PacketState::Refused { .. } => increment(&mut count.refused, "memory class refused"),
        PacketState::PendingAdmission { .. } => {
            increment(&mut count.pending_admission, "memory class pending")
        }
        terminal_or_flight => {
            increment(&mut count.admitted, "memory class admitted")?;
            match terminal_or_flight {
                PacketState::Delivered { .. } => {
                    increment(&mut count.delivered, "memory class delivered")
                }
                PacketState::Dropped { .. } => {
                    increment(&mut count.dropped, "memory class dropped")
                }
                _ => increment(&mut count.in_flight, "memory class in flight"),
            }
        }
    }
}

pub(super) fn check_totals(total: Counts, requests: Counts, responses: Counts) -> Result<()> {
    for (total, requests, responses) in [
        (total.offered, requests.offered, responses.offered),
        (total.admitted, requests.admitted, responses.admitted),
        (total.refused, requests.refused, responses.refused),
        (
            total.pending_admission,
            requests.pending_admission,
            responses.pending_admission,
        ),
        (total.delivered, requests.delivered, responses.delivered),
        (total.dropped, requests.dropped, responses.dropped),
        (total.in_flight, requests.in_flight, responses.in_flight),
    ] {
        if requests.checked_add(responses) != Some(total) {
            return Err("accounting: memory packet class totals differ from engine totals".into());
        }
    }
    Ok(())
}

fn check_segments(live: usize, captured: usize) -> Result<()> {
    if live
        .checked_add(captured)
        .is_some_and(|total| total <= MAX_SYMBOLIC_SEGMENTS)
    {
        Ok(())
    } else {
        Err("memory: symbolic segment budget exceeds 2^20".into())
    }
}

fn routed(
    routes: &mut RouteBuilder<'_>,
    cycle: u64,
    source: u64,
    destination: u64,
    bytes: u64,
    total_hops: &mut usize,
) -> Result<UnroutedOffer> {
    if !(1..=MAX_PACKET_BYTES).contains(&bytes) {
        return Err("memory packet bytes: outside 1..=65536".into());
    }
    let hops = routes.plan(source, destination)?;
    *total_hops = total_hops
        .checked_add(hops)
        .ok_or("memory route hop counter overflow")?;
    if *total_hops > MAX_ROUTED_HOPS {
        return Err(
            "memory: aggregate request and response hops exceed routed profile limit".into(),
        );
    }
    Ok(UnroutedOffer {
        cycle,
        source,
        destination,
        bytes,
    })
}

impl Scratchpad {
    fn read(&self, start: u64, end: u64) -> Result<Vec<ValueSegment>> {
        let first = self
            .segments
            .partition_point(|segment| segment.end <= start);
        let last = self.segments.partition_point(|segment| segment.start < end);
        let mut captured = Vec::new();
        captured
            .try_reserve_exact(last - first)
            .map_err(|error| format!("memory read allocation: {error}"))?;
        captured.extend(
            self.segments[first..last]
                .iter()
                .map(|segment| ValueSegment {
                    start: segment.start.max(start),
                    end: segment.end.min(end),
                    value: segment.value,
                }),
        );
        Ok(captured)
    }

    fn overlay(&self, start: u64, end: u64, value: u64) -> Result<Vec<ValueSegment>> {
        let first = self
            .segments
            .partition_point(|segment| segment.end <= start);
        let last = self.segments.partition_point(|segment| segment.start < end);
        let mut updated = Vec::new();
        let needed = self
            .segments
            .len()
            .checked_add(2)
            .ok_or("memory overlay segments overflow")?;
        updated
            .try_reserve_exact(needed)
            .map_err(|error| format!("memory write allocation: {error}"))?;
        updated.extend_from_slice(&self.segments[..first]);
        let before = self.segments[first];
        if before.start < start {
            append(
                &mut updated,
                ValueSegment {
                    end: start,
                    ..before
                },
            );
        }
        append(&mut updated, ValueSegment { start, end, value });
        let after = self.segments[last - 1];
        if after.end > end {
            append(
                &mut updated,
                ValueSegment {
                    start: end,
                    ..after
                },
            );
        }
        for &segment in &self.segments[last..] {
            append(&mut updated, segment);
        }
        Ok(updated)
    }
}

fn append(segments: &mut Vec<ValueSegment>, next: ValueSegment) {
    if let Some(previous) = segments.last_mut() {
        if previous.end == next.start && previous.value == next.value {
            previous.end = next.end;
            return;
        }
    }
    segments.push(next);
}
