//! Local adapter for the frozen CAP-01 collecting reference engine.

use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, BufWriter, Write};
use swsc::engine::{EngineConfig, Link};
use swsc::routing::{run_routed, RoutingMode, UnroutedOffer};

fn number(row: &Value, field: &str) -> u64 {
    row[field]
        .as_u64()
        .unwrap_or_else(|| panic!("invalid number {field}"))
}

fn write_line(output: &mut impl Write, row: &Value) -> std::io::Result<()> {
    serde_json::to_writer(&mut *output, row)?;
    output.write_all(b"\n")
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if args.len() != 3 {
        return Err("usage: swsc-cap-reference-export SCENARIO TRACE RESULT".into());
    }
    let scenario_bytes = fs::read(&args[0])?;
    let scenario: Value = serde_json::from_slice(&scenario_bytes)?;
    if scenario["schema_version"] != 1
        || scenario["policy"]["mode"] != "baseline"
        || !scenario["queues"]["response"].is_null()
    {
        return Err("unsupported scenario for collecting reference export".into());
    }
    let timing = &scenario["timing"];
    let geometry = &scenario["geometry"];
    let queues = &scenario["queues"];
    let faults = &scenario["faults"];
    let mode = match scenario["routing"].as_str() {
        Some("xy") => RoutingMode::Xy,
        Some("up_down") => RoutingMode::UpDown,
        _ => return Err("unsupported routing mode".into()),
    };
    let failed_edges: std::collections::BTreeSet<_> = faults["links"]
        .as_array()
        .ok_or("missing fault links")?
        .iter()
        .map(|link| (number(link, "from"), number(link, "to")))
        .collect();
    let failed_tiles: Vec<u64> = faults["tiles"]
        .as_array()
        .ok_or("missing fault tiles")?
        .iter()
        .map(|tile| tile.as_u64().expect("invalid fault tile ID"))
        .collect();
    let links = scenario["links"]
        .as_array()
        .ok_or("missing links")?
        .iter()
        .filter_map(|link| {
            let from = number(link, "from");
            let to = number(link, "to");
            (!failed_edges.contains(&(from, to))).then(|| Link {
                from,
                to,
                bytes_per_cycle: number(link, "bytes_per_cycle"),
                latency_cycles: number(link, "latency_cycles"),
            })
        })
        .collect();
    let config = EngineConfig {
        width: number(geometry, "width"),
        height: number(geometry, "height"),
        links,
        injection_slots: number(queues, "injection"),
        directional_slots: number(queues, "directional"),
        reception_slots: number(queues, "reception"),
        ingress_cycles: number(timing, "ingress_cycles"),
        service_cycles: number(timing, "service_cycles"),
        horizon_cycles: number(timing, "duration_cycles") + number(timing, "drain_cycles"),
    };

    let mut trace_digest = Sha256::new();
    let mut offers = Vec::new();
    for (index, raw) in BufReader::new(File::open(&args[1])?)
        .split(b'\n')
        .enumerate()
    {
        let raw = raw?;
        trace_digest.update(&raw);
        trace_digest.update(b"\n");
        let row: Value = serde_json::from_slice(&raw)?;
        if index == 0 {
            if row != json!({"record":"header","schema_version":1}) {
                return Err("invalid trace header".into());
            }
        } else {
            if number(&row, "id") != (index - 1) as u64 {
                return Err("nonconsecutive trace ID".into());
            }
            offers.push(UnroutedOffer {
                cycle: number(&row, "cycle"),
                source: number(&row, "source"),
                destination: number(&row, "destination"),
                bytes: number(&row, "bytes"),
            });
        }
    }
    let result = run_routed(&config, mode, &failed_tiles, &offers)?;
    let mut output = BufWriter::new(File::create(&args[2])?);
    write_line(
        &mut output,
        &json!({
            "record": "header",
            "schema_version": 1,
            "scenario_sha256": format!("{:x}", Sha256::digest(&scenario_bytes)),
            "trace_sha256": format!("{:x}", trace_digest.finalize()),
        }),
    )?;
    for event in &result.events {
        write_line(&mut output, &json!({"record": "event", "event": event}))?;
    }
    for (packet, state) in result.packets.iter().enumerate() {
        write_line(
            &mut output,
            &json!({"record": "terminal", "packet": packet, "state": state}),
        )?;
    }
    write_line(
        &mut output,
        &json!({
            "record": "footer",
            "counts": result.counts,
            "event_count": result.events.len(),
            "terminal_count": result.packets.len(),
            "horizon_cycles": result.horizon_cycles,
            "last_progress_cycle": result.last_progress_cycle,
        }),
    )?;
    output.flush()?;
    Ok(())
}
