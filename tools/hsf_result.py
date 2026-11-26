"""Validate a pinned HSF NDJSON v2 artifact and summarize it for checkpointing."""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

MAX_LINE = 128 << 20
MAX_OFFERS = 1 << 24
MAX_SEGMENTS = 1 << 20
U64_LIMIT = 1 << 64
RESPONSE_BASE = 1 << 63
LABELS = ("offered", "admitted", "refused", "pending_admission", "delivered", "dropped", "in_flight")
FINAL = {"delivered", "refused", "dropped"}
PORTS = {"north", "east", "south", "west"}
PHASES = {"control": 0, "arrival": 1, "destination": 2, "ingress": 3, "arbitration": 4}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def object_fields(value, *fields):
    require(isinstance(value, dict) and set(value) == set(fields), f"invalid fields: {' '.join(fields)}")
    return value


def unsigned(value, name):
    require(type(value) is int and 0 <= value < U64_LIMIT, f"invalid {name}")
    return value


def number(row, field):
    return unsigned(row.get(field), field)


def reason(row):
    value = row.get("reason")
    require(isinstance(value, str) and value, "invalid terminal reason")
    return value


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate HSF result field: {key}")
        obj[key] = value
    return obj


def counts_verified(row, expected, label):
    object_fields(row, *LABELS)
    require(all(number(row, key) == expected[key] for key in LABELS), f"{label} counters disagree with records")
    require(
        row["offered"] == row["admitted"] + row["refused"] + row["pending_admission"]
        and row["admitted"] == row["delivered"] + row["dropped"] + row["in_flight"],
        f"{label} counters violate conservation",
    )


def control_cycle(payload):
    payload = object_fields(payload, "cycle", "action")
    action = payload["action"]
    require(isinstance(action, dict), "invalid HSF control action")
    tag = action.get("type")
    require(tag in ("reset", "restore", "revoke"), "unknown HSF control action")
    field = "epoch" if tag == "revoke" else "tile"
    number(object_fields(action, "type", field), field)
    return number(payload, "cycle")


@dataclass(slots=True)
class Active:
    snapshot: dict
    source: int | None = None
    destination: int | None = None
    arrival_port_unknown: bool = False


