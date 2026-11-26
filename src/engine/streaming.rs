//! Bounded offer and terminal state storage for the common engine.

use std::collections::BTreeMap;

use serde::Serialize;

use crate::routing::{RouteTable, UnroutedOffer};
use crate::Result;

use super::offers::{OfferView, RouteView};
use super::state::increment;
use super::{Counts, EngineConfig, Event, PacketState};

pub(crate) trait StreamSink {
    fn event(&mut self, event: Event) -> Result<()>;
    fn terminal(&mut self, packet: u64, state: PacketState) -> Result<()>;
}

#[derive(Debug, Clone, Copy, Serialize)]
pub struct StreamSummary {
    pub counts: Counts,
    pub event_count: u64,
    pub terminal_count: u64,
    pub last_progress_cycle: Option<u64>,
    pub horizon_cycles: u64,
    pub peak_active_packets: u64,
}

pub(super) struct Streaming<'a> {
    source: &'a mut dyn Iterator<Item = Result<UnroutedOffer>>,
    routes: &'a RouteTable,
    sink: &'a mut dyn StreamSink,
    lookahead: Option<UnroutedOffer>,
    active: BTreeMap<usize, Active>,
    next_id: usize,
    terminal_count: u64,
    active_limit: usize,
    active_peak: usize,
}

struct Active {
    offer: UnroutedOffer,
    state: Option<PacketState>,
}

impl<'a> Streaming<'a> {
    pub(super) fn new(
        config: &EngineConfig,
        routes: &'a RouteTable,
        source: &'a mut dyn Iterator<Item = Result<UnroutedOffer>>,
        sink: &'a mut dyn StreamSink,
    ) -> Result<Self> {
        // A packet occupies one configured slot, including a reservation
        // during transit, or is the current ingress candidate.
        let local =
            config.width * config.height * (config.injection_slots + config.reception_slots + 2);
        let directional = config.links.len() as u64 * config.directional_slots;
        let active_limit = usize::try_from(local + directional + 1)
            .map_err(|_| "stream active packet limit overflow")?;
        let lookahead = next_offer(source, routes)?;
        Ok(Self {
            source,
            routes,
            sink,
            lookahead,
            active: BTreeMap::new(),
            next_id: 0,
            terminal_count: 0,
            active_limit,
            active_peak: 0,
        })
    }

    pub(super) fn next_cycle(&self) -> Option<u64> {
        self.lookahead.map(|offer| offer.cycle)
    }

    pub(super) fn take_at(&mut self, cycle: u64) -> Result<Option<(usize, usize)>> {
        let Some(offer) = self.lookahead.filter(|offer| offer.cycle == cycle) else {
            return Ok(None);
        };
        let id = self.next_id;
        if self.active.len() >= self.active_limit {
            return Err("stream active packet budget exceeded".into());
        }
        self.lookahead = next_offer(self.source, self.routes)?;
        self.next_id = id.checked_add(1).ok_or("stream packet ID overflow")?;
        self.active.insert(id, Active { offer, state: None });
        self.active_peak = self.active_peak.max(self.active.len());
        Ok(Some((id, offer.source as usize)))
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

    pub(super) fn record(&mut self, event: Event) -> Result<()> {
        self.sink.event(event)?;
        if matches!(
            event.kind,
            super::EventKind::Delivered { .. }
                | super::EventKind::Refused { .. }
                | super::EventKind::Dropped { .. }
        ) {
            let id =
                usize::try_from(event.packet).map_err(|_| "stream packet ID does not fit index")?;
            let state = self
                .active
                .remove(&id)
                .and_then(|active| active.state)
                .ok_or("stream terminal event requires active packet state")?;
            self.sink.terminal(event.packet, state)?;
            increment(&mut self.terminal_count, "stream final packets")?;
        }
        Ok(())
    }

    pub(super) fn finish(
        self,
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
            self.sink.terminal(id as u64, state)?;
            increment(&mut terminal_count, "stream final packets")?;
        }
        if terminal_count != counts.offered {
            return Err("stream accounting: final state count differs from offered packets".into());
        }
        super::state::check_conservation(counts)?;
        Ok(StreamSummary {
            counts,
            event_count,
            terminal_count,
            last_progress_cycle,
            horizon_cycles,
            peak_active_packets: self.active_peak as u64,
        })
    }
}

fn next_offer(
    source: &mut dyn Iterator<Item = Result<UnroutedOffer>>,
    routes: &RouteTable,
) -> Result<Option<UnroutedOffer>> {
    let next = source.next().transpose()?;
    if let Some(offer) = next {
        if !routes.is_planned(offer.source, offer.destination) {
            return Err("stream trace changed after preflight: unplanned route pair".into());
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
}
