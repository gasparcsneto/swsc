//! Bounded offer and terminal state storage for the common engine.

use std::collections::BTreeMap;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom, Write};

use serde::Serialize;

use crate::routing::{RouteTable, UnroutedOffer};
use crate::Result;

use super::hsf::HsfState;
use super::memory::{response_id, Commit, Memory, MemoryOperation};
use super::offers::{OfferView, RouteView};
use super::state::{increment, Stamp};
use super::{
    ControlEvent, Counts, DropReason, EngineConfig, Event, EventKind, HsfStreamOffer,
    HsfStreamOrigin, HsfStreamingInput, PacketState, Refusal, MAX_ATTEMPTS,
};

const RESPONSE_OFFSET: usize = MAX_ATTEMPTS as usize;
const STAMP_SIZE: usize = 1 + 7 * 8;

pub(crate) trait StreamSink {
    fn event(&mut self, event: Event) -> Result<()>;
    fn terminal(&mut self, packet: u64, state: PacketState) -> Result<()>;

    fn control(&mut self, _: ControlEvent) -> Result<()> {
        Err("stream sink does not support control events".into())
    }

    fn commit(&mut self, _: Commit) -> Result<()> {
        Err("stream sink does not support memory commits".into())
    }

    fn confirmation(&mut self, _: u64, _: u64) -> Result<()> {
        Err("stream sink does not support confirmations".into())
    }

    fn response(&mut self, _: u64, _: UnroutedOffer) -> Result<()> {
        Err("stream sink does not support responses".into())
    }
}

#[derive(Debug, Clone, Copy, Serialize)]
pub struct StreamSummary {
    pub counts: Counts,
    pub event_count: u64,
    pub terminal_count: u64,
    pub last_progress_cycle: Option<u64>,
    pub horizon_cycles: u64,
    pub peak_active_packets: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub request_counts: Option<Counts>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub response_counts: Option<Counts>,
}

pub(super) struct Streaming<'a> {
    source: Input<'a>,
    routes: &'a RouteTable,
    sink: &'a mut dyn StreamSink,
    lookahead: Option<Active>,
    protected: Option<Protected<'a>>,
    active: BTreeMap<usize, Active>,
    next_id: usize,
    terminal_count: u64,
    active_limit: usize,
    active_peak: usize,
}

enum Input<'a> {
    Baseline(&'a mut dyn Iterator<Item = Result<UnroutedOffer>>),
    Protected(&'a mut dyn Iterator<Item = Result<HsfStreamOffer>>),
}

struct Protected<'a> {
    hsf: HsfState,
    memory: Memory,
    stamp_file: &'a mut File,
    response_slots: Option<u64>,
    request_counts: Counts,
    response_counts: Counts,
}

#[derive(Clone, Copy)]
struct Protection {
    operation: MemoryOperation,
    origin: HsfStreamOrigin,
    response_bytes: Option<u64>,
    stamp: Option<Stamp>,
}

struct Active {
    offer: UnroutedOffer,
    state: Option<PacketState>,
    protection: Option<Protection>,
}

pub(super) struct PreparedResponse {
    offer: UnroutedOffer,
    protection: Protection,
}

impl<'a> Streaming<'a> {
    pub(super) fn new(
        config: &EngineConfig,
        routes: &'a RouteTable,
        source: &'a mut dyn Iterator<Item = Result<UnroutedOffer>>,
        sink: &'a mut dyn StreamSink,
    ) -> Result<Self> {
        Self::with_input(config, routes, Input::Baseline(source), sink, None)
    }

    pub(super) fn new_hsf(
        config: &EngineConfig,
        routes: &'a RouteTable,
        source: &'a mut dyn Iterator<Item = Result<HsfStreamOffer>>,
        sink: &'a mut dyn StreamSink,
        input: HsfStreamingInput<'a>,
    ) -> Result<Self> {
        let HsfStreamingInput {
            prepared,
            stamps: stamp_file,
        } = input;
        stamp_file
            .set_len(0)
            .map_err(|error| format!("HSF stamp spool reset: {error}"))?;
        let protected = Protected {
            hsf: prepared.security,
            memory: prepared.memory,
            stamp_file,
            response_slots: prepared.response_slots,
            request_counts: Counts::default(),
            response_counts: Counts::default(),
        };
        Self::with_input(
            config,
            routes,
            Input::Protected(source),
            sink,
            Some(protected),
        )
    }