class Ledger:
    def __init__(self, offer_limit, expected_horizon, expected_controls):
        self.offer_limit = offer_limit
        self.expected_horizon = expected_horizon
        self.expected_controls = expected_controls
        self.request_counts = dict.fromkeys(LABELS, 0)
        self.response_counts = dict.fromkeys(LABELS, 0)
        self.active = {}
        self.terminal_count = 0
        self.control_ids = set()
        self.sequence = 0
        self.last = None
        self.last_delivered_request = None
        self.expected_next = None
        self.commit_count = 0
        self.confirmation_count = 0
        self.observed_peak = 0
        self.censored = None
        self.first_pending_due = U64_LIMIT

    def chronology(self, row, cycle, phase):
        require(self.censored is None, "event or control after horizon states")
        require(number(row, "sequence") == self.sequence, "invalid global event/control sequence")
        key = cycle, PHASES[phase]
        require(self.last is None or self.last <= key, "nonmonotonic cycle or phase")
        self.last = key
        self.sequence += 1

    def accept(self, row):
        tag = row.get("record")
        previous_request, self.last_delivered_request = self.last_delivered_request, None
        expected, self.expected_next = self.expected_next, None
        if expected is not None:
            require(tag == expected[0], f"expected {expected[0]} after preceding HSF record")
        if tag == "event":
            self.event(row, expected)
        elif tag == "terminal":
            self.terminal(row, expected)
        elif tag == "response":
            self.response(row, previous_request)
        elif tag == "control":
            self.control(row)
        elif tag == "commit":
            self.commit(row)
        elif tag == "confirmation":
            self.confirmation(row)
        else:
            raise ValueError("unexpected HSF result record")

    def event(self, row, expected):
        event = object_fields(object_fields(row, "record", "event")["event"],
                              "cycle", "phase", "packet", "sequence", "kind")
        cycle = number(event, "cycle")
        packet = number(event, "packet")
        phase = event["phase"]
        require(isinstance(phase, str) and phase in PHASES and phase != "control", "invalid packet event phase")
        self.chronology(event, cycle, phase)
        kind = event["kind"]
        require(isinstance(kind, dict), "invalid packet event")
        action = kind.get("type")
        require(isinstance(action, str), "invalid packet event type")
        reply = packet >= RESPONSE_BASE
        counts = self.response_counts if reply else self.request_counts
        expected_event = ("event", action, packet, cycle)
        if expected is not None:
            require(expected == expected_event, "event disagrees with its commit, confirmation or response descriptor")
        if action == "offered":
            object_fields(kind, "type")
            require(phase == ("destination" if reply else "ingress"), "offered event in wrong phase")
            if reply:
                require(expected == expected_event and packet in self.active, "response offered without descriptor")
            else:
                require(packet == counts["offered"] < self.offer_limit, "nonconsecutive request ID")
                self.active[packet] = Active({"state": "offered"})
            counts["offered"] += 1
            self.observed_peak = max(self.observed_peak, len(self.active))
            return

        active = self.active.get(packet)
        require(active is not None, "event references packet without active offer")
        before = active.snapshot["state"]
        if action == "pending_admission":
            object_fields(kind, "type", "tile")
            require(not reply and before == "offered" and phase == "ingress", "invalid pending admission")
            active.snapshot = {"state": "pending_admission", "tile": number(kind, "tile")}
        elif action == "admitted":
            object_fields(kind, "type", "tile")
            tile = number(kind, "tile")
            require(before in {"offered", "pending_admission"} and phase == ("destination" if reply else "ingress"),
                    "invalid admission")
            require(active.snapshot.get("tile", tile) == tile and active.source in (None, tile), "admission tile mismatch")
            active.source = tile
            active.snapshot = {"state": "queued", "tile": tile, "port": "response_injection" if reply else "injection"}
            counts["admitted"] += 1
        elif action == "granted":
            object_fields(kind, "type", "from", "to", "arrival_cycle")
            source, destination, due = (number(kind, field) for field in ("from", "to", "arrival_cycle"))
            require(before == "queued" and phase == "arbitration" and active.snapshot["tile"] == source
                    and due > cycle, "invalid grant")
            active.snapshot = {"state": "in_transit", "from": source, "to": destination, "arrival_cycle": due}
            active.arrival_port_unknown = False
        elif action == "arrived":
            object_fields(kind, "type", "from", "to")
            source, destination = (number(kind, field) for field in ("from", "to"))
            require(phase == "arrival" and active.snapshot == {
                "state": "in_transit", "from": source, "to": destination, "arrival_cycle": cycle,
            }, "arrival disagrees with reservation")
            active.snapshot = {"state": "queued", "tile": destination}
            active.arrival_port_unknown = True
        elif action == "ejected":
            object_fields(kind, "type", "tile")
            tile = number(kind, "tile")
            require(before == "queued" and phase == "destination" and active.snapshot["tile"] == tile
                    and active.destination in (None, tile), "invalid ejection")
            active.snapshot = {"state": "reception", "tile": tile}
            active.arrival_port_unknown = False
        elif action == "service_started":
            object_fields(kind, "type", "tile", "completion_cycle")
            tile, due = (number(kind, field) for field in ("tile", "completion_cycle"))
            require(phase == "destination" and active.snapshot == {"state": "reception", "tile": tile}
                    and due >= cycle, "invalid service start")
            active.snapshot = {"state": "in_service", "tile": tile, "due_cycle": due}
        elif action in FINAL:
            if action == "refused":
                object_fields(kind, "type", "reason")
                require(before in {"offered", "pending_admission"} and phase == ("destination" if reply else "ingress"),
                        "refusal after admission or in wrong phase")
                active.snapshot = {"state": action, "cycle": cycle, "reason": reason(kind)}
            else:
                fields = ("type", "tile", "reason") if action == "dropped" else ("type", "tile")
                object_fields(kind, *fields)
                tile = number(kind, "tile")
                require(phase == "destination" and active.snapshot == {
                    "state": "in_service", "tile": tile, "due_cycle": cycle,
                }, "terminal event disagrees with service state")
                if action == "delivered":
                    require(expected == expected_event, "delivery lacks commit or confirmation")
                active.snapshot = {"state": action, "cycle": cycle, "tile": tile}
                if action == "dropped":
                    active.snapshot["reason"] = reason(kind)
            self.expected_next = ("terminal", packet)
        else:
            raise ValueError("unknown HSF packet event")

    def terminal(self, row, expected):
        packet = number(object_fields(row, "record", "packet", "state"), "packet")
        active = self.active.pop(packet, None)
        require(active is not None, "terminal lacks active offer or repeats the packet ID")
        target = dict(active.snapshot)
        tag = target["state"]
        snapshot = row["state"]
        require(isinstance(snapshot, dict), "invalid terminal snapshot")
        reply = packet >= RESPONSE_BASE
        counts = self.response_counts if reply else self.request_counts
        if tag in FINAL:
            require(expected == ("terminal", packet), "terminal does not follow its final event")
            counts[tag] += 1
            if tag == "delivered" and not reply:
                self.last_delivered_request = packet, target["cycle"], target["tile"], active.source
        else:
            require(expected is None and tag != "offered", "invalid censored terminal")
            require(self.censored is None or self.censored < packet, "censored IDs must ascend")
            self.censored = packet
            if active.arrival_port_unknown:
                port = snapshot.get("port")
                require(isinstance(port, str) and port in PORTS, "invalid input port on censored arrival")
                target["port"] = port
            if tag == "pending_admission":
                target["due_cycle"] = number(snapshot, "due_cycle")
                counts[tag] += 1
            else:
                counts["in_flight"] += 1
            due = target.get("due_cycle", target.get("arrival_cycle", U64_LIMIT))
            self.first_pending_due = min(self.first_pending_due, due)
        object_fields(snapshot, *target)
        require(all(type(snapshot[key]) is type(value) and snapshot[key] == value
                    for key, value in target.items()), "terminal snapshot disagrees with observed transitions")
        self.terminal_count += 1

    def control(self, row):
        control = object_fields(object_fields(row, "record", "control")["control"],
                                "control", "id", "sequence")
        payload = control["control"]
        cycle = control_cycle(payload)
        cid = number(control, "id")
        require(cid not in self.control_ids, "duplicate HSF control ID")
        if self.expected_controls is not None:
            require(cid < len(self.expected_controls) and payload == self.expected_controls[cid],
                    "HSF control does not match pinned payload for ID")
        self.control_ids.add(cid)
        self.chronology(control, cycle, "control")

    def commit(self, row):
        commit = object_fields(object_fields(row, "record", "commit")["commit"],
                               "request_id", "cycle", "tile", "operation", "effect")
        request = number(commit, "request_id")
        cycle, tile = number(commit, "cycle"), number(commit, "tile")
        active = self.active.get(request)
        require(request < RESPONSE_BASE and active is not None
                and active.snapshot == {"state": "in_service", "tile": tile, "due_cycle": cycle},
                "commit is not for an admitted request completing service")
        validate_effect(commit)
        self.commit_count += 1
        self.expected_next = ("event", "delivered", request, cycle)

    def confirmation(self, row):
        object_fields(row, "record", "request_id", "cycle")
        request, cycle = number(row, "request_id"), number(row, "cycle")
        active = self.active.get(RESPONSE_BASE + request)
        require(request < self.offer_limit and active is not None and active.snapshot == {
            "state": "in_service", "tile": active.destination, "due_cycle": cycle,
        }, "confirmation is not for a valid response completing service")
        self.confirmation_count += 1
        self.expected_next = ("event", "delivered", RESPONSE_BASE + request, cycle)

    def response(self, row, previous_request):
        object_fields(row, "record", "request_id", "packet", "offer")
        request, packet = number(row, "request_id"), number(row, "packet")
        offer = object_fields(row["offer"], "cycle", "source", "destination", "bytes")
        cycle, source, destination = (number(offer, field) for field in ("cycle", "source", "destination"))
        require(request < self.offer_limit and packet == RESPONSE_BASE + request
                and previous_request == (request, cycle, source, destination)
                and 0 < number(offer, "bytes") <= 65_536,
                "response descriptor does not match the delivered request")
        self.active[packet] = Active({"state": "offered"}, source, destination)
        self.expected_next = ("event", "offered", packet, cycle)

    def finish(self, footer):
        object_fields(footer, "record", "counts", "request_counts", "response_counts",
                      "event_count", "terminal_count", "last_progress_cycle", "horizon_cycles", "peak_active_packets")
        require(not self.active and self.expected_next is None
                and self.request_counts["offered"] == self.offer_limit, "missing offers, terminals or correlated records")
        require(not self.control_ids or max(self.control_ids) + 1 == len(self.control_ids), "nondense HSF control IDs")
        if self.expected_controls is not None:
            require(len(self.control_ids) == len(self.expected_controls), "missing pinned HSF controls")
        require(number(footer, "event_count") == self.sequence
                and number(footer, "terminal_count") == self.terminal_count, "footer record counts disagree")
        require(self.commit_count == self.request_counts["delivered"]
                and self.confirmation_count == self.response_counts["delivered"], "delivery correlation count disagreement")
        horizon = number(footer, "horizon_cycles")
        if self.expected_horizon is not None:
            require(horizon == self.expected_horizon, "HSF footer horizon does not match pinned horizon")
        last = self.last[0] if self.last is not None else None
        require(0 < horizon <= 1 << 32 and (last is None or last < horizon) and self.first_pending_due >= horizon,
                "events or censored states disagree with exclusive horizon")
        observed_last = footer["last_progress_cycle"]
        require(type(observed_last) is type(last) and observed_last == last, "footer last progress disagrees with records")
        total = {label: self.request_counts[label] + self.response_counts[label] for label in LABELS}
        require(number(footer, "peak_active_packets") >= self.observed_peak
                and footer["peak_active_packets"] <= total["offered"], "invalid active packet peak")
        counts_verified(footer["counts"], total, "aggregate")
        counts_verified(footer["request_counts"], self.request_counts, "request")
        counts_verified(footer["response_counts"], self.response_counts, "response")
        return {key: value for key, value in footer.items() if key != "record"} | {
            "control_count": len(self.control_ids),
            "commit_count": self.commit_count,
            "confirmation_count": self.confirmation_count,
        }


