"""Cycle-by-cycle reference for SWSC store-and-forward transport.

The input and output use the verification fixture wire format. All transitions
are driven by the event, routing, dependency and memory contracts.
"""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field

from .endpoints import Endpoints
from .routing import OPPOSITE, PORTS, Planner


INPUTS = PORTS + ("injection", "response_injection")
RESPONSE_BASE = 2**63
MAX_CYCLE = 2**64 - 1
MAX_COLLECTED_OFFERS = 65_536
MAX_COLLECTED_HOPS = 1_048_576


@dataclass(frozen=True)
class Waiting:
    packet_id: int
    hop: int
    ready_cycle: int


@dataclass(frozen=True)
class Flight:
    waiting: Waiting
    source: int
    destination: int
    input_port: str
    arrival: int
    link_free: int


@dataclass
class Tile:
    inputs: dict = field(default_factory=lambda: {port: deque() for port in INPUTS})
    reception: deque = field(default_factory=deque)
    reserved: dict = field(default_factory=lambda: dict.fromkeys(PORTS, 0))
    outputs_after: dict = field(default_factory=lambda: dict.fromkeys(PORTS, 0))
    ejection_after: int = 0
    pending: tuple | None = None
    service: tuple | None = None


def _checked_cycle(start, delay):
    result = start + delay
    if not 0 <= result <= MAX_CYCLE:
        raise ValueError("cycle addition exceeds u64")
    return result


def _round_robin(inputs, cursor):
    return (inputs[(cursor + offset) % len(inputs)] for offset in range(len(inputs)))


def _counts(states):
    counts = dict.fromkeys(
        ("offered", "admitted", "refused", "pending_admission", "delivered", "dropped", "in_flight"),
        0,
    )
    for state in states:
        counts["offered"] += 1
        status = state["state"]
        if status in ("refused", "pending_admission"):
            counts[status] += 1
        else:
            counts["admitted"] += 1
            counts[status if status in ("delivered", "dropped") else "in_flight"] += 1
    return counts


