"""How the pillars of a mammaplasty, or the flaps of an inverted T, go from frame to frame (build_mammaplasty_steps.py): as
soft bodies (soft_piece.py), like the pedicle (mammaplasty_pedicle.py). Taken point by point to where the map of the breast
puts them they were crumpled like paper and lost most of their volume: the map draws all that lies under the skin that leaves
into the line where the skin is sutured.

What moves them:
  * the tissue at the edges that are sutured goes with the edge of the skin, and turns with it;
  * the tissue just under the skin that stays goes with it, loosely, as deep under it as it was: a flap at every stage; a pillar,
    which is brought to the middle before the skin is closed over it, towards where that skin will be. Where the skin is
    gathered so much that the piece would lose too much of its volume with it, less of its depth goes along (`motion`);
  * the cut face is drawn to the middle of the breast, where it meets that of the other side;
  * a small pillar that lies wholly under skin that leaves hangs from the edge of the skin beside it, and turns inwards on it like a
    page, as one block: its cut face comes to stand along the middle of the breast, behind the suture;
  * round the piece the breast that stays takes along what is attached to it;
  * the rest bends, bulges and gives way like fat and gland, and keeps its volume;
  * it stays in front of the chest wall, inside the breast and under its closed skin, on its side of the middle of the breast
    and out of the pedicle;
  * where the areola comes by on its way up, it makes room: beside it or behind it, whichever is nearer.

`inputs` gathers all of that as plain arrays; `motion` solves the frames, as a `Motion` that carries any points of the piece along.
"""
from __future__ import annotations

import numpy as np
from matplotlib.tri import Triangulation
from scipy.ndimage import binary_closing, binary_opening, distance_transform_edt, gaussian_filter
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

import solid
from soft_piece import Field, SoftPiece
from surface import Inside, Surface

CELL, SMALL_CELL, SMALL_ML = 8.0, 6.0, 120.0  # mm, the cells of the soft body (the small ones for a piece of less than that)
FLAP_CELL = 5.0  # mm, those of a flap: three through its thickness
BASE = 10.0  # mm over which the hold of the tissue that stays fades into the piece
WITH_SKIN = (3.0, 14.0)  # mm under the skin that go with it (fully, not at all)
KEEPS, SHALLOWER = 0.7, (10.0, 7.0)  # share of its volume below which a piece follows its skin only down to these mm
EDGE = (3.0, 11.0)  # mm from the edge of the skin that is sutured (fully led by it, not at all)
CUT = (3.0, 9.0)  # mm from the resection: the cut face
FIRM = {"base": 200.0, "edge": 60.0, "skin": 15.0}  # firmness of the handles (that of a node of the tissue is about 40)
VOLUME, INSIST = 40.0, 0.05  # firmness of the volume of its cells, and how fast one that is pressed asks for it back
TO_MIDDLE = 0.6  # how strongly the cut face is drawn to the middle of the breast
OWN_SIDE = 3.0  # mm: skin that ends further than this beyond the middle leads the piece of the other side
BLOCK_ROUNDS, HOLDS_ON = 80, 0.03  # in which such a block finds its place; how much it is drawn to where it is led while it does
HANGS, TURNS = 0.12, 6.0  # share of a small pillar under skin that stays below which it turns on the edge of that skin, and mm from the edge from which it does so fully
SPARSE = 6.0  # mm between the samples that tell where the piece is taken
GRID = 4.0  # mm, the grid of the limits
UNDER_SKIN = 0.8  # mm that it keeps under the closed skin
HOW_FAR_OUT = 45.0  # mm: how far out of the closed skin it may stand before the closure starts
APART = 0.5  # mm that it keeps from the pedicle, and from the middle of the breast
BESIDE = 2.0  # mm that it keeps from the rim of the areola, and from its back
PASSES = 4.0  # mm: an areola that goes less than this into a piece which stands still does not move it
LETS_GO = 6.0  # mm round the way of the areola in which the tissue is not held where it was while it passes
SOLVE = {"steps": 8, "rounds": 24, "last": 160}  # steps between two stages, rounds in each; rounds in the last one


