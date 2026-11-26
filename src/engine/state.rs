use std::collections::{BTreeMap, VecDeque};

use super::hsf::{refusal, Identity, Origin};
use super::memory::{response_id, Memory, MemoryOutput};
use super::offers::{OfferView, Offers};
use super::streaming::{request_of_response, StreamSummary, Streaming};
use super::validate::Topology;
use super::{
    cycle_after, link_timing, Control, ControlAction, ControlEvent, Counts, DropReason,
    EngineConfig, EngineResult, Event, EventKind, InputPort, PacketState, Phase, Refusal,
};
use crate::Result;

type Packet = usize;

#[derive(Debug, Clone, Copy)]
struct Queued {
    id: Packet,
    hop: usize,
    ready_cycle: u64,
}

#[derive(Debug, Clone, Copy)]
struct Busy {
    packet: Packet,
    due: u64,
}

#[derive(Default)]
struct Tile {
    inputs: [VecDeque<Queued>; InputPort::ALL.len()],
    reception: VecDeque<Packet>,
    admission: Option<Busy>,
    service: Option<Busy>,
    reserved: [usize; 4],
    busy_until: [u64; 4],
    link_cursor: [Option<InputPort>; 4],
    eject_cursor: Option<InputPort>,
    closed: bool,
    generation: u64,
}

#[derive(Clone, Copy)]
pub(super) struct Stamp {
    pub(super) source_generation: u64,
    pub(super) destination_generation: u64,
    pub(super) epoch: u64,
    pub(super) identity: Option<Identity>,
}

struct Grant {
    from: usize,
    to: usize,
    out: InputPort,
    input: InputPort,
    packet: Queued,
    reuse_cycle: u64,
    arrival_cycle: u64,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Arrival {
    cycle: u64,
    target: usize,
    origin: usize,
    id: Packet,
}

pub(super) struct Simulation<'a> {
    config: &'a EngineConfig,
    memory: Option<Memory>,
    offers: Offers<'a>,
    topology: Topology,
    tiles: Vec<Tile>,
    offers_by_cycle: Vec<Packet>,
    offer_index: usize,
    arrivals: BTreeMap<Arrival, Queued>,
    states: Vec<Option<PacketState>>,
    events: Vec<Event>,
    next_sequence: u64,
    stream: Option<Streaming<'a>>,
    counts: Counts,
    control_agenda: Vec<(usize, Control)>,
    control_index: usize,
    control_events: Vec<ControlEvent>,
    stamps: Vec<Option<Stamp>>,
    epoch: u64,
    last_progress: Option<u64>,
}

impl<'a> Simulation<'a> {
    pub(super) fn new(
        config: &'a EngineConfig,
        offers: Offers<'a>,
        topology: Topology,
        control_agenda: Vec<(usize, Control)>,
        memory: Option<Memory>,
    ) -> Result<Self> {
        let mut offers_by_cycle = Vec::new();
        offers_by_cycle
            .try_reserve_exact(offers.len())
            .map_err(|error| error.to_string())?;
        offers_by_cycle.extend(0..offers.len());
        offers_by_cycle
            .sort_unstable_by_key(|&id| (offers.request(id).cycle, offers.request(id).source, id));
        let mut states = Vec::new();
        let packet_slots = if memory.is_some() {
            offers
                .len()
                .checked_mul(2)
                .ok_or("packet state capacity overflow")?
        } else {
            offers.len()
        };
        states
            .try_reserve_exact(packet_slots)
            .map_err(|error| error.to_string())?;
        states.resize(packet_slots, None);
        let mut stamps = Vec::new();
        if !control_agenda.is_empty() || memory.as_ref().is_some_and(|memory| memory.hsf.is_some())
        {
            stamps
                .try_reserve_exact(offers.len())
                .map_err(|error| error.to_string())?;
            stamps.resize(offers.len(), None);
        }
        Ok(Self {
            config,
            memory,
            offers,
            tiles: (0..topology.len()).map(|_| Tile::default()).collect(),
            topology,
            offers_by_cycle,
            offer_index: 0,
            arrivals: BTreeMap::new(),
            states,
            events: Vec::new(),
            next_sequence: 0,
            stream: None,
            counts: Counts::default(),
            control_agenda,
            control_index: 0,
            control_events: Vec::new(),
            stamps,
            epoch: 0,
            last_progress: None,
        })
    }

