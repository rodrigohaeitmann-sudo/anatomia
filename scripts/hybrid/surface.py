"""Closest point, signed depth, inside test and plane sections on a triangle mesh, with NumPy and a k-d tree only.

`Surface(v, f).query(p)` returns the closest point, the signed distance (inside > 0) and the interpolated normal, and
`locate(p)` the closest point with its triangle and weights, to carry values from one mesh to another. The candidates are the triangles around the three nearest vertices, which is exact for the meshes used here (edges of a few
millimetres, no slivers across the body) and hundreds of times faster than trimesh's proximity query.
"""
from __future__ import annotations

import numpy as np
import trimesh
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
    with np.errstate(divide="ignore", invalid="ignore"):
        w = ((d4 - d3) / ((d4 - d3) + (d5 - d6)))[:, None]
        m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)
        out[m] = (b + w * (c - b))[m]
        w = (d2 / (d2 - d6))[:, None]
        m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
        out[m] = (a + w * ac)[m]
        w = (d1 / (d1 - d3))[:, None]
        m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
        out[m] = (a + w * ab)[m]
    for m, corner in (((d6 >= 0) & (d5 <= d6), c), ((d3 >= 0) & (d4 <= d3), b), ((d1 <= 0) & (d2 <= 0), a)):
        out[m] = corner[m]
    return out


class Surface:
    def __init__(self, v: np.ndarray, f: np.ndarray, ring: int = 10):
        self.v, self.f = np.asarray(v, float), np.asarray(f, np.int64)
        self.normals = np.asarray(trimesh.Trimesh(self.v, self.f, process=False).vertex_normals)
        self.tree = cKDTree(self.v)
        order = np.argsort(self.f.ravel(), kind="stable")
        owner = np.repeat(np.arange(len(self.f)), 3)[order]
        start = np.searchsorted(self.f.ravel()[order], np.arange(len(self.v) + 1))
        self.faces_of = -np.ones((len(self.v), ring), np.int64)
        for k in range(ring):
            ok = start[:-1] + k < start[1:]
            self.faces_of[ok, k] = owner[start[:-1][ok] + k]

    def locate(self, p: np.ndarray, k: int = 3, chunk: int = 200_000) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Closest point, distance, its triangle and the weights of the corners of the triangle there."""
        p = np.atleast_2d(np.asarray(p, float))
        if len(p) > chunk:
            parts = [self.locate(p[i:i + chunk], k) for i in range(0, len(p), chunk)]
            return tuple(np.concatenate(x) for x in zip(*parts))
        idx = self.tree.query(p, k=k)[1].reshape(len(p), -1)
        best = np.full(len(p), np.inf)
        point, face = np.zeros_like(p), np.zeros(len(p), np.int64)
        for column in range(idx.shape[1]):
            around = self.faces_of[idx[:, column]]
            for r in range(around.shape[1]):
                ok = np.nonzero(around[:, r] >= 0)[0]
                if not len(ok):
                    continue
                t = self.f[around[ok, r]]
                q = closest_on_triangles(p[ok], self.v[t[:, 0]], self.v[t[:, 1]], self.v[t[:, 2]])
                d = np.linalg.norm(q - p[ok], axis=1)
                better = d < best[ok]
                rows = ok[better]
                best[rows], point[rows], face[rows] = d[better], q[better], around[rows, r]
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

    def depth(self, p: np.ndarray) -> np.ndarray:
        """Depth of the points under the surface (mm; negative outside)."""
        return self.query(p)[1]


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
