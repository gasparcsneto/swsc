use swsc::engine::{
    run_hsf, run_memory, Control, ControlAction, Counts, DropReason, EngineConfig, EventKind,
    HsfConfig, HsfContext, HsfOffer, HsfOperation, HsfRule, Knowledge, Link, MemoryCommand,
    MemoryEffect, MemoryObject, MemoryOffer, MemoryOperation, MemoryResult, PacketState, Refusal,
};
use swsc::routing::RoutingMode;

const OBJECT: u64 = 42;

fn line(width: u64, horizon_cycles: u64) -> EngineConfig {
    let mut links = Vec::new();
    for tile in 0..width - 1 {
        for (from, to) in [(tile, tile + 1), (tile + 1, tile)] {
            links.push(Link {
                from,
                to,
                bytes_per_cycle: 16,
                latency_cycles: 2,
            });
        }
    }
    EngineConfig {
        width,
        height: 1,
        links,
        injection_slots: 4,
        directional_slots: 2,
        reception_slots: 2,
        ingress_cycles: 0,
        service_cycles: 0,
        horizon_cycles,
    }
}

fn memory() -> MemoryObject {
    MemoryObject {
        id: OBJECT,
        owner: 1,
        size_bytes: 8,
        initial_value: 0,
    }
}

fn context(id: u64, source: u64, domain: u64) -> HsfContext {
    HsfContext {
        id,
        source,
        domain,
        generation: 0,
        destinations: vec![1],
    }
}

fn rule(domain: u64, operation: HsfOperation) -> HsfRule {
    HsfRule {
        domain,
        object: OBJECT,
        operation,
        start_byte: 0,
        end_byte: 8,
        start_epoch: 0,
        end_epoch: 3,
    }
}

fn policy() -> HsfConfig {
    HsfConfig {
        initial_epoch: 0,
        contexts_per_destination: 4,
        replay_window: 4,
        contexts: vec![context(100, 0, 10)],
        rules: vec![rule(10, HsfOperation::Read), rule(10, HsfOperation::Write)],
        controls: Vec::new(),
        response_slots: Some(2),
    }
}

fn request(cycle: u64, claim: u64, command: MemoryCommand, reply: bool) -> MemoryOffer {
    MemoryOffer {
        cycle,
        source: claim,
        destination: 1,
        bytes: 32,
        operation: MemoryOperation {
            object: OBJECT,
            offset: 0,
            size: 8,
            command,
        },
        response_bytes: reply.then_some(32),
    }
}

fn trusted(cycle: u64, value: u64, reply: bool) -> HsfOffer {
    HsfOffer::Request {
        ingress: 100,
        request: request(cycle, 0, MemoryCommand::Write { value }, reply),
    }
}

fn run(config: &EngineConfig, policy: &HsfConfig, stimuli: &[HsfOffer]) -> MemoryResult {
    run_hsf(config, RoutingMode::Xy, &[], &[memory()], stimuli, policy).unwrap()
}

fn recount<'a>(states: impl IntoIterator<Item = &'a PacketState>) -> Counts {
    let mut count = Counts::default();
    for state in states {
        count.offered += 1;
        match state {
            PacketState::Refused { .. } => count.refused += 1,
            PacketState::PendingAdmission { .. } => count.pending_admission += 1,
            PacketState::Delivered { .. } => {
                count.admitted += 1;
                count.delivered += 1;
            }
            PacketState::Dropped { .. } => {
                count.admitted += 1;
                count.dropped += 1;
            }
            PacketState::Queued { .. }
            | PacketState::InTransit { .. }
            | PacketState::Reception { .. }
            | PacketState::InService { .. } => {
                count.admitted += 1;
                count.in_flight += 1;
            }
        }
    }
    count
}

fn conserved(result: &MemoryResult) {
    let requests = result.engine.packets.iter();
    let replies = result.responses.iter().map(|response| &response.state);
    assert_eq!(result.request_counts, recount(requests.clone()));
    assert_eq!(result.response_counts, recount(replies.clone()));
    assert_eq!(result.engine.counts, recount(requests.chain(replies)));
    for count in [
        &result.request_counts,
        &result.response_counts,
        &result.engine.counts,
    ] {
        assert_eq!(
            count.offered,
            count.admitted + count.refused + count.pending_admission
        );
        assert_eq!(
            count.admitted,
            count.delivered + count.dropped + count.in_flight
        );
    }
    let commit_ids = result
        .commits
        .iter()
        .map(|commit| commit.request_id)
        .collect::<std::collections::BTreeSet<_>>();
    assert_eq!(commit_ids.len(), result.commits.len());
    for response in &result.responses {
        assert!(commit_ids.contains(&response.request_id));
    }
}

