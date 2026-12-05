"""Host-side process observation for an ordinary, same-UID task."""

from contextlib import contextmanager
import ctypes
from dataclasses import dataclass
import errno
import fcntl
from functools import lru_cache
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


class CleanupUnconfirmed(OSError):
    """The task may still own live processes. Its claim must be retained."""


@dataclass(frozen=True)
class Process:
    pid: int
    parent: int
    uid: int
    zombie: bool
    started: int

    @property
    def identity(self):
        return self.pid, self.started


class DarwinBSDInfo(ctypes.Structure):
    # PROC_PIDTBSDINFO from Darwin's public sys/proc_info.h.
    _fields_ = [("header", ctypes.c_uint32 * 12), ("command", ctypes.c_char * 48),
                ("terminal", ctypes.c_uint32 * 6), ("seconds", ctypes.c_uint64),
                ("microseconds", ctypes.c_uint64)]


@lru_cache(maxsize=1)
def darwin_proc_info():
    query = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True).proc_pidinfo
    query.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int)
    query.restype = ctypes.c_int
    return query


def process(pid):
    if sys.platform == "linux":
        directory = Path("/proc") / str(pid)
        try:
            fields = (directory / "stat").read_bytes().rpartition(b")")[2].split()
            with (directory / "status").open("rb") as stream:
                owner = next((line.split() for line in stream if line.startswith(b"Uid:")), None)
            latest = (directory / "stat").read_bytes().rpartition(b")")[2].split()
        except (FileNotFoundError, ProcessLookupError):
            return None
        if not owner or fields[19] != latest[19]:
            raise CleanupUnconfirmed("Linux process identity changed during inspection")
        return Process(pid, int(latest[1]), int(owner[2]), latest[0] == b"Z", int(latest[19]))
    if sys.platform != "darwin":
        raise CleanupUnconfirmed("unsupported process inspector")
    info = DarwinBSDInfo()
    size = darwin_proc_info()(pid, 3, 0, ctypes.byref(info), ctypes.sizeof(info))
    if size == 0 and ctypes.get_errno() in (errno.ESRCH, errno.ENOENT):
        return None
    if size != ctypes.sizeof(info) or info.header[3] != pid:
        raise CleanupUnconfirmed("Darwin process identity could not be read")
    started = info.seconds * 1_000_000 + info.microseconds
    return Process(pid, info.header[4], info.header[5], info.header[1] == 5, started)


