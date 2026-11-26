//! Count offered traffic in the frozen primary campaign without simulating it.

use std::io::{self, Write};
use std::ops::AddAssign;

use serde::Serialize;

const SIDES: [u64; 2] = [8, 16];
const SEEDS: u64 = 30;
const LOADS: [usize; 4] = [1, 5, 10, 25];
const DENOMINATOR: usize = 100;
const MULTIPLICITY: u64 = 5 * 2 * 2 * 2;
const WARMUP_END: u64 = 1_000;
const OFFER_END: u64 = 11_000;
const HORIZON: u64 = 21_000;

struct SplitMix64(u64);

impl SplitMix64 {
    fn below_100(&mut self) -> usize {
        const DOMAIN: u128 = 1 << 64;
        const CUTOFF: u64 = (DOMAIN - DOMAIN % DENOMINATOR as u128) as u64;

        loop {
            self.0 = self.0.wrapping_add(0x9E3779B97F4A7C15);
            let word = self.0;
            let word = (word ^ (word >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
            let word = (word ^ (word >> 27)).wrapping_mul(0x94D049BB133111EB);
            let word = word ^ (word >> 31);
            if word < CUTOFF {
                return (word % DENOMINATOR as u64) as usize;
            }
        }
    }
}

#[derive(Clone, Copy, Default, PartialEq, Eq, Serialize)]
struct Counts {
    offered: u64,
    warmup_offered: u64,
    cohort_offered: u64,
    drain_offered: u64,
}

impl Counts {
    fn new(warmup_offered: u64, cohort_offered: u64) -> Self {
        Self {
            offered: warmup_offered + cohort_offered,
            warmup_offered,
            cohort_offered,
            drain_offered: 0,
        }
    }

    fn replicated(self, multiplicity: u64) -> Self {
        Self {
            offered: self.offered * multiplicity,
            warmup_offered: self.warmup_offered * multiplicity,
            cohort_offered: self.cohort_offered * multiplicity,
            drain_offered: self.drain_offered * multiplicity,
        }
    }
}

impl AddAssign for Counts {
    fn add_assign(&mut self, other: Self) {
        self.offered += other.offered;
        self.warmup_offered += other.warmup_offered;
        self.cohort_offered += other.cohort_offered;
        self.drain_offered += other.drain_offered;
    }
}

#[derive(Clone, Copy, Default, Serialize)]
struct Outcome {
    actual: Counts,
    expectation: Counts,
}

impl Outcome {
    fn replicated(self, multiplicity: u64) -> Self {
        Self {
            actual: self.actual.replicated(multiplicity),
            expectation: self.expectation.replicated(multiplicity),
        }
    }
}

impl AddAssign for Outcome {
    fn add_assign(&mut self, other: Self) {
        self.actual += other.actual;
        self.expectation += other.expectation;
    }
}

#[derive(Serialize)]
struct Regime {
    n: u64,
    seed: u64,
    load_numerator: usize,
    multiplicity: u64,
    #[serde(flatten)]
    counts: Outcome,
}

#[derive(Serialize)]
struct Group {
    n: u64,
    load_numerator: usize,
    counts_across_seeds: Outcome,
    counts_across_campaign: Outcome,
    max_offered: u64,
    max_offered_seed: u64,
    max_cohort_offered: u64,
    max_cohort_offered_seed: u64,
}

#[derive(Serialize)]
struct Anchor {
    n: u64,
    seed: u64,
    load_numerator: usize,
    reference: Counts,
    actual: Counts,
}

#[derive(Serialize)]
struct Windows {
    warmup: [u64; 2],
    cohort: [u64; 2],
    drain: [u64; 2],
}

#[derive(Serialize)]
struct Report {
    schema_version: u64,
    scope: &'static str,
    generator: &'static str,
    denominator: usize,
    windows: Windows,
    multiplicity: u64,
    unique_regimes: usize,
    campaign_runs: u64,
    anchors: Vec<Anchor>,
    groups: Vec<Group>,
    totals_across_regimes: Outcome,
    totals_across_campaign: Outcome,
    regimes: Vec<Regime>,
}

fn count_words(rng: &mut SplitMix64, draws: u64) -> [u64; DENOMINATOR] {
    let mut histogram = [0; DENOMINATOR];
    for _ in 0..draws {
        histogram[rng.below_100()] += 1;
    }
    histogram
}

fn count_regimes() -> Vec<Regime> {
    let mut regimes = Vec::new();
    for n in SIDES {
        let warmup_draws = n * n * WARMUP_END;
        let cohort_draws = n * n * (OFFER_END - WARMUP_END);
        for seed in 0..SEEDS {
            // Draws are shared by the four thresholds. Destination draws are
            // independent and cannot change the offer or cohort counts.
            let mut rng = SplitMix64(seed);
            let warmup_words = count_words(&mut rng, warmup_draws);
            let cohort_words = count_words(&mut rng, cohort_draws);
            for load in LOADS {
                regimes.push(Regime {
                    n,
                    seed,
                    load_numerator: load,
                    multiplicity: MULTIPLICITY,
                    counts: Outcome {
                        actual: Counts::new(
                            warmup_words[..load].iter().sum(),
                            cohort_words[..load].iter().sum(),
                        ),
                        expectation: Counts::new(
                            warmup_draws * load as u64 / DENOMINATOR as u64,
                            cohort_draws * load as u64 / DENOMINATOR as u64,
                        ),
                    },
                });
            }
        }
    }
    regimes
}

fn anchors(regimes: &[Regime]) -> Result<Vec<Anchor>, String> {
    let definitions = [
        (8, 0, 1, 6_937, 623),
        (8, 29, 25, 175_483, 16_003),
        (16, 29, 25, 703_522, 63_751),
    ];
    definitions
        .into_iter()
        .map(|(n, seed, load, offered, warmup)| {
            let regime = regimes
                .iter()
                .find(|regime| (regime.n, regime.seed, regime.load_numerator) == (n, seed, load))
                .ok_or_else(|| format!("missing anchor {n}x{n}, seed {seed}, load {load}"))?;
            let reference = Counts::new(warmup, offered - warmup);
            if regime.counts.actual != reference {
                return Err(format!("count mismatch {n}x{n}, seed {seed}, load {load}"));
            }
            Ok(Anchor {
                n,
                seed,
                load_numerator: load,
                reference,
                actual: regime.counts.actual,
            })
        })
        .collect()
}

fn summarize_groups(regimes: &[Regime]) -> Vec<Group> {
    let mut groups = Vec::new();
    for n in SIDES {
        for load in LOADS {
            let mut group = Group {
                n,
                load_numerator: load,
                counts_across_seeds: Outcome::default(),
                counts_across_campaign: Outcome::default(),
                max_offered: 0,
                max_offered_seed: 0,
                max_cohort_offered: 0,
                max_cohort_offered_seed: 0,
            };
            for regime in regimes
                .iter()
                .filter(|regime| regime.n == n && regime.load_numerator == load)
            {
                let Counts {
                    offered,
                    cohort_offered,
                    ..
                } = regime.counts.actual;
                if offered > group.max_offered {
                    group.max_offered = offered;
                    group.max_offered_seed = regime.seed;
                }
                if cohort_offered > group.max_cohort_offered {
                    group.max_cohort_offered = cohort_offered;
                    group.max_cohort_offered_seed = regime.seed;
                }
                group.counts_across_seeds += regime.counts;
                group.counts_across_campaign += regime.counts.replicated(regime.multiplicity);
            }
            groups.push(group);
        }
    }
    groups
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let regimes = count_regimes();
    let mut totals_across_regimes = Outcome::default();
    let mut totals_across_campaign = Outcome::default();
    for regime in &regimes {
        totals_across_regimes += regime.counts;
        totals_across_campaign += regime.counts.replicated(regime.multiplicity);
    }

    let report = Report {
        schema_version: 1,
        scope: "primary_baseline_preregistered_routing_campaign_offers_only",
        generator: "splitmix64_rejection_upper_tail",
        denominator: DENOMINATOR,
        windows: Windows {
            warmup: [0, WARMUP_END],
            cohort: [WARMUP_END, OFFER_END],
            drain: [OFFER_END, HORIZON],
        },
        multiplicity: MULTIPLICITY,
        unique_regimes: regimes.len(),
        campaign_runs: regimes.iter().map(|regime| regime.multiplicity).sum(),
        anchors: anchors(&regimes)?,
        groups: summarize_groups(&regimes),
        totals_across_regimes,
        totals_across_campaign,
        regimes,
    };
    let mut output = io::stdout().lock();
    serde_json::to_writer_pretty(&mut output, &report)?;
    output.write_all(b"\n")?;
    Ok(())
}
