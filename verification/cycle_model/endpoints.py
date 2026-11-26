"""Endpoint state machines derived from the SWSC event and HSF contracts."""

from dataclasses import dataclass, field


MAX_U64 = (1 << 64) - 1
RESPONSE_ID_BASE = 1 << 63
MAX_SEGMENTS = 1 << 20


@dataclass
class Scratchpad:
    owner: int
    capacity: int
    runs: list[tuple[int, int, int]]

    def capture(self, start, end):
        return [
            {"start": max(start, lo), "end": min(end, hi), "value": value}
            for lo, hi, value in self.runs
            if lo < end and start < hi
        ]

    def patched(self, start, end, value):
        fragments = []
        for lo, hi, previous in self.runs:
            if hi <= start or end <= lo:
                fragments.append((lo, hi, previous))
            else:
                if lo < start:
                    fragments.append((lo, start, previous))
                if end < hi:
                    fragments.append((end, hi, previous))
        fragments.append((start, end, value))
        merged = []
        for lo, hi, marker in sorted(fragments):
            if merged and merged[-1][1] == lo and merged[-1][2] == marker:
                merged[-1] = (merged[-1][0], hi, marker)
            else:
                merged.append((lo, hi, marker))
        return merged


@dataclass
class ReplayWindow:
    """Use explicit observed sequence numbers as an independent window oracle."""

    width: int
    highest: int = -1
    recorded: set[int] = field(default_factory=set)
    next_sequence: int = 0

    def issue(self):
        # The advancing counter must have a representable successor.
        if self.next_sequence == MAX_U64:
            return None
        issued = self.next_sequence
        self.next_sequence += 1
        return issued

    def rejection(self, sequence):
        if sequence <= self.highest - self.width:
            return "replay_too_old"
        if sequence in self.recorded:
            return "replay_duplicate"
        return None

    def consume(self, sequence):
        self.highest = max(self.highest, sequence)
        self.recorded = {
            previous for previous in self.recorded
            if previous > self.highest - self.width
        }
        self.recorded.add(sequence)


@dataclass(frozen=True)
class Stamp:
    context: int | None
    provisioned_generation: int
    source: int
    source_generation: int
    destination: int
    destination_generation: int
    sequence: int
    epoch: int