def census():
    # ps runs on the host, outside the task sandbox. Never collect args or env values.
    with subprocess.Popen(["/bin/ps", "-axo", "pid=,uid="],
                          env={"LC_ALL": "C", "TZ": "UTC"}, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as observer:
        try:
            raw, _ = observer.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            observer.kill()
            observer.wait()
            raise CleanupUnconfirmed("process inventory timed out") from None
        if observer.returncode:
            raise CleanupUnconfirmed("process inventory failed")
    rows = {}
    for line in raw.decode("ascii").splitlines():
        pid, uid = map(int, line.split())
        if pid == observer.pid or uid != os.geteuid():
            continue
        if pid in rows:
            raise CleanupUnconfirmed("duplicate process in inventory")
        row = process(pid)
        if row is not None:
            if row.uid != uid:
                raise CleanupUnconfirmed("process ownership changed during inventory")
            rows[pid] = row
    if os.getpid() not in rows:
        raise CleanupUnconfirmed("process inventory does not include the supervisor")
    return rows


def host_identity():
    if sys.platform == "linux":
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        domain = os.readlink("/proc/self/ns/pid")
    elif sys.platform == "darwin":
        boot = subprocess.check_output(["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"],
                                       text=True, timeout=2).strip()
        domain = "host"
    else:
        raise CleanupUnconfirmed("unsupported process inventory host")
    if not boot:
        raise CleanupUnconfirmed("boot identity is unavailable")
    return [sys.platform, os.uname().nodename, os.geteuid(), boot, domain]


@contextmanager
def attempt_guard(path):
    with (path / "supervisor.lock").open("ab") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise CleanupUnconfirmed("attempt supervisor is still active") from error
        yield


def write_private(path, payload):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Supervisor:
    INTERVAL = 0.05

    def __init__(self, path):
        self.path = path
        self.wall = time.time()
        self.tick = time.monotonic()
        self.host = host_identity()
        self.baseline = {row.identity for row in census().values()}
        self.members = set()
        write_private(path / "supervision.json", {
            "host": self.host, "wall": self.wall, "tick": self.tick,
            "baseline": sorted(self.baseline),
            "supervisor": os.getpid(),
        })

    def snapshot(self):
        wall, tick = time.time(), time.monotonic()
        if abs((wall - self.wall) - (tick - self.tick)) >= 1:
            raise CleanupUnconfirmed("clock changed during process supervision")
        return census()

    def identify(self, pid):
        row = self.snapshot().get(pid)
        if row is None or row.parent != os.getpid() or row.identity in self.baseline:
            raise CleanupUnconfirmed("worker identity could not be established before launch")
        self.members.add(row.identity)

    def observe(self):
        rows = self.snapshot()
        linked = {row.pid for row in rows.values() if row.identity in self.members}
        while True:
            more = {row.pid for row in rows.values()
                    if row.parent in linked and rows[row.parent].started <= row.started
                    and row.identity not in self.baseline}
            if more <= linked:
                break
            linked.update(more)
        known, unknown = [], []
        for row in rows.values():
            if row.pid in linked:
                self.members.add(row.identity)
                if not row.zombie:
                    known.append(row)
            elif row.identity not in self.baseline and not row.zombie:
                unknown.append(row)
        return known, unknown

    def send(self, row, sig):
        # A pidfd eliminates the signal-time PID reuse race on supported Linux.
        # Darwin rechecks the identity and refuses to signal ambiguous processes.
        pidfd = None
        try:
            if hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
                pidfd = os.pidfd_open(row.pid)
            current = process(row.pid)
            if current is None or current.identity != row.identity or current.zombie or current.uid != row.uid:
                return
            if pidfd is None:
                os.kill(row.pid, sig)
            else:
                signal.pidfd_send_signal(pidfd, sig)
        except ProcessLookupError:
            pass
        finally:
            if pidfd is not None:
                os.close(pidfd)

    def stop(self, child, *, grace=0.5, timeout=5):
        start = time.monotonic()
        empty = 0
        known, unknown = [], []
        try:
            while time.monotonic() - start < timeout:
                child.poll()  # collect the direct child, including after SIGKILL
                known, unknown = self.observe()
                if child.returncode is not None and not known and not unknown:
                    empty += 1
                    if empty == 2:
                        return
                else:
                    empty = 0
                sig = signal.SIGTERM if time.monotonic() - start < grace else signal.SIGKILL
                for row in known:
                    self.send(row, sig)
                time.sleep(self.INTERVAL)
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
            raise CleanupUnconfirmed("process inventory or signalling was inconclusive") from error
        raise CleanupUnconfirmed(f"cleanup still unconfirmed: {len(known)} associated and "
                                 f"{len(unknown)} unclassified live processes in the last inventory")

    @classmethod
    def verify_recovery(cls, path):
        with (path / "supervision.json").open(encoding="utf-8") as stream:
            data = json.load(stream)
        if data["host"] != host_identity():
            raise CleanupUnconfirmed("reconciliation requires the original host and boot context")
        check = cls.__new__(cls)
        check.wall, check.tick = data["wall"], data["tick"]
        baseline = {tuple(identity) for identity in data["baseline"]}
        # The recovery CLI and its invoking parent are not exempt if they
        # were possibly started by the abandoned task. Only the CLI itself is.
        for _ in range(2):
            if any(row.identity not in baseline and row.pid != os.getpid() and not row.zombie
                   for row in check.snapshot().values()):
                raise CleanupUnconfirmed("a process created after the baseline is still active")
            time.sleep(cls.INTERVAL)