    fn with_input(
        config: &EngineConfig,
        routes: &'a RouteTable,
        mut source: Input<'a>,
        sink: &'a mut dyn StreamSink,
        protected: Option<Protected<'a>>,
    ) -> Result<Self> {
        // A packet occupies one slot, including a reservation during transit,
        // or is the current ingress candidate. Requests release their active
        // record before a best-effort response receives a new record.
        let response_slots = protected
            .as_ref()
            .and_then(|p| p.response_slots)
            .unwrap_or(0);
        let local = config.width
            * config.height
            * (config.injection_slots + config.reception_slots + response_slots + 2);
        let directional = config.links.len() as u64 * config.directional_slots;
        let active_limit = usize::try_from(local + directional + 1)
            .map_err(|_| "stream active packet limit overflow")?;
        let lookahead = next_offer(&mut source, routes, protected.as_ref())?;
        Ok(Self {
            source,
            routes,
            sink,
            lookahead,
            protected,
            active: BTreeMap::new(),
            next_id: 0,
            terminal_count: 0,
            active_limit,
            active_peak: 0,
        })
    }

    pub(super) fn next_cycle(&self) -> Option<u64> {
        self.lookahead.as_ref().map(|offer| offer.offer.cycle)
    }

    pub(super) fn take_at(&mut self, cycle: u64) -> Result<Option<(usize, usize)>> {
        if self.next_cycle() != Some(cycle) {
            return Ok(None);
        }
        let id = self.next_id;
        if id >= RESPONSE_OFFSET {
            return Err("stream request ID exceeds configured range".into());
        }
        let active = self.lookahead.take().expect("current offer exists");
        let position = active.offer.source as usize;
        self.lookahead = next_offer(&mut self.source, self.routes, self.protected.as_ref())?;
        self.next_id = id + 1;
        self.insert(id, active)?;
        Ok(Some((id, position)))
    }

    fn insert(&mut self, id: usize, active: Active) -> Result<()> {
        if self.active.len() >= self.active_limit {
            return Err("stream active packet budget exceeded".into());
        }
        if self.active.insert(id, active).is_some() {
            return Err("stream packet ID already active".into());
        }
        self.active_peak = self.active_peak.max(self.active.len());
        Ok(())
    }

    pub(super) fn is_protected(&self) -> bool {
        self.protected.is_some()
    }

    pub(super) fn reset(&mut self, tile: u64) {
        if let Some(protected) = &mut self.protected {
            protected.hsf.reset(tile);
        }
    }

    pub(super) fn control(&mut self, event: ControlEvent) -> Result<()> {
        self.sink.control(event)
    }

    pub(super) fn stamp(
        &mut self,
        packet: usize,
        mut stamp: Stamp,
        closed: bool,
    ) -> Result<Option<Refusal>> {
        let Some(protected) = &mut self.protected else {
            return Ok(None);
        };
        let active = self
            .active
            .get_mut(&packet)
            .ok_or("missing active HSF request")?;
        let metadata = active.protection.as_mut().ok_or("missing HSF metadata")?;
        let (record, refusal) = if closed {
            (None, Some(Refusal::Closed))
        } else {
            match metadata.origin {
                HsfStreamOrigin::Ingress(context) => {
                    match protected.hsf.issue(context, active.offer.destination) {
                        Some(identity) => {
                            stamp.identity = Some(identity);
                            (Some(stamp), None)
                        }
                        None => (None, Some(Refusal::PolicyDenied)),
                    }
                }
                HsfStreamOrigin::Replay(original) => {
                    if original >= packet {
                        return Err("stream replay must use an earlier original request".into());
                    }
                    let original_stamp = protected.read_stamp(original)?;
                    if let Some(previous) = original_stamp {
                        let [context, destination, _, _] = previous
                            .identity
                            .ok_or("missing original HSF stamp identity")?
                            .words();
                        if protected.hsf.source_for(context)? != active.offer.source
                            || destination != active.offer.destination
                        {
                            return Err("HSF replay envelope disagrees with original stamp".into());
                        }
                    }
                    let refusal = original_stamp
                        .is_none()
                        .then_some(Refusal::ReplayUnavailable);
                    metadata.stamp = original_stamp;
                    protected.write_stamp(packet, None)?;
                    return Ok(refusal);
                }
            }
        };
        metadata.stamp = record;
        protected.write_stamp(packet, record)?;
        Ok(refusal)
    }

