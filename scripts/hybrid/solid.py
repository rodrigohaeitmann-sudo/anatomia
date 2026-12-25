"""Closed, smooth meshes of pieces of tissue given by a test of which points are inside.

The pieces of the mammaplasties are designed as columns seen from the front (build_mammaplasty.Piece): regions between
two depths. Meshed column by column they show the walls between their parts, ragged where the skin is seen edge-on, and
thin fins. Here a piece is sampled on a grid, its parts become one body, what is thinner than a sheet is left out and
the surface is drawn by surface nets: one vertex per cell the surface goes through, on the mean of where it crosses the
edges of the cell, and a quad round every edge it crosses.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def points_of(lo: np.ndarray, shape: tuple[int, int, int], step: float) -> np.ndarray:
    """The points of a grid, in the order of its cells."""
    axes = [lo[c] + step * np.arange(shape[c]) for c in range(3)]
    return np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)


def _sheets() -> np.ndarray:
    """For each of the 256 ways the corners of a cell may lie in or out: which of the sheets of surface that go through the
    cell each of its 12 edges is on (edges along axis a at offsets (b, c) of the next two axes: 4 a + 2 db + dc). Two
    crossed edges are on one sheet if they are joined on a face of the cell; on a face with two opposite corners in, each of
    these is cut off by itself, on both cells that share it: no edge of the mesh then has more than two faces."""
    corner = lambda x, y, z: 4 * x + 2 * y + z  # noqa: E731
    ends, faces = [], []
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for db in (0, 1):
            for dc in (0, 1):
                low = [0, 0, 0]
                low[b], low[c] = db, dc
                high = list(low)
                high[a] = 1
                ends.append((corner(*low), corner(*high)))
    for a in range(3):
        for side in (0, 1):
            square = []
            for db, dc in ((0, 0), (0, 1), (1, 1), (1, 0)):
                at = [0, 0, 0]
                at[a], at[(a + 1) % 3], at[(a + 2) % 3] = side, db, dc
                square.append(corner(*at))
            faces.append(square)
    edge_of = {frozenset(pair): e for e, pair in enumerate(ends)}
    out = np.zeros((256, 12), np.int8)
    for case in range(256):
        inside = [(case >> k) & 1 for k in range(8)]
        group = list(range(12))

        def root(e: int) -> int:
            while group[e] != e:
                e = group[e]
            return e

        for square in faces:
            sides = [edge_of[frozenset((square[k], square[(k + 1) % 4]))] for k in range(4)]
            cut = [e for k, e in enumerate(sides) if inside[square[k]] != inside[square[(k + 1) % 4]]]
            if len(cut) == 2:
                group[root(cut[0])] = root(cut[1])
            elif len(cut) == 4:
                for k in range(4):
                    if inside[square[k]]:  # the two sides that meet at a corner inside
                        group[root(sides[k - 1])] = root(sides[k])
        names: dict[int, int] = {}
        for e, (p, q) in enumerate(ends):
            if inside[p] != inside[q]:
                out[case, e] = names.setdefault(root(e), len(names))
    return out


SHEETS = _sheets()


def surface_nets(field: np.ndarray, lo: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    """The surface field = 0 (inside where the field is positive) as a mesh with outward faces. The field is known on a
    grid from `lo` in steps of `step`; the surface is closed on the border of the grid."""
    field = np.pad(field, 1, constant_values=-1.0)
    lo = np.asarray(lo, float) - step
    cells = tuple(n - 1 for n in field.shape)
    size = int(np.prod(cells))
    case = np.zeros(cells, int)
    for x in (0, 1):
        for y in (0, 1):
            for z in (0, 1):
                case += (field[x : x + cells[0], y : y + cells[1], z : z + cells[2]] > 0).astype(int) << (4 * x + 2 * y + z)
    # up to four sheets through a cell: a vertex on each, at the mean of where it crosses the edges of the cell
    total, count = np.zeros((4 * size, 3)), np.zeros(4 * size)
    crossed = []
    for axis in range(3):
        b, c = (axis + 1) % 3, (axis + 2) % 3
        f = np.transpose(field, (axis, b, c))
        here, there = f[:-1], f[1:]
        i, j, k = np.nonzero((here > 0) != (there > 0))
        at = here[i, j, k] / (here[i, j, k] - there[i, j, k])
        around = []
        for db, dc in ((0, 0), (1, 0), (1, 1), (0, 1)):  # the four cells round the edge, which is their (db, dc) one
            own = [None, None, None]
            own[axis], own[b], own[c] = i, j - db, k - dc
            inner = (own[b] >= 0) & (own[c] >= 0) & (own[b] < cells[b]) & (own[c] < cells[c])
            cell = np.ravel_multi_index([np.clip(own[x], 0, cells[x] - 1) for x in range(3)], cells)
            vertex = 4 * cell + SHEETS[case.ravel()[cell], 4 * axis + 2 * db + dc]
            point = np.zeros((len(i), 3))
            point[:, axis], point[:, b], point[:, c] = i + at, j, k
            np.add.at(total, vertex[inner], point[inner])
            np.add.at(count, vertex[inner], 1)
            around.append(np.where(inner, vertex, -1))
        crossed.append((np.stack(around, 1), here[i, j, k] > 0))
    used = np.nonzero(count)[0]
    ids = -np.ones(4 * size + 1, int)
    ids[used] = np.arange(len(used))
    vertices = lo + step * (total[used] / count[used][:, None])
    quads = []
    for quad, outward in crossed:
        quad, outward = quad[(quad >= 0).all(1)], outward[(quad >= 0).all(1)]
        quad = ids[quad]
        quad[~outward] = quad[~outward][:, ::-1]
        quads.append(quad)
    quads = np.vstack(quads)
    # every quad is cut along its shorter diagonal
    p = vertices[quads]
    short = np.linalg.norm(p[:, 0] - p[:, 2], axis=1) <= np.linalg.norm(p[:, 1] - p[:, 3], axis=1)
    faces = np.vstack([quads[short][:, [0, 1, 2]], quads[short][:, [0, 2, 3]], quads[~short][:, [0, 1, 3]], quads[~short][:, [1, 2, 3]]])
    return vertices, faces


def whole_sheets(field: np.ndarray, lo: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    """`surface_nets` of a field whose thinnest sheets of tissue are about as thick as the grid is wide: one that crosses the
    grid slantwise comes out with pinholes, and where two of them meet the surface touches itself along an edge (four faces
    on it). The corners of the grid outside the sheet there are taken as inside, until no edge has more than two faces."""
    field = field.copy()
    for _ in range(20):
        vertices, faces = surface_nets(field, lo, step)
        edges, count = np.unique(np.sort(faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1), axis=0, return_counts=True)
        pinched = edges[count > 2]
        if not len(pinched):
            break
        # the face of the grid between the cells of the two vertices of the edge, and its four corners
        cells = np.floor((vertices[pinched] - lo) / step + 1e-6).astype(int)
        for one, other in cells:
            corners = np.stack(np.meshgrid(*[[max(a, b)] if a != b else [a, a + 1] for a, b in zip(one, other)], indexing="ij"), -1).reshape(-1, 3)
            corners = tuple(np.clip(corners, 0, np.array(field.shape) - 1).T)
            here = field[corners]
            if (here > 0).any():
                field[corners] = np.maximum(here, here[here > 0].mean())
    return vertices, faces


def relaxed(vertices: np.ndarray, faces: np.ndarray, rounds: int = 6, back: float = -0.53, forth: float = 0.5) -> np.ndarray:
    """Taubin smoothing: the steps of the grid go, the size stays."""
    edges = np.unique(np.sort(np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1), axis=0)
    a, b = np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]]
    degree = np.maximum(np.bincount(a, minlength=len(vertices)), 1)
    out = vertices.copy()
    for k in range(2 * rounds):
        mean = np.stack([np.bincount(a, out[b, c], len(out)) for c in range(3)], 1) / degree[:, None]
        out += (forth if k % 2 == 0 else back) * (mean - out)
    return out


SHARE = 0.08  # of a piece: the smaller bodies an opening cuts off from it go with what cuts them off


def sizes_of(inside: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    """The bodies of a sampled piece: their labels and the mL of each (0 for what is outside)."""
    labels, n = ndimage.label(inside)
    sizes = np.bincount(labels.ravel(), minlength=n + 1) * step ** 3 / 1000
    sizes[0] = 0.0
    return labels, sizes


def opened(inside: np.ndarray, step: float, thinnest: float, least_ml: float, whole: bool) -> np.ndarray:
    """An opening by a ball of `thinnest` mm: what it does not fit in goes, the rest keeps its shape. Where that would cut a
    body in two: what joins the parts stays, if the piece is to stay `whole`; if not, the small parts cut off go too."""
    count = lambda grid: int((sizes_of(grid, step)[1] >= min(least_ml, 4.0)).sum())  # noqa: E731
    before, first = count(inside), None
    deep = ndimage.distance_transform_edt(np.pad(inside, 1))[1:-1, 1:-1, 1:-1]
    while thinnest >= 2 * step:
        radius = thinnest / 2 / step
        core = deep > radius
        if core.any():
            out = (ndimage.distance_transform_edt(~core) <= radius + 0.5) & inside
            if first is not None:
                out = first | joining(out & ~first, first)
            if count(out) <= before:
                return out
            if not whole:
                labels, sizes = sizes_of(out, step)
                return (sizes >= SHARE * sizes.sum())[labels]
            if first is None:
                # (a blob at the end of a spur is no part of the piece)
                labels, sizes = sizes_of(out, step)
                first = (sizes >= min(least_ml, sizes.max()))[labels]
        thinnest -= step / 2
    return inside


def joining(more: np.ndarray, bodies: np.ndarray) -> np.ndarray:
    """Of some samples, the groups that touch two or more of the bodies."""
    groups, n = ndimage.label(more)
    parts, _ = ndimage.label(bodies)
    pairs = []
    for axis in range(3):
        for one, other in ((slice(None, -1), slice(1, None)), (slice(1, None), slice(None, -1))):
            a = groups[tuple(one if k == axis else slice(None) for k in range(3))]
            b = parts[tuple(other if k == axis else slice(None) for k in range(3))]
            touch = (a > 0) & (b > 0)
            pairs.append(np.unique(np.stack([a[touch], b[touch]], 1), axis=0))
    pairs = np.unique(np.vstack(pairs), axis=0)
    keep = np.bincount(pairs[:, 0], minlength=n + 1) >= 2
    keep[0] = False
    return keep[groups]


def pruned(inside: np.ndarray, keep: np.ndarray, step: float, thin: float, reach: float) -> np.ndarray:
    """A body without its spurs: of the parts under `thin` mm that are not in `keep`, only what lies within `reach` mm of
    the rest of it stays, and the neck where one of them joins two bodies."""
    deep = ndimage.distance_transform_edt(np.pad(inside, 1))[1:-1, 1:-1, 1:-1]
    radius = thin / 2 / step
    main = ((ndimage.distance_transform_edt(~(deep > radius)) <= radius + 0.5) & inside) | (keep & inside)
    steps = max(1, int(round(reach / step)))
    out = ndimage.binary_dilation(main, iterations=steps, mask=inside)
    groups, n = ndimage.label(inside & ~main)
    bodies, _ = ndimage.label(main)
    for g, where in enumerate(ndimage.find_objects(groups), 1):
        where = tuple(slice(max(0, x.start - 1), x.stop + 1) for x in where)
        group = groups[where] == g
        here = bodies[where]
        touched = np.unique(here[ndimage.binary_dilation(group) & (here > 0)])
        if len(touched) < 2:
            continue
        # how far every sample of it is from each of the bodies it joins, through it
        away = np.full((len(touched), *group.shape), np.inf)
        for k, b in enumerate(touched):
            reached, d = here == b, 0
            while True:
                grown = ndimage.binary_dilation(reached, mask=group | reached)
                d += 1
                new = grown & ~reached
                if not new.any():
                    break
                away[k][new] = d
                reached = grown
        for i in range(len(touched)):
            for j in range(i + 1, len(touched)):
                through = away[i] + away[j]
                if np.isfinite(through[group]).any():
                    out[where] |= group & (through <= through[group].min() + 2 * steps)
    return out


def body(inside: np.ndarray, step: float, thinnest: float = 0.0, least_ml: float = 0.0, slit: float = 0.0, without=None, whole: bool = False) -> np.ndarray:
    """A sampled piece as one body: its slits narrower than `slit` mm closed (but for the samples `without`, of other
    pieces), without what is thinner than `thinnest` mm (`opened`), nor crumbs under `least_ml`, nor holes inside it."""
    distance = ndimage.distance_transform_edt
    if slit > 0:
        # a closing by a ball
        radius, pad = slit / 2 / step, int(np.ceil(slit / step)) + 1
        padded = np.pad(inside, pad)
        grown = distance(~padded) <= radius + 0.5
        inside = (distance(grown) > radius + 0.5)[(slice(pad, -pad),) * 3] | inside
        if without is not None:
            inside &= ~without
    if thinnest > 0:
        inside = opened(inside, step, thinnest, least_ml, whole)
    if least_ml > 0:
        labels, sizes = sizes_of(inside, step)
        inside = (sizes >= min(least_ml, sizes.max()))[labels] & inside
    return ndimage.binary_fill_holes(inside)


def without_crumbs(vertices: np.ndarray, faces: np.ndarray, least_ml: float) -> tuple[np.ndarray, np.ndarray]:
    """A mesh without its bodies of less than `least_ml` (the largest one stays)."""
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]]])
    n, label = connected_components(coo_matrix((np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(len(vertices),) * 2), directed=False)
    if n == 1:
        return vertices, faces
    if n == 0:
        return vertices, faces
    p = vertices[faces]
    size = np.abs(np.bincount(label[faces[:, 0]], np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])) / 6000, n))
    keep = size >= min(least_ml, size.max())
    used = keep[label]
    remap = np.cumsum(used) - 1
    return vertices[used], remap[faces[used[faces[:, 0]]]]


def mesh_of(inside: np.ndarray, lo: np.ndarray, step: float, coarse: int = 2, blur: float = 0.8, level: float = 0.5, least_ml: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """The mesh of a sampled piece: vertices about `coarse` steps apart. The samples are blurred by `blur` of those, which
    rounds the edges by about that much and leaves the faces where they are (a `level` over 0.5 draws them inwards)."""
    pad = 2 * coarse
    shape = [int(np.ceil((n + 2 * pad) / coarse)) * coarse + 1 for n in inside.shape]
    field = np.zeros(shape)
    field[tuple(slice(pad, pad + n) for n in inside.shape)] = inside
    field = ndimage.gaussian_filter(field, blur * coarse, mode="constant") - level
    vertices, faces = whole_sheets(field[::coarse, ::coarse, ::coarse], np.asarray(lo, float) - pad * step, step * coarse)
    vertices, faces = without_crumbs(vertices, faces, least_ml)
    return relaxed(vertices, faces, 10), faces
