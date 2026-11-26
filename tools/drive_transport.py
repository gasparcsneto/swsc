"""Small bounded Rclone object transport for a dedicated SWSC remote."""

from configparser import ConfigParser, Error as ConfigError
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import tempfile
import time


MAX_LIST_BYTES = 8 << 20
MAX_CONFIG_BYTES = 256 << 10
MAX_PAYLOAD_BYTES = 64 << 20
REMOTE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}")
COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
FOLDER_ID = re.compile(r"[A-Za-z0-9_-]{10,128}")
DRIVE_OPTIONS = {"type", "scope", "root_folder_id", "client_id", "client_secret", "token", "description"}


class TransportError(OSError):
    """Rclone refused the operation or returned an invalid response."""


def _read_private_config(path):
    path = Path(path).absolute()
    directory = path.parent
    directory_status = directory.stat(follow_symlinks=False)
    if directory.resolve(strict=True) != directory or (
        not stat.S_ISDIR(directory_status.st_mode)
        or directory_status.st_uid != os.geteuid() or directory_status.st_mode & 0o077
    ):
        raise ValueError("rclone config requires an owner-only ordinary parent directory")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("rclone config must be an owner-only regular file")
        raw = handle.read(MAX_CONFIG_BYTES + 1)
    if len(raw) > MAX_CONFIG_BYTES:
        raise ValueError("rclone config exceeds the supported size")
    settings = ConfigParser(interpolation=None)
    try:
        settings.read_string(raw.decode("utf-8"))
    except (UnicodeError, ConfigError):
        raise ValueError("invalid dedicated rclone config") from None
    if settings.defaults():
        raise ValueError("dedicated rclone config cannot contain DEFAULT settings")
    return path, settings


def _path_components(key):
    if not isinstance(key, str):
        raise ValueError("object key must be a string")
    parts = key.split("/")
    if len(parts) > 12 or not all(COMPONENT.fullmatch(part) and part not in {".", ".."} for part in parts):
        raise ValueError("invalid object key")
    return parts


def _json(raw, label):
    try:
        return json.loads(raw)
    except (ValueError, UnicodeError):
        raise TransportError(f"rclone returned invalid {label} JSON") from None


