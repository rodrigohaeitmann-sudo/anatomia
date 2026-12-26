"""Vessels and nerves out of the muscles and bones they do not run through (docs/plano-revisao-modelos.md, 2.5).

The vessels and nerves come from the same body as the muscles, but muscles, bones and skin were fitted to the donor on
their own, and some courses were already wrong in the source: the lateral pectoral nerve lay on the front of the pectoralis
major, the cephalic vein ran through it, the pectoral branch of the thoracoacromial artery through the pectoralis minor and
the intercostal nerves inside the ribs. Here:

1. ROUTES gives, point by point, the courses that the source has on the wrong side: the axillary vein and artery behind
   the tendon of the pectoralis minor, the lateral thoracic vein along its lateral border, the cephalic vein in the groove
   between the deltoid and the pectoralis major, the axillary nerve in front of the subscapularis and round its lower border,
   the radial nerve in front of the teres major and the latissimus and round the lower border of their tendons;
2. `Courses` moves every vessel and nerve out of what it does not cross, to the side it belongs to (SIDES), as a smooth
   displacement along its course. What supplies a muscle or pierces it may enter it (ENTERS). The great vessels and the
   cords, which the fit to the donor left inside the clavicle and under the first slip of the serratus anterior, pass
   between the two, over the rib and under the bone.

The arm poses use the same `Courses` (`laid`) to keep every tube on the side it has at rest. There, what runs side by side
gives way together (TOGETHER): the clavicle comes down on the bundle and would part the cords from the artery.

All in the source frame of build_hybrid_model.MESHES (mm, +x left, -y anterior, +z cranial).
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.sparse import coo_matrix, diags, identity, kron
from scipy.sparse.csgraph import dijkstra
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from pose_tubes import STEP_MM, NearlyRigid, Skeleton, shortest_turn
from surface import Inside, Surface, pierced

TUBES = {"artery", "vein", "nerve"}
DELTOID = r"part of (left|right) deltoid"
MAJOR = r"part of (left|right) pectoralis major"
WALL = r"intercostal muscle|abdominis|oblique|pyramidalis"
INTERCOSTAL = r"intercostal (nerve|vein|arter)|Left subcostal|intercostal veins|intercostal arteries"
# tube -> its course where it is given, and which of its ends is free to go to the first point (0: none)
ROUTES: dict[str, tuple[list[tuple[float, float, float]], bool]] = {
    "Left axillary vein": ([(76, -103, 1332.7), (84, -103.4, 1330.4), (92, -102, 1328.9), (99, -98.5, 1325), (105, -94.5, 1319.5), (111, -89, 1314.5), (117, -86, 1311.5),
                            (123, -86, 1309), (129, -88.5, 1306.5), (134, -91.5, 1302.5), (138, -93.5, 1296.5), (141, -94.5, 1290)], False),
    "Left axillary artery": ([(105, -90, 1328), (111, -85.5, 1326), (117, -80.5, 1323), (122, -81, 1320), (127, -83.5, 1316), (131, -86, 1312), (135, -86.5, 1307),
                              (138, -85, 1302), (141, -83, 1297)], False),
    "Left lateral thoracic vein": ([(131, -90.5, 1304), (132, -95, 1299), (131, -101, 1292), (130, -106, 1283), (129, -111, 1272), (128, -116, 1260),
                                    (128, -121, 1247), (130, -126, 1226)], True),
    "Left cephalic vein": ([(102, -98, 1323), (109, -102, 1322.5), (117, -105.5, 1321.5), (126, -108.5, 1318), (135, -111, 1312), (144, -115, 1304),
                            (151.5, -117, 1296), (158.5, -117.5, 1289), (166, -116, 1281), (173.5, -114.5, 1273), (182, -110.5, 1265), (190.5, -106.5, 1257),
                            (198, -103, 1249.5), (204, -99, 1240)], True),
    "Left axillary nerve": ([(106, -80, 1332), (111, -79, 1326), (115.5, -78, 1319.5), (119.5, -78, 1313.5), (122.5, -77.6, 1308), (126.3, -77, 1303),
                             (130.5, -75.3, 1298), (136.5, -72.8, 1293.3), (143, -68.3, 1289), (148.5, -63.3, 1286.5), (153, -59, 1285)], False),
    "Left radial nerve": ([(134, -53, 1278), (142, -56.5, 1268), (149.5, -62.5, 1258), (156, -70, 1247.5), (162, -78, 1237), (168.5, -83.5, 1227.5), (175.5, -80.5, 1219.5),
                           (180.5, -72.5, 1214.5), (187, -66.5, 1210), (196, -68, 1207.5), (205, -71.3, 1205.5), (212, -72.6, 1202.5), (217.5, -73.3, 1197), (221, -74, 1190)], False),
}
FOLLOW = 100.0  # how firmly a tube keeps to its route
ON_ROUTE_MM = 15.0  # where a route ends the tube already is where it belongs
# tubes that start on the wrong side of a thick muscle: the muscle over them and what lies under it. They begin in the gap
BETWEEN = [(r"lateral pectoral nerve|Pectoral branch", MAJOR, r"pectoralis minor| rib$|xternal intercostal|external oblique")]
LEAST_RADIUS_MM = 0.4
GAP_MM = 0.3  # between a vessel or nerve and what it runs along
MOST_IN_POSE_MM = 24.0  # in a pose the side is known, however far the tube has strayed from it
MOST_MM = 10.0  # a tube that would have to go farther than this to its side of something does not belong to it, but for
# those the source has on the wrong side of a muscle:
FARTHER_MM = [
    (r"lateral pectoral nerve|Pectoral branch", r"pectoralis", 22.0),
    (r"axillary vein|musculocutaneous|median nerve|subscapular vein", r"pectoralis minor", 22.0),
    (r"anterior circumflex humeral", r"coracobrachialis|biceps", 16.0),
]
REACH_MM = 24.0  # farther than this from a face, a tube does not belong to it
DEEPEST_MM = 16.0  # no tube is farther than this inside a muscle
SMOOTH_MM, BEND_MM = 14.0, 4.0  # a push spreads this far along the tube, and what it bends is rounded over this
TIE_MM = 2.0  # an end this near another tube of its tissue goes with it
BESIDE_MM, TOGETHER = 12.0, 2.0  # in the poses what runs side by side at rest gives way together, the more the nearer
CURL_MM = 15.0  # which way a flat muscle looks is told over this distance: its border may be rolled up
FIRM = 3e4  # of an obstacle, against the smoothness
# at rest the great vessels and the plexus are right as they are but for these
STRAIT = r"clavicle|subclavius|first rib|serratus anterior"  # what the bundle passes between on its way to the arm
ONLY = [
    (r"Superior trunk|Middle trunk|cervical nerve", r"^$"),
    (r"subclavian (artery|vein)", rf"{STRAIT}|pectoralis major"),
    (r"axillary (artery|vein)", rf"{STRAIT}|pectoralis|coracobrachialis"),
    (r"brachial nerve plexus|subclavian nerve", rf"{STRAIT}|pectoralis minor"),
    (r"iliac", r"hip bone"),
]
# the end of one lies inside the end of the other: they are brought onto one axis, or the joint shows as a step
CONTINUES = [(r"subclavian (artery|vein)", r"axillary (artery|vein)"), (r"axillary (artery|vein)", r"brachial (artery|vein)")]
ROUNDS = 14
SETTLED_MM = 0.05

# tube -> what it supplies, pierces or ends in: it may run inside
ENTERS: list[tuple[str, str]] = [
    (r"cutaneous branch", r"."),
    (r"musculocutaneous", r"coracobrachialis|biceps"),
    (r"medial pectoral nerve", rf"pectoralis minor|{MAJOR}"),
    (r"Trunk of left (first|second) intercostal nerve", MAJOR),
    (r"(Acromial|Deltoid) branch of left thoraco|axillary nerve|circumflex humeral", DELTOID),
    (r"axillary nerve", r"teres minor"),
    (r"subclavian nerve", r"subclavius"),
    (r"suprascapular|circumflex scapular", r"supraspinatus|infraspinatus|teres minor"),
    (r"radial nerve|deep brachial artery", r"triceps"),
    (r"superior subscapular nerve", r"teres major|subscapularis"),
    (r"dorsal scapular|transverse cervical", r"levator|serratus posterior superior"),
    (r"epigastric", r"rectus abdominis|transversus abdominis|pyramidalis"),
    (r"umbar|musculophrenic|iliac", r"transversus abdominis|internal oblique"),
    (INTERCOSTAL, WALL),
]
# tube, obstacle -> the side it runs on: "over" (towards the skin), "under" (away from it), "deep" (in it or under it, but
# well below its outer face), "outside" and "inside" of the thoracic cage, "groove" (the lower inner border of a rib). What
# is not listed is left by the nearest way
SIDES: list[tuple[str, str, str]] = [
    (r"supraclavicular nerve", r"clavicle|pectoralis", "over"),
    (r"axillary|subclavian|plexus|cervical nerve|scapular|thoraco-acromial|median|ulnar|musculocutaneous|pectoral nerve", r"clavicle|subclavius", "under"),
    (r"axillary|subclavian|plexus|cervical nerve|median|ulnar", r"Left first rib|first intercostal|serratus anterior", "outside"),
    (INTERCOSTAL, r" rib$|costal cartilage", "groove"),
    (r"internal thoracic|superior epigastric|musculophrenic", r" rib$|costal cartilage|rectus|sternum|Manubrium", "inside"),
    (r"long thoracic", r" rib$|serratus anterior", "outside"),
    (r"lateral thoracic|thoracodorsal|radial|medial pectoral", r" rib$|serratus anterior|external oblique|intercostal muscle", "outside"),
    (r"superficial epigastric|lateral pectoral", r"oblique|rectus", "over"),
    (r"thoraco-acromial|pectoral nerve", MAJOR, "under"),
    (r"thoraco-acromial|lateral pectoral", r"pectoralis minor", "over"),
    (r"axillary|plexus|musculocutaneous|median nerve|ulnar nerve|radial nerve|subscapular", r"pectoralis minor", "under"),
    (r"lateral thoracic|circumflex humeral|(axillary|subclavian) (artery|vein)", MAJOR, "under"),
    (r"circumflex humeral|thoraco-acromial", DELTOID, "under"),
    (r"anterior circumflex humeral", r"coracobrachialis|biceps", "under"),
    (r"thoracodorsal nerve", r"latissimus", "deep"),  # its branches run in the muscle
    (r"thoracodorsal", r"latissimus", "under"),
    (r"scapular artery|scapular vein|cervical artery|suprascapular|plexus|cervical nerve", r"trapezius|rhomboid", "under"),
    (INTERCOSTAL, r"latissimus|subscapularis|serratus|pectoralis|trapezius|rhomboid", "inside"),
]
# how much of the radius is kept clear, where a tube lies sunk between muscles
SOFT = [
    (r"(axillary|subclavian) (vein|artery)", r"subclavius|serratus anterior", 0.0),  # the strait is narrower than they are
    (r"cephalic", rf"{MAJOR}|{DELTOID}", 0.6),
    (r"lateral pectoral nerve|Pectoral branch", MAJOR, -1.0),  # they end in the muscle, and there is no room beside it
    (r"thoracodorsal nerve", r"latissimus", 5.0),  # below the outer face
    (r"axillary (vein|artery)|subclavian|iliac|brachial|plexus", r"pectoralis|subclavius|serratus|scapularis|scalenus|oblique", 0.5),
]


def matches(rules, *names):
    """The first rule whose first patterns fit the names."""
    return next((rule for rule in rules if all(re.search(p, n) for p, n in zip(rule, names))), None)


AXES = {name: sign * np.eye(3)[k] for k in range(3) for name, sign in ((f"+{'xyz'[k]}", 1.0), (f"-{'xyz'[k]}", -1.0))}


def outwards(p: np.ndarray) -> np.ndarray:
    """Direction out of the thoracic cage: horizontal, and more and more upwards at its apex."""
    d = np.c_[p[:, 0], p[:, 1] + 95.0, np.maximum(p[:, 2] - 1285.0, 0)]
    return d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)


class Obstacle:
    """A muscle or bone, whole or one side of it: how far a point has to go to be clear of it, and which way. The faces of a
    side are picked at rest; in a pose (`move`) they are the same faces."""

    def __init__(self, mesh: dict, skin: Surface):
        v, f = mesh["verts"], mesh["faces"]
        c = v - v.mean(0)
        if np.einsum("ij,ij->", c[f[:, 0]], np.cross(c[f[:, 1]], c[f[:, 2]])) < 0:  # those of Z-Anatomy face inwards
            f = f[:, ::-1]
        self.rest, self.f, self.skin = v, f, skin
        self.picked: dict[str, tuple] = {}
        self.move(v)

    def move(self, v: np.ndarray) -> None:
        self.v, self.low, self.high = v, v.min(0), v.max(0)
        self.sides: dict[str, Surface] = {}
        self.large: dict[str, np.ndarray] = {}
        self.holds: Inside | None = None

    def inside(self, p: np.ndarray) -> np.ndarray:
        if self.holds is None:
            self.holds = Inside(self.v[self.f])
        return self.holds(p)

    def side(self, name: str) -> tuple[Surface, np.ndarray]:
        if name not in self.picked:
            v, f = self.rest, self.f
            if name != "near":
                n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
                centre = v[f].mean(1)
                if name in AXES:
                    way = np.broadcast_to(AXES[name], n.shape)
                elif name in ("over", "under", "deep"):
                    way = self.skin.query(centre)[2] * (-1 if name == "under" else 1)
                elif name == "groove":
                    way = -0.6 * outwards(centre) + [0.0, 0.0, -0.8]
                else:
                    way = outwards(centre) * (1 if name == "outside" else -1)
                f = f[(n * way).sum(1) > 0.1 * np.linalg.norm(n, axis=1)]
                if name == "deep":  # the way is from the outer face into the muscle
                    f = f[:, ::-1]
            used, f = np.unique(f, return_inverse=True)
            f = f.reshape(-1, 3)
            e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
            edge, count = np.unique(e, axis=0, return_counts=True)
            border = np.zeros(len(used), bool)
            border[edge[count == 1]] = True
            self.picked[name] = used, f, border
        used, f, border = self.picked[name]
        if name not in self.sides:
            self.sides[name] = Surface(self.v[used], f)
        return self.sides[name], border

    def at_large(self, side: str) -> np.ndarray:
        """Which way a side looks round each of its corners, over CURL_MM."""
        if side not in self.large:
            surface, _ = self.side(side)
            c = surface.v[surface.f]
            n, centre = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), c.mean(1)
            out = np.empty_like(surface.v)
            for k in range(0, len(out), 512):
                near = np.exp(-((surface.v[k:k + 512, None] - centre) ** 2).sum(2) / (2 * CURL_MM**2))
                out[k:k + 512] = near @ n
            self.large[side] = out
        return self.large[side]

    def facing(self, p: np.ndarray) -> np.ndarray:
        """The axis (index in AXES) along which every point lies off the nearest face, -1 where that is out of reach."""
        out = np.full(len(p), -1)
        rows = np.nonzero(((p > self.low - REACH_MM) & (p < self.high + REACH_MM)).all(1))[0]
        if len(rows):
            surface, _ = self.side("near")
            at, distance, face, weight = surface.locate(p[rows])
            normal = (surface.normals[surface.f[face]] * weight[..., None]).sum(1)
            way = np.where((distance > 1.0)[:, None] & ((p[rows] - at) * normal > 0).any(1)[:, None], p[rows] - at, normal)
            main = np.abs(way).argmax(1)
            axis = 2 * main + (way[np.arange(len(rows)), main] < 0)
            out[rows] = np.where(distance < REACH_MM, axis, -1)
        return out

    def __call__(self, p: np.ndarray, room: np.ndarray, side: str, most: float = MOST_MM) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The points concerned, the way out at each and how much of `room` is missing along it (negative: to spare)."""
        rows = np.nonzero(((p > self.low - REACH_MM) & (p < self.high + REACH_MM)).all(1))[0]
        if not len(rows):
            return rows, np.zeros((0, 3)), np.zeros(0)
        surface, border = self.side(side)
        at, distance, face, weight = surface.locate(p[rows])
        corner = surface.f[face]
        normal = (surface.normals[corner] * weight[..., None]).sum(1)
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        away = p[rows] - at
        gap = (away * normal).sum(1)
        if side == "near":
            # the nearest triangle does not tell the side beside an edge, nor behind a muscle that is open
            sign = np.ones(len(rows))
            unsure = (gap < 0.6 * distance) & (distance < DEEPEST_MM)
            if unsure.any():
                sign[unsure] = np.where(self.inside(p[rows[unsure]]), -1.0, 1.0)
            way = np.where((distance > 0.3)[:, None], sign[:, None] * away / np.maximum(distance, 1e-9)[:, None], normal)
            missing = room[rows] - sign * distance
            keep = missing > -3.0
        else:
            aside = np.linalg.norm(away - gap[:, None] * normal, axis=1)
            inner = (weight * ~border[corner]).sum(1) > 0.02
            keep = (distance < REACH_MM) & (aside < np.where(inner, 1.0 + 0.35 * distance, 0.5 + 0.15 * distance))
            way, missing = normal, room[rows] - gap
            if self.v is not self.rest:
                # the border of a flat muscle curls over in a pose: what it then looks away from is not on the wrong side of
                # the muscle for that
                curled = np.nonzero(keep & (gap < -1.0) & ((away * self.at_large(side)[corner[np.arange(len(rows)), weight.argmax(1)]]).sum(1) > 0))[0]
                if len(curled):
                    keep[curled[~self.inside(p[rows[curled]])]] = False
            lost = np.nonzero(~keep & (distance < DEEPEST_MM) & (side != "deep"))[0]
            if len(lost):  # inside, away from the faces of its side: to the nearest of them
                lost = lost[self.inside(p[rows[lost]])]
                way[lost] = -away[lost] / np.maximum(distance[lost], 1e-9)[:, None]
                missing[lost] = room[rows[lost]] + distance[lost]
                keep[lost] = True
        keep &= missing < most
        return rows[keep], way[keep], missing[keep]


