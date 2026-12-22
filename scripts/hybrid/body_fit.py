#!/usr/bin/env python3
"""Fit of the deep anatomy to the donor of the skin (docs/plano-revisao-modelos.md, 2.1 to 2.3).

The skin and the breasts are those of a woman (HRA, Visible Human Female); the skeleton, muscles, vessels and nerves are
those of a man (BodyParts3D, with the pieces of Z-Anatomy placed on it). Registered rigidly, his pelvis came out of her
back, his scapulae lay 45 mm deep and her breast sank 25 mm into his chest. Here the deep anatomy takes the shape of her
body: one smooth, invertible displacement of space, the same for every tissue, so vessels, nerves, muscles and bones
keep their relations.

1. Trunk (`BodyFit.trunk`): a radial basis interpolation (biharmonic in 3D, smoothed) of control displacements:
   * `env`: the outer surface of the deep anatomy goes to the depth a woman of this build has at each height and
     direction (DEPTH: 8 to 20 mm on the back, 14 to 30 on the flanks, 22 to 50 on the abdomen);
   * `breast`: the chest wall goes back until the donor's own breast rests on it with at most BREAST_SQUEEZE mm of
     compression;
   * `pelvis`: one affine map of hip bones and sacrum (wider, deeper and tilted, the sex difference of the bony pelvis),
     solved for the depth of the spines, the crest, the sacrum and the pubis;
   * `spine`: each vertebra follows the median furrow of the back at its height (depth of the spinous process);
   * `shoulder`: glenohumeral centre, acromion, clavicle, spine, medial border and inferior angle of the scapula.
2. Arm (`BodyFit.arm`): the donor lies with the arms some 20 degrees away from the trunk. The humerus and the forearm
   are carried from joint centre to joint centre (shoulder, elbow, wrist) by two affine maps blended at the elbow. The
   share of this map at every vertex is the weight of the humerus in the arm poses (build_poses.compute_weights), so
   the muscles and vessels that cross the axilla follow the same field as when the arm moves in the app.
3. Bones that must not bend: the vertebrae take the closest similarity of the field; the pelvis takes the affine map.
Local corrections and the least depth under the skin come after it (body_local.py).

`python3 scripts/hybrid/body_fit.py` solves the controls and writes scripts/hybrid/body-fit.json (committed, so the
model builds the same everywhere); build_hybrid_model.py only evaluates it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy.interpolate import RBFInterpolator, RegularGridInterpolator
from scipy.ndimage import gaussian_filter
from scipy.optimize import least_squares

sys.path.insert(0, str(Path(__file__).parent))
from meshio_utils import apply, sample_surface, similarity_umeyama  # noqa: E402
from surface import Surface, slice_segments  # noqa: E402

FIT_JSON = Path(__file__).parent / "body-fit.json"

# Depth of the outer surface of the deep anatomy (muscle, fascia, bone) under the skin, mm. Rows: height; columns: angle
# around the axis (0, AXIS_Y): -90 posterior midline, 0 lateral, 90 anterior midline.
DEPTH_ANGLES = (-90, -70, -50, -30, 0, 30, 50, 70, 90)
DEPTH = {
    1470: (13, 12, 12, 12, 12, 12, 12, 12, 12),
    1400: (13, 12, 11, 11, 10, 8, 7, 7, 9),
    1350: (13, 13, 12, 10, 9, 9, 7, 6, 8),
    1310: (12, 13, 16, 10, 8, 8, 7, 6, 8),
    1290: (12, 13, 16, 9, 9, 9, 8, 7, 9),
    1250: (13, 13, 16, 10, 14, 12, 13, 12, 14),
    1210: (12, 13, 16, 15, 14, 14, 18, 18, 19),
    1170: (12, 14, 16, 16, 14, 14, 24, 24, 23),
    1130: (13, 14, 16, 15, 14, 14, 20, 25, 25),
    1090: (14, 14, 15, 15, 15, 18, 23, 26, 26),
    1050: (16, 14, 15, 17, 18, 23, 28, 30, 30),
    1010: (18, 15, 16, 20, 23, 29, 33, 34, 34),
    970: (19, 16, 17, 22, 27, 33, 37, 37, 36),
    930: (18, 16, 17, 23, 28, 34, 38, 39, 38),
    890: (18, 16, 20, 27, 32, 37, 40, 41, 40),
    850: (22, 22, 28, 34, 40, 43, 45, 45, 44),
    810: (26, 30, 36, 43, 60, 60, 53, 50, 50),
    760: (26, 30, 36, 43, 60, 60, 53, 50, 50),
}
AXIS_Y = -105.0
HEIGHTS = np.arange(760.0, 1471.0, 10.0)
ANGLES = np.arange(-180.0, 180.0, 5.0)
BREAST_SQUEEZE = 6.0
RBF_SMOOTHING = 30.0
# depth of the tip of each spinous process under the median furrow
SPINOUS_DEPTH = {
    "Seventh cervical": 14, "First thoracic": 14, "Second thoracic": 13, "Third thoracic": 13, "Fourth thoracic": 13, "Fifth thoracic": 13,
    "Sixth thoracic": 12, "Seventh thoracic": 12, "Eighth thoracic": 12, "Ninth thoracic": 12, "Tenth thoracic": 13, "Eleventh thoracic": 14,
    "Twelfth thoracic": 15, "First lumbar": 17, "Second lumbar": 18, "Third lumbar": 18, "Fourth lumbar": 17, "Fifth lumbar": 16,
}
PELVIS = {"Left hip bone", "Right hip bone", "Sacrum", "Coccyx"}
ARM_BONES = {"Left humerus", "Left radius", "Left ulna"}
PELVIS_CENTRE = np.array([0.0, -75.0, 870.0])
# joint centres of the source arm: glenohumeral (sphere on the humeral head), elbow (between the epicondyles) and wrist
SHOULDER, ELBOW, WRIST = np.array([161.7, -75.7, 1315.6]), np.array([209.2, -65.0, 1050.9]), np.array([250.5, -109.5, 823.0])
SHOULDER_DONOR = np.array([161.5, -73.5, 1314.0])
ELBOW_BLEND_MM = 25.0
# cross-section of the arm (medial-lateral, anteroposterior) at the shoulder, the elbow and the wrist
UPPER_WIDTH, UPPER_DEPTH = (0.97, 0.95), (0.97, 0.90)
FORE_WIDTH, FORE_DEPTH = (0.95, 0.88), (0.90, 0.86)
# what stays with the arm and is left out of the envelope of the trunk
ARM_STRUCTURES = {"arm-nerves", "brachial-vessels", "triceps", "coracobrachialis-biceps", "circumflex-humeral-vessels", "deltoid-fascia", "forearm-bones", "axillary-lymph-nodes"}
WALL_STRUCTURES = {"pectoralis-major", "pectoralis-minor", "chest-wall", "costal-cartilages", "intercostal-muscles", "serratus-anterior", "external-oblique"}


def smootherstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * t * (t * (6 * t - 15) + 10)


# --------------------------------------------------------------------------------------------------
# evaluation
# --------------------------------------------------------------------------------------------------
class ArmMap:
    """Humerus and forearm of the source carried onto the donor's shoulder, elbow and wrist (left side)."""

    def __init__(self, shoulder, elbow, wrist, twist_upper=0.0, twist_fore=0.0):
        self.shoulder, self.elbow, self.wrist = (np.asarray(x, float) for x in (shoulder, elbow, wrist))
        lateral = np.array([1.0, 0.1, 0.08])

        def frame(d, m):
            d = d / np.linalg.norm(d)
            m = m - (m @ d) * d
            m = m / np.linalg.norm(m)
            return np.stack([d, m, np.cross(d, m)], 1)

        def carried(d0, d1, twist):
            """The lateral direction after the smallest rotation that takes d0 to d1, then turned about the bone."""
            a, b = d0 / np.linalg.norm(d0), d1 / np.linalg.norm(d1)
            v, c = np.cross(a, b), a @ b
            k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
            m = (np.eye(3) + k + k @ k / (1 + c)) @ lateral
            return m * np.cos(twist) + np.cross(b, m) * np.sin(twist)

        self.upper0, self.fore0 = frame(ELBOW - SHOULDER, lateral), frame(WRIST - ELBOW, lateral)
        self.upper1 = frame(self.elbow - self.shoulder, carried(ELBOW - SHOULDER, self.elbow - self.shoulder, twist_upper))
        self.fore1 = frame(self.wrist - self.elbow, carried(WRIST - ELBOW, self.wrist - self.elbow, twist_fore))
        self.len0 = np.linalg.norm(ELBOW - SHOULDER), np.linalg.norm(WRIST - ELBOW)
        self.len1 = np.linalg.norm(self.elbow - self.shoulder), np.linalg.norm(self.wrist - self.elbow)

    @staticmethod
    def _segment(p, start0, frame0, len0, start1, frame1, len1, width, depth):
        q = (p - start0) @ frame0
        t = q[:, 0] / len0
        return start1 + np.stack([q[:, 0] * len1 / len0, q[:, 1] * np.interp(t, [0, 1], width), q[:, 2] * np.interp(t, [0, 1], depth)], 1) @ frame1.T

    def upper(self, p):
        return self._segment(p, SHOULDER, self.upper0, self.len0[0], self.shoulder, self.upper1, self.len1[0], UPPER_WIDTH, UPPER_DEPTH)

    def fore(self, p):
        return self._segment(p, ELBOW, self.fore0, self.len0[1], self.elbow, self.fore1, self.len1[1], FORE_WIDTH, FORE_DEPTH)

    def __call__(self, p):
        along = ((p - ELBOW) @ self.upper0[:, 0] + (p - ELBOW) @ self.fore0[:, 0]) / 2
        b = smootherstep((along + ELBOW_BLEND_MM) / (2 * ELBOW_BLEND_MM))[:, None]
        return (1 - b) * self.upper(p) + b * self.fore(p)