class Endpoints:
    """Own endpoint semantics while the cycle driver owns both timed stages."""

    def __init__(self, case):
        self.profile = case["profile"]
        self.memory = self.profile in ("memory", "hsf")
        self.secure = self.profile == "hsf"
        self.tiles = case["config"]["width"] * case["config"]["height"]
        self.epoch = 0
        self.generations = [0] * self.tiles
        self.closed = set()
        self.stamps = {}
        self.contexts = {}
        self.sessions = {}
        self.rules = {}
        self.objects = {}
        self.live_segments = 0
        self.captured_segments = 0
        self.commits = []
        self.audit = []
        self.response_slots = case.get("response_slots")
        self.requests = self._prepare(case["offers"], case.get("objects", []), case.get("hsf"))
        self.knowledge = (
            [{"status": "unknown"} for _ in self.requests] if self.memory else []
        )

    def _prepare(self, raw_offers, raw_objects, policy):
        for obj in raw_objects:
            key, owner, size, value = (
                obj["id"], obj["owner"], obj["size_bytes"], obj["initial_value"]
            )
            if (
                key in self.objects or not _uint(key) or not _uint(owner)
                or owner >= self.tiles or not _uint(size) or size == 0 or not _uint(value)
            ):
                raise ValueError("invalid scratchpad object")
            self.objects[key] = Scratchpad(owner, size, [(0, size, value)])
        self.live_segments = len(self.objects)
        self._check_segments(self.live_segments, 0)
        if self.secure:
            self._provision(policy)

        requests = []
        for key, raw in enumerate(raw_offers):
            if self.secure and "replay_of" in raw:
                original = raw["replay_of"]
                if (
                    not _uint(original) or original >= key
                    or "replay_of" in requests[original]
                    or raw["cycle"] <= requests[original]["cycle"]
                ):
                    raise ValueError("replay must refer to an earlier original request")
                packet = dict(requests[original], id=key, cycle=raw["cycle"], replay_of=original)
            else:
                packet = dict(raw, id=key)
                if self.secure:
                    ingress = raw.get("ingress")
                    if not _uint(ingress) or ingress not in self.contexts:
                        raise ValueError("unknown trusted ingress context")
                    packet["source"] = self.contexts[ingress]["source"]
                # Internal metadata cannot be introduced with an offer.
                packet.pop("request_id", None)
            if not _uint(packet["source"]) or packet["source"] >= self.tiles:
                raise ValueError("invalid source endpoint")
            if not _uint(packet["destination"]) or packet["destination"] >= self.tiles:
                raise ValueError("invalid destination endpoint")
            if self.memory:
                self._check_operation(packet["operation"])
                reply_size = packet.get("response_bytes")
                if reply_size is not None and (
                    self.response_slots is None or not _uint(reply_size) or not 1 <= reply_size <= 65_536
                ):
                    raise ValueError("invalid response size or responses disabled")
            requests.append(packet)
        return requests

    @staticmethod
    def _check_operation(operation):
        if any(not _uint(operation[field]) for field in ("object", "offset", "size")):
            raise ValueError("memory operation field outside u64")
        command = operation["command"]
        if command["type"] not in ("read", "write") or (
            command["type"] == "write" and not _uint(command.get("value"))
        ):
            raise ValueError("invalid memory operation command")

    def _provision(self, policy):
        if not isinstance(policy, dict):
            raise ValueError("HSF profile requires policy")
        self.epoch = policy["initial_epoch"]
        width = policy["replay_window"]
        per_destination = policy["contexts_per_destination"]
        if (
            not _uint(self.epoch) or not _uint(width) or not 1 <= width <= 1024
            or not _uint(per_destination) or not 1 <= per_destination <= 256
            or self.tiles * width * per_destination > 1 << 26
        ):
            raise ValueError("invalid HSF epoch or replay capacity")
        if len(policy["rules"]) > 1 << 16:
            raise ValueError("too many HSF rules")
        domains = set()
        used = [0] * self.tiles
        for context in policy["contexts"]:
            key, source, domain, generation = (
                context["id"], context["source"], context["domain"], context["generation"]
            )
            if (
                any(not _uint(item) for item in (key, source, domain, generation))
                or key in self.contexts or source >= self.tiles or not context["destinations"]
            ):
                raise ValueError("invalid or duplicate HSF context")
            self.contexts[key] = context
            domains.add(domain)
            for destination in context["destinations"]:
                session = (key, destination)
                if (
                    not _uint(destination) or destination >= self.tiles
                    or session in self.sessions or used[destination] >= per_destination
                ):
                    raise ValueError("invalid or duplicate HSF context destination")
                self.sessions[session] = ReplayWindow(width)
                used[destination] += 1
        for rule in policy["rules"]:
            domain, obj, operation = rule["domain"], rule["object"], rule["operation"]
            lo, hi, begin, end = (
                rule["start_byte"], rule["end_byte"], rule["start_epoch"], rule["end_epoch"]
            )
            if (
                any(not _uint(item) for item in (domain, obj, lo, hi, begin, end))
                or domain not in domains or obj not in self.objects
                or operation not in ("read", "write")
                or not lo < hi <= self.objects[obj].capacity or not begin < end
            ):
                raise ValueError("invalid HSF policy rule")
            scope = (domain, obj, operation)
            window = (lo, hi, begin, end)
            intervals = self.rules.setdefault(scope, set())
            if window in intervals:
                raise ValueError("duplicate HSF policy rule")
            intervals.add(window)

    def source_for(self, packet_id):
        return self.requests[packet_id]["source"]

    def offer(self, packet_id, cycle):
        packet = dict(self.requests[packet_id])
        packet.pop("stamp", None)
        source, destination = packet["source"], packet["destination"]
        reason = None
        if source in self.closed or destination in self.closed:
            reason = "closed"
        elif self.secure and "replay_of" in packet:
            stamp = self.stamps.get(packet["replay_of"])
            if stamp is None:
                reason = "replay_unavailable"
            else:
                packet["stamp"] = stamp
        else:
            context = packet["ingress"] if self.secure else None
            generation = self.contexts[context]["generation"] if self.secure else 0
            sequence = 0
            if self.secure:
                session = self.sessions.get((context, destination))
                sequence = session.issue() if session is not None else None
            if sequence is None:
                reason = "policy_denied"
            else:
                packet["stamp"] = Stamp(
                    context, generation, source, self.generations[source],
                    destination, self.generations[destination], sequence, self.epoch,
                )
                self.stamps[packet_id] = packet["stamp"]
        if reason is not None:
            self._audit(packet, cycle, "offer", reason)
        return packet, reason

    def _stale(self, packet):
        stamp = packet["stamp"]
        if (
            stamp.source_generation != self.generations[stamp.source]
            or stamp.destination_generation != self.generations[stamp.destination]
        ):
            return "stale_session"
        if stamp.source in self.closed or stamp.destination in self.closed:
            return "closed"
        if stamp.epoch != self.epoch:
            return "stale_epoch"
        return None

    def _allowed(self, packet):
        stamp = packet["stamp"]
        operation = packet["operation"]
        context = self.contexts[stamp.context]
        if (
            stamp.provisioned_generation != context["generation"]
            or stamp.source != context["source"]
        ):
            return False
        scope = (context["domain"], operation["object"], operation["command"]["type"])
        start = operation["offset"]
        end = start + operation["size"]
        return any(
            lo <= start and end <= hi and began <= self.epoch < until
            for lo, hi, began, until in self.rules.get(scope, ())
        )

    def admit(self, packet, cycle):
        reason = self._stale(packet)
        if reason is None and self.memory:
            reason = self._memory_rejection(packet)
            if reason is None and self.secure and not self._allowed(packet):
                reason = "policy_denied"
        self._audit(packet, cycle, "admission", reason)
        return reason

    def _memory_rejection(self, packet):
        operation = packet["operation"]
        scratchpad = self.objects.get(operation["object"])
        if scratchpad is None:
            return "memory_object"
        if scratchpad.owner != packet["destination"]:
            return "wrong_memory_owner"
        offset, size = operation["offset"], operation["size"]
        if size == 0 or offset > scratchpad.capacity or size > scratchpad.capacity - offset:
            return "memory_bounds"
        return None

    def complete(self, packet, cycle):
        response = "request_id" in packet
        reason = self._stale(packet)
        if reason is None and self.secure and not self._allowed(packet):
            reason = "policy_denied"
        session = None
        if reason is None and self.secure and not response:
            stamp = packet["stamp"]
            session = self.sessions[(stamp.context, stamp.destination)]
            reason = session.rejection(stamp.sequence)
        if reason is not None:
            self._audit(packet, cycle, "completion", reason)
            return reason, None
        if not self.memory:
            return None, None
        if response:
            self.knowledge[packet["request_id"]] = {
                "status": "confirmed", "response_id": packet["id"], "cycle": cycle,
            }
            self._audit(packet, cycle, "confirmation", None)
            return None, None

        self._commit(packet, cycle)
        if session is not None:
            session.consume(packet["stamp"].sequence)
        self._audit(packet, cycle, "commit", None)
        if packet.get("response_bytes") is None:
            return None, None
        return None, {
            "id": RESPONSE_ID_BASE + packet["id"],
            "request_id": packet["id"],
            "source": packet["destination"],
            "destination": packet["source"],
            "bytes": packet["response_bytes"],
            "operation": packet["operation"],
            "stamp": packet["stamp"],
        }

    def _commit(self, packet, cycle):
        operation = packet["operation"]
        scratchpad = self.objects[operation["object"]]
        start = operation["offset"]
        end = start + operation["size"]
        command = operation["command"]
        if command["type"] == "read":
            segments = scratchpad.capture(start, end)
            captured = self.captured_segments + len(segments)
            self._check_segments(self.live_segments, captured)
            self.captured_segments = captured
            effect = {"type": "read", "segments": segments}
        else:
            value = command["value"]
            replacement = scratchpad.patched(start, end, value)
            live = self.live_segments - len(scratchpad.runs) + len(replacement)
            self._check_segments(live, self.captured_segments)
            self.live_segments = live
            scratchpad.runs = replacement
            effect = {"type": "write", "value": value}
        self.commits.append({
            "request_id": packet["id"], "cycle": cycle, "tile": packet["destination"],
            "operation": operation, "effect": effect,
        })

    @staticmethod
    def _check_segments(live, captured):
        if live + captured > MAX_SEGMENTS:
            raise ValueError("symbolic memory segment budget exceeded")

    def apply_control(self, control):
        action = control["action"]
        kind = action["type"]
        if kind == "revoke":
            next_epoch = action["epoch"]
            if not _uint(next_epoch) or next_epoch <= self.epoch:
                raise ValueError("policy epoch must strictly increase")
            self.epoch = next_epoch
        elif kind == "reset":
            tile = action["tile"]
            self.closed.add(tile)
            if self.generations[tile] == MAX_U64:
                raise ValueError("endpoint generation exhausted")
            self.generations[tile] += 1
            for (context, destination), previous in self.sessions.items():
                if tile == destination or tile == self.contexts[context]["source"]:
                    self.sessions[(context, destination)] = ReplayWindow(previous.width)
        elif kind == "restore":
            tile = action["tile"]
            if tile not in self.closed:
                raise ValueError("restore requires earlier reset")
            self.closed.remove(tile)
        else:
            raise ValueError("unsupported endpoint control")

    def _audit(self, packet, cycle, phase, reason):
        if self.secure:
            stamp = packet.get("stamp")
            context = stamp.context if stamp is not None else packet.get("ingress")
            self.audit.append({
                "cycle": cycle, "packet": packet["id"], "phase": phase,
                "source": packet["source"], "context": context, "epoch": self.epoch,
                "operation": packet["operation"]["command"]["type"],
                "reason": reason,
            })


def _uint(value):
    return type(value) is int and 0 <= value <= MAX_U64