    pub(super) fn with_epoch(mut self, epoch: u64) -> Self {
        self.epoch = epoch;
        self
    }

    pub(super) fn run(mut self) -> Result<(EngineResult, Option<MemoryOutput>)> {
        self.execute()?;
        self.finish()
    }

    pub(super) fn run_streaming(mut self, stream: Streaming<'a>) -> Result<StreamSummary> {
        self.stream = Some(stream);
        self.execute()?;
        self.stream
            .take()
            .ok_or("stream: missing execution state")?
            .finish(
                self.counts,
                self.next_sequence,
                self.last_progress,
                self.config.horizon_cycles,
            )
    }

    fn execute(&mut self) -> Result<()> {
        let mut wake = self.next_timed_cycle(None);
        while let Some(cycle) = wake.filter(|&cycle| cycle < self.config.horizon_cycles) {
            let before = self.next_sequence;
            self.controls(cycle)?;
            self.arrive(cycle)?;
            self.destination(cycle)?;
            self.ingress(cycle)?;
            self.arbitrate(cycle)?;
            let progressed = self.next_sequence != before;
            if progressed {
                self.last_progress = Some(cycle);
            }
            let retry = progressed
                .then(|| cycle_after(cycle, 1, "progress retry"))
                .transpose()?;
            wake = self
                .next_timed_cycle(Some(cycle))
                .into_iter()
                .chain(retry)
                .min();
        }
        Ok(())
    }

    fn next_timed_cycle(&self, after: Option<u64>) -> Option<u64> {
        let offer = if let Some(stream) = &self.stream {
            stream.next_cycle()
        } else {
            self.offers_by_cycle
                .get(self.offer_index)
                .map(|&id| self.offers.request(id).cycle)
        };
        let arrival = self
            .arrivals
            .first_key_value()
            .map(|(event, _)| event.cycle);
        let control = self
            .control_agenda
            .get(self.control_index)
            .map(|(_, control)| control.cycle);
        let timers = self.tiles.iter().flat_map(|tile| {
            tile.admission
                .map(|busy| busy.due)
                .into_iter()
                .chain(tile.service.map(|busy| busy.due))
                .chain(tile.busy_until)
        });
        offer
            .into_iter()
            .chain(arrival)
            .chain(control)
            .chain(timers)
            .filter(|&time| after.is_none_or(|cycle| time > cycle))
            .min()
    }

    fn controls(&mut self, cycle: u64) -> Result<()> {
        while let Some(&(id, control)) = self.control_agenda.get(self.control_index) {
            if control.cycle != cycle {
                break;
            }
            let sequence = self.take_sequence()?;
            match control.action {
                ControlAction::Reset { tile } => {
                    let endpoint = &mut self.tiles[tile as usize];
                    let generation = endpoint
                        .generation
                        .checked_add(1)
                        .ok_or("control generation overflow")?;
                    endpoint.closed = true;
                    endpoint.generation = generation;
                    if let Some(hsf) = self.memory.as_mut().and_then(|memory| memory.hsf.as_mut()) {
                        hsf.reset(tile);
                    }
                    if let Some(stream) = &mut self.stream {
                        stream.reset(tile);
                    }
                }
                ControlAction::Restore { tile } => self.tiles[tile as usize].closed = false,
                ControlAction::Revoke { epoch } => self.epoch = epoch,
            }
            self.control_index = self
                .control_index
                .checked_add(1)
                .ok_or("control agenda index overflow")?;
            let event = ControlEvent {
                control,
                id: id as u64,
                sequence,
            };
            if let Some(stream) = &mut self.stream {
                stream.control(event)?;
            } else {
                self.control_events
                    .try_reserve(1)
                    .map_err(|error| format!("control trace allocation: {error}"))?;
                self.control_events.push(event);
            }
        }
        Ok(())
    }