def validate_effect(commit):
    operation = object_fields(commit["operation"], "object", "offset", "size", "command")
    number(operation, "object")
    offset, size = number(operation, "offset"), number(operation, "size")
    end = offset + size
    require(size and end < U64_LIMIT, "invalid committed byte interval")
    command, effect = operation["command"], commit["effect"]
    require(isinstance(command, dict) and isinstance(effect, dict), "invalid commit payload")
    opcode = command.get("type")
    require(opcode == effect.get("type") and opcode in ("read", "write"), "invalid commit operation/effect")
    if opcode == "write":
        object_fields(command, "type", "value")
        object_fields(effect, "type", "value")
        require(number(command, "value") == number(effect, "value"), "write effect disagrees with command")
        return
    object_fields(command, "type")
    segments = object_fields(effect, "type", "segments")["segments"]
    require(isinstance(segments, list) and 0 < len(segments) <= MAX_SEGMENTS, "invalid read snapshot")
    for segment in segments:
        object_fields(segment, "start", "end", "value")
        start, stop = number(segment, "start"), number(segment, "end")
        number(segment, "value")
        require(start == offset and start < stop <= end, "read snapshot does not preserve requested byte interval")
        offset = stop
    require(offset == end, "incomplete read snapshot")


def stream_summary(path, header, expected_offers, *, expected_horizon=None, expected_controls=None):
    """Read a complete HSF result and check optional horizon and control pins."""
    require(type(expected_offers) is int and 0 <= expected_offers <= MAX_OFFERS, "invalid expected offer count")
    if expected_horizon is not None:
        require(type(expected_horizon) is int and 0 < expected_horizon <= 1 << 32, "invalid pinned HSF horizon")
    if expected_controls is not None:
        require(isinstance(expected_controls, list), "pinned HSF controls must be a list")
        for control in expected_controls:
            control_cycle(control)
    require(isinstance(header, dict) and type(header.get("schema_version")) is int
            and header["schema_version"] == 2, "expected pinned HSF schema version 2")
    pins = {"commit": 40, "scenario_sha256": 64, "policy_sha256": 64, "trace_sha256": 64}
    for key, length in pins.items():
        value = header.get(key)
        require(isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{length}}}", value), f"missing or invalid pinned {key}")
    path = Path(path)
    digest, total_bytes = hashlib.sha256(), 0
    ledger = Ledger(expected_offers, expected_horizon, expected_controls)
    with path.open("rb") as source:
        initial = os.fstat(source.fileno())

        def read():
            nonlocal total_bytes
            line = source.readline(MAX_LINE + 1)
            if not line:
                return None
            require(len(line) <= MAX_LINE and line.endswith(b"\n"), "overlong or unterminated HSF result record")
            digest.update(line)
            total_bytes += len(line)
            row = json.loads(line, object_pairs_hook=unique_fields)
            require(isinstance(row, dict), "HSF result record must be an object")
            return row

        first = object_fields(read(), "record", "schema_version", *pins)
        require(first["record"] == "header" and type(first["schema_version"]) is int
                and all(first.get(key) == value for key, value in header.items()),
                "HSF header does not match the pinned execution")
        footer = None
        while (row := read()) is not None:
            if row.get("record") == "footer":
                footer = row
                require(read() is None, "HSF result record after footer")
                break
            ledger.accept(row)
        require(footer is not None, "missing HSF result footer")
        final = os.fstat(source.fileno())
        fingerprint = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        require(fingerprint(initial) == fingerprint(final) == fingerprint(path.stat())
                and final.st_size == total_bytes, "HSF result changed while verifying checkpoint")
    return {"sha256": digest.hexdigest(), "bytes": total_bytes, **ledger.finish(footer)}
