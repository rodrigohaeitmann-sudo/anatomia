"""The nipple-areola complex of the model (docs/plano-revisao-modelos.md, 1.6).

The complex of the HRA reference organ is a plate 26 mm wide lying on the skin, with a conical nipple 10 mm wide and
eleven separate tubercles. Carried by the map of the breast it was pulled out of shape with the skin (65 x 39 mm, its
nipple a flat oval, in gigantomastia), and its border was a step. Only its place is kept: the tip of each nipple, which is
also the origin of the breast charts. The rest is laid on the skin of the breast as it stands in every state:

  * the areola is a circle about the nipple, painted on the skin by the viewer (src/lib/skinShader.ts) with its relief and
    the glands of Montgomery: AREOLA_MM across, measured from the nipple in a straight line (on a rounded breast every
    point of it is then as far from the nipple along the skin);
  * the nipple is a mesh of its own, as tall and as wide in every state but for NIPPLE_SCALE, rising from the skin
    without a step: it stands on the skin, it is not stretched with it;
  * under the areola lies its plate, dermis and smooth muscle: what is seen of the areola when the skin is hidden or cut;
  * the ducts end in the nipple: near it they go with it, not with the map (`Complex.gather`), and round it they pass under
    the plate (`under_plate`).

`Complex` holds the frame of every state (centre on the skin, lateral, up and outward axes), the radius of the areola, the
scale of the nipple and the height of the skin over the plane of the frame, on a polar grid. Rays are straight distances
from the centre, as in the shader. build_hybrid_model.py builds the two meshes at rest, build_breast.py writes the states
(`nac` in breastModel.json) and src/lib/breastMap.ts carries the meshes with them (NippleAreola, the mirror of `carry`).

Sizes: the mean areola of 600 breasts is 40 mm across and the mean nipple 13 mm wide and 9 mm tall (Sanuki, Fukuma and
Uchida, Aesthetic Plast Surg 2009;33:295-297). The areola of the larger breasts is that of the surgical cases
(build_mammaplasty.py, CASES): drawn sizes, no series was found for them.
"""
from __future__ import annotations

import numpy as np
from scipy.interpolate import LinearNDInterpolator, PchipInterpolator

STATE_IDS = ("rest", "ptose-1", "ptose-2", "ptose-3", "g3", "g4", "referencia")
AREOLA_MM = {"rest": 40.0, "ptose-1": 50.0, "ptose-2": 56.0, "ptose-3": 65.0, "g3": 75.0, "g4": 90.0, "referencia": 40.0}
NIPPLE_SCALE = {"rest": 1.0, "ptose-1": 1.03, "ptose-2": 1.06, "ptose-3": 1.12, "g3": 1.18, "g4": 1.28, "referencia": 1.0}

# Tips of the nipples of the HRA model (mm, viewer frame) as measured on the model shipped until December 2026: the origin
# of the breast charts. Kept as numbers because the meshes they were measured on are no longer in the model;
# build_hybrid_model.py checks them against the source (the top is round: vertices 0.2 mm apart are as far out).
NIPPLE_TIP = {"op": (-70.39048801, -13.30908474, 136.27770066), "contra": (153.58154712, -12.33477961, 136.20389137)}
TIP_TOLERANCE_MM = 0.5
# x and z of the axis of the breast charts (build_breast.trunk_axis): the complex stands where the radius of the chart
# through the tip meets the skin
CHART_AXIS = (42.4, -20.3)
# radius of the areola of HRA on the chart of the operated breast: the branches drawn in build_breast_anatomy.py end there,
# under the areola
SOURCE_AREOLA_R = 12.509021

RINGS, SECTORS = 16, 36  # of the polar grid of the skin
REACH = 1.15  # it goes this far, in radii of the areola

