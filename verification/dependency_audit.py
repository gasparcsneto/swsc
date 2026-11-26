"""Audit the reference router's concrete resource graph against C02."""

from itertools import product
import unittest

from .cases import mesh
from .cycle_model.routing import Planner, cycle_witness, resource_graph


SQUARE_EDGES = ((0, 1), (0, 2), (1, 3), (2, 3))
MODES = ("xy", "up_down")


class ResourceGraphAudit(unittest.TestCase):
    def assert_closed_cycle(self, graph, expected):
        found = cycle_witness(graph)
        self.assertEqual(found, expected)
        self.assertEqual(found[0], found[-1])
        self.assertEqual(len(found) - 1, len(set(found)))
        for tail, head in zip(found, found[1:]):
            self.assertIn(head, graph[tail])
        reordered = {
            vertex: tuple(reversed(edges))
            for vertex, edges in reversed(tuple(graph.items()))
        }
        self.assertEqual(cycle_witness(reordered), expected)

    def test_all_two_by_two_maps_are_acyclic_in_both_profiles(self):
        for mask, mode, responses in product(range(16), MODES, (False, True)):
            with self.subTest(mask=mask, mode=mode, responses=responses):
                removed = [edge for i, edge in enumerate(SQUARE_EDGES) if mask & (1 << i)]
                config = mesh(2, 2, cuts=removed)
                planned = Planner(config, mode)
                graph = planned.resource_graph(responses)
                self.assertEqual(cycle_witness(graph), ())
                self.assertFalse(planned.cyclic_dependencies(responses))
                # Dictionary order, adjacency order and edge membership agree.
                scrambled = {**config, "links": list(reversed(config["links"]))}
                self.assertEqual(
                    list(graph.items()),
                    list(Planner(scrambled, mode).resource_graph(responses).items()),
                )
                self.assertEqual(("response", 0) in graph, responses)

    def test_local_and_remote_paths_account_for_each_resource(self):
        config = mesh(2, 1, directed_cuts=((1, 0),))
        paths = Planner(config, "xy").resource_graph(responses=True)
        expected = {
            ("admission", 0): (("injection", 0),),
            ("admission", 1): (("injection", 1),),
            ("entry", 0, 1): (("reception", 1),),
            ("injection", 0): (("entry", 0, 1), ("reception", 0), ("serializer", 0, 1)),
            ("injection", 1): (("reception", 1),),
            ("reception", 0): (("service", 0),),
            ("reception", 1): (("service", 1),),
            ("response", 0): (("entry", 0, 1), ("reception", 0), ("serializer", 0, 1)),
            ("response", 1): (("reception", 1),),
            ("serializer", 0, 1): (),
            ("service", 0): (),
            ("service", 1): (),
        }
        self.assertEqual(paths, expected)
        without_responses = {
            vertex: edges for vertex, edges in expected.items() if vertex[0] != "response"
        }
        self.assertEqual(Planner(config, "xy").resource_graph(), without_responses)

    def test_four_by_four_detour_uses_real_turns(self):
        config = mesh(4, 4, cuts=((5, 6),))
        fallback = Planner(config, "up_down")
        self.assertIsNone(Planner(config, "xy").route(4, 7))
        path = fallback.route(4, 7)
        self.assertIsNotNone(path)
        graph = fallback.resource_graph()
        hops = tuple(("entry", start, end) for start, end in zip(path, path[1:]))
        self.assertIn(hops[0], graph[("injection", 4)])
        for tail, head in zip(hops, hops[1:]):
            self.assertIn(head, graph[tail])
        self.assertIn(("reception", 7), graph[hops[-1]])
        self.assertEqual(cycle_witness(graph), ())

    def test_four_channel_cycle_has_closed_witness(self):
        # Four independently valid explicit two-hop paths around the square.
        paths = ((0, 1, 3), (1, 3, 2), (3, 2, 0), (2, 0, 1))
        expected = (
            ("entry", 0, 1), ("entry", 1, 3), ("entry", 3, 2),
            ("entry", 2, 0), ("entry", 0, 1),
        )
        self.assert_closed_cycle(resource_graph(paths), expected)
        self.assert_closed_cycle(resource_graph(reversed(paths)), expected)

    def test_waiting_for_saturated_response_exposes_service_cycle(self):
        graph = Planner(mesh(2, 1), "xy").resource_graph(responses=True)
        self.assertEqual(cycle_witness(graph), ())
        # Mutation: with both endpoint-stage chains saturated, retain service
        # while awaiting the formerly independent local response FIFO.
        mutant = {
            **graph,
            ("service", 0): (("response", 0),),
            ("service", 1): (("response", 1),),
        }
        expected = (
            ("entry", 0, 1), ("reception", 1), ("service", 1), ("response", 1),
            ("entry", 1, 0), ("reception", 0), ("service", 0), ("response", 0),
            ("entry", 0, 1),
        )
        self.assert_closed_cycle(mutant, expected)


if __name__ == "__main__":
    unittest.main()
