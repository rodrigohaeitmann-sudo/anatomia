"""Skin of the model: trunk, arms and the closures of the cuts (docs/plano-revisao-modelos.md, 1.1).

The donor's skin is one closed surface of the whole body. The model keeps the trunk with the base of the neck and the
root of the thighs, and both arms with the hands. The cuts are the zero level of smooth functions, so the triangles are
cut along a line instead of being kept or dropped whole:

  * neck: an oblique plane, from under the chin to the nape;
  * thighs: a horizontal plane just below the groin;
  * arms: a line from the axilla to the top of the shoulder, lateral to the acromion (where a sleeveless garment ends).
    Trunk and arm share this line, so with both shown the skin is continuous; views from the side hide the arm.

The borders of the neck and the thighs get the thickness of a slice of skin (a strip extruded inwards); those of the
arms do not, so that nothing shows along the line when trunk and arm are both on screen. Every border has a closure: a
smooth, slightly domed surface that keeps the hollow inside of the shell out of sight. The closures are not anatomy; the
app shows them with the opaque skin and hides them with the translucent one, through which the deep structures are seen.

The donor's arm lies against the chest, and her scanned skin has no axilla: it passes from one to the other in front and
behind, down to 165 mm below the shoulder joint. `axilla` adds the two faces that touch there (the inner face of the arm
and the side of the chest), so the arm poses can open the axilla. The app shows them only while the arm is raised.
"""
from __future__ import annotations

import numpy as np
import trimesh
from scipy.interpolate import PchipInterpolator
from scipy.sparse import coo_matrix, diags
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve
from scipy.spatial import Delaunay, cKDTree

SNAP_MM = 0.4  # vertices this close to a cut are moved onto it: no slivers along the border
ROUND_MM = 6.0  # rounding of the corners where two cuts meet
RIM_MM = 3.0  # the cut skin gets this thickness
NECK_POINT, NECK_NORMAL = np.array([0.0, -150.0, 1390.0]), np.array([0.0, -0.3400, 0.9404])
THIGH_Z = 690.0
# distance from the midline of the line between trunk and arm, by height: the air between them below the axilla (1158),
# the shoulder above it
ARM_LINE_Z = np.array([600.0, 690.0, 800.0, 850.0, 900.0, 950.0, 1000.0, 1060.0, 1110.0, 1140.0, 1158.0, 1200.0, 1250.0, 1300.0, 1360.0, 1420.0])
ARM_LINE_X = np.array([300.0, 290.0, 280.0, 265.0, 250.0, 225.0, 195.0, 180.0, 170.0, 163.0, 161.0, 165.5, 173.0, 181.0, 190.0, 197.0])
ARM_LINE = PchipInterpolator(ARM_LINE_Z, ARM_LINE_X)
CLOSURE_SPACING_MM = 5.0
DOME_MM = {"neck": 7.0, "thigh": 7.0, "armhole": 5.0}
AXILLA_TOP_Z = 1200.0  # top of the axilla with the arm at rest: over it the arm and the chest muscles touch
AXILLA_SPACING_MM = 3.0


def neck_field(p: np.ndarray) -> np.ndarray:
    """Signed distance to the neck cut (positive above it)."""
    return (p - NECK_POINT) @ NECK_NORMAL


def arm_field(p: np.ndarray) -> np.ndarray:
    """Distance beyond the line between trunk and arm (positive on the arm side)."""
    return np.abs(p[:, 0]) - ARM_LINE(np.clip(p[:, 2], ARM_LINE_Z[0], ARM_LINE_Z[-1]))


def trunk_field(p: np.ndarray) -> np.ndarray:
    """Negative on the trunk: a soft maximum of the neck, thigh and arm cuts."""
    terms = np.stack([THIGH_Z - p[:, 2], neck_field(p), arm_field(p)], 1)
    top = terms.max(1)
    return top + ROUND_MM * np.log(np.exp((terms - top[:, None]) / ROUND_MM).sum(1))


