"""Recompute wire digests and scientific observations from a verified result.

This reader adds no model or substitute oracle. Window and header parameters
come from the frozen fixture. It hashes the original bytes and retains compact
input indices, currently active response envelopes, and latency histograms.
"""

import hashlib
import json
from array import array
from collections import Counter
from pathlib import Path

import campaign
import hsf_result


COUNTS = hsf_result.LABELS
FINISHED = {"refused", "delivered", "dropped"}
FLIGHT = {"queued", "in_transit", "reception", "in_service"}
TERMINAL = FINISHED | FLIGHT | {"pending_admission"}
U32 = 1 << 32


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _number(value, name, upper=None):
    _require(
        type(value) is int and value >= 0 and (upper is None or value < upper),
        f"invalid {name}",
    )
    return value


def _raw_rows(source, limit):
    while raw := source.readline(limit + 1):
        _require(len(raw) <= limit and raw.endswith(b"\n"), "overlong or unterminated NDJSON row")
        value = json.loads(raw)
        _require(isinstance(value, dict), "NDJSON row must be an object")
        yield raw, value


def _read_trace(trace, schema, horizon, offered, trace_pin, header_bytes):
    cycles = array("I")
    payloads = array("I")
    source_kinds = bytearray()
    digest = hashlib.sha256()
    _require(cycles.itemsize >= 4, "Python platform cannot represent input cycles in array('I')")
    with trace.open("rb") as source:
        rows = _raw_rows(source, 1024)
        initial = next(rows, None)
        _require(
            initial is not None and initial[1] == {"record": "header", "schema_version": schema},
            "trace header does not match the result schema",
        )
        digest.update(initial[0])
        previous_cycle = None
        for raw, row in rows:
            digest.update(raw)
            attempt = len(cycles)
            _require(attempt < offered, "trace contains more offers than pinned")
            _require(_number(row.get("id"), "offer ID") == attempt, "trace offer IDs are not dense")
            cycle = _number(row.get("cycle"), "offer cycle", horizon)
            _require(previous_cycle is None or previous_cycle <= cycle, "trace cycles are out of order")
            previous_cycle = cycle
            replay = "replay_of" in row
            if replay:
                _require(schema == 2, "replay requires an HSF trace")
                _require(set(row) == {"cycle", "id", "replay_of"}, "invalid replay envelope")
                original = _number(row["replay_of"], "replay original ID", attempt)
                _require(source_kinds[original] and cycles[original] < cycle, "replay must follow an earlier original")
                payload = payloads[original]
            else:
                size = _number(row.get("bytes"), "serialized offer bytes", 65537)
                _require(size > 0 and size >= header_bytes, "serialized offer smaller than its header")
                payload = size - header_bytes
            cycles.append(cycle)
            payloads.append(payload)
            if schema == 2:
                source_kinds.append(not replay)
    _require(len(cycles) == offered, "trace offer count does not match the pinned execution")
    _require(digest.hexdigest() == trace_pin, "trace SHA-256 does not match the result pin")
    return cycles, payloads


class Latencies:
    """Exact nearest-rank percentiles from counts of distinct cycle durations."""

    def __init__(self):
        self.histogram = Counter()
        self.samples = 0

    def add(self, cycles):
        self.histogram[cycles] += 1
        self.samples += 1

    def summary(self):
        percentiles = {"p50": None, "p95": None, "p99": None}
        if self.samples:
            ranks = iter((key, (p * self.samples + 99) // 100) for key, p in (
                ("p50", 50), ("p95", 95), ("p99", 99),
            ))
            next_rank = next(ranks)
            cumulative = 0
            for duration, count in sorted(self.histogram.items()):
                cumulative += count
                while next_rank is not None and cumulative >= next_rank[1]:
                    percentiles[next_rank[0]] = duration
                    next_rank = next(ranks, None)
                if next_rank is None:
                    break
        return {"samples": self.samples, **percentiles}