class Simulation:
    def __init__(self, case, event_sink, verify_each_phase):
        if case["schema_version"] != 1:
            raise ValueError("unsupported verification schema")
        self.case = case
        self.config = case["config"]
        self.profile = case["profile"]
        if self.profile not in ("explicit", "routed", "memory", "hsf"):
            raise ValueError("unknown cycle model profile")
        self.offer_mode = case.get("offer_mode", "collected")
        if self.offer_mode not in ("collected", "stream"):
            raise ValueError("unknown offer mode")
        if self.offer_mode == "stream" and self.profile != "routed":
            raise ValueError("stream transport requires the routed profile")
        self.collected_routes = self.offer_mode == "collected" and self.profile != "explicit"
        offer_count = len(case["offers"])
        if offer_count > 2**24:
            raise ValueError("excessive number of verification offers")
        if self.collected_routes and offer_count > MAX_COLLECTED_OFFERS:
            raise ValueError("collected profile offer count exceeds 65536")
        self.response_slots = case.get("response_slots")
        if self.response_slots is not None and not 1 <= self.response_slots <= 256:
            raise ValueError("response queue slots outside 1..256")

        width, height = self.config["width"], self.config["height"]
        if not (type(width) is int and type(height) is int and 1 <= width <= 64 and 1 <= height <= 64):
            raise ValueError("invalid mesh dimensions")
        if self.profile != "explicit" and width * height > 256:
            raise ValueError("automatic routing geometry exceeds 256 tiles")
        self.horizon = self.config["horizon_cycles"]
        self.ingress_cycles = self.config["ingress_cycles"]
        self.service_cycles = self.config["service_cycles"]
        self.injection_slots = self.config["injection_slots"]
        self.directional_slots = self.config["directional_slots"]
        self.reception_slots = self.config["reception_slots"]
        if not 1 <= self.horizon <= 2**32:
            raise ValueError("horizon outside 1..2^32 cycles")
        if not (0 <= self.ingress_cycles <= 2**32 and 0 <= self.service_cycles <= 2**32):
            raise ValueError("invalid endpoint duration")
        if any(not 1 <= slot <= 256 for slot in (
            self.injection_slots, self.directional_slots, self.reception_slots,
        )):
            raise ValueError("queue capacity outside 1..256")
        local_slots = self.injection_slots + self.reception_slots + 2 + (self.response_slots or 0)
        if width * height * local_slots + len(self.config["links"]) * self.directional_slots > 2**20:
            raise ValueError("aggregate queue capacity exceeds 2^20 slots")

        self.inputs = INPUTS if self.response_slots is not None else INPUTS[:-1]
        mode = "explicit" if self.profile == "explicit" else case["routing"]
        self.planner = Planner(self.config, mode, case.get("failed_tiles", ()))
        self.mesh = self.planner.mesh
        self.tiles = [Tile() for _ in range(self.mesh.size)]
        self.endpoints = Endpoints(case)
        self.link_ready = dict.fromkeys(self.mesh.links, 0)
        self.outputs = [
            tuple((port, links[port]) for port in PORTS if port in links)
            for links in self.mesh.outputs
        ]
        self.routes = {}
        self.arrivals = defaultdict(list)
        self.packets = {}
        self.states = {}
        self.events = []
        self.controls = []
        self.sequence = 0
        self.last_progress = None
        self.event_sink = event_sink
        self.phase_events = (
            {event: set() for event in ("offered", "admitted", "refused", "delivered", "dropped")}
            if verify_each_phase is True else None
        )
        self.audit_resources = verify_each_phase == "resources"
        if verify_each_phase is not True and verify_each_phase is not False and not self.audit_resources:
            raise ValueError("verify_each_phase must be False, True, or 'resources'")


        if mode != "explicit" and self.planner.cyclic_dependencies(self.response_slots is not None):
            raise ValueError("cyclic physical resource dependencies")

        self.offers_by_cycle = self._offer_schedule(case["offers"])
        self.controls_by_cycle = self._control_schedule(case.get("controls", ()))

    def _offer_schedule(self, offers):
        planned_hops = 0
        schedule = defaultdict(list)
        for packet_id, request in enumerate(offers):
            cycle = request["cycle"]
            source = self.endpoints.source_for(packet_id)
            if not 0 <= cycle < self.horizon or not 0 <= source < self.mesh.size:
                raise ValueError(f"invalid offer cycle or source at ID {packet_id}")
            if "replay_of" not in request:
                if not 1 <= request["bytes"] <= 65536 or not 0 <= request["destination"] < self.mesh.size:
                    raise ValueError(f"invalid offer header at ID {packet_id}")
                if self.profile == "explicit":
                    self.mesh.route(source, request["destination"], request["route"])
                response_bytes = request.get("response_bytes")
                if response_bytes is not None and (
                    self.response_slots is None or not 1 <= response_bytes <= 65536
                ):
                    raise ValueError("invalid response configuration")
            if self.collected_routes:
                original = offers[request["replay_of"]] if "replay_of" in request else request
                destination = original["destination"]
                path = self._path({"source": source, "destination": destination})
                planned_hops += max(0, len(path) - 1)
                if original.get("response_bytes") is not None:
                    returned = self._path({"source": destination, "destination": source})
                    planned_hops += max(0, len(returned) - 1)
                if planned_hops > MAX_COLLECTED_HOPS:
                    raise ValueError("collected profile planned hops exceed 1048576")
            schedule[cycle].append((source, packet_id))
        for arrivals in schedule.values():
            arrivals.sort()
        return schedule

    def _control_schedule(self, controls):
        order = {"reset": 0, "restore": 1, "revoke": 2}
        agenda = []
        for control_id, control in enumerate(controls):
            action = control["action"]
            kind = action["type"]
            if kind not in order or not 0 <= control["cycle"] < self.horizon:
                raise ValueError(f"invalid control type or cycle at ID {control_id}")
            target = action.get("tile", -1)
            if kind != "revoke" and not 0 <= target < self.mesh.size:
                raise ValueError("control endpoint outside mesh")
            agenda.append((control["cycle"], order[kind], target, control_id, control))

        schedule = defaultdict(list)
        occupied = set()
        reset_tiles = set()
        last_epoch = self.case.get("hsf", {}).get("initial_epoch", 0)
        for cycle, kind, target, control_id, control in sorted(agenda):
            if (cycle, target) in occupied:
                raise ValueError("ambiguous simultaneous control")
            occupied.add((cycle, target))
            if kind == 0:
                reset_tiles.add(target)
            elif kind == 1:
                if target not in reset_tiles:
                    raise ValueError("restore requires prior reset")
                reset_tiles.remove(target)
            else:
                epoch = control["action"]["epoch"]
                if not last_epoch < epoch <= MAX_CYCLE:
                    raise ValueError("revocation must strictly increase policy epoch")
                last_epoch = epoch
            schedule[cycle].append((control_id, control))
        return schedule

    def _advance_log(self, cycle):
        sequence = self.sequence
        self.sequence = _checked_cycle(sequence, 1)
        self.last_progress = cycle
        return sequence

    def _event(self, cycle, phase, packet_id, event_type, **fields):
        event = {
            "cycle": cycle,
            "phase": phase,
            "packet": packet_id,
            "sequence": self._advance_log(cycle),
            "kind": {"type": event_type, **fields},
        }
        if self.phase_events is not None and event_type in self.phase_events:
            ledger = self.phase_events[event_type]
            if packet_id in ledger:
                raise RuntimeError(f"duplicate {event_type} event for one packet")
            ledger.add(packet_id)
        if self.event_sink is None:
            self.events.append(event)
        else:
            self.event_sink(event)

    def _state(self, packet_id, status, **fields):
        self.states[packet_id] = {"state": status, **fields}

    def _refuse(self, packet_id, cycle, phase, reason):
        self._state(packet_id, "refused", cycle=cycle, reason=reason)
        self._event(cycle, phase, packet_id, "refused", reason=reason)
        self.packets.pop(packet_id, None)

    def _path(self, packet):
        if self.profile == "explicit":
            return self.mesh.route(packet["source"], packet["destination"], packet["route"])
        pair = (packet["source"], packet["destination"])
        if pair not in self.routes:
            self.routes[pair] = self.mesh.route(*pair)
        return self.routes[pair]

    def _arrival_phase(self, cycle):
        arrivals = self.arrivals.pop(cycle, ())
        for flight in sorted(arrivals, key=lambda f: (f.destination, f.source, f.waiting.packet_id)):
            tile = self.tiles[flight.destination]
            queue = tile.inputs[flight.input_port]
            remaining = tile.reserved[flight.input_port] - 1
            if remaining < 0 or len(queue) + remaining + 1 > self.directional_slots:
                raise RuntimeError("arrival lacks a unique reservation or queue capacity")
            tile.reserved[flight.input_port] = remaining
            packet_id = flight.waiting.packet_id
            queue.append(Waiting(packet_id, flight.waiting.hop + 1, _checked_cycle(cycle, 1)))
            self._state(packet_id, "queued", tile=flight.destination, port=flight.input_port)
            edge = {"from": flight.source, "to": flight.destination}
            self._event(cycle, "arrival", packet_id, "arrived", **edge)

    def _respond(self, response, cycle):
        packet_id = response["id"]
        if (
            self.response_slots is None or packet_id in self.states
            or packet_id != RESPONSE_BASE + response["request_id"]
        ):
            raise RuntimeError("response must occupy its distinct configured ID space once")
        source = response["source"]
        path = self._path(response)
        self.packets[packet_id] = {**response, "path": path}
        self.responses[packet_id] = {
            field: response[field] for field in ("id", "request_id", "source", "destination", "bytes")
        }
        self._event(cycle, "destination", packet_id, "offered")
        queue = self.tiles[source].inputs["response_injection"]
        if not path:
            self._refuse(packet_id, cycle, "destination", "no_route")
        elif len(queue) >= self.response_slots:
            self._refuse(packet_id, cycle, "destination", "response_queue_full")
        else:
            queue.append(Waiting(packet_id, 0, _checked_cycle(cycle, 1)))
            self._state(packet_id, "queued", tile=source, port="response_injection")
            self._event(cycle, "destination", packet_id, "admitted", tile=source)

    def _complete(self, packet_id, tile_id, cycle):
        packet = self.packets.pop(packet_id)
        reason, response = self.endpoints.complete(packet, cycle)
        if reason is not None:
            if response is not None:
                raise RuntimeError("failed effect cannot produce a success response")
            self._state(packet_id, "dropped", tile=tile_id, cycle=cycle, reason=reason)
            self._event(cycle, "destination", packet_id, "dropped", tile=tile_id, reason=reason)
        else:
            self._state(packet_id, "delivered", tile=tile_id, cycle=cycle)
            self._event(cycle, "destination", packet_id, "delivered", tile=tile_id)
            if response is not None:
                self._respond(response, cycle)

    def _destination_phase(self, cycle):
        for tile_id, tile in enumerate(self.tiles):
            if tile.service is not None and tile.service[1] == cycle:
                packet_id, _ = tile.service
                tile.service = None
                self._complete(packet_id, tile_id, cycle)
            if len(tile.reception) < self.reception_slots:
                for port in _round_robin(self.inputs, tile.ejection_after):
                    queue = tile.inputs[port]
                    if not queue:
                        continue
                    head = queue[0]
                    if self.packets[head.packet_id]["destination"] != tile_id:
                        continue
                    if port not in PORTS and head.ready_cycle > cycle:
                        continue
                    packet_id = queue.popleft().packet_id
                    tile.ejection_after = (self.inputs.index(port) + 1) % len(self.inputs)
                    tile.reception.append(packet_id)
                    self._state(packet_id, "reception", tile=tile_id)
                    self._event(cycle, "destination", packet_id, "ejected", tile=tile_id)
                    break
            if tile.service is None and tile.reception:
                packet_id = tile.reception.popleft()
                due = _checked_cycle(cycle, self.service_cycles)
                self._state(packet_id, "in_service", tile=tile_id, due_cycle=due)
                self._event(
                    cycle, "destination", packet_id, "service_started",
                    tile=tile_id, completion_cycle=due,
                )
                if due == cycle:
                    self._complete(packet_id, tile_id, cycle)
                else:
                    tile.service = (packet_id, due)

    def _admit(self, packet_id, source, cycle):
        packet = self.packets[packet_id]
        reason = self.endpoints.admit(packet, cycle)
        queue = self.tiles[source].inputs["injection"]
        if reason is None:
            if not packet["path"]:
                reason = "no_route"
            elif len(queue) >= self.injection_slots:
                reason = "injection_full"
        if reason is not None:
            self._refuse(packet_id, cycle, "ingress", reason)
            return
        ready = _checked_cycle(cycle, int(packet["destination"] == source))
        queue.append(Waiting(packet_id, 0, ready))
        self._state(packet_id, "queued", tile=source, port="injection")
        self._event(cycle, "ingress", packet_id, "admitted", tile=source)

    def _ingress_phase(self, cycle):
        for source, tile in enumerate(self.tiles):
            if tile.pending is not None and tile.pending[1] == cycle:
                packet_id, _ = tile.pending
                tile.pending = None
                self._admit(packet_id, source, cycle)
        for source, packet_id in self.offers_by_cycle.get(cycle, ()):
            self._event(cycle, "ingress", packet_id, "offered")
            packet, reason = self.endpoints.offer(packet_id, cycle)
            tile = self.tiles[source]
            if reason is not None:
                self._refuse(packet_id, cycle, "ingress", reason)
                continue
            if packet["id"] != packet_id or packet["source"] != source:
                raise RuntimeError("endpoint altered a trusted packet ID or source")
            self.packets[packet_id] = {**packet, "path": self._path(packet)}
            if not self.ingress_cycles:
                self._admit(packet_id, source, cycle)
            elif tile.pending is not None:
                self._refuse(packet_id, cycle, "ingress", "admission_full")
            else:
                due = _checked_cycle(cycle, self.ingress_cycles)
                tile.pending = (packet_id, due)
                self._state(packet_id, "pending_admission", tile=source, due_cycle=due)
                self._event(cycle, "ingress", packet_id, "pending_admission", tile=source)

    def _arbitration_phase(self, cycle):
        grants = []
        for source, tile in enumerate(self.tiles):
            if not any(tile.inputs.values()):
                continue
            used_inputs = set()
            for output, destination in self.outputs[source]:
                edge = (source, destination)
                if self.link_ready[edge] > cycle:
                    continue
                input_port = OPPOSITE[output]
                remote = self.tiles[destination]
                if len(remote.inputs[input_port]) + remote.reserved[input_port] >= self.directional_slots:
                    continue
                for port in _round_robin(self.inputs, tile.outputs_after[output]):
                    if port in used_inputs or not tile.inputs[port]:
                        continue
                    waiting = tile.inputs[port][0]
                    if waiting.ready_cycle > cycle:
                        continue
                    packet = self.packets[waiting.packet_id]
                    path = packet["path"]
                    if waiting.hop + 1 >= len(path) or path[waiting.hop + 1] != destination:
                        continue
                    link = self.mesh.links[edge]
                    whole, remainder = divmod(packet["bytes"], link.bandwidth)
                    link_free = _checked_cycle(cycle, whole + bool(remainder))
                    arrival = _checked_cycle(link_free, link.latency - 1)
                    flight = Flight(waiting, source, destination, input_port, arrival, link_free)
                    grants.append((output, port, flight))
                    used_inputs.add(port)
                    break

        for output, port, flight in grants:
            sender = self.tiles[flight.source]
            receiver = self.tiles[flight.destination]
            if sender.inputs[port].popleft() != flight.waiting:
                raise RuntimeError("arbitration changed a frozen queue head")
            receiver.reserved[flight.input_port] += 1
            if len(receiver.inputs[flight.input_port]) + receiver.reserved[flight.input_port] > self.directional_slots:
                raise RuntimeError("grants exceed receiving queue capacity")
            sender.outputs_after[output] = (self.inputs.index(port) + 1) % len(self.inputs)
            self.link_ready[(flight.source, flight.destination)] = flight.link_free
            self.arrivals[flight.arrival].append(flight)
            packet_id = flight.waiting.packet_id
            fields = {"from": flight.source, "to": flight.destination, "arrival_cycle": flight.arrival}
            self._state(packet_id, "in_transit", **fields)
            self._event(cycle, "arbitration", packet_id, "granted", **fields)

    def _verify_storage(self, include_terminal_history=True):
        stored = set()

        def register(packet_id, status):
            if packet_id in stored or self.states[packet_id]["state"] != status:
                raise RuntimeError("packet storage and final state disagree")
            stored.add(packet_id)

        reserved = Counter()
        for flights in self.arrivals.values():
            for flight in flights:
                register(flight.waiting.packet_id, "in_transit")
                reserved[(flight.destination, flight.input_port)] += 1

        for tile_id, tile in enumerate(self.tiles):
            for port in PORTS:
                reservations = tile.reserved[port]
                if reservations != reserved[(tile_id, port)]:
                    raise RuntimeError("unmatched directional reservations")
                if len(tile.inputs[port]) + reservations > self.directional_slots:
                    raise RuntimeError("directional resource capacity exceeded")
            if len(tile.inputs["injection"]) > self.injection_slots:
                raise RuntimeError("injection resource capacity exceeded")
            if len(tile.inputs["response_injection"]) > (self.response_slots or 0):
                raise RuntimeError("response resource capacity exceeded")
            if len(tile.reception) > self.reception_slots:
                raise RuntimeError("reception resource capacity exceeded")
            for queue in tile.inputs.values():
                for waiting in queue:
                    register(waiting.packet_id, "queued")
            for packet_id in tile.reception:
                register(packet_id, "reception")
            if tile.pending is not None:
                register(tile.pending[0], "pending_admission")
            if tile.service is not None:
                register(tile.service[0], "in_service")

        if stored != self.packets.keys():
            raise RuntimeError("live packet accounting violated")
        if include_terminal_history:
            nonterminal = {
                packet_id for packet_id, state in self.states.items()
                if state["state"] not in ("delivered", "refused", "dropped")
            }
            if stored != nonterminal:
                raise RuntimeError("live packet states disagree with storage")

    def _verify_phase(self):
        self._verify_storage()
        states = self.states
        expected = {
            "offered": states.keys(),
            "admitted": {
                packet_id for packet_id, state in states.items()
                if state["state"] not in ("pending_admission", "refused")
            },
        }
        for status in ("refused", "delivered", "dropped"):
            expected[status] = {
                packet_id for packet_id, state in states.items() if state["state"] == status
            }
        for event, expected_ids in expected.items():
            if self.phase_events[event] != expected_ids:
                raise RuntimeError(f"phase ledger differs for {event}")
        counts = _counts(states.values())
        if (
            counts["offered"] != counts["admitted"] + counts["refused"] + counts["pending_admission"]
            or counts["admitted"] != counts["delivered"] + counts["dropped"] + counts["in_flight"]
        ):
            raise RuntimeError("phase counts violate conservation")

    def _audit_phase(self):
        if self.phase_events is not None:
            self._verify_phase()
        elif self.audit_resources:
            # Recount actual occupancy and reservations without scanning the
            # already terminal IDs. Terminal conservation is checked at finish.
            self._verify_storage(include_terminal_history=False)

    def run(self):
        self.responses = {}
        phases = (
            self._arrival_phase, self._destination_phase, self._ingress_phase,
            self._arbitration_phase,
        )
        for cycle in range(self.horizon):
            for control_id, control in self.controls_by_cycle.get(cycle, ()):
                self.endpoints.apply_control(control)
                self.controls.append({
                    "control": control,
                    "id": control_id,
                    "sequence": self._advance_log(cycle),
                })
            self._audit_phase()
            for phase in phases:
                phase(cycle)
                self._audit_phase()

        self._verify_storage()
        packets = [self.states[packet_id] for packet_id in range(len(self.case["offers"]))]
        responses = [
            {**response, "state": self.states[packet_id]}
            for packet_id, response in sorted(self.responses.items())
        ]
        request_counts = _counts(packets)
        response_counts = _counts(response["state"] for response in responses)
        engine = {
            "events": self.events,
            "controls": self.controls,
            "packets": packets,
            "counts": {key: value + response_counts[key] for key, value in request_counts.items()},
            "horizon_cycles": self.horizon,
            "last_progress_cycle": self.last_progress,
        }
        if self.profile in ("memory", "hsf"):
            return {
                "engine": engine,
                "commits": self.endpoints.commits,
                "responses": responses,
                "knowledge": self.endpoints.knowledge,
                "request_counts": request_counts,
                "response_counts": response_counts,
            }
        return engine


def run(case, event_sink=None, verify_each_phase=False):
    """Execute all cycles, with optional event streaming and phase audits.

    The 'resources' audit recounts only live storage at each microphase.
    True also reconstructs the complete ID and event ledger.
    """
    return Simulation(case, event_sink, verify_each_phase).run()
