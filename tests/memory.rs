use swsc::engine::{
    run_memory, Counts, EngineConfig, Knowledge, Link, MemoryCommand, MemoryEffect, MemoryObject,
    MemoryOffer, MemoryOperation, MemoryResult, PacketState, Refusal, RESPONSE_ID_BASE,
};
use swsc::routing::RoutingMode;

fn mesh(width: u64, height: u64, horizon_cycles: u64) -> EngineConfig {
    let mut links = Vec::new();
    for source in 0..width * height {
        for destination in 0..width * height {
            let x = (source % width).abs_diff(destination % width);
            let y = (source / width).abs_diff(destination / width);
            if x + y == 1 {
                links.push(Link {
                    from: source,
                    to: destination,
                    bytes_per_cycle: 16,
                    latency_cycles: 2,
                });
            }
        }
    }
    EngineConfig {
        width,
        height,
        links,
        injection_slots: 4,
        directional_slots: 2,
        reception_slots: 2,
        ingress_cycles: 0,
        service_cycles: 0,
        horizon_cycles,
    }
}

fn object(owner: u64) -> MemoryObject {
    MemoryObject {
        id: 42,
        owner,
        size_bytes: 8,
        initial_value: 0,
    }
}

fn request(
    cycle: u64,
    source: u64,
    destination: u64,
    memory: (u64, u64, MemoryCommand),
    response: bool,
) -> MemoryOffer {
    let (offset, size, command) = memory;
    MemoryOffer {
        cycle,
        source,
        destination,
        bytes: 32,
        operation: MemoryOperation {
            object: 42,
            offset,
            size,
            command,
        },
        response_bytes: response.then_some(32),
    }
}

fn write(cycle: u64, value: u64) -> MemoryOffer {
    request(cycle, 0, 1, (0, 8, MemoryCommand::Write { value }), true)
}

fn read_segments(result: &MemoryResult, request_id: u64) -> Vec<(u64, u64, u64)> {
    let commit = result
        .commits
        .iter()
        .find(|commit| commit.request_id == request_id)
        .expect("read committed");
    let MemoryEffect::Read { segments } = &commit.effect else {
        panic!("request {request_id} was not a read");
    };
    segments
        .iter()
        .map(|segment| (segment.start, segment.end, segment.value))
        .collect()
}

fn count_states<'a>(states: impl IntoIterator<Item = &'a PacketState>) -> Counts {
    let mut counts = Counts::default();
    for state in states {
        counts.offered += 1;
        match state {
            PacketState::PendingAdmission { .. } => counts.pending_admission += 1,
            PacketState::Queued { .. }
            | PacketState::InTransit { .. }
            | PacketState::Reception { .. }
            | PacketState::InService { .. } => {
                counts.admitted += 1;
                counts.in_flight += 1;
            }
            PacketState::Delivered { .. } => {
                counts.admitted += 1;
                counts.delivered += 1;
            }
            PacketState::Dropped { .. } => {
                counts.admitted += 1;
                counts.dropped += 1;
            }
            PacketState::Refused { .. } => counts.refused += 1,
        }
    }
    counts
}

fn conservation(counts: &Counts) {
    assert_eq!(
        counts.offered,
        counts.admitted + counts.pending_admission + counts.refused
    );
    assert_eq!(
        counts.admitted,
        counts.delivered + counts.dropped + counts.in_flight
    );
}

fn all_classes_conserve_by_id(result: &MemoryResult) {
    assert_eq!(
        result.request_counts,
        count_states(result.engine.packets.iter())
    );
    assert_eq!(
        result.response_counts,
        count_states(result.responses.iter().map(|response| &response.state))
    );
    assert_eq!(
        result.engine.counts,
        count_states(
            result
                .engine
                .packets
                .iter()
                .chain(result.responses.iter().map(|response| &response.state))
        )
    );
    for counts in [
        &result.request_counts,
        &result.response_counts,
        &result.engine.counts,
    ] {
        conservation(counts);
    }
    let response_ids: std::collections::BTreeSet<_> = result
        .responses
        .iter()
        .map(|response| response.id)
        .collect();
    assert_eq!(response_ids.len(), result.responses.len());
    for response in &result.responses {
        assert_eq!(response.id, RESPONSE_ID_BASE + response.request_id);
        assert!(result
            .commits
            .iter()
            .any(|commit| commit.request_id == response.request_id));
        assert!(result
            .engine
            .events
            .iter()
            .any(|event| event.packet == response.id));
    }
}

