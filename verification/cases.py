"""Protocol-derived directed fixtures for SWSC Phase 2.5."""
from itertools import product

MAX_U64 = (1 << 64) - 1
ROUTING = ("xy", "up_down")


def mesh(width, height, *, slots=4, bandwidth=8, latency=2, horizon=64,
         ingress=0, service=0, cuts=(), directed_cuts=()):
    links = []
    absent = {tuple(sorted(pair)) for pair in cuts}
    for y, x in product(range(height), range(width)):
        a = y * width + x
        for nx, ny in ((x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)):
            if 0 <= nx < width and 0 <= ny < height:
                b = ny * width + nx
                if tuple(sorted((a, b))) not in absent and (a, b) not in directed_cuts:
                    links.append({"from": a, "to": b, "bytes_per_cycle": bandwidth,
                                  "latency_cycles": latency})
    return {"width": width, "height": height, "links": links,
            "injection_slots": slots, "directional_slots": slots, "reception_slots": slots,
            "ingress_cycles": ingress, "service_cycles": service, "horizon_cycles": horizon}


def send(cycle, source, destination, size=8, **fields):
    return dict(cycle=cycle, source=source, destination=destination, bytes=size, **fields)


def memory(cycle, source=0, destination=1, *, command="write", value=10, offset=0,
           size=8, response=32, ingress=None, object_id=1):
    action = {"type": command}
    if command == "write":
        action["value"] = value
    offer = send(cycle, source, destination, 32,
                 operation=dict(object=object_id, offset=offset, size=size, command=action),
                 response_bytes=response)
    if ingress is not None:
        offer["ingress"] = ingress
    return offer


def case(config, offers=(), *, profile="routed", routing="xy", **fields):
    return dict(schema_version=1, profile=profile, config=config, routing=routing,
                offers=list(offers), **fields)


def objects(size=8):
    return [dict(id=1, owner=1, size_bytes=size, initial_value=0)]


def control(cycle, kind, **fields):
    return dict(cycle=cycle, action=dict(type=kind, **fields))


def security():
    return {
        "initial_epoch": 0, "contexts_per_destination": 2, "replay_window": 2,
        "contexts": [dict(id=10, source=0, domain=1, generation=3, destinations=[1]),
                     dict(id=99, source=0, domain=2, generation=4, destinations=[1])],
        "rules": [dict(domain=1, object=1, operation=op, start_byte=1, end_byte=8,
                       start_epoch=0, end_epoch=2) for op in ("read", "write")],
    }


