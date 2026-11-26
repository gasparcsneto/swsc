use swsc::engine::{
    link_timing, run, run_with_controls, Control, ControlAction, DropReason, EngineConfig,
    EngineResult, EventKind, Link, Offer, PacketState, Phase, Refusal,
};

fn line(width: u64, horizon_cycles: u64) -> EngineConfig {
    let mut links = Vec::new();
    for left in 0..width - 1 {
        for (from, to) in [(left, left + 1), (left + 1, left)] {
            links.push(Link {
                from,
                to,
                bytes_per_cycle: 8,
                latency_cycles: 2,
            });
        }
    }
    EngineConfig {
        width,
        height: 1,
        links,
        injection_slots: 4,
        directional_slots: 4,
        reception_slots: 4,
        ingress_cycles: 0,
        service_cycles: 0,
        horizon_cycles,
    }
}

fn offer(cycle: u64, route: &[u64], bytes: u64) -> Offer {
    Offer {
        cycle,
        source: route[0],
        destination: route[route.len() - 1],
        bytes,
        route: route.to_vec(),
    }
}

fn assert_conservation(result: &EngineResult) {
    let mut pending = 0;
    let mut in_flight = 0;
    let mut delivered = 0;
    let mut refused = 0;
    let mut dropped = 0;
    for state in &result.packets {
        match state {
            PacketState::PendingAdmission { .. } => pending += 1,
            PacketState::Queued { .. }
            | PacketState::InTransit { .. }
            | PacketState::Reception { .. }
            | PacketState::InService { .. } => in_flight += 1,
            PacketState::Delivered { .. } => delivered += 1,
            PacketState::Refused { .. } => refused += 1,
            PacketState::Dropped { .. } => dropped += 1,
        }
    }
    let counts = &result.counts;
    assert_eq!(counts.offered, result.packets.len() as u64);
    assert_eq!(counts.pending_admission, pending);
    assert_eq!(counts.in_flight, in_flight);
    assert_eq!(counts.delivered, delivered);
    assert_eq!(counts.refused, refused);
    assert_eq!(counts.dropped, dropped);
    assert_eq!(
        counts.offered,
        counts.admitted + counts.refused + counts.pending_admission
    );
    assert_eq!(
        counts.admitted,
        counts.delivered + counts.dropped + counts.in_flight
    );
}

fn grants(result: &EngineResult) -> Vec<(u64, u64, u64, u64, u64)> {
    result
        .events
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::Granted {
                from,
                to,
                arrival_cycle,
            } => Some((event.packet, event.cycle, from, to, arrival_cycle)),
            _ => None,
        })
        .collect()
}

#[test]
fn v02_matches_analytic_three_hop_serialization() {
    let mut config = line(3, 20);
    config.height = 3;
    config.links.push(Link {
        from: 2,
        to: 5,
        bytes_per_cycle: 8,
        latency_cycles: 2,
    });
    for (bytes, expected_grants, delivered_at) in [
        (8, [(0, 0, 0, 1, 2), (0, 3, 1, 2, 5), (0, 6, 2, 5, 8)], 8),
        (16, [(0, 0, 0, 1, 3), (0, 4, 1, 2, 7), (0, 8, 2, 5, 11)], 11),
    ] {
        let result = run(&config, &[offer(0, &[0, 1, 2, 5], bytes)]).unwrap();
        assert_eq!(grants(&result), expected_grants);
        assert!(matches!(
            result.packets[0],
            PacketState::Delivered { tile: 5, cycle } if cycle == delivered_at
        ));
        assert_eq!(result.counts.delivered, 1);
        assert_eq!(result.last_progress_cycle, Some(delivered_at));

        let terminal_phases: Vec<_> = result
            .events
            .iter()
            .filter(|event| event.cycle == delivered_at)
            .map(|event| (&event.phase, &event.kind))
            .collect();
        assert!(matches!(
            terminal_phases.first(),
            Some((Phase::Arrival, EventKind::Arrived { from: 2, to: 5 }))
        ));
        assert!(matches!(
            terminal_phases.last(),
            Some((Phase::Destination, EventKind::Delivered { tile: 5 }))
        ));
        assert_conservation(&result);
    }
}