def push_off(s: np.ndarray) -> np.ndarray:
    """Values close to a cut, moved off it (for meshes whose vertices stay where they are)."""
    return np.where(np.abs(s) < SNAP_MM, np.where(s < 0, -SNAP_MM, SNAP_MM), s)


def settle(verts: np.ndarray, normals: np.ndarray, field) -> tuple[np.ndarray, np.ndarray]:
    """Moves the vertices that lie within SNAP_MM of the cut onto it, along the skin (at most 1 mm). Returns the vertices
    and the values of the field, zero on the cut."""
    v, s = verts.copy(), field(verts)
    near = np.nonzero(np.abs(s) < SNAP_MM)[0]
    p, n, h = v[near], normals[near], 0.05
    for _ in range(3):
        slope = np.stack([(field(p + e) - field(p - e)) / (2 * h) for e in h * np.eye(3)], 1)
        slope -= (slope * n).sum(1, keepdims=True) * n
        p = p - (field(p) / np.maximum((slope**2).sum(1), 1e-6))[:, None] * slope
    good = np.linalg.norm(p - v[near], axis=1) < 1.0
    v[near[good]] = p[good]
    s[near] = np.where(good, 0.0, push_off(s[near]))
    return v, s


def clip_mesh(verts: np.ndarray, faces: np.ndarray, s: np.ndarray, attribute: np.ndarray | None = None, field=None, flat: bool = True):
    """Keeps the part of the mesh where s < 0, cutting the triangles that cross s = 0 along that level (winding kept;
    vertices with s = 0 lie on the border). `attribute`: per-vertex values carried to the new vertices (normals). `field`:
    the function behind s, to put the new vertices on its zero level instead of on the linear estimate. `flat`: whether
    this side keeps the triangles that lie on the cut with their three corners."""
    sign = np.sign(s).astype(int)
    lowest, highest = sign[faces].min(1), sign[faces].max(1)
    out = [faces[(highest <= 0) & ((lowest < 0) | flat)]]
    parents: list[tuple[int, int, float]] = []
    cache: dict[tuple[int, int], int] = {}

    def cut(a: int, b: int) -> int:
        key = (a, b) if a < b else (b, a)
        if key not in cache:
            cache[key] = len(verts) + len(parents)
            parents.append((*key, s[key[0]] / (s[key[0]] - s[key[1]])))
        return cache[key]

    for face in faces[(lowest < 0) & (highest > 0)]:
        ring = []
        for a, b in zip(face, np.roll(face, -1)):
            if sign[a] <= 0:
                ring.append(a)
            if sign[a] * sign[b] < 0:
                ring.append(cut(a, b))
        out.append(np.array([[ring[0], ring[k], ring[k + 1]] for k in range(1, len(ring) - 1)]))
    a, b = np.array([p[0] for p in parents], int), np.array([p[1] for p in parents], int)
    t = np.array([p[2] for p in parents], float)
    if field is not None and len(a):
        lo, hi, start = np.zeros(len(a)), np.ones(len(a)), np.sign(field(verts[a]))
        for _ in range(12):
            value = field(verts[a] + t[:, None] * (verts[b] - verts[a]))
            before = np.sign(value) == start
            lo, hi = np.where(before, t, lo), np.where(before, hi, t)
            t = (lo + hi) / 2
    t = t.reshape(-1, 1)

    def extended(x: np.ndarray) -> np.ndarray:
        return np.vstack([x, x[a] + t * (x[b] - x[a])]) if len(a) else x

    v, f = extended(verts), np.vstack(out)
    if not np.isfinite(v).all():
        raise SystemExit("clip: non-finite vertex")
    used = np.unique(f)
    remap = np.full(len(v), -1)
    remap[used] = np.arange(len(used))
    if attribute is None:
        return v[used], remap[f]
    return v[used], remap[f], extended(attribute)[used]


