"""Vessels and nerves that slide along their course in the arm poses, instead of stretching (docs/plano-revisao-modelos.md, 2.7).

Skinning puts every section of a vessel or nerve where the tissue round it goes: what lies on the thorax stays, what lies
in the arm goes with it, and all the difference is taken by the few centimetres that cross the axilla (up to x2.6 there).
Real nerves and vessels glide in their sheaths and share that length out over their whole course. Here:

1. every mesh becomes a skeleton: sections about STEP_MM long, from bands of equal distance along the surface; branches
   and loops come out of the bands that split and join. Meshes of the same tissue that touch at rest are tied together
   where they do, so a branch goes with its parent and the plexus slides as one;
2. the posed place of the sections is the *course*: a section can glide along it at almost no cost, and leaves it only
   against a stiff spring. The lengths between sections at rest, the ends (in a muscle, at the neck, at the wrist) and a
   weak drag of the tissue do the rest (Gauss-Newton on the positions of the sections of the whole network);
3. the mesh goes with the sections, each one turned as a rigid ring along its new direction: tubes do not open or flatten;
4. what the rings leave uneven (a bend, a branching) is evened out: the mesh as rigid as possible, every edge judged by its
   own length, with the mean of its sections where they were put (NearlyRigid).

`TubeNetwork(meshes, tissue).relax(posed)` takes and returns vertices in millimetres.
"""
from __future__ import annotations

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
ROUNDS = 40
SETTLED_MM = 0.02
HOLD = 0.005  # how firmly the evened mesh keeps the mean of its sections
EVEN_ROUNDS = 15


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
        # every vertex goes with the sections near its own: their weights fall off along the tube
        own = section[cKDTree(fine).query(v)[1]]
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
    """The mesh of a skeleton as rigid as possible round the places given to its sections (local and global steps by turns)."""

    def __init__(self, part: Skeleton):
        self.part, f, n = part, part.faces, len(part.rest)
        self.i, self.j = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0).T
        self.d = part.rest[self.i] - part.rest[self.j]
        self.w = 1 / np.maximum(np.linalg.norm(self.d, axis=1), 0.3) ** 2  # strain counts, not length
        i, j, w = self.i, self.j, self.w
        laplacian = coo_matrix((np.r_[w, w, -w, -w], (np.r_[i, j, i, j], np.r_[i, j, j, i])), shape=(n, n)).tocsr()
        self.held = part.mean.T @ diags(HOLD * np.asarray((part.mean > 0).sum(1)).ravel())
        self.lu = splu((laplacian + self.held @ part.mean + 1e-6 * diags(np.ones(n))).tocsc())

    def __call__(self, v: np.ndarray) -> np.ndarray:
        i, j, place, n = self.i, self.j, self.held @ (self.part.mean @ v), len(v)
        ends = np.r_[i, j]
        for _ in range(EVEN_ROUNDS):
            pull = ((self.w[:, None] * (v[i] - v[j]))[:, :, None] * self.d[:, None, :]).reshape(-1, 9)
            turn = np.stack([np.bincount(ends, np.r_[pull[:, k], pull[:, k]], n) for k in range(9)], 1).reshape(-1, 3, 3)
            turn = closest_rotation(turn)
            half = 0.5 * self.w[:, None] * np.einsum("nij,nj->ni", turn[i] + turn[j], self.d)
            v = self.lu.solve(np.stack([np.bincount(ends, np.r_[half[:, k], -half[:, k]], n) for k in range(3)], 1) + place + 1e-6 * v)
        return v


