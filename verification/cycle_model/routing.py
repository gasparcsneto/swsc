"""Independent static mesh routing for the per-cycle reference model."""

from collections import defaultdict, deque
from dataclasses import dataclass


PORTS = ("north", "east", "south", "west")
OPPOSITE = dict(zip(PORTS, ("south", "west", "north", "east"), strict=True))


@dataclass(frozen=True)
class Link:
    source: int
    destination: int
    bandwidth: int
    latency: int


class Mesh:
    """Row-major mesh with explicit directed links and static tile faults."""

    def __init__(self, width, height, links, mode="xy", failed_tiles=()):
        if not (1 <= width <= 64 and 1 <= height <= 64):
            raise ValueError("mesh must have 1–64 tiles per axis")
        if mode not in ("xy", "up_down", "explicit"):
            raise ValueError(f"unknown routing mode: {mode!r}")
        if mode != "explicit" and width * height > 256:
            raise ValueError("automatic routing exceeds 256 tiles")
        self.width = width
        self.size = width * height
        self.mode = mode
        failed = tuple(failed_tiles)
        self.failed = set(failed)
        if len(self.failed) != len(failed) or not self.failed <= set(range(self.size)):
            raise ValueError("invalid mesh tile faults")

        self.links = {}
        seen = set()
        for link in links:
            edge = (link.source, link.destination)
            self.direction(*edge)
            if edge in seen:
                raise ValueError(f"duplicate link: {edge}")
            seen.add(edge)
            if not (1 <= link.bandwidth < 2**64 and 1 <= link.latency <= 2**32):
                raise ValueError(f"invalid link timing: {edge}")
            if not self.failed.intersection(edge):
                self.links[edge] = link

        self.outputs = [dict() for _ in range(self.size)]
        for from_tile, to_tile in self.links:
            self.outputs[from_tile][self.direction(from_tile, to_tile)] = to_tile
        self.depth = {}
        if mode == "up_down":
            if any((destination, source) not in self.links for source, destination in self.links):
                raise ValueError("up_down requires symmetric active links")
            self._rank_components()

    def direction(self, source, destination):
        """Get the physical output direction at the source of a valid hop."""
        if not (0 <= source < self.size and 0 <= destination < self.size):
            raise ValueError("tile outside mesh")
        sy, sx = divmod(source, self.width)
        ty, tx = divmod(destination, self.width)
        delta = (tx - sx, ty - sy)
        directions = {(0, -1): "north", (1, 0): "east", (0, 1): "south", (-1, 0): "west"}
        if delta not in directions:
            raise ValueError(f"nonadjacent mesh hop: {(source, destination)}")
        return directions[delta]

    def neighbors(self, tile):
        """Visit destinations in the required port order."""
        return (
            self.outputs[tile][port]
            for port in PORTS
            if port in self.outputs[tile]
        )

    def _rank_components(self):
        for root in range(self.size):
            if root in self.failed or root in self.depth:
                continue
            self.depth[root] = 0
            frontier = deque([root])
            while frontier:
                tile = frontier.popleft()
                for neighbor in self.neighbors(tile):
                    if neighbor not in self.depth:
                        self.depth[neighbor] = self.depth[tile] + 1
                        frontier.append(neighbor)

    def _xy(self, source, destination):
        path = [source]
        sy, sx = divmod(source, self.width)
        dy, dx = divmod(destination, self.width)
        for dimension, coordinate, goal in ((1, sx, dx), (self.width, sy, dy)):
            while coordinate != goal:
                step = 1 if goal > coordinate else -1
                next_tile = path[-1] + step * dimension
                if (path[-1], next_tile) not in self.links:
                    return ()
                path.append(next_tile)
                coordinate += step
        return tuple(path)

    def _up_down(self, source, destination):
        initial = (source, False)
        frontier = deque([(initial, (source,))])
        visited = {initial}
        while frontier:
            (tile, descending), path = frontier.popleft()
            if tile == destination:
                return path
            for neighbor in self.neighbors(tile):
                next_down = (self.depth[tile], tile) < (self.depth[neighbor], neighbor)
                following = (neighbor, next_down)
                if (descending and not next_down) or following in visited:
                    continue
                visited.add(following)
                frontier.append((following, path + (neighbor,)))
        return ()

    def route(self, source, destination, explicit=None):
        """Return a full tile path, with an empty tuple for no legal route."""
        if not (0 <= source < self.size and 0 <= destination < self.size):
            raise ValueError("route endpoint outside mesh")
        if source in self.failed or destination in self.failed:
            return ()
        if explicit is not None:
            path = tuple(explicit)
            if path and (
                path[0] != source or path[-1] != destination or len(set(path)) != len(path)
                or any(hop not in self.links for hop in zip(path, path[1:]))
            ):
                raise ValueError("malformed explicit path")
            return path
        if self.mode == "xy":
            return self._xy(source, destination)
        if self.mode == "up_down":
            return self._up_down(source, destination)
        raise ValueError("explicit routing requires a path")

    def physically_reachable(self, source, destination):
        if not (0 <= source < self.size and 0 <= destination < self.size):
            raise ValueError("route endpoint outside mesh")
        if source in self.failed or destination in self.failed:
            return False
        frontier = deque([source])
        visited = {source}
        while frontier:
            tile = frontier.popleft()
            if tile == destination:
                return True
            for neighbor in self.neighbors(tile):
                if neighbor not in visited:
                    frontier.append(neighbor)
                    visited.add(neighbor)
        return False

    def resource_graph(self, responses=False):
        """Build the physical dependency graph of each selected ordered pair."""
        if self.mode == "explicit":
            raise ValueError("explicit fixtures do not select an all-pairs routing policy")
        paths = (
            self.route(source, destination)
            for source in range(self.size)
            for destination in range(self.size)
        )
        return resource_graph(paths, responses)

    def cyclic_dependencies(self, responses=False):
        """Whether the union of physical dependencies contains a cycle."""
        return bool(cycle_witness(self.resource_graph(responses)))


