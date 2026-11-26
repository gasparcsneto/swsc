use swsc::engine::{EngineConfig, EventKind, Link, PacketState, Refusal};
use swsc::routing::{
    run_routed, RoutePlanner, RoutingMode, UnroutedOffer, MAX_ROUTED_HOPS, MAX_ROUTED_OFFERS,
    MAX_ROUTING_TILES,
};

fn mesh(width: u64, height: u64) -> EngineConfig {
    let mut links = Vec::new();
    for tile in 0..width * height {
        for next in neighbors(width, height, tile) {
            links.push(Link {
                from: tile,
                to: next,
                bytes_per_cycle: 8,
                latency_cycles: 2,
            });
        }
    }
    EngineConfig {
        width,
        height,
        links,
        injection_slots: 4,
        directional_slots: 1,
        reception_slots: 1,
        ingress_cycles: 0,
        service_cycles: 0,
        horizon_cycles: 272,
    }
}

fn neighbors(width: u64, height: u64, tile: u64) -> impl Iterator<Item = u64> {
    let x = tile % width;
    let y = tile / width;
    [
        y.checked_sub(1).map(|north| north * width + x),
        (x + 1 < width).then_some(tile + 1),
        (y + 1 < height).then_some(tile + width),
        x.checked_sub(1).map(|west| y * width + west),
    ]
    .into_iter()
    .flatten()
}

fn remove_bidirectional(config: &mut EngineConfig, a: u64, b: u64) {
    config
        .links
        .retain(|link| (link.from, link.to) != (a, b) && (link.from, link.to) != (b, a));
}

fn offer(cycle: u64, source: u64, destination: u64, bytes: u64) -> UnroutedOffer {
    UnroutedOffer {
        cycle,
        source,
        destination,
        bytes,
    }
}

fn orthogonal_path(width: u64, a: u64, b: u64) -> Vec<u64> {
    let mut current = a;
    let mut path = vec![a];
    while current % width != b % width {
        current = if current % width < b % width {
            current + 1
        } else {
            current - 1
        };
        path.push(current);
    }
    while current / width != b / width {
        current = if current / width < b / width {
            current + width
        } else {
            current - width
        };
        path.push(current);
    }
    path
}

#[test]
fn v01_xy_matches_manhattan_and_axis_order_for_all_intact_pairs() {
    for (width, height) in [(1, 1), (2, 2), (4, 4), (1, 4), (4, 1)] {
        let config = mesh(width, height);
        let planner = RoutePlanner::new(&config, RoutingMode::Xy, &[]).unwrap();
        planner.verify_dependencies().unwrap();
        for source in 0..width * height {
            for destination in 0..width * height {
                let route = planner.route(source, destination).unwrap().unwrap();
                assert_eq!(route, orthogonal_path(width, source, destination));
                let hops = (source % width).abs_diff(destination % width)
                    + (source / width).abs_diff(destination / width);
                assert_eq!(route.len() as u64 - 1, hops);
                assert!(planner.physically_reachable(source, destination).unwrap());
            }
        }
    }
}

#[test]
fn v02_routes_into_the_engine_without_changing_analytic_cycles() {
    let config = mesh(3, 3);
    for (bytes, expected_time, expected_starts) in [(8, 8, [0, 3, 6]), (16, 11, [0, 4, 8])] {
        let result = run_routed(&config, RoutingMode::Xy, &[], &[offer(0, 0, 5, bytes)]).unwrap();
        let starts: Vec<_> = result
            .events
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::Granted { from, to, .. } => Some((from, to, event.cycle)),
                _ => None,
            })
            .collect();
        assert_eq!(
            starts,
            [
                (0, 1, expected_starts[0]),
                (1, 2, expected_starts[1]),
                (2, 5, expected_starts[2])
            ]
        );
        assert_eq!(
            result.packets,
            [PacketState::Delivered {
                tile: 5,
                cycle: expected_time
            }]
        );
    }
}