#[test]
fn local_delivery_waits_until_the_cycle_after_admission() {
    let result = run(&line(1, 5), &[offer(0, &[0], 8)]).unwrap();
    assert!(grants(&result).is_empty());
    assert!(matches!(
        result.packets[0],
        PacketState::Delivered { tile: 0, cycle: 1 }
    ));
    assert_conservation(&result);
}

#[test]
fn buffered_arbitration_uses_a_snapshot_until_the_next_cycle() {
    let mut config = line(3, 8);
    config.injection_slots = 1;
    config.directional_slots = 1;
    for link in &mut config.links {
        link.latency_cycles = 1;
    }
    let offers = [
        offer(0, &[0, 1, 2], 8),
        offer(1, &[0, 1, 2], 8),
        offer(3, &[0, 1, 2], 8),
    ];
    let result = run(&config, &offers).unwrap();
    assert_eq!(
        grants(&result),
        [
            (0, 0, 0, 1, 1),
            (0, 2, 1, 2, 3),
            (1, 3, 0, 1, 4),
            (1, 5, 1, 2, 6)
        ]
    );
    assert!(matches!(
        result.packets[2],
        PacketState::Refused {
            cycle: 3,
            reason: Refusal::InjectionFull
        }
    ));
    assert_eq!(result.counts.delivered, 2);
    assert_conservation(&result);
}

#[test]
fn round_robin_keeps_cursor_across_idle_cycles_and_breaks_input_ties() {
    let config = line(3, 16);
    let offers = [
        offer(0, &[0, 1, 2], 8),
        offer(1, &[0, 1, 2], 8),
        offer(3, &[1, 2], 8),
        offer(6, &[0, 1, 2], 8),
        offer(9, &[1, 2], 8),
    ];
    let result = run(&config, &offers).unwrap();
    let outgoing: Vec<_> = grants(&result)
        .into_iter()
        .filter(|grant| grant.2 == 1)
        .collect();
    assert_eq!(
        outgoing,
        [
            (0, 3, 1, 2, 5),
            (2, 4, 1, 2, 6),
            (1, 5, 1, 2, 7),
            (4, 9, 1, 2, 11),
            (3, 10, 1, 2, 12)
        ]
    );
    assert_eq!(result.counts.delivered, 5);
    assert_conservation(&result);
}

#[test]
fn exclusive_horizon_retains_pending_and_in_service_ids() {
    let mut config = line(3, 6);
    config.ingress_cycles = 2;
    config.service_cycles = 1;
    let offers = [
        offer(0, &[0], 8),
        offer(0, &[0, 1], 8),
        offer(1, &[1, 2], 8),
        offer(5, &[2], 8),
    ];
    let result = run(&config, &offers).unwrap();
    assert!(matches!(
        result.packets[0],
        PacketState::Delivered { tile: 0, cycle: 4 }
    ));
    assert!(matches!(
        result.packets[1],
        PacketState::Refused {
            cycle: 0,
            reason: Refusal::AdmissionFull
        }
    ));
    assert!(matches!(
        result.packets[2],
        PacketState::InService {
            tile: 2,
            due_cycle: 6
        }
    ));
    assert!(matches!(
        result.packets[3],
        PacketState::PendingAdmission {
            tile: 2,
            due_cycle: 7
        }
    ));
    assert!(result.events.iter().all(|event| event.cycle < 6));
    assert_conservation(&result);

    config.horizon_cycles = 12;
    let drained = run(&config, &offers).unwrap();
    assert_eq!(drained.counts.delivered, 3);
    assert_eq!(drained.counts.refused, 1);
    assert_eq!(drained.counts.pending_admission, 0);
    assert_eq!(drained.counts.in_flight, 0);
    assert_conservation(&drained);
}

