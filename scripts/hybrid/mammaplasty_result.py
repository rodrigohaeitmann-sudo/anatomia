#!/usr/bin/env python3
"""Tissue rearrangement and expected result of a mammaplasty (docs/plano-mamoplastia.md, fase 4).

Library of build_mammaplasty_steps.py. Three pieces of machinery:

1. Result state. The breast that is left, after the resection, is that of rest brought down by the flow of the ptotic
   states until its nipple sits at a chosen height above the fold, grown (or shrunk) about its nipple until its mound
   has the volume that remains, and rounded as their pouch is (`state_map`, `result_state`). The lower pole is as long
   as makes it round seen from the front: its width over its length is that measured after these operations. In the
   coordinates of the rest breast the nipple-areola complex is back home: it is the tissue round it that was taken away.
2. Skin patch. The skin of the operated breast is meshed in the rest chart, in isotropic coordinates about the
   nipple (`Rest`), by a conforming Delaunay triangulation of the whole patch whose edges include the lines of
   the marking (`SkinPatch`): what is excised, the de-epithelialised skin of the pedicle, the areola and the
   skin that stays are separate, labelled regions, with a skirt of trunk skin round the outline.
3. Closure. The skin that stays is mapped so that the pattern closes (`Closure`): the opening of the areola
   goes round the areola, the vertical limbs meet under it, the horizontal limbs go to the fold and the outline
   stays where it is. Near the sutures the map is harmonic (mean value weights); about the nipple it is solved
   in polar coordinates; the two are blended by the distance to the nipple, which keeps every triangle the
   right way round. Deeper tissue follows its skin.
"""
from __future__ import annotations

import numpy as np
import shapely
from scipy import sparse
from scipy.ndimage import map_coordinates
from scipy.optimize import brentq, linprog
from scipy.sparse.linalg import spsolve
from scipy.spatial import Delaunay
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

import build_breast as bb
from meshio_utils import halve_edges, unique_edges  # noqa: F401 (the steps reach them through this module)
from surface import slice_segments

RREF, CELL = bb.RREF, bb.CELL
# The growth of the breast that is left, a flow about its nipple: so a breast that is round stays round. (Growing as the
# ptotic breasts do, down from the fold and least above, it came out as a slab with a straight base and two corners.)
# `width`: the share of the growth in depth that it gets; above the nipple the tissue goes up by `upper` of what it goes
# down below it (one passes into the other over `blendMm` to either side), less and less up to `fadeMm` over it.
GROWTH = {"width": 0.8, "upper": 0.4, "blendMm": 45.0, "fadeMm": 190.0, "steps": 6}
# its pouch hangs less than a ptotic one, and is rounded less
ROUND = {**bb.ROUND, **{key: 0.45 * bb.ROUND[key] for key in ("depth", "length", "narrow", "most", "lean")}}
STANDS = 15.0  # mm: skin that stands more than this out of the wall belongs to the breast seen from the front (lower_pole)


# --------------------------------------------------------------------------------------------------
# 1. result state
# --------------------------------------------------------------------------------------------------
def grown(breast: bb.Breast, u, a, d, level, growth: dict, fade):
    """Tissue at (u, a, d) after the growth of the breast that is left (RK4 over unit time: it cannot fold the tissue, and
    the wall keeps its place). `level`: the height of the nipple over the hinge of each column."""
    um = round(float(breast.ch.nipple[0]), 2)
    wide, long, deep = (np.log(growth[key]) for key in ("width", "length", "depth"))

    def velocity(u, a, d):
        taper = breast.taper(u)
        free = bb.smoothstep(d / bb.GROWTH["shear"]) * taper
        over = a - level
        share = GROWTH["upper"] + (1 - GROWTH["upper"]) * bb.smootherstep((GROWTH["blendMm"] - over) / (2 * GROWTH["blendMm"]))
        return wide * free * (u - um), long * free * share * (1 - bb.smootherstep(over / GROWTH["fadeMm"])) * over, d * deep * taper * fade

    h = 1.0 / GROWTH["steps"]
    step = lambda k, t: (u + t * k[0], a + t * k[1], np.maximum(d + t * k[2], 0))  # noqa: E731
    for _ in range(GROWTH["steps"]):
        k1 = velocity(u, a, d)
        k2 = velocity(*step(k1, h / 2))
        k3 = velocity(*step(k2, h / 2))
        k4 = velocity(*step(k3, h))
        u, a, d = step([(p + 2 * q + 2 * r + s) / 6 for p, q, r, s in zip(k1, k2, k3, k4)], h)
    return u, a, d


def state_map(breast: bb.Breast, q: np.ndarray, state: dict) -> np.ndarray:
    """Chart points (u, v, r) carried from rest to the breast that is left: `descent` (mm), `growth` about the nipple, whose
    height in the chart is `level`, and the `pouch` that is made round (none: as it is before that)."""
    u, v, r = q[:, 0], q[:, 1], q[:, 2]
    d = r - breast.base(u, v)
    gate = breast.gate(u, v)
    sel = (d > 0) & (gate > bb.NOTHING)
    amp = breast.taper(u[sel])
    fade = bb.smootherstep(breast.thickness(u[sel], v[sel]) / bb.GROWTH["fadeMm"])
    hinge = breast.curve("hinge", u[sel])
    a, dd = bb.flow_advance(v[sel] - hinge, d[sel], np.where(amp > bb.NOTHING, amp, 0.0), breast.curve("top", u[sel]) - hinge, 0.0, state["descent"])
    u2, a2, d2 = grown(breast, u[sel], a, dd, state["level"] - hinge, state["growth"], fade)
    v2 = hinge + a2
    if state.get("pouch"):
        u2, v2, d2 = bb.round_pouch(breast, state["pouch"], u2, v2, d2, ROUND)
    moved = q.copy()
    moved[sel] = np.stack([u2, v2, breast.base(u2, v2) + d2], 1)
    moved[sel] = q[sel] + gate[sel][:, None] * (moved[sel] - q[sel])
    return moved


def mound(breast: bb.Breast, state: dict) -> tuple[float, float]:
    """Volume (mL) of the mound in a state (rest volume elements times the Jacobian of the map) and the smallest
    determinant of that map in it (negative: tissue turned over)."""
    ch = breast.ch
    lo, hi = breast.reach
    step, layers, h = 3.0, 8, 0.05  # a wider difference turns the determinant over where the map bends tightly
    U, V = np.meshgrid(np.arange(lo, hi + step, step), np.arange(breast.fold.min() - 6, breast.top.max() + 6, step), indexing="ij")
    U, V = U.ravel(), V.ravel()
    skin = map_coordinates(breast.RS, [(U - bb.U_RANGE[0]) / CELL, (V - bb.V_RANGE[0]) / CELL], order=1, mode="nearest")
    wall = breast.base(U, V)
    keep = (skin - wall > 0.5) & (breast.taper(U) > 1e-4)
    U, V, skin, wall = U[keep], V[keep], skin[keep], wall[keep]
    t = (np.arange(layers) + 0.5) / layers
    r = wall[:, None] + (skin - wall)[:, None] * t[None, :]
    q = np.stack([np.repeat(U, layers), np.repeat(V, layers), r.ravel()], 1)
    dv = step * step * np.repeat((skin - wall) / layers, layers) * q[:, 2] / RREF
    p = ch.to_model(q)
    moved = [ch.to_model(state_map(breast, ch.to_chart(p + o), state)) for o in (np.zeros(3), np.array([h, 0, 0]), np.array([0, h, 0]), np.array([0, 0, h]))]
    jac = np.stack([(moved[i] - moved[0]) / h for i in (1, 2, 3)], -1)
    det = np.linalg.det(jac)
    return float((dv * np.abs(det)).sum()) / 1000, float(det.min())


