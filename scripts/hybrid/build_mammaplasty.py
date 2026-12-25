#!/usr/bin/env python3
"""Reduction mammaplasty on the model: marking, pedicle and resection of every technique on the breasts it is
meant for (docs/plano-mamoplastia.md, fases 2 e 3; docs/plano-mamoplastia-g3-g4.md;
docs/plano-mamoplastia-tecnicas.md).

Everything is designed on a standing ptotic breast, as in the consulting room, and shipped in rest
coordinates: the breast map of the app (src/lib/breastMap.ts) carries markings and pieces to the standing
breast together with skin, gland and vessels. Five cases (CASES), one per breast state: ptosis grades I, II
and III with the dimensions accepted in review, and the hypertrophies G3 and G4, where a reduction aims at
a smaller breast: the pedicle is thinned and the tissue under the skin flaps is taken (`design_for`, by
bisection on the measured volumes). A technique (TECHNIQUES) is a skin pattern, a pedicle and a resection;
each case lists the techniques that suit its degree of ptosis.

1. Marking. Lines are drawn on the unrolled standing skin (pilot_mammaplasty.Standing) with true lengths.
   Point A, the new position of the nipple, is the projection of the inframammary fold on the breast
   meridian, and never less than MIN_RISE above the nipple (ptosis grade I, where the nipple is already at
   the height of the fold). Patterns: inverted T without keyhole (Pitanguy, free nipple graft), keyhole
   (Wise), vertical with dome, periareolar ring. The opening for the areola (keyhole, dome) is DOME_ARC long.
2. Pieces. A pedicle or a resection is the tissue behind a region of the breast seen from the front,
   from the skin straight back towards the chest (the way the textbooks draw them): to the chest wall,
   to the skin of the underside where the breast hangs below the fold, or to a flap thickness. Under the
   medial and lateral skin flaps of the inverted T the wedges are taken below the flap thickness, and the
   inferior pedicle is the tissue round the horizontal septum, from its root on the wall and the fold to the
   areola, with the skin of the underside. The breast is sampled on a grid inside its skin: the pieces are sets
   of those samples (what comes out leaves the pedicle), counted there and drawn as one closed, smooth surface
   (solid.py), pulled back to rest by inverting the breast map (Newton); volume times density is the weight. A pedicle is drawn whole: beyond its de-epithelialised part,
   its stalk runs to where its source arteries (PEDICLE_SOURCES) come through the chest wall.
3. What each pedicle keeps. The schematic vessels and nerves of build_breast_anatomy.py are followed
   from their origin to the nipple: a branch that crosses a resection is cut by that technique.

Every dimension (areola, limbs, angles, pedicle bases, flap thickness, tissue left on the fascia) is a
proposal written at the top of this file, to be confirmed by the specialist.

Outputs (per case; ptosis II without suffix, the others with -g3, -g4):
  src/data/mammaplasty<-case>.json             structures, marking centre lines, points, measurements, design
  public/models/hybrid/mammaplasty<-case>.bin  piece meshes (rest positions int16, indices uint16)

Usage: node scripts/hybrid/decode_model.mjs && python3 scripts/hybrid/build_breast_anatomy.py && \\
       python3 scripts/hybrid/build_mammaplasty.py [--figures DIR]
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import shapely
import trimesh
from scipy.ndimage import gaussian_filter, gaussian_filter1d, grey_dilation, grey_erosion, map_coordinates
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiPoint, Point, Polygon, box
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).parent))
import build_breast as bb  # noqa: E402
import build_habitus as bh  # noqa: E402
import nipple_areola as na  # noqa: E402
import solid  # noqa: E402
from pilot_mammaplasty import Standing, bezier  # noqa: E402
from surface import Surface  # noqa: E402

OUT_JSON = bb.ROOT / "src/data/mammaplasty{suffix}.json"
OUT_BIN = bb.ROOT / "public/models/hybrid/mammaplasty{suffix}.bin"
ANATOMY_JSON = bb.ROOT / "src/data/breastAnatomy.json"
SOURCE = "Plano cirúrgico (este projeto)"
LICENSE = "Gerado neste projeto sobre as malhas do modelo (CC BY-SA 4.0, como a obra derivada)"
MM = bb.MM
RREF, CELL = bb.RREF, bb.CELL

STATE = "ptose-2"  # the breast of the first case (the one the review accepted)
DENSITY = bb.DENSITY  # g/mL, fatty breast tissue

# Proposed dimensions (mm, degrees)
AREOLA_D = 42.0  # new areola
LIMB = 50.0  # vertical limb, from the edge of the areola
T_ANGLE = 120.0  # angle between the limbs of the inverted T patterns
RIM = 10.0  # dermoglandular rim kept around the areola on a pedicle
INFERIOR_BASE = 80.0  # base of the inferior pedicle on the fold
SUPERIOR_THICKNESS = 25.0  # dermoglandular thickness of the superior pedicle
UNDERSIDE_LAYER = 10.0  # ... whose tip leaves this much tissue on the skin of the underside, which comes out ...
UNDERSIDE_SHARE = 0.4  # ... but never more than this share of what is there
SUPEROMEDIAL_BASE = 80.0  # base of the superomedial pedicle along the pattern
FOLD_MARGIN = 15.0  # the fold incision stops this far from each end of the fold
LEFT_ON_FASCIA = 5.0  # tissue left on the pectoral fascia under a resection
FLAP_THICKNESS = 15.0  # medial and lateral skin flaps of the inverted T; also how deep an incision of the pattern cuts
ROOT_HEIGHT = 55.0  # the inferior pedicle stays on the wall this far above the fold (up to the fifth rib, origin of the septum)
ROOT_TOP_WIDTH = 46.0  # width of that root at its upper end (INFERIOR_BASE at the fold)
ROOT_SLOPE = 2.0  # mm the front face of that root goes back to the wall per mm up to its upper end
# The opening for the new areola, the keyhole of Wise's pattern and the dome of the vertical one, is DOME_ARC long: 14 cm,
# the lower end of the 14-16 cm usual for an areola of 4-5 cm (the areolotome's 42 mm is 13.2 cm round). Its top is the
# upper border of the new areola, AREOLA_D / 2 above point A.
DOME_ARC = 140.0
KEYHOLE_R = DOME_ARC / (2 * np.pi * (360.0 - T_ANGLE) / 360.0)  # 33.4 mm: the keyhole is this circle less the T_ANGLE between the limbs
DOME_RISE = 21.0  # top of the dome above the new nipple (upper edge of the new areola)
DOME_BASE = 28.0  # the dome ends this far below the new nipple ...
DOME_HALF = 40.0  # ... with this half-width at its base: both scaled on each breast for a dome DOME_ARC long (vertical)
VERTICAL_HALF = 48.0  # widest half-width of the vertical pattern
VERTICAL_STOP = 30.0  # the vertical pattern ends this far above the fold (skin length)
LIMB_MARGIN = 20.0  # ... and its limbs come no closer to it: the fold climbs towards the sternum, and the medial limb is less wide
# Where the blood of each pedicle comes in: the arteries of the schematic layer that it is built on (those the technique
# does not cut, Planner.build). The pedicle is drawn from where they come through the chest wall to the areola (its
# stalk, round their courses: SUPPLY_CORRIDOR each side,
# full thickness on the wall, under STALK_COVER of fat, widening towards the pedicle), not only under its
# de-epithelialised skin
PEDICLE_SOURCES = {
    "superior": ["lit_ita_perforator_2", "lit_ita_perforator_3"],
    "superomedial": ["lit_ita_perforator_2", "lit_ita_perforator_3", "lit_ita_perforator_4"],
    # the root of the inferior pedicle on the wall (ROOT_HEIGHT above the fold) already takes in the 5th and 6th perforators
    "inferior": ["lit_intercostal_perforator_5", "lit_intercostal_perforator_6"],
    # the central pedicle is fed from all sides: medial, lateral and from behind
    "central": ["lit_ita_perforator_2", "lit_ita_perforator_3", "lit_ita_perforator_4", "lit_lateral_mammary_1", "lit_intercostal_perforator_4", "lit_intercostal_perforator_5"],
}
STALK_COVER = 5.0
BASE_CLOSED = 18.0  # mm: gaps up to twice as wide between the corridors of a stalk, and between them and the pedicle, are in it
STALK_THINNEST = 9.0  # ... and no part of it is narrower than twice this
SPUR, SPUR_LENGTH = 18.0, 6.0  # mm: what is thinner than this is no part of it further than this from the rest of it
STALK_JOINT = 28.0  # mm: the stalk widens up to this (or half the de-epithelialised part) each side where it joins it

MIN_RISE = 20.0  # mm of skin: point A (the new nipple) is never less than this above the nipple (ptosis grade I)
RING_BELOW = 10.0  # periareolar ring: mm of skin taken below the areolotome's circle
RING_SIDE = 12.0  # ... and on each side of it (its top is the upper border of the new areola, AREOLA_D / 2 above A)
CENTRAL_THICKNESS = 20.0  # dermoglandular layer that carries the areola over the wedge of a periareolar reduction
WEDGE_START = -25.0  # the wedge of the periareolar reduction starts this far below the nipple, seen from the front (negative: above it, behind the areola)
WEDGE_TOP_HALF = 20.0  # half-width of that wedge at its top
WEDGE_BASE_HALF = 50.0  # ... and at the lowest contour of the breast
KEEL_BASE = -160.0  # the sides of Pitanguy's keel run from its apex to B and C at this height (mm about the nipple at rest)

# The cases: the breast (state of build_breast.py) that is marked and operated. `resultMl`: the breast a reduction aims at
# (None: the dimensions above, as accepted); `areolaNowMm`: the areola of the case on the standing skin, stretched by the
# hypertrophy: the one painted on that breast (nipple_areola.py; the areolotome is AREOLA_D); `foldMarginMm`: how far from
# each end of the fold its incision stops; `techniques`: the techniques shown on this breast, those its degree of ptosis calls for (ptosis I: periareolar and
# vertical; II: vertical and inverted T; III and beyond: inverted T, and the free nipple graft for gigantomastia).
CASES = {
    "ptose-1": {"suffix": "-p1", "areolaNowMm": na.AREOLA_MM["ptose-1"], "foldMarginMm": FOLD_MARGIN, "resultMl": None, "techniques": ["periareolar", "lejour"]},
    "ptose-2": {"suffix": "", "areolaNowMm": na.AREOLA_MM["ptose-2"], "foldMarginMm": FOLD_MARGIN, "resultMl": None, "techniques": ["pitanguy", "wise", "vertical", "lejour"]},
    "ptose-3": {"suffix": "-p3", "areolaNowMm": na.AREOLA_MM["ptose-3"], "foldMarginMm": FOLD_MARGIN, "resultMl": None, "techniques": ["pitanguy", "wise", "vertical", "orlando"]},
    "g3": {"suffix": "-g3", "areolaNowMm": na.AREOLA_MM["g3"], "foldMarginMm": 5.0, "resultMl": float(next(s["resultMl"] for s in bb.STATES if s["id"] == "g3")), "techniques": ["pitanguy", "wise", "vertical", "orlando"]},
    "g4": {"suffix": "-g4", "areolaNowMm": na.AREOLA_MM["g4"], "foldMarginMm": 5.0, "resultMl": float(next(s["resultMl"] for s in bb.STATES if s["id"] == "g4")), "techniques": ["pitanguy", "wise", "vertical", "orlando", "thorek"]},
}
# A technique: skin pattern (`skin`: t = inverted T without keyhole, keyhole = Wise, dome = vertical, ring = periareolar),
# pedicle and resection. The words go into labels: "Pedículo <pedicle>", "Ressecção <resection>".
TECHNIQUES = {
    "periareolar": {"label": "Periareolar de Benelli (round block)", "short": "Periareolar", "pattern": "anel periareolar excêntrico", "pedicle": "central", "resection": "em cunha central inferior", "marking": "Marcação periareolar (anel)", "skin": "ring"},
    "lejour": {"label": "Lejour (vertical com pedículo superior)", "short": "Lejour", "pattern": "padrão vertical com cúpula", "pedicle": "superior", "resection": "central inferior", "marking": "Marcação vertical (cúpula)", "skin": "dome"},
    "vertical": {"label": "Vertical com pedículo superomedial", "short": "Vertical", "pattern": "padrão vertical com cúpula", "pedicle": "superomedial", "resection": "inferior e lateral", "marking": "Marcação vertical (cúpula)", "skin": "dome"},
    "pitanguy": {"label": "Pitanguy", "short": "Pitanguy", "pattern": "T invertido, marcação pelos pontos A–B–C–D–E", "pedicle": "superior", "resection": "em quilha", "marking": "Marcação de Pitanguy (T invertido)", "skin": "t"},
    "wise": {"label": "Wise com pedículo inferior", "short": "Wise", "pattern": "padrão de Wise (fechadura)", "pedicle": "inferior", "resection": "em ferradura", "marking": "Marcação de Wise (fechadura)", "skin": "keyhole"},
    "orlando": {"label": "Wise com pedículo superomedial", "short": "Wise superomedial", "pattern": "padrão de Wise (fechadura)", "pedicle": "superomedial", "resection": "inferior e lateral", "marking": "Marcação de Wise (fechadura)", "skin": "keyhole"},
    "thorek": {"label": "Thorek (enxerto livre do complexo areolopapilar)", "short": "Thorek", "pattern": "T invertido, sem abertura para a aréola", "pedicle": "", "resection": "do polo inferior (amputação)", "marking": "Marcação em T invertido (enxerto livre)", "skin": "t"},
}
# the pedicle's share of the result in the case of ptosis II (what a thinned pedicle of the large cases aims at)
PEDICLE_SHARE = {"vertical": 0.32, "orlando": 0.32}
MIN_PEDICLE_DEPTH = 20.0  # mm of tissue a thinned pedicle keeps under its skin (de-epithelialised dermis included)
SEPTUM_MARGIN = 12.0  # mm of tissue the inferior pedicle keeps in front of the vessels of its septum (all it keeps when thinned)
MIN_FLAP = 12.0  # mm: the thinnest skin flap left over the tissue that is taken round the pattern (large breasts)
THICKEST_WEDGE_FLAP = 60.0  # mm: ... and the thickest over the wedges of the inverted T, where thinner ones would leave too small a breast
UPPER_FLAP_EXTRA = 10.0  # mm: above point A the flap is this much thicker (the upper pole keeps its fullness)
# The vessels and nerves each pedicle is built on (what it keeps in ptosis II): the tissue round their course is not
# taken when the flaps are thinned, as the base of a pedicle is not undermined in surgery
PEDICLE_SUPPLY = {
    "pitanguy": ["lit_ita_perforator_2", "lit_ita_perforator_3", "lit_acb_3"],
    "wise": ["lit_intercostal_perforator_4", "lit_intercostal_perforator_5", "lit_intercostal_perforator_6", "lit_thoracoacromial_branch", "lit_lcb4_deep"],
    "vertical": ["lit_ita_perforator_2", "lit_ita_perforator_3", "lit_ita_perforator_4", "lit_acb_3", "lit_acb_4"],
    "orlando": ["lit_ita_perforator_2", "lit_ita_perforator_3", "lit_ita_perforator_4", "lit_acb_3", "lit_acb_4"],
    "lejour": ["lit_ita_perforator_2", "lit_ita_perforator_3", "lit_acb_3"],
    "periareolar": [],
    "thorek": [],
}
SUPPLY_CORRIDOR = 12.0  # mm on each side of those courses, seen from the front
SUPPLY_DEPTH = 8.0  # mm of tissue kept behind those courses when a pedicle is thinned
SUPPLY_SLOPE = 1.5  # mm that layer rises per mm beside them
LAYERS = np.array([0.0, 4.0, 8.0, 12.0, 16.0, 20.0, 25.0, 30.0, 40.0, 50.0, 60.0, 75.0])  # mm under the skin (Front.below)
VOLUME_TOLERANCE = 0.1  # of the result aimed at: nearer than that the flaps are left as the technique has them
STRIP = 24.0  # mm: narrower strips of the breast are not taken when the flaps are thinned
# The pieces as solids (Piece.solid)
SAMPLE = 2.0  # mm between the samples of the breast
OUTLINE_REACH = 14.0  # mm: past the columns that stop short of its outline, a piece goes on to the skin
THINNEST = 5.0  # mm: thinner sheets are not in a resection (the blade does not cut them) ...
THINNEST_LARGE = 12.0  # ... nor thinner tongues in that of a large breast
THINNEST_PEDICLE = 9.0  # ... nor thinner spurs in a pedicle
LEAST_ML = 4.0  # crumbs of a piece smaller than this are not drawn
SLIT = 8.0  # mm: narrower slits between the parts of a piece are closed
PIECE_LEVEL = 0.56  # the surface of a piece lies about 0.5 mm inside its samples: two pieces that touch do not flicker


def case_key(technique: str, case: str) -> str:
    """Name of a technique in a case: plain for ptosis II (the names the app has always used), suffixed otherwise."""
    return technique + CASES[case]["suffix"]


def biggest(shape):
    return max(shape.geoms, key=lambda g: g.area) if hasattr(shape, "geoms") else shape


def default_design(case: str) -> dict:
    spec = CASES[case]
    return {"foldMarginMm": spec["foldMarginMm"], "resultMl": spec["resultMl"], "pedicleDepthMm": {}, "septumMarginMm": {}, "flapMm": {}, "wedgeFlapMm": {}}


MARK_LIFT = 0.8  # the pen line lies on the skin of the standing breast (Pen)
PEN_EVEN = 4.0  # over this length a line of the pen is as even as a hand draws it
TAPE = 5.0  # and it is measured from point to point this far apart, as a tape lies on the skin
UNDER_SKIN = 0.6  # mm: the pieces of tissue stay this far under it
HIDDEN = (10.0, 25.0)  # mm behind the front of the breast: a line passes behind it, and is out of sight for good (seen_limb)
SHEETS = 0.5  # mm: sheets of the skin this much further from a point than the nearest one are as near to it (under_skin)
MARK_RADIUS = 0.75
COLORS = {"marking": "#2536a8", "reference": "#111827", "pedicle": "#3fae6b", "resection": "#e08a2e"}


# --------------------------------------------------------------------------------------------------
# the standing breast seen from the front
# --------------------------------------------------------------------------------------------------
class Front:
    """Tissue column behind every cell of the standing chart (u, v), seen along the axis of the breast (Standing.seen): from
    `bottom` to the front skin."""

    def __init__(self, st: Standing) -> None:
        self.st = st
        b, ch = st.b, st.b.ch
        lo, hi = b.fold_range
        # the skin of the breast (from the fold up), densely, on the standing breast
        moved = st.model_to_seen(st.skin_sheet(np.arange(lo - 8, hi + 8.01, 0.5), 1400)[1].reshape(-1, 3))
        # the grid reaches 20 mm below the lowest point of the standing breast (never above -160, as it always was)
        self.u0, self.v0, self.cell = lo - 40.0, min(-160.0, float(np.floor(moved[:, 1].min() / 2.0) * 2.0) - 20.0), 2.0
        nu, nv = int((hi + 40 - self.u0) / self.cell) + 1, int((170 - self.v0) / self.cell) + 1
        iu = np.round((moved[:, 0] - self.u0) / self.cell).astype(int)
        iv = np.round((moved[:, 1] - self.v0) / self.cell).astype(int)
        ok = (iu >= 0) & (iu < nu) & (iv >= 0) & (iv < nv)
        front = np.full((nu, nv), -np.inf)
        under = np.full((nu, nv), np.inf)
        np.maximum.at(front, (iu[ok], iv[ok]), moved[ok, 2])
        np.minimum.at(under, (iu[ok], iv[ok]), moved[ok, 2])
        seen = np.isfinite(front)
        # chest wall: back of the adipose body (pectoral fascia), which does not move
        fat = next(n for n in bb.SIDE_MESHES[ch.side] if "fat" in n)
        back = gaussian_filter(bb.fill_nan(ch.radius_field(*bb.mesh(fat), outer=False)), 2.0)
        gu, gv = np.meshgrid(self.u0 + self.cell * np.arange(nu), self.v0 + self.cell * np.arange(nv), indexing="ij")
        wall = map_coordinates(back, [(gu - bb.U_RANGE[0]) / CELL, (gv - bb.V_RANGE[0]) / CELL], order=1, mode="nearest")
        # below the crease the breast hangs free: the column ends on the skin of its underside
        columns = np.arange(lo - 8, hi + 8.01, 1.0)
        crease = gaussian_filter(st.crease(columns)[1], 1.5, mode="nearest")
        self.crease_at = lambda u: np.interp(u, columns, crease)
        hanging = seen & (gv < self.crease_at(gu) - 1.0)
        front_f = gaussian_filter(np.where(seen, front, 0.0), 1.2) / np.maximum(gaussian_filter(seen.astype(float), 1.2), 1e-6)
        # (the underside only among the columns that end on it: above the fold the last skin of a column is that of the front)
        under_f = gaussian_filter(np.where(hanging, under, 0.0), 1.2) / np.maximum(gaussian_filter(hanging.astype(float), 1.2), 1e-6)
        self.front = np.where(seen, front_f, np.nan)
        self.deep = np.where(hanging, under_f + 0.6, wall + 1.0)  # full thickness
        self.spare = np.where(hanging, under_f + 0.6, wall + LEFT_ON_FASCIA)  # a layer is left on the fascia
        # where the skin is seen edge-on (the outline of the breast) there is no column to speak of: stop short of it
        thick = seen & (self.front - self.deep > 7.0)
        cells = [box(self.u0 + (i - 0.5) * self.cell, self.v0 + (j - 0.5) * self.cell, self.u0 + (i + 0.5) * self.cell, self.v0 + (j + 0.5) * self.cell) for i, j in np.argwhere(thick)]
        tidy = lambda shape: shape.buffer(5.0).buffer(-7.0).buffer(2.0).simplify(0.4)  # noqa: E731
        self.domain = tidy(unary_union(cells))
        self.hanging = tidy(unary_union([cell for cell, (i, j) in zip(cells, np.argwhere(thick)) if hanging[i, j]])).intersection(self.domain)
        self.wall = wall
        self.front_filled = bb.fill_nan(self.front)
        self._samples: Samples | None = None
        self._layers: np.ndarray | None = None

    def sample(self, field: np.ndarray, uv: np.ndarray) -> np.ndarray:
        return map_coordinates(field, [(uv[:, 0] - self.u0) / self.cell, (uv[:, 1] - self.v0) / self.cell], order=1, mode="nearest")

    def top(self, uv):  # just under the skin
        return self.sample(self.front_filled, uv) - UNDER_SKIN

    def bottom_full(self, uv):
        return self.sample(self.deep, uv)

    def bottom_spare(self, uv):
        return self.sample(self.spare, uv)

    def below(self, uv: np.ndarray, depth) -> np.ndarray:
        """The surface that lies `depth` mm under the skin in front. Measured square to the skin, as a flap is, not along the
        column: on the sides of the breast, which are seen almost edge-on, a column runs along the skin."""
        if self._layers is None:
            under = [self.front_filled - UNDER_SKIN]
            for layer in LAYERS[1:]:
                reach = np.arange(-int(layer // self.cell), int(layer // self.cell) + 1) * self.cell
                rise = layer ** 2 - reach[:, None] ** 2 - reach[None] ** 2
                under.append(grey_erosion(under[0], footprint=rise >= 0, structure=np.sqrt(np.maximum(rise, 0)), mode="nearest"))
            self._layers = np.stack(under)
        at = np.interp(np.broadcast_to(depth, len(uv)), LAYERS, np.arange(len(LAYERS)))
        return map_coordinates(self._layers, [at, (uv[:, 0] - self.u0) / self.cell, (uv[:, 1] - self.v0) / self.cell], order=1, mode="nearest")

    def above(self, uv: np.ndarray, depth: float) -> np.ndarray:
        """The surface that lies `depth` mm in front of the back of the breast (where it hangs, the skin of its underside),
        measured square to that."""
        reach = np.arange(-int(depth // self.cell), int(depth // self.cell) + 1) * self.cell
        rise = depth ** 2 - reach[:, None] ** 2 - reach[None] ** 2
        return self.sample(grey_dilation(self.deep, footprint=rise >= 0, structure=np.sqrt(np.maximum(rise, 0)), mode="nearest"), uv)

    def flap(self, thickness: float):
        """The back of a flap of skin and fat that thick."""
        return lambda uv: np.maximum(self.below(uv, thickness), self.bottom_full(uv))

    def ramp(self, v_full: float, v_none: float):
        """Surface that goes from the front skin (at height v_full) back to the wall (at v_none): an oblique plane."""
        def surface(uv):
            f = np.clip((v_none - uv[:, 1]) / (v_none - v_full), 0, 1)
            deep = self.bottom_full(uv)
            return deep + (self.top(uv) - deep) * f
        return surface

    def fade(self, uv: np.ndarray, width: float = 6.0) -> np.ndarray:
        """0 on the outline of the breast seen from the front, 1 from `width` mm inside: pieces end there as a
        feather edge instead of a wall of uneven height."""
        outline = self.domain.exterior if self.domain.geom_type == "Polygon" else unary_union([g.exterior for g in self.domain.geoms])
        distance = shapely.distance(outline, shapely.points(np.asarray(uv)))
        t = np.clip(distance / width, 0, 1)
        return t * t * (3 - 2 * t)

    def project(self, chart_xs: np.ndarray) -> np.ndarray:
        """Points of the unrolled skin chart seen from the front: standing chart (u, v)."""
        return self.st.seen(self.st.to_state(self.st.skin(chart_xs)))[:, :2]

    def samples(self, inverse: "Inverse") -> "Samples":
        """The standing breast on a grid of the model, sampled once (Piece.solid)."""
        if self._samples is None:
            self._samples = Samples(self, inverse)
        return self._samples

    def contains(self, part: tuple, standing_points: np.ndarray) -> np.ndarray:
        """Which standing chart points (u, v, r) lie inside a part of a piece: `region` x [bottom, top] and, if it has one,
        its side condition."""
        region, top, bottom, *beside = part
        uv = standing_points[:, :2]
        inside = shapely.contains_xy(region, uv[:, 0], uv[:, 1])
        inside &= (standing_points[:, 2] <= top(uv) + 0.6) & (standing_points[:, 2] >= bottom(uv))
        return inside & beside[0](standing_points) if beside else inside


class Samples:
    """The standing breast on a grid of the model (mm): the points inside its skin, from the chest wall out, with their
    standing chart. The pieces are filled on it: their volumes are counted there and their meshes drawn (Piece.solid)."""

    def __init__(self, front: Front, inverse: "Inverse", step: float = SAMPLE) -> None:
        st = front.st
        _, place, normal, tree = inverse.known_skin()
        us, vs = front.u0 + front.cell * np.arange(front.wall.shape[0]), front.v0 + front.cell * np.arange(front.wall.shape[1])
        gu, gv = np.meshgrid(us, vs, indexing="ij")
        behind = shapely.contains_xy(front.domain, gu, gv)
        wall = st.seen_to_model(np.c_[gu[behind], gv[behind], front.wall[behind]])
        lo, hi = np.minimum(place.min(0), wall.min(0)), np.maximum(place.max(0), wall.max(0))
        self.front, self.step, self.lo = front, step, lo - step
        self.shape = tuple(int(n) for n in np.ceil((hi - lo) / step).astype(int) + 3)
        points = solid.points_of(self.lo, self.shape, step)
        seen = st.model_to_seen(points)
        # The columns are 2 mm wide and stop short of the outline of the breast (Front.domain): a point beside them
        # belongs to the column nearest to it
        inside = shapely.contains_xy(front.domain, seen[:, 0], seen[:, 1])
        near = np.nonzero(inside | shapely.contains_xy(front.domain.buffer(OUTLINE_REACH), seen[:, 0], seen[:, 1]))[0]
        uv, r, inside = seen[near, :2].copy(), seen[near, 2], inside[near]
        beside = np.nonzero(~inside)[0]
        spots, closest = shapely.points(uv[beside]), np.full(len(beside), np.inf)
        for polygon in getattr(front.domain, "geoms", [front.domain]):
            at = shapely.get_coordinates(shapely.line_interpolate_point(polygon.exterior, shapely.line_locate_point(polygon.exterior, spots)))
            far = np.linalg.norm(at - seen[near[beside], :2], axis=1)
            nearer = far < closest
            uv[beside[nearer]], closest[nearer] = at[nearer], far[nearer]
        top, full = front.top(uv), front.bottom_full(uv)
        hangs = uv[:, 1] < front.crease_at(uv[:, 0]) - 1.0
        kept = (r <= top + OUTLINE_REACH) & (r >= np.where(hangs, full - OUTLINE_REACH, full))
        near, uv, r, top, full, hangs = (x[kept] for x in (near, uv, r, top, full, hangs))
        # next to the skin, which side of it the point is on; deeper in its column it is inside
        away, spot = tree.query(points[near], distance_upper_bound=2.0 * OUTLINE_REACH, workers=-1)
        close = np.isfinite(away)
        within = (r < top) & (r > full) & inside[kept]
        within[close] = ((place[spot[close]] - points[near[close]]) * normal[spot[close]]).sum(1) > UNDER_SKIN
        self.index, self.uv, self.r, self.top, self.full, self.hangs = near[within], uv[within], r[within], top[within], full[within], hangs[within]
        # what the volume of the breast counts: the mound, in front of the surface the chest would have without it
        # (build_breast.mound_volumes); the tissue behind that surface, on the fascia, is not in it
        chart = st.unseen(seen[self.index])
        self.mound = self.r >= st.b.base(chart[:, 0], chart[:, 1])

    def filled(self, region: Polygon, top, bottom, beside=None) -> np.ndarray:
        """Which samples belong to the part `region` x [bottom, top] of a piece (and meet its side condition). Where the
        part ends on the skin, in front or on the underside of the hanging breast, the skin itself bounds it."""
        out = np.zeros(len(self.uv), bool)
        if region.is_empty:
            return out
        near = np.nonzero(shapely.contains_xy(region.buffer(0.3), self.uv[:, 0], self.uv[:, 1]))[0]
        uv, r = self.uv[near], self.r[near]
        t, b = top(uv), bottom(uv)
        on_skin, on_underside = t >= self.top[near] - 0.05, self.hangs[near] & (b <= self.full[near] + 0.05)
        kept = (r <= t + np.where(on_skin, OUTLINE_REACH, 0.0)) & (r >= b - np.where(on_underside, OUTLINE_REACH, 0.0))
        out[near] = kept & beside(np.c_[uv, r]) if beside is not None else kept
        return out

    def fill(self, parts: list) -> np.ndarray:
        """Which samples belong to a piece."""
        out = np.zeros(len(self.uv), bool)
        for part in parts:
            out |= self.filled(*part)
        return out

    def volume(self, inside: np.ndarray) -> float:
        """mL of some samples."""
        return float(np.count_nonzero(inside)) * self.step ** 3 / 1000

    def grid(self, inside: np.ndarray) -> np.ndarray:
        """Some samples on the whole grid."""
        grid = np.zeros(int(np.prod(self.shape)), bool)
        grid[self.index[inside]] = True
        return grid.reshape(self.shape)

    def body(self, inside: np.ndarray, taken: np.ndarray | None, thinnest: float, whole: bool, largest: bool) -> np.ndarray:
        """Which samples are in the body those ones make (solid.body), which leaves the samples `taken` by other pieces;
        `largest`: only the largest of its bodies."""
        without = None if taken is None else self.grid(taken)
        return solid.body(self.grid(inside), self.step, thinnest, np.inf if largest else LEAST_ML, SLIT, without=without, whole=whole).ravel()[self.index]


class Inverse:
    """Standing chart, seen along the axis of the breast (Standing.seen) -> rest chart: the breast map undone
    (build_breast.undo), finished by Newton iterations."""

    def __init__(self, st: Standing) -> None:
        self.st, self.b, self.k = st, st.b, st.k
        breast = st.b
        lo, hi = breast.fold_range
        u, v, d = np.meshgrid(np.arange(lo - 10, hi + 10.1, 5.0), np.arange(-70.0, 140.1, 5.0), np.array([0.5, 3, 7, 12, 20, 30, 45, 60, 80, 100.0]), indexing="ij")
        rest = np.stack([u.ravel(), v.ravel(), breast.base(u.ravel(), v.ravel()) + d.ravel()], 1)
        self.rest = rest
        self.moved = self.forward(rest)
        self.tree = cKDTree(self.moved)
        self.skin = None

    def forward(self, q: np.ndarray) -> np.ndarray:
        return self.st.seen(bb.deform(self.b, q, only=self.k)[self.k])

    def known_skin(self) -> tuple:
        """The standing skin of the breast, densely: rest chart, place and outward normal (model), tree of the places."""
        st = self.st
        if self.skin is None:
            lo, hi = self.b.fold_range
            rest, place = st.skin_sheet(np.arange(lo - 8, hi + 8.01, 1.0), 900)
            normal = np.cross(np.gradient(place, axis=0), np.gradient(place, axis=1))
            normal /= np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-9)
            # one side of the sheet is out all over it: that away from the tissue behind most of it (where the breast hangs
            # the tissue just behind the skin at rest may end up beside it)
            deeper = st.seen_to_model(self.forward((rest - [0.0, 0.0, 1.0]).reshape(-1, 3))).reshape(rest.shape)
            normal *= np.sign(np.median(((place - deeper) * normal).sum(-1)))
            self.skin = rest.reshape(-1, 3), place.reshape(-1, 3), normal.reshape(-1, 3), cKDTree(place.reshape(-1, 3))
        return self.skin

    def under_skin(self, points: np.ndarray, depth: float = UNDER_SKIN, reach: float = 5.0) -> np.ndarray:
        """Points of the model that are less than `depth` under the skin of the standing breast, or up to `reach` out of it,
        taken `depth` under it. Where the skin is folded (beside the sternum) the sheet nearest to a point may be one that
        looks towards it from the other side of the fold: a point stays as deep as the deepest of the sheets that are about
        as near (within SHEETS mm) has it."""
        _, place, normal, tree = self.known_skin()
        away, near = tree.query(points, k=32, distance_upper_bound=reach + depth)
        out, close = points.copy(), np.nonzero(np.isfinite(away[:, 0]))[0]
        away, near = away[close], near[close]
        as_near = away <= away[:, :1] + SHEETS
        near = np.where(as_near, near, near[:, :1])
        short = depth - np.einsum("nkj,nkj->nk", place[near] - points[close, None], normal[near])
        least = short.argmin(1)
        row = np.arange(len(close))
        # (on one sheet the nearest point decides)
        least = np.where(np.einsum("nj,nj->n", normal[near[row, least]], normal[near[:, 0]]) > 0.5, 0, least)
        out[close] -= np.maximum(short[row, least], 0.0)[:, None] * normal[near[row, least]]
        return out

    def newton(self, target: np.ndarray, q: np.ndarray, iterations: int) -> tuple[np.ndarray, np.ndarray]:
        h = 0.05
        for _ in range(iterations):
            f = self.forward(q)
            error = target - f
            jac = np.stack([(self.forward(q + h * np.eye(3)[c]) - f) / h for c in range(3)], -1)
            jac += 1e-6 * np.eye(3)
            step = np.linalg.solve(jac, error[..., None])[..., 0]
            norm = np.linalg.norm(step, axis=1, keepdims=True)
            q = q + step * np.minimum(1.0, 8.0 / np.maximum(norm, 1e-9))
            if norm.max() < 1e-5:
                break
        return q, np.linalg.norm(self.forward(q) - target, axis=1)

    def __call__(self, target: np.ndarray, iterations: int = 14) -> tuple[np.ndarray, np.ndarray]:
        q = bb.undo(self.b, self.k, self.st.unseen(target))
        residual = np.linalg.norm(self.forward(q) - target, axis=1)
        far = np.nonzero(residual > 1e-3)[0]
        if len(far):
            q2, r2 = self.newton(target[far], q[far], iterations)
            better = r2 < residual[far]
            q[far[better]], residual[far[better]] = q2[better], r2[better]
        # where that led astray (strongly sheared tissue of the large breasts), start again from the nearest known points
        for j in range(5):
            bad = np.nonzero(residual > 0.01)[0]
            if not len(bad):
                break
            seed = self.tree.query(target[bad], k=5)[1][:, j]
            q2, r2 = self.newton(target[bad], self.rest[seed] + (target[bad] - self.moved[seed]), iterations)
            better = r2 < residual[bad]
            q[bad[better]], residual[bad[better]] = q2[better], r2[better]
        return q, residual


# --------------------------------------------------------------------------------------------------
# markings (unrolled standing skin: X across, s down the skin from point A)
# --------------------------------------------------------------------------------------------------
def fold_ends(st: Standing, margin: float = FOLD_MARGIN):
    lo, hi = st.b.fold_range
    xd, xe = (lo + margin - st.um) * st.rho, (hi - margin - st.um) * st.rho
    return np.array([xd, float(st.fold_s(xd))]), np.array([xe, float(st.fold_s(xe))])


def horizontal_limb(st: Standing, start, end) -> np.ndarray:
    """From the end of a vertical limb across the lower pole, then along the breast border to the end of the fold."""
    control = np.array([end[0] + 0.25 * (start[0] - end[0]), start[1] + 8.0])
    curve = bezier(start, control, end)
    curve[:, 1] = np.minimum(curve[:, 1], st.fold_s(curve[:, 0]) - 0.5)
    return curve


def inverted_t(st: Standing, keyhole: bool, fold_margin: float = FOLD_MARGIN):
    """Inverted T patterns. With keyhole (Wise): an opening of DOME_ARC for the areola, a circle of KEYHOLE_R whose top is
    the upper border of the new areola (AREOLA_D / 2 above A), the limbs leaving it radially. Without (Pitanguy, free
    graft): the limbs start at A (points A, B, C, D, E) and the areola is placed on the cone at the end."""
    a = np.array([0.0, 0.0])
    rk = KEYHOLE_R if keyhole else AREOLA_D / 2
    centre = np.array([0.0, KEYHOLE_R - AREOLA_D / 2]) if keyhole else a
    medial, lateral = st.march(centre, -T_ANGLE / 2, rk + LIMB), st.march(centre, T_ANGLE / 2, rk + LIMB)
    b, c = medial[-1], lateral[-1]
    d, e = fold_ends(st, fold_margin)
    bd, ce = horizontal_limb(st, b, d), horizontal_limb(st, c, e)
    fold_x = np.linspace(e[0], d[0], 120)
    fold = np.c_[fold_x, st.fold_s(fold_x)]
    root = int(round(rk)) if keyhole else 0
    lines = {"ramo medial": medial[root:], "ramo lateral": lateral[root:], "horizontal medial": bd, "horizontal lateral": ce, "sulco": fold}
    points = {"A": a, "B": b, "C": c, "D": d, "E": e}
    if keyhole:
        arc = np.array([st.march(centre, angle, rk)[-1] for angle in np.linspace(-T_ANGLE / 2, -(360 - T_ANGLE / 2), 64)])
        lines = {"fechadura": arc, **lines}
        top = arc
    else:
        top = a[None]
    # outline seen from the front: the fold itself is hidden behind the hanging breast
    visible = [top, lateral[root:], ce, bd[::-1], medial[root:][::-1]]
    return points, lines, visible


def vertical(st: Standing):
    """Vertical pattern with a dome over the new areola; the limbs meet above the fold. The dome keeps its top DOME_RISE
    above A and is scaled (width and depth) until it is DOME_ARC long on the standing skin: the chart is not true to
    length away from A, and a dome of fixed size in it would be longer on a larger breast."""
    a = np.array([0.0, 0.0])
    s_end = float(st.fold_s(0.0)) - VERTICAL_STOP
    t = np.linspace(0, np.pi, 40)

    def dome_of(k: float) -> np.ndarray:  # medial base, over the top, lateral base
        return np.c_[-DOME_HALF * k * np.cos(t), DOME_BASE * k - (DOME_RISE + DOME_BASE * k) * np.sin(t)]

    lo, hi = 0.4, 1.6
    for _ in range(10):
        mid = (lo + hi) / 2
        if bb.polyline_length(st.model(st.skin(dome_of(mid)))) < DOME_ARC:
            lo = mid
        else:
            hi = mid
    k = (lo + hi) / 2
    dome = dome_of(k)
    half, s_base = DOME_HALF * k, DOME_BASE * k
    across = np.linspace(-90.0, 90.0, 400)
    fold = cKDTree(st.model(st.skin(np.c_[across, st.fold_s(across)])))

    def limb(sign: float) -> np.ndarray:
        """The widest limb that keeps its distance from the fold."""

        def curve(wide: float) -> np.ndarray:
            p0 = np.array([sign * half, s_base])
            p1 = np.array([sign * VERTICAL_HALF * 1.2 * wide, s_base + 0.30 * (s_end - s_base)])
            p2 = np.array([sign * VERTICAL_HALF * 0.9 * wide, s_base + 0.85 * (s_end - s_base)])
            p3 = np.array([0.0, s_end])
            u = np.linspace(0, 1, 80)[:, None]
            return (1 - u) ** 3 * p0 + 3 * u * (1 - u) ** 2 * p1 + 3 * u**2 * (1 - u) * p2 + u**3 * p3

        def clear(wide: float) -> bool:
            return fold.query(st.model(st.skin(curve(wide))))[0].min() >= LIMB_MARGIN

        narrow, wide = 0.3, 1.0
        if clear(wide):
            return curve(wide)
        for _ in range(12):
            middle = (narrow + wide) / 2
            narrow, wide = (middle, wide) if clear(middle) else (narrow, middle)
        return curve(narrow)

    medial, lateral = limb(-1.0), limb(1.0)
    points = {"A": a, "T": dome[len(dome) // 2], "M": dome[0], "L": dome[-1], "F": np.array([0.0, s_end])}
    lines = {"cúpula": dome, "ramo medial": medial, "ramo lateral": lateral}
    visible = [dome, lateral, medial[::-1]]
    return points, lines, visible


def ring(st: Standing, nipple: np.ndarray):
    """Periareolar pattern (round block): an eccentric ellipse round the areola. Its top is the upper border of the new
    areola (AREOLA_D / 2 above point A); below and beside the areola it runs RING_BELOW and RING_SIDE outside the
    areolotome's circle. The line starts at its lowest point and goes up the medial side."""
    a = np.array([0.0, 0.0])
    top = -AREOLA_D / 2
    bottom = float(nipple[1]) + AREOLA_D / 2 + RING_BELOW
    half = AREOLA_D / 2 + RING_SIDE
    centre, semi = (top + bottom) / 2, (bottom - top) / 2
    t = np.linspace(0, 2 * np.pi, 97)
    line = np.c_[-half * np.sin(t), centre + semi * np.cos(t)]
    points = {"A": a, "S": np.array([0.0, top]), "I": np.array([0.0, bottom]), "M": np.array([-half, centre]), "L": np.array([half, centre])}
    return points, {"anel": line}, [line]