#[test]
fn v03_reachable_detour_and_partition_are_distinct() {
    let mut config = mesh(3, 2);
    remove_bidirectional(&mut config, 1, 2);
    let xy = RoutePlanner::new(&config, RoutingMode::Xy, &[]).unwrap();
    let up_down = RoutePlanner::new(&config, RoutingMode::UpDown, &[]).unwrap();
    assert!(xy.physically_reachable(0, 2).unwrap());
    assert_eq!(xy.route(0, 2).unwrap(), None);
    assert_eq!(up_down.route(0, 2).unwrap(), Some(vec![0, 1, 4, 5, 2]));
    up_down.verify_dependencies().unwrap();

    for (mode, expected_packet) in [
        (
            RoutingMode::Xy,
            PacketState::Refused {
                cycle: 0,
                reason: Refusal::NoRoute,
            },
        ),
        (
            RoutingMode::UpDown,
            PacketState::Delivered { tile: 2, cycle: 11 },
        ),
    ] {
        let result = run_routed(&config, mode, &[], &[offer(0, 0, 2, 8)]).unwrap();
        assert_eq!(result.packets, [expected_packet]);
    }

    remove_bidirectional(&mut config, 4, 5);
    for mode in [RoutingMode::Xy, RoutingMode::UpDown] {
        let disconnected = RoutePlanner::new(&config, mode, &[]).unwrap();
        assert!(!disconnected.physically_reachable(0, 2).unwrap());
        assert_eq!(disconnected.route(0, 2).unwrap(), None);
        assert_eq!(disconnected.route(2, 5).unwrap(), Some(vec![2, 5]));
        disconnected.verify_dependencies().unwrap();
    }
}

#[test]
fn h_n2_chooses_the_first_legal_shortest_detour_on_four_by_four() {
    let mut config = mesh(4, 4);
    remove_bidirectional(&mut config, 5, 6);
    let xy = RoutePlanner::new(&config, RoutingMode::Xy, &[]).unwrap();
    let up_down = RoutePlanner::new(&config, RoutingMode::UpDown, &[]).unwrap();
    assert_eq!(xy.route(4, 7).unwrap(), None);
    assert_eq!(up_down.route(4, 7).unwrap(), Some(vec![4, 0, 1, 2, 3, 7]));
    up_down.verify_dependencies().unwrap();
    let result = run_routed(&config, RoutingMode::UpDown, &[], &[offer(0, 4, 7, 8)]).unwrap();
    assert_eq!(
        result.packets,
        [PacketState::Delivered { tile: 7, cycle: 14 }]
    );
}

#[test]
fn v04_contention_and_admission_refusals_drain_by_id() {
    let mut config = mesh(3, 1);
    config.injection_slots = 1;
    config.service_cycles = 3;
    let stimuli = [
        offer(0, 0, 1, 8),
        offer(0, 0, 1, 8),
        offer(0, 2, 1, 8),
        offer(0, 2, 1, 8),
    ];
    for mode in [RoutingMode::Xy, RoutingMode::UpDown] {
        let result = run_routed(&config, mode, &[], &stimuli).unwrap();
        assert_eq!(
            result.packets,
            [
                PacketState::Delivered { tile: 1, cycle: 8 },
                PacketState::Refused {
                    cycle: 0,
                    reason: Refusal::InjectionFull
                },
                PacketState::Delivered { tile: 1, cycle: 5 },
                PacketState::Refused {
                    cycle: 0,
                    reason: Refusal::InjectionFull
                },
            ]
        );
        assert_eq!(result.counts.offered, 4);
        assert_eq!(result.counts.admitted, 2);
        assert_eq!(result.counts.refused, 2);
        assert_eq!(result.counts.delivered, 2);
        assert_eq!(result.counts.in_flight, 0);
    }
}

// Independent closure over the physical graph for the 2x2 cases.
fn distances(config: &EngineConfig) -> [[u8; 4]; 4] {
    let mut distance = [[u8::MAX; 4]; 4];
    for (tile, row) in distance.iter_mut().enumerate() {
        row[tile] = 0;
    }
    for link in &config.links {
        distance[link.from as usize][link.to as usize] = 1;
    }
    for through in 0..4 {
        for source in 0..4 {
            for destination in 0..4 {
                distance[source][destination] = distance[source][destination]
                    .min(distance[source][through].saturating_add(distance[through][destination]));
            }
        }
    }
    distance
}