class BodyFit:
    def __init__(self, data: dict):
        self.data = data
        points, moves = np.array(data["controls"], float), np.array(data["displacements"], float)
        self._field = RBFInterpolator(points, moves, kernel="linear", smoothing=RBF_SMOOTHING, degree=1)
        self.arm_map = ArmMap(**data["arm"])
        self._pelvis = np.array(data["pelvis"], float)

    @classmethod
    def load(cls) -> "BodyFit":
        return cls(json.loads(FIT_JSON.read_text()))

    def trunk(self, p: np.ndarray, chunk: int = 100_000) -> np.ndarray:
        p = np.asarray(p, float)
        return np.vstack([p[i:i + chunk] + self._field(p[i:i + chunk]) for i in range(0, len(p), chunk)]) if len(p) else p.copy()

    def arm(self, p: np.ndarray) -> np.ndarray:
        return self.arm_map(np.asarray(p, float))

    def pelvis(self, p: np.ndarray) -> np.ndarray:
        return affine(self._pelvis, p)

    def __call__(self, p: np.ndarray, humerus: np.ndarray | float = 0.0) -> np.ndarray:
        """Position in the donor's body. `humerus`: weight of the arm at every point (left side of the source)."""
        out = self.trunk(p)
        w = np.broadcast_to(np.asarray(humerus, float), (len(out),))
        if w.max(initial=0.0) > 1e-4:
            rows = w > 1e-4
            out[rows] += w[rows, None] * (self.arm(p[rows]) - out[rows])
        return out

    def bone(self, name: str, verts: np.ndarray, points: np.ndarray | None = None) -> np.ndarray:
        """Points of the bone `name` (its vertices, or others given with them) carried as that bone is: the pelvis by its
        affine map, a vertebra by the closest similarity of the field, humerus and forearm by the map of the arm."""
        points = verts if points is None else points
        if name in PELVIS:
            return self.pelvis(points)
        if name.endswith("vertebra"):
            return apply(similarity_umeyama(verts, self.trunk(verts)), points)
        if name in ARM_BONES:
            return self.arm(points)
        return self.trunk(points)


