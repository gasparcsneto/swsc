//! Static XY and up*/down* routing for the deterministic NoC engine.

mod dependencies;
mod shared;

use std::collections::VecDeque;

use crate::{
    engine::{self, EngineConfig, EngineResult, Link},
    Result,
};

use dependencies::Dependencies;
pub(crate) use shared::{RouteBuilder, RouteTable};

/// Maximum geometry size for exhaustive dependency verification.
pub const MAX_ROUTING_TILES: usize = 256;
/// Maximum number of offers in a routed run, including local and refused offers.
pub const MAX_ROUTED_OFFERS: usize = 65_536;
/// Maximum sum of planned link hops across offers in a collected routed run.
pub const MAX_ROUTED_HOPS: usize = 1_048_576;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RoutingMode {
    Xy,
    UpDown,
}

#[derive(Debug, Clone, Copy)]
pub struct UnroutedOffer {
    pub cycle: u64,
    pub source: u64,
    pub destination: u64,
    pub bytes: u64,
}

/// An immutable map and its routing rules. Tile IDs follow the engine's
/// row-major geometry. Omit failed directed links from the input configuration.
#[derive(Debug)]
pub struct RoutePlanner {
    width: usize,
    mode: RoutingMode,
    live: Vec<bool>,
    links: Vec<Link>,
    neighbors: Vec<Vec<usize>>,
    depth: Vec<Option<usize>>,
}

impl RoutePlanner {
    pub fn new(config: &EngineConfig, mode: RoutingMode, failed_tiles: &[u64]) -> Result<Self> {
        if config
            .width
            .checked_mul(config.height)
            .is_none_or(|tiles| tiles > MAX_ROUTING_TILES as u64)
        {
            return Err(format!(
                "routing geometry: exceeds {MAX_ROUTING_TILES} tiles"
            ));
        }
        let topology = engine::topology(config)?;
        if failed_tiles.len() > topology.len() {
            return Err("routing failed tiles: more IDs than geometry positions".into());
        }
        let mut live = vec![true; topology.len()];
        for &tile in failed_tiles {
            let tile = tile_index(tile, live.len())?;
            if !std::mem::replace(&mut live[tile], false) {
                return Err(format!("routing failed tiles: duplicate tile {tile}"));
            }
        }

        let mut links = Vec::new();
        let mut neighbors = vec![Vec::new(); live.len()];
        // The engine's topology stores ports in N, E, S, W order.
        for ports in topology {
            for link in ports.into_iter().flatten() {
                let (source, destination) = (link.from as usize, link.to as usize);
                if live[source] && live[destination] {
                    neighbors[source].push(destination);
                    links.push(link);
                }
            }
        }
        let mut planner = Self {
            width: config.width as usize,
            mode,
            live,
            links,
            neighbors,
            depth: Vec::new(),
        };
        if mode == RoutingMode::UpDown {
            planner.prepare_up_down()?;
        }
        Ok(planner)
    }

    /// A full path including endpoints. A live self-route is a one-tile path.
    /// Missing routes and failed endpoints return `None`.
    pub fn route(&self, source: u64, destination: u64) -> Result<Option<Vec<u64>>> {
        let (source, destination) = self.endpoints(source, destination)?;
        Ok(self
            .indexed_path(source, destination)
            .map(|path| path.into_iter().map(|tile| tile as u64).collect()))
    }

    fn indexed_path(&self, source: usize, destination: usize) -> Option<Vec<usize>> {
        if !self.live[source] || !self.live[destination] {
            return None;
        }
        match self.mode {
            RoutingMode::Xy => self.xy_path(source, destination),
            RoutingMode::UpDown => self.up_down_paths(source).path(destination),
        }
    }

    /// Whether an active directed path exists, independently of routing rules.
    pub fn physically_reachable(&self, source: u64, destination: u64) -> Result<bool> {
        let (source, destination) = self.endpoints(source, destination)?;
        if !self.live[source] || !self.live[destination] {
            return Ok(false);
        }
        let mut seen = vec![false; self.live.len()];
        let mut queue = VecDeque::from([source]);
        seen[source] = true;
        while let Some(tile) = queue.pop_front() {
            if tile == destination {
                return Ok(true);
            }
            for &next in &self.neighbors[tile] {
                if !std::mem::replace(&mut seen[next], true) {
                    queue.push_back(next);
                }
            }
        }
        Ok(false)
    }