// Enumerate simple paths in NESW order. Select the first shortest path whose
// rank is strictly decreasing then increasing within the component.
fn expected_up_down(edges: &[[u8; 4]; 4], source: u64, target: u64) -> Option<Vec<u64>> {
    let root = (0..4).find(|&tile| edges[tile][source as usize] != u8::MAX)?;
    let mut best: Option<Vec<u64>> = None;
    let mut pending = vec![(vec![source], false)];
    while let Some((path, descending_done)) = pending.pop() {
        let last = path[path.len() - 1];
        if last == target {
            if best.as_ref().is_none_or(|old| path.len() < old.len()) {
                best = Some(path);
            }
            continue;
        }
        let candidates: Vec<_> = neighbors(2, 2, last).collect();
        for next in candidates.into_iter().rev() {
            if edges[last as usize][next as usize] != 1 || path.contains(&next) {
                continue;
            }
            let down = (edges[root][last as usize], last) < (edges[root][next as usize], next);
            if descending_done && !down {
                continue;
            }
            let mut extended = path.clone();
            extended.push(next);
            pending.push((extended, descending_done || down));
        }
    }
    best
}

#[test]
fn all_sixteen_two_by_two_masks_have_correct_routes_and_drain() {
    let physical_edges = [(0, 1), (0, 2), (1, 3), (2, 3)];
    for mask in 0..16 {
        let mut config = mesh(2, 2);
        config.service_cycles = 1;
        for (bit, (a, b)) in physical_edges.into_iter().enumerate() {
            if mask & (1 << bit) != 0 {
                remove_bidirectional(&mut config, a, b);
            }
        }
        let distances = distances(&config);
        for mode in [RoutingMode::Xy, RoutingMode::UpDown] {
            let planner = RoutePlanner::new(&config, mode, &[]).unwrap();
            planner.verify_dependencies().unwrap();
            let mut stimuli = Vec::new();
            let mut predictions = Vec::new();
            for source in 0..4 {
                for destination in 0..4 {
                    let connected = distances[source as usize][destination as usize] != u8::MAX;
                    let expected = match mode {
                        RoutingMode::Xy => {
                            let path = orthogonal_path(2, source, destination);
                            path.windows(2)
                                .all(|edge| distances[edge[0] as usize][edge[1] as usize] == 1)
                                .then_some(path)
                        }
                        RoutingMode::UpDown => expected_up_down(&distances, source, destination),
                    };
                    assert_eq!(
                        planner.physically_reachable(source, destination).unwrap(),
                        connected,
                        "connectivity mask {mask}, {source}→{destination}"
                    );
                    assert_eq!(
                        planner.route(source, destination).unwrap(),
                        expected,
                        "route mask {mask}, {mode:?}, {source}→{destination}"
                    );
                    if mode == RoutingMode::UpDown {
                        assert_eq!(expected.is_some(), connected);
                    }
                    predictions.push(expected.is_some());
                    stimuli.push(offer(stimuli.len() as u64, source, destination, 8));
                }
            }
            let outputs = run_routed(&config, mode, &[], &stimuli).unwrap();
            for (id, (state, predicted)) in outputs.packets.iter().zip(predictions).enumerate() {
                match state {
                    PacketState::Delivered { tile, .. } if predicted => {
                        assert_eq!(*tile, stimuli[id].destination);
                    }
                    PacketState::Refused {
                        reason: Refusal::NoRoute,
                        ..
                    } if !predicted => {}
                    _ => panic!("mask {mask}, mode {mode:?}, offer {id}: {state:?}"),
                }
            }
            assert_eq!(outputs.counts.offered, 16);
            assert_eq!(outputs.counts.pending_admission, 0);
            assert_eq!(outputs.counts.in_flight, 0);
            assert_eq!(outputs.counts.dropped, 0);
            assert_eq!(outputs.counts.admitted, outputs.counts.delivered);
            assert_eq!(outputs.counts.delivered + outputs.counts.refused, 16);
        }
    }
}

#[test]
fn failed_tiles_and_asymmetric_edges_constrain_only_valid_paths() {
    let config = mesh(2, 2);
    let planner = RoutePlanner::new(&config, RoutingMode::UpDown, &[1]).unwrap();
    assert_eq!(planner.route(1, 1).unwrap(), None);
    assert!(!planner.physically_reachable(1, 1).unwrap());
    assert_eq!(planner.route(0, 3).unwrap(), Some(vec![0, 2, 3]));
    assert!(planner.route(4, 0).is_err());
    assert!(RoutePlanner::new(&config, RoutingMode::UpDown, &[1, 1]).is_err());
    assert!(RoutePlanner::new(&config, RoutingMode::UpDown, &[4]).is_err());

    let mut config = mesh(2, 1);
    config.links.retain(|link| (link.from, link.to) != (1, 0));
    assert!(RoutePlanner::new(&config, RoutingMode::UpDown, &[]).is_err());
    let xy = RoutePlanner::new(&config, RoutingMode::Xy, &[]).unwrap();
    assert!(xy.physically_reachable(0, 1).unwrap());
    assert!(!xy.physically_reachable(1, 0).unwrap());
    assert_eq!(xy.route(0, 1).unwrap(), Some(vec![0, 1]));
    assert_eq!(xy.route(1, 0).unwrap(), None);
}

