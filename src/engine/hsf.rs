//! Abstract trusted ingress, endpoint policy and bounded replay state.

use std::collections::{BTreeMap, BTreeSet};

use serde::Deserialize;

use crate::routing::{RoutingMode, MAX_ROUTED_OFFERS, MAX_ROUTING_TILES};
use crate::scenario::{MAX_CONTEXTS_PER_DESTINATION, MAX_REPLAY_BITS, MAX_REPLAY_WINDOW};
use crate::Result;

use super::{
    memory::run_memory_profile, Control, DropReason, EngineConfig, MemoryCommand, MemoryObject,
    MemoryOffer, MemoryOperation, MemoryResult, Refusal,
};

/// Maximum rule count accepted by the execution fixture API.
pub const MAX_HSF_RULES: usize = 1 << 16;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HsfConfig {
    pub initial_epoch: u64,
    pub contexts_per_destination: u64,
    pub replay_window: u64,
    pub contexts: Vec<HsfContext>,
    pub rules: Vec<HsfRule>,
    pub controls: Vec<Control>,
    pub response_slots: Option<u64>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HsfContext {
    pub id: u64,
    pub source: u64,
    pub domain: u64,
    pub generation: u64,
    pub destinations: Vec<u64>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum HsfOperation {
    Read,
    Write,
}

#[derive(Debug, Clone, Copy, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HsfRule {
    pub domain: u64,
    pub object: u64,
    pub operation: HsfOperation,
    pub start_byte: u64,
    pub end_byte: u64,
    pub start_epoch: u64,
    pub end_epoch: u64,
}

/// Inputs from the trusted experiment harness. The request payload cannot
/// select or modify the ingress binding.
#[derive(Debug, Clone, Copy)]
pub enum HsfOffer {
    Request {
        ingress: u64,
        request: MemoryOffer,
    },
    /// Duplicate an earlier stamped request with its original protected metadata.
    Replay {
        original: usize,
        cycle: u64,
    },
}

pub fn run_hsf(
    config: &EngineConfig,
    mode: RoutingMode,
    failed_tiles: &[u64],
    objects: &[MemoryObject],
    offers: &[HsfOffer],
    hsf: &HsfConfig,
) -> Result<MemoryResult> {
    if config
        .width
        .checked_mul(config.height)
        .is_none_or(|tiles| tiles > MAX_ROUTING_TILES as u64)
    {
        return Err(format!(
            "hsf: routing geometry exceeds {MAX_ROUTING_TILES} tiles"
        ));
    }
    let tiles = super::validate::validate(config, &[])?.len() as u64;
    if offers.len() > MAX_ROUTED_OFFERS || objects.len() > MAX_ROUTED_OFFERS {
        return Err("hsf: offer or object count exceeds routed profile limit".into());
    }
    let mut requests = Vec::new();
    let mut origins = Vec::new();
    let mut state = HsfState::new(tiles, objects, hsf)?;
    for offer in offers {
        let (request, origin) = match *offer {
            HsfOffer::Request {
                ingress,
                mut request,
            } => {
                request.source = state.source_for(ingress)?;
                (request, Origin::Context(ingress))
            }
            HsfOffer::Replay { original, cycle } => {
                let Some(&Origin::Context(_)) = origins.get(original) else {
                    return Err("hsf: replay must reference an earlier original request".into());
                };
                let mut request: MemoryOffer = requests[original];
                if cycle <= request.cycle {
                    return Err("hsf: replay must occur after the original offer cycle".into());
                }
                request.cycle = cycle;
                (request, Origin::Replay(original))
            }
        };
        requests.push(request);
        origins.push(origin);
    }
    state.origins = origins;
    run_memory_profile(
        config,
        mode,
        failed_tiles,
        objects,
        &requests,
        hsf.response_slots,
        Some((hsf, state)),
    )
}

#[derive(Clone, Copy)]
pub(super) enum Origin {
    Context(u64),
    Replay(usize),
}

#[derive(Clone, Copy)]
pub(super) struct Identity {
    context: u64,
    destination: u64,
    provisioned_generation: u64,
    sequence: u64,
}

impl Identity {
    /// Words in private scratch storage, independent of host layout.
    pub(super) fn words(self) -> [u64; 4] {
        [
            self.context,
            self.destination,
            self.provisioned_generation,
            self.sequence,
        ]
    }
}

#[derive(Clone, Copy)]
struct Context {
    source: u64,
    domain: u64,
    generation: u64,
}

pub(super) struct HsfState {
    contexts: BTreeMap<u64, Context>,
    sessions: BTreeMap<(u64, u64), Session>,
    rules: BTreeMap<(u64, u64, HsfOperation), Vec<HsfRule>>,
    pub(super) origins: Vec<Origin>,
}

struct Session {
    next: u64,
    highest: Option<u64>,
    window: u64,
    seen: Vec<u64>,
}

impl HsfState {
    pub(super) fn new(tiles: u64, objects: &[MemoryObject], config: &HsfConfig) -> Result<Self> {
        if config.rules.len() > MAX_HSF_RULES {
            return Err("hsf: rule count exceeds 2^16".into());
        }
        if !(1..=MAX_CONTEXTS_PER_DESTINATION).contains(&config.contexts_per_destination)
            || !(1..=MAX_REPLAY_WINDOW).contains(&config.replay_window)
            || tiles * config.contexts_per_destination * config.replay_window > MAX_REPLAY_BITS
        {
            return Err("hsf: replay capacity exceeds scenario limits".into());
        }
        let mut contexts = BTreeMap::new();
        let mut sessions = BTreeMap::new();
        let mut domains = BTreeSet::new();
        let mut counts = vec![0_u64; tiles as usize];
        for context in &config.contexts {
            if context.source >= tiles || context.destinations.is_empty() {
                return Err("hsf: invalid context source or empty destination set".into());
            }
            if contexts
                .insert(
                    context.id,
                    Context {
                        source: context.source,
                        domain: context.domain,
                        generation: context.generation,
                    },
                )
                .is_some()
            {
                return Err("hsf: duplicate context identity".into());
            }
            domains.insert(context.domain);
            for &destination in &context.destinations {
                let count = counts
                    .get_mut(destination as usize)
                    .filter(|_| destination < tiles)
                    .ok_or("hsf: context destination outside topology")?;
                if *count == config.contexts_per_destination {
                    return Err("hsf: context limit at destination".into());
                }
                let key = (context.id, destination);
                if sessions.contains_key(&key) {
                    return Err("hsf: duplicate destination for context".into());
                }
                sessions.insert(
                    key,
                    Session {
                        next: 0,
                        highest: None,
                        window: config.replay_window,
                        seen: vec![0; config.replay_window.div_ceil(64) as usize],
                    },
                );
                *count += 1;
            }
        }
        let capacities: BTreeMap<_, _> = objects
            .iter()
            .map(|object| (object.id, object.size_bytes))
            .collect();
        let mut rules: BTreeMap<_, Vec<_>> = BTreeMap::new();
        let mut rule_ids = BTreeSet::new();
        for &rule in &config.rules {
            if !domains.contains(&rule.domain)
                || capacities
                    .get(&rule.object)
                    .is_none_or(|&size| rule.end_byte > size)
                || rule.start_byte >= rule.end_byte
                || rule.start_epoch >= rule.end_epoch
            {
                return Err(
                    "hsf: invalid policy rule domain, object, byte or epoch interval".into(),
                );
            }
            if !rule_ids.insert((
                rule.domain,
                rule.object,
                rule.operation,
                rule.start_byte,
                rule.end_byte,
                rule.start_epoch,
                rule.end_epoch,
            )) {
                return Err("hsf: duplicate policy rule".into());
            }
            rules
                .entry((rule.domain, rule.object, rule.operation))
                .or_default()
                .push(rule);
        }
        Ok(Self {
            contexts,
            sessions,
            rules,
            origins: Vec::new(),
        })
    }

    pub(super) fn source_for(&self, context: u64) -> Result<u64> {
        self.contexts
            .get(&context)
            .map(|binding| binding.source)
            .ok_or_else(|| "hsf: unknown trusted ingress in fixture".into())
    }

    /// Reconstitute protected metadata from the internal scratch file. Stale
    /// endpoint generations and epochs are intentionally checked at use.
    pub(super) fn identity_from_words(&self, words: [u64; 4]) -> Result<Identity> {
        let [context, destination, provisioned_generation, sequence] = words;
        if self
            .contexts
            .get(&context)
            .is_none_or(|binding| binding.generation != provisioned_generation)
            || !self.sessions.contains_key(&(context, destination))
            || sequence == u64::MAX
        {
            return Err("hsf: invalid protected identity in replay store".into());
        }
        Ok(Identity {
            context,
            destination,
            provisioned_generation,
            sequence,
        })
    }

    pub(super) fn issue(&mut self, context: u64, destination: u64) -> Option<Identity> {
        let session = self.sessions.get_mut(&(context, destination))?;
        let sequence = session.next;
        session.next = sequence.checked_add(1)?;
        Some(Identity {
            context,
            destination,
            provisioned_generation: self.contexts[&context].generation,
            sequence,
        })
    }

    pub(super) fn allows(
        &self,
        identity: Identity,
        operation: MemoryOperation,
        epoch: u64,
    ) -> bool {
        let context = self.contexts[&identity.context];
        let kind = match operation.command {
            MemoryCommand::Read => HsfOperation::Read,
            MemoryCommand::Write { .. } => HsfOperation::Write,
        };
        context.generation == identity.provisioned_generation
            && operation
                .offset
                .checked_add(operation.size)
                .is_some_and(|end| {
                    self.rules
                        .get(&(context.domain, operation.object, kind))
                        .is_some_and(|rules| {
                            rules.iter().any(|rule| {
                                rule.start_byte <= operation.offset
                                    && end <= rule.end_byte
                                    && rule.start_epoch <= epoch
                                    && epoch < rule.end_epoch
                            })
                        })
                })
    }

    pub(super) fn check_replay(&self, identity: Identity) -> Option<DropReason> {
        let session = &self.sessions[&(identity.context, identity.destination)];
        let highest = session.highest?;
        if identity.sequence > highest {
            return None;
        }
        if highest - identity.sequence >= session.window {
            return Some(DropReason::ReplayTooOld);
        }
        let (word, bit) = session.bit(identity.sequence);
        (session.seen[word] & bit != 0).then_some(DropReason::ReplayDuplicate)
    }

    pub(super) fn consume(&mut self, identity: Identity) {
        let session = self
            .sessions
            .get_mut(&(identity.context, identity.destination))
            .expect("an issued identity always has a provisioned session");
        let (word, bit) = session.bit(identity.sequence);
        match session.highest {
            Some(highest) if identity.sequence > highest => {
                if identity.sequence - highest >= session.window {
                    session.seen.fill(0);
                } else {
                    for sequence in (highest + 1)..=identity.sequence {
                        let (word, bit) = session.bit(sequence);
                        session.seen[word] &= !bit;
                    }
                }
                session.highest = Some(identity.sequence);
            }
            None => session.highest = Some(identity.sequence),
            Some(_) => {}
        }
        session.seen[word] |= bit;
    }

    pub(super) fn reset(&mut self, tile: u64) {
        for (&(context, destination), session) in &mut self.sessions {
            if destination == tile || self.contexts[&context].source == tile {
                session.next = 0;
                session.highest = None;
                session.seen.fill(0);
            }
        }
    }
}

impl Session {
    fn bit(&self, sequence: u64) -> (usize, u64) {
        let index = sequence % self.window;
        ((index / 64) as usize, 1 << (index % 64))
    }
}

pub(super) fn refusal(reason: DropReason) -> Refusal {
    match reason {
        DropReason::Closed => Refusal::Closed,
        DropReason::StaleSession => Refusal::StaleSession,
        DropReason::StaleEpoch => Refusal::StaleEpoch,
        DropReason::PolicyDenied | DropReason::ReplayDuplicate | DropReason::ReplayTooOld => {
            Refusal::PolicyDenied
        }
    }
}