# Nipple: radius and height over the skin, from the skirt, which goes under the skin, to the middle of the tip (mm)
PROFILE = np.array([
    (11.6, -0.95), (11.1, -0.4), (10.4, -0.12), (9.5, -0.02), (8.7, 0.09), (8.0, 0.28), (7.4, 0.66), (6.97, 1.25), (6.65, 2.1),
    (6.45, 3.1), (6.3, 4.2), (6.1, 5.15), (5.65, 6.0), (4.85, 6.6),
    (3.7, 7.0), (2.3, 7.08), (1.1, 6.92), (0.0, 6.8),
])
NIPPLE_RINGS, NIPPLE_SECTORS = 24, 44
FOOT_R, STANDS_MM = 6.9, 1.6  # where the nipple rises from its skirt, and the height from which it is one rigid piece
# Plate: its upper face lies PLATE_UNDER below the skin, clear of the facets of the skin mesh, and PLATE_DIP deeper at the
# border; its thickness goes from PLATE_MM to PLATE_EDGE_MM at the border
PLATE_UNDER, PLATE_DIP, PLATE_MM, PLATE_EDGE_MM = 0.6, 0.4, 2.4, 0.8
PLATE_RINGS, PLATE_SECTORS = 11, 48
NORMAL_STEP = 0.5  # mm: the normal of the skin is taken from points this far away
# Ducts: those within the first distance of the centre of the areola go with the nipple, from the second on with the breast
GATHERED = (8.0, 32.0)  # mm, at rest
DUCT_NECK = (4.6, 6.8)  # mm from the axis of the nipple: inside the first they may rise into it, past the second not
DUCT_UNDER, DUCT_ROOM = 3.4, 14.0  # mm under the skin: the least past the neck, and the depth that it leaves as it is
PLATE_ROUNDS = 8


def catmull(p0, p1, p2, p3, t):
    """Catmull-Rom between p1 and p2 (as breastMap.ts samples its grids)."""
    return p1 + 0.5 * t * (p2 - p0 + t * (2 * p0 - 5 * p1 + 4 * p2 - p3 + t * (3 * (p1 - p2) + p3 - p0)))


class Frame:
    """The complex of one breast in one state."""

    def __init__(self, centre: np.ndarray, axes: np.ndarray, radius: float, scale: float, heights: np.ndarray) -> None:
        self.c, self.axes = np.asarray(centre, float), np.asarray(axes, float)  # rows: lateral, up, outward
        self.radius, self.scale, self.heights = float(radius), float(scale), np.asarray(heights, float)

    @property
    def outward(self) -> np.ndarray:
        return self.axes[2]

    def local(self, points: np.ndarray) -> np.ndarray:
        return (np.asarray(points, float) - self.c) @ self.axes.T

    def model(self, local: np.ndarray) -> np.ndarray:
        return self.c + np.asarray(local, float) @ self.axes

    def height(self, rho: np.ndarray, theta: np.ndarray) -> np.ndarray:
        """Height of the skin over the plane of the frame at the distance rho from the centre."""
        return polar_height(self.heights, REACH * self.radius, rho, theta)

    def surface(self, rho: np.ndarray, theta: np.ndarray) -> np.ndarray:
        """The skin at the straight distance rho from the centre (local)."""
        z = self.height(rho, theta)
        flat = np.sqrt(np.maximum(rho**2 - z**2, 0.0))
        return np.stack([flat * np.cos(theta), flat * np.sin(theta), z], -1)

    def normal(self, rho: np.ndarray, theta: np.ndarray) -> np.ndarray:
        """Its outward normal there (local)."""
        rho = np.maximum(rho, NORMAL_STEP)
        turn = NORMAL_STEP / rho
        n = np.cross(self.surface(rho + NORMAL_STEP, theta) - self.surface(rho - NORMAL_STEP, theta), self.surface(rho, theta + turn) - self.surface(rho, theta - turn))
        return n / np.linalg.norm(n, axis=-1, keepdims=True)


