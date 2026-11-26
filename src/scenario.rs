use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

use crate::{canonical_json, Result, SCHEMA_VERSION};

pub const MAX_AXIS: u64 = 64;
pub const MAX_TILES: u64 = 4096;
pub const MAX_SLOTS_PER_QUEUE: u64 = 256;
pub const MAX_QUEUE_SLOTS: u64 = 1 << 20;
pub const MAX_PACKET_BYTES: u64 = 65_536;
pub const MAX_ATTEMPTS: u64 = 1 << 24;
pub const MAX_CYCLES: u64 = 1 << 32;
pub const MAX_CONTEXTS_PER_DESTINATION: u64 = 256;
pub const MAX_REPLAY_WINDOW: u64 = 1024;
pub const MAX_REPLAY_BITS: u64 = 1 << 26;

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Scenario {
    schema_version: u64,
    geometry: Geometry,
    tiles: Vec<Tile>,
    links: Vec<Link>,
    queues: Queues,
    max_packet_bytes: u64,
    routing: Routing,
    faults: Faults,
    timing: Timing,
    traffic: Traffic,
    policy: Policy,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Geometry {
    width: u64,
    height: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Tile {
    id: u64,
    kind: TileKind,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum TileKind {
    Compute,
    Memory,
    Security,
    Io,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Link {
    from: u64,
    to: u64,
    bytes_per_cycle: u64,
    latency_cycles: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Queues {
    admission: u64,
    injection: u64,
    directional: u64,
    reception: u64,
    service: u64,
    response: Option<u64>,
}

#[derive(Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum Routing {
    Xy,
    UpDown,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Faults {
    tiles: Vec<u64>,
    links: Vec<LinkRef>,
}

#[derive(Debug, Deserialize, Serialize, PartialEq, Eq, PartialOrd, Ord, Clone, Copy)]
#[serde(deny_unknown_fields)]
struct LinkRef {
    from: u64,
    to: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Timing {
    duration_cycles: u64,
    drain_cycles: u64,
    ingress_cycles: u64,
    service_cycles: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Traffic {
    traffic_seed: u64,
    fault_seed: u64,
    algorithm: Algorithm,
    algorithm_version: u64,
    pattern: Pattern,
    load_numerator: u64,
    load_denominator: u64,
    packet_bytes: u64,
    attempt_limit: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum Algorithm {
    Splitmix64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum Pattern {
    Uniform,
    Hotspot,
    Explicit,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Policy {
    mode: PolicyMode,
    initial_epoch: u64,
    replay: Option<Replay>,
    contexts: Vec<Context>,
    objects: Vec<Object>,
    rules: Vec<Rule>,
    revocations: Vec<Revocation>,
}

#[derive(Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum PolicyMode {
    Baseline,
    Hsf,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Replay {
    contexts_per_destination: u64,
    window: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Context {
    id: u64,
    source: u64,
    domain: u64,
    generation: u64,
    destinations: Vec<u64>,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Object {
    id: u64,
    tile: u64,
    size_bytes: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Rule {
    domain: u64,
    object: u64,
    operation: Operation,
    start_byte: u64,
    end_byte: u64,
    start_epoch: u64,
    end_epoch: u64,
}

#[derive(Debug, Deserialize, Serialize, PartialEq, Eq, PartialOrd, Ord, Clone, Copy)]
#[serde(rename_all = "snake_case")]
enum Operation {
    Read,
    Write,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Revocation {
    cycle: u64,
    epoch: u64,
}

#[derive(Debug, Serialize)]
pub struct Budgets {
    pub tile_count: u64,
    pub directed_link_count: u64,
    pub total_queue_slots: u64,
    pub max_buffered_packet_bytes: u64,
    pub replay_bitmap_bits: u64,
    pub horizon_cycles: u64,
}

#[derive(Debug)]
pub struct ValidatedScenario {
    scenario: Scenario,
    budgets: Budgets,
}

impl ValidatedScenario {
    pub fn budgets(&self) -> &Budgets {
        &self.budgets
    }

    pub fn canonical_json(&self) -> Result<Vec<u8>> {
        canonical_json(&self.scenario)
    }

    pub(crate) fn streaming_config(&self) -> Result<crate::stream::StreamConfig> {
        let scenario = &self.scenario;
        if scenario.policy.mode != PolicyMode::Baseline
            || !scenario.policy.objects.is_empty()
            || scenario.queues.response.is_some()
        {
            return Err("stream profile requires baseline without objects or responses".into());
        }

        let disabled_tiles: BTreeSet<_> = scenario.faults.tiles.iter().copied().collect();
        let disabled_links: BTreeSet<_> = scenario.faults.links.iter().copied().collect();
        let links = scenario
            .links
            .iter()
            .filter_map(|link| {
                (!disabled_tiles.contains(&link.from)
                    && !disabled_tiles.contains(&link.to)
                    && !disabled_links.contains(&LinkRef {
                        from: link.from,
                        to: link.to,
                    }))
                .then_some(crate::engine::Link {
                    from: link.from,
                    to: link.to,
                    bytes_per_cycle: link.bytes_per_cycle,
                    latency_cycles: link.latency_cycles,
                })
            })
            .collect();
        let config = crate::engine::EngineConfig {
            width: scenario.geometry.width,
            height: scenario.geometry.height,
            links,
            injection_slots: scenario.queues.injection,
            directional_slots: scenario.queues.directional,
            reception_slots: scenario.queues.reception,
            ingress_cycles: scenario.timing.ingress_cycles,
            service_cycles: scenario.timing.service_cycles,
            horizon_cycles: self.budgets.horizon_cycles,
        };
        let mode = match scenario.routing {
            Routing::Xy => crate::routing::RoutingMode::Xy,
            Routing::UpDown => crate::routing::RoutingMode::UpDown,
        };
        let limits = crate::stream::TraceLimits {
            tiles: self.budgets.tile_count,
            duration: scenario.timing.duration_cycles,
            max_packet_bytes: scenario.max_packet_bytes,
            attempt_limit: scenario.traffic.attempt_limit,
        };
        Ok(crate::stream::StreamConfig {
            engine: config,
            mode,
            failed_tiles: scenario.faults.tiles.clone(),
            limits,
        })
    }

    pub(crate) fn manifest_scenario(&self) -> &impl Serialize {
        &self.scenario
    }
}

pub(crate) fn parse(input: &[u8]) -> Result<ValidatedScenario> {
    let mut scenario: Scenario =
        serde_json::from_slice(input).map_err(|error| format!("scenario JSON: {error}"))?;
    let budgets = scenario.validate()?;
    scenario.normalize();
    Ok(ValidatedScenario { scenario, budgets })
}

impl Scenario {
    fn validate(&self) -> Result<Budgets> {
        require(
            self.schema_version == SCHEMA_VERSION,
            "schema_version: expected 1",
        )?;
        let width = in_range(self.geometry.width, 1, MAX_AXIS, "geometry.width")?;
        let height = in_range(self.geometry.height, 1, MAX_AXIS, "geometry.height")?;
        let tile_count = multiply(width, height, "geometry tile count")?;
        in_range(tile_count, 1, MAX_TILES, "geometry tile count")?;
        require(
            self.tiles.len() as u64 == tile_count,
            "tiles: expected one entry per geometry position",
        )?;
        let mut tiles = BTreeSet::new();
        for tile in &self.tiles {
            endpoint(tile.id, tile_count, "tiles.id")?;
            unique(&mut tiles, tile.id, "tiles.id")?;
        }

        let directed_link_count = 2 * (height * (width - 1) + width * (height - 1));
        require(
            self.links.len() as u64 <= directed_link_count,
            "links: more entries than directed physical neighbors",
        )?;
        let mut links = BTreeSet::new();
        for link in &self.links {
            endpoint(link.from, tile_count, "links.from")?;
            endpoint(link.to, tile_count, "links.to")?;
            let distance = (link.from % width).abs_diff(link.to % width)
                + (link.from / width).abs_diff(link.to / width);
            require(
                distance == 1,
                "links: endpoints must be orthogonal neighbors",
            )?;
            unique(
                &mut links,
                LinkRef {
                    from: link.from,
                    to: link.to,
                },
                "links",
            )?;
            in_range(link.bytes_per_cycle, 1, u64::MAX, "links.bytes_per_cycle")?;
            in_range(link.latency_cycles, 1, MAX_CYCLES, "links.latency_cycles")?;
        }
        require(
            self.links.len() as u64 == directed_link_count,
            "links: expected both directions for every physical neighbor",
        )?;

        self.validate_faults(tile_count, &links)?;
        let total_queue_slots = self.queues.total(tile_count, directed_link_count)?;
        let horizon_cycles = self.timing.horizon()?;
        in_range(
            self.max_packet_bytes,
            1,
            MAX_PACKET_BYTES,
            "max_packet_bytes",
        )?;
        let max_buffered_packet_bytes = multiply(
            total_queue_slots,
            self.max_packet_bytes,
            "queues max_buffered_packet_bytes",
        )?;
        self.traffic.validate(self.max_packet_bytes)?;
        let replay_bitmap_bits = self.policy.validate(tile_count, horizon_cycles)?;

        Ok(Budgets {
            tile_count,
            directed_link_count,
            total_queue_slots,
            max_buffered_packet_bytes,
            replay_bitmap_bits,
            horizon_cycles,
        })
    }

    fn validate_faults(&self, tile_count: u64, links: &BTreeSet<LinkRef>) -> Result<()> {
        let mut tiles = BTreeSet::new();
        for &tile in &self.faults.tiles {
            endpoint(tile, tile_count, "faults.tiles")?;
            unique(&mut tiles, tile, "faults.tiles")?;
        }
        let mut failed_links = BTreeSet::new();
        for &link in &self.faults.links {
            require(links.contains(&link), "faults.links: link not in topology")?;
            unique(&mut failed_links, link, "faults.links")?;
        }
        if self.routing == Routing::UpDown {
            for link in &failed_links {
                let reverse = LinkRef {
                    from: link.to,
                    to: link.from,
                };
                require(
                    failed_links.contains(&reverse),
                    "faults.links: up_down requires symmetric link faults",
                )?;
            }
        }
        Ok(())
    }

    fn normalize(&mut self) {
        self.tiles.sort_unstable_by_key(|tile| tile.id);
        self.links.sort_unstable_by_key(|link| (link.from, link.to));
        self.faults.tiles.sort_unstable();
        self.faults.links.sort_unstable();
        self.policy
            .contexts
            .sort_unstable_by_key(|context| context.id);
        for context in &mut self.policy.contexts {
            context.destinations.sort_unstable();
        }
        self.policy.objects.sort_unstable_by_key(|object| object.id);
        self.policy.rules.sort_unstable_by_key(Rule::key);
        self.policy
            .revocations
            .sort_unstable_by_key(|event| event.cycle);
    }
}

impl Queues {
    fn total(&self, tiles: u64, links: u64) -> Result<u64> {
        in_range(self.admission, 1, 1, "queues.admission")?;
        in_range(self.service, 1, 1, "queues.service")?;
        let mut slots_per_tile = self.admission
            + self.service
            + in_range(self.injection, 1, MAX_SLOTS_PER_QUEUE, "queues.injection")?
            + in_range(self.reception, 1, MAX_SLOTS_PER_QUEUE, "queues.reception")?;
        if let Some(response) = self.response {
            slots_per_tile += in_range(response, 1, MAX_SLOTS_PER_QUEUE, "queues.response")?;
        }
        let directional = in_range(
            self.directional,
            1,
            MAX_SLOTS_PER_QUEUE,
            "queues.directional",
        )?;
        let local = multiply(tiles, slots_per_tile, "queues local slots")?;
        let remote = multiply(links, directional, "queues directional slots")?;
        let total = add(local, remote, "queues total_queue_slots")?;
        in_range(total, 1, MAX_QUEUE_SLOTS, "queues total_queue_slots")
    }
}

impl Timing {
    fn horizon(&self) -> Result<u64> {
        in_range(
            self.duration_cycles,
            1,
            MAX_CYCLES,
            "timing.duration_cycles",
        )?;
        in_range(self.drain_cycles, 0, MAX_CYCLES, "timing.drain_cycles")?;
        in_range(self.ingress_cycles, 0, MAX_CYCLES, "timing.ingress_cycles")?;
        in_range(self.service_cycles, 0, MAX_CYCLES, "timing.service_cycles")?;
        let horizon = add(
            self.duration_cycles,
            self.drain_cycles,
            "timing horizon_cycles",
        )?;
        in_range(horizon, 1, MAX_CYCLES, "timing horizon_cycles")
    }
}

impl Traffic {
    fn validate(&self, max_packet_bytes: u64) -> Result<()> {
        require(
            self.algorithm_version == 1,
            "traffic.algorithm_version: expected 1",
        )?;
        require(
            self.load_denominator == 100,
            "traffic.load_denominator: expected 100",
        )?;
        in_range(
            self.load_numerator,
            0,
            self.load_denominator,
            "traffic.load_numerator",
        )?;
        in_range(
            self.packet_bytes,
            1,
            max_packet_bytes,
            "traffic.packet_bytes",
        )?;
        in_range(self.attempt_limit, 0, MAX_ATTEMPTS, "traffic.attempt_limit")?;
        Ok(())
    }
}

impl Policy {
    fn validate(&self, tile_count: u64, horizon_cycles: u64) -> Result<u64> {
        let bitmap_bits = match (self.mode == PolicyMode::Hsf, &self.replay) {
            (true, Some(replay)) => replay.capacity(tile_count)?,
            (true, None) => return Err("policy.replay: required for hsf".into()),
            (false, Some(_)) => return Err("policy.replay: expected null for baseline".into()),
            (false, None) => 0,
        };
        if self.mode == PolicyMode::Baseline {
            require(
                self.initial_epoch == 0
                    && self.contexts.is_empty()
                    && self.rules.is_empty()
                    && self.revocations.is_empty(),
                "policy: baseline requires initial_epoch 0 and empty contexts, rules and revocations",
            )?;
        }

        let domains = self.validate_contexts(tile_count)?;
        let mut objects = BTreeMap::new();
        for object in &self.objects {
            endpoint(object.tile, tile_count, "policy.objects.tile")?;
            in_range(object.size_bytes, 1, u64::MAX, "policy.objects.size_bytes")?;
            require(
                objects.insert(object.id, object.size_bytes).is_none(),
                "policy.objects.id: duplicate",
            )?;
        }
        let mut rules = BTreeSet::new();
        for rule in &self.rules {
            require(
                domains.contains(&rule.domain),
                "policy.rules.domain: unknown domain",
            )?;
            let bytes = objects
                .get(&rule.object)
                .ok_or("policy.rules.object: unknown object")?;
            require(
                rule.start_byte < rule.end_byte && rule.end_byte <= *bytes,
                "policy.rules: byte interval outside object or empty",
            )?;
            require(
                rule.start_epoch < rule.end_epoch,
                "policy.rules: epoch interval outside order or empty",
            )?;
            unique(&mut rules, rule.key(), "policy.rules")?;
        }

        let mut revocations: Vec<_> = self.revocations.iter().collect();
        revocations.sort_unstable_by_key(|event| event.cycle);
        let mut previous_cycle = None;
        let mut previous_epoch = self.initial_epoch;
        for event in revocations {
            in_range(
                event.cycle,
                0,
                horizon_cycles - 1,
                "policy.revocations.cycle",
            )?;
            require(
                previous_cycle != Some(event.cycle),
                "policy.revocations.cycle: duplicate",
            )?;
            require(
                event.epoch > previous_epoch,
                "policy.revocations.epoch: must strictly increase",
            )?;
            previous_cycle = Some(event.cycle);
            previous_epoch = event.epoch;
        }
        Ok(bitmap_bits)
    }

    fn validate_contexts(&self, tile_count: u64) -> Result<BTreeSet<u64>> {
        let mut contexts = BTreeSet::new();
        let mut per_destination = BTreeMap::new();
        let mut domains = BTreeSet::new();
        for context in &self.contexts {
            unique(&mut contexts, context.id, "policy.contexts.id")?;
            endpoint(context.source, tile_count, "policy.contexts.source")?;
            require(
                !context.destinations.is_empty(),
                "policy.contexts.destinations: empty",
            )?;
            domains.insert(context.domain);
            let mut destinations = BTreeSet::new();
            let cap = self
                .replay
                .as_ref()
                .map_or(0, |replay| replay.contexts_per_destination);
            for &destination in &context.destinations {
                endpoint(destination, tile_count, "policy.contexts.destinations")?;
                unique(
                    &mut destinations,
                    destination,
                    "policy.contexts.destinations",
                )?;
                let count = per_destination.entry(destination).or_insert(0);
                *count += 1;
                in_range(*count, 1, cap, "policy.contexts per destination")?;
            }
        }
        Ok(domains)
    }
}

impl Replay {
    fn capacity(&self, tile_count: u64) -> Result<u64> {
        in_range(
            self.contexts_per_destination,
            1,
            MAX_CONTEXTS_PER_DESTINATION,
            "policy.replay.contexts_per_destination",
        )?;
        in_range(self.window, 1, MAX_REPLAY_WINDOW, "policy.replay.window")?;
        let contexts = multiply(
            tile_count,
            self.contexts_per_destination,
            "policy.replay context capacity",
        )?;
        let bits = multiply(contexts, self.window, "policy.replay bitmap capacity")?;
        in_range(bits, 1, MAX_REPLAY_BITS, "policy.replay replay_bitmap_bits")
    }
}

impl Rule {
    fn key(&self) -> (u64, u64, Operation, u64, u64, u64, u64) {
        (
            self.domain,
            self.object,
            self.operation,
            self.start_byte,
            self.end_byte,
            self.start_epoch,
            self.end_epoch,
        )
    }
}

fn endpoint(id: u64, tile_count: u64, field: &str) -> Result<()> {
    in_range(id, 0, tile_count - 1, field).map(|_| ())
}

fn unique<T: Ord>(set: &mut BTreeSet<T>, value: T, field: &str) -> Result<()> {
    if set.insert(value) {
        Ok(())
    } else {
        Err(format!("{field}: duplicate"))
    }
}

fn require(valid: bool, message: &str) -> Result<()> {
    if valid {
        Ok(())
    } else {
        Err(message.to_owned())
    }
}

fn in_range(value: u64, min: u64, max: u64, field: &str) -> Result<u64> {
    if (min..=max).contains(&value) {
        Ok(value)
    } else {
        Err(format!("{field}: {value} outside {min}..={max}"))
    }
}

fn multiply(a: u64, b: u64, field: &str) -> Result<u64> {
    a.checked_mul(b).ok_or_else(|| format!("{field}: overflow"))
}

fn add(a: u64, b: u64, field: &str) -> Result<u64> {
    a.checked_add(b).ok_or_else(|| format!("{field}: overflow"))
}