#[test]
fn large_idle_interval_is_observationally_empty() {
    let mut config = line(2, 1 << 32);
    config.links[0].bytes_per_cycle = u64::MAX;
    let cycle = (1 << 32) - 5;
    let result = run(&config, &[offer(cycle, &[0, 1], 65_536)]).unwrap();
    assert_eq!(grants(&result), [(0, cycle, 0, 1, cycle + 2)]);
    assert!(matches!(
        result.packets[0],
        PacketState::Delivered { tile: 1, cycle: delivered }
        if delivered == cycle + 2
    ));
    assert!(result.events.iter().all(|event| event.cycle >= cycle));
    assert_conservation(&result);
}

#[test]
fn malformed_routes_are_rejected_and_empty_route_is_accounted() {
    let config = line(3, 10);
    assert!(run(&config, &[offer(0, &[0, 2], 8)]).is_err());
    assert!(run(&config, &[offer(10, &[0, 1], 8)]).is_err());
    assert!(run(&config, &[offer(0, &[0, 1], 0)]).is_err());

    let unreachable = Offer {
        route: Vec::new(),
        ..offer(2, &[0, 2], 8)
    };
    let result = run(&config, &[unreachable]).unwrap();
    assert!(matches!(
        result.packets[0],
        PacketState::Refused {
            cycle: 2,
            reason: Refusal::NoRoute
        }
    ));
    assert_eq!(result.counts.refused, 1);
    assert_conservation(&result);
}

#[test]
fn event_log_is_invariant_to_link_list_order_and_repeated_runs() {
    let mut config = line(3, 16);
    let offers = [
        offer(7, &[0, 1], 8),
        offer(0, &[2, 1, 0], 8),
        offer(0, &[0, 1, 2], 8),
        offer(2, &[1, 2], 8),
    ];
    let first = run(&config, &offers).unwrap();
    let repeated = run(&config, &offers).unwrap();
    config.links.reverse();
    let reordered = run(&config, &offers).unwrap();
    let canonical = first.canonical_json().unwrap();
    assert!(canonical.ends_with(b"\n"));
    assert_eq!(canonical, repeated.canonical_json().unwrap());
    assert_eq!(canonical, reordered.canonical_json().unwrap());
    assert_conservation(&first);
    assert!(first.events.iter().any(|event| {
        event.packet == 0 && event.cycle == 7 && matches!(event.kind, EventKind::Offered)
    }));
}

#[test]
fn link_arithmetic_checks_arrival_and_reuse_at_integer_boundary() {
    assert_eq!(
        link_timing(u64::MAX - 5, 16, 8, 4),
        Ok((u64::MAX - 3, u64::MAX))
    );
    assert!(link_timing(u64::MAX - 4, 16, 8, 4)
        .unwrap_err()
        .contains("arrival"));
    assert!(link_timing(u64::MAX, 1, 1, 1)
        .unwrap_err()
        .contains("reuse"));
    assert_eq!(link_timing(0, u64::MAX, u64::MAX, 1), Ok((1, 1)));
    assert!(link_timing(0, 1, 0, 1).is_err());
}

#[test]
fn reception_does_not_use_capacity_freed_after_ejection_substep() {
    let mut config = line(2, 10);
    config.links[0].latency_cycles = 1;
    config.directional_slots = 2;
    config.reception_slots = 1;
    config.service_cycles = 2;
    let offers = [
        offer(0, &[0, 1], 8),
        offer(0, &[0, 1], 8),
        offer(0, &[0, 1], 8),
        offer(0, &[0, 1], 8),
    ];
    let result = run(&config, &offers).unwrap();
    let ejections: Vec<_> = result
        .events
        .iter()
        .filter(|event| matches!(event.kind, EventKind::Ejected { tile: 1 }))
        .map(|event| (event.packet, event.cycle))
        .collect();
    assert_eq!(ejections, [(0, 1), (1, 2), (2, 4), (3, 6)]);
    let completions: Vec<_> = result
        .events
        .iter()
        .filter(|event| matches!(event.kind, EventKind::Delivered { tile: 1 }))
        .map(|event| (event.packet, event.cycle))
        .collect();
    assert_eq!(completions, [(0, 3), (1, 5), (2, 7), (3, 9)]);
    assert_conservation(&result);
}