def unit(n: np.ndarray) -> np.ndarray:
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def border_edges(faces: np.ndarray) -> np.ndarray:
    """Directed edges held by one face only."""
    directed = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    _, inverse, counts = np.unique(np.sort(directed, axis=1), axis=0, return_inverse=True, return_counts=True)
    return directed[counts[inverse.ravel()] == 1]


def border_loops(faces: np.ndarray) -> list[np.ndarray]:
    """Closed borders of the mesh, as ordered vertex indices (in the direction of the faces that hold them)."""
    follow = {int(a): int(b) for a, b in border_edges(faces)}
    loops = []
    while follow:
        start, current = next(iter(follow.items()))
        loop = [start]
        del follow[start]
        while current != start:
            loop.append(current)
            current = follow.pop(current)
        loops.append(np.array(loop))
    return loops


def add_rim(verts: np.ndarray, faces: np.ndarray, normals: np.ndarray, which: np.ndarray, depth: float = RIM_MM):
    """The borders through the vertices `which` are extruded `depth` mm inwards in a strip of the same mesh: the cut reads
    as a slice of skin."""
    border = border_edges(faces)
    border = border[np.isin(border, which).all(1)]
    ring = np.unique(border)
    inner = np.full(len(verts), -1)
    inner[ring] = len(verts) + np.arange(len(ring))
    a, b = border[:, 0], border[:, 1]  # the skin face holds a -> b; the strip continues past that edge with b -> a
    strip = np.vstack([np.stack([b, a, inner[a]], 1), np.stack([b, inner[a], inner[b]], 1)])
    return np.vstack([verts, verts[ring] - depth * normals[ring]]), np.vstack([faces, strip]), np.vstack([normals, normals[ring]])