#[test]
fn h_m1_write_confirmation_then_read_observes_the_committed_value() {
    let requests = [
        write(0, 1),
        request(8, 0, 1, (0, 8, MemoryCommand::Read), true),
    ];
    let result = run_memory(
        &mesh(2, 1, 20),
        RoutingMode::Xy,
        &[],
        &[object(1)],
        &requests,
        Some(1),
    )
    .unwrap();
    let commits: Vec<_> = result
        .commits
        .iter()
        .map(|commit| (commit.request_id, commit.tile, commit.cycle))
        .collect();
    assert_eq!(commits, [(0, 1, 3), (1, 1, 11)]);
    assert_eq!(read_segments(&result, 1), [(0, 8, 1)]);
    assert!(matches!(
        result.knowledge[0],
        Knowledge::Confirmed { response_id, cycle: 7 } if response_id == RESPONSE_ID_BASE
    ));
    assert!(matches!(
        result.knowledge[1],
        Knowledge::Confirmed { response_id, cycle: 15 } if response_id == RESPONSE_ID_BASE + 1
    ));
    all_classes_conserve_by_id(&result);
}

#[test]
fn h_m1_concurrent_owner_writes_are_read_in_commit_order() {
    for owner_write_cycle in 0..=16 {
        let requests = [
            write(0, 1),
            request(
                owner_write_cycle,
                1,
                1,
                (0, 8, MemoryCommand::Write { value: 9 }),
                false,
            ),
            request(8, 0, 1, (0, 8, MemoryCommand::Read), true),
        ];
        let result = run_memory(
            &mesh(2, 1, 30),
            RoutingMode::Xy,
            &[],
            &[object(1)],
            &requests,
            Some(1),
        )
        .unwrap();
        assert_eq!(result.commits.len(), 3);
        let mut expected = 0;
        for commit in &result.commits {
            match commit.request_id {
                0 => expected = 1,
                1 => expected = 9,
                2 => break,
                _ => panic!("unknown request ID"),
            }
        }
        assert_eq!(
            read_segments(&result, 2),
            [(0, 8, expected)],
            "local write offered at cycle {owner_write_cycle}"
        );
        assert!(matches!(result.knowledge[2], Knowledge::Confirmed { .. }));
        all_classes_conserve_by_id(&result);
    }
}

#[test]
fn v07_out_of_range_operations_preserve_atomicity_and_absolute_offsets() {
    let mut unknown = request(10, 0, 1, (0, 1, MemoryCommand::Read), false);
    unknown.operation.object = 99;
    let requests = [
        request(0, 0, 1, (2, 4, MemoryCommand::Write { value: 11 }), false),
        request(2, 0, 1, (7, 1, MemoryCommand::Write { value: 22 }), false),
        request(4, 0, 1, (7, 2, MemoryCommand::Write { value: 99 }), false),
        request(
            6,
            0,
            1,
            (u64::MAX, 9, MemoryCommand::Write { value: 99 }),
            false,
        ),
        request(8, 0, 0, (0, 1, MemoryCommand::Read), false),
        unknown,
        request(12, 0, 1, (1, 7, MemoryCommand::Read), false),
    ];
    let result = run_memory(
        &mesh(2, 1, 30),
        RoutingMode::Xy,
        &[],
        &[object(1)],
        &requests,
        None,
    )
    .unwrap();
    for (id, reason) in [
        (2, Refusal::MemoryBounds),
        (3, Refusal::MemoryBounds),
        (4, Refusal::WrongMemoryOwner),
        (5, Refusal::MemoryObject),
    ] {
        assert!(matches!(
            result.engine.packets[id],
            PacketState::Refused { reason: actual, .. } if actual == reason
        ));
    }
    assert_eq!(result.commits.len(), 3);
    assert_eq!(
        read_segments(&result, 6),
        [(1, 2, 0), (2, 6, 11), (6, 7, 0), (7, 8, 22)]
    );
    assert!(result.responses.is_empty());
    assert!(result
        .knowledge
        .iter()
        .all(|state| matches!(state, Knowledge::Unknown)));
    all_classes_conserve_by_id(&result);
}

