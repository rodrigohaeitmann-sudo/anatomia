"""Vessels and nerves that slide along their course in the arm poses, instead of stretching (docs/plano-revisao-modelos.md, 2.7).

Skinning puts every section of a vessel or nerve where the tissue round it goes: what lies on the thorax stays, what lies
in the arm goes with it, and all the difference is taken by the few centimetres that cross the axilla (up to x2.6 there).
Real nerves and vessels glide in their sheaths and share that length out over their whole course. Here:

1. every mesh becomes a skeleton: sections about STEP_MM long, from bands of equal distance along the surface; branches
   and loops come out of the bands that split and join. Meshes of the same tissue that touch at rest are tied together
   where they do, so a branch goes with its parent and the plexus slides as one; where one mesh goes on inside the end of
   the next (the axillary vein in the subclavian), all along the stretch they share, so they stay one tube;
2. the posed place of the sections is the *course*: a section can glide along it at almost no cost, and leaves it only
   against a stiff spring. The lengths between sections at rest, the ends (in a muscle, at the neck, at the wrist) and a
   weak drag of the tissue do the rest (Gauss-Newton on the positions of the sections of the whole network). Pulled, a
   tube is stiff; where its course grows shorter it gives way (SLACK), and it keeps the bends it has at rest (BEND), so it
   shortens instead of folding back on itself;
   Across the axilla the course is only a guess: the tissue there is shared between the chest and the arm, and skinning
   lays the nerves in loops far below the artery. In the body the bundle runs in one sheath: where the bones that share a
   section would take it to different places (`doubt`), the artery takes the short way, slightly taut (PULL), and what lies
   within SHEATH_MM of it keeps its place round it (`_carried`); farther than LOOSE_MM a tube takes its own short way.
   Branches give way with their trunk, less and less along their length (YIELD_MM);
   Then the course is taken out of the muscles and bones it must not cross (`clear`) and the lengths are shared out again,
   CLEARED times by turns, as each undoes a little of the other;
3. the mesh goes with the sections, each one turned as a rigid ring along its new direction: tubes do not open or flatten,
   and are only squeezed or drawn out along their length as much as their sections were. The arm turns about its own axis
   too: that twist is spread along the tube (TWIST_MM), or it would wring its neck where it crosses the joint;
4. what the rings leave uneven (a bend, a branching) is evened out: the mesh as rigid as possible, every edge judged by its
   own length, with the mean of its sections where they were put and every vertex near its ring (NearlyRigid).

`TubeNetwork(meshes, tissue).relax(posed, …)` takes and returns vertices in millimetres.
"""
from __future__ import annotations

import re

import numpy as np
import trimesh
from scipy.sparse import coo_matrix, csr_matrix, diags
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from surface import Surface

STEP_MM = 3.0  # length of a section
FINE_MM = 1.6  # the surface is sampled this fine to find the sections
TOUCH_MM = 2.0  # an end this near another mesh of the same tissue is tied to it
REACH_MM = 60.0  # how far along its course a section may look for its place
# weights, per millimetre of tube: a strain e costs e^2, so these say which displacement is worth a strain of 10%
COURSE = 0.01 / 2.5**2  # off the course
DRAG = 0.01 / 45.0**2  # along the course
END = 0.5 / 6.0**2  # a free end (per end: against 10% over 50 mm)
TIE = 0.5 / 0.4**2  # a branch off its parent
SLACK = 0.1  # how stiff a tube is against being shortened, of what it is against being stretched
BEND = 0.01  # against bending, at least: enough that a tube shortened by a third does not buckle
ROUND = 2.0  # and corners are rounded over about this many radii of the tube: a thick vessel does not turn in its own width
TWIST_MM = 60.0  # the twist about the axis is spread this far to either side
SLEEVE = 0.8  # two courses nearer to each other than this share of the radius are one tube inside the other
ROUNDS = 40
SETTLED_MM = 0.02
DOUBT_MM = 2.5  # a section whose bones would take it to places this far apart is held half as firmly to its course
PULL = 0.12  # and what is drawn across such tissue is as taut as if it had been drawn out by this much
SHEATH_MM, LOOSE_MM = 35.0, 60.0  # nearer to the artery than the first the bundle goes with it, farther than the second not
SHARED_MM = 10.0  # by how much of its length: a section goes with the stretch of the artery beside it
YIELD_MM = 30.0  # a branch gives way with its trunk this far from it
CLEARED = 4  # times that the course is taken out of the muscles and the lengths are shared out again
HOLD = 0.005  # how firmly the evened mesh keeps the mean of its sections
KEEP = 0.03  # and how firmly every vertex keeps to its ring, of the stiffness of its edges: by its edges alone a bent tube
# with long triangles cuts the corner and loses up to half its calibre
EVEN_ROUNDS = 15
JOINT_ROUNDS = 6  # times that the turns of tied sections are shared among them
# corrections made mesh by mesh are shared where the meshes join: a joint goes with the piece that was moved most (LED: what a
# move of 1 mm weighs more than none), and what follows it does so over about FOLLOWS_MM of its length
LED, FOLLOWS_MM, TIED = 0.1, 12.0, 1e4
# they touch in the model, but one belongs to the arm or to the latissimus and the other to the wall of the chest
STRANGERS = ((r"thoracodorsal nerve", r"intercostal nerve"), (r"ulnar nerve", r"intercostal nerve"))