# --------------------------------------------------------------------------------------------------
# pieces
# --------------------------------------------------------------------------------------------------
def hull(*point_sets) -> Polygon:
    return MultiPoint(np.vstack(point_sets)).convex_hull


class Piece:
    """Tissue behind one or more frontal regions; each part has its own depth range (region, top, bottom and, if need be, a
    side condition on the points of the standing chart). `less`: the pieces whose tissue is not taken twice (a resection
    leaves the pedicle). Filled on the grid of the breast (Samples): its volume is counted there, quick enough for a
    design to be searched on it, and its mesh is that of the parts as one solid. The rest positions (the map inverted,
    the expensive part) are worked out when first asked for.
    A pedicle also has a stalk (Planner.stalk: from where its arteries come through the chest wall to its de-epithelialised
    part): `core_volume` is that of the pedicle without it and `core` tells its vertices. `anchor`: the regions of the
    pedicle held on the chest wall in the steps (its stalk, the root of an inferior pedicle)."""

    def __init__(self, front: Front, inverse: Inverse, parts: list, stalk=(), anchor=None, coarse: int = 2, less=(), thinnest: float = 5.0, whole: bool = False, largest: bool = False) -> None:
        self.front, self.inverse, self.coarse, self.less = front, inverse, coarse, tuple(less)
        self.thinnest, self.whole, self.largest = thinnest, whole, largest
        inside_breast = lambda items: [(region.intersection(front.domain).buffer(0), *rest) for region, *rest in items]  # noqa: E731
        self.parts, self.stalk_parts = inside_breast(parts), inside_breast(stalk)
        self.stalk = unary_union([region for region, *_ in self.stalk_parts]).buffer(0) if self.stalk_parts else Polygon()
        self.anchor = unary_union([self.stalk, *([anchor] if anchor is not None else [])]).buffer(0)
        self._solid, self._rest, self._inside = None, None, None
        self.residual, self.lost = float("nan"), 0

    @property
    def samples(self) -> Samples:
        return self.front.samples(self.inverse)

    @property
    def inside(self) -> np.ndarray:
        """Which samples of the breast are in the piece: those of its parts as one body, without what is thinner than
        `thinnest` mm (a pedicle, `whole`, is not cut in two for that; of a pillar, only the `largest` body)."""
        if self._inside is None:
            inside, taken = self.samples.fill(self.parts + self.stalk_parts), None
            for other in self.less:
                if other.inside.size == inside.size:
                    taken = other.inside if taken is None else taken | other.inside
            if taken is not None:
                inside &= ~taken
            self._inside = self.samples.body(inside, taken, self.thinnest, self.whole, self.largest)
            if self.stalk_parts:
                samples = self.samples
                body = solid.pruned(samples.grid(self._inside), samples.grid(samples.fill(self.parts)), samples.step, SPUR, SPUR_LENGTH)
                self._inside = body.ravel()[samples.index]
        return self._inside

    @property
    def volume(self) -> float:
        return self.samples.volume(self.inside)

    @property
    def core_volume(self) -> float:
        return self.samples.volume(self.samples.fill(self.parts) & self.inside)

    @property
    def mound_volume(self) -> float:
        """The part of it that the volume of the breast counts."""
        return self.samples.volume(self.inside & self.samples.mound)

    @property
    def solid(self) -> tuple[np.ndarray, np.ndarray]:
        """The piece as one closed mesh on the standing breast: vertices (standing chart, seen from the front) and faces."""
        if self._solid is None:
            samples = self.samples
            vertices, faces = solid.mesh_of(samples.grid(self.inside), samples.lo, samples.step, self.coarse, level=PIECE_LEVEL, least_ml=LEAST_ML / 2)
            self._solid = self.front.st.model_to_seen(self.inverse.under_skin(vertices)), faces
        return self._solid

    @property
    def standing(self) -> np.ndarray:
        return self.solid[0]

    @property
    def faces(self) -> np.ndarray:
        return self.solid[1]

    @property
    def model(self) -> np.ndarray:
        """The vertices on the standing breast (model, mm)."""
        return self.front.st.seen_to_model(self.standing)

    @property
    def closed(self) -> bool:
        return bool(trimesh.Trimesh(self.standing, self.faces, process=False).is_watertight)

    @property
    def core(self) -> np.ndarray:
        """Which vertices belong to the pedicle itself and not to its stalk."""
        if self.stalk.is_empty:
            return np.ones(len(self.standing), bool)
        return ~shapely.contains_xy(self.stalk.buffer(0.5), self.standing[:, 0], self.standing[:, 1])

    @property
    def rest(self) -> np.ndarray:
        if self._rest is None:
            self._rest, residual = self.inverse(self.standing)
            lost = residual > 0.2
            self.lost = int(lost.sum())
            self.residual = float(residual[~lost].max())
            # a few vertices in the crease behind the pouch, between the breast and the abdomen, come from nowhere in the
            # tissue: they follow the vertices around them
            edges = np.unique(np.sort(np.vstack([self.faces[:, [0, 1]], self.faces[:, [1, 2]], self.faces[:, [2, 0]]]), axis=1), axis=0)
            while lost.any():
                total, count = np.zeros_like(self._rest), np.zeros(len(lost))
                for i, j in ((0, 1), (1, 0)):
                    use = lost[edges[:, i]] & ~lost[edges[:, j]]
                    np.add.at(total, edges[use, i], self._rest[edges[use, j]])
                    np.add.at(count, edges[use, i], 1)
                found = count > 0
                if not found.any():
                    break
                self._rest[found] = total[found] / count[found, None]
                lost &= ~found
        return self._rest

    def contains(self, standing_points: np.ndarray) -> np.ndarray:
        inside = np.zeros(len(standing_points), bool)
        for part in self.parts + self.stalk_parts:
            inside |= self.front.contains(part, standing_points)
        for other in self.less:
            inside &= ~other.contains(standing_points)
        return inside


