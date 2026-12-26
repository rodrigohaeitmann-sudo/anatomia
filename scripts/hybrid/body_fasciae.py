"""The fasciae laid on the muscles they belong to (source frame: mm, +x left, -y anterior, +z cranial).

The sheets come from Z-Anatomy, whose muscles are not those of this model. Put in this body, half of the deltoid fascia and
a quarter of the investing fascia of the trunk lay inside the muscles they should cover, and the pectoral fascia ended
short of the axillary fold. Two steps put them right:

* `to_the_tendon`: the pectoral fascia goes on over the muscle up to its tendon, where the deltoid fascia takes over;
* `lay_fasciae`: every sheet is laid again, on both sides of the body.
  - The superficial ones (CLOTHS) are cloths: along their own normal they go to GAP_MM over the outermost muscle or bone
    they cover, and what is left free is drawn taut. They touch what stands out and span the grooves between the muscles.
  - The clavipectoral fascia is made of leaves: one in front of the pectoralis minor and one behind it, a sleeve round the
    subclavius and another round the coracobrachialis and the short head of the biceps, the costocoracoid membrane and the
    suspensory ligament of the axilla. The leaves and the sleeves go to their muscles; what is between them keeps its shape
    and follows.
  - The posterior layer of the thoracolumbar fascia goes under the latissimus dorsi, in its own shape.
"""
from __future__ import annotations

import re
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import numpy as np
import shapely
from scipy.sparse import coo_matrix, diags
from scipy.sparse.csgraph import breadth_first_order, connected_components
from scipy.sparse.linalg import splu
from scipy.spatial import Delaunay, cKDTree
from shapely.geometry import Point, Polygon

from meshio_utils import halve_edges, sample_surface, unique_edges, weld
from surface import Surface

GAP_MM = 0.7  # of a sheet over what it covers
FLOOR_MM = 0.25  # the least of it, anywhere on its faces
UNDER_MM = 0.4  # of a sheet under the muscle that covers it
REACH_MM = 16.0  # how far on either side of a sheet its muscles are looked for
EDGE_MM = 6.0  # the longest edge of a sheet: a longer one cuts through what it should lie on
NORMAL_ROUNDS = 12  # of smoothing of the directions it moves along
TAUT_ROUNDS = 60
PECTORAL = [f"{part} part of left pectoralis major" for part in ("Sternocostal", "Clavicular", "Abdominal")]
DELTOID = [f"{part} part of left deltoid" for part in ("Clavicular", "Acromial", "Spinal")]
TRAPEZIUS = [f"{part} part of left trapezius" for part in ("Ascending", "Transverse", "Descending")]
# sheet -> the muscles it covers, with the bones and cartilages round them. The left side is named; the right one has the
# same names
CLOTHS: dict[str, list[str]] = {
    "Left pectoral fascia": PECTORAL + ["Left pectoralis minor", "Left serratus anterior", "Left external oblique", "Left rectus abdominis"],
    "Left deltoid fascia": DELTOID + ["Left infraspinatus", "Left teres minor", "Left teres major", "Lateral head of left triceps brachii", "Long head of left triceps brachii"],
    "Left investing abdominal fascia": [
        "Left external oblique", "Left rectus abdominis", "Left pyramidalis", "Left serratus anterior", "Left latissimus dorsi", "Left infraspinatus", "Left teres minor", "Left teres major",
        "Left rhomboid major", "Left rhomboid minor", "Left serratus posterior inferior", "Left serratus posterior superior", PECTORAL[2]] + TRAPEZIUS,
}
CLAVIPECTORAL, MINOR, SUBCLAVIUS = "Left clavipectoral fascia", "Left pectoralis minor", "Left subclavius"
ARM = ["Left coracobrachialis", "Short head of left biceps brachii"]  # the second sleeve of the clavipectoral fascia
WALL = ["Left serratus anterior", "Left external oblique", "External intercostal muscle"]  # what it passes in front of, with the ribs from the second on
LUMBAR, LUMBAR_COVER = "Posterior layer of left thoracolumbar fascia", ["Left latissimus dorsi", "Left serratus posterior inferior"]
SHEETS = [*reversed(CLOTHS), CLAVIPECTORAL, LUMBAR]  # the one that takes longest first
NOTE = "Lâmina assentada de novo sobre os músculos que cobre (na fonte ela acompanha os músculos de outro corpo)."
TENDON_VIEW = np.radians(35)  # from the front towards the side: the whole of the pectoralis major is seen without folds
CELL_MM = 4.5


