mod measurements {
    use crate::engine::{EngineConfig, Link};
    use crate::routing::{RoutePlanner, RoutingMode};
    #[test]
    fn table_layout_measurement() {
        let mut links = Vec::new();
        for from in 0_u64..256 {
            for to in 0_u64..256 {
                if (from%16).abs_diff(to%16)+(from/16).abs_diff(to/16)==1 {
                    links.push(Link { from, to, bytes_per_cycle:16, latency_cycles:2 });
                }
            }
        }
        let config=EngineConfig { width:16,height:16,links,injection_slots:4,directional_slots:4,reception_slots:4,ingress_cycles:0,service_cycles:0,horizon_cycles:1 };
        for mode in [RoutingMode::Xy, RoutingMode::UpDown] {
            let planner=RoutePlanner::new(&config,mode,&[]).unwrap();
            for all in [false,true] {
                let mut routes=planner.route_builder().unwrap();
                for from in 0..256 {
                    if all { for to in 0..256 { routes.plan(from,to).unwrap(); } }
                    else { routes.plan(from,from^0x88).unwrap(); }
                }
                let table=routes.finish();
                let index_bytes = table.paths.capacity()*std::mem::size_of::<Option<Box<[u64]>>>(); let payload_nodes: usize = table.paths.iter().flatten().map(|path| path.len()).sum(); let payload_bytes=payload_nodes*std::mem::size_of::<u64>(); let allocations=1+table.paths.iter().flatten().filter(|path| !path.is_empty()).count();
                println!("mode={mode:?} all_pairs={all} index_bytes={index_bytes} payload_nodes={payload_nodes} payload_capacity_bytes={payload_bytes} resident_allocations={allocations}");
            }
        }
    }
}
