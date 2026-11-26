"""Prove three directed analytic checks reject specific model faults."""
import unittest
from unittest.mock import patch

from cases import gathered
from cycle_model.endpoints import Endpoints
from cycle_model.routing import Mesh
from cycle_model.transport import Simulation
from differential import analytical, candidate, ledger


class MutationChecks(unittest.TestCase):
    def setUp(self):
        self.cases = dict(gathered())

    def assert_detected(self, name, mutation, diagnostic):
        case = self.cases[name]
        with mutation:
            mutant = candidate(case)
        self.assertNotIn("error", mutant)
        hops = ledger(case, mutant) if "routes" not in mutant else {}
        with self.assertRaisesRegex(ValueError, diagnostic):
            analytical(name, case, mutant, hops)

    def test_y_before_x_is_detected(self):
        xy = Mesh._xy

        def y_before_x(mesh, source, destination):
            return tuple(reversed(xy(mesh, destination, source)))

        self.assert_detected("V01-xy-3x3", patch.object(Mesh, "_xy", y_before_x), "XY path")

    def test_accepting_old_epoch_at_the_effect_is_detected(self):
        stale = Endpoints._stale

        def ignore_stale_epoch(endpoint, packet):
            reason = stale(endpoint, packet)
            return None if reason == "stale_epoch" else reason

        self.assert_detected("V06-revocation-on-commit",
                             patch.object(Endpoints, "_stale", ignore_stale_epoch), "wrong effect")

    def test_removing_directional_capacity_changes_the_trace(self):
        arbitration = Simulation._arbitration_phase

        def oversized_receiver(simulation, cycle):
            simulation.directional_slots += 1
            arbitration(simulation, cycle)

        case = self.cases["C01-frozen-capacity"]
        with patch.object(Simulation, "_arbitration_phase", oversized_receiver):
            mutant = candidate(case)
        self.assertNotIn("error", mutant)
        with self.assertRaisesRegex(ValueError, "same arbitration snapshot"):
            analytical("C01-frozen-capacity", case, mutant, ledger(case, mutant))

    def test_invalid_input_does_not_allocate_routing_or_endpoints(self):
        names = ("V08-invalid-aggregate", "V08-invalid-queue-zero", "V08-invalid-horizon",
                 "V08-invalid-routed-tile-limit")
        with patch("cycle_model.transport.Planner", side_effect=AssertionError("allocated graph")):
            for name in names:
                with self.subTest(name=name):
                    self.assertIn("error", candidate(self.cases[name]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