def lower_pole(breast: bb.Breast, state: dict) -> tuple[float, float]:
    """The lower pole of the breast seen from the front, as Swanson measures it (mm): its length, from the level of the nipple,
    which is where the breast stands out most, down to its lowest point, and its width half way between the two. The width
    over the length is 1.73 for a half circle; above 2 the lower pole looks boxy."""
    ch = breast.ch
    if not hasattr(breast, "front_skin"):
        pos, idx = bb.mesh(bb.SKIN)
        chart = ch.to_chart(pos)
        near = (chart[:, 0] > 0) & (chart[:, 0] < 235) & (chart[:, 1] > -180) & (chart[:, 1] < 190)
        used, tri = np.unique(idx[near[idx].all(1)], return_inverse=True)
        breast.front_skin = chart[used], tri.reshape(-1, 3)
    chart, tri = breast.front_skin
    level = float(ch.to_model(state_map(breast, ch.nipple[None], state))[0, 1])
    return front_pole(breast, state_map(breast, chart, state), tri, level)


def front_pole(breast: bb.Breast, chart: np.ndarray, tri: np.ndarray, level: float) -> tuple[float, float]:
    """`lower_pole` of a surface of skin: its points in the chart, its triangles, the height of the nipple (model mm)."""
    p, stands = breast.ch.to_model(chart), chart[:, 2] - breast.base(chart[:, 0], chart[:, 1]) - STANDS

    def border(ends: np.ndarray, out: np.ndarray) -> np.ndarray:
        """Of segments (n, 2) with `out` at their ends: the values at the ends that stand out and where `out` is nought."""
        cut = (out[:, 0] > 0) != (out[:, 1] > 0)
        t = out[cut, 0] / (out[cut, 0] - out[cut, 1])
        return np.r_[ends[out > 0], ends[cut, 0] + t * (ends[cut, 1] - ends[cut, 0])]

    edges, _ = unique_edges(tri)
    lowest = border(p[edges, 1], stands[edges]).min()
    section = slice_segments(np.c_[p, stands], tri, 1, (level + lowest) / 2)
    across = border(section[:, :, 0], section[:, :, 3])
    return float(np.ptp(across)), level - float(lowest)


def result_state(breast: bb.Breast, volume_ml: float, nipple_above_fold: float, ratio: float, rounds: int = 12) -> dict:
    """The state whose mound has `volume_ml`, whose nipple is `nipple_above_fold` mm above the fold and whose lower pole,
    seen from the front, is `ratio` times as wide as long (`lower_pole`)."""
    ch, level = breast.ch, nipple_level(breast, nipple_above_fold)
    state = {"descent": 35.0, "level": level, "growth": {"depth": 1.2, "width": 1.16, "length": 1.2}, "pouch": None}

    def settle(put, value, now: float, reach: float, ends: tuple[float, float], target: float, close: float) -> None:
        """Puts the value that gives `target` (Brent): looked for within `reach` of the present one, then between `ends`;
        if none does, the end that comes nearer to it."""
        def off(x: float) -> float:
            put(x)
            return value() - target

        for lo, hi in ((max(ends[0], now - reach), min(ends[1], now + reach)), ends):
            if off(lo) * off(hi) < 0:
                return put(brentq(off, lo, hi, xtol=close))
        put(min(ends, key=lambda x: abs(off(x))))

    def descend(x: float) -> None:
        state["descent"] = round(x, 2)

    def swell(k: float) -> None:
        state["growth"] |= {"depth": round(1 + k, 4), "width": round(1 + GROWTH["width"] * k, 4)}

    def lengthen(x: float) -> None:
        state["growth"]["length"] = round(x, 4)

    for turn in range(rounds):
        if turn < rounds // 2:  # its box is told in steps of the chart: held for the last turns, or they would not settle
            state["pouch"] = breast.pouch(lambda chart: state_map(breast, chart, {**state, "pouch": None}))
        settle(descend, lambda: float(state_map(breast, ch.nipple[None], state)[0, 1]), state["descent"], 2.0, (0.0, 70.0), level, 0.005)
        settle(swell, lambda: mound(breast, state)[0], state["growth"]["depth"] - 1, 0.05, (-0.35, 1.8), volume_ml, 2e-4)
        settle(lengthen, lambda: float(np.divide(*lower_pole(breast, state))), state["growth"]["length"], 0.08, (0.6, 2.4), ratio, 2e-4)
        if turn >= rounds // 2 and solved(breast, state, volume_ml, nipple_above_fold, ratio, 0.5):
            break
    return state


def nipple_level(breast: bb.Breast, above_fold: float) -> float:
    """Height in the chart of a nipple that lies `above_fold` mm above the fold."""
    return round(float(np.interp(breast.ch.nipple[0], breast.ch.us, breast.fold)) + above_fold, 2)


def solved(breast: bb.Breast, state: dict, volume_ml: float, nipple_above_fold: float, ratio: float, tolerance: float = 1.0) -> bool:
    """Whether a state is what `result_state` looks for: that volume (within 2 mL), its nipple at that height above the fold
    (0.4 mm) and a lower pole of that shape (0.02), all times `tolerance`."""
    level = nipple_level(breast, nipple_above_fold)
    nipple = float(state_map(breast, breast.ch.nipple[None], state)[0, 1])
    if state["level"] != level or abs(nipple - level) >= 0.4 * tolerance:
        return False
    return abs(float(np.divide(*lower_pole(breast, state))) - ratio) < 0.02 * tolerance and abs(mound(breast, state)[0] - volume_ml) < 2.0 * tolerance


def to_json(state: dict) -> dict:
    """A state as it is kept in the data of its technique (from_json reads it back)."""
    return {**state, "pouch": {key: value.tolist() if isinstance(value, np.ndarray) else value for key, value in state["pouch"].items()}}


def from_json(state: dict) -> dict:
    return {**state, "pouch": {key: np.array(value) if isinstance(value, list) else value for key, value in state["pouch"].items()}}


