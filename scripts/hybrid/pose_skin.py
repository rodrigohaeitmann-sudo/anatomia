"""Skin of the shoulder, the axilla and the arm in the arm poses (docs/plano-revisao-modelos.md, 1.1).

Trunk, arm and the two faces of the axilla that touch at rest are one surface. The breasts, the abdomen, the far side of
the back and the open edges are held by the thorax and the arm by the humerus; between them the skin goes with the muscles
and bones under it, their motion spread over the surface (`smooth`: it never passes its own values and fades out before the
skin that is held), so it neither folds like cloth nor follows every fibre. The two faces of the axilla open into one
hollow: the smoothest skin between the chest wall and the arm takes their place, and also that of any crease whose sides
would pass through each other (`drape`). Wherever a posed muscle, bone, vessel or nerve is still outside, a second smooth
field lifts the skin over it (`lift`). What was made anew is evened out, and so is any sharp crease (`even`). At last the
skin slides over the body, as skin does when the arm is raised, until it stretches as evenly as it can (`slide`).

At rest the donor's arm lies against the chest: the line where trunk and arm meet is open under the top of the axilla
(there the skin continues over the two faces of the axilla) and closed over the shoulder. Everything here is in mm.
"""
from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix, diags, identity
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from body_skin import border_edges
from surface import closest_on_triangles, even_weights, inside