#[test]
fn v05_trusted_binding_overrides_claimed_origin_and_default_denies() {
    let config = line(3, 50);
    let mut hsf = policy();
    hsf.contexts.push(context(200, 2, 20));
    hsf.rules[1].end_byte = 4;
    let authorized = HsfOffer::Request {
        ingress: 100,
        request: MemoryOffer {
            operation: MemoryOperation {
                size: 4,
                ..request(0, 2, MemoryCommand::Write { value: 5 }, true).operation
            },
            ..request(0, 2, MemoryCommand::Write { value: 5 }, true)
        },
    };
    let alleged_privileged_source = request(9, 0, MemoryCommand::Write { value: 99 }, true);
    let conflicting_access = HsfOffer::Request {
        ingress: 200,
        request: alleged_privileged_source,
    };
    let mut crossing = request(18, 0, MemoryCommand::Write { value: 99 }, true);
    crossing.operation.offset = 3;
    crossing.operation.size = 2;
    let unauthorized_interval = HsfOffer::Request {
        ingress: 100,
        request: crossing,
    };
    let mut bounds = request(24, 0, MemoryCommand::Write { value: 99 }, true);
    bounds.operation.offset = u64::MAX;
    bounds.operation.size = 2;
    let out_of_bounds = HsfOffer::Request {
        ingress: 100,
        request: bounds,
    };
    let read = HsfOffer::Request {
        ingress: 100,
        request: request(30, 0, MemoryCommand::Read, true),
    };
    let denied_read = HsfOffer::Request {
        ingress: 200,
        request: request(38, 0, MemoryCommand::Read, true),
    };
    let result = run(
        &config,
        &hsf,
        &[
            authorized,
            conflicting_access,
            unauthorized_interval,
            out_of_bounds,
            read,
            denied_read,
        ],
    );

    assert_eq!(
        result
            .commits
            .iter()
            .map(|commit| commit.request_id)
            .collect::<Vec<_>>(),
        [0, 4]
    );
    assert!(result.engine.events.iter().any(|event| {
        event.packet == 0 && matches!(event.kind, EventKind::Granted { from: 0, to: 1, .. })
    }));
    for (id, reason) in [
        (1, Refusal::PolicyDenied),
        (2, Refusal::PolicyDenied),
        (3, Refusal::MemoryBounds),
        (5, Refusal::PolicyDenied),
    ] {
        assert!(
            matches!(result.engine.packets[id], PacketState::Refused { reason: actual, .. } if actual == reason)
        );
        assert!(matches!(result.knowledge[id], Knowledge::Unknown));
        assert!(!result
            .responses
            .iter()
            .any(|response| response.request_id == id as u64));
    }
    assert!(
        matches!(&result.commits[1].effect, MemoryEffect::Read { segments }
        if segments.iter().map(|s| (s.start, s.end, s.value)).collect::<Vec<_>>() == [(0, 4, 5), (4, 8, 0)])
    );
    let baseline = run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[memory()],
        &[alleged_privileged_source],
        Some(2),
    )
    .unwrap();
    assert!(matches!(
        baseline.commits[0].effect,
        MemoryEffect::Write { value: 99 }
    ));
    conserved(&result);
}

#[test]
fn v06_revoke_precedes_commit_and_suppresses_old_epoch_effect() {
    let mut hsf = policy();
    hsf.controls = vec![Control {
        cycle: 3,
        action: ControlAction::Revoke { epoch: 1 },
    }];
    let result = run(
        &line(2, 20),
        &hsf,
        &[trusted(0, 5, true), trusted(3, 9, true)],
    );
    assert!(matches!(
        result.engine.packets[0],
        PacketState::Dropped {
            tile: 1,
            cycle: 3,
            reason: DropReason::StaleEpoch
        }
    ));
    assert_eq!(result.commits.len(), 1);
    assert_eq!(result.commits[0].request_id, 1);
    assert_eq!(result.commits[0].cycle, 6);
    assert!(matches!(
        result.commits[0].effect,
        MemoryEffect::Write { value: 9 }
    ));
    assert_eq!(result.responses.len(), 1);
    assert!(matches!(result.knowledge[0], Knowledge::Unknown));
    assert!(matches!(
        result.knowledge[1],
        Knowledge::Confirmed { cycle: 10, .. }
    ));
    let old_drop = result
        .engine
        .events
        .iter()
        .find(|event| {
            event.packet == 0 && event.cycle == 3 && matches!(event.kind, EventKind::Dropped { .. })
        })
        .unwrap();
    assert!(result.engine.controls[0].sequence < old_drop.sequence);
    conserved(&result);
}