    pub(crate) fn route_builder(&self) -> Result<RouteBuilder<'_>> {
        RouteBuilder::new(self)
    }

    pub(crate) fn execution_config(self, config: &EngineConfig) -> EngineConfig {
        EngineConfig {
            width: config.width,
            height: config.height,
            links: self.links,
            injection_slots: config.injection_slots,
            directional_slots: config.directional_slots,
            reception_slots: config.reception_slots,
            ingress_cycles: config.ingress_cycles,
            service_cycles: config.service_cycles,
            horizon_cycles: config.horizon_cycles,
        }
    }

    /// Check the union of resource dependencies of all generated routes.
    /// On a cycle, return a deterministic closed chain of physical resources.
    pub fn verify_dependencies(&self) -> Result<()> {
        self.verify_dependencies_with_responses(false)
    }

    pub(crate) fn verify_dependencies_with_responses(&self, responses: bool) -> Result<()> {
        let mut dependencies = Dependencies::default();
        for source in 0..self.live.len() {
            if !self.live[source] {
                continue;
            }
            let paths = (self.mode == RoutingMode::UpDown).then(|| self.up_down_paths(source));
            for destination in 0..self.live.len() {
                if !self.live[destination] {
                    continue;
                }
                let path = match &paths {
                    Some(paths) => paths.path(destination),
                    None => self.xy_path(source, destination),
                };
                if let Some(path) = path {
                    dependencies.add_path(&path);
                    if responses {
                        dependencies.add_response_path(&path);
                    }
                }
            }
        }
        dependencies.verify()
    }

    fn endpoints(&self, source: u64, destination: u64) -> Result<(usize, usize)> {
        Ok((
            tile_index(source, self.live.len())?,
            tile_index(destination, self.live.len())?,
        ))
    }

    fn xy_path(&self, source: usize, destination: usize) -> Option<Vec<usize>> {
        let mut path = vec![source];
        let mut tile = source;
        while tile != destination {
            let next = match (tile % self.width).cmp(&(destination % self.width)) {
                std::cmp::Ordering::Less => tile + 1,
                std::cmp::Ordering::Greater => tile - 1,
                std::cmp::Ordering::Equal if tile < destination => tile + self.width,
                std::cmp::Ordering::Equal => tile - self.width,
            };
            if !self.neighbors[tile].contains(&next) {
                return None;
            }
            path.push(next);
            tile = next;
        }
        Some(path)
    }

    fn prepare_up_down(&mut self) -> Result<()> {
        for (source, adjacent) in self.neighbors.iter().enumerate() {
            for &destination in adjacent {
                if !self.neighbors[destination].contains(&source) {
                    return Err(format!(
                        "routing up_down requires symmetric links: {source} -> {destination}"
                    ));
                }
            }
        }

        self.depth = vec![None; self.live.len()];
        for root in 0..self.live.len() {
            if !self.live[root] || self.depth[root].is_some() {
                continue;
            }
            self.depth[root] = Some(0);
            let mut queue = VecDeque::from([(root, 0)]);
            while let Some((tile, depth)) = queue.pop_front() {
                for &next in &self.neighbors[tile] {
                    if self.depth[next].is_none() {
                        self.depth[next] = Some(depth + 1);
                        queue.push_back((next, depth + 1));
                    }
                }
            }
        }
        Ok(())
    }

    fn up_down_paths(&self, source: usize) -> Paths {
        let mut paths = Paths {
            parent: vec![None; self.live.len() * 2],
            arrival: vec![None; self.live.len()],
        };
        let initial = source * 2;
        paths.parent[initial] = Some(initial);
        let mut queue = VecDeque::from([initial]);
        while let Some(state) = queue.pop_front() {
            let tile = state / 2;
            paths.arrival[tile].get_or_insert(state);
            for &next in &self.neighbors[tile] {
                let descending = (self.depth[tile], tile) < (self.depth[next], next);
                if state % 2 == 1 && !descending {
                    continue;
                }
                let next_state = next * 2 + usize::from(descending);
                if paths.parent[next_state].is_none() {
                    paths.parent[next_state] = Some(state);
                    queue.push_back(next_state);
                }
            }
        }
        paths
    }
}

struct Paths {
    parent: Vec<Option<usize>>,
    arrival: Vec<Option<usize>>,
}

impl Paths {
    fn path(&self, destination: usize) -> Option<Vec<usize>> {
        let mut state = self.arrival[destination]?;
        let mut path = vec![state / 2];
        while let Some(parent) = self.parent[state] {
            if state == parent {
                break;
            }
            state = parent;
            path.push(state / 2);
        }
        path.reverse();
        Some(path)
    }
}

/// Verify static routes before converting offers and running the same engine
/// used by explicit routes. Existing explicit-route APIs remain available.
pub fn run_routed(
    config: &EngineConfig,
    mode: RoutingMode,
    failed_tiles: &[u64],
    offers: &[UnroutedOffer],
) -> Result<EngineResult> {
    if offers.len() > MAX_ROUTED_OFFERS {
        return Err(format!("routing offers: exceeds {MAX_ROUTED_OFFERS}"));
    }

    let planner = RoutePlanner::new(config, mode, failed_tiles)?;
    planner.verify_dependencies()?;

    let mut routes = planner.route_builder()?;
    let mut hops = 0;
    for (id, offer) in offers.iter().enumerate() {
        hops += routes
            .plan(offer.source, offer.destination)
            .map_err(|error| format!("routing offer {id}: {error}"))?;
        if hops > MAX_ROUTED_HOPS {
            return Err(format!("routed hops: exceeds {MAX_ROUTED_HOPS}"));
        }
    }

    let routes = routes.finish();
    let active_config = planner.execution_config(config);
    engine::run_planned(&active_config, offers, &routes)
}

fn tile_index(id: u64, tile_count: usize) -> Result<usize> {
    if id < tile_count as u64 {
        Ok(id as usize)
    } else {
        Err(format!("routing tile {id}: outside geometry"))
    }
}