def right_of(name: str) -> str:
    return re.sub(r"\bLeft\b", "Right", re.sub(r"\bleft\b", "right", name))


class Cover:
    """The triangles of a muscle or a bone, and where a line meets them."""

    def __init__(self, v: np.ndarray, f: np.ndarray):
        self.v, self.f = v, f
        a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        self.a, self.e1, self.e2 = a, b - a, c - a
        centre = (a + b + c) / 3
        r = np.sqrt(np.max([((x - centre) ** 2).sum(1) for x in (a, b, c)], axis=0))
        self.tree = cKDTree(centre)
        self.low, self.high = v.min(0), v.max(0)
        # by size: a few large triangles would otherwise make the search among all the others a wide one
        self.sizes = []
        of = np.ceil(np.log2(np.maximum(r, 2.0))).astype(int)
        for k in np.unique(of):
            faces = np.nonzero(of == k)[0]
            self.sizes.append((faces, cKDTree(centre[faces]), float(r[faces].max())))

    def points(self, each: float = 0.5) -> np.ndarray:
        """Its vertices, and as many points between them as make one for every `each` mm2."""
        area = np.linalg.norm(np.cross(self.e1, self.e2), axis=1).sum() / 2
        return np.vstack([self.v, sample_surface(self.v, self.f, int(area / each))])

    def heights(self, p: np.ndarray, n: np.ndarray, reach: float) -> tuple[np.ndarray, np.ndarray]:
        """Lines through `p` along `n`: which of them meet the surface, and how far along (mm), once per crossing."""
        near = np.nonzero(((p > self.low - reach) & (p < self.high + reach)).all(1))[0]
        hits, places = [np.zeros(0, np.int64)], [np.zeros(0)]
        for faces, tree, r in self.sizes if len(near) else ():
            step = max(4.0, 1.5 * r)
            for at in np.arange(step / 2 - reach - r, reach + r + step / 2, step):  # (the centre of a triangle may lie beyond the reach)
                found = tree.query_ball_point(p[near] + at * n[near], np.hypot(step / 2, r) + 1e-6)
                count = np.fromiter(map(len, found), int, len(found))
                if not count.any():
                    continue
                row, face = np.repeat(near, count), faces[np.concatenate([np.asarray(x, int) for x in found if x])]
                way, e1, e2 = n[row], self.e1[face], self.e2[face]
                h = np.cross(way, e2)
                det = np.einsum("ij,ij->i", e1, h)
                ok = np.abs(det) > 1e-12
                inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
                s = p[row] - self.a[face]
                u = np.einsum("ij,ij->i", s, h) * inv
                q = np.cross(s, e1)
                w = np.einsum("ij,ij->i", way, q) * inv
                t = np.einsum("ij,ij->i", e2, q) * inv
                ok &= (u > -1e-6) & (w > -1e-6) & (u + w < 1 + 1e-6) & (np.abs(t) <= reach)
                hits.append(row[ok].astype(np.int64) * len(self.f) + face[ok])
                places.append(t[ok])
        once, first = np.unique(np.concatenate(hits), return_index=True)  # (a triangle can be near two places of the same line)
        return once // len(self.f), np.concatenate(places)[first]