fn remove_edge(config: &mut EngineConfig, a: u64, b: u64) {
    config
        .links
        .retain(|link| (link.from, link.to) != (a, b) && (link.from, link.to) != (b, a));
}

#[test]
fn xy_return_route_loss_preserves_effect_and_leaves_knowledge_unknown() {
    let mut config = mesh(2, 2, 24);
    remove_edge(&mut config, 2, 3);
    let requests = [
        request(0, 0, 3, (0, 8, MemoryCommand::Write { value: 77 }), true),
        request(8, 0, 3, (0, 8, MemoryCommand::Read), false),
    ];
    let result = run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[object(3)],
        &requests,
        Some(1),
    )
    .unwrap();
    assert_eq!(result.commits.len(), 2);
    assert_eq!(result.commits[0].cycle, 7);
    assert_eq!(read_segments(&result, 1), [(0, 8, 77)]);
    assert_eq!(result.responses.len(), 1);
    let response = &result.responses[0];
    assert_eq!(
        (response.source, response.destination, response.bytes),
        (3, 0, 32)
    );
    assert!(matches!(
        response.state,
        PacketState::Refused {
            cycle: 7,
            reason: Refusal::NoRoute
        }
    ));
    assert!(matches!(result.knowledge[0], Knowledge::Unknown));
    assert_eq!(result.request_counts.delivered, 2);
    assert_eq!(result.response_counts.admitted, 0);
    assert_eq!(result.response_counts.refused, 1);
    all_classes_conserve_by_id(&result);

    remove_edge(&mut config, 1, 3);
    let disconnected = run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[object(3)],
        &requests,
        Some(1),
    )
    .unwrap();
    assert!(disconnected.commits.is_empty());
    assert!(disconnected.responses.is_empty());
    assert_eq!(disconnected.request_counts.refused, 2);
    all_classes_conserve_by_id(&disconnected);
}

#[test]
fn saturated_response_fifo_never_blocks_a_commit() {
    let mut config = mesh(2, 1, 72);
    for link in &mut config.links {
        link.latency_cycles = 1;
        link.bytes_per_cycle = if link.from == 0 { 32 } else { 1 };
    }
    let requests = [
        write(0, 1),
        write(1, 2),
        write(2, 3),
        request(4, 0, 1, (0, 8, MemoryCommand::Read), false),
    ];
    let result = run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[object(1)],
        &requests,
        Some(1),
    )
    .unwrap();
    let cycle_by_id: Vec<_> = result
        .commits
        .iter()
        .map(|entry| (entry.request_id, entry.cycle))
        .collect();
    assert_eq!(cycle_by_id, [(0, 1), (1, 2), (2, 3), (3, 5)]);
    assert_eq!(read_segments(&result, 3), [(0, 8, 3)]);
    assert_eq!(result.responses.len(), 3);

    let response = |id| {
        result
            .responses
            .iter()
            .find(|response| response.request_id == id)
            .expect("counted offered response")
    };
    assert!(matches!(
        response(1).state,
        PacketState::Refused {
            cycle: 2,
            reason: Refusal::ResponseQueueFull
        }
    ));
    assert!(matches!(
        response(0).state,
        PacketState::Delivered { tile: 0, cycle: 34 }
    ));
    assert!(matches!(
        response(2).state,
        PacketState::Delivered { tile: 0, cycle: 66 }
    ));
    assert!(matches!(result.knowledge[1], Knowledge::Unknown));
    assert!(matches!(
        result.knowledge[0],
        Knowledge::Confirmed { cycle: 34, .. }
    ));
    assert!(matches!(
        result.knowledge[2],
        Knowledge::Confirmed { cycle: 66, .. }
    ));
    assert_eq!(result.request_counts.delivered, 4);
    assert_eq!(result.response_counts.admitted, 2);
    assert_eq!(result.response_counts.refused, 1);
    assert_eq!(result.response_counts.delivered, 2);
    all_classes_conserve_by_id(&result);
}

