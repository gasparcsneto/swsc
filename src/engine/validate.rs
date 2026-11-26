use std::collections::{BTreeMap, BTreeSet};

use crate::routing::UnroutedOffer;
use crate::scenario::{
    MAX_ATTEMPTS, MAX_AXIS, MAX_CYCLES, MAX_PACKET_BYTES, MAX_QUEUE_SLOTS, MAX_SLOTS_PER_QUEUE,
};
use crate::Result;

use super::{Control, ControlAction, EngineConfig, InputPort, Link, Offer};

pub(crate) type Topology = Vec<[Option<Link>; 4]>;

pub(super) fn validate(config: &EngineConfig, offers: &[Offer]) -> Result<Topology> {
    let topology = config_topology(config, offers.len())?;
    let tile_count = topology.len() as u64;
    for (id, offer) in offers.iter().enumerate() {
        let offer_valid = || -> Result<()> {
            validate_header(
                config,
                tile_count,
                offer.cycle,
                offer.source,
                offer.destination,
                offer.bytes,
            )?;
            if offer.route.is_empty() {
                return Ok(());
            }
            if offer.route.first() != Some(&offer.source)
                || offer.route.last() != Some(&offer.destination)
            {
                return Err("route endpoints differ from offer endpoints".into());
            }
            if offer.route.len() as u64 > tile_count {
                return Err("route exceeds the number of tiles".into());
            }
            let mut visited = BTreeSet::new();
            for &tile in &offer.route {
                if !visited.insert(tile) {
                    return Err("route revisits a tile".into());
                }
            }
            for pair in offer.route.windows(2) {
                let exists =
                    InputPort::direction(config.width, pair[0], pair[1]).is_some_and(|direction| {
                        topology[pair[0] as usize][direction.index()].is_some()
                    });
                if !exists {
                    return Err(format!(
                        "route uses missing link {} -> {}",
                        pair[0], pair[1]
                    ));
                }
            }
            Ok(())
        };
        offer_valid().map_err(|error| format!("engine offer {id}: {error}"))?;
    }
    Ok(topology)
}

pub(super) fn validate_planned(
    config: &EngineConfig,
    offers: &[UnroutedOffer],
) -> Result<Topology> {
    let topology = config_topology(config, offers.len())?;
    let tile_count = topology.len() as u64;
    for (id, offer) in offers.iter().enumerate() {
        validate_header(
            config,
            tile_count,
            offer.cycle,
            offer.source,
            offer.destination,
            offer.bytes,
        )
        .map_err(|error| format!("engine offer {id}: {error}"))?;
    }
    Ok(topology)
}

fn validate_header(
    config: &EngineConfig,
    tile_count: u64,
    cycle: u64,
    source: u64,
    destination: u64,
    bytes: u64,
) -> Result<()> {
    check_tile(source, tile_count)?;
    check_tile(destination, tile_count)?;
    if cycle >= config.horizon_cycles {
        return Err("cycle outside exclusive horizon".into());
    }
    if !(1..=MAX_PACKET_BYTES).contains(&bytes) {
        return Err("bytes outside 1..=65536".into());
    }
    Ok(())
}

fn config_topology(config: &EngineConfig, offers: usize) -> Result<Topology> {
    let topology = topology(config)?;
    let tile_count = topology.len() as u64;
    if !(1..=MAX_CYCLES).contains(&config.horizon_cycles) {
        return Err("engine horizon_cycles: outside 1..=2^32".into());
    }
    for (field, cycles) in [
        ("ingress_cycles", config.ingress_cycles),
        ("service_cycles", config.service_cycles),
    ] {
        if cycles > MAX_CYCLES {
            return Err(format!("engine {field}: exceeds 2^32"));
        }
    }
    for (field, slots) in [
        ("injection", config.injection_slots),
        ("directional", config.directional_slots),
        ("reception", config.reception_slots),
    ] {
        if !(1..=MAX_SLOTS_PER_QUEUE).contains(&slots) {
            return Err(format!("engine {field} slots: outside 1..=256"));
        }
    }
    let total_slots = tile_count * (config.injection_slots + config.reception_slots + 2)
        + config.links.len() as u64 * config.directional_slots;
    if total_slots > MAX_QUEUE_SLOTS {
        return Err("engine queue slots: aggregate exceeds 2^20".into());
    }

    if offers as u64 > MAX_ATTEMPTS {
        return Err("engine offers: attempt count exceeds 2^24".into());
    }
    Ok(topology)
}