#[test]
fn revoked_reply_cannot_confirm_but_prior_commit_is_preserved() {
    let mut hsf = policy();
    hsf.controls = vec![Control {
        cycle: 7,
        action: ControlAction::Revoke { epoch: 1 },
    }];
    let read = HsfOffer::Request {
        ingress: 100,
        request: request(8, 0, MemoryCommand::Read, true),
    };
    let result = run(&line(2, 20), &hsf, &[trusted(0, 5, true), read]);
    assert_eq!(result.commits.len(), 2);
    assert_eq!(result.commits[0].cycle, 3);
    assert!(matches!(
        result.responses[0].state,
        PacketState::Dropped {
            tile: 0,
            cycle: 7,
            reason: DropReason::StaleEpoch
        }
    ));
    assert!(matches!(result.knowledge[0], Knowledge::Unknown));
    assert!(
        matches!(&result.commits[1].effect, MemoryEffect::Read { segments } if segments[0].value == 5)
    );
    assert!(matches!(
        result.knowledge[1],
        Knowledge::Confirmed { cycle: 15, .. }
    ));
    conserved(&result);
}

#[test]
fn response_from_session_before_reset_cannot_confirm_after_restore() {
    let mut hsf = policy();
    hsf.controls = vec![
        Control {
            cycle: 5,
            action: ControlAction::Reset { tile: 0 },
        },
        Control {
            cycle: 6,
            action: ControlAction::Restore { tile: 0 },
        },
    ];
    let result = run(
        &line(2, 20),
        &hsf,
        &[trusted(0, 5, true), trusted(8, 9, true)],
    );
    assert_eq!(result.commits.len(), 2);
    assert_eq!(result.commits[0].cycle, 3);
    assert_eq!(result.commits[1].cycle, 11);
    assert!(matches!(
        result.responses[0].state,
        PacketState::Dropped {
            tile: 0,
            cycle: 7,
            reason: DropReason::StaleSession
        }
    ));
    assert!(matches!(result.knowledge[0], Knowledge::Unknown));
    assert!(matches!(
        result.knowledge[1],
        Knowledge::Confirmed { cycle: 15, .. }
    ));
    conserved(&result);
}

#[test]
fn replay_before_and_after_first_commit_never_causes_a_second_effect_or_reply() {
    let config = line(2, 24);
    let hsf = policy();
    let result = run(
        &config,
        &hsf,
        &[
            trusted(0, 5, true),
            HsfOffer::Replay {
                original: 0,
                cycle: 1,
            },
            HsfOffer::Replay {
                original: 0,
                cycle: 6,
            },
            trusted(10, 8, true),
        ],
    );
    let mut cycles = result
        .commits
        .iter()
        .map(|commit| (commit.request_id, commit.cycle));
    assert_eq!(cycles.next(), Some((0, 3)));
    assert_eq!(cycles.next(), Some((3, 13)));
    assert_eq!(cycles.next(), None);
    assert!(matches!(
        result.engine.packets[1],
        PacketState::Dropped {
            tile: 1,
            cycle: 5,
            reason: DropReason::ReplayDuplicate
        }
    ));
    assert!(matches!(
        result.engine.packets[2],
        PacketState::Dropped {
            tile: 1,
            cycle: 9,
            reason: DropReason::ReplayDuplicate
        }
    ));
    assert_eq!(result.responses.len(), 2);
    assert!(matches!(result.knowledge[1], Knowledge::Unknown));
    assert!(matches!(result.knowledge[2], Knowledge::Unknown));
    assert!(result.engine.events.iter().any(|event| {
        event.packet == 1 && event.cycle == 1 && matches!(event.kind, EventKind::Admitted { .. })
    }));
    conserved(&result);
}