    fn stamp(&mut self, id: Packet) -> Result<Option<Refusal>> {
        if self.stamps.is_empty() && !self.stream.as_ref().is_some_and(Streaming::is_protected) {
            return Ok(None);
        }
        let offer = self.offer(id);
        let source = &self.tiles[offer.source as usize];
        let destination = &self.tiles[offer.destination as usize];
        let mut stamp = Stamp {
            source_generation: source.generation,
            destination_generation: destination.generation,
            epoch: self.epoch,
            identity: None,
        };
        let closed = source.closed || destination.closed;
        if let Some(stream) = &mut self.stream {
            return stream.stamp(id, stamp, closed);
        }
        if closed {
            return Ok(Some(Refusal::Closed));
        }

        if let Some(hsf) = self.memory.as_mut().and_then(|memory| memory.hsf.as_mut()) {
            match hsf.origins[id] {
                Origin::Context(context) => match hsf.issue(context, offer.destination) {
                    Some(identity) => stamp.identity = Some(identity),
                    None => return Ok(Some(Refusal::PolicyDenied)),
                },
                Origin::Replay(original) => {
                    self.stamps[id] = self.stamps[original];
                    return Ok(self.stamps[id]
                        .is_none()
                        .then_some(Refusal::ReplayUnavailable));
                }
            }
        }
        self.stamps[id] = Some(stamp);
        Ok(None)
    }

    fn stale(&self, request: Packet) -> Option<DropReason> {
        let (stamp, source, destination) = if let Some(stream) = &self.stream {
            stream.stamp_and_endpoints(request)?
        } else {
            let stamp = self.stamps.get(request).copied().flatten()?;
            let offer = self.offers.request(request);
            (stamp, offer.source, offer.destination)
        };
        let source = &self.tiles[source as usize];
        let destination = &self.tiles[destination as usize];
        if stamp.source_generation != source.generation
            || stamp.destination_generation != destination.generation
        {
            Some(DropReason::StaleSession)
        } else if source.closed || destination.closed {
            Some(DropReason::Closed)
        } else if stamp.epoch != self.epoch {
            Some(DropReason::StaleEpoch)
        } else {
            None
        }
    }

    fn identity(&self, request: Packet) -> Option<Identity> {
        self.stamps.get(request).copied().flatten()?.identity
    }

    fn authorize(&self, request: Packet) -> bool {
        if let Some(stream) = &self.stream {
            return stream.authorize(request, self.epoch);
        }
        let Some(memory) = &self.memory else {
            return true;
        };
        let Some(hsf) = &memory.hsf else {
            return true;
        };
        self.identity(request)
            .is_some_and(|identity| hsf.allows(identity, memory.operations[request], self.epoch))
    }

    fn denied_at_destination(&self, request: Packet, response: bool) -> Option<DropReason> {
        if let Some(reason) = self.stale(request) {
            return Some(reason);
        }
        if !self.authorize(request) {
            return Some(DropReason::PolicyDenied);
        }
        if response {
            return None;
        }
        if let Some(stream) = &self.stream {
            return stream.replay_reason(request);
        }
        let hsf = self.memory.as_ref()?.hsf.as_ref()?;
        hsf.check_replay(self.identity(request)?)
    }

    fn arrive(&mut self, cycle: u64) -> Result<()> {
        while let Some((&event, _)) = self.arrivals.first_key_value() {
            if event.cycle != cycle {
                break;
            }
            let port =
                InputPort::direction(self.config.width, event.target as u64, event.origin as u64)
                    .ok_or("arrival: invalid route direction")?;
            let ready_cycle = cycle_after(cycle, 1, "arrival eligibility")?;
            let tile = &mut self.tiles[event.target];
            let input = port.index();
            let reserved = tile.reserved[input]
                .checked_sub(1)
                .ok_or("arrival: missing reservation")?;
            let (_, mut packet) = self.arrivals.pop_first().ok_or("arrival: missing event")?;
            packet.ready_cycle = ready_cycle;
            tile.reserved[input] = reserved;
            tile.inputs[input].push_back(packet);
            self.set_state(
                event.id,
                PacketState::Queued {
                    tile: event.target as u64,
                    port,
                },
            )?;
            self.record(
                cycle,
                Phase::Arrival,
                event.id,
                EventKind::Arrived {
                    from: event.origin as u64,
                    to: event.target as u64,
                },
            )?;
        }
        Ok(())
    }

