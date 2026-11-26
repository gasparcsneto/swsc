//! JSON adapter for the main simulator in the Phase 2.5 differential harness.
//! Only translates fixtures and serializes observables from public APIs.

use std::io::{self, Write};
use std::process::ExitCode;

use serde::{de::DeserializeOwned, Deserialize, Serialize};
use serde_json::{json, Value};
use swsc::engine::{
    link_timing, run_hsf, run_memory, run_with_controls, Control, ControlAction, EngineConfig,
    HsfConfig, HsfContext, HsfOffer, HsfOperation, HsfRule, Link, MemoryCommand, MemoryObject,
    MemoryOffer, MemoryOperation, Offer,
};
use swsc::routing::{run_routed, RoutePlanner, RoutingMode, UnroutedOffer};
use swsc::Result;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Case {
    schema_version: u64,
    profile: Profile,
    config: Option<ConfigWire>,
    #[serde(default)]
    routing: RoutingWire,
    #[serde(default)]
    failed_tiles: Vec<u64>,
    #[serde(default)]
    offers: Vec<Value>,
    #[serde(default)]
    objects: Vec<ObjectWire>,
    response_slots: Option<u64>,
    #[serde(default)]
    controls: Vec<ControlWire>,
    hsf: Option<HsfWire>,
    #[serde(default)]
    pairs: Vec<[u64; 2]>,
    #[serde(default)]
    timing_queries: Vec<TimingWire>,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Profile {
    Explicit,
    Routed,
    Memory,
    Hsf,
    RouteQuery,
    TimingQuery,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct TimingWire {
    start: u64,
    bytes: u64,
    bandwidth: u64,
    latency: u64,
}

#[derive(Default, Deserialize)]
#[serde(rename_all = "snake_case")]
enum RoutingWire {
    #[default]
    Xy,
    UpDown,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ConfigWire {
    width: u64,
    height: u64,
    links: Vec<LinkWire>,
    injection_slots: u64,
    directional_slots: u64,
    reception_slots: u64,
    ingress_cycles: u64,
    service_cycles: u64,
    horizon_cycles: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct LinkWire {
    from: u64,
    to: u64,
    bytes_per_cycle: u64,
    latency_cycles: u64,
}

impl From<ConfigWire> for EngineConfig {
    fn from(wire: ConfigWire) -> Self {
        Self {
            width: wire.width,
            height: wire.height,
            links: wire
                .links
                .into_iter()
                .map(|link| Link {
                    from: link.from,
                    to: link.to,
                    bytes_per_cycle: link.bytes_per_cycle,
                    latency_cycles: link.latency_cycles,
                })
                .collect(),
            injection_slots: wire.injection_slots,
            directional_slots: wire.directional_slots,
            reception_slots: wire.reception_slots,
            ingress_cycles: wire.ingress_cycles,
            service_cycles: wire.service_cycles,
            horizon_cycles: wire.horizon_cycles,
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct OfferWire {
    cycle: u64,
    source: u64,
    destination: u64,
    bytes: u64,
    route: Option<Vec<u64>>,
}

impl From<OfferWire> for Offer {
    fn from(wire: OfferWire) -> Self {
        Self {
            cycle: wire.cycle,
            source: wire.source,
            destination: wire.destination,
            bytes: wire.bytes,
            route: wire.route.unwrap_or_default(),
        }
    }
}

impl From<OfferWire> for UnroutedOffer {
    fn from(wire: OfferWire) -> Self {
        Self {
            cycle: wire.cycle,
            source: wire.source,
            destination: wire.destination,
            bytes: wire.bytes,
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ObjectWire {
    id: u64,
    owner: u64,
    size_bytes: u64,
    initial_value: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct MemoryWire {
    cycle: u64,
    source: u64,
    destination: u64,
    bytes: u64,
    operation: OperationWire,
    response_bytes: Option<u64>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct OperationWire {
    object: u64,
    offset: u64,
    size: u64,
    command: CommandWire,
}

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
enum CommandWire {
    Read,
    Write { value: u64 },
}

impl From<MemoryWire> for MemoryOffer {
    fn from(wire: MemoryWire) -> Self {
        let operation = wire.operation;
        Self {
            cycle: wire.cycle,
            source: wire.source,
            destination: wire.destination,
            bytes: wire.bytes,
            operation: MemoryOperation {
                object: operation.object,
                offset: operation.offset,
                size: operation.size,
                command: match operation.command {
                    CommandWire::Read => MemoryCommand::Read,
                    CommandWire::Write { value } => MemoryCommand::Write { value },
                },
            },
            response_bytes: wire.response_bytes,
        }
    }
}

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
enum ActionWire {
    Reset { tile: u64 },
    Restore { tile: u64 },
    Revoke { epoch: u64 },
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ControlWire {
    cycle: u64,
    action: ActionWire,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct HsfWire {
    initial_epoch: u64,
    contexts_per_destination: u64,
    replay_window: u64,
    contexts: Vec<ContextWire>,
    rules: Vec<RuleWire>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ContextWire {
    id: u64,
    source: u64,
    domain: u64,
    generation: u64,
    destinations: Vec<u64>,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum RuleOperationWire {
    Read,
    Write,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RuleWire {
    domain: u64,
    object: u64,
    operation: RuleOperationWire,
    start_byte: u64,
    end_byte: u64,
    start_epoch: u64,
    end_epoch: u64,
}

impl HsfWire {
    fn into_config(self, controls: Vec<Control>, response_slots: Option<u64>) -> HsfConfig {
        HsfConfig {
            initial_epoch: self.initial_epoch,
            contexts_per_destination: self.contexts_per_destination,
            replay_window: self.replay_window,
            contexts: self
                .contexts
                .into_iter()
                .map(|context| HsfContext {
                    id: context.id,
                    source: context.source,
                    domain: context.domain,
                    generation: context.generation,
                    destinations: context.destinations,
                })
                .collect(),
            rules: self
                .rules
                .into_iter()
                .map(|rule| HsfRule {
                    domain: rule.domain,
                    object: rule.object,
                    operation: match rule.operation {
                        RuleOperationWire::Read => HsfOperation::Read,
                        RuleOperationWire::Write => HsfOperation::Write,
                    },
                    start_byte: rule.start_byte,
                    end_byte: rule.end_byte,
                    start_epoch: rule.start_epoch,
                    end_epoch: rule.end_epoch,
                })
                .collect(),
            controls,
            response_slots,
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ReplayWire {
    cycle: u64,
    replay_of: usize,
}

fn hsf_offer(index: usize, mut value: Value) -> Result<HsfOffer> {
    if value.get("replay_of").is_some() {
        let replay: ReplayWire = parse_offer(index, value)?;
        return Ok(HsfOffer::Replay {
            original: replay.replay_of,
            cycle: replay.cycle,
        });
    }
    let ingress = value
        .as_object_mut()
        .and_then(|object| object.remove("ingress"))
        .and_then(|value| value.as_u64())
        .ok_or_else(|| format!("offer {index}: missing or invalid trusted ingress"))?;
    Ok(HsfOffer::Request {
        ingress,
        request: parse_offer::<MemoryWire>(index, value)?.into(),
    })
}

fn parse_offer<T: DeserializeOwned>(index: usize, value: Value) -> Result<T> {
    serde_json::from_value(value).map_err(|error| format!("offer {index}: {error}"))
}

fn parse_offers<T: DeserializeOwned, U: From<T>>(offers: Vec<Value>) -> Result<Vec<U>> {
    offers
        .into_iter()
        .enumerate()
        .map(|(index, value)| parse_offer::<T>(index, value).map(U::from))
        .collect()
}

fn serialize(value: impl Serialize) -> Result<Value> {
    serde_json::to_value(value).map_err(|error| format!("result serialization: {error}"))
}

#[derive(Serialize)]
struct RouteProbe {
    source: u64,
    destination: u64,
    path: Option<Vec<u64>>,
    reachable: bool,
}

fn validate_profile_fields(case: &Case) -> Result<()> {
    use Profile::{Explicit, Hsf, Memory, RouteQuery, TimingQuery};

    let with_memory = matches!(case.profile, Memory | Hsf);
    let query = matches!(case.profile, RouteQuery | TimingQuery);
    for (present, allowed, field) in [
        (
            !case.controls.is_empty(),
            matches!(case.profile, Explicit | Hsf),
            "controls",
        ),
        (
            !case.failed_tiles.is_empty(),
            !matches!(case.profile, Explicit | TimingQuery),
            "failed_tiles",
        ),
        (case.response_slots.is_some(), with_memory, "response_slots"),
        (!case.objects.is_empty(), with_memory, "objects"),
        (case.hsf.is_some(), matches!(case.profile, Hsf), "hsf"),
        (
            !case.pairs.is_empty(),
            matches!(case.profile, RouteQuery),
            "pairs",
        ),
        (
            !case.timing_queries.is_empty(),
            matches!(case.profile, TimingQuery),
            "timing_queries",
        ),
        (!case.offers.is_empty(), !query, "offers"),
    ] {
        if present && !allowed {
            return Err(format!("{field} is not supported by this profile"));
        }
    }
    Ok(())
}

fn run_case(case: Case) -> Result<Value> {
    if case.schema_version != 1 {
        return Err(format!(
            "unsupported fixture schema {}",
            case.schema_version
        ));
    }

    validate_profile_fields(&case)?;

    if matches!(case.profile, Profile::TimingQuery) {
        let timings: Vec<_> = case
            .timing_queries
            .into_iter()
            .map(|query| {
                match link_timing(query.start, query.bytes, query.bandwidth, query.latency) {
                    Ok((link_free_cycle, arrival_cycle)) => json!({
                        "arrival_cycle": arrival_cycle,
                        "link_free_cycle": link_free_cycle,
                    }),
                    Err(error) => json!({"error": error}),
                }
            })
            .collect();
        return Ok(json!({"timings": timings}));
    }

    let config = case.config.ok_or("profile requires a config")?.into();
    let mode = match case.routing {
        RoutingWire::Xy => RoutingMode::Xy,
        RoutingWire::UpDown => RoutingMode::UpDown,
    };
    let controls: Vec<_> = case
        .controls
        .into_iter()
        .map(|control| Control {
            cycle: control.cycle,
            action: match control.action {
                ActionWire::Reset { tile } => ControlAction::Reset { tile },
                ActionWire::Restore { tile } => ControlAction::Restore { tile },
                ActionWire::Revoke { epoch } => ControlAction::Revoke { epoch },
            },
        })
        .collect();
    let objects: Vec<_> = case
        .objects
        .into_iter()
        .map(|object| MemoryObject {
            id: object.id,
            owner: object.owner,
            size_bytes: object.size_bytes,
            initial_value: object.initial_value,
        })
        .collect();

    match case.profile {
        Profile::Explicit => {
            let offers = parse_offers::<OfferWire, Offer>(case.offers)?;
            serialize(run_with_controls(&config, &offers, &controls)?)
        }
        Profile::Routed => {
            let offers = parse_offers::<OfferWire, UnroutedOffer>(case.offers)?;
            serialize(run_routed(&config, mode, &case.failed_tiles, &offers)?)
        }
        Profile::Memory => {
            let offers = parse_offers::<MemoryWire, MemoryOffer>(case.offers)?;
            serialize(run_memory(
                &config,
                mode,
                &case.failed_tiles,
                &objects,
                &offers,
                case.response_slots,
            )?)
        }
        Profile::Hsf => {
            let hsf = case
                .hsf
                .ok_or("hsf profile requires an hsf configuration")?
                .into_config(controls, case.response_slots);
            let offers = case
                .offers
                .into_iter()
                .enumerate()
                .map(|(index, offer)| hsf_offer(index, offer))
                .collect::<Result<Vec<_>>>()?;
            serialize(run_hsf(
                &config,
                mode,
                &case.failed_tiles,
                &objects,
                &offers,
                &hsf,
            )?)
        }
        Profile::TimingQuery => unreachable!("timing queries return before topology setup"),
        Profile::RouteQuery => {
            // The planner alone does not validate runtime queue and timing limits.
            run_routed(&config, mode, &case.failed_tiles, &[])?;
            let planner = RoutePlanner::new(&config, mode, &case.failed_tiles)?;
            let routes = case
                .pairs
                .into_iter()
                .map(|[source, destination]| {
                    Ok(RouteProbe {
                        source,
                        destination,
                        path: planner.route(source, destination)?,
                        reachable: planner.physically_reachable(source, destination)?,
                    })
                })
                .collect::<Result<Vec<_>>>()?;
            Ok(json!({
                "routes": routes,
                "acyclic": planner.verify_dependencies().is_ok(),
            }))
        }
    }
}

fn main() -> ExitCode {
    let case = match serde_json::from_reader(io::stdin().lock()) {
        Ok(case) => case,
        Err(error) => {
            eprintln!("invalid fixture JSON: {error}");
            return ExitCode::FAILURE;
        }
    };
    let result = run_case(case).unwrap_or_else(|error| json!({"error": error}));
    let mut output = io::stdout().lock();
    if let Err(error) = serde_json::to_writer(&mut output, &result) {
        eprintln!("write result JSON: {error}");
        return ExitCode::FAILURE;
    }
    if let Err(error) = output.write_all(b"\n").and_then(|()| output.flush()) {
        eprintln!("flush result JSON: {error}");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}