#[test]
fn horizon_snapshots_preserve_causal_prefix_and_count_state_by_id() {
    let mut config = line(3, 16);
    config.links[0].latency_cycles = 1;
    config.injection_slots = 1;
    config.directional_slots = 1;
    config.reception_slots = 1;
    config.ingress_cycles = 1;
    config.service_cycles = 2;
    let offers = [
        offer(0, &[0, 1, 2], 8),
        offer(1, &[0, 1, 2], 8),
        offer(3, &[0, 1, 2], 8),
    ];
    let complete = run(&config, &offers).unwrap();
    for horizon in 1..=16 {
        config.horizon_cycles = horizon;
        let offered = offers
            .iter()
            .take_while(|offer| offer.cycle < horizon)
            .count();
        let prefix = run(&config, &offers[..offered]).unwrap();
        let expected: Vec<_> = complete
            .events
            .iter()
            .filter(|event| event.cycle < horizon)
            .copied()
            .collect();
        let observables = |events: &[swsc::engine::Event]| {
            events
                .iter()
                .map(|event| (event.cycle, event.phase, event.packet, event.kind))
                .collect::<Vec<_>>()
        };
        assert_eq!(
            observables(&prefix.events),
            observables(&expected),
            "events before cycle {horizon}"
        );
        for (id, state) in prefix.packets.iter().enumerate() {
            let last = expected
                .iter()
                .rfind(|event| event.packet == id as u64)
                .unwrap();
            match (last.kind, state) {
                (
                    EventKind::PendingAdmission { tile: expected },
                    PacketState::PendingAdmission { tile, .. },
                )
                | (EventKind::Admitted { tile: expected }, PacketState::Queued { tile, .. })
                | (EventKind::Arrived { to: expected, .. }, PacketState::Queued { tile, .. })
                | (EventKind::Ejected { tile: expected }, PacketState::Reception { tile })
                | (
                    EventKind::ServiceStarted { tile: expected, .. },
                    PacketState::InService { tile, .. },
                )
                | (EventKind::Delivered { tile: expected }, PacketState::Delivered { tile, .. }) => {
                    assert_eq!(*tile, expected)
                }
                (
                    EventKind::Granted {
                        from,
                        to,
                        arrival_cycle,
                    },
                    PacketState::InTransit {
                        from: actual_from,
                        to: actual_to,
                        arrival_cycle: actual_cycle,
                    },
                ) => assert_eq!(
                    (from, to, arrival_cycle),
                    (*actual_from, *actual_to, *actual_cycle)
                ),
                (EventKind::Refused { reason }, PacketState::Refused { reason: actual, .. }) => {
                    assert_eq!(*actual, reason);
                }
                _ => panic!("packet {id} before cycle {horizon}: {last:?}, {state:?}"),
            }
        }
        assert_conservation(&prefix);
    }
}

#[test]
fn revocation_at_commit_cycle_drops_old_epoch_and_admits_fresh_offer() {
    let mut config = line(2, 12);
    config.service_cycles = 2;
    let offers = [offer(0, &[0, 1], 8), offer(4, &[0, 1], 8)];
    let controls = [Control {
        cycle: 4,
        action: ControlAction::Revoke { epoch: 1 },
    }];

    let result = run_with_controls(&config, &offers, &controls).unwrap();
    assert!(matches!(
        result.packets[0],
        PacketState::Dropped {
            tile: 1,
            cycle: 4,
            reason: DropReason::StaleEpoch,
        }
    ));
    assert!(matches!(
        result.packets[1],
        PacketState::Delivered { tile: 1, cycle: 8 }
    ));
    assert_eq!(result.counts.dropped, 1);
    assert_eq!(result.counts.delivered, 1);
    let old_drop = result
        .events
        .iter()
        .find(|event| {
            event.cycle == 4 && event.packet == 0 && matches!(event.kind, EventKind::Dropped { .. })
        })
        .unwrap();
    let fresh_offer = result
        .events
        .iter()
        .find(|event| {
            event.cycle == 4 && event.packet == 1 && matches!(event.kind, EventKind::Offered)
        })
        .unwrap();
    assert_eq!(result.controls.len(), 1);
    assert!(result.controls[0].sequence < old_drop.sequence);
    assert!(old_drop.sequence < fresh_offer.sequence);
    assert_conservation(&result);
}