SAME_MM = 0.025  # vertices closer than this are the same point, of one mesh or of two (they are quantised to 0.01 mm)
FREE_TRUNK_MM = 150.0  # along the skin from the line of the arm: the trunk farther than this does not move
# ... but behind the shoulder it is free this much farther, to beyond the midline: the medial border of the scapula comes to
# the spine as the arm goes up, and the trapezius, thicker there, had no room under a skin that stayed
FREE_BACK_MM = 90.0
BACK_FROM_MM = (-10.0, 50.0)  # height over which that begins (0 is the level of the inferior angle of the scapula at rest)
LIMB_FREE_MM = 45.0  # along the skin from the closed part of that line: the arm farther than this goes with the humerus
LIMB_FROM_MM = 140.0  # ... if it also lies this far down the arm (past the insertion of the deltoid)
CARRY_MM = 24.0  # features of the motion of the muscles smaller than this do not reach the skin
SPREADS = 3  # ... it is spread in this many equal steps: smooth, and never past the values themselves
LIFT_MM = 11.0  # reach of the lift over something that comes through
# from the skin that is held, over which the muscles take over ("edge": the open edge at the neck, the thighs and the other arm)
FADE_MM = {"trunk": 55.0, "breast": 60.0, "limb": 80.0, "edge": 40.0}
ZONE_MM = 40.0  # past the free skin up to where the fields of the motion are smoothed, so that they have no edge there
ROUNDS = 6
HOLLOW_MM = 24.0  # the hollow of the axilla: the two faces and the skin round them up to this far
# a crease to take out: triangles that turned over or shrank to nearly nothing, together larger than CREASE_MM2 at rest;
# the skin is made anew up to CREASE_REACH_MM round them, more in each round
CREASE_MM2 = 30.0
CREASE_REACH_MM = 16.0
TENSION = 0.05  # of the skin made anew, against its bending
# ... and then made even: the smoothest surface near it, without what is smaller than MADE_MM (its triangles leave the skin
# rough), with the skin up to RIM_MM round it; and once more, EVEN_MM, after it is laid over what is under it
MADE_MM = 16.0
EVEN_MM = 5.0
RIM_MM = 10.0
SHARP_DEG = 25.0  # two triangles of the skin that fold this much more than at rest make a sharp crease, rounded to SOFT_MM
SOFT_MM = 9.0
# the skin slides over the body until its small patches keep their shape as well as they can, in rounds of steps up to this
SLIDE_MM = 10.0
SLIDE_ROUNDS = 12
SLID_MM = 1.0  # ... or until no point goes farther than this in a round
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
        same = cKDTree(everything).query_pairs(SAME_MM, output_type="ndarray")
        point = connected_components(coo_matrix((np.ones(len(same)), same.T), shape=(len(everything),) * 2), directed=False)[1]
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
        from_line = dijkstra(graph, indices=np.union1d(self.line, joined), min_only=True, limit=FREE_TRUNK_MM + FREE_BACK_MM + 60)
        from_joined = dijkstra(graph, indices=joined, min_only=True, limit=400.0)
        self.from_line, self.from_joined = np.nan_to_num(from_line, posinf=1e4), np.nan_to_num(from_joined, posinf=1e4)
        still = np.zeros(n, bool)
        still[self.node[self.span["trunk"][0]: self.span["trunk"][1]]] = pinned
        down = np.full(n, np.inf)
        down[self.node[self.span["arm"][0]: self.span["arm"][1]]] = along
        edge = np.zeros(n, bool)
        edge[np.unique(border_edges(self.idx))] = True
        edge &= self.from_line > 20.0
        still |= edge
        behind = smootherstep((-self.normals(self.pos)[:, 2] - 0.2) / 0.5) * smootherstep((self.pos[:, 1] - BACK_FROM_MM[0]) / (BACK_FROM_MM[1] - BACK_FROM_MM[0]))
        self.with_trunk = ~limb & (still | (self.from_line > FREE_TRUNK_MM + FREE_BACK_MM * behind))
        self.with_limb = self.on["arm"] & (self.from_joined > LIMB_FREE_MM) & (down > LIMB_FROM_MM)
        self.free = np.nonzero(~self.with_trunk & ~self.with_limb)[0]

        def apart(nodes: np.ndarray, limit: float) -> np.ndarray:
            return np.nan_to_num(dijkstra(graph, indices=np.nonzero(nodes)[0], min_only=True, limit=limit), posinf=1e4)

        # Laplacian, areas and bending energy. The weights are those of even_weights: with the plain cotangents, cut where
        # they are negative, the smoothest field over the long triangles of the arm was rough
        weights, area = even_weights(self.pos, self.idx)
        lap = (diags(np.asarray(weights.sum(1)).ravel()) - weights).tocsr()
        self.mass = np.maximum(area, 1e-3)
        self.bend_free = (lap @ diags(1 / self.mass) @ lap).tocsr()[self.free][:, self.free]
        self.lap, self.ties = lap, weights.tocoo()
        self.lap_free = lap[self.free][:, self.free].tocoo()
        # the fields of the motion are smoothed over the free skin and some way past it, and fade out afterwards: a field
        # made to end at the edge of the skin that is held would leave a crease along it, and so would a thin plate, which
        # goes past the values (a share of a bone below nothing, cut off at nothing)
        self.zone = np.nonzero(apart(~self.with_trunk & ~self.with_limb, ZONE_MM) < ZONE_MM)[0]
        own = weights[self.zone][:, self.zone]
        self.smoother = splu((diags(self.mass[self.zone] + CARRY_MM**2 / (2 * SPREADS) * np.asarray(own.sum(1)).ravel()) - CARRY_MM**2 / (2 * SPREADS) * own).tocsc())

        def faded(nodes: np.ndarray, width: float) -> np.ndarray:
            """0 on `nodes` and beside them, 1 farther than about `width` along the skin."""
            reach = width + ZONE_MM
            away = np.minimum(apart(nodes, reach), reach) - np.minimum(apart(~nodes, ZONE_MM), ZONE_MM)
            away = self.smooth(away[:, None])[:, 0]
            return smootherstep((away - away[nodes].max()) / width)  # the smoothing rounds the corners of `nodes` off

        breast = ~limb & still & ~edge
        self.to_muscles = faded(self.with_trunk & ~still, FADE_MM["trunk"]) * faded(breast, FADE_MM["breast"]) * faded(edge, FADE_MM["edge"])
        self.to_limb = 1 - faded(self.with_limb, FADE_MM["limb"])
        self.outward = self.normals(self.pos)
        # for the skin made anew: a Laplacian with equal weights, which cannot turn a triangle over
        near = coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
        self.graph, self.umbrella = graph, (diags(np.ones(n)) - diags(1 / np.asarray(near.sum(1)).ravel()) @ near).tocsr()
        self.fair = (self.umbrella.T @ self.umbrella + TENSION * (self.umbrella + self.umbrella.T) / 2).tocsr()
        self.hollow = ~self.with_trunk & (apart(self.on["chest"] | self.on["inner"], HOLLOW_MM) < HOLLOW_MM)
        self.area = np.linalg.norm(np.cross(self.pos[self.idx[:, 1]] - self.pos[self.idx[:, 0]], self.pos[self.idx[:, 2]] - self.pos[self.idx[:, 0]]), axis=1) / 2
        corner = self.outward[self.idx].sum(1)
        self.judged = (self.area > 0.01) & (np.linalg.norm(corner, axis=1) > 2.0)  # not the edge where the axilla folds at rest
        self.centre, self.face_out = self.pos[self.idx].mean(1), self.face_normals(self.pos)
        # the pairs of triangles with a common edge, and the angle between them at rest
        sides = np.sort(np.vstack([self.idx[:, [0, 1]], self.idx[:, [1, 2]], self.idx[:, [2, 0]]]), 1)
        order = np.lexsort(sides.T)
        common = np.nonzero((sides[order][1:] == sides[order][:-1]).all(1))[0]
        self.hinge = np.stack([order[common], order[common + 1]], 1) % len(self.idx)
        self.hinge = self.hinge[(self.area[self.hinge] > 0.05).all(1)]
        self.fold = self.folds(self.pos)
        limb_face = limb[self.idx].all(1)
        self.sides = [np.nonzero(limb_face)[0], np.nonzero(~limb_face)[0]]

    def face_normals(self, p: np.ndarray) -> np.ndarray:
        fn = np.cross(p[self.idx[:, 1]] - p[self.idx[:, 0]], p[self.idx[:, 2]] - p[self.idx[:, 0]])
        return fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)

    def normals(self, p: np.ndarray) -> np.ndarray:
        fn = np.cross(p[self.idx[:, 1]] - p[self.idx[:, 0]], p[self.idx[:, 2]] - p[self.idx[:, 0]])
        out = np.stack([np.bincount(self.idx.ravel(), np.repeat(fn[:, c], 3), len(p)) for c in range(3)], 1)
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)

    def folds(self, p: np.ndarray) -> np.ndarray:
        """Degrees between the two triangles of every hinge."""
        out = self.face_normals(p)[self.hinge]
        return np.degrees(np.arccos(np.clip((out[:, 0] * out[:, 1]).sum(1), -1, 1)))

    def smooth(self, values: np.ndarray) -> np.ndarray:
        """The values spread over about CARRY_MM of skin, on the free skin and ZONE_MM round it."""
        out = values.copy()
        x = values[self.zone]
        for _ in range(SPREADS):
            x = np.column_stack([self.smoother.solve(self.mass[self.zone] * x[:, c]) for c in range(x.shape[1])])
        out[self.zone] = x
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

    def even(self, p: np.ndarray, nodes: np.ndarray, reach: float, rounds: int = 1) -> np.ndarray:
        """Takes what is smaller than about `reach` out of the skin at `nodes`: a thin plate over the posed skin itself."""
        if not nodes.any():
            return p
        away = np.nan_to_num(dijkstra(self.graph, indices=np.nonzero(nodes)[0], min_only=True, limit=4 * RIM_MM), posinf=1e9)
        here = np.nonzero(away < 4 * RIM_MM)[0]
        row = np.full(len(p), -1)
        row[here] = np.arange(len(here))
        faces = row[self.idx[(row[self.idx] >= 0).all(1)]]
        turn = (away[here] < RIM_MM) & ~self.with_trunk[here]
        new, kept = np.nonzero(turn)[0], np.nonzero(~turn)[0]
        out = p.copy()
        for _ in range(rounds):
            q = out[here]
            weights, area = even_weights(q, faces)
            area = np.maximum(area, 0.02)
            lap = (diags(np.asarray(weights.sum(1)).ravel()) - weights).tocsr()
            bend = (lap @ diags(1 / area) @ lap).tocsr()
            hold = area[new] / reach**4
            lu = splu((bend[new][:, new] + diags(hold)).tocsc())
            rhs = hold[:, None] * q[new] - bend[new][:, kept] @ q[kept]
            out[here[new]] = np.column_stack([lu.solve(rhs[:, c]) for c in range(3)])
        return out

    def slide(self, start: np.ndarray) -> np.ndarray:
        """The same surface, its points moved along it until every patch keeps the shape it has at rest as well as it can (as
        rigid as possible, in the plane of the skin only). Without it the skin that opens as the arm rises is all taken from
        the few millimetres beside the line of the arm, five times as long there."""
        free, n = self.free, len(start)
        i, j, tie = self.ties.row, self.ties.col, self.ties.data
        a, b, c = (start[self.idx[:, k]] for k in range(3))
        out, tree = self.face_normals(start), cKDTree((a + b + c) / 3)
        p, normal = start.copy(), self.normals(start)[free]
        rest = self.pos[i] - self.pos[j]
        for _ in range(SLIDE_ROUNDS):
            now = p[i] - p[j]
            turn = np.stack([np.bincount(i, tie * rest[:, u] * now[:, v], n) for u in range(3) for v in range(3)], 1).reshape(-1, 3, 3)
            left, _, right = np.linalg.svd(turn)
            right[np.linalg.det(np.einsum("nji,nkj->nik", right, left)) < 0, 2] *= -1
            turn = np.einsum("nji,nkj->nik", right, left)
            want = np.einsum("nij,nj->ni", turn[i] + turn[j], rest) * tie[:, None] / 2
            pull = np.stack([np.bincount(i, want[:, k], n) for k in range(3)], 1) - self.lap @ p
            # two directions along the skin at every point
            normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
            along = np.cross(normal, np.where(np.abs(normal[:, :1]) < 0.7, [[1.0, 0.0, 0.0]], [[0.0, 1.0, 0.0]]))
            along /= np.linalg.norm(along, axis=1, keepdims=True)
            plane = np.stack([along, np.cross(normal, along)], 2)
            r, c2 = self.lap_free.row, self.lap_free.col
            block = np.einsum("nki,nkj->nij", plane[r], plane[c2]) * self.lap_free.data[:, None, None]
            rows = np.broadcast_to(2 * r[:, None, None] + np.array([[0], [1]]), block.shape)
            cols = np.broadcast_to(2 * c2[:, None, None] + np.array([[0, 1]]), block.shape)
            system = coo_matrix((block.ravel(), (rows.ravel(), cols.ravel())), shape=(2 * len(free),) * 2).tocsc() + 1e-6 * identity(2 * len(free), format="csc")
            step = np.einsum("nki,ni->nk", plane, splu(system).solve(np.einsum("nki,nk->ni", plane, pull[free]).ravel()).reshape(-1, 2))
            step *= np.minimum(1.0, SLIDE_MM / np.maximum(np.linalg.norm(step, axis=1, keepdims=True), 1e-9))
            # back on the surface, on the sheet it is on: two of them can be close in a crease
            q = p[free] + step
            best, foot, face = np.full(len(q), np.inf), p[free].copy(), np.zeros(len(q), np.int64)
            _, near = tree.query(q, k=24)
            for column in range(near.shape[1]):
                f = near[:, column]
                same = np.nonzero((out[f] * normal).sum(1) > 0.2)[0]
                at = closest_on_triangles(q[same], a[f[same]], b[f[same]], c[f[same]])
                gap = np.linalg.norm(at - q[same], axis=1)
                better = gap < best[same]
                best[same[better]], foot[same[better]], face[same[better]] = gap[better], at[better], f[same[better]]
            normal = np.where(np.isfinite(best)[:, None], out[face], normal)
            far = np.linalg.norm(foot - p[free], axis=1).max()
            p[free] = foot
            if far < SLID_MM:
                break
        return p

    def cover(self, p: np.ndarray, outward: np.ndarray, points: np.ndarray, rest: np.ndarray, room: np.ndarray) -> np.ndarray:
        """The skin `p` as the bones and muscles carry it, made whole and laid over what is under it."""
        p = self.drape(p, outward)
        p = self.even(p, self.made, MADE_MM, 2)
        p = self.even(self.lift(p, points, rest, room), self.made, EVEN_MM)
        sharp = np.zeros(len(p), bool)
        sharp[self.idx[self.hinge[self.folds(p) > self.fold + SHARP_DEG]].ravel()] = True
        return self.slide(self.even(p, sharp & ~self.with_trunk, SOFT_MM, 2))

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
