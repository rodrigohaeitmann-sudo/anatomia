"""How the pedicle of a mammaplasty goes from frame to frame (build_mammaplasty_steps.py): as a soft body (soft_piece.py).

What moves it:
  * it is attached where the technique leaves it attached: round its stalk and along its base to the breast that stays
    (superior, superomedial), on the chest wall and on the fold (inferior). There it goes with that tissue, and its dermis
    with the edge of the skin sutured over it;
  * the tissue under the new areola goes with the areola, along its arc;
  * in between it bends, keeping its thickness and its volume; where it hangs from above (superior, superomedial) the skin that is left over
    between the edge and the areola folds inwards, into a pocket behind the areola, as it is tucked in the operation (Fold);
  * it stays in front of the chest wall, behind the areola, out of itself and, as the breast is closed, under the flaps.

`inputs` gathers all of that as plain arrays; `Motion` solves the frames and carries any points of the pedicle, its dermis or
its vessels along.
"""
from __future__ import annotations

import numpy as np
import shapely
from scipy.ndimage import distance_transform_edt
from scipy.sparse import csr_matrix, diags
from scipy.spatial import cKDTree

import build_mammaplasty as bm
import mammaplasty_result as mr
import solid
from soft_piece import Field, SoftPiece
from surface import Surface

CELL = 8.0  # mm, the cells of the soft body (SMALL_CELL for a pedicle of less than SMALL_ML)
SMALL_CELL, SMALL_ML = 6.0, 200.0
UNDER_AREOLA = 9.0  # mm of tissue under the new areola that goes rigidly with it
ALONG_WALL = 6.0  # mm of tissue on the chest wall held on it, where the pedicle is attached there
BASE = 10.0  # mm over which the hold of the tissue that stays fades into the pedicle
FIRM = {"areola": 800.0, "base": 300.0, "edge": 800.0, "fold": 160.0}  # firmness of the handles (that of a node of the tissue is about 40)
VOLUME, INSIST = 30.0, 0.05  # firmness of the volume of its cells, and how fast one that is pressed asks for it back
FOLDING = ("superior", "superomedial")  # the pedicles whose dermis folds inwards as the areola comes up to its edge
FOLDED_SKIN = (6.0, 18.0)  # mm under the dermis that is led into the fold (fully, not at all): what is deeper follows
FOLD_FROM = 0.15  # the fold is all inwards once this share of a ray of the dermis is left over
POCKET_GAP = 0.05  # share of a ray left between the two walls of the pocket, at least
POCKET_TILT = (30.0, 40.0, 20.0, 10.0)  # degrees that the pocket may hang down from straight to the chest wall: the first with room, or most
POCKET_DEEP = (12.0, 48.0)  # mm: the least, however little room there is, and the most (what is left over wrinkles)
GRID = 4.0  # mm, the grid of the limits
PRESSED = (0.25, 0.6)  # its surface is smoothed where the triangles have this share of their area at rest (fully, not at all)
SMOOTHINGS = 80
CRUMPLED = (5.0, 3.0)  # % of its edges bent more than 60 degrees under the closed skin: from there on it is evened, down to
EVENINGS = 6
ON_TOP = 0.7  # mm between the surface of the pedicle and the dermis on it
SUNK, SUNK_FROM = 2.5, (1.0, 7.0)  # mm that what the dermis covers lies lower once it folds, and from its border on: nothing comes through
BEHIND_DISC = 1.8  # mm that the pedicle keeps behind the areola
UNDER_SKIN = 2.0  # mm that it keeps under the closed skin (less where its dermis goes on into the edge of that skin)
JOIN = 25.0  # mm over which the pedicle takes up what it lacks to lie on what it goes on into
BEHIND_REACH = 14.0  # mm round the areola where the pedicle stays behind its plane
HOW_FAR_OUT = 45.0  # mm: how far out of the closed skin the pedicle may stand before the closure starts
SOLVE = {"turn": (9, 26), "close": (6, 26), "last": 120}  # (steps between two frames, rounds in each); rounds in the last one