def resource_graph(paths, responses=False):
    """Build a sorted adjacency map for the supplied full tile paths.

    A dependency A → B means that A may be held while waiting for B.
    A configured response injection is an additional origin. Completion
    releases service even when response injection cannot accept the packet.
    """
    graph = defaultdict(set)
    for path in paths:
        if not path:
            continue
        source, destination = path[0], path[-1]
        ingress = ("injection", source)
        graph[("admission", source)].add(ingress)
        current = {ingress}
        if responses:
            current.add(("response", source))
        for first, second in zip(path, path[1:]):
            arrival = ("entry", first, second)
            serial = ("serializer", first, second)
            for resource in current:
                graph[resource].update((arrival, serial))
            current = {arrival}
        receiver = ("reception", destination)
        for resource in current:
            graph[resource].add(receiver)
        graph[receiver].add(("service", destination))

    vertices = set(graph).union(*graph.values())
    return {vertex: tuple(sorted(graph.get(vertex, ()))) for vertex in sorted(vertices)}


def cycle_witness(graph):
    """Return a deterministic closed directed cycle, or an empty tuple.

    Topological elimination removes resources upstream of cycles. Every
    remaining vertex has a remaining predecessor. Following those
    predecessors to a repeat identifies a closed cycle.
    """
    vertices = sorted(set(graph).union(*(set(edges) for edges in graph.values())))
    incoming = {vertex: set() for vertex in vertices}
    for tail, outgoing in graph.items():
        for head in outgoing:
            incoming[head].add(tail)
    ready = deque(vertex for vertex in vertices if not incoming[vertex])
    while ready:
        vertex = ready.popleft()
        for target in sorted(set(graph.get(vertex, ()))):
            incoming[target].remove(vertex)
            if not incoming[target]:
                ready.append(target)

    vertex = next((vertex for vertex in vertices if incoming[vertex]), None)
    if vertex is None:
        return ()
    backward = []
    positions = {}
    while vertex not in positions:
        positions[vertex] = len(backward)
        backward.append(vertex)
        vertex = min(incoming[vertex])
    ring = backward[positions[vertex]:][::-1]
    start = ring.index(min(ring))
    rotated = ring[start:] + ring[:start]
    return (*rotated, rotated[0])


class Planner:
    """Convenience facade for the scenario wire representation."""

    def __init__(self, config, routing, failed_tiles=()):
        links = (
            Link(link["from"], link["to"], link["bytes_per_cycle"], link["latency_cycles"])
            for link in config["links"]
        )
        self.mesh = Mesh(config["width"], config["height"], links, routing, failed_tiles)

    def route(self, source, destination):
        path = self.mesh.route(source, destination)
        return list(path) if path else None

    def reachable(self, source, destination):
        return self.mesh.physically_reachable(source, destination)

    def resource_graph(self, responses=False):
        return self.mesh.resource_graph(responses)

    def cyclic_dependencies(self, responses=False):
        return self.mesh.cyclic_dependencies(responses)
