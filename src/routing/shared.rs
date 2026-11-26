use super::{tile_index, RoutePlanner, MAX_ROUTING_TILES};
use crate::Result;

// Every interned path is simple and at most as long as the geometry.
// The dense ordered-pair index and this bound apply per immutable map.
const MAX_SHARED_ROUTE_NODES: usize = MAX_ROUTING_TILES * MAX_ROUTING_TILES * MAX_ROUTING_TILES;

pub(crate) struct RouteBuilder<'a> {
    planner: &'a RoutePlanner,
    table: RouteTable,
    planned_nodes: usize,
}

impl<'a> RouteBuilder<'a> {
    pub(super) fn new(planner: &'a RoutePlanner) -> Result<Self> {
        let tiles = planner.live.len();
        let mut paths = Vec::new();
        paths
            .try_reserve_exact(tiles * tiles)
            .map_err(|error| format!("shared route index allocation: {error}"))?;
        paths.resize_with(tiles * tiles, || None);
        Ok(Self {
            planner,
            table: RouteTable { tiles, paths },
            planned_nodes: 0,
        })
    }

    /// Intern a pair once and return its simulated link-hop count.
    /// Unreachable pairs have zero hops and use an empty stored path.
    pub(crate) fn plan(&mut self, source: u64, destination: u64) -> Result<usize> {
        let source = tile_index(source, self.table.tiles)?;
        let destination = tile_index(destination, self.table.tiles)?;
        let index = self.table.index(source, destination);
        let slot = &mut self.table.paths[index];
        if let Some(path) = slot {
            return Ok(path.len().saturating_sub(1));
        }

        let path = self
            .planner
            .route(source as u64, destination as u64)?
            .unwrap_or_default();
        self.planned_nodes = self
            .planned_nodes
            .checked_add(path.len())
            .filter(|&nodes| nodes <= MAX_SHARED_ROUTE_NODES)
            .ok_or("shared route node budget exceeded")?;
        let len = path.len();
        *slot = Some(path.into_boxed_slice());
        Ok(len.saturating_sub(1))
    }

    pub(crate) fn finish(self) -> RouteTable {
        self.table
    }
}

pub(crate) struct RouteTable {
    tiles: usize,
    // None is an unplanned pair. A planned unreachable pair stores an empty slice.
    paths: Vec<Option<Box<[u64]>>>,
}

impl RouteTable {
    fn index(&self, source: usize, destination: usize) -> usize {
        source * self.tiles + destination
    }

    pub(crate) fn is_planned(&self, source: u64, destination: u64) -> bool {
        self.paths[self.index(source as usize, destination as usize)].is_some()
    }

    /// Read a route for an ordered pair already interned during preparation.
    pub(crate) fn path(&self, source: u64, destination: u64) -> &[u64] {
        self.paths[self.index(source as usize, destination as usize)]
            .as_deref()
            .expect("packet route was planned before engine execution")
    }
}

#[cfg(test)]
mod tests {
    use crate::engine::{EngineConfig, Link};
    use crate::routing::{RoutePlanner, RoutingMode};

    #[test]
    fn reuses_shared_storage_and_distinguishes_ordered_pairs() {
        let config = EngineConfig {
            width: 2,
            height: 1,
            links: vec![Link {
                from: 0,
                to: 1,
                bytes_per_cycle: 1,
                latency_cycles: 1,
            }],
            injection_slots: 1,
            directional_slots: 1,
            reception_slots: 1,
            ingress_cycles: 0,
            service_cycles: 0,
            horizon_cycles: 1,
        };
        let planner = RoutePlanner::new(&config, RoutingMode::Xy, &[]).unwrap();
        let mut routes = planner.route_builder().unwrap();
        for _ in 0..100 {
            assert_eq!(routes.plan(0, 1).unwrap(), 1);
        }
        assert_eq!(routes.plan(1, 0).unwrap(), 0);
        assert_eq!(routes.plan(1, 1).unwrap(), 0);
        assert_eq!(routes.planned_nodes, 3);
        let table = routes.finish();
        assert_eq!(table.path(0, 1), &[0, 1]);
        assert!(table.path(1, 0).is_empty());
        assert_eq!(table.path(1, 1), &[1]);
    }
}
