#!/usr/bin/env python3
"""Mastectomy and breast reconstruction with pedicled myocutaneous flaps, step by step
(docs/plano-retalhos-miocutaneos.md).

Three sequences, written in the format of the mammaplasty steps (build_mammaplasty_steps.Writer: positions of every
mesh at its key frames, uint16 over one box, and indices):

  mastectomia     total mastectomy through a transverse ellipse that takes the nipple-areola complex: marking,
                  incision, skin flaps raised in the subcutaneous plane, the breast taken off the pectoralis major with
                  its fascia, the bed (the flaps on the wall) and the closure without reconstruction
  grande-dorsal   immediate reconstruction with the pedicled latissimus dorsi myocutaneous flap and an implant: the
                  skin island designed on the back, the muscle freed and reflected on its thoracodorsal pedicle, passed
                  through the axillary tunnel, the back closed, the implant under the muscle, the inset
  tram            immediate reconstruction with the ipsilateral pedicled TRAM flap: the lower abdominal island and its
                  zones, the rectus raised on the superior epigastric vessels, the 180 degree turn through the
                  epigastric tunnel, the inset of zones I to III and the abdominal closure

How (flap_geometry.py): everything is placed and moved in the chart of the trunk (the chart of the breast widened to
the back and the abdomen) and its unrolled plane over the wall. The skin is meshed in that plane with the lines of
each step among its edges. A flap moves in the plane (rotation about its pivot, the pull through a tunnel, a page
roll to show its deep surface) and comes back to the model over the wall; its pedicle is a curve of fixed length from
its origin to the hilum. The reconstructed breast is the envelope of the breast at rest (the immediate
reconstruction refills the skin it keeps), and the tissue of the flap is shaped into it with the chart of the
breast: the outline of the flap goes to the outline of the pocket and every point of the flap keeps its share of
the thickness between the wall and that envelope.

Outputs:
  src/data/reconstructionSteps.json                  structures, meshes, frames, measures of the three sequences
  public/models/hybrid/reconstruction-<key>.bin      positions at the key frames and indices, per sequence

Usage: python3 scripts/hybrid/build_flaps.py [--only mastectomia] [--figures DIR]
       (after decode_model.mjs and build_anatomy_layers.py)
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from scipy.ndimage import gaussian_filter, grey_closing
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).parent))
import build_breast as bb  # noqa: E402
import build_mammaplasty_steps as bms  # noqa: E402
import flap_geometry as fg  # noqa: E402
import mammaplasty_result as mr  # noqa: E402
from surface import Surface  # noqa: E402

OUT_JSON = bb.ROOT / "src/data/reconstructionSteps.json"
OUT_BIN = bb.ROOT / "public/models/hybrid/reconstruction-{key}.bin"
MM = bb.MM
SOURCE = "Reconstrução mamária (este projeto)"
LICENSE = "Gerado neste projeto sobre as malhas do modelo (CC BY-SA 4.0, como a obra derivada)"
LIFT = 0.15  # mm: a skin patch lies this far over the skin of the trunk it replaces

# ---- mastectomy ------------------------------------------------------------------------------------
FLAP_MM = 6.0  # thickness of the skin flaps (skin and the subcutaneous layer kept on them)
ELLIPSE = {"a": 54.0, "b": 27.0, "tilt": 14.0, "shift": 10.0}  # semi-axes in the unrolled plane (mm), tilt up towards the axilla
# (degrees) and shift of the centre from the nipple towards the axilla along the axis (mm)
LIMITS = {"top": 112.0, "sternalU": 24.0, "belowFold": 15.0, "ldMargin": 4.0, "round": 10.0, "lateralU": 246.0}
# lateralU: the skin patch stops at this u (84 degrees from the front): behind it the side of the breast overhangs the
# chest wall, and a skin made as a height over the chart cannot follow an overhang (the latissimus border is ~1 cm further)
SKIRT = 14.0  # mm of skin round the dissection that stays as it is (the trunk skin overlaps it)
SPACING = 3.0
FLAP_RAISE = 38.0  # degrees: the flaps raised as by retractors
SCAR_EXTENSION = 12.0  # mm the scar of the closure runs past each tip of the ellipse (the dog-ears are taken up)
REMOVAL_FADE = (25.0, 62.0, 95.0)  # mm inside the limits over which the skin comes down to the wall: the thicker the tissue at
REMOVAL_SLOPE = 0.45  # the limit, the longer the way down (steepest slope), so the limits do not show as steps in the skin; the
# last width only where the limit is that far from the wound (under the clavicle)
FAT_FADE = 10.0  # mm from the limits over which the fat kept on the flaps reaches its thickness
MOUND_FADE = (10.0, 60.0)  # mm inside the limits over which the breast itself (what stands over the trunk) is gone: at once
MOUND_SLOPE = 0.12  # above the fold, slowly where it runs up past the limits (under the clavicle, towards the axilla)
BRIDGE = 24.0  # mm: the skin of the bed is a taut cloth, it bridges the hollows up to twice this wide instead of going in
BED_EDGE = 16.0  # mm inside the limits over which the skin that stays goes on into it
CLOSED_TAUT = 8.0  # mm: how far the closed skin evens out the bed
SPECIMEN_OUT = np.array([75.0, -125.0, 95.0])  # mm: where the specimen is laid (medial, down, forward)

COLORS = {
    "skin": "#e7b8a0", "excised": "#e9a27f", "dermis": "#d97a82", "fat": "#f2cf5b", "gland": "#f0a8b5", "duct": "#e88fa0",
    "ligament": "#f7e3c8", "fascia": "#c9d6e8", "nac": "#9b5a47", "muscle": "#b5483f", "muscle-cut": "#8e2f2a",
    "implant": "#cfe3f3", "artery": "#d32f2f", "vein": "#2a5bb8", "nerve": "#f5d547", "artery-cut": "#8d3b3b",
    "marking": "#2536a8", "limit": "#0f766e", "incision": "#b91c1c", "scar": "#7d2f32", "suture": "#f472b6",
    "zone-1": "#16a34a", "zone-2": "#84cc16", "zone-3": "#f59e0b", "zone-4": "#dc2626", "sheath": "#d9dde3",
}


def smooth01(t):
    return fg.smootherstep(t)


# --------------------------------------------------------------------------------------------------
# set-up: chart of the trunk, breast chart, model meshes
# --------------------------------------------------------------------------------------------------
WALL_STRUCTURES = {"chest-wall", "costal-cartilages", "intercostal-muscles", "serratus-anterior", "pectoralis-major", "pectoralis-minor",
                   "teres-major", "infraspinatus", "rhomboids", "serratus-posterior", "thoracolumbar-fascia", "subscapularis"}
ABDOMINAL_WALL = ["za_Rectus_abdominis_musclel", "za_Rectus_abdominis_muscler", "za_Linea_alba", "za_Internal_abdominal_oblique_musclel",
                  "mirror_bp43_FJ1452M", "bp43_FJ1452M"]


class Setup:
    def __init__(self) -> None:
        names = [m["name"] for m in bb.MANIFEST["meshes"] if m["structure"] in WALL_STRUCTURES]
        wall = [bb.mesh(n) for n in [*names, "bp43_FJ3279", *ABDOMINAL_WALL]]  # FJ3279: the scapula
        self.skin_mesh = bb.mesh(bb.SKIN)
        self.trunk = fg.Trunk([self.skin_mesh], wall)
        self.breast = bb.Breast("op", bb.trunk_axis())
        self.notch = bb.layer_landmark("esterno.incisura-jugular")

    def uv(self, plane: np.ndarray) -> np.ndarray:
        return self.trunk.uv(plane[:, 0], plane[:, 1])


def landmark(name: str, index: int | None = None) -> np.ndarray:
    value = np.array(bb.MANIFEST["landmarks"][name], float)
    return (value[index] if index is not None else value) / MM


def layer_point(ident: str) -> np.ndarray:
    return bb.layer_landmark(ident)


# --------------------------------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------------------------------
def ellipse_points(centre, a: float, b: float, tilt_deg: float, n: int = 160) -> np.ndarray:
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    c, s = np.cos(np.radians(tilt_deg)), np.sin(np.radians(tilt_deg))
    x, y = a * np.cos(t), b * np.sin(t)
    return np.c_[centre[0] + c * x - s * y, centre[1] + s * x + c * y]


def skin_length(trunk: fg.Trunk, a, b, n: int = 200) -> float:
    """Length on the skin (mm) of the line of the plane from a to b. The plane is unrolled along the wall: where fat lies
    over it the skin is longer than the plane."""
    xy = np.linspace(a, b, n)
    uv = trunk.uv(xy[:, 0], xy[:, 1])
    p = trunk.ch.to_model(np.c_[uv, trunk.sample(trunk.skin, uv[:, 0], uv[:, 1])])
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())


def plane_from(trunk: fg.Trunk, start, axis, length: float) -> float:
    """Distance to go in the plane from a point along an axis to cover a length on the skin."""
    start, axis = np.asarray(start, float), np.asarray(axis, float)
    lo, hi = 0.0, 1.5 * length
    for _ in range(24):
        mid = 0.5 * (lo + hi)
        if skin_length(trunk, start, start + mid * axis) < length:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def plane_half(trunk: fg.Trunk, centre, axis, half: float) -> float:
    """Half length in the plane of a line through a centre whose length on the skin is 2 half."""
    centre, axis = np.asarray(centre, float), np.asarray(axis, float)
    lo, hi = 0.3 * half, 1.5 * half
    for _ in range(24):
        mid = 0.5 * (lo + hi)
        if skin_length(trunk, centre - mid * axis, centre + mid * axis) < 2 * half:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def resampled(line: np.ndarray, n: int) -> np.ndarray:
    """A polyline with n points evenly spaced along it."""
    line = np.asarray(line, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    at = np.linspace(0, s[-1], n)
    return np.stack([np.interp(at, s, line[:, c]) for c in range(line.shape[1])], 1)


def rounded(line: np.ndarray, sigma: float = 2.0) -> np.ndarray:
    """A polyline without corners, its ends in place."""
    out = fg.smooth_polyline(line, sigma)
    end = smooth01(np.minimum(np.arange(len(line)), np.arange(len(line))[::-1]) / (2 * sigma))[:, None]
    return (1 - end) * line + end * out


def tube_frames(lines: list[list[np.ndarray]], radius, sides: int = 6) -> tuple[list[np.ndarray], np.ndarray]:
    """Tubes along polylines given at every frame (lines[k] = the polylines at frame k, same point counts); `radius`: one
    for all, or for every polyline its own, or its own along it."""
    frames, faces = [], None
    for polylines in lines:
        radii = radius if isinstance(radius, list) else [radius] * len(polylines)
        parts = [bms.tube_mesh(p, r, sides, normal0=[0.0, 0.0, 1.0]) for p, r in zip(polylines, radii)]
        verts, f = bms.merge(parts)
        frames.append(verts)
        faces = f
    return frames, faces


def surface_line(trunk: fg.Trunk, plane_xy: np.ndarray, radius_of, step: float = 1.5, lift: float = 0.6) -> np.ndarray:
    """A polyline of the plane laid on a surface (radius_of(u, v) -> r), slightly over it, in model space."""
    line = LineString(plane_xy)
    d = np.r_[np.arange(0, line.length, step), line.length]
    xy = np.array([line.interpolate(x).coords[0] for x in d])
    uv = trunk.uv(xy[:, 0], xy[:, 1])
    return trunk.ch.to_model(np.c_[uv, radius_of(uv[:, 0], uv[:, 1]) + lift])


def untangle(xy: np.ndarray, tri: np.ndarray, fixed: np.ndarray, rest: np.ndarray, rounds: int = 300) -> np.ndarray:
    """Free vertices of triangles that a map turned over (or squashed below a tenth of their rest area) are moved to
    the mean of their neighbours, round after round, until none is left (the tips of a closed ellipse)."""
    out = xy.copy()
    edges = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    n = len(xy)
    a0 = mr.signed_areas(rest, tri)
    for _ in range(rounds):
        a1 = mr.signed_areas(out, tri)
        bad = (a1 * np.sign(a0) < 0.1 * np.abs(a0))
        if not bad.any():
            break
        verts = np.unique(tri[bad])
        verts = verts[~fixed[verts]]
        if not len(verts):
            break
        # one ring about every vertex to move, a little wider each round
        move = np.zeros(n, bool)
        move[verts] = True
        sum_ = np.zeros((n, 2))
        cnt = np.zeros(n)
        for a, b in ((0, 1), (1, 0)):
            np.add.at(sum_, edges[:, a], out[edges[:, b]])
            np.add.at(cnt, edges[:, a], 1)
        mean = sum_ / np.maximum(cnt, 1)[:, None]
        out[move] = 0.5 * out[move] + 0.5 * mean[move]
    return out


def signed_area_flips(xy: np.ndarray, tri: np.ndarray, rest: np.ndarray) -> int:
    a0 = mr.signed_areas(rest, tri)
    a1 = mr.signed_areas(xy, tri)
    return int(((a0 > 0) != (a1 > 0)).sum())


def under_the_skin(pos: np.ndarray, idx: np.ndarray, skin: np.ndarray, tri: np.ndarray, depth: float = 0.9) -> np.ndarray:
    """What lies under a piece of skin (wound inwards), none of its triangles nearer than `depth` to it."""
    cover = Surface(skin, tri)
    pos = pos.copy()
    weights = np.array([[i, j, 4 - i - j] for i in range(5) for j in range(5 - i)]) / 4  # points spread over a triangle
    for _ in range(6):
        points = np.einsum("kc,tcx->tkx", weights, pos[idx]).reshape(-1, 3)
        point, under, inwards = cover.query(points)  # (wound inwards: under it is over its normals, and negative)
        near = np.abs(under) < 12.0
        over = near & (np.abs(((points - point) * inwards).sum(1)) > 0.99 * np.abs(under))  # straight under it, not past its border
        need = np.where(over, np.maximum(depth + under, 0.0), 0.0).reshape(len(idx), -1)
        if need.max() < 0.05:
            break
        way = inwards.reshape(len(idx), -1, 3)[np.arange(len(idx)), need.argmax(1)]
        push, amount = np.zeros_like(pos), np.zeros(len(pos))
        for c in range(3):
            np.maximum.at(amount, idx[:, c], need.max(1))
            np.add.at(push, idx[:, c], way * need.max(1)[:, None])
        length = np.linalg.norm(push, axis=1)
        pos += push / np.maximum(length, 1e-9)[:, None] * amount[:, None]
    return pos


# --------------------------------------------------------------------------------------------------
# 1. mastectomy
# --------------------------------------------------------------------------------------------------
class Mastectomy:
    """Design, skin and specimen of the total mastectomy; its bed is where both reconstructions start."""

    FRAMES = [
        ("marcacao", "Marcação"),
        ("incisao", "Incisão"),
        ("retalhos", "Retalhos cutâneos levantados"),
        ("resseccao:1", "Exérese da mama"),
        ("resseccao", "Exérese da mama"),
        ("leito", "Leito da mastectomia"),
        ("fechamento", "Fechamento sem reconstrução"),
    ]

    def __init__(self, s: Setup) -> None:
        self.s = s
        tr = self.trunk = s.trunk
        br = s.breast
        nipple_uv = br.ch.nipple[:2]
        self.centre = np.array([float(tr.sigma_of(nipple_uv[0], nipple_uv[1])[0]), float(nipple_uv[1])])
        e = ELLIPSE
        self.axis = np.array([np.cos(np.radians(e["tilt"])), np.sin(np.radians(e["tilt"]))])
        self.nipple = self.centre.copy()
        self.centre = self.centre + e["shift"] * self.axis
        self.ellipse = Polygon(ellipse_points(self.centre, e["a"], e["b"], e["tilt"]))
        self.ends = np.array([self.centre - e["a"] * self.axis, self.centre + e["a"] * self.axis])  # medial, lateral
        self.limits = self.dissection_limits()
        # the skirt round the limits, narrower on the lateral side (see LIMITS.lateralU)
        taus = np.arange(-250.0, 260.0, 4.0)
        lateral = np.c_[tr.sigma_of(np.full(len(taus), LIMITS["lateralU"] + 5.0), taus), taus]
        keep = Polygon(np.r_[lateral, [[-400.0, taus[-1]], [-400.0, taus[0]]]])
        self.domain = self.limits.buffer(SKIRT).intersection(keep).simplify(0.2)
        # the line that parts the upper and lower flaps: the axis of the ellipse, from its ends to the limits
        far = 400.0
        self.split = [LineString([self.ends[0], self.ends[0] - far * self.axis]).intersection(self.limits),
                      LineString([self.ends[1], self.ends[1] + far * self.axis]).intersection(self.limits)]
        self.split = [g if g.geom_type == "LineString" else max(g.geoms, key=lambda x: x.length) for g in self.split]
        upper_half = Polygon(np.r_[[self.ends[0] - far * self.axis, self.ends[1] + far * self.axis],
                                   [self.ends[1] + far * self.axis + far * np.array([-self.axis[1], self.axis[0]])],
                                   [self.ends[0] - far * self.axis + far * np.array([-self.axis[1], self.axis[0]])]])
        self.upper_region = self.limits.difference(self.ellipse).intersection(upper_half)
        self.lower_region = self.limits.difference(self.ellipse).difference(upper_half)
        self.mesh_skin()
        self.post_mastectomy_field()

    # ---- design ---------------------------------------------------------------------------------
    def dissection_limits(self) -> Polygon:
        """Limits of the flaps in the plane: 2 cm below the clavicle, the border of the sternum, 15 mm below the
        fold, the anterior border of the latissimus dorsi."""
        tr, br = self.trunk, self.s.breast
        ld, ldi = bb.mesh("bp30_FMA13359")
        f = tr.flat(ld)
        taus = np.arange(-120.0, LIMITS["top"] + 0.1, 2.0)
        # anterior border of the latissimus: the least sigma of the muscle at each height (over the lateral chest)
        border = []
        for t in taus:
            sel = np.abs(f[:, 1] - t) < 3.0
            border.append(f[sel, 0].min() if sel.any() else np.nan)
        border = np.array(border)
        ok = ~np.isnan(border)
        border = np.interp(taus, taus[ok], border[ok]) - LIMITS["ldMargin"]
        border = gaussian_filter(border, 4.0, mode="nearest")
        border = np.minimum(border, tr.sigma_of(np.full(len(taus), LIMITS["lateralU"]), taus))
        self.ld_border = np.c_[border, taus]
        medial = np.c_[tr.sigma_of(np.full(len(taus), LIMITS["sternalU"]), taus), taus]
        # bottom: 15 mm below the fold, along sigma from the sternal border to the latissimus
        sig = np.linspace(medial[:, 0].min(), border.max(), 120)
        u = tr.u_of(sig, np.zeros_like(sig))
        lo, hi = br.fold_range
        fold = br.curve("fold", np.clip(u, lo, hi)) - LIMITS["belowFold"]
        bottom = np.c_[sig, fold]
        bottom = bottom[(bottom[:, 0] > np.interp(bottom[:, 1], taus, medial[:, 0])) & (bottom[:, 0] < np.interp(bottom[:, 1], taus, border))]
        tau_bottom_medial, tau_bottom_lateral = bottom[0, 1], bottom[-1, 1]
        left = medial[medial[:, 1] >= tau_bottom_medial]
        right = self.ld_border[self.ld_border[:, 1] >= tau_bottom_lateral]
        ring = np.r_[bottom, right, [[right[-1, 0], LIMITS["top"]], [left[-1, 0], LIMITS["top"]]], left[::-1]]
        poly = Polygon(ring).buffer(0).intersection(tr.skin_region(SKIRT + 6.0))  # not into the opening of the arm
        poly = max(getattr(poly, "geoms", [poly]), key=lambda g: g.area)
        r = LIMITS["round"]
        return poly.buffer(-r).buffer(r).simplify(0.2)

    def mesh_skin(self) -> None:
        tr = self.trunk
        pts, tri = fg.chart_mesh(self.domain, [self.ellipse.exterior, self.limits.exterior, *self.split], SPACING)
        labels = fg.label_faces(pts, tri, [("specimen", self.ellipse), ("upper", self.upper_region), ("lower", self.lower_region), ("skirt", None)])
        self.pts, self.tri, self.labels = pts, tri, labels
        uv = tr.uv(pts[:, 0], pts[:, 1])
        guess = tr.sample(tr.skin, uv[:, 0], uv[:, 1])
        r = fg.ray_skin(tr, *self.s.skin_mesh, uv, guess=guess)
        self.rest_r = r + LIFT
        self.rest_h = self.rest_r - tr.sample(tr.wall, uv[:, 0], uv[:, 1])
        self.uv = uv

    def post_mastectomy_field(self) -> None:
        """Radius of the skin on the bed: the wall plus the flap where the breast was taken, the skin as it was
        outside the limits, a smooth way between (REMOVAL_FADE)."""
        tr = self.trunk
        sig, tau = tr.sigma, np.broadcast_to(tr.vs[None, :], tr.sigma.shape)
        plane = np.c_[sig.ravel(), tau.ravel()]
        inside = shapely.contains_xy(self.limits, plane[:, 0], plane[:, 1])
        at = plane[inside]
        dist = shapely.distance(self.limits.exterior, shapely.points(at))
        # tissue that would go at the limit itself, and the way down from there (smootherstep: steepest at 1.875 / width)
        ring = np.array(shapely.segmentize(self.limits.exterior, 4.0).coords)[:-1]
        uv = tr.uv(ring[:, 0], ring[:, 1])
        skin = np.minimum(tr.sample(tr.skin, uv[:, 0], uv[:, 1]), self.s.breast.base(uv[:, 0], uv[:, 1]))
        thick = np.maximum(skin - tr.sample(tr.wall, uv[:, 0], uv[:, 1]) - FLAP_MM, 0.0)
        over = np.maximum(tr.sample(tr.skin, uv[:, 0], uv[:, 1]) - skin, 0.0)
        w = 1.0 / np.maximum(np.hypot(at[:, :1] - ring[:, 0], at[:, 1:] - ring[:, 1]), 4.0) ** 3
        w /= w.sum(1, keepdims=True)
        least, usual, most = REMOVAL_FADE
        width = np.clip(1.875 * (w @ thick) / REMOVAL_SLOPE, least, np.clip(dist + shapely.distance(self.ellipse, shapely.points(at)), usual, most))
        def on_grid(values):
            out = np.zeros(len(plane))
            out[inside] = values
            return out.reshape(sig.shape)

        # first the trunk without the mound (its base surface): the way down is not measured from the breast itself, whose
        # overhang over the fold would be left as a rim round the bed
        U, V = np.meshgrid(tr.us, tr.vs, indexing="ij")
        base = np.minimum(tr.skin, self.s.breast.base(U.ravel(), V.ravel()).reshape(U.shape))
        r = tr.skin - on_grid(smooth01(dist / np.clip(1.875 * (w @ over) / MOUND_SLOPE, *MOUND_FADE))) * (tr.skin - base)
        # the flaps lie over the wall as a cloth: they bridge the grooves between the ribs and beside the pectoral
        r -= on_grid(smooth01(dist / width)) * np.maximum(r - (smooth_over(tr.wall, 9, 5.0) + FLAP_MM), 0.0)
        self.bed_field = gaussian_filter(grey_closing(r, footprint=disk(round(BRIDGE / fg.CELL))), 3.0)
        self.bed_share = on_grid(smooth01(dist / BED_EDGE))
        # the closed skin is drawn taut over the bed and beyond the limits, down to nothing at the outline of the patch: what
        # is left of the fold under the breast would show as a step along the limits, crossed by the skin that slides over it
        bed = tr.skin + self.bed_share * (self.bed_field - tr.skin)
        patch = shapely.contains_xy(self.domain, plane[:, 0], plane[:, 1])
        taut = np.zeros(len(plane))
        taut[patch] = smooth01(shapely.distance(self.domain.exterior, shapely.points(plane[patch])) / SKIRT)
        there = tr.covered.astype(float)  # not from the values made up inside the opening of the arm
        even = gaussian_filter(bed * there, CLOSED_TAUT / fg.CELL) / np.maximum(gaussian_filter(there, CLOSED_TAUT / fg.CELL), 1e-6)
        self.closed_field = bed + taut.reshape(sig.shape) * there * (even - bed)

    def bed_radius(self, uv: np.ndarray, rest_r: np.ndarray) -> np.ndarray:
        """Radius of skin points (given at rest) on the bed of the mastectomy."""
        tr = self.trunk
        share = tr.sample(self.bed_share, uv[:, 0], uv[:, 1])
        return rest_r + share * (tr.sample(self.bed_field, uv[:, 0], uv[:, 1]) - rest_r)

    def closed_radius(self, uv: np.ndarray) -> np.ndarray:
        """Radius of the skin over the points of the chart once the wound is closed."""
        tr = self.trunk
        return tr.sample(self.closed_field, uv[:, 0], uv[:, 1]) + LIFT * (1 - tr.sample(self.bed_share, uv[:, 0], uv[:, 1]))

    # ---- poses of the skin ------------------------------------------------------------------------
    def hinge(self, sigma: np.ndarray, upper: bool) -> np.ndarray:
        """Height (tau) of the limit above (upper flap) or below (lower flap) points of the plane."""
        out = np.empty(len(sigma))
        for i, x in enumerate(sigma):
            cut = self.limits.intersection(LineString([(x, -500.0), (x, 500.0)]))
            ys = np.array(cut.coords)[:, 1] if cut.geom_type == "LineString" else np.concatenate([np.array(g.coords)[:, 1] for g in getattr(cut, "geoms", [])] or [[0.0]])
            out[i] = ys.max() if upper else ys.min()
        return out

    def raised(self, flat: np.ndarray, region: np.ndarray) -> np.ndarray:
        """Flaps raised as by retractors: each column of a flap turns about its limit (the hinge) away from the wall,
        fully over the middle of the ellipse and not at all beyond its ends."""
        out = flat.copy()
        lo, hi = self.ends[:, 0].min(), self.ends[:, 0].max()
        weight = smooth01((flat[:, 0] - lo) / 40.0) * smooth01((hi - flat[:, 0]) / 40.0)
        # the skin is whole along the axis beyond the tips: no turn there
        split = unary_union(self.split)
        weight *= smooth01(shapely.distance(split, shapely.points(flat[:, 0], flat[:, 1])) / 25.0)
        tr = self.trunk
        for upper, name in ((True, "upper"), (False, "lower")):
            sel = (region == name) & (weight > 0)
            if not sel.any():
                continue
            x = flat[sel]
            tau_h = self.hinge(x[:, 0], upper)
            h_h = tr.skin_height(x[:, 0], tau_h) + LIFT
            delta = (tau_h - x[:, 1]) if upper else (x[:, 1] - tau_h)
            dh = x[:, 2] - h_h
            a = np.radians(FLAP_RAISE) * weight[sel]
            d2 = delta * np.cos(a) - dh * np.sin(a)
            h2 = delta * np.sin(a) + dh * np.cos(a)
            out[sel, 1] = (tau_h - d2) if upper else (tau_h + d2)
            out[sel, 2] = h_h + h2
        return out

    def closure(self) -> np.ndarray:
        """Plane positions of the skin that stays when the ellipse is closed: its upper and lower edges meet on its
        axis, the outline of the patch stays (mean value map)."""
        keep = self.labels != "specimen"
        tri = self.tri[keep]
        used = np.unique(tri)
        pts = self.pts
        on_ellipse = shapely.distance(self.ellipse.exterior, shapely.points(pts)) < fg.NODE
        on_outline = shapely.distance(self.domain.exterior, shapely.points(pts)) < fg.NODE
        target = pts.copy()
        # an edge point at x = a cos t along the axis goes to (a + SCAR_EXTENSION) cos t: the upper and lower edges meet
        # and the tips move out along the axis, so the skin beyond them stretches instead of folding (no dog-ears)
        rel = pts[on_ellipse] - self.centre
        x = np.clip((rel @ self.axis) / ELLIPSE["a"], -1, 1)
        target[on_ellipse] = self.centre + ((ELLIPSE["a"] + SCAR_EXTENSION) * x)[:, None] * self.axis
        fixed = np.zeros(len(pts), bool)
        fixed[on_ellipse | on_outline] = True
        geom = np.c_[pts, np.zeros(len(pts))]
        sub = np.zeros(len(pts), bool)
        sub[used] = True
        out = pts.copy()
        index = -np.ones(len(pts), int)
        index[used] = np.arange(len(used))
        solved = mr.mean_value_solve(geom[used], index[tri], fixed[used], target[used])
        out[used] = untangle(solved, index[tri], fixed[used], pts[used])
        self.closure_flips = signed_area_flips(out, tri, pts)
        return out


    def free_skin(self) -> np.ndarray:
        """How far every vertex of the skin may rise over the tissue under it: not at all at the outline of the patch."""
        return smooth01(shapely.distance(self.domain.exterior, shapely.points(self.pts)) / DRAPE_EDGE)

    # ---- the sequence -------------------------------------------------------------------------------
    def vertex_regions(self) -> np.ndarray:
        """Region of every vertex of the skin mesh: that of most of its faces."""
        out = np.full(len(self.pts), "skirt", dtype=object)
        # the edge of the wound belongs to the flaps: it goes up with them (the skin of the specimen moves on its own)
        for name in ("specimen", "upper", "lower"):
            v = np.unique(self.tri[self.labels == name])
            out[v] = name
        return out

    def skin_frames(self) -> dict:
        """Plane positions (sigma, tau, h) of the skin vertices at the poses of the sequence."""
        tr = self.trunk
        rest = np.c_[self.pts, self.rest_h]
        region = self.vertex_regions()
        raised = self.raised(rest, region)
        bed_r = self.bed_radius(self.uv, self.rest_r)
        bed = np.c_[self.pts, bed_r - tr.sample(tr.wall, self.uv[:, 0], self.uv[:, 1])]
        closed_xy = self.closure()
        uv2 = tr.uv(closed_xy[:, 0], closed_xy[:, 1])
        r2 = self.closed_radius(uv2)
        closed = np.c_[closed_xy, r2 - tr.sample(tr.wall, uv2[:, 0], uv2[:, 1])]
        return {"rest": rest, "raised": raised, "bed": bed, "closed": closed, "region": region}

    def build(self) -> tuple[bms.Writer, dict]:
        tr = self.trunk
        frames = self.FRAMES
        n = len(frames)
        k_of = {fid: k for k, (fid, _) in enumerate(frames)}
        sk = self.skin_frames()
        model = {name: tr.model(sk[name]) for name in ("rest", "raised", "bed", "closed")}
        writer = bms.Writer(n)
        key = "mastectomia"
        sid = lambda part: f"recon-{part}-{key}"  # noqa: E731
        pose = ["rest", "rest", "raised", "raised", "raised", "bed", "closed"]
        # skin of the flaps and round them
        keep = self.labels != "specimen"
        writer.add("recon_mast_skin", sid("skin"), "Pele (retalhos da mastectomia)", COLORS["skin"], 1.0, "skin", self.tri[keep], [model[p] for p in pose])
        # the subcutaneous layer kept on the flaps (seen when they are raised)
        flap_faces = self.labels == "upper"
        flap_faces |= self.labels == "lower"
        fpts, ftri, used = fg.compact(self.pts, self.tri, flap_faces)
        spts, frac, sfaces = fg.slab(fpts, ftri)
        src = np.r_[used, used]
        # thinner towards the limits, where the dissection ends in the fat that stays, and no wall there: almost edge-on to
        # the camera, it showed through the skin as a dotted line
        from_limits = shapely.distance(self.limits.exterior, shapely.points(self.pts[src]))
        depth = (0.8 + (FLAP_MM - 0.8) * smooth01(from_limits / FAT_FADE)) * (1 - frac) + 0.6 * frac
        sfaces = sfaces[~(from_limits[sfaces] < 0.01).all(1)]
        fat_frames = []
        for p in pose:
            flat = sk[p][src].copy()
            if p == "raised":
                rest = sk["rest"][src].copy()
                rest[:, 2] -= depth
                flat = self.raised(rest, sk["region"][src])
            else:
                flat[:, 2] = np.maximum(flat[:, 2] - depth, 0.3 * (1 - frac) + (flat[:, 2] - 0.6) * frac)
            fat_frames.append(tr.model(flat))
        writer.add("recon_mast_flap_fat", sid("flap-fat"), "Subcutâneo dos retalhos", COLORS["fat"], 1.0, "fat", sfaces, fat_frames)
        # the specimen: skin of the ellipse with the nipple-areola complex, the breast and its fascia, taken en bloc
        spec_faces = self.labels == "specimen"
        motion = self.specimen_motion()
        rest_skin = model["rest"]
        spec_tri = self.tri[spec_faces]
        writer.add("recon_mast_specimen_skin", sid("specimen-skin"), "Pele da elipse (sai com a peça)", COLORS["excised"], 1.0, "skin", spec_tri, [motion[k](rest_skin) for k in range(n)])
        for name, label, color, tissue, triangles in SPECIMEN_MESHES:
            pos, idx = bb.mesh(name)
            pos, idx = fg.decimate(pos, idx, triangles)
            if tissue == "fat":
                pos = under_the_skin(pos, idx, rest_skin, spec_tri)
            # the areola and the nipple are skin: they are seen from the marking on, before the breast itself is
            part = "specimen-skin" if tissue in ("areola", "nipple") else "specimen"
            writer.add(f"recon_mast_{name}", sid(part), label, color, 1.0, tissue, idx, [motion[k](pos) for k in range(n)])
        fascia, fidx = bb.mesh("za_Pectoral_fascial")
        taken = self.limits.buffer(-2.0)
        at = shapely.points(tr.flat(fascia)[:, :2])
        inside = np.where(shapely.contains(taken, at), 1.0, -1.0) * shapely.distance(taken.exterior, at)
        pos, idx = fg.clip(fascia, fidx, inside)
        writer.add("recon_mast_fascia_specimen", sid("specimen"), "Fáscia do peitoral maior (sai com a peça)", COLORS["fascia"], 1.0, "fascia", idx, [motion[k](pos) for k in range(n)])
        pos, idx = fg.clip(fascia, fidx, -inside)
        writer.add("recon_mast_fascia_rest", sid("fascia"), "Fáscia peitoral fora da dissecção", COLORS["fascia"], 1.0, "fascia", idx, [pos] * n)
        # marking: the ellipse and the limits of the dissection, drawn on the skin at rest
        rest_radius = lambda u, v: tr.sample(tr.skin, u, v)  # noqa: E731
        ellipse = np.array(self.ellipse.exterior.coords)
        lines = [surface_line(tr, ellipse, rest_radius)]
        frames_, faces = tube_frames([lines] * n, 0.75)
        writer.add("recon_mast_ellipse", sid("marking"), "Elipse da mastectomia", COLORS["marking"], 1.0, "marking", faces, frames_)
        limit = np.array(self.limits.exterior.coords)
        pieces = bms.dashes(surface_line(tr, limit, rest_radius, step=1.0), on=6.0, off=4.0)
        frames_, faces = tube_frames([pieces] * n, 0.6)
        writer.add("recon_mast_limits", sid("limits"), "Limites da dissecção", COLORS["limit"], 1.0, "marking", faces, frames_)
        # the incision (on the skin that stays) and the scar of the closure
        frames_, faces = tube_frames([lines] * n, 0.55)
        writer.add("recon_mast_incision", sid("incision"), "Incisão", COLORS["incision"], 1.0, "marking", faces, frames_)
        ends = self.centre + np.outer([-(ELLIPSE["a"] + SCAR_EXTENSION), ELLIPSE["a"] + SCAR_EXTENSION], self.axis)
        scar_xy = np.linspace(ends[0], ends[1], 120)
        scar = surface_line(tr, scar_xy, lambda u, v: self.closed_radius(np.c_[u, v]), step=1.5, lift=0.5)
        frames_, faces = tube_frames([[scar]] * n, 0.9)
        writer.add("recon_mast_scar", sid("scar"), "Cicatriz transversa", COLORS["scar"], 1.0, "marking", faces, frames_)
        points = self.anchors(writer, model, scar, k_of["resseccao"])
        values = self.measures(model)
        values["scarMm"] = round(fg.polyline_length(scar))
        start = np.array(points["specimen"]) / MM
        arrows = [{"frame": k_of["resseccao:1"], "from": r3(start * MM), "to": r3(motion[k_of["resseccao"]](start[None])[0] * MM), "color": "#e08a2e"}]
        info = {"frames": [{"id": f, "label": label} for f, label in frames], "points": points, "measures": values, "arrows": arrows}
        return writer, info

    def specimen_motion(self):
        """Rigid motion of the specimen at every frame: in place until it is taken, then laid medially, down and
        forwards, by a way that first lifts it off the wall."""
        pos, idx = bb.mesh("hra_VH_F_fat_L")
        centre = pos.mean(0)
        def make(fraction: float, lift: float, angle: float):
            c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
            rot = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
            shift = SPECIMEN_OUT * fraction + np.array([0.0, 0.0, lift])
            return lambda p: (np.asarray(p) - centre) @ rot.T + centre + shift
        ident = lambda p: np.asarray(p)  # noqa: E731
        return [ident, ident, ident, make(0.45, 45.0, -12.0), make(1.0, 0.0, -25.0), make(1.0, 0.0, -25.0), make(1.0, 0.0, -25.0)]

    def anchors(self, writer, model: dict, scar: np.ndarray, taken: int) -> dict:
        """Where the labels and the camera of the steps are (model units): labels on what moves as the first frame has it
        (rides). `taken`: the frame of the specimen laid aside."""
        def on(xy, pose="rest"):
            i = int(np.argmin(np.linalg.norm(self.pts - np.asarray(xy), axis=1)))
            return model[pose][i]
        lim = self.limits
        minx, miny, maxx, maxy = lim.bounds
        cx = (minx + maxx) / 2
        out = {
            "centre": on(self.nipple),
            "ellipse": on(self.centre + np.array([0.0, ELLIPSE["b"]])),
            "nac": on(self.nipple),
            "limit-top": on((cx, maxy - 1)),
            "limit-medial": on((minx + 2, 40.0)),
            "limit-bottom": on((cx, np.array(lim.exterior.coords)[:, 1].min() + 2)),
            "limit-lateral": on((maxx - 3, 40.0)),
            "flap-upper": on(self.centre + np.array([0.0, 45.0])),
            "flap-lower": on(self.centre + np.array([10.0, -40.0])),
            "pectoralis": on(self.centre + np.array([0.0, 30.0]), "bed"),
            "bed": on(self.centre, "bed"),
            "scar": scar[len(scar) // 2],
        }
        full = {m["name"]: m for m in writer.meshes}
        fat, fascia = full["recon_mast_hra_VH_F_fat_L"]["full"], full["recon_mast_fascia_specimen"]
        out["specimen"] = fat[0][np.argmax(fat[0][:, 2])]
        # the fascia is on the deep face of the specimen: its label goes where, from the front, it is seen beside the breast
        seen, edge = fascia["full"][taken][:, :2], np.unique(np.concatenate(fg.boundary_loops(fascia["faces"])))
        beside = np.minimum(cKDTree(fat[taken][:, :2]).query(seen)[0], 2 * cKDTree(seen[edge]).query(seen)[0])
        out["fascia"] = fascia["full"][0][int(np.argmax(beside))]
        return {k: r3(np.asarray(v) * MM) for k, v in out.items()}

    def skin_axes(self) -> tuple[float, float]:
        """Half length and half height of the ellipse measured on the skin (mm)."""
        tr, e = self.trunk, ELLIPSE
        nrm = np.array([-self.axis[1], self.axis[0]])
        return (skin_length(tr, self.centre - e["a"] * self.axis, self.centre + e["a"] * self.axis) / 2,
                skin_length(tr, self.centre - e["b"] * nrm, self.centre + e["b"] * nrm) / 2)

    def measures(self, model: dict) -> dict:
        """Ellipse on the skin, area of skin taken, specimen volume, thickness of the flaps."""
        half_length, half_height = self.skin_axes()
        spec = self.labels == "specimen"
        tri = self.tri[spec]
        p = model["rest"]
        area = 0.5 * np.linalg.norm(np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]]), axis=1).sum()
        volume = bb.mound_volumes(self.s.breast)[0]
        return {
            "ellipseLengthMm": round(2 * half_length), "ellipseHeightMm": round(2 * half_height),
            "ellipseTiltDeg": ELLIPSE["tilt"], "skinAreaCm2": round(area / 100), "flapMm": FLAP_MM,
            "breastMl": round(volume),
        }


# --------------------------------------------------------------------------------------------------
# helpers of the flaps
# --------------------------------------------------------------------------------------------------
def rides(mesh: dict, k: int, target: np.ndarray) -> np.ndarray:
    """The point of a label on a piece that moves (a mesh of the writer), given where it should be at frame k: the nearest
    vertex, where the first frame puts it. The viewer snaps the label to that vertex and then follows it through the key
    frames (build_mammaplasty_steps.anchors; checked by scripts/app/check_views.mjs)."""
    return mesh["full"][0][int(np.argmin(np.linalg.norm(mesh["full"][k] - target, axis=1)))]


def rot2(angle: float) -> np.ndarray:
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, -s], [s, c]])


def island_constraints(placed_centre: np.ndarray, mast, axes: tuple[float, float], ring: np.ndarray, place) -> tuple[np.ndarray, np.ndarray]:
    """Points of the island after the placement and where the molding takes them: the island is the defect at its size
    on the skin, so in the plane it is larger than the defect; the map ellipse to ellipse is affine (along and across
    the axis of the defect). Ring and inner rings, so that the interior follows the same map and cannot fold."""
    pts = [place(ring)]
    for frac in (0.33, 0.66):
        pts.append(placed_centre + (place(ring) - placed_centre) * frac)
    pts.append(placed_centre[None])
    pts = np.vstack(pts)
    return pts, island_affine(pts, mast, axes)


def island_affine(pts: np.ndarray, mast, axes: tuple[float, float]) -> np.ndarray:
    """The affine map that takes the placed island (an ellipse of the size of the defect on the skin) onto the defect."""
    ax = mast.axis
    nrm = np.array([-ax[1], ax[0]])
    a_s, b_s = axes
    local = np.c_[(pts - mast.centre) @ ax, (pts - mast.centre) @ nrm]
    scaled = local * np.array([ELLIPSE["a"] / a_s, ELLIPSE["b"] / b_s])
    return mast.centre + scaled[:, :1] * ax + scaled[:, 1:] * nrm


class Placement:
    """Rigid motion of the plane that takes `src` to `dst` turning by `angle` (radians). `at(x, k, gather)` goes a share
    k of the way by turning about the fixed point of the motion (a flap turning on its pedicle), drawn towards that
    point by `gather` (< 1: the flap gathered as it is pulled through a tunnel)."""

    def __init__(self, angle: float, src: np.ndarray, dst: np.ndarray) -> None:
        self.angle = float(angle)
        self.R = rot2(angle)
        self.src, self.dst = np.asarray(src, float), np.asarray(dst, float)
        self.centre = np.linalg.solve(np.eye(2) - self.R, self.dst - self.R @ self.src)

    def __call__(self, xy) -> np.ndarray:
        return self.dst + (np.atleast_2d(xy) - self.src) @ self.R.T

    def inverse(self, xy) -> np.ndarray:
        return self.src + (np.atleast_2d(xy) - self.dst) @ self.R

    def at(self, xy, k: float, gather: float = 1.0) -> np.ndarray:
        return self.centre + gather * (np.atleast_2d(xy) - self.centre) @ rot2(self.angle * k).T


def occupancy(xy: np.ndarray, cell: float = 3.0, close: int = 2) -> Polygon:
    """Region of the plane covered by points (cells of a grid, closed over small gaps), as one polygon."""
    import contourpy
    from scipy.ndimage import binary_closing, binary_fill_holes

    lo = xy.min(0) - 4 * cell
    n = np.ceil((xy.max(0) + 4 * cell - lo) / cell).astype(int) + 1
    grid = np.zeros(tuple(n), bool)
    ij = np.floor((xy - lo) / cell).astype(int)
    grid[ij[:, 0], ij[:, 1]] = True
    grid = binary_fill_holes(binary_closing(grid, iterations=close))
    xs, ys = lo[0] + cell * (np.arange(n[0]) + 0.5), lo[1] + cell * (np.arange(n[1]) + 0.5)
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    lines = contourpy.contour_generator(X, Y, grid.astype(float)).lines(0.5)
    polys = [Polygon(line).buffer(0) for line in lines if len(line) > 3]
    return max(polys, key=lambda g: g.area)


def largest(shape) -> Polygon:
    return max(getattr(shape, "geoms", [shape]), key=lambda g: g.area)


def griddata_nearest(pts: np.ndarray, values: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """Value of the nearest of scattered plane points."""
    return values[cKDTree(pts).query(np.atleast_2d(xy))[1]]


def raster_top(trunk: fg.Trunk, points: np.ndarray, dilate: int = 2) -> np.ndarray:
    """Outermost radius of model points in every cell of the trunk grid (-inf where none), widened by `dilate` cells."""
    from scipy.ndimage import maximum_filter

    q = trunk.chart(points)
    grid = np.full(trunk.skin.shape, -np.inf)
    iu = np.round((q[:, 0] - trunk.us[0]) / fg.CELL).astype(int)
    iv = np.round((q[:, 1] - trunk.vs[0]) / fg.CELL).astype(int)
    ok = (iu >= 0) & (iu < grid.shape[0]) & (iv >= 0) & (iv < grid.shape[1])
    np.maximum.at(grid, (iu[ok], iv[ok]), q[ok, 2])
    return maximum_filter(grid, size=2 * dilate + 1)


def disk(radius: int) -> np.ndarray:
    x = np.arange(-radius, radius + 1)
    return x[:, None] ** 2 + x[None, :] ** 2 <= radius**2 + 0.5


def smooth_over(field: np.ndarray, spread: int = 4, sigma: float = 3.0, rounds: int = 4) -> np.ndarray:
    """A smooth field over another (>= 0) on the grid, like a cloth over it: the field is spread (cells) and smoothed, and
    what still comes out through it is added again."""
    from scipy.ndimage import maximum_filter

    cloth = np.zeros_like(field)
    for _ in range(rounds):
        cloth += gaussian_filter(maximum_filter(np.maximum(field - cloth, 0.0), footprint=disk(spread)), sigma)
    return cloth


def smooth_under(field: np.ndarray, spread: int = 3, sigma: float = 2.0, rounds: int = 6) -> np.ndarray:
    """A smooth field under another (>= 0) on the grid, as near to it as its dips let."""
    from scipy.ndimage import maximum_filter, minimum_filter

    dome = np.zeros_like(field)
    for _ in range(rounds):
        dome += gaussian_filter(minimum_filter(np.maximum(field - dome, 0.0), footprint=disk(spread)), sigma)
        dome -= gaussian_filter(maximum_filter(np.maximum(dome - field, 0.0), footprint=disk(spread)), sigma)
    return np.minimum(dome, field)


def drape(trunk: fg.Trunk, model: np.ndarray, top: np.ndarray, gap: float, weight: np.ndarray) -> np.ndarray:
    """Skin points (model, mm) raised radially over the tissue under them (`top`: raster_top) by `gap`, as a smooth
    tent and not cell by cell (smooth_over). `weight` (0 to 1) holds the skin where it goes on into the skin of the
    trunk."""
    from scipy.interpolate import LinearNDInterpolator

    q = trunk.chart(model)
    margin = 8 * fg.CELL
    iu = np.nonzero((trunk.us > q[:, 0].min() - margin) & (trunk.us < q[:, 0].max() + margin))[0]
    iv = np.nonzero((trunk.vs > q[:, 1].min() - margin) & (trunk.vs < q[:, 1].max() + margin))[0]
    U, V = np.meshgrid(trunk.us[iu], trunk.vs[iv], indexing="ij")
    skin = LinearNDInterpolator(q[:, :2], q[:, 2])(U, V)
    under = top[np.ix_(iu, iv)]
    grid = np.zeros(trunk.skin.shape)
    grid[np.ix_(iu, iv)] = smooth_over(np.where(np.isfinite(under) & np.isfinite(skin), under + gap - skin, 0.0).clip(0.0))
    q[:, 2] += weight * trunk.sample(grid, q[:, 0], q[:, 1])
    return trunk.ch.to_model(q)


SKIN_OVER_MUSCLE = 4.0  # mm: skin and fat over the muscle where it comes up under them
DRAPE_EDGE = 24.0  # mm: the skin of a patch is free to rise this far inside its border
OVER_ENVELOPE = 8.0  # mm: how far the skin of the breast may go out past its final shape while the flap comes in


def fill_smooth(field: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """A field known only on part of the grid, carried on smoothly over the rest (its mean at growing distances)."""
    out, known = np.where(valid, field, 0.0), valid.astype(float)
    result, done = out.copy(), valid.copy()
    for sigma in (2.0, 4.0, 8.0, 16.0, 32.0, 64.0):
        weight = gaussian_filter(known, sigma)
        take = ~done & (weight > 0.05)
        result[take] = (gaussian_filter(out, sigma)[take] / weight[take])
        done |= take
    blur = gaussian_filter(np.where(done, result, field[valid].mean()), 3.0)
    return np.where(valid, field, blur)


def patch_height(trunk: fg.Trunk, flat: np.ndarray) -> np.ndarray:
    """Height over the wall, on the grid of the trunk, of a patch of skin given by its points (nan outside it)."""
    from scipy.interpolate import LinearNDInterpolator

    U, V = np.meshgrid(trunk.us, trunk.vs, indexing="ij")
    q = trunk.chart(trunk.model(flat))
    near = (U > q[:, 0].min()) & (U < q[:, 0].max()) & (V > q[:, 1].min()) & (V < q[:, 1].max())
    out = np.full(U.shape, np.nan)
    out[near] = LinearNDInterpolator(q[:, :2], q[:, 2])(U[near], V[near]) - trunk.wall[near]
    return out


def patch_freedom(trunk: fg.Trunk, domain: Polygon) -> np.ndarray:
    """How free a patch of skin is to rise, on the grid of the trunk: 0 at its outline, where it goes on into the skin of
    the trunk, 1 from DRAPE_EDGE inside it."""
    V = np.broadcast_to(trunk.vs[None, :], trunk.sigma.shape)
    plane = shapely.points(trunk.sigma.ravel(), V.ravel())
    inside = shapely.contains(domain, plane)
    return np.where(inside, smooth01(shapely.distance(domain.exterior, plane) / DRAPE_EDGE), 0.0).reshape(V.shape)


def room_under(surface: np.ndarray, free: np.ndarray, gap: float) -> np.ndarray:
    """Height the tissue may have under a patch of skin that is draped over it (drape): the skin rises over it by a share
    `free` of what it lacks."""
    return surface + free * gap / np.maximum(1 - free, 0.02) - (1 - free) * SKIN_OVER_MUSCLE


def press_field(trunk: fg.Trunk, tissue: np.ndarray, room: np.ndarray, floor: np.ndarray | float = 0.0, least: float = 0.2) -> np.ndarray:
    """How much the tissue (plane points) is pressed towards the `floor` over the grid of the trunk so that it stays under
    the `room` left by the skin: one smooth factor for all the tissue over a point, which keeps its layers in order."""
    from scipy.ndimage import maximum_filter, minimum_filter

    u = trunk.u_of(tissue[:, 0], tissue[:, 1])
    iu = np.clip(np.round((u - trunk.us[0]) / fg.CELL).astype(int), 0, len(trunk.us) - 1)
    iv = np.clip(np.round((tissue[:, 1] - trunk.vs[0]) / fg.CELL).astype(int), 0, len(trunk.vs) - 1)
    top = np.zeros(trunk.skin.shape)
    np.maximum.at(top, (iu, iv), tissue[:, 2])
    top = gaussian_filter(maximum_filter(top, footprint=disk(4)), 2.0)
    factor = np.clip((room - floor) / np.maximum(top - floor, 1.0), least, 1.0)
    return gaussian_filter(minimum_filter(factor, footprint=disk(2)), 1.5)


def plane_line_model(trunk: fg.Trunk, xy: np.ndarray, h: np.ndarray | float) -> np.ndarray:
    xy = np.asarray(xy, float)
    return trunk.model(np.c_[xy, np.broadcast_to(np.asarray(h, float), (len(xy),))])


def chart_polygon(trunk: fg.Trunk, mask: np.ndarray) -> Polygon:
    """A mask of the trunk grid as a polygon of the plane."""
    import contourpy

    sig = trunk.sigma
    tau = np.broadcast_to(trunk.vs[None, :], sig.shape)
    lines = contourpy.contour_generator(sig, tau, mask.astype(float)).lines(0.5)
    return largest(unary_union([Polygon(line).buffer(0) for line in lines if len(line) > 3]))


def slab_volume(points: np.ndarray, faces: np.ndarray) -> float:
    """Volume (mL) of a closed mesh (divergence theorem), positive."""
    a, b, c = points[faces[:, 0]], points[faces[:, 1]], points[faces[:, 2]]
    return abs(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0) / 1000.0


# --------------------------------------------------------------------------------------------------
# 2. latissimus dorsi myocutaneous flap
# --------------------------------------------------------------------------------------------------
LD = {
    "triangles": 7000,
    # the island: a spindle across the back in the bra line, this far below the tip of the scapula, its medial tip this
    # far from the midline of the back (on the skin); it is the defect at its true size on the skin
    "paddleBelowScapula": 62.0, "paddleOffMidline": 30.0, "paddleAngle": 0.0,
    "scarPast": 6.0,  # mm the scar of the back runs past each tip of the island (it stays off the midline)
    "tipUndermined": 1 / 3,  # the share of each end of the island lifted off the muscle so that it can be turned
    "flapMargin": 18.0, "pivotKeep": 95.0,  # the muscle taken: what the placement brings into the pocket, or near the pivot
    "curl": {"alpha": 150.0, "rho": 22.0, "rhoTunnel": 18.0, "beyondHilum": 28.0},
    # the pedicle shown: the muscle lifted by its end about a line across it, this far short of its hilum, so that the deep
    # surface is seen from below and behind with the vessels that come to it from the axilla
    "shown": {"alpha": 80.0, "rho": 20.0, "beforeHilum": 22.0},
    "veinBeside": 3.6,  # mm between the axes of the artery and the vein (as in the meshes of the model at the hilum)
    "gather": 0.5, "transitLift": 6.0, "liftFree": 5.0,
    "implantMargin": 10.0, "implantTall": 1.12, "implantGap": 0.8, "implantOut": 130.0,
    "backLift": 16.0, "spacing": 4.0, "muscleThin": 0.9,
    "hollowMm": 14.0,  # how softly the hollow of the donor site begins (smoothing of the part of the muscle taken)
    "tendon": (30.0, 80.0),  # mm from the insertion: the flap does not move nearer, turns fully this much farther
    "underSkin": 4.0,  # mm: the muscle is kept at least this far under the skin
}


class Latissimus:
    KEY = "grande-dorsal"
    FRAMES = [
        ("marcacao", "Marcação"), ("incisao", "Incisão e descolamento"), ("liberacao", "Liberação do músculo"),
        ("pediculo:1", "Pedículo toracodorsal"), ("pediculo", "Pedículo toracodorsal"),
        ("tunel:0", "Passagem pelo túnel axilar"), ("tunel:1", "Passagem pelo túnel axilar"), ("tunel:2", "Passagem pelo túnel axilar"), ("tunel", "Passagem pelo túnel axilar"),
        ("doadora", "Fechamento do dorso"), ("implante", "Implante"), ("insercao:1", "Inserção e modelagem"), ("insercao", "Inserção e modelagem"),
        ("resultado", "Resultado"),
    ]
    SHOWN = {"pediculo:1": 0.5, "pediculo": 1.0}  # share of the lift that shows the pedicle

    def __init__(self, s: Setup, mast: Mastectomy) -> None:
        self.s, self.mast = s, mast
        tr = self.trunk = s.trunk
        self.k_of = {fid: k for k, (fid, _) in enumerate(self.FRAMES)}
        # the muscle, its plane coordinates and the height of its deep surface under every point
        pos, idx = fg.decimate(*bb.mesh("bp30_FMA13359"), LD["triangles"])
        # its mesh has fewer triangles here than in the model: where that takes it too near the skin of the trunk (not under
        # the skin of the arm, which the chart does not hold) it is drawn back
        q, plane = tr.chart(pos), tr.flat(pos)[:, :2]
        excess = np.maximum(q[:, 2] - (tr.sample(tr.skin, q[:, 0], q[:, 1]) - LD["underSkin"]), 0.0)
        excess[~shapely.contains_xy(tr.skin_region(0.0), plane[:, 0], plane[:, 1])] = 0.0
        near = cKDTree(pos).query_ball_point(pos, 12.0)
        excess = np.array([excess[n].max() for n in near])
        q[:, 2] -= excess
        pos = tr.ch.to_model(q)
        self.pulled_in = float(excess.max())
        self.pos, self.idx = pos, idx
        self.flat = tr.flat(pos)
        # deep and superficial faces of the muscle: by the normal against the radial direction of the chart
        import trimesh

        normals = np.asarray(trimesh.Trimesh(pos, idx, process=False).vertex_normals)
        q = tr.chart(pos)
        theta = q[:, 0] / bb.RREF
        radial = np.c_[-tr.ch.s * np.sin(theta), np.zeros(len(pos)), np.cos(theta)]
        self.superficial = (normals * radial).sum(1) > 0
        deep = ~self.superficial
        self.deep_tree = cKDTree(self.flat[deep, :2])
        self.h_deep = self.flat[deep, 2]
        # pivot: origin of the thoracodorsal artery; hilum of the muscle
        self.O = landmark("thoracodorsalArteryOrigin")
        self.P = tr.flat(self.O[None])[0, :2]
        self.H = tr.flat(bb.layer_landmark("hilo.grande-dorsal")[None])[0, :2]
        # insertion: the end of the tendon at the intertubercular groove of the humerus
        groove = bb.layer_landmark("umero.sulco-intertubercular")
        self.insertion = self.flat[int(np.argmin(np.linalg.norm(pos - groove, axis=1))), :2]
        # the island: a spindle across the back in the bra line (the scar hides under the strap), just below the tip of
        # the scapula, over the muscle from its anterior border inwards: the defect at its size on the skin
        self.footprint = occupancy(self.flat[:, :2], 3.0)
        E, ax = mast.centre, mast.axis
        tip = tr.flat(bb.layer_landmark("escapula.angulo-inferior")[None])[0]
        tau_c = float(tip[1] - LD["paddleBelowScapula"])
        half_length, half_height = mast.skin_axes()
        self.island_angle = float(np.radians(LD["paddleAngle"]))
        along = np.array([np.cos(self.island_angle), np.sin(self.island_angle)])
        # the midline of the back at this height, and from there out along the skin
        sig = np.arange(300.0, 460.0, 0.5)
        spine = bb.layer_landmark("vertebra.t7-espinhoso")[0]
        x = tr.model(np.c_[sig, np.full(len(sig), tau_c), tr.skin_height(sig, np.full(len(sig), tau_c))])[:, 0]
        self.midline = np.array([float(sig[np.argmax(x > spine)]), tau_c])
        medial = self.midline - plane_from(tr, self.midline, -along, LD["paddleOffMidline"]) * along
        a_s = plane_from(tr, medial, -along, 2 * half_length) / 2
        self.Ic = medial - a_s * along
        b_s = plane_half(tr, self.Ic, [-along[1], along[0]], half_height)
        self.island_axes = (a_s, b_s)
        self.inside_border = skin_length(tr, [float(self.mast_border_at([tau_c])[0]), tau_c], medial - 2 * a_s * along)
        self.island = Polygon(ellipse_points(self.Ic, a_s, b_s, np.degrees(self.island_angle)))
        # placement: the island centre goes to the centre of the defect, turned so that the hilum lands as near the pivot
        # as it can (towards it, on the line from the defect)
        psi = np.arctan2(*(self.P - E)[::-1]) - np.arctan2(*(self.H - self.Ic)[::-1])
        self.psi = float((psi + np.pi) % (2 * np.pi) - np.pi)
        self.place = Placement(self.psi, self.Ic, E)
        # the island comes to the breast turned with the muscle; it is turned again on the muscle into the defect, about
        # its centre, where the perforators hold it, its ends undermined (the second arc of rotation of the skin paddle)
        turn = np.arctan2(ax[1], ax[0]) - (self.island_angle + self.psi)
        self.island_turn = float((turn + np.pi / 2) % np.pi - np.pi / 2)
        # the muscle taken: the faces the placement brings into the pocket (or that stay by the pivot)
        target = mast.limits.buffer(LD["flapMargin"]).union(Point(self.place(self.P)[0]).buffer(LD["pivotKeep"]))
        centres = self.flat[idx].mean(1)[:, :2]
        mapped = self.place(centres)
        self.flap_face = shapely.contains_xy(target, mapped[:, 0], mapped[:, 1])
        back_target = Polygon(self.place.inverse(np.array(target.exterior.coords)))
        self.cut_line = back_target.exterior.intersection(self.footprint.buffer(-1.0))
        # the muscle taken: plane points and their heights over its deep surface
        fpos, fidx, used = fg.compact(pos, idx, self.flap_face)
        self.flap_pos, self.flap_idx, self.flap_used = fpos, fidx, used
        rpos, ridx, _ = fg.compact(pos, idx, ~self.flap_face)
        self.remnant = (rpos, ridx)
        self.muscle_top = self.top_field(self.flat[used])
        self.mesh_back()
        self.mesh_island()
        self.design_implant()

    # ---- fields --------------------------------------------------------------------------------------
    def deep_at(self, xy: np.ndarray) -> np.ndarray:
        """Height of the deep surface of the muscle (in the bed, before it moves) at points of the plane, smoothed."""
        d, i = self.deep_tree.query(np.atleast_2d(xy), k=40)
        w = np.exp(-0.5 * (d / 7.0) ** 2) + 1e-6
        return (self.h_deep[i] * w).sum(1) / w.sum(1)

    def top_field(self, flat: np.ndarray):
        """Height of the outer surface of the muscle over the plane (its superficial vertices)."""
        sup = self.superficial[self.flap_used] if len(flat) == len(self.flap_used) else np.ones(len(flat), bool)
        return cKDTree(flat[sup, :2]), flat[sup, 2]

    def muscle_top_at(self, xy: np.ndarray) -> np.ndarray:
        tree, top = self.muscle_top
        d, i = tree.query(np.atleast_2d(xy), k=6)
        w = 1.0 / np.maximum(d, 0.5) ** 2
        return (top[i] * w).sum(1) / w.sum(1)

    # ---- skin of the back ------------------------------------------------------------------------------
    def mesh_back(self) -> None:
        tr = self.trunk
        skin_region = tr.skin_region(SKIRT + 4.0)
        # the skin is undermined over the muscle and 25 mm round the island, so that its edges come together without tension
        undermined = largest(self.footprint.buffer(6.0).union(self.island.buffer(25.0)).intersection(skin_region))
        # one rounded area: it does not follow every tooth of the origins of the muscle
        rounded = largest(undermined.convex_hull.intersection(skin_region)).buffer(-20).buffer(20)
        round_island = self.island.buffer(14.0).intersection(tr.skin_region(5.0))
        self.undermined = largest(unary_union([rounded, round_island]).buffer(8).buffer(-8)).simplify(0.3)
        self.back_domain = largest(self.undermined.buffer(SKIRT).intersection(tr.skin_region(2.0))).simplify(0.3)
        pts, tri = fg.chart_mesh(self.back_domain, [self.island.exterior, self.undermined.exterior], LD["spacing"])
        labels = fg.label_faces(pts, tri, [("island", self.island), ("back", self.undermined), ("skirt", None)])
        uv = tr.uv(pts[:, 0], pts[:, 1])
        guess = tr.sample(tr.skin, uv[:, 0], uv[:, 1])
        r = fg.ray_skin(tr, *self.s.skin_mesh, uv, guess=guess) + LIFT
        self.back = {"pts": pts, "tri": tri, "labels": labels, "uv": uv, "r": r, "h": r - tr.sample(tr.wall, uv[:, 0], uv[:, 1])}

    def mesh_island(self) -> None:
        """Skin of the island (the island faces of the back skin) and the fat under it, down to the muscle."""
        b = self.back
        faces = b["labels"] == "island"
        ipts, itri, used = fg.compact(b["pts"], b["tri"], faces)
        top = b["h"][used]
        self.island_skin = {"pts": ipts, "tri": itri, "h": top}
        spts, frac, sfaces = fg.slab(ipts, itri)
        muscle = self.muscle_top_at(spts)
        h = np.where(frac > 0, np.r_[top, top][: len(spts)] - 0.4, np.minimum(muscle + 0.3, np.r_[top, top][: len(spts)] - 3.0))
        self.island_fat = {"pts": spts, "tri": sfaces, "h": h, "frac": frac}

    # ---- implant ----------------------------------------------------------------------------------------
    def design_implant(self) -> None:
        """The implant fills what the envelope of the breast leaves under its cover: the muscle and the flaps (or the
        island) over it. Base: the footprint of the breast, LD.implantMargin inside."""
        tr, mast = self.trunk, self.mast
        br = self.s.breast
        mask = np.zeros(tr.skin.shape, bool)
        iu = np.round((br.ch.us - tr.us[0]) / fg.CELL).astype(int)
        iv = np.round((br.ch.vs - tr.vs[0]) / fg.CELL).astype(int)
        ok_u, ok_v = (iu >= 0) & (iu < mask.shape[0]), (iv >= 0) & (iv < mask.shape[1])
        sub = br.footprint[np.ix_(ok_u, ok_v)]
        mask[np.ix_(iu[ok_u], iv[ok_v])] = sub
        base = chart_polygon(tr, mask).buffer(-LD["implantMargin"])
        # a round implant under the muscle, not the whole footprint, which runs up into the axillary tail
        at = shapely.intersection(base, box(-500.0, -LD["implantMargin"], 500.0, 40.0)).bounds
        half = (at[2] - at[0]) / 2
        bottom = base.bounds[1]
        base = base.intersection(Polygon(ellipse_points([at[0] + half, bottom + LD["implantTall"] * half], half, LD["implantTall"] * half, 0.0)))
        base = largest(base).buffer(-8).buffer(8).simplify(0.3)
        self.implant_base = base
        sup = self.flat[self.flap_used][self.superficial[self.flap_used]]
        thick = float(np.median(np.clip(sup[:, 2] - self.deep_at(sup[:, :2]), 0.0, 20.0)))
        self.muscle_mm = float(np.clip(thick, 4.0, 12.0))
        island_mm = float(np.median(self.island_fat["h"][self.island_fat["frac"] > 0] - self.island_fat["h"][self.island_fat["frac"] == 0]))
        self.island_mm = island_mm
        # the room for it on the grid of the trunk, down to nothing at the edge of its base; the implant is a smooth dome
        # under that room (smoothed alone, it came out through the muscle where the room dips)
        V = np.broadcast_to(tr.vs[None, :], tr.sigma.shape)
        plane = shapely.points(tr.sigma.ravel(), V.ravel())
        cover = self.muscle_mm * LD["muscleThin"] + np.where(shapely.contains(mast.ellipse, plane), island_mm, FLAP_MM) + LD["implantGap"] + 1.0
        edge = np.where(shapely.contains(base, plane), shapely.distance(base.exterior, plane), 0.0)
        room = np.maximum((tr.skin - tr.wall) - cover.reshape(V.shape), 0.0) * smooth01(edge / 18.0).reshape(V.shape)
        dome = smooth_under(room)
        pts, tri = fg.chart_mesh(base, [], 4.0)
        uv = tr.uv(pts[:, 0], pts[:, 1])
        on_edge = shapely.distance(base.exterior, shapely.points(pts)) < fg.NODE
        top = np.where(on_edge, 0.0, np.maximum(tr.sample(dome, uv[:, 0], uv[:, 1]), 0.0))
        spts, frac, sfaces = fg.slab(pts, tri)
        h = np.where(frac > 0, 0.6 + np.r_[top, top], 0.6)
        self.implant = {"pts": spts, "tri": sfaces, "h": h, "top": top, "basePts": pts}
        self.implant_fields()

    def implant_fields(self) -> None:
        """On the grid of the trunk: the outer surface of the implant (0 outside its base), and a smooth tent over it,
        where the muscle laid on it goes (it does not sink into the corner at the edge of the implant)."""
        from scipy.interpolate import LinearNDInterpolator

        tr = self.trunk
        V = np.broadcast_to(tr.vs[None, :], tr.sigma.shape)
        top = LinearNDInterpolator(self.implant["basePts"], self.implant["top"] + 0.6, fill_value=0.0)(tr.sigma, V)
        inside = shapely.contains_xy(self.implant_base, tr.sigma.ravel(), V.ravel()).reshape(V.shape)
        self.implant_top = np.where(inside, top, 0.0)
        self.implant_tent = smooth_over(np.where(inside, top + LD["implantGap"], 0.0), 5, 4.0)

    def over_implant(self, xy: np.ndarray, field: str = "implant_tent") -> np.ndarray:
        tr = self.trunk
        xy = np.atleast_2d(xy)
        return tr.sample(getattr(self, field), tr.u_of(xy[:, 0], xy[:, 1]), xy[:, 1])

    # ---- poses of the flap (muscle, island, vessels on it) --------------------------------------------------
    def curl_frame(self):
        a = np.asarray(self.flat[self.flap_used][:, :2].mean(0) - self.P, float)
        a /= np.linalg.norm(a)
        hinge = self.H + LD["curl"]["beyondHilum"] * a
        self.beyond_hinge = float(((self.flat[self.flap_used][:, :2] - hinge) @ a).max())  # length of the flap past the fold
        return hinge, a, np.array([-a[1], a[0]])

    def shown_hinge(self) -> np.ndarray:
        """Where the line passes about which the muscle is lifted to show its pedicle."""
        return self.H - LD["shown"]["beforeHilum"] * self.curl_frame()[1]

    def pose(self, flat: np.ndarray, frame: str, kind: str = "muscle", frac: np.ndarray | None = None) -> np.ndarray:
        """Plane coordinates (sigma, tau, h) of flap points at a frame: laid (lay) and, from the tunnel until its inset,
        pressed under the skin it goes under."""
        out = self.lay(flat, frame, kind, frac)
        if not self.k_of["tunel:1"] <= self.k_of[frame] <= self.k_of["insercao:1"]:
            return out
        tr = self.trunk
        u = tr.u_of(out[:, 0], out[:, 1])
        factor = 1 - self.moves(flat) * (1 - tr.sample(self.press(frame), u, out[:, 1]))
        floor = tr.sample(self.implant_tent, u, out[:, 1]) if self.k_of[frame] >= self.k_of["implante"] else np.zeros(len(out))
        return np.c_[out[:, :2], np.where(out[:, 2] > floor, floor + (out[:, 2] - floor) * factor, out[:, 2])]

    def moves(self, flat: np.ndarray) -> np.ndarray:
        """Share of the movement of the flap that its points take: the tendon stays at the humerus (LD.tendon)."""
        a, b = LD["tendon"]
        return smooth01((np.linalg.norm(flat[:, :2] - self.insertion, axis=1) - a) / b)

    def lay(self, flat: np.ndarray, frame: str, kind: str = "muscle", frac: np.ndarray | None = None) -> np.ndarray:
        """Flap points at a frame (_pose); near the insertion the flap keeps its place, and the muscle turns about it
        farther away."""
        out = self._pose(flat, frame, kind, frac)
        if self.k_of[frame] <= self.k_of["incisao"] or frame in self.SHOWN:
            return out  # (lifted, it turns about a line past the tendon)
        return flat + self.moves(flat)[:, None] * (out - flat)

    def skin_room(self) -> np.ndarray:
        """Height left for the flap under the skin, on the grid of the trunk, until its inset: under the raised skin of the
        back, through the tunnel, and in the pocket, whose skin rises over it but not far past the shape it will have."""
        if not hasattr(self, "_room"):
            tr, mast = self.trunk, self.mast
            rest = fill_smooth(tr.skin - tr.wall, tr.covered)
            V = np.broadcast_to(tr.vs[None, :], tr.sigma.shape)
            plane = shapely.points(tr.sigma.ravel(), V.ravel())
            surface = rest + np.where(shapely.contains(self.undermined, plane), self.back_lift(plane), 0.0).reshape(V.shape)
            free = patch_freedom(tr, mast.domain)
            bed = patch_height(tr, mast.skin_frames()["bed"])
            surface = np.where((free > 0) & np.isfinite(bed), bed, surface)
            room = np.minimum(room_under(surface, free, FLAP_MM), np.maximum(rest, surface) + OVER_ENVELOPE * free - SKIN_OVER_MUSCLE)
            self._room = np.maximum(room, 3.0)
        return self._room

    def back_lift(self, plane: np.ndarray) -> np.ndarray:
        """How high the undermined skin of the back is held off the muscle: most near the island."""
        edge = shapely.distance(self.undermined.exterior, plane)
        to_island = shapely.distance(self.island, plane)
        return LD["backLift"] * smooth01(edge / 40.0) * (0.35 + 0.65 * smooth01(1 - to_island / 110.0))

    def press(self, frame: str) -> np.ndarray:
        cache = self.__dict__.setdefault("pressed", {})
        if frame not in cache:
            isk, ifat = self.island_skin, self.island_fat
            tissue = [self.lay(self.flat[self.flap_used], frame), self.lay(np.c_[isk["pts"], isk["h"]], frame, "island"),
                      self.lay(np.c_[ifat["pts"], ifat["h"]], frame, "island", ifat["frac"])]
            floor = self.implant_tent if self.k_of[frame] >= self.k_of["implante"] else 0.0
            cache[frame] = press_field(self.trunk, np.vstack(tissue), self.skin_room(), floor)
        return cache[frame]

    def _pose(self, flat: np.ndarray, frame: str, kind: str = "muscle", frac: np.ndarray | None = None) -> np.ndarray:
        """Plane coordinates (sigma, tau, h) of flap points at a frame. kind: "muscle" (with the vessels on it: they
        keep their height over the deep surface of the muscle) or "island" (its skin and fat: their thickness over the
        muscle, smoothed, so that the bumps of the wall of the back do not come with them) - the final frames shape them
        into the breast."""
        tr = self.trunk
        xy, h = flat[:, :2].copy(), flat[:, 2].copy()
        base = self.deep_at(xy)
        rel = np.clip(h - base, 0.0, None if kind == "island" else 16.0)
        if kind == "island":
            # smoothed among points of the same layer (the fat: its top and its bottom apart)
            layer = np.zeros(len(xy)) if frac is None else np.round(np.asarray(frac, float), 2)
            for value in np.unique(layer):
                sel = np.nonzero(layer == value)[0]
                near = cKDTree(xy[sel]).query_ball_point(xy[sel], 14.0)
                rel[sel] = np.array([rel[sel][n].mean() for n in near])
        k = self.k_of[frame]
        dist_p = np.linalg.norm(xy - self.P, axis=1)
        # the muscle is lifted beyond its hilum: the pedicle is not pulled by it
        free = smooth01((dist_p - np.linalg.norm(self.H - self.P) - 5.0) / 80.0)
        if k <= self.k_of["incisao"]:
            return flat.copy()
        if frame == "liberacao":
            return np.c_[xy, h + LD["liftFree"] * free]
        # the pedicle shown: the muscle lifted about a line across it short of the hilum; then the roll, about a line beyond
        # the hilum, the far part turned over towards the pivot; through the tunnel the flap goes lying on itself, the fold
        # running along it to its end as it is spread out
        hinge, a, t = self.curl_frame()
        transit = {"tunel:0": 0.0, "tunel:1": 1 / 3, "tunel:2": 2 / 3, "tunel": 1.0}
        if frame in self.SHOWN or frame in transit:
            kk = transit.get(frame, 0.0)
            curl, passed = LD["curl"], kk * self.beyond_hinge
            alpha = np.radians(curl["alpha"] + (180.0 - curl["alpha"]) * smooth01(3 * kk))
            rho = curl["rho"] + (curl["rhoTunnel"] - curl["rho"]) * smooth01(3 * kk)
            if frame in self.SHOWN:
                hinge, alpha, rho = self.shown_hinge(), np.radians(LD["shown"]["alpha"]) * self.SHOWN[frame], LD["shown"]["rho"]
            along = (xy - hinge) @ t
            delta = (xy - hinge) @ a - passed
            line = hinge + passed * a  # the line of the fold
            base_h = self.deep_at(line[None] + along[:, None] * t[None])
            d2, r2 = fg.curl(delta, rel + LD["liftFree"] * free, alpha, rho)
            rolled = delta > 0
            xc = np.where(rolled[:, None], line + d2[:, None] * a + along[:, None] * t, xy)
            hc = np.where(rolled, base_h + r2, base + rel + LD["liftFree"] * free)
            if kk == 0:
                return np.c_[xc, hc]
            gather = 1 - (1 - LD["gather"]) * np.sin(np.pi * kk)
            xk = self.place.at(xc, kk, gather)
            hk = hc - kk * self.deep_at(xc) + LD["transitLift"] * np.sin(np.pi * kk)
            return np.c_[xk, np.maximum(hk, 0.3)]
        front = self.place(xy)
        if frame == "doadora":
            return np.c_[front, np.maximum(rel, 0.3)]
        if frame == "implante":
            return np.c_[front, self.over_implant(front) + np.maximum(rel, 0.3)]
        if frame == "insercao:1":
            if kind == "island":
                # the island half turned on the muscle about its centre, its undermined ends lifted off it
                ixy = self.island_inset(front, 0.5)
                ends = self.island_ends(front)
                return np.c_[ixy, self.over_implant(ixy) + np.maximum(rel, 0.3) + 5.0 * ends]
            # the muscle half way to its inset (its frames meet there)
            return 0.5 * (self._pose(flat, "implante", kind, frac) + self._pose(flat, "insercao", kind, frac))
        # inset and result: the flap shaped into the pocket over the implant (molding), the island turned into the defect
        if kind == "island":
            # the island: its skin on the envelope of the breast, its fat between that and the muscle
            mxy = self.island_inset(front)
            muscle_top = self.inset_floor(mxy) + self.muscle_mm * LD["muscleThin"]
            u = tr.u_of(mxy[:, 0], mxy[:, 1])
            envelope = tr.sample(tr.skin, u, mxy[:, 1]) + LIFT - tr.sample(tr.wall, u, mxy[:, 1])
            f = np.ones(len(xy)) if frac is None else frac
            top = envelope - (0.0 if frac is None else 0.4)
            return np.c_[mxy, muscle_top + 0.3 + f * np.maximum(top - muscle_top - 0.3, 0.0)]
        mxy = self.mold(front)
        floor = self.inset_floor(mxy)
        # under the skin flaps of the mastectomy: where the envelope leaves little room (the edges of the pocket) the
        # muscle is pressed between it and the implant, in proportion to its thickness there
        thick = np.maximum(self.muscle_top_at(xy) - base, np.maximum(rel, 1.0)) * LD["muscleThin"]
        fit = np.clip((self.pocket_room(mxy) - floor) / thick, 0.12, 1.0)
        return np.c_[mxy, floor + np.maximum(rel, 0.3) * LD["muscleThin"] * fit]

    def pocket_room(self, xy: np.ndarray) -> np.ndarray:
        """Height under the skin flaps of the mastectomy, the breast in its final shape."""
        tr = self.trunk
        u = tr.u_of(xy[:, 0], xy[:, 1])
        return tr.sample(tr.skin, u, xy[:, 1]) - tr.sample(tr.wall, u, xy[:, 1]) - FLAP_MM - 0.5

    def inset_floor(self, xy: np.ndarray) -> np.ndarray:
        """Where the deep surface of the inset muscle lies: the tent over the implant, lower where the pocket leaves no
        room for the muscle on it, down to the implant itself."""
        implant = self.over_implant(xy, "implant_top")
        implant = implant + LD["implantGap"] * smooth01(implant / 2.0)
        return np.maximum(np.minimum(self.over_implant(xy), self.pocket_room(xy) - self.muscle_mm * LD["muscleThin"]), implant)

    def island_inset(self, front: np.ndarray, share: float = 1.0) -> np.ndarray:
        """The placed island turned on the muscle about the centre of the defect by a share of its turn; whole, it is
        then taken onto the defect (affine: it is the defect at its size on the skin, so larger in the plane)."""
        E = self.mast.centre
        turned = E + (np.atleast_2d(front) - E) @ rot2(self.island_turn * share).T
        return turned if share < 1.0 else island_affine(turned, self.mast, self.island_axes)

    def island_ends(self, front: np.ndarray) -> np.ndarray:
        """0 on the middle third of the placed island (held by the perforators), up to 1 at its tips (undermined)."""
        E = self.mast.centre
        axis = rot2(self.island_angle + self.psi) @ np.array([1.0, 0.0])
        x = np.abs((np.atleast_2d(front) - E) @ axis) / self.island_axes[0]
        start = 1.0 - 2.0 * LD["tipUndermined"]  # each end, this share of the length of the island, is undermined
        return smooth01((x - start) / max(1.0 - start, 1e-6))

    def prepare_mold(self) -> None:
        """Thin plate offsets that shape the placed muscle into the pocket (its outline onto the edge of the pocket).
        The island is not part of it: it is turned on the muscle into the defect (island_inset)."""
        mast = self.mast
        flap_xy = self.place(self.flat[self.flap_used][:, :2])
        outline = occupancy(flap_xy, 3.0)
        border = np.array(shapely.segmentize(outline.exterior, 8.0).coords)[:-1]
        pocket = mast.limits.buffer(-4.0)
        keep_p = np.linalg.norm(border - self.place(self.P)[0], axis=1) < LD["pivotKeep"]
        target_border = np.where(keep_p[:, None], border, into_pocket(border, pocket, mast.centre))
        self.mold_fixed, self.mold_offsets = border, target_border - border

    def mold(self, xy: np.ndarray) -> np.ndarray:
        """Shaping of the placed muscle into the pocket (thin plate offsets)."""
        xy = np.atleast_2d(xy)
        return xy + fg.harmonic_offsets(xy, self.mold_fixed, self.mold_offsets, smoothing=0.5)

    # ---- back skin poses --------------------------------------------------------------------------------
    def back_frames(self) -> dict:
        tr, b = self.trunk, self.back
        pts, region = b["pts"], np.full(len(b["pts"]), "skirt", dtype=object)
        for name in ("island", "back"):  # the edge of the wound goes with the skin round it
            region[np.unique(b["tri"][b["labels"] == name])] = name
        rest = np.c_[pts, b["h"]]
        # raised: the undermined skin held off the muscle, most near the island
        raised = rest.copy()
        raised[:, 2] += np.where(region == "back", self.back_lift(shapely.points(pts)), 0.0)
        # closed: the edges of the island meet on its axis; the skin comes down where the muscle was taken
        keep = b["labels"] != "island"
        tri = b["tri"][keep]
        used = np.unique(tri)
        on_island = shapely.distance(self.island.exterior, shapely.points(pts)) < fg.NODE
        on_outline = shapely.distance(self.back_domain.exterior, shapely.points(pts)) < fg.NODE
        ax = np.array([np.cos(self.island_angle), np.sin(self.island_angle)])
        a_s = self.island_axes[0]
        target = pts.copy()
        x = np.clip(((pts[on_island] - self.Ic) @ ax) / a_s, -1, 1)
        target[on_island] = self.Ic + ((a_s + LD["scarPast"]) * x)[:, None] * ax
        fixed = on_island | on_outline | (region == "skirt")
        index = -np.ones(len(pts), int)
        index[used] = np.arange(len(used))
        geom = np.c_[pts, np.zeros(len(pts))]
        closed_xy = pts.copy()
        solved = mr.mean_value_solve(geom[used], index[tri], fixed[used], target[used])
        closed_xy[used] = untangle(solved, index[tri], fixed[used], pts[used])
        self.back_flips = signed_area_flips(closed_xy, tri, pts)
        # where the muscle was taken the skin lies on the serratus and the ribs, lower by most of its thickness: a shallow
        # hollow without edges, that does not show the outline of the muscle and is over before the skin that stays
        flap_region = occupancy(self.flat[self.flap_used][:, :2], 3.0)
        V = np.broadcast_to(tr.vs[None, :], tr.sigma.shape)
        plane = shapely.points(tr.sigma.ravel(), V.ravel())
        hollow = gaussian_filter(shapely.contains(flap_region, plane).reshape(V.shape).astype(float), LD["hollowMm"] / fg.CELL)
        within = shapely.contains(self.undermined, plane) * smooth01(shapely.distance(self.undermined.exterior, plane) / (2.5 * LD["hollowMm"]))
        uv2 = tr.uv(closed_xy[:, 0], closed_xy[:, 1])
        taken = 0.6 * self.muscle_mm * tr.sample(hollow * within.reshape(V.shape), uv2[:, 0], uv2[:, 1])
        r2 = tr.sample(tr.skin, uv2[:, 0], uv2[:, 1]) + LIFT - taken
        closed = np.c_[closed_xy, r2 - tr.sample(tr.wall, uv2[:, 0], uv2[:, 1])]
        closed[region == "skirt"] = rest[region == "skirt"]
        return {"rest": rest, "raised": raised, "closed": closed, "region": region}

    # ---- vessels and nerve of the pedicle ------------------------------------------------------------------
    def branch_paths(self) -> dict:
        """Intramuscular branches (schematic, Tobin 1981): the descending branch about 2 cm inside the anterior border,
        the transverse branch along the upper border; plane polylines from the hilum, kept on the muscle taken."""
        H = self.H
        border = self.mast_border_at
        taus = np.linspace(self.H[1], self.H[1] - 175.0, 60)
        desc = np.c_[border(taus) + 22.0, taus]
        desc[0] = H
        desc = fg.smooth_polyline(np.r_[[H], desc[3:]], 3.0)
        tip = np.array([H[0] + 75.0, H[1] - 12.0])
        trans = np.c_[np.linspace(H[0], tip[0], 30), np.linspace(H[1], tip[1], 30) - 6.0 * np.sin(np.linspace(0, np.pi, 30))]
        region = occupancy(self.flat[self.flap_used][:, :2], 3.0).buffer(-4.0)

        def clip(path):
            inside = shapely.contains_xy(region, path[:, 0], path[:, 1])
            stop = np.argmin(inside[1:]) + 1 if not inside[1:].all() else len(path)
            return path[:max(stop, 2)]

        return {"descending": clip(desc), "transverse": clip(trans)}

    def mast_border_at(self, taus) -> np.ndarray:
        """Anterior border of the latissimus (sigma) at heights of the plane."""
        if not hasattr(self, "_border"):
            grid = np.arange(-300.0, 130.0, 2.0)
            vals = []
            for t in grid:
                sel = np.abs(self.flat[:, 1] - t) < 4.0
                vals.append(self.flat[sel, 0].min() if sel.any() else np.nan)
            vals = np.array(vals)
            ok = ~np.isnan(vals)
            self._border = (grid[ok], gaussian_filter(vals[ok], 2.0))
        g, v = self._border
        return np.interp(np.atleast_1d(np.asarray(taus, float)), g, v)

    def beside(self, path: np.ndarray, off: float) -> np.ndarray:
        """A path of the plane moved sideways: to its anterior side (off > 0) when it goes down the back."""
        d = np.gradient(path, axis=0)
        d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
        return path + off * np.c_[d[:, 1], -d[:, 0]]

    def on_deep(self, xy: np.ndarray, radius: np.ndarray, frame: str, sunk: float | np.ndarray = 0.0) -> np.ndarray:
        """Axis (model) of a vessel that runs on the deep surface of the muscle along a path of the plane, posed with it:
        `sunk` mm inside the muscle (under 0: that far off it), and never through it."""
        tr, base = self.trunk, self.deep_at(xy)
        low = tr.model(self.pose(np.c_[xy, base], frame))
        way = tr.model(self.pose(np.c_[xy, self.muscle_top_at(xy)], frame)) - low
        thick = np.maximum(np.linalg.norm(way, axis=1), 1e-6)
        return low + (np.minimum(sunk, thick - radius - 0.3) / thick)[:, None] * way

    def vessel_frames(self, frames: list[str]) -> dict:
        """Thoracodorsal artery, vein and nerve, the serratus branch and the intramuscular branches at every frame: for
        each, its lines and the radius along them. On the back the free part of the pedicle has the course of the model; as
        the muscle is lifted, what lies past the line of the lift goes with its deep surface; from the tunnel on it is a
        curve of its own length from its origin (fixed) to the hilum. The vein runs beside the artery, in the plane of the
        muscle."""
        tr, n_free = self.trunk, 46
        side = LD["veinBeside"]
        axis = lambda name, top=None: fg.smooth_polyline(fg.centerline(*bb.mesh(name), 2.0, start=top)[0], 2.0)  # noqa: E731
        c_art = axis("bp43_FJ2253", self.O)
        # the artery ends on the deep surface of the muscle (its mesh stops a little short of it)
        end = tr.flat(c_art[-1:])
        end[:, 2] = self.deep_at(end[:, :2])
        a_rest = resampled(np.r_[c_art, tr.model(end)], n_free)
        L = self.pedicle_mm = fg.polyline_length(a_rest)
        # the vein: from the subscapular vein to the height of the origin of the artery it does not move; then beside it
        v = bb.mesh("bp43_FJ2254")[0]
        c_vein = axis("bp43_FJ2254", v[np.argmax(v[:, 1])])
        foot = np.array([int(np.argmin(np.linalg.norm(c_vein - q, axis=1))) for q in a_rest])
        v_stub = resampled(c_vein[: foot[0] + 1], 10)
        v_off = fg.smooth_polyline(c_vein[foot] - a_rest, 2.0)
        # the nerve: from the height of the origin of the artery to its own hilum, then with the descending branch
        nh = bb.layer_landmark("hilo.nervo-toracodorsal")
        nerve = bb.mesh("bp43_FJ4256")[0]
        c_nerve = axis("bp43_FJ4256", nerve[np.argmax(nerve[:, 1])])
        first = int(np.argmax(c_nerve[:, 1] < a_rest[0, 1]))
        last = first + int(np.argmin(np.linalg.norm(c_nerve[first:] - nh, axis=1)))
        n_rest = resampled(np.r_[c_nerve[first:last], [nh]], 30)
        Ln = fg.polyline_length(n_rest)
        # the branches in the muscle, thinner towards their ends
        paths = self.branch_paths()
        desc, trans = paths["descending"], paths["transverse"]
        thin = lambda n, r: r * np.linspace(1.0, 0.55, n)  # noqa: E731
        gone = lambda path, mm: smooth01(np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))] / mm)  # noqa: E731
        v_desc = self.beside(desc, side)
        v_trans = self.beside(trans, side)
        v_trans += (1 - gone(trans, 14.0))[:, None] * (v_desc[0] - v_trans[0])
        n_plane = tr.flat(nh[None])[0, :2]
        n_desc = self.beside(desc, -side)
        n_desc += (1 - gone(desc, 45.0))[:, None] * (n_plane - n_desc[0])
        serr = bb.mesh("bp43_FJ1459M")[0]
        branch_point = a_rest[int(0.45 * n_free)]
        serratus_end = serr[np.argmin(np.linalg.norm(serr - (branch_point + np.array([8.0, -28.0, 22.0])), axis=1))]
        art_plane, nerve_plane = tr.flat(a_rest)[:, :2], tr.flat(n_rest)[:, :2]
        hinge, along = self.shown_hinge(), self.curl_frame()[1]
        out = {key: {"lines": [], "radii": None} for key in ("artery", "vein", "nerve", "nerve-cut", "serratus", "serratus-cut")}
        R = {"artery": 1.5, "vein": 1.9, "nerve": 1.2}
        stretch = []
        up = np.linspace(0, 1, n_free)
        w = up**2 * (3 - 2 * up)  # how far along the free part, eased at both ends

        def free_part(rest, plane, frame, radius, tip, heading, length):
            """The free part of a vessel at a frame, up to where it enters the muscle (tip)."""
            if self.k_of[frame] <= self.k_of["incisao"]:
                return rest
            if frame == "liberacao" or frame in self.SHOWN:
                ride = smooth01(((plane - hinge) @ along + 12.0) / 30.0)[:, None]
                on = self.on_deep(plane, radius, frame, -radius - 0.4)
                line = fg.smooth_polyline((1 - ride) * rest + ride * on, 2.0)
                line += (np.linspace(0, 1, len(line)) ** 4)[:, None] * (tip - line[-1])
                return resampled(line, len(line))
            curve, _ = fg.pedicle_curve(rest[0], fg.tangent_at(rest, 0), tip, heading, length, 4 * len(rest))
            return resampled(curve, len(rest))

        for frame in frames:
            branch = {}
            for key, courses in (("artery", (desc, trans)), ("vein", (v_desc, v_trans)), ("nerve", (n_desc,))):
                branch[key] = [self.on_deep(q, thin(len(q), R[key]), frame) for q in courses]
            heading = fg.tangent_at(branch["artery"][0], 0) + 0.5 * fg.tangent_at(branch["artery"][1], 0)
            art = free_part(a_rest, art_plane, frame, R["artery"], branch["artery"][0][0], heading, L)
            stretch.append(fg.polyline_length(art) / L)
            # the vein keeps to the side of the artery that it has at both ends, a set distance from it
            off = (1 - w)[:, None] * v_off[0] + w[:, None] * (branch["vein"][0][0] - art[-1])
            if self.k_of[frame] <= self.k_of["incisao"]:
                off = v_off + (w**3)[:, None] * (branch["vein"][0][0] - art[-1] - v_off[-1])
            ven = art + off
            nerve_line = free_part(n_rest, nerve_plane, frame, R["nerve"], branch["nerve"][0][0], fg.tangent_at(branch["nerve"][0], 0), Ln)
            whole = lambda free, rest: rounded(np.r_[free, rest[1:]])  # noqa: E731
            out["artery"]["lines"].append([whole(art, branch["artery"][0]), whole(art, branch["artery"][1])[n_free - 4:]])
            out["vein"]["lines"].append([whole(np.r_[v_stub[:-1], ven], branch["vein"][0]), whole(ven, branch["vein"][1])[n_free - 4:]])
            nerve_whole = whole(nerve_line, branch["nerve"][0])
            cut = int(0.55 * len(nerve_line))
            out["nerve"]["lines"].append([nerve_whole])
            out["nerve-cut"]["lines"].append([nerve_whole[: cut - 2], nerve_whole[cut + 2:]])
            k = int(0.45 * n_free)
            start = out["artery"]["lines"][-1][0][k]
            out["serratus"]["lines"].append([np.linspace(start, serratus_end, 14)])
            out["serratus-cut"]["lines"].append([np.linspace(start, start + 0.3 * (serratus_end - start), 6), np.linspace(start + 0.7 * (serratus_end - start), serratus_end, 6)])
        free = lambda key, more=0: np.full(n_free + more, R[key])  # noqa: E731
        out["artery"]["radii"] = [np.r_[free("artery"), thin(len(desc), R["artery"])[1:]], np.r_[free("artery"), thin(len(trans), R["artery"])[1:]][n_free - 4:]]
        out["vein"]["radii"] = [np.r_[free("vein", len(v_stub) - 1), thin(len(desc), R["vein"])[1:]], np.r_[free("vein"), thin(len(trans), R["vein"])[1:]][n_free - 4:]]
        nerve_radii = np.r_[np.full(len(n_rest), R["nerve"]), thin(len(desc), R["nerve"])[1:]]
        cut = int(0.55 * len(n_rest))
        out["nerve"]["radii"] = [nerve_radii]
        out["nerve-cut"]["radii"] = [nerve_radii[: cut - 2], nerve_radii[cut + 2:]]
        out["serratus"]["radii"], out["serratus-cut"]["radii"] = [1.0], [1.0, 1.0]
        self.stretch = stretch
        return out

    # ---- the sequence -------------------------------------------------------------------------------------------
    def build(self) -> tuple[bms.Writer, dict]:
        tr, mast = self.trunk, self.mast
        frames = [f for f, _ in self.FRAMES]
        n = len(frames)
        k_of = self.k_of
        key = self.KEY
        sid = lambda part: f"recon-{part}-{key}"  # noqa: E731
        self.prepare_mold()
        writer = bms.Writer(n)
        # muscle taken (the flap) and the part that stays on the back
        mflat = self.flat[self.flap_used]
        muscle = [tr.model(self.pose(mflat, f)) for f in frames]
        writer.add("recon_ld_muscle", sid("muscle"), "Grande dorsal (retalho)", COLORS["muscle"], 1.0, "muscle", self.flap_idx, muscle)
        rpos, ridx = self.remnant
        writer.add("recon_ld_remnant", sid("remnant"), "Grande dorsal (parte que fica no dorso)", COLORS["muscle-cut"], 1.0, "muscle", ridx, [rpos] * n)
        # the island: its skin and its fat, with the flap
        isk = self.island_skin
        iflat = np.c_[isk["pts"], isk["h"]]
        island = [tr.model(iflat if k <= k_of["incisao"] else self.pose(iflat, f, "island")) for k, f in enumerate(frames)]
        writer.add("recon_ld_island", sid("island"), "Ilha cutânea do dorso", COLORS["skin"], 1.0, "skin", isk["tri"], island)
        ifat = self.island_fat
        fflat = np.c_[ifat["pts"], ifat["h"]]
        island_fat = [tr.model(fflat if k <= k_of["incisao"] else self.pose(fflat, f, "island", ifat["frac"])) for k, f in enumerate(frames)]
        writer.add("recon_ld_island_fat", sid("island-fat"), "Gordura sob a ilha", COLORS["fat"], 1.0, "fat", ifat["tri"], island_fat)
        # musculocutaneous perforators (schematic): from the muscle up through the fat into the dermis of the island, in
        # its middle third, which stays on the muscle when the ends are undermined
        ax_i = np.array([np.cos(self.island_angle), np.sin(self.island_angle)])
        no_i = np.array([-ax_i[1], ax_i[0]])
        a_s, b_s = self.island_axes
        perf_lines = []
        for along, across in ((-0.24, -0.25), (-0.08, 0.3), (0.06, -0.3), (0.2, 0.2), (0.0, 0.0)):
            xy = self.Ic + along * a_s * ax_i + across * b_s * no_i
            skin_h = float(griddata_nearest(isk["pts"], isk["h"], xy)[0])
            bottom = min(float(self.muscle_top_at(xy[None])[0]) + 0.3, skin_h - 3.0)
            frac = np.linspace(0.0, 0.93, 12)
            line = np.c_[np.repeat(xy[None], 12, 0), bottom + frac * (skin_h - bottom)]
            perf_lines.append((line, frac))
        perf = [[tr.model(line if k <= k_of["incisao"] else self.pose(line, f, "island", frac)) for line, frac in perf_lines] for k, f in enumerate(frames)]
        tf, faces = tube_frames(perf, 0.8)
        writer.add("recon_ld_perforators", sid("perforators"), "Perfurantes musculocutâneas (esquema)", COLORS["artery"], 1.0, "artery", faces, tf)
        # skin of the back
        bk = self.back_frames()
        b = self.back
        keep = b["labels"] != "island"
        back_pose = ["rest" if k == 0 else "raised" if k < k_of["doadora"] else "closed" for k in range(n)]
        back_model = {name: tr.model(bk[name]) for name in ("rest", "raised", "closed")}
        writer.add("recon_ld_back_skin", sid("back-skin"), "Pele do dorso", COLORS["skin"], 1.0, "skin", b["tri"][keep], [back_model[p] for p in back_pose])
        # implant: held in front of the chest until it goes in
        imp = self.implant
        iflat_imp = np.c_[imp["pts"], imp["h"]]
        outside = iflat_imp.copy()
        outside[:, 2] += LD["implantOut"]
        imp_frames = [tr.model(outside if k < k_of["implante"] else iflat_imp) for k in range(n)]
        writer.add("recon_ld_implant", sid("implant"), "Implante", COLORS["implant"], 1.0, "implant", imp["tri"], imp_frames)
        # skin of the breast (the flaps of the mastectomy): on the bed, then over the flap and the implant, then the envelope
        sk = mast.skin_frames()
        mkeep = mast.labels != "specimen"
        bed = tr.model(sk["bed"])
        envelope = tr.model(sk["rest"])
        free = mast.free_skin()
        breast = []
        for k, f in enumerate(frames):
            if k < k_of["tunel:1"]:
                breast.append(bed)
            elif k < k_of["insercao"]:
                tissue = [muscle[k], island_fat[k]] + ([imp_frames[k]] if k >= k_of["implante"] else [])
                top = raster_top(tr, np.vstack(tissue))
                breast.append(drape(tr, bed, top, FLAP_MM, free))
            else:
                breast.append(envelope)
        writer.add("recon_ld_breast_skin", sid("skin"), "Pele da mama (retalhos da mastectomia)", COLORS["skin"], 1.0, "skin", mast.tri[mkeep], breast)
        # vessels and nerve
        vf = self.vessel_frames(frames)
        for part, label, color, tissue in (
            ("artery", "Artéria toracodorsal e ramos", COLORS["artery"], "artery"),
            ("vein", "Veias toracodorsais", COLORS["vein"], "vein"),
            ("nerve", "Nervo toracodorsal", COLORS["nerve"], "nerve"),
            ("nerve-cut", "Nervo toracodorsal seccionado", COLORS["nerve"], "nerve"),
            ("serratus", "Ramo do serrátil", COLORS["artery"], "artery"),
            ("serratus-cut", "Ramo do serrátil ligado", COLORS["artery-cut"], "artery"),
        ):
            tf, faces = tube_frames(vf[part]["lines"], vf[part]["radii"])
            writer.add(f"recon_ld_{part.replace('-', '_')}", sid(part), label, color, 1.0, tissue, faces, tf)
        # marking on the back: the island, the anterior border and the line where the muscle is divided; on the front, the defect
        back_r = lambda u, v: tr.sample(tr.skin, u, v)  # noqa: E731
        ring = np.array(self.island.exterior.coords)
        island_line = surface_line(tr, ring, back_r)
        tf, faces = tube_frames([[island_line]] * n, 0.75)
        writer.add("recon_ld_island_marking", sid("marking"), "Ilha cutânea (marcação)", COLORS["marking"], 1.0, "marking", faces, tf)
        tf, faces = tube_frames([[island_line]] * n, 0.55)
        writer.add("recon_ld_incision", sid("incision"), "Incisão da ilha", COLORS["incision"], 1.0, "marking", faces, tf)
        taus = np.linspace(self.H[1] + 60.0, -230.0, 80)
        border_xy = np.c_[self.mast_border_at(taus), taus]
        border_xy = border_xy[~np.isnan(border_xy[:, 0])]
        lines = [bms.dashes(surface_line(tr, border_xy, back_r, step=1.0), on=6.0, off=4.0)]
        cut = self.cut_line
        cut_lines = [np.array(g.coords) for g in getattr(cut, "geoms", [cut]) if g.geom_type == "LineString" and g.length > 20]
        dashed = sum(lines, []) + sum([bms.dashes(surface_line(tr, c, back_r, step=1.0), on=6.0, off=4.0) for c in cut_lines], [])
        tf, faces = tube_frames([dashed] * n, 0.6)
        writer.add("recon_ld_limits", sid("limits"), "Borda anterior e linha de secção do músculo", COLORS["limit"], 1.0, "marking", faces, tf)
        # the tunnel: from the top of the back wound, high through the axilla, to the lateral end of the defect
        ends = [self.Ic + sign * self.island_axes[0] * np.array([np.cos(self.island_angle), np.sin(self.island_angle)]) for sign in (-1.0, 1.0)]
        top_island = min(ends, key=lambda q: np.linalg.norm(q - self.P))  # the end of the island nearer the axilla
        lateral_end = mast.ends[1]
        via = self.P + np.array([-6.0, -38.0])
        tunnel_xy = np.array([top_island, via, lateral_end])
        tunnel_xy = np.array(LineString(tunnel_xy).coords)
        dense = np.array([LineString(tunnel_xy).interpolate(t, normalized=True).coords[0] for t in np.linspace(0, 1, 60)])
        tunnel = bms.dashes(surface_line(tr, fg.smooth_polyline(dense, 4.0), back_r, step=1.0, lift=1.0), on=5.0, off=3.0)
        tf, faces = tube_frames([tunnel] * n, 0.7)
        writer.add("recon_ld_tunnel", sid("tunnel"), "Túnel subcutâneo axilar", "#7c3aed", 1.0, "marking", faces, tf)
        # scars: the back (closed along the axis of the island) and round the island on the breast
        ax = np.array([np.cos(self.island_angle), np.sin(self.island_angle)])
        a_s = self.island_axes[0]
        scar_xy = np.linspace(self.Ic - (a_s + LD["scarPast"]) * ax, self.Ic + (a_s + LD["scarPast"]) * ax, 120)
        closed_r = lambda u, v: tr.sample(tr.skin, u, v) + LIFT  # noqa: E731
        back_scar = surface_line(tr, scar_xy, closed_r, step=1.5, lift=0.4)
        tf, faces = tube_frames([[back_scar]] * n, 0.9)
        writer.add("recon_ld_back_scar", sid("scar"), "Cicatriz do dorso", COLORS["scar"], 1.0, "marking", faces, tf)
        defect = surface_line(tr, np.array(mast.ellipse.exterior.coords), closed_r, step=1.5, lift=0.5)
        tf, faces = tube_frames([[defect]] * n, 0.8)
        writer.add("recon_ld_island_scar", sid("island-scar"), "Cicatriz em volta da ilha", COLORS["scar"], 1.0, "marking", faces, tf)
        points = self.anchors(writer, back_model["rest"], vf, back_scar, defect, tunnel, perf)
        values = self.measures(muscle, imp_frames)
        start, end = (p[int(np.argmin(np.linalg.norm(p - p.mean(0), axis=1)))] for p in (island[0], island[k_of["insercao"]]))
        arrows = [{"frame": k_of["tunel:1"], "from": r3(start * MM), "to": r3(end * MM), "color": "#7c3aed"}]
        info = {"frames": [{"id": f, "label": label} for f, label in self.FRAMES], "points": points, "measures": values, "arrows": arrows}
        return writer, info

    def anchors(self, writer, back, vf, back_scar, defect, tunnel, perf) -> dict:
        """Where the labels and the cameras of the steps are (model units): labels on what moves as the first frame has it (rides)."""
        k, tr = self.k_of, self.trunk
        mesh = {m["name"]: m for m in writer.meshes}
        nearest = lambda points, target: points[int(np.argmin(np.linalg.norm(points - target, axis=1)))]  # noqa: E731
        middle = lambda line: line[len(line) // 2]  # noqa: E731
        centre_at = lambda name, frame: mesh[name]["full"][k[frame]].mean(0)  # noqa: E731
        on = lambda name, frame, target=None: rides(mesh[name], k[frame], centre_at(name, frame) if target is None else target)  # noqa: E731
        artery, transverse = vf["artery"]["lines"][k["pediculo"]]
        remnant = self.remnant[0]
        # over the anterior border of the muscle, and 25 mm within it
        border, within = (nearest(back, tr.model(np.c_[[[self.mast_border_at(-60.0)[0] + inwards, -60.0]], [0.0]])[0]) for inwards in (0.0, 25.0))
        out = {
            # cameras: the island on the back, the defect of the breast, the pedicle once the muscle is lifted
            "centre": nearest(mesh["recon_ld_island"]["full"][0], centre_at("recon_ld_island", "marcacao")),
            "front-centre": defect.mean(0),
            "camera-pediculo": artery[45],
            "island-outline": on("recon_ld_island_marking", "marcacao", centre_at("recon_ld_island", "marcacao")),
            "perforators": middle(perf[0][1]),
            "island-front": on("recon_ld_island", "insercao"),
            # (the first half of the pedicle is in front of the tendon and of the teres major: not seen in that step)
            "pedicle-pediculo": on("recon_ld_artery", "pediculo", artery[34]),
            "hilum-pediculo": on("recon_ld_artery", "pediculo", artery[45]),
            "descending-pediculo": on("recon_ld_artery", "pediculo", middle(artery[45:])),
            "transverse-pediculo": on("recon_ld_artery", "pediculo", middle(transverse)),
            "origin": vf["artery"]["lines"][0][0][0],
            "serratus-cut": on("recon_ld_serratus_cut", "pediculo", vf["serratus-cut"]["lines"][k["pediculo"]][0][-1]),
            "nerve-cut": on("recon_ld_nerve_cut", "pediculo", vf["nerve-cut"]["lines"][k["pediculo"]][1][2]),
            "remnant": nearest(remnant, remnant.mean(0)),
            "flap-front": on("recon_ld_muscle", "tunel"),
            "flap-inset": on("recon_ld_muscle", "insercao"),
            "implant": on("recon_ld_implant", "implante", centre_at("recon_ld_implant", "implante") + np.array([0.0, 0.0, 30.0])),
            "back-scar": middle(back_scar),
            "front-scar": defect[len(defect) // 3],
            "tunnel": middle(middle(tunnel)),
            "border": on("recon_ld_limits", "marcacao", border),
            "muscle-back": on("recon_ld_muscle", "incisao", within),
            "pedicle-front": on("recon_ld_artery", "insercao", vf["artery"]["lines"][k["insercao"]][0][23]),
        }
        return {name: r3(np.asarray(v) * MM) for name, v in out.items()}

    def measures(self, muscle, implant) -> dict:
        import trimesh

        tr = self.trunk
        area = trimesh.Trimesh(self.flap_pos, self.flap_idx, process=False).area / 2 / 100
        imp = self.implant
        vol = slab_volume(tr.model(np.c_[imp["pts"], imp["h"]]), imp["tri"])
        a_s = self.island_axes[0]
        along = np.array([np.cos(self.island_angle), np.sin(self.island_angle)])
        half_length, half_height = self.mast.skin_axes()
        below = np.array([self.Ic[0], self.Ic[1] + LD["paddleBelowScapula"]])
        return {
            "islandLengthMm": round(2 * half_length), "islandWidthMm": round(2 * half_height), "rotationDeg": round(abs(np.degrees(self.psi))),
            "islandTurnDeg": round(abs(np.degrees(self.island_turn))), "paddleBelowScapulaMm": round(skin_length(tr, below, self.Ic)),
            "islandOffMidlineMm": round(LD["paddleOffMidline"]), "islandInsideBorderMm": round(self.inside_border),
            "islandTiltDeg": round(abs(np.degrees(((self.island_angle + self.psi) + np.pi / 2) % np.pi - np.pi / 2))),
            "pedicleMm": round(self.pedicle_mm), "maxStretch": round(float(max(self.stretch)), 3),
            "muscleAreaCm2": round(area), "muscleMl": round(area * self.muscle_mm / 10), "muscleMm": round(self.muscle_mm, 1),
            "implantMl": round(vol), "islandFatMm": round(self.island_mm), "backScarMm": round(skin_length(tr, self.Ic - (a_s + LD["scarPast"]) * along, self.Ic + (a_s + LD["scarPast"]) * along)),
            "takenPct": round(100 * float(self.flap_face.mean())), "pulledInMm": round(self.pulled_in, 1),
        }


# --------------------------------------------------------------------------------------------------
# 3. pedicled TRAM flap (ipsilateral)
# --------------------------------------------------------------------------------------------------
# the external obliques, by the side of the plane they are on
OBLIQUES = {"bp43_FJ1452M": 1.0, "mirror_bp43_FJ1452M": -1.0}
ALBA = 10.0  # half the width of the linea alba (sigma, mm)
TRAM = {
    "triangles": 6000,
    "aboveUmbilicus": 15.0,  # upper edge of the island of the abdomen above the umbilicus (mm)
    "height": 135.0,  # its height at the midline (mm), at most down to the suprapubic crease
    "tipAboveAsis": 12.0,  # the lateral tips this far above the anterior superior iliac spines
    "umbilicusR": 13.0,  # the skin round the umbilicus that stays on its stalk
    "pivotTau": -45.0,  # where the superior epigastric vessels go into the rectus (costal margin), height in the plane
    "cutBelow": 8.0,  # the rectus is divided this far below the lower edge of the island
    "zoneBorder": 104.0,  # the lateral borders of the recti (semilunar lines) in the plane (sigma, both sides)
    "keep": 22.0,  # zone III kept this far past the border of zone I: its tip is trimmed with zone IV
    "gather": 0.5, "upperRaise": 24.0, "upperTop": -95.0, "spacing": 5.0, "transitLift": 12.0,
    "tunnelBow": 50.0,  # mm: the way of the flap bows this far towards the midline, to the tunnel at the medial end of the fold
    # where trimmed tissue is laid, from its place on the abdomen (mm: towards the other side, up, forwards): before the
    # thigh, clear of its skin, whole in the front view (behind the flap nothing was seen of zone IV)
    "discard": np.array([30.0, -118.0, 66.0]),
}
ZONE_COLORS = {"zone-1": COLORS["zone-1"], "zone-2": COLORS["zone-2"], "zone-3": COLORS["zone-3"], "zone-4": COLORS["zone-4"], "zone-3-tip": "#b45309"}


def elastic_curve(p0, a0: float, p1, a1: float, length: float, n: int = 120, terms: int = 8) -> np.ndarray:
    """Plane curve of a given length from p0 (heading a0, radians) to p1 (heading a1), the one that bends least (an elastic
    strip clamped at both ends): it takes the turn a1 - a0 in the widest loop its length allows."""
    from scipy.optimize import minimize

    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    t = np.linspace(0, 1, n)
    waves = np.sin(np.pi * np.arange(1, terms + 1)[None] * t[:, None])
    rates = np.pi * np.arange(1, terms + 1)

    def run(c: np.ndarray) -> np.ndarray:
        angle = a0 + (a1 - a0) * t + waves @ c
        d = np.c_[np.cos(angle), np.sin(angle)]
        return p0 + length * np.vstack([np.zeros((1, 2)), np.cumsum(0.5 * (d[1:] + d[:-1]), axis=0) / (n - 1)])

    # the bending energy of these waves is a sum of squares; the ends are the only constraint
    fit = minimize(lambda c: 0.5 * np.sum((rates * c) ** 2), np.zeros(terms), jac=lambda c: rates**2 * c, method="SLSQP",
                   constraints={"type": "eq", "fun": lambda c: (run(c)[-1] - p1) / length}, options={"maxiter": 300, "ftol": 1e-9})
    return run(fit.x)


def into_pocket(points: np.ndarray, pocket: Polygon, centre: np.ndarray) -> np.ndarray:
    """Points outside a pocket drawn towards its centre as far as its border: neighbours stay neighbours (the nearest
    point of the border would jump from one side of a corner to the other)."""
    angles = np.linspace(-np.pi, np.pi, 361)
    rays = [LineString([centre, centre + 400.0 * np.array([np.cos(a), np.sin(a)])]).intersection(pocket.exterior) for a in angles[:-1]]
    centre_point = Point(centre)
    reach = np.array([max((centre_point.distance(Point(c)) for g in getattr(ray, "geoms", [ray]) for c in g.coords), default=0.0) for ray in rays])
    reach = gaussian_filter(reach, 4.0, mode="wrap")
    d = np.atleast_2d(points) - centre
    r = np.linalg.norm(d, axis=1)
    limit = np.interp(np.arctan2(d[:, 1], d[:, 0]), angles, np.r_[reach, reach[0]])
    return centre + d * np.minimum(1.0, limit / np.maximum(r, 1e-6))[:, None]


def centre_inside(shape, centre: np.ndarray, region, reach: float = 60.0, step: float = 2.0) -> np.ndarray:
    """The position nearest to `centre` at which `shape(position)` lies inside a region (where least of it is left out,
    if it fits nowhere within `reach`)."""
    grid = np.arange(-reach, reach + step / 2, step)
    offsets = np.stack(np.meshgrid(grid, grid, indexing="ij"), -1).reshape(-1, 2)
    offsets = offsets[np.argsort(np.linalg.norm(offsets, axis=1), kind="stable")]
    best, least = centre, np.inf
    for offset in offsets:
        out = shape(centre + offset).difference(region).area
        if out < least - 1e-6:
            best, least = centre + offset, out
        if least <= 1e-6:
            break
    return best


class Tram:
    KEY = "tram"
    FRAMES = [
        ("marcacao", "Marcação"), ("incisao", "Incisões e descolamento"), ("ilha", "Elevação da ilha"), ("bainha", "Bainha e vasos inferiores"),
        ("musculo", "Elevação do reto"), ("tunel:1", "Túnel epigástrico"), ("tunel:2", "Túnel epigástrico"), ("tunel:3", "Túnel epigástrico"),
        ("tunel:4", "Túnel epigástrico"), ("tunel", "Rotação de 180°"),
        ("insercao", "Inserção e modelagem"), ("doadora", "Fechamento do abdome"), ("resultado", "Resultado"),
    ]

    def __init__(self, s: Setup, mast: Mastectomy) -> None:
        self.s, self.mast = s, mast
        tr = self.trunk = s.trunk
        self.k_of = {fid: k for k, (fid, _) in enumerate(self.FRAMES)}
        T = TRAM
        # landmarks of the abdomen in the plane
        us, vs = tr.us, tr.vs
        iu, iv = (us > -30) & (us < 30), (vs > -300) & (vs < -150)
        sub = (tr.skin - gaussian_filter(tr.skin, 6.0))[np.ix_(iu, iv)]  # the umbilicus: the deepest pit near the midline
        i, j = np.unravel_index(np.argmin(sub), sub.shape)
        nav_uv = np.array([us[iu][i], vs[iv][j]])
        self.navel = np.array([tr.sigma_of(*nav_uv)[0], nav_uv[1]])
        asis = tr.flat(bb.layer_landmark("quadril.eias")[None])[0, :2]
        pubis = tr.flat(bb.mesh("bp43_FJ3288")[0][[np.argmin(np.abs(tr.chart(bb.mesh("bp43_FJ3288")[0])[:, 0]))]])[0, :2]
        self.asis, self.pubis = asis, pubis
        top = self.navel[1] + T["aboveUmbilicus"]
        bottom = max(top - T["height"], pubis[1] + 22.0)
        tip = asis[1] + T["tipAboveAsis"]
        sa = abs(asis[0])
        sig = np.linspace(-sa, sa, 121)
        shape = self.lens_shape(np.abs(sig) / sa)
        upper = np.c_[sig, tip + (top - tip) * shape]
        lower = np.c_[sig[::-1], (tip - (tip - bottom) * shape)[::-1]]
        self.lens = Polygon(np.r_[upper, lower]).buffer(0).simplify(0.2)
        self.top, self.bottom, self.tip, self.half_width = top, bottom, tip, sa
        # zones (Hartrampf): I over the rectus of the pedicle (operated side, sigma > 0), II over the other rectus,
        # III and IV lateral to them; zone IV and the tips of II and III are trimmed
        zb = T["zoneBorder"]
        k3 = T["keep"]
        band = lambda a, b: Polygon([(a, -600), (b, -600), (b, 200), (a, 200)])  # noqa: E731
        self.zones = {
            "zone-1": largest(self.lens.intersection(band(0.0, zb))),
            "zone-2": largest(self.lens.intersection(band(-zb, 0.0))),
            "zone-3": largest(self.lens.intersection(band(zb, zb + k3))),
            "zone-3-tip": largest(self.lens.intersection(band(zb + k3, 900.0))),
            "zone-4": largest(self.lens.intersection(band(-900.0, -zb))),
        }
        self.kept = unary_union([self.zones[z] for z in ("zone-1", "zone-2", "zone-3")])
        # the rectus of the pedicle, its deep surface, and the superior epigastric pivot
        import trimesh

        pos, idx = fg.decimate(*bb.mesh("za_Rectus_abdominis_musclel"), T["triangles"])
        if trimesh.Trimesh(pos, idx, process=False).volume < 0:
            idx = idx[:, ::-1]  # (its faces look inwards: the front of the muscle would be taken for its deep surface)
        self.r_pos, self.r_idx = pos, idx
        self.r_flat = tr.flat(pos)
        normals = np.asarray(trimesh.Trimesh(pos, idx, process=False).vertex_normals)
        q = tr.chart(pos)
        theta = q[:, 0] / bb.RREF
        radial = np.c_[-tr.ch.s * np.sin(theta), np.zeros(len(pos)), np.cos(theta)]
        deep = (normals * radial).sum(1) <= 0
        self.deep_tree = cKDTree(self.r_flat[deep, :2])
        self.h_deep = self.r_flat[deep, 2]
        self.front_tree, self.h_front = cKDTree(self.r_flat[~deep, :2]), self.r_flat[~deep, 2]
        rect_xy = self.r_flat[:, :2]
        self.rect_mid = float(np.median(rect_xy[np.abs(rect_xy[:, 1] - self.navel[1]) < 30, 0]))
        sea = tr.flat(bb.mesh("bp43_FJ1971")[0])
        near = np.abs(sea[:, 1] - T["pivotTau"]) < 6
        self.pivot = np.array([float(sea[near, 0].mean()), T["pivotTau"]])
        self.tau_cut = bottom - T["cutBelow"]
        self.rect_region = occupancy(rect_xy, 3.0)
        # the thickness of the muscle over the plane, as a smooth cloth over it that comes down to 0 beside it
        V = np.broadcast_to(tr.vs[None, :], tr.sigma.shape)
        inside = shapely.contains_xy(self.rect_region, tr.sigma, V)
        at = np.c_[tr.sigma[inside], V[inside]]
        thick = np.zeros(tr.sigma.shape)
        thick[inside] = np.maximum(self.front_at(at) - self.rect_deep(at), 0.0)
        self.muscle_cloth = smooth_over(thick, 2, 2.0)
        # the inset island: the defect at its true size, in zone I, turned by the 180 degree transposition; whole inside
        # the piece taken from the abdomen, over the rectus or as near it as the outline of the piece allows
        E, ax = mast.centre, mast.axis
        half_length, half_height = mast.skin_axes()
        self.island_angle = np.arctan2(ax[1], ax[0]) + np.pi
        along = np.array([np.cos(self.island_angle), np.sin(self.island_angle)])
        self.Ic = np.array([self.rect_mid - 10.0, (top + bottom) / 2 - 4.0])
        for _ in range(2):  # its size on the skin where it lies, and its place inside the piece
            a_s = plane_half(tr, self.Ic, along, half_length)
            b_s = plane_half(tr, self.Ic, [-along[1], along[0]], half_height)
            ellipse = lambda c: Polygon(ellipse_points(c, a_s, b_s, np.degrees(self.island_angle)))  # noqa: E731, B023
            self.Ic = centre_inside(ellipse, self.Ic, self.lens.buffer(-3.0))
        self.island_axes = (a_s, b_s)
        self.place = Placement(-np.pi, self.Ic, E)
        self.island = ellipse(self.Ic).intersection(self.lens.buffer(-3.0))
        self.carrier_len = self.pivot[1] - (top - 2.0)
        self.mesh_abdomen()
        self.mesh_flap()

    # ---- fields --------------------------------------------------------------------------------------------
    @staticmethod
    def lens_shape(s: np.ndarray, steep: float = 2.5, round_: float = 0.12) -> np.ndarray:
        """Height of the outline of the island of the abdomen from its tips (s = 1: 0) to the midline (s = 0: 1): straight
        up from pointed ends, rounded into a flat middle."""
        x = steep * (1 - np.asarray(s, float))
        g = lambda v: 0.5 * (1 + v - np.sqrt((1 - v) ** 2 + round_))  # noqa: E731
        return (g(x) - g(0.0)) / (g(steep) - g(0.0))

    def rect_deep(self, xy: np.ndarray) -> np.ndarray:
        """Height of the deep surface of the rectus of the pedicle at points of the plane; beside the muscle it comes up
        to the wall (0) over BESIDE mm, so that what lies on it has no step at its borders."""
        xy = np.atleast_2d(xy)
        away = shapely.distance(self.rect_region, shapely.points(xy))
        return self.bed_at(xy) * (1 - smooth01((away - 2.0) / self.BESIDE))

    BESIDE = 24.0

    def front_at(self, xy: np.ndarray) -> np.ndarray:
        """Height of the front of the rectus at points of the plane."""
        d, i = self.front_tree.query(np.atleast_2d(xy), k=6)
        w = 1.0 / np.maximum(d, 0.5) ** 2
        return (self.h_front[i] * w).sum(1) / w.sum(1)

    SEAM = 1.0  # mm between the muscle and the fat of the flap (the strip of the anterior sheath)

    def stacked(self, rel: np.ndarray, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Heights over the deep surface of the rectus once the flap is raised, its fat down on the muscle (on the abdomen
        there is a gap between them: the muscle and the wall come from different models), with the thickness of the muscle
        and that of the whole flap there."""
        muscle = self.trunk.sample(self.muscle_cloth, self.trunk.u_of(xy[:, 0], xy[:, 1]), xy[:, 1])
        fat = 0.5 - self.rect_deep(xy)  # the deep surface of the fat (mesh_flap)
        gap = np.maximum(fat - muscle - self.SEAM, 0.0)
        between = muscle + (rel - muscle) * self.SEAM / np.maximum(fat - muscle, 1e-6)
        out = np.where(gap <= 0, rel, np.where(rel >= fat, rel - gap, np.where(rel <= muscle, rel, between)))
        return out, muscle, np.maximum(self.thickness_at(xy) - gap, 1.0)

    def bed_at(self, xy: np.ndarray) -> np.ndarray:
        """Height of the bed of the rectus: its deep surface, smoothed, and going on past its borders."""
        d, i = self.deep_tree.query(np.atleast_2d(xy), k=40)
        w = np.exp(-0.5 * (d / 7.0) ** 2) + 1e-6
        return np.minimum((self.h_deep[i] * w).sum(1) / w.sum(1), 0.0)

    # ---- skin of the abdomen ------------------------------------------------------------------------------------
    def mesh_abdomen(self) -> None:
        tr, T = self.trunk, TRAM
        sa = self.half_width
        bottom_line = np.array([[-sa - 34, self.tip - 8], [-sa, self.tip - 18], [0.0, self.pubis[1] - 12.0], [sa, self.tip - 18], [sa + 34, self.tip - 8]])
        outline = np.r_[[[-sa - 34, T["upperTop"]]], bottom_line, [[sa + 34, T["upperTop"]]]]
        region = Polygon(outline).buffer(0).intersection(tr.skin_region(4.0))
        self.abd_domain = largest(region).buffer(-6).buffer(6).simplify(0.3)
        # the upper flap: from the island up to the top of the patch (the costal margin)
        above = box(-sa - 20, self.tip - 1.0, sa + 20, T["upperTop"] - 2.0).difference(self.lens)
        self.upper = largest(above.intersection(self.abd_domain.buffer(-SKIRT)))
        self.navel_disc = Point(self.navel).buffer(T["umbilicusR"], quad_segs=8)
        # the opening for the umbilicus in the upper flap: where the closure brings it over the umbilicus
        ring = np.array(Point(self.navel).buffer(T["umbilicusR"] + 1.0, quad_segs=8).exterior.coords)
        self.opening = Polygon(np.c_[ring[:, 0], T["upperTop"] - (T["upperTop"] - ring[:, 1]) / self.closure_stretch(ring[:, 0])[1]])
        lines = [self.lens.exterior, self.navel_disc.exterior, self.island.exterior, self.upper.exterior, self.opening.exterior]
        for z in ("zone-1", "zone-2", "zone-3"):
            lines.append(self.zones[z].exterior)
        pts, tri = fg.chart_mesh(self.abd_domain, lines, T["spacing"])
        regions = [("navel", self.navel_disc), ("island", self.island)] + [(z, self.zones[z]) for z in ("zone-1", "zone-2", "zone-3", "zone-3-tip", "zone-4")] + [("opening", self.opening), ("upper", self.upper), ("skin", None)]
        labels = fg.label_faces(pts, tri, regions)
        uv = tr.uv(pts[:, 0], pts[:, 1])
        guess = tr.sample(tr.skin, uv[:, 0], uv[:, 1])
        r = fg.ray_skin(tr, *self.s.skin_mesh, uv, guess=guess) + LIFT
        self.abd = {"pts": pts, "tri": tri, "labels": labels, "uv": uv, "r": r, "h": r - tr.sample(tr.wall, uv[:, 0], uv[:, 1])}

    def closure_stretch(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The closure (abdominoplasty) column by column: the upper edge of the island at x and how much the upper flap
        is stretched down from its top for that edge to meet the lower one."""
        shape = self.lens_shape(np.clip(np.abs(x) / self.half_width, 0, 1))
        upper_edge = self.tip + (self.top - self.tip) * shape
        lower_edge = self.tip - (self.tip - self.bottom) * shape
        hinge = TRAM["upperTop"]
        return upper_edge, (hinge - lower_edge) / np.maximum(hinge - upper_edge, 1.0)

    def mesh_flap(self) -> None:
        """Fat of the flap by zones (closed slabs from the fascia to under the skin) and the base of every point."""
        a = self.abd
        self.slabs = {}
        # the inset island is longer than zone I is wide: the fat under it is of the zones it lies over
        island, centre = a["labels"] == "island", a["pts"][a["tri"]].mean(1)
        for z in ("zone-1", "zone-2", "zone-3", "zone-3-tip", "zone-4"):
            faces = (a["labels"] == z) | (island & shapely.contains_xy(self.zones[z], centre[:, 0], centre[:, 1]))
            if not faces.any():
                continue
            zp, zt, used = fg.compact(a["pts"], a["tri"], faces)
            spts, frac, sfaces = fg.slab(zp, zt)
            skin_h = np.r_[a["h"][used], a["h"][used]]
            h = np.where(frac > 0, skin_h - 0.5, 0.5)
            self.slabs[z] = {"pts": spts, "tri": sfaces, "h": h}

    # ---- poses ------------------------------------------------------------------------------------------------
    TRANSIT = {"tunel:1": 0.2, "tunel:2": 0.4, "tunel:3": 0.6, "tunel:4": 0.8}

    def flap_xy(self, xy: np.ndarray, frame: str) -> tuple[np.ndarray, float]:
        """Plane position of flap points at a frame and the turn of the flap (radians)."""
        k = self.k_of[frame]
        if k < self.k_of["tunel:1"]:
            return xy.copy(), 0.0
        return self.transit(xy, self.TRANSIT.get(frame, 1.0))

    def transit(self, xy: np.ndarray, kk: float) -> tuple[np.ndarray, float]:
        """The way of the flap a share kk of the transfer: it goes up through the tunnel turning 180 degrees as it goes
        (not swinging out round a point between the abdomen and the breast, which would take it over the other side),
        its centre on a path bowed towards the midline so that it crosses the costal margin at the tunnel, gathered as
        it passes the tunnel. At kk = 1 it is the placement."""
        S, D = self.Ic, self.mast.centre
        way = D - S
        medial = np.array([-way[1], way[0]]) / np.linalg.norm(way)
        medial = medial if medial[0] < 0 else -medial
        centre = S + way * kk + TRAM["tunnelBow"] * np.sin(np.pi * kk ** 1.94) * medial
        angle = self.place.angle * kk
        gather = 1 - (1 - TRAM["gather"]) * np.sin(np.pi * kk)
        return centre + gather * (np.atleast_2d(xy) - S) @ rot2(angle).T, angle

    # ---- room under the skin -----------------------------------------------------------------------------------
    BULGE = 5.0  # mm: how far the folded muscle may lift the closed skin of the epigastrium

    def skin_poses(self) -> None:
        """Height of the skin over the wall on the grid of the trunk at the poses of its two patches (abdomen and breast),
        and how free each is to rise (0 at its outline, where it goes on into the skin of the trunk)."""
        tr, mast = self.trunk, self.mast
        self.ab, self.breast_pose = self.abdomen_frames(), mast.skin_frames()
        rest = fill_smooth(tr.skin - tr.wall, tr.covered)
        w_ab, w_br = patch_freedom(tr, self.abd_domain), patch_freedom(tr, mast.domain)
        self.skin_room = {}
        for name, abdomen, breast in (("transit", "raised", "bed"), ("closed", "closed", "rest")):
            surface, w = rest.copy(), np.maximum(w_ab, w_br)
            for flat, part in ((self.ab[abdomen], w_ab), (self.breast_pose[breast], w_br)):
                h = patch_height(tr, flat)
                surface = np.where((part > 0) & np.isfinite(h), h, surface)
            if name == "transit":
                room = room_under(surface, w, FLAP_MM)
                # the skin of the breast does not go far past the shape it will have
                room = np.where(w_br > w_ab, np.minimum(room, rest + OVER_ENVELOPE * w_br - SKIN_OVER_MUSCLE), room)
            else:
                room = room_under(surface, w, SKIN_OVER_MUSCLE)
                room = np.where(w_ab > 0, np.minimum(room, surface - SKIN_OVER_MUSCLE + self.BULGE * w_ab), room)
            self.skin_room[name] = np.maximum(room, 3.0)

    def press(self, frame: str) -> np.ndarray:
        """How much the tissue of the flap is pressed so that it stays under the skin: in the tunnel, and where the rectus
        folds on itself under the epigastrium."""
        cache = self.__dict__.setdefault("pressed", {})
        if frame not in cache:
            moving = np.unique(self.r_idx[self.r_flat[self.r_idx].mean(1)[:, 1] > self.tau_cut])
            tissue = [self.lay_rectus(self.r_flat[moving], frame)]
            for z in ("zone-1", "zone-2", "zone-3"):
                flat = np.c_[self.slabs[z]["pts"], self.slabs[z]["h"]]
                tissue.append(self.lay_flap(flat, frame))
            room = self.skin_room["transit" if self.k_of[frame] <= self.k_of["tunel"] else "closed"]
            cache[frame] = press_field(self.trunk, np.vstack(tissue), room)
        return cache[frame]

    def settle(self, out: np.ndarray, frame: str) -> np.ndarray:
        if self.k_of[frame] < self.k_of["tunel:1"]:
            return out
        tr = self.trunk
        factor = tr.sample(self.press(frame), tr.u_of(out[:, 0], out[:, 1]), out[:, 1])
        return np.c_[out[:, :2], np.where(out[:, 2] > 0, out[:, 2] * factor, out[:, 2])]

    def pose_flap(self, flat: np.ndarray, frame: str, skin: bool = False) -> np.ndarray:
        """Flap points at a frame (lay_flap), under the skin where it goes under it."""
        out = self.lay_flap(flat, frame, skin)
        # once inset, the flap is shaped by the envelope of the breast itself
        return self.settle(out, frame) if frame in self.TRANSIT or frame == "tunel" else out

    def pose_rectus(self, flat: np.ndarray, frame: str) -> np.ndarray:
        """Points of the rectus of the pedicle at a frame (lay_rectus), under the skin where it goes under it."""
        return self.settle(self.lay_rectus(flat, frame), frame)

    def lay_flap(self, flat: np.ndarray, frame: str, skin: bool = False) -> np.ndarray:
        """Flap points (fat, skin, the rectus under the island, the vessels in it): lifted off the wall as they are
        raised, turned through the tunnel, shaped into the breast."""
        tr = self.trunk
        xy, h = flat[:, :2], flat[:, 2]
        k = self.k_of[frame]
        if k <= self.k_of["incisao"]:
            return flat.copy()
        lift = {"ilha": 4.0, "bainha": 6.0, "musculo": 14.0}.get(frame, 0.0)
        if k <= self.k_of["musculo"]:
            return np.c_[xy, h + lift]
        rel, muscle, total = self.stacked(h - self.rect_deep(xy), xy)
        xk, turn = self.flap_xy(xy, frame)
        if frame in self.TRANSIT:
            kk = self.TRANSIT[frame]
            return np.c_[xk, rel + TRAM["transitLift"] * np.sin(np.pi * kk)]
        if frame == "tunel":
            return np.c_[xk, rel + 1.0]
        # inset, closure, result: shaped into the breast, the fat giving way more than the muscle
        mxy = self.mold(xk)
        u = tr.u_of(mxy[:, 0], mxy[:, 1])
        envelope = tr.sample(tr.skin, u, mxy[:, 1]) + LIFT - tr.sample(tr.wall, u, mxy[:, 1])
        # the skin of the island is the skin of the breast in the defect; elsewhere the flap lies under the skin flaps
        in_defect = np.ones(len(mxy), bool) if skin else shapely.contains_xy(self.mast.ellipse.buffer(1.0), mxy[:, 0], mxy[:, 1])
        top = envelope - np.where(in_defect, 0.0, FLAP_MM)
        room = np.maximum(top - 0.4, 0.0)
        kept = np.minimum(muscle * np.minimum(1.0, 1.5 * room / total), 0.5 * room)
        in_muscle = np.clip(rel / np.maximum(muscle, 1e-6), 0.0, 1.0) * kept
        in_fat = kept + np.clip((rel - muscle) / np.maximum(total - muscle, 1.0), 0.0, 1.0) * (room - kept)
        return np.c_[mxy, 0.4 + np.where(rel <= muscle, in_muscle, in_fat)]

    def thickness_at(self, xy: np.ndarray) -> np.ndarray:
        """Thickness of the flap (skin to the deep surface of the muscle, or to the fascia) at points of the plane."""
        tr = self.trunk
        u = tr.u_of(xy[:, 0], xy[:, 1])
        return tr.sample(tr.skin, u, xy[:, 1]) - tr.sample(tr.wall, u, xy[:, 1]) - self.rect_deep(xy)

    def prepare_mold(self) -> None:
        mast = self.mast
        ring = np.array(self.island.exterior.coords)[:-1]
        placed, target_island = island_constraints(self.place(self.Ic)[0], mast, self.island_axes, ring, self.place)
        kept = largest(self.kept)
        border = np.array(shapely.segmentize(LineString(self.place(np.array(kept.exterior.coords))), 8.0).coords)[:-1]
        pocket = largest(mast.limits.buffer(-6.0).intersection(self.s.trunk.skin_region(0.0)))
        border = border[shapely.distance(Polygon(self.place(ring)), shapely.points(border)) > 15.0]
        target_border = into_pocket(island_affine(border, mast, self.island_axes), pocket, mast.centre)
        self.mold_fixed = np.r_[placed, border]
        self.mold_offsets = np.r_[target_island - placed, target_border - border]

    def mold(self, xy: np.ndarray) -> np.ndarray:
        """Shaping of the placed flap: the island onto the defect (affine, exact), the rest by thin plate offsets."""
        xy = np.atleast_2d(xy)
        out = xy + fg.harmonic_offsets(xy, self.mold_fixed, self.mold_offsets, smoothing=0.5)
        placed_island = Polygon(self.place(np.array(self.island.exterior.coords))).buffer(-0.3)
        inside = shapely.contains_xy(placed_island, xy[:, 0], xy[:, 1])
        out[inside] = island_affine(xy[inside], self.mast, self.island_axes)
        return out

    def lay_rectus(self, flat: np.ndarray, frame: str) -> np.ndarray:
        """The rectus of the pedicle and the vessels on it: fixed above the pivot (the costal margin), a band of its own
        length from the pivot to the flap (the carrier, which folds on itself when the flap turns), with the flap below."""
        xy = flat[:, :2]
        k = self.k_of[frame]
        out = flat.copy()
        if k <= self.k_of["bainha"]:
            return out
        p0, top = self.pivot, self.top - 2.0
        carrier = (xy[:, 1] <= p0[1]) & (xy[:, 1] > top)
        # the meshes that move hold only the faces above the cut: their vertices below the island all go with it
        below = xy[:, 1] <= top
        deep = self.rect_deep(xy)
        if below.any():
            out[below] = self.lay_flap(flat[below], frame)
        if carrier.any():
            out[carrier] = self.lay_carrier(flat[carrier], frame, deep[carrier])
        return out

    def in_rectus(self, axis: np.ndarray, radius: float, frame: str) -> np.ndarray:
        """Axis (model) of a vessel of the rectus at a frame, from its course on the abdomen (plane): posed with the muscle
        and, where that gets thin, kept from coming out at its front."""
        tr, xy = self.trunk, axis[:, :2]
        base = self.rect_deep(xy)
        front = np.maximum(self.front_at(xy), base + 1.0)
        low, top, at = (tr.model(self.pose_rectus(np.c_[xy, h], frame)) for h in (base, front, axis[:, 2]))
        way = top - low
        thick = np.maximum(np.linalg.norm(way, axis=1), 1e-6)
        way /= thick[:, None]
        out = np.einsum("ij,ij->i", at - low, way) - (thick - radius - 0.3)
        return at - np.maximum(out, 0.0)[:, None] * way

    BEND_FROM = 0.15  # share of the band, from the costal margin, that stays in its bed
    SHORTENS = 0.75  # divided below, the muscle shortens down to this share of its length

    def loop(self, frame: str) -> np.ndarray:
        """Axis of the rectus from where it leaves its bed to the entry of the flap at a frame: an elastic band clamped to
        the heading of both. As the flap turns, the band turns with it, in the plane, in the widest loop it can make."""
        cache = self.__dict__.setdefault("loops", {})
        if frame not in cache:
            end, turn = self.flap_xy(np.array([[self.rect_mid, self.top - 2.0]]), frame)
            start = np.array([self.rect_mid, self.pivot[1] - self.BEND_FROM * self.carrier_len])
            muscle = (1 - self.BEND_FROM) * self.carrier_len
            length = max(self.SHORTENS * muscle, min(1.04 * float(np.linalg.norm(end[0] - start)), muscle))
            cache[frame] = elastic_curve(start, -0.5 * np.pi, end[0], -0.5 * np.pi + turn, length)
        return cache[frame]

    def lay_carrier(self, flat: np.ndarray, frame: str, deep: np.ndarray) -> np.ndarray:
        """The rectus between the costal margin and the flap. Its first part stays in its bed; from there it follows the
        turn of the flap, rolled into a narrower and thicker bundle where it bends (a band 10 cm wide cannot turn 180
        degrees in the plane), and widens again as it goes into the flap."""
        xy, h = flat[:, :2], flat[:, 2]
        p0, top = self.pivot[1], self.top - 2.0
        t = np.clip((p0 - xy[:, 1]) / (p0 - top), 0.0, 1.0)
        rel = h - deep
        if frame == "musculo":
            return np.c_[xy, h + 14.0 * smooth01(t / 0.3)]
        kk = self.TRANSIT.get(frame, 1.0)
        _, turn = self.flap_xy(np.array([[self.rect_mid, top]]), frame)
        out = np.c_[xy, h + 3.0 * smooth01(t / 0.1)]
        lo = t > self.BEND_FROM
        u = (t[lo] - self.BEND_FROM) / (1 - self.BEND_FROM)
        curve = self.loop(frame)
        grid = np.linspace(0, 1, len(curve))
        at = lambda f: np.stack([np.interp(u, grid, f[:, c]) for c in range(2)], 1)  # noqa: E731
        tang = at(np.gradient(curve, axis=0))
        tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-9)
        gather = 1 - (1 - TRAM["gather"]) * np.sin(np.pi * kk)
        narrow = (1 - (1 - gather) * smooth01(u)) * (1 - 0.62 * np.sin(np.pi * u) ** 2 * np.sin(min(abs(turn), 0.5 * np.pi)))
        across = (xy[lo, 0] - self.rect_mid) * narrow
        place = at(curve) + across[:, None] * np.c_[-tang[:, 1], tang[:, 0]]
        rise = smooth01((u - 0.1) / 0.7)
        base = (self.rect_deep(place) + 3.0) * (1 - rise) + (TRAM["transitLift"] * np.sin(np.pi * kk) + 1.0) * rise
        thicker = 1 + 0.6 * (1 / narrow - 1)
        settled = smooth01(u / 0.1)  # it leaves its bed without a step
        above = base + np.where(rel[lo] > 0, rel[lo] * thicker, rel[lo])
        out[lo] = np.c_[place, (1 - settled) * out[lo, 2] + settled * above]
        # the last part goes over into the flap: there it follows the map of the flap itself
        as_flap = self.lay_flap(flat, frame)
        b = smooth01((t - 0.75) / 0.25)[:, None]
        return (1 - b) * out + b * as_flap

    # ---- skin of the abdomen: raised upper flap and the closure ---------------------------------------------------
    def abdomen_frames(self) -> dict:
        tr, a = self.trunk, self.abd
        pts = a["pts"]
        region = np.full(len(pts), "skin", dtype=object)
        for names, name in ((("upper", "opening"), "upper"), (("navel",), "navel")):
            region[np.unique(a["tri"][np.isin(a["labels"], names)])] = name
        rest = np.c_[pts, a["h"]]
        # the upper flap held up as it is undermined: each column turns about the top of the patch
        raised = rest.copy()
        sel = region == "upper"
        x = rest[sel]
        tau_h = TRAM["upperTop"]
        h_h = tr.skin_height(x[:, 0], np.full(len(x), tau_h)) + LIFT
        delta, dh = tau_h - x[:, 1], x[:, 2] - h_h
        w = smooth01((self.half_width - np.abs(x[:, 0])) / 50.0)
        ang = np.radians(TRAM["upperRaise"]) * w
        d2 = delta * np.cos(ang) - dh * np.sin(ang)
        raised[sel, 1] = tau_h - d2
        raised[sel, 2] = h_h + delta * np.sin(ang) + dh * np.cos(ang)
        # the closure (abdominoplasty): every column of the upper flap is stretched down so that the upper edge of the
        # island meets its lower edge, the top of the flap staying (monotonic: no triangle turns over); beside the tips
        # nothing moves
        x = pts[:, 0]
        hinge = TRAM["upperTop"]
        upper_edge, ratio = self.closure_stretch(x)
        closed_xy = pts.copy()
        sel = (region == "upper") | ((region == "skin") & (pts[:, 1] > upper_edge - 0.5) & (np.abs(x) < self.half_width))
        closed_xy[sel, 1] = hinge - (hinge - pts[sel, 1]) * ratio[sel]
        # just past the tips the skin follows a little, or the last triangle of each would turn over
        tri = a["tri"][np.isin(a["labels"], ["skin", "upper", "opening", "navel"])]
        edges = [self.lens.exterior, self.abd_domain.exterior, self.navel_disc.exterior, self.opening.exterior]
        fixed = np.min([shapely.distance(edge, shapely.points(pts)) for edge in edges], axis=0) < fg.NODE
        eased = mr.turned_back(pts, tri, fixed | (region == "navel"), closed_xy)
        sel |= (eased != closed_xy).any(1)
        closed_xy = eased
        self.closure_flips = signed_area_flips(closed_xy, tri, pts)
        uv2 = tr.uv(closed_xy[:, 0], closed_xy[:, 1])
        r2 = tr.sample(tr.skin, uv2[:, 0], uv2[:, 1]) + LIFT
        closed = np.c_[closed_xy, r2 - tr.sample(tr.wall, uv2[:, 0], uv2[:, 1])]
        static = ~sel
        closed[static] = rest[static]
        return {"rest": rest, "raised": raised, "closed": closed, "region": region}

    # ---- the sequence -------------------------------------------------------------------------------------------
    def build(self) -> tuple[bms.Writer, dict]:
        tr, mast, T = self.trunk, self.mast, TRAM
        frames = [f for f, _ in self.FRAMES]
        n = len(frames)
        k_of = self.k_of
        key = self.KEY
        sid = lambda part: f"recon-{part}-{key}"  # noqa: E731
        self.prepare_mold()
        self.skin_poses()
        writer = bms.Writer(n)
        a = self.abd
        discard = lambda flat: tr.model(flat) + T["discard"] * [tr.ch.s, 1.0, 1.0]  # noqa: E731

        def flap_frames(flat, discard_at=None, skin=False):
            out = []
            for k, f in enumerate(frames):
                if discard_at is not None and k >= k_of[discard_at]:
                    out.append(discard(flat))
                else:
                    out.append(tr.model(self.pose_flap(flat, f, skin)))
            return out

        # the rectus of the pedicle (its frames are needed by the skins: folded at the costal margin, it lifts them)
        rc = self.r_flat[self.r_idx].mean(1)[:, 1]
        moving = rc > self.tau_cut
        mp, mi, mused = fg.compact(self.r_pos, self.r_idx, moving)
        mflat = self.r_flat[mused]
        rectus_frames = [tr.model(self.pose_rectus(mflat, f)) for f in frames]
        # skin of the abdomen round the island (the upper flap moves); the part of it that comes over the umbilicus. Once
        # closed it goes over the folded muscle: the bulge of the epigastrium of the pedicled TRAM
        ab = self.ab
        keep = np.isin(a["labels"], ["skin", "upper", "opening", "navel"])
        ab_model = {p: tr.model(ab[p]) for p in ("rest", "raised", "closed")}
        pose_ab = ["rest" if k == 0 else "raised" if k < k_of["doadora"] else "closed" for k in range(n)]
        ab_frames = []
        ab_free = smooth01(shapely.distance(self.abd_domain.exterior, shapely.points(a["pts"])) / DRAPE_EDGE) * (ab["region"] != "navel")
        # the fat of the flap by zones (its frames are needed by the skins too: the flap goes under them in the tunnel)
        zone_frames = {}
        for z, slab_ in self.slabs.items():
            discard_at = "ilha" if z == "zone-4" else "insercao" if z == "zone-3-tip" else None
            zone_frames[z] = flap_frames(np.c_[slab_["pts"], slab_["h"]], discard_at)
        in_transit = lambda k: k_of["tunel:1"] <= k <= k_of["tunel"]  # noqa: E731
        flap_tissue = lambda k: np.vstack([zone_frames[z][k] for z in ("zone-1", "zone-2", "zone-3")] + [rectus_frames[k]])  # noqa: E731
        for k, pose in enumerate(pose_ab):
            # from the elevation of the muscle on, the skin goes over it where it comes up under it (and over the flap
            # while it goes up the tunnel)
            if k >= k_of["musculo"]:
                under = flap_tissue(k) if in_transit(k) else rectus_frames[k]
                ab_frames.append(drape(tr, ab_model[pose], raster_top(tr, under), SKIN_OVER_MUSCLE, ab_free))
            else:
                ab_frames.append(ab_model[pose])
        ab_model["closed"] = ab_frames[k_of["doadora"]]
        window = a["labels"] == "opening"
        writer.add("recon_tram_abdomen_skin", sid("abdomen-skin"), "Pele do abdome", COLORS["skin"], 1.0, "skin", a["tri"][keep & ~window], ab_frames)
        writer.add("recon_tram_abdomen_window", sid("abdomen-window"), "Pele do abdome (sobre o umbigo)", COLORS["skin"], 1.0, "skin", a["tri"][window], ab_frames)
        # skin of the island of the abdomen: the inset island, the rest of the kept zones (de-epithelialised), the trimmed
        flat_rest = np.c_[a["pts"], a["h"]]
        for name, labels, discard_at, label in (
            ("island", ["island"], None, "Ilha cutânea (fica como pele)"),
            ("flap-skin", ["zone-1", "zone-2", "zone-3"], None, "Pele do retalho (desepitelizada na inserção)"),
            ("discard-skin", ["zone-4"], "ilha", "Pele da zona IV (descartada)"),
            ("tip-skin", ["zone-3-tip"], "insercao", "Pele da ponta da zona III (descartada)"),
        ):
            faces = np.isin(a["labels"], labels)
            if not faces.any():
                continue
            fp, ft, used = fg.compact(np.arange(len(a["pts"]))[:, None].astype(float), a["tri"], faces)
            writer.add(f"recon_tram_{name.replace('-', '_')}", sid(name), label, COLORS["skin"], 1.0, "skin", ft, flap_frames(flat_rest[used], discard_at, skin=name == "island"))
        # fat of the flap by zones
        for z, slab_ in self.slabs.items():
            label = {"zone-1": "Zona I (sobre o reto do pedículo)", "zone-2": "Zona II (além da linha média)", "zone-3": "Zona III (lateral ao pedículo)",
                     "zone-3-tip": "Ponta da zona III (descartada)", "zone-4": "Zona IV (descartada)"}[z]
            writer.add(f"recon_tram_{z.replace('-', '_')}", sid(z), label, ZONE_COLORS[z], 1.0, "fat", slab_["tri"], zone_frames[z])
        # the rectus of the pedicle (and what stays of it below the cut), the vessels on it
        writer.add("recon_tram_rectus", sid("rectus"), "Reto do abdome (pedículo)", COLORS["muscle"], 1.0, "muscle", mi, rectus_frames)
        sp, si, _ = fg.compact(self.r_pos, self.r_idx, ~moving)
        writer.add("recon_tram_rectus_stays", sid("rectus-stays"), "Reto do abdome (abaixo da secção)", COLORS["muscle-cut"], 1.0, "muscle", si, [sp] * n)
        # the epigastric vessels as tubes along their axes (taken from the BodyParts3D meshes): the axis goes through
        # the map of the rectus and the tube is made again at every frame, so the fold of the muscle bends them
        # without tearing their walls
        for name, label, color, tissue, radius in (("bp43_FJ1971", "Artéria epigástrica superior", COLORS["artery"], "artery", 1.3),
                                                   ("bp43_FJ3530", "Veia epigástrica superior", COLORS["vein"], "vein", 1.6)):
            vp, vi = bb.mesh(name)
            axis, _ = fg.centerline(vp, vi, 2.0, start=vp[np.argmax(vp[:, 1])])
            axis = fg.smooth_polyline(axis, 2.0)
            tf, faces = tube_frames([[self.in_rectus(tr.flat(axis), radius, f)] for f in frames], radius)
            writer.add(f"recon_tram_{name}", sid("superior-epigastric"), label, color, 1.0, tissue, faces, tf)
        for name, label, color, tissue, radius in (("bp43_FJ3511", "Artéria epigástrica inferior profunda", COLORS["artery"], "artery", 1.4),
                                                   ("bp43_FJ3512", "Veia epigástrica inferior profunda", COLORS["vein"], "vein", 1.7)):
            vp, vi = bb.mesh(name)
            axis, _ = fg.centerline(vp, vi, 2.0, start=vp[np.argmin(vp[:, 1])])
            axis = fg.smooth_polyline(axis, 2.0)
            af = tr.flat(axis)
            cut = int(np.argmax(af[:, 1] > self.tau_cut + 4.0))
            up, low = af[cut:], af[: max(cut - 1, 2)]
            tf, faces = tube_frames([[self.in_rectus(up, radius, f)] for f in frames], radius)
            writer.add(f"recon_tram_{name}_flap", sid("inferior-epigastric"), label + " (no retalho)", color, 1.0, tissue, faces, tf)
            tf, faces = tube_frames([[tr.model(low)]] * n, radius)
            writer.add(f"recon_tram_{name}_stays", sid("inferior-epigastric-stays"), label + " (ligada)", COLORS["artery-cut"] if tissue == "artery" else color, 1.0, tissue, faces, tf)
        # the ligatures: a ring round each end of the cut (on the stump and on the flap)
        # perforators of the periumbilical rows (schematic): from the deep surface of the rectus to under the skin
        perf_lines = []
        for sx in (self.rect_mid - 30.0, self.rect_mid + 12.0):
            for dy in (-14.0, -38.0, -62.0):
                xy = np.array([[sx, self.navel[1] + dy]])
                hb = self.rect_deep(xy)[0] + 2.0
                ht = tr.skin_height(xy[:, 0], xy[:, 1])[0] - 6.0
                perf_lines.append(np.c_[np.repeat(xy, 12, 0), np.linspace(hb, ht, 12)])
        perf = []
        for f in frames:
            perf.append([tr.model(self.pose_flap(line, f)) for line in perf_lines])
        tf, faces = tube_frames(perf, 0.9)
        writer.add("recon_tram_perforators", sid("perforators"), "Perfurantes periumbilicais (esquema)", COLORS["artery"], 1.0, "artery", faces, tf)
        # anterior sheath of the rectus (schematic): the strip round the perforators goes with the flap; the rest stays,
        # is opened over the muscle and closed at the end
        self.add_sheath(writer, frames, sid)
        self.add_other_sheath(writer, n, sid)
        # static context of the abdominal wall
        for name, part, label, tissue in (
            ("za_Rectus_abdominis_muscler", "contra-rectus", "Reto do abdome do outro lado", "muscle"),
            ("za_Linea_alba", "linea-alba", "Linha alba", "fascia"),
            ("za_Pyramidalis_musclel", "pyramidalis", "Piramidais", "muscle"),
            ("za_Pyramidalis_muscler", "pyramidalis", "Piramidais", "muscle"),
            ("bp43_FJ1452M", "external-oblique", "Oblíquo externo", "muscle"),
            ("mirror_bp43_FJ1452M", "external-oblique", "Oblíquo externo do outro lado", "muscle"),
            ("bp43_FJ7211", "inguinal", "Ligamento inguinal", "ligament"),
            ("bp43_FJ7307", "inguinal", "Ligamento inguinal", "ligament"),
            ("bp43_FJ3466", "iliac", "Artéria ilíaca externa", "artery"),
            ("bp43_FJ3484", "iliac", "Veia ilíaca externa", "vein"),
            ("bp43_FJ3604", "contra-epigastric", "Epigástricas do outro lado", "artery"),
            ("bp43_FJ3605", "contra-epigastric", "Epigástricas do outro lado", "vein"),
            ("bp43_FJ1936", "contra-epigastric", "Epigástricas do outro lado", "artery"),
            ("bp43_FJ3615", "contra-epigastric", "Epigástricas do outro lado", "vein"),
        ):
            vp, vi = bb.mesh(name)
            if name in OBLIQUES:
                # the mesh of the external oblique (BodyParts3D) goes on over the rectus as its aponeurosis, which is the
                # anterior sheath: drawn by the sheath, cut here at the semilunar line, so it is not taken for muscle in
                # the bed of the rectus once the sheath is opened
                qc = tr.chart(vp)
                vp, vi = fg.clip(vp, vi, OBLIQUES[name] * tr.sigma_of(qc[:, 0], qc[:, 1]) - TRAM["zoneBorder"] - 2.0)
            if tissue in ("muscle", "bone") and len(vi) > 5000:
                vp, vi = fg.decimate(vp, vi, 5000)
            color = {"muscle": COLORS["muscle"], "fascia": "#e5e7eb", "bone": "#e8e2d0", "ligament": "#f1e6c8", "artery": COLORS["artery"], "vein": COLORS["vein"]}[tissue]
            writer.add(f"recon_tram_{name}", sid(part), label, color, 1.0, tissue, vi, [vp] * n)
        # skin of the breast (the flaps of the mastectomy): on the bed until the flap comes, over it, then the envelope
        sk = self.breast_pose
        mkeep = mast.labels != "specimen"
        bed, envelope = tr.model(sk["bed"]), tr.model(sk["rest"])
        free = mast.free_skin()
        fat_meshes = [m for m in writer.meshes if m["structure"] in (sid("zone-1"), sid("zone-2"), sid("zone-3"))]
        breast = []
        for k, f in enumerate(frames):
            if k < k_of["tunel:1"]:
                breast.append(bed)
            elif in_transit(k):
                top = raster_top(tr, np.vstack([m["full"][k] for m in fat_meshes] + [rectus_frames[k]]))
                breast.append(drape(tr, bed, top, FLAP_MM, free))
            else:
                # the envelope, over the muscle where it comes in at the lower border
                breast.append(drape(tr, envelope, raster_top(tr, rectus_frames[k]), SKIN_OVER_MUSCLE, free))
        writer.add("recon_tram_breast_skin", sid("skin"), "Pele da mama (retalhos da mastectomia)", COLORS["skin"], 1.0, "skin", mast.tri[mkeep], breast)
        self.add_markings(writer, n, sid, ab_model)
        points = self.anchors(writer)
        values = self.measures(writer)
        inset = next(m for m in writer.meshes if m["name"] == "recon_tram_island")["full"][k_of["insercao"]]
        start, end = np.array(points["zone-1"]) / MM, inset[int(np.argmin(np.linalg.norm(inset - inset.mean(0), axis=1)))]
        arrows = [{"frame": k_of["tunel:1"], "from": r3(start * MM), "to": r3(end * MM), "color": "#7c3aed"}]
        info = {"frames": [{"id": f, "label": label} for f, label in self.FRAMES], "points": points, "measures": values, "arrows": arrows}
        return writer, info

    def over_oblique(self, name: str):
        """Puts points of the plane on the anterior sheath of a side: just over the aponeurosis of the external oblique,
        which the mesh of the muscle (BodyParts3D) carries over the rectus and which makes the sheath there. That mesh ends
        6 to 12 mm in front of the linea alba: the last 14 mm come down to it, over the edge of the rectus."""
        from scipy.ndimage import gaussian_filter, maximum_filter

        tr = self.trunk

        top = raster_top(tr, bb.mesh(name)[0], dilate=1)
        need = np.maximum(np.where(np.isfinite(top), top - tr.wall + 0.7, 0.8), 0.8)
        need = np.maximum(gaussian_filter(maximum_filter(need, size=5), 1.0), need)
        # (the wall of the chart is smooth and has the obliques in it: beside the midline it passes in front of these)
        middle = ("za_Rectus_abdominis_musclel", "za_Rectus_abdominis_muscler", "za_Linea_alba")
        top = raster_top(tr, np.vstack([bb.sample_surface(*bb.mesh(k), 1.0) for k in middle]), dilate=1)
        under = bb.fill_nan(np.where(np.isfinite(top), top, np.nan)) - tr.wall + 0.7
        need = under + (np.maximum(need, under) - under) * smooth01((np.abs(tr.sigma) - ALBA) / 14.0)
        need = smooth_over(need + 40.0, spread=0) - 40.0

        def lift(q: np.ndarray) -> np.ndarray:
            q = q.copy()
            uv = tr.uv(q[:, 0], q[:, 1])
            q[:, 2] = tr.sample(need, uv[:, 0], uv[:, 1])
            return q

        return lift

    def add_other_sheath(self, writer, n: int, sid) -> None:
        """The anterior sheath of the other side, which the operation leaves whole: from the edge of the linea alba (2.5 mm
        over it) to the semilunar line, as high and as low as the aponeurosis of that external oblique goes."""
        tr = self.trunk
        name = next(k for k, side in OBLIQUES.items() if side < 0)
        q = tr.flat(bb.mesh(name)[0])
        across = np.linspace(-TRAM["zoneBorder"] - 4.0, 3.0 - ALBA, 25)
        ends = np.array([(near[:, 1].min(), near[:, 1].max()) for near in (q[np.abs(q[:, 0] - min(x, -ALBA - 6.0)) < 4.0] for x in across)])
        low, high = np.array([np.convolve(np.pad(e, 2, mode="edge"), np.ones(5) / 5.0, mode="valid") for e in ends.T]) + np.array([[2.0], [-2.0]])
        alba = tr.flat(bb.sample_surface(*bb.mesh("za_Linea_alba"), 1.0))
        up = np.arange(alba[:, 1].min() + 6.0, alba[:, 1].max() - 5.0, 8.0)
        edge = np.convolve(np.pad([alba[np.abs(alba[:, 1] - y) < 6.0][:, 0].min() for y in up], 1, mode="edge"), np.ones(3) / 3.0, mode="valid")
        medial = np.linspace(low[-1], high[-1], 60)[1:-1]
        medial = np.c_[np.interp(medial, up, np.minimum(edge + 2.5, -2.0)), medial]
        pts, tri = fg.chart_mesh(Polygon(np.r_[np.c_[across, low], medial, np.c_[across, high][::-1]]), [], 5.0)
        flat = self.over_oblique(name)(np.c_[pts, np.zeros(len(pts))])
        writer.add("recon_tram_other_sheath", sid("contra-sheath"), "Bainha anterior do reto do outro lado", COLORS["sheath"], 1.0, "fascia", tri, [tr.model(flat)] * n)

    def add_sheath(self, writer, frames, sid) -> None:
        tr = self.trunk
        n = len(frames)
        k_of = self.k_of
        x0, x1 = ALBA - 3.0, TRAM["zoneBorder"] + 4.0
        sheet = Polygon([(x0, self.pivot[1]), (x1, self.pivot[1]), (x1, self.tau_cut - 4.0), (x0, self.tau_cut - 4.0)])
        # the strip is a spindle: its edges come together in one line; above it the sheath is cut up to the costal margin
        slit, half, taper = self.rect_mid - 2.0, 32.0, 34.0
        top, low = self.top + 4.0, self.bottom - 2.0
        edge = lambda y: half * np.minimum(smooth01((top - y) / taper), smooth01((y - low) / taper))  # noqa: E731
        ys = np.linspace(low, top, 60)
        strip = Polygon(np.r_[np.c_[slit - edge(ys), ys], np.c_[slit + edge(ys), ys][-2:0:-1]])
        cut = LineString([(slit, self.pivot[1] - 4.0), (slit, top)])
        pts, tri = fg.chart_mesh(sheet, [strip.exterior, cut], 4.0)
        labels = fg.label_faces(pts, tri, [("strip", strip), ("sheet", None)])
        lift = self.over_oblique("bp43_FJ1452M")
        h = 0.8
        flat = lift(np.c_[pts, np.full(len(pts), h)])
        # the strip with the flap
        sp, st, used = fg.compact(np.arange(len(pts))[:, None].astype(float), tri, labels == "strip")
        writer.add("recon_tram_sheath_strip", sid("sheath-strip"), "Faixa da bainha anterior (vai com o retalho)", COLORS["sheath"], 1.0, "fascia",
                   st, [tr.model(self.pose_flap(flat[used], f)) for f in frames])
        # the rest: two leaves along the cut (each has its own vertices there), drawn aside off the bed of the muscle, and
        # sutured at the end but for the way the folded muscle comes out, under the costal margin
        rp, rt, rused = fg.compact(np.arange(len(pts))[:, None].astype(float), tri, labels == "sheet")
        r = flat[rused]
        on_cut = (np.abs(r[:, 0] - slit) < fg.NODE) & (r[:, 1] < self.pivot[1] - 4.5) & (r[:, 1] > top - fg.NODE)
        twin = np.arange(len(r))
        twin[on_cut] = len(r) + np.arange(int(on_cut.sum()))
        right = r[rt].mean(1)[:, 0] > slit
        rt[right] = twin[rt[right]]
        lateral = np.r_[r[:, 0] > slit, np.ones(int(on_cut.sum()), bool)]
        r = np.vstack([r, r[on_cut]])
        inner = edge(r[:, 1])  # half the gap at each height with the strip taken
        open_ = np.maximum(inner, (half + 2.0) * smooth01((self.pivot[1] - 6.0 - r[:, 1]) / 20.0) * smooth01((r[:, 1] - (top - 70.0)) / 36.0))
        fold = float(self.loop("resultado")[:, 1].min())  # the lowest point of the muscle where it turns
        sutured = open_ * smooth01((r[:, 1] - (fold - 34.0)) / 26.0)

        def leaves(gap: np.ndarray) -> np.ndarray:
            q = r.copy()
            q[:, 0] = np.where(lateral, x1 - (x1 - r[:, 0]) * (x1 - slit - gap) / (x1 - slit - inner), x0 + (r[:, 0] - x0) * (slit - gap - x0) / (slit - inner - x0))
            return lift(q)

        opened, closed = leaves(open_), leaves(sutured)
        poses = [r if k < k_of["bainha"] else opened if k < k_of["doadora"] else closed for k in range(n)]
        writer.add("recon_tram_sheath", sid("sheath"), "Bainha anterior do reto", COLORS["sheath"], 1.0, "fascia", rt, [tr.model(p) for p in poses])
        # the bed of the muscle: the posterior sheath down to the arcuate line (a third of the way from the umbilicus to
        # the pubis), below it only the transversalis fascia; just under the deep surface of the rectus
        self.arcuate = self.navel[1] - (self.navel[1] - self.pubis[1]) / 3.0
        floor = largest(self.rect_region.buffer(8.0).buffer(-12.0).buffer(8.0).simplify(1.0).intersection(box(-50.0, self.tau_cut - 4.0, 200.0, self.pivot[1])))
        arcuate = LineString([(-60.0, self.arcuate), (220.0, self.arcuate)])
        fp_, ft_ = fg.chart_mesh(floor, [arcuate], 4.0)
        fl = fg.label_faces(fp_, ft_, [("posterior", box(-60.0, self.arcuate, 220.0, 100.0)), ("transversalis", None)])
        fh = np.c_[fp_, self.bed_at(fp_) - 0.8]
        for part, label, color in (("posterior", "Bainha posterior do reto (leito do músculo)", COLORS["sheath"]),
                                   ("transversalis", "Fáscia transversal (abaixo da linha arqueada)", "#e7d9bf")):
            pp, pt, used = fg.compact(fh, ft_, fl == part)
            writer.add(f"recon_tram_{part}_sheath" if part == "posterior" else "recon_tram_transversalis", sid("posterior-sheath" if part == "posterior" else "transversalis"),
                       label, color, 1.0, "fascia", pt, [tr.model(pp)] * n)
        # the sheath sutured (or a mesh): a line where its edges meet
        line = lift(np.c_[np.full(40, slit), np.linspace(fold - 34.0, low, 40), np.zeros(40)])
        line[:, 2] += 0.6
        tf, faces = tube_frames([[tr.model(line)]] * n, 0.8)
        writer.add("recon_tram_sheath_suture", sid("sheath-suture"), "Sutura da bainha anterior", COLORS["suture"], 1.0, "marking", faces, tf)

    def add_markings(self, writer, n, sid, ab_model) -> None:
        tr, mast = self.trunk, self.mast
        rest_r = lambda u, v: tr.sample(tr.skin, u, v)  # noqa: E731
        lens = surface_line(tr, np.array(self.lens.exterior.coords), rest_r)
        navel = surface_line(tr, np.array(self.navel_disc.exterior.coords), rest_r)
        tf, faces = tube_frames([[lens, navel]] * n, 0.75)
        writer.add("recon_tram_marking", sid("marking"), "Ilha do abdome e umbigo (marcação)", COLORS["marking"], 1.0, "marking", faces, tf)
        tf, faces = tube_frames([[lens, navel]] * n, 0.55)
        writer.add("recon_tram_incision", sid("incision"), "Incisões", COLORS["incision"], 1.0, "marking", faces, tf)
        zone_lines = []
        for x in (0.0, -TRAM["zoneBorder"], TRAM["zoneBorder"]):
            cut = self.lens.intersection(LineString([(x, -600), (x, 200)]))
            if cut.length > 1:
                zone_lines += bms.dashes(surface_line(tr, np.array(cut.coords), rest_r, step=1.0), on=5.0, off=3.0)
        island = surface_line(tr, np.array(self.island.exterior.coords), rest_r, lift=0.8)
        tf, faces = tube_frames([zone_lines + bms.dashes(island, on=4.0, off=2.5)] * n, 0.6)
        writer.add("recon_tram_zones", sid("zones"), "Zonas de Hartrampf e ilha da inserção", COLORS["limit"], 1.0, "marking", faces, tf)
        # the epigastric tunnel: from the island up over the costal margin to the lower medial corner of the pocket
        lower_medial = np.array(mast.limits.exterior.coords)
        target = lower_medial[np.argmin(lower_medial[:, 1] + 0.3 * lower_medial[:, 0])]
        path = np.array([[self.rect_mid - 20.0, self.top + 4.0], [self.pivot[0] + 10.0, -70.0], target])
        dense = np.array([LineString(path).interpolate(t, normalized=True).coords[0] for t in np.linspace(0, 1, 50)])
        tunnel = bms.dashes(surface_line(tr, fg.smooth_polyline(dense, 3.0), rest_r, step=1.0, lift=1.0), on=5.0, off=3.0)
        tf, faces = tube_frames([tunnel] * n, 0.7)
        writer.add("recon_tram_tunnel", sid("tunnel"), "Túnel epigástrico", "#7c3aed", 1.0, "marking", faces, tf)
        self.tunnel_line = tunnel
        # scars: the lower abdomen and round the umbilicus, round the island on the breast
        closed_r = lambda u, v: tr.sample(tr.skin, u, v) + LIFT  # noqa: E731
        sa = self.half_width
        sig = np.linspace(-sa + 2, sa - 2, 140)
        low = np.c_[sig, self.tip - (self.tip - self.bottom) * (1 - (sig / sa) ** 2) ** 0.55]
        abd_scar = surface_line(tr, low, closed_r, step=1.5, lift=0.5)
        navel_scar = surface_line(tr, np.array(self.navel_disc.exterior.coords), closed_r, step=1.0, lift=0.5)
        defect = surface_line(tr, np.array(mast.ellipse.exterior.coords), closed_r, step=1.5, lift=0.5)
        tf, faces = tube_frames([[abd_scar, navel_scar]] * n, 0.9)
        writer.add("recon_tram_scar", sid("scar"), "Cicatrizes do abdome", COLORS["scar"], 1.0, "marking", faces, tf)
        tf, faces = tube_frames([[defect]] * n, 0.8)
        writer.add("recon_tram_island_scar", sid("island-scar"), "Cicatriz em volta da ilha", COLORS["scar"], 1.0, "marking", faces, tf)
        self.scar_lines = (abd_scar, navel_scar, defect)

    def anchors(self, writer) -> dict:
        """Where the labels and the cameras of the steps are (model units): labels on what moves as the first frame has it (rides)."""
        tr, k = self.trunk, self.k_of
        mesh = {m["structure"].replace(f"-{self.KEY}", "").replace("recon-", ""): m for m in writer.meshes}

        def centre_of(part, frame):
            p = mesh[part]["full"][k[frame]]
            return p[int(np.argmin(np.linalg.norm(p - p.mean(0), axis=1)))]

        def on_skin(xy):
            return tr.model(np.c_[[xy], [tr.skin_height([xy[0]], [xy[1]])[0] + 0.5]])[0]

        def outermost(part, frame, xy, reach=10.0):
            """The outermost point of a part near a point of the plane at a frame."""
            p = mesh[part]["full"][k[frame]]
            flat = tr.flat(p)
            away = np.linalg.norm(flat[:, :2] - xy, axis=1)
            return p[int(np.argmax(np.where(away < max(reach, away.min() + 1.0), flat[:, 2], -np.inf)))]

        on = lambda part, frame, target=None: rides(mesh[part], k[frame], centre_of(part, frame) if target is None else target)  # noqa: E731
        turn = self.loop("tunel")
        curve = outermost("rectus", "tunel", turn[int(np.argmin(turn[:, 1]))])
        abd_scar, navel_scar, defect = self.scar_lines
        across, middle = TRAM["zoneBorder"], (self.top + self.bottom) / 2
        out = {
            # cameras: the island on the abdomen, the defect of the breast, the rectus lifted, its curve at the costal margin
            "centre": on_skin(np.array([0.0, middle])),
            "front-centre": defect.mean(0),
            "camera-musculo": centre_of("rectus", "musculo"),
            "camera-tunel": curve,
            "navel": on_skin(self.navel),
            "zone-1": on_skin(np.array([across / 2, middle])),
            "zone-2": on_skin(np.array([-across / 2, middle])),
            "zone-3": on_skin(np.array([across + 18.0, middle + 6])),
            "zone-4": on_skin(np.array([-across - 25.0, middle + 6])),
            "island-front": on("island", "insercao"),
            "discard": on("zone-4", "ilha"),
            "pivot": on("superior-epigastric", "musculo", tr.model(np.c_[[self.pivot], [0.0]])[0]),
            "rectus": on("rectus", "musculo"),
            "carrier": on("rectus", "tunel", curve),
            "flap-front": on("zone-1", "tunel", outermost("zone-1", "tunel", self.mast.centre)),
            # (the skin of the island lies over the middle of the breast)
            "flap-inset": on("zone-1", "insercao", outermost("zone-1", "insercao", self.mast.centre + np.array([0.0, 52.0]))),
            "perforators": on("perforators", "bainha"),
            "diea-cut": centre_of("inferior-epigastric-stays", "bainha"),
            "sheath": on("sheath", "bainha"),
            "sheath-suture": centre_of("sheath-suture", "doadora"),
            "posterior-sheath": self.bare_bed(mesh["rectus"]["full"][k["musculo"]]),
            # the bed left by the muscle, above and below the arcuate line
            "bed": on("posterior-sheath", "tunel", self.on_bed(self.arcuate + 40.0)),
            "bed-below": on("transversalis", "tunel", self.on_bed((self.arcuate + self.bottom) / 2)),
            "tunnel": self.tunnel_line[len(self.tunnel_line) // 2][0],
            "abdominal-scar": abd_scar[len(abd_scar) // 2],
            "navel-scar": navel_scar[0],
            "front-scar": defect[len(defect) // 3],
            # the skin raised above the island, on the side opposite to the tunnel
            "upper-flap": on("abdomen-skin", "incisao", on_skin(np.array([-60.0, self.top + 55.0]))),
        }
        return {name: r3(np.asarray(v) * MM) for name, v in out.items()}

    def on_bed(self, tau: float) -> np.ndarray:
        """The middle of the bed of the rectus at a height of the plane."""
        at = np.array([[self.rect_mid, tau]])
        return self.trunk.model(np.c_[at, [self.rect_deep(at)[0] - 0.5]])[0]

    def bare_bed(self, rectus: np.ndarray) -> np.ndarray:
        """The point of the bed of the rectus (above the strip of the sheath) farthest from the muscle as it is posed:
        where the posterior sheath is bare."""
        from scipy.spatial import cKDTree

        tr = self.trunk
        q = tr.chart(rectus)
        foot = np.c_[tr.sigma_of(q[:, 0], q[:, 1]), q[:, 1]]
        gx, gy = np.meshgrid(np.arange(self.rect_mid - 28.0, self.rect_mid + 25.0, 3.0), np.arange(self.top + 4.0, self.pivot[1] - 20.0, 3.0))
        cand = np.c_[gx.ravel(), gy.ravel()]
        best = cand[int(np.argmax(cKDTree(foot).query(cand)[0]))]
        return tr.model(np.c_[[best], [self.rect_deep(best[None])[0] - 0.5]])[0]

    def measures(self, writer) -> dict:
        tr = self.trunk
        vols = {}
        for z, slab_ in self.slabs.items():
            vols[z] = round(slab_volume(tr.model(np.c_[slab_["pts"], slab_["h"]]), slab_["tri"]))
        sa = self.half_width
        mid = np.c_[np.zeros(60), np.linspace(self.top, self.bottom, 60)]
        across = np.c_[np.linspace(-sa, sa, 200), np.full(200, self.tip)]
        def skin_len(xy):
            p = tr.model(np.c_[xy, tr.skin_height(xy[:, 0], xy[:, 1])])
            return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())
        kept = sum(v for z, v in vols.items() if z in ("zone-1", "zone-2", "zone-3"))
        return {
            "lensWidthMm": round(skin_len(across)), "lensHeightMm": round(skin_len(mid)), "flapMl": int(sum(vols.values())), "keptMl": int(kept),
            "discardMl": int(sum(vols.values()) - kept), **{f"{z}Ml": v for z, v in vols.items()},
            "carrierMm": round(self.carrier_len), "rotationDeg": 180, "fatMm": round(float(tr.skin_height([self.navel[0]], [self.navel[1] - 30])[0])),
            "advancementMm": round(skin_len(mid)), "closureFlips": int(self.closure_flips),
            "islandLengthMm": round(2 * self.mast.skin_axes()[0]), "islandWidthMm": round(2 * self.mast.skin_axes()[1]),
        }


SPECIMEN_MESHES = [
    ("hra_VH_F_fat_L", "Corpo adiposo da mama (peça)", COLORS["fat"], "fat", 7000),
    ("hra_VH_F_mammary_lobes_L", "Lobos mamários (peça)", COLORS["gland"], "gland", 7000),
    ("hra_VH_F_main_lactiferous_ducts_L", "Ductos lactíferos (peça)", COLORS["duct"], "duct", 3000),
    ("hra_VH_F_main_lactiferous_sinuses_L", "Seios lactíferos (peça)", COLORS["duct"], "duct", 1200),
    ("hra_VH_F_suspensory_ligaments_L", "Ligamentos de Cooper (peça)", COLORS["ligament"], "ligament", 4000),
    # the areola is painted on the skin of the ellipse, as on the breast (nipple_areola.py)
    ("hra_VH_F_nipple_L", "Mamilo (peça)", COLORS["nac"], "nipple", 2000),
]


def r3(p) -> list[float]:
    return [round(float(x), 4) for x in np.asarray(p).ravel()[:3]]


# --------------------------------------------------------------------------------------------------
# review renders
# --------------------------------------------------------------------------------------------------
def review(writer: bms.Writer, key: str, out: Path, views: list[tuple[float, float]], centre, half: float = 170.0, skin_alpha: float = 0.35) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from pilot_mammaplasty import splat

    out.mkdir(parents=True, exist_ok=True)
    trunk_pos, trunk_idx = bb.mesh(bb.SKIN)
    rgb = lambda h: tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))  # noqa: E731
    rows = []
    for k in range(writer.count):
        layers = [(trunk_pos, trunk_idx, rgb(COLORS["skin"]), skin_alpha)]
        for m in writer.meshes:
            alpha = skin_alpha if m["tissue"] == "skin" else 1.0
            layers.append((m["full"][k], m["faces"], rgb(m["color"]), alpha))
        rows.append(np.hstack([splat(layers, yaw, pitch, centre, half=half, size=300, spacing=0.9) for yaw, pitch in views]))
    plt.imsave(out / f"recon-{key}.png", np.vstack(rows))


# --------------------------------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------------------------------
GROUP = "Reconstrução mamária"
# label of every structure of the sequences, by part (structure ids are recon-<part>-<key>)
PART_LABELS = {
    "skin": "Pele da mama (retalhos da mastectomia)", "flap-fat": "Subcutâneo dos retalhos da mastectomia", "specimen-skin": "Pele da elipse com o complexo areolopapilar",
    "specimen": "Peça da mastectomia (mama e fáscia peitoral)", "fascia": "Fáscia peitoral (fora da dissecção)", "marking": "Marcação",
    "limits": "Limites da dissecção", "incision": "Incisão", "scar": "Cicatrizes",
}


LD_LABELS = {
    "skin": "Pele da mama (retalhos da mastectomia)", "back-skin": "Pele do dorso", "island": "Ilha cutânea do grande dorsal",
    "island-fat": "Gordura da ilha", "perforators": "Perfurantes musculocutâneas", "muscle": "Grande dorsal (retalho)", "remnant": "Grande dorsal (parte que fica)",
    "implant": "Implante", "artery": "Artéria toracodorsal e ramos", "vein": "Veias toracodorsais", "nerve": "Nervo toracodorsal",
    "nerve-cut": "Nervo toracodorsal seccionado", "serratus": "Ramo do serrátil", "serratus-cut": "Ramo do serrátil ligado",
    "marking": "Ilha cutânea (marcação)", "incision": "Incisão da ilha", "limits": "Borda anterior e secção do músculo",
    "tunnel": "Túnel axilar", "scar": "Cicatriz do dorso", "island-scar": "Cicatriz em volta da ilha",
}


TRAM_LABELS = {
    "skin": "Pele da mama (retalhos da mastectomia)", "abdomen-skin": "Pele do abdome", "abdomen-window": "Pele do abdome sobre o umbigo",
    "island": "Ilha cutânea do TRAM", "flap-skin": "Pele do retalho (desepitelizada)", "discard-skin": "Pele da zona IV (descartada)",
    "tip-skin": "Pele da ponta da zona III", "zone-1": "Zona I", "zone-2": "Zona II", "zone-3": "Zona III", "zone-3-tip": "Ponta da zona III",
    "zone-4": "Zona IV", "rectus": "Reto do abdome (pedículo)", "rectus-stays": "Reto do abdome abaixo da secção",
    "superior-epigastric": "Vasos epigástricos superiores", "inferior-epigastric": "Vasos epigástricos inferiores (no retalho)",
    "inferior-epigastric-stays": "Vasos epigástricos inferiores (ligados)", "perforators": "Perfurantes periumbilicais",
    "sheath": "Bainha anterior do reto", "sheath-strip": "Faixa da bainha (com o retalho)", "sheath-suture": "Sutura da bainha",
    "posterior-sheath": "Bainha posterior do reto", "transversalis": "Fáscia transversal (abaixo da linha arqueada)",
    "contra-rectus": "Reto do abdome do outro lado", "contra-sheath": "Bainha anterior do reto do outro lado", "linea-alba": "Linha alba", "pyramidalis": "Piramidais", "external-oblique": "Oblíquos externos",
    "inguinal": "Ligamentos inguinais", "iliac": "Vasos ilíacos externos",
    "contra-epigastric": "Epigástricas do outro lado", "marking": "Marcação", "incision": "Incisões", "zones": "Zonas e ilha da inserção",
    "tunnel": "Túnel epigástrico", "scar": "Cicatrizes do abdome", "island-scar": "Cicatriz em volta da ilha",
}


def write_sequences(results: list[dict]) -> None:
    """Writes the binaries of the sequences built and merges them into src/data/reconstructionSteps.json (the
    sequences not built this time are kept as they were)."""
    old = json.loads(OUT_JSON.read_text()) if OUT_JSON.exists() else {"techniques": {}, "structures": {}, "meshes": []}
    techniques, structures, meshes = dict(old["techniques"]), dict(old["structures"]), list(old["meshes"])
    for res in results:
        key, writer, info = res["key"], res["writer"], res["info"]
        out_bin = Path(str(OUT_BIN).format(key=key))
        records, box = writer.write(out_bin)
        digest = hashlib.sha1(out_bin.read_bytes()).hexdigest()[:10]
        techniques[key] = {
            "technique": key, "case": "repouso", "bin": f"models/hybrid/{out_bin.name}?v={digest}", **box,
            "frames": info["frames"], "points": info["points"], "measures": info["measures"], "arrows": info["arrows"],
            "holes": res["holes"], "replaces": res["replaces"], "meshes": records,
        }
        structures = {k: v for k, v in structures.items() if not k.endswith(f"-{key}")}
        meshes = [m for m in meshes if not m["structure"].endswith(f"-{key}")]
        labels = res.get("labels", {})
        for mesh in writer.meshes:
            part = mesh["structure"][len("recon-"): -len(key) - 1]
            structures.setdefault(mesh["structure"], {"label": labels.get(part, PART_LABELS.get(part, mesh["label"])), "group": GROUP, "visible": False,
                                                      "labelAnchor": r3(mesh["full"][0].mean(0) * MM), "meshNames": []})["meshNames"].append(mesh["name"])
            meshes.append({"name": mesh["name"], "structure": mesh["structure"], "tissue": mesh["tissue"], "source": SOURCE, "sourceName": mesh["label"],
                           "license": LICENSE, "triangles": int(len(mesh["faces"])), "color": mesh["color"], "opacity": mesh["opacity"]})
        print(f"   {key}: {box['byteLength'] / 1e3:.0f} kB, {len(writer.meshes)} meshes")
    order = [k for k in ("mastectomia", "grande-dorsal", "tram") if k in techniques]
    first_hole = techniques[order[0]]["holes"][0]["outline"]
    out = {"version": 1, "source": SOURCE, "hole": first_hole, "techniques": {k: techniques[k] for k in order}, "structures": structures, "meshes": meshes}
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"wrote {OUT_JSON.relative_to(bb.ROOT)} ({OUT_JSON.stat().st_size / 1e3:.0f} kB)")


def main() -> None:
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    figures = Path(sys.argv[sys.argv.index("--figures") + 1]) if "--figures" in sys.argv else None
    s = Setup()
    results = []
    mast = Mastectomy(s)
    if only in (None, "mastectomia"):
        writer, info = mast.build()
        print(f"mastectomy: skin {len(mast.pts)} vertices, closure flips {mast.closure_flips}; {info['measures']}")
        if figures is not None:
            review(writer, "mastectomia", figures, [(0, 0), (40, -10)], tuple(s.trunk.ch.to_model(np.array([[110.0, 10.0, 150.0]]))[0]))
        results.append({"key": "mastectomia", "writer": writer, "info": info,
                        "holes": [{"outline": fg.opening(mast.domain, s.uv), "depth": True}],
                        "replaces": {"structures": ["pectoral-fascia"], "meshes": []}})
    if only in (None, "grande-dorsal"):
        ld = Latissimus(s, mast)
        writer, info = ld.build()
        print(f"latissimus: back skin {len(ld.back['pts'])} vertices, closure flips {ld.back_flips}; {info['measures']}")
        if figures is not None:
            review(writer, "grande-dorsal", figures, [(0, 0), (150, 0), (95, 0)], tuple(s.trunk.ch.to_model(np.array([[200.0, -20.0, 150.0]]))[0]), half=230.0)
        results.append({"key": "grande-dorsal", "writer": writer, "info": info,
                        "holes": [{"outline": fg.opening(mast.domain, s.uv), "depth": True}, {"outline": fg.opening(ld.back_domain, s.uv), "depth": False}],
                        "replaces": {"structures": ["latissimus-dorsi", "thoracodorsal-vessels", "thoracodorsal-nerve", "pectoral-fascia"], "meshes": []},
                        "labels": LD_LABELS})
    if only in (None, "tram"):
        tram = Tram(s, mast)
        writer, info = tram.build()
        print(f"tram: abdomen skin {len(tram.abd['pts'])} vertices, closure flips {tram.closure_flips}; {info['measures']}")
        if figures is not None:
            review(writer, "tram", figures, [(0, 0), (60, 0), (90, 0)], tuple(s.trunk.ch.to_model(np.array([[60.0, -150.0, 150.0]]))[0]), half=260.0)
        results.append({"key": "tram", "writer": writer, "info": info,
                        "holes": [{"outline": fg.opening(mast.domain, s.uv), "depth": True}, {"outline": fg.opening(tram.abd_domain, s.uv), "depth": False}],
                        "replaces": {"structures": ["pectoral-fascia", "external-oblique", "rectus-abdominis", "abdominal-fascia", "epigastric-vessels"],
                                     "meshes": ["bp43_FJ1971", "bp43_FJ3530", "mirror_bp43_FJ1452M"]},
                        "labels": TRAM_LABELS})
    write_sequences(results)


if __name__ == "__main__":
    main()
