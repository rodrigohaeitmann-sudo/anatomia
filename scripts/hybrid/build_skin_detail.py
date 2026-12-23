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
on the chart of the breast at rest (VEINS_U, VEINS_V about the nipple, lateral +), soft as what lies under the skin. Drawn
veins, not those of a patient.

Outputs: public/models/hybrid/skin-detail.webp, skin-veins.webp
Usage: python3 scripts/hybrid/build_skin_detail.py [--figures DIR]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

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
VEINS_U, VEINS_V, VEINS_SIZE = (-120.0, 136.0), (-116.0, 140.0), 512
# exits of the blood, on the chart about the nipple (mm; lateral, up), and the way in
EXITS = [((112, 28), (-1, 0.0)), ((22, 132), (-0.1, -1)), ((-46, 122), (0.3, -1)), ((-104, 58), (1, -0.35)), ((-108, 8), (1, 0.1)), ((-92, -52), (1, 0.4)), ((78, -78), (-0.8, 0.8))]
AREOLA_RING_MM = 24.0


def grow(gen: np.random.Generator, step: float = 2.5, reach: float = 46.0, enough: float = 11.0) -> tuple[np.ndarray, np.ndarray]:
    """Trees that grow from EXITS towards scattered points until every one is served (space colonisation): nodes, parents."""
    goals = gen.uniform(-104, 104, (600, 2)) + [4, 8]
    # none in the corner towards the armpit, where the skin of a large breast folds
    goals = goals[(np.linalg.norm(goals - [4, 8], axis=1) < 102) & (np.linalg.norm(goals, axis=1) > AREOLA_RING_MM) & ~((goals > [34, 30]).all(1))]
    kept = []
    for goal in goals:  # not closer than 11 mm to one another
        if all(np.hypot(*(goal - other)) > 11.0 for other in kept):
            kept.append(goal)
    around = np.radians(np.arange(8, 360, 30))
    goals = np.vstack([kept, AREOLA_RING_MM * np.stack([np.cos(around), np.sin(around)], 1)])
    nodes, parent = [np.array(at, float) for at, _ in EXITS], [-1] * len(EXITS)
    for i, (_, way) in enumerate(EXITS):  # a first stretch in
        last = i
        for _ in range(5):
            nodes.append(nodes[last] + step * np.array(way) / np.hypot(*way))
            parent.append(last)
            last = len(nodes) - 1
    for _ in range(400):
        if not len(goals):
            break
        at = np.array(nodes)
        away = np.linalg.norm(goals[:, None] - at[None], axis=2)
        nearest = away.argmin(1)
        near = away[np.arange(len(goals)), nearest] < reach
        if not near.any():
            break
        for node in np.unique(nearest[near]):
            pull = goals[near & (nearest == node)] - at[node]
            pull = (pull / np.linalg.norm(pull, axis=1, keepdims=True)).sum(0) + 0.35 * (at[node] - at[parent[node]]) / step + gen.normal(0, 0.3, 2)
            nodes.append(at[node] + step * pull / max(np.linalg.norm(pull), 1e-6))
            parent.append(int(node))
        goals = goals[np.linalg.norm(goals[:, None] - np.array(nodes)[None], axis=2).min(1) > enough / 2]
    return np.array(nodes), np.array(parent)


def veins() -> np.ndarray:
    """How much of a vein shows at every point of the chart (0 to 1); rows are v, columns u."""
    gen = np.random.default_rng(5)
    nodes, parent = grow(gen)
    # calibre: the squares of the branches add up on the way to the exit
    load = np.zeros(len(nodes))
    leaf = ~np.isin(np.arange(len(nodes)), parent)
    load[leaf] = 1.0
    for i in range(len(nodes) - 1, -1, -1):
        if parent[i] >= 0:
            load[parent[i]] += load[i]
    radius = np.clip(0.34 * np.sqrt(np.maximum(load, 1.0)), 0.34, 1.15)
    for _ in range(3):  # no elbows
        nodes = np.where((parent >= 0)[:, None], 0.5 * nodes + 0.5 * nodes[np.maximum(parent, 0)], nodes)
    axis_u = VEINS_U[0] + (np.arange(VEINS_SIZE) + 0.5) / VEINS_SIZE * np.ptp(VEINS_U)
    axis_v = VEINS_V[0] + (np.arange(VEINS_SIZE) + 0.5) / VEINS_SIZE * np.ptp(VEINS_V)
    out = np.zeros((VEINS_SIZE, VEINS_SIZE))
    for i, p in enumerate(parent):
        if p < 0:
            continue
        a, b, r = nodes[i], nodes[p], (radius[i] + radius[p]) / 2
        wide = max(1.25 * r, 0.85)  # a line thinner than the pixels of the picture (0.5 mm) would come out dashed
        lo, hi = np.minimum(a, b) - 4 * wide, np.maximum(a, b) + 4 * wide
        cu, cv = np.searchsorted(axis_u, [lo[0], hi[0]]), np.searchsorted(axis_v, [lo[1], hi[1]])
        if cu[0] == cu[1] or cv[0] == cv[1]:
            continue
        uu, vv = np.meshgrid(axis_u[cu[0]:cu[1]], axis_v[cv[0]:cv[1]])
        d = b - a
        t = np.clip(((uu - a[0]) * d[0] + (vv - a[1]) * d[1]) / max(d @ d, 1e-9), 0, 1)
        away = np.hypot(uu - a[0] - t * d[0], vv - a[1] - t * d[1])
        window = out[cv[0]:cv[1], cu[0]:cu[1]]
        np.maximum(window, (0.35 + 0.65 * min(r / 1.0, 1.0)) * np.exp(-((away / wide) ** 2)), out=window)
    # some stretches lie deeper than others; at the edge of the breast and beside the sternum they go under
    uu, vv = np.meshgrid(axis_u, axis_v)
    smooth = gaussian_filter(gen.normal(size=out.shape), 28)
    depth = np.clip(0.8 + 0.35 * smooth / smooth.std(), 0.25, 1.0)
    edge = np.clip((128 - np.hypot(uu - 6, vv - 10)) / 45, 0, 1) * np.clip((uu + 98) / 34, 0, 1)
    return gaussian_filter(out, 0.7) * depth * edge * edge * (3 - 2 * edge)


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