#[test]
fn censoring_preserves_request_effect_and_response_queue_or_reservation() {
    let requests = [write(0, 1)];
    let run_before = |horizon| {
        run_memory(
            &mesh(2, 1, horizon),
            RoutingMode::Xy,
            &[],
            &[object(1)],
            &requests,
            Some(1),
        )
        .unwrap()
    };
    let before_commit = run_before(3);
    assert!(before_commit.commits.is_empty());
    assert!(before_commit.responses.is_empty());
    assert!(matches!(
        before_commit.engine.packets[0],
        PacketState::InTransit {
            from: 0,
            to: 1,
            arrival_cycle: 3
        }
    ));
    all_classes_conserve_by_id(&before_commit);

    let queued = run_before(4);
    assert_eq!(queued.commits.len(), 1);
    assert_eq!(queued.responses.len(), 1);
    assert!(matches!(
        queued.responses[0].state,
        PacketState::Queued { tile: 1, .. }
    ));
    assert!(matches!(queued.knowledge[0], Knowledge::Unknown));
    all_classes_conserve_by_id(&queued);

    let reserved = run_before(7);
    assert_eq!(reserved.commits.len(), 1);
    assert!(matches!(
        reserved.responses[0].state,
        PacketState::InTransit {
            from: 1,
            to: 0,
            arrival_cycle: 7
        }
    ));
    assert!(matches!(reserved.knowledge[0], Knowledge::Unknown));
    all_classes_conserve_by_id(&reserved);

    let complete = run_before(8);
    assert_eq!(complete.commits.len(), 1);
    assert!(matches!(
        complete.responses[0].state,
        PacketState::Delivered { tile: 0, cycle: 7 }
    ));
    assert!(matches!(
        complete.knowledge[0],
        Knowledge::Confirmed { cycle: 7, .. }
    ));
    all_classes_conserve_by_id(&complete);
}

#[test]
fn validates_object_definitions_and_response_queue_limits() {
    let config = mesh(2, 1, 16);
    assert!(run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[object(1), object(1)],
        &[],
        None
    )
    .is_err());
    assert!(run_memory(&config, RoutingMode::Xy, &[], &[object(2)], &[], None).is_err());
    let empty = MemoryObject {
        size_bytes: 0,
        ..object(1)
    };
    assert!(run_memory(&config, RoutingMode::Xy, &[], &[empty], &[], None).is_err());
    for slots in [0, 257] {
        assert!(run_memory(
            &config,
            RoutingMode::Xy,
            &[],
            &[object(1)],
            &[],
            Some(slots)
        )
        .is_err());
    }
    assert!(run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[object(1)],
        &[write(0, 1)],
        None
    )
    .is_err());
    let late = run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[object(1)],
        &[write(16, 1)],
        Some(1),
    )
    .unwrap_err();
    assert!(late.contains("cycle outside exclusive horizon"), "{late}");
    let bad_response = MemoryOffer {
        response_bytes: Some(0),
        ..write(0, 1)
    };
    assert!(run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[object(1)],
        &[bad_response],
        Some(1)
    )
    .is_err());
}