def polar_height(heights: np.ndarray, reach: float, rho: np.ndarray, theta: np.ndarray) -> np.ndarray:
    """`heights` (RINGS + 1, SECTORS) at (rho, theta), Catmull-Rom both ways; the ring before the centre is the first one,
    half a turn on; past the grid its last slope goes on."""
    rings, sectors = heights.shape[0] - 1, heights.shape[1]
    x = np.asarray(rho, float) / reach * rings
    over = np.maximum(x - rings, 0.0)
    x = np.clip(x, 0.0, rings)
    i = np.minimum(np.floor(x).astype(int), rings - 1)
    t = x - i
    y = np.mod(np.asarray(theta, float) / (2 * np.pi) * sectors, sectors)
    j = np.minimum(np.floor(y).astype(int), sectors - 1)
    s = y - j

    def ring(k: np.ndarray) -> np.ndarray:
        before, past = k < 0, k > rings
        turn = np.where(before, sectors // 2, 0)
        row = np.where(before, -k, np.where(past, rings, k))
        value = catmull(*(heights[row, (j + d + turn) % sectors] for d in (-1, 0, 1, 2)), s)
        if past.any():  # linear past the last ring
            last = catmull(*(2 * heights[rings, (j + d) % sectors] - heights[rings - 1, (j + d) % sectors] for d in (-1, 0, 1, 2)), s)
            value = np.where(past, last, value)
        return value

    value = catmull(ring(i - 1), ring(i), ring(i + 1), ring(i + 2), t)
    if np.any(over > 0):
        value = value + over * (ring(np.full_like(i, rings)) - ring(np.full_like(i, rings - 1)))
    return value


class Complex:
    """The nipple-areola complex of one breast: its frame in every state (STATE_IDS)."""

    def __init__(self, frames: list[Frame]) -> None:
        self.frames = frames

    def carry(self, points: np.ndarray, part: str, k: int) -> np.ndarray:
        """Points of the nipple or of the plate (mm, at rest) in state k (0 = rest)."""
        rest, state = self.frames[0], self.frames[k]
        carry = nipple_carry if part == "nipple" else plate_carry
        return state.model(carry(rest.local(points), rest, state))

    def gather(self, points: np.ndarray, moved: np.ndarray, k: int) -> np.ndarray:
        """Points of the ducts (mm, at rest) in state k, given where the map of the breast takes them: those near the nipple
        go with it."""
        with_it = 1 - smooth01((np.linalg.norm(self.frames[0].local(points), axis=1) - GATHERED[0]) / (GATHERED[1] - GATHERED[0]))
        near = with_it > 0
        out = np.array(moved, float)
        out[near] += with_it[near, None] * (self.carry(points[near], "nipple", k) - out[near])
        return out


def smooth01(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def under_plate(points: np.ndarray, frame: Frame) -> np.ndarray:
    """Points of the ducts (mm, at rest): past the neck of the nipple they stay under the plate of the areola, those less than
    DUCT_ROOM deep moving closer together (the tubes stay round, a little flatter)."""
    local = frame.local(points)
    flat, theta = np.hypot(local[:, 0], local[:, 1]), np.arctan2(local[:, 1], local[:, 0])
    rho = flat
    for _ in range(4):
        rho = np.sqrt(flat**2 + frame.height(np.minimum(rho, REACH * frame.radius), theta) ** 2)
    under = frame.height(np.minimum(rho, REACH * frame.radius), theta) - local[:, 2]
    share = smooth01((flat - DUCT_NECK[0]) / (DUCT_NECK[1] - DUCT_NECK[0])) * (1 - smooth01((flat - frame.radius) / (0.4 * frame.radius)))
    # what would lie at the skin goes DUCT_UNDER under it, what lies DUCT_ROOM deep stays
    down = np.where(under < DUCT_ROOM, DUCT_UNDER * (DUCT_ROOM - np.maximum(under, 0.0)) / DUCT_ROOM + np.maximum(-under, 0.0), 0.0)
    local[:, 2] -= share * down
    return frame.model(local)


def nipple_carry(local: np.ndarray, rest: Frame, state: Frame) -> np.ndarray:
    """Local points of the nipple at rest, over the skin of `state`: it stands along the axis of the frame, its distances to
    the centre and its heights over the skin by its scale."""
    grown = state.scale / rest.scale
    q = np.hypot(local[:, 0], local[:, 1])
    theta = np.arctan2(local[:, 1], local[:, 0])
    rho = q
    for _ in range(4):
        rho = np.sqrt(q**2 + rest.height(rho, theta) ** 2)
    above = local[:, 2] - rest.height(rho, theta)
    placed = state.surface(rho * grown, theta)
    placed[:, 2] += above * grown
    return placed


def plate_carry(local: np.ndarray, rest: Frame, state: Frame) -> np.ndarray:
    """Local points of the plate at rest, under the skin of `state`: as deep under it, at a distance to the centre that
    grows with the areola."""
    foot = local
    rho = np.linalg.norm(local, axis=1)
    for _ in range(PLATE_ROUNDS):  # the point of the skin over each one
        q = np.hypot(foot[:, 0], foot[:, 1])
        theta = np.arctan2(foot[:, 1], foot[:, 0])
        rho = np.sqrt(q**2 + rest.height(rho, theta) ** 2)
        n = rest.normal(rho, theta)
        above = ((local - rest.surface(rho, theta)) * n).sum(1)
        foot = local - above[:, None] * n
    rho = rho * state.radius / rest.radius
    return state.surface(rho, theta) + above[:, None] * state.normal(rho, theta)


def frame_on(v: np.ndarray, f: np.ndarray, centre: np.ndarray, radius: float, scale: float, lateral: float, away: np.ndarray) -> Frame:
    """The frame of the skin (v, f) at a point of it. The outward axis is the mean normal of the skin round the centre
    (weighted towards it, on the side of `away`); `lateral`: the sign of x towards the arm."""
    p = v[f]
    normals = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    weight = np.exp(-(np.linalg.norm(p.mean(1) - centre, axis=1) / (0.45 * radius)) ** 2)
    n = (normals * weight[:, None]).sum(0)
    n /= np.linalg.norm(n)
    if n @ away < 0:
        n = -n
    up = np.array([0.0, 1.0, 0.0]) - n[1] * n
    up /= np.linalg.norm(up)
    side = np.cross(up, n)
    side *= np.sign(side[0]) * lateral
    axes = np.stack([side, up, n])
    return Frame(centre, axes, radius, scale, polar_heights(v, centre, axes, radius))


def polar_heights(points: np.ndarray, centre: np.ndarray, axes: np.ndarray, radius: float) -> np.ndarray:
    """The height of a surface given by its points over the plane of a frame, on the polar grid: straight distance from the
    centre and heading in the plane."""
    local = (points - centre) @ axes.T
    rho = np.linalg.norm(local, axis=1)
    near = rho < 1.35 * REACH * radius
    flat = np.hypot(local[near, 0], local[near, 1])
    to_plane = np.divide(rho[near], flat, out=np.zeros_like(flat), where=flat > 1e-9)
    field = LinearNDInterpolator(local[near, :2] * to_plane[:, None], local[near, 2])
    r = REACH * radius * np.arange(RINGS + 1) / RINGS
    a = 2 * np.pi * np.arange(SECTORS) / SECTORS
    heights = field(np.outer(r, np.cos(a)), np.outer(r, np.sin(a)))
    heights[0] = 0.0
    if np.isnan(heights).any():
        raise SystemExit(f"nipple-areola complex: the skin does not reach {REACH * radius:.0f} mm from the nipple")
    return heights


# ---- meshes, at rest ---------------------------------------------------------------------------------------------------
def polar_faces(rings: int, sectors: int) -> np.ndarray:
    """Faces of a grid of rings (outside to inside), `sectors` points each."""
    i, j = (a.ravel() for a in np.meshgrid(np.arange(rings - 1), np.arange(sectors), indexing="ij"))
    j1 = (j + 1) % sectors
    return np.r_[np.c_[i * sectors + j, i * sectors + j1, (i + 1) * sectors + j], np.c_[i * sectors + j1, (i + 1) * sectors + j1, (i + 1) * sectors + j]]


def nipple_local() -> tuple[np.ndarray, np.ndarray]:
    """The nipple over a flat skin: (distance from the centre, heading, height over the skin) and faces, outward. A little
    irregular, as nipples are: not a turned piece."""
    along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(PROFILE, axis=0), axis=1))]
    curve = PchipInterpolator(along, PROFILE)
    s = np.linspace(0, along[-1], NIPPLE_RINGS + 1)[:-1]
    ring = curve(s)
    a = 2 * np.pi * np.arange(NIPPLE_SECTORS) / NIPPLE_SECTORS
    body = np.clip(ring[:, 1] / 2.0, 0, 1)[:, None]  # the skirt stays round and tangent to the skin
    r = ring[:, :1] * (1 + body * (0.022 * np.cos(2 * a + 0.6) + 0.018 * np.cos(3 * a + 2.1) + 0.012 * np.cos(5 * a + 4.0)))
    h = np.repeat(ring[:, 1:], NIPPLE_SECTORS, 1)
    # the papillae of its top and the openings of the ducts between them: soft lumps, 2 to 3 mm apart
    gen = np.random.default_rng(7)
    lumps = np.array([(x, y) for x in np.arange(-6.6, 6.7, 2.4) for y in np.arange(-6.6, 6.7, 2.4)]) + gen.uniform(-0.6, 0.6, (36, 2))
    size = gen.uniform(0.16, 0.34, 36)
    x, y = r * np.cos(a), r * np.sin(a)
    relief = (size * np.exp(-((x[..., None] - lumps[:, 0]) ** 2 + (y[..., None] - lumps[:, 1]) ** 2) / 1.0)).sum(-1) - 0.12
    h = h + relief * np.clip((ring[:, 1:] - 4.5) / 1.5, 0, 1)
    middle = np.array([[0.0, 0.0, PROFILE[-1, 1] - 0.1]])
    under = np.array([[0.0, 0.0, PROFILE[0, 1] - 0.3]])  # closes it below, for the section tool
    pts = np.vstack([np.stack([r, np.broadcast_to(a, r.shape), h], -1).reshape(-1, 3), middle, under])
    n, last = NIPPLE_SECTORS, (NIPPLE_RINGS - 1) * NIPPLE_SECTORS
    j = np.arange(n)
    j1 = (j + 1) % n
    tip, base = len(pts) - 2, len(pts) - 1
    faces = np.vstack([polar_faces(NIPPLE_RINGS, n), np.c_[last + j, last + j1, np.full(n, tip)], np.c_[j1, j, np.full(n, base)]])
    return pts, faces


