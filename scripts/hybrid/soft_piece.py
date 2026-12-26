"""A piece of tissue moved as a soft body: held where it is attached, taken where the surgeon takes it, and bent in between
without being crumpled.

The tissue is filled with cubic cells (`step` mm). Every group of cells wants to keep its shape and may only turn (shape
matching: the best rotation of each group, then one linear system for all the nodes, repeated: projective dynamics), so a
flap that turns on its base bends over its whole length, as thick as it was, where a formula for the displacement of each
of its points folds it like paper. Every cell also wants to keep its volume, as fat and gland do: pressed one way it bulges
the other. Handles hold nodes with a given firmness; limits (the chest wall, the skin that closes over it, the piece itself)
push the nodes that pass them back.

`carry` takes any points of the tissue (its mesh, the dermis on it, the vessels in it) along with the nodes, smoothly.
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.sparse import csr_matrix, diags, identity
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

GROUP = 0.6  # firmness of the groups of cells round each node (they resist bending), against 1 for that of each cell
VOLUME = 3.0  # firmness of the volume of each cell
LIMIT = 5.0  # firmness of the limits
CORNERS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)])


def given_way(p: np.ndarray, push: np.ndarray, radius: float) -> np.ndarray:
    """The points of a soft piece after some of them are pushed (`push`, 0 for the others), each together with the tissue
    round it (`radius` mm), so that the piece gives way there and is not crumpled."""
    pushed = np.nonzero(np.linalg.norm(push, axis=1) > 0)[0]
    if not len(pushed):
        return p
    near = cKDTree(p).sparse_distance_matrix(cKDTree(p[pushed]), radius, output_type="coo_matrix")
    weight = (1 - (near.data / radius) ** 2) ** 2
    total, most = np.bincount(near.row, weight, len(p)), np.zeros(len(p))
    np.maximum.at(most, near.row, weight)
    share = most / np.maximum(total, 1e-9)
    return p + share[:, None] * np.stack([np.bincount(near.row, weight * push[pushed][near.col, c], len(p)) for c in range(3)], 1)


class Field:
    """Values on a grid of the model, and their slopes."""

    def __init__(self, lo: np.ndarray, step: float, values: np.ndarray) -> None:
        self.lo, self.step, self.values = np.asarray(lo, float), step, values
        self.slopes = [np.gradient(values, step, axis=a) for a in range(3)]

    def _at(self, grid: np.ndarray, x: np.ndarray) -> np.ndarray:
        return map_coordinates(grid, ((x - self.lo) / self.step).T, order=1, mode="nearest")

    def __call__(self, x: np.ndarray) -> np.ndarray:
        return self._at(self.values, x)

    def direction(self, x: np.ndarray) -> np.ndarray:
        g = np.stack([self._at(s, x) for s in self.slopes], 1)
        return g / np.maximum(np.linalg.norm(g, axis=1, keepdims=True), 1e-6)


def whole(size: np.ndarray, aim: np.ndarray | float = 1.0, rounds: int = 6) -> np.ndarray:
    """The stretches nearest to these (three per cell) whose product is `aim`."""
    size = np.clip(size, 0.05, 3.0)
    step = np.zeros_like(size)
    for _ in range(rounds):
        a = np.maximum(size + step, 0.05)
        slope = np.stack([a[:, 1] * a[:, 2], a[:, 2] * a[:, 0], a[:, 0] * a[:, 1]], 1)
        step = (((slope * step).sum(1) - a.prod(1) + aim) / np.maximum((slope ** 2).sum(1), 1e-6))[:, None] * slope
    return np.clip(size + step, 0.2, 2.5)


class SoftPiece:
    def __init__(self, tissue: np.ndarray, sample: float, cover: np.ndarray, step: float = 8.0, volume: float = VOLUME, insist: float = 0.0) -> None:
        """`tissue`: points of the piece in its first place, on a grid `sample` mm apart; `cover`: more points that its cells
        must reach (its surface, what lies on it); `volume`: how firmly every cell keeps its volume; `insist`: how
        fast a cell that is kept smaller than it was asks for more (0: it does not)."""
        self.step, self.volume, self.insist = step, volume, insist
        self.lo = np.minimum(tissue.min(0), cover.min(0)) - 0.5 * step
        shape = np.floor((np.maximum(tissue.max(0), cover.max(0)) - self.lo) / step).astype(int) + 1
        cell = lambda p: np.ravel_multi_index(np.floor((p - self.lo) / step).astype(int).T, shape)  # noqa: E731
        size = int(np.prod(shape))
        count = np.bincount(cell(tissue), minlength=size) / (step / sample) ** 3
        used = np.nonzero((count > 0.05) | (np.bincount(cell(cover), minlength=size) > 0))[0]
        corner = np.stack(np.unravel_index(used, shape), 1)[:, None] + CORNERS
        key = np.ravel_multi_index(corner.reshape(-1, 3).T, shape + 1)
        nodes, cells = np.unique(key, return_inverse=True)
        self.cells = cells.reshape(-1, 8)
        self.rest = self.lo + step * np.stack(np.unravel_index(nodes, shape + 1), 1)
        self.x = self.rest.copy()
        self.fill = np.clip(count[used], 0.15, 1.0)
        self.aim = np.ones(len(used))  # the volume every cell asks for, against its own
        n = len(self.rest)
        # how much tissue there is round each node
        self.full = np.bincount(self.cells.ravel(), np.repeat(np.clip(count[used], 0, 1), 8), n) / 8
        # groups that keep their shape: every cell, and the nodes of the cells round every node
        one = csr_matrix((np.ones(self.cells.size), (np.repeat(np.arange(len(self.cells)), 8), self.cells.ravel())), shape=(len(self.cells), n))
        near = (one.T @ one).tocsr()
        near.data[:] = 1.0
        around = np.asarray(one.T @ self.fill).ravel() / np.asarray(one.sum(0)).ravel()
        first = one.tocoo()
        second = near.tocoo()
        group = np.r_[first.row, second.row + len(self.cells)]
        node = np.r_[first.col, second.col]
        self.weight = np.r_[(1 + volume) * self.fill, GROUP * around]
        m = len(self.weight)
        number = np.bincount(group, minlength=m)
        centre = np.stack([np.bincount(group, self.rest[node, c], m) for c in range(3)], 1) / number[:, None]
        arm = self.rest[node] - centre[group]
        # arms[3 j + k, i]: the k-th coordinate of node i in group j at rest
        self.arms = csr_matrix((arm.ravel(), (np.repeat(3 * group, 3) + np.tile(np.arange(3), len(group)), np.repeat(node, 3))), shape=(3 * m, n))
        self.pull = (self.arms.T @ diags(np.repeat(self.weight, 3))).tocsr()
        inside = csr_matrix((np.ones(len(group)), (group, node)), shape=(m, n))
        self.stiff = (diags(np.asarray(inside.T @ self.weight).ravel()) - inside.T @ diags(self.weight / number) @ inside).tocsc()
        # shape of the group of each node at rest, to read how the tissue round it is stretched (carry)
        own = self.arms[3 * len(self.cells):]
        spread = np.zeros((n, 3, 3))
        rows = second.row
        for a in range(3):
            for b in range(3):
                spread[:, a, b] = np.bincount(rows, arm[len(first.row):, a] * arm[len(first.row):, b], n)
        self.own, self.unspread = own, np.linalg.inv(spread + 1e-6 * np.eye(3))
        self.node_centre = centre[len(self.cells):]
        self.node_mean = diags(1 / number[len(self.cells):]) @ near
        self.held = np.zeros(n)
        self.goal = self.rest.copy()
        self._factor = None
        self.tree = cKDTree(self.rest)

    # ---- handles ----------------------------------------------------------------------------------------------
    def hold(self, firmness: np.ndarray) -> None:
        """How firmly each node is held at its goal (self.goal), against the firmness of the tissue (about 40)."""
        self.held = np.asarray(firmness, float)
        self._factor = None

    def _solve(self, right: np.ndarray) -> np.ndarray:
        if self._factor is None:
            self._factor = splu((self.stiff + diags(self.held + LIMIT) + 1e-9 * identity(len(self.rest))).tocsc())
        return self._factor.solve(right)

    # ---- motion ------------------------------------------------------------------------------------------------
    def rotations(self) -> np.ndarray:
        """What every group wants to be, as the rows of the transpose of its matrix (3 groups x 3): the best rotation; a cell,
        between that and the nearest matrix that keeps its volume."""
        m = (self.arms @ self.x).reshape(-1, 3, 3).transpose(0, 2, 1)
        u, size, vt = np.linalg.svd(m)
        turn = np.linalg.det(u @ vt) < 0
        u[turn, :, 2] *= -1
        size[turn, 2] *= -1
        n = len(self.cells)
        stretch = np.ones_like(size)
        # (the arms of the eight corners of a cell: their squares add up to 2 step^2 along each axis)
        size = size[:n] / (2 * self.step ** 2)
        if self.insist:
            self.aim = np.clip(self.aim + self.insist * (1 - size.prod(1)), 0.8, 2.0)
        stretch[:n] = (1 + self.volume * whole(size, self.aim)) / (1 + self.volume)
        return ((u * stretch[:, None]) @ vt).transpose(0, 2, 1).reshape(-1, 3)

    def settle(self, rounds: int, limits=None, every: int = 2) -> None:
        """Lets the piece come to rest with its handles where they are."""
        push = np.zeros_like(self.x)
        for k in range(rounds):
            if limits is not None and k % every == 0:
                push = limits(self.x)
            right = self.pull @ self.rotations() + self.held[:, None] * self.goal + LIMIT * (self.x + push)
            self.x = self._solve(right)

    def crowded(self, x: np.ndarray, reach: float, apart: float, free: np.ndarray) -> np.ndarray:
        """How to push apart nodes that were far from each other (more than `apart` mm) and have come nearer than `reach`; not
        those that are not `free` (held where two edges are sutured, they touch)."""
        solid = np.nonzero((self.full > 0.35) & free)[0]
        pairs = cKDTree(x[solid]).query_pairs(reach, output_type="ndarray")
        out = np.zeros_like(x)
        if not len(pairs):
            return out
        a, b = solid[pairs[:, 0]], solid[pairs[:, 1]]
        far = np.linalg.norm(self.rest[a] - self.rest[b], axis=1) > apart
        a, b = a[far], b[far]
        if not len(a):
            return out
        way = x[a] - x[b]
        size = np.linalg.norm(way, axis=1)
        step = 0.5 * (reach - size)[:, None] * way / np.maximum(size, 1e-6)[:, None]
        number = np.maximum(np.bincount(np.r_[a, b], minlength=len(x)), 1)
        for c in range(3):
            out[:, c] = np.bincount(np.r_[a, b], np.r_[step[:, c], -step[:, c]], len(x)) / number ** 0.5
        return out

    # ---- what goes with it ----------------------------------------------------------------------------------------
    def ties(self, points: np.ndarray) -> tuple:
        """What carries some points: nodes and weights (a smooth blend of how the tissue round each node moved)."""
        reach = 1.9 * self.step
        away, node = self.tree.query(points, k=24, distance_upper_bound=reach)
        near = np.isfinite(away)
        alone = ~near.any(1)
        if alone.any():
            node[alone, 0] = self.tree.query(points[alone])[1]
            away[alone, 0], near[alone, 0] = 0.0, True
        weight = np.where(near, (1 - np.minimum(np.where(near, away, reach) / reach, 1.0) ** 2) ** 3, 0.0)
        weight[alone, 0] = 1.0
        node = np.where(near, node, 0)
        return points, node, weight / weight.sum(1, keepdims=True)

    def carry(self, ties: tuple, x: np.ndarray | None = None) -> np.ndarray:
        """Where those points are when the nodes are at `x` (default: now)."""
        points, node, weight = ties
        x = self.x if x is None else x
        moved = (self.own @ x).reshape(-1, 3, 3).transpose(0, 2, 1) @ self.unspread  # d x / d rest round every node
        middle = self.node_mean @ x
        arm = points[:, None] - self.node_centre[node]
        return (weight[..., None] * (middle[node] + np.einsum("pkab,pkb->pka", moved[node], arm))).sum(1)