#[test]
fn routing_tile_budget_accepts_sixteen_square_and_rejects_larger_planner() {
    assert_eq!(MAX_ROUTING_TILES, 256);
    let config = mesh(16, 16);
    let planner = RoutePlanner::new(&config, RoutingMode::UpDown, &[]).unwrap();
    assert_eq!(planner.route(0, 255).unwrap().unwrap().len(), 31);
    assert!(RoutePlanner::new(&mesh(16, 17), RoutingMode::Xy, &[]).is_err());
}

#[test]
fn routed_offer_hop_budget_prevents_materializing_oversized_trace() {
    assert_eq!(MAX_ROUTED_HOPS, 1 << 20);
    let mut config = mesh(16, 16);
    let zigzag_order: Vec<_> = (0..256)
        .map(|tile| {
            let row = tile / 16;
            let offset = tile % 16;
            row * 16 + if row % 2 == 0 { offset } else { 15 - offset }
        })
        .collect();
    let physical_path: std::collections::BTreeSet<_> = zigzag_order
        .windows(2)
        .flat_map(|edge| [(edge[0], edge[1]), (edge[1], edge[0])])
        .collect();
    config
        .links
        .retain(|link| physical_path.contains(&(link.from, link.to)));
    let mut stimuli = vec![offer(0, 0, 240, 8); MAX_ROUTED_HOPS / 255];
    let residual_path_hops = MAX_ROUTED_HOPS % 255 + 1;
    stimuli.push(offer(0, 0, zigzag_order[residual_path_hops], 8));
    let failure = run_routed(&config, RoutingMode::UpDown, &[], &stimuli).unwrap_err();
    assert!(failure.contains("hop"), "{failure}");
}

#[test]
fn up_down_ties_prioritize_south_over_west_around_a_cut() {
    let mut config = mesh(3, 3);
    remove_bidirectional(&mut config, 0, 1);
    let planner = RoutePlanner::new(&config, RoutingMode::UpDown, &[]).unwrap();
    // Both 2→5→4→3→0 and 2→1→4→3→0 are legal four-hop routes.
    assert_eq!(planner.route(2, 0).unwrap(), Some(vec![2, 5, 4, 3, 0]));

    config.links.reverse();
    let reordered = RoutePlanner::new(&config, RoutingMode::UpDown, &[]).unwrap();
    assert_eq!(reordered.route(2, 0).unwrap(), Some(vec![2, 5, 4, 3, 0]));
}

#[test]
fn input_budget_rejects_one_offer_past_declared_limit() {
    let oversized = (0..=MAX_ROUTED_OFFERS)
        .map(|_| offer(0, 0, 0, 8))
        .collect::<Vec<_>>();
    let failure = run_routed(&mesh(1, 1), RoutingMode::Xy, &[], &oversized).unwrap_err();
    assert!(failure.contains("offers"), "{failure}");
}

#[test]
fn shared_routes_preserve_explicit_trace_ids_and_canonical_bytes() {
    use swsc::engine::{run, Offer};

    let mut config = mesh(3, 2);
    config.links.retain(|link| (link.from, link.to) != (1, 0));
    let stimuli = [
        offer(3, 0, 1, 8),
        offer(0, 1, 0, 8),
        offer(0, 0, 1, 8),
        offer(1, 2, 2, 8),
        offer(0, 0, 1, 16),
    ];
    let explicit: Vec<_> = stimuli
        .iter()
        .zip([vec![0, 1], vec![], vec![0, 1], vec![2], vec![0, 1]])
        .map(|(offer, route)| Offer {
            cycle: offer.cycle,
            source: offer.source,
            destination: offer.destination,
            bytes: offer.bytes,
            route,
        })
        .collect();
    let explicit = run(&config, &explicit).unwrap();
    let shared = run_routed(&config, RoutingMode::Xy, &[], &stimuli).unwrap();
    assert_eq!(
        shared.canonical_json().unwrap(),
        explicit.canonical_json().unwrap()
    );
}