# --------------------------------------------------------------------------------------------------
# 2. skin patch
# --------------------------------------------------------------------------------------------------
class Rest:
    """The rest chart of the operated breast in isotropic coordinates about the nipple: ((u - um) kappa, v), where
    kappa is the skin radius at the nipple over RREF (so that 1 unit is about 1 mm of skin there). The outline of the
    breast skin (fold, sides, top of every column) is star-shaped about the nipple."""

    def __init__(self, st) -> None:
        self.st = st
        self.kappa = float(st.skin_r(np.array([st.um]), np.array([0.0]))[0]) / RREF
        outline = np.vstack([np.c_[st.us, st.V[:, -1]], np.c_[st.us[::-1], st.V[::-1, 0]]])
        self.domain = Polygon(self.iso(outline)).buffer(0).simplify(0.05)
        self.ring = LineString(np.array(self.domain.exterior.coords))

    def iso(self, uv) -> np.ndarray:
        uv = np.atleast_2d(np.asarray(uv, float))
        return np.c_[(uv[:, 0] - self.st.um) * self.kappa, uv[:, 1]]

    def uv(self, iso) -> np.ndarray:
        iso = np.atleast_2d(np.asarray(iso, float))
        return np.c_[self.st.um + iso[:, 0] / self.kappa, iso[:, 1]]

    def carry(self, chart_xs, step: float = 1.0) -> np.ndarray:
        """A polyline of the standing chart (X, s) in isotropic rest coordinates: densified to follow the map, then
        simplified (0.05 mm) so that the mesh made on it is not a fan of slivers."""
        line = LineString(np.asarray(chart_xs, float))
        dense = np.array([line.interpolate(d).coords[0] for d in np.arange(0, line.length, step)] + [line.coords[-1]])
        return np.array(LineString(self.iso(self.st.skin(dense)[:, :2])).simplify(0.05).coords)

    def standing(self, iso, lift: float = 0.0) -> np.ndarray:
        """Model-space points (mm) of the standing breast for isotropic rest points on the skin."""
        uv = self.uv(iso)
        return self.st.model(np.c_[uv, self.st.skin_r(uv[:, 0], uv[:, 1]) + lift])

    def true_length(self, iso) -> np.ndarray:
        """Cumulative length of a polyline measured on the standing skin."""
        model = self.standing(iso)
        return np.r_[0, np.cumsum(np.linalg.norm(np.diff(model, axis=0), axis=1))]

    def snap(self, point) -> np.ndarray:
        return np.array(self.ring.interpolate(self.ring.project(Point(point))).coords[0])

    def outline_between(self, start, end, below: bool = True) -> np.ndarray:
        """The outline from `start` to `end` (both snapped onto it), along the bottom (the fold) or the top."""
        length = self.ring.length
        a, b = self.ring.project(Point(start)), self.ring.project(Point(end))
        coords = np.array(self.ring.coords)
        flat = np.r_[0, np.cumsum(np.linalg.norm(np.diff(coords, axis=0), axis=1))]

        def path(p, q):  # forward along the ring from p to q
            if q < p:
                q += length
            d = np.r_[p, flat[(flat > p) & (flat < q)], flat[(flat + length > p) & (flat + length < q)] + length, q]
            d = np.unique(d)
            return np.array([self.ring.interpolate(t % length).coords[0] for t in d])

        one, other = path(a, b), path(b, a)[::-1]
        pick = one if (one[:, 1].mean() < other[:, 1].mean()) == below else other
        return pick


def interpolator(points: np.ndarray, tri: np.ndarray, values: np.ndarray):
    """Function: plane points -> `values` of the vertices interpolated in the triangle that holds each point; off the
    mesh, those of the nearest vertex."""
    from matplotlib.tri import Triangulation
    from scipy.spatial import cKDTree

    find = Triangulation(points[:, 0], points[:, 1], tri).get_trifinder()
    tree = cKDTree(points)

    def at(where: np.ndarray) -> np.ndarray:
        where = np.atleast_2d(np.asarray(where, float))
        out = values[tree.query(where)[1]]
        face = find(where[:, 0], where[:, 1])
        inside = face >= 0
        a, b, c = (tri[face[inside], k] for k in range(3))
        ab, ac, ap = points[b] - points[a], points[c] - points[a], where[inside] - points[a]
        det = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
        wb = (ap[:, 0] * ac[:, 1] - ap[:, 1] * ac[:, 0]) / det
        wc = (ab[:, 0] * ap[:, 1] - ab[:, 1] * ap[:, 0]) / det
        out[inside] = (1 - wb - wc)[:, None] * values[a] + wb[:, None] * values[b] + wc[:, None] * values[c]
        return out

    return at