#[test]
fn replay_window_accepts_unseen_out_of_order_then_rejects_duplicates_and_too_old() {
    let mut config = line(2, 22);
    config.injection_slots = 1;
    for link in &mut config.links {
        link.bytes_per_cycle = 32;
        link.latency_cycles = 1;
    }
    let mut hsf = policy();
    hsf.replay_window = 3;
    let result = run(
        &config,
        &hsf,
        &[
            trusted(0, 0, false),  // sequence 0 commits first
            trusted(0, 91, false), // sequence 1 stamped, but has never committed
            trusted(0, 92, false), // sequence 2 stamped, but has never committed
            trusted(1, 3, false),  // sequence 3 advances the lower bound to 1
            HsfOffer::Replay {
                original: 2,
                cycle: 3,
            }, // first arrival of sequence 2 is in-window
            trusted(5, 4, false),  // sequence 4 advances lower bound to 2
            HsfOffer::Replay {
                original: 2,
                cycle: 6,
            }, // duplicate exactly at lower bound
            HsfOffer::Replay {
                original: 1,
                cycle: 7,
            }, // never seen, but below lower bound
        ],
    );
    for id in [1, 2] {
        assert!(matches!(
            result.engine.packets[id],
            PacketState::Refused {
                cycle: 0,
                reason: Refusal::InjectionFull
            }
        ));
    }
    assert_eq!(
        result
            .commits
            .iter()
            .map(|commit| (commit.request_id, commit.cycle))
            .collect::<Vec<_>>(),
        [(0, 1), (3, 2), (4, 4), (5, 6)]
    );
    assert!(matches!(
        result.commits[2].effect,
        MemoryEffect::Write { value: 92 }
    ));
    assert!(matches!(
        result.engine.packets[6],
        PacketState::Dropped {
            cycle: 7,
            reason: DropReason::ReplayDuplicate,
            ..
        }
    ));
    assert!(matches!(
        result.engine.packets[7],
        PacketState::Dropped {
            cycle: 8,
            reason: DropReason::ReplayTooOld,
            ..
        }
    ));
    conserved(&result);
}

#[test]
fn reset_prevents_commit_and_a_new_session_can_reuse_its_initial_sequence() {
    let mut hsf = policy();
    hsf.replay_window = 1;
    hsf.controls = vec![
        Control {
            cycle: 3,
            action: ControlAction::Reset { tile: 1 },
        },
        Control {
            cycle: 4,
            action: ControlAction::Restore { tile: 1 },
        },
    ];
    let result = run(
        &line(2, 24),
        &hsf,
        &[
            trusted(0, 5, true),
            trusted(4, 9, true),
            HsfOffer::Replay {
                original: 0,
                cycle: 5,
            },
            HsfOffer::Replay {
                original: 1,
                cycle: 9,
            },
        ],
    );
    assert!(matches!(
        result.engine.packets[0],
        PacketState::Dropped { cycle: 3, .. }
    ));
    assert!(matches!(
        result.engine.packets[2],
        PacketState::Refused {
            reason: Refusal::StaleSession,
            ..
        } | PacketState::Dropped {
            reason: DropReason::StaleSession,
            ..
        }
    ));
    assert!(matches!(
        result.engine.packets[3],
        PacketState::Dropped {
            reason: DropReason::ReplayDuplicate,
            ..
        }
    ));
    assert_eq!(result.commits.len(), 1);
    assert_eq!(result.commits[0].request_id, 1);
    assert_eq!(result.commits[0].cycle, 7);
    assert!(matches!(
        result.knowledge[1],
        Knowledge::Confirmed { cycle: 11, .. }
    ));
    assert_eq!(result.responses.len(), 1);
    conserved(&result);
}

#[test]
fn replay_windows_are_scoped_to_the_trusted_context() {
    let mut hsf = policy();
    hsf.replay_window = 1;
    hsf.contexts.push(context(200, 2, 10));
    let result = run(
        &line(3, 24),
        &hsf,
        &[
            trusted(0, 5, false),
            HsfOffer::Request {
                ingress: 200,
                request: request(6, 0, MemoryCommand::Write { value: 9 }, false),
            },
            HsfOffer::Replay {
                original: 0,
                cycle: 12,
            },
        ],
    );
    assert_eq!(result.commits.len(), 2);
    assert_eq!(result.commits[0].request_id, 0);
    assert_eq!(result.commits[1].request_id, 1);
    assert!(matches!(
        result.engine.packets[2],
        PacketState::Dropped {
            reason: DropReason::ReplayDuplicate,
            ..
        }
    ));
    conserved(&result);
}

