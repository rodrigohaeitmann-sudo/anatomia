#!/usr/bin/env python3
"""Breast chart and ptosis model for the hybrid torso (docs/plano-mamoplastia.md).

Nothing anatomical is modelled here: the real skin and breast meshes are *deformed* by a smooth,
invertible map built on landmarks measured on those same meshes. The map is shipped as a small
parametric model (a few kB) and evaluated in the app on every vertex (src/lib/breastMap.ts), so the
same function also carries labels, markings and surgical pieces to any breast state.

1. Chart ("carta da mama"), one per side. Cylindrical coordinates about a vertical axis through the
   trunk: u = RREF * theta (arc length, lateral +), v = height above the nipple, r = radius.
   * skin radius field R_S(u, v) (outermost skin hit) and the footprint of the adipose body;
   * base surface B(u, v): the trunk without the breast mound, i.e. the skin radius outside the
     footprint and its harmonic (membrane) continuation inside. Depth d = r - B is the distance of a
     point in front of that wall. Tissue behind B (d <= 0) never moves: it is the padding that stays
     on the chest when the mound empties (retromammary fat and the share of subcutaneous fat the
     trunk has everywhere), so the skin of an emptied upper pole comes to rest on the trunk surface
     instead of sinking to the muscle;
   * inframammary fold curve: the strongest vertical concavity of the skin along the lower limit of
     the adipose body, per column.
2. Ptosis: flow map of an incompressible velocity field in the (a, d) half-plane of every meridian
   (a = height above the fold): psi = -S W(d) L(a).
     w_a = -S W'(d) L(a)   tissue descends; W' = 0 on the wall and 1 beyond a shear layer that is
                           thin over the upper breast (the mound slides as a whole) and thick around
                           the fold, where the tissue is tethered and the lower pole stretches;
     w_d =  S W(d) L'(a)   it thins where the descent accelerates (upper pole) and piles up where it
                           slows down (below the fold): the mound empties into a hanging pouch.
   Being a flow, the map is exactly area-preserving in the chart and cannot fold or cross the wall. It starts over the
   upper limit of the breast and comes in gradually, on a base rounded there (UPPER), so the emptied pole runs into the
   chest without an edge.
   Major ptosis adds a second flow of the same kind, a tilt: below the fold the tissue descends the
   more the farther it is from the wall (the lower pole is tethered to the fold, the rest of the pouch
   overtakes it), so the axis of the breast turns downwards and the nipple reaches the lowest contour.
3. Hypertrophy: ptosis seldom comes without it, so every grade carries a growth of the mound applied
   after the flows: thicker (depth), wider (about the meridian), longer below the fold and, for the
   pendulous breast, hanging closer to the abdominal wall. The growth is a flow too: a smooth velocity
   field integrated over unit time (RK4), whose divergence is the gain of volume. Being a flow it cannot
   fold the tissue (a displacement applied in one go did, at the lateral edge of the mound, where the
   taper falls faster than the distance from the meridian grows). The volume of every state is measured
   through the Jacobian of the whole map (the chart is cylindrical: tissue carried to a larger radius
   also gains width, so the flows alone already change the volume a little), and the smallest Jacobian
   determinant is checked (FOLD_LIMIT).
4. Round pouch (docs/plano-revisao-modelos.md). The flows fade towards the sides of the mound, so by themselves they leave
   its flanks up while the middle empties (two ridges down the sides of a flat pole) and a pouch cut like a block. Three
   shears in turn, one per axis, bring the shape of a breast back: the depth falls towards the sides of the pouch and the
   flanks empty with the pole; the lower contour rises towards the sides; the pouch narrows towards its front and its
   lower contour (the cube-to-ball map, softened) and leans towards the midline with its depth. Each one keeps the order of the tissue along its own axis, so none can
   fold it. The box of the pouch is measured on the skin of the state itself and shipped with the curves.
5. Regnault grades are picked by measuring the result (nipple against the fold and the lowest contour).
6. Reference breast (docs/plano-revisao-modelos.md, 2.4). The breast of the donor lies low and to the side on her chest. The
   last state, before the rest on the axis of the shapes (level -1), is the same breast where the books place it: slid as a
   whole up and towards the midline over the fascia, by one direction times a smooth weight (`slide`). Where the slide
   gathers or stretches the skin the breast gets thinner or thicker with it, or its border would come out steep; one more
   factor of the depth keeps the volume.

Outputs:
  src/data/breastModel.json                 chart parameters, curves, states, measurements
  public/models/hybrid/breast-chart.bin     base surface B and rest mound thickness of both sides (uint16), and the
                                            height of the skin round the nipple in every state (int16, nipple_areola.py)
  scripts/hybrid/breast-test-vectors.json   rest points and their deformed positions (check_breast_map.mjs)

Usage: node scripts/hybrid/decode_model.mjs && python3 scripts/hybrid/build_breast.py
       python3 scripts/hybrid/build_breast.py --tune   (prints the depth factors that keep the volumes, VOLUMES_ML)
       (`--figures DIR` also writes profile plots and renders for review)
"""
from __future__ import annotations

import json
import sys
from functools import cached_property
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.ndimage import binary_dilation, binary_fill_holes, gaussian_filter, gaussian_filter1d, map_coordinates
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

import nipple_areola as na
from surface import curved, slice_segments

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "src/data/hybridTorsoManifest.json").read_text())
LAYERS = json.loads((ROOT / "src/data/anatomyLayers.json").read_text())
MM = MANIFEST["landmarks"]["unitsPerMm"]
MESH_DIR = ROOT / "assets/build/model-meshes"
OUT_JSON = ROOT / "src/data/breastModel.json"
OUT_BIN = ROOT / "public/models/hybrid/breast-chart.bin"
OUT_VECTORS = Path(__file__).parent / "breast-test-vectors.json"

CELL = 2.0  # chart grid, mm
RREF = 170.0  # reference radius: u = RREF * theta is roughly an arc length on the chest
U_RANGE = (-40.0, 340.0)
V_RANGE = (-230.0, 240.0)
B_STEP = 0.005  # mm, quantisation of the base surface and of the mound thickness

# Ptosis model parameters (mm, degrees). See the module docstring.
FLOW = {"shear": 7.0, "shearFold": 20.0, "shearBlend": [5.0, 65.0], "rise": 85.0, "decel": [-55.0, 15.0], "lmin": 0.7, "stepMm": 4.0}
TILT = {"reach": 60.0, "fade": [0.0, 60.0], "stepMm": 4.0}  # extra descent of the tissue far from the wall, below the fold
# width/length follow the superficial tissue; length grows below the fold; the depth growth fades where the mound is thinner
# than fadeMm at rest (its border), so the skin leaves the base with the slope it has at rest (no crease at the border), and
# in the upper pole: full below the first height over the hinge, the last value over the second (`upper`), as large breasts
# gain their weight low and keep a flat upper pole
GROWTH = {"shear": 15.0, "blend": 20.0, "hangMm": 120.0, "steps": 6, "fadeMm": 8.0, "upper": [-30.0, 110.0, 0.1]}
NOTHING = 1e-7  # weights below this move nothing (a coarser cut leaves a step of a few micrometres)
FOLD_LIMIT = 0.04  # smallest Jacobian determinant accepted anywhere in the mound: the flanks that empty reach 0.05 (0 would be tissue folding over itself)
# lateral and medial fade of the map (C2): narrower bands creased the skin next to the sternum and the axilla. They start
# past the ends of the fold (FADE_OUT_MM, medial and lateral), where the mound is thin: its flanks descend with the rest.
# All are for a breast whose fold spans TAPER_REFERENCE_MM (the operated one); each breast scales them by its own fold
# width (the contralateral one is 142 mm wide), so the fades take the same share of both and they keep the same shape.
TAPER_MM = 46.0
TAPER_MEDIAL_MM = 50.0
FADE_OUT_MM = (8.0, 12.0)
TAPER_REFERENCE_MM = 160.0
# the map is switched off out of the shipped window and far below the pouch: the abdomen never moves
GATE = {"belowHingeMm": 120.0, "fadeMm": 40.0, "windowFadeMm": 10.0}
# skin layer over the base (docs/plano-pele-habito-vasos.md, D1): where the skin lies within thinMm of the base its height
# over it is smoothed (Gaussian, sigmaMm), so the map does not amplify the bumps of the skin into creases; only from
# aboveFoldMm above the fold (fading in over fadeMm), since the pouch hangs over the base below that
SKIN_LAYER = {"thinMm": 8.0, "sigmaMm": 4.0, "aboveFoldMm": 10.0, "fadeMm": 20.0}
# round pouch: how much the front falls towards the sides (`depth`), the lower contour rises towards them (`length`) and
# the pouch narrows with its depth in front of the wall (`narrow`: 1 makes its sides parallel, 0 leaves them along the
# radii of the trunk) and with both others; `most` caps the narrowing, `even` is the share of it that also reaches the
# meridian; a heavy pouch hangs straight down instead of standing out along the radii of the trunk: its front leans
# towards the midline by up to `lean`, half of it at `leanMm` from the wall. `outside` is the fade beyond the sides (in
# half widths), `wallMm` the layer on the wall that stays. The pouch starts between the two heights over the nipple in
# `from`; the flanks follow the emptying of the pole up to `beyondMm` past the fades, over `fadeMm`, and keep at least
# `leftLeast` of their depth; the curves are sampled every `stepMm`.
ROUND = {"depth": 0.9, "length": 0.78, "narrow": 0.55, "most": 0.32, "even": 0.4, "lean": 40.0, "leanMm": 100.0, "outside": 0.8, "wallMm": 14.0, "from": [45.0, -25.0], "easeMm": 25.0, "leftLeast": 0.22, "beyondMm": 16.0, "fadeMm": 24.0, "stepMm": 4.0}
HINGE_FLAT = 0.5  # the pouch hangs from a flatter curve than the fold (broad U instead of a V)
# where the breast begins, above: the tissue starts to descend `aboveMm` over the upper limit of the adipose body and comes
# to its full descent over FLOW.rise, and within `withinMm` of that limit the base is smoothed (Gaussian, sigmaMm; only
# inwards). So the pole empties into the chest in one long curve: started at the limit itself, over 60 mm and on a base
# that turned there, it left an edge of 30 degrees in 10 mm across the upper chest of every ptotic breast.
UPPER = {"aboveMm": 25.0, "sigmaMm": 12.0, "withinMm": 50.0}