def swap_edges(tri: np.ndarray, locked: np.ndarray, spaces: list, normals: list, planes: list, bend: float = 40.0, rounds: int = 60) -> tuple[np.ndarray, int]:
    """Swaps the diagonal of the two triangles of an edge where the angles that face it add up to more than 180 degrees, as
    Delaunay does, measured in all of `spaces` at once (the vertices in space, one array per state of the same skin: side
    by side their coordinates are one surface, whose lengths are those of all the states added up). A skin that stretches
    one way standing and another in the result, halved wherever it is long in either, would otherwise end as needles in
    both. `normals`: those of the surface at the vertices, per state: where it bends more than `bend` degrees inside the
    pair the other diagonal would cut across the bend, and the edge stays. `locked`: edges (pairs of vertices, sorted) that
    stay whatever their shape; `planes`: the charts where no triangle may turn over, each a function that gives the signed
    areas of triangles there. Returns the triangles and the count."""
    tri = tri.copy()
    size = int(max(tri.max(), locked.max() if len(locked) else 0)) + 1
    code = np.array([size, 1])
    kept = np.sort(locked[:, 0].astype(np.int64) * size + locked[:, 1]) if len(locked) else np.zeros(0, np.int64)
    together = np.hstack(spaces)
    limit = float(np.cos(np.radians(bend)))

    def cotangent(apex: np.ndarray, one: np.ndarray, other: np.ndarray) -> np.ndarray:
        u, v = together[one] - together[apex], together[other] - together[apex]
        dot = np.einsum("ij,ij->i", u, v)
        return dot / np.sqrt(np.maximum(np.einsum("ij,ij->i", u, u) * np.einsum("ij,ij->i", v, v) - dot**2, 1e-12))

    def smooth(corners: np.ndarray) -> np.ndarray:
        """Whether the surface keeps its direction over the four corners, in every state."""
        fine = np.ones(len(corners), bool)
        for n in normals:
            at = n[corners]
            for i in range(4):
                for j in range(i):
                    fine &= np.einsum("ij,ij->i", at[:, i], at[:, j]) > limit
        return fine

    total = 0
    for _ in range(rounds):
        directed = tri[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
        key = np.sort(directed, 1).astype(np.int64) @ code
        order = np.argsort(key, kind="stable")
        pair = np.nonzero(key[order][1:] == key[order][:-1])[0]
        one, two = order[pair], order[pair + 1]
        free = ~np.isin(key[one], kept)
        one, two = one[free], two[free]
        a, b = directed[one].T
        c, d = tri[one // 3, (one + 2) % 3], tri[two // 3, (two + 2) % 3]
        gain = -(cotangent(c, a, b) + cotangent(d, a, b))
        ask = np.nonzero(gain > 0.02)[0]
        first, second = np.stack([c, a, d], 1), np.stack([d, b, c], 1)
        made = np.sort(np.stack([c, d], 1), 1).astype(np.int64) @ code
        ask = ask[~np.isin(made[ask], key) & smooth(np.stack([a, b, c, d], 1)[ask])]
        ask = ask[np.all([(areas(first[ask]) > 1e-3) & (areas(second[ask]) > 1e-3) for areas in planes], axis=0)]
        if not len(ask):
            break
        # each triangle takes part in one swap of a round: that of its most obtuse pair
        ask = ask[np.argsort(-gain[ask], kind="stable")]
        rank = np.full(len(tri), len(ask))
        np.minimum.at(rank, one[ask] // 3, np.arange(len(ask)))
        np.minimum.at(rank, two[ask] // 3, np.arange(len(ask)))
        go = ask[(rank[one[ask] // 3] == np.arange(len(ask))) & (rank[two[ask] // 3] == np.arange(len(ask)))]
        go = go[np.unique(made[go], return_index=True)[1]]
        tri[one[go] // 3], tri[two[go] // 3] = first[go], second[go]
        total += len(go)
    return tri, total


def surface_normals(surface, at: np.ndarray, step: float = 0.2) -> np.ndarray:
    """Unit normals of the surface that `surface` makes from the plane, at the plane points `at`."""
    dx, dy = (surface(at + d) - surface(at - d) for d in (np.array([step, 0.0]), np.array([0.0, step])))
    n = np.cross(dx, dy)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def off_course(ends: np.ndarray, middle: np.ndarray, chord: float, longest: float, shortest: float = 0.0) -> np.ndarray:
    """How much every edge asks to be halved (more than 1: it does). ends: (n, 2, 3), the two ends in space; middle:
    (n, 3), where the surface is half-way along the edge. An edge asks when the surface there lies more than `chord` mm
    off it, or when it is longer than `longest` mm; never when it is shorter than `shortest`. (A middle further along the
    edge is no fault of its shape.)"""
    way = ends[:, 1] - ends[:, 0]
    length = np.linalg.norm(way, axis=1)
    unit = way / np.maximum(length, 1e-9)[:, None]
    offset = middle - ends[:, 0]
    along = np.einsum("ij,ij->i", offset, unit)
    off = np.linalg.norm(offset - along[:, None] * unit, axis=1)
    return np.where(length < shortest, 0.0, np.maximum(off / chord, length / longest))


def off_face(place: np.ndarray, source: np.ndarray, tri: np.ndarray, surface, shortest: float, light: float, turn: float) -> tuple[np.ndarray, np.ndarray]:
    """How much every triangle asks to be cut across because it is turned from the surface it stands for (more than 1: it
    does), and which of its edges (ab, bc, ca) is the longest. place: the vertices in space; source: in the plane from
    which `surface` makes them. The light of the viewer comes from the triangles, averaged at every vertex by their area: a
    needle a few tenths of a millimetre wide can lie close to the surface and look anywhere. Cut are the triangles turned
    more than `turn` degrees round a vertex whose light is off by more than `light`, if longer than `shortest` mm."""

    def degrees(one: np.ndarray, other: np.ndarray) -> np.ndarray:
        return np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", one, other) / np.maximum(np.linalg.norm(one, axis=1), 1e-12), -1.0, 1.0)))

    corners = place[tri]
    sides = np.linalg.norm(np.roll(corners, -1, 1) - corners, axis=2)
    longest = sides.argmax(1)
    p, q = source[tri[:, 1]] - source[tri[:, 0]], source[tri[:, 2]] - source[tri[:, 0]]
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]) * np.sign(p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0])[:, None]
    used = np.unique(tri)
    sums = np.zeros_like(place)
    for k in range(3):
        np.add.at(sums, tri[:, k], normal)
    off = np.zeros(len(place))
    off[used] = degrees(sums[used], surface_normals(surface, source[used]))
    ask = degrees(normal, surface_normals(surface, source[tri].mean(1))) / turn
    ask[(off[tri].max(1) < light) | (sides.max(1) < shortest)] = 0.0
    return ask, longest


class SkinPatch:
    """Skin of the operated breast, triangulated in the isotropic rest chart so that every border of a region is made
    of mesh edges (conforming Delaunay: a constraint segment missing from the triangulation is split until it shows
    up). The standing chart, where the marking is drawn, squeezes the skin near the ends of the fold; triangles made
    in the rest chart are well shaped and stay so in every state of the breast map.

    regions: [(label, isotropic polygon or None)] tried in order on the centroid of every triangle; None matches all.
    lines: {name: isotropic polyline}; their vertices know their fraction of the line's length on the standing skin."""

    def __init__(self, rest: Rest, regions: list, lines: dict, spacing: float = 3.5, lift: float = 0.15, segment: float = 2.5, measure: str = "standing", skirt: float = 0.0) -> None:
        self.rest = rest
        self.st = rest.st
        self.domain = rest.domain
        # a skirt of trunk skin round the breast outline joins the patch to the skin that stays as it is
        self.mesh_domain = self.domain.buffer(skirt).simplify(0.05) if skirt > 0 else self.domain
        self.regions = [(label, None if shape is None else shape.intersection(self.domain).buffer(0)) for label, shape in regions]
        self.lines = {}
        for name, iso in lines.items():
            iso = np.asarray(iso, float)
            # fractions along a line: of its length on the standing skin, or in the rest chart, where the closure is solved
            length = rest.true_length(iso) if measure == "standing" else np.r_[0, np.cumsum(np.linalg.norm(np.diff(iso, axis=0), axis=1))]
            self.lines[name] = {"iso": iso, "true": length, "geom": LineString(iso)}
        rings = []
        for _, shape in self.regions:
            if shape is None or shape.is_empty:
                continue
            for g in getattr(shape, "geoms", [shape]):
                rings += [g.exterior, *g.interiors]
        rings += [line["geom"] for line in self.lines.values()]
        frames = [self.domain.exterior] + ([self.mesh_domain.exterior] if skirt > 0 else [])
        linework = unary_union([shapely.set_precision(g, 0.005) for g in [*frames, *rings]]).intersection(self.mesh_domain.buffer(1e-6))
        linework = shapely.segmentize(linework, segment)
        index: dict[tuple[int, int], list[int]] = {}
        points: list[tuple[float, float]] = []
        merge = 0.005

        def vertex(p) -> int:
            key = (int(np.floor(p[0] / merge)), int(np.floor(p[1] / merge)))
            for du in (-1, 0, 1):
                for dv in (-1, 0, 1):
                    for q in index.get((key[0] + du, key[1] + dv), ()):
                        if abs(points[q][0] - p[0]) < merge and abs(points[q][1] - p[1]) < merge:
                            return q
            index.setdefault(key, []).append(len(points))
            points.append((float(p[0]), float(p[1])))
            return len(points) - 1

        segments = set()
        for line in getattr(linework, "geoms", [linework]):
            if line.geom_type != "LineString":
                continue
            coords = np.array(line.coords)
            for p0, p1 in zip(coords[:-1], coords[1:]):
                i, j = vertex(p0), vertex(p1)
                if i != j:
                    segments.add((min(i, j), max(i, j)))
        minx, miny, maxx, maxy = self.mesh_domain.bounds
        gx, gy = np.meshgrid(np.arange(minx, maxx + spacing, spacing), np.arange(miny, maxy + spacing, spacing))
        grid = np.c_[gx.ravel(), gy.ravel()]
        clear = self.mesh_domain.buffer(-0.55 * spacing).difference(linework.buffer(0.55 * spacing))
        first_grid = len(points)
        for q in grid[shapely.contains_xy(clear, grid[:, 0], grid[:, 1])]:
            vertex(q)
        last_grid = len(points)
        for _ in range(40):
            pts = np.array(points)
            tri = Delaunay(pts).simplices
            edges = set(map(tuple, np.sort(np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), 1).tolist()))
            missing = [seg for seg in segments if seg not in edges]
            if not missing:
                break
            for i, j in missing:
                segments.discard((i, j))
                m = vertex((pts[i] + pts[j]) / 2)
                segments.add((min(i, m), max(i, m)))
                segments.add((min(j, m), max(j, m)))
        else:
            raise RuntimeError(f"skin patch: {len(missing)} segments still missing")
        pts = np.array(points)
        a, b, c = pts[tri[:, 0]], pts[tri[:, 1]], pts[tri[:, 2]]
        area = (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]
        longest = np.max(np.stack([np.hypot(*(b - a).T), np.hypot(*(c - b).T), np.hypot(*(a - c).T)]), 0)
        centre = pts[tri].mean(1)
        keep = (np.abs(area) > 1e-4 * longest**2) & shapely.contains_xy(self.mesh_domain, centre[:, 0], centre[:, 1])
        tri, centre, area = tri[keep], centre[keep], area[keep]
        tri[area < 0] = tri[area < 0][:, ::-1]
        # a triangle with its three corners on lines would be flat in any map that straightens those lines: split it
        on_line = np.ones(len(pts), bool)
        on_line[first_grid:last_grid] = False
        ears = on_line[tri].all(1)
        if ears.any():
            extra = centre[ears]
            base = len(pts)
            new = np.arange(base, base + len(extra))
            a_, b_, c_ = tri[ears, 0], tri[ears, 1], tri[ears, 2]
            tri = np.vstack([tri[~ears], np.c_[a_, b_, new], np.c_[b_, c_, new], np.c_[c_, a_, new]])
            pts = np.vstack([pts, extra])
            centre = pts[tri].mean(1)
        within = shapely.contains_xy(self.domain, centre[:, 0], centre[:, 1])
        labels = np.array([next((label for label, shape in self.regions if shape is None or shape.contains(Point(q))), "") if ok else "skirt" for q, ok in zip(centre, within)])
        keep = labels != ""
        used = np.unique(tri[keep])
        remap = -np.ones(len(pts), int)
        remap[used] = np.arange(len(used))
        self.iso = pts[used]
        self.tri = remap[tri[keep]]
        self.label = labels[keep]
        self.lift = lift
        self.place()

    def place(self) -> None:
        """What follows from where the vertices are: their rest chart, the standing skin and which lie on the outline."""
        self.rest_uv = self.rest.uv(self.iso)
        self.rest_chart = np.c_[self.rest_uv, self.st.skin_r(self.rest_uv[:, 0], self.rest_uv[:, 1]) + self.lift]
        self.standing = self.st.model(self.rest_chart)  # model space, mm
        self.on_outline = shapely.distance(self.domain.exterior, shapely.points(self.iso)) < 0.01

    def halve(self, edges: np.ndarray, of_tri: np.ndarray, marked: np.ndarray, size: np.ndarray) -> np.ndarray:
        """Halves the marked edges (unique_edges of `tri`). The new vertices come after the others, in the order of their
        edges; returns the two ends of each."""
        parents = edges[marked]
        self.tri, origin = halve_edges(self.tri, of_tri, marked, size, len(self.iso))
        self.label = self.label[origin]
        self.iso = np.vstack([self.iso, self.iso[parents].mean(1)])
        self.place()
        return parents

    def swap(self, label: str, spaces: list, normals: list, planes: list) -> int:
        """swap_edges within a region; the edges along the lines of the marking stay."""
        own = np.nonzero(self.label == label)[0]
        if not len(own):
            return 0
        edges, _ = unique_edges(self.tri[own])
        on = np.zeros(len(edges), bool)
        for name in self.lines:
            member = np.zeros(len(self.iso), bool)
            member[self.on_line(name)[0]] = True
            on |= member[edges].all(1)
        self.tri[own], count = swap_edges(self.tri[own], edges[on], spaces, normals, planes)
        return count

    def faces(self, *labels: str) -> np.ndarray:
        return self.tri[np.isin(self.label, labels)]

    def on_line(self, name: str, tol: float = 0.01) -> tuple[np.ndarray, np.ndarray]:
        """Vertices on a named line and their fraction of its length on the standing skin."""
        line = self.lines[name]
        geom = line["geom"]
        flat = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line["iso"], axis=0), axis=1))]
        points = shapely.points(self.iso)
        hit = np.nonzero(shapely.distance(geom, points) < tol)[0]
        return hit, np.interp(shapely.line_locate_point(geom, points[hit]), flat, line["true"]) / line["true"][-1]