def weld(pos: np.ndarray, idx: np.ndarray, grid: float = 0.01) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    _, first, inverse = np.unique(np.round(pos / grid).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    inverse = inverse.ravel()
    f = inverse[idx]
    return pos[first], f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])], inverse


def edge_graph(v: np.ndarray, f: np.ndarray) -> csr_matrix:
    e = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0)
    d = np.maximum(np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1), 1e-6)
    return coo_matrix((np.r_[d, d], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(len(v), len(v))).tocsr()


def closest_rotation(m: np.ndarray) -> np.ndarray:
    """The rotations nearest to a stack of 3x3 matrices."""
    u, _, vt = np.linalg.svd(m)
    flip = np.linalg.det(u @ vt) < 0
    u[flip, :, 2] *= -1
    return u @ vt


def shortest_turn(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The rotations that take the unit vectors `a` to `b` the shortest way."""
    w, c = np.cross(a, b), (a * b).sum(1)
    m = np.zeros((len(a), 3, 3))
    m[:, 2, 1], m[:, 0, 2], m[:, 1, 0] = w.T
    m -= m.transpose(0, 2, 1)
    return np.eye(3) + m + m @ m / np.maximum(1 + c, 1e-6)[:, None, None]


class Skeleton:
    """Sections of one mesh: `pos` at rest, `edges` between neighbours, `mean` (sections x vertices) their mean place."""

    def __init__(self, pos: np.ndarray, idx: np.ndarray):
        v, f, self.inverse = weld(pos, idx)
        fine, fine_f = trimesh.remesh.subdivide_to_size(v, f, FINE_MM, max_iter=12)
        fine, fine_f, _ = weld(fine, fine_f)
        graph = edge_graph(fine, fine_f)
        count, piece = connected_components(graph, directed=False)
        band = np.zeros(len(fine), np.int64)
        for c in range(count):
            rows = np.nonzero(piece == c)[0]
            start = rows[0]
            for _ in range(2):  # from one end: the farthest vertex of the farthest vertex
                d = dijkstra(graph, directed=False, indices=start)
                start = rows[np.argmax(d[rows])]
            d = dijkstra(graph, directed=False, indices=start)[rows]
            n = max(int(round(d.max() / STEP_MM)), 1)
            band[rows] = np.minimum((d / max(d.max(), 1e-9) * n).astype(np.int64), n - 1)
        # sections: the connected pieces of every band
        e = graph.tocoo()
        same = band[e.row] == band[e.col]
        count, section = connected_components(coo_matrix((np.ones(same.sum()), (e.row[same], e.col[same])), shape=graph.shape), directed=False)
        size = np.bincount(section, minlength=count)
        pairs = np.unique(np.sort(np.c_[section[e.row[~same]], section[e.col[~same]]], 1), axis=0)
        # crumbs of a band (a few points cut off by an uneven edge) go with the neighbour they touch most
        for s in np.nonzero(size < 4)[0]:
            near = pairs[(pairs == s).any(1)]
            if len(near):
                other = near[near != s]
                section[section == s] = other[np.argmax(size[other])]
        _, section = np.unique(section, return_inverse=True)
        section = section.ravel()
        count = int(section.max()) + 1
        a, b = section[e.row], section[e.col]
        self.edges = np.unique(np.sort(np.c_[a[a != b], b[a != b]], 1), axis=0) if (a != b).any() else np.zeros((0, 2), np.int64)
        # posed places of the fine points come from the vertices of the mesh
        surface = Surface(v, f)
        _, _, face, w = surface.locate(fine)
        to_fine = coo_matrix((w.ravel(), (np.repeat(np.arange(len(fine)), 3), f[face].ravel())), shape=(len(fine), len(v))).tocsr()
        share = diags(1 / np.bincount(section, minlength=count)) @ coo_matrix((np.ones(len(fine)), (section, np.arange(len(fine)))), shape=(count, len(fine))).tocsr()
        self.rest, self.faces, self.fine, self.section, self.to_fine = v, f, fine, section, to_fine
        self.mean = share @ to_fine
        self.pos = self.mean @ v
        self.radius = np.sqrt(share @ ((fine - self.pos[section]) ** 2).sum(1))
        # which way the tube runs at every section
        between = self.pos[self.edges[:, 1]] - self.pos[self.edges[:, 0]]
        run = np.zeros((count, 3, 3))
        for side in self.edges.T:
            np.add.at(run, side, between[:, :, None] * between[:, None, :])
        self.axis = np.linalg.eigh(run)[1][:, :, 2]
        # every vertex goes with the sections near its own: their weights fall off along the tube
        self.own = own = section[cKDTree(fine).query(v)[1]]
        ring = coo_matrix((np.ones(2 * len(self.edges) + count), (np.r_[self.edges[:, 0], self.edges[:, 1], np.arange(count)], np.r_[self.edges[:, 1], self.edges[:, 0], np.arange(count)])), shape=(count, count)).tocsr()
        ring = (ring @ ring).tocsr()
        start, near = ring.indptr, ring.indices
        n = (start[1:] - start[:-1])[own]
        rows = np.repeat(np.arange(len(v)), n)
        cols = near[np.repeat(start[own], n) + np.arange(len(rows)) - np.repeat(np.cumsum(n) - n, n)]
        d2 = ((v[rows] - self.pos[cols]) ** 2).sum(1)
        least = np.full(len(v), np.inf)
        np.minimum.at(least, rows, d2)
        w = np.exp(-(d2 - least[rows]) / (2 * (0.75 * STEP_MM) ** 2))
        total = np.bincount(rows, w, len(v))
        self.skin = (rows, cols, w / total[rows])


class NearlyRigid:
    """The mesh of a skeleton as rigid as possible round the places given to its sections (local and global steps by turns).
    `keep`: how firmly every vertex keeps to its ring."""

    def __init__(self, part: Skeleton, keep: float = KEEP):
        self.part, f, n = part, part.faces, len(part.rest)
        self.i, self.j = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0).T
        self.d = part.rest[self.i] - part.rest[self.j]
        self.w = 1 / np.maximum(np.linalg.norm(self.d, axis=1), 0.3) ** 2  # strain counts, not length
        i, j, w = self.i, self.j, self.w
        laplacian = coo_matrix((np.r_[w, w, -w, -w], (np.r_[i, j, i, j], np.r_[i, j, j, i])), shape=(n, n)).tocsr()
        self.held = part.mean.T @ diags(HOLD * np.asarray((part.mean > 0).sum(1)).ravel())
        self.keep = keep * laplacian.diagonal() + 1e-6
        self.lu = splu((laplacian + self.held @ part.mean + diags(self.keep)).tocsc())

    def __call__(self, v: np.ndarray, goal: np.ndarray | None = None, length: np.ndarray | None = None) -> np.ndarray:
        """`goal`: the places of the sections, if they are not those of `v`. What the stiffness of the tube keeps them short
        of is asked for again in the next round. `length`: of every section, against rest: judged by the lengths at rest
        alone, the long triangles of a tube that is pulled wring its neck rather than give."""
        i, j, n = self.i, self.j, len(v)
        d = self.d
        if length is not None:
            a, b = self.part.own[i], self.part.own[j]
            d = d + ((0.5 * (length[a] + length[b]) - 1) * (d * self.part.axis[a]).sum(1))[:, None] * self.part.axis[a]
        goal = self.part.mean @ v if goal is None else goal
        asked, ring = goal.copy(), self.keep[:, None] * v
        ends = np.r_[i, j]
        for _ in range(EVEN_ROUNDS):
            pull = ((self.w[:, None] * (v[i] - v[j]))[:, :, None] * d[:, None, :]).reshape(-1, 9)
            turn = np.stack([np.bincount(ends, np.r_[pull[:, k], pull[:, k]], n) for k in range(9)], 1).reshape(-1, 3, 3)
            turn = closest_rotation(turn)
            half = 0.5 * self.w[:, None] * np.einsum("nij,nj->ni", turn[i] + turn[j], d)
            v = self.lu.solve(np.stack([np.bincount(ends, np.r_[half[:, k], -half[:, k]], n) for k in range(3)], 1) + self.held @ asked + ring)
            asked += goal - self.part.mean @ v
        return v


def strangers(a: str, b: str) -> bool:
    """Two nerves (their names in the source) that touch in the model without being joined in the body."""
    return any(re.search(p, x) and re.search(q, y) for p, q in STRANGERS for x, y in ((a, b), (b, a)))


class TubeNetwork:
    """`meshes` give way together. `still`: those that stay where they are; what is joined to one of them is held there, but
    for the pairs of `apart` (names of meshes)."""

    def __init__(self, meshes: dict[str, tuple[np.ndarray, np.ndarray]], tissue: dict[str, str], still: dict[str, tuple[np.ndarray, np.ndarray]] | None = None, apart=lambda a, b: False):
        self.names = list(meshes)
        self.parts = {name: Skeleton(*meshes[name]) for name in self.names}
        self.even = {name: NearlyRigid(part) for name, part in self.parts.items()}
        self.start = dict(zip(self.names, np.cumsum([0] + [len(p.pos) for p in self.parts.values()])))
        self.y = np.vstack([p.pos for p in self.parts.values()])
        self.edges = np.vstack([p.edges + self.start[n] for n, p in self.parts.items()])
        self.length = np.maximum(np.linalg.norm(self.y[self.edges[:, 0]] - self.y[self.edges[:, 1]], axis=1), 0.3)
        count = len(self.y)
        self.share = np.maximum(0.5 * (np.bincount(self.edges[:, 0], self.length, count) + np.bincount(self.edges[:, 1], self.length, count)), 0.5)
        degree = np.bincount(self.edges.ravel(), minlength=count)
        # ends that touch other meshes of the same tissue are tied to the nearest section of each; the others are free ends
        self.ties = []
        ends = np.nonzero(degree <= 1)[0]
        owner = np.concatenate([np.full(len(p.pos), i) for i, p in enumerate(self.parts.values())])
        points = [p.fine for p in self.parts.values()]
        trees = [cKDTree(p) for p in points]
        free = []
        for k in ends:
            i = owner[k]
            part = self.parts[self.names[i]]
            mine = part.fine[part.section == k - self.start[self.names[i]]]
            before = len(self.ties)
            for j, name in enumerate(self.names):
                if j == i or tissue[name] != tissue[self.names[i]]:
                    continue
                d, at = trees[j].query(mine, distance_upper_bound=TOUCH_MM)
                q = int(np.argmin(d))
                if np.isfinite(d[q]):  # to all of them: two branches that part at one place hold on to the trunk, not to each other alone
                    self.ties.append((k, int(self.parts[name].section[at[q]] + self.start[name])))
            if len(self.ties) == before:
                free.append(k)
        self.ties = np.array(self.ties, np.int64).reshape(-1, 2)
        self.free = np.array(free, np.int64)
        # every section between two others: what bends there
        mate = [[] for _ in range(count)]
        for a, b in self.edges:
            mate[a].append(b)
            mate[b].append(a)
        self.bends = np.array([(m[0], k, m[1]) for k, m in enumerate(mate) if len(m) == 2], np.int64).reshape(-1, 3)
        thick = np.sqrt(np.maximum(np.concatenate([p.radius for p in self.parts.values()]) ** 2 - STEP_MM**2 / 12, 0.0))
        # a beam on the springs that hold the course rounds its corners over (stiffness / spring) ** (1 / 4)
        self.stiff = np.maximum(COURSE * (ROUND * thick[self.bends[:, 1]]) ** 4 / STEP_MM**3, BEND)
        kind = np.array([tissue[n] for n in self.names])[owner]
        a, b = cKDTree(self.y).query_pairs(SLEEVE * thick.max(), output_type="ndarray").T
        inside = (owner[a] != owner[b]) & (kind[a] == kind[b]) & (np.linalg.norm(self.y[a] - self.y[b], axis=1) < SLEEVE * np.maximum(thick[a], thick[b]))
        self.ties = np.unique(np.vstack([np.sort(self.ties, 1), np.sort(np.c_[a, b][inside], 1)]), axis=0)
        self.pins = self._pinned(points, trees, tissue, still or {}, apart)
        # the pieces of the course each section may glide along
        links = self.links = coo_matrix((np.r_[self.length, self.length, np.full(2 * len(self.ties), 0.5)], (np.r_[self.edges[:, 0], self.edges[:, 1], self.ties[:, 0], self.ties[:, 1]], np.r_[self.edges[:, 1], self.edges[:, 0], self.ties[:, 1], self.ties[:, 0]])), shape=(count, count)).tocsr()
        reach = dijkstra(links, directed=False, limit=REACH_MM)
        near = np.isfinite(reach)
        self.link_k, self.link_e = np.nonzero(near[:, self.edges[:, 0]] & near[:, self.edges[:, 1]])
        self.first = np.searchsorted(self.link_k, np.arange(count + 1))

    def _pinned(self, points: list[np.ndarray], trees: list[cKDTree], tissue: dict[str, str], still: dict, apart) -> np.ndarray:
        """The sections that meet a mesh which does not move: where an end of the one touches the other."""
        pins = set()
        for name, (v, f) in still.items():
            some = [i for i, p in enumerate(points) if tissue[self.names[i]] == tissue[name] and not apart(name, self.names[i]) and (p.min(0) < v.max(0) + TOUCH_MM).all() and (p.max(0) > v.min(0) - TOUCH_MM).all()]
            if not some:
                continue
            other = Skeleton(v, f)
            ends = np.isin(other.section, np.nonzero(np.bincount(other.edges.ravel(), minlength=len(other.pos)) <= 1)[0])
            tree = cKDTree(other.fine)
            for i in some:
                part, first = self.parts[self.names[i]], self.start[self.names[i]]
                d, at = trees[i].query(other.fine[ends], distance_upper_bound=TOUCH_MM)
                pins |= {int(first + s) for s in np.unique(part.section[at[np.isfinite(d)]])}
                last = np.nonzero(np.bincount(part.edges.ravel(), minlength=len(part.pos)) <= 1)[0]
                mine = np.isin(part.section, last)
                near = np.isfinite(tree.query(part.fine[mine], distance_upper_bound=TOUCH_MM)[0])
                pins |= {int(first + s) for s in np.unique(part.section[mine][near])}
        return np.array(sorted(pins), np.int64)

    def _course(self, y: np.ndarray, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Nearest point of the course to every section, and its direction there."""
        a, b = p[self.edges[:, 0]], p[self.edges[:, 1]]
        ab = b - a
        n2 = np.maximum((ab * ab).sum(1), 1e-9)
        k, e = self.link_k, self.link_e
        t = np.clip(((y[k] - a[e]) * ab[e]).sum(1) / n2[e], 0, 1)
        q = a[e] + t[:, None] * ab[e]
        d = ((y[k] - q) ** 2).sum(1)
        order = np.lexsort((d, k))
        first = order[self.first[:-1][self.first[:-1] < self.first[1:]]]
        point, way = p.copy(), np.zeros_like(p)
        point[k[first]] = q[first]
        way[k[first]] = ab[e[first]] / np.sqrt(n2[e[first]])[:, None]
        return point, way

    def _turns(self, y: np.ndarray, turn: np.ndarray) -> np.ndarray:
        """The turn of every section placed at `y`: its axis along the course and, about that axis, the twist the posed tissue
        gave it spread over TWIST_MM. One angle per section is asked for: against the frame carried along the course without
        twist (parallel transport, at rest and in the pose), neighbours should not differ."""
        i, j = self.edges.T
        rest, now = self.y[j] - self.y[i], y[j] - y[i]
        unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
        way = unit(now)[:, :, None] * unit(rest)[:, None, :]
        turn = turn.copy()
        np.add.at(turn, i, 4 * way)
        np.add.at(turn, j, 4 * way)
        turn = closest_rotation(turn)
        axis = np.concatenate([p.axis for p in self.parts.values()])
        same = np.where((axis[i] * axis[j]).sum(1) < 0, -1.0, 1.0)  # the axes of two neighbours may point opposite ways
        along = np.einsum("nij,nj->ni", turn, axis)
        carried = shortest_turn(along[i], same[:, None] * along[j]) @ turn[i] @ shortest_turn(axis[i], same[:, None] * axis[j]).transpose(0, 2, 1)
        off = turn[j] @ carried.transpose(0, 2, 1)
        about = np.stack([off[:, 2, 1] - off[:, 1, 2], off[:, 0, 2] - off[:, 2, 0], off[:, 1, 0] - off[:, 0, 1]], 1)
        twist = np.arctan2((about * same[:, None] * along[j]).sum(1), np.trace(off, axis1=1, axis2=2) - 1)
        n, w = len(y), 1 / self.length
        system = coo_matrix((np.r_[w, w, -same * w, -same * w, self.share / TWIST_MM**2 + 1e-9], (np.r_[i, j, i, j, np.arange(n)], np.r_[i, j, j, i, np.arange(n)])), shape=(n, n)).tocsc()
        angle = splu(system).solve(np.bincount(i, w * twist, n) - np.bincount(j, same * w * twist, n))
        cross = np.zeros((n, 3, 3))
        cross[:, 2, 1], cross[:, 0, 2], cross[:, 1, 0] = along.T
        cross -= cross.transpose(0, 2, 1)
        return (np.eye(3) + np.sin(angle)[:, None, None] * cross + (1 - np.cos(angle))[:, None, None] * (cross @ cross)) @ turn

    def _joints(self, turn: np.ndarray) -> np.ndarray:
        """The turn of every joint: sections tied to each other turn as one, or where three trunks meet each would hold the
        others where its own turn says, and the joint would stay open."""
        a, b = self.ties.T
        for _ in range(JOINT_ROUNDS):
            wider = turn.copy()
            np.add.at(wider, a, turn[b])
            np.add.at(wider, b, turn[a])
            turn = closest_rotation(wider)
        return turn

    def _solve(self, p: np.ndarray, turn: np.ndarray, firm: np.ndarray | None = None) -> np.ndarray:
        """Places of the sections, starting from the course `p`, each held to it as `firm` (0..1) as it is told."""
        n = len(p)
        i, j = self.edges.T
        rest = self.length
        firm = np.ones(n) if firm is None else firm
        goal = rest * (1 - PULL * (1 - np.minimum(firm[i], firm[j])))
        ta, tb = self.ties.T
        offset = np.einsum("nij,nj->ni", self._joints(turn)[tb], self.y[ta] - self.y[tb])
        ba, bk, bc = self.bends.T
        # the bends of the tube at rest: they belong to the tissue round it, and count as much as that does
        curl = firm[bk][:, None] * np.einsum("nij,nj->ni", turn[bk], self.y[ba] - 2 * self.y[bk] + self.y[bc])
        course, drag = COURSE * self.share * firm, DRAG * self.share * firm
        drag[self.free] += END
        y = p.copy()
        eye = np.eye(3)
        for _ in range(ROUNDS):
            point, way = self._course(y, p)
            d = y[j] - y[i]
            length = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
            u = d / length[:, None]
            # springs: stiff along the tube when pulled, and with a part across then
            across = np.maximum(1 - goal / length, 0)
            stiff = np.where(length < goal, SLACK, 1.0)
            block = (u[:, :, None] * u[:, None, :] + across[:, None, None] * (eye - u[:, :, None] * u[:, None, :])) * (stiff / rest)[:, None, None]
            force = (stiff * (length - goal) / rest)[:, None] * u
            off = course[:, None, None] * (eye - way[:, :, None] * way[:, None, :])
            hold = off + drag[:, None, None] * eye
            hold[self.pins] += TIE * eye
            g = np.einsum("nij,nj->ni", off, y - point) + drag[:, None] * (y - p)
            np.add.at(g, i, -force)
            np.add.at(g, j, force)
            slack = y[ta] - y[tb] - offset
            np.add.at(g, ta, TIE * slack)
            np.add.at(g, tb, -TIE * slack)
            g[self.pins] += TIE * (y[self.pins] - self.y[self.pins])
            tie = np.broadcast_to(TIE * eye, (len(ta), 3, 3))
            bent = self.stiff[:, None] * (y[ba] - 2 * y[bk] + y[bc] - curl)
            for at, share in ((ba, 1.0), (bk, -2.0), (bc, 1.0)):
                np.add.at(g, at, share * bent)
            bend = self.stiff[:, None, None] * eye
            rows = np.concatenate([np.arange(n), i, j, i, j, ta, tb, ta, tb] + [at for at in (ba, bk, bc) for _ in range(3)])
            cols = np.concatenate([np.arange(n), i, j, j, i, ta, tb, tb, ta] + [ba, bk, bc] * 3)
            blocks = np.concatenate([hold, block, block, -block, -block, tie, tie, -tie, -tie] + [a * b * bend for a in (1.0, -2.0, 1.0) for b in (1.0, -2.0, 1.0)])
            r = (rows[:, None, None] * 3 + np.arange(3)[None, :, None]).repeat(3, 2).ravel()
            c = (cols[:, None, None] * 3 + np.arange(3)[None, None, :]).repeat(3, 1).ravel()
            step = -splu(coo_matrix((blocks.ravel(), (r, c)), shape=(3 * n, 3 * n)).tocsc()).solve(g.ravel()).reshape(-1, 3)
            size = np.linalg.norm(step, axis=1).max()
            y = y + step * min(1.0, 8.0 / max(size, 1e-9))
            if size < SETTLED_MM:
                break
        return y

    def _carried(self, course: np.ndarray, turn: np.ndarray, doubt: dict[str, np.ndarray], artery: list[str]) -> tuple[np.ndarray, np.ndarray]:
        """The course with the bundle round its artery, and how firmly (0..1) each section is held to it: less, the farther
        apart the bones that share it would take it, where the artery does not carry it."""
        n = len(self.y)
        sure, bundle, trunk = np.ones(n), np.zeros(n, bool), np.zeros(n, bool)
        for name, values in doubt.items():
            part = self.parts[name]
            rows = np.arange(self.start[name], self.start[name] + len(part.pos))
            each = np.bincount(part.inverse, values, len(part.rest)) / np.bincount(part.inverse, minlength=len(part.rest))
            sure[rows] = 1 / (1 + (part.mean @ each / DOUBT_MM) ** 2)
            (trunk if name in artery else bundle)[rows] = True
        a, k = np.nonzero(trunk)[0], np.nonzero(bundle)[0]
        # the artery takes the short way first; its branches give way with it, and so do those of the others later
        held = np.where(trunk, sure, 1.0)
        far, _, source = dijkstra(self.links, directed=False, indices=a, limit=5 * YIELD_MM, min_only=True, return_predecessors=True)
        near = np.nonzero(~trunk & np.isfinite(far))[0]
        held[near] = 1 - (1 - sure[source[near]]) * np.exp(-far[near] / YIELD_MM)
        out = course.copy()
        out[trunk] = self._solve(course, self._turns(course, turn), held)[trunk]
        frame = self._turns(np.where(trunk[:, None], out, course), turn)
        off = self.y[k][:, None] - self.y[a]
        d2 = (off**2).sum(2)
        least = d2.min(1)
        w = np.exp(-(d2 - least[:, None]) / (2 * SHARED_MM**2)) * self.share[a]
        w /= w.sum(1, keepdims=True)
        beside = np.einsum("ka,kai->ki", w, out[a] + np.einsum("aij,kaj->kai", frame[a], off))
        part = np.clip((LOOSE_MM - np.sqrt(least)) / (LOOSE_MM - SHEATH_MM), 0, 1)
        part = (part * part * (3 - 2 * part)) * (1 - sure[k])
        out[k] += part[:, None] * (beside - course[k])
        firm = np.ones(n)
        firm[k] = sure[k] + part
        far, _, source = dijkstra(self.links, directed=False, indices=np.r_[k, a], limit=5 * YIELD_MM, min_only=True, return_predecessors=True)
        near = np.nonzero(~bundle & ~trunk & np.isfinite(far))[0]
        out[near] += np.exp(-far[near] / YIELD_MM)[:, None] * (out - course)[source[near]]
        return out, firm

    def _centres(self, places: dict[str, np.ndarray]) -> np.ndarray:
        """The middle of every section, with the vertices of the meshes at `places`."""
        out = []
        for name, part in self.parts.items():
            at = np.zeros_like(part.rest)
            at[part.inverse] = places[name]
            out.append(part.mean @ at)
        return np.vstack(out)

    def joined(self, before: dict[str, np.ndarray], after: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        """What was corrected mesh by mesh (out of a bone, over the ribs, under the skin) shared where the meshes join, so
        that no joint opens: there the one that was moved most leads, and the others follow it, less and less along their
        course; what is joined to a mesh that stays goes back to it."""
        moves = self._centres(after) - self._centres(before)
        if np.linalg.norm(moves, axis=1).max(initial=0) < 0.05:
            return after
        n, (i, j), (a, b) = len(moves), self.edges.T, self.ties.T
        pairs = lambda p, q, w: coo_matrix((np.r_[w, w, -w, -w], (np.r_[p, q, p, q], np.r_[p, q, q, p])), shape=(n, n))
        firm = self.share * (LED + np.linalg.norm(moves, axis=1))
        tied = pairs(a, b, np.full(len(a), TIED))
        held = np.zeros(n)
        held[self.pins] = TIED
        system = diags(firm + held) + pairs(i, j, LED * FOLLOWS_MM**2 / self.length) + tied
        rest = splu(system.tocsc()).solve(-(tied @ moves) - held[:, None] * moves)
        out = {}
        for name, part in self.parts.items():
            rows, cols, w = part.skin
            more = rest[self.start[name] + cols] * w[:, None]
            out[name] = after[name] + np.stack([np.bincount(rows, more[:, k], len(part.rest)) for k in range(3)], 1)[part.inverse]
        return out

    def relax(self, posed: dict[str, np.ndarray], doubt: dict[str, np.ndarray] | None = None, artery: list[str] = [], clear=None) -> tuple[dict[str, np.ndarray], dict[str, float]]:
        """The posed meshes with their sections glided along the course; and the greatest strain left of each mesh. `doubt`:
        of the meshes that cross the axilla, how far apart (mm) the bones that share each vertex would take it, and `artery`
        the ones among them that carry the others. `clear` takes the course (the places of all the sections) out of what it
        may not run through; its second argument tells that they were taken out once already."""
        course, turn = [], []
        welded = {}
        for name, part in self.parts.items():
            q = np.zeros_like(part.rest)
            q[part.inverse] = posed[name]
            welded[name] = q
            p = part.mean @ q
            course.append(p)
            spread = part.to_fine @ q - p[part.section]
            cov = np.zeros((len(p), 3, 3))
            np.add.at(cov, part.section, spread[:, :, None] * (part.fine - part.pos[part.section])[:, None, :])
            a, b = part.edges.T
            between = (p[b] - p[a])[:, :, None] * (part.pos[b] - part.pos[a])[:, None, :] * 10
            np.add.at(cov, a, between)
            np.add.at(cov, b, between)
            for _ in range(3):  # shared with the neighbours: the turn of a section does not depend on a few vertices
                wider = cov.copy()
                np.add.at(wider, a, cov[b])
                np.add.at(wider, b, cov[a])
                cov = wider
            turn.append(closest_rotation(cov))
        course, turn = np.vstack(course), np.concatenate(turn)
        if doubt:
            course, firm = self._carried(course, turn, doubt, artery)
            course = np.where((firm < 0.98)[:, None], self._solve(course, self._turns(course, turn), firm), course)
        for k in range(1 if clear is None else CLEARED):  # what the lengths draw into a muscle again is taken out again
            if clear is not None:
                course = clear(course if k == 0 else y, k > 0)
            turn = self._turns(course, turn)
            y = self._solve(course, turn)
        turn = self._turns(y, turn)
        i, j = self.edges.T
        strain = np.linalg.norm(y[j] - y[i], axis=1) / self.length
        links = np.bincount(self.edges.ravel(), minlength=len(y))
        length = np.where(links > 0, (np.bincount(i, strain, len(y)) + np.bincount(j, strain, len(y))) / np.maximum(links, 1), 1.0)
        out, worst = {}, {}
        for name, part in self.parts.items():
            s, n = self.start[name], len(part.pos)
            rows, cols, w = part.skin
            now = length[s:s + n]
            off = part.rest[rows] - part.pos[cols]
            off = off + ((now[cols] - 1) * (off * part.axis[cols]).sum(1))[:, None] * part.axis[cols]
            place = y[s:s + n][cols] + np.einsum("nij,nj->ni", turn[s:s + n][cols], off)
            v = np.stack([np.bincount(rows, w * place[:, k], len(part.rest)) for k in range(3)], 1)
            out[name] = self.even[name](v, length=now)[part.inverse]
            mine = (i >= s) & (i < s + n)
            worst[name] = float(strain[mine].max()) if mine.any() else 1.0
        self.sections, self.course = y, course
        return out, worst