def _ratio(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator} if denominator else None


class PacketObservations:
    def __init__(self):
        self.counts = dict.fromkeys(COUNTS, 0)
        self.refused_reasons = Counter()
        self.drop_reasons = Counter()
        self.censored = Counter()
        self.latency = Latencies()
        self.delivered_payload_bytes = 0

    def add(self, state, status, latency, payload):
        counts = self.counts
        counts["offered"] += 1
        if status in FLIGHT:
            counts["admitted"] += 1
            counts["in_flight"] += 1
            self.censored[status] += 1
        else:
            counts[status] += 1
            if status == "pending_admission":
                self.censored[status] += 1
            elif status == "refused":
                self.refused_reasons[_reason(state)] += 1
            else:
                counts["admitted"] += 1
                if status == "delivered":
                    self.latency.add(latency)
                    self.delivered_payload_bytes += payload
                else:
                    self.drop_reasons[_reason(state)] += 1

    def summary(self):
        counts = self.counts
        return {
            "counts": counts,
            "delivery_per_offer": _ratio(counts["delivered"], counts["offered"]),
            "delivery_per_admission": _ratio(counts["delivered"], counts["admitted"]),
            "latency_cycles": self.latency.summary(),
            "delivered_payload_bytes": self.delivered_payload_bytes,
            "delivered_payload_bytes_per_offer": _ratio(
                self.delivered_payload_bytes, counts["offered"],
            ),
            "censored": {"count": sum(self.censored.values()), "by_state": dict(self.censored)},
            "refusal_reasons": dict(self.refused_reasons),
            "drop_reasons": dict(self.drop_reasons),
        }


def _reason(state):
    reason = state.get("reason")
    _require(isinstance(reason, str) and bool(reason), "terminal state needs a reason")
    return reason


class ObservedScope:
    def __init__(self, schema):
        self.requests = PacketObservations()
        self.responses = PacketObservations() if schema == 2 else None
        self.confirmations = Latencies() if schema == 2 else None

    def summary(self):
        result = {
            "requests": self.requests.summary(),
            "responses": None,
            "confirmations": None,
        }
        if self.responses is not None:
            result["responses"] = self.responses.summary()
            confirmations = self.confirmations.samples
            commits = self.requests.counts["delivered"]
            _require(confirmations <= commits, "more confirmations than observed commits")
            result["confirmations"] = {
                "count": confirmations,
                "latency_from_request_offer_cycles": self.confirmations.summary(),
                "per_commit": _ratio(confirmations, commits),
                "commits_without_confirmation": commits - confirmations,
            }
        return result


