use std::ops::Range;

use super::{tile_index, RoutePlanner, MAX_ROUTING_TILES};
use crate::Result;

// Every interned path is simple and at most as long as the geometry.
const MAX_SHARED_ROUTE_NODES: usize = MAX_ROUTING_TILES * MAX_ROUTING_TILES * MAX_ROUTING_TILES;
const UNPLANNED: Range<u32> = u32::MAX..u32::MAX;
const _: () = assert!(MAX_ROUTING_TILES <= u8::MAX as usize + 1);
const _: () = assert!(MAX_SHARED_ROUTE_NODES < u32::MAX as usize);

pub(crate) struct RouteBuilder<'a> {
    planner: &'a RoutePlanner,
    table: RouteTable,
}

impl<'a> RouteBuilder<'a> {
    pub(super) fn new(planner: &'a RoutePlanner) -> Result<Self> {
        let tiles = planner.live.len();
        let mut spans = Vec::new();
        spans
            .try_reserve_exact(tiles * tiles)
            .map_err(|error| format!("shared route index allocation: {error}"))?;
        spans.resize(tiles * tiles, UNPLANNED);
        Ok(Self {
            planner,
            table: RouteTable {
                tiles,
                spans,
                nodes: Vec::new(),
            },
        })
    }

    /// Intern a pair once and return its simulated link-hop count.
    /// Unreachable pairs have zero hops and occupy an empty arena span.
    pub(crate) fn plan(&mut self, source: u64, destination: u64) -> Result<usize> {
        let source = tile_index(source, self.table.tiles)?;
        let destination = tile_index(destination, self.table.tiles)?;
        let index = self.table.index(source, destination);
        let span = &self.table.spans[index];
        if *span != UNPLANNED {
            return Ok(span.len().saturating_sub(1));
        }

        let path = self
            .planner
            .indexed_path(source, destination)
            .unwrap_or_default();
        let start = self.table.nodes.len();
        let end = start
            .checked_add(path.len())
            .filter(|&nodes| nodes <= MAX_SHARED_ROUTE_NODES)
            .ok_or("shared route node budget exceeded")?;
        if end > self.table.nodes.capacity() {
            // Geometric growth amortizes copying and bounds intentional capacity.
            let target = end.next_power_of_two().min(MAX_SHARED_ROUTE_NODES);
            self.table
                .nodes
                .try_reserve_exact(target - start)
                .map_err(|error| format!("shared route arena allocation: {error}"))?;
        }
        let span_start = u32::try_from(start).map_err(|_| "shared route start exceeds u32")?;
        let span_end = u32::try_from(end).map_err(|_| "shared route end exceeds u32")?;
        self.table.nodes.extend(path.iter().map(|&tile| {
            u8::try_from(tile).expect("planned tile fits the bounded route geometry")
        }));
        self.table.spans[index] = span_start..span_end;
        Ok(path.len().saturating_sub(1))
    }

    pub(crate) fn finish(self) -> RouteTable {
        self.table
    }
}

pub(crate) struct RouteTable {
    tiles: usize,
    // A sentinel distinguishes unplanned pairs from planned empty paths.
    spans: Vec<Range<u32>>,
    nodes: Vec<u8>,
}

impl RouteTable {
    fn index(&self, source: usize, destination: usize) -> usize {
        source * self.tiles + destination
    }

    pub(crate) fn is_planned(&self, source: u64, destination: u64) -> bool {
        source < self.tiles as u64
            && destination < self.tiles as u64
            && self.spans[self.index(source as usize, destination as usize)] != UNPLANNED
    }

    /// Read a packed route for an ordered pair interned during preparation.
    pub(crate) fn path(&self, source: u64, destination: u64) -> &[u8] {
        let span = &self.spans[self.index(source as usize, destination as usize)];
        debug_assert_ne!(*span, UNPLANNED, "route was planned before execution");
        &self.nodes[span.start as usize..span.end as usize]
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
        assert_eq!(routes.table.nodes.len(), 3);
        let table = routes.finish();
        assert!(table.is_planned(0, 1));
        assert!(table.is_planned(1, 0));
        assert!(!table.is_planned(0, 0));
        assert!(!table.is_planned(0, 2));
        assert!(!table.is_planned(u64::MAX, 0));
        assert_eq!(table.path(0, 1), &[0, 1]);
        assert!(table.path(1, 0).is_empty());
        assert_eq!(table.path(1, 1), &[1]);
    }
    #[test]
    fn retains_every_node_of_a_full_byte_geometry_path() {
        let snake: Vec<u64> = (0..16)
            .flat_map(|row| {
                (0..16)
                    .map(move |column| row * 16 + if row % 2 == 0 { column } else { 15 - column })
            })
            .collect();
        let links = snake
            .windows(2)
            .flat_map(|pair| [(pair[0], pair[1]), (pair[1], pair[0])])
            .map(|(from, to)| Link {
                from,
                to,
                bytes_per_cycle: 1,
                latency_cycles: 1,
            })
            .collect();
        let config = EngineConfig {
            width: 16,
            height: 16,
            links,
            injection_slots: 1,
            directional_slots: 1,
            reception_slots: 1,
            ingress_cycles: 0,
            service_cycles: 0,
            horizon_cycles: 1,
        };
        let planner = RoutePlanner::new(&config, RoutingMode::UpDown, &[]).unwrap();
        let mut routes = planner.route_builder().unwrap();
        assert_eq!(routes.plan(0, 240).unwrap(), 255);
        let table = routes.finish();
        assert_eq!(
            table
                .path(0, 240)
                .iter()
                .copied()
                .map(u64::from)
                .collect::<Vec<_>>(),
            snake
        );
    }
}