def smooth01(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


class Fold:
    """How the dermis of a pedicle that hangs from above folds as its areola comes up. The skin between the edge it hangs
    from and the areola is longer than what is left between them, and it is tucked inwards, behind the areola. (A soft body
    left to itself, convex to the front as it is, buckles the other way and turns over.)

    A membrane stretched from the edge to the rim of the areola (harmonic: a mix of where these are) says where every point
    of the dermis would be with nothing left over. To it is added what the point stands off it at rest and, as the way
    between the edge and the areola gets shorter, the depth of a pocket: that of a strip held at both ends that buckles
    inwards, as long as it was. Its direction turns as the sine of the way along it, up to a right angle; from there on its
    walls stand parallel and only its mouth narrows."""

    PLACES = (np.arange(64) + 0.5) / 64
    # how far the direction of the strip turns (rad), how square its wave is, and the share of its length left between its ends
    TURNS = np.r_[np.linspace(0, np.pi / 2, 60), np.full(80, np.pi / 2)]
    SQUARE = np.r_[np.full(60, 1e-3), np.geomspace(1e-2, 30.0, 80)]

    @staticmethod
    def _wave(square: np.ndarray, place: np.ndarray) -> np.ndarray:
        return np.tanh(square[:, None] * np.sin(2 * np.pi * place)) / np.tanh(square)[:, None]

    def __init__(self, points: np.ndarray, faces: np.ndarray, edge: np.ndarray, out_edge: np.ndarray, rim: np.ndarray, axis: np.ndarray) -> None:
        n, m, k = len(points), len(edge), len(rim)
        self.from_edge, on = cKDTree(edge).query(points)
        side = np.roll(rim, -1, axis=0) - rim
        along = np.clip(((points[:, None] - rim) * side).sum(2) / np.maximum((side ** 2).sum(1), 1e-9), 0, 1)
        gap = np.linalg.norm(points[:, None] - rim - along[..., None] * side, axis=2)
        near = gap.argmin(1)
        self.from_rim = gap.min(1)
        at_edge = self.from_edge < 0.6
        at_rim = (self.from_rim < 1.0) & ~at_edge
        ends = np.zeros((n, m + k))
        ends[np.nonzero(at_edge)[0], on[at_edge]] = 1.0
        here = np.nonzero(at_rim)[0]
        ends[here, m + near[here]] += 1 - along[here, near[here]]
        ends[here, m + (near[here] + 1) % k] += along[here, near[here]]
        self.mix = mr.mean_value_solve(points, faces, at_edge | at_rim, ends)
        self.m, self.share = m, np.clip(self.mix[:, m:].sum(1), 0.02, 0.98)
        self.length = np.maximum(self.from_edge + self.from_rim, 1.0)
        self.way = (self.from_edge / self.length)[:, None] * self.PLACES
        self.left = np.cos(self.TURNS[:, None] * self._wave(self.SQUARE, np.broadcast_to(self.PLACES, (len(self.TURNS), 64)))).mean(1)
        self.rim0 = rim - rim.mean(0)
        # what every point stands off the membrane, in its axes
        at, chord, out = self._membrane(edge, out_edge, rim, axis)
        self.chord0 = np.linalg.norm(chord, axis=1)
        side = np.cross(out, chord)
        self.side0 = side / np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
        arm = points - at
        self.aside = np.einsum("ij,ij->i", arm, self.side0)
        self.up = np.einsum("ij,ij->i", arm, out)
        self.ahead = np.einsum("ij,ij->i", arm, np.cross(self.side0, out))
        # the skin of the pedicle beside the areola and past it goes with the areola, not into the fold
        last = self.mix[:, m:] @ rim / self.share[:, None]
        a, b = points - rim.mean(0), at - chord * self.share[:, None] - last
        facing = np.einsum("ij,ij->i", a, b) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-9)
        self.led = smooth01((facing - 0.1) / 0.5) * smooth01((self.from_rim - 3.0) / 9.0)

    def _membrane(self, edge: np.ndarray, out_edge: np.ndarray, rim: np.ndarray, axis: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Where the points lie on the membrane, the way from the edge to the areola there, and which way is out."""
        m, share = self.m, self.share[:, None]
        first, last = self.mix[:, :m] @ edge / (1 - share), self.mix[:, m:] @ rim / share
        out = self.mix[:, :m] @ out_edge + share * axis
        out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
        return self.mix[:, :m] @ edge + self.mix[:, m:] @ rim, last - first, out

    def __call__(self, edge: np.ndarray, out_edge: np.ndarray, rim: np.ndarray, axis: np.ndarray, inwards: np.ndarray, room: float) -> tuple[np.ndarray, np.ndarray]:
        """Where the dermis is led, and how much of it is folded inwards at every point (0 to 1), when the edge lies at `edge`
        (its normals `out_edge`) and the rim of the areola, that faces `axis`, at `rim`. The pocket goes `inwards` and may be
        `room` mm deep: a longer one is taken in (skin that was stretched retracts)."""
        at, chord, out = self._membrane(edge, out_edge, rim, axis)
        size = np.linalg.norm(chord, axis=1) / np.maximum(self.chord0, 1.0)
        folded = smooth01((1 - size) / FOLD_FROM)
        # across the pedicle: as at rest near the edge, turned with the areola near it
        u, _, vt = np.linalg.svd((rim - rim.mean(0)).T @ self.rim0)
        turn = u @ np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))]) @ vt
        side = (1 - self.share[:, None]) * self.side0 + self.share[:, None] * self.side0 @ turn.T
        side -= np.einsum("ij,ij->i", side, out)[:, None] * out
        side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
        spread = self.up[:, None] * out + self.ahead[:, None] * np.cross(side, out)
        # the pocket
        kept = np.clip(size, POCKET_GAP, 1.0)
        angle, square = np.interp(-kept, -self.left, self.TURNS), np.interp(-kept, -self.left, self.SQUARE)
        angle = angle[:, None] * self._wave(square, self.way)
        across = self.from_edge * np.cos(angle).mean(1) / (self.length * kept) - self.share
        deep = self.from_edge * np.sin(angle).mean(1)
        most = np.maximum(0.5 * self.length * (1 - kept), 1.0)
        deep = deep * np.minimum(room / most, 1.0)
        pocket = across[:, None] * chord + deep[:, None] * inwards
        return at + self.aside[:, None] * side + (1 - folded)[:, None] * spread + folded[:, None] * pocket, folded


def attached_edge(tech, kind: str) -> np.ndarray:
    """Vertices of the skin patch where the dermis of the pedicle goes on into the skin that stays."""
    patch = tech.patch
    shared = np.intersect1d(np.unique(patch.faces("dermis")), np.unique(patch.faces("stay", "skirt")))
    if kind == "inferior":
        return shared[patch.on_outline[shared]]
    if kind == "superomedial":
        # the medial half of the opening and the medial limb
        ids = []
        for name, share in (("arc", 0.5), ("dome", 0.5), ("med", 1.0)):
            if name in patch.lines:
                on, fraction = patch.on_line(name)
                ids.append(on[fraction <= share])
        return np.intersect1d(shared, np.concatenate(ids))
    return shared


def attached_tissue(tech, item: dict, kind: str) -> np.ndarray:
    """Which samples of the breast that stays the pedicle is attached to."""
    samples = item["pedicle"].samples
    stays = ~item["pedicle"].inside & ~item["resection"].inside
    if kind == "inferior":
        return np.zeros(len(stays), bool)
    outside = stays & ~shapely.contains_xy(item["pattern"].buffer(-1.0), samples.uv[:, 0], samples.uv[:, 1])
    if "base" in item:
        outside |= stays & shapely.contains_xy(item["base"], samples.uv[:, 0], samples.uv[:, 1])
    if kind == "superomedial":
        nipple = tech.front.project(item["nipple"][None])[0]
        axis = item["a"] - nipple
        arm = samples.uv - nipple
        medial = np.sign(nipple[0] - tech.front.project(tech.item["points"]["B" if "B" in item["points"] else "M"][None])[0, 0])
        outside &= medial * (axis[1] * -arm[:, 0] + axis[0] * arm[:, 1]) > 0
    return outside


def depth_under(points: np.ndarray, faces: np.ndarray, grid: np.ndarray) -> tuple:
    """How deep the points of a grid lie under a sheet of skin that faces forwards (60 past its border: nothing covers them):
    (sheet, which way its triangles face, its border, nearest points, depth)."""
    used, faces = np.unique(faces, return_inverse=True)
    sheet = Surface(points[used], faces.reshape(-1, 3))
    on, depth, normal = sheet.query(grid)
    facing = 1.0 if np.median(sheet.normals[:, 2]) > 0 else -1.0
    sides = np.sort(np.vstack([sheet.f[:, [0, 1]], sheet.f[:, [1, 2]], sheet.f[:, [2, 0]]]), axis=1)
    sides, uses = np.unique(sides, axis=0, return_counts=True)
    border = sheet.v[np.unique(sides[uses == 1])]
    past = cKDTree(border).query(on)[0] < 4.0
    across = np.linalg.norm(np.cross(grid - on, normal), axis=1)
    return sheet, facing, border, on, np.where(past & (across > 2.0), 60.0, facing * depth)


def inputs(tech, item: dict, k0: np.ndarray, skin: list, skin_end: np.ndarray, disc_at, disc_faces: np.ndarray, disc_rim: np.ndarray, frames: list, t2: int, t3: int, dermis: tuple, more: list) -> dict:
    """Everything the motion needs, as arrays. `skin`: the patch at every frame, `skin_end` the closed skin with the areola;
    `disc_at(t)`: the areola at the time t (frames), `disc_rim` its border; `frames`: per frame the shares (global, buried) of
    the closure; `dermis`: that of the pedicle on the standing breast (points, triangles); `more`: other points of the pedicle
    its cells must reach."""
    st, front, ped, patch = tech.st, tech.front, item["pedicle"], tech.patch
    kind = bm.TECHNIQUES[tech.kind]["pedicle"]
    samples = ped.samples
    points = solid.points_of(samples.lo, samples.shape, samples.step)
    at = points[samples.index]
    tissue, uv, r = at[ped.inside], samples.uv[ped.inside], samples.r[ped.inside]
    clear = r - front.sample(front.wall, uv)
    # how firmly the breast that stays, or the chest wall, holds each sample
    hold = np.zeros(len(tissue))
    attached = attached_tissue(tech, item, kind)
    if attached.any():
        away = distance_transform_edt(~samples.grid(attached)).ravel()[samples.index[ped.inside]] * samples.step
        hold = 1 - smooth01((away - samples.step) / BASE)
    if kind == "central":
        hold = np.maximum(hold, 1 - smooth01((clear - ALONG_WALL) / BASE))  # it is not lifted off the fascia
    if not ped.stalk.is_empty:
        hold = np.maximum(hold, 1 - smooth01(shapely.distance(ped.stalk, shapely.points(uv)) / BASE))
    if kind == "inferior":
        root = shapely.contains_xy(ped.anchor.buffer(3.0), uv[:, 0], uv[:, 1])
        fold = k0[np.nonzero(patch.on_outline)[0]]
        near = cKDTree(fold).query(tissue)[0]
        hold = np.maximum(root * (1 - smooth01((clear - ALONG_WALL) / BASE)), 1 - smooth01((near - 0.6 * BASE) / BASE))
    # where that tissue goes: as the breast that stays does, not at all on the wall
    then = tech.final(ped.rest, "stay") - tech.standing(ped.rest)
    close, vertex = cKDTree(ped.model).query(tissue, k=6)
    weight = 1 / np.maximum(close, 0.5)
    shift = (then[vertex] * (weight / weight.sum(1, keepdims=True))[..., None]).sum(1) * smooth01(clear / 8.0)[:, None]
    edge = attached_edge(tech, kind)
    # the limits, on a grid round all of it
    ends = np.vstack([tissue, disc_at(len(frames) - 1), disc_at(t3)])
    lo = ends.min(0) - 45.0
    shape = tuple(int(n) for n in np.ceil((ends.max(0) + 45.0 - lo) / GRID).astype(int) + 1)
    grid = solid.points_of(lo, shape, GRID)
    seen = st.model_to_seen(grid)
    wall = (seen[:, 2] - front.sample(front.wall, seen[:, :2])).reshape(shape)
    closed, facing, border, on, depth = depth_under(skin_end, patch.faces("stay", "skirt", "nac", *(["dermis"] if kind == "central" else [])), grid)
    # while it closes, it is the skin of each stage that covers it
    over = {}
    if kind != "central":
        for i in range(t3 + 1, len(frames) - 1):
            over[i] = depth_under(skin[i], patch.faces("stay", "skirt"), grid)[4].reshape(shape)
    nipple = disc_at(len(frames) - 1)[0]
    radius = float(np.linalg.norm(disc_at(len(frames) - 1) - nipple, axis=1).max())
    beyond = np.linalg.norm(on - nipple, axis=1) - radius
    around = patch.faces("stay", "skirt")
    normals = np.stack([Surface(frame, around).normals[edge] for frame in skin])
    normals *= 1.0 if Surface(k0, around).normals[np.unique(around), 2].mean() > 0 else -1.0
    return {
        "dermis": dermis[0], "dermisFaces": dermis[1], "edgeNormals": normals, "discRim": disc_rim,
        "kind": kind, "tissue": tissue, "sample": samples.step, "ml": ped.volume, "hold": hold, "shift": shift, "surface": ped.model, "faces": ped.faces,
        "cover": np.vstack([ped.model, dermis[0], *more]), "edge": k0[edge], "edgeFrames": np.stack([frame[edge] for frame in skin]),
        "disc": [disc_at(0.0)], "discAt": disc_at, "discFaces": disc_faces, "frames": frames, "t2": t2, "t3": t3,
        "lo": lo, "wall": wall, "depth": depth.reshape(shape), "over": over, "beyond": beyond.reshape(shape),
        "closed": (closed, facing, cKDTree(border), nipple, radius),
    }


class Motion:
    def __init__(self, data: dict, bury: float, behind: float) -> None:
        self.data, self.bury, self.behind = data, bury, behind
        self.joints: list = []
        self._goals: list = []
        self._surface: list | None = None
        step = SMALL_CELL if data["ml"] < SMALL_ML else CELL
        body = self.body = SoftPiece(data["tissue"], data["sample"], data["cover"], step, VOLUME, INSIST)
        rest = body.rest
        # the hold of the tissue round each node, and where it takes it
        near = cKDTree(data["tissue"]).query(rest, k=24, distance_upper_bound=1.2 * step)
        found = np.isfinite(near[0])
        index = np.where(found, near[1], 0)
        count = np.maximum(found.sum(1), 1)
        hold = (data["hold"][index] * found).sum(1) / count
        weight = data["hold"][index] * found + 1e-6 * found
        self.shift = (data["shift"][index] * weight[..., None]).sum(1) / np.maximum(weight.sum(1), 1e-9)[:, None]
        base = FIRM["base"] * hold ** 2
        # the edge of the skin that the dermis goes on into (there the pedicle is not under the flaps)
        self.edge_firm, self.covered = np.zeros(len(rest)), np.ones(len(rest))
        self.edge_node, self.edge_weight = np.zeros((len(rest), 6), int), np.zeros((len(rest), 6))
        if len(data["edge"]):
            away, node = cKDTree(data["edge"]).query(rest, k=min(6, len(data["edge"])))
            away, node = away.reshape(len(rest), -1), node.reshape(len(rest), -1)
            w = 1 / np.maximum(away, 1.0) ** 2
            self.edge_node[:, : node.shape[1]], self.edge_weight[:, : node.shape[1]] = node, w / w.sum(1, keepdims=True)
            self.edge_firm = FIRM["edge"] * (1 - smooth01((away[:, 0] - 0.3 * step) / step))
            self.covered = smooth01(away[:, 0] / JOIN)
        # the tissue under the new areola
        first = Surface(data["discAt"](0.0), data["discFaces"])
        self.out = 1.0 if self._radial(rest.mean(0)) @ first.normals.mean(0) > 0 else -1.0
        _, _, face, weights = first.locate(rest)
        on, axes = self.on_areola(data["discAt"](0.0), data["discFaces"][face], weights)
        arm = np.einsum("nij,nj->ni", axes, rest - on)
        beside, height = np.linalg.norm(arm[:, :2], axis=1), arm[:, 2]
        # (fading over the cells beside it: its rim lies between nodes)
        near = 1 - smooth01((beside - 1.0) / (0.9 * step))
        self.under = np.nonzero((near > 0) & (height > -UNDER_AREOLA - 0.5 * step) & (height < step * 1.8))[0]
        self.on_disc = data["discFaces"][face[self.under]], weights[self.under], arm[self.under]
        firm = np.zeros(len(rest))
        firm[self.under] = FIRM["areola"] * near[self.under] ** 2
        clear = 1 - firm / FIRM["areola"]
        self.edge_firm = clear * self.edge_firm
        self.base_firm = clear * base * (1 - self.edge_firm / FIRM["edge"])
        self.disc_firm = firm
        self.firm = self.disc_firm + self.base_firm + self.edge_firm
        body.hold(self.firm)
        self.fold = self.led = None
        if data["kind"] in FOLDING and len(data["edge"]):
            self._lead(clear)
        # limits
        self.wall, self.depth, self.beyond = (Field(data["lo"], GRID, data[name]) for name in ("wall", "depth", "beyond"))
        self.stages = {i: Field(data["lo"], GRID, values) for i, values in data["over"].items()}
        self.clear = np.minimum(self.wall(rest), 1.0)
        inside = Surface(data["surface"], data["faces"]).query(rest)[1]
        self.slack = np.clip(-inside, 0.0, 1.3 * step)
        self.solve()

    def _lead(self, clear: np.ndarray) -> None:
        """The tissue under the dermis that is led into the fold: which spot of the dermis every node goes with, and how far
        it lies from it."""
        data, body = self.data, self.body
        axis = Surface(data["discAt"](0.0), data["discFaces"]).normals.mean(0) * self.out
        self.fold = Fold(data["dermis"], data["dermisFaces"], data["edge"], data["edgeNormals"][0], data["discAt"](0.0)[data["discRim"]], axis / np.linalg.norm(axis))
        first = Surface(data["dermis"], data["dermisFaces"])
        self.over = 1.0 if self._radial(body.rest.mean(0)) @ first.normals.mean(0) > 0 else -1.0
        corner = data["dermis"][data["dermisFaces"]]
        self.thick = 1000 * data["ml"] / (0.5 * np.linalg.norm(np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0]), axis=1).sum())
        # the skin of the pedicle that goes with the areola
        _, _, face, weights = Surface(data["discAt"](0.0), data["discFaces"]).locate(data["dermis"])
        on, axes = self.on_areola(data["discAt"](0.0), data["discFaces"][face], weights)
        self.beside = data["discFaces"][face], weights, np.einsum("nij,nj->ni", axes, data["dermis"] - on)
        _, _, face, weights = first.locate(body.rest)
        tri = data["dermisFaces"][face]
        on, axes = self._on(data["dermis"], tri, weights)
        arm = np.einsum("nij,nj->ni", axes, body.rest - on)
        firm = (self.fold.led[tri] * weights).sum(1) * (1 - smooth01((-arm[:, 2] - FOLDED_SKIN[0]) / (FOLDED_SKIN[1] - FOLDED_SKIN[0])))
        firm = np.where(np.linalg.norm(arm[:, :2], axis=1) < 0.6 * body.step, firm, 0.0) * clear * (1 - self.edge_firm / FIRM["edge"])
        self.led = tri, weights, arm, firm

    def _on(self, points: np.ndarray, tri: np.ndarray, weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Spots of the dermis when it is at `points`, and its axes there (along it, along it, outwards)."""
        n = (Surface(points, self.data["dermisFaces"]).normals[tri] * weight[..., None]).sum(1) * self.over
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        along = points[tri[:, 1]] - points[tri[:, 0]]
        along -= np.einsum("ij,ij->i", along, n)[:, None] * n
        along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)
        return (points[tri] * weight[..., None]).sum(1), np.stack([along, np.cross(n, along), n], 1)

    def folded(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        """The way into the fold at the time t: goal of every node and its firmness."""
        data = self.data
        i = int(np.floor(min(t, len(data["frames"]) - 1 - 1e-9)))
        f, j = t - i, min(i + 1, len(data["frames"]) - 1)
        disc = data["discAt"](t)
        axis = Surface(disc, data["discFaces"]).normals.mean(0) * self.out
        between = lambda values: values[i] + f * (values[j] - values[i])  # noqa: E731
        axis = axis / np.linalg.norm(axis)
        edge, rim = between(data["edgeFrames"]), disc[data["discRim"]]
        inwards, room = self.pocket(rim, data["frames"][i][1] + f * (data["frames"][j][1] - data["frames"][i][1]))
        sheet, share = self.fold(edge, between(data["edgeNormals"]), rim, axis, inwards, room)
        tri, weight, arm = self.beside
        on, axes = self.on_areola(disc, tri, weight)
        rigid = on + np.einsum("nij,ni->nj", axes, arm)
        # (the collar of the areola: as wide as the edge leaves it)
        width = np.clip(9.0 * (1 - share) + 0.4 * cKDTree(edge).query(rim)[0].min(), 0.5, 9.0)
        with_areola = 1 - smooth01((self.fold.from_rim - 0.3 * width) / width)[:, None]
        sheet = with_areola * rigid + (1 - with_areola) * sheet
        tri, weight, arm, firm = self.led
        on, axes = self._on(sheet, tri, weight)
        return on + np.einsum("nij,ni->nj", axes, arm), FIRM["fold"] * firm * (0.1 + 0.9 * (share[tri] * weight).sum(1))

    def pocket(self, rim: np.ndarray, buried: float) -> tuple[np.ndarray, float]:
        """Which way the pocket goes from the top of the areola, towards the chest wall and down, and how deep it may be: until
        the tissue round its bottom comes to the wall or, as the breast is closed, under its flaps."""
        top = rim[rim[:, 1].argmax()]
        back = -self.wall.direction(rim).mean(0)
        back = np.array([back[0], 0.0, back[2]]) / np.hypot(back[0], back[2])
        way = np.arange(2.0, 120.0, 2.0)
        best = (back, 0.0)
        for tilt in np.radians(POCKET_TILT):
            inwards = np.cos(tilt) * back - np.array([0.0, np.sin(tilt), 0.0])
            at = top + way[:, None] * inwards
            free = self.wall(at) > self.thick
            if buried > 0:
                free &= self.depth(at) > self.bury + 0.8 * self.thick - (1 - buried) * HOW_FAR_OUT
            deep = float(way[free].max(initial=0.0))
            if deep > best[1] + 8.0:
                best = (inwards, deep)
        return best[0], float(np.clip(best[1], *POCKET_DEEP))

    @staticmethod
    def _radial(point: np.ndarray) -> np.ndarray:
        return np.array([0.0, 0.0, 1.0])

    def on_areola(self, disc: np.ndarray, tri: np.ndarray, weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Spots of the areola when it is at `disc`, and its axes there (along it, along it, outwards)."""
        normals = Surface(disc, self.data["discFaces"]).normals * self.out
        n = (normals[tri] * weight[..., None]).sum(1)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        along = disc[tri[:, 1]] - disc[tri[:, 0]]
        along -= np.einsum("ij,ij->i", along, n)[:, None] * n
        along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)
        return (disc[tri] * weight[..., None]).sum(1), np.stack([along, np.cross(n, along), n], 1)

    def under_disc(self, disc: np.ndarray) -> np.ndarray:
        """Where the tissue under the areola is when the areola is at `disc`."""
        tri, weight, arm = self.on_disc
        on, axes = self.on_areola(disc, tri, weight)
        return on + np.einsum("nij,ni->nj", axes, arm)

    def goals(self, t: float) -> tuple[np.ndarray, float, np.ndarray]:
        """The handles at the time t: goal of every node, share of the way under the flaps, areola."""
        data, body = self.data, self.body
        i = int(np.floor(min(t, len(data["frames"]) - 1 - 1e-9)))
        f = t - i
        (g0, b0), (g1, b1) = data["frames"][i], data["frames"][min(i + 1, len(data["frames"]) - 1)]
        stay = body.rest + (g0 + f * (g1 - g0)) * self.shift
        moved = data["edgeFrames"][i] + f * (data["edgeFrames"][min(i + 1, len(data["frames"]) - 1)] - data["edgeFrames"][i]) - data["edge"]
        edge = body.rest + (moved[self.edge_node] * self.edge_weight[..., None]).sum(1) if len(moved) else body.rest
        goal = self.base_firm[:, None] * stay + self.edge_firm[:, None] * edge
        firm = self.base_firm + self.edge_firm
        disc = data["discAt"](t)
        goal[self.under] += self.disc_firm[self.under, None] * self.under_disc(disc)
        firm = firm + self.disc_firm
        goal = np.where(firm[:, None] > 0, goal / np.maximum(firm, 1e-12)[:, None], body.rest)
        return goal, b0 + f * (b1 - b0), disc

    def limits(self, buried: float, disc: np.ndarray, t: float):
        body = self.body
        centre = disc[0]
        normals = Surface(disc, self.data["discFaces"]).normals.mean(0) * self.out
        axis = normals / np.linalg.norm(normals)
        radius = float(np.linalg.norm(disc - centre, axis=1).max())

        free = self.disc_firm + self.edge_firm < 0.1 * FIRM["edge"]

        def push(x: np.ndarray) -> np.ndarray:
            out = np.maximum(self.clear - self.wall(x), 0.0)[:, None] * self.wall.direction(x)
            if buried > 0:
                need = self.bury * self.covered * smooth01(self.beyond(x) / 10.0) - self.slack - (1 - buried) * HOW_FAR_OUT
                short = np.clip(need - self.depth(x), 0.0, 25.0)
                out += short[:, None] * self.depth.direction(x)
            # under the flaps, where they are by then
            for i, share in ((int(t), 1 - t % 1), (int(t) + 1, t % 1)):
                if i in self.stages and share > 0:
                    short = np.clip(self.bury * self.covered - self.slack - self.stages[i](x), 0.0, 15.0)
                    out += share * short[:, None] * self.stages[i].direction(x)
            # behind the areola and what is round it
            arm = x - centre
            height = arm @ axis
            beside = np.linalg.norm(arm - height[:, None] * axis, axis=1)
            front = np.clip(height + self.behind + 1.0 - self.slack, 0.0, 12.0) * (1 - smooth01((beside - radius) / BEHIND_REACH))
            front[self.under] = 0.0
            out -= front[:, None] * axis
            return out + body.crowded(x, 1.05 * body.step, 3.2 * body.step, free)
        return push

    def solve(self) -> None:
        data, body = self.data, self.body
        last = len(data["frames"]) - 1
        self.states = [body.rest.copy()] * (data["t2"] + 1)
        for i in range(data["t2"] + 1, last + 1):
            steps, rounds = SOLVE["turn"] if i <= data["t3"] else SOLVE["close"]
            for k in range(1, steps + 1):
                t = i - 1 + k / steps
                body.goal, buried, disc = self.goals(t)
                if self.fold is not None:
                    goal, firm = self.folded(t)
                    body.goal = (self.firm[:, None] * body.goal + firm[:, None] * goal) / np.maximum(self.firm + firm, 1e-9)[:, None]
                    body.hold(self.firm + firm)
                body.settle(rounds, self.limits(buried, disc, t))
            if i in (data["t3"], last):
                body.settle(SOLVE["last"], self.limits(buried, disc, t))
            self.states.append(body.x.copy())

    def join(self, points: np.ndarray, frames: list) -> None:
        """Where the pedicle goes on into something else (the areola, the skin of its base): those points of it (standing
        breast) lie there at every key frame. What was missing fades into the tissue round them (JOIN mm), the same for
        all that `frames` carries."""
        if len(points):
            missing = np.stack([there - here for there, here in zip(frames, self._carried(points))], 1)
            print(f"      junção: {len(points)} pontos, faltavam até {np.linalg.norm(missing, axis=2).max():.1f} mm (mediana {np.median(np.linalg.norm(missing[:, -1], axis=1)):.1f} no fim)")
            self.joints.append((points, missing))
            self._goals.append(frames)

    def _carried(self, points: np.ndarray) -> list[np.ndarray]:
        ties = self.body.ties(points)
        out, last = [], None
        for state in self.states:
            if last is None or last[0] is not state:
                last = (state, points.copy() if state is self.states[0] else self.body.carry(ties, state))
            out.append(last[1])
        return out

    def surface(self) -> list[np.ndarray]:
        """The surface of the pedicle at every key frame. The inner side of a fold is pressed into a crease finer than the
        cells: there it is smoothed out (as a crease closes, its bottom is not seen)."""
        if self._surface is None:
            first, faces = self.data["surface"], self.data["faces"]
            n = len(first)
            edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
            around = csr_matrix((np.ones(2 * len(edges)), (np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]])), shape=(n, n))
            around.data[:] = 1.0
            around = diags(1 / np.asarray(around.sum(1)).ravel()) @ around
            area = lambda p: np.linalg.norm(np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]]), axis=1)  # noqa: E731
            of_vertex = lambda values: np.bincount(faces.ravel(), np.repeat(values, 3), n)  # noqa: E731
            whole = of_vertex(area(first))
            # what lies on the areola or on the edge of the skin keeps its place
            joints = np.vstack([p for p, _ in self.joints]) if self.joints else np.zeros((1, 3)) + 1e6
            held = smooth01((cKDTree(joints).query(first)[0] - 2.0) / 4.0)
            self._surface = []
            for i, positions in enumerate(self.frames(first)):
                p = positions.copy()
                if i > self.data["t2"]:
                    pressed = smooth01((PRESSED[1] - of_vertex(area(p)) / whole) / (PRESSED[1] - PRESSED[0]))
                    n_face = np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]])
                    normal = np.stack([of_vertex(n_face[:, c]) for c in range(3)], 1)
                    for _ in range(3):
                        normal = normal + around @ normal
                    against = np.einsum("ij,ij->i", n_face, normal[faces].sum(1)) < 0.35 * np.linalg.norm(n_face, axis=1) * np.linalg.norm(normal[faces].sum(1), axis=1)
                    pressed = np.maximum(pressed, of_vertex(against.astype(float)) > 0)
                    for _ in range(3):
                        pressed = np.maximum(pressed, around @ pressed)
                    share = (0.7 * pressed * held)[:, None]
                    for _ in range(SMOOTHINGS):
                        p += share * (around @ p - p)
                if self.data["frames"][i][1] >= 1:
                    p = self.under_skin(p, cKDTree(joints).query(first)[0], around, held)
                self._surface.append(p)
        return self._surface

    def under_skin(self, p: np.ndarray, from_joint: np.ndarray, around: csr_matrix, held: np.ndarray) -> np.ndarray:
        """`tucked`, and where the points that it pushed one by one left the surface crumpled (CRUMPLED) they are evened
        along the skin: a little of what is round them, and under the skin again."""
        faces = self.data["faces"]
        edges, of_face = mr.unique_edges(faces)
        pair = np.argsort(of_face.ravel(), kind="stable").reshape(-1, 2) // 3  # (closed: each edge has two triangles)
        p = self.tucked(p, from_joint)
        for turn in range(EVENINGS):
            normal = np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]])
            size = np.linalg.norm(normal, axis=1)
            normal /= np.maximum(size, 1e-12)[:, None]
            length = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1) * (size[pair] > 0.4).all(1)
            folded = (length > 0) & (np.einsum("ij,ij->i", normal[pair[:, 0]], normal[pair[:, 1]]) < 0.5)
            if length[folded].sum() < CRUMPLED[min(turn, 1)] / 100 * length.sum():
                break
            near = np.zeros(len(p))
            near[edges[folded].ravel()] = 1.0
            for _ in range(2):
                near = np.maximum(near, around @ near)
            share = (np.minimum(near, 0.5) * held)[:, None]
            for _ in range(4):
                p = p + share * (around @ p - p)
            p = self.tucked(p, from_joint)
        return p

    def tucked(self, p: np.ndarray, from_joint: np.ndarray) -> np.ndarray:
        """The closed skin covers all of it: what the joints and the smoothing left at the skin, or out of it, goes back
        under it (behind the areola there is another limit: drawn)."""
        skin, facing, border, nipple, radius = self.data["closed"]
        for _ in range(3):
            on, depth, normal = skin.query(p)
            beyond = np.linalg.norm(on - nipple, axis=1) - radius
            need = (0.5 + (UNDER_SKIN - 0.5) * smooth01(beyond / 8.0)) * smooth01(from_joint / 8.0)
            # (past the border of the patch the skin of the trunk covers it)
            short = (facing * depth < need) & (beyond > 0) & (border.query(on)[0] > 4.0)
            p = np.where(short[:, None], on - facing * need[:, None] * normal, p)
        return p

    def drawn(self) -> list[np.ndarray]:
        """The surface of the pedicle as it is drawn: a little under the dermis that covers it, and behind the areola."""
        first, faces = self.data["surface"], self.data["faces"]
        out = list(self.surface())
        skin, skin_faces = self.data["dermis"], self.data["dermisFaces"]
        disc_faces = self.data["discFaces"]
        disc0 = self.data["discAt"](0.0)
        sides = np.sort(np.vstack([skin_faces[:, [0, 1]], skin_faces[:, [1, 2]], skin_faces[:, [2, 0]]]), axis=1)
        sides, uses = np.unique(sides, axis=0, return_counts=True)
        border = skin[np.unique(sides[uses == 1])]
        # (the hole of the areola is no border: the areola closes it)
        border = border[Surface(disc0, disc_faces).locate(border)[1] > 1.5]
        away = np.minimum(Surface(skin, skin_faces).locate(first)[1], Surface(disc0, disc_faces).locate(first)[1])
        deep = (1 - smooth01((away - 1.0) / 2.0)) * smooth01((cKDTree(border).query(first)[0] - SUNK_FROM[0]) / (SUNK_FROM[1] - SUNK_FROM[0]))
        for i in range(self.data["t2"] + 1, len(out)):
            p = out[i] - SUNK * deep[:, None] * Surface(out[i], faces).normals * self.outwards
            disc = Surface(self.data["discAt"](float(i)), disc_faces)
            on, _, face, weight = disc.locate(p)
            normal = (disc.normals[disc_faces[face]] * weight[..., None]).sum(1) * self.out
            normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
            arm = p - on
            height = np.einsum("ij,ij->i", arm, normal)
            beside = np.linalg.norm(arm - height[:, None] * normal, axis=1)
            out[i] = p - (np.clip(height + BEHIND_DISC, 0.0, 20.0) * (1 - smooth01((beside - 0.5) / 3.5)))[:, None] * normal
        return out

    @property
    def outwards(self) -> float:
        """1 if the triangles of the pedicle face out of it, -1 if they face in."""
        corner = self.data["surface"][self.data["faces"]]
        return 1.0 if np.einsum("ij,ij->i", corner[:, 0], np.cross(corner[:, 1], corner[:, 2])).sum() > 0 else -1.0

    def sheet(self, points: np.ndarray) -> list[np.ndarray]:
        """What lies on the pedicle (its dermis, the old areola) at every key frame: at its height over the surface, never
        less than ON_TOP mm, wherever that goes; and on what it goes on into (join), exactly."""
        faces = self.data["faces"]
        frames = self.surface()
        _, away, face, weight = Surface(frames[0], faces).locate(points)
        tri = faces[face]
        near = 1 - smooth01((away - 4.0) / 8.0)[:, None]  # (past the rim of the pedicle: with the tissue)

        def axes(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            normals = Surface(p, faces).normals
            n = (normals[tri] * weight[..., None]).sum(1)
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
            along = p[tri[:, 1]] - p[tri[:, 0]]
            along -= np.einsum("ij,ij->i", along, n)[:, None] * n
            along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)
            return (p[tri] * weight[..., None]).sum(1), np.stack([along, np.cross(n, along), n], 1)

        on, frame = axes(frames[0])
        arm = np.einsum("nij,nj->ni", frame, points - on)
        arm[:, 2] = np.where(arm[:, 2] > -2.0, np.maximum(arm[:, 2], ON_TOP), arm[:, 2])
        out = [points.copy()]
        carried = self.frames(points)
        joints = np.vstack([p for p, _ in self.joints]) if self.joints else None
        for i in range(1, len(frames)):
            if i <= self.data["t2"]:
                out.append(points.copy())
                continue
            on, frame = axes(frames[i])
            out.append(near * (on + np.einsum("nij,ni->nj", frame, arm)) + (1 - near) * carried[i])
        if joints is not None:
            # its borders
            tree = cKDTree(points)
            for (at, _), there in zip(self.joints, self._goals):
                spot = tree.query(at)
                use = spot[0] < 1.5
                if not use.any():
                    continue
                away, order = cKDTree(at[use]).query(points, k=min(6, int(use.sum())))
                away, order = away.reshape(len(points), -1), order.reshape(len(points), -1)
                w = 1 / (away ** 2 + 0.01)
                w *= ((1 - smooth01(away[:, 0] / 10.0)) / w.sum(1))[:, None]
                for i in range(self.data["t2"] + 1, len(out)):
                    missing = there[i][use] - out[i][spot[1][use]]
                    out[i] = out[i] + (missing[order] * w[..., None]).sum(1)
        return out

    def frames(self, points: np.ndarray) -> list[np.ndarray]:
        """Some points of the pedicle (standing breast) at every key frame."""
        if not len(points):
            return [points] * len(self.states)
        out = self._carried(points)
        if not self.joints:
            return out
        at, missing = np.vstack([p for p, _ in self.joints]), np.concatenate([m for _, m in self.joints])
        away, near = cKDTree(at).query(points, k=min(8, len(at)))
        weight = 1 / (away ** 2 + 0.01)
        weight *= ((1 - smooth01(away[:, 0] / JOIN)) / weight.sum(1))[:, None]
        shift = (missing[near] * weight[:, :, None, None]).sum(1)
        return [f + shift[:, i] for i, f in enumerate(out)]
