#!/usr/bin/env python3
"""Checks of the mammaplasty sequences, read back from what the app loads: src/data/mammaplastySteps<-case>.json and the
binaries of public/models/hybrid (build_mammaplasty_steps.py).

  * skin: standing and in the result, no edge of the skin longer than `edgeMm` (one row of long triangles would cut the
    lower pole into a saw) and little of it folded over: length of the edges whose two triangles, of more than 1 mm2, look
    more than 110 degrees apart; and its upper third, over the collarbone, smooth: hardly an edge bends more than 20 degrees;
  * border: the outer edge of the patch, where it meets the trunk, stays where it is in every frame, and the opening of
    the trunk skin (`hole`, in the chart of the breast) lies inside it all round: a slit would show what is behind;
  * tissue: in the result, nothing of the pillars and of the pedicle more than `outsideMm` out of the closed skin with
    the areola in place (points past the outer edge of the patch do not count: the skin of the trunk covers them), and
    standing nothing of the specimen out of the skin that leaves with it;
  * whole pieces: the specimen, the pedicle and the pillars are closed meshes and no hole goes through them (in ptosis II the
    specimen had one where the tip of a superior pedicle came close to the skin of the underside);
  * soft pieces: at no frame the pedicle or a pillar is crumpled (length of the edges whose two triangles look more than
    60 degrees apart, against that of all of them) or squeezed (its volume against the one it had on the standing breast),
    and no point of them, or of the dermis on the pedicle, is drawn out of the tissue round it like a thorn;
  * areola: in the result no skin that stays lies inside the circle of the new areola (it came out as slivers round it),
    and the disc of skin that leaves for it, where there is one, is round; on the standing breast the pedicle has dermis all
    round it, as wide as designed, and that dermis is not drawn where the rest of the old areola is (at the same place, one
    came through the other in dashes);
  * cover: when the resection uncovers the pedicle, its dermis lies over all of it, seen from the front (the two shared one
    surface, and the pedicle showed through in patches);
  * cuts: on the standing breast the borders of the skin that stays, of the skin that leaves and of the dermis are lines as
    a knife leaves them, not saws;
  * rest: every piece of skin is spread out at the first frame, whether a view shows it there or not: the app reads the
    relief and the tone of the skin from that position (a disc gathered in a line was painted black);
  * vessels and nerves: every ring of their tubes is round in every frame, and halfway between two of them, where the app
    draws them, has not wrung itself thin; those that leave with the specimen lie in it, and none is a crumb;
  * measures: the nipple over the fold, the areola and the volume left are those of the plan, and the lower pole of the
    result is round seen from the front.

Usage: python3 scripts/hybrid/check_steps.py [technique ...]   (exit status 1 when a check fails)
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely
from scipy import sparse
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
from surface import Surface  # noqa: E402

LIMITS = {
    "edgeMm": 20.0,
    "foldedMm": 400.0,
    "roughPct": 0.5,  # of the length of the edges of the upper third: 8 to 12 made a dotted border there
    "borderMm": 0.2,
    "openingMm": 0.0,  # how far inside that edge the opening of the trunk stays, at least
    "outsideMm": 2.5,  # pieces out of the closed skin: the furthest is 1.7 mm out
    "outsidePct": 0.2,
    "specimenMm": 0.5,  # the specimen under the skin that leaves with it (it had been pushed out, by up to 29 mm)
    "specimenPct": 0.5,  # its points further out than that: one or two at the bottom of the fold, between its two walls
    "crumpledPct": 8.0,  # taken point by point to its place in the result, a pillar had 23 to 42% of its edges folded
    # volume that a soft piece has in every frame (some lost nine tenths of it). A pillar is pressed between the closed skin,
    # the chest wall and the pedicle (63 to 100% stay); a superior or superomedial pedicle folds into the pocket behind the
    # areola, where there is not room for all of it (43 to 62%; an inferior one keeps 82% or more)
    "keptPct": {"pedicle": 40.0, "pillar_medial": 60.0, "pillar_lateral": 60.0},
    # how much further than on the standing breast a point stands from the middle of those round it: the pedicle had thorns
    # of up to 50 mm on its way up, where points were pushed one by one, some to the wrong side
    "spikeMm": 14.0,
    "coverEdgeMm": 12.0,  # of the disc of skin that leaves for the areola, 42 mm across: a point of its border out of place
    "slitMm2": 1.0,  # between the border of that disc, or of the bed of the graft, and the skin round it (it was 4 to 7)
    "withinMm2": 5.0,  # skin inside the circle of the areola, of about 1385 mm2
    "rimMm": 7.0,  # dermis round the new areola, 10 mm wide by design (five of the techniques had none below it)
    "doubledPct": 75.0,  # of the areola beyond the areolotome, with the dermis less than 1 mm from it (it was 94 to 100)
    "throughMm2": 30.0,  # of the pedicle in front of its dermis, seen from the front (it was up to 1460 in G4)
    # turning to and fro in 20 mm of a cut: the tip of a wedge, or two corners close to each other, give up to about 200; the
    # saws gave 300 to 1400
    "sawDeg": 230.0,
    "gatheredPct": 10.0,  # points of a piece of skin whose triangles have no area at the first frame, and have it later
    "nippleMm": 1.0,
    "areolaMm": 2.5,
    # width of the lower pole of the operated breast, half way down, over its length, seen from the front (mr.lower_pole):
    # 1.73 for a half circle, 1.9 and 2.05 on average after an operation; it was a flat base with two corners (2.4 to 3.0)
    "lowerPole": (1.75, 2.2),
    "ringPct": 6.0,  # how far from round a ring of a vessel is (some points were pulled to three times their radius)
    "wrungPct": 55.0,  # of its radius that a ring keeps halfway between two frames, nineteen in twenty of them (it was 4)
    "leavingMm": 7.0,  # how far out of the specimen something of a vessel that leaves with it lies (it was up to 27)
    "crumbMm": 4.0,  # the shortest piece of a vessel
}


PIECES = ("resection", "pedicle", "pillar_medial", "pillar_lateral")
LIP = 3.0  # mm that a disc of skin goes on under the skin round it (build_mammaplasty_steps.py)


def load(technique: dict, units: float) -> dict:
    """Positions (mm) of every mesh at every frame, and its triangles."""
    raw = (ROOT / "public" / technique["bin"].split("?")[0].lstrip("/")).read_bytes()
    assert len(raw) == technique["byteLength"], technique["bin"]
    lo, hi = np.array(technique["min"]), np.array(technique["max"])
    out = {}
    for m in technique["meshes"]:
        n, at = m["vertices"], m["byteOffset"]
        stored = {f: (np.frombuffer(raw, "<u2", n * 3, at + k * n * 6).reshape(-1, 3) / 65535 * (hi - lo) + lo) / units for k, f in enumerate(m["frames"])}
        faces = np.frombuffer(raw, "<u2", m["triangles"] * 3, at + len(m["frames"]) * n * 6).reshape(-1, 3).astype(int)
        assert faces.max() < n, m["name"]
        out[m["name"].split("_step_")[1]] = ([stored[max(f for f in stored if f <= k)] for k in range(len(technique["frames"]))], faces)
    return out


def edges_of(faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Edges (sorted pairs) and, for each, its two triangles (-1 when it has only one)."""
    directed = np.sort(faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), 1)
    owner = np.repeat(np.arange(len(faces)), 3)
    edges, inverse = np.unique(directed, axis=0, return_inverse=True)
    pair = np.full((len(edges), 2), -1)
    for t, e in zip(owner, inverse.ravel()):
        pair[e, 0 if pair[e, 0] < 0 else 1] = t
    return edges, pair