def plate_local(radius: float) -> tuple[np.ndarray, np.ndarray]:
    """The plate of the areola over a flat skin: (distance, heading, height, below 0) and faces, outward."""
    r = radius * np.r_[np.linspace(1.0, 0.94, 2), np.linspace(0.85, 0.08, PLATE_RINGS - 2)]
    a = 2 * np.pi * np.arange(PLATE_SECTORS) / PLATE_SECTORS
    thick = PLATE_EDGE_MM + (PLATE_MM - PLATE_EDGE_MM) * np.clip((1 - r / radius) / 0.35, 0, 1) ** 0.5
    under = PLATE_UNDER + PLATE_DIP * (r / radius) ** 3
    ring = lambda h: np.stack([np.repeat(r, len(a)), np.tile(a, len(r)), np.repeat(h, len(a))], 1)  # noqa: E731
    top, bottom = ring(-under), ring(-under - thick)
    n, count = PLATE_SECTORS, len(r) * PLATE_SECTORS
    j = np.arange(n)
    j1 = (j + 1) % n
    pts = np.vstack([top, bottom, [[0, 0, -PLATE_UNDER], [0, 0, -PLATE_UNDER - PLATE_MM]]])
    grid = polar_faces(len(r), n)
    last = (len(r) - 1) * n
    faces = np.vstack([
        grid, grid[:, ::-1] + count,
        np.c_[last + j, last + j1, np.full(n, 2 * count)], np.c_[last + j1, last + j, np.full(n, 2 * count + 1)] + np.r_[count, count, 0],
        np.c_[j1, j, j + count], np.c_[j1, j + count, j1 + count],
    ])
    return pts, faces


