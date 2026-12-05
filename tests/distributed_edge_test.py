"""Bound local discovery and materialization without requiring real free disk."""

from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import distributed_edge as edge
import distributed_protocol as protocol


class EdgeCapacityTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.workspace = Path(scratch.name).resolve()

    def test_default_reserve_caps_discovered_capacity(self):
        with patch.object(edge.shutil, "disk_usage",
                          return_value=SimpleNamespace(free=edge.MIN_RESERVE + (1 << 30))):
            profile = edge.discover_worker("fixture", self.workspace, slots=2)
        self.assertEqual(profile["staging_bytes"], protocol.MAX_STAGING_BYTES)
        self.assertEqual(profile["slots"], 2)

    def test_below_floor_reserve_is_rejected_without_reading_disk(self):
        with patch.object(edge.shutil, "disk_usage") as usage:
            for operation, args in ((edge.discover_worker, ("fixture", self.workspace)),
                                    (edge.check_materialization, (self.workspace, 1))):
                with self.subTest(operation=operation.__name__):
                    with self.assertRaisesRegex(ValueError, "at least 100 GiB"):
                        operation(*args, reserve=edge.MIN_RESERVE - 1)
            usage.assert_not_called()

    def test_materialization_rechecks_capacity_after_discovery(self):
        with patch.object(edge.shutil, "disk_usage", side_effect=[
            SimpleNamespace(free=edge.MIN_RESERVE + 2), SimpleNamespace(free=edge.MIN_RESERVE + 1),
        ]):
            self.assertEqual(edge.discover_worker("fixture", self.workspace)["staging_bytes"], 2)
            with self.assertRaisesRegex(ValueError, "insufficient staging capacity"):
                edge.check_materialization(self.workspace, 2)

    def test_exact_headroom_is_sufficient_with_a_larger_reserve(self):
        reserve = edge.MIN_RESERVE + 3
        with patch.object(edge.shutil, "disk_usage", return_value=SimpleNamespace(free=reserve + 2)):
            self.assertEqual(edge.check_materialization(self.workspace, 2, reserve=reserve), 2)
            with self.assertRaisesRegex(ValueError, "insufficient staging capacity"):
                edge.check_materialization(self.workspace, 3, reserve=reserve)