def area_round(p: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Area (mm2) of the triangles round every point."""
    area = np.linalg.norm(np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]]), axis=1) / 2
    return np.bincount(faces.ravel(), np.repeat(area, 3), len(p))


def skin_shape(p: np.ndarray, faces: np.ndarray, edges: np.ndarray, pair: np.ndarray) -> tuple[float, float]:
    """The longest edge and the length of skin folded over (mm)."""
    n = np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]])
    twice = np.linalg.norm(n, axis=1)
    n /= np.maximum(twice, 1e-12)[:, None]
    length = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1)
    inner = pair[:, 1] >= 0
    a, b = pair[inner].T
    folded = (np.einsum("ij,ij->i", n[a], n[b]) < np.cos(np.radians(110.0))) & (np.minimum(twice[a], twice[b]) > 2.0)
    return float(length.max()), float(length[inner][folded].sum())


def roughness(p: np.ndarray, faces: np.ndarray, edges: np.ndarray, pair: np.ndarray) -> float:
    """Share (%) of the length of the edges of the upper third of the skin that bend more than 20 degrees."""
    n = np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    inner = (pair[:, 1] >= 0) & (p[edges].mean(1)[:, 1] > p[:, 1].max() - np.ptp(p[:, 1]) / 3)
    a, b = pair[inner].T
    length = np.linalg.norm(p[edges[inner, 0]] - p[edges[inner, 1]], axis=1)
    return 100 * float(length[np.einsum("ij,ij->i", n[a], n[b]) < np.cos(np.radians(20.0))].sum() / length.sum())


def holes_through(faces: np.ndarray) -> float:
    """How many holes go through a closed mesh, all its bodies taken together (half a one more for every edge along which it
    touches itself); infinity where it is open."""
    edges, count = np.unique(np.sort(faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1), axis=0, return_counts=True)
    if (count == 1).any():
        return float("inf")
    points, ends = np.unique(edges, return_inverse=True)
    ends = ends.reshape(edges.shape)
    bodies = connected_components(sparse.coo_matrix((np.ones(len(ends)), (ends[:, 0], ends[:, 1])), shape=(len(points),) * 2), directed=False)[0]
    return (2 * bodies - (len(points) - len(edges) + len(faces))) / 2


def soft_shape(frames: list, faces: np.ndarray) -> tuple[float, float]:
    """Of a closed piece: the largest share (%) of its edges that is folded in a frame, and the smallest share (%) of its
    first volume that is left in one."""
    edges, pair = edges_of(faces)
    pair_of = pair[(pair >= 0).all(1)]
    both = edges[(pair >= 0).all(1)]
    folded, volumes = [], []
    for k, p in enumerate(frames):
        if k and p is frames[k - 1]:
            continue
        a, b, c = p[faces[:, 0]], p[faces[:, 1]], p[faces[:, 2]]
        normal = np.cross(b - a, c - a)
        size = np.linalg.norm(normal, axis=1)
        normal /= np.maximum(size, 1e-12)[:, None]
        length = np.linalg.norm(p[both[:, 0]] - p[both[:, 1]], axis=1) * (size[pair_of] > 0.4).all(1)
        apart = np.einsum("ij,ij->i", normal[pair_of[:, 0]], normal[pair_of[:, 1]]) < 0.5
        folded.append(100 * length[apart].sum() / max(length.sum(), 1e-9))
        volumes.append(abs(float(np.einsum("ij,ij->", a, np.cross(b, c)))) / 6)
    return max(folded), 100 * min(volumes) / volumes[0]


def spike(frames: list, faces: np.ndarray) -> tuple[float, int]:
    """How much further (mm) than at the first frame a point of a piece stands from the middle of those round it, two edges
    away, at the most, and the frame. Where a point is pushed or drawn alone the piece shows a thorn there."""
    n = len(frames[0])
    i, j = faces[:, [0, 1, 2, 1, 2, 0]].ravel(), faces[:, [1, 2, 0, 0, 1, 2]].ravel()
    one = sparse.csr_matrix((np.ones(len(i)), (i, j)), (n, n))
    near = ((one @ one + one) > 0).astype(float)
    near.setdiag(0)
    near.eliminate_zeros()
    middle = sparse.diags(1 / np.maximum(np.asarray(near.sum(1)).ravel(), 1)) @ near
    used = np.zeros(n, bool)
    used[faces] = True
    off = np.array([np.linalg.norm(p - middle @ p, axis=1) * used for p in frames])
    more = (off - off[0]).max(1)
    return float(more.max()), int(more.argmax())


def doubled(p: np.ndarray, faces: np.ndarray, other: np.ndarray, other_faces: np.ndarray) -> float:
    """Share (%) of the area of a sheet that has another one less than 1 mm from it."""
    a, b, c = p[faces[:, 0]], p[faces[:, 1]], p[faces[:, 2]]
    area, middle = np.linalg.norm(np.cross(b - a, c - a), axis=1), (a + b + c) / 3
    at = Surface(other, other_faces).locate(middle)[0]
    return 100 * float(area[np.linalg.norm(at - middle, axis=1) < 1.0].sum() / max(area.sum(), 1e-9))


def heights(p: np.ndarray, faces: np.ndarray, lo: np.ndarray, size: np.ndarray) -> np.ndarray:
    """z of the frontmost point of a mesh over every node of a grid of 1 mm seen from the front (-inf where there is none)."""
    corner = p[faces]
    flat = corner[:, :, :2] - lo
    first, last = np.maximum(np.ceil(flat.min(1)).astype(int), 0), np.minimum(np.floor(flat.max(1)).astype(int), size - 1)
    wide = np.maximum(last - first + 1, 0)
    count = wide[:, 0] * wide[:, 1]
    face = np.repeat(np.arange(len(faces)), count)
    k = np.arange(len(face)) - np.repeat(np.cumsum(count) - count, count)
    node = first[face] + np.stack([k % wide[face, 0], k // wide[face, 0]], 1)
    a, u, v = flat[face, 0], (flat[:, 1] - flat[:, 0])[face], (flat[:, 2] - flat[:, 0])[face]
    w, det = node - a, u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        s, t = (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / det, (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / det
        hit = (s >= 0) & (t >= 0) & (s + t <= 1)
    z = corner[face[hit], :, 2]
    out = np.full(size[0] * size[1], -np.inf)
    np.maximum.at(out, node[hit, 1] * size[0] + node[hit, 0], z[:, 0] + s[hit] * (z[:, 1] - z[:, 0]) + t[hit] * (z[:, 2] - z[:, 0]))
    return out


def comes_through(p: np.ndarray, faces: np.ndarray, cover: np.ndarray, cover_faces: np.ndarray) -> float:
    """Area (mm2), seen from the front, where a piece shows less than 6 mm in front of the sheet that should cover it."""
    lo = cover.min(0)[:2] - 1
    size = np.ceil(cover.max(0)[:2] + 1 - lo).astype(int) + 1
    piece, sheet = heights(p, faces, lo, size), heights(cover, cover_faces, lo, size)
    both = np.isfinite(piece) & np.isfinite(sheet)
    ahead = piece[both] - sheet[both]
    return float(((ahead > 0) & (ahead < 6)).sum())


def outside(points: np.ndarray, p: np.ndarray, faces: np.ndarray, border: np.ndarray) -> np.ndarray:
    """How far out of the skin every point is (mm; 0 inside, or where the nearest skin is an open edge). Two tests have to
    agree: the point is on the outer side of the nearest skin, and a line from it straight forwards crosses the skin an
    even number of times (from the inside, once)."""
    import trimesh

    n = np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]])
    solid = np.linalg.norm(n, axis=1) > 1e-3
    faces, n = faces[solid], n[solid]
    at, _, face = trimesh.proximity.closest_point(trimesh.Trimesh(p, faces, process=False), points)
    # the direction of the skin there: that of the triangles round the point, by their area (a sliver looks anywhere)
    light = np.zeros_like(p)
    for k in range(3):
        np.add.at(light, faces[:, k], n)
    corners = faces[face]
    weight = 1 / np.maximum(np.linalg.norm(p[corners] - at[:, None], axis=2), 1e-6)
    side = np.einsum("ij,ikj,ik->i", points - at, light[corners], weight)
    height = np.where(side > 0, np.linalg.norm(points - at, axis=1), 0.0)
    height[border[corners].any(1)] = 0.0
    flat = p[faces][:, :, :2]
    for i in np.nonzero(height > 0)[0]:
        u, v = flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]
        w = points[i, :2] - flat[:, 0]
        det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            s, t = (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / det, (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / det
            hit = (s >= 0) & (t >= 0) & (s + t <= 1)
        z = p[faces[hit], 2]
        ahead = z[:, 0] + s[hit] * (z[:, 1] - z[:, 0]) + t[hit] * (z[:, 2] - z[:, 0]) > points[i, 2]
        if ahead.sum() % 2:
            height[i] = 0.0
    return height


def skin_within(disc: np.ndarray, disc_faces: np.ndarray, p: np.ndarray, faces: np.ndarray) -> float:
    """Area (mm2) of the skin inside the circle of the areola, seen along its axis, half a millimetre in from its border."""
    centre = disc.mean(0)
    axes = np.linalg.svd(disc - centre, full_matrices=False)[2]
    flat, corners = (disc - centre) @ axes.T, ((p - centre) @ axes.T)[faces]
    edges, pair = edges_of(disc_faces)
    rim = shapely.polygonize(shapely.linestrings(flat[edges[pair[:, 1] < 0]][:, :, :2]).tolist())
    circle = max(rim.geoms, key=lambda g: g.area).buffer(-0.5)
    reach = 2 * np.linalg.norm(flat, axis=1).max()
    near = (np.abs(corners[..., :2]).max((1, 2)) < reach) & (np.abs(corners[..., 2]).max(1) < 20)
    return float(shapely.area(shapely.intersection(shapely.make_valid(shapely.polygons(corners[near][..., :2])), circle)).sum())


def slit(disc: np.ndarray, disc_faces: np.ndarray, p: np.ndarray, faces: np.ndarray) -> float:
    """Area (mm2) left open between a disc of skin and the skin round it, seen along its axis within 0.8 mm of its border."""
    centre = disc.mean(0)
    axes = np.linalg.svd(disc - centre, full_matrices=False)[2]
    corners = [((q - centre) @ axes.T)[f] for q, f in ((disc, disc_faces), (p, faces))]
    reach = 1.5 * np.linalg.norm(disc - centre, axis=1).max()
    # (a triangle of the steep cone of a G4 breast may reach far below the border: one corner beside the disc is enough)
    near = (np.abs(corners[1][..., :2]).max((1, 2)) < reach) & (np.abs(corners[1][..., 2]).min(1) < 12)
    parts = [shapely.union_all(shapely.make_valid(shapely.polygons(c[..., :2]))) for c in (corners[0], corners[1][near])]
    round_it = parts[0].buffer(0.8).difference(parts[0].buffer(-0.8 - LIP))
    return float(round_it.difference(shapely.union_all(parts)).area)


def over_skin(points: np.ndarray, p: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """How far (mm) points stand out of a piece of skin that lies on them, along its normal (0 for those past its border).
    The triangles of the pieces of skin face into the body."""
    skin = Surface(p, faces)
    at, _, face, weight = skin.locate(points)
    normal = -(skin.normals[faces[face]] * weight[..., None]).sum(1)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
    height = np.einsum("ij,ij->i", points - at, normal)
    beside = np.linalg.norm(points - at - height[:, None] * normal, axis=1)
    return np.where(beside < 1.0, height, 0.0)


def borders(faces: np.ndarray) -> list[np.ndarray]:
    """The borders of a piece of skin: its loops of open edges, each a list of points in order (where two of them touch in a
    point, the way goes on straight to the next one of the same loop)."""
    edges, pair = edges_of(faces)
    beside: dict[int, list[int]] = {}
    for a, b in edges[pair[:, 1] < 0]:
        beside.setdefault(int(a), []).append(int(b))
        beside.setdefault(int(b), []).append(int(a))
    out: list[np.ndarray] = []
    seen: set[int] = set()
    for first in beside:
        if first in seen:
            continue
        loop, here = [first], first
        seen.add(first)
        while following := [b for b in beside[here] if b not in seen]:
            here = following[0]
            loop.append(here)
            seen.add(here)
        out.append(np.array(loop))
    return out


def every(loop: np.ndarray, step: float) -> np.ndarray:
    """A closed line, a point every `step` mm of its way or so."""
    closed = np.vstack([loop, loop[:1]])
    along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))]
    n = max(int(along[-1] / step), 1)
    return np.stack([np.interp(np.arange(n) * along[-1] / n, along, closed[:, k]) for k in range(3)], 1)


def to_and_fro(loop: np.ndarray, window: float = 20.0, step: float = 1.5) -> tuple[float, np.ndarray]:
    """The most turning to and fro (degrees that cancel out) of a closed line in `window` mm of its way, measured in steps of
    `step` mm, and the point where it is. A cut turns once at each corner of the pattern; a saw turns at every tooth."""
    p = every(loop, step)
    n, span = len(p), int(window / step)
    if n < 2 * span:
        return 0.0, loop[0]
    way = np.roll(p, -1, 0) - p
    way /= np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)
    between = lambda k: np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", way, np.roll(way, -k, 0)), -1, 1)))
    turned = np.convolve(np.r_[between(1), between(1)[: span - 1]], np.ones(span), "valid")
    back = turned - between(span)
    return float(back.max()), p[(int(back.argmax()) + span // 2) % n]


def rim_round(disc: np.ndarray, disc_faces: np.ndarray, kept: list, others: list, most: int = 10) -> float:
    """Least width (mm, up to `most`) of the skin of the pedicle round the areola: how far out from the border of the disc, in
    each of 48 directions, the nearest skin is still one of the pieces `kept`, and not one of the `others`."""
    border = disc[max(borders(disc_faces), key=len)]
    border = every(border, np.linalg.norm(np.roll(border, -1, 0) - border, axis=1).sum() / 48.5)
    out = border - disc.mean(0)
    out /= np.linalg.norm(out, axis=1, keepdims=True)
    at = np.concatenate([border + k * out for k in range(1, most + 1)])
    own, foreign = (np.min([np.linalg.norm(Surface(p, faces).locate(at)[0] - at, axis=1) for p, faces in pieces], axis=0) for pieces in (kept, others))
    on = (own <= foreign).reshape(most, -1)
    return float(np.where(on.all(0), most, on.argmin(0)).min())


@lru_cache(maxsize=1)
def breast_at_rest():
    """The operated breast in its chart (build_breast.py)."""
    import build_breast as bb

    return bb.Breast("op", bb.trunk_axis())


def lower_pole(p: np.ndarray, faces: np.ndarray, level: float) -> float:
    """Width of the lower pole over its length, seen from the front (mr.lower_pole); `level`: the height of the nipple."""
    import mammaplasty_result as mr

    return float(np.divide(*mr.front_pole(breast_at_rest(), breast_at_rest().ch.to_chart(p), faces, level)))


def tube_shape(frames: list) -> tuple[float, float]:
    """Of a vessel or nerve, a tube of rings of six points: how far from round its worst ring is in any frame (% of its
    radius), and the share of its radius (%) that all but the worst twentieth of its rings keep halfway between two frames."""
    rings = [f.reshape(-1, 6, 3) for f in frames]
    spread = [np.ptp(r.mean(1), axis=0).max() > 0.5 for r in rings]  # put aside, it is gathered to a point
    arms = [r - r.mean(1, keepdims=True) for r in rings]
    radius = [np.linalg.norm(a, axis=2) for a in arms]
    out = [100 * float((np.abs(r - r.mean(1, keepdims=True)).max(1) / r.mean(1)).max()) for r, ok in zip(radius, spread) if ok]
    kept = [np.linalg.norm(a + b, axis=2).mean(1) / (r.mean(1) + s.mean(1)) for a, b, r, s, ok in zip(arms, arms[1:], radius, radius[1:], np.logical_and(spread, spread[1:] + [False])) if ok]
    return max(out), 100 * min((float(np.percentile(k, 5)) for k in kept), default=1.0)


def carried_opening(hole: list, state: str) -> np.ndarray:
    """The outline of the opening of the trunk skin (rest chart), every millimetre, where the skin of that state is: carried
    by the map of the breast and by the habitus, as the vertices of the trunk are in the app. Points in the chart (u, v)."""
    import build_breast as bb
    import build_habitus as bh
    from scipy.interpolate import RegularGridInterpolator

    breast, k = breast_at_rest(), [s["id"] for s in bb.STATES].index(state)
    at = shapely.get_coordinates(shapely.segmentize(shapely.LinearRing(hole), 1.0))
    rest = np.c_[at, RegularGridInterpolator((breast.ch.us, breast.ch.vs), breast.skin, bounds_error=False, fill_value=None)(at)]
    moved = breast.ch.to_model(bb.deform(breast, rest, only=k)[k]) + bh.displacements(breast.ch.to_model(rest), skin=True)[k]
    return breast.ch.to_chart(moved)[:, :2]


def opening_room(opening: np.ndarray, p: np.ndarray, edges: np.ndarray) -> float:
    """Least distance (mm) from the opening to the outer edge of the patch, less than 0 past it, in the chart (breastMap.ts)."""
    model = json.loads((ROOT / "src/data/breastModel.json").read_text())
    side = model["sides"]["op"]
    x, z = -side["s"] * (p[:, 0] - side["xc"]), p[:, 2] - side["zc"]
    flat = np.c_[model["rref"] * np.arctan2(x, z), p[:, 1] - side["y0"]]
    faces = shapely.polygonize(shapely.linestrings(flat[edges]).tolist())
    patch = max((shapely.Polygon(g.exterior) for g in faces.geoms), key=lambda g: g.area)
    at = shapely.points(opening)
    return float((np.where(shapely.contains(patch, at), 1.0, -1.0) * shapely.distance(patch.exterior, at)).min())


def check(key: str, technique: dict, opening: np.ndarray, units: float, vessels: set[str]) -> tuple[list[str], list[str]]:
    meshes, failed = load(technique, units), []
    frames, faces = meshes["skin"]
    edges, pair = edges_of(faces)
    rim = np.zeros(len(frames[0]), bool)
    rim[np.unique(edges[pair[:, 1] < 0])] = True
    # the outer edge of the patch: the longest loop of open edges, at the first frame the one furthest from the nipple
    open_edges = edges[pair[:, 1] < 0]
    label = np.arange(len(rim))
    while True:
        low = np.minimum(label[open_edges[:, 0]], label[open_edges[:, 1]])
        before = label.copy()
        np.minimum.at(label, open_edges[:, 0], low)
        np.minimum.at(label, open_edges[:, 1], low)
        if (label == before).all():
            break
    loops = np.unique(label[open_edges[:, 0]])
    outer = max(loops, key=lambda i: np.ptp(frames[0][(label == i) & rim], axis=0).sum())
    border = (label == outer) & rim
    moved = max(float(np.linalg.norm(f[border] - frames[0][border], axis=1).max()) for f in frames)
    room = opening_room(opening, frames[0], open_edges[border[open_edges].all(1)])
    shapes = [skin_shape(f, faces, edges, pair) for f in (frames[0], frames[-1])]
    longest, folded = max(s[0] for s in shapes), max(s[1] for s in shapes)
    rough = max(roughness(f, faces, edges, pair) for f in (frames[0], frames[-1]))
    # the closed skin: that of the flaps, which faces forwards, and the areola in its opening
    disc, disc_faces = meshes["areola"][0][-1], meshes["areola"][1]
    whole, parts = np.vstack([frames[-1], disc]), []
    for part, first in ((faces, 0), (disc_faces, len(rim))):
        corners = whole[part + first]
        forwards = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])[:, 2].sum() > 0
        parts.append((part if forwards else part[:, ::-1]) + first)
    skin_faces, edge = np.vstack(parts), np.r_[border, np.zeros(len(disc), bool)]
    out = {}
    for name in ("pillar_medial", "pillar_lateral", "pedicle"):
        if name in meshes:
            height = outside(meshes[name][0][-1], whole, skin_faces, edge)
            out[name] = (float(height.max()), float((height > LIMITS["outsideMm"]).mean() * 100))
    pierced = {name: holes_through(meshes[name][1]) for name in PIECES if name in meshes}
    for name, holes in pierced.items():
        if holes:
            failed.append(f"{key}: {name} aberta" if np.isinf(holes) else f"{key}: {name} com {holes:g} furo(s) de lado a lado")
    soft = {name: soft_shape(*meshes[name]) for name in LIMITS["keptPct"] if name in meshes}
    for name, (crumpled, kept) in soft.items():
        if crumpled > LIMITS["crumpledPct"]:
            failed.append(f"{key}: {name} amassado ({crumpled:.0f}% das arestas dobradas em mais de 60°)")
        if kept < LIMITS["keptPct"][name]:
            failed.append(f"{key}: {name} fica com {kept:.0f}% do volume que tinha")
    ids = [frame["id"] for frame in technique["frames"]]
    thorns = {name: spike(*meshes[name]) for name in (*LIMITS["keptPct"], "dermis") if name in meshes}
    for name, (far, k) in thorns.items():
        if far > LIMITS["spikeMm"]:
            failed.append(f"{key}: {name} com uma ponta solta de {far:.0f} mm ({ids[k]})")
    if "excised" in meshes:
        height = over_skin(meshes["resection"][0][0], meshes["excised"][0][0], meshes["excised"][1])
        share = (height > LIMITS["specimenMm"]).mean() * 100
        if share > LIMITS["specimenPct"]:
            failed.append(f"{key}: a peça ressecada sai da pele que vai com ela ({share:.1f}% dos pontos, até {height.max():.1f} mm)")
    within = skin_within(disc, disc_faces, frames[-1], faces)
    saws = {name: max((to_and_fro(meshes[name][0][0][loop]) for loop in borders(meshes[name][1])), key=lambda w: w[0]) for name in ("skin", "excised", "dermis") if name in meshes and len(meshes[name][1])}
    for name, (turned, at) in saws.items():
        if turned > LIMITS["sawDeg"]:
            failed.append(f"{key}: borda de {name} em serra ({turned:.0f}° de vai e vem em 20 mm, em {at.round(0).tolist()})")
    rim_mm = twice = bare = None
    if "dermis" in meshes:
        standing = {name: (meshes[name][0][0], meshes[name][1]) for name in ("dermis", "areola_ring", "skin", "excised") if name in meshes and len(meshes[name][1])}
        rim_mm = rim_round(meshes["areola"][0][0], disc_faces, *([standing[name] for name in names if name in standing] for names in (("dermis", "areola_ring"), ("skin", "excised"))))
        twice = doubled(*standing["areola_ring"], *standing["dermis"])
        uncovered = ids.index("resseccao")
        bare = comes_through(meshes["pedicle"][0][uncovered], meshes["pedicle"][1], meshes["dermis"][0][uncovered], meshes["dermis"][1])
        if bare > LIMITS["throughMm2"]:
            failed.append(f"{key}: o pedículo atravessa a sua derme na ressecção ({bare:.0f} mm² vistos de frente)")
        if rim_mm < LIMITS["rimMm"]:
            failed.append(f"{key}: a derme em volta da aréola tem só {rim_mm:.0f} mm de largura num ponto")
        if twice > LIMITS["doubledPct"]:
            failed.append(f"{key}: a derme e o anel da aréola antiga ocupam o mesmo lugar em {twice:.0f}% dele")
    if "cover" in meshes:
        # the frames of the marking and of the opening
        astray = max(skin_shape(f, meshes["cover"][1], *edges_of(meshes["cover"][1]))[0] for f in meshes["cover"][0][-2:])
        if astray > LIMITS["coverEdgeMm"]:
            failed.append(f"{key}: o disco de pele da nova aréola tem uma aresta de {astray:.0f} mm")
    for name, stages in (("cover", ("sulco", "marca-areola")), ("bed", ("leito",))):
        for stage in stages if name in meshes else ():
            k = ids.index(stage)
            open_area = slit(meshes[name][0][k], meshes[name][1], frames[k], faces)
            if open_area > LIMITS["slitMm2"]:
                failed.append(f"{key}: fresta de {open_area:.1f} mm² entre a pele e o disco dentro dela ({stage})")
    after, measures = technique["measurements"]["after"], technique["measures"]
    for name in ("skin", "excised", "nac_skin", "dermis", "cover"):
        if name in meshes:
            areas = [area_round(f, meshes[name][1]) for f in meshes[name][0]]
            gathered = ((areas[0] < 1e-3) & (np.max(areas, axis=0) > 0.05)).mean() * 100
            if gathered > LIMITS["gatheredPct"]:
                failed.append(f"{key}: {name} começa recolhida em {gathered:.0f}% dos pontos (o relevo da pele não teria de onde ser lido)")
    if longest > LIMITS["edgeMm"]:
        failed.append(f"{key}: aresta da pele de {longest:.0f} mm")
    if folded > LIMITS["foldedMm"]:
        failed.append(f"{key}: {folded:.0f} mm de pele dobrada sobre si")
    if rough > LIMITS["roughPct"]:
        failed.append(f"{key}: pele áspera no terço de cima ({rough:.1f}% das arestas dobram mais de 20°)")
    if moved > LIMITS["borderMm"]:
        failed.append(f"{key}: a borda da pele operada sai {moved:.1f} mm do tronco")
    if room < LIMITS["openingMm"]:
        failed.append(f"{key}: a abertura do tronco passa {-room:.1f} mm da borda da pele operada")
    if within > LIMITS["withinMm2"]:
        failed.append(f"{key}: {within:.0f} mm² da pele que fica dentro do círculo da nova aréola")
    for name, (far, share) in out.items():
        if share > LIMITS["outsidePct"]:
            failed.append(f"{key}: {name} atravessa a pele ({share:.1f}% dos pontos, até {far:.1f} mm)")
    tubes = {name: tube_shape(meshes[name][0]) for name in vessels}
    for name, (uneven, wrung) in tubes.items():
        if uneven > LIMITS["ringPct"]:
            failed.append(f"{key}: {name} com um anel {uneven:.0f}% fora do redondo")
        if wrung < LIMITS["wrungPct"]:
            failed.append(f"{key}: {name} afina até {wrung:.0f}% do raio entre dois quadros")
    taken, beyond = ids.index("resseccao"), 0.0
    specimen = Surface(meshes["resection"][0][0], meshes["resection"][1])
    for name in vessels:
        course = [f.reshape(-1, 6, 3).mean(1) for f in meshes[name][0]]
        if np.linalg.norm(np.diff(course[0], axis=0), axis=1).sum() < LIMITS["crumbMm"]:
            failed.append(f"{key}: {name} é uma migalha")
        if np.linalg.norm(course[taken] - course[0], axis=1).min() > 20.0:
            beyond = max(beyond, -float(specimen.query(course[0])[1].min()))
    if beyond > LIMITS["leavingMm"]:
        failed.append(f"{key}: um vaso sai com a peça {beyond:.0f} mm fora dela")
    pole = lower_pole(frames[-1], faces, float(disc[0, 1]))
    if not LIMITS["lowerPole"][0] < pole < LIMITS["lowerPole"][1]:
        failed.append(f"{key}: polo inferior com razão {pole:.2f} entre a largura e a altura")
    if abs(after["nippleToFoldMm"] - technique["nippleAboveFoldMm"]) > LIMITS["nippleMm"]:
        failed.append(f"{key}: mamilo a {after['nippleToFoldMm']} mm do sulco")
    if abs(measures["areolaResultMm"] - measures["areolaNewMm"]) > LIMITS["areolaMm"]:
        failed.append(f"{key}: aréola de {measures['areolaResultMm']} mm")
    if not 0.2 * technique["measurements"]["before"]["volumeMl"] < after["volumeMl"] < technique["measurements"]["before"]["volumeMl"]:
        failed.append(f"{key}: volume de {after['volumeMl']} mL depois da operação")
    pieces = "; ".join(f"{name} até {far:.1f} mm ({share:.1f}%)" for name, (far, share) in out.items())
    pieces += "; peças moles: " + "; ".join(f"{name} dobras até {crumpled:.1f}%, volume no mínimo {kept:.0f}%" for name, (crumpled, kept) in soft.items())
    pieces += f"; ponta mais solta {max(far for far, _ in thorns.values()):.0f} mm; {sum(not holes for holes in pierced.values())} de {len(pierced)} peças fechadas e sem furo"
    cuts = f"cortes com até {max(turned for turned, _ in saws.values()):.0f}° de vai e vem" + ("" if rim_mm is None else f", derme de {rim_mm:.0f} mm ou mais em volta da aréola, sob {twice:.0f}% do anel dela, atravessada em {bare:.0f} mm²")
    lines = [f"{key}: {len(frames[0])} vértices de pele, maior aresta {longest:.0f} mm, dobrada {folded:.0f} mm, áspera {rough:.2f}%; {cuts}; {within:.0f} mm² dentro da aréola; borda {moved:.2f} mm, abertura {room:.1f} mm para dentro dela; fora da pele: {pieces}; {len(tubes)} trechos de vasos e nervos, anel até {max(u for u, _ in tubes.values()):.1f}% fora do redondo, entre quadros no mínimo {min(k for _, k in tubes.values()):.0f}% do raio, saem com a peça até {beyond:.1f} mm fora dela; polo inferior: razão {pole:.2f}"]
    return lines, failed


def vessels_of(data: dict, key: str) -> set[str]:
    """Names (after "_step_") of the vessels and nerves of a technique."""
    own = {mesh["name"] for mesh in data["techniques"][key]["meshes"]}
    return {mesh["name"].split("_step_")[1] for mesh in data["meshes"] if mesh["name"] in own and mesh["tissue"] in ("artery", "nerve")}


def main() -> None:
    units = json.loads((ROOT / "src/data/hybridTorsoManifest.json").read_text())["landmarks"]["unitsPerMm"]
    chosen, jobs = set(sys.argv[1:]), []
    for path in sorted((ROOT / "src/data").glob("mammaplastySteps*.json")):
        data = json.loads(path.read_text())
        named = [(key, technique) for key, technique in data["techniques"].items() if not chosen or key in chosen]
        if named:
            opening = carried_opening(data["hole"], data["state"])
            jobs += [(key, technique, opening, units, vessels_of(data, key)) for key, technique in named]
    failed: list[str] = []
    with ProcessPoolExecutor(max_workers=3) as pool:
        for lines, wrong in pool.map(check, *zip(*jobs)):
            print("\n".join(lines), flush=True)
            failed += wrong
    print("\n".join(f"FALHA: {line}" for line in failed) or "ok")
    sys.exit(1 if failed or not jobs else 0)


if __name__ == "__main__":
    main()