class RcloneStore:
    """Immutable naming under one trusted writer and an isolated config.

    Drive listing permits duplicate names. Check each component by listing its
    parent and fail on ambiguity. This is not a distributed create-if-absent.
    """

    def __init__(self, config, remote, *, executable="rclone", drive=True, transfer_limit=None, timeout=1800):
        if transfer_limit is not None and (type(transfer_limit) is not int or transfer_limit < 0):
            raise ValueError("transfer limit must be a nonnegative byte count")
        if type(timeout) is not int or not 1 <= timeout <= 86_400:
            raise ValueError("rclone timeout must be in 1..86400 seconds")
        name, delimiter, suffix = remote.partition(":")
        if not delimiter or not REMOTE_NAME.fullmatch(name):
            raise ValueError("invalid rclone remote name")
        self.config, config_data = _read_private_config(config)
        if config_data.sections() != [name]:
            raise ValueError("rclone config must contain only the dedicated remote")
        settings = config_data[name]
        self._local_root = None
        if drive:
            if suffix or settings.get("type") != "drive" or settings.get("scope") != "drive.file":
                raise ValueError("Drive requires a dedicated drive.file remote at its configured root")
            if not FOLDER_ID.fullmatch(settings.get("root_folder_id", "")):
                raise ValueError("Drive requires an explicit root_folder_id")
            if any(key not in DRIVE_OPTIONS and settings[key] for key in settings):
                raise ValueError("dedicated Drive config contains unsupported nonempty settings")
            if not settings.get("token"):
                raise ValueError("dedicated Drive OAuth is not configured")
        else:
            if dict(settings) != {"type": "local"}:
                raise ValueError("test mode requires a local rclone remote")
            directory = Path(suffix)
            if (not directory.is_absolute() or directory == Path("/")
                    or directory.resolve(strict=True) != directory or not directory.is_dir()):
                raise ValueError("local test mode requires an existing ordinary absolute directory")
            self._local_root = directory

        self.remote = remote.rstrip("/")
        self.drive = drive
        self.executable = executable
        self.transfer_limit = transfer_limit
        self.timeout = timeout
        self.counts = {
            "commands": 0, "upload_bytes": 0, "download_bytes": 0, "upload_attempts": 0, "download_attempts": 0
        }
        self._directories = set()

    def _location(self, parts):
        if not parts:
            return self.remote
        separator = "" if self.remote.endswith(":") else "/"
        return self.remote + separator + "/".join(parts)

    def _run(self, arguments, output_limit):
        command = [
            self.executable, "--config", os.fspath(self.config), "--log-level", "ERROR",
            "--contimeout", "15s", "--timeout", "60s", "--retries", "1", "--low-level-retries", "1",
            "--transfers", "1", "--checkers", "1", "--buffer-size", "8M",
        ]
        if self.drive:
            command.extend(("--drive-chunk-size", "8M", "--drive-upload-cutoff", "8M", "--drive-skip-shortcuts"))
        command.extend(arguments)
        environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("RCLONE_")}
        deadline = time.monotonic() + self.timeout
        self.counts["commands"] += 1
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=environment) as process:
            try:
                raw = bytearray()
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            raise TransportError(f"rclone {arguments[0]} timed out")
                        chunk = os.read(process.stdout.fileno(), min(1 << 16, output_limit + 1 - len(raw)))
                        if not chunk:
                            break
                        raw.extend(chunk)
                        if len(raw) > output_limit:
                            raise TransportError(f"rclone {arguments[0]} exceeded its output limit")
                try:
                    status = process.wait(timeout=max(deadline - time.monotonic(), 0))
                except subprocess.TimeoutExpired:
                    raise TransportError(f"rclone {arguments[0]} timed out") from None
                if status:
                    raise TransportError(f"rclone {arguments[0]} failed (exit {status})")
                return bytes(raw)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()

    def _guard_local_path(self, parts):
        if self._local_root is None:
            return
        path = self._local_root
        for position, part in enumerate(parts):
            path /= part
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                return
            expected = stat.S_ISDIR if position < len(parts) - 1 else stat.S_ISREG
            if not expected(mode):
                raise TransportError("unexpected type in local rclone test path")

    def _lookup(self, key):
        parts = _path_components(key)
        self._guard_local_path(parts)
        for position, part in enumerate(parts):
            expects_directory = position < len(parts) - 1
            target = tuple(parts[:position + 1])
            if expects_directory and target in self._directories:
                continue
            location = self._location(parts[:position])
            listing = _json(self._run(("lsjson", location, "--no-modtime", "--no-mimetype"), MAX_LIST_BYTES),
                            "directory")
            if not isinstance(listing, list) or not all(
                isinstance(item, dict) and isinstance(item.get("Name"), str) for item in listing
            ):
                raise TransportError("rclone returned an invalid directory listing")
            matches = [item for item in listing if item["Name"] == part]
            if len(matches) > 1:
                raise TransportError("ambiguous rclone directory component or object name")
            if not matches:
                return None
            info, = matches
            if info.get("IsDir") is not expects_directory:
                raise TransportError("unexpected type at an rclone directory component or object name")
            if expects_directory:
                self._directories.add(target)
                continue
            if type(info.get("Size")) is not int or info["Size"] < 0:
                raise TransportError("invalid size for an rclone object")
            return info
        raise AssertionError("unreachable empty object key")

    def _charge(self, direction, size):
        if self.transfer_limit is not None and (
            self.counts["upload_bytes"] + self.counts["download_bytes"] + size > self.transfer_limit
        ):
            raise TransportError("local transfer budget would be exceeded")
        self.counts[f"{direction}_bytes"] += size
        self.counts[f"{direction}_attempts"] += 1

    def size(self, key):
        info = self._lookup(key)
        return None if info is None else info["Size"]

    def get(self, key, limit):
        if type(limit) is not int or not 0 <= limit <= MAX_PAYLOAD_BYTES:
            raise ValueError("invalid object download limit")
        info = self._lookup(key)
        if info is None:
            raise FileNotFoundError("rclone object is missing")
        size = info["Size"]
        if size > limit:
            raise TransportError("rclone object exceeds the requested size limit")
        self._charge("download", size)
        raw = self._run(("cat", self._location(_path_components(key)), "--count", str(size + 1)), size)
        if len(raw) != size:
            raise TransportError("rclone object has a different size from its listing")
        return raw

    def put(self, key, value):
        if not isinstance(value, bytes) or len(value) > MAX_PAYLOAD_BYTES:
            raise ValueError("invalid object upload payload")
        if self._lookup(key) is not None:
            raise FileExistsError("rclone object already exists")
        parts = _path_components(key)
        creating_directories = bool(parts[:-1]) and tuple(parts[:-1]) not in self._directories
        self._charge("upload", len(value))
        try:
            with tempfile.TemporaryDirectory(prefix="swsc-rclone-") as folder:
                source = Path(folder) / "object"
                source.write_bytes(value)
                self._run(("copyto", os.fspath(source), self._location(parts),
                           "--immutable", "--checksum"), MAX_CONFIG_BYTES)
        finally:
            if creating_directories:
                self._directories.clear()
        if self.size(key) != len(value):
            raise TransportError("published rclone object not found with the expected size")

    def quota(self):
        values = _json(self._run(("about", self.remote, "--json"), MAX_CONFIG_BYTES), "quota")
        if not isinstance(values, dict):
            raise TransportError("rclone returned invalid quota values")
        report = {"total": None, "free": None, "used": None}
        for key in ("total", "free", "used", "trashed", "other", "objects"):
            if key in values and values[key] is not None:
                if type(values[key]) is not int or values[key] < 0:
                    raise TransportError("rclone returned invalid quota values")
                report[key] = values[key]
        report["available"] = report["free"] is not None
        return report
