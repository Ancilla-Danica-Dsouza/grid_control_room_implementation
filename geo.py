"""
geo.py - map coordinates, road graph and crew routing.

The grid engine only knows connections. Here every node gets a latitude and
longitude, so every line gets a length in km. The repair crew drives along the
same lines (plus two depot roads). Dijkstra finds the shortest road route, and
the drive time (km / speed) replaces the fixed 120 minute repair assumption.
BFS is still used for the power rerouting inside grid_fault.py.
"""
from __future__ import annotations

import math

from ds_extra import MinHeap

DEPOT_ID = "D"
DEPOT_NAME = "Repair Depot"
CREW_SPEED_KMH = 40.0

# (latitude, longitude). Fictional layout placed over Dubai so the map looks real.
POS = {
    "S":  (25.2050, 55.2700),
    "T1": (25.2300, 55.2650),
    "N1": (25.2500, 55.2750),
    "N2": (25.2600, 55.2950),
    "N3": (25.2500, 55.3150),
    "T2": (25.1800, 55.2750),
    "S1": (25.1650, 55.2950),
    "S2": (25.1750, 55.3200),
    "D":  (25.1950, 55.2500),
}


def haversine_km(a, b):
    r = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def midpoint(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def build_road_graph(grid):
    """Weighted adjacency list: node -> [(neighbour, km)]. Roads follow the grid
    lines (feeders and ties) and two extra roads from the depot."""
    road = {n: [] for n in POS}

    def add(u, v):
        km = haversine_km(POS[u], POS[v])
        road[u].append((v, km))
        road[v].append((u, km))

    for e in grid.edges:
        add(e.a, e.b)
    add(DEPOT_ID, "S")
    add(DEPOT_ID, "T2")
    return road


def dijkstra(road, src):
    """Shortest distance from src to every node. O((V+E) log V) with a heap.
    Returns (dist, prev, relaxations)."""
    dist = {n: math.inf for n in road}
    prev, relax = {}, 0
    dist[src] = 0.0
    heap = MinHeap()
    heap.push(0.0, src)
    while len(heap):
        d, u = heap.pop()
        if d > dist[u]:
            continue
        for v, w in road[u]:
            relax += 1
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                prev[v] = u
                heap.push(nd, v)
    return dist, prev, relax


def path_to(prev, src, dst):
    path, cur = [dst], dst
    while cur != src:
        cur = prev[cur]
        path.append(cur)
    return path[::-1]


def bfs_path(road, src, dst):
    """Fewest hops (ignores distance). Used on the lab page to compare with Dijkstra."""
    queue, i, seen, prev = [src], 0, {src}, {}
    while i < len(queue):
        u = queue[i]
        i += 1
        if u == dst:
            break
        for v, _ in road[u]:
            if v not in seen:
                seen.add(v)
                prev[v] = u
                queue.append(v)
    return path_to(prev, src, dst), len(seen)


def path_km(road, path):
    total = 0.0
    for u, v in zip(path, path[1:]):
        total += next(w for n, w in road[u] if n == v)
    return total


def cumulative(points):
    cum = [0.0]
    for p, q in zip(points, points[1:]):
        cum.append(cum[-1] + haversine_km(p, q))
    return cum


def point_at(points, cum, frac):
    """Position after travelling frac (0..1) of the route."""
    frac = max(0.0, min(1.0, frac))
    if len(points) == 1 or cum[-1] == 0:
        return points[0]
    target = frac * cum[-1]
    for i in range(1, len(points)):
        if cum[i] >= target:
            seg = cum[i] - cum[i - 1]
            t = 0 if seg == 0 else (target - cum[i - 1]) / seg
            return (points[i - 1][0] + t * (points[i][0] - points[i - 1][0]),
                    points[i - 1][1] + t * (points[i][1] - points[i - 1][1]))
    return points[-1]


def plan_route(road, target):
    """Route from the depot to a fault.
    target = {"kind": "node", "id": "N1"} or {"kind": "line", "a": "T1", "b": "N1"}.
    For a line the crew drives to the nearer end, then along the line to its middle."""
    dist, prev, relax = dijkstra(road, DEPOT_ID)
    if target["kind"] == "node":
        end = target["id"]
        path = path_to(prev, DEPOT_ID, end)
        points = [POS[n] for n in path]
        km = dist[end]
        where = POS[end]
    else:
        a, b = target["a"], target["b"]
        end = a if dist[a] <= dist[b] else b
        path = path_to(prev, DEPOT_ID, end)
        where = midpoint(POS[a], POS[b])
        points = [POS[n] for n in path] + [where]
        km = dist[end] + haversine_km(POS[end], where)
    hop_path, visited = bfs_path(road, DEPOT_ID, end)
    return {
        "path": path, "points": points, "cum": cumulative(points), "km": km,
        "drive_min": km / CREW_SPEED_KMH * 60.0, "relax": relax,
        "dest": where, "hop_path": hop_path, "bfs_visited": visited,
        "hop_km": path_km(road, hop_path),
    }