def closure(loop: np.ndarray, outward: np.ndarray, dome: float) -> tuple[np.ndarray, np.ndarray]:
    """Smooth surface spanning a closed border: a membrane over the border with a uniform load that lifts its middle by
    `dome` mm towards `outward`. The vertices of the border come first, in their order."""
    from shapely import contains_xy
    from shapely.geometry import Polygon

    centre = loop.mean(0)
    _, _, axes = np.linalg.svd(loop - centre, full_matrices=False)
    normal = axes[2] * np.sign(axes[2] @ outward)
    x = axes[0]
    y = np.cross(normal, x)
    flat = np.stack([(loop - centre) @ x, (loop - centre) @ y], 1)
    height = (loop - centre) @ normal
    polygon = Polygon(flat)
    if not polygon.is_valid:
        raise SystemExit("closure: the border crosses itself in its plane")
    lo, hi = flat.min(0), flat.max(0)
    h = CLOSURE_SPACING_MM
    rows = np.arange(lo[1], hi[1] + h, h * np.sqrt(3) / 2)
    grid = np.vstack([np.stack([np.arange(lo[0], hi[0] + h, h) + (h / 2 if i % 2 else 0), np.full(len(np.arange(lo[0], hi[0] + h, h)), r)], 1) for i, r in enumerate(rows)])
    inner = polygon.buffer(-0.55 * h)
    grid = grid[contains_xy(inner, grid[:, 0], grid[:, 1])]
    points = np.vstack([flat, grid])
    triangles = Delaunay(points).simplices
    mid = points[triangles].mean(1)
    triangles = triangles[contains_xy(polygon, mid[:, 0], mid[:, 1])]
    a, b, c = points[triangles[:, 0]], points[triangles[:, 1]], points[triangles[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    triangles = np.where((area < 0)[:, None], triangles[:, ::-1], triangles)[np.abs(area) > 1e-6]
    n, m = len(points), len(flat)
    w = coo_matrix((np.ones(3 * len(triangles)), (triangles.ravel(), triangles[:, [1, 2, 0]].ravel())), shape=(n, n))
    w = ((w + w.T) > 0).astype(float).tocsr()
    lap = diags(np.asarray(w.sum(1)).ravel()) - w
    free = np.arange(m, n)
    a_ff = lap[free][:, free].tocsc()
    membrane = spsolve(a_ff, -lap[free][:, :m] @ height)
    load = spsolve(a_ff, np.ones(len(free)))
    z = np.r_[height, membrane + dome * load / max(load.max(), 1e-12)]
    v = centre + points[:, :1] * x + points[:, 1:2] * y + z[:, None] * normal
    missing = len({tuple(sorted(e)) for e in zip(range(m), np.roll(np.arange(m), -1))} - {tuple(sorted(e)) for e in border_edges(triangles).tolist()})
    if missing:
        raise SystemExit(f"closure: {missing} border edges are not in the triangulation")
    return v, triangles


def axilla(loop: np.ndarray, chest: np.ndarray, limb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The surface where the skins of the arm and the chest touch at rest, on the left side: a sheet across the body from
    the groove in front to the groove behind, bounded by the line of the arm (`loop`, its vertices are kept) and, above,
    by the top of the axilla. It runs midway between the muscles of the chest and the limb (`chest`, `limb`: their
    vertices). Faces look away from the chest."""
    from shapely import contains_xy
    from shapely.geometry import Polygon

    low = loop[:, 2] < AXILLA_TOP_Z
    start = int(np.nonzero(low & ~np.roll(low, 1))[0][0])
    run = np.roll(loop, -start, axis=0)[: int(low.sum())]
    if not (run[:, 2] < AXILLA_TOP_Z).all():
        raise SystemExit("axilla: the line of the arm goes under the top more than once")
    n_arc = int(np.linalg.norm(run[0] - run[-1]) / AXILLA_SPACING_MM)
    t = np.arange(1, n_arc)[:, None] / n_arc
    arc = run[-1] + t * (run[0] - run[-1])  # back from the end of the line to its start
    outline = np.vstack([run, arc])
    polygon = Polygon(outline[:, 1:])
    if not polygon.is_valid:
        raise SystemExit("axilla: the outline crosses itself")
    h = AXILLA_SPACING_MM
    lo, hi = outline[:, 1:].min(0), outline[:, 1:].max(0)
    columns = np.arange(lo[0], hi[0] + h, h)
    rows = np.arange(lo[1], hi[1] + h, h * np.sqrt(3) / 2)
    grid = np.vstack([np.stack([columns + (h / 2 if i % 2 else 0), np.full(len(columns), r)], 1) for i, r in enumerate(rows)])
    grid = grid[contains_xy(polygon.buffer(-0.55 * h), grid[:, 0], grid[:, 1])]
    flat = np.vstack([outline[:, 1:], grid])
    triangles = Delaunay(flat).simplices
    mid = flat[triangles].mean(1)
    triangles = triangles[contains_xy(polygon, mid[:, 0], mid[:, 1])]
    a, b, c = flat[triangles[:, 0]], flat[triangles[:, 1]], flat[triangles[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    triangles = np.where((area < 0)[:, None], triangles[:, ::-1], triangles)[np.abs(area) > 1e-6]  # normals towards +x
    # x: smooth, held at the line of the arm, midway between the chest and the limb where both are near
    reach = 4.5
    x = np.full(len(flat), np.nan)
    side = [cKDTree(points[:, 1:]) for points in (chest, limb)]
    for i, q in enumerate(flat):
        c_near, l_near = chest[side[0].query_ball_point(q, reach), 0], limb[side[1].query_ball_point(q, reach), 0]
        if len(c_near) and len(l_near) and l_near.min() - c_near.max() < 40:
            x[i] = (c_near.max() + l_near.min()) / 2
    n, m = len(flat), len(run)
    w = coo_matrix((np.ones(3 * len(triangles)), (triangles.ravel(), triangles[:, [1, 2, 0]].ravel())), shape=(n, n))
    w = ((w + w.T) > 0).astype(float).tocsr()
    lap = diags(np.asarray(w.sum(1)).ravel()) - w
    known = np.isfinite(x)
    system = (lap.T @ lap + diags(np.where(known, 0.15, 1e-6))).tocsr()
    rhs = np.where(known, 0.15 * np.nan_to_num(x), 0.0)
    free = np.arange(m, n)
    solved = np.r_[run[:, 0], np.zeros(n - m)]
    solved[free] = spsolve(system[free][:, free].tocsc(), rhs[free] - system[free][:, :m] @ run[:, 0])
    return np.column_stack([solved, flat]), triangles


def skin_pieces(verts: np.ndarray, faces: np.ndarray, chest: np.ndarray | None = None, limb: np.ndarray | None = None) -> dict[str, dict]:
    """Trunk, arms and closures from the whole skin (source frame), and the two faces of the left axilla when the muscles
    around it are given. Normals are those of the uncut skin, so the light runs across the line between trunk and arm
    without a break."""
    normals = np.asarray(trimesh.Trimesh(verts, faces, process=False).vertex_normals)
    verts, s = settle(verts, normals, trunk_field)
    v, f, n = largest(*clip_mesh(verts, faces, s, normals, trunk_field))
    pieces: dict[str, dict] = {}
    loops = border_loops(f)
    names, rims = {}, []
    for loop in loops:
        c = v[loop].mean(0)
        side = "left" if c[0] > 0 else "right"
        if len(loop) < 20:
            raise SystemExit(f"trunk skin: unexpected small border at {c.round()}")
        if abs(c[0]) < 30:
            name, kind, out = "neck", "neck", NECK_NORMAL
        elif c[2] < THIGH_Z + 60:
            name, kind, out = f"thigh-{side}", "thigh", np.array([0, 0, -1.0])
        else:
            name, kind, out = f"armhole-{side}", "armhole", np.array([np.sign(c[0]), 0, 0])
        names[name] = len(loop)
        if kind != "armhole":
            rims.append(loop)
        cv, cf = closure(v[loop], out, DOME_MM[kind])
        pieces[f"closure-{name}"] = {"verts": cv, "faces": cf, "normals": None}
        if name == "armhole-left" and chest is not None:
            av, af = axilla(v[loop], chest, limb)
            pieces["axilla-left-chest"] = {"verts": av, "faces": af, "normals": None}
            pieces["axilla-left-arm"] = {"verts": av.copy(), "faces": af[:, ::-1].copy(), "normals": None}
    if set(names) != {"neck", "thigh-left", "thigh-right", "armhole-left", "armhole-right"}:
        raise SystemExit(f"trunk skin: unexpected borders {names}")
    pieces["trunk"] = dict(zip(("verts", "faces", "normals"), add_rim(v, f, unit(n), np.concatenate(rims))))
    # the arms: what the same line leaves on the other side
    for side, sign in (("left", 1.0), ("right", -1.0)):
        region = np.where((arm_field(verts) > -30) & (verts[:, 0] * sign > 0) & (neck_field(verts) < 60), -s, 50.0)
        # vertices of the legs and the head are beyond other cuts: keep them out
        region = np.where((THIGH_Z - verts[:, 2] > -5) | (neck_field(verts) > 0), 50.0, region)
        av, af, an = largest(*clip_mesh(verts, faces, region, normals, trunk_field, flat=False))
        borders = [len(loop) for loop in border_loops(af)]
        if len(borders) != 1:
            raise SystemExit(f"{side} arm: {len(borders)} borders {borders}")
        pieces[f"arm-{side}"] = {"verts": av, "faces": af, "normals": unit(an)}
    return pieces


def largest(v: np.ndarray, f: np.ndarray, n: np.ndarray):
    """The largest connected piece (the cuts can leave crumbs)."""
    g = coo_matrix((np.ones(3 * len(f)), (f.ravel(), f[:, [1, 2, 0]].ravel())), shape=(len(v),) * 2)
    _, label = connected_components(g, directed=False)
    keep = label == np.bincount(label).argmax()
    remap = np.cumsum(keep) - 1
    return v[keep], remap[f[keep[f[:, 0]]]], n[keep]
