"""Skin of the shoulder, the axilla and the arm in the arm poses (docs/plano-revisao-modelos.md, 1.1).

Trunk, arm and the two faces of the axilla that touch at rest are one surface. The chest, the breasts and the abdomen are
held by the thorax and the arm by the humerus; between them the skin goes with the muscles and bones under it, smoothed
over the surface (thin plate), so it neither folds like cloth nor follows every fibre. The two faces of the axilla open
into one hollow: the smoothest skin between the chest wall and the arm takes their place, and also that of any crease whose
sides would pass through each other (`drape`). Wherever a posed muscle, bone, vessel or nerve is still outside, a second
smooth field lifts the skin over it (`lift`).

At rest the donor's arm lies against the chest: the line where trunk and arm meet is open under the top of the axilla
(there the skin continues over the two faces of the axilla) and closed over the shoulder. Everything here is in mm.
"""
from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from body_skin import border_edges
from surface import closest_on_triangles, inside

GRID_MM = 0.01  # vertices of different meshes closer than this are the same point (they share the quantisation grid)
FREE_TRUNK_MM = 150.0  # along the skin from the line of the arm: the trunk farther than this does not move
LIMB_FREE_MM = 45.0  # along the skin from the closed part of that line: the arm farther than this goes with the humerus
LIMB_FROM_MM = 95.0  # ... if it also lies this far down the arm
CARRY_MM = 16.0  # features of the motion of the muscles smaller than this do not reach the skin
LIFT_MM = 11.0  # reach of the lift over something that comes through
FADE_MM = {"trunk": 55.0, "breast": 60.0, "limb": 30.0}  # from the skin that is held, over which the muscles take over
ROUNDS = 6
HOLLOW_MM = 24.0  # the hollow of the axilla: the two faces and the skin round them up to this far
# a crease to take out: triangles that turned over or shrank to nearly nothing, together larger than CREASE_MM2 at rest;
# the skin is made anew up to CREASE_REACH_MM round them, more in each round
CREASE_MM2 = 30.0
CREASE_REACH_MM = 16.0
TENSION = 0.05  # of the skin made anew, against its bending
EVEN_MM = 5.0
NEAR_MM = 9.0  # what lies deeper than this under the skin keeps its room (longer than any edge of the skin)