def shared(rows: np.ndarray, way: np.ndarray, need: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Between two obstacles with less room than the tube needs, what is missing falls half on each: asked in full, they
    would drive the tube away along the gap."""
    order = np.argsort(rows, kind="stable")
    rows, way, need = rows[order], way[order], need[order]
    less = np.zeros(len(rows))
    for k in range(1, 12):
        i = np.nonzero(rows[k:] == rows[:-k])[0]
        if not len(i):
            break
        j = i + k
        lack = need[i] + need[j]
        facing = ((way[i] * way[j]).sum(1) < -0.4) & (lack > 0)
        np.maximum.at(less, i[facing], 0.5 * lack[facing])
        np.maximum.at(less, j[facing], 0.5 * lack[facing])
    return rows, way, need - less


class Courses:
    """The sections of the vessels and nerves, tied where they join, and what each may not run through. `parts`: their
    skeletons, if they are at hand. `laid`: they already are where they belong at rest, and are followed in the poses."""

    threads = 4

    def __init__(self, meshes: list[dict], skin: Surface, parts: list | None = None, laid: bool = False):
        self.tubes = [m for m in meshes if m["tissue"] in TUBES]
        self.parts = parts or [Skeleton(m["verts"], m["faces"]) for m in self.tubes]
        self.start = np.cumsum([0] + [len(p.pos) for p in self.parts])
        self.rest = np.vstack([p.pos for p in self.parts])
        # the spread of a section about its middle, less what comes from its length
        self.radius = np.sqrt(np.maximum(np.concatenate([p.radius for p in self.parts]) ** 2 - STEP_MM**2 / 12, LEAST_RADIUS_MM**2))
        self.owner = np.repeat(np.arange(len(self.parts)), [len(p.pos) for p in self.parts])
        edges = np.vstack([p.edges + s for p, s in zip(self.parts, self.start)])
        length = np.maximum(np.linalg.norm(self.rest[edges[:, 0]] - self.rest[edges[:, 1]], axis=1), 0.5)
        n = len(self.rest)
        share = np.maximum(0.5 * (np.bincount(edges[:, 0], length, n) + np.bincount(edges[:, 1], length, n)), 0.5)
        k = self._pairs(edges, 1 / length)
        # as a taut string, so it never overshoots; the thick ones bend less
        stiff = BEND_MM**4 * np.maximum(1.0, self.radius / 1.5) ** 2
        self.base = diags(share) + SMOOTH_MM**2 * k + k @ diags(stiff / share) @ k
        self.share = share
        # the end of a branch goes with the trunk it comes from, and where one tube is sleeved in another the two go as one
        degree = np.bincount(edges.ravel(), minlength=n)
        tissue = np.array([m["tissue"] for m in self.tubes])
        fine = np.vstack([p.fine for p in self.parts])
        section = np.concatenate([p.section + s for p, s in zip(self.parts, self.start)])
        mine = np.repeat(np.arange(len(self.parts)), [len(p.fine) for p in self.parts])
        self.guess, self.pull, moved = np.zeros((n, 3)), np.zeros(n), np.zeros(n, bool)
        for i, m in enumerate(self.tubes):
            if laid:
                break
            path, free = ROUTES.get(m["sourceName"], ([], False))
            if path and cKDTree(self.parts[i].pos).query(path[-1])[0] < ON_ROUTE_MM:  # a nerve may come in several pieces
                move, on = route(self.parts[i], np.array(path, float), free)
                self.guess[self.start[i] + on], self.pull[self.start[i] + on] = move, FOLLOW
                moved[self.start[i]:self.start[i + 1]] = free
            for tube, sheet, bed in BETWEEN:
                if re.search(tube, m["sourceName"]):
                    part = self.parts[i]
                    over = [Surface(x["verts"], x["faces"]) for x in meshes if re.search(sheet, x["sourceName"])]
                    under = [Surface(x["verts"], x["faces"]) for x in meshes if re.search(bed, x["sourceName"])]
                    move, known = between(part, over, under, skin)
                    self.guess[self.start[i]:self.start[i + 1]] = move
                    self.pull[self.start[i]:self.start[i + 1]] = np.where(known, 1.0, 0.0)
        ends = np.nonzero(degree[section] <= 1)[0]
        ties = {}
        for which, at in ((~moved, fine), (moved, fine + self.guess[section])):  # an end that goes elsewhere joins what is there
            chosen = ends[which[section[ends]]]
            for i, found in zip(chosen, cKDTree(at).query_ball_point(at[chosen], TIE_MM)):
                found = [j for j in found if mine[j] != mine[i] and tissue[mine[j]] == tissue[mine[i]]]
                # as laid, an end joins the nearest; in a pose it keeps hold of everything it touches at rest
                touched = [found] if found and not laid else [[j for j in found if mine[j] == other] for other in sorted({mine[j] for j in found})]
                for group in touched:
                    gap = np.linalg.norm(at[group] - at[i], axis=1)
                    best, key = int(np.argmin(gap)), (section[i], mine[group[0]] if laid else -1)
                    if gap[best] < ties.get(key, (np.inf,))[0]:
                        ties[key] = (gap[best], section[group[best]])
        a, b = cKDTree(self.rest).query_pairs(3.5, output_type="ndarray").T
        sleeve = (self.owner[a] != self.owner[b]) & (tissue[self.owner[a]] == tissue[self.owner[b]]) & ~moved[a] & ~moved[b]
        sleeve &= np.linalg.norm(self.rest[a] - self.rest[b], axis=1) < 0.8 * np.maximum(self.radius[a], self.radius[b])
        self.ties = np.vstack([np.array([(i, j) for (i, _), (_, j) in ties.items()], np.int64).reshape(-1, 2), np.c_[a, b][sleeve]])
        together = 10 * FIRM * self._pairs(self.ties, np.ones(len(self.ties)))
        self.base = self.base + together
        apart = np.where((moved[self.ties[:, 0]] | moved[self.ties[:, 1]])[:, None], self.guess[self.ties[:, 0]] - self.guess[self.ties[:, 1]], 0.0)
        if not laid:  # what goes on inside the end of another comes onto its axis
            names = [m["sourceName"] for m in self.tubes]
            axis = np.vstack([p.axis for p in self.parts])
            for k in np.nonzero(sleeve)[0]:
                i, j = a[k], b[k]
                if matches(CONTINUES, names[self.owner[i]], names[self.owner[j]]) or matches(CONTINUES, names[self.owner[j]], names[self.owner[i]]):
                    way = axis[i if self.radius[i] > self.radius[j] else j]
                    off = self.rest[i] - self.rest[j]
                    apart[len(apart) - sleeve.sum() + sleeve[:k].sum()] = (off @ way) * way - off
        self.aim = np.zeros((n, 3))  # what the ties ask for: the two ends of one move alike, but for those that go elsewhere
        np.add.at(self.aim, self.ties[:, 0], 10 * FIRM * apart)
        np.add.at(self.aim, self.ties[:, 1], -10 * FIRM * apart)
        self.joined = {tuple(sorted((self.owner[a], self.owner[b]))) for a, b in self.ties}
        if laid:  # in one sheath: or the clavicle, that comes down on the bundle, would send its cords one way and the artery another
            i, j = cKDTree(self.rest).query_pairs(BESIDE_MM, output_type="ndarray").T
            low, high = np.minimum(self.owner[i], self.owner[j]), np.maximum(self.owner[i], self.owner[j])
            loose = np.array([x != y and (x, y) not in self.joined for x, y in zip(low, high)], bool)
            i, j = i[loose], j[loose]
            i, j = np.where(self.owner[i] < self.owner[j], i, j), np.where(self.owner[i] < self.owner[j], j, i)
            gap = np.linalg.norm(self.rest[i] - self.rest[j], axis=1)
            order = np.lexsort((gap, self.owner[j], i))
            first = order[np.r_[True, (np.diff(i[order]) != 0) | (np.diff(self.owner[j][order]) != 0)]]  # each to the nearest of the other
            i, j, gap = i[first], j[first], gap[first]
            self.base = self.base + TOGETHER * self._pairs(np.c_[i, j], (1 - (gap / BESIDE_MM) ** 2) ** 2 * np.minimum(share[i], share[j]))
        self.obstacles = []
        for m in meshes:
            if m["tissue"] not in ("muscle", "bone", "cartilage"):
                continue
            by_side: dict[tuple[str, float, float], list[int]] = {}
            reach = 50 if laid else 6
            low, high = m["verts"].min(0) - reach, m["verts"].max(0) + reach
            for i, tube in enumerate(self.tubes):
                name, other = tube["sourceName"], m["sourceName"]
                at = self.parts[i].pos
                only = None if laid else matches(ONLY, name)  # what is right at rest has to stay so in a pose too
                if only and not re.search(only[1], other) or matches(ENTERS, name, other) or not ((at > low) & (at < high)).all(1).any():
                    continue
                side = matches(SIDES, name, other)
                soft = matches(SOFT, name, other)
                far = matches(FARTHER_MM, name, other)
                by_side.setdefault((side[2] if side else "near", soft[2] if soft else 1.0, far[2] if far else MOST_MM), []).append(i)
            if by_side:
                obstacle, sides = Obstacle(m, skin), {key: np.isin(self.owner, which) for key, which in by_side.items()}
                self.obstacles.append((obstacle, m.get("name", m["sourceName"]), self._facing(obstacle, sides) if laid else sides))
        self.spared, spared = {}, {}
        if laid:  # what is missing at rest, where there was no room, may be missing in the poses
            for job in self._jobs():
                rows, _, missing = self._of(job, self.rest)
                spared[id(job[0]), job[1]] = np.zeros(n)
                np.maximum.at(spared[id(job[0]), job[1]], rows, missing)
        self.spared = spared

    def _facing(self, obstacle: Obstacle, sides: dict) -> dict:
        """The side of the sections that are left by the nearest way: at rest each has one, and keeps it."""
        out = {}
        for (side, soft, most), mine in sides.items():
            if side != "near":
                out[side, soft, max(most, MOST_IN_POSE_MM)] = mine
                continue
            axis = np.full(len(mine), -1)
            axis[mine] = obstacle.facing(self.rest[mine])
            for a in np.unique(axis[mine]):
                out[list(AXES)[a] if a >= 0 else "near", soft, MOST_IN_POSE_MM if a >= 0 else most] = mine & (axis == a)
        return out

    def _jobs(self) -> list[tuple]:
        return [(obstacle, key, mine) for obstacle, _, sides in self.obstacles for key, mine in sides.items()]

    def _of(self, job: tuple, p: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        obstacle, (side, soft, most), mine = job
        k = np.nonzero(mine)[0]
        rows, way, missing = obstacle(p[k], soft * self.radius[k] + GAP_MM, side, most)
        if self.spared:
            missing = missing - self.spared[id(obstacle), job[1]][k[rows]]
        return k[rows], way, missing

    def _pairs(self, pairs: np.ndarray, weight: np.ndarray):
        n = len(self.rest)
        i, j = pairs.T
        return coo_matrix((np.r_[weight, weight, -weight, -weight], (np.r_[i, j, i, j], np.r_[i, j, j, i])), shape=(n, n)).tocsr()

    def asked(self, p: np.ndarray, others: bool = True) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Every (section, way, missing) of the obstacles and, `others`, of the tubes that run into each other."""
        with ThreadPoolExecutor(self.threads) as pool:
            rows, ways, needs = map(list, zip(*pool.map(lambda job: self._of(job, p), self._jobs())))
        if others:
            pairs = cKDTree(p).query_pairs(8.0, output_type="ndarray")
            a, b = pairs.T
            apart = p[a] - p[b]
            distance = np.linalg.norm(apart, axis=1)
            low, high = np.minimum(self.owner[a], self.owner[b]), np.maximum(self.owner[a], self.owner[b])
            tied = np.array([(x, y) in self.joined for x, y in zip(low, high)], bool)
            need = self.radius[a] + self.radius[b] + GAP_MM - distance
            was = self.radius[a] + self.radius[b] + GAP_MM - np.linalg.norm(self.rest[a] - self.rest[b], axis=1)
            ok = (low != high) & ~tied & (need > 0) & (was < need - 0.05)  # only what the moves brought together
            way = apart[ok] / np.maximum(distance[ok], 1e-6)[:, None]
            rows += [a[ok], b[ok]]
            ways += [way, -way]
            needs += [0.5 * need[ok]] * 2
        return shared(np.concatenate(rows), np.vstack(ways), np.concatenate(needs))

    def settle(self, at: np.ndarray | None = None, start: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
        """The smoothest displacement of the sections, from `at` (their places at rest), that follows the routes and
        clears every obstacle. `start`: a displacement near it."""
        at = self.rest if at is None else at
        n, eye = len(at), identity(3)
        weight = self.share * self.pull
        base = kron(self.base + diags(weight), eye).tocsr()
        aim = (weight[:, None] * self.guess + self.aim).ravel()
        d = self.guess.copy() if start is None else start
        rows, way, need = self.asked(at)
        first = np.zeros(n)
        np.maximum.at(first, rows, need)
        for _ in range(ROUNDS):
            rows, way, need = self.asked(at + d)
            goal = (way * d[rows]).sum(1) + need  # way . d >= goal
            new = d
            for _ in range(12):
                on = (way * new[rows]).sum(1) < goal  # what holds is still short of its goal by a hair, and stays on
                r = (rows[on][:, None] * 3 + np.arange(3)).ravel()
                normals = coo_matrix((way[on].ravel(), (r, np.repeat(np.arange(on.sum()), 3))), shape=(3 * n, int(on.sum()))).tocsr()
                stiff = FIRM * diags(self.share[rows[on]])
                solved = splu((base + normals @ stiff @ normals.T).tocsc()).solve(aim + normals @ (stiff @ goal[on])).reshape(-1, 3)
                change = np.abs(solved - new).max()
                new = solved
                if change < SETTLED_MM:
                    break
            step = np.linalg.norm(new - d, axis=1)
            d = d + (new - d) * np.minimum(1.0, 6.0 / np.maximum(step, 1e-9))[:, None]
            if step.max() < 2 * SETTLED_MM:
                break
        rows, _, need = self.asked(at + d, others=False)
        left = np.zeros(n)
        np.maximum.at(left, rows, need)
        return d, {"before": first, "left": left}

    def clear(self, at: np.ndarray, posed: dict[str, np.ndarray], start: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
        """In a pose: what takes the sections from `at` back to the side of every muscle and bone they are on at rest.
        `posed`: the vertices of the obstacles that moved, by their name."""
        for obstacle, name, _ in self.obstacles:
            obstacle.move(posed.get(name, obstacle.rest))
        return self.settle(at, start)

    def place(self, d: np.ndarray) -> list[np.ndarray]:
        """The vertices of every tube once its sections have moved by `d`: each ring turned with the course, then the whole
        evened out as nearly rigid."""
        out = []
        for part, start in zip(self.parts, self.start):
            move, n = d[start:start + len(part.pos)], len(part.pos)
            if np.linalg.norm(move, axis=1).max(initial=0) < 0.05:
                out.append(None)
                continue
            i, j = part.edges.T
            put = part.pos + move
            was, now = part.pos[j] - part.pos[i], put[j] - put[i]
            run = np.zeros((n, 3, 3))
            for side in (i, j):
                np.add.at(run, side, now[:, :, None] * now[:, None, :])
            axis = np.linalg.eigh(run)[1][:, :, 2]
            axis *= np.where((axis * part.axis).sum(1) < 0, -1.0, 1.0)[:, None]
            links = np.bincount(part.edges.ravel(), minlength=n)
            axis[links == 0] = part.axis[links == 0]
            strain = np.linalg.norm(now, axis=1) / np.maximum(np.linalg.norm(was, axis=1), 0.3)
            length = np.where(links > 0, (np.bincount(i, strain, n) + np.bincount(j, strain, n)) / np.maximum(links, 1), 1.0)
            rows, cols, w = part.skin
            off = part.rest[rows] - part.pos[cols]
            off += ((length[cols] - 1) * (off * part.axis[cols]).sum(1))[:, None] * part.axis[cols]
            at = put[cols] + np.einsum("nij,nj->ni", shortest_turn(part.axis, axis)[cols], off)
            v = np.stack([np.bincount(rows, w * at[:, k], len(part.rest)) for k in range(3)], 1)
            out.append(NearlyRigid(part)(v, put, length)[part.inverse])
        return out


def between(part: Skeleton, over: list[Surface], under: list[Surface], skin: Surface) -> tuple[np.ndarray, np.ndarray]:
    """What takes the sections of a tube, straight in or out, to the gap between the deep face of the sheets `over` them
    and what lies `under` those; and where that is known (elsewhere it runs out along the tube)."""
    n = len(part.pos)
    inward = -skin.query(part.pos)[2]
    go = np.full(n, np.nan)
    for k in range(n):
        start = part.pos[k] - 25 * inward[k]
        sheet = np.concatenate([pierced(s.v, s.f, start, inward[k]) for s in over]) - 25
        sheet = sheet[sheet < 45]
        if not len(sheet):
            continue
        bed = np.concatenate([pierced(s.v, s.f, start, inward[k]) for s in under]) - 25
        room = part.radius[k] + GAP_MM
        low = sheet.max() + room
        high = bed[bed > sheet.max() - 3].min(initial=np.inf) - room
        go[k] = np.clip(0, low, high) if low < high else 0.5 * (low + high)
    known = np.isfinite(go)
    i, j = part.edges.T
    weight = 1 / np.maximum(np.linalg.norm(part.pos[i] - part.pos[j], axis=1), 0.5)
    ties = coo_matrix((np.r_[weight, weight, -weight, -weight], (np.r_[i, j, i, j], np.r_[i, j, j, i])), shape=(n, n)).tocsr()
    smooth = splu((diags(known + 1e-3) + 30.0 * ties).tocsc()).solve(np.where(known, go, 0.0))
    return smooth[:, None] * inward, known


def route(part: Skeleton, path: np.ndarray, free: bool) -> tuple[np.ndarray, np.ndarray]:
    """What takes the sections of a tube, from the one nearest the first point of `path` (its nearest end, if that is
    `free`) to the one nearest the last, onto the path, evenly spread; and which sections those are."""
    n = len(part.pos)
    i, j = part.edges.T
    graph = coo_matrix((np.linalg.norm(part.pos[i] - part.pos[j], axis=1), (i, j)), shape=(n, n)).tocsr()
    ends = np.nonzero(np.bincount(part.edges.ravel(), minlength=n) <= 1)[0]
    first = ends[np.argmin(np.linalg.norm(part.pos[ends] - path[0], axis=1))] if free else np.argmin(np.linalg.norm(part.pos - path[0], axis=1))
    last = np.argmin(np.linalg.norm(part.pos - path[-1], axis=1))
    far, back = dijkstra(graph, directed=False, indices=[int(first), int(last)])
    on = np.nonzero(far + back < far[last] + 2.0)[0]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    curve = CubicSpline(s / s[-1], path)
    return curve(far[on] / far[last]) - part.pos[on], on


NOTES = [
    (r"axillary (vein|artery)", "Trajeto recuado para trás do tendão do peitoral menor (na fonte a veia passa à frente dele)."),
    (r"cephalic", "Trajeto levado ao sulco deltopeitoral (na fonte a veia atravessa o peitoral maior)."),
    (r"lateral thoracic vein", "Trajeto levado à borda lateral do peitoral menor."),
    (r"axillary nerve", "Trajeto levado para a frente do subescapular e sob a sua borda inferior (na fonte o nervo atravessa o músculo)."),
    (r"radial nerve", "Trajeto levado para a frente do redondo maior e do grande dorsal e sob a borda inferior dos seus tendões (na fonte o nervo os atravessa)."),
    (r"lateral pectoral nerve", "Trajeto levado ao plano entre os dois peitorais (na fonte o nervo corre à frente do peitoral maior)."),
    (r"Pectoral branch", "Trajeto levado ao plano entre os dois peitorais (na fonte o ramo atravessa o peitoral menor)."),
    (r".", "Trajeto ajustado para fora dos músculos e ossos que ele não atravessa (na fonte passa por dentro deles)."),
]
NOTED_MM = 1.5  # a course that moves more than this says so in its card


def clear_courses(meshes: list[dict], skin: Surface, report: dict) -> None:
    courses = Courses(meshes, skin)
    d, found = courses.settle()
    size = np.linalg.norm(d, axis=1)
    moved = 0
    for i, (m, v) in enumerate(zip(courses.tubes, courses.place(d))):
        if v is None:
            continue
        m["verts"] = v
        if size[courses.start[i]:courses.start[i + 1]].max() > NOTED_MM:
            moved += 1
            m.setdefault("derived", matches(NOTES, m["sourceName"])[1])  # one that was laid anew already says so
    share = courses.share
    report["vesselsAndNerves"] = {
        "tubes": len(courses.tubes), "moved": moved, "largestMoveMm": round(float(size.max()), 1),
        "insideBeforeMm": round(float(share[found["before"] > 1].sum())), "insideAfterMm": round(float(share[found["left"] > 1].sum())),
        "deepestAfterMm": round(float(found["left"].max()), 1),
    }
