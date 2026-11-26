use std::time::Instant;
use swsc::engine::{EngineConfig, Link};
use swsc::routing::{run_routed, RoutePlanner, RoutingMode, UnroutedOffer};

fn main() -> swsc::Result<()> {
    let mut args = std::env::args().skip(1);
    let count: u64 = args.next().expect("offer count").parse().expect("u64");
    let mode = match args.next().as_deref() {
        Some("xy") => RoutingMode::Xy,
        Some("updown") => RoutingMode::UpDown,
        _ => panic!("xy or updown required"),
    };
    let output = args.next().expect("engine, json, or plan");
    assert!(args.next().is_none());
    const AXIS: u64 = 16;
    const TILES: u64 = AXIS * AXIS;

    let mut links = Vec::new();
    for tile in 0..TILES {
        let x = tile % AXIS;
        let y = tile / AXIS;
        let neighbors = [
            y.checked_sub(1).map(|north| north * AXIS + x),
            (x + 1 < AXIS).then_some(tile + 1),
            (y + 1 < AXIS).then_some(tile + AXIS),
            x.checked_sub(1).map(|west| y * AXIS + west),
        ];
        for to in neighbors.into_iter().flatten() {
            links.push(Link {
                from: tile,
                to,
                bytes_per_cycle: 16,
                latency_cycles: 2,
            });
        }
    }

    let config = EngineConfig {
        width: AXIS,
        height: AXIS,
        links,
        injection_slots: 4,
        directional_slots: 4,
        reception_slots: 4,
        ingress_cycles: 0,
        service_cycles: 0,
        horizon_cycles: count.div_ceil(16) + 10_000,
    };

    let offers: Vec<_> = (0..count)
        .map(|id| {
            let source = id % TILES;
            UnroutedOffer {
                cycle: id / 16,
                source,
                destination: source ^ 0x88,
                bytes: 32,
            }
        })
        .collect();
    let started = Instant::now();
    if output == "plan" {
        let planner = RoutePlanner::new(&config, mode, &[])?;
        planner.verify_dependencies()?;
        let dependency_ms = started.elapsed().as_secs_f64() * 1_000.0;
        let started = Instant::now();
        let mut hops = 0;
        for offer in offers {
            hops += planner
                .route(offer.source, offer.destination)?
                .expect("intact mesh")
                .len()
                - 1;
        }
        println!(
            "route_dependencies_ms={dependency_ms:.3} route_lookups_ms={:.3} planned_hops={hops}",
            started.elapsed().as_secs_f64() * 1_000.0
        );
        return Ok(());
    }

    let result = run_routed(&config, mode, &[], &offers)?;
    println!(
        "simulation_ms={:.3} events={} counts={:?}",
        started.elapsed().as_secs_f64() * 1_000.0,
        result.events.len(),
        result.counts
    );
    assert_eq!(result.counts.offered, count);
    assert_eq!(result.counts.delivered + result.counts.refused, count);
    if matches!(mode, RoutingMode::Xy) {
        assert_eq!(result.counts.delivered, count);
    }
    assert_eq!(result.counts.in_flight, 0);

    match output.as_str() {
        "engine" => {}
        "json" => {
            let started = Instant::now();
            let bytes = result.canonical_json()?;
            use sha2::{Digest, Sha256};
            let encoding_ms = started.elapsed().as_secs_f64() * 1_000.0;
            println!(
                "encoding_ms={encoding_ms:.3} canonical_bytes={} sha256={:x}",
                bytes.len(),
                Sha256::digest(&bytes)
            );
        }
        _ => panic!("engine, json, or plan required"),
    }
    Ok(())
}