class ResultObservations:
    def __init__(self, schema, cycles, payloads, horizon, measurement, header_bytes):
        self.schema = schema
        self.cycles = cycles
        self.payloads = payloads
        self.horizon = horizon
        self.measurement = measurement
        self.header_bytes = header_bytes
        self.all_packets = ObservedScope(schema)
        self.cohort = ObservedScope(schema) if measurement else None
        self.hashes = {
            tag: hashlib.sha256()
            for tag in ("sequenced", "terminal", "commit", "effect", "response", "confirmation")
        }
        self.active_responses = {}
        self.window_deliveries = [0, 0]
        self.window_payload = [0, 0]
        self.artifact_hash = hashlib.sha256()
        self.footer = None
        self.packet_sequence = 0
        self.last_progress = None

    def _in_window(self, cycle):
        return self.measurement is not None and self.measurement[0] <= cycle < self.measurement[1]

    def _request(self, value):
        return _number(value, "request ID", len(self.cycles))

    def _packet(self, value):
        wire = _number(value, "packet ID")
        if self.schema == 2 and wire >= hsf_result.RESPONSE_BASE:
            request = self._request(wire - hsf_result.RESPONSE_BASE)
            envelope = self.active_responses.get(request)
            _require(envelope is not None, "response has no active envelope")
            cycle, payload = envelope
            return request, True, cycle, payload
        request = self._request(wire)
        return request, False, self.cycles[request], self.payloads[request]

    def _sequenced(self, sequence, cycle, raw):
        _require(
            _number(sequence, "result sequence") == self.packet_sequence,
            "result sequence disagrees with observed row order",
        )
        _require(
            self.last_progress is None or self.last_progress <= cycle,
            "result cycles are out of order",
        )
        self.packet_sequence += 1
        self.last_progress = cycle
        self.hashes["sequenced"].update(raw)

    def _terminal(self, row):
        request, response, offered_at, payload = self._packet(row["packet"])
        state = row.get("state")
        _require(isinstance(state, dict), "invalid terminal state")
        status = state.get("state")
        _require(isinstance(status, str) and status in TERMINAL, "invalid terminal state")
        latency = None
        if status in FINISHED:
            cycle = _number(state.get("cycle"), "terminal cycle", self.horizon)
            _require(cycle >= offered_at, "terminal time precedes offer")
            latency = cycle - offered_at
            if status == "delivered" and self._in_window(cycle):
                self.window_deliveries[response] += 1
                self.window_payload[response] += payload

        metrics = self.all_packets.responses if response else self.all_packets.requests
        metrics.add(state, status, latency, payload)
        if self._in_window(self.cycles[request]):
            metrics = self.cohort.responses if response else self.cohort.requests
            metrics.add(state, status, latency, payload)
        if response:
            del self.active_responses[request]

    def accept(self, raw, row):
        self.artifact_hash.update(raw)
        kind = row.get("record")
        if kind == "event":
            event = row["event"]
            _, _, offered_at, _ = self._packet(event.get("packet"))
            cycle = _number(event.get("cycle"), "event cycle", self.horizon)
            _require(cycle >= offered_at, "event precedes packet offer")
            if event["kind"]["type"] == "offered":
                _require(cycle == offered_at, "offered event cycle differs from input")
            self._sequenced(event.get("sequence"), cycle, raw)
        elif kind == "control":
            control = row["control"]
            cycle = _number(control["control"].get("cycle"), "control cycle", self.horizon)
            self._sequenced(control.get("sequence"), cycle, raw)
        elif kind == "terminal":
            self.hashes["terminal"].update(raw)
            self._terminal(row)
        elif kind == "response":
            self.hashes["response"].update(raw)
            request = self._request(row["request_id"])
            offer = row["offer"]
            cycle = _number(offer.get("cycle"), "response offer cycle", self.horizon)
            size = _number(offer.get("bytes"), "serialized response bytes", 65537)
            _require(size > 0 and size >= self.header_bytes, "serialized response smaller than its header")
            _require(request not in self.active_responses, "duplicate active response descriptor")
            self.active_responses[request] = cycle, size - self.header_bytes
        elif kind == "commit":
            self.hashes["commit"].update(raw)
            commit = row["commit"]
            request = self._request(commit.get("request_id"))
            self.hashes["effect"].update(campaign.canonical({
                "request_id": request,
                "effect": commit["effect"],
            }))
        elif kind == "confirmation":
            self.hashes["confirmation"].update(raw)
            request = self._request(row["request_id"])
            confirmed = _number(row.get("cycle"), "confirmation cycle", self.horizon)
            offered_at = self.cycles[request]
            _require(confirmed >= offered_at, "confirmation precedes request offer")
            self.all_packets.confirmations.add(confirmed - offered_at)
            if self._in_window(offered_at):
                self.cohort.confirmations.add(confirmed - offered_at)
        elif kind == "footer":
            self.footer = row

    def finished(self, summary):
        _require(self.artifact_hash.hexdigest() == summary["sha256"], "result bytes changed after validation")
        _require(self.packet_sequence == summary["event_count"], "observed sequenced count differs from footer")
        _require(self.footer is not None and self.footer.get("last_progress_cycle") == self.last_progress,
                 "observed last progress does not match footer")
        _require(not self.active_responses, "responses lack terminal observations")
        counts = self.all_packets.requests.counts
        if self.schema == 2:
            _require(
                counts == summary["request_counts"]
                and self.all_packets.responses.counts == summary["response_counts"]
                and self.all_packets.confirmations.samples == summary["confirmation_count"],
                "observed HSF class counts do not match verified result",
            )
        else:
            _require(counts == summary["counts"], "observed baseline counts do not match verified result")

        digests = {
            f"{label}_sha256": (
                self.hashes[label].hexdigest()
                if self.schema == 2 or label in ("sequenced", "terminal") else None
            )
            for label in self.hashes
        }
        window = None
        if self.measurement:
            start, stop = self.measurement
            duration = stop - start
            window = {
                "requests_per_cycle": _ratio(self.window_deliveries[0], duration),
                "request_payload_bytes_per_cycle": _ratio(self.window_payload[0], duration),
                "responses_per_cycle": _ratio(self.window_deliveries[1], duration) if self.schema == 2 else None,
                "response_payload_bytes_per_cycle": _ratio(self.window_payload[1], duration) if self.schema == 2 else None,
            }
        return {
            **digests,
            "last_progress_cycle": self.last_progress,
            "horizon_cycles": self.horizon,
            "global": self.all_packets.summary(),
            "cohort": self.cohort.summary() if self.cohort is not None else None,
            "throughput": window,
        }


