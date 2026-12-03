#!/usr/bin/env python3
"""Evaluate exclusive directory publication without modifying the REGEN verifier."""

from concurrent.futures import ThreadPoolExecutor
import ctypes
import errno
import os
from pathlib import Path
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch


def rename_exclusive(parent_fd, source, destination):
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename, flags = libc.renameatx_np, 0x00000004  # RENAME_EXCL
    elif sys.platform == "linux":
        rename, flags = libc.renameat2, 1  # RENAME_NOREPLACE
    else:
        raise OSError(errno.ENOTSUP, "exclusive rename unsupported")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                       ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(parent_fd, os.fsencode(source), parent_fd, os.fsencode(destination), flags):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), destination)


def publish(parent_fd, source, destination):
    rename_exclusive(parent_fd, source, destination)
    os.fsync(parent_fd)


class ExclusivePublication(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="swsc-exclusive-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)
        for name in ("first", "second"):
            stage = self.root / name
            stage.mkdir()
            with (stage / "marker").open("wb") as marker:
                marker.write(name.encode())
                marker.flush()
                os.fsync(marker.fileno())

    def test_concurrent_publish_has_one_winner(self):
        gate = Barrier(2, timeout=5)

        def attempt(name):
            gate.wait()
            try:
                publish(self.fd, name, "ready")
            except FileExistsError:
                return None
            return name

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ("first", "second")))
        winners = [name for name in results if name is not None]
        self.assertEqual(len(winners), 1)
        winner, = winners
        loser = "second" if winner == "first" else "first"
        self.assertEqual((self.root / "ready/marker").read_text(), winner)
        self.assertEqual((self.root / loser / "marker").read_text(), loser)
        self.assertFalse((self.root / winner).exists())

    def test_occupied_empty_and_nonempty_directories_survive(self):
        ready = self.root / "ready"
        ready.mkdir()
        inode = ready.stat().st_ino
        for marker in (False, True):
            if marker:
                (ready / "marker").write_text("existing")
            with self.assertRaises(FileExistsError):
                publish(self.fd, "first", "ready")
            self.assertEqual(ready.stat().st_ino, inode)
            self.assertEqual((self.root / "first/marker").read_text(), "first")
            self.assertEqual(sorted(child.name for child in ready.iterdir()),
                             ["marker"] if marker else [])
            if marker:
                self.assertEqual((ready / "marker").read_text(), "existing")

    def test_missing_source_never_creates_destination(self):
        with self.assertRaises(FileNotFoundError):
            publish(self.fd, "missing", "ready")
        self.assertFalse((self.root / "ready").exists())

    def test_interrupt_before_syscall_keeps_stage(self):
        with patch(__name__ + ".rename_exclusive", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                publish(self.fd, "first", "ready")
        self.assertFalse((self.root / "ready").exists())
        self.assertEqual((self.root / "first/marker").read_text(), "first")

    def test_post_rename_fsync_failure_or_interrupt_requires_readback(self):
        for source, failure in (("first", OSError(errno.EIO, "fixture")),
                                ("second", KeyboardInterrupt())):
            target = "ready-" + source
            with patch.object(os, "fsync", side_effect=failure):
                with self.assertRaises(type(failure)):
                    publish(self.fd, source, target)
            self.assertEqual((self.root / target / "marker").read_text(), source)
            self.assertFalse((self.root / source).exists())
            with self.assertRaises(FileExistsError):
                competitor = "second" if source == "first" else "ready-first"
                publish(self.fd, competitor, target)
            self.assertEqual((self.root / target / "marker").read_text(), source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