def gathered():
    yield "V01-local", case(mesh(1, 1), [send(0, 0, 0)])
    for width, height in ((1, 1), (3, 3), (2, 2), (4, 4), (1, 4), (4, 1)):
        yield f"V01-xy-{width}x{height}", case(
            mesh(width, height), profile="route_query",
            pairs=list(map(list, product(range(width * height), repeat=2))))
    for size in (8, 16):
        yield f"V02-{size}", case(mesh(3, 3), [send(0, 0, 5, size)])
    for broken in (((1, 2),), ((1, 2), (4, 5))):
        for mode in ROUTING:
            config = mesh(3, 2, cuts=broken)
            yield f"V03-{len(broken)}-{mode}", case(config, [send(0, 0, 2)], routing=mode)
            yield f"V03-route-{len(broken)}-{mode}", case(
                config, routing=mode, profile="route_query", pairs=[[0, 2]])
    for mode in ROUTING:
        yield f"H-N2-{mode}", case(mesh(4, 4, cuts=[(5, 6)]), [send(0, 4, 7)], routing=mode)
    edges = [(0, 1), (0, 2), (1, 3), (2, 3)]
    for mask, mode in product(range(16), ROUTING):
        cut = [edge for bit, edge in enumerate(edges) if mask & (1 << bit)]
        pairs = list(product(range(4), repeat=2))
        config = mesh(2, 2, cuts=cut, horizon=272)
        yield f"H-N3-map-{mask:02}-{mode}", case(
            config, routing=mode, profile="route_query", pairs=list(map(list, pairs)))
        yield f"H-N3-drain-{mask:02}-{mode}", case(
            config, [send(i, a, b) for i, (a, b) in enumerate(pairs)], routing=mode)
    for mode in ROUTING:
        yield f"V04-hn3-pressure-{mode}", case(
            mesh(2, 2, slots=1, horizon=260),
            [send(cycle, src, 0) for cycle, src in product(range(4), range(4))],
            routing=mode)
    for width, height, srcs in ((3, 1, (0, 1)), (2, 2, (0, 1, 2))):
        yield f"V04-service-pressure-{width}x{height}", case(
            mesh(width, height, slots=1, service=8, horizon=100),
            [send(cycle, src, width * height - 1, 32)
             for cycle, src in product(range(10), srcs)])
    yield "C01-frozen-capacity", case(
        mesh(3, 1, slots=1, latency=1), [send(0, 0, 2), send(2, 0, 2)])
    yield "C01-arrival-ejection-order", case(
        mesh(3, 1, slots=1, latency=1), [send(0, 0, 1), send(0, 2, 1)])
    common = dict(profile="hsf", objects=objects(), hsf=security(), response_slots=1)
    for name, req in (
        ("authorized-spoofed-source", memory(0, 1, ingress=10, offset=1, size=7)),
        ("wrong-domain", memory(0, ingress=99, offset=1, size=7)),
        ("outside-grant", memory(0, ingress=10)),
        ("dma-context", memory(0, ingress=99, offset=1, size=7, command="read")),
        ("denied-read", memory(0, ingress=10, command="read")),
        ("unknown-ingress", memory(0, ingress=1000, offset=1, size=7)),
        ("untrusted-control", memory(0, ingress=10, offset=1, size=7, command="revoke")),
    ):
        yield f"V05-{name}", case(mesh(2, 1, bandwidth=16), [req], **common)
    yield "H-S1-baseline-outside-grant", case(
        mesh(2, 1, bandwidth=16), [memory(0)], profile="memory",
        objects=objects(), response_slots=1)
    request = memory(0, ingress=10, offset=1, size=7)
    for name, controls in (
        ("revocation-in-transit", [control(1, "revoke", epoch=1)]),
        ("revocation-on-commit", [control(3, "revoke", epoch=1)]),
        ("reset-on-commit", [control(3, "reset", tile=1), control(4, "restore", tile=1)]),
        ("revocation-in-reply", [control(4, "revoke", epoch=1)]),
        ("reset-in-reply", [control(5, "reset", tile=0), control(6, "restore", tile=0)]),
    ):
        yield f"V06-{name}", case(mesh(2, 1, bandwidth=16), [request], controls=controls, **common)
    yield "V06-replay-before-after", case(
        mesh(2, 1, bandwidth=16, service=2), [request, {"cycle": 1, "replay_of": 0},
                                            {"cycle": 10, "replay_of": 0}], **common)
    yield "V06-replay-reset-scope", case(
        mesh(2, 1, bandwidth=16),
        [request, {"cycle": 9, "replay_of": 0}, memory(10, ingress=10, offset=1, size=7)],
        controls=[control(7, "reset", tile=1), control(8, "restore", tile=1)], **common)
    yield "V06-replay-window", case(
        mesh(2, 1, bandwidth=16),
        [memory(i, ingress=10, offset=1, size=7, response=None) for i in (0, 10, 20)]
        + [{"cycle": 30, "replay_of": 0}], **common)
    yield "V06-pending-rechecked", case(
        mesh(2, 1, bandwidth=16, ingress=3), [request],
        controls=[control(3, "revoke", epoch=1)], **common)
    for ingress, service in ((0, 0), (1, 2), (2, 1)):
        yield f"H-S2-analytic-{ingress}-{service}", case(
            mesh(2, 1, bandwidth=16, ingress=ingress, service=service),
            [memory(0, ingress=10, offset=1, size=7, response=None)], **common)
        hsf_path = security()
        for context in hsf_path["contexts"]:
            context["destinations"] = [5]
        long_request = memory(0, destination=5, ingress=10, offset=1, size=7, response=None)
        long_request["bytes"] = 8
        yield f"H-S2-V02-{ingress}-{service}", case(
            mesh(3, 3, ingress=ingress, service=service), [long_request],
            **dict(common, hsf=hsf_path, objects=[dict(objects()[0], owner=5)]))
    trace = [memory(0), memory(8, command="read"), memory(16, offset=7, size=1),
             memory(24, offset=7, size=2), memory(25, offset=MAX_U64, size=2)]
    mem = dict(profile="memory", objects=objects(), response_slots=1)
    yield "V07-boundary-reads-writes", case(mesh(2, 1, bandwidth=16), trace, **mem)
    for local_cycle in range(17):
        requests = [memory(0), memory(8, command="read"),
                    memory(local_cycle, 1, value=41, response=None)]
        yield f"H-M1-concurrency-{local_cycle:02}", case(mesh(2, 1, bandwidth=16), requests, **mem)
    yield "H-M1-no-return", case(
        mesh(2, 1, bandwidth=16, directed_cuts=[(1, 0)]), [memory(0)], **mem)
    yield "H-M1-no-forward", case(
        mesh(2, 1, bandwidth=16, directed_cuts=[(0, 1)]), [memory(0)], **mem)
    yield "H-M1-response-full", case(
        mesh(2, 1, bandwidth=1), [memory(0, 1), memory(1, 1), memory(2, 1)], **mem)
    # A slow return and consecutive commits saturate the single response slot.
    pressure = mesh(2, 1, slots=4, bandwidth=1, horizon=160)
    next(link for link in pressure["links"] if link["from"] == 0)["bytes_per_cycle"] = 32
    yield "H-M1-response-congested", case(pressure, [memory(c) for c in range(6)], **mem)
    yield "V06-response-congested", case(
        pressure, [memory(c, ingress=10, offset=1, size=7) for c in range(6)], **common)
    yield "H-M1-reply-censored", case(mesh(2, 1, bandwidth=16, horizon=4), [memory(0)], **mem)
    for name, opts in (("in-transit", dict(horizon=1)),
                       ("pending-admission", dict(ingress=3, horizon=2)),
                       ("in-service", dict(service=8, horizon=4)),
                       ("drained", dict(horizon=32))):
        yield f"V08-censor-{name}", case(mesh(2, 1, **opts), [send(0, 0, 1)])
    yield "V08-empty", case(mesh(1, 1))
    yield "V08-maximum-explicit-geometry", case(
        mesh(64, 64, horizon=1), [send(0, 4095, 4095, route=[4095])], profile="explicit")
    yield "V08-maximum-route-geometry", case(
        mesh(16, 16), [send(0, 0, 255)])
    for size in (1, 8, 9, 65_536):
        yield f"V08-serialization-{size}", case(
            mesh(2, 1, horizon=8195), [send(0, 0, 1, size)])
    bad = mesh(1, 1)
    yield "V08-invalid-dimension", case(dict(bad, width=0))
    yield "V08-invalid-excess-dimension", case(dict(bad, width=65))
    yield "V08-invalid-config-product", case(dict(bad, width=MAX_U64, height=2))
    yield "V08-invalid-queue-zero", case(dict(bad, injection_slots=0))
    yield "V08-invalid-queue-257", case(dict(bad, directional_slots=257))
    yield "V08-invalid-aggregate", case(mesh(64, 64, slots=256), profile="explicit")
    yield "V08-invalid-horizon", case(dict(bad, horizon_cycles=(1 << 32) + 1))
    yield "V08-invalid-version", dict(case(bad), schema_version=999)
    yield "V08-invalid-size-zero", case(bad, [send(0, 0, 0, 0)])
    yield "V08-invalid-size-over", case(bad, [send(0, 0, 0, 65_537)])
    yield "V08-invalid-destination", case(bad, [send(0, 0, 1)])
    yield "V08-invalid-offer-horizon", case(bad, [send(64, 0, 0)])
    yield "V08-invalid-delay", case(dict(bad, service_cycles=(1 << 32) + 1))
    yield "V08-invalid-neighbor", case(dict(bad, links=[
        {"from": 0, "to": 0, "bytes_per_cycle": 8, "latency_cycles": 2}]))
    mesh2 = mesh(2, 1)
    yield "V08-invalid-duplicate-link", case(dict(mesh2, links=mesh2["links"] * 2))
    yield "V08-invalid-asymmetric-up_down", case(
        mesh(2, 1, directed_cuts=[(1, 0)]), routing="up_down")
    for name, link in (
        ("bandwidth", dict(mesh2["links"][0], bytes_per_cycle=0)),
        ("latency", dict(mesh2["links"][0], latency_cycles=0)),
    ):
        yield f"V08-invalid-link-{name}", case(dict(mesh2, links=[link]))
    inverted = security()
    inverted["rules"][0]["end_epoch"] = 0
    yield "V08-invalid-epoch-range", case(mesh2, **dict(common, hsf=inverted))
    repeated = security()
    repeated["contexts"].append(repeated["contexts"][0])
    yield "V08-invalid-duplicate-context", case(mesh2, **dict(common, hsf=repeated))
    yield "V08-invalid-conflicting-control", case(
        mesh2, [request], controls=[control(0, "reset", tile=0),
                                    control(0, "restore", tile=0)], **common)
    yield "V08-invalid-controls-in-routed", case(mesh2, controls=[control(1, "revoke", epoch=1)])
    yield "V08-invalid-failed-tile-in-explicit", case(mesh2, profile="explicit", failed_tiles=[1])
    yield "V08-invalid-reply-in-routed", case(mesh2, response_slots=1)
    yield "V08-invalid-routed-tile-limit", case(mesh(17, 16))
    yield "V08-invalid-query-queue-zero", case(dict(mesh2, injection_slots=0),
                                                     profile="route_query", pairs=[[0, 1]])
    yield "V08-invalid-link-negative-latency", case(
        dict(mesh2, links=[dict(mesh2["links"][0], latency_cycles=-1)]))
    yield "V08-timing-overflow", {
        "schema_version": 1, "profile": "timing_query", "timing_queries": [
            dict(start=start, bytes=size, bandwidth=bw, latency=latency)
            for start, size, bw, latency in (
                (MAX_U64 - 17, 128, 8, 2), (MAX_U64 - 16, 128, 8, 2),
                (MAX_U64 - 15, 128, 8, 1), (0, MAX_U64, MAX_U64, 2), (0, 0, 8, 2),
                (0, 8, 0, 2), (0, 8, 8, 0),
            )
        ]
    }
    yield "V08-valid-max-endpoint-delay", case(
        mesh(1, 1, horizon=1, ingress=2**32, service=2**32), [send(0, 0, 0)])
    yield "V08-invalid-packet-time-u64", case(mesh2, [send(MAX_U64, 0, 1)])