# --------------------------------------------------------------------------------------------------
# 3. closure
# --------------------------------------------------------------------------------------------------
def mean_value_solve(points: np.ndarray, tri: np.ndarray, fixed: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Harmonic-like map with mean value weights (always positive: no folds when the fixed boundary is convex).
    points: (n, 3) geometry; fixed: boolean per vertex; values: (n, k) with the prescribed values on fixed vertices."""
    n = len(points)
    rows, cols, vals = [], [], []
    for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        i, j, k = tri[:, a], tri[:, b], tri[:, c]
        e1, e2 = points[j] - points[i], points[k] - points[i]
        l1, l2 = np.linalg.norm(e1, axis=1), np.linalg.norm(e2, axis=1)
        cos = np.clip((e1 * e2).sum(1) / np.maximum(l1 * l2, 1e-12), -1, 1)
        half_tan = np.sqrt((1 - cos) / np.maximum(1 + cos, 1e-9))
        rows += [i, i]
        cols += [j, k]
        vals += [half_tan / np.maximum(l1, 1e-9), half_tan / np.maximum(l2, 1e-9)]
    w = sparse.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()
    lap = sparse.diags(np.asarray(w.sum(1)).ravel()) - w
    free = ~fixed
    out = values.astype(float).copy()
    rhs = -lap[free][:, fixed] @ values[fixed]
    out[free] = spsolve(lap[free][:, free].tocsc(), rhs).reshape(-1, values.shape[1])
    return out


def signed_areas(points: np.ndarray, tri: np.ndarray) -> np.ndarray:
    a, b, c = (points[tri[:, k]] for k in range(3))
    return (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]


def relax(rest: np.ndarray, tri: np.ndarray, fixed: np.ndarray, slide: np.ndarray, curve_of: np.ndarray, curves: list, target: np.ndarray, areola: "Rim", rounds: int = 600, threshold: float = 0.2):
    """Local Laplacian relaxation round triangles that the closure turned over or squashed (below a fifth of their
    rest area): free vertices move to the mean of their neighbours (round the areola next to it, never into it), vertices
    of the marking (`slide`) do the same and are put back on their suture line. Returns the positions, how many triangles
    needed it and how far (at most) a vertex of the marking slid along its line."""
    target = target.copy()
    start = target.copy()
    reference = signed_areas(rest, tri)
    neighbours: list[set[int]] = [set() for _ in range(len(rest))]
    for a, b, c in tri:
        neighbours[a] |= {b, c}
        neighbours[b] |= {a, c}
        neighbours[c] |= {a, b}
    first = None
    for _ in range(rounds):
        area = areola.areas(target, tri)
        bad = np.nonzero(area * np.sign(reference) < threshold * np.abs(reference))[0]
        if first is None:
            first = len(bad)
        if not len(bad):
            break
        ring = set(tri[bad].ravel())
        ring |= {n for v in list(ring) for n in neighbours[v]}
        for v in ring:
            if fixed[v] and not slide[v]:
                continue
            mean = areola.middle(target[list(neighbours[v])][None])[0]
            if slide[v]:
                line = curves[curve_of[v]]
                mean = np.array(line.interpolate(line.project(Point(mean))).coords[0])
            target[v] = mean
    moved = np.linalg.norm(target - start, axis=1)
    return target, int(first or 0), float(moved[slide].max()) if slide.any() else 0.0


def turned_back(rest: np.ndarray, tri: np.ndarray, fixed: np.ndarray, target: np.ndarray, areola: "Rim", rounds: int = 120) -> np.ndarray:
    """What `relax` leaves turned over: in a strip of skin a few millimetres wide that becomes the whole lower pole, a vertex
    between two slanting rays has the mean of its neighbours on the wrong side of one of them. The free vertices of these
    triangles and of those round them move together, as little as they can, until each triangle keeps a share of its area:
    a linear programme at every step, as long as the areas (Rim.areas) are nearly linear over it. A step that leaves more to
    be opened is halved."""
    TINY, WANTED, ENOUGH = 1e-4, 0.15, 0.05
    target, reference = target.copy(), signed_areas(rest, tri)
    share, step = areola.areas(target, tri) / reference, 1.0  # mm
    for _ in range(rounds):
        if share.min() >= ENOUGH:
            break
        ring = np.unique(tri[share < WANTED])
        for _ in range(2):
            ring = np.unique(tri[np.isin(tri, ring).any(1)])
        free = ring[~fixed[ring]]
        own = np.nonzero(np.isin(tri, free).any(1))[0]
        corners, alone = target[tri[own]], np.arange(3 * len(own)).reshape(-1, 3)
        column = np.full(len(rest), -1)
        column[free] = np.arange(len(free))

        def shares(places: np.ndarray) -> np.ndarray:
            return areola.areas(places.reshape(-1, 2), alone) / reference[own]

        slope = np.zeros((len(own), 2 * len(free)))
        for k in range(3):
            of = column[tri[own, k]]
            for axis in range(2):
                moved = corners.copy()
                moved[:, k, axis] += TINY
                slope[np.nonzero(of >= 0)[0], 2 * of[of >= 0] + axis] = ((shares(moved) - share[own]) / TINY)[of >= 0]
        # how far short of WANTED the triangles stay, all together, and the steps, forth and back
        n, m = slope.shape[1], len(own)
        best = linprog(np.r_[np.full(2 * n, 1e-3), np.ones(m)], A_ub=np.c_[-slope, slope, -np.eye(m)], b_ub=share[own] - WANTED, bounds=[(0, step)] * (2 * n) + [(0, None)] * m)
        place = target.copy()
        if best.success:
            place[free] += (best.x[:n] - best.x[n : 2 * n]).reshape(-1, 2)
        then = areola.areas(place, tri) / reference
        lacking = lambda x: np.maximum(WANTED - x, 0).sum()  # noqa: E731
        if lacking(then) < lacking(share) - 1e-3:
            target, share, step = place, then, min(1.5 * step, 2.0)
        elif step > 0.05:
            step /= 2
        else:  # at the end of a suture two triangles between its edges have nowhere to open: a point of the skin
            break
    return target


class Rim:
    """The border of the new areola in the isotropic rest chart: its radius at every angle about the nipple (0 up,
    + lateral, +-pi down). The skin that stays closes round it and never goes into it."""

    # mm beyond the border: ways that come as near as the first go round it, those farther than the second straight. (Tried
    # with the distance of the ends in place of that of the way: thin triangles beside the vertical suture turned over.)
    ROUND = (4.0, 16.0)
    # mm beyond the border: triangles that lie whole within this are judged round it. (One that only starts there and goes on
    # to the fold is judged in the plane: round the areola, turned over ones passed for good, a crease beside the scar.)
    NEAR = 12.0

    def __init__(self, theta: np.ndarray, radius: np.ndarray) -> None:
        order = np.argsort(theta)
        self._theta = np.r_[theta[order][-1] - 2 * np.pi, theta[order], theta[order][0] + 2 * np.pi]
        self._radius = np.r_[radius[order][-1], radius[order], radius[order][0]]
        self.mean = float(radius.mean())

    def __call__(self, theta):
        return np.interp(theta, self._theta, self._radius)

    def points(self, theta: np.ndarray, share=1.0) -> np.ndarray:
        """Points of the chart at these angles, `share` of the way from the nipple to the border."""
        r = share * self(theta)
        return np.c_[r * np.sin(theta), r * np.cos(theta)]

    def beyond(self, iso: np.ndarray) -> np.ndarray:
        """How far outside the border points of the chart are (negative inside)."""
        return np.hypot(iso[:, 0], iso[:, 1]) - self(np.arctan2(iso[:, 0], iso[:, 1]))

    def middle(self, groups: np.ndarray) -> np.ndarray:
        """The mean of every group of points (n, k, 2) of the skin that stays. Where the straight way between them comes near
        the areola, or cuts across it, it goes round it: by the mean of their angles and of their distances to the border."""
        straight = groups.mean(1)
        theta = np.arctan2(groups[..., 0], groups[..., 1])
        # the angles are told from that of the straight mean, or a group on both sides of the meridian below would go up
        about = np.arctan2(straight[:, 0], straight[:, 1])
        theta = about + ((theta - about[:, None] + np.pi) % (2 * np.pi) - np.pi).mean(1)
        theta = (theta + np.pi) % (2 * np.pi) - np.pi
        r = self(theta) + self.beyond(groups.reshape(-1, 2)).reshape(groups.shape[:2]).mean(1)
        x = np.clip((self.beyond(straight) - self.ROUND[0]) / (self.ROUND[1] - self.ROUND[0]), 0, 1)
        weight = (x * x * (3 - 2 * x))[:, None]
        return weight * straight + (1 - weight) * np.c_[r * np.sin(theta), r * np.cos(theta)]

    def areas(self, points: np.ndarray, tri: np.ndarray) -> np.ndarray:
        """signed_areas of triangles of the skin that stays. Next to the areola they are measured round it: a triangle wider
        than its border bends looks turned over in the plane when it is not."""
        out = signed_areas(points, tri)
        beyond = self.beyond(points)
        near = beyond[tri].max(1) < self.NEAR
        corners = tri[near]
        theta = np.arctan2(points[:, 0], points[:, 1])[corners]
        turn = (theta - theta[:, :1] + np.pi) % (2 * np.pi) - np.pi
        x = turn * np.hypot(points[:, 0], points[:, 1])[corners].mean(1)[:, None]
        y = beyond[corners]
        out[near] = (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0]) - (y[:, 1] - y[:, 0]) * (x[:, 2] - x[:, 0])
        return out

    def region(self, margin: float) -> Polygon:
        theta = np.linspace(-np.pi, np.pi, 256, endpoint=False)
        r = self(theta) + margin
        return Polygon(np.c_[r * np.sin(theta), r * np.cos(theta)])


class Closure:
    """Where the skin that stays goes when the pattern is closed, in the isotropic rest chart.

    targets: {line name: function(fraction) -> (theta, tau)} for the lines of the marking that border the skin that
    stays; theta is the angle about the nipple (0 up, + lateral, +-pi down) and tau runs from 0 on the areola border to
    1 on the outline of the breast. The outline stays where it is; the displacement of every other vertex is
    interpolated harmonically (mean value weights). Where a corner of the marking is closed (the reflex corner where a
    vertical limb leaves the areola edge becomes a right angle), a harmonic displacement cannot help folding a few
    triangles: there the vertices are relaxed, those of the marking sliding along their own suture line."""

    def __init__(self, patch: SkinPatch, labels: tuple[str, ...], targets: dict, areola: Rim, method: str = "blend", blend: tuple[float, float] = (30.0, 55.0), seam: str | None = None, seam_top: float | None = None) -> None:
        self.patch, self.labels, self.targets = patch, labels, targets
        self.rest = patch.rest
        ring = np.array(patch.domain.exterior.coords)
        ang = np.arctan2(ring[:, 0], ring[:, 1])
        rad = np.hypot(ring[:, 0], ring[:, 1])
        order = np.argsort(ang)
        self._ang = np.r_[ang[order][-1] - 2 * np.pi, ang[order], ang[order][0] + 2 * np.pi]
        self._rad = np.r_[rad[order][-1], rad[order], rad[order][0]]
        self.areola = areola
        remap, border, goal, curve_of, curves, polar_theta = self.goals()
        used = self.vertices
        fixed = ~np.isnan(goal[:, 0])
        self.unassigned = int((border & ~fixed).sum())
        self.unassigned_iso = self.iso[border & ~fixed]
        # both maps are spread over the skin itself, not over the chart, which squeezes the skin next to the fold
        skin = patch.standing[used]
        # (1) harmonic displacement: right near the outline, folds where a reflex corner of the marking is closed
        shift = np.zeros((len(used), 2))
        shift[fixed] = goal[fixed] - self.iso[fixed]
        by_shift = self.iso + mean_value_solve(skin, self.tri, fixed, shift)
        # (2) polar coordinates about the nipple: the border of the skin that stays is a rectangle in (theta, tau), the
        # corners close without folding; but the polar grid is distorted where the outline runs along a ray (the fold
        # at the sides)
        polar = np.zeros((len(used), 2))
        theta_goal = np.arctan2(goal[:, 0], goal[:, 1])
        rho_goal = np.hypot(goal[:, 0], goal[:, 1])
        polar[fixed, 0] = theta_goal[fixed]
        inner = areola(theta_goal[fixed])
        polar[fixed, 1] = (rho_goal[fixed] - inner) / (self.outer(theta_goal[fixed]) - inner)
        down = fixed & ~np.isnan(polar_theta)
        polar[down, 0] = polar_theta[down]
        if seam is None:
            solved = mean_value_solve(skin, self.tri, fixed, polar)
        else:
            # cut along the seam (the meridian below the pattern) so that the skin that stays is a disk in (theta, tau):
            # the lateral copy of every seam vertex sits at +pi, the medial one at -pi, both at their own tau
            ids, _ = patch.on_line(seam)
            on_seam = np.zeros(len(used), bool)
            on_seam[remap[ids][remap[ids] >= 0]] = True
            cut_tri = self.tri.copy()
            lateral = self.iso[self.tri].mean(1)[:, 0] > 0
            copies = {}
            for f in np.nonzero(lateral)[0]:
                for k in range(3):
                    v = cut_tri[f, k]
                    if on_seam[v]:
                        copies.setdefault(v, len(used) + len(copies))
                        cut_tri[f, k] = copies[v]
            order = sorted(copies, key=copies.get)
            cut_skin = np.vstack([skin, skin[order]])
            cut_fixed = np.r_[fixed | on_seam, np.ones(len(order), bool)]
            rho_r = np.hypot(self.iso[:, 0], self.iso[:, 1])
            below = float(areola(np.pi))
            tau_r = (rho_r - below) / (float(self.outer(np.pi)) - below)
            if seam_top is not None:
                # the seam starts on a line that closes onto the areola border (periareolar ring): its top goes to tau 0
                # and the skin below it follows in proportion
                tau_top = (seam_top - below) / (float(self.outer(np.pi)) - below)
                tau_r = np.clip((tau_r - tau_top) / max(1 - tau_top, 1e-9), 0, 1)
            cut_polar = np.vstack([polar, np.zeros((len(order), 2))])
            cut_polar[np.nonzero(on_seam)[0]] = np.c_[np.full(int(on_seam.sum()), -np.pi), tau_r[on_seam]]
            cut_polar[len(used):] = np.c_[np.full(len(order), np.pi), tau_r[order]]
            solved = mean_value_solve(cut_skin, cut_tri, cut_fixed, cut_polar)[: len(used)]
        self.polar_solved = solved
        by_polar = np.array([self.polar_to_iso(t, r) for t, r in solved])
        by_polar[fixed] = goal[fixed]
        # both satisfy every constraint: polar near the areola, displacement towards the outline
        rho = np.hypot(self.iso[:, 0], self.iso[:, 1])
        near, far = blend
        x = np.clip((rho - near) / (far - near), 0, 1)
        weight = (x * x * (3 - 2 * x))[:, None] if method == "blend" else (np.zeros((len(used), 1)) if method == "polar" else np.ones((len(used), 1)))
        target = by_polar * (1 - weight) + by_shift * weight
        # the displacement alone may carry skin into the areola
        astray = (areola.beyond(target) < 0) & ~fixed
        target[astray] = by_polar[astray]
        reference = np.sign(signed_areas(self.iso, self.tri))
        self.flipped_before = int((areola.areas(target, self.tri) * reference <= 0).sum())
        target, self.relaxed, _ = relax(self.iso, self.tri, fixed, np.zeros(len(used), bool), curve_of, curves, target, areola, threshold=0.05)
        target = turned_back(self.iso, self.tri, fixed, target, areola)
        self.flipped = int((areola.areas(target, self.tri) * reference <= 0).sum())
        self.target_iso = target
        self.target_uv = patch.rest.uv(target)
        self.goal = goal
        self.fixed = fixed

    def goals(self):
        """The skin that stays as the patch has it now (`vertices`, `tri`, `iso`, `rest_uv`) and where its border goes:
        (index of every patch vertex in it, border, goal or nan, suture line of each vertex or -1, those lines, angle)."""
        patch = self.patch
        tri = patch.faces(*self.labels)
        used = np.unique(tri)
        remap = -np.ones(len(patch.iso), int)
        remap[used] = np.arange(len(used))
        self.vertices, self.tri = used, remap[tri]
        self.iso = patch.iso[used]
        self.rest_uv = patch.rest_chart[used][:, :2]
        edges, of_tri = unique_edges(self.tri)
        border = np.zeros(len(used), bool)
        border[np.unique(edges[np.bincount(of_tri.ravel(), minlength=len(edges)) == 1])] = True
        goal = np.full((len(used), 2), np.nan)
        on_outline = patch.on_outline[used] & border
        goal[on_outline] = self.iso[on_outline]
        curve_of = np.full(len(used), -1)
        curves = []
        polar_theta = np.full(len(used), np.nan)
        for name, target in self.targets.items():
            ids, fraction = patch.on_line(name)
            local = remap[ids]
            ok = (local >= 0)
            local, fraction = local[ok], fraction[ok]
            ok = border[local] & ~on_outline[local]
            if not ok.any():
                continue
            curves.append(LineString([self.polar_to_iso(*target(f)) for f in np.linspace(0, 1, 400)]))
            for i, f in zip(local[ok], fraction[ok]):
                theta, tau = target(float(f))
                goal[i] = self.polar_to_iso(theta, tau)
                polar_theta[i] = theta
                curve_of[i] = len(curves) - 1
        return remap, border, goal, curve_of, curves, polar_theta

    def halved(self, parents: np.ndarray) -> None:
        """The patch has new vertices, each half-way along an edge (`parents`: its two ends): in the skin that stays they
        go half-way between the places of those ends (Rim.middle); on the border, to their own point of the suture line."""
        place = np.full((len(self.patch.iso), 2), np.nan)
        place[self.vertices] = self.target_iso
        first = len(place) - len(parents)
        both = ~np.isnan(place[parents]).any((1, 2))
        place[np.arange(first, len(place))[both]] = self.areola.middle(place[parents[both]])
        self.renewed(place)

    def renewed(self, place: np.ndarray) -> None:
        """The patch was meshed again: its vertices are at `place` in the closed pattern (nan off the skin that stays)."""
        _, _, goal, _, _, _ = self.goals()
        self.fixed = ~np.isnan(goal[:, 0])
        self.target_iso = np.where(self.fixed[:, None], goal, place[self.vertices])
        self.target_uv = self.rest.uv(self.target_iso)
        self.goal = goal
        reference = np.sign(signed_areas(self.iso, self.tri))
        self.flipped = int((self.areola.areas(self.target_iso, self.tri) * reference <= 0).sum())

    def outer(self, theta):
        return np.interp(theta, self._ang, self._rad)

    def polar_to_iso(self, theta: float, tau: float) -> np.ndarray:
        inner = float(self.areola(theta))
        rho = inner + float(np.clip(tau, 0, 1)) * (float(self.outer(theta)) - inner)
        return np.array([rho * np.sin(theta), rho * np.cos(theta)])


def fold_path(rest: Rest, end_iso) -> tuple[np.ndarray, np.ndarray]:
    """The fold (bottom of the outline) from the meridian to `end_iso`, and its cumulative length on the standing skin."""
    start = np.array([0.0, float(np.interp(rest.st.um, rest.st.us, rest.st.V[:, -1]))])
    path = rest.outline_between(start, end_iso, below=True)
    return path, rest.true_length(path)


def horizontal_target(rest: Rest, side: int, line_iso: np.ndarray, end_iso, blend: tuple[float, float] = (0.25, 0.8)):
    """Where a horizontal limb of an inverted T goes when it is sutured to the fold: function fraction -> (theta, 1).

    Its start (the end of the vertical limb) goes to the meridian, the T junction; towards its end the limb runs close
    to the fold and drops straight onto the nearest fold point; in between the two rules are blended. The excess length
    of the limb over the fold is gathered in the first part, as in the operation."""
    path, true = fold_path(rest, end_iso)
    fold = LineString(path)
    flat = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    line_true = rest.true_length(line_iso)
    f = line_true / line_true[-1]
    g = np.array([np.interp(fold.project(Point(q)), flat, true) / true[-1] for q in line_iso])
    g = np.maximum.accumulate(np.clip(g, 0, 1))
    lo, hi = blend
    x = np.clip((f - lo) / (hi - lo), 0, 1)
    w = x * x * (3 - 2 * x)
    fraction = np.maximum.accumulate(w * g + (1 - w) * f)
    fraction[0], fraction[-1] = 0.0, 1.0
    theta = np.arctan2(path[:, 0], path[:, 1])
    if side < 0:
        theta = np.where(theta > 0, theta - 2 * np.pi, theta)
    theta[0] = side * np.pi
    return lambda q: (float(np.interp(np.interp(q, f, fraction) * true[-1], true, theta)), 1.0)


def line_fraction(st, curve: np.ndarray):
    """Function: chart point on a chart polyline -> fraction of its true length (measured on the standing skin)."""
    line = LineString(curve)
    model = st.model(st.skin(curve))
    true = np.r_[0, np.cumsum(np.linalg.norm(np.diff(model, axis=0), axis=1))]
    flat = np.r_[0, np.cumsum(np.linalg.norm(np.diff(curve, axis=0), axis=1))]

    def fraction(p) -> float:
        return float(np.interp(line.project(Point(p)), flat, true) / true[-1])

    fraction.line = line
    fraction.length = float(true[-1])
    return fraction