def edges_of(f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The edges of a mesh, and which of them have one face only."""
    e, count = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0, return_counts=True)
    return e, count == 1


def averaging(f: np.ndarray, count: int) -> tuple[coo_matrix, np.ndarray]:
    """The mean of the neighbours of every vertex; a vertex of the border has only those along the border."""
    e, border = edges_of(f)
    on = np.zeros(count, bool)
    on[e[border]] = True
    keep = border | ~(on[e[:, 0]] | on[e[:, 1]])
    a, b = e[:, 0], e[:, 1]
    # (from the inside the border counts as any neighbour)
    rows = np.concatenate([a[keep], b[keep], a[~keep & ~on[a]], b[~keep & ~on[b]]])
    cols = np.concatenate([b[keep], a[keep], b[~keep & ~on[a]], a[~keep & ~on[b]]])
    m = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(count, count)).tocsr()
    total = np.asarray(m.sum(1)).ravel()
    return diags(1 / np.maximum(total, 1)) @ m, on


def leaves(f: np.ndarray) -> np.ndarray:
    """The faces of a sheet by leaf: a leaf ends where three or more faces share an edge."""
    edges, of = unique_edges(f)
    face, which = np.repeat(np.arange(len(f)), 3), of.ravel()
    order = np.argsort(which, kind="stable")
    pairs = face[order][np.bincount(which, minlength=len(edges))[which[order]] == 2].reshape(-1, 2)
    return connected_components(coo_matrix((np.ones(len(pairs)), pairs.T), shape=(len(f),) * 2), directed=False)[1]


def refined(v: np.ndarray, f: np.ndarray, label: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The sheet with no edge longer than EDGE_MM, and the label of the faces."""
    while True:
        edges, of = unique_edges(f)
        size = np.linalg.norm(v[edges[:, 0]] - v[edges[:, 1]], axis=1)
        long = size > EDGE_MM
        if not long.any():
            return v, f, label
        f, parent = halve_edges(f, of, long, size, len(v))
        v, label = np.vstack([v, v[edges[long]].mean(1)]), label[parent]


def outwards(v: np.ndarray, f: np.ndarray, skin: Surface) -> tuple[np.ndarray, np.ndarray]:
    """The normal of every face times twice its area, all of them towards the skin at large; and the faces turned that way."""
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    return (n, f) if np.einsum("ij,ij->", n, skin.query(v[f].mean(1))[2]) >= 0 else (-n, f[:, ::-1])


def directions(v: np.ndarray, f: np.ndarray, normals: np.ndarray, mean) -> np.ndarray:
    """The way out of the body along a sheet, at its vertices, smoothed."""
    at = np.zeros_like(v)
    for k in range(3):
        np.add.at(at, f[:, k], normals)
    at /= np.maximum(np.linalg.norm(at, axis=1, keepdims=True), 1e-12)
    for _ in range(NORMAL_ROUNDS):
        at = at + mean @ at
        at /= np.maximum(np.linalg.norm(at, axis=1, keepdims=True), 1e-12)
    return at


def limits(v: np.ndarray, n: np.ndarray, over: list[Cover], under: list[Cover], gap: float = GAP_MM) -> tuple[np.ndarray, np.ndarray]:
    """How far along `n` every vertex has to go at least to be over some muscles, and at most to be under others."""
    low, high = np.full(len(v), -np.inf), np.full(len(v), np.inf)
    for cover in over:
        rows, t = cover.heights(v, n, REACH_MM)
        np.maximum.at(low, rows, t + gap)
    for cover in under:
        rows, t = cover.heights(v, n, REACH_MM)
        np.minimum.at(high, rows, t - UNDER_MM)
    return low, high


def no_room(low: np.ndarray, high: np.ndarray) -> None:
    """Where what is over leaves no room to what is under: halfway."""
    crossed = low > high
    low[crossed] = high[crossed] = (low[crossed] + high[crossed]) / 2


def spreading(value: np.ndarray, known: np.ndarray, mean) -> np.ndarray:
    """What is given at the `known` vertices, carried smoothly to the others; far away it fades (hence the little more)."""
    out = np.where(known.reshape(-1, *[1] * (value.ndim - 1)), value, 0.0)
    if known.any() and not known.all():
        free = ~known
        system = (diags(np.full(len(value), 1.02)) - mean).tocsr()[free]
        out[free] = splu(system[:, free].tocsc()).solve(-(system[:, known] @ out[known]))
    return out


def poking(x: np.ndarray, f: np.ndarray, n: np.ndarray, points: np.ndarray) -> np.ndarray:
    """How much the vertices of a sheet have to go along `n` so that no point stands out of its faces."""
    push = np.zeros(len(x))
    at, _, face, w = Surface(x, f).locate(points)
    corner = x[f[face]]
    out = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
    height = np.einsum("ij,ij->i", points - at, out)
    beside = np.linalg.norm(points - at - height[:, None] * out, axis=1)
    facing = np.einsum("ij,ij->i", (n[f[face]] * w[..., None]).sum(1), out)  # a face seen from its side cannot be lifted
    need = np.where((beside < 0.3) & (height < 6) & (facing > 0.5), (height + FLOOR_MM) / np.maximum(facing, 0.5), 0)
    rows = np.nonzero(need > 0.02)[0]
    np.maximum.at(push, f[face[rows]], w[rows] * (need[rows] / (w[rows] ** 2).sum(1))[:, None])
    return push


def lay(v: np.ndarray, f: np.ndarray, n: np.ndarray, low: np.ndarray, high: np.ndarray, cloth: np.ndarray, over: list = (), under: list = ()) -> np.ndarray:
    """The sheet moved along `n` within its limits. `cloth`: the vertices drawn taut (the others keep the shape they have);
    `over`, `under`: pairs of faces and points of the muscles that may not come through them, from below and from above."""
    mean, _ = averaging(f, len(v))
    no_room(low, high)
    known = np.isfinite(low) | (np.isfinite(high) & (high < 0))
    s = np.clip(spreading(np.clip(0.0, low, high), known, mean), low, high)
    x = v + s[:, None] * n

    def taut(rounds: int) -> None:
        nonlocal s, x
        for _ in range(rounds):
            s = np.clip(s + 0.5 * np.where(cloth, np.einsum("ij,ij->i", mean @ x - x, n), mean @ s - s), low, high)
            x = v + s[:, None] * n

    taut(TAUT_ROUNDS)
    near = lambda faces, points: points[cKDTree(x[np.unique(faces)]).query(points, distance_upper_bound=12)[0] < 12]
    over, under = [(faces, near(faces, points)) for faces, points in over], [(faces[:, ::-1], near(faces, points)) for faces, points in under]
    for _ in range(12):
        push, pull = np.zeros(len(v)), np.zeros(len(v))
        for faces, points in over:
            push = np.maximum(push, poking(x, faces, n, points) if len(points) else 0)
        for faces, points in under:
            pull = np.maximum(pull, poking(x, faces, -n, points) if len(points) else 0)
        if max(push.max(), pull.max()) == 0:
            break
        s = np.clip(s + push - pull, low, high)
        low, high = np.where(push > 0, np.maximum(low, np.minimum(s, high)), low), np.where(pull > 0, np.minimum(high, np.maximum(s, low)), high)
        taut(4)
    return x


def sleeve(p: np.ndarray, f: np.ndarray, muscles: list[Cover]) -> np.ndarray:
    """The sleeve of long muscles brought round them: every point keeps its height along the muscles and its turn round
    their middle, and goes GAP_MM outside the convex outline of their section there."""
    body = np.vstack([sample_surface(m.v, m.f, 20_000) for m in muscles])  # (their own corners lie too far apart)
    centre = p.mean(0)
    near = body[np.linalg.norm(body - centre, axis=1) < 0.7 * np.ptp(p, axis=0).max()]
    axis = np.linalg.svd(near - near.mean(0), full_matrices=False)[2][0]
    side = np.linalg.svd(axis[None])[2][1:]  # two directions across it
    along, at = (body - centre) @ axis, (p - centre) @ axis
    stations = np.arange(max(at.min(), along.min() + 4), min(at.max(), along.max() - 4) + 5, 5.0)
    angle = np.radians(np.arange(0, 360, 10.0))
    look = np.stack([np.cos(angle), np.sin(angle)], 1)

    def sections(q: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The middle and the spread (root of the covariance) of the points round every station."""
        weight = np.exp(-0.5 * ((t - stations[:, None]) / 6) ** 2)
        weight /= weight.sum(1, keepdims=True)
        middle = weight @ q
        off = q[None] - middle[:, None]
        values, vectors = np.linalg.eigh(np.einsum("st,sti,stj->sij", weight, off, off))
        return middle, np.einsum("sik,sk,sjk->sij", vectors, np.sqrt(np.maximum(values, 1e-3)), vectors)

    def here(value: np.ndarray) -> np.ndarray:
        flat = value.reshape(len(stations), -1)
        return np.stack([np.interp(at, stations, flat[:, k]) for k in range(flat.shape[1])], 1).reshape(len(at), *value.shape[1:])

    flat, own = (body - centre) @ side.T, (p - centre) @ side.T
    (middle, spread), (own_middle, own_spread) = sections(flat, along), sections(own, at)
    # how far the section reaches along every direction, from its middle
    reach = np.stack([((flat[np.abs(along - t) < 6] - c) @ look.T).max(0) for t, c in zip(stations, middle)])
    padded = np.pad(reach, ((2, 2), (0, 0)), "edge")
    reach = np.maximum(reach, sum(w * padded[k:k + len(reach)] for k, w in enumerate((0.1, 0.2, 0.4, 0.2, 0.1))))
    # the points stay as evenly spread round the section as they were round the sleeve
    off = np.einsum("nij,nj->ni", here(spread), np.linalg.solve(here(own_spread), (own - here(own_middle))[..., None])[..., 0])
    off /= np.maximum(np.linalg.norm(off, axis=1, keepdims=True), 1e-9)
    cos = off @ look.T
    radius = np.where(cos > 0.05, here(reach) / np.maximum(cos, 0.05), np.inf).min(1) + GAP_MM
    away, p = off @ side, centre + at[:, None] * axis + here(middle) @ side
    # and no corner of the muscles comes through its faces
    x = p + radius[:, None] * away
    normal = np.cross(x[f[:, 1]] - x[f[:, 0]], x[f[:, 2]] - x[f[:, 0]])
    f = np.where((np.einsum("ij,ij->i", normal, away[f].sum(1)) < 0)[:, None], f[:, ::-1], f)
    inner = body[(along > at.min()) & (along < at.max())]
    for _ in range(12):
        push = poking(x, f, away, inner)
        if push.max() == 0:
            break
        radius = radius + push
        x = p + radius[:, None] * away
    return x


def round_the_border(p: np.ndarray, muscle: Cover, way: np.ndarray, seam: np.ndarray, border: np.ndarray, leaf: np.ndarray) -> np.ndarray:
    """How far the seam of the two leaves of a flat muscle, seen along `way`, has to go to run round its outline, and their
    open ends (`border`) to stay within it. The leaves (`leaf`: their vertices) are first drawn out to its whole length."""
    u = np.cross(way, [0.0, 0.0, 1.0])
    u /= np.linalg.norm(u)
    plane = np.stack([u, np.cross(way, u)], 1)
    q, body = p @ plane, muscle.v @ plane
    shape = shapely.union_all(shapely.make_valid(shapely.polygons(body[muscle.f]))).buffer(8).buffer(GAP_MM - 8)
    shape = max(getattr(shape, "geoms", [shape]), key=lambda g: g.area)
    axis = np.linalg.svd(body - body.mean(0), full_matrices=False)[2][0]
    t, whole = q @ axis, body @ axis
    low, high = t[leaf].min(), t[leaf].max()
    drawn = np.interp(t, [low, high], [whole.min() + 3, whole.max() - 3]) - t
    moved = np.zeros_like(q)
    rows = seam | border
    moved[rows] = drawn[rows, None] * axis
    at = shapely.points(q + moved)
    ring = shape.exterior
    there = shapely.get_coordinates(shapely.line_interpolate_point(ring, shapely.line_locate_point(ring, at)))
    step = there - (q + moved)
    goes = seam & (np.linalg.norm(step, axis=1) < 18) | border & ~shapely.contains(shape, at)
    moved[goes] += step[goes]
    return moved @ plane.T


def lay_clavipectoral(v: np.ndarray, f: np.ndarray, label: np.ndarray, minor: Cover, subclavius: Cover, arm: list[Cover], major: list[Cover], wall: list[Cover], skin: Surface) -> np.ndarray:
    normals, _ = outwards(v, f, skin)
    corners = [np.unique(f[label == k]) for k in range(label.max() + 1)]
    size = np.bincount(label, np.linalg.norm(normals, axis=1))
    # the two leaves of the pectoralis minor are the large ones nearest to it; the sleeve of the subclavius the nearest to
    # that one; the sleeve of the arm the most lateral
    pair = [k for k in np.argsort([np.median(minor.tree.query(v[c])[0]) for c in corners]) if size[k] > 0.05 * size.sum()][:2]
    rest = [k for k in range(len(corners)) if k not in pair]
    first = min(rest, key=lambda k: np.median(subclavius.tree.query(v[corners[k]])[0]))
    second = max((k for k in rest if k != first), key=lambda k: abs(v[corners[k], 0].mean()))
    towards = {k: skin.query(v[corners[k]])[2].mean(0) for k in pair}
    way = sum((normals[label == k] * np.sign(normals[label == k] @ towards[k])[:, None]).sum(0) for k in pair)
    way /= np.linalg.norm(way)
    front, back = sorted(pair, key=lambda k: -float((v[corners[k]] @ way).mean()))
    part = lambda k: np.isin(np.arange(len(v)), corners[k])
    edges, of = unique_edges(f)
    faces = np.bincount(of.ravel(), minlength=len(edges))
    both = part(front) & part(back)
    ends = np.zeros(len(v), bool)
    ends[edges[faces == 1]] = True
    ends &= (part(front) | part(back)) & ~both
    moved = round_the_border(v, minor, way, both, ends, part(front) | part(back))
    known = both | ends
    for k, muscles in ((first, [subclavius]), (second, arm)):
        rows = part(k)
        moved[rows] = sleeve(v[rows], np.searchsorted(corners[k], f[label == k]), muscles) - v[rows]
        known |= rows
    mean, _ = averaging(f, len(v))
    x = v + spreading(moved, known, mean)
    n = np.broadcast_to(way, v.shape)
    over, below, fixed = part(front) & ~both, part(back) & ~both, part(first) | part(second)
    low, high = limits(x, n, wall, major)
    low[over] = np.maximum(low, limits(x, n, [minor], [])[0])[over]
    low[below] = -np.inf
    high[below] = np.minimum(high, limits(x, n, [], [minor])[1] + UNDER_MM - GAP_MM)[below]
    low[fixed] = high[fixed] = 0
    turned = np.where((normals @ way < 0)[:, None], f[:, ::-1], f)
    return lay(x, f, n, low, high, over | below, [(turned[label == front], minor.v)], [(turned[label == back], minor.v)])


def one_side(f: np.ndarray) -> np.ndarray:
    """The faces of a sheet turned so that all look the same way: neighbours run along their common edge in opposite ways."""
    edges, of = unique_edges(f)
    face, side = np.repeat(np.arange(len(f)), 3), of.ravel()
    way = np.sign(np.take_along_axis(f, np.array([[1, 2, 0]]).repeat(len(f), 0), 1) - f).ravel()
    order = np.argsort(side, kind="stable")
    pairs = order[np.bincount(side, minlength=len(edges))[side[order]] == 2].reshape(-1, 2)
    a, b, same = face[pairs[:, 0]], face[pairs[:, 1]], np.where(way[pairs[:, 0]] != way[pairs[:, 1]], 1, -1)
    graph = coo_matrix((np.ones(2 * len(a)), (np.r_[a, b], np.r_[b, a])), shape=(len(f),) * 2).tocsr()
    relation = coo_matrix((np.r_[same, same], (np.r_[a, b], np.r_[b, a])), shape=(len(f),) * 2).tocsr()
    sign = np.zeros(len(f), int)
    for start in range(len(f)):
        if sign[start]:
            continue
        order, before = breadth_first_order(graph, start, directed=False)
        sign[start] = 1
        for k in order[1:]:
            sign[k] = sign[before[k]] * (1 if relation[k, before[k]] > 0 else -1)
    return np.where((sign < 0)[:, None], f[:, ::-1], f)


def rings(f: np.ndarray) -> list[list[int]]:
    """The borders of a sheet whose faces all look the same way, each as its vertices in order, with the sheet on its left
    (where two borders touch in one point, each is followed round its own faces)."""
    after = {(int(t[k]), int(t[k - 2])): int(t[k - 1]) for t in f for k in range(3)}  # a side of a face -> its third corner
    left = {side for side in after if side[::-1] not in after}
    out: list[list[int]] = []
    while left:
        a, b = first = min(left)
        loop = []
        while True:
            left.discard((a, b))
            loop.append(a)
            c = after[a, b]
            for _ in range(len(f)):  # round b, from face to face, to its next open side
                if (c, b) not in after:
                    break
                c = after[c, b]
            else:
                raise SystemExit("a sheet whose faces do not all look the same way")
            a, b = b, c
            if (a, b) == first or (a, b) not in left:
                break
        out.append(loop)
    return out


def filled(f: np.ndarray, corners: int = 8) -> np.ndarray:
    """The faces of a sheet with its small holes closed (borders of at most so many vertices, but the longest)."""
    small = [r for r in sorted(rings(f), key=len)[:-1] if 3 <= len(r) <= corners]
    return np.vstack([f, *([[r[0], r[k + 1], r[k]] for k in range(1, len(r) - 1)] for r in small)])


def to_the_tendon(meshes: list[dict], report: dict) -> None:
    """The pectoral fascia over the rest of the outer face of its muscle, laterally: from the axillary fold to the tendon."""
    named: dict[str, dict] = {}
    for m in meshes:
        named.setdefault(m["sourceName"], m)
    sheet = named["Left pectoral fascia"]
    whole = weld(sheet["verts"], sheet["faces"])
    v, f = np.asarray(whole.vertices), np.asarray(whole.faces)
    across, out = np.array([np.cos(TENDON_VIEW), np.sin(TENDON_VIEW), 0.0]), np.array([np.sin(TENDON_VIEW), -np.cos(TENDON_VIEW), 0.0])
    seen = lambda p: np.stack([p @ across, p[:, 2]], 1)
    f = one_side(f)
    ring = np.array(max(rings(f), key=len))
    ring_uv = seen(v)[ring]
    own = Polygon(ring_uv).buffer(0)
    heads = [named[name] for name in PECTORAL]
    muscle = shapely.union_all(shapely.make_valid(np.concatenate([shapely.polygons(seen(m["verts"])[m["faces"]]) for m in heads])))
    shape = muscle.buffer(5).buffer(-7).buffer(2)  # without its fringes, and across the slits between its heads
    more = shape.difference(own.buffer(0.02))
    # what lies lateral to the sheet and touches it (not joined to what is under it by a strip along the border)
    more = more.buffer(-3).buffer(3.2).intersection(more)
    side = np.percentile(ring_uv[:, 0], 80)
    parts = [g for g in getattr(more, "geoms", [more]) if g.area > 60 and g.centroid.x > side and g.distance(own) < 1]
    if not parts:
        raise SystemExit("the pectoral fascia: nothing of the muscle found beside it")
    added = 0
    rng = np.random.default_rng(3)
    for part in parts:
        part = part.buffer(-0.01)
        on = np.array([Point(p).distance(part) < 0.8 for p in ring_uv])
        shared, shared_uv = ring[on], ring_uv[on]
        edge = part.exterior
        steps = np.linspace(0, edge.length, max(8, int(edge.length / CELL_MM)), endpoint=False)
        free = np.array([edge.interpolate(s).coords[0] for s in steps])
        free = free[cKDTree(shared_uv).query(free)[0] > 0.6 * CELL_MM]
        x0, y0, x1, y1 = part.bounds
        grid = np.array([(x + (CELL_MM / 2 if j % 2 else 0), y) for j, y in enumerate(np.arange(y0, y1, CELL_MM * 0.866)) for x in np.arange(x0, x1 + CELL_MM, CELL_MM)])
        grid += rng.uniform(-0.05, 0.05, grid.shape)
        inner = part.buffer(-0.55 * CELL_MM)
        grid = grid[[inner.contains(Point(p)) for p in grid]]
        uv = np.vstack([shared_uv, free, grid])
        tri = Delaunay(uv).simplices
        room = part.buffer(0.9)
        c = uv[tri].mean(1)
        tri = tri[[room.contains(Point(p)) for p in c]]
        a, b, c = uv[tri[:, 0]], uv[tri[:, 1]], uv[tri[:, 2]]
        twice = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        # (not a second time over the sheet itself: between three points of its border, or well inside it)
        well_inside, middle = own.buffer(-0.5), uv[tri].mean(1)
        over = np.array([(own if (t < len(shared)).all() else well_inside).contains(Point(p)) for t, p in zip(tri, middle)])
        tri = tri[(np.abs(twice) > 0.4) & ~over]
        new = uv[len(shared):]
        start = new[:, :1] * across + np.stack([np.zeros(len(new))] * 2 + [new[:, 1]], 1)
        far = start + (v @ out).mean() * out
        top = np.full(len(new), -np.inf)
        for m in heads:
            rows, t = Cover(m["verts"], m["faces"]).heights(far, np.broadcast_to(out, far.shape), 130.0)
            np.maximum.at(top, rows, t)
        ok = np.isfinite(top)
        top[~ok] = top[ok][cKDTree(new[ok]).query(new[~ok])[1]]
        index = np.concatenate([shared, len(v) + np.arange(len(new))])
        v = np.vstack([v, far + (top + GAP_MM)[:, None] * out])
        f = np.vstack([f, index[tri]])
        added += len(tri)
    edges, of = unique_edges(f)
    if (np.bincount(of.ravel()) > 2).any():
        raise SystemExit("the pectoral fascia: three faces on one edge")
    f = filled(one_side(f))
    used, f = np.unique(f, return_inverse=True)
    sheet["verts"], sheet["faces"] = v[used], f.reshape(-1, 3)
    report["pectoralFascia"] = {"addedCm2": round(float(sum(g.area for g in parts)) / 100, 1), "addedFaces": added}


def lay_one(left: str, side: int) -> tuple[np.ndarray, np.ndarray, dict]:
    """A sheet of SHEETS laid on its side of the body (1: left, -1: right)."""
    meshes, skin = BODY["meshes"], BODY["skin"]
    of = lambda names: [Cover(BODY["named"][x]["verts"], BODY["named"][x]["faces"]) for x in (names if side > 0 else map(right_of, names))]
    here = lambda m: (m["verts"][:, 0] * side).max() > 0
    sheet = BODY["named"][left if side > 0 else right_of(left)]
    whole = weld(sheet["verts"], sheet["faces"])
    v, f = np.asarray(whole.vertices), np.asarray(whole.faces)
    v, f, label = refined(v, f, leaves(f))
    if left in CLOTHS:
        # (the septa that the deltoid fascia sends between the bundles of the muscle are left out: they lie inside it)
        f = f[label == np.argmax(np.bincount(label, np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)))]
        used, f = np.unique(f, return_inverse=True)
        v, f = v[used], f.reshape(-1, 3)
        normals, f = outwards(v, f, skin)
        n = directions(v, f, normals, averaging(f, len(v))[0])
        bones = [m for m in meshes if m["tissue"] in ("bone", "cartilage") and m["structure"] != "forearm-bones" and here(m)]
        over = of(CLOTHS[left]) + [Cover(m["verts"], m["faces"]) for m in bones]
        low, high = limits(v, n, over, [])
        x = lay(v, f, n, low, high, np.ones(len(v), bool), [(f, np.vstack([c.points() for c in over]))])
    elif left == CLAVIPECTORAL:
        names = set(WALL if side > 0 else map(right_of, WALL))
        wall = [Cover(m["verts"], m["faces"]) for m in meshes if here(m) and (m["sourceName"] in names or (re.search(r"\brib\b", m["sourceName"]) and "first" not in m["sourceName"]))]
        x = lay_clavipectoral(v, f, label, *of([MINOR, SUBCLAVIUS]), of(ARM), of(PECTORAL), wall, skin)
    else:
        normals, f = outwards(v, f, skin)
        n = np.broadcast_to(normals.sum(0) / np.linalg.norm(normals.sum(0)), v.shape)
        under = of(LUMBAR_COVER)
        low, high = limits(v, n, [], under)
        x = lay(v, f, n, low, high, np.zeros(len(v), bool), [], [(f, np.vstack([c.v for c in under]))])
    moved = np.linalg.norm(x - v, axis=1)
    return x, f, {"movedMm": round(float(moved.max()), 1), "meanMm": round(float(moved.mean()), 1)}


BODY: dict = {}  # what the processes of `lay_fasciae` share


def lay_fasciae(meshes: list[dict], skin: Surface, report: dict) -> None:
    named: dict[str, dict] = {}
    for m in meshes:
        named.setdefault(m["sourceName"], m)
    BODY.update(meshes=meshes, skin=skin, named=named)
    tasks = [(left, side) for left in SHEETS for side in (1, -1)]
    with ProcessPoolExecutor(4, mp_context=get_context("fork")) as pool:
        done = list(pool.map(lay_one, *zip(*tasks)))
    BODY.clear()
    told = {}
    for (left, side), (v, f, moved) in zip(tasks, done):
        name = left if side > 0 else right_of(left)
        named[name].update(verts=v, faces=f, derived=NOTE)
        told[name] = moved
    report["fasciae"] = told