def affine(q: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Pelvis: scales (sx, sy, sz), tilt about the transverse axis (radians) and shift (y, z) about PELVIS_CENTRE."""
    sx, sy, sz, tilt, ty, tz = q
    c, s = np.cos(tilt), np.sin(tilt)
    m = np.array([[1, 0, 0], [0, c, -s], [0, s, c]]) @ np.diag([sx, sy, sz])
    return (np.asarray(p, float) - PELVIS_CENTRE) @ m.T + PELVIS_CENTRE + np.array([0, ty, tz])


# --------------------------------------------------------------------------------------------------
# solution
# --------------------------------------------------------------------------------------------------
class Solver:
    """Solves the controls. `records`: meshes of the source frame (sourceName, structure, tissue, verts, faces), left
    side and midline; `skin`: the whole skin of the donor; `fat`: the adipose body of her left breast."""

    def __init__(self, records: list[dict], skin: tuple[np.ndarray, np.ndarray], fat: tuple[np.ndarray, np.ndarray]):
        self.records = records
        self.skin = Surface(*skin)
        self.fat = fat
        self.points: dict[str, np.ndarray] = {}
        for m in records:
            self.points[m["sourceName"]] = np.vstack([self.points[m["sourceName"]], m["verts"]]) if m["sourceName"] in self.points else m["verts"]
        self.controls: list[np.ndarray] = []
        self.moves: list[np.ndarray] = []
        self.tags: list[str] = []

    def add(self, p, d, tag: str) -> None:
        p, d = np.atleast_2d(p), np.atleast_2d(d)
        self.controls.append(p)
        self.moves.append(np.broadcast_to(d, p.shape))
        self.tags += [tag] * len(p)

    def both(self, p, d, tag: str) -> None:
        """A control on each side of the midline."""
        self.add(p, d, tag)
        self.add(np.atleast_2d(p) * [-1, 1, 1], np.atleast_2d(d) * [-1, 1, 1], tag)

    # --- envelope of the trunk -------------------------------------------------------------------
    def envelope(self) -> None:
        points = []
        for m in self.records:
            if m["structure"] in ARM_STRUCTURES or m["sourceName"] == "Left humerus" or m["tissue"] in ("artery", "vein", "nerve", "lymph-node"):
                continue
            if m["sourceName"].startswith("Right") or "contralateral" in m["structure"]:
                continue
            area = 0.5 * np.linalg.norm(np.cross(m["verts"][m["faces"][:, 1]] - m["verts"][m["faces"][:, 0]], m["verts"][m["faces"][:, 2]] - m["verts"][m["faces"][:, 0]]), axis=1).sum()
            points.append(sample_surface(m["verts"], m["faces"], int(np.clip(area / 6, 400, 60000))))
        p = np.vstack(points)
        p = np.vstack([p, p * [-1, 1, 1]])
        radius = np.hypot(p[:, 0], p[:, 1] - AXIS_Y)
        angle = np.degrees(np.arctan2(-(p[:, 1] - AXIS_Y), p[:, 0]))
        iz = np.round((p[:, 2] - HEIGHTS[0]) / 10).astype(int)
        ia = np.round((angle + 180) / 5).astype(int) % len(ANGLES)
        ok = (iz >= 0) & (iz < len(HEIGHTS))
        deep = np.full((len(HEIGHTS), len(ANGLES)), -np.inf)
        np.maximum.at(deep, (iz[ok], ia[ok]), radius[ok])
        deep[~np.isfinite(deep)] = np.nan

        zz, aa = np.meshgrid(HEIGHTS, ANGLES, indexing="ij")
        front = np.where(aa > 90, 180 - aa, np.where(aa < -90, -180 - aa, aa))  # the same angle on the left half
        rows = np.array(sorted(DEPTH), float)
        table = RegularGridInterpolator((rows, np.array(DEPTH_ANGLES, float)), np.array([DEPTH[int(z)] for z in rows], float))
        target = table(np.stack([np.clip(zz, rows[0], rows[-1]), front], -1))
        ray = self.ray_radius()
        # radius where the depth under the skin equals the target, by relaxation along the ray
        wanted = np.where(np.isfinite(ray), ray - target, np.nan)
        ok = np.isfinite(wanted)
        for _ in range(14):
            depth = self.skin.depth(self.on_rays(wanted)[ok])
            wanted[ok] += 0.7 * (depth - target[ok])
            wanted = np.where(ok, np.clip(wanted, 5, ray), np.nan)
        move = wanted - deep
        mask = np.isfinite(move)
        # out of reach of this rule: arm and shoulder, neck, groin, and the breast (its own rule below)
        mask &= ~((zz > 1165) & (np.abs(front) < 38)) & ~((zz > 1275) & (np.abs(front) < 52)) & ~((zz > 1335) & (front < 52) & (front > -75))
        mask &= ~(zz > 1400) & ~((zz < 945) & (front < 12)) & ~(zz < 815)
        mask &= ~((zz > 1125) & (zz < 1290) & (front > 33) & (front < 82))

        def blur(x):
            return gaussian_filter(np.concatenate([x[:, -12:], x, x[:, :12]], 1), 1.6)[:, 12:-12]

        smooth = blur(np.where(mask, np.clip(move, -60, 60), 0.0)) / np.maximum(blur(mask.astype(float)), 1e-6)
        pick = mask & (np.round(zz / 10) % 3 == 0) & (aa % 10 == 0)
        a = np.radians(aa[pick])
        self.add(self.on_rays(deep)[pick], smooth[pick][:, None] * np.stack([np.cos(a), -np.sin(a), 0 * a], 1), "env")

    def on_rays(self, radius: np.ndarray) -> np.ndarray:
        a = np.radians(ANGLES)
        p = np.zeros(radius.shape + (3,))
        p[..., 0], p[..., 1], p[..., 2] = radius * np.cos(a), AXIS_Y - radius * np.sin(a), HEIGHTS[:, None]
        return p

    def ray_radius(self) -> np.ndarray:
        """Distance from the axis to the skin of the trunk along each ray (the first crossing where the arms are apart)."""
        out = np.full((len(HEIGHTS), len(ANGLES)), np.nan)
        for i, z in enumerate(HEIGHTS):
            s = slice_segments(self.skin.v, self.skin.f, 2, z)[:, :, :2] - [0.0, AXIS_Y]
            for j, angle in enumerate(np.radians(ANGLES)):
                d = np.array([np.cos(angle), -np.sin(angle)])
                n = np.array([-d[1], d[0]])
                a, b = s[:, 0] @ n, s[:, 1] @ n
                k = np.nonzero((a > 0) != (b > 0))[0]
                if not len(k):
                    continue
                w = a[k] / (a[k] - b[k])
                r = s[k, 0] @ d + w * ((s[k, 1] - s[k, 0]) @ d)
                r = r[r > 0]
                if len(r):
                    out[i, j] = r.min() if z < 1165 else r.max()
        return out

    # --- the wall under the breast ----------------------------------------------------------------
    def breast(self) -> None:
        fat = sample_surface(*self.fat, 200000)
        wall = np.vstack([sample_surface(m["verts"], m["faces"], 20000) for m in self.records if m["structure"] in WALL_STRUCTURES])
        wall = wall[wall[:, 1] < -80]
        rows = []
        for z in range(1130, 1291, 20):
            for x in range(20, 131, 15):
                f = fat[(np.abs(fat[:, 0] - x) < 6) & (np.abs(fat[:, 2] - z) < 6), 1]
                w = wall[(np.abs(wall[:, 0] - x) < 6) & (np.abs(wall[:, 2] - z) < 6), 1]
                if len(f) >= 8 and len(w) >= 8:
                    rows.append((x, w.min(), z, f.max() - w.min()))
        rows = np.array(rows, float)
        back = np.clip(rows[:, 3] - BREAST_SQUEEZE, 0, 20)
        near = np.exp(-0.5 * (((rows[:, None, 0] - rows[None, :, 0]) / 16) ** 2 + ((rows[:, None, 2] - rows[None, :, 2]) / 20) ** 2))
        back = near @ back / near.sum(1)
        self.both(rows[:, :3], np.c_[0 * back, back, 0 * back], "breast")

    # --- pelvis -----------------------------------------------------------------------------------
    def pelvis(self) -> np.ndarray:
        hip, sacrum = self.points["Left hip bone"], self.points["Sacrum"]

        def pick(sel, key):
            p = hip[sel]
            return p[np.argmin(key(p))]

        marks = [  # point, depth under the skin (mm), weight
            (hip[np.argmax(hip[:, 1])], 15, 2), (pick((hip[:, 2] > 870) & (hip[:, 2] < 925), lambda p: p[:, 1]), 22, 2),
            (hip[np.argmax(hip[:, 2])], 24, 1.5), (hip[np.argmax(hip[:, 0])], 24, 1.5), (pick(hip[:, 2] > 915, lambda p: p[:, 1] * 0.5 - p[:, 0]), 24, 1),
        ]
        for z, depth in ((900, 15), (880, 14), (860, 13), (840, 12), (820, 12), (800, 13)):
            b = sacrum[(np.abs(sacrum[:, 2] - z) < 6) & (np.abs(sacrum[:, 0]) < 12)]
            marks.append((b[np.argmax(b[:, 1])], depth, 1.2))
        pubis = hip[(hip[:, 0] < 40) & (hip[:, 2] > 780) & (hip[:, 2] < 830)]
        marks.append((pubis[np.argmin(pubis[:, 1])], 50, 1.5))
        p, target, weight = np.array([m[0] for m in marks]), np.array([m[1] for m in marks], float), np.array([m[2] for m in marks])

        def depth_in_front(q):  # the skin closest to the pubis is that of the perineum: its depth is read forwards
            s = slice_segments(self.skin.v, self.skin.f, 2, q[2])[:, :, :2]
            a, b = s[:, 0, 0] - q[0], s[:, 1, 0] - q[0]
            k = (a > 0) != (b > 0)
            w = a[k] / (a[k] - b[k])
            return q[1] - (s[k, 0, 1] + w * (s[k, 1, 1] - s[k, 0, 1])).min()

        def residual(q):
            moved = affine(q, p)
            depth = self.skin.depth(moved)
            depth[-1] = depth_in_front(moved[-1])
            # a female pelvis is wider; the tilt, the scales and the shift stay close to what the sexes differ by
            prior = [(q[0] - 1.04) / 0.03, (q[1] - 1.0) / 0.04, (q[2] - 1) / 0.02, (q[3] + 0.09) / 0.02, (q[5] + 3) / 3]
            return np.r_[weight * (depth - target) / 5, prior]

        q = least_squares(residual, [1.04, 1, 1, 0, -35, 0], diff_step=1e-3).x

        def spread(v, n):
            idx = [int(np.argmin(v[:, 2]))]
            d = np.linalg.norm(v - v[idx[0]], axis=1)
            for _ in range(n - 1):
                i = int(np.argmax(d))
                idx.append(i)
                d = np.minimum(d, np.linalg.norm(v - v[i], axis=1))
            return v[idx]

        h, s = spread(hip, 26), spread(sacrum, 12)
        self.both(h, affine(q, h) - h, "pelvis")
        self.add(s, affine(q, s) - s, "pelvis")
        return q

    # --- spine ------------------------------------------------------------------------------------
    def spine(self, pelvis: np.ndarray) -> None:
        anchor = np.array([[0.0, -70.0, 935.0]])
        lowest = (affine(pelvis, anchor) - anchor)[0]
        shift, level = [], []
        for name, depth in SPINOUS_DEPTH.items():
            v = self.points[f"{name} vertebra"]
            shift.append(self.skin.depth(v[np.argmax(v[:, 1])])[0] - depth)
            level.append(v[:, 2].mean())
        shift = gaussian_filter(np.array(shift), 1.0, mode="nearest")
        for name, z, y in zip(SPINOUS_DEPTH, level, shift):
            v = self.points[f"{name} vertebra"]
            a = np.clip((1060 - z) / (1060 - 935), 0, 1)  # the lower lumbar vertebrae ease into the pelvis
            a = a * a * (3 - 2 * a)
            d = np.array([0, y, 0]) * (1 - a) + a * np.array([0, 0.5 * y + 0.5 * lowest[1], lowest[2]])
            body = v[v[:, 1] < np.quantile(v[:, 1], 0.4)].mean(0)
            tip = v[np.argmax(v[:, 1])]
            self.add([[0, body[1], body[2]], [25, body[1], body[2]], [-25, body[1], body[2]], [0, tip[1], tip[2]]], d, "spine")

    # --- shoulder girdle --------------------------------------------------------------------------
    def shoulder(self) -> None:
        scapula, clavicle = self.points["Left scapula"], self.points["Left clavicle"]

        def under(p, depth):  # the move along the normal of the skin that puts p at this depth
            _, d, n = self.skin.query(p)
            return np.clip((d[0] - depth) * n[0], -20, 20)

        for offset in ([0, 0, 0], [18, 0, 0], [0, -18, 0], [0, 14, 0], [0, 0, 18], [0, 0, -18]):
            self.both(SHOULDER + offset, SHOULDER_DONOR - SHOULDER, "shoulder")
        acromion = scapula[np.argmax(scapula[:, 0])]
        self.both(acromion, under(acromion, 12), "shoulder")
        for x, depth in ((32, 8), (68, 11), (106, 15), (139, 12)):
            b = clavicle[np.abs(clavicle[:, 0] - x) < 4]
            p = b[np.argmin(self.skin.depth(b))]
            self.both(p, under(p, depth), "shoulder")
        for x, depth in ((78, 20), (100, 17), (125, 15)):  # crest of the spine of the scapula
            b = scapula[(np.abs(scapula[:, 0] - x) < 4) & (scapula[:, 2] > 1285)]
            p = b[np.argmax(b[:, 1] + 0.5 * b[:, 2])]
            self.both(p, under(p, depth), "shoulder")
        for z, depth in ((1300, 26), (1270, 27), (1240, 26), (1215, 24)):  # medial border
            b = scapula[np.abs(scapula[:, 2] - z) < 5]
            p = b[np.argmin(b[:, 0])]
            self.both(p, under(p, depth), "shoulder")
        tip = scapula[np.argmin(scapula[:, 2])]
        self.both(tip, under(tip, 22), "shoulder")

    # --- arm --------------------------------------------------------------------------------------
    def arm(self) -> dict:
        """Elbow and wrist of the donor and the turn of each segment, so epicondyles, olecranon, radius and ulna lie at
        the depth they have in an arm and nothing touches the skin."""
        h = self.points["Left humerus"]
        low = h[h[:, 2] < 1075]
        epicondyles = np.vstack([low[np.argmin(low[:, 0])], low[np.argmax(low[:, 0])]])
        ulna, radius = self.points["Left ulna"], self.points["Left radius"]
        olecranon = ulna[np.argmax(ulna[:, 1] + 0.3 * ulna[:, 2])][None]
        triceps = np.vstack([self.points[n] for n in self.points if "left triceps" in n])
        triceps = triceps[triceps[:, 2] < 1110][::3]
        tubes = np.vstack([self.points[n] for n in ("Left ulnar nerve", "Left median nerve", "Left radial nerve", "Left musculocutaneous nerve", "Left basilic vein", "Left cephalic vein")])
        tubes = tubes[(tubes[:, 2] < 1010) & (tubes[:, 2] > 815)][::9]
        bones = np.vstack([ulna, radius])[::3]

        def residual(q):
            arm = ArmMap(SHOULDER_DONOR, q[:3], q[3:6], q[6], q[7])
            d = self.skin.depth(arm.upper(epicondyles))
            o = arm.fore(olecranon)[0]
            shallow = [min(np.percentile(self.skin.depth(x), 1) - m, 0.0) for x, m in ((arm(triceps), 5), (arm(tubes), 4), (arm.fore(bones), 5))]
            # the wrist is the thinnest section of the donor's forearm; the olecranon lies under the point of her elbow
            return np.array([(d[0] - 9) / 2, (d[1] - 9) / 2, *((o - [234, -72, 1060]) / 4), *shallow, *((q[3:6] - [357, -165.5, 882]) / 3), q[6] / 0.15, q[7] / 0.2])

        q = least_squares(residual, [242, -106, 1069, 357, -165, 882, 0, 0], diff_step=1e-3).x
        return {"shoulder": SHOULDER_DONOR.tolist(), "elbow": np.round(q[:3], 2).tolist(), "wrist": np.round(q[3:6], 2).tolist(), "twist_upper": round(float(q[6]), 4), "twist_fore": round(float(q[7]), 4)}

    def solve(self) -> dict:
        self.envelope()
        self.breast()
        pelvis = self.pelvis()
        self.spine(pelvis)
        self.shoulder()
        arm = self.arm()
        return {
            "comment": "Written by scripts/hybrid/body_fit.py: control points and displacements of the trunk (mm, source frame), affine map of the pelvis, joint centres of the donor's arm.",
            "controls": np.round(np.vstack(self.controls), 2).tolist(), "displacements": np.round(np.vstack(self.moves), 2).tolist(),
            "tags": {t: self.tags.count(t) for t in sorted(set(self.tags))}, "pelvis": np.round(pelvis, 5).tolist(), "arm": arm,
        }


def main() -> None:
    import build_hybrid_model as hm

    skin, fat = hm.load_sources()
    data = Solver(hm.MESHES, skin, fat).solve()
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    FIT_JSON.write_text(text.replace('"controls"', '\n"controls"').replace('"displacements"', '\n"displacements"').replace('"tags"', '\n"tags"') + "\n")
    print(f"wrote {FIT_JSON.name}: {len(data['controls'])} controls {data['tags']}, arm {data['arm']}, pelvis {data['pelvis']}")


if __name__ == "__main__":
    main()
