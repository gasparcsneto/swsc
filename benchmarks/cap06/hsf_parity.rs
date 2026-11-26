use std::io::{self, Write};

use swsc::engine::{
    run_hsf, Control, ControlAction, EngineConfig, HsfConfig, HsfContext, HsfOffer, HsfOperation,
    HsfRule, Link, MemoryCommand, MemoryObject, MemoryOffer, MemoryOperation,
};
use swsc::routing::RoutingMode;

fn request(cycle: u64, ingress: u64, command: MemoryCommand) -> HsfOffer {
    HsfOffer::Request {
        ingress,
        request: MemoryOffer {
            cycle,
            // This is the payload's claim. The harness binds actual ingress to tile 0.
            source: 1,
            destination: 1,
            bytes: 32,
            operation: MemoryOperation {
                object: 42,
                offset: 0,
                size: 8,
                command,
            },
            response_bytes: Some(32),
        },
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let config = EngineConfig {
        width: 2,
        height: 1,
        links: (0..2)
            .map(|source| Link {
                from: source,
                to: 1 - source,
                bytes_per_cycle: 16,
                latency_cycles: 2,
            })
            .collect(),
        injection_slots: 4,
        directional_slots: 4,
        reception_slots: 4,
        ingress_cycles: 0,
        service_cycles: 0,
        horizon_cycles: 25,
    };
    let policy = HsfConfig {
        initial_epoch: 0,
        contexts_per_destination: 2,
        replay_window: 4,
        contexts: [(1, 10), (2, 20)]
            .into_iter()
            .map(|(id, domain)| HsfContext {
                id,
                domain,
                source: 0,
                generation: 0,
                destinations: vec![1],
            })
            .collect(),
        rules: [HsfOperation::Read, HsfOperation::Write]
            .into_iter()
            .map(|operation| HsfRule {
                domain: 10,
                object: 42,
                operation,
                start_byte: 0,
                end_byte: 8,
                start_epoch: 0,
                end_epoch: 2,
            })
            .collect(),
        controls: vec![
            Control {
                cycle: 7,
                action: ControlAction::Revoke { epoch: 1 },
            },
            Control {
                cycle: 9,
                action: ControlAction::Reset { tile: 0 },
            },
            Control {
                cycle: 10,
                action: ControlAction::Restore { tile: 0 },
            },
        ],
        response_slots: Some(1),
    };
    let offers = [
        request(0, 1, MemoryCommand::Write { value: 5 }),
        HsfOffer::Replay {
            original: 0,
            cycle: 1,
        },
        request(2, 2, MemoryCommand::Write { value: 99 }),
        request(5, 1, MemoryCommand::Read),
        request(11, 1, MemoryCommand::Write { value: 8 }),
    ];
    let result = run_hsf(
        &config,
        RoutingMode::Xy,
        &[],
        &[MemoryObject {
            id: 42,
            owner: 1,
            size_bytes: 8,
            initial_value: 0,
        }],
        &offers,
        &policy,
    )?;
    assert_eq!(result.commits.len(), 2);
    assert_eq!(result.request_counts.refused, 1);
    assert_eq!(result.request_counts.dropped, 2);
    assert_eq!(result.response_counts.delivered, 1);
    assert_eq!(result.response_counts.dropped, 1);
    io::stdout().write_all(&result.canonical_json()?)?;
    Ok(())
}