pub(crate) fn topology(config: &EngineConfig) -> Result<Topology> {
    let width = config.width;
    let height = config.height;
    if !(1..=MAX_AXIS).contains(&width) || !(1..=MAX_AXIS).contains(&height) {
        return Err("engine geometry: width and height must be within 1..=64".into());
    }
    let tile_count = width * height;
    let max_links = 2 * (height * (width - 1) + width * (height - 1));
    if config.links.len() as u64 > max_links {
        return Err("engine links: more entries than orthogonal directed neighbors".into());
    }

    let mut topology = vec![[None; 4]; tile_count as usize];
    for &link in &config.links {
        check_tile(link.from, tile_count)?;
        check_tile(link.to, tile_count)?;
        let direction = InputPort::direction(width, link.from, link.to)
            .ok_or("engine links: endpoints must be orthogonal neighbors")?;
        if link.bytes_per_cycle == 0 || !(1..=MAX_CYCLES).contains(&link.latency_cycles) {
            return Err("engine links: bandwidth must be positive and latency in 1..=2^32".into());
        }
        if topology[link.from as usize][direction.index()]
            .replace(link)
            .is_some()
        {
            return Err("engine links: duplicate directed link".into());
        }
    }
    Ok(topology)
}

fn check_tile(tile: u64, tile_count: u64) -> Result<()> {
    if tile < tile_count {
        Ok(())
    } else {
        Err(format!("tile {tile} outside geometry"))
    }
}

pub(super) fn control_agenda(
    config: &EngineConfig,
    controls: &[Control],
    initial_epoch: u64,
) -> Result<Vec<(usize, Control)>> {
    if controls.len() as u64 > MAX_ATTEMPTS {
        return Err("engine controls: count exceeds 2^24".into());
    }
    let mut agenda = Vec::new();
    agenda
        .try_reserve_exact(controls.len())
        .map_err(|error| error.to_string())?;
    agenda.extend(controls.iter().copied().enumerate());
    agenda.sort_unstable_by_key(|&(index, control)| {
        let (class, target) = match control.action {
            ControlAction::Reset { tile } => (0, Some(tile)),
            ControlAction::Restore { tile } => (1, Some(tile)),
            ControlAction::Revoke { .. } => (2, None),
        };
        (control.cycle, class, target, index)
    });

    let mut last_target_cycle = BTreeMap::new();
    let mut closed = BTreeSet::new();
    let mut last_revocation = None;
    let mut last_epoch = initial_epoch;
    for &(index, control) in &agenda {
        let invalid = || -> Result<()> {
            if control.cycle >= config.horizon_cycles {
                return Err("cycle outside exclusive horizon".into());
            }
            let tile = match control.action {
                ControlAction::Reset { tile } | ControlAction::Restore { tile } => tile,
                ControlAction::Revoke { epoch } => {
                    if last_revocation == Some(control.cycle) || epoch <= last_epoch {
                        return Err("revocation requires unique cycle and increasing epoch".into());
                    }
                    last_revocation = Some(control.cycle);
                    last_epoch = epoch;
                    return Ok(());
                }
            };
            check_tile(tile, config.width * config.height)?;
            if last_target_cycle.insert(tile, control.cycle) == Some(control.cycle) {
                return Err("conflicting commands for one tile in one cycle".into());
            }
            match control.action {
                ControlAction::Reset { .. } => {
                    closed.insert(tile);
                }
                ControlAction::Restore { .. } => {
                    if !closed.remove(&tile) {
                        return Err("restore requires an earlier reset".into());
                    }
                }
                ControlAction::Revoke { .. } => unreachable!("revocation handled above"),
            }
            Ok(())
        };
        let mut validate_control = invalid;
        validate_control().map_err(|error| format!("engine control {index}: {error}"))?;
    }
    Ok(agenda)
}