#[test]
fn invalid_contexts_and_window_capacities_are_rejected_before_execution() {
    let config = line(3, 14);
    let run_config = |policy: &HsfConfig, stimuli: &[HsfOffer]| {
        run_hsf(&config, RoutingMode::Xy, &[], &[memory()], stimuli, policy)
    };
    let mut hsf = policy();
    hsf.replay_window = 1024;
    assert!(run_config(&hsf, &[]).is_ok());
    for window in [0, 1025] {
        hsf.replay_window = window;
        assert!(run_config(&hsf, &[]).is_err());
    }
    hsf.replay_window = 4;
    hsf.contexts_per_destination = 1;
    hsf.contexts.push(context(200, 2, 10));
    assert!(run_config(&hsf, &[]).is_err());
    hsf.contexts_per_destination = 2;
    assert!(run_config(&hsf, &[]).is_ok());
    hsf.contexts[1].id = hsf.contexts[0].id;
    assert!(run_config(&hsf, &[]).is_err());

    let hsf = policy();
    let unbound = HsfOffer::Request {
        ingress: 999,
        request: request(0, 0, MemoryCommand::Write { value: 99 }, true),
    };
    assert!(run_config(&hsf, &[unbound]).is_err());
    assert!(run_config(
        &hsf,
        &[
            trusted(0, 1, false),
            HsfOffer::Replay {
                original: 0,
                cycle: 0
            }
        ]
    )
    .is_err());
}

#[test]
fn policy_in_different_epoch_or_destination_does_not_grant_access() {
    let mut hsf = policy();
    hsf.contexts.push(HsfContext {
        destinations: vec![2],
        ..context(200, 2, 10)
    });
    hsf.rules[1].start_epoch = 1;
    hsf.controls = vec![Control {
        cycle: 5,
        action: ControlAction::Revoke { epoch: 1 },
    }];
    let result = run(
        &line(3, 20),
        &hsf,
        &[
            trusted(0, 99, true),
            HsfOffer::Request {
                ingress: 200,
                request: request(6, 0, MemoryCommand::Write { value: 99 }, true),
            },
            trusted(10, 6, true),
        ],
    );
    for id in 0..2 {
        assert!(matches!(
            result.engine.packets[id],
            PacketState::Refused {
                reason: Refusal::PolicyDenied,
                ..
            }
        ));
        assert!(matches!(result.knowledge[id], Knowledge::Unknown));
    }
    assert_eq!(result.commits.len(), 1);
    assert_eq!(result.commits[0].request_id, 2);
    conserved(&result);
}

#[test]
fn censoring_a_reply_is_not_observable_as_confirmation() {
    let result = run(&line(2, 7), &policy(), &[trusted(0, 5, true)]);
    assert_eq!(result.commits.len(), 1);
    assert!(matches!(
        result.engine.packets[0],
        PacketState::Delivered { tile: 1, cycle: 3 }
    ));
    assert!(matches!(
        result.responses[0].state,
        PacketState::InTransit {
            from: 1,
            to: 0,
            arrival_cycle: 7
        }
    ));
    assert!(matches!(result.knowledge[0], Knowledge::Unknown));
    conserved(&result);
}

#[test]
fn h_s2_authorized_validation_cost_matches_added_service_cycles() {
    let mut config = line(4, 24);
    for link in &mut config.links {
        link.bytes_per_cycle = 8;
    }
    let objects = [MemoryObject {
        owner: 3,
        ..memory()
    }];
    let mut hsf = policy();
    hsf.contexts[0].destinations = vec![3];
    for (bytes, baseline_cycle) in [(8, 8), (16, 11)] {
        let stimulus = MemoryOffer {
            destination: 3,
            bytes,
            ..request(0, 0, MemoryCommand::Write { value: 5 }, false)
        };
        config.ingress_cycles = 0;
        config.service_cycles = 0;
        let baseline =
            run_memory(&config, RoutingMode::Xy, &[], &objects, &[stimulus], None).unwrap();
        assert_eq!(baseline.commits[0].cycle, baseline_cycle);
        for (ingress, service) in [(0, 0), (1, 2), (2, 1)] {
            config.ingress_cycles = ingress;
            config.service_cycles = service;
            let expected = baseline_cycle + ingress + service;
            let secured = run_hsf(
                &config,
                RoutingMode::Xy,
                &[],
                &objects,
                &[HsfOffer::Request {
                    ingress: 100,
                    request: stimulus,
                }],
                &hsf,
            )
            .unwrap();
            assert_eq!(secured.commits[0].cycle, expected);
            assert_eq!(secured.commits[0].effect, baseline.commits[0].effect);
            conserved(&secured);
        }
    }
}