    pub(super) fn stamp_and_endpoints(&self, packet: usize) -> Option<(Stamp, u64, u64)> {
        self.protected.as_ref()?;
        let active = self.active.get(&packet)?;
        let stamp = active.protection?.stamp?;
        let UnroutedOffer {
            source,
            destination,
            ..
        } = active.offer;
        Some(if packet < RESPONSE_OFFSET {
            (stamp, source, destination)
        } else {
            (stamp, destination, source)
        })
    }

    pub(super) fn validate_operation(&self, packet: usize) -> std::result::Result<(), Refusal> {
        let Some(protected) = &self.protected else {
            return Ok(());
        };
        let active = &self.active[&packet];
        protected.memory.validate_operation_for(
            active
                .protection
                .expect("active protected packet")
                .operation,
            active.offer.destination,
        )
    }

    pub(super) fn authorize(&self, packet: usize, epoch: u64) -> bool {
        let Some(protected) = &self.protected else {
            return true;
        };
        self.active[&packet].protection.is_some_and(|metadata| {
            metadata
                .stamp
                .and_then(|stamp| stamp.identity)
                .is_some_and(|identity| protected.hsf.allows(identity, metadata.operation, epoch))
        })
    }

    pub(super) fn replay_reason(&self, packet: usize) -> Option<DropReason> {
        let protected = self.protected.as_ref()?;
        let identity = self.active.get(&packet)?.protection?.stamp?.identity?;
        protected.hsf.check_replay(identity)
    }

    pub(super) fn complete(
        &mut self,
        packet: usize,
        tile: u64,
        cycle: u64,
    ) -> Result<Option<PreparedResponse>> {
        let Some(protected) = &mut self.protected else {
            return Ok(None);
        };
        if let Some(request) = packet.checked_sub(RESPONSE_OFFSET) {
            self.sink.confirmation(request as u64, cycle)?;
            return Ok(None);
        }
        let active = &self.active[&packet];
        let metadata = active.protection.ok_or("missing completed HSF metadata")?;
        let identity = metadata
            .stamp
            .and_then(|stamp| stamp.identity)
            .ok_or("missing completed HSF stamp")?;
        let commit = protected
            .memory
            .commit_operation(packet, tile, cycle, metadata.operation)?;
        protected.hsf.consume(identity);
        self.sink.commit(commit)?;
        Ok(metadata.response_bytes.map(|bytes| PreparedResponse {
            offer: UnroutedOffer {
                cycle,
                source: active.offer.destination,
                destination: active.offer.source,
                bytes,
            },
            protection: metadata,
        }))
    }

    pub(super) fn prepare_response(
        &mut self,
        request: usize,
        reply: PreparedResponse,
    ) -> Result<(usize, usize, bool)> {
        let slots = self
            .protected
            .as_ref()
            .and_then(|protected| protected.response_slots)
            .ok_or("stream response requested while responses are disabled")?
            as usize;
        let id = RESPONSE_OFFSET + request;
        let no_route = self
            .routes
            .path(reply.offer.source, reply.offer.destination)
            .is_empty();
        self.sink.response(request as u64, reply.offer)?;
        self.insert(
            id,
            Active {
                offer: reply.offer,
                state: None,
                protection: Some(reply.protection),
            },
        )?;
        Ok((id, slots, no_route))
    }