class TubeNetwork:
    def __init__(self, meshes: dict[str, tuple[np.ndarray, np.ndarray]], tissue: dict[str, str]):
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
        # ends that touch another mesh of the same tissue are tied to its nearest section; the others are free ends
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
            best = (TOUCH_MM, -1)
            for j, name in enumerate(self.names):
                if j == i or tissue[name] != tissue[self.names[i]]:
                    continue
                d, at = trees[j].query(mine, distance_upper_bound=best[0])
                q = int(np.argmin(d))
                if d[q] < best[0]:
                    best = (float(d[q]), int(self.parts[name].section[at[q]] + self.start[name]))
            if best[1] >= 0:
                self.ties.append((k, best[1]))
            else:
                free.append(k)
        self.ties = np.array(self.ties, np.int64).reshape(-1, 2)
        self.free = np.array(free, np.int64)
        # the pieces of the course each section may glide along
        links = coo_matrix((np.r_[self.length, self.length, np.full(2 * len(self.ties), 0.5)], (np.r_[self.edges[:, 0], self.edges[:, 1], self.ties[:, 0], self.ties[:, 1]], np.r_[self.edges[:, 1], self.edges[:, 0], self.ties[:, 1], self.ties[:, 0]])), shape=(count, count)).tocsr()
        reach = dijkstra(links, directed=False, limit=REACH_MM)
        near = np.isfinite(reach)
        self.link_k, self.link_e = np.nonzero(near[:, self.edges[:, 0]] & near[:, self.edges[:, 1]])
        self.first = np.searchsorted(self.link_k, np.arange(count + 1))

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

    def _solve(self, p: np.ndarray, turn: np.ndarray) -> np.ndarray:
        """Places of the sections, starting from the course `p`."""
        n = len(p)
        i, j = self.edges.T
        rest = self.length
        ta, tb = self.ties.T
        offset = np.einsum("nij,nj->ni", turn[tb], self.y[ta] - self.y[tb])
        free = np.zeros(n)
        free[self.free] = END
        y = p.copy()
        eye = np.eye(3)
        for _ in range(ROUNDS):
            point, way = self._course(y, p)
            d = y[j] - y[i]
            length = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
            u = d / length[:, None]
            # springs: stiff along the tube; the part across keeps the system well posed when they are compressed
            across = np.maximum(1 - rest / length, 0)
            block = (u[:, :, None] * u[:, None, :] + across[:, None, None] * (eye - u[:, :, None] * u[:, None, :])) / rest[:, None, None]
            force = ((length - rest) / rest)[:, None] * u
            hold = COURSE * self.share[:, None, None] * (eye - way[:, :, None] * way[:, None, :]) + (DRAG * self.share + free)[:, None, None] * eye
            g = np.einsum("nij,nj->ni", COURSE * self.share[:, None, None] * (eye - way[:, :, None] * way[:, None, :]), y - point) + (DRAG * self.share + free)[:, None] * (y - p)
            np.add.at(g, i, -force)
            np.add.at(g, j, force)
            slack = y[ta] - y[tb] - offset
            np.add.at(g, ta, TIE * slack)
            np.add.at(g, tb, -TIE * slack)
            tie = np.broadcast_to(TIE * eye, (len(ta), 3, 3))
            rows = np.concatenate([np.arange(n), i, j, i, j, ta, tb, ta, tb])
            cols = np.concatenate([np.arange(n), i, j, j, i, ta, tb, tb, ta])
            blocks = np.concatenate([hold, block, block, -block, -block, tie, tie, -tie, -tie])
            r = (rows[:, None, None] * 3 + np.arange(3)[None, :, None]).repeat(3, 2).ravel()
            c = (cols[:, None, None] * 3 + np.arange(3)[None, None, :]).repeat(3, 1).ravel()
            step = -splu(coo_matrix((blocks.ravel(), (r, c)), shape=(3 * n, 3 * n)).tocsc()).solve(g.ravel()).reshape(-1, 3)
            size = np.linalg.norm(step, axis=1).max()
            y = y + step * min(1.0, 8.0 / max(size, 1e-9))
            if size < SETTLED_MM:
                break
        return y

    def relax(self, posed: dict[str, np.ndarray]) -> tuple[dict[str, np.ndarray], dict[str, float]]:
        """The posed meshes with their sections glided along the course; and the greatest strain left of each mesh."""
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
        y = self._solve(course, turn)
        # every section turns with the direction of its neighbours, and round its own axis as the posed tissue did
        i, j = self.edges.T
        cov = 2.0 * STEP_MM**2 * 0.1 * turn
        between = (y[j] - y[i])[:, :, None] * (self.y[j] - self.y[i])[:, None, :]
        np.add.at(cov, i, between)
        np.add.at(cov, j, between)
        turn = closest_rotation(cov)
        strain = np.linalg.norm(y[j] - y[i], axis=1) / self.length
        out, worst = {}, {}
        for name, part in self.parts.items():
            s, n = self.start[name], len(part.pos)
            rows, cols, w = part.skin
            place = y[s:s + n][cols] + np.einsum("nij,nj->ni", turn[s:s + n][cols], part.rest[rows] - part.pos[cols])
            v = np.stack([np.bincount(rows, w * place[:, k], len(part.rest)) for k in range(3)], 1)
            out[name] = self.even[name](v)[part.inverse]
            mine = (i >= s) & (i < s + n)
            worst[name] = float(strain[mine].max()) if mine.any() else 1.0
        self.sections, self.course = y, course
        return out, worst