# Breast states: flow descent (mm of travel of the tissue), tilt of the pouch (extra descent far from the wall, as a
# fraction of TILT.reach) and growth of the mound (depth, width about the meridian, length below the fold, and how
# much thinner the pouch hangs HANG mm below the fold). The depth factors were re-tuned (bisection) when the map was
# smoothed (docs/plano-pele-habito-vasos.md, phase C) and again with the symmetric chest, the round pouch and the gradual
# upper pole (docs/plano-revisao-modelos.md), so every state keeps its volume (VOLUMES_ML; main() checks it, --tune finds the factors).
VOLUMES_ML = [527.0, 641.0, 866.0, 1684.0, 2105.0, None]  # None: that of the same breast at rest
STATES = [
    {
        "id": "ptose-1",
        "label": "Ptose grau I com hipertrofia leve",
        "short": "Ptose I",
        "descent": 50.0,
        "tilt": 0.0,
        "growth": {"depth": 1.397, "width": 1.08, "length": 1.05, "hang": 0.0},
        "description": "Mamilo na altura do sulco inframamário, ainda acima do contorno inferior da mama. O polo superior começa a esvaziar, o polo inferior ultrapassa o sulco e o volume já é maior.",
    },
    {
        "id": "ptose-2",
        "label": "Ptose grau II com hipertrofia moderada",
        "short": "Ptose II",
        "descent": 77.0,
        "tilt": 0.0,
        "growth": {"depth": 1.475, "width": 1.16, "length": 1.12, "hang": 0.0},
        "description": "Mamilo abaixo do sulco, mas acima do contorno inferior. Polo superior plano, glândula deslizada sobre a fáscia, polo inferior alongado e mama mais pesada: o caso típico da mamoplastia redutora.",
    },
    {
        "id": "ptose-3",
        "label": "Ptose grau III com hipertrofia acentuada",
        "short": "Ptose III",
        "descent": 77.0,
        "tilt": 1.3,
        "growth": {"depth": 1.842, "width": 1.4, "length": 1.3, "hang": 0.5},
        "description": "Mamilo no contorno mais baixo da mama, apontando para baixo. A mama, volumosa, pende sobre a parede abdominal e a aréola se alonga. O tronco começa a ganhar peso, como é comum nesse grau.",
    },
    # Hypertrophy graded by the weight a reduction removes (Berrocal Revueltas: III 800-1000 g, IV >= 1000 g per breast),
    # on a grade III ptosis (docs/plano-mamoplastia-g3-g4.md). `resultMl`: the breast the reduction aims at.
    {
        "id": "g3",
        "label": "G3: ptose grau III com hipertrofia grau III",
        "short": "G3",
        "descent": 80.0,
        "tilt": 1.3,
        "growth": {"depth": 3.173, "width": 1.85, "length": 1.3, "hang": 0.5},
        "resultMl": 700,
        "description": "Hipertrofia grau III de Berrocal Revueltas: a redução retira de 800 a 1.000 g por mama. Mama larga e pendente, mamilo no contorno mais baixo, fúrcula–mamilo acima de 40 cm. Tronco com obesidade, comum nessas pacientes: abdome, flancos e rolos lateral e dorsal mais espessos.",
    },
    {
        "id": "g4",
        "label": "G4: ptose grau III com gigantomastia (hipertrofia grau IV)",
        "short": "G4",
        "descent": 84.0,
        "tilt": 1.4,
        "growth": {"depth": 3.885, "width": 2.0, "length": 1.4, "hang": 0.6},
        "resultMl": 850,
        "description": "Gigantomastia: hipertrofia grau IV de Berrocal Revueltas, a redução retira mais de 1.000 g por mama. Fúrcula–mamilo de 46 cm, faixa em que muitos autores consideram o enxerto livre do complexo areolopapilar. Tronco com obesidade mais acentuada; a bolsa se apoia no abdome.",
    },
    # The breast of the books, for the relations with the chest (targets and sources: docs/plano-revisao-modelos.md, 2.4).
    # `shift`: how far it slides (mm); where in the chart of the breast it does (0, 1 between the middle two, 0), and from
    # which depth, in front of the wall; `slope`: the power of the change of area of the skin its depth goes with; and the
    # factor of its depth that keeps the volume.
    {
        "id": "referencia",
        "label": "Mama de referência (didática)",
        "short": "Referência",
        "descent": 0.0,
        "tilt": 0.0,
        "growth": {"depth": 1.0, "width": 1.0, "length": 1.0, "hang": 0.0},
        "shift": {"medialMm": 14.0, "upMm": 26.0, "u": [0.0, 85.0, 172.0, 240.0], "v": [-170.0, -60.0, -20.0, 185.0], "deep": [-20.0, -4.0], "slope": 0.6, "depth": 1.216},
        "description": "A mesma mama, com o mesmo volume, no lugar em que os livros a descrevem: sulco na 6ª costela, mamilo no 4º espaço intercostal, pouco lateral à linha hemiclavicular, e fúrcula e mamilos num triângulo quase equilátero de cerca de 21 cm. Serve para estudar as relações com o tórax. A mama do modelo, a da doadora, é mais baixa e lateral, uma variação comum.",
    },
]
# Depth factors of the contralateral breast, in place of the state's: tuned (--tune) so that both breasts have the same
# volume in every state (docs/plano-pele-habito-vasos.md, phase C); its fades are scaled to its width (TAPER_REFERENCE_MM),
# so the factors stay within 1-3% of the operated side's and the projections within 5 mm.
SIDE_DEPTH: dict[str, dict[str, float]] = {"contra": {"ptose-1": 1.388, "ptose-2": 1.475, "ptose-3": 1.837, "g3": 3.161, "g4": 3.874, "referencia": 1.218}}
RESULT_ML = 500  # the breast a reduction aims at when a state does not say (for the expected Berrocal grade)
DENSITY = 0.95  # g/mL, fatty breast tissue


# --------------------------------------------------------------------------------------------------
# meshes (model space, mm)
# --------------------------------------------------------------------------------------------------
def mesh(name: str) -> tuple[np.ndarray, np.ndarray]:
    pos = np.fromfile(MESH_DIR / f"{name}.pos.bin", dtype=np.float32).reshape(-1, 3).astype(np.float64) / MM
    idx = np.fromfile(MESH_DIR / f"{name}.idx.bin", dtype=np.uint32).reshape(-1, 3).astype(np.int64)
    return pos, idx


def names(pred) -> list[str]:
    return [m["name"] for m in MANIFEST["meshes"] if pred(m)]


def layer_landmark(ident: str) -> np.ndarray:
    return np.array(next(item["point"] for item in LAYERS["landmarks"] if item["id"] == ident)) / MM


SKIN = "hra_VH_F_skin"
NAC_TISSUES = ("nipple", "areola")
SIDE_MESHES = {
    "op": names(lambda m: m["structure"] in ("breast", "breast-fat", "breast-ligaments")),
    "contra": names(lambda m: m["structure"] == "contralateral-breast" and m["tissue"] not in NAC_TISSUES),
}
# the nipple and the plate of the areola stand on the skin of every state (nipple_areola.py): the map does not stretch them
NAC_MESHES = {
    side: {tissue: names(lambda m: m["structure"] == structure and m["tissue"] == tissue)[0] for tissue in NAC_TISSUES}  # noqa: B023
    for side, structure in (("op", "nipple-areola"), ("contra", "contralateral-breast"))
}
# the ducts end in the nipple: near it they go with it
DUCTS = {side: [n for n in found if "lactiferous" in n] for side, found in SIDE_MESHES.items()}


def sample_surface(pos: np.ndarray, idx: np.ndarray, spacing: float) -> np.ndarray:
    """Deterministic surface samples, about one per spacing^2."""
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    count = np.maximum(1, np.ceil(area / spacing**2).astype(int))
    tri = np.repeat(np.arange(len(idx)), count)
    gen = np.random.default_rng(1)
    s, t = gen.random(len(tri)), gen.random(len(tri))
    flip = s + t > 1
    s[flip], t[flip] = 1 - s[flip], 1 - t[flip]
    return a[tri] + (b[tri] - a[tri]) * s[:, None] + (c[tri] - a[tri]) * t[:, None]