    pub(super) fn offer(&self, packet: usize) -> OfferView<'a> {
        let offer = self.active[&packet].offer;
        OfferView {
            cycle: offer.cycle,
            source: offer.source,
            destination: offer.destination,
            bytes: offer.bytes,
            route: RouteView::Compact(self.routes.path(offer.source, offer.destination)),
        }
    }

    pub(super) fn set_state(&mut self, packet: usize, state: PacketState) -> Result<()> {
        let packet = self
            .active
            .get_mut(&packet)
            .ok_or("stream state requires active packet")?;
        packet.state = Some(state);
        Ok(())
    }

    pub(super) fn record(&mut self, packet: usize, mut event: Event) -> Result<()> {
        event.packet = wire_id(packet);
        if let Some(protected) = &mut self.protected {
            let counts = if packet < RESPONSE_OFFSET {
                &mut protected.request_counts
            } else {
                &mut protected.response_counts
            };
            match event.kind {
                EventKind::Offered => increment(&mut counts.offered, "stream class offered")?,
                EventKind::Admitted { .. } => {
                    increment(&mut counts.admitted, "stream class admitted")?
                }
                EventKind::Refused { .. } => {
                    increment(&mut counts.refused, "stream class refused")?
                }
                EventKind::Delivered { .. } => {
                    increment(&mut counts.delivered, "stream class delivered")?
                }
                EventKind::Dropped { .. } => {
                    increment(&mut counts.dropped, "stream class dropped")?
                }
                _ => (),
            }
        }
        self.sink.event(event)?;
        if matches!(
            event.kind,
            super::EventKind::Delivered { .. }
                | super::EventKind::Refused { .. }
                | super::EventKind::Dropped { .. }
        ) {
            let state = self
                .active
                .remove(&packet)
                .and_then(|active| active.state)
                .ok_or("stream terminal event requires active packet state")?;
            self.sink.terminal(event.packet, state)?;
            increment(&mut self.terminal_count, "stream final packets")?;
        }
        Ok(())
    }

    pub(super) fn finish(
        mut self,
        mut counts: Counts,
        event_count: u64,
        last_progress_cycle: Option<u64>,
        horizon_cycles: u64,
    ) -> Result<StreamSummary> {
        if self.lookahead.is_some() {
            return Err("stream: unprocessed input at horizon".into());
        }
        let mut terminal_count = self.terminal_count;
        for (id, active) in self.active {
            let state = active
                .state
                .ok_or("stream active packet missing final state")?;
            match state {
                PacketState::PendingAdmission { .. } => {
                    increment(&mut counts.pending_admission, "pending admission")?
                }
                PacketState::Queued { .. }
                | PacketState::InTransit { .. }
                | PacketState::Reception { .. }
                | PacketState::InService { .. } => {
                    increment(&mut counts.in_flight, "in flight")?;
                }
                _ => return Err("stream finalized packet retained active state".into()),
            }
            if let Some(protected) = &mut self.protected {
                let class = if id < RESPONSE_OFFSET {
                    &mut protected.request_counts
                } else {
                    &mut protected.response_counts
                };
                if matches!(state, PacketState::PendingAdmission { .. }) {
                    increment(
                        &mut class.pending_admission,
                        "stream class pending admission",
                    )?;
                } else {
                    increment(&mut class.in_flight, "stream class in flight")?;
                }
            }
            self.sink.terminal(wire_id(id), state)?;
            increment(&mut terminal_count, "stream final packets")?;
        }
        if terminal_count != counts.offered {
            return Err("stream accounting: final state count differs from offered packets".into());
        }
        super::state::check_conservation(counts)?;
        let (request_counts, response_counts) = if let Some(protected) = self.protected {
            super::state::check_conservation(protected.request_counts)?;
            super::state::check_conservation(protected.response_counts)?;
            super::memory::check_totals(
                counts,
                protected.request_counts,
                protected.response_counts,
            )?;
            (
                Some(protected.request_counts),
                Some(protected.response_counts),
            )
        } else {
            (None, None)
        };
        Ok(StreamSummary {
            counts,
            event_count,
            terminal_count,
            last_progress_cycle,
            horizon_cycles,
            peak_active_packets: self.active_peak as u64,
            request_counts,
            response_counts,
        })
    }
}

pub(super) fn request_of_response(packet: usize) -> Option<usize> {
    packet.checked_sub(RESPONSE_OFFSET)
}

fn wire_id(packet: usize) -> u64 {
    request_of_response(packet).map_or(packet as u64, response_id)
}

