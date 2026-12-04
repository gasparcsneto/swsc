"""Fault injection with real Darwin pipes and direct child processes."""

from importlib.util import find_spec
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

HAS_DARWIN_CRYPTO = sys.platform == "darwin" and find_spec("cryptography") is not None
if HAS_DARWIN_CRYPTO:
    import drive_crypto


@unittest.skipUnless(HAS_DARWIN_CRYPTO, "requires real Darwin pipes and cryptography")
class DarwinPipeTests(unittest.TestCase):
    def exercise(self, exception, fault, *, child_action="", input_bytes=bytes(1 << 20), size=1):
        code = "import os, time; " + child_action + "time.sleep(30)"
        command = [sys.executable, "-c", code]
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, bufsize=0)
        def reuse_child(process, *args, **kwargs):
            process.__dict__ = child.__dict__

        with child, patch.object(subprocess.Popen, "__init__", reuse_child), fault:
            try:
                with self.assertRaises(exception):
                    drive_crypto._decompress_darwin(command, input_bytes, size)
                self.assertEqual(child.returncode, -9)
                self.assertTrue(child.stdin.closed)
                self.assertTrue(child.stdout.closed)
                with self.assertRaises(ChildProcessError):
                    os.waitpid(child.pid, os.WNOHANG)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)

    def test_interrupt_during_exec_status_reaps_started_child(self):
        children = []
        reap = drive_crypto._reap_darwin

        def record(process):
            children.append(process)
            reap(process)

        with patch.object(drive_crypto.os, "read", side_effect=KeyboardInterrupt), patch.object(
            drive_crypto, "_reap_darwin", side_effect=record
        ):
            with self.assertRaises(KeyboardInterrupt):
                drive_crypto._decompress_darwin(
                    [sys.executable, "-c", "import time; time.sleep(30)"], b"x", 1)
        child, = children
        self.assertEqual(child.returncode, -9)
        self.assertTrue(child.stdin.closed)
        self.assertTrue(child.stdout.closed)
        with self.assertRaises(ChildProcessError):
            os.waitpid(child.pid, os.WNOHANG)

    def test_interrupt_before_selector_setup(self):
        self.exercise(KeyboardInterrupt, patch.object(drive_crypto.os, "set_blocking",
                                                      side_effect=KeyboardInterrupt))

    def test_interrupt_after_first_write_before_read(self):
        select = drive_crypto.selectors.DefaultSelector.select
        calls = 0

        def interrupt(selector, timeout):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise KeyboardInterrupt
            ready = select(selector, timeout)
            self.assertEqual([event for _, event in ready], [drive_crypto.selectors.EVENT_WRITE])
            return ready

        self.exercise(KeyboardInterrupt, patch.object(drive_crypto.selectors.DefaultSelector,
                                                       "select", interrupt))
        self.assertEqual(calls, 2)

    def test_read_failure_reaps_child(self):
        self.exercise(OSError, patch.object(drive_crypto.os, "read", side_effect=OSError("fixture")),
                      child_action="os.write(1, b'x'); ")

    def test_write_failure_reaps_child(self):
        self.exercise(OSError, patch.object(drive_crypto.os, "write", side_effect=OSError("fixture")))

    def test_interrupt_during_reap_is_retried(self):
        kill = subprocess.Popen.kill
        calls = 0

        def interrupt(child):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise KeyboardInterrupt
            return kill(child)

        with patch.object(subprocess.Popen, "kill", interrupt):
            self.exercise(KeyboardInterrupt, patch.object(drive_crypto.os, "set_blocking",
                                                           side_effect=OSError("fixture")))
        self.assertEqual(calls, 2)

    def test_interrupt_during_normal_wait_reaps_child(self):
        wait = subprocess.Popen.wait
        calls = 0

        def interrupt(child, timeout=None):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise KeyboardInterrupt
            return wait(child, timeout=timeout)

        self.exercise(KeyboardInterrupt, patch.object(subprocess.Popen, "wait", interrupt),
                      child_action="os.close(1); os.read(0, 1 << 20); ",
                      input_bytes=b"x", size=0)
        self.assertGreaterEqual(calls, 2)

    def test_stalled_child_hits_deadline(self):
        self.exercise(subprocess.TimeoutExpired,
                      patch.object(drive_crypto, "DARWIN_DECOMPRESS_SECONDS", 0.2))
