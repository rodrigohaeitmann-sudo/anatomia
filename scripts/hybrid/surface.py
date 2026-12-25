"""Closest point, signed depth, inside test and plane sections on a triangle mesh, with NumPy and a k-d tree only.

`Surface(v, f).query(p)` returns the closest point, the signed distance (inside > 0) and the interpolated normal, and
`locate(p)` the closest point with its triangle and weights, to carry values from one mesh to another. The candidates are the triangles around the three nearest vertices, which is exact for the meshes used here (edges of a few
millimetres, no slivers across the body) and hundreds of times faster than trimesh's proximity query.
"""
from __future__ import annotations

import numpy as np
import trimesh
from scipy.sparse import coo_matrix, csr_matrix
from scipy.spatial import cKDTree


def closest_on_triangles(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Closest point of triangle i (a, b, c) to point i (all [n, 3]); regions of Ericson, Real-Time Collision Detection."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = np.einsum("ij,ij->i", ab, ap), np.einsum("ij,ij->i", ac, ap)
    bp = p - b
    d3, d4 = np.einsum("ij,ij->i", ab, bp), np.einsum("ij,ij->i", ac, bp)
    cp = p - c
    d5, d6 = np.einsum("ij,ij->i", ab, cp), np.einsum("ij,ij->i", ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    total = va + vb + vc
    total = np.where(np.abs(total) < 1e-18, 1e-18, total)
    out = a + ab * (vb / total)[:, None] + ac * (vc / total)[:, None]
    # (a side without length, where two corners fall on each other, has no nearest point of its own: the other two do)
    with np.errstate(divide="ignore", invalid="ignore"):
        w = ((d4 - d3) / ((d4 - d3) + (d5 - d6)))[:, None]
        m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0) & ((d4 - d3) + (d5 - d6) > 0)
        out[m] = (b + w * (c - b))[m]
        w = (d2 / (d2 - d6))[:, None]
        m = (vb <= 0) & (d2 >= 0) & (d6 <= 0) & (d2 - d6 > 0)
        out[m] = (a + w * ac)[m]
        w = (d1 / (d1 - d3))[:, None]
        m = (vc <= 0) & (d1 >= 0) & (d3 <= 0) & (d1 - d3 > 0)
        out[m] = (a + w * ab)[m]
    for m, corner in (((d6 >= 0) & (d5 <= d6), c), ((d3 >= 0) & (d4 <= d3), b), ((d1 <= 0) & (d2 <= 0), a)):
        out[m] = corner[m]
    return out


FAR = 1e9


class Surface:
    def __init__(self, v: np.ndarray, f: np.ndarray, ring: int = 10):
        self.v, self.f = np.asarray(v, float), np.asarray(f, np.int64)
        self.normals = np.asarray(trimesh.Trimesh(self.v, self.f, process=False).vertex_normals)
        # vertices of no triangle (a part of a larger mesh) are out of the way of the search, or nothing would be found next to them
        used = np.isin(np.arange(len(self.v)), self.f)
        self.tree = cKDTree(np.where(used[:, None], self.v, FAR))
        order = np.argsort(self.f.ravel(), kind="stable")
        owner = np.repeat(np.arange(len(self.f)), 3)[order]
        start = np.searchsorted(self.f.ravel()[order], np.arange(len(self.v) + 1))
        self.faces_of = -np.ones((len(self.v), ring), np.int64)
        for k in range(ring):
            ok = start[:-1] + k < start[1:]
            self.faces_of[ok, k] = owner[start[:-1][ok] + k]

    def locate(self, p: np.ndarray, k: int = 3, chunk: int = 20_000) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Closest point, distance, its triangle and the weights of the corners of the triangle there."""
        p = np.atleast_2d(np.asarray(p, float))
        if len(p) > chunk:
            parts = [self.locate(p[i:i + chunk], k) for i in range(0, len(p), chunk)]
            return tuple(np.concatenate(x) for x in zip(*parts))
        idx = self.tree.query(p, k=k)[1].reshape(len(p), k)
        around = self.faces_of[idx].reshape(len(p), k * self.faces_of.shape[1])  # all the candidates of every point at once
        rows, column = np.nonzero(around >= 0)
        t = self.f[around[rows, column]]
        q = closest_on_triangles(p[rows], self.v[t[:, 0]], self.v[t[:, 1]], self.v[t[:, 2]])
        d = np.full(around.shape, np.inf)
        d[rows, column] = np.linalg.norm(q - p[rows], axis=1)
        each = np.arange(len(p))
        first = d.argmin(1)
        best, face = d[each, first], around[each, first]
        where = np.zeros(around.shape, np.int64)
        where[rows, column] = np.arange(len(rows))
        point = q[where[each, first]]
        t = self.f[face]
        a, b, c = self.v[t[:, 0]], self.v[t[:, 1]], self.v[t[:, 2]]
        w = np.stack([np.linalg.norm(np.cross(x - point, y - point), axis=1) for x, y in ((b, c), (c, a), (a, b))], 1)
        return point, best, face, w / np.maximum(w.sum(1, keepdims=True), 1e-12)

    def query(self, p: np.ndarray, k: int = 3) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Closest point, signed distance (positive inside: behind the outward normal) and normal there."""
        p = np.atleast_2d(np.asarray(p, float))
        point, best, face, w = self.locate(p, k)
        n = (self.normals[self.f[face]] * w[..., None]).sum(1)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        sign = np.where(np.einsum("ij,ij->i", point - p, n) >= 0, 1.0, -1.0)
        return point, sign * best, n

    def may_hold(self, p: np.ndarray) -> np.ndarray:
        """Which points may lie inside, cheaply: those not clearly over the plane of their nearest vertex (the length of its
        longest edge is the margin). The others are certainly outside, and most points of a query are."""
        if not hasattr(self, "margin"):
            edge = np.linalg.norm(self.v[self.f] - self.v[self.f[:, [1, 2, 0]]], axis=2).max(1)
            self.margin = np.zeros(len(self.v))
            np.maximum.at(self.margin, self.f.ravel(), np.repeat(edge, 3))
        near = self.tree.query(p)[1]
        return np.einsum("ij,ij->i", p - self.v[near], self.normals[near]) < self.margin[near]

    def depth(self, p: np.ndarray) -> np.ndarray:
        """Depth of the points under the surface (mm; negative outside)."""
        return self.query(p)[1]


class Skin(Surface):
    """A sheet of skin seen from the front, open at its border: how deep points lie under it. The side of it they are on is
    told by the way the skin looks round the nearest point (`out`: the mean of its triangles within `reach` mm, by their
    area): where it is gathered in a crease some of its triangles are turned, and by the normals of those what lies deep
    under them would read as far out of it, or the other way round."""

    def __init__(self, v: np.ndarray, f: np.ndarray, reach: float = 8.0):
        used, own = np.unique(f, return_inverse=True)
        super().__init__(np.asarray(v, float)[used], own.reshape(-1, 3))
        a, b, c = (self.v[self.f[:, k]] for k in range(3))
        n = np.cross(b - a, c - a)
        near = cKDTree(self.v).sparse_distance_matrix(cKDTree((a + b + c) / 3), reach, output_type="coo_matrix")
        weight = (1 - (near.data / reach) ** 2) ** 2
        out = np.stack([np.bincount(near.row, weight * n[near.col, k], len(self.v)) for k in range(3)], 1)
        size = np.linalg.norm(out, axis=1, keepdims=True)
        out = np.where(size > 1e-9, out / np.maximum(size, 1e-12), self.normals)
        self.out = out * (1.0 if np.median(out[:, 2]) > 0 else -1.0)

    def under(self, p: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Nearest points of the skin, how deep the points lie under it (less than 0: out of it), and the way out of it there."""
        on, away, face, w = self.locate(p)
        out = (self.out[self.f[face]] * w[..., None]).sum(1)
        out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
        return on, np.where(np.einsum("ij,ij->i", on - p, out) >= 0, away, -away), out

    def border(self) -> cKDTree:
        """The vertices of its open border, to look for the nearest."""
        sides, uses = np.unique(np.sort(self.f[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0, return_counts=True)
        return cKDTree(self.v[np.unique(sides[uses == 1])])

    def over(self, p: np.ndarray, nothing: float = 60.0) -> tuple[np.ndarray, np.ndarray]:
        """How deep the points lie under the skin, `nothing` past its border, where it does not cover them; its nearest points."""
        on, depth, out = self.under(p)
        past = self.border().query(on)[0] < 4.0
        across = np.linalg.norm(np.cross(p - on, out), axis=1)
        return np.where(past & (across > 2.0), nothing, depth), on


def curved(v: np.ndarray, f: np.ndarray, rounds: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """The mesh with every triangle in four, `rounds` times: the new corners lie on the curved surface that its normals
    describe, as the app halves the edges of its skin (src/lib/subdivide.ts)."""
    v, f = np.asarray(v, float), np.asarray(f, np.int64)
    for _ in range(rounds):
        normals = np.asarray(trimesh.Trimesh(v, f, process=False).vertex_normals)
        edges, of_side = np.unique(np.sort(f[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0, return_inverse=True)
        a, b = edges.T
        way = v[b] - v[a]
        rise = np.einsum("ij,ij->i", way, normals[a])[:, None] * normals[a] - np.einsum("ij,ij->i", way, normals[b])[:, None] * normals[b]
        ab, bc, ca = (of_side.reshape(-1, 3) + len(v)).T
        v = np.r_[v, (v[a] + v[b]) / 2 - rise / 8]
        f = np.r_[np.c_[f[:, 0], ab, ca], np.c_[ab, f[:, 1], bc], np.c_[ca, bc, f[:, 2]], np.c_[ab, bc, ca]]
    return v, f


def slice_segments(v: np.ndarray, f: np.ndarray, axis: int, value: float) -> np.ndarray:
    """Segments [n, 2, 3] where the plane coordinate[axis] = value cuts the mesh."""
    d = v[:, axis] - value
    s = d[f]
    above = s > 0
    count = above.sum(1)
    cut = (count == 1) | (count == 2)
    faces, above = f[cut], above[cut]
    if not len(faces):
        return np.zeros((0, 2, 3))
    odd = np.where(above.sum(1) == 1, np.argmax(above, 1), np.argmin(above, 1))
    rows = np.arange(len(faces))
    a, b, c = faces[rows, odd], faces[rows, (odd + 1) % 3], faces[rows, (odd + 2) % 3]

    def at(i, j):
        t = (d[i] / (d[i] - d[j]))[:, None]
        return v[i] + t * (v[j] - v[i])

    return np.stack([at(a, b), at(a, c)], 1)


CELL = 5.0  # side of the cells that sort the triangles for `crossings`


def crossings(points: np.ndarray, v: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Signed crossings of the lines from the points along +z with a closed surface: 1 inside (outward faces), 0 outside."""
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    keep = np.abs(area) > 1e-9
    a, b, c, area = a[keep], b[keep], c[keep], area[keep]
    origin = v[:, :2].min(0) - 1
    lo = np.floor((np.minimum(np.minimum(a, b), c)[:, :2] - origin) / CELL).astype(np.int64)
    hi = np.floor((np.maximum(np.maximum(a, b), c)[:, :2] - origin) / CELL).astype(np.int64)
    width = int(hi[:, 1].max()) + 2
    span = hi - lo + 1
    count = span[:, 0] * span[:, 1]
    tri = np.repeat(np.arange(len(a)), count)
    step = np.arange(len(tri)) - np.repeat(np.cumsum(count) - count, count)
    cell = (lo[tri, 0] + step // span[tri, 1]) * width + lo[tri, 1] + step % span[tri, 1]
    order = np.argsort(cell, kind="stable")
    cell, tri = cell[order], tri[order]
    at = np.floor((points[:, :2] - origin) / CELL).astype(np.int64)
    key = np.where((at >= 0).all(1) & (at[:, 1] < width), at[:, 0] * width + at[:, 1], -1)
    first, last = np.searchsorted(cell, key), np.searchsorted(cell, key, side="right")
    out = np.zeros(len(points))
    for rows in np.array_split(np.arange(len(points)), max(1, int((last - first).sum() // 20_000_000) + 1)):
        n = (last - first)[rows]
        p = np.repeat(rows, n)
        t = tri[np.repeat(first[rows], n) + np.arange(len(p)) - np.repeat(np.cumsum(n) - n, n)]
        x, y = points[p, 0], points[p, 1]
        w1 = ((b[t, 0] - x) * (c[t, 1] - y) - (b[t, 1] - y) * (c[t, 0] - x)) / area[t]
        w2 = ((c[t, 0] - x) * (a[t, 1] - y) - (c[t, 1] - y) * (a[t, 0] - x)) / area[t]
        w3 = 1 - w1 - w2
        hit = (w1 >= 0) & (w2 >= 0) & (w3 > 0)
        hit &= w1 * a[t, 2] + w2 * b[t, 2] + w3 * c[t, 2] > points[p, 2]
        out += np.bincount(p[hit], np.sign(area[t[hit]]), len(points))
    return out


def inside(points: np.ndarray, v: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Whether the points are inside a closed surface: the majority of three directions (a turned frame, so that no line
    runs along the rows of vertices of a mesh)."""
    turn = np.linalg.qr(np.random.default_rng(4).normal(size=(3, 3)))[0]
    turn *= np.sign(np.linalg.det(turn))
    v, points = v @ turn.T, points @ turn.T
    return sum((crossings(np.roll(points, k, axis=1), np.roll(v, k, axis=1), f) > 0.5).astype(int) for k in range(3)) >= 2


def even_weights(v: np.ndarray, f: np.ndarray) -> tuple[csr_matrix, np.ndarray]:
    """Weights [n, n] between neighbouring vertices and the area of each, to spread a field evenly over a surface whatever its
    triangles are: the cotangent weights of its Delaunay triangulation, found by turning edges within the surface itself
    (the vertices stay). None is negative, so nothing spread with them passes the values it comes from, and a field that is
    linear on a flat piece stays so. Edges of more or fewer than two triangles are not turned."""
    size = np.linalg.norm(v[f] - v[np.roll(f, -1, 1)], axis=2)  # of side k of a triangle, from its corner k to the next
    size += max((2 * size.max(1) - size.sum(1)).max(), 0.0) + 1e-5 * size.mean()  # opens the triangles as flat as a line
    key = np.sort(np.stack([f, np.roll(f, -1, 1)], 2).reshape(-1, 2), 1)
    order = np.lexsort(key.T)
    first = np.r_[True, (key[order][1:] != key[order][:-1]).any(1)]
    group = np.cumsum(first) - 1
    pairs = order[np.nonzero(first)[0][np.bincount(group) == 2][:, None] + np.arange(2)]
    pairs = pairs[f.ravel()[pairs[:, 0]] != f.ravel()[pairs[:, 1]]]  # the two run along it in opposite directions
    twin = np.full(f.size, -1)
    twin[pairs[:, 0]], twin[pairs[:, 1]] = pairs[:, 1], pairs[:, 0]
    cot = _cotangents(size)[0].ravel()
    queue = pairs[cot[pairs].sum(1) < -1e-9, 0].tolist()
    corner, length, twin = f.ravel().tolist(), size.ravel().tolist(), twin.tolist()  # side k of triangle t is 3 t + k

    def cotangent(side: int) -> float:
        t = side - side % 3
        a, b, c = length[side], length[t + (side + 1) % 3], length[t + (side + 2) % 3]
        return (b * b + c * c - a * a) / max((a + b + c) * (b + c - a) * (a - b + c) * (a + b - c), 1e-24) ** 0.5

    while queue:
        x = queue.pop()
        y = twin[x]
        if y < 0 or cotangent(x) + cotangent(y) >= -1e-9:
            continue
        s, t = x - x % 3, y - y % 3
        x1, x2, y1, y2 = s + (x + 1) % 3, s + (x + 2) % 3, t + (y + 1) % 3, t + (y + 2) % 3
        a, b, c, d = corner[x], corner[x1], corner[x2], corner[y2]
        if c == d:
            continue
        ab, bc, ca, ad, db = length[x], length[x1], length[x2], length[y1], length[y2]
        # the two triangles laid flat, a at the origin, b along the axis, c on one side and d on the other
        xc, xd = (ab * ab + ca * ca - bc * bc) / (2 * ab), (ab * ab + ad * ad - db * db) / (2 * ab)
        yc, yd = max(ca * ca - xc * xc, 0.0) ** 0.5, max(ad * ad - xd * xd, 0.0) ** 0.5
        cd = ((xc - xd) ** 2 + (yc + yd) ** 2) ** 0.5
        outer = [(s + 1, twin[y2]), (s + 2, twin[x1]), (t + 1, twin[x2]), (t + 2, twin[y1])]
        was = {y2: s + 1, x1: s + 2, x2: t + 1, y1: t + 2}  # two of the four may be the same edge
        corner[s:s + 3], length[s:s + 3] = [c, d, b], [cd, db, bc]
        corner[t:t + 3], length[t:t + 3] = [d, c, a], [cd, ca, ad]
        twin[s], twin[t] = t, s
        for own, far in outer:
            far = was.get(far, far)
            twin[own] = far
            if far >= 0:
                twin[far] = own
                queue.append(own)
    f, size = np.array(corner).reshape(-1, 3), np.array(length).reshape(-1, 3)
    cot, area = _cotangents(size)
    n, i, j, w = len(v), f.ravel(), np.roll(f, -1, 1).ravel(), cot.ravel() / 2
    weights = coo_matrix((np.r_[w, w], (np.r_[i, j], np.r_[j, i])), shape=(n, n)).tocsr()
    weights.data = np.maximum(weights.data, 0.0)  # edges that could not be turned
    return weights, np.bincount(f.ravel(), np.repeat(area / 3, 3), n)


def _cotangents(size: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Of the angle across every side of triangles given by the lengths of their sides, and their areas."""
    a, b, c = size[:, 0], size[:, 1], size[:, 2]
    four = np.maximum((a + b + c) * (b + c - a) * (a - b + c) * (a + b - c), 1e-24) ** 0.5  # times the area
    return ((size**2).sum(1)[:, None] - 2 * size**2) / four[:, None], four / 4


def _solid_angles(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Half the solid angle of triangle i seen from point i."""
    a, b, c = a - p, b - p, c - p
    la, lb, lc = (np.sqrt(np.einsum("ij,ij->i", x, x)) for x in (a, b, c))
    volume = a[:, 0] * (b[:, 1] * c[:, 2] - b[:, 2] * c[:, 1]) + a[:, 1] * (b[:, 2] * c[:, 0] - b[:, 0] * c[:, 2]) + a[:, 2] * (b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0])
    dot = lambda x, y: np.einsum("ij,ij->i", x, y)
    return np.arctan2(volume, la * lb * lc + dot(a, b) * lc + dot(b, c) * la + dot(c, a) * lb)


class Inside:
    """Whether points are inside a mesh (triangles [m, 3, 3]), by its winding number: also right where the mesh is open. A
    group of triangles far enough from a point counts as one (Barill et al. 2018, second order); where the sum does not
    settle it, every triangle is counted."""

    GROUP = 48  # triangles
    FAR = 2.2  # radii of the group
    UNSURE = 0.12  # of a turn

    def __init__(self, corners: np.ndarray):
        groups = [np.arange(len(corners))]
        middle = corners.mean(1)
        while groups and len(groups[0]) > self.GROUP:  # halved along the longest side until they are small
            halves = []
            for g in groups:
                q = middle[g]
                order = g[np.argsort(q[:, np.argmax(np.ptp(q, axis=0))], kind="stable")]
                halves += [order[:len(g) // 2], order[len(g) // 2:]]
            groups = sorted(halves, key=len, reverse=True)
        self.corners = corners[np.concatenate(groups)]
        size = np.array([len(g) for g in groups])
        self.start = np.r_[0, np.cumsum(size)]
        at = np.repeat(np.arange(len(groups)), size)
        a, b, c = self.corners[:, 0], self.corners[:, 1], self.corners[:, 2]
        n = 0.5 * np.cross(b - a, c - a)
        area = np.linalg.norm(n, axis=1) + 1e-12
        add = lambda x: np.add.reduceat(x, self.start[:-1], axis=0)
        middle = self.corners.mean(1)
        self.middle = add(middle * area[:, None]) / add(area)[:, None]
        self.normal = add(n)
        self.moment = add((middle - self.middle[at])[:, :, None] * n[:, None, :])
        self.radius = np.sqrt(np.maximum.reduceat(((self.corners - self.middle[at][:, None]) ** 2).sum(2).max(1), self.start[:-1]))

    def __call__(self, p: np.ndarray, chunk: int = 512) -> np.ndarray:
        out = np.zeros(len(p), bool)
        for i in range(0, len(p), chunk):
            q = p[i:i + chunk]
            d = self.middle[None] - q[:, None]
            r = np.sqrt((d**2).sum(2))
            far = r > self.FAR * self.radius
            r = np.maximum(r, 1e-9)
            turn = np.einsum("pgk,gk->pg", d, self.normal) / r**3 + np.trace(self.moment, axis1=1, axis2=2) / r**3 - 3 * np.einsum("pgk,gkl,pgl->pg", d, self.moment, d, optimize=True) / r**5
            turn = np.where(far, turn, 0.0).sum(1) / (4 * np.pi)
            who, group = np.nonzero(~far)
            size = self.start[group + 1] - self.start[group]
            t = np.repeat(self.start[group], size) + np.arange(size.sum()) - np.repeat(np.cumsum(size) - size, size)
            who = np.repeat(who, size)
            c = self.corners[t]
            turn += np.bincount(who, _solid_angles(q[who], c[:, 0], c[:, 1], c[:, 2]), len(q)) / (2 * np.pi)
            inside = np.abs(turn) > 0.5
            unsure = np.nonzero(np.abs(np.abs(turn) - 0.5) < self.UNSURE)[0]
            if len(unsure):
                inside[unsure] = within(q[unsure], self.corners)
            out[i:i + chunk] = inside
        return out


def within(p: np.ndarray, corners: np.ndarray) -> np.ndarray:
    """Whether points are inside a mesh (triangles [m, 3, 3]), by its winding number, every triangle counted."""
    out = np.zeros(len(p), bool)
    for i in range(0, len(p), 40):
        a, b, c = (corners[None, :, k] - p[i:i + 40, None] for k in range(3))
        la, lb, lc = (np.linalg.norm(x, axis=2) for x in (a, b, c))
        volume = np.einsum("ijk,ijk->ij", a, np.cross(b, c))
        turn = np.arctan2(volume, la * lb * lc + (a * b).sum(2) * lc + (b * c).sum(2) * la + (c * a).sum(2) * lb)
        out[i:i + 40] = np.abs(turn.sum(1)) > np.pi
    return out


def pierced(p: np.ndarray, f: np.ndarray, start: np.ndarray, way: np.ndarray) -> np.ndarray:
    """Where a line crosses a mesh: distances from its start, in order (less than 0: behind it)."""
    a, e1, e2 = p[f[:, 0]], p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]
    h = np.cross(way, e2)
    det = (e1 * h).sum(1)
    use = np.abs(det) > 1e-12
    a, e1, e2, h, det = a[use], e1[use], e2[use], h[use], det[use]
    s = start - a
    q = np.cross(s, e1)
    u, w = (s * h).sum(1) / det, (q @ way) / det
    return np.sort(((e2 * q).sum(1) / det)[(u >= 0) & (w >= 0) & (u + w <= 1)])