impl Protected<'_> {
    fn seek_stamp(&mut self, id: usize) -> Result<()> {
        let offset = (id as u64)
            .checked_mul(STAMP_SIZE as u64)
            .ok_or("HSF stamp spool offset overflow")?;
        self.stamp_file
            .seek(SeekFrom::Start(offset))
            .map(|_| ())
            .map_err(|error| format!("HSF stamp spool seek: {error}"))
    }

    fn read_stamp(&mut self, id: usize) -> Result<Option<Stamp>> {
        self.seek_stamp(id)?;
        let mut bytes = [0; STAMP_SIZE];
        self.stamp_file
            .read_exact(&mut bytes)
            .map_err(|error| format!("HSF stamp spool read: {error}"))?;
        if bytes[0] == 0 {
            return Ok(None);
        }
        if bytes[0] != 1 {
            return Err("HSF stamp spool contains an invalid marker".into());
        }
        let mut words = [0; 7];
        for (word, chunk) in words.iter_mut().zip(bytes[1..].chunks_exact(8)) {
            *word = u64::from_le_bytes(chunk.try_into().expect("stamp word is eight bytes"));
        }
        let [source_generation, destination_generation, epoch, context, destination, generation, sequence] =
            words;
        let identity =
            self.hsf
                .identity_from_words([context, destination, generation, sequence])?;
        Ok(Some(Stamp {
            source_generation,
            destination_generation,
            epoch,
            identity: Some(identity),
        }))
    }

    fn write_stamp(&mut self, id: usize, stamp: Option<Stamp>) -> Result<()> {
        self.seek_stamp(id)?;
        let mut bytes = [0; STAMP_SIZE];
        if let Some(stamp) = stamp {
            bytes[0] = 1;
            let [context, destination, generation, sequence] = stamp
                .identity
                .ok_or("HSF stamp spool requires protected identity")?
                .words();
            let words = [
                stamp.source_generation,
                stamp.destination_generation,
                stamp.epoch,
                context,
                destination,
                generation,
                sequence,
            ];
            for (word, chunk) in words.into_iter().zip(bytes[1..].chunks_exact_mut(8)) {
                chunk.copy_from_slice(&word.to_le_bytes());
            }
        }
        self.stamp_file
            .write_all(&bytes)
            .map_err(|error| format!("HSF stamp spool write: {error}"))
    }
}