#[test]
fn stale_read_data_is_visible_only_to_audit_and_never_confirmed_to_sender() {
    let mut hsf = policy();
    hsf.controls = vec![Control {
        cycle: 7,
        action: ControlAction::Revoke { epoch: 1 },
    }];
    let initial = MemoryObject {
        initial_value: 431,
        ..memory()
    };
    let stimuli = [0, 8].map(|cycle| HsfOffer::Request {
        ingress: 100,
        request: request(cycle, 0, MemoryCommand::Read, true),
    });
    let result = run_hsf(
        &line(2, 20),
        RoutingMode::Xy,
        &[],
        &[initial],
        &stimuli,
        &hsf,
    )
    .unwrap();
    assert!(
        matches!(&result.commits[0].effect, MemoryEffect::Read { segments } if segments[0].value == 431)
    );
    assert!(result.confirmed_commit(0).is_none());
    assert!(matches!(
        result.responses[0].state,
        PacketState::Dropped {
            reason: DropReason::StaleEpoch,
            cycle: 7,
            ..
        }
    ));
    let fresh = result.confirmed_commit(1).expect("fresh reply confirmed");
    assert!(matches!(&fresh.effect, MemoryEffect::Read { segments } if segments[0].value == 431));
    conserved(&result);
}

#[test]
fn saturated_hsf_response_queue_loses_confirmation_without_undoing_write() {
    let mut config = line(2, 16);
    for link in &mut config.links {
        link.bytes_per_cycle = 32;
        link.latency_cycles = 1;
    }
    let mut hsf = policy();
    hsf.response_slots = Some(1);
    let result = run(&config, &hsf, &[trusted(0, 2, true), trusted(1, 3, true)]);
    assert_eq!(
        result
            .commits
            .iter()
            .map(|commit| (commit.request_id, commit.cycle))
            .collect::<Vec<_>>(),
        [(0, 1), (1, 2)]
    );
    assert_eq!(result.response_counts.admitted, 1);
    assert_eq!(result.response_counts.refused, 1);
    assert!(matches!(
        result.responses[1].state,
        PacketState::Refused {
            reason: Refusal::ResponseQueueFull,
            cycle: 2
        }
    ));
    assert!(result.confirmed_commit(0).is_some());
    assert!(result.confirmed_commit(1).is_none());
    conserved(&result);
}

#[test]
fn policy_rule_count_and_exact_duplicate_limits_match_the_published_contract() {
    use swsc::engine::MAX_HSF_RULES;
    let config = line(2, 10);
    let run_config =
        |hsf: &HsfConfig| run_hsf(&config, RoutingMode::Xy, &[], &[memory()], &[], hsf);
    let mut hsf = policy();
    hsf.rules.push(hsf.rules[0]);
    let duplicate = run_config(&hsf).unwrap_err();
    assert!(duplicate.contains("duplicate"), "{duplicate}");

    hsf.rules = (0..MAX_HSF_RULES as u64)
        .map(|epoch| HsfRule {
            start_epoch: epoch,
            end_epoch: epoch + 1,
            ..rule(10, HsfOperation::Write)
        })
        .collect();
    assert!(run_config(&hsf).is_ok());
    hsf.rules.push(HsfRule {
        start_epoch: MAX_HSF_RULES as u64,
        end_epoch: MAX_HSF_RULES as u64 + 1,
        ..rule(10, HsfOperation::Write)
    });
    let overflow = run_config(&hsf).unwrap_err();
    assert!(overflow.contains("rule"), "{overflow}");
}

#[test]
fn oversized_geometry_preempts_hsf_provisioning() {
    let mut config = line(17, 16);
    config.height = 16;
    let mut hsf = policy();
    hsf.contexts[0].source = u64::MAX;
    let error = run_hsf(&config, RoutingMode::Xy, &[], &[memory()], &[], &hsf).unwrap_err();
    assert!(error.contains("geometry"), "{error}");
}