def laid(frame: Frame, polar: np.ndarray, faces: np.ndarray, upright: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """A mesh given over a flat skin, laid on the skin of a frame (mm, viewer frame), its faces outward: `upright`, its
    heights along the axis of the frame (nipple), or else along the normal of the skin (plate)."""
    rho, theta, above = polar.T
    points = frame.model(frame.surface(rho, theta) + above[:, None] * (np.array([0.0, 0.0, 1.0]) if upright else frame.normal(rho, theta)))
    # lateral, up, outward is right-handed only on the side where lateral is +x
    return points, faces if np.linalg.det(frame.axes) > 0 else faces[:, ::-1]


def on_disc(disc: list[np.ndarray], sectors: int, scale: float) -> tuple[list[np.ndarray], np.ndarray]:
    """The nipple on the disc of areola of an operation at every key frame (its centre, then rings of `sectors` points from
    the inside out, mm): its skirt lies on the disc, whose curve changes, and what stands over it turns with the disc as one
    rigid piece."""
    first = disc[0]
    outer = lambda p: p[-sectors:] - p[0]  # noqa: E731
    lateral = int(np.argmin(outer(first)[:, 0]))  # the operated side lies towards -x
    quarter = (lateral + sectors // 4) % sectors
    side = np.sign(np.cross(outer(first)[lateral], outer(first)[quarter])[2]) or 1.0  # the disc looks forwards at first
    out, faces = [], None
    for points in disc:
        ring = points[1 + sectors: 1 + 3 * sectors].reshape(2, sectors, 3) - points[0]  # next to the nipple
        n = side * np.cross(ring, np.roll(ring, -1, 1)).sum((0, 1))
        n /= np.linalg.norm(n)
        x = outer(points)[lateral]
        x = x - (x @ n) * n
        x /= np.linalg.norm(x)
        y = np.cross(n, x)
        y *= np.sign(y @ outer(points)[quarter])
        axes = np.stack([x, y, n])
        radius = 0.97 * float(np.linalg.norm(outer(points), axis=1).min()) / REACH
        frame = Frame(points[0], axes, radius, scale, polar_heights(points, points[0], axes, radius))
        polar, faces = nipple_local()
        polar = polar * [scale, 1.0, scale]
        foot_level = float(np.mean(frame.height(np.full(NIPPLE_SECTORS, FOOT_R * scale), 2 * np.pi * np.arange(NIPPLE_SECTORS) / NIPPLE_SECTORS)))
        stands = np.clip(polar[:, 2] / (STANDS_MM * scale), 0, 1)
        stands = stands * stands * (3 - 2 * stands)
        polar[:, 2] += stands * (foot_level - frame.height(polar[:, 0], polar[:, 1]))
        placed, faces = laid(frame, polar, faces)
        # (on a curved disc the skirt comes a little closer to the axis; what stands over it keeps its width)
        local = frame.local(placed)
        across = np.maximum(np.hypot(local[:, 0], local[:, 1]), 1e-9)
        local[:, :2] *= (1 + stands * (polar[:, 0] / across - 1))[:, None]
        out.append(frame.model(local))
    return out, faces


# ---- on the skin of the model --------------------------------------------------------------------------------------------
AROUND_MM = 80.0  # of the skin at rest about the nipple: more than the areola covers in the largest state


def patch(v: np.ndarray, f: np.ndarray, tip: np.ndarray, halvings: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """The skin about the nipple, its triangles halved."""
    import trimesh

    near = np.linalg.norm(v - tip, axis=1) < AROUND_MM
    faces = f[near[f].all(1)]
    used = np.unique(faces)
    remap = np.full(len(v), -1)
    remap[used] = np.arange(len(used))
    v, faces = v[used], remap[faces]
    for _ in range(halvings):
        v, faces = trimesh.remesh.subdivide(v, faces)
    return np.asarray(v), np.asarray(faces)


def foot(v: np.ndarray, f: np.ndarray, tip: np.ndarray, axis: tuple[float, float]) -> tuple[np.ndarray, np.ndarray]:
    """Where the radius of the chart through the tip meets the skin: corners of the triangle and their weights."""
    inwards = np.array([axis[0] - tip[0], 0.0, axis[1] - tip[2]])
    inwards /= np.linalg.norm(inwards)
    start = tip - 40.0 * inwards
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    e1, e2 = b - a, c - a
    h = np.cross(inwards, e2)
    det = np.einsum("ij,ij->i", e1, h)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = start - a
        w1 = np.einsum("ij,ij->i", s, h) / det
        q = np.cross(s, e1)
        w2 = (q @ inwards) / det
        t = np.einsum("ij,ij->i", e2, q) / det
        hit = (np.abs(det) > 1e-12) & (w1 >= -1e-9) & (w2 >= -1e-9) & (w1 + w2 <= 1 + 1e-9) & (t > 0)
    if not hit.any():
        raise SystemExit("nipple-areola complex: no skin under the tip of the nipple")
    k = np.nonzero(hit)[0][np.argmin(t[hit])]
    return f[k], np.array([1 - w1[k] - w2[k], w1[k], w2[k]])


def complex_on(v: np.ndarray, f: np.ndarray, side: str, axis: tuple[float, float] = CHART_AXIS, carry=None) -> Complex:
    """The complex of a side on the skin (v, f: mm, viewer frame), at rest and, with `carry` (points at rest -> their places
    in the states of build_breast.py), in every state."""
    tip = np.array(NIPPLE_TIP[side])
    lateral = -1.0 if side == "op" else 1.0
    v, f = patch(v, f, tip)
    corners, weights = foot(v, f, tip, axis)
    away = tip - np.array([axis[0], tip[1], axis[1]])
    places = [v] + (list(carry(v)) if carry else [])
    frames = [frame_on(p, f, weights @ p[corners], AREOLA_MM[name] / 2, NIPPLE_SCALE[name], lateral, away) for name, p in zip(STATE_IDS, places)]
    return Complex(frames)


def rest_meshes(frame: Frame) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """The nipple and the plate of a side at rest, on the skin of its frame."""
    return {"nipple": laid(frame, *nipple_local()), "areola": laid(frame, *plate_local(frame.radius), upright=False)}


# ---- as shipped ----------------------------------------------------------------------------------------------------------
HEIGHT_STEP = 0.002  # mm


def shipped(complex_: Complex) -> tuple[dict, bytes, Complex]:
    """The numbers of breastModel.json, the heights for breast-chart.bin, and the complex those describe."""
    heights = np.stack([np.round(frame.heights / HEIGHT_STEP) for frame in complex_.frames]).astype("<i2")
    data = {
        "centre": [[round(float(x), 3) for x in frame.c] for frame in complex_.frames],
        "axes": [[round(float(x), 6) for x in frame.axes.ravel()] for frame in complex_.frames],
        "radius": [frame.radius for frame in complex_.frames],
        "scale": [frame.scale for frame in complex_.frames],
        "rings": RINGS, "sectors": SECTORS, "reach": REACH, "step": HEIGHT_STEP,
    }
    frames = [Frame(np.array(c), np.array(a).reshape(3, 3), r, s, h * HEIGHT_STEP) for c, a, r, s, h in zip(data["centre"], data["axes"], data["radius"], data["scale"], heights)]
    return data, heights.tobytes(), Complex(frames)