fn next_offer(
    source: &mut Input<'_>,
    routes: &RouteTable,
    protected: Option<&Protected<'_>>,
) -> Result<Option<Active>> {
    let next = match source {
        Input::Baseline(source) => source.next().transpose()?.map(|offer| Active {
            offer,
            state: None,
            protection: None,
        }),
        Input::Protected(source) => source.next().transpose()?.map(|offer| Active {
            offer: offer.offer,
            state: None,
            protection: Some(Protection {
                operation: offer.operation,
                origin: offer.origin,
                response_bytes: offer.response_bytes,
                stamp: None,
            }),
        }),
    };
    if let Some(active) = &next {
        let offer = active.offer;
        if !routes.is_planned(offer.source, offer.destination) {
            return Err("stream trace changed after preflight: unplanned route pair".into());
        }
        if let Some(metadata) = active.protection {
            if let HsfStreamOrigin::Ingress(context) = metadata.origin {
                let scope = protected.ok_or("missing HSF stream configuration")?;
                if scope.hsf.source_for(context)? != offer.source {
                    return Err("HSF stream source disagrees with trusted binding".into());
                }
            }
            if metadata.response_bytes.is_some()
                && !routes.is_planned(offer.destination, offer.source)
            {
                return Err(
                    "stream trace changed after preflight: unplanned response route pair".into(),
                );
            }
        }
    }
    Ok(next)
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;

    use crate::engine::{run_stream, Event, Link};
    use crate::routing::{run_routed, RoutePlanner, RoutingMode};

    use super::{EngineConfig, PacketState, Result, StreamSink, UnroutedOffer};

    #[derive(Default)]
    struct TestSink {
        events: Vec<Event>,
        packets: BTreeMap<u64, PacketState>,
    }

    impl StreamSink for TestSink {
        fn event(&mut self, event: Event) -> Result<()> {
            self.events.push(event);
            Ok(())
        }

        fn terminal(&mut self, id: u64, state: PacketState) -> Result<()> {
            assert!(self.packets.insert(id, state).is_none());
            Ok(())
        }
    }

    #[test]
    fn both_collectors_share_exact_events_and_packet_states() {
        let config = EngineConfig {
            width: 2,
            height: 1,
            links: vec![Link {
                from: 0,
                to: 1,
                bytes_per_cycle: 8,
                latency_cycles: 2,
            }],
            injection_slots: 1,
            directional_slots: 1,
            reception_slots: 1,
            ingress_cycles: 1,
            service_cycles: 1,
            horizon_cycles: 9,
        };
        let offers = [
            UnroutedOffer {
                cycle: 0,
                source: 0,
                destination: 1,
                bytes: 8,
            },
            UnroutedOffer {
                cycle: 0,
                source: 0,
                destination: 1,
                bytes: 8,
            },
            UnroutedOffer {
                cycle: 1,
                source: 1,
                destination: 0,
                bytes: 8,
            },
            UnroutedOffer {
                cycle: 2,
                source: 1,
                destination: 1,
                bytes: 8,
            },
            UnroutedOffer {
                cycle: 6,
                source: 0,
                destination: 1,
                bytes: 16,
            },
            UnroutedOffer {
                cycle: 8,
                source: 0,
                destination: 1,
                bytes: 8,
            },
        ];
        let ordinary = run_routed(&config, RoutingMode::Xy, &[], &offers).unwrap();
        assert!(ordinary.counts.refused > 0);
        assert!(ordinary.counts.delivered > 0);
        assert!(ordinary.counts.in_flight > 0);
        assert!(ordinary.counts.pending_admission > 0);

        let planner = RoutePlanner::new(&config, RoutingMode::Xy, &[]).unwrap();
        let mut builder = planner.route_builder().unwrap();
        for offer in offers {
            builder.plan(offer.source, offer.destination).unwrap();
        }
        let mut streamed = TestSink::default();
        let summary = run_stream(
            &config,
            &builder.finish(),
            &mut offers.into_iter().map(Ok),
            &mut streamed,
        )
        .unwrap();
        assert_eq!(streamed.events, ordinary.events);
        assert_eq!(
            streamed.packets.into_values().collect::<Vec<_>>(),
            ordinary.packets
        );
        assert_eq!(summary.counts, ordinary.counts);
        assert_eq!(summary.event_count as usize, ordinary.events.len());
        assert_eq!(summary.last_progress_cycle, ordinary.last_progress_cycle);
    }
    #[test]
    fn hsf_stream_matches_collector_after_replay_and_revocation() {
        use std::fs::{self, File};

        use crate::engine::{
            run_hsf, run_hsf_stream, Commit, Control, ControlAction, ControlEvent, HsfConfig,
            HsfContext, HsfOffer, HsfOperation, HsfRule, HsfStreamOffer, HsfStreamOrigin,
            HsfStreamingInput, MemoryCommand, MemoryObject, MemoryOffer, MemoryOperation,
        };

        #[derive(Default)]
        struct ProtectedSink {
            transport: TestSink,
            controls: Vec<ControlEvent>,
            commits: Vec<Commit>,
            confirmations: BTreeMap<u64, u64>,
            responses: Vec<(u64, UnroutedOffer)>,
        }

        impl StreamSink for ProtectedSink {
            fn event(&mut self, event: Event) -> Result<()> {
                self.transport.event(event)
            }

            fn terminal(&mut self, packet: u64, state: PacketState) -> Result<()> {
                self.transport.terminal(packet, state)
            }

            fn control(&mut self, event: ControlEvent) -> Result<()> {
                self.controls.push(event);
                Ok(())
            }

            fn commit(&mut self, event: Commit) -> Result<()> {
                self.commits.push(event);
                Ok(())
            }

            fn confirmation(&mut self, request: u64, cycle: u64) -> Result<()> {
                assert!(self.confirmations.insert(request, cycle).is_none());
                Ok(())
            }

            fn response(&mut self, request: u64, response: UnroutedOffer) -> Result<()> {
                self.responses.push((request, response));
                Ok(())
            }
        }

        let config = EngineConfig {
            width: 2,
            height: 1,
            links: vec![
                Link {
                    from: 0,
                    to: 1,
                    bytes_per_cycle: 8,
                    latency_cycles: 2,
                },
                Link {
                    from: 1,
                    to: 0,
                    bytes_per_cycle: 8,
                    latency_cycles: 2,
                },
            ],
            injection_slots: 1,
            directional_slots: 1,
            reception_slots: 1,
            ingress_cycles: 0,
            service_cycles: 0,
            horizon_cycles: 40,
        };
        let controls = vec![
            Control {
                cycle: 20,
                action: ControlAction::Revoke { epoch: 1 },
            },
            Control {
                cycle: 25,
                action: ControlAction::Reset { tile: 1 },
            },
            Control {
                cycle: 26,
                action: ControlAction::Restore { tile: 1 },
            },
        ];
        let settings = HsfConfig {
            initial_epoch: 0,
            contexts_per_destination: 1,
            replay_window: 8,
            contexts: vec![HsfContext {
                id: 3,
                source: 0,
                domain: 4,
                generation: 5,
                destinations: vec![1],
            }],
            rules: vec![HsfRule {
                domain: 4,
                object: 1,
                operation: HsfOperation::Write,
                start_byte: 0,
                end_byte: 8,
                start_epoch: 0,
                end_epoch: 2,
            }],
            controls,
            response_slots: Some(1),
        };
        let objects = [MemoryObject {
            id: 1,
            owner: 1,
            size_bytes: 8,
            initial_value: 0,
        }];
        let operation = MemoryOperation {
            object: 1,
            offset: 0,
            size: 8,
            command: MemoryCommand::Write { value: 9 },
        };
        let make_offer = |cycle| MemoryOffer {
            cycle,
            source: 0,
            destination: 1,
            bytes: 8,
            operation,
            response_bytes: Some(8),
        };
        let offers = [
            HsfOffer::Request {
                ingress: 3,
                request: make_offer(0),
            },
            HsfOffer::Replay {
                original: 0,
                cycle: 12,
            },
            HsfOffer::Request {
                ingress: 3,
                request: make_offer(17),
            },
            HsfOffer::Request {
                ingress: 3,
                request: make_offer(25),
            },
            HsfOffer::Replay {
                original: 3,
                cycle: 28,
            },
        ];
        let collector =
            run_hsf(&config, RoutingMode::Xy, &[], &objects, &offers, &settings).unwrap();
        let planner = RoutePlanner::new(&config, RoutingMode::Xy, &[]).unwrap();
        let mut builder = planner.route_builder().unwrap();
        builder.plan(0, 1).unwrap();
        builder.plan(1, 0).unwrap();
        let routes = builder.finish();
        let mut source = offers.into_iter().map(|offer| {
            let (origin, request) = match offer {
                HsfOffer::Request { ingress, request } => {
                    (HsfStreamOrigin::Ingress(ingress), request)
                }
                HsfOffer::Replay { original, cycle } => {
                    (HsfStreamOrigin::Replay(original), make_offer(cycle))
                }
            };
            Ok(HsfStreamOffer {
                offer: UnroutedOffer {
                    cycle: request.cycle,
                    source: request.source,
                    destination: request.destination,
                    bytes: request.bytes,
                },
                operation: request.operation,
                origin,
                response_bytes: request.response_bytes,
            })
        });
        let spool =
            std::env::temp_dir().join(format!("swsc-hsf-engine-test-{}", std::process::id()));
        let mut stamps = File::options()
            .read(true)
            .write(true)
            .create_new(true)
            .open(&spool)
            .unwrap();
        let mut sink = ProtectedSink::default();
        let result = run_hsf_stream(
            &config,
            &routes,
            &mut source,
            &mut sink,
            HsfStreamingInput {
                prepared: super::super::prepare_hsf_stream(&config, &objects, &settings)
                    .expect("prepare HSF fixture"),
                stamps: &mut stamps,
            },
        );
        let spool_bytes = stamps.metadata().unwrap().len();
        drop(stamps);
        fs::remove_file(spool).unwrap();
        let result = result.unwrap();
        assert_eq!(spool_bytes, offers.len() as u64 * super::STAMP_SIZE as u64);
        assert_eq!(sink.transport.events, collector.engine.events);
        assert_eq!(sink.controls, collector.engine.controls);
        assert_eq!(sink.commits, collector.commits);
        assert_eq!(result.request_counts, Some(collector.request_counts));
        assert_eq!(result.response_counts, Some(collector.response_counts));
        for (id, state) in collector.engine.packets.iter().enumerate() {
            assert_eq!(sink.transport.packets[&(id as u64)], *state);
        }
        assert_eq!(sink.responses.len(), collector.responses.len());
        for (header, response) in sink.responses.iter().zip(&collector.responses) {
            assert_eq!(
                (
                    header.0,
                    header.1.source,
                    header.1.destination,
                    header.1.bytes
                ),
                (
                    response.request_id,
                    response.source,
                    response.destination,
                    response.bytes
                )
            );
            assert_eq!(sink.transport.packets[&response.id], response.state);
        }
        assert_eq!(sink.confirmations.len(), 1);
        assert_eq!(sink.confirmations[&0], 5);
    }
}