class EmptyPiece:
    """No tissue: the pedicle of a technique that has none (the free nipple graft)."""

    def __init__(self) -> None:
        self.parts: list = []
        self.stalk_parts: list = []
        self.standing = self.model = np.zeros((0, 3))
        self.rest = np.zeros((0, 3))
        self.faces = np.zeros((0, 3), int)
        self.volume, self.mound_volume, self.closed, self.residual, self.lost = 0.0, 0.0, True, 0.0, 0
        self.core_volume, self.core, self.inside = 0.0, np.zeros(0, bool), np.zeros(1, bool)
        self.stalk = self.anchor = Polygon()

    def contains(self, standing_points: np.ndarray) -> np.ndarray:
        return np.zeros(len(standing_points), bool)


# --------------------------------------------------------------------------------------------------
# techniques
# --------------------------------------------------------------------------------------------------
def seen_limb(front: Front, limb: np.ndarray) -> np.ndarray:
    """A vertical limb seen from the front, down to its lowest point. Under a short lower pole it goes on along the underside
    to the meridian, across what the front shows of the breast and up to 8 cm behind it: there it ends at the lowest point
    it reaches before it passes behind the breast."""
    st = front.st
    seen = st.seen(st.to_state(st.skin(limb)))
    behind = front.top(seen[:, :2]) - seen[:, 2]
    lowest = int(np.argmin(seen[:, 1]))
    if behind[lowest] > HIDDEN[1]:
        lowest = int(np.argmin(seen[: max(int(np.argmax(behind > HIDDEN[0])), 1), 1]))
    return seen[: lowest + 1, :2]