#[test]
fn reset_does_not_erase_reservations_or_restore_the_old_generation() {
    let mut config = line(2, 12);
    config.directional_slots = 1;
    config.service_cycles = 2;
    let offers = [offer(0, &[0, 1], 8), offer(3, &[0, 1], 8)];
    let controls = [
        Control {
            cycle: 1,
            action: ControlAction::Reset { tile: 1 },
        },
        Control {
            cycle: 3,
            action: ControlAction::Restore { tile: 1 },
        },
    ];
    let result = run_with_controls(&config, &offers, &controls).unwrap();
    assert!(result.events.iter().any(|event| {
        event.cycle == 2
            && event.packet == 0
            && matches!(event.kind, EventKind::Arrived { from: 0, to: 1 })
    }));
    assert!(matches!(
        result.packets[0],
        PacketState::Dropped {
            tile: 1,
            cycle: 4,
            reason: DropReason::StaleSession,
        }
    ));
    assert!(matches!(
        result.packets[1],
        PacketState::Delivered { tile: 1, cycle: 7 }
    ));
    assert_conservation(&result);
}

#[test]
fn reset_takes_precedence_when_service_and_reset_are_due_together() {
    let mut config = line(2, 12);
    config.service_cycles = 2;
    let offers = [offer(0, &[0, 1], 8)];
    let controls = [Control {
        cycle: 4,
        action: ControlAction::Reset { tile: 1 },
    }];
    let result = run_with_controls(&config, &offers, &controls).unwrap();
    assert!(matches!(
        result.packets[0],
        PacketState::Dropped {
            tile: 1,
            cycle: 4,
            ..
        }
    ));
    assert_eq!(result.counts.delivered, 0);
    assert_conservation(&result);

    let conflicting = [
        controls[0],
        Control {
            cycle: 4,
            action: ControlAction::Restore { tile: 1 },
        },
    ];
    assert!(run_with_controls(&config, &offers, &conflicting).is_err());
}

#[test]
fn due_admission_rechecks_epoch_before_new_attempts_in_the_same_cycle() {
    let mut config = line(2, 10);
    config.ingress_cycles = 2;
    let offers = [offer(0, &[0, 1], 8), offer(2, &[0, 1], 8)];
    let controls = [Control {
        cycle: 2,
        action: ControlAction::Revoke { epoch: 1 },
    }];
    let result = run_with_controls(&config, &offers, &controls).unwrap();
    assert!(matches!(
        result.packets[0],
        PacketState::Refused {
            cycle: 2,
            reason: Refusal::StaleEpoch,
        }
    ));
    assert!(matches!(
        result.packets[1],
        PacketState::Delivered { tile: 1, cycle: 6 }
    ));
    assert_eq!(result.counts.admitted, 1);
    assert_conservation(&result);
}

#[test]
fn engine_input_limits_match_scenario_time_and_queue_budgets() {
    let mut config = line(1, 1);
    config.ingress_cycles = 1 << 32;
    config.service_cycles = 1 << 32;
    assert!(run(&config, &[]).is_ok());

    config.ingress_cycles += 1;
    assert!(run(&config, &[]).is_err());
    config.ingress_cycles -= 1;
    config.service_cycles += 1;
    assert!(run(&config, &[]).is_err());

    config.service_cycles = 0;
    config.width = 64;
    config.height = 64;
    config.injection_slots = 256;
    assert!(run(&config, &[]).is_err());
}