    fn destination(&mut self, cycle: u64) -> Result<()> {
        for position in 0..self.tiles.len() {
            if let Some(service) = self.tiles[position]
                .service
                .filter(|state| state.due == cycle)
            {
                self.complete(cycle, position, service.packet)?;
            }
            self.eject(cycle, position)?;
            let tile = &mut self.tiles[position];
            if tile.service.is_some() {
                continue;
            }
            let Some(&packet) = tile.reception.front() else {
                continue;
            };
            let completion_cycle =
                cycle_after(cycle, self.config.service_cycles, "destination service")?;
            tile.reception.pop_front();
            tile.service = Some(Busy {
                packet,
                due: completion_cycle,
            });
            self.set_state(
                packet,
                PacketState::InService {
                    tile: position as u64,
                    due_cycle: completion_cycle,
                },
            )?;
            self.record(
                cycle,
                Phase::Destination,
                packet,
                EventKind::ServiceStarted {
                    tile: position as u64,
                    completion_cycle,
                },
            )?;
            if completion_cycle == cycle {
                self.complete(cycle, position, packet)?;
            }
        }
        Ok(())
    }

    fn complete(&mut self, cycle: u64, position: usize, packet: Packet) -> Result<()> {
        let response = if self.stream.is_some() {
            request_of_response(packet)
        } else if self.memory.is_some() {
            packet.checked_sub(self.offers.len())
        } else {
            None
        };
        let request = response.unwrap_or(packet);
        let decision_id = if self.stream.is_some() {
            packet
        } else {
            request
        };
        if let Some(reason) = self.denied_at_destination(decision_id, response.is_some()) {
            self.tiles[position].service = None;
            let tile = position as u64;
            self.set_state(
                packet,
                PacketState::Dropped {
                    tile,
                    cycle,
                    reason,
                },
            )?;
            increment(&mut self.counts.dropped, "dropped")?;
            return self.record(
                cycle,
                Phase::Destination,
                packet,
                EventKind::Dropped { tile, reason },
            );
        }
        let identity = self.identity(request);
        if let Some(memory) = &mut self.memory {
            if response.is_some() {
                memory.confirm(request, cycle);
            } else {
                memory.commit(request, position as u64, cycle)?;
                if let (Some(hsf), Some(identity)) = (&mut memory.hsf, identity) {
                    hsf.consume(identity);
                }
            }
        }
        let prepared_reply = self
            .stream
            .as_mut()
            .map(|stream| stream.complete(packet, position as u64, cycle))
            .transpose()?
            .flatten();
        self.tiles[position].service = None;
        self.set_state(
            packet,
            PacketState::Delivered {
                tile: position as u64,
                cycle,
            },
        )?;
        increment(&mut self.counts.delivered, "delivered")?;
        self.record(
            cycle,
            Phase::Destination,
            packet,
            EventKind::Delivered {
                tile: position as u64,
            },
        )?;
        if let Some(reply) = prepared_reply {
            let stream = self.stream.as_mut().ok_or("missing HSF response stream")?;
            let (reply, slots, no_route) = stream.prepare_response(packet, reply)?;
            self.enqueue_response(cycle, position, reply, slots, no_route)?;
        } else if packet < self.offers.len() {
            self.respond(cycle, position, packet)?;
        }
        Ok(())
    }

    fn respond(&mut self, cycle: u64, position: usize, request: Packet) -> Result<()> {
        let Some(memory) = &self.memory else {
            return Ok(());
        };
        let Some(reply) = &memory.reply_offers[request] else {
            return Ok(());
        };
        let packet = self
            .offers
            .len()
            .checked_add(request)
            .ok_or("response packet index overflow")?;
        let slots = memory.response_slots;
        let no_route = self.offers.planned(reply).route.is_empty();
        self.enqueue_response(cycle, position, packet, slots, no_route)
    }

    fn enqueue_response(
        &mut self,
        cycle: u64,
        position: usize,
        packet: Packet,
        slots: usize,
        no_route: bool,
    ) -> Result<()> {
        let port = InputPort::ResponseInjection;
        let ready_cycle = cycle_after(cycle, 1, "response eligibility")?;
        increment(&mut self.counts.offered, "responses offered")?;
        self.record(cycle, Phase::Destination, packet, EventKind::Offered)?;
        let queue = &mut self.tiles[position].inputs[port.index()];
        let refusal = if no_route {
            Some(Refusal::NoRoute)
        } else if queue.len() >= slots {
            Some(Refusal::ResponseQueueFull)
        } else {
            None
        };
        if let Some(reason) = refusal {
            return self.record_refusal(cycle, Phase::Destination, packet, reason);
        }
        queue.push_back(Queued {
            id: packet,
            hop: 0,
            ready_cycle,
        });
        self.set_state(
            packet,
            PacketState::Queued {
                tile: position as u64,
                port,
            },
        )?;
        increment(&mut self.counts.admitted, "responses admitted")?;
        self.record(
            cycle,
            Phase::Destination,
            packet,
            EventKind::Admitted {
                tile: position as u64,
            },
        )
    }