def smooth01(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def frames_of(p: np.ndarray, tri: np.ndarray, weight: np.ndarray, normals: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Spots of a sheet when it is at `p`, and its axes there (along it, along it, along its normal)."""
    n = (normals[tri] * weight[..., None]).sum(1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    along = p[tri[:, 1]] - p[tri[:, 0]]
    along -= np.einsum("ij,ij->i", along, n)[:, None] * n
    along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)
    return (p[tri] * weight[..., None]).sum(1), np.stack([along, np.cross(n, along), n], 1)


def as_block(p: np.ndarray, there: np.ndarray, weight: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """How the points `p`, as one block, come nearest to `there`: its middle, how it turns about it (axis times angle) and
    where that middle goes."""
    w = weight / weight.sum()
    a, b = w @ p, w @ there
    turn, _ = Rotation.align_vectors(there - b, p - a, w)
    return a, turn.as_rotvec(), b


def aside(x: np.ndarray, centre: np.ndarray, axis: np.ndarray, radius: float, slack) -> np.ndarray:
    """The way out of the column in front of the areola: beside it, or behind it where that is nearer."""
    arm = x - centre
    height = arm @ axis
    out = arm - height[:, None] * axis
    from_axis = np.linalg.norm(out, axis=1)
    back, side = height + BESIDE - slack, radius + BESIDE - slack - from_axis
    inside = (back > 0) & (side > 0)
    way = np.where((side < back)[:, None], side[:, None] * out / np.maximum(from_axis, 1e-6)[:, None], -back[:, None] * axis)
    return np.where(inside[:, None], way, 0.0)


def make_room(points: np.ndarray, disc: np.ndarray, faces: np.ndarray, away: np.ndarray, slack: float = 1.4, radius: float = 14.0) -> np.ndarray:
    """What is still over an areola goes out of its way (`aside`) with the tissue round it (`radius` mm), so that the piece gives
    way there and is not crumpled. `away`: from the chest, as the areola looks."""
    p, centre = np.array(points, float), disc.mean(0)
    axis = np.linalg.svd(disc - centre, full_matrices=False)[2][2]
    axis = axis if axis @ away >= 0 else -axis
    rim = float(np.linalg.norm(disc - centre, axis=1).max())
    # (a domed areola stands out of the plane of its rim)
    centre = centre + max(float(((disc - centre) @ axis).min()), -BESIDE) * axis
    for _ in range(24):
        push = aside(p, centre, axis, rim, slack)
        out = np.nonzero(np.linalg.norm(push, axis=1) > 0.05)[0]
        if not len(out):
            break
        near = cKDTree(p).sparse_distance_matrix(cKDTree(p[out]), radius, output_type="coo_matrix")
        weight = (1 - (near.data / radius) ** 2) ** 2
        total, most = np.bincount(near.row, weight, len(p)), np.zeros(len(p))
        np.maximum.at(most, near.row, weight)
        for c in range(3):
            p[:, c] += most * np.bincount(near.row, weight * push[out][near.col, c], len(p)) / np.maximum(total, 1e-9)
    return p


def signed(positions: np.ndarray, faces: np.ndarray, points: np.ndarray, reach: float = 16.0) -> np.ndarray:
    """Distance of the points to a closed mesh, positive out of it, not more than `reach`."""
    out = np.full(len(points), reach)
    near = np.nonzero(((points > positions.min(0) - reach) & (points < positions.max(0) + reach)).all(1))[0]
    out[near] = np.minimum(Surface(positions, faces).locate(points[near])[1], reach)
    inside = np.abs(Inside(positions[faces])(points[near])) > 0.5
    out[near[inside]] *= -1
    return out


def room_of(tech, lo: np.ndarray, shape: tuple, grid: np.ndarray, wall: np.ndarray) -> np.ndarray:
    """The inside of the closed breast, on a grid: mm to its border, negative out of it. From the chest wall to the skin, above
    the fold: what is behind the skin of the trunk below it, or in the crease between that and the breast, is not in it."""
    st, breast = tech.st, tech.breast
    u = np.arange(st.us[0], st.us[-1], 2.0)
    down, out = np.meshgrid(np.linspace(0, 1, 120), np.linspace(0, 1, 34), indexing="ij")
    first, last = (np.interp(u, st.us, st.V[:, k]) for k in (0, -1))
    U = np.repeat(u, down.size)
    V = (first[:, None] + (last - first)[:, None] * down.ravel()).ravel()
    base = breast.base(U, V)
    Q = np.c_[U, V, base + np.tile(out.ravel(), len(u)) * np.maximum(st.skin_r(U, V) - base, 0.0)]
    cell = np.round((tech.skin_final(Q) - lo) / GRID).astype(int)
    cell = cell[((cell >= 0) & (cell < shape)).all(1)]
    held = np.zeros(shape, bool)
    held[tuple(cell.T)] = True
    # behind the surface the chest would have without the breast, down to the wall
    chart = tech.ch.to_chart(grid)
    inside = (chart[:, 0] > u[0]) & (chart[:, 0] < u[-1])
    inside &= (chart[:, 1] > np.interp(chart[:, 0], u, last) + 2.0) & (chart[:, 1] < np.interp(chart[:, 0], u, first) - 4.0)
    inside &= (wall.ravel() > 0) & (chart[:, 2] < breast.base(chart[:, 0], chart[:, 1]) + GRID)
    held = binary_closing(held | inside.reshape(shape), np.ones((3, 3, 3), bool))
    return gaussian_filter(GRID * (distance_transform_edt(held) - distance_transform_edt(~held)), 0.7)


def inputs(tech, item: dict, side: str, pieces: dict, flap: bool, skin: list, skin_end: np.ndarray, edges: np.ndarray, deep: list, buried: list, pedicle: tuple | None, first: int, areola: tuple) -> dict:
    """Everything the motion needs, as arrays. `skin`: the patch at every frame, `skin_end` the closed skin; `edges`: its vertices
    along the lines that are sutured on this side; `deep`, `buried`: per frame how far the piece has gone, and how much of the
    skin is closed over it; `pedicle`: its triangles and its frames; `first`: the last frame before the closure; `areola`: its
    points at a time (in frames), its triangles (which face out of the body), and the frame at which it leaves."""
    st, front, piece, patch = tech.st, tech.front, pieces[side], tech.patch
    samples = piece.samples
    at = solid.points_of(samples.lo, samples.shape, samples.step)[samples.index]
    inside = piece.inside
    tissue = at[inside]
    # how firmly the breast that stays holds each sample (what is thinner than a sheet holds nothing), and the cut face
    leaves = item["resection"].inside
    taken = leaves | item["pedicle"].inside if item["pedicle"].inside.size == inside.size else leaves
    for other in pieces.values():
        taken = taken | other.inside
    of = samples.index[inside]
    stays = binary_opening(samples.grid(~taken), np.ones((3, 3, 3), bool), iterations=2)
    hold = 1 - smooth01((distance_transform_edt(~stays).ravel()[of] * samples.step - samples.step) / BASE)
    away, nearest = distance_transform_edt(~samples.grid(leaves), return_indices=True)
    away, nearest = away.ravel()[of] * samples.step, nearest.reshape(3, -1)[:, of].T
    cell = np.stack(np.unravel_index(of, samples.shape), 1)
    towards = (nearest - cell) / np.maximum(np.linalg.norm(nearest - cell, axis=1, keepdims=True), 1e-9)
    # some of them tell where it all goes
    pick = np.nonzero((cell % int(round(SPARSE / samples.step)) == 0).all(1))[0]
    q, residual = tech.inverse(st.model_to_seen(tissue[pick]))
    pick, q = pick[residual < 0.2], q[residual < 0.2]
    spots = tissue[pick]
    # the middle of the breast in the result: the meridian of the nipple, from the skin to the wall, below the areola
    v = np.linspace(-15.0, float(np.interp(st.um, st.us, st.V[:, -1])) + 5.0, 24)
    u = np.full_like(v, st.um)
    base, top = tech.breast.base(u, v), st.skin_r(u, v)
    middle = np.vstack([tech.skin_final(np.c_[u, v, base + f * (top - base)]) for f in (0.15, 0.4, 0.7, 1.0)])
    centre = middle.mean(0)
    to_side = np.linalg.svd(middle - centre)[2][2]
    to_side *= np.sign(to_side[0]) * (1 if side == "medial" else -1)
    # the nearest skin that stays (or its edge) and ends on this side: where on it, how far, and where that takes them at
    # every frame
    stay = patch.faces("stay", "skirt")
    own = stay[(skin_end[stay].mean(1) - centre) @ to_side > -OWN_SIDE]
    first_skin = Surface(skin[0], own)
    _, _, face, weight = first_skin.locate(spots)
    tri = own[face]
    on, axes = frames_of(skin[0], tri, weight, first_skin.normals)
    arm = np.einsum("nij,nj->ni", axes, spots - on)
    # where the map of the breast takes what it holds of them under that skin (the rest it draws into the line of the suture)
    column = Triangulation(patch.iso[:, 0], patch.iso[:, 1], patch.tri).get_trifinder()(*tech.rest.iso(q[:, :2]).T)
    covered = (column >= 0) & np.isin(patch.label[column], ["stay", "skirt"])
    mapped = np.where(covered[:, None], tech.final(q, "pillar"), spots)
    # a small pillar with (almost) nothing under that skin turns on its edge: what was beside the edge comes to lie behind it
    hangs = not flap and piece.volume < SMALL_ML and covered.mean() < HANGS
    beyond = np.linalg.norm(arm[:, :2], axis=1)
    facing_out = -np.sign(np.median(arm[:, 2])) or 1.0  # which way the normals of that skin look
    ahead = np.c_[arm[:, :2] / np.maximum(beyond, 1e-6)[:, None], np.zeros(len(arm))]
    led = []
    for k, frame in enumerate([*skin, skin_end]):
        on, axes = frames_of(frame, tri, weight, Surface(frame, own).normals)
        there = arm
        if hangs:
            turn = np.radians(90.0) * (~covered) * smooth01(beyond / TURNS) * (deep[k] if k < len(deep) else 1.0)
            under = -facing_out * arm[:, 2]
            there = (beyond * np.cos(turn) - under * np.sin(turn))[:, None] * ahead
            there[:, 2] = -facing_out * (beyond * np.sin(turn) + under * np.cos(turn))
        led.append(on + np.einsum("nij,ni->nj", axes, there))
    # the edges of the skin that are sutured
    from_edge = cKDTree(skin[0][edges]).query(spots)[0] if len(edges) else np.full(len(spots), 1e3)
    # the limits, on a grid round all of it
    ends = np.vstack([tissue, skin_end[np.unique(stay)]])
    ends = ends[(np.abs(ends - tissue.mean(0)) < np.ptp(tissue, axis=0) / 2 + 80.0).all(1)]
    lo, hi = ends.min(0) - 20.0, ends.max(0) + 20.0
    shape = tuple(int(n) for n in np.ceil((hi - lo) / GRID).astype(int) + 1)
    grid = solid.points_of(lo, shape, GRID)
    seen = st.model_to_seen(grid)
    wall = (seen[:, 2] - front.sample(front.wall, seen[:, :2])).reshape(shape)
    room = room_of(tech, lo, shape, grid, wall)
    used, cover = np.unique(patch.faces("stay", "nac"), return_inverse=True)
    closed = Surface(skin_end[used], cover.reshape(-1, 3))
    on, depth, normal = closed.query(grid)
    facing = 1.0 if np.median(closed.normals[:, 2]) > 0 else -1.0
    depth = facing * depth
    # past the border of the patch nothing covers it
    sides = np.sort(np.vstack([closed.f[:, [0, 1]], closed.f[:, [1, 2]], closed.f[:, [2, 0]]]), axis=1)
    sides, uses = np.unique(sides, axis=0, return_counts=True)
    past = cKDTree(closed.v[np.unique(sides[uses == 1])]).query(on)[0] < 4.0
    across = np.linalg.norm(np.cross(grid - on, normal), axis=1)
    depth = np.where(past & (across > 2.0), 60.0, depth)
    out = {
        "side": side, "flap": flap, "tissue": tissue, "sample": samples.step, "ml": piece.volume, "surface": piece.model, "faces": piece.faces,
        "spots": spots, "covered": covered, "under": np.where(hangs & ~covered, 0.0, np.linalg.norm(arm, axis=1)), "led": np.stack(led), "hangs": 0.05 + (1 - smooth01(beyond / 20.0)) if hangs else None, "mapped": mapped, "hold": hold[pick] * covered,
        "fromEdge": from_edge,
        "cut": (1 - smooth01((away[pick] - CUT[0]) / (CUT[1] - CUT[0]))) * smooth01((-(towards[pick] @ to_side) - 0.3) / 0.4),
        "deep": list(deep), "buried": list(buried), "first": first,
        "lo": lo, "wall": wall, "room": room, "depth": depth.reshape(shape), "middle": (centre, to_side), "pedicle": {},
    }
    disc_at, disc_faces, leaves = areola
    out["areola"] = {"leaves": leaves, "at": []}
    for k in range((len(deep) - 1 - leaves) * SOLVE["steps"] + 1):
        disc = disc_at(leaves + k / SOLVE["steps"])
        axis = Surface(disc, disc_faces).normals.mean(0)
        out["areola"]["at"].append((disc.mean(0), axis / np.linalg.norm(axis), float(np.linalg.norm(disc - disc.mean(0), axis=1).max())))
    if pedicle is not None:
        faces, frames = pedicle
        for i in range(first + 1, len(deep)):
            same = next((j for j in out["pedicle"] if np.abs(frames[i] - frames[j]).max() < 0.02), None)
            out["pedicle"][i] = out["pedicle"][same] if same is not None else signed(frames[i], faces, grid).reshape(shape)
    return out


def motion(data: dict) -> Motion:
    """The motion of a piece. One that would lose too much of its volume following the skin follows less of it."""
    best = None
    for deep in (WITH_SKIN[1], *SHALLOWER):
        one = Motion(data, deep)
        if best is None or one.kept > best.kept:
            best = one
        if best.kept >= KEEPS or one.block:
            break
    return best


class Motion:
    def __init__(self, data: dict, deep: float = WITH_SKIN[1]) -> None:
        self.data, self.deep = data, deep
        step = FLAP_CELL if data["flap"] else SMALL_CELL if data["ml"] < SMALL_ML else CELL
        body = self.body = SoftPiece(data["tissue"], data["sample"], data["surface"], step, VOLUME, INSIST)
        rest = body.rest
        near = cKDTree(data["spots"]).query(rest, k=12, distance_upper_bound=max(1.6 * SPARSE, 1.6 * step))
        found = np.isfinite(near[0])
        lone = ~found.any(1)
        if lone.any():
            near[1][lone, 0], found[lone, 0] = cKDTree(data["spots"]).query(rest[lone])[1], True
        index, count = np.where(found, near[1], 0), found.sum(1)
        mean = lambda values: (values[index] * found).sum(1) / count  # noqa: E731

        def shift(there: np.ndarray, weight: np.ndarray) -> np.ndarray:
            w = weight[index] * found + 1e-9
            return ((there - data["spots"])[index] * w[..., None]).sum(1) / w.sum(1)[:, None]

        covered = data["covered"].astype(float)
        with_skin = 1 - smooth01((data["under"] - WITH_SKIN[0]) / (deep - WITH_SKIN[0]))
        # the edges that are sutured
        by_edge = 1 - smooth01((data["fromEdge"] - EDGE[0]) / (EDGE[1] - EDGE[0]))
        with_skin = np.maximum(with_skin, by_edge)
        self.edge = FIRM["edge"] * mean(by_edge) ** 2
        free = 1 - self.edge / FIRM["edge"]
        hold = mean(data["hold"]) ** 2 * free
        self.hold = FIRM["base"] * hold
        self.skin = FIRM["skin"] * mean(with_skin) * free * (1 - hold)
        self.mapped = shift(data["mapped"], covered)
        self.led = np.stack([shift(frame, with_skin) for frame in data["led"]])
        self.firm = np.maximum(self.hold + self.skin + self.edge, 1e-3)
        body.hold(self.firm)
        # limits
        self.wall, self.depth, self.room = (Field(data["lo"], GRID, data[name]) for name in ("wall", "depth", "room"))
        self.pedicle = {i: Field(data["lo"], GRID, values) for i, values in data["pedicle"].items()}
        self.clear = np.minimum(self.wall(rest), 1.0)
        self.slack = np.clip(signed(data["surface"], data["faces"], rest), 0.0, 1.8 * step)
        self.cut = mean(data["cut"])
        self.block = None if data["hangs"] is None else self._block()
        if self.block:
            self.hold, self.skin = np.zeros(len(rest)), FIRM["skin"] * free
            self.firm = np.maximum(self.skin + self.edge, 1e-3)
            body.hold(self.firm)
        # what turns, turns on the part that moves least (of a small pillar wholly under skin that leaves, by the skin that leads it)
        known = np.nonzero(mean(covered) > 0.5)[0]
        way = self.mapped if len(known) else self.led[-1]
        known = known if len(known) else np.arange(len(rest))
        away = np.linalg.norm(way[known], axis=1)
        self.pivot = rest[known[away <= np.percentile(away, 15)]].mean(0)
        # the piece stands still until the closure, unless the areola goes through it before
        way = data["areola"]["at"][1 : (data["first"] - data["areola"]["leaves"]) * SOLVE["steps"] + 1]
        self.passed = any(np.linalg.norm(aside(data["surface"], *disc, 0.0), axis=1).max() > PASSES for disc in way)
        if self.passed:
            # what it goes through is not held where it was: only what is attached to the breast that stays, or to its base, is
            through = np.max([np.linalg.norm(aside(rest, *disc, self.slack - LETS_GO), axis=1) > 0 for disc in way], axis=0)
            based = FIRM["base"] * (1 - smooth01(self.wall(rest) / BASE))
            self.firm_open = np.maximum(np.where(through, np.maximum(self.hold, based), self.firm), 0.05)
        self.solve()
        sizes = [abs(np.einsum("ij,ij->", p[data["faces"][:, 0]], np.cross(p[data["faces"][:, 1]], p[data["faces"][:, 2]]))) for p in self.frames(data["surface"])]
        self.kept = min(sizes) / sizes[0]

    def _block(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The motion of a pillar that hangs from the edge of the skin, as one block (`as_block`). Its cut face comes against the
        middle of the breast; along that it is shifted and turned until it lies in the closed breast and out of the pedicle.
        Several ways of turning it are tried (as its parts are led, or its broad side to the middle; and further round): the one
        that fits best, near the edge it hangs from, is taken."""
        data = self.data
        spots, (centre, normal) = data["spots"], data["middle"]
        near = data["hangs"] / data["hangs"].sum()
        middle, turn, there = as_block(spots, data["led"][-1], data["hangs"])
        turn, own = Rotation.from_rotvec(turn), spots - middle
        thin = turn.apply(np.linalg.svd(spots - spots.mean(0), full_matrices=False)[2][2])
        flat = Rotation.align_vectors(normal[None], np.sign(thin @ normal) * thin[None])[0] * turn
        field = self.pedicle[max(self.pedicle)] if self.pedicle else None

        def out_of(x: np.ndarray) -> np.ndarray:
            """the way back into the breast, under its skin, and out of the pedicle, along the middle"""
            room = self.room(x)
            push = np.clip(UNDER_SKIN + 1.0 - room, 0.0, 25.0)[:, None] * self.room.direction(x)
            push += (np.clip(UNDER_SKIN + 1.0 - self.depth(x), 0.0, 8.0) * (room > -1.5 * GRID))[:, None] * self.depth.direction(x)
            if field is not None:
                push += np.clip(APART - field(x), 0.0, 10.0)[:, None] * field.direction(x)
            return push - (push @ normal)[:, None] * normal

        best = (np.inf, None)
        for first in (turn, flat):
            for angle in np.radians(range(0, 360, 45)):
                way, goal = Rotation.from_rotvec(angle * normal) * first, there
                for _ in range(BLOCK_ROUNDS):
                    x = way.apply(own) + goal
                    goal = goal + (APART - np.percentile((x - centre) @ normal, 5)) * normal
                    x = way.apply(own) + goal
                    push, arm = out_of(x), x - goal
                    arm -= (arm @ normal)[:, None] * normal
                    back = near @ (data["led"][-1] - x)
                    goal = goal + push.mean(0) + HOLDS_ON * (back - (back @ normal) * normal)
                    way = Rotation.from_rotvec((np.cross(arm, push) @ normal).sum() / (arm**2).sum() * normal) * way
                x = way.apply(own) + goal
                misfit = np.sqrt((out_of(x) ** 2).sum(1).mean()) + 0.1 * np.sqrt(near @ ((data["led"][-1] - x) ** 2).sum(1))
                if misfit < best[0]:
                    best = (misfit, (middle, way.as_rotvec(), goal))
        return best[1]

    def arc(self, shift: np.ndarray, w: float) -> np.ndarray:
        """The nodes taken the share `w` of their way, turning about the pivot."""
        start = self.body.rest
        a, b = start - self.pivot, start + shift - self.pivot
        la, lb = np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1)
        ua, ub = a / np.maximum(la, 1e-9)[:, None], b / np.maximum(lb, 1e-9)[:, None]
        angle = np.arccos(np.clip(np.einsum("ij,ij->i", ua, ub), -1.0, 1.0))
        sin = np.sin(angle)
        straight = sin < 1e-4
        k1 = np.where(straight, 1 - w, np.sin((1 - w) * angle) / np.where(straight, 1.0, sin))
        k2 = np.where(straight, w, np.sin(w * angle) / np.where(straight, 1.0, sin))
        turned = self.pivot + (k1[:, None] * ua + k2[:, None] * ub) * (la + w * (lb - la))[:, None]
        steady = smooth01((np.minimum(la, lb) - 10.0) / 25.0) * smooth01((2.6 - angle) / 0.6)
        return start + w * shift + steady[:, None] * (turned - start - w * shift)

    def goals(self, i: int, f: float) -> np.ndarray:
        """Where the nodes are led between the frames i - 1 and i."""
        deep, rest = self.data["deep"], self.body.rest
        w = deep[i - 1] + f * (deep[i] - deep[i - 1])
        if self.block:
            middle, turn, goal = self.block
            return Rotation.from_rotvec(w * turn).apply(rest - middle) + middle + w * (goal - middle)
        between = lambda shifts: rest + (1 - f) * shifts[i - 1] + f * shifts[i] if self.data["flap"] else self.arc(shifts[-1], w)  # noqa: E731
        goal = self.hold[:, None] * self.arc(self.mapped, w) + (self.skin + self.edge)[:, None] * between(self.led)
        return goal / self.firm[:, None]

    def limits(self, i: int, f: float):
        body, data = self.body, self.data
        disc = data["areola"]["at"][round((i - 1 + f - data["areola"]["leaves"]) * SOLVE["steps"])] if self.passed else None
        everywhere = np.ones(len(body.rest), bool)

        def push_open(x: np.ndarray) -> np.ndarray:
            """before the closure: the chest wall, and the areola"""
            out = np.maximum(self.clear - self.slack - self.wall(x), 0.0)[:, None] * self.wall.direction(x)
            way = aside(x, *disc, self.slack)
            out += way * np.minimum(1.0, 12.0 / np.maximum(np.linalg.norm(way, axis=1), 1e-6))[:, None]
            return out + body.crowded(x, 1.05 * body.step, 3.2 * body.step, everywhere)

        if i <= data["first"]:
            return push_open
        buried = data["buried"][i - 1] + f * (data["buried"][i] - data["buried"][i - 1])
        deep = data["deep"][i - 1] + f * (data["deep"][i] - data["deep"][i - 1])
        centre, normal = data["middle"]
        late = smooth01((deep - 0.4) / 0.6)
        before, after = self.pedicle.get(i - 1), self.pedicle.get(i)

        def push(x: np.ndarray) -> np.ndarray:
            out = np.maximum(self.clear - self.slack - self.wall(x), 0.0)[:, None] * self.wall.direction(x)
            # into the breast, and just under its skin
            loose = self.slack + (1 - buried) * HOW_FAR_OUT
            room = self.room(x)
            out += np.clip(-room - 0.5 * GRID - loose, 0.0, 25.0)[:, None] * self.room.direction(x)
            short = np.clip(UNDER_SKIN - loose - self.depth(x), 0.0, 8.0) * (room > -1.5 * GRID)
            out += short[:, None] * self.depth.direction(x)
            for field, share in ((before, 1 - f), (after, f)):
                if field is not None and share > 0:
                    out += share * np.clip(APART - self.slack - field(x), 0.0, 10.0)[:, None] * field.direction(x)
            if late > 0:
                beyond = (x - centre) @ normal
                out += late * np.clip(APART - self.slack - beyond, 0.0, 15.0)[:, None] * normal
                out -= late * self.cut[:, None] * TO_MIDDLE * np.clip(beyond - APART, 0.0, 12.0)[:, None] * normal
            if disc is not None and buried < 1:
                way = (1 - buried) * aside(x, *disc, self.slack)
                out += way * np.minimum(1.0, 12.0 / np.maximum(np.linalg.norm(way, axis=1), 1e-6))[:, None]
            return out + body.crowded(x, 1.05 * body.step, 3.2 * body.step, everywhere)
        return push

    def solve(self) -> None:
        data, body = self.data, self.body
        start = data["areola"]["leaves"] if self.passed else data["first"]
        self.states = [body.rest.copy()] * (start + 1)
        last = len(data["deep"]) - 1
        same = lambda i: data["deep"][i] == data["deep"][i - 1] and (not data["flap"] or np.abs(self.led[i] - self.led[i - 1]).max() < 0.02)  # noqa: E731
        moving = [i for i in range(start + 1, last + 1) if i <= data["first"] or not same(i)]
        for i in range(start + 1, last + 1):
            if i not in moving:
                self.states.append(self.states[-1])  # nothing takes it any further
                continue
            if i <= data["first"]:
                body.hold(self.firm_open)
            elif i - 1 <= data["first"]:
                body.hold(self.firm)
            for k in range(1, SOLVE["steps"] + 1):
                body.goal = self.goals(i, k / SOLVE["steps"])
                body.settle(SOLVE["rounds"], self.limits(i, k / SOLVE["steps"]))
            if i == moving[-1]:
                body.settle(SOLVE["last"], self.limits(i, 1.0))
            self.states.append(body.x.copy())

    def frames(self, points: np.ndarray) -> list[np.ndarray]:
        """Some points of the piece (standing breast) at every key frame."""
        if not len(points):
            return [points] * len(self.states)
        ties = self.body.ties(points)
        out, last = [], None
        for state in self.states:
            if last is None or last[0] is not state:
                last = (state, points.copy() if state is self.states[0] else self.body.carry(ties, state))
            out.append(last[1])
        return out
