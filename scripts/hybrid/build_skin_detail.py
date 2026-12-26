#!/usr/bin/env python3
"""Fine relief of the skin, as a tile that repeats, and the superficial veins of a breast (docs/plano-revisao-modelos.md, 1.2).

Relief. The skin of the trunk is a net of furrows: long primary ones in two slanting directions and a third across, that part it into
rhombs and triangles some 0.7 mm wide, finer secondary ones, the openings of the follicles, and a grain. The furrows wander
and fade in and out. They are drawn here in true size on a torus of TILE_MM and written as

  R, G   slope of the relief along u and v, -SLOPE to SLOPE as 0 to 1 (slopes, not normals: their mean is right in every
         level of the mipmap, so the relief fades into nothing with the distance and never shimmers)
  B      how deep in a furrow the point lies, 0 to 1 (colour and gloss)

The viewer lays it on every skin by the rest position, from three sides (src/lib/skinShader.ts, SKIN_DETAIL): the
numbers below are repeated there. Depths: tens of micrometres, as measured on replicas of the skin of adults.

Veins. Dilated superficial veins show through the skin of the largest breasts. They are trees that gather the blood of the
circle round the areola and leave towards the axilla, the sternum (perforators of the internal thoracic veins) and the
clavicle: grown here from those exits towards points scattered over the breast, thick where branches have joined, and drawn
on the chart of the breast at rest (VEINS_U, VEINS_V about the nipple, lateral +), soft as what lies under the skin. They
grow over the shape that shows them (VEINS_STATE), in its millimetres: grown on the chart itself, where the skin of the
hanging breast is stretched up to three times down, they came out as straight vertical lines with square corners. Drawn
veins, not those of a patient.

Outputs: public/models/hybrid/skin-detail.webp, skin-veins.webp
Usage: python3 scripts/hybrid/build_skin_detail.py [--figures DIR]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import sparse
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.sparse.csgraph import dijkstra

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "public/models/hybrid/skin-detail.webp"
OUT_VEINS = ROOT / "public/models/hybrid/skin-veins.webp"
TILE_MM, SIZE = 24.0, 512
SLOPE = 0.6
# families of furrows: waves of the torus along u and v (their direction and spacing), depth (mm), half-width (mm)
PRIMARY = [((19, 27), 0.030, 0.085), ((-21, 25), 0.030, 0.085), ((26, 3), 0.018, 0.08), ((4, 33), 0.020, 0.08)]
SECONDARY = [((61, 33), 0.010, 0.05), ((-54, 40), 0.010, 0.05), ((11, 70), 0.009, 0.05)]


def noise(gen: np.random.Generator, scale_mm: float) -> np.ndarray:
    """Smooth noise on the torus: mean 0, standard deviation 1."""
    out = gaussian_filter(gen.normal(size=(SIZE, SIZE)), scale_mm / TILE_MM * SIZE, mode="wrap")
    return (out - out.mean()) / out.std()


def furrows(gen: np.random.Generator, uv: np.ndarray, wave: tuple[int, int], width: float) -> np.ndarray:
    """0 between the furrows of a family to 1 at their bottom."""
    spacing = TILE_MM / np.hypot(*wave)
    turns = (uv @ np.array(wave)) / TILE_MM + 0.42 * noise(gen, 2.2 * spacing) + 0.16 * noise(gen, 0.7 * spacing)
    away = np.abs(turns - np.round(turns)) * spacing
    lasting = np.clip(0.68 + 0.3 * noise(gen, 1.1 * spacing), 0.0, 1.2)  # each fades in and out along its way
    return lasting * np.exp(-((away / width) ** 2))


def follicles(gen: np.random.Generator, uv: np.ndarray, spacing: float = 2.6) -> np.ndarray:
    """Openings of the follicles, a pit with a low rim: about one in every square of `spacing`."""
    out, box, count = np.zeros((SIZE, SIZE)), TILE_MM, int(TILE_MM / spacing)
    cells = np.stack(np.meshgrid(np.arange(count), np.arange(count)), -1).reshape(-1, 2)
    for centre, size in zip((cells + gen.uniform(0.1, 0.9, cells.shape)) * box / count, gen.uniform(0.6, 1.3, len(cells))):
        d = np.linalg.norm((uv - centre + box / 2) % box - box / 2, axis=-1) / (0.11 * size)
        out += size * (np.exp(-(d**2)) - 0.22 * np.exp(-((d - 2.0) ** 2) / 0.6))
    return out


def relief() -> tuple[np.ndarray, np.ndarray]:
    """Height (mm) and depth in the furrows (0 to 1); rows are v, columns u."""
    gen = np.random.default_rng(23)
    axis = (np.arange(SIZE) + 0.5) / SIZE * TILE_MM
    uv = np.stack(np.meshgrid(axis, axis), -1)
    # where furrows cross the deeper one counts, not their sum
    net = lambda families: (np.stack([depth * furrows(gen, uv, wave, width) for wave, depth, width in families]) ** 3).sum(0) ** (1 / 3)  # noqa: E731
    primary, secondary, pits = net(PRIMARY), net(SECONDARY), follicles(gen, uv)
    height = -primary - 0.7 * secondary - 0.026 * pits + 0.0016 * noise(gen, 0.07) + 0.004 * noise(gen, 0.5)
    height = gaussian_filter(height, 0.7, mode="wrap")
    deep = np.clip(primary / 0.04 + 0.35 * secondary / 0.012 + 0.8 * np.maximum(pits, 0), 0, 1)
    return height, gaussian_filter(deep, 0.7, mode="wrap")


# ---- veins -----------------------------------------------------------------------------------------------------------------
VEINS_U, VEINS_V, VEINS_SIZE = (-120.0, 136.0), (-116.0, 140.0), 1024
# exits of the blood, on the chart about the nipple (mm; lateral, up), and the way in
EXITS = [((112, 28), (-1, 0.0)), ((22, 132), (-0.1, -1)), ((-46, 122), (0.3, -1)), ((-104, 58), (1, -0.35)), ((-108, 8), (1, 0.1))]
AREOLA_RING_MM = 24.0
VEINS_STATE = "g4"
SHEET_MM = 2.0


class Sheet:
    """The skin of the breast that shows the veins, over the chart at rest: where a point of the chart lies (mm), and how
    the chart is stretched there."""

    def __init__(self):
        import build_breast as bb

        breast = bb.Breast("op", bb.trunk_axis())
        state = next(k for k, s in enumerate(bb.STATES) if s["id"] == VEINS_STATE)
        self.u, self.v = (np.arange(lo, hi + SHEET_MM, SHEET_MM) for lo, hi in (VEINS_U, VEINS_V))
        uu, vv = np.meshgrid(self.u + breast.ch.nipple[0], self.v)
        skin = gaussian_filter(breast.RS, 1.0)
        r = map_coordinates(skin, [(uu.ravel() - bb.U_RANGE[0]) / bb.CELL, (vv.ravel() - bb.V_RANGE[0]) / bb.CELL], order=1, mode="nearest")
        moved = bb.deform(breast, np.stack([uu.ravel(), vv.ravel(), r], 1), only=state)[state]
        self.at = breast.ch.to_model(moved).reshape(*uu.shape, 3)
        along_v, along_u = np.gradient(self.at, SHEET_MM, axis=(0, 1))
        self.stretch = np.stack([along_u, along_v], -1)  # (rows, columns, xyz, uv)

    def _sample(self, values: np.ndarray, p: np.ndarray) -> np.ndarray:
        where = [(p[:, 1] - self.v[0]) / SHEET_MM, (p[:, 0] - self.u[0]) / SHEET_MM]
        flat = values.reshape(*values.shape[:2], -1)
        return np.stack([map_coordinates(flat[..., k], where, order=1, mode="nearest") for k in range(flat.shape[-1])], -1).reshape(len(p), *values.shape[2:])

    def place(self, p: np.ndarray) -> np.ndarray:
        return self._sample(self.at, p)

    def jacobian(self, p: np.ndarray) -> np.ndarray:
        return self._sample(self.stretch, p)

    def step(self, p: np.ndarray, way: np.ndarray, length: float) -> np.ndarray:
        """The points of the chart `length` mm away from p on the skin, along the directions `way` (xyz)."""
        jac = self.jacobian(p)
        flat = np.einsum("nij,nj->ni", np.linalg.pinv(jac), way)
        flat /= np.maximum(np.linalg.norm(np.einsum("nij,nj->ni", jac, flat), axis=1, keepdims=True), 1e-9)
        on_chart = np.linalg.norm(flat, axis=1, keepdims=True)
        return p + flat * np.minimum(length, length / np.maximum(on_chart, 1e-9))  # where it is gathered, no farther on the chart

    def ways(self, goals: np.ndarray, reach: float) -> tuple[np.ndarray, np.ndarray]:
        """The way along the skin (mm) from every point of the sheet to each goal, and how it falls over the chart."""
        rows, columns = len(self.v), len(self.u)
        index = np.arange(rows * columns).reshape(rows, columns)
        flat, pairs = self.at.reshape(-1, 3), []
        for dv, du in ((0, 1), (1, 0), (1, 1), (1, -1), (1, 2), (2, 1), (1, -2), (2, -1)):
            pairs.append(np.stack([index[: rows - dv, max(0, -du) : columns - max(0, du)].ravel(), index[dv:, max(0, du) : columns - max(0, -du)].ravel()], 1))
        a, b = np.vstack(pairs).T
        graph = sparse.coo_matrix((np.linalg.norm(flat[a] - flat[b], axis=1) + 1e-6, (a, b)), shape=(len(flat),) * 2).tocsr()
        near = np.round((goals - [self.u[0], self.v[0]]) / SHEET_MM).astype(int)
        far = dijkstra(graph, directed=False, indices=index[near[:, 1], near[:, 0]], limit=reach * 1.3)
        far = gaussian_filter(np.where(np.isfinite(far), far, reach * 1.3).reshape(-1, rows, columns), (0, 0.8, 0.8))
        return far, np.stack(np.gradient(far, SHEET_MM, axis=(2, 1)), -1)


def grow(gen: np.random.Generator, sheet: Sheet, step: float = 4.0, apart: float = 21.0, reach: float = 85.0, enough: float = 11.0) -> tuple[np.ndarray, np.ndarray]:
    """Trees that grow from EXITS towards scattered points until every one is served (space colonisation): nodes, on the
    chart, and parents. Every length is measured on the shape of the sheet."""
    goals = gen.uniform(-104, 104, (5000, 2)) + [4, 8]
    # none in the corner towards the armpit, where the skin of a large breast folds
    goals = goals[(np.linalg.norm(goals - [4, 8], axis=1) < 102) & (np.linalg.norm(goals, axis=1) > AREOLA_RING_MM) & ~((goals > [34, 30]).all(1))]
    area = np.linalg.norm(np.cross(*np.moveaxis(sheet.jacobian(goals), 2, 0)), axis=1)
    goals = goals[gen.uniform(size=len(goals)) < area / np.quantile(area, 0.98)]
    kept, kept_at = [], []
    for goal, at in zip(goals, sheet.place(goals)):
        if all(np.linalg.norm(at - other) > apart for other in kept_at):
            kept.append(goal)
            kept_at.append(at)
    around = np.radians(np.arange(8, 360, 30))
    goals = np.vstack([kept, AREOLA_RING_MM * np.stack([np.cos(around), np.sin(around)], 1)])
    far, fall = sheet.ways(goals, reach)
    cell = lambda p: ((p[:, 1] - sheet.v[0]) / SHEET_MM, (p[:, 0] - sheet.u[0]) / SHEET_MM)  # noqa: E731
    away_from = lambda p: np.stack([map_coordinates(one, cell(p), order=1, mode="nearest") for one in far])  # noqa: E731
    nodes, parent = [np.array(at, float) for at, _ in EXITS], [-1] * len(EXITS)
    for i, (_, way) in enumerate(EXITS):  # a first stretch in
        last = i
        for _ in range(4):
            here = nodes[last][None]
            nodes.append(sheet.step(here, sheet.jacobian(here) @ (np.array(way) / np.hypot(*way)), step)[0])
            parent.append(last)
            last = len(nodes) - 1
    away = away_from(np.array(nodes))  # goals x nodes
    left, best, idle = np.ones(len(goals), bool), away.min(1), np.zeros(len(goals), int)
    for _ in range(400):
        nearest = away.argmin(1)
        near = left & (away[np.arange(len(goals)), nearest] < reach)
        if not near.any():
            break
        starts = np.unique(nearest[near])
        chart = np.array(nodes)
        jac = sheet.jacobian(chart[starts])
        pulls = []
        for node, j in zip(starts, jac):
            here = np.nonzero(near & (nearest == node))[0]
            row, column = (float(x[0]) for x in cell(chart[node][None]))
            down = -fall[here, min(max(round(row), 0), len(sheet.v) - 1), min(max(round(column), 0), len(sheet.u) - 1)]
            way = down @ np.linalg.pinv(j.T @ j) @ j.T
            way = (way / np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)).sum(0)
            come = j @ (chart[node] - chart[parent[node]])
            pulls.append(way / max(np.linalg.norm(way), 1e-9) + 0.45 * come / max(np.linalg.norm(come), 1e-9) + 0.3 * (j @ np.linalg.pinv(j) @ gen.normal(0, 1, 3)))
        born = sheet.step(chart[starts], np.array(pulls), step)
        nodes += list(born)
        parent += [int(node) for node in starts]
        away = np.hstack([away, away_from(born)])
        now = away.min(1)
        idle = np.where(near & (now > best - 0.2 * step), idle + 1, 0)  # no nearer for a while: a fold is in the way
        best = now
        left &= (now > enough) & (idle < 4)
    return np.array(nodes), np.array(parent)


def veins() -> np.ndarray:
    """How much of a vein shows at every point of the chart (0 to 1); rows are v, columns u."""
    gen = np.random.default_rng(5)
    sheet = Sheet()
    nodes, parent = grow(gen, sheet)
    # calibre: the squares of the branches add up on the way to the exit
    load = np.zeros(len(nodes))
    leaf = ~np.isin(np.arange(len(nodes)), parent)
    load[leaf] = 1.0
    for i in range(len(nodes) - 1, -1, -1):
        if parent[i] >= 0:
            load[parent[i]] += load[i]
    radius = np.clip(0.55 * np.sqrt(np.maximum(load, 1.0)), 0.55, 1.9)
    # a vein under the skin winds a little: the whole net is pushed about by a slow field
    slow = [gaussian_filter(gen.normal(size=(len(sheet.v), len(sheet.u))), (5, 9)) for _ in range(2)]
    push = np.stack([field / field.std() for field in slow], -1)
    squeeze = np.linalg.norm(sheet.jacobian(nodes), axis=1)
    held = np.clip((np.linalg.norm(nodes, axis=1) - AREOLA_RING_MM) / 20, 0, 1)[:, None]
    nodes = nodes + held * np.clip(sheet._sample(push, nodes), -2, 2) * 3.2 / squeeze
    for _ in range(4):  # no elbows
        nodes = np.where((parent >= 0)[:, None], 0.5 * nodes + 0.5 * nodes[np.maximum(parent, 0)], nodes)
    axis_u = VEINS_U[0] + (np.arange(VEINS_SIZE) + 0.5) / VEINS_SIZE * np.ptp(VEINS_U)
    axis_v = VEINS_V[0] + (np.arange(VEINS_SIZE) + 0.5) / VEINS_SIZE * np.ptp(VEINS_V)
    texel = np.ptp(VEINS_U) / VEINS_SIZE
    out = np.zeros((VEINS_SIZE, VEINS_SIZE))
    metric = np.einsum("nki,nkj->nij", *[sheet.jacobian((nodes + nodes[np.maximum(parent, 0)]) / 2)] * 2)
    for i, p in enumerate(parent):
        if p < 0:
            continue
        a, b, r, g = nodes[i], nodes[p], (radius[i] + radius[p]) / 2, metric[i]
        d = b - a
        across = np.array([-(g @ d)[1], (g @ d)[0]])  # square to the vein on the skin
        across /= max(np.linalg.norm(across), 1e-9)
        # a line thinner than the pixels of the picture would come out dashed
        wide = max(1.25 * r, 1.7 * texel * np.sqrt(across @ g @ across))
        room = 3.0 * wide * np.sqrt(np.diag(np.linalg.inv(g)))
        lo, hi = np.minimum(a, b) - room, np.maximum(a, b) + room
        cu, cv = np.searchsorted(axis_u, [lo[0], hi[0]]), np.searchsorted(axis_v, [lo[1], hi[1]])
        if cu[0] == cu[1] or cv[0] == cv[1]:
            continue
        uu, vv = np.meshgrid(axis_u[cu[0]:cu[1]] - a[0], axis_v[cv[0]:cv[1]] - a[1])
        to = g @ d
        t = np.clip((uu * to[0] + vv * to[1]) / max(d @ to, 1e-9), 0, 1)
        eu, ev = uu - t * d[0], vv - t * d[1]
        away2 = g[0, 0] * eu * eu + 2 * g[0, 1] * eu * ev + g[1, 1] * ev * ev
        window = out[cv[0]:cv[1], cu[0]:cu[1]]
        np.maximum(window, (0.3 + 0.7 * min(r / 1.6, 1.0)) * np.exp(-away2 / wide**2), out=window)
    # some stretches lie deeper than others; at the edge of the breast, beside the sternum and in the fold towards the armpit they go under
    uu, vv = np.meshgrid(axis_u, axis_v)
    smooth = gaussian_filter(gen.normal(size=out.shape), (6.0 / texel, 12.0 / texel))
    depth = np.clip(0.8 + 0.35 * smooth / smooth.std(), 0.25, 1.0)
    edge = np.clip((128 - np.hypot(uu - 6, vv - 10)) / 45, 0, 1) * np.clip((uu + 98) / 34, 0, 1) * np.clip((116 - uu) / 34, 0, 1)
    # and wherever the skin is gathered: across a fold a vein would show as a patch as wide as the fold
    narrow = gaussian_filter(np.linalg.svd(sheet.stretch, compute_uv=False)[..., 1], 1.0)
    spread_out = np.clip((sheet._sample(narrow, np.stack([uu.ravel(), vv.ravel()], 1)).reshape(uu.shape) - 0.3) / 0.4, 0, 1)
    return gaussian_filter(out, 0.7) * depth * edge * edge * (3 - 2 * edge) * spread_out * spread_out * (3 - 2 * spread_out)


def main() -> None:
    height, deep = relief()
    texel = TILE_MM / SIZE
    slope_u = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) / (2 * texel)
    slope_v = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) / (2 * texel)
    print(f"altura {height.min() * 1000:.0f} a {height.max() * 1000:.0f} micrômetros; inclinação média {np.hypot(slope_u, slope_v).mean():.3f}, p99 {np.percentile(np.hypot(slope_u, slope_v), 99):.2f}")
    # v grows upwards in the texture of WebGL (three.js flips the picture): the first row of the file is the last v
    pixels = np.stack([np.clip(0.5 + slope_u / (2 * SLOPE), 0, 1), np.clip(0.5 + slope_v / (2 * SLOPE), 0, 1), deep], -1)
    Image.fromarray(np.round(pixels[::-1] * 255).astype(np.uint8)).save(OUT, lossless=True, method=6, quality=100)
    print(f"wrote {OUT.relative_to(ROOT)}: {SIZE} x {SIZE}, {OUT.stat().st_size / 1e3:.0f} kB")
    shown = veins()
    Image.fromarray(np.round(np.clip(shown[::-1], 0, 1) * 255).astype(np.uint8)).save(OUT_VEINS, lossless=True, method=6, quality=100)
    print(f"wrote {OUT_VEINS.relative_to(ROOT)}: {OUT_VEINS.stat().st_size / 1e3:.0f} kB")
    if "--figures" in sys.argv:
        folder = Path(sys.argv[sys.argv.index("--figures") + 1])
        folder.mkdir(parents=True, exist_ok=True)
        normal = np.stack([-slope_u, -slope_v, np.ones_like(height)], -1)
        normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
        light = np.array([-0.55, 0.45, 0.7]) / np.linalg.norm([-0.55, 0.45, 0.7])
        shade = np.clip(normal @ light, 0, 1) / light[2]
        colour = np.array([231, 184, 160]) * shade[..., None] * (1 - 0.1 * deep[..., None])
        Image.fromarray(np.clip(np.tile(colour, (2, 2, 1))[::-1], 0, 255).astype(np.uint8)).save(folder / "skin-detail.png")
        colour = np.array([231, 184, 160]) * (1 - np.array([0.2, 0.09, 0.02]) * shown[..., None])
        Image.fromarray(colour[::-1].astype(np.uint8)).save(folder / "skin-veins.png")


if __name__ == "__main__":
    main()