#[test]
fn segmented_memory_accepts_the_last_byte_of_a_sparse_u64_object() {
    let maximum = MemoryObject {
        size_bytes: u64::MAX,
        ..object(0)
    };
    let requests = [
        request(
            0,
            0,
            0,
            (u64::MAX - 2, 2, MemoryCommand::Write { value: 5 }),
            false,
        ),
        request(
            2,
            0,
            0,
            (u64::MAX - 1, 2, MemoryCommand::Write { value: 9 }),
            false,
        ),
        request(4, 0, 0, (u64::MAX - 3, 3, MemoryCommand::Read), false),
    ];
    let result = run_memory(
        &mesh(1, 1, 8),
        RoutingMode::Xy,
        &[],
        &[maximum],
        &requests,
        None,
    )
    .unwrap();
    assert_eq!(
        read_segments(&result, 2),
        [(u64::MAX - 3, u64::MAX - 2, 0), (u64::MAX - 2, u64::MAX, 5)]
    );
    assert!(matches!(
        result.engine.packets[1],
        PacketState::Refused {
            reason: Refusal::MemoryBounds,
            ..
        }
    ));
    all_classes_conserve_by_id(&result);
}

#[test]
fn symbolic_budget_counts_committed_read_snapshots_as_well_as_live_segments() {
    let object = MemoryObject {
        size_bytes: 32,
        ..object(0)
    };
    let mut requests = Vec::new();
    for offset in 0..32 {
        requests.push(request(
            offset,
            0,
            0,
            (offset, 1, MemoryCommand::Write { value: offset + 1 }),
            false,
        ));
    }
    // 32 live segments plus 32 × 32,767 captured segments exactly exhaust 2^20.
    for index in 0..32_767 {
        requests.push(request(
            32 + index,
            0,
            0,
            (0, 32, MemoryCommand::Read),
            false,
        ));
    }
    let overflow_cycle = requests.len() as u64;
    let config = mesh(1, 1, overflow_cycle + 3);
    let at_limit = run_memory(&config, RoutingMode::Xy, &[], &[object], &requests, None).unwrap();
    assert_eq!(at_limit.commits.len(), requests.len());
    assert_eq!(at_limit.request_counts.delivered, requests.len() as u64);
    drop(at_limit);

    requests.push(request(
        overflow_cycle,
        0,
        0,
        (0, 1, MemoryCommand::Read),
        false,
    ));
    let beyond_limit =
        run_memory(&config, RoutingMode::Xy, &[], &[object], &requests, None).unwrap_err();
    assert!(
        beyond_limit.contains("symbolic segment budget"),
        "{beyond_limit}"
    );
}

#[test]
fn read_snapshot_survives_overwrite_before_confirmation() {
    let mut config = mesh(2, 1, 20);
    let mut separate_object = request(10, 0, 1, (0, 8, MemoryCommand::Read), false);
    separate_object.operation.object = 99;
    let requests = [
        request(0, 0, 1, (0, 8, MemoryCommand::Read), true),
        request(3, 1, 1, (0, 8, MemoryCommand::Write { value: 11 }), false),
        request(8, 0, 1, (0, 8, MemoryCommand::Read), false),
        separate_object,
    ];
    let objects = [
        MemoryObject {
            initial_value: 5,
            ..object(1)
        },
        MemoryObject {
            id: 99,
            initial_value: 7,
            ..object(1)
        },
    ];
    let result = run_memory(&config, RoutingMode::Xy, &[], &objects, &requests, Some(1)).unwrap();
    assert_eq!(result.commits[0].cycle, 3);
    assert_eq!(result.commits[1].cycle, 4);
    assert!(matches!(
        result.knowledge[0],
        Knowledge::Confirmed { cycle: 7, .. }
    ));
    assert_eq!(read_segments(&result, 0), [(0, 8, 5)]);
    assert_eq!(read_segments(&result, 2), [(0, 8, 11)]);
    assert_eq!(read_segments(&result, 3), [(0, 8, 7)]);

    config.links.reverse();
    let permuted = run_memory(
        &config,
        RoutingMode::Xy,
        &[],
        &[objects[1], objects[0]],
        &requests,
        Some(1),
    )
    .unwrap();
    assert_eq!(
        result.canonical_json().unwrap(),
        permuted.canonical_json().unwrap()
    );
    all_classes_conserve_by_id(&result);
}