    fn offer(&self, packet: Packet) -> OfferView<'a> {
        if let Some(stream) = &self.stream {
            return stream.offer(packet);
        }
        if let Some(request) = packet.checked_sub(self.offers.len()) {
            let reply = self
                .memory
                .as_ref()
                .and_then(|memory| memory.reply_offers[request].as_ref())
                .expect("only queued responses with a routing plan can enter transport");
            self.offers.planned(reply)
        } else {
            self.offers.request(packet)
        }
    }

    fn eject(&mut self, cycle: u64, position: usize) -> Result<()> {
        let tile = &self.tiles[position];
        if tile.reception.len() as u64 >= self.config.reception_slots {
            return Ok(());
        }
        let winner = selections(tile.eject_cursor).find(|&port| {
            tile.inputs[port.index()].front().is_some_and(|packet| {
                let offer = self.offer(packet.id);
                offer.destination == position as u64
                    && (!matches!(port, InputPort::Injection | InputPort::ResponseInjection)
                        || packet.ready_cycle <= cycle)
            })
        });
        let Some(port) = winner else { return Ok(()) };
        let tile = &mut self.tiles[position];
        let packet = tile.inputs[port.index()]
            .pop_front()
            .ok_or("ejection: missing head")?
            .id;
        tile.eject_cursor = Some(port);
        tile.reception.push_back(packet);
        self.set_state(
            packet,
            PacketState::Reception {
                tile: position as u64,
            },
        )?;
        self.record(
            cycle,
            Phase::Destination,
            packet,
            EventKind::Ejected {
                tile: position as u64,
            },
        )
    }

    fn ingress(&mut self, cycle: u64) -> Result<()> {
        for position in 0..self.tiles.len() {
            if let Some(pending) = self.tiles[position]
                .admission
                .filter(|state| state.due == cycle)
            {
                self.tiles[position].admission = None;
                self.admit(cycle, position, pending.packet)?;
            }
        }
        while let Some((id, position)) = self.next_offer_at(cycle)? {
            increment(&mut self.counts.offered, "offered")?;
            self.record(cycle, Phase::Ingress, id, EventKind::Offered)?;
            if let Some(reason) = self.stamp(id)? {
                self.refuse(cycle, id, reason)?;
            } else if self.config.ingress_cycles == 0 {
                self.admit(cycle, position, id)?;
            } else if self.tiles[position].admission.is_some() {
                self.refuse(cycle, id, Refusal::AdmissionFull)?;
            } else {
                let due_cycle =
                    cycle_after(cycle, self.config.ingress_cycles, "ingress validation")?;
                self.tiles[position].admission = Some(Busy {
                    packet: id,
                    due: due_cycle,
                });
                self.set_state(
                    id,
                    PacketState::PendingAdmission {
                        tile: position as u64,
                        due_cycle,
                    },
                )?;
                self.record(
                    cycle,
                    Phase::Ingress,
                    id,
                    EventKind::PendingAdmission {
                        tile: position as u64,
                    },
                )?;
            }
        }
        Ok(())
    }

    fn next_offer_at(&mut self, cycle: u64) -> Result<Option<(Packet, usize)>> {
        if let Some(stream) = &mut self.stream {
            return stream.take_at(cycle);
        }
        let Some(&id) = self.offers_by_cycle.get(self.offer_index) else {
            return Ok(None);
        };
        let offer = self.offers.request(id);
        if offer.cycle != cycle {
            return Ok(None);
        }
        self.offer_index = self
            .offer_index
            .checked_add(1)
            .ok_or("ingress: offer index overflow")?;
        Ok(Some((id, offer.source as usize)))
    }

    fn admit(&mut self, cycle: u64, position: usize, id: Packet) -> Result<()> {
        if let Some(reason) = self.stale(id) {
            return self.refuse(cycle, id, refusal(reason));
        }
        if let Some(memory) = &self.memory {
            if let Err(reason) = memory.validate_operation(id, self.offers.request(id).destination)
            {
                return self.refuse(cycle, id, reason);
            }
        }
        if let Some(stream) = &self.stream {
            if let Err(reason) = stream.validate_operation(id) {
                return self.refuse(cycle, id, reason);
            }
        }
        if !self.authorize(id) {
            return self.refuse(cycle, id, Refusal::PolicyDenied);
        }
        let offer = self.offer(id);
        if offer.route.is_empty() {
            return self.refuse(cycle, id, Refusal::NoRoute);
        }
        let is_local = offer.source == offer.destination;
        let port = InputPort::Injection;
        let queue = &mut self.tiles[position].inputs[port.index()];
        if queue.len() as u64 >= self.config.injection_slots {
            return self.refuse(cycle, id, Refusal::InjectionFull);
        }
        let ready_cycle = if is_local {
            cycle_after(cycle, 1, "local delivery eligibility")?
        } else {
            cycle
        };
        queue.push_back(Queued {
            id,
            hop: 0,
            ready_cycle,
        });
        self.set_state(
            id,
            PacketState::Queued {
                tile: position as u64,
                port,
            },
        )?;
        increment(&mut self.counts.admitted, "admitted")?;
        self.record(
            cycle,
            Phase::Ingress,
            id,
            EventKind::Admitted {
                tile: position as u64,
            },
        )
    }

    fn refuse(&mut self, cycle: u64, id: Packet, reason: Refusal) -> Result<()> {
        self.record_refusal(cycle, Phase::Ingress, id, reason)
    }

    fn record_refusal(
        &mut self,
        cycle: u64,
        phase: Phase,
        id: Packet,
        reason: Refusal,
    ) -> Result<()> {
        self.set_state(id, PacketState::Refused { cycle, reason })?;
        increment(&mut self.counts.refused, "refused")?;
        self.record(cycle, phase, id, EventKind::Refused { reason })
    }

    fn arbitrate(&mut self, cycle: u64) -> Result<()> {
        let mut grants = Vec::new();
        // Read capacities and queue heads before applying any phase-4 grants.
        for (position, tile) in self.tiles.iter().enumerate() {
            let mut used_inputs = [false; InputPort::ALL.len()];
            for out in InputPort::ALL[..4].iter().copied() {
                let output = out.index();
                let Some(link) = self.topology[position][output] else {
                    continue;
                };
                let remote = &self.tiles[link.to as usize];
                let remote_port = out.opposite().index();
                if tile.busy_until[output] > cycle
                    || (remote.inputs[remote_port].len() + remote.reserved[remote_port]) as u64
                        >= self.config.directional_slots
                {
                    continue;
                }
                let mut candidates = selections(tile.link_cursor[output])
                    .filter(|port| !used_inputs[port.index()])
                    .filter_map(|port| {
                        tile.inputs[port.index()]
                            .front()
                            .map(|&packet| (port, packet))
                    });
                let candidate = candidates.find(|(_, packet)| {
                    packet.ready_cycle <= cycle
                        && self.offer(packet.id).route.get(packet.hop + 1) == Some(link.to)
                });
                let Some((input, packet)) = candidate else {
                    continue;
                };
                let (reuse_cycle, arrival_cycle) = link_timing(
                    cycle,
                    self.offer(packet.id).bytes,
                    link.bytes_per_cycle,
                    link.latency_cycles,
                )?;
                used_inputs[input.index()] = true;
                grants.push(Grant {
                    from: position,
                    to: link.to as usize,
                    out,
                    input,
                    packet,
                    reuse_cycle,
                    arrival_cycle,
                });
            }
        }
        for grant in grants {
            self.apply_grant(cycle, grant)?;
        }
        Ok(())
    }

    fn apply_grant(&mut self, cycle: u64, grant: Grant) -> Result<()> {
        let remote_port = grant.out.opposite().index();
        let next_reservation = self.tiles[grant.to].reserved[remote_port]
            .checked_add(1)
            .ok_or("arbitration: reservation overflow")?;
        let next_hop = grant
            .packet
            .hop
            .checked_add(1)
            .ok_or("arbitration: route index overflow")?;
        let key = Arrival {
            cycle: grant.arrival_cycle,
            target: grant.to,
            origin: grant.from,
            id: grant.packet.id,
        };
        if self.arrivals.contains_key(&key) {
            return Err("arbitration: duplicate arrival key".into());
        }
        self.arrivals.insert(
            key,
            Queued {
                hop: next_hop,
                ..grant.packet
            },
        );
        self.tiles[grant.to].reserved[remote_port] = next_reservation;
        let from = &mut self.tiles[grant.from];
        from.inputs[grant.input.index()]
            .pop_front()
            .ok_or("arbitration: missing head")?;
        from.busy_until[grant.out.index()] = grant.reuse_cycle;
        from.link_cursor[grant.out.index()] = Some(grant.input);
        let packet = grant.packet.id;
        let from = grant.from as u64;
        let to = grant.to as u64;
        let arrival_cycle = grant.arrival_cycle;
        self.set_state(
            packet,
            PacketState::InTransit {
                from,
                to,
                arrival_cycle,
            },
        )?;
        self.record(
            cycle,
            Phase::Arbitration,
            packet,
            EventKind::Granted {
                from,
                to,
                arrival_cycle,
            },
        )
    }

    fn set_state(&mut self, packet: Packet, state: PacketState) -> Result<()> {
        if let Some(stream) = &mut self.stream {
            stream.set_state(packet, state)
        } else {
            self.states[packet] = Some(state);
            Ok(())
        }
    }

    fn record(&mut self, cycle: u64, phase: Phase, packet: Packet, kind: EventKind) -> Result<()> {
        let sequence = self.take_sequence()?;
        if let Some(stream) = &mut self.stream {
            return stream.record(
                packet,
                Event {
                    cycle,
                    phase,
                    packet: packet as u64,
                    sequence,
                    kind,
                },
            );
        }
        self.events
            .try_reserve(1)
            .map_err(|error| format!("event trace allocation: {error}"))?;
        self.events.push(Event {
            cycle,
            phase,
            packet: packet
                .checked_sub(self.offers.len())
                .map_or(packet as u64, response_id),
            sequence,
            kind,
        });
        Ok(())
    }

    fn take_sequence(&mut self) -> Result<u64> {
        let next = self
            .next_sequence
            .checked_add(1)
            .ok_or("event sequence overflow")?;
        Ok(std::mem::replace(&mut self.next_sequence, next))
    }

    fn finish(mut self) -> Result<(EngineResult, Option<MemoryOutput>)> {
        let response_states = self.states.split_off(self.offers.len());
        for state in response_states.iter().flatten() {
            if !matches!(
                state,
                PacketState::Delivered { .. }
                    | PacketState::Refused { .. }
                    | PacketState::Dropped { .. }
            ) {
                increment(&mut self.counts.in_flight, "responses in flight")?;
            }
        }
        let mut packets = Vec::new();
        packets
            .try_reserve_exact(self.states.len())
            .map_err(|error| error.to_string())?;
        for state in self.states {
            let state = state.ok_or("accounting: offer was never processed")?;
            match state {
                PacketState::PendingAdmission { .. } => {
                    increment(&mut self.counts.pending_admission, "pending admission")?
                }
                PacketState::Delivered { .. }
                | PacketState::Refused { .. }
                | PacketState::Dropped { .. } => {}
                _ => increment(&mut self.counts.in_flight, "in flight")?,
            }
            packets.push(state);
        }
        let counts = self.counts;
        check_conservation(counts)?;
        let memory = self
            .memory
            .map(|memory| memory.finish(&packets, &response_states, counts))
            .transpose()?;
        Ok((
            EngineResult {
                events: self.events,
                controls: self.control_events,
                packets,
                counts,
                last_progress_cycle: self.last_progress,
                horizon_cycles: self.config.horizon_cycles,
            },
            memory,
        ))
    }
}

pub(super) fn check_conservation(counts: Counts) -> Result<()> {
    if counts
        .admitted
        .checked_add(counts.refused)
        .and_then(|sum| sum.checked_add(counts.pending_admission))
        != Some(counts.offered)
        || counts
            .delivered
            .checked_add(counts.dropped)
            .and_then(|sum| sum.checked_add(counts.in_flight))
            != Some(counts.admitted)
    {
        return Err("accounting: packet conservation violated".into());
    }
    Ok(())
}

fn selections(cursor: Option<InputPort>) -> impl Iterator<Item = InputPort> {
    let start = cursor.map_or(0, |port| port.index() + 1);
    (0..InputPort::ALL.len())
        .map(move |offset| InputPort::ALL[(start + offset) % InputPort::ALL.len()])
}

pub(super) fn increment(value: &mut u64, field: &str) -> Result<()> {
    *value = value
        .checked_add(1)
        .ok_or_else(|| format!("accounting {field}: overflow"))?;
    Ok(())
}