def smootherstep(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * x * (x * (6 * x - 15) + 10)


class PoseSkin:
    """`parts`: vertices and faces of "trunk", "arm", "chest" (axilla, side of the chest) and "inner" (side of the arm)."""

    def __init__(self, parts: dict[str, tuple[np.ndarray, np.ndarray]], pinned: np.ndarray, along: np.ndarray, others: tuple[np.ndarray, np.ndarray]):
        """`pinned`: vertices of the trunk that never move (the breasts); `along`: distance of the vertices of the arm down
        the axis of the humerus; `others`: vertices and faces of the rest of the closed skin (other arm, closures)."""
        self.parts, self.others = parts, others
        names = list(parts)
        start = np.cumsum([0] + [len(parts[n][0]) for n in names])
        self.span = {n: (start[i], start[i + 1]) for i, n in enumerate(names)}
        everything = np.vstack([parts[n][0] for n in names])
        point = np.unique(np.round(everything / GRID_MM).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
        at = {n: point[a:b] for n, (a, b) in self.span.items()}
        line = np.intersect1d(at["trunk"], at["arm"])
        sheet_border = at["chest"][border_edges(parts["chest"][1])]
        top = np.unique(sheet_border[~np.isin(sheet_border, line).all(1)])  # the top of the axilla with its two ends
        opened = np.setdiff1d(np.intersect1d(line, at["chest"]), top)
        if len(line) < 50 or len(opened) < 15 or len(top) < 10:
            raise SystemExit(f"pose skin: line of {len(line)} points, {len(opened)} open, top of {len(top)}")
        # the points of the open part exist twice, on the side of the trunk and on the side of the arm
        side = np.zeros(len(point), np.int64)
        for n in ("arm", "inner"):
            a, b = self.span[n]
            side[a:b] = ~np.isin(at[n], np.union1d(np.setdiff1d(line, opened), top))
        _, first, node = np.unique(np.stack([point, side], 1), axis=0, return_index=True, return_inverse=True)
        self.node = node.ravel()
        self.pos = everything[first]
        self.idx = np.vstack([self.node[parts[n][1] + self.span[n][0]] for n in names])
        self.idx = self.idx[(self.idx[:, 0] != self.idx[:, 1]) & (self.idx[:, 1] != self.idx[:, 2]) & (self.idx[:, 2] != self.idx[:, 0])]
        n = len(self.pos)
        self.on = {name: np.zeros(n, bool) for name in names}
        for name, (a, b) in self.span.items():
            self.on[name][self.node[a:b]] = True
        limb = self.on["arm"] | self.on["inner"]
        joined = np.unique(np.concatenate([self.node[a:b][np.isin(at[name], np.setdiff1d(np.union1d(line, top), opened))] for name, (a, b) in self.span.items()]))
        self.joined, self.line = joined, np.unique(np.concatenate([self.node[self.span[k][0]:self.span[k][1]][np.isin(at[k], line)] for k in ("trunk", "arm")]))
        # distances along the skin
        e = np.vstack([self.idx[:, [0, 1]], self.idx[:, [1, 2]], self.idx[:, [2, 0]]])
        e = np.unique(np.sort(e, 1), axis=0)
        length = np.linalg.norm(self.pos[e[:, 0]] - self.pos[e[:, 1]], axis=1)
        graph = coo_matrix((np.r_[length, length], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
        from_line = dijkstra(graph, indices=np.union1d(self.line, joined), min_only=True, limit=FREE_TRUNK_MM + 60)
        from_joined = dijkstra(graph, indices=joined, min_only=True, limit=400.0)
        self.from_line, self.from_joined = np.nan_to_num(from_line, posinf=1e4), np.nan_to_num(from_joined, posinf=1e4)
        still = np.zeros(n, bool)
        still[self.node[self.span["trunk"][0]: self.span["trunk"][1]]] = pinned
        down = np.full(n, np.inf)
        down[self.node[self.span["arm"][0]: self.span["arm"][1]]] = along
        self.with_trunk = ~limb & (still | (self.from_line > FREE_TRUNK_MM))
        self.with_limb = self.on["arm"] & (self.from_joined > LIMB_FREE_MM) & (down > LIMB_FROM_MM)
        self.free = np.nonzero(~self.with_trunk & ~self.with_limb)[0]
        def apart(nodes: np.ndarray, limit: float) -> np.ndarray:
            return np.nan_to_num(dijkstra(graph, indices=np.nonzero(nodes)[0], min_only=True, limit=limit), posinf=1e4)

        breast = ~limb & still
        self.to_muscles = smootherstep(apart(self.with_trunk & ~breast, FADE_MM["trunk"]) / FADE_MM["trunk"]) * smootherstep(apart(breast, FADE_MM["breast"]) / FADE_MM["breast"])
        self.to_limb = 1 - smootherstep(apart(self.with_limb, FADE_MM["limb"]) / FADE_MM["limb"])
        # cotangent Laplacian, areas and bending energy
        rows, cols, w = [], [], []
        for k in range(3):
            i, j, o = self.idx[:, k], self.idx[:, (k + 1) % 3], self.idx[:, (k + 2) % 3]
            u, v = self.pos[i] - self.pos[o], self.pos[j] - self.pos[o]
            cot = (u * v).sum(1) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-9)
            rows += [i, j]
            cols += [j, i]
            w += [cot / 2, cot / 2]
        weights = coo_matrix((np.concatenate(w), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()
        weights.data = np.clip(weights.data, 0.08, 6.0)
        lap = (diags(np.asarray(weights.sum(1)).ravel()) - weights).tocsr()
        fn = np.linalg.norm(np.cross(self.pos[self.idx[:, 1]] - self.pos[self.idx[:, 0]], self.pos[self.idx[:, 2]] - self.pos[self.idx[:, 0]]), axis=1)
        self.mass = np.maximum(np.bincount(self.idx.ravel(), np.repeat(fn / 6, 3), n), 1e-3)
        bend = (lap @ diags(1 / self.mass) @ lap).tocsr()
        held = np.nonzero(self.with_trunk | self.with_limb)[0]
        self.held = held
        self.bend_free, self.bend_held = bend[self.free][:, self.free], bend[self.free][:, held]
        self.smoother = splu((self.bend_free + diags(self.mass[self.free] / CARRY_MM**4)).tocsc())
        self.outward = self.normals(self.pos)
        # for the skin made anew: a Laplacian with equal weights, which cannot turn a triangle over
        near = coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
        self.graph, self.umbrella = graph, (diags(np.ones(n)) - diags(1 / np.asarray(near.sum(1)).ravel()) @ near).tocsr()
        self.fair = (self.umbrella.T @ self.umbrella + TENSION * (self.umbrella + self.umbrella.T) / 2).tocsr()
        self.hollow = ~self.with_trunk & (apart(self.on["chest"] | self.on["inner"], HOLLOW_MM) < HOLLOW_MM)
        self.area = fn / 2
        corner = self.outward[self.idx].sum(1)
        self.judged = (self.area > 0.01) & (np.linalg.norm(corner, axis=1) > 2.0)  # not the edge where the axilla folds at rest
        self.centre, self.face_out = self.pos[self.idx].mean(1), self.face_normals(self.pos)
        limb_face = limb[self.idx].all(1)
        self.sides = [np.nonzero(limb_face)[0], np.nonzero(~limb_face)[0]]

    def face_normals(self, p: np.ndarray) -> np.ndarray:
        fn = np.cross(p[self.idx[:, 1]] - p[self.idx[:, 0]], p[self.idx[:, 2]] - p[self.idx[:, 0]])
        return fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)

    def normals(self, p: np.ndarray) -> np.ndarray:
        fn = np.cross(p[self.idx[:, 1]] - p[self.idx[:, 0]], p[self.idx[:, 2]] - p[self.idx[:, 0]])
        out = np.stack([np.bincount(self.idx.ravel(), np.repeat(fn[:, c], 3), len(p)) for c in range(3)], 1)
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)

    def smooth(self, values: np.ndarray) -> np.ndarray:
        """Thin plate through the values, which the held vertices keep."""
        out = values.copy()
        rhs = (self.mass[self.free] / CARRY_MM**4)[:, None] * values[self.free] - self.bend_held @ values[self.held]
        out[self.free] = np.column_stack([self.smoother.solve(rhs[:, c]) for c in range(values.shape[1])])
        return out

    def creased(self, p: np.ndarray, outward: np.ndarray) -> np.ndarray:
        """Free vertices of the creases: triangles that face against `outward` or have shrunk to nearly nothing."""
        fn = np.cross(p[self.idx[:, 1]] - p[self.idx[:, 0]], p[self.idx[:, 2]] - p[self.idx[:, 0]])
        size = np.linalg.norm(fn, axis=1)
        out = outward[self.idx].sum(1)
        facing = (fn * out).sum(1) / np.maximum(size * np.linalg.norm(out, axis=1), 1e-12)
        bad = np.nonzero(self.judged & ((facing < 0.1) | (size / 2 < 0.12 * self.area)))[0]
        if not len(bad):
            return bad
        n = len(p)
        member = coo_matrix((np.ones(3 * len(bad)), (np.repeat(np.arange(len(bad)), 3), self.idx[bad].ravel())), shape=(len(bad), n)).tocsr()
        label = connected_components(member @ member.T, directed=False)[1]
        large = np.bincount(label, self.area[bad])[label] > CREASE_MM2
        nodes = np.unique(self.idx[bad[large]])
        return nodes[np.isin(nodes, self.free)]

    def drape(self, p: np.ndarray, outward: np.ndarray) -> np.ndarray:
        """Makes the hollow of the axilla, and takes the loops out of the creases. `outward`: the normals at rest turned
        with the skin."""
        p, outward = p.copy(), outward.copy()
        free = ~self.with_trunk
        patch = self.made = self.hollow.copy()
        for k in range(ROUNDS):
            new, kept = np.nonzero(patch)[0], np.nonzero(~patch)[0]
            lu = splu(self.fair[new][:, new].tocsc())
            rhs = -(self.fair[new][:, kept] @ p[kept])
            p[new] = np.column_stack([lu.solve(rhs[:, c]) for c in range(3)])
            # the new skin is judged by its own normals, evened out
            out = np.where(patch[:, None], self.normals(p), outward)
            for _ in range(6):
                out = out - 0.5 * (self.umbrella @ out)
            outward[new] = (out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9))[new]
            nodes = self.creased(p, outward)
            if not len(nodes):
                break
            reach = CREASE_REACH_MM + 4 * k
            patch |= free & (np.nan_to_num(dijkstra(self.graph, indices=nodes, min_only=True, limit=reach), posinf=1e9) < reach)
        return p

    def even(self, p: np.ndarray) -> np.ndarray:
        """Takes the ripples shorter than about EVEN_MM out of the skin that `drape` made: a step of mean curvature flow."""
        rows, cols, w = [], [], []
        for k in range(3):
            i, j, o = self.idx[:, k], self.idx[:, (k + 1) % 3], self.idx[:, (k + 2) % 3]
            u, v = p[i] - p[o], p[j] - p[o]
            cot = np.clip((u * v).sum(1) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-9), 0.02, 8.0)
            rows += [i, j]
            cols += [j, i]
            w += [cot / 2, cot / 2]
        n = len(p)
        near = coo_matrix((np.concatenate(w), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()
        size = np.linalg.norm(np.cross(p[self.idx[:, 1]] - p[self.idx[:, 0]], p[self.idx[:, 2]] - p[self.idx[:, 0]]), axis=1)
        mass = np.maximum(np.bincount(self.idx.ravel(), np.repeat(size / 6, 3), n), 0.05)
        step = (diags(mass) + EVEN_MM**2 / 2 * (diags(np.asarray(near.sum(1)).ravel()) - near)).tocsr()
        new, kept = np.nonzero(self.made)[0], np.nonzero(~self.made)[0]
        lu = splu(step[new][:, new].tocsc())
        rhs = mass[new, None] * p[new] - step[new][:, kept] @ p[kept]
        out = p.copy()
        out[new] = np.column_stack([lu.solve(rhs[:, c]) for c in range(3)])
        return out

    def cover(self, p: np.ndarray, outward: np.ndarray, points: np.ndarray, rest: np.ndarray, room: np.ndarray) -> np.ndarray:
        """The skin `p` as the bones and muscles carry it, made whole and laid over what is under it."""
        return self.even(self.lift(self.drape(p, outward), points, rest, room))

    def contacts(self, p: np.ndarray, points: np.ndarray, rest: np.ndarray, room: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """What is not under the posed skin `p` by its room: rows of `points`, the triangle of the skin over each, the
        direction out of the body and how far (mm) the two have to part. The triangle is the nearest of those that covered
        the point at rest: the arm lies against the chest, and the skin of one is not in the way of what is in the other."""
        near = cKDTree(p).query(points, distance_upper_bound=NEAR_MM)[0]
        out = ~inside(points, np.vstack([p, self.others[0]]), np.vstack([self.idx, self.others[1] + len(p)]))
        rows = np.nonzero(out | np.isfinite(near))[0]
        q, out = points[rows], out[rows]
        a, b, c = p[self.idx[:, 0]], p[self.idx[:, 1]], p[self.idx[:, 2]]
        middle = (a + b + c) / 3
        best, foot, face = np.full(len(rows), np.inf), np.zeros((len(rows), 3)), np.zeros(len(rows), np.int64)
        for side in self.sides:
            d, k = cKDTree(middle[side]).query(q, k=16, distance_upper_bound=60.0)
            for column in range(d.shape[1]):
                at = np.nonzero(np.isfinite(d[:, column]))[0]
                f = side[k[at, column]]
                over = ((rest[rows[at]] - self.centre[f]) * self.face_out[f]).sum(1) < 0
                at, f = at[over], f[over]
                r = closest_on_triangles(q[at], a[f], b[f], c[f])
                gap = np.linalg.norm(r - q[at], axis=1)
                better = gap < best[at]
                best[at[better]], foot[at[better]], face[at[better]] = gap[better], r[better], f[better]
        way = np.where(out[:, None], q - foot, foot - q) / np.maximum(best, 1e-9)[:, None]
        flat = best < 0.05
        way[flat] = self.face_normals(p)[face[flat]]
        amount = np.where(out, best, -best) + room[rows]
        ok = np.isfinite(best) & (amount > 0)
        return rows[ok], face[ok], way[ok], amount[ok]

    def lift(self, start: np.ndarray, points: np.ndarray, rest: np.ndarray, room: np.ndarray) -> np.ndarray:
        """Skin lifted over what is outside it or too near it. `points`: what lies under the skin, posed, `rest`: at rest,
        and the room (mm) each point keeps under the skin."""
        lifted = np.zeros_like(start)
        where = np.zeros(len(start), bool)
        for _ in range(ROUNDS):
            _, face, way, amount = self.contacts(start + lifted, points, rest, room)
            if not len(amount) or amount.max() < 0.3:
                break
            order = np.argsort(amount)  # the last to write is the one that asks for most
            goal = lifted.copy()
            goal[self.idx[face[order]].ravel()] += np.repeat(way[order] * np.minimum(amount[order], 12.0)[:, None], 3, axis=0)
            where[self.idx[face].ravel()] = True
            weight = np.where(where, self.mass / LIFT_MM**4 * 8, 0.0)[self.free]
            lu = splu((self.bend_free + diags(weight + 1e-3 * self.mass[self.free] / (6 * LIFT_MM) ** 4)).tocsc())
            lifted[self.free] = np.column_stack([lu.solve(weight * goal[self.free, c]) for c in range(3)])
        return start + lifted

    def split(self, p: np.ndarray) -> dict[str, np.ndarray]:
        return {name: p[self.node[a:b]] for name, (a, b) in self.span.items()}