# --------------------------------------------------------------------------------------------------
# 1. chart
# --------------------------------------------------------------------------------------------------
def trunk_axis() -> tuple[float, float]:
    """Vertical axis of the chart: the sternal midline (x) and the middle of the trunk at nipple level (z)."""
    xc = float((layer_landmark("esterno.incisura-jugular")[0] + layer_landmark("esterno.xifoide")[0]) / 2)
    skin = mesh(SKIN)[0]
    y = np.array(MANIFEST["landmarks"]["nipple"])[1] / MM
    band = skin[np.abs(skin[:, 1] - y) < 10]
    zc = float((band[:, 2].min() + band[:, 2].max()) / 2)
    return round(xc, 1), round(zc, 1)


class Chart:
    def __init__(self, side: str, axis: tuple[float, float]):
        self.side = side
        self.s = 1.0 if side == "op" else -1.0  # operative side: lateral = -x
        self.xc, self.zc = axis
        self.y0 = 0.0
        tip = self.to_chart(np.array(na.NIPPLE_TIP[side]))  # the nipple of the HRA model
        self.y0 = round(float(tip[1]), 2)
        self.nipple = np.array([tip[0], 0.0, tip[2]])
        self.nu = int(round((U_RANGE[1] - U_RANGE[0]) / CELL)) + 1
        self.nv = int(round((V_RANGE[1] - V_RANGE[0]) / CELL)) + 1
        self.us = U_RANGE[0] + CELL * np.arange(self.nu)
        self.vs = V_RANGE[0] + CELL * np.arange(self.nv)

    def to_chart(self, p: np.ndarray) -> np.ndarray:
        dx = -self.s * (p[..., 0] - self.xc)
        dz = p[..., 2] - self.zc
        return np.stack([RREF * np.arctan2(dx, dz), p[..., 1] - self.y0, np.hypot(dx, dz)], -1)

    def to_model(self, q: np.ndarray) -> np.ndarray:
        theta = q[..., 0] / RREF
        return np.stack([self.xc - self.s * q[..., 2] * np.sin(theta), q[..., 1] + self.y0, self.zc + q[..., 2] * np.cos(theta)], -1)

    def radius_field(self, pos: np.ndarray, idx: np.ndarray, outer: bool) -> np.ndarray:
        q = self.to_chart(sample_surface(pos, idx, 0.7))
        iu = np.round((q[:, 0] - U_RANGE[0]) / CELL).astype(int)
        iv = np.round((q[:, 1] - V_RANGE[0]) / CELL).astype(int)
        ok = (iu >= 0) & (iu < self.nu) & (iv >= 0) & (iv < self.nv)
        grid = np.full((self.nu, self.nv), -np.inf if outer else np.inf)
        (np.maximum if outer else np.minimum).at(grid, (iu[ok], iv[ok]), q[ok, 2])
        grid[~np.isfinite(grid)] = np.nan
        return grid

    def exact_field(self, pos: np.ndarray, idx: np.ndarray) -> np.ndarray:
        """The outermost radius of a surface on every node of the grid, read on its triangles (`radius_field` takes the
        highest of the samples that fall in a cell)."""
        size, at = np.array([self.nu, self.nv]), np.array([U_RANGE[0], V_RANGE[0]])
        t = self.to_chart(pos)[idx]
        t = t[np.ptp(t[:, :, 0], axis=1) < np.pi * RREF]  # not those that the chart cuts at the back
        t[:, :, :2] = (t[:, :, :2] - at) / CELL
        lo, hi = np.maximum(np.ceil(t[:, :, :2].min(1)), 0).astype(int), np.minimum(np.floor(t[:, :, :2].max(1)), size - 1).astype(int)
        span = np.maximum(hi - lo + 1, 0)
        count = span.prod(1)
        tri = np.repeat(np.arange(len(t)), count)
        k = np.arange(len(tri)) - np.repeat(np.cumsum(count) - count, count)
        node = lo[tri] + np.c_[k // span[tri, 1], k % span[tri, 1]]
        a, ab, ac = t[tri, 0], t[tri, 1] - t[tri, 0], t[tri, 2] - t[tri, 0]
        d, area = node - a[:, :2], ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            s, r = (d[:, 0] * ac[:, 1] - d[:, 1] * ac[:, 0]) / area, (ab[:, 0] * d[:, 1] - ab[:, 1] * d[:, 0]) / area
        within = (s >= -1e-9) & (r >= -1e-9) & (s + r <= 1 + 1e-9)
        grid = np.full((self.nu, self.nv), -np.inf)
        np.maximum.at(grid, tuple(node[within].T), (a[:, 2] + s * ab[:, 2] + r * ac[:, 2])[within])
        grid[~np.isfinite(grid)] = np.nan
        return grid


def fill_nan(grid: np.ndarray) -> np.ndarray:
    known = np.argwhere(~np.isnan(grid))
    _, near = cKDTree(known).query(np.argwhere(np.ones_like(grid, bool)))
    return grid[tuple(known[near].T)].reshape(grid.shape)


def membrane_fill(field: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Harmonic continuation of `field` inside `mask` (a soap film spanned on the surrounding values)."""
    nu, nv = field.shape
    index = np.arange(nu * nv).reshape(nu, nv)
    rows, cols = [], []
    degree = np.zeros((nu, nv))
    for du, dv in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        src = (slice(max(0, -du), nu - max(0, du)), slice(max(0, -dv), nv - max(0, dv)))
        dst = (slice(max(0, du), nu - max(0, -du)), slice(max(0, dv), nv - max(0, -dv)))
        rows.append(index[src].ravel())
        cols.append(index[dst].ravel())
        degree[src] += 1
    rows, cols = np.concatenate(rows), np.concatenate(cols)
    lap = sparse.coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(nu * nv, nu * nv)).tocsr() - sparse.diags(degree.ravel())
    unknown = mask.ravel()
    x = field.ravel().copy()
    x[unknown] = spsolve(lap[unknown][:, unknown].tocsc(), -lap[unknown][:, ~unknown] @ x[~unknown])
    return x.reshape(nu, nv)


class Breast:
    """Chart of one breast: base surface, fold, hinge and top curves, window shipped to the app."""

    def __init__(self, side: str, axis: tuple[float, float]):
        ch = self.ch = Chart(side, axis)
        fat = next(n for n in SIDE_MESHES[side] if "fat" in n)
        self.RS = fill_nan(ch.radius_field(*mesh(SKIN), outer=True))
        fat_front = ch.radius_field(*mesh(fat), outer=True)
        self.footprint = binary_fill_holes(~np.isnan(fat_front))
        # base surface: the trunk without the mound (the skin outside the footprint, its harmonic continuation inside)
        base = self._eased(membrane_fill(gaussian_filter(self.RS, 1.5), binary_dilation(self.footprint, iterations=2)))
        base = gaussian_filter(base, 3.0)  # smooth across the fold: no crease in the tissue hanging over it
        # fold: strongest vertical concavity of the skin within 2 cm of the lower limit of the adipose body
        curvature = np.gradient(np.gradient(gaussian_filter(self.RS, 1.5), CELL, axis=1), CELL, axis=1)
        fold = np.full(ch.nu, np.nan)
        top = np.full(ch.nu, np.nan)
        for i in range(ch.nu):
            column = np.nonzero(self.footprint[i])[0]
            if len(column) < 5:
                continue
            top[i] = ch.vs[column.max()]
            window = slice(max(0, column.min() - 8), column.min() + 10)
            j = int(np.argmax(curvature[i, window])) + window.start
            if curvature[i, j] > 0.008:
                fold[i] = ch.vs[j]
        found = np.nonzero(~np.isnan(fold))[0]
        self.fold_range = (float(ch.us[found.min()]), float(ch.us[found.max()]))
        scale = (self.fold_range[1] - self.fold_range[0]) / TAPER_REFERENCE_MM
        self.taper_mm = (round(TAPER_MEDIAL_MM * scale, 3), round(TAPER_MM * scale, 3))  # medial, lateral
        self.reach = (round(self.fold_range[0] - FADE_OUT_MM[0] * scale, 2), round(self.fold_range[1] + FADE_OUT_MM[1] * scale, 2))
        self.fold = gaussian_filter1d(np.interp(np.arange(ch.nu), found, fold[found]), 4.0, mode="nearest")
        has_top = np.nonzero(~np.isnan(top))[0]
        self.top = gaussian_filter1d(np.interp(np.arange(ch.nu), has_top, top[has_top]), 4.0, mode="nearest") + UPPER["aboveMm"]
        self.hinge = self.fold.min() + (self.fold - self.fold.min()) * (1 - HINGE_FLAT)
        # the skin layer of the upper breast: where the skin lies within a few mm of the base, its height over it is
        # smoothed, so the map does not turn the bumps of the skin into creases (it moves a point by its depth). Not at
        # the fold and below it: the pouch hangs over the base there and would take its creases.
        # (the skin radius is the highest sample in each 2 mm cell: lightly smoothed first, or the binning steps return)
        skin = gaussian_filter(self.RS, 1.0)
        height = skin - base
        thin = 1 - smootherstep(np.abs(height) / SKIN_LAYER["thinMm"])
        above = smootherstep((ch.vs[None, :] - self.fold[:, None] - SKIN_LAYER["aboveFoldMm"]) / SKIN_LAYER["fadeMm"])
        base = base + above * thin * (skin - gaussian_filter(height, SKIN_LAYER["sigmaMm"] / CELL) - base)
        # window shipped to the app: every column that can move, every height the pouch can reach
        self.i0 = int(np.floor((self.reach[0] - ROUND["beyondMm"] - U_RANGE[0]) / CELL)) - 6  # room for the widened mound
        self.i1 = int(np.ceil((self.reach[1] + ROUND["beyondMm"] - U_RANGE[0]) / CELL)) + 7
        self.j0, self.j1 = 0, int(round((170.0 - V_RANGE[0]) / CELL)) + 1
        window = base[self.i0:self.i1, self.j0:self.j1]
        self.qmin = float(np.floor(window.min()))
        self.quantised = np.round((window - self.qmin) / B_STEP).astype(np.uint16)
        self.B = self.quantised.astype(np.float64) * B_STEP + self.qmin
        # thickness of the mound at rest (skin over the base), shipped too: the depth growth fades where it is thin
        thickness = np.maximum(gaussian_filter(self.RS, 1.0) - base, 0)[self.i0:self.i1, self.j0:self.j1]
        self.thickness_quantised = np.round(np.minimum(thickness, 65535 * B_STEP) / B_STEP).astype(np.uint16)
        self.T = self.thickness_quantised.astype(np.float64) * B_STEP
        self.u0 = float(ch.us[self.i0])
        self.v0 = float(ch.vs[self.j0])
        self.curves = {key: np.round(getattr(self, key)[self.i0:self.i1], 3) for key in ("fold", "hinge", "top")}
        self._pouches: list[dict] | None = None
        self._before: tuple | None = None

    @cached_property
    def skin(self) -> np.ndarray:
        """Radius of the skin at rest as its mesh has it, for a skin laid on it that goes on into that of the trunk. (RS is
        the highest of the samples in each cell: half a millimetre over the skin, and rough where it turns away from the
        chart, over the collarbone. The map of the breast is made from it, evened.)"""
        return fill_nan(self.ch.exact_field(*curved(*mesh(SKIN), rounds=2)))

    def _eased(self, base: np.ndarray) -> np.ndarray:
        """The base without its turn along the upper limit of the breast (see UPPER)."""
        vs = self.ch.vs
        columns = self.footprint.any(1)
        limit = np.interp(np.arange(len(columns)), np.nonzero(columns)[0], [vs[np.nonzero(c)[0].max()] for c in self.footprint[columns]])
        away = np.abs(vs[None, :] - gaussian_filter1d(limit, 6.0, mode="nearest")[:, None]) / UPPER["withinMm"]
        near = gaussian_filter1d(columns.astype(float), 6.0)[:, None] * (1 - smootherstep((away - 0.4) / 0.6))
        return base + near * np.minimum(gaussian_filter(base, UPPER["sigmaMm"] / CELL) - base, 0)

    def pouch(self, moved) -> dict:
        """The box of the pouch of one state, measured on its skin before it is rounded: middle and half width (`uc`, `w`),
        the level its lower half starts at and its lower contour (`vc`, `low`), the radius of the wall there, its depth at
        every height and how much of the pole is left (`depth`, `left`). `moved`: the map of the state, without the
        rounding (chart points of the breast at rest -> chart points)."""
        ch, us, vs = self.ch, self.ch.us, self.ch.vs
        if self._before is None:
            pos, idx = mesh(SKIN)
            U, V = np.meshgrid(us, vs, indexing="ij")
            self._before = (ch.to_chart(pos), pos, idx, self.base(U.ravel(), V.ravel()).reshape(U.shape))
        chart, pos, idx, wall = self._before
        height = lambda p: gaussian_filter(np.maximum(fill_nan(ch.radius_field(p, idx, outer=True)) - wall, 0), 0.8)  # noqa: E731
        middle = (us > ch.nipple[0] - 25) & (us < ch.nipple[0] + 35)
        rest = gaussian_filter1d(height(pos)[middle].mean(0), 2.0)
        at = self.v0 + np.arange(int((self.B.shape[1] - 1) * CELL / ROUND["stepMm"]) + 1) * ROUND["stepMm"]
        skin = height(ch.to_model(moved(chart)))
        depth = gaussian_filter1d(skin[middle].max(0), 2.0)
        full = int(np.argmax(np.where((vs < 30) & (vs > -210), depth, 0)))
        wide = np.nonzero((skin[:, full] > 0.5 * depth[full]) & (us > 10) & (us < 230))[0]
        low = float(vs[np.nonzero(depth > 0.25 * depth[full])[0][0]])
        left = np.where(vs > -40, np.clip((gaussian_filter1d(skin[middle].mean(0), 2.0) + 1) / (rest + 1), ROUND["leftLeast"], 1), 1.0)
        return {
            "uc": round(float(us[wide[0]] + us[wide[-1]]) / 2, 2), "w": round(float(us[wide[-1]] - us[wide[0]]) / 2 + 3, 2),
            "vc": round(float(vs[full]) + 15, 2), "low": round(low, 2), "wall": round(float(self.base(np.array([ch.nipple[0]]), vs[full:full + 1])[0]), 2),
            "depth": np.round(np.interp(at, vs, np.maximum(depth, 6)), 2), "left": np.round(np.interp(at, vs, gaussian_filter1d(left, 3.0)), 4),
        }

    def pouches(self) -> list[dict]:
        """The box of the pouch in every state (as shipped; the reference breast has none)."""
        if self._pouches is None:
            own = [k for k, state in enumerate(STATES) if "shift" not in state]
            self._pouches = [self.pouch(lambda chart, k=k: deform(self, chart, rounding=False, only=k)[k]) for k in own]
        return self._pouches

    # ---- sampling exactly as the app does (Catmull-Rom, clamped: C1, no slope jump on the grid lines) -----
    def base(self, u: np.ndarray, v: np.ndarray) -> np.ndarray:
        return cubic_2d(self.B, (u - self.u0) / CELL, (v - self.v0) / CELL)

    def curve(self, key: str, u: np.ndarray) -> np.ndarray:
        return cubic_1d(self.curves[key], (u - self.u0) / CELL)

    def thickness(self, u: np.ndarray, v: np.ndarray) -> np.ndarray:
        return cubic_2d(self.T, (u - self.u0) / CELL, (v - self.v0) / CELL)

    def taper(self, u: np.ndarray) -> np.ndarray:
        lo, hi = self.reach
        return smootherstep((u - lo) / self.taper_mm[0]) * smootherstep((hi - u) / self.taper_mm[1])

    def gate(self, u: np.ndarray, v: np.ndarray) -> np.ndarray:
        """1 where the map acts; 0 out of the shipped window and more than GATE.belowHingeMm below the hinge."""
        nu, nv = self.B.shape
        fu, fv = (u - self.u0) / CELL, (v - self.v0) / CELL
        edge = np.minimum(np.minimum(fu, nu - 1 - fu), np.minimum(fv, nv - 1 - fv)) * CELL
        a = v - self.curve("hinge", u)
        return smootherstep(edge / GATE["windowFadeMm"]) * smootherstep((a + GATE["belowHingeMm"]) / GATE["fadeMm"])

    def depth(self, q: np.ndarray) -> np.ndarray:
        return q[:, 2] - self.base(q[:, 0], q[:, 1])


# --------------------------------------------------------------------------------------------------
# 2. ptosis map (mirrored in src/lib/breastMap.ts; the test vectors keep both in step)
# --------------------------------------------------------------------------------------------------
def smoothstep(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def dsmoothstep(t):
    t = np.clip(t, 0, 1)
    return 6 * t * (1 - t)


def smootherstep(t):
    t = np.clip(t, 0, 1)
    return t * t * t * (t * (6 * t - 15) + 10)


def dsmootherstep(t):
    t = np.clip(t, 0, 1)
    return 30 * t * t * (1 - t) * (1 - t)


def catmull_rom_weights(t):
    t2 = t * t
    t3 = t2 * t
    return ((-t3 + 2 * t2 - t) / 2, (3 * t3 - 5 * t2 + 2) / 2, (-3 * t3 + 4 * t2 + t) / 2, (t3 - t2) / 2)


def cubic_1d(values: np.ndarray, f) -> np.ndarray:
    """Catmull-Rom interpolation of evenly spaced values at fractional indices f (clamped, edges repeated)."""
    n = len(values)
    f = np.clip(np.asarray(f, float), 0, n - 1)
    i = np.minimum(np.floor(f).astype(int), n - 2)
    out = 0.0
    for k, w in zip((-1, 0, 1, 2), catmull_rom_weights(f - i)):
        out = out + w * values[np.clip(i + k, 0, n - 1)]
    return out


def cubic_2d(grid: np.ndarray, fu, fv) -> np.ndarray:
    """Bicubic Catmull-Rom interpolation of a grid at fractional indices (clamped, edges repeated); src/lib/breastMap.ts
    sums in the same order."""
    nu, nv = grid.shape
    fu = np.clip(np.asarray(fu, float), 0, nu - 1)
    fv = np.clip(np.asarray(fv, float), 0, nv - 1)
    i = np.minimum(np.floor(fu).astype(int), nu - 2)
    j = np.minimum(np.floor(fv).astype(int), nv - 2)
    wv = catmull_rom_weights(fv - j)
    out = 0.0
    for a, wa in zip((-1, 0, 1, 2), catmull_rom_weights(fu - i)):
        ii = np.clip(i + a, 0, nu - 1)
        row = 0.0
        for b, wb in zip((-1, 0, 1, 2), wv):
            row = row + wb * grid[ii, np.clip(j + b, 0, nv - 1)]
        out = out + wa * row
    return out


def flow_velocity(a, d, s, top):
    """Velocity of the ptosis flow, from the stream function psi = -s L(a) delta(a) P(d / delta(a)).

    delta(a) is the thickness of the shear layer on the wall: thin over the fascia (the breast slides as a whole
    in the retromammary space), thick around and below the fold, where the tissue is tethered and the lower pole
    stretches gradually (a rounded pouch instead of a block). P is the integral of the profile p across depth
    (0 on the wall, 1 beyond the layer), so the descent is -s L p and the rest follows from incompressibility."""
    d_fold, d_up = FLOW["shearFold"], FLOW["shear"]
    lo_s, hi_s = FLOW["shearBlend"]
    # the transitions along a are C2 (smootherstep): their derivatives enter the velocity, which must stay C1, or the
    # flow creases the tissue along the lines where they start and end
    x = (a - lo_s) / (hi_s - lo_s)
    delta = d_fold + (d_up - d_fold) * smootherstep(x)
    ddelta = (d_up - d_fold) * dsmootherstep(x) / (hi_s - lo_s)
    t = np.clip(d / delta, 0, None)
    inside = t < 1
    tc = np.minimum(t, 1)
    profile = tc * tc * (3 - 2 * tc)
    integral = np.where(inside, tc**3 - 0.5 * tc**4, 0.5 + (t - 1))
    lo, hi = FLOW["decel"]
    up = smootherstep((top - a) / FLOW["rise"])
    dup = -dsmootherstep((top - a) / FLOW["rise"]) / FLOW["rise"]
    y = (a - lo) / (hi - lo)
    down = FLOW["lmin"] + (1 - FLOW["lmin"]) * smootherstep(y)
    ddown = (1 - FLOW["lmin"]) * dsmootherstep(y) / (hi - lo)
    drive, ddrive = up * down, dup * down + up * ddown
    return -s * drive * profile, s * (ddrive * delta * integral + drive * ddelta * (integral - t * profile))


def flow_advance(a, d, amp, top, from_mm: float, to_mm: float):
    """Moves (a, d) along the ptosis flow from a descent of from_mm to to_mm (RK4; backwards when to_mm is smaller)."""
    steps = int(np.ceil(abs(to_mm - from_mm) / FLOW["stepMm"]))
    if steps == 0:
        return a, d
    s = (to_mm - from_mm) * amp
    h = 1.0 / steps
    for _ in range(steps):
        k1a, k1d = flow_velocity(a, d, s, top)
        k2a, k2d = flow_velocity(a + 0.5 * h * k1a, d + 0.5 * h * k1d, s, top)
        k3a, k3d = flow_velocity(a + 0.5 * h * k2a, d + 0.5 * h * k2d, s, top)
        k4a, k4d = flow_velocity(a + h * k3a, d + h * k3d, s, top)
        a = a + h * (k1a + 2 * k2a + 2 * k3a + k4a) / 6
        d = np.maximum(d + h * (k1d + 2 * k2d + 2 * k3d + k4d) / 6, 0)
    return a, d


def tilt_velocity(a, d, k):
    """Velocity of the tilt, from psi = -k M(a) Q(d): below the fold (M = 1) a pure shear, the descent q = Q'
    growing with the distance from the wall (no slip on the wall, levelling off at TILT.reach so the tip of the
    pouch stays round); M fades above the fold, where the tissue thins as it is drawn into the pouch."""
    reach = TILT["reach"]
    lo, hi = TILT["fade"]
    x = (a - lo) / (hi - lo)
    m = 1 - smootherstep(x)
    dm = -dsmootherstep(x) / (hi - lo)
    t = np.maximum(d, 0) / reach
    q = reach * t * t / (1 + t * t)
    integral = reach * reach * (t - np.arctan(t))
    return -k * m * q, k * dm * integral


def tilt_advance(a, d, amp, tilt: float):
    """Tilts the pouch: the tissue far from the wall descends `tilt` * TILT.reach more than the wall (RK4)."""
    steps = int(np.ceil(abs(tilt) * TILT["reach"] / TILT["stepMm"]))
    if steps == 0:
        return a, d
    k = tilt * amp
    h = 1.0 / steps
    for _ in range(steps):
        k1a, k1d = tilt_velocity(a, d, k)
        k2a, k2d = tilt_velocity(a + 0.5 * h * k1a, d + 0.5 * h * k1d, k)
        k3a, k3d = tilt_velocity(a + 0.5 * h * k2a, d + 0.5 * h * k2d, k)
        k4a, k4d = tilt_velocity(a + h * k3a, d + h * k3d, k)
        a = a + h * (k1a + 2 * k2a + 2 * k3a + k4a) / 6
        d = np.maximum(d + h * (k1d + 2 * k2d + 2 * k3d + k4d) / 6, 0)
    return a, d


def growth_velocity(breast: Breast, u, a, d, um: float, rates: tuple[float, float, float], hang: float, fade):
    """Velocity of the hypertrophy flow at (u, a, d): the superficial tissue (beyond GROWTH.shear from the wall) moves
    away from the meridian (width) and, below the fold, down (length); depth grows everywhere in the footprint, less
    where the pouch hangs (`hang`: a pendulous breast lies along the abdominal wall instead of standing out). `rates`
    are the logarithms of the width, length and depth factors, so the central tissue grows by exactly those factors."""
    lw, ll, ld = rates
    taper = breast.taper(u)
    superficial = smoothstep(d / GROWTH["shear"]) * taper
    below = smoothstep((GROWTH["blend"] - a) / (2 * GROWTH["blend"]))
    thin = 1 - hang * taper * smoothstep(-a / GROWTH["hangMm"])
    lo, hi, least = GROWTH["upper"]
    low = 1 - (1 - least) * smootherstep((a - lo) / (hi - lo))
    return lw * superficial * (u - um), ll * superficial * below * a, d * (ld * taper * fade * low + np.log(np.maximum(thin, 1e-3)))


def grow(breast: Breast, u, a, d, um: float, growth: dict, fade, backwards: bool = False):
    """Hypertrophy, applied to the flowed breast as a flow of its own (RK4 over unit time): it cannot fold the tissue,
    and the wall (d = 0) keeps its place. `backwards` undoes it."""
    rates = (np.log(growth["width"]), np.log(growth["length"]), np.log(growth["depth"]))
    if not any(rates) and not growth["hang"]:
        return u, a, d
    u, a, d = np.asarray(u, float), np.asarray(a, float), np.asarray(d, float)
    h = (-1.0 if backwards else 1.0) / GROWTH["steps"]
    for _ in range(GROWTH["steps"]):
        k1 = growth_velocity(breast, u, a, d, um, rates, growth["hang"], fade)
        k2 = growth_velocity(breast, u + 0.5 * h * k1[0], a + 0.5 * h * k1[1], d + 0.5 * h * k1[2], um, rates, growth["hang"], fade)
        k3 = growth_velocity(breast, u + 0.5 * h * k2[0], a + 0.5 * h * k2[1], d + 0.5 * h * k2[2], um, rates, growth["hang"], fade)
        k4 = growth_velocity(breast, u + h * k3[0], a + h * k3[1], d + h * k3[2], um, rates, growth["hang"], fade)
        u = u + h * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0]) / 6
        a = a + h * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1]) / 6
        d = np.maximum(d + h * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2]) / 6, 0)
    return u, a, d


def level_off(x, top: float):
    """x for small x, levelling off at `top` (smooth and increasing)."""
    return x / np.cbrt(1 + (x / top) ** 3)


def shears(breast: Breast, pouch: dict, how: dict = ROUND) -> dict:
    """The three shears that round a pouch (Breast.pouch; see the module docstring), in the order they are applied:
    `depth`(u, v) is the factor of the depth, `height`(u, v, d) the new height, `width`(u, v, d) the new place across.
    `how`: how strong each one is (ROUND, that of the shipped states)."""
    lo, hi = breast.reach
    upper, lower = how["from"]
    beyond, over = how["beyondMm"], how["fadeMm"]
    curve = lambda key, v: cubic_1d(pouch[key], (v - breast.v0) / how["stepMm"])  # noqa: E731
    here = lambda v: smootherstep((upper - v) / (upper - lower))  # noqa: E731

    def across(u):
        a = (u - pouch["uc"]) / pouch["w"]
        fade = 1 - smootherstep((np.abs(a) - 1) / how["outside"])
        return a, fade, a * a * fade

    def depth(u, v):  # the front falls towards the sides and the flanks empty with the pole
        side = across(u)[2]
        flank = (1 - breast.taper(u)) * smootherstep((u - lo + beyond) / over) * smootherstep((hi + beyond - u) / over)
        return np.sqrt(1 - how["depth"] * here(v) * side / 2) * curve("left", v) ** flank

    def height(u, v, d):  # the lower contour rises towards the sides
        side = across(u)[2]
        under = np.maximum(pouch["vc"] - v, 0)
        return v + smootherstep(d / how["wallMm"]) * under * smootherstep(under / how["easeMm"]) * (1 - np.sqrt(1 - how["length"] * side / 2))

    def width(u, v, d):  # narrower towards the front and the lower contour, leaning towards the midline
        a, fade, _ = across(u)
        front = level_off((d / curve("depth", v)) ** 2, 1.5)
        under = level_off((np.maximum(pouch["vc"] - v, 0) / (pouch["vc"] - pouch["low"])) ** 2, 1.4)
        cd, cl = how["depth"] * here(v), how["length"]
        narrow = np.sqrt(1 - cd * front / 2 - cl * under / 2 + cd * cl * front * under / 3) * (pouch["wall"] / (pouch["wall"] + d)) ** (how["narrow"] * here(v))
        a = a * (1 - level_off(np.maximum(1 - narrow, 0), how["most"]) * (how["even"] + (1 - how["even"]) * a * a) * fade * smootherstep(d / how["wallMm"]))
        return pouch["uc"] + a * pouch["w"] - how["lean"] * d * d / (d * d + how["leanMm"] ** 2) * fade

    return {"depth": depth, "height": height, "width": width}


def ramp(x, ends: list[float]):
    """1 between the middle two of the four ends, 0 out of the other two (C2), and its slope."""
    a, b, c, d = ends
    up, down = smootherstep((x - a) / (b - a)), 1 - smootherstep((x - c) / (d - c))
    return up * down, dsmootherstep((x - a) / (b - a)) / (b - a) * down - up * dsmootherstep((x - c) / (d - c)) / (d - c)


def slide(breast: Breast, q: np.ndarray, shift: dict) -> np.ndarray:
    """The breast slid over the chest (chart points): one direction times a weight, so the determinant in the chart is
    1 + the derivative of the weight along it. What lies deeper than `deep` stays; the base under the new place carries it."""
    u, v, r = q[:, 0], q[:, 1], q[:, 2]
    d = r - breast.base(u, v)
    gate = breast.gate(u, v)
    (wu, du), (wv, dv) = ramp(u, shift["u"]), ramp(v, shift["v"])
    held, free = shift["deep"]
    way = gate * wu * wv * smootherstep((d - held) / (free - held))
    u2, v2 = u - shift["medialMm"] * way, v + shift["upMm"] * way
    spread = 1 - shift["medialMm"] * du * wv + shift["upMm"] * wu * dv
    thick = 1 + gate * (spread ** shift["slope"] * shift["depth"] - 1)
    moved = np.stack([u2, v2, breast.base(u2, v2) + np.where(d > 0, d * thick, d)], 1)
    return np.where((gate > NOTHING)[:, None], moved, q)


def round_pouch(breast: Breast, pouch: dict, u, v, d, how: dict = ROUND):
    """The tissue of a state, at (u, v) and `d` over the wall, with its pouch (Breast.pouch) made round."""
    shear = shears(breast, pouch, how)
    d = d * shear["depth"](u, v)
    v = shear["height"](u, v, d)
    return shear["width"](u, v, d), v, d


def growth_of(breast: Breast, state: dict) -> dict:
    """The growth of a state on one breast (the contralateral one has its own depth factors, SIDE_DEPTH)."""
    depth = SIDE_DEPTH.get(breast.ch.side, {}).get(state["id"])
    return state["growth"] if depth is None else {**state["growth"], "depth": depth}


def shift_of(breast: Breast, state: dict) -> dict:
    """The slide of the reference breast on one side, with its own depth factor too."""
    depth = SIDE_DEPTH.get(breast.ch.side, {}).get(state["id"])
    return state["shift"] if depth is None else {**state["shift"], "depth": depth}


def deform(breast: Breast, q: np.ndarray, rounding: bool = True, only: int | None = None) -> list[np.ndarray]:
    """Chart points (u, v, r) in every state, in STATES order (each state continues the previous flow, but for the reference
    breast, which only slides). With `only`, just that state is worked out (the others are None): several times faster."""
    if only is not None and "shift" in STATES[only]:
        return [slide(breast, q, shift_of(breast, state)) if k == only else None for k, state in enumerate(STATES)]
    u, v, r = q[:, 0], q[:, 1], q[:, 2]
    d = r - breast.base(u, v)
    amp = breast.taper(u)
    gate = breast.gate(u, v)
    sel = (d > 0) & (gate > NOTHING)
    g = gate[sel][:, None]
    fade = smootherstep(breast.thickness(u[sel], v[sel]) / GROWTH["fadeMm"])  # at the rest position
    hinge = breast.curve("hinge", u[sel])
    top = breast.curve("top", u[sel]) - hinge
    a, dd, amp_s = v[sel] - hinge, d[sel], np.where(amp[sel] > NOTHING, amp[sel], 0.0)
    um = round(float(breast.ch.nipple[0]), 2)  # as shipped (nippleChart)
    out = []
    travelled = 0.0
    for k, state in enumerate(STATES):
        if "shift" in state:
            out.append(slide(breast, q, shift_of(breast, state)) if only is None else None)
            continue
        a, dd = flow_advance(a, dd, amp_s, top, travelled, state["descent"])
        travelled = state["descent"]
        if only is not None and k != only:
            out.append(None)
            if k > only:
                break
            continue
        a2, d2 = tilt_advance(a, dd, amp_s, state["tilt"])
        u2, a2, d2 = grow(breast, u[sel], a2, d2, um, growth_of(breast, state), fade)
        v2 = hinge + a2
        if rounding:
            u2, v2, d2 = round_pouch(breast, breast.pouches()[k], u2, v2, d2)
        moved = q.copy()
        moved[sel, 0] = u2
        moved[sel, 1] = v2
        moved[sel, 2] = breast.base(u2, v2) + d2
        moved[sel] = q[sel] + g * (moved[sel] - q[sel])  # the gate fades the whole displacement (chart coordinates)
        out.append(moved)
    return out


def solve_increasing(function, target, lo, hi, steps: int = 44):
    """x with function(x) = target for increasing functions (bisection, every point on its own)."""
    lo, hi = np.array(lo, float), np.array(hi, float)
    for _ in range(steps):
        mid = (lo + hi) / 2
        low = function(mid) < target
        lo, hi = np.where(low, mid, lo), np.where(low, hi, mid)
    return (lo + hi) / 2


def undo(breast: Breast, k: int, q: np.ndarray) -> np.ndarray:
    """Rest place of chart points of state k: the shears of the round pouch undone one by one and the flows run backwards.
    Good to about 0.01 mm where the gate is open; build_mammaplasty.Inverse finishes it with Newton steps."""
    u2, v2 = q[:, 0], q[:, 1]
    d2 = np.maximum(q[:, 2] - breast.base(u2, v2), 0)
    ones = np.ones(len(q))
    # width (u at the final v and d), height (v at that u), depth: round_pouch gives each from the ones already known
    inner, wide = shears(breast, breast.pouches()[k]), 80.0
    u = solve_increasing(lambda x: inner["width"](x, v2, d2), u2, u2 - wide, u2 + wide)
    v = solve_increasing(lambda x: inner["height"](u, x, d2), v2, v2 - wide, v2 + ones)
    d = d2 / inner["depth"](u, v)
    state = STATES[k]
    growth = growth_of(breast, state)
    um = round(float(breast.ch.nipple[0]), 2)
    rest_u, fade = u, ones
    for _ in range(6):  # the hinge, the fades and the amplitude belong to the rest place
        hinge = breast.curve("hinge", rest_u)
        ru, a, dd = grow(breast, u, v - hinge, d, um, growth, fade, backwards=True)
        amp = breast.taper(ru)
        a, dd = tilt_advance(a, dd, amp, -state["tilt"])
        a, dd = flow_advance(a, dd, amp, breast.curve("top", ru) - hinge, state["descent"], 0.0)
        rest_u, rest_v = ru, a + hinge
        fade = smootherstep(breast.thickness(rest_u, rest_v) / GROWTH["fadeMm"])
    return np.stack([rest_u, rest_v, breast.base(rest_u, rest_v) + dd], 1)


# --------------------------------------------------------------------------------------------------
# 3. measurements
# --------------------------------------------------------------------------------------------------
def polyline_length(points: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


def mound_jacobians(breast: Breast) -> tuple[np.ndarray, list[np.ndarray]]:
    """Rest volume elements (mm^3) of the mound (tissue in front of the wall, under the skin, where the map acts) and
    the Jacobian determinant of the map at each of them in every state, by finite differences."""
    ch = breast.ch
    lo, hi = breast.reach
    step, layers, h = 3.0, 8, 0.05  # a small h: the flanks turn within a millimetre of tissue
    U, V = np.meshgrid(np.arange(lo, hi + step, step), np.arange(breast.fold.min() - 6, breast.top.max() + 6, step), indexing="ij")
    U, V = U.ravel(), V.ravel()
    skin = map_coordinates(breast.RS, [(U - U_RANGE[0]) / CELL, (V - V_RANGE[0]) / CELL], order=1, mode="nearest")
    wall = breast.base(U, V)
    keep = (skin - wall > 0.5) & (breast.taper(U) > 1e-4)
    U, V, skin, wall = U[keep], V[keep], skin[keep], wall[keep]
    t = (np.arange(layers) + 0.5) / layers
    r = wall[:, None] + (skin - wall)[:, None] * t[None, :]
    q = np.stack([np.repeat(U, layers), np.repeat(V, layers), r.ravel()], 1)
    dv = step * step * np.repeat((skin - wall) / layers, layers) * q[:, 2] / RREF
    p = ch.to_model(q)
    offsets = [np.zeros(3), np.array([h, 0, 0]), np.array([0, h, 0]), np.array([0, 0, h])]
    moved = [[ch.to_model(m) for m in deform(breast, ch.to_chart(p + o))] for o in offsets]
    dets = [np.linalg.det(np.stack([(moved[i][k] - moved[0][k]) / h for i in (1, 2, 3)], -1)) for k in range(len(STATES))]
    return dv, dets


def mound_volumes(breast: Breast) -> list[float]:
    """Volume (mL) of the mound at rest and in every state: rest volume elements times the Jacobian determinant."""
    dv, dets = mound_jacobians(breast)
    return [float(dv.sum()) / 1000] + [float((dv * np.abs(det)).sum()) / 1000 for det in dets]


def tune(breast: Breast, rounds: int = 6) -> dict[str, float]:
    """Depth factors that give every state its volume (VOLUMES_ML) on this breast: secant steps in the logarithm."""
    ids = [state["id"] for state in STATES]
    x = np.log([(shift_of(breast, state) if "shift" in state else growth_of(breast, state))["depth"] for state in STATES])
    last = None
    for _ in range(rounds):
        SIDE_DEPTH[breast.ch.side] = {ident: float(value) for ident, value in zip(ids, np.exp(x))}
        breast._pouches = None  # measured with the growth in place
        rest, *volumes = mound_volumes(breast)
        off = np.log(np.array(volumes) / [wanted or rest for wanted in VOLUMES_ML])
        if np.abs(off).max() < 2e-4:
            break
        slope = np.full(len(x), 0.9)
        if last is not None:
            moved = np.abs(x - last[0]) > 1e-4
            slope[moved] = np.clip((off - last[1])[moved] / (x - last[0])[moved], 0.4, 1.6)
        last = (x.copy(), off)
        x = x - off / slope
    return {ident: round(float(value), 3) for ident, value in zip(ids, np.exp(x))}


def berrocal(grams: float) -> str:
    """Hypertrophy grade by the weight a reduction removes from one breast (Berrocal Revueltas)."""
    return "grau I" if grams <= 500 else "grau II" if grams <= 800 else "grau III" if grams < 1000 else "grau IV"


ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")


class Chest:
    """The ribs of one side with their cartilages, to tell the level of a point of the breast as at the bedside."""

    def __init__(self, side: str):
        word = "left" if side == "op" else "right"
        named = lambda m: m["structure"] in ("chest-wall", "costal-cartilages") and m["sourceName"].lower()  # noqa: E731
        self.ribs = [[mesh(m["name"]) for m in MANIFEST["meshes"] if named(m) and named(m).startswith(f"{word} {ordinal} ")] for ordinal in ORDINALS]
        assert all(self.ribs), f"costelas do lado {side}: {[len(rib) for rib in self.ribs]}"

    def level(self, point: np.ndarray) -> str | None:
        """The rib, or the space under it, at the height of the point on the front of the chest, as far from the midline as it
        is; None below the last rib met there."""
        below = None
        for n, rib in reversed(list(enumerate(self.ribs, 1))):
            cuts = np.vstack([slice_segments(v, f, 0, float(point[0])).reshape(-1, 3) for v, f in rib])
            cuts = cuts[cuts[:, 2] > 0]
            if not len(cuts):
                continue
            front = cuts[cuts[:, 2] > cuts[:, 2].max() - 12.0]  # (a rib that turns back at that place is met twice)
            low, high = front[:, 1].min(), front[:, 1].max()
            if low <= point[1] <= high:
                return f"{n}ª costela"
            if point[1] < low:
                return below and f"{n}º espaço intercostal"
            below = n
        return None


def measure(breast: Breast, notch_model: np.ndarray, midline_x: float) -> dict:
    """Clinical measurements at rest and in every state, taken on the skin as a tape would."""
    ch = breast.ch
    un = ch.nipple[0]
    fold_v = float(np.interp(un, ch.us, breast.fold))
    skin_r = lambda u, v: map_coordinates(breast.RS, [(u - U_RANGE[0]) / CELL, (v - V_RANGE[0]) / CELL], order=1, mode="nearest")
    # material lines on the rest skin: notch -> nipple, nipple -> fold along the meridian
    notch = ch.to_chart(notch_model[None])[0]
    t = np.linspace(0, 1, 160)
    upper = np.stack([notch[0] + (un - notch[0]) * t, notch[1] + (0 - notch[1]) * t], 1)
    upper = np.c_[upper, skin_r(upper[:, 0], upper[:, 1])]
    upper[-1] = ch.nipple
    lower_v = np.linspace(0, fold_v, 80)
    lower = np.c_[np.full(80, un), lower_v, skin_r(np.full(80, un), lower_v)]
    lower[0] = ch.nipple
    skin = ch.to_chart(mesh(SKIN)[0])
    mound = (breast.depth(skin) > 3) & (breast.taper(skin[:, 0]) > 0.5) & (skin[:, 1] > fold_v - 4) & (skin[:, 1] < 130)
    probes = np.vstack([ch.nipple[None], upper, lower, skin[mound]])
    result, chest = {}, Chest(ch.side)
    for key, moved in zip(["rest"] + [s["id"] for s in STATES], [probes] + deform(breast, probes)):
        nipple, up, low, cloud = moved[0], moved[1:161], moved[161:241], moved[241:]
        nipple_model = ch.to_model(nipple[None])[0]
        lowest = float(cloud[:, 1].min())
        # the fold holds the breast in every state: only that of the reference breast lies elsewhere
        fold = float(low[-1, 1]) if any("shift" in state for state in STATES if state["id"] == key) else fold_v
        result[key] = {
            "nippleToFoldMm": round(float(nipple[1] - fold), 1),
            "lowestContourToFoldMm": round(lowest - fold, 1),
            "nippleAboveLowestContourMm": round(float(nipple[1] - lowest), 1),
            "notchToNippleMm": round(polyline_length(ch.to_model(up)), 0),
            "nippleToFoldSkinMm": round(polyline_length(ch.to_model(low)), 0),
            "nippleToMidlineMm": round(abs(float(nipple_model[0] - midline_x)), 0),
            "projectionMm": round(float(breast.depth(nipple[None])[0]), 0),
            "nipple": [round(float(c) * MM, 4) for c in nipple_model],
            "nippleLevel": chest.level(nipple_model),
            "foldLevel": chest.level(ch.to_model(np.array([[low[-1, 0], fold, low[-1, 2]]]))[0]),
        }
    dv, dets = mound_jacobians(breast)
    volumes = [float(dv.sum()) / 1000] + [float((dv * np.abs(det)).sum()) / 1000 for det in dets]
    for k, (entry, volume) in enumerate(zip(result.values(), volumes)):
        n, low = entry["nippleToFoldMm"], entry["nippleAboveLowestContourMm"]
        entry["regnault"] = "sem ptose" if n > 10 else "grau I" if n >= -10 else "grau III" if low <= 20 else "grau II"
        entry["volumeMl"] = round(volume)
        entry["volumeGainPct"] = round((volume / volumes[0] - 1) * 100)
        if k:
            entry["minJacobian"] = round(float(dets[k - 1].min()), 3)
        if k and "shift" not in STATES[k - 1]:
            # what a reduction to the breast this state aims at would remove, and the hypertrophy grade that makes
            state = STATES[k - 1]
            target = state.get("resultMl", RESULT_ML)
            grams = max(volume - target, 0.0) * DENSITY
            entry["reductionToMl"] = target
            entry["reductionG"] = int(round(grams, -1))
            entry["berrocal"] = berrocal(grams)
    return result


# --------------------------------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------------------------------
def nac_of(breast: Breast) -> na.Complex:
    """The nipple-areola complex on the skin of every state."""
    ch = breast.ch
    return na.complex_on(*mesh(SKIN), ch.side, (ch.xc, ch.zc), lambda points: [ch.to_model(q) for q in deform(breast, ch.to_chart(points))])


def nac_vectors(side: str, nac: na.Complex, count: int = 40) -> dict:
    """Points of the nipple and of the plate of the areola, at rest and in every state (model units)."""
    gen = np.random.default_rng(11)
    out = {}
    for tissue, name in NAC_MESHES[side].items():
        rest = mesh(name)[0]
        rest = rest[gen.choice(len(rest), min(count, len(rest)), replace=False)]
        out[tissue] = {"rest": np.round(rest * MM, 6).tolist(), "states": [np.round(nac.carry(rest, tissue, k) * MM, 6).tolist() for k in range(1, len(nac.frames))]}
    return out


def ducts_in(breast: Breast, nac: na.Complex, points: np.ndarray, k: int) -> np.ndarray:
    """Points of the ducts of a side (mm, at rest) in state k (1 = the first): with the breast, near the nipple with it."""
    ch = breast.ch
    return nac.gather(points, ch.to_model(deform(breast, ch.to_chart(points), only=k - 1)[k - 1]), k)


def duct_vectors(breast: Breast, nac: na.Complex, count: int = 60) -> dict:
    """Points of the ducts about the nipple, at rest and in every state (model units)."""
    rest = np.vstack([mesh(n)[0] for n in DUCTS[breast.ch.side]])
    rest = rest[np.linalg.norm(nac.frames[0].local(rest), axis=1) < 1.2 * na.GATHERED[1]]
    rest = rest[np.random.default_rng(13).choice(len(rest), count, replace=False)]
    return {"rest": np.round(rest * MM, 6).tolist(), "states": [np.round(ducts_in(breast, nac, rest, k) * MM, 6).tolist() for k in range(1, len(nac.frames))]}


def test_vectors(breast: Breast, count: int = 150) -> dict:
    """Rest points and their deformed positions (model units): the app's implementation must match."""
    ch = breast.ch
    pts = np.vstack([mesh(n)[0] for n in SIDE_MESHES[ch.side]] + [mesh(SKIN)[0]])
    q = ch.to_chart(pts)
    moving = np.nonzero((breast.depth(q) > 0.5) & (breast.taper(q[:, 0]) > 0.02))[0]
    pick = np.random.default_rng(7).choice(moving, count, replace=False)
    # the slide of the reference breast also moves the skin round the mound and what lies a little behind the base
    held = min(state["shift"]["deep"][0] for state in STATES if "shift" in state)
    round_it = np.nonzero((breast.depth(q) > held - 2) & (breast.depth(q) <= 0.5) & (breast.gate(q[:, 0], q[:, 1]) > 0))[0]
    rest = pts[np.r_[pick, np.random.default_rng(8).choice(round_it, count // 3, replace=False)]]
    states = [ch.to_model(m) for m in deform(breast, ch.to_chart(rest))]
    return {"rest": np.round(rest * MM, 6).tolist(), "states": [np.round(s * MM, 6).tolist() for s in states]}


def main() -> None:
    axis = trunk_axis()
    if "--tune" in sys.argv:
        for side in ("op", "contra"):
            print(side, tune(Breast(side, axis)))
        return
    midline = axis[0]
    notch = layer_landmark("esterno.incisura-jugular")
    # the notch on the skin: the outermost skin point in front of the bony notch
    skin = mesh(SKIN)[0]
    near = skin[(np.abs(skin[:, 0] - notch[0]) < 6) & (np.abs(skin[:, 1] - notch[1]) < 6) & (skin[:, 2] > notch[2])]
    notch_skin = near[np.argmin(np.linalg.norm(near - notch, axis=1))] if len(near) else notch
    sides, measurements, blobs, vectors = {}, {}, [], {}
    offset = 0
    breasts = {}
    for side in ("op", "contra"):
        breast = breasts[side] = Breast(side, axis)
        ch = breast.ch
        data = breast.quantised.astype("<u2").tobytes()
        thickness = breast.thickness_quantised.astype("<u2").tobytes()
        sides[side] = {
            "s": ch.s, "xc": ch.xc, "zc": ch.zc, "y0": ch.y0,
            "u0": breast.u0, "v0": breast.v0, "nu": int(breast.B.shape[0]), "nv": int(breast.B.shape[1]),
            "byteOffset": offset, "qmin": breast.qmin, "qstep": B_STEP, "thicknessOffset": offset + len(data),
            "foldRange": [round(v, 2) for v in breast.fold_range], "reach": list(breast.reach),
            "fold": breast.curves["fold"].tolist(), "hinge": breast.curves["hinge"].tolist(), "top": breast.curves["top"].tolist(),
            "nippleChart": [round(float(c), 2) for c in ch.nipple],
            "taperMedialMm": breast.taper_mm[0], "taperMm": breast.taper_mm[1],
            "depth": SIDE_DEPTH.get(side, {}),
            "pouches": [{key: value.tolist() if isinstance(value, np.ndarray) else value for key, value in pouch.items()} for pouch in breast.pouches()],
            "meshes": SIDE_MESHES[side],
        }
        blobs += [data, thickness]
        offset += len(data) + len(thickness)
        nac_data, heights, nac = na.shipped(nac_of(breast))
        sides[side]["nac"] = {**nac_data, "byteOffset": offset, "meshes": NAC_MESHES[side], "ducts": DUCTS[side], "gathered": na.GATHERED}
        blobs.append(heights)
        offset += len(heights)
        measurements[side] = measure(breast, notch_skin, midline)
        vectors[side] = {**test_vectors(breast), "nac": nac_vectors(side, nac), "ducts": duct_vectors(breast, nac)}
        m = measurements[side]
        print(f"[{side}] fold columns {breast.fold_range}, nipple chart {np.round(ch.nipple, 1)}")
        for key, entry in m.items():
            extra = f" · redução a {entry['reductionToMl']} mL ≈ {entry['reductionG']} g, Berrocal {entry['berrocal']}" if "berrocal" in entry else ""
            extra += f" · jacobiano mín {entry['minJacobian']:.2f}" if key != "rest" else ""
            print(f"   {key:8s} mamilo {entry['nippleToFoldMm']:+6.1f} mm do sulco · contorno {entry['lowestContourToFoldMm']:+6.1f} · fúrcula–mamilo {entry['notchToNippleMm']:.0f} · mamilo–sulco {entry['nippleToFoldSkinMm']:.0f} · projeção {entry['projectionMm']:.0f} · {entry['volumeMl']} mL ({entry['volumeGainPct']:+d}%) · {entry['regnault']}{extra}")
            if entry.get("minJacobian", 1.0) < FOLD_LIMIT:
                raise SystemExit(f"[{side}] {key}: the map folds the tissue (Jacobian {entry['minJacobian']} < {FOLD_LIMIT})")
            wanted = m["rest"]["volumeMl"] if key == "rest" else VOLUMES_ML[list(m).index(key) - 1] or m["rest"]["volumeMl"]
            if abs(entry["volumeMl"] / wanted - 1) > 0.01:
                raise SystemExit(f"[{side}] {key}: {entry['volumeMl']} mL instead of {wanted:.0f} mL (run with --tune)")
    OUT_BIN.write_bytes(b"".join(blobs))
    model = {
        "version": 3,
        "unitsPerMm": MM,
        "rref": RREF, "cell": CELL, "taperMm": TAPER_MM, "taperMedialMm": TAPER_MEDIAL_MM, "taperReferenceMm": TAPER_REFERENCE_MM, "interpolation": "catmull-rom", "gate": GATE,
        "bin": "models/hybrid/breast-chart.bin", "byteLength": offset,
        "flow": FLOW, "tilt": TILT, "growth": GROWTH, "round": ROUND,
        "skin": SKIN,
        "states": STATES,
        "sides": sides,
        "measurements": measurements,
    }
    OUT_JSON.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")) + "\n")
    OUT_VECTORS.write_text(json.dumps(vectors, separators=(",", ":")) + "\n")
    print(f"wrote {OUT_JSON.relative_to(ROOT)} ({OUT_JSON.stat().st_size / 1e3:.0f} kB), {OUT_BIN.relative_to(ROOT)} ({offset / 1e3:.0f} kB) and {OUT_VECTORS.relative_to(ROOT)}")
    if "--figures" in sys.argv:
        figures(breasts, Path(sys.argv[sys.argv.index("--figures") + 1]))


def figures(breasts: dict[str, Breast], out: Path) -> None:
    """Meridian profiles of every state (review aid; needs matplotlib)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    out.mkdir(parents=True, exist_ok=True)
    colors = {"skin": "#c08060", "fat": "#d4a800", "gland": "#e0508a", "duct": "#e0508a", "nipple": "#7a3a2a", "areola": "#7a3a2a", "ligament": "#aaaaaa"}
    tissue = {m["name"]: m["tissue"] for m in MANIFEST["meshes"]}
    for side, breast in breasts.items():
        ch = breast.ch
        theta = ch.nipple[0] / RREF
        normal = np.array([ch.s * np.cos(theta), 0, np.sin(theta)])
        origin = np.array([ch.xc, 0, ch.zc])
        fig, axes = plt.subplots(1, len(STATES) + 1, figsize=(7 * (len(STATES) + 1), 9))
        nac = nac_of(breast)
        loaded = [(n, *mesh(n)) for n in [SKIN] + SIDE_MESHES[side] + list(NAC_MESHES[side].values()) if tissue[n] != "ligament"]
        for k, ax in enumerate(axes):
            for name, pos, idx in loaded:
                q = ch.to_chart(pos)
                moved = nac.carry(pos, tissue[name], k) if tissue[name] in NAC_TISSUES else ch.to_model(deform(breast, q)[k - 1]) if k else pos
                dist = (moved - origin) @ normal
                tri = dist[idx]
                crossing = (tri > 0).any(1) & ~(tri > 0).all(1)
                segments = []
                for f in np.nonzero(crossing)[0]:
                    pts = []
                    for i, j in ((0, 1), (1, 2), (2, 0)):
                        da, db = tri[f, i], tri[f, j]
                        if (da > 0) != (db > 0):
                            pts.append(moved[idx[f, i]] + (moved[idx[f, j]] - moved[idx[f, i]]) * da / (da - db))
                    if len(pts) == 2:
                        segments.append(pts)
                if segments:
                    qs = ch.to_chart(np.array(segments).reshape(-1, 3)).reshape(-1, 2, 3)
                    keep = np.abs(qs[:, :, 0] - ch.nipple[0]).max(1) < 20
                    ax.add_collection(LineCollection(qs[keep][:, :, [2, 1]], colors=colors[tissue[name]], linewidths=1.0))
            vs = np.linspace(-200, 150, 200)
            ax.plot(breast.base(np.full(200, ch.nipple[0]), vs), vs, "g--", lw=0.8)
            ax.axhline(float(np.interp(ch.nipple[0], ch.us, breast.fold)), color="b", lw=0.5)
            ax.set_xlim(95, 250)
            ax.set_ylim(-190, 150)
            ax.set_aspect("equal")
            ax.grid(alpha=0.3)
            ax.set_title("repouso" if k == 0 else STATES[k - 1]["label"])
        fig.savefig(out / f"breast-profile-{side}.png", dpi=60, bbox_inches="tight")
        plt.close(fig)


if __name__ == "__main__":
    main()