def frontal_pattern(front: Front, top: np.ndarray, lateral: np.ndarray, medial: np.ndarray) -> Polygon:
    """Skin pattern seen from the front: top line (medial to lateral) and the two limbs down to their lowest
    visible point, closed below the breast (what lies further along the limbs is on the hidden underside)."""
    top_uv, lat, med = front.project(np.atleast_2d(top)), seen_limb(front, lateral), seen_limb(front, medial)
    closing = np.array([[lat[-1, 0], front.v0], [med[-1, 0], front.v0]])
    return Polygon(np.vstack([top_uv, lat, closing, med[::-1]])).buffer(0)


class Planner:
    """The techniques on one standing breast (one method per technique of TECHNIQUES). `design` (default_design / design_for): where the fold incision
    stops, how thin each pedicle is cut (pedicleDepthMm: mm of tissue under its skin; absent = full thickness) and how
    thick the skin flaps are left round the pattern (flapMm: the tissue under them is taken, down to the layer left on
    the fascia; absent = only the wedges of the technique). Of the pedicle each method gives its outline from the front
    (`footprint`), where the tissue behind it is measured, and the lines of the skin that its de-epithelialised part spans
    (`pedicleSkin`, chart; the common tangents close it: Technique.pedicle_skin of the steps)."""

    def __init__(self, st: Standing, front: Front, inverse: Inverse, design: dict | None = None) -> None:
        self.st, self.front, self.inverse = st, front, inverse
        self.design = design or default_design("ptose-2")
        self.nipple = st.chart_of_rest(st.um, 0.0)  # the nipple today, on the unrolled skin
        # the areola with its rim, which a pedicle carries, and the site of the new areola, round point A: on the skin, and seen
        # from the front (of an areola that looks down the front shows only the upper part)
        self.rim_ring, self.site_ring = st.ring(self.nipple, AREOLA_D / 2 + RIM), st.ring(np.array([0.0, 0.0]), AREOLA_D / 2)
        self.rim = Polygon(front.project(self.rim_ring))
        self.areola_now = front.project(st.ring(self.nipple, AREOLA_D / 2))
        self.new_areola = Polygon(front.project(self.site_ring))
        self.nipple_uv = front.project(self.nipple[None])[0]
        self.a_uv = front.project(np.array([[0.0, 0.0]]))[0]
        self.coarse = 2  # samples between the vertices of a piece

    # ---- shared ---------------------------------------------------------------------------------------------
    def piece(self, parts, stalk=(), anchor=None, less=(), thinnest: float = THINNEST, whole: bool = False) -> Piece:
        return Piece(self.front, self.inverse, parts, stalk=stalk, anchor=anchor, coarse=self.coarse, less=less, thinnest=thinnest, whole=whole)

    def pedicle(self, parts, stalk=(), anchor=None) -> Piece:
        return self.piece(parts, stalk, anchor, thinnest=THINNEST_PEDICLE, whole=True)

    def resection(self, parts, pedicle) -> Piece:
        """What comes out leaves the pedicle."""
        return self.piece(parts, less=[pedicle], thinnest=THINNEST if self.design["resultMl"] is None else THINNEST_LARGE)

    def wedge_flap(self, key: str, thickness: float = FLAP_THICKNESS):
        """The skin flap over the wedges of the inverted T: FLAP_THICKNESS, or what leaves the breast aimed at (design_for)."""
        return self.front.flap(self.design["wedgeFlapMm"].get(key, thickness))

    def stalk(self, key: str, footprint: Polygon, *taken, names=None) -> list:
        """The stalk of a pedicle: the tissue round its source arteries (PEDICLE_SOURCES) from where they come through the
        chest wall to its de-epithelialised part (`footprint`), SUPPLY_CORRIDOR each side, full thickness down to the
        wall and under STALK_COVER of fat; never where the pattern or a resection (`taken`) is. Where the flaps are
        thinned it stays inside what that leaves round the pedicle's vessels (Planner.supply)."""
        names = PEDICLE_SOURCES.get(TECHNIQUES[key]["pedicle"], []) if names is None else names
        if not names or not ANATOMY_JSON.exists():
            return []
        if not hasattr(Planner, "_anatomy"):
            Planner._anatomy = json.loads(ANATOMY_JSON.read_text())["geometry"]
        front = self.front
        # it widens from the corridor at the wall to half the width of the de-epithelialised part where it joins it
        bounds = footprint.bounds
        joint = max(SUPPLY_CORRIDOR, min(STALK_JOINT, 0.5 * (bounds[2] - bounds[0])))
        if TECHNIQUES[key]["pedicle"] == "central":
            joint = SUPPLY_CORRIDOR  # fed from all sides: its arms stay narrow, or they would take the whole breast
        corridors = []
        for name in names:
            course = standing_course(self.st, Planner._anatomy[name])
            # from where it comes out of the chest wall (the courses start at the source artery, behind the wall), under
            # more than a sheet of fat (beside the sternum) ...
            deep = front.below(course[:, :2], STALK_COVER) - front.bottom_full(course[:, :2]) >= THINNEST_PEDICLE
            out = np.nonzero((course[:, 2] >= front.sample(front.wall, course[:, :2]) - 1.0) & deep)[0]
            if not len(out):
                continue
            start = int(out[0])
            # ... to where it reaches the de-epithelialised part
            reached = np.nonzero(shapely.contains_xy(footprint, course[start:, 0], course[start:, 1]))[0]
            end = start + (int(reached[0]) + 1 if len(reached) else len(course) - start)
            if end - start < 2:
                continue
            path = resample_course(course[start:end, :2], 3.0)
            along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
            f = (along / max(along[-1], 1.0)) ** 2
            radii = SUPPLY_CORRIDOR + (joint - SUPPLY_CORRIDOR) * f * f * (3 - 2 * f)
            corridors.append(unary_union([Point(xy).buffer(radius, 16) for xy, radius in zip(path, radii)]))
        if not corridors:
            return []
        # one broad base, not a finger for every vessel
        region = unary_union([*corridors, footprint]).buffer(BASE_CLOSED).buffer(-BASE_CLOSED)
        if self.design["flapMm"].get(key) is not None:
            region = region.intersection(self.supply(key))
        region = region.difference(footprint.buffer(0.5)).difference(unary_union([shape for shape in taken if shape is not None and not shape.is_empty]).buffer(0.5))
        # ... nor one left between what comes out on both sides of it
        region = region.intersection(front.domain).union(footprint.buffer(0.6)).buffer(-STALK_THINNEST).buffer(STALK_THINNEST)
        region = biggest(region).difference(footprint.buffer(0.5)).buffer(-1.0).buffer(1.0)
        if region.is_empty:
            return []
        return [(region, lambda uv: front.below(uv, STALK_COVER), front.bottom_full)]

    def wedges(self, points: dict, centre: Polygon) -> Polygon:
        """Lower pole under the medial and lateral skin flaps of the inverted T, between the fold ends."""
        front = self.front
        b_uv, c_uv, d_uv, e_uv = (front.project(points[key][None])[0] for key in "BCDE")
        medial = box(d_uv[0], front.v0, b_uv[0], 200.0)
        lateral = box(c_uv[0], front.v0, e_uv[0], 200.0)
        sides = unary_union([medial, lateral]).intersection(front.hanging).difference(centre)
        # what is left between them and the limbs comes out with them where it is narrow; more in the large breasts, whose
        # flaps are thinned right from the limbs
        reach = 8.0 if self.design["resultMl"] is None else 18.0
        return unary_union([sides, centre]).buffer(reach).buffer(-reach).intersection(front.hanging).difference(centre).buffer(-1.0).buffer(1.0)

    def under_flap(self, flap: Polygon, keel: Polygon, *outside) -> Polygon:
        """What comes out under a superior pedicle: the keel, tapering upwards, and the tissue left standing between it and
        what comes out beside the pedicle (`outside`), where that is a narrow slab."""
        reach = 8.0 if self.design["resultMl"] is None else 18.0
        middle = flap.intersection(keel)
        beside = [shape.difference(flap) for shape in outside]
        return unary_union([middle, *beside]).buffer(reach).buffer(-reach).intersection(flap).union(middle).buffer(0)

    def superior_floor(self, footprint: Polygon, under: Polygon):
        """Deep face of a superior pedicle: SUPERIOR_THICKNESS under its skin. At its tip, where the breast hangs, that comes
        close to the skin of the underside, which comes out: over `under` (what is taken behind the pedicle) the blade leaves
        UNDERSIDE_LAYER on that skin, or the specimen would have a hole there."""
        front, flap, kept = self.front, self.front.flap(SUPERIOR_THICKNESS), footprint.difference(under)

        def floor(uv):
            face, full = flap(uv), front.bottom_full(uv)
            layer = np.minimum(front.above(uv, UNDERSIDE_LAYER) - full, UNDERSIDE_SHARE * (front.top(uv) - full))
            # no step where nothing comes out behind the pedicle
            t = np.clip(shapely.distance(kept, shapely.points(uv)) / 8.0, 0, 1) if not kept.is_empty else 1.0
            hangs = uv[:, 1] < front.crease_at(uv[:, 0]) - 1.0
            return np.where(hangs, np.maximum(face, full + layer * t * t * (3 - 2 * t)), face)
        return floor

    def thinned(self, key: str, pattern: Polygon, keep: Polygon, taken: Polygon) -> list:
        """The tissue under the skin flaps round the pattern, all over the breast seen from the front, except the pedicle
        (`keep`) and what another part of the resection already takes (`taken`, FLAP_THICKNESS under the skin): what lies
        deeper than flapMm under the skin (UPPER_FLAP_EXTRA more above point A; next to `taken`, no step) comes out, down to
        the layer left on the fascia. What the vessels of the pedicle cut off from the pattern stays: the specimen is one."""
        flap = self.design["flapMm"].get(key)
        if flap is None:
            return []
        front = self.front
        region = front.domain.difference(pattern).difference(keep.buffer(3.0)).difference(taken).difference(self.supply(key))
        region = region.buffer(-STRIP / 2).buffer(STRIP / 2).intersection(region)
        rest = unary_union([pattern, taken]).buffer(3.0)
        region = unary_union([part for part in getattr(region, "geoms", [region]) if part.intersects(rest)])
        a_v = float(self.a_uv[1])

        def surface(uv):
            thick = flap + UPPER_FLAP_EXTRA * np.clip((uv[:, 1] - a_v) / 30.0 + 0.5, 0, 1)
            if not taken.is_empty:
                t = np.clip(shapely.distance(taken, shapely.points(uv)) / 40.0, 0, 1)
                thick = FLAP_THICKNESS + (thick - FLAP_THICKNESS) * t * t * (3 - 2 * t)
            return np.maximum(front.below(uv, thick), front.bottom_spare(uv))
        return [(region, surface, front.bottom_spare)]

    def courses(self, key: str) -> list[np.ndarray]:
        """Standing chart courses of the vessels and nerves the pedicle is built on."""
        if not ANATOMY_JSON.exists():
            return []
        if not hasattr(Planner, "_anatomy"):
            Planner._anatomy = json.loads(ANATOMY_JSON.read_text())["geometry"]
        return [standing_course(self.st, Planner._anatomy[name]) for name in PEDICLE_SUPPLY[key]]

    def supply(self, key: str) -> Polygon:
        """Corridor round the courses of the vessels and nerves the pedicle is built on, seen from the front."""
        lines = [LineString(course[:, :2]).buffer(SUPPLY_CORRIDOR) for course in self.courses(key)]
        return unary_union(lines).buffer(0) if lines else Polygon()

    def supply_floor(self, key: str):
        """The deepest a thinned pedicle may be cut at each point seen from the front: SUPPLY_DEPTH behind its vessels, rising
        from half of SUPPLY_CORRIDOR beside them to no limit past it, without a step."""
        samples = [resample_course(course, 1.5) for course in self.courses(key)]
        if not samples:
            return lambda uv: np.full(len(uv), np.inf)
        points = np.vstack(samples)
        tree = cKDTree(points[:, :2])

        def floor(uv):
            away, near = tree.query(np.asarray(uv)[:, :2], k=24, distance_upper_bound=4 * SUPPLY_CORRIDOR)
            depth = np.append(points[:, 2], np.inf)[near] - SUPPLY_DEPTH
            return (depth + SUPPLY_SLOPE * np.maximum(np.where(np.isfinite(away), away, 0.0) - SUPPLY_CORRIDOR / 2, 0.0)).min(1)
        return floor

    def pedicle_floor(self, key: str):
        """Deep face of a pedicle: the wall (full thickness) or, when thinned, `depth` below its skin; it is never cut into
        the layer behind the vessels the pedicle is built on."""
        depth = self.design["pedicleDepthMm"].get(key)
        front = self.front
        if depth is None:
            return front.bottom_full, None
        vessels = self.supply_floor(key)
        return (lambda uv: np.maximum(np.minimum(front.top(uv) - depth, vessels(uv)), front.bottom_full(uv))), depth

    # ---- Pitanguy: inverted T, superior pedicle, keel resection ---------------------------------------------
    def pitanguy(self) -> dict:
        # The pedicle is a dermoglandular flap based above the areola; the upper ends of the limbs, inside its footprint,
        # are only de-epithelialised. The keel goes on under the flap, tapering upwards.
        st, front = self.st, self.front
        points, lines, _ = inverted_t(st, keyhole=False, fold_margin=self.design["foldMarginMm"])
        pattern = frontal_pattern(front, points["A"][None], lines["ramo lateral"], lines["ramo medial"])
        superior = hull(np.array(self.rim.exterior.coords), np.array(self.new_areola.exterior.coords)).buffer(0)
        # the keel reaches 30 mm above the edge of the areola (in ptosis II that is 25 mm above point A); in a long breast
        # it reaches as high as in ptosis II, 25 mm above A, so that the tissue behind the long pedicle comes out too
        apex_v = self.nipple_uv[1] + AREOLA_D / 2 + 30.0
        apex = np.array([self.nipple_uv[0], apex_v if apex_v > self.a_uv[1] else self.a_uv[1] + 25.0])
        b_uv, c_uv = front.project(points["B"][None])[0], front.project(points["C"][None])[0]
        keel = Polygon([apex, [c_uv[0], KEEL_BASE], [b_uv[0], KEEL_BASE]]).buffer(0)
        wedges = self.wedges(points, pattern.union(superior))
        extra = self.thinned("pitanguy", pattern, superior, wedges)
        under = self.under_flap(superior, keel, pattern, wedges)
        floor = self.superior_floor(superior, under)
        return {
            "points": points, "lines": lines, "pattern": pattern, "footprint": superior, "baseOnOutline": True, "pedicleSkin": [self.rim_ring, self.site_ring],
            "pedicle": self.pedicle([(superior, front.top, floor)]), "stalk": (superior, [pattern, wedges]),
            "resection": self.piece([
                (pattern.difference(superior), front.top, front.bottom_spare),
                (under, floor, front.bottom_spare),
                (wedges, self.wedge_flap("pitanguy"), front.bottom_spare),
                *extra,
            ]),
        }

    # ---- Wise pattern with inferior pedicle -------------------------------------------------------------------
    def septum(self, key: str):
        """The plane of the horizontal septum as the vessels of an inferior pedicle draw it: the radius of the furthest of
        them at each height, from the chest wall to the nipple, where it comes out through the skin."""
        nipple_v, crease = float(self.nipple_uv[1]), float(self.front.crease_at(self.nipple_uv[0]))
        points = np.vstack([resample_course(course, 1.0) for course in self.courses(key)])
        heights = np.arange(nipple_v, crease + ROOT_HEIGHT + 20.0, 1.0)
        out = np.array([points[np.abs(points[:, 1] - v) < 2.0, 2].max(initial=0.0) for v in heights])
        known = out > 0
        out = np.interp(heights, heights[known], out[known])
        # away from the wall it only goes forwards as it comes down
        out = gaussian_filter(np.maximum.accumulate(out[::-1])[::-1], 3.0, mode="nearest")
        return lambda v: np.where(v < nipple_v + 1.0, np.inf, np.interp(v, heights, out))

    def inferior_half(self):
        """Half the width (mm across) of the inferior pedicle at a place (v, r) of the standing chart: INFERIOR_BASE / 2 at
        the fold, the areola with its rim at the nipple, ROOT_TOP_WIDTH / 2 at the top of its root on the wall."""
        nu, nv = self.nipple_uv
        crease = float(self.front.crease_at(nu))
        near = float(self.front.bottom_full(np.array([[nu, crease - 3.0]]))[0])
        far = float(self.front.top(np.array([[nu, nv]]))[0])
        base, rim, top = INFERIOR_BASE / 2, AREOLA_D / 2 + RIM, ROOT_TOP_WIDTH / 2

        def half(v: np.ndarray, r: np.ndarray) -> np.ndarray:
            along = np.clip((r - near) / (far - near), 0, 1)
            up = np.clip((v - crease) / ROOT_HEIGHT, 0, 1)
            return base + np.where(v < crease, (rim - base) * along, (top - base) * up)
        return half

    def skin_band(self, half) -> np.ndarray:
        """The skin of an inferior pedicle from the areola down the underside to the fold: outline in the rest chart."""
        st = self.st
        nu = float(self.nipple_uv[0])
        meridian = st.skin_sheet(np.array([st.um]), 400)[0][0]
        meridian = meridian[meridian[:, 1] <= 0.0]
        us = st.um + np.arange(-70.0, 70.1, 1.0)
        low = np.interp(us, st.b.ch.us, st.b.fold)
        borders = []
        for v in meridian[:, 1]:
            # one row of the skin, its height over the fold in the same proportion on every column
            rows = low + (v - np.interp(st.um, st.b.ch.us, st.b.fold))
            seen = st.seen(st.to_state(np.c_[us, rows, st.skin_r(us, rows)]))
            across = (seen[:, 0] - nu) * seen[:, 2] / RREF - np.sign(us - st.um) * half(seen[:, 1], seen[:, 2])
            left = np.nonzero((across[1:] >= 0) & (across[:-1] < 0) & (us[1:] <= st.um + 1))[0]
            right = np.nonzero((across[1:] >= 0) & (across[:-1] < 0) & (us[:-1] >= st.um - 1))[0]
            if not len(left) or not len(right):
                continue
            ends = []
            for i in (int(left[-1]), int(right[0])):
                f = -across[i] / (across[i + 1] - across[i])
                ends += [us[i] + f * (us[i + 1] - us[i]), rows[i] + f * (rows[i + 1] - rows[i])]
            borders.append(ends)
        borders = np.array(borders)
        # its foot lies on the fold (the pattern ends there), which hangs in a curve at rest: straight across from side to
        # side the middle of the base of the pedicle would come out with the skin round it
        under = us[(us > borders[0, 0]) & (us < borders[0, 2])]
        foot = np.c_[under, np.interp(under, st.b.ch.us, st.b.fold) - 5.0]
        return np.vstack([borders[:, :2], borders[::-1, 2:], foot[::-1]])

    def wise(self) -> dict:
        # The pedicle is the middle of the lower pole under the plane of the horizontal septum, which carries its vessels
        # from the wall to the nipple: from the areola down to its base on the fold and back to its root on the wall, with
        # the skin of the underside over it, de-epithelialised. It is INFERIOR_BASE wide at the fold and as wide as the
        # areola with its rim at the nipple, in mm across at every depth. In front it goes up to the oblique plane from
        # the nipple to the top of the root; that of the large cases is cut SEPTUM_MARGIN in front of the vessels. Beside
        # the pattern it passes under the skin flaps, as thick there as over the wedges. The rest of the pattern, on three
        # sides of it, and the wedges under the flaps come out: a horseshoe.
        st, front = self.st, self.front
        nipple_uv, rim = self.nipple_uv, self.rim
        nu, nv = float(nipple_uv[0]), float(nipple_uv[1])
        points, lines, _ = inverted_t(st, keyhole=True, fold_margin=self.design["foldMarginMm"])
        pattern = frontal_pattern(front, lines["fechadura"], lines["ramo lateral"], lines["ramo medial"])
        half = self.inferior_half()
        heights = np.arange(nv, front.v0, -4.0)
        radius = front.sample(front.front_filled, np.c_[np.full(len(heights), nu), heights])
        half_u = half(heights, radius) * RREF / radius
        band = Polygon(np.vstack([np.c_[nu - half_u, heights], np.c_[nu + half_u, heights][::-1]]))
        hanging_part = unary_union([rim, band]).intersection(pattern).buffer(0)
        crease = float(front.crease_at(nu))
        root_top = crease + ROOT_HEIGHT
        to_u = RREF / float(front.sample(front.wall, np.array([[nu, crease]]))[0])
        root = Polygon([
            [nu - INFERIOR_BASE / 2 * to_u, crease], [nu + INFERIOR_BASE / 2 * to_u, crease],
            [nu + ROOT_TOP_WIDTH / 2 * to_u, root_top], [nu - ROOT_TOP_WIDTH / 2 * to_u, root_top],
        ]).buffer(0)
        plane, septum = front.ramp(nv, root_top), self.septum("wise")
        margin = self.design["septumMarginMm"].get("wise")
        flaps, opened = self.wedge_flap("wise"), unary_union([pattern, rim]).buffer(0)

        def roof(uv):
            """The front face of the pedicle: over the vessels (never less than SEPTUM_MARGIN) up to the oblique plane, or,
            thinned, just over them; at the top of its root it slopes back to the wall. Beside the pattern, under the flaps."""
            over = septum(uv[:, 1]) + (margin if margin is not None else SEPTUM_MARGIN)
            face = over if margin is not None else np.maximum(plane(uv), over)
            back = front.sample(front.wall, uv) + ROOT_SLOPE * (root_top - uv[:, 1])
            skin = np.where(shapely.contains_xy(opened, uv[:, 0], uv[:, 1]), front.top(uv), flaps(uv))
            return np.minimum(np.minimum(face, back), skin)
        across = lambda q: np.abs(q[:, 0] - nu) * q[:, 2] / RREF <= half(q[:, 1], q[:, 2])  # noqa: E731
        body = box(nu - 80.0, front.v0, nu + 80.0, root_top)
        pedicle = self.pedicle([(body, roof, front.bottom_full, across), (rim, front.top, front.flap(SUPERIOR_THICKNESS))], anchor=root)
        wedges = self.wedges(points, pattern)
        extra = self.thinned("wise", pattern, Polygon(), wedges)
        return {
            "points": points, "lines": lines, "pattern": pattern, "footprint": hanging_part, "baseOnOutline": False, "pedicleSkin": [self.rim_ring],
            "skinBand": self.skin_band(half),
            # the root on the wall is held there in the steps, with the stalk
            "pedicle": pedicle, "stalk": (unary_union([hanging_part, root]), [pattern, wedges]),
            "resection": self.piece([
                (pattern, front.top, front.bottom_spare),
                (wedges, self.wedge_flap("wise"), front.bottom_spare),
                *extra,
            ]),
        }

    # ---- vertical pattern with superomedial pedicle -----------------------------------------------------------
    def vertical(self) -> dict:
        # Full-thickness pedicle based on the medial half of the dome and the start of the medial limb (thinned from
        # behind in the large cases); the lower and lateral part of the pattern comes out, with the lateral half of the
        # dome, into which the pedicle turns; the pillars stay.
        st, front = self.st, self.front
        points, lines, _ = vertical(st)
        pattern = frontal_pattern(front, lines["cúpula"], lines["ramo lateral"], lines["ramo medial"])
        medial_border = np.vstack([lines["cúpula"][: len(lines["cúpula"]) // 2 + 1][::-1], lines["ramo medial"]])
        model_border = st.model(st.skin(medial_border))
        travelled = np.r_[0, np.cumsum(np.linalg.norm(np.diff(model_border, axis=0), axis=1))]
        border = medial_border[travelled <= SUPEROMEDIAL_BASE]
        superomedial = hull(front.project(border), np.array(self.rim.exterior.coords)).intersection(pattern).buffer(0)
        lo, hi = st.b.fold_range
        lateral_side = front.hanging.difference(pattern).intersection(box(self.nipple_uv[0], front.v0, hi - FOLD_MARGIN, 200.0)).buffer(0)
        floor, thinned = self.pedicle_floor("vertical")
        extra = self.thinned("vertical", pattern, superomedial, lateral_side)
        behind = [(superomedial, floor, front.bottom_spare)] if thinned else []
        return {
            "points": points, "lines": lines, "pattern": pattern, "footprint": superomedial, "baseOnOutline": True, "pedicleSkin": [border, self.rim_ring],
            "pedicle": self.pedicle([(superomedial, front.top, floor)]), "stalk": (superomedial, [pattern, lateral_side]),
            "resection": self.piece([
                (pattern.difference(superomedial), front.top, front.bottom_spare),
                (lateral_side, self.wedge_flap("vertical", FLAP_THICKNESS + 5.0), front.bottom_spare),  # under the lateral pillar
                *extra,
                *behind,
            ]),
        }

    # ---- vertical pattern with superior pedicle (Lejour) -------------------------------------------------------
    def lejour(self) -> dict:
        # The pedicle is the dermoglandular flap of Pitanguy's technique, from the areola up to the dome. The lower
        # central part of the pattern comes out in full thickness and, under the flap, a keel that tapers upwards; the
        # medial and lateral pillars stay and are sutured to each other.
        st, front = self.st, self.front
        points, lines, _ = vertical(st)
        pattern = frontal_pattern(front, lines["cúpula"], lines["ramo lateral"], lines["ramo medial"])
        superior = hull(np.array(self.rim.exterior.coords), np.array(self.new_areola.exterior.coords)).intersection(pattern).buffer(0)
        dome_base = front.project(np.array([points["M"], points["L"]]))
        below_dome = pattern.intersection(box(pattern.bounds[0], front.v0, pattern.bounds[2], float(dome_base[:, 1].min())))
        apex_v = self.nipple_uv[1] + AREOLA_D / 2 + 30.0
        apex = np.array([self.nipple_uv[0], apex_v if apex_v > self.a_uv[1] else self.a_uv[1] + 25.0])
        wide = front.project(np.array([[-VERTICAL_HALF, DOME_BASE + 20.0], [VERTICAL_HALF, DOME_BASE + 20.0]]))
        keel = Polygon([apex, [wide[1, 0], KEEL_BASE], [wide[0, 0], KEEL_BASE]]).buffer(0)
        under = self.under_flap(superior, keel, below_dome)
        floor = self.superior_floor(superior, under)
        return {
            "points": points, "lines": lines, "pattern": pattern, "footprint": superior, "baseOnOutline": True, "pedicleSkin": [self.rim_ring, self.site_ring],
            # the skin of the dome is only de-epithelialised: the whole dome is the base of the pedicle
            "base": pattern.difference(below_dome).buffer(0),
            "pedicle": self.pedicle([(superior, front.top, floor)]), "stalk": (superior, [pattern]),
            "resection": self.piece([
                (below_dome.difference(superior), front.top, front.bottom_spare),
                (under, floor, front.bottom_spare),
            ]),
        }

    # ---- Wise pattern with superomedial pedicle (Orlando and Guthrie) ------------------------------------------
    def orlando(self) -> dict:
        # Full-thickness pedicle (thinned from behind in the large cases) based on the medial half of the keyhole and
        # the whole medial vertical limb (about 9 cm: the perforators of the internal thoracic artery reach a long
        # breast low on that limb); it turns into the keyhole. The rest of the pattern and the wedges under the skin
        # flaps come out.
        st, front = self.st, self.front
        points, lines, _ = inverted_t(st, keyhole=True, fold_margin=self.design["foldMarginMm"])
        pattern = frontal_pattern(front, lines["fechadura"], lines["ramo lateral"], lines["ramo medial"])
        arc = lines["fechadura"]  # from the medial limb, over the top, to the lateral limb
        border = np.vstack([arc[: len(arc) // 2 + 1][::-1], lines["ramo medial"]])
        superomedial = hull(front.project(border), np.array(self.rim.exterior.coords)).intersection(pattern).buffer(0)
        floor, thinned = self.pedicle_floor("orlando")
        # the medial wedge does not undermine the base of the pedicle, where its vessels come in
        wedges = self.wedges(points, pattern.union(superomedial)).difference(self.supply("orlando").difference(pattern)).buffer(-4.0).buffer(4.0)
        extra = self.thinned("orlando", pattern, superomedial, wedges)
        behind = [(superomedial, floor, front.bottom_spare)] if thinned else []
        return {
            "points": points, "lines": lines, "pattern": pattern, "footprint": superomedial, "baseOnOutline": True, "pedicleSkin": [border, self.rim_ring],
            "pedicle": self.pedicle([(superomedial, front.top, floor)]), "stalk": (superomedial, [pattern, wedges]),
            "resection": self.piece([
                (pattern.difference(superomedial), front.top, front.bottom_spare),
                (wedges, self.wedge_flap("orlando"), front.bottom_spare),
                *extra,
                *behind,
            ]),
        }

    # ---- periareolar ring (Benelli's round block) with an inferior wedge -----------------------------------------
    def periareolar(self) -> dict:
        # The skin between the areolotome's circle and the ring is only de-epithelialised: the areola stays on the gland
        # (central pedicle, not lifted off the fascia). Through the lower half of the ring an inferior wedge is taken,
        # under the skin of the lower pole and under a dermoglandular layer that carries the areola.
        st, front = self.st, self.front
        points, lines, _ = ring(st, self.nipple)
        region = Polygon(front.project(lines["anel"])).buffer(0)
        nu, nv = float(self.nipple_uv[0]), float(self.nipple_uv[1])
        k = RREF / float(front.sample(front.front_filled, np.array([[nu, nv]]))[0])  # mm of u per mm across the breast
        top_v = nv - WEDGE_START
        wedge = Polygon([
            [nu - WEDGE_TOP_HALF * k, top_v], [nu + WEDGE_TOP_HALF * k, top_v],
            [nu + WEDGE_BASE_HALF * k, front.v0], [nu - WEDGE_BASE_HALF * k, front.v0],
        ]).intersection(front.domain).buffer(0)
        under_ring, below_ring = wedge.intersection(region).buffer(0), wedge.difference(region).buffer(0)
        return {
            "points": points, "lines": lines, "pattern": region, "footprint": region, "baseOnOutline": True, "pedicleSkin": [lines["anel"]],
            # the dermis is cut along the lower half of the ring (the way in); above the nipple it is left whole
            "base": region.intersection(box(-1e4, nv, 1e4, 1e4)).buffer(0),
            "pedicle": self.pedicle([(region.difference(wedge), front.top, front.bottom_full), (under_ring, front.top, front.flap(CENTRAL_THICKNESS))]), "stalk": (region, [wedge]),
            "resection": self.piece([
                (under_ring, front.flap(CENTRAL_THICKNESS), front.bottom_spare),
                (below_ring, front.flap(FLAP_THICKNESS), front.bottom_spare),
            ]),
        }

    # ---- inverted T with a free nipple graft (Thorek) ---------------------------------------------------------------
    def thorek(self) -> dict:
        # No pedicle: the nipple-areola complex is taken as a full-thickness skin graft and the lower pole is amputated
        # whole, with the wedges under the skin flaps. The flaps are closed as an inverted T and the graft is laid on a
        # de-epithelialised bed at the apex of the cone (round point A).
        st, front = self.st, self.front
        points, lines, _ = inverted_t(st, keyhole=False, fold_margin=self.design["foldMarginMm"])
        pattern = frontal_pattern(front, points["A"][None], lines["ramo lateral"], lines["ramo medial"])
        site = self.new_areola.buffer(0)
        wedges = self.wedges(points, pattern)
        extra = self.thinned("thorek", pattern.union(site), Polygon(), wedges)
        return {
            "points": points, "lines": lines, "pattern": pattern, "footprint": site, "baseOnOutline": False, "graft": True, "pedicleSkin": [self.site_ring],
            "pedicle": EmptyPiece(),
            "resection": self.piece([
                (pattern.difference(site), front.top, front.bottom_spare),
                (wedges, self.wedge_flap("thorek"), front.bottom_spare),
                *extra,
            ]),
        }

    def build(self, key: str, stalk: bool = True) -> dict:
        """The technique `key`. With `stalk`, its pedicle gets its stalk, along the source arteries that reach the nipple
        (those the technique cuts feed no pedicle); the design of the large cases does without (only the core counts)."""
        item = getattr(self, key)()
        item["nipple"], item["areolaNow"], item["a"] = self.nipple, self.areola_now, self.a_uv
        item["wedgeFlapMm"] = self.design["wedgeFlapMm"].get(key, FLAP_THICKNESS)
        footprint, taken = item.pop("stalk", (None, []))
        item["resection"] = self.resection(item["resection"].parts, item["pedicle"])
        if stalk and footprint is not None and ANATOMY_JSON.exists():
            if not hasattr(Planner, "_anatomy"):
                Planner._anatomy = json.loads(ANATOMY_JSON.read_text())["geometry"]
            sources = []
            for name in PEDICLE_SOURCES.get(TECHNIQUES[key]["pedicle"], []):
                inside_mm, crossings = course_cut(standing_course(self.st, Planner._anatomy[name]), item, self.front)
                if inside_mm < 4.0 and crossings == 0:
                    sources.append(name)
            parts = self.stalk(key, footprint, *taken, names=sources)
            if parts:
                pedicle = item["pedicle"]
                item["pedicle"] = self.pedicle(pedicle.parts, stalk=parts, anchor=None if pedicle.anchor.is_empty else pedicle.anchor)
                item["resection"] = self.resection(item["resection"].parts, item["pedicle"])
            item["stalkSources"] = sources
        return item


def techniques(st: Standing, front: Front, inverse: Inverse, design: dict | None = None, keys=None) -> dict:
    """The techniques `keys` (default: the three of ptosis II, as accepted in review) on a standing breast."""
    planner = Planner(st, front, inverse, design)
    return {key: planner.build(key) for key in (keys or ("pitanguy", "wise", "vertical"))}


def bisect(f, lo: float, hi: float, target: float, rising: bool, steps: int = 9) -> float:
    """x in [lo, hi] where the monotone f(x) reaches target."""
    for _ in range(steps):
        mid = (lo + hi) / 2
        if (f(mid) < target) == rising:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 1)


def design_for(case: str, st: Standing, front: Front, inverse: Inverse, mound_ml: float) -> dict:
    """Dimensions of the large cases: per technique, the pedicle is thinned (from behind, never below MIN_PEDICLE_DEPTH) until
    it is the share of the result it is in ptosis II; the inferior pedicle, which needs the skin of the underside, is cut
    in front as close to the vessels of its septum as it may be. Then the skin flaps round the pattern are thinned until
    what stays is the breast aimed at, never below MIN_FLAP, those over the wedges last; where the wedges alone leave less
    than that, the flaps over them are left thicker. Where those limits stop it short, the plan says so."""
    design = default_design(case)
    target = design["resultMl"]
    if target is None:
        return design
    report = {}
    for key in CASES[case]["techniques"]:
        def build(**change):
            for field, value in change.items():
                if value is None:
                    design[field].pop(key, None)
                else:
                    design[field][key] = value
            return Planner(st, front, inverse, design).build(key, stalk=False)

        if TECHNIQUES[key]["pedicle"] == "inferior":
            design["septumMarginMm"][key] = SEPTUM_MARGIN
        if key in PEDICLE_SHARE:
            goal = PEDICLE_SHARE[key] * target
            # the share is that of the core of the pedicle (its stalk, on the wall, is the same in every design)
            if build(pedicleDepthMm=None)["pedicle"].core_volume > goal:
                if build(pedicleDepthMm=MIN_PEDICLE_DEPTH)["pedicle"].core_volume >= goal:
                    design["pedicleDepthMm"][key] = MIN_PEDICLE_DEPTH
                else:
                    design["pedicleDepthMm"][key] = bisect(lambda depth: build(pedicleDepthMm=depth)["pedicle"].core_volume, MIN_PEDICLE_DEPTH, 160.0, goal, rising=True)

        def left_ml(flap):
            return mound_ml - build(flapMm=flap)["resection"].mound_volume
        def left_under(flap):
            return mound_ml - build(wedgeFlapMm=flap)["resection"].mound_volume
        whole = left_ml(None)
        if whole < target * (1 - VOLUME_TOLERANCE) and key in ("pitanguy", "orlando", "thorek", "wise"):
            # the wedges would leave less than that: thicker flaps over them
            design["wedgeFlapMm"][key] = THICKEST_WEDGE_FLAP if left_under(THICKEST_WEDGE_FLAP) < target else bisect(left_under, FLAP_THICKNESS, THICKEST_WEDGE_FLAP, target, rising=True)
        elif whole <= target * (1 + VOLUME_TOLERANCE):
            pass
        elif left_ml(MIN_FLAP) > target:
            design["flapMm"][key] = MIN_FLAP
            design["wedgeFlapMm"][key] = MIN_FLAP if left_under(MIN_FLAP) > target else bisect(left_under, MIN_FLAP, FLAP_THICKNESS, target, rising=True)
        else:
            design["flapMm"][key] = bisect(left_ml, MIN_FLAP, 120.0, target, rising=True)
        left = left_ml(design["flapMm"].get(key))
        report[key] = f"pedículo {design['pedicleDepthMm'].get(key, 'espessura total')} mm · retalhos {design['flapMm'].get(key, '—')} mm · sobre as cunhas {design['wedgeFlapMm'].get(key, FLAP_THICKNESS)} mm · fica {left:.0f} mL"
    print(f"[{case}] desenho para {target:.0f} mL: " + "; ".join(f"{k}: {v}" for k, v in report.items()))
    return design


# --------------------------------------------------------------------------------------------------
# what each technique keeps and cuts
# --------------------------------------------------------------------------------------------------
def neurovascular(st: Standing, front: Front, plan: dict) -> dict:
    """Follows every schematic vessel and nerve to the nipple. A branch is cut by a technique when it runs inside
    the resection, or when it crosses the outline of the skin pattern while superficial (within FLAP_THICKNESS of
    the skin: the incision and the plane under the skin flaps), unless it crosses where the pedicle is attached
    (its base, only de-epithelialised: the footprint of the pedicle, or the part of it the technique names as `base`).
    Deeper tissue is only cut where it belongs to the resection. A free graft keeps nothing: every branch counts as cut.
    Returns, per branch and technique, the mm of course inside the resection and the number of incisions crossed."""
    if not ANATOMY_JSON.exists():
        return {}
    anatomy = json.loads(ANATOMY_JSON.read_text())
    result = {}
    for name, geometry in anatomy["geometry"].items():
        if geometry["kind"] != "tube":
            continue
        standing = standing_course(st, geometry)
        result[name] = {}
        for key, item in plan.items():
            inside_mm, crossings = course_cut(standing, item, front)
            result[name][key] = {"insideMm": round(inside_mm, 1), "incisions": crossings}
    return result


def course_cut(standing: np.ndarray, item: dict, front: Front) -> tuple[float, int]:
    """How a course (standing chart) meets a technique: mm of it inside the resection, and the incisions it crosses
    while superficial outside the base of the pedicle (neurovascular). It is cut with 4 mm or more inside, or one
    incision crossed."""
    step = np.r_[np.linalg.norm(np.diff(front.st.seen_to_model(standing), axis=0), axis=1), 0.0]
    inside_mm = float(step[item["resection"].contains(standing)].sum())
    in_pattern = shapely.contains_xy(item["pattern"], standing[:, 0], standing[:, 1])
    crossings = 1 if item.get("graft") else 0
    base = item.get("base", item["footprint"]).buffer(1.5)
    for i in np.nonzero(in_pattern[1:] != in_pattern[:-1])[0]:
        # the point where the course crosses the outline (the samples are some mm apart)
        lo, hi = 0.0, 1.0
        for _ in range(10):
            half = (lo + hi) / 2
            point = standing[i] + half * (standing[i + 1] - standing[i])
            if bool(shapely.contains_xy(item["pattern"], point[0], point[1])) == bool(in_pattern[i]):
                lo = half
            else:
                hi = half
        cross = standing[i] + (lo + hi) / 2 * (standing[i + 1] - standing[i])
        superficial = front.below(cross[None, :2], FLAP_THICKNESS)[0] <= cross[2] <= front.top(cross[None, :2])[0] + 1.0
        at_base = item["baseOnOutline"] and base.contains(Point(cross[:2]))
        crossings += int(superficial and not at_base)
    return inside_mm, crossings


# --------------------------------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------------------------------
POINT_NOTES = {
    "A": "novo mamilo: projeção do sulco no meridiano",
    "B": "fim do ramo medial",
    "C": "fim do ramo lateral",
    "D": "extremo medial da incisão no sulco",
    "E": "extremo lateral da incisão no sulco",
    "T": "topo da cúpula",
    "M": "base medial da cúpula",
    "L": "base lateral da cúpula",
    "F": "encontro dos ramos, acima do sulco",
}
RING_NOTES = {
    "S": "borda superior do anel: borda superior da nova aréola",
    "I": "borda inferior do anel",
    "M": "borda medial do anel",
    "L": "borda lateral do anel",
}
A_RISEN = "novo mamilo: 2 cm acima do atual, que já está na altura do sulco"


def resample_course(points: np.ndarray, step: float) -> np.ndarray:
    """A polyline of (u, v, r) points resampled every `step` mm along it (in the chart: close enough for a corridor)."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    t = np.linspace(0, s[-1], max(2, int(np.ceil(s[-1] / step)) + 1))
    return np.stack([np.interp(t, s, points[:, c]) for c in range(points.shape[1])], 1)


def standing_course(st: Standing, geometry: dict) -> np.ndarray:
    """A schematic tube (src/data/breastAnatomy.json) in the standing breast: its centre line carried by the map, plus the
    push that keeps it under the skin in that state. Standing chart (u, v, r), seen along the axis of the breast."""
    ch = st.b.ch
    rest = np.array(geometry["points"]).reshape(-1, 3) / MM
    standing = ch.to_model(st.to_state(ch.to_chart(rest)))
    state_id = bb.STATES[st.k]["id"]
    for index, *shift in geometry.get("clearance", {}).get(state_id, []):
        standing[index] += np.array(shift) / MM
    return st.model_to_seen(standing)


def case_setup(case: str) -> tuple:
    """Standing breast, frontal grid and inverse map of a case."""
    state = [s["id"] for s in bb.STATES].index(case)
    breast = bb.Breast("op", bb.trunk_axis())
    st = Standing(breast, state, min_rise=MIN_RISE)
    return breast, st, Front(st), Inverse(st), state


class Dressed(Inverse):
    """The standing trunk as the app shows it: the breast map and, over it, the habitus of the case, undone together."""

    def forward(self, q: np.ndarray, skin: bool = False) -> np.ndarray:
        ch = self.b.ch
        place = ch.to_model(bb.deform(self.b, q, only=self.k)[self.k]) + bh.displacements(ch.to_model(q), skin)[self.k]
        return self.st.model_to_seen(place)


class Pen:
    """The lines of the marking as they are drawn on the standing breast: on its skin as the app shows it (its mesh, every
    vertex where the breast map and the habitus take it), even along their way and told with a tape. The skin the patterns
    are designed on is rougher and lies a little over it. Along the fold, where the whole underside of the breast comes from
    a few mm of skin, a line on that one goes to and fro and would be told up to half as long again. The skin is cut along
    the same line (mammaplasty_result.Rest.carry)."""

    SPACING = 2.0
    STIFF = 30.0  # how much a line would rather run evenly than through the design (Pen.led): waves under 3 cm give way

    def __init__(self, st: Standing) -> None:
        self.st, self.inverse = st.on_the_mesh(), Dressed(st)
        pos, idx = bb.mesh(bb.SKIN)
        chart = st.b.ch.to_chart(pos)
        lo, hi = st.b.fold_range
        near = (chart[:, 0] > lo - 60) & (chart[:, 0] < hi + 60) & (np.abs(chart[:, 1]) < 230)
        used, tri = np.unique(idx[near[idx].all(1)], return_inverse=True)
        self.chart, tri = chart[used], tri.reshape(-1, 3)
        self.skin, self.flat = Surface(self.stand(self.chart), tri), Surface(self.chart, tri)
        corner = self.skin.v[tri]
        self.facing = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
        self.facing /= np.maximum(np.linalg.norm(self.facing, axis=1, keepdims=True), 1e-12)
        self.middle = self.chart[tri].mean(1)[:, :2]

    def stand(self, chart: np.ndarray) -> np.ndarray:
        """Points of the skin at rest (chart) on the standing trunk (model)."""
        return self.st.seen_to_model(self.inverse.forward(chart, skin=True))

    @staticmethod
    def spaced(p: np.ndarray, spacing: float) -> np.ndarray:
        """A polyline with its points `spacing` apart on its way through space (its first three columns)."""
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1))]
        t = np.linspace(0, s[-1], max(int(round(s[-1] / spacing)), 1) + 1)
        return np.stack([np.interp(t, s, p[:, k]) for k in range(p.shape[1])], 1)

    @staticmethod
    def even(p: np.ndarray, spacing: float, closed: bool) -> np.ndarray:
        """Points `spacing` apart, evened along their line; the ends of an open one stay, and a bend keeps its radius."""
        sigma, n = PEN_EVEN / spacing, len(p)
        pad = 0 if closed else min(n - 1, int(4 * sigma))
        whole = p[:-1] if closed else np.vstack([2 * p[0] - p[pad:0:-1], p, 2 * p[-1] - p[-2:-pad - 2:-1]])
        smooth = lambda x: gaussian_filter1d(x, sigma, axis=0, mode="wrap" if closed else "nearest")  # noqa: E731
        q = smooth(whole)
        q += smooth(whole - q)
        if closed:
            return np.vstack([q, q[:1]])
        q = q[pad:pad + n]
        q[[0, -1]] = p[[0, -1]]
        return q

    def led(self, xs: np.ndarray, rounds: int = 40) -> np.ndarray:
        """The spots of the skin at rest (chart) that a line of the chart passes over, SPACING apart on the standing breast.
        The line is led over the skin: as near the design as it can run evenly both there and at rest, its ends held. Along
        the fold a line that is even in only one of them is a comb in the other."""
        radius = self.st.skin_r
        flat = np.array([float(radius(np.array([self.st.um]), np.zeros(1))[0]) / RREF, 1.0])  # mm of skin at rest per mm of the chart
        on = lambda uv: np.c_[uv, radius(uv[:, 0], uv[:, 1])]  # noqa: E731
        line = np.atleast_2d(np.asarray(xs, float))
        along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
        t = np.linspace(0, along[-1], int(along[-1] / 0.5) + 2)
        spots = self.st.skin(np.stack([np.interp(t, along, line[:, k]) for k in range(2)], 1))[:, :2]
        design = np.c_[self.stand(on(spots)), spots]
        closed = bool(np.linalg.norm(design[0, :3] - design[-1, :3]) < 0.5)
        design = self.spaced(self.even(self.spaced(design, 0.5), 0.5, closed), self.SPACING)
        if closed:
            design = design[:-1]
        goal, uv, n = design[:, :3], design[:, 3:].copy(), len(design)
        bend = np.roll(np.eye(n), 1, axis=1) - 2 * np.eye(n) + np.roll(np.eye(n), -1, axis=1)
        moves = np.ones(n, bool)
        if not closed:
            bend, moves[[0, -1]] = bend[1:-1], False
        stiff, moves = np.sqrt(self.STIFF), np.repeat(moves, 2)
        standing, resting = stiff * np.kron(bend, np.eye(3)), stiff * np.kron(bend, np.eye(2))[:, moves]
        off = lambda uv, at: np.r_[(at - goal).ravel(), stiff * (bend @ at).ravel(), stiff * (bend @ (uv * flat)).ravel()]  # noqa: E731
        # least squares (Levenberg and Marquardt): what each spot moves on the breast per mm it moves at rest
        at, h, damp, row = self.stand(on(uv)), 0.05, 1e-2, np.arange(n)
        now = off(uv, at)
        for _ in range(rounds):
            slope = np.zeros((3 * n, 2 * n))
            for k in range(2):
                moved = (self.stand(on(uv + h * np.eye(2)[k] / flat)) - at) / h
                for axis in range(3):
                    slope[3 * row + axis, 2 * row + k] = moved[:, axis]
            slope = slope[:, moves]
            full = np.vstack([slope, standing @ slope, resting])
            gram, pull, least = full.T @ full, full.T @ now, now @ now
            for _ in range(8):
                step = np.zeros(2 * n)
                step[moves] = -np.linalg.solve(gram + damp * np.diag(np.diag(gram)), pull)
                step = step.reshape(n, 2)
                step *= min(1.0, 3.0 / max(np.abs(step).max(), 1e-9))
                there = self.stand(on(uv + step / flat))
                then = off(uv + step / flat, there)
                if then @ then < least:
                    uv, at, now, damp = uv + step / flat, there, then, damp / 4
                    break
                damp *= 4
            else:
                break
            if least - now @ now < 1e-5 * least:
                break
        return on(np.vstack([uv, uv[:1]]) if closed else uv)

    def sheet(self, line: np.ndarray) -> Surface:
        """The skin along a line (rest chart), without that of the trunk where the breast lies on it."""
        n = self.facing[self.flat.locate(line)[2]]
        if len(line) > 8:
            n = gaussian_filter1d(n, len(line) / 40, axis=0, mode="nearest")
        away, near = cKDTree(line[:, :2]).query(self.middle)
        return Surface(self.skin.v, self.skin.f[(away < 12.0) & ((self.facing * n[near]).sum(1) > 0)])

    def path(self, xs: np.ndarray) -> tuple[np.ndarray, Surface, np.ndarray]:
        """A line of the chart, on the standing skin (model); the skin along it; and its spots of the skin at rest (led)."""
        line = self.led(xs)
        skin = self.sheet(line)
        return skin.query(self.stand(line))[0], skin, line

    def rest(self, p: np.ndarray, skin: Surface, line: np.ndarray, lift: float) -> np.ndarray:
        """Rest place (model) of what stands `lift` over the standing skin at its points `p` (path)."""
        _, _, face, weight = skin.locate(p)
        own = p + lift * skin.query(p)[2]
        over = own.copy()
        for _ in range(4):  # (in a crease the skin across it is nearer)
            _, depth, out = self.skin.query(over)
            over = over + np.maximum(lift + depth, 0.0)[:, None] * out
        pressed = np.linalg.norm(over - own, axis=1) > 2 * lift  # the breast lies on the trunk: no room between them
        over[pressed] = own[pressed]
        goal = self.st.model_to_seen(over)
        # sought from the skin the line lies on (the air between breast and trunk has a place beside each of them); in the
        # depth of the fold, where the tissue is so gathered that the search may go astray, also from a little over and under
        # it and from the points beside
        base = (self.chart[skin.f[face]] * weight[..., None]).sum(1)
        chart, off = self.inverse.newton(goal, base + [0.0, 0.0, lift], 24)
        side = np.arange(len(p))
        for over_skin, beside in [(3.0, 0), (-1.0, 0)] + [(None, -1), (None, 1)] * 4:
            far = np.nonzero(off > 0.05)[0]
            if not len(far):
                break
            first = chart[np.clip(side[far] + beside, 0, len(p) - 1)] if beside else base[far] + [0.0, 0.0, over_skin]
            q, best = self.inverse.newton(goal[far], first, 24)
            nearer = best < off[far]
            chart[far[nearer]], off[far[nearer]] = q[nearer], best[nearer]
        # where the breast lies on the trunk, what is over the skin may have no place at rest at all: there the line lies on it
        none = np.nonzero(off > 0.2)[0]
        if len(none):
            chart[none], off[none] = line[none], np.linalg.norm(self.stand(line[none]) - p[none], axis=1)
        assert off.max() < 1.0 and len(none) <= 3, f"a line of the pen has no place at rest: {len(none)} points, {off.max():.2f} mm off"
        return self.st.b.ch.to_model(chart)

    def at(self, xs: np.ndarray, lift: float) -> np.ndarray:
        """Rest place (model) of single points of the chart, `lift` over the skin."""
        line = self.st.skin(np.atleast_2d(xs))
        skin = self.sheet(line)
        return self.rest(skin.query(self.stand(line))[0], skin, line, lift)

    def tape(self, p: np.ndarray) -> float:
        return bb.polyline_length(self.spaced(p, TAPE))


def design_path(case: str) -> Path:
    return Path(str(OUT_JSON).format(suffix=CASES[case]["suffix"]))


def load_design(case: str) -> dict:
    """The design written by this script for a case (build_mammaplasty_steps.py builds the same pieces)."""
    return {**default_design(case), **json.loads(design_path(case).read_text())["design"]}


def main() -> None:
    cases = [c for c in CASES if "--case" not in sys.argv or c == sys.argv[sys.argv.index("--case") + 1]]
    for case in cases:
        write_case(case)


def write_case(case: str) -> None:
    suffix = CASES[case]["suffix"]
    breast, st, front, inverse, state = case_setup(case)
    ch = breast.ch
    mound_ml = bb.mound_volumes(breast)[state + 1]
    design = design_for(case, st, front, inverse, mound_ml)
    plan = techniques(st, front, inverse, design, CASES[case]["techniques"])
    cut = neurovascular(st, front, plan)
    a_risen = st.ref_height > st.fold_height + 0.5  # point A above the projection of the fold (ptosis grade I)
    r4 = lambda values: [round(float(x), 4) for x in np.asarray(values).ravel()]  # noqa: E731
    pen = Pen(st)

    structures, meshes, tubes, points_out, measures = {}, [], {}, {}, {}
    blobs, pieces_out, offset = [], {}, 0

    def structure(ident: str, label: str, anchor) -> dict:
        return structures.setdefault(ident, {"label": label, "group": "Mamoplastia", "visible": False, "labelAnchor": r4(np.asarray(anchor) * MM), "meshNames": []})

    def add_tube(ident: str, name: str, label: str, rest_points: np.ndarray, color: str, radius: float = MARK_RADIUS) -> None:
        tubes[name] = {"kind": "tube", "points": r4(rest_points * MM), "radiusMm": [radius, radius]}
        meshes.append({"name": name, "structure": ident, "tissue": "marking", "source": SOURCE, "sourceName": label, "license": LICENSE, "triangles": int((len(rest_points) - 1) * 16 + 16), "color": color, "opacity": 1})
        structures[ident]["meshNames"].append(name)

    def add_piece(ident: str, name: str, label: str, piece: Piece, color: str, opacity: float) -> None:
        nonlocal offset
        rest_model = ch.to_model(piece.rest) * MM
        lo, hi = rest_model.min(0), rest_model.max(0)
        quantised = np.round((rest_model - lo) / (hi - lo) * 65535).astype("<u2")
        assert len(rest_model) < 65536
        index = piece.faces.astype("<u2")
        data = quantised.tobytes() + index.tobytes()
        pieces_out[name] = {"kind": "solid", "byteOffset": offset, "vertices": int(len(rest_model)), "triangles": int(len(index)), "min": r4(lo), "max": r4(hi)}
        blobs.append(data)
        offset += len(data)
        meshes.append({"name": name, "structure": ident, "tissue": "piece", "source": SOURCE, "sourceName": label, "license": LICENSE, "triangles": int(len(index)), "color": color, "opacity": opacity})
        structures[ident]["meshNames"].append(name)

    # ---- reference lines: midline, breast meridian, inframammary fold ----------------------------------
    notch = bb.layer_landmark("esterno.incisura-jugular")
    skin_field = lambda u, v: map_coordinates(breast.skin, [(u - bb.U_RANGE[0]) / CELL, (v - bb.V_RANGE[0]) / CELL], order=1, mode="nearest")  # noqa: E731
    references = f"mamo-reference-lines{suffix}"
    structure(references, "Linhas de referência (linha média, meridiano, sulco)", ch.to_model(ch.nipple[None])[0])
    v_line = np.arange(float(ch.to_chart(notch[None])[0, 1]) - 4, st.fold_height - 70, -2.5)
    midline = ch.to_model(np.c_[np.zeros(len(v_line)), v_line, skin_field(np.zeros(len(v_line)), v_line) + MARK_LIFT])
    add_tube(references, f"mamo_ref_midline{suffix}", "Linha média", midline, COLORS["reference"], 0.6)
    meridian_s = np.c_[np.zeros(200), np.linspace(-160.0, float(st.fold_s(0.0)), 200)]
    add_tube(references, f"mamo_ref_meridian{suffix}", "Meridiano da mama", pen.rest(*pen.path(meridian_s), MARK_LIFT), COLORS["reference"], 0.6)
    lo, hi = breast.fold_range
    fold_x = np.linspace((lo + 6 - st.um) * st.rho, (hi - 6 - st.um) * st.rho, 160)
    fold_line = np.c_[fold_x, st.fold_s(fold_x)]
    add_tube(references, f"mamo_ref_fold{suffix}", "Sulco inframamário", pen.rest(*pen.path(fold_line), MARK_LIFT), "#b91c1c", 0.6)

    # ---- techniques ---------------------------------------------------------------------------------------
    notch_chart = ch.to_chart(notch[None])[0]
    for technique, item in plan.items():
        key = case_key(technique, case)
        info = TECHNIQUES[technique]
        pts = item["points"]
        marking = f"mamo-marking-{key}"
        structure(marking, info["marking"], pen.at(pts["A"], 0.0)[0])
        lines = {name: pen.path(xs[::-1] if name == "sulco" else xs) for name, xs in item["lines"].items()}
        for line_name, path in lines.items():
            add_tube(marking, f"mamo_{key}_{line_name.replace(' ', '_').replace('ú', 'u')}", f"{info['label']}: {line_name}", pen.rest(*path, MARK_LIFT), COLORS["marking"])
        # a small cross on every named point
        for point_name, xs in pts.items():
            for n, (dx, ds) in enumerate(((1, 1), (1, -1))):
                arm = np.array([xs + np.array([dx, ds]) * t for t in np.linspace(-3.5, 3.5, 5)])
                add_tube(marking, f"mamo_{key}_ponto_{point_name}_{n}", f"{info['label']}: ponto {point_name}", pen.at(arm, MARK_LIFT + 0.2), COLORS["marking"], 0.6)
            notes = {**POINT_NOTES, **(RING_NOTES if info["skin"] == "ring" else {}), **({"A": A_RISEN} if a_risen else {})}
            points_out[f"mamo:{key}:{point_name}"] = {"rest": r4(pen.at(xs, MARK_LIFT)[0] * MM), "label": point_name, "note": notes[point_name]}
        pedicle, resection = item["pedicle"], item["resection"]
        if pedicle.volume > 0:
            structure(f"mamo-pedicle-{key}", f"Pedículo {info['pedicle']}", ch.to_model(pedicle.rest.mean(0)[None])[0])
            add_piece(f"mamo-pedicle-{key}", f"mamo_{key}_pediculo", f"Pedículo {info['pedicle']}", pedicle, COLORS["pedicle"], 0.88)
        structure(f"mamo-resection-{key}", f"Ressecção {info['resection']}" + (f" (pedículo {info['pedicle']})" if info["pedicle"] else ""), ch.to_model(resection.rest.mean(0)[None])[0])
        add_piece(f"mamo-resection-{key}", f"mamo_{key}_resseccao", f"Ressecção {info['resection']}", resection, COLORS["resection"], 0.82)
        # measurements, as a tape on the standing skin
        t = np.linspace(0, 1, 160)[:, None]
        notch_line = notch_chart[:2] + (st.skin(pts["A"][None])[0, :2] - notch_chart[:2]) * t
        notch_line = np.c_[notch_line, skin_field(notch_line[:, 0], notch_line[:, 1])]
        m = {
            "notchToAMm": round(pen.tape(ch.to_model(st.to_state(notch_line))), 0),
            "nippleRiseMm": round(pen.tape(pen.path(np.c_[np.zeros(60), np.linspace(0, item["nipple"][1], 60)])[0]), 0),
            "linesMm": {name: round(pen.tape(path), 0) for name, (path, *_) in lines.items()},
            "pedicleMl": round(pedicle.volume), "pedicleG": round(pedicle.volume * DENSITY), "pedicleStalkMl": round(pedicle.volume - pedicle.core_volume),
            "resectionMl": round(resection.volume), "resectionG": round(resection.volume * DENSITY),
            # (of the mound: what lies behind the surface the chest would have without the breast is in neither volume)
            "resectionPct": round(resection.mound_volume / mound_ml * 100),
            "leftMl": round(mound_ml - resection.mound_volume),
            "berrocal": bb.berrocal(resection.volume * DENSITY),
            "cut": sorted(name for name, value in cut.items() if value[technique]["insideMm"] >= 4.0 or value[technique]["incisions"] > 0),
            "kept": sorted(name for name, value in cut.items() if not (value[technique]["insideMm"] >= 4.0 or value[technique]["incisions"] > 0)),
        }
        if technique in design["pedicleDepthMm"]:
            m["pedicleDepthMm"] = design["pedicleDepthMm"][technique]
        if technique in design["septumMarginMm"]:
            m["septumMarginMm"] = design["septumMarginMm"][technique]
        if technique in design["flapMm"]:
            m["flapMm"] = design["flapMm"][technique]
        if technique in design["wedgeFlapMm"]:
            m["wedgeFlapMm"] = design["wedgeFlapMm"][technique]
        if "B" in pts:
            m["limbEndsApartMm"] = round(float(np.linalg.norm(lines["horizontal medial"][0][0] - lines["horizontal lateral"][0][0])), 0)
            m["horizontalMinusFoldMm"] = round(m["linesMm"]["horizontal medial"] + m["linesMm"]["horizontal lateral"] - m["linesMm"]["sulco"], 0)
        if "F" in pts:
            m["openingMm"] = m["linesMm"]["cúpula"]
        if info["skin"] == "ring":
            # skin taken between the areolotome's circle and the ring: above, below and beside the areola
            m["openingMm"] = m["linesMm"]["anel"]
            m["ringMarginsMm"] = {"top": round(float(item["nipple"][1]), 0), "bottom": RING_BELOW, "side": RING_SIDE}
        measures[technique] = m
        print(f"[{case}] {info['label']}: fúrcula–A {m['notchToAMm']:.0f} mm · subida do CAP {m['nippleRiseMm']:.0f} mm · linhas {m['linesMm']}")
        if pedicle.volume > 0:
            print(f"   pedículo {info['pedicle']}: {pedicle.volume:.0f} mL ≈ {m['pedicleG']} g, haste {m['pedicleStalkMl']} mL ({'fechada' if pedicle.closed else 'ABERTA'}, {len(pedicle.rest)} vértices, inverso {pedicle.residual:.3f} mm, {pedicle.lost} pela vizinhança)")
        print(f"   ressecção {info['resection']}: {resection.volume:.0f} mL ≈ {m['resectionG']} g = {m['resectionPct']}% do monte, Berrocal {m['berrocal']}; fica {m['leftMl']} mL ({'fechada' if resection.closed else 'ABERTA'}, {len(resection.rest)} vértices, inverso {resection.residual:.3f} mm, {resection.lost} pela vizinhança)")
        print(f"   secciona: {', '.join(m['cut']) or '—'}")

    out_bin = Path(str(OUT_BIN).format(suffix=suffix))
    out_json = design_path(case)
    out_bin.write_bytes(b"".join(blobs))
    out = {
        "version": 2, "source": SOURCE, "case": case, "state": case, "side": "op",
        # the content hash keeps the service worker (cache first) from serving an older binary with newer data
        "bin": f"models/hybrid/{out_bin.name}?v={hashlib.sha1(out_bin.read_bytes()).hexdigest()[:10]}", "byteLength": offset,
        "dimensions": {"areolaMm": AREOLA_D, "areolaNowMm": CASES[case]["areolaNowMm"], "limbMm": LIMB, "limbAngleDeg": T_ANGLE, "rimMm": RIM, "inferiorBaseMm": INFERIOR_BASE, "superiorThicknessMm": SUPERIOR_THICKNESS, "superomedialBaseMm": SUPEROMEDIAL_BASE, "leftOnFasciaMm": LEFT_ON_FASCIA, "flapMm": FLAP_THICKNESS, "centralThicknessMm": CENTRAL_THICKNESS, "minRiseMm": MIN_RISE, "densityGPerMl": DENSITY, "moundMl": round(mound_ml), "resultMl": CASES[case]["resultMl"], "aRisenMm": round(st.rise) if a_risen else 0},
        "design": design,
        "techniques": {case_key(key, case): {**TECHNIQUES[key], "technique": key, "measurements": measures[key]} for key in plan},
        "points": points_out,
        "structures": structures,
        "meshes": meshes,
        "geometry": {**tubes, **pieces_out},
    }
    out_json.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"wrote {out_json.relative_to(bb.ROOT)} ({out_json.stat().st_size / 1e3:.0f} kB) and {out_bin.relative_to(bb.ROOT)} ({offset / 1e3:.0f} kB)")
    if "--figures" in sys.argv:
        figures(st, front, plan, Path(sys.argv[sys.argv.index("--figures") + 1]) / case)


def figures(st: Standing, front: Front, plan: dict, out: Path) -> None:
    """Review renders: marking on the standing skin; pedicle and resection inside the see-through breast."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from pilot_mammaplasty import splat, tube

    out.mkdir(parents=True, exist_ok=True)
    ch = st.b.ch
    other = bb.Breast("contra", (ch.xc, ch.zc))
    skin_pos, skin_idx = bb.mesh(bb.SKIN)
    skin_pos = ch.to_model(st.to_state(ch.to_chart(skin_pos)))
    skin_pos = other.ch.to_model(bb.deform(other, other.ch.to_chart(skin_pos), only=st.k)[st.k])
    nac = [(ch.to_model(st.to_state(ch.to_chart(pos))), idx) for pos, idx in (bb.mesh(n) for n in bb.NAC_MESHES[ch.side].values())]
    skin_color, nac_color = (0.92, 0.74, 0.64), (0.55, 0.30, 0.24)
    centre = tuple(ch.to_model(st.to_state(ch.nipple[None]))[0] + np.array([8.0, 30.0, -30.0]))
    views = [(0, 0), (40, 0), (88, 0), (25, -45)]
    for key, item in plan.items():
        marks = [(*tube(st.model(st.skin(xs, lift=0.8)), radius=0.9), (0.1, 0.15, 0.7), 1.0) for name, xs in item["lines"].items()]
        surface = [(skin_pos, skin_idx, skin_color, 1.0)] + [(p, i, nac_color, 1.0) for p, i in nac]
        plt.imsave(out / f"mamoplastia-{key}-marcacao.png", np.hstack([splat(surface + marks, yaw, pitch, centre) for yaw, pitch in views]))
        pieces = [(item["pedicle"].model, item["pedicle"].faces, (0.25, 0.68, 0.42), 1.0), (item["resection"].model, item["resection"].faces, (0.88, 0.54, 0.18), 1.0)]
        layers = pieces + [(p, i, nac_color, 1.0) for p, i in nac] + marks + [(skin_pos, skin_idx, skin_color, 0.2)]
        plt.imsave(out / f"mamoplastia-{key}-pecas.png", np.hstack([splat(layers, yaw, pitch, centre) for yaw, pitch in views]))
        # the same pieces carried back by the app's map: rest positions pushed forward must land on the design
        again = ch.to_model(st.to_state(item["resection"].rest))
        print(f"   {key}: ida e volta da ressecção, erro máximo {np.abs(again - item['resection'].model).max():.3f} mm")
    print(f"figures in {out}")


if __name__ == "__main__":
    main()