def observe(
    result: Path, trace: Path, header: dict, horizon: int, offered: int,
    controls: list | None = None, *, measurement: tuple[int, int] | None = None,
    header_bytes: int = 0,
) -> dict:
    """Verify a pinned baseline-v1 or HSF-v2 result and compute observations.

    A supplied half-open window defines the offer cohort by original request
    ID, including for response and confirmation metrics. Throughput instead
    uses all deliveries in the window, regardless of offer cycle. Payload is
    the configured serialized-byte total minus header_bytes in both directions.
    Unspecified windows produce no cohort or throughput observations.
    """
    _require(isinstance(header, dict), "missing pinned result header")
    schema = _number(header.get("schema_version"), "result schema")
    _require(schema in (1, 2), "unsupported result schema")
    _require(campaign.hex_string(header.get("trace_sha256"), 64), "missing pinned trace SHA-256")
    _require(0 < _number(horizon, "exclusive horizon", U32 + 1), "empty execution horizon")
    _number(offered, "pinned offer count", campaign.MAX_OFFERS + 1)
    _number(header_bytes, "configured header bytes", 65537)
    if measurement is not None:
        _require(
            isinstance(measurement, (tuple, list))
            and len(measurement) == 2
            and all(type(value) is int for value in measurement)
            and 0 <= measurement[0] < measurement[1] <= horizon,
            "invalid measurement window",
        )
        measurement = tuple(measurement)
    _require(schema == 2 or not controls, "baseline results cannot contain controls")

    result, trace = Path(result), Path(trace)
    if schema == 1:
        verified = campaign.stream_summary(result, header, offered, expected_horizon=horizon)
    else:
        verified = hsf_result.stream_summary(
            result, header, offered, expected_horizon=horizon, expected_controls=controls,
        )
    cycles, payloads = _read_trace(trace, schema, horizon, offered, header["trace_sha256"], header_bytes)
    observation = ResultObservations(schema, cycles, payloads, horizon, measurement, header_bytes)
    limit = campaign.MAX_LINE if schema == 1 else hsf_result.MAX_LINE
    with result.open("rb") as source:
        for raw, row in _raw_rows(source, limit):
            observation.accept(raw, row)
    return {
        **verified,
        **observation.finished(verified),
        "result_schema_version": schema,
        "trace_sha256": header["trace_sha256"],
        "header_bytes": header_bytes,
        "measurement": list(measurement) if measurement else None,
    }
