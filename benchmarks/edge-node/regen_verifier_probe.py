#!/usr/bin/env python3
"""Reproduce REGEN's two hash failures using a private verifier copy."""

import importlib.util
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from regen_test import RegenTest, sha


def main():
    RegenTest.setUpClass()
    fixture = RegenTest()
    try:
        fixture.setUp()
        pin = fixture.pin()
        with tempfile.TemporaryDirectory(prefix="swsc-verifier-") as work:
            copied = Path(work)
            for name in ("regen.py", "regen_observations.py", "campaign.py", "hsf_result.py"):
                shutil.copyfile(ROOT / "tools" / name, copied / name)
            verifier = copied / "regen.py"
            original = verifier.read_bytes()
            original_sha = sha(verifier)
            spec = importlib.util.spec_from_file_location("probe_regen", verifier)
            regen = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(regen)

            def rebuild(expected):
                try:
                    regen.rebuild(fixture.manifest, pin, fixture.bundle, fixture.source,
                                  fixture.output, binary=fixture.binary)
                except ValueError as error:
                    assert str(error) == expected, str(error)
                    assert not fixture.output.exists()
                    print(expected)
                else:
                    raise AssertionError("REGEN accepted verifier drift")

            verifier.write_bytes(original + b"\n# isolated verifier drift\n")
            changed_sha = sha(verifier)
            rebuild("verification tool versions or bytes disagree with pinned manifest")
            verifier.write_bytes(original)
            identity = regen.verifier_identity
            calls = 0

            def change_after_entry():
                nonlocal calls
                calls += 1
                if calls == 2:
                    verifier.write_bytes(original + b"\n# isolated verifier drift\n")
                return identity()

            with patch.object(regen, "verifier_identity", side_effect=change_after_entry):
                rebuild("verification tools changed during regeneration")
            assert calls == 2 and sha(verifier) == changed_sha
            print("original verifier SHA-256", original_sha)
            print("changed fixture SHA-256", changed_sha)
            print("synthetic manifest SHA-256", pin)
    finally:
        fixture.doCleanups()
        RegenTest.doClassCleanups()


if __name__ == "__main__":
    main()
