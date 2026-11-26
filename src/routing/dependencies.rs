use std::collections::{BTreeMap, VecDeque};

use crate::Result;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Resource {
    Admission(usize),
    Injection(usize),
    ResponseInjection(usize),
    Entry(usize, usize),
    Serial(usize, usize),
    Reception(usize),
    Service(usize),
}

#[derive(Default)]
pub(super) struct Dependencies {
    // Preserve the first originating route for each edge as a diagnostic.
    edges: BTreeMap<Resource, BTreeMap<Resource, (usize, usize)>>,
}

impl Dependencies {
    pub(super) fn add_path(&mut self, path: &[usize]) {
        let source = path[0];
        self.add(
            Resource::Admission(source),
            Resource::Injection(source),
            (source, path[path.len() - 1]),
        );
        self.add_transport_path(path, Resource::Injection(source));
    }

    pub(super) fn add_response_path(&mut self, path: &[usize]) {
        self.add_transport_path(path, Resource::ResponseInjection(path[0]));
    }

    fn add_transport_path(&mut self, path: &[usize], mut retained: Resource) {
        use Resource::{Entry, Reception, Serial, Service};

        let source = path[0];
        let destination = path[path.len() - 1];
        let endpoints = (source, destination);
        for hop in path.windows(2) {
            let next = Entry(hop[0], hop[1]);
            self.add(retained, Serial(hop[0], hop[1]), endpoints);
            self.add(retained, next, endpoints);
            retained = next;
        }
        self.add(retained, Reception(destination), endpoints);
        self.add(Reception(destination), Service(destination), endpoints);
    }

    fn add(&mut self, from: Resource, to: Resource, endpoints: (usize, usize)) {
        self.edges
            .entry(from)
            .or_default()
            .entry(to)
            .or_insert(endpoints);
        self.edges.entry(to).or_default();
    }

    pub(super) fn verify(&self) -> Result<()> {
        let mut incoming: BTreeMap<_, _> =
            self.edges.keys().map(|&resource| (resource, 0)).collect();
        for outgoing in self.edges.values() {
            for next in outgoing.keys() {
                *incoming
                    .get_mut(next)
                    .expect("edge destination is a vertex") += 1;
            }
        }

        let mut ready: VecDeque<_> = incoming
            .iter()
            .filter_map(|(&resource, &count)| (count == 0).then_some(resource))
            .collect();
        while let Some(resource) = ready.pop_front() {
            for next in self.edges[&resource].keys() {
                let count = incoming
                    .get_mut(next)
                    .expect("edge destination is a vertex");
                *count -= 1;
                if *count == 0 {
                    ready.push_back(*next);
                }
            }
        }

        let Some((&resource, _)) = incoming.iter().find(|(_, &count)| count != 0) else {
            return Ok(());
        };
        Err(self.cycle_diagnostic(resource, &incoming))
    }

    fn cycle_diagnostic(
        &self,
        mut resource: Resource,
        incoming: &BTreeMap<Resource, usize>,
    ) -> String {
        let mut visited = BTreeMap::new();
        let mut chain = Vec::new();
        // Nodes left by Kahn's algorithm each have a remaining predecessor.
        while let std::collections::btree_map::Entry::Vacant(slot) = visited.entry(resource) {
            slot.insert(chain.len());
            chain.push(resource);
            resource = self
                .edges
                .iter()
                .find_map(|(&previous, outgoing)| {
                    (incoming[&previous] != 0 && outgoing.contains_key(&resource))
                        .then_some(previous)
                })
                .expect("unprocessed vertex has an unprocessed predecessor");
        }
        let mut cycle = chain[visited[&resource]..].to_vec();
        cycle.reverse();
        cycle.push(cycle[0]);
        let mut details = format!("{:?}", cycle[0]);
        for hop in cycle.windows(2) {
            let (source, destination) = self.edges[&hop[0]][&hop[1]];
            details.push_str(&format!(
                " -- route {source}->{destination} --> {:?}",
                hop[1]
            ));
        }
        format!("routing dependency cycle: {details}")
    }
}

#[cfg(test)]
mod tests {
    use super::{Dependencies, Resource};

    #[test]
    fn response_injection_shares_transport_without_retaining_service() {
        use Resource::{Admission, Entry, Injection, Reception, ResponseInjection, Service};

        let mut dependencies = Dependencies::default();
        dependencies.add_path(&[0, 1]);
        dependencies.add_response_path(&[1, 0]);
        dependencies.add_response_path(&[0]);
        let edges = &dependencies.edges;
        assert!(edges[&Admission(0)].contains_key(&Injection(0)));
        assert!(edges[&ResponseInjection(1)].contains_key(&Entry(1, 0)));
        assert!(edges[&ResponseInjection(0)].contains_key(&Reception(0)));
        assert!(edges[&Reception(1)].contains_key(&Service(1)));
        assert!(edges[&Service(1)].is_empty());
        assert!(edges[&Service(0)].is_empty());
        dependencies.verify().unwrap();
    }

    #[test]
    fn four_turns_report_a_closed_cycle_with_route_witnesses() {
        let mut dependencies = Dependencies::default();
        for path in [[0, 1, 3], [1, 3, 2], [3, 2, 0], [2, 0, 1]] {
            dependencies.add_path(&path);
        }
        let error = dependencies.verify().unwrap_err();
        assert_eq!(
            error,
            "routing dependency cycle: Entry(1, 3) -- route 1->2 --> Entry(3, 2) -- route 3->0 --> Entry(2, 0) -- route 2->1 --> Entry(0, 1) -- route 0->3 --> Entry(1, 3)"
        );
    }
}
