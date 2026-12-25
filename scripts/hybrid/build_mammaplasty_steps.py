#!/usr/bin/env python3
"""Tissue rearrangement of a reduction mammaplasty, step by step (docs/plano-mamoplastia.md, fase 4;
docs/plano-mamoplastia-tecnicas.md).

For each technique of build_mammaplasty.py and each case (bm.CASES: ptosis I to III, hypertrophies G3 and G4) this
script works out where every part of the operated breast goes, the patient standing, at the key frames of its schedule
(SCHEDULES):

  marcacao         the breast of the case with its marking, its measurements and the areolotome on its areola
  incisao          the same, the skin cut along the marking, the pedicle and the areola beyond the areolotome
                   de-epithelialised (free graft: the graft taken off)
  resseccao        the resection (and the skin over it) taken out
  transposicao     the pedicle carries the nipple-areola complex (and the vessels and nerves it keeps) to its new place,
                   turning on its base: in-between frames (transposicao:1, :2) put the way on an arc, not a chord
  closure stages   pillars, key stitch of the T, vertical suture, fold, areola - the order of each technique (the first
                   with a frame halfway into it); in Pitanguy's the skin closes over the areola, which is marked and let
                   out at the end. The last stage is the expected result. What is sutured to what is drawn: matched
                   edges in one colour, stitches

How (mammaplasty_result.py):
  * the skin of the breast is a mesh made in the rest chart, the lines of the marking among its edges;
  * the closure: where every point of the skin that stays goes when the pattern is sutured (areola edge round the
    areola, vertical limbs together under it, horizontal limbs onto the fold), solved in the rest chart;
  * the result: the breast that is left (mr.result_state): its mound has the volume left after the resection, its nipple
    sits 1.5 cm above the fold and its lower pole is round seen from the front (LOWER_POLE_RATIO). Its shape is given to
    the closed skin and to the tissue under it, which follows its skin; the pedicle is buried under the flaps except
    under the areola;
  * the pedicle, with its dermis and its vessels, is one soft piece (mammaplasty_pedicle.py): held where the technique
    leaves it attached, carried by the areola along its arc, bending and folding in between, in front of the chest wall,
    behind the areola and, as the breast closes, under the flaps;
  * the pillars and the flaps are the tissue that really stays beside the resection, soft pieces too
    (mammaplasty_flaps.py): their edges go with the skin that is sutured, the rest settles inside the closed breast and
    keeps its volume. What is held on the chest wall (Technique.anchor_of) does not slide: it only follows the breast as
    the result reshapes it (the map never moves the wall);
  * in every frame the pedicle, its dermis, the pillars and the vessels are kept behind the areola (keep_behind for the
    vertices, clear_front for the long triangles that still cross in front of it).

Outputs (per case; ptosis II without suffix, the others with -p1, -p3, -g3, -g4):
  src/data/mammaplastySteps<-case>.json                structures, meshes, frames, measurements before and after
  public/models/hybrid/mammaplasty-<tecnica><-case>.bin per technique: positions of every mesh at its key frames
                                                        (uint16, quantised over the technique's box) and indices

Usage: python3 scripts/hybrid/build_mammaplasty_steps.py [--case g3 [--technique wise]] [--figures DIR]   (after build_mammaplasty.py)
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, MultiPoint, Polygon, box
from shapely.ops import unary_union
from scipy.linalg import solve_banded
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).parent))
import build_breast as bb  # noqa: E402
import build_habitus as bh  # noqa: E402
import build_mammaplasty as bm  # noqa: E402
from build_mammaplasty import biggest  # noqa: E402
import mammaplasty_flaps as mf  # noqa: E402
import mammaplasty_pedicle as mp  # noqa: E402
import mammaplasty_result as mr  # noqa: E402
import nipple_areola as na  # noqa: E402
from soft_piece import given_way  # noqa: E402
from surface import Surface  # noqa: E402

OUT_JSON = bb.ROOT / "src/data/mammaplastySteps{suffix}.json"
OUT_BIN = bb.ROOT / "public/models/hybrid/mammaplasty-{key}.bin"
MM = bb.MM
# How far every group of the closure has gone at each key frame (0 open, 1 sutured). "global": all the skin that stays
# and the pedicle as it is covered; "deep": pillars or flaps; "T": B and C on the middle of the fold (key stitch);
# "vertical", "fold", "areola": the suture lines. Before the closure nothing has moved; ONE is the result.
ZERO = {"global": 0.0, "deep": 0.0, "T": 0.0, "vertical": 0.0, "fold": 0.0, "areola": 0.0}
ONE = {key: 1.0 for key in ZERO}
# In-between frames ("<id>:<k>", no view of their own): the transposition turns the pedicle on its base along an arc,
# which the viewer, interpolating key frames linearly, would otherwise cut short as a chord (the pedicle shrinking on the
# way); a free graft comes back to its bed from in front of it.
SUB = 2
TRANSPOSITION = [(f"transposicao:{k}", "Transposição do complexo areolopapilar", ZERO) for k in range(1, SUB + 1)] + [("transposicao", "Transposição do complexo areolopapilar", ZERO)]
OPENING = [
    ("marcacao", "Marcação", ZERO),
    ("incisao", "Incisão e desepitelização", ZERO),
    ("resseccao", "Ressecção", ZERO),
    *TRANSPOSITION,
]
SCHEDULES = {
    "pitanguy": OPENING + [
        ("pilares", "Pilares", {"global": 0.3, "deep": 1.0, "T": 0.45, "vertical": 0.4, "fold": 0.35, "areola": 0.4}),
        ("vertical", "Ponto em T e sutura vertical", {"global": 0.6, "deep": 1.0, "T": 1.0, "vertical": 1.0, "fold": 0.65, "areola": 0.7}),
        ("sulco", "Sutura no sulco: pele fechada", ONE),
        ("marca-areola", "Marcação da nova aréola", ONE),
        ("abertura", "Abertura da aréola e exteriorização", ONE),
    ],
    "wise": OPENING + [
        ("ponto-t", "Ponto em T", {"global": 0.3, "deep": 0.6, "T": 1.0, "vertical": 0.45, "fold": 0.45, "areola": 0.3}),
        ("vertical", "Sutura vertical", {"global": 0.55, "deep": 0.9, "T": 1.0, "vertical": 1.0, "fold": 0.65, "areola": 0.55}),
        ("sulco", "Sutura no sulco", {"global": 0.75, "deep": 1.0, "T": 1.0, "vertical": 1.0, "fold": 1.0, "areola": 0.75}),
        ("areola", "Sutura da aréola", ONE),
    ],
    "vertical": OPENING + [
        ("pilares", "Pilares", {"global": 0.3, "deep": 1.0, "T": 0.0, "vertical": 0.4, "fold": 0.0, "areola": 0.35}),
        ("vertical", "Sutura vertical", {"global": 0.65, "deep": 1.0, "T": 0.0, "vertical": 1.0, "fold": 0.0, "areola": 0.7}),
        ("areola", "Sutura da aréola", ONE),
    ],
    # periareolar: the ring is only de-epithelialised, the wedge leaves through its lower half, the gland is closed and
    # the purse-string suture brings the ring to the areola
    "periareolar": [
        ("marcacao", "Marcação", ZERO),
        ("incisao", "Desepitelização do anel", ZERO),
        ("resseccao", "Ressecção em cunha", ZERO),
        *[(fid, "Montagem da glândula", f) for fid, _, f in TRANSPOSITION],
        ("round-block", "Cerclagem (round block)", {"global": 0.55, "deep": 1.0, "T": 0.0, "vertical": 0.0, "fold": 0.0, "areola": 0.55}),
        ("areola", "Sutura da aréola", ONE),
    ],
    # free nipple graft: the graft is taken at the incision, the lower pole is amputated, the flaps are closed as an
    # inverted T and the graft is laid on a de-epithelialised bed at the apex of the cone (no transposition)
    "thorek": [
        ("marcacao", "Marcação", ZERO),
        ("incisao", "Incisão e coleta do enxerto", ZERO),
        ("resseccao", "Amputação do polo inferior", ZERO),
        ("ponto-t", "Ponto em T", {"global": 0.3, "deep": 0.6, "T": 1.0, "vertical": 0.45, "fold": 0.45, "areola": 0.3}),
        ("vertical", "Sutura vertical", {"global": 0.55, "deep": 0.9, "T": 1.0, "vertical": 1.0, "fold": 0.65, "areola": 0.55}),
        ("sulco", "Sutura no sulco: pele fechada", ONE),
        ("leito", "Leito do enxerto", ONE),
        ("enxerto:1", "Enxertia do complexo areolopapilar", ONE),
        ("enxerto", "Enxertia do complexo areolopapilar", ONE),
    ],
}
SCHEDULES["lejour"] = SCHEDULES["vertical"]  # same skin pattern and closure, another pedicle
SCHEDULES["orlando"] = SCHEDULES["wise"]


def halfway_into_closure(schedule: list) -> list:
    """The schedule with an in-between frame halfway into the first stage of the closure (the stage that moves the
    pillars and the skin the furthest: in one linear step they would swell and cut corners)."""
    ids = [fid for fid, _, _ in schedule]
    first = max(i for i, fid in enumerate(ids) if fid in ("resseccao", "transposicao")) + 1
    fid, label, f = schedule[first]
    half = {key: 0.5 * value for key, value in f.items()}
    return schedule[:first] + [(f"{fid}:1", label, half)] + schedule[first:]


SCHEDULES = {kind: halfway_into_closure(schedule) for kind, schedule in SCHEDULES.items()}
# lines of the marking that border the skin that stays, by suture group, for each skin pattern (bm.TECHNIQUES[...]["skin"])
LINE_GROUPS = {
    "t": {"edge": "areola", "med": "vertical", "lat": "vertical", "bd": "fold", "ce": "fold"},
    "keyhole": {"arc": "areola", "med": "vertical", "lat": "vertical", "bd": "fold", "ce": "fold"},
    "dome": {"dome": "areola", "med": "vertical", "lat": "vertical"},
    "ring": {"ring": "areola"},
}
SIDE_LINES = {"medial": ("med", "bd"), "lateral": ("lat", "ce")}  # those sutured over the pillar (or flap) of each side
OPENING_LINE = {"t": "edge", "keyhole": "arc", "dome": "dome", "ring": "ring"}  # the line sutured round the areola
FLAP_TECHNIQUES = ("wise", "orlando", "thorek")  # what stays beside the pattern is a skin flap, not a pillar
# the areola of each case on the standing skin, stretched by the hypertrophy: bm.CASES[case]["areolaNowMm"]
AREOLA_NEW = bm.AREOLA_D  # mm, the areolotome: diameter of the new areola
INSET = 9.0  # mm: in Pitanguy's technique the nipple-areola complex (its nipple stands 7.5 mm proud) and the pedicle
# under it wait this deep under the closed skin until the areola is opened
STITCH_STEP = 8.0  # mm between two stitches of a suture line
T_RADIUS = 10.0  # mm of the lines round B and C that the key stitch closes
# The lower pole of the result seen from the front, for each skin pattern: its width, half way down, over its length, from the
# level of the nipple to its lowest point (mr.lower_pole). A half circle has 1.73; above 2 it looks boxy; the means measured
# after an operation are 2.05 for an inverted T and 1.9 for a vertical scar (Swanson 2013, doi:10.1097/GOX.0000000000000034).
# The vertical pillar is then what that lower pole gives.
LOWER_POLE_RATIO = {"t": 2.05, "keyhole": 2.05, "ring": 2.05, "dome": 1.9}
# States solved by the last build ({key: state}, read by write_case): solving one takes half a minute, checking it a second.
# `--solve` works them all out again.
KNOWN_RESULTS: dict[str, dict] = {}
# mm of pedicle round the areola that the transposition carries with it, rigidly (the dermal collar): at least COLLAR,
# and COLLAR_SHARE of the way the nipple goes (a long way leaves a wider ring of tissue behind, which would bunch up)
COLLAR = 12.0
COLLAR_SHARE = 0.22
BEHIND = 0.6  # mm: pedicle, dermis and vessels under the areola stay at least this far behind it
UNDER_AREOLA = 1.0  # mm that the dermis goes on under the border of the old areola, which covers the pedicle inside it
ANCHOR_FADE = 25.0  # mm over which the hold of the chest wall on a pedicle fades (anchor_of)
PEDICLE_OPACITY = 0.62  # the pedicle is drawn see-through (its vessels inside), the other pieces opaque
GRAFT_HOVER = 40.0  # mm in front of its bed that a free graft passes on its way back
NIPPLE_ABOVE_FOLD = 15.0  # mm, the new nipple in the standing result: a little above point A, the projection of the fold
# mm of trunk skin round the breast outline over which the result fades into the skin that stays (the large breasts
# change their outline more: a wider skirt)
SKIRTS = {"ptose-1": 15.0, "ptose-2": 15.0, "ptose-3": 20.0, "g3": 25.0, "g4": 25.0}
AREOLA_R = 13.2  # mm, the areola of the model in the rest chart (its radius on the skin)
# The skin and the pillars are halved (up to `rounds` times) where an edge leaves the surface by more than `chordMm` or is
# longer than `longestMm`, standing or in the result, down to edges of `shortestMm`; the skin also where its light is off by
# more than `lightDeg`, across the triangles turned more than `turnDeg` from it, down to half of that size; of a pillar, only
# its outer face (less than `outerMm` under the skin)
REFINE = {"chordMm": 0.5, "longestMm": 16.0, "shortestMm": 3.0, "lightDeg": 12.0, "turnDeg": 25.0, "outerMm": 2.0, "rounds": 9}
PILLAR_THINNEST = 8.0  # mm: thinner sheets (the layer left on the fascia under a wedge) are not part of a pillar
BURY = bm.FLAP_THICKNESS  # the pedicle goes this deep under the flaps, except under the areola
SCAR_RADIUS = 0.55
TUBE_SIDES = 6  # of a vessel or nerve
# mm: a branch leaves with the specimen as far as it lies in it, or right under the skin that leaves with it, this close to
# it; pieces of a branch shorter than that go with what is round them
LEAVES = {"besideMm": 3.0, "shortestMm": 6.0}
# mm: a branch is followed in points this far apart at rest and, where a ptotic breast stretches it, standing; it gives along
# this much of its length where two tissues part; its tube has a ring wherever the line between two would leave it by this
# much, and never less than one every so many
THREAD = {"restMm": 1.5, "standingMm": 3.0, "giveMm": 8.0, "offMm": 0.12, "apartMm": 12.0}
SCAR_LIFT = 0.45
# mm: the excised skin and the resection leave the breast together (one specimen): a little forwards, then medially and
# down, to lie below the breast and in front of the epigastrium, where the frontal views of the steps see it whole
OUT_OFFSET = {"radial": 30.0, "medial": 65.0, "down": 95.0}  # for the specimen of ptosis II; larger ones go further
OUT_REFERENCE_ML = 180.0  # the specimen those offsets were made for (they grow with its cube root)
# mm: a free graft waits here (forwards, laterally and up from the breast) between its harvest and the grafting
GRAFT_ASIDE = {"radial": 60.0, "lateral": 75.0, "up": 55.0}
COLORS = {
    "skin": "#e7b8a0", "excised": "#e9a27f", "dermis": "#d97a82", "nac": "#9b5a47", "areola-ring": "#b07a64",
    "pedicle": "#3fae6b", "resection": "#e08a2e", "pillar-medial": "#4f7fd6", "pillar-lateral": "#9a6fd6", "scar": "#7d2f32",
    "marking": "#2536a8", "measure": "#f59e0b", "artery": "#d32f2f", "nerve": "#f5d547", "artery-cut": "#8d3b3b", "nerve-cut": "#a8944a",
}
# one colour per suture: the two edges that meet and the stitches between them
SEAM_COLORS = {"T": "#f97316", "vertical": "#facc15", "fold-medial": "#22d3ee", "fold-lateral": "#a3e635", "areola": "#f472b6", "deep": "#818cf8"}


# --------------------------------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------------------------------
def opened(shape, width: float):
    """A shape without what of it is thinner than `width` mm, its corners as they were (and a hair wider, so that where it
    is clipped by another no thread is left between the two)."""
    return shape.buffer(-width / 2, join_style="mitre").buffer(width / 2 + 0.02, join_style="mitre")


def inside(region, pattern, tolerance: float = 1.5, ease: float = 8.0):
    """A region carried by another route than the pattern, clipped to it. Where its border runs along the pattern (within
    `tolerance`) it goes over to the border of the pattern, or the two nearly coincident lines would fill the mesh with
    slivers; and it has no part thinner than that. Where it leaves the pattern again it does so in a slope, not in a step:
    its notches are filled to a radius of `ease` mm."""
    def clip(region, tolerance: float):
        region = pattern.difference(opened(pattern.difference(region), tolerance))
        return pattern.intersection(opened(region, tolerance)).buffer(0)

    region = clip(region, tolerance)
    eased = unary_union([region, region.buffer(ease, quad_segs=6).buffer(-ease, quad_segs=6)])
    return clip(eased.simplify(0.05), 0.2 * tolerance)


def part_outside(line: LineString, region) -> np.ndarray:
    """The longest piece of a polyline outside a region, oriented as the line."""
    rest = line.difference(region)
    piece = max(getattr(rest, "geoms", [rest]), key=lambda g: g.length)
    coords = np.array(piece.coords)
    start = np.array(line.coords[0])
    if np.linalg.norm(coords[-1] - start) < np.linalg.norm(coords[0] - start):
        coords = coords[::-1]
    return coords


def smooth01(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


# --------------------------------------------------------------------------------------------------
# one technique
# --------------------------------------------------------------------------------------------------
class Technique:
    def __init__(self, kind: str, case: str, item: dict, st, front: bm.Front, inverse: bm.Inverse, rest: mr.Rest, mound_ml: float) -> None:
        # kind: the technique (bm.TECHNIQUES); skin: its skin pattern; key: its name in this case (the names of meshes and
        # structures); graft: the nipple-areola complex travels as a free graft (no pedicle)
        self.kind, self.case, self.key = kind, case, bm.case_key(kind, case)
        self.skin, self.graft = bm.TECHNIQUES[kind]["skin"], bool(item.get("graft"))
        self.seam_top = None
        self.item, self.st, self.front, self.inverse, self.rest = item, st, front, inverse, rest
        self.breast = st.b
        self.ch = st.b.ch
        self.removed_ml = item["resection"].mound_volume
        self.result = self.solve_result(mound_ml - self.removed_ml)
        # the new areola: the line of the rest chart that the result shapes into a circle of the areolotome's size; the
        # opening of the pattern is sutured round it
        self.areola = self.areola_rim(AREOLA_NEW)
        self.areola_r = self.areola.mean
        lines = {name: rest.carry(xs) for name, xs in item["lines"].items()}
        self.regions_and_lines(lines)
        self.skirt = SKIRTS[case]
        self.patch = mr.SkinPatch(rest, [("nac", self.areola.region(0.6)), ("dermis", self.dermis), ("excised", self.pattern), ("stay", None)], self.named, skirt=self.skirt)
        self.closure = mr.Closure(self.patch, ("stay",), self.targets, self.areola, seam="seam" if "seam" in self.named else None, seam_top=self.seam_top)
        # the core of the pedicle (its stalk, held on the wall, does not swing)
        pedicle_rest = item["pedicle"].rest[item["pedicle"].core]
        self.anchor_region = item["pedicle"].anchor
        rho = np.hypot(*rest.iso(pedicle_rest[:, :2]).T) if len(pedicle_rest) else np.zeros(1)
        # how far the nipple goes in the operation (standing breast to result), and the collar it takes along
        nipple_now = self.ch.to_model(bb.deform(self.breast, self.ch.nipple[None], only=st.k)[st.k])[0]
        nipple_then = self.ch.to_model(mr.state_map(self.breast, self.ch.nipple[None], self.result))[0]
        self.collar = max(COLLAR, COLLAR_SHARE * float(np.linalg.norm(nipple_then - nipple_now)))
        self.reach = max(float(np.percentile(rho, 98)), self.areola_r + self.collar + 10)  # how far the pedicle reaches from the nipple
        # the pivot of the transposition: the base of the pedicle (its points the swing leaves where they are); a free
        # graft, or a pedicle that all moves, turns about the chest wall behind the nipple
        self.pivot = self.ch.to_model(np.array([[st.um, 0.0, float(st.b.base(np.array([st.um]), np.array([0.0]))[0])]]))[0]
        if len(pedicle_rest):
            iso_p = rest.iso(pedicle_rest[:, :2])
            rho_p = np.hypot(iso_p[:, 0], iso_p[:, 1])
            base_p = st.b.base(pedicle_rest[:, 0], pedicle_rest[:, 1])
            t_p = np.clip((pedicle_rest[:, 2] - base_p) / np.maximum(st.skin_r(pedicle_rest[:, 0], pedicle_rest[:, 1]) - base_p, 0.5), 0, 1)
            inner = self.areola_r + self.collar
            w_p = smooth01(1 - (rho_p - inner) / max(self.reach - inner, 8.0)) * smooth01(t_p / 0.6)
            still = w_p < 0.15
            if still.sum() >= 12:
                self.pivot = self.ch.to_model(bb.deform(self.breast, pedicle_rest[still], only=st.k)[st.k]).mean(0)
        self.field = self.displacement_field()
        self.refine_skin()
        self.field = self.displacement_field()

    def refine_skin(self) -> None:
        """Halves the edges of the skin patch where the skin bends more than its triangles follow, standing or in the
        result (mr.off_course). The patch is meshed in the rest chart, evenly; the result stretches it unevenly: the last
        millimetres of skin above a horizontal incision, sutured to the fold, become the whole underside of the breast,
        which one row of triangles up to 6 cm long would cut into a saw."""
        patch, closure, st, rest = self.patch, self.closure, self.st, self.rest
        before, limits = len(patch.iso), (REFINE["chordMm"], REFINE["longestMm"], REFINE["shortestMm"])

        def chart(iso: np.ndarray) -> np.ndarray:
            uv = rest.uv(iso)
            return np.c_[uv, st.skin_r(uv[:, 0], uv[:, 1]) + patch.lift]

        # every region where the operation takes it: the plane points of its vertices and the surface made from them
        surfaces = {
            "stay": lambda iso: self.skin_final(chart(iso)),
            "nac": lambda iso: self.skin_final(chart(iso)),
            "dermis": lambda iso: self.final(chart(iso), "pedicle", buried=False),
            "excised": None,
            "skirt": None,
        }

        def closed() -> np.ndarray:
            goal = np.full((len(patch.iso), 2), np.nan)
            goal[closure.vertices] = closure.target_iso
            return goal

        def middle(label: str, places: np.ndarray) -> np.ndarray:
            """Plane point in the middle of the two ends of every edge: the skin that stays closes round the areola."""
            return self.areola.middle(places) if label == "stay" else places.mean(1)

        def swap() -> None:
            goal = closed()
            standing = lambda iso: self.standing(chart(iso))  # noqa: E731
            upright = mr.surface_normals(standing, patch.iso)
            for label, surface in surfaces.items():
                used = np.unique(patch.tri[patch.label == label])
                spaces, normals, planes = [patch.standing], [upright], [lambda tri: mr.signed_areas(patch.iso, tri)]
                if surface is not None and len(used):
                    source = np.nan_to_num(goal if label == "stay" else patch.iso)
                    there, turned = np.zeros((len(patch.iso), 3)), np.zeros((len(patch.iso), 3))
                    there[used], turned[used] = surface(source[used]), mr.surface_normals(surface, source[used])
                    areas = self.areola.areas if label == "stay" else mr.signed_areas
                    spaces, normals, planes = [*spaces, there], [*normals, turned], [*planes, lambda tri, areas=areas, source=source: areas(source, tri)]
                patch.swap(label, spaces, normals, planes)
            closure.renewed(goal)

        for _ in range(REFINE["rounds"]):
            swap()
            edges, of_tri = mr.unique_edges(patch.tri)
            ask = np.zeros(len(edges))

            def survey(faces: np.ndarray, source: np.ndarray, surface, label: str = "") -> None:
                """What the edges of `faces` need where `surface` takes the plane points `source` of the vertices."""
                if not len(faces):
                    return
                tri, own = patch.tri[faces], np.unique(of_tri[faces])
                there = np.full((len(patch.iso), 3), np.nan)
                used = np.unique(tri)
                there[used] = surface(source[used])
                ask[own] = np.maximum(ask[own], mr.off_course(there[edges[own]], surface(middle(label, source[edges[own]])), *limits))
                turned, longest = mr.off_face(there, source, tri, surface, REFINE["shortestMm"] / 2, REFINE["lightDeg"], REFINE["turnDeg"])
                np.maximum.at(ask, of_tri[faces, longest], turned)

            goal = closed()
            survey(np.arange(len(patch.tri)), patch.iso, lambda iso: self.standing(chart(iso)))
            for label, surface in surfaces.items():
                if surface is not None:
                    survey(np.nonzero(patch.label == label)[0], goal if label == "stay" else patch.iso, surface, label)
            marked = ask > 1.0
            if not marked.any():
                break
            closure.halved(patch.halve(edges, of_tri, marked, ask))
        else:
            swap()
        self.refined = (before, len(patch.iso))

    def refine_piece(self, piece, carried) -> tuple[np.ndarray, np.ndarray]:
        """A pillar with the edges of its outer face halved as those of the skin over it (refine_skin), or its long
        triangles would come out of that skin: (standing, triangles). `carried(points)`: where its points are in the result.
        New vertices keep their depth under the skin. The deep faces, inside the breast, stay as they are."""
        st, limits = self.st, (REFINE["chordMm"], REFINE["longestMm"], REFINE["shortestMm"])
        q, tri = piece.rest, piece.faces
        k0, end = piece.model, carried(piece.model)
        # vertices of the crease behind the pouch whose rest place is only that of their neighbours (Piece.rest)
        loose = np.linalg.norm(self.standing(q) - k0, axis=1) > 0.3
        for _ in range(REFINE["rounds"]):
            edges, of_tri = mr.unique_edges(tri)
            under = st.skin_r(q[:, 0], q[:, 1]) - q[:, 2]  # how deep under the skin
            half = q[edges].mean(1)
            half[:, 2] = st.skin_r(half[:, 0], half[:, 1]) - under[edges].mean(1)
            half_k0 = self.standing(half)
            astray = loose[edges].any(1)
            half_k0[astray] = k0[edges[astray]].mean(1)
            half_end = carried(half_k0)
            ask = np.maximum(mr.off_course(k0[edges], half_k0, *limits), mr.off_course(end[edges], half_end, *limits))
            marked = (ask > 1.0) & (under[edges] < REFINE["outerMm"]).all(1)
            if not marked.any():
                break
            tri, _ = mr.halve_edges(tri, of_tri, marked, ask, len(q))
            q, k0, end = np.vstack([q, half[marked]]), np.vstack([k0, half_k0[marked]]), np.vstack([end, half_end[marked]])
            loose = np.r_[loose, astray[marked]]
        return k0, tri

    def solve_result(self, volume_ml: float) -> dict:
        """The breast that is left: that volume, the nipple NIPPLE_ABOVE_FOLD over the fold, a round lower pole
        (LOWER_POLE_RATIO). It is the state of the last build as long as that is still a solution."""
        wanted = volume_ml, NIPPLE_ABOVE_FOLD, LOWER_POLE_RATIO[self.skin]
        known = KNOWN_RESULTS.get(self.key)
        return known if known is not None and mr.solved(self.breast, known, *wanted) else mr.result_state(self.breast, *wanted)

    def inset(self, q: np.ndarray) -> np.ndarray:
        """Pitanguy: rest chart points pushed in under the new areola, where the closed skin covers the nipple-areola
        complex until the areola is opened (identity elsewhere and in the other techniques)."""
        if self.kind != "pitanguy":
            return q
        beyond = self.areola.beyond(self.rest.iso(q[:, :2]))
        out = q.copy()
        # what is held on the wall (anchor_of) stays where it is
        out[:, 2] -= INSET * (1 - smooth01(beyond / 22.0)) * (1 - self.anchor_of(q))
        return out

    def anchor_of(self, q: np.ndarray) -> np.ndarray:
        """How firmly each point of the pedicle (rest chart q) is held where it is, from 0 (it goes with its skin and the
        areola) to 1 (on the chest wall: the closure does not slide it and the transposition does not swing it). Held:
        the stalk and the root of an inferior pedicle, where it is attached to the wall, fading over ANCHOR_FADE mm into
        the pedicle, which is free beyond (dissected, it turns on its base); a central pedicle, which is not lifted off
        the wall, also keeps all its deep layer. Never held: the skin and the dermis on the pedicle, which close with the
        skin round them, and the collar of tissue round the areola, which goes with it."""
        u, v, r = q[:, 0], q[:, 1], q[:, 2]
        base = self.breast.base(u, v)
        t = np.clip((r - base) / np.maximum(self.st.skin_r(u, v) - base, 0.5), 0, 1)
        collar = 1 - smooth01((self.areola.beyond(self.rest.iso(q[:, :2])) - self.collar) / 10.0)
        held = np.zeros(len(q))
        if not self.anchor_region.is_empty:
            uv = bb.deform(self.breast, q, only=self.st.k)[self.st.k][:, :2]
            beyond = shapely.distance(self.anchor_region, shapely.points(uv))
            held = np.where(beyond <= 0.0, 1.0, (1 - smooth01(beyond / ANCHOR_FADE)) * (1 - collar))
        if self.kind == "periareolar":
            held = np.maximum(held, 1 - smooth01(t / 0.45))
        return held * (1 - smooth01((t - 0.88) / 0.1))

    def areola_rim(self, diameter: float) -> mr.Rim:
        """The line of the rest chart that the result shows as a circle `diameter` mm across, round the nipple, seen along
        the axis of the areola. (A circle of the chart comes out oval: the breast that droops and grows stretches the
        skin more one way than the other, by half in G3 and G4.)"""
        def result(iso: np.ndarray) -> np.ndarray:
            uv = self.rest.uv(iso)
            return self.skin_final(np.c_[uv, self.st.skin_r(uv[:, 0], uv[:, 1])])

        theta = np.linspace(-np.pi, np.pi, 180, endpoint=False)
        ray = np.c_[np.sin(theta), np.cos(theta)]
        nipple = result(np.zeros((1, 2)))[0]
        radius = np.full(len(theta), AREOLA_R)
        for _ in range(20):
            arm = result(radius[:, None] * ray) - nipple
            axis = np.cross(arm, np.roll(arm, -1, axis=0)).sum(0)
            axis /= np.linalg.norm(axis)
            away = np.linalg.norm(arm - (arm @ axis)[:, None] * axis, axis=1)
            radius *= diameter / 2 / away
            if np.abs(away - diameter / 2).max() < 0.02:
                break
        return mr.Rim(theta, radius)

    # ---- regions of the skin, in the isotropic rest chart -------------------------------------------------------
    def regions_and_lines(self, lines: dict) -> None:
        rest, item = self.rest, self.item
        key = self.skin
        if key == "ring":
            # periareolar: the whole ring is de-epithelialised and closes round the areola; below it the skin that stays
            # is cut along the meridian only for the solution (a seam, as below the vertical pattern)
            ring = lines["anel"]
            ring[-1] = ring[0]
            self.pattern = Polygon(ring).buffer(0)
            self.dermis = self.pattern
            bottom = np.array([0.0, float(np.interp(self.st.um, self.st.us, self.st.V[:, -1]))])
            seam = np.array([[0.0, float(ring[0, 1])], bottom + [0, 0.5]])
            self.seam_top = float(abs(ring[0, 1]))
            self.named = {"ring": ring, "seam": seam}
            self.targets = {"ring": lambda f: (-np.pi + 2 * np.pi * f, 0.0)}
            self.fold_ends = None
        elif key == "keyhole":
            arc, med, lat, bd, ce = (lines[k] for k in ("fechadura", "ramo medial", "ramo lateral", "horizontal medial", "horizontal lateral"))
            bd[-1], ce[-1] = rest.snap(bd[-1]), rest.snap(ce[-1])
            fold = rest.outline_between(ce[-1], bd[-1], below=True)
            self.pattern = Polygon(np.vstack([arc, lat, ce, fold[1:-1], bd[::-1], med[::-1]])).buffer(0)
            self.dermis = biggest(inside(self.pedicle_skin(item), self.pattern))
            self.named = {"arc": arc, "med": med, "lat": lat, "bd": bd, "ce": ce}
            self.targets = {
                "arc": lambda f: (-np.pi + 2 * np.pi * f, 0.0),
                "med": lambda f: (-np.pi, f),
                "lat": lambda f: (np.pi, f),
                "bd": mr.horizontal_target(rest, -1, bd, bd[-1], blend=(0.5, 1.5)),
                "ce": mr.horizontal_target(rest, 1, ce, ce[-1], blend=(0.5, 1.5)),
            }
            self.fold_ends = (bd[-1], ce[-1])
        elif key == "t":
            med, lat, bd, ce = (lines[k] for k in ("ramo medial", "ramo lateral", "horizontal medial", "horizontal lateral"))
            bd[-1], ce[-1] = rest.snap(bd[-1]), rest.snap(ce[-1])
            fold = rest.outline_between(ce[-1], bd[-1], below=True)
            self.pattern = Polygon(np.vstack([lat, ce, fold[1:-1], bd[::-1], med[::-1]])).buffer(0)
            # the superior pedicle: from the areola up to the new areola site round A, de-epithelialised (free graft: only
            # the site round A, outside the pattern: the bed of the graft)
            self.dermis = self.pedicle_skin(item)
            if self.graft:
                self.dermis = biggest(self.dermis.difference(self.pattern).buffer(0))
            edge = biggest(self.dermis.exterior.difference(self.pattern.buffer(1e-3)))
            edge = np.array(edge.coords)
            if edge[0, 0] > edge[-1, 0]:
                edge = edge[::-1]
            med_out = part_outside(LineString(med), self.dermis.buffer(1e-3))
            lat_out = part_outside(LineString(lat), self.dermis.buffer(1e-3))
            self.named = {"edge": edge, "med": med_out, "lat": lat_out, "bd": bd, "ce": ce}
            self.targets = {
                "edge": lambda f: (-np.pi + 2 * np.pi * f, 0.0),
                "med": lambda f: (-np.pi, f),
                "lat": lambda f: (np.pi, f),
                "bd": mr.horizontal_target(rest, -1, bd, bd[-1], blend=(0.5, 1.5)),
                "ce": mr.horizontal_target(rest, 1, ce, ce[-1], blend=(0.5, 1.5)),
            }
            self.fold_ends = (bd[-1], ce[-1])
        else:  # vertical
            dome, med, lat = (lines[k] for k in ("cúpula", "ramo medial", "ramo lateral"))
            self.pattern = Polygon(np.vstack([dome, lat, med[::-1]])).buffer(0)
            self.dermis = biggest(inside(self.pedicle_skin(item), self.pattern))
            f_point = (med[-1] + lat[-1]) / 2
            bottom = np.array([0.0, float(np.interp(self.st.um, self.st.us, self.st.V[:, -1]))])
            seam = np.array([[0.0, f_point[1]], bottom + [0, 0.5]])
            below = float(self.areola(np.pi))
            tau_f = (abs(f_point[1]) - below) / (abs(bottom[1]) - below)
            self.named = {"dome": dome, "med": med, "lat": lat, "seam": seam}
            self.targets = {
                "dome": lambda f: (-np.pi + 2 * np.pi * f, 0.0),
                "med": lambda f: (-np.pi, f * tau_f),
                "lat": lambda f: (np.pi, f * tau_f),
            }
            self.fold_ends = None
        self.pattern = self.pattern.intersection(rest.domain).buffer(0)
        self.dermis = self.dermis.intersection(rest.domain).buffer(0)

    def pedicle_skin(self, item: dict) -> Polygon:
        """The skin a pedicle keeps, only de-epithelialised, in isotropic rest coordinates: the areola with its rim and the
        base (its line on the pattern, or the site of the new areola), with their common tangents, all on the skin itself: of
        an areola that looks down the front does not show the lower part. That of an inferior pedicle is, from the lower
        border of the rim down to the fold, the band of the design (Planner.skin_band); above it the band, as wide as the
        tissue, would stick out beside the areola."""
        rest = self.rest
        lines = rest.iso(self.st.skin(np.vstack(item["pedicleSkin"]))[:, :2])
        if "skinBand" not in item:
            return MultiPoint(lines).convex_hull
        band, low = Polygon(rest.iso(item["skinBand"])).buffer(0), float(lines[:, 1].min())
        x0, y0, x1, _ = band.bounds
        neck = unary_union([MultiPoint(lines), band.intersection(box(x0, low - 0.5, x1, low))]).convex_hull
        return biggest(unary_union([neck, band.intersection(box(x0, y0, x1, low))]).buffer(0))

    # ---- displacement of the rest chart under the closure, everywhere on the breast ---------------------------
    def displacement_field(self):
        """Closure displacement of the skin that stays; zero on the areola; harmonic over the pattern and the pedicle
        (which follow the skin round them: a pedicle based on the upper pole folds as that pole comes down)."""
        patch, closure = self.patch, self.closure
        n = len(patch.iso)
        values = np.zeros((n, 2))
        fixed = np.zeros(n, bool)
        values[closure.vertices] = closure.target_iso - closure.iso
        fixed[closure.vertices] = True
        nac = np.unique(patch.faces("nac"))
        values[nac] = 0.0
        fixed[nac] = True
        self.field_values = mr.mean_value_solve(patch.standing, patch.tri, fixed, values)
        return mr.interpolator(patch.iso, patch.tri, self.field_values)

    # ---- maps -------------------------------------------------------------------------------------------------
    def standing(self, rest_chart: np.ndarray) -> np.ndarray:
        return self.ch.to_model(bb.deform(self.breast, rest_chart, only=self.st.k)[self.st.k])

    def final(self, rest_chart: np.ndarray, role: str, buried: bool = True) -> np.ndarray:
        """Model positions (mm) in the result of rest chart points: skin that stays, pillar, pedicle. A pedicle goes with
        the closure of its skin only as far as it is free (anchor_of): what is held keeps its place on the chest wall and
        only follows the breast as it changes shape (the map of the result, which never moves the wall)."""
        st, breast, rest = self.st, self.breast, self.rest
        u, v, r = rest_chart[:, 0], rest_chart[:, 1], rest_chart[:, 2]
        base = breast.base(u, v)
        depth_rest = np.maximum(st.skin_r(u, v) - base, 0.5)
        t = np.clip((r - base) / depth_rest, 0, 1.2)
        iso = rest.iso(np.c_[u, v])
        free = 1 - self.anchor_of(rest_chart) if role == "pedicle" else np.ones(len(iso))
        moved = iso + free[:, None] * self.field(iso)
        uv2 = rest.uv(moved)
        base2 = breast.base(uv2[:, 0], uv2[:, 1])
        depth2 = np.maximum(st.skin_r(uv2[:, 0], uv2[:, 1]) - base2, 0.5)
        if role == "pedicle" and buried:
            cover = BURY * smooth01(self.areola.beyond(moved) / 8.0) * free
            depth2 = np.maximum(depth2 - cover, 0.5)
        chart = np.c_[uv2, base2 + t * depth2]
        out = self.ch.to_model(mr.state_map(breast, chart, self.result))
        if role == "pedicle":
            # what is held on the wall does not slide over the fascia either (the map of the breast lets its deep tissue
            # slide, as a ptotic breast does): it keeps its place, and the tissue over it follows the breast less the
            # deeper it lies
            hold = (1 - free) * (1 - smooth01(np.minimum(t, 1.0) / 0.6))
            here = self.standing(rest_chart)
            out = here + (1 - hold)[:, None] * (out - here)
        return out

    def skin_final(self, rest_chart: np.ndarray) -> np.ndarray:
        return self.ch.to_model(mr.state_map(self.breast, rest_chart, self.result))

    def arc(self, start: np.ndarray, end: np.ndarray, w, pivot: np.ndarray | None = None) -> np.ndarray:
        """Points from start to end by the fraction w (per point or one for all) along arcs about a pivot (default: that
        of the pedicle), their distance to it blended linearly: tissue turning on its base keeps its bulk on the way."""
        pivot = self.pivot if pivot is None else pivot
        w = np.broadcast_to(np.asarray(w, float), (len(start),))
        a, b = start - pivot, end - pivot
        la, lb = np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1)
        ua, ub = a / np.maximum(la, 1e-9)[:, None], b / np.maximum(lb, 1e-9)[:, None]
        angle = np.arccos(np.clip(np.einsum("ij,ij->i", ua, ub), -1.0, 1.0))
        sin = np.sin(angle)
        straight = sin < 1e-4
        k1 = np.where(straight, 1 - w, np.sin((1 - w) * angle) / np.where(straight, 1.0, sin))
        k2 = np.where(straight, w, np.sin(w * angle) / np.where(straight, 1.0, sin))
        direction = k1[:, None] * ua + k2[:, None] * ub
        arc = pivot + direction * (la + w * (lb - la))[:, None]
        # close to the pivot, or turning almost about, the direction is unstable: there the way is straight
        steady = smooth01((np.minimum(la, lb) - 10.0) / 25.0) * smooth01((2.6 - angle) / 0.6)
        return start + w[:, None] * (end - start) + steady[:, None] * (arc - start - w[:, None] * (end - start))

    def plate(self, start: np.ndarray, end: np.ndarray):
        """The way of a plate, the areola, from one place to another, for any points on it (from, to, fraction of the way):
        its middle goes along the arc, all of it turns at once and its curve goes over from the one to the other. Point by
        point along arcs of their own, as the tissue goes, it buckled half way."""
        first, last = start.mean(0), end.mean(0)
        turn = Rotation.align_vectors(end - last, start - first)[0]

        def way(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
            shape = (1 - w) * (a - first) + w * turn.inv().apply(b - last)
            return self.arc(first[None], last[None], w)[0] + Rotation.from_rotvec(w * turn.as_rotvec()).apply(shape)

        return way


# --------------------------------------------------------------------------------------------------
# pillars: the tissue that stays under the skin of the lower pole, medial and lateral of the pattern
# --------------------------------------------------------------------------------------------------
def pillars(flap_mm: float | None, item: dict, front: bm.Front, inverse: bm.Inverse, st) -> dict:
    """What stays of the lower half of the breast on each side of the pattern, less the pedicle and the resection: a pillar
    as deep as the breast, or (`flap_mm`) a skin flap that thick. A side with less than bm.LEAST_ML has none: with a
    superomedial pedicle in a breast that is not large, the lower border of the pedicle is the medial pillar."""
    a_uv = item["a"]
    nipple_u = float(front.project(st.chart_of_rest(st.um, 0.0)[None])[0, 0])
    lower = front.domain.intersection(box(front.u0 - 50, front.v0 - 50, front.u0 + 500, float(a_uv[1])))
    taken = unary_union([item["pattern"], biggest(item["footprint"])]).buffer(0.5)
    bottom = front.bottom_full if flap_mm is None else front.flap(flap_mm)
    out = {}
    for side in ("medial", "lateral"):
        half = box(front.u0 - 50, front.v0 - 50, nipple_u, 500) if side == "medial" else box(nipple_u, front.v0 - 50, front.u0 + 500, 500)
        region = lower.intersection(half).difference(taken).buffer(-1.0).buffer(1.0)
        region = biggest(region) if not region.is_empty else region
        piece = bm.Piece(front, inverse, [(region, front.top, bottom)], less=[item["pedicle"], item["resection"]], thinnest=PILLAR_THINNEST, largest=True)
        if piece.volume >= bm.LEAST_ML:
            out[side] = piece
    return out


# --------------------------------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------------------------------
class Writer:
    """Meshes of one technique: positions at every key frame (only the frames where a mesh moves are stored, quantised
    over one box) and indices."""

    def __init__(self, frame_count: int) -> None:
        self.meshes: list[dict] = []
        self.count = frame_count
        # body habitus of the case (docs/plano-pele-habito-vasos.md): skin patch at the first frame and the offset of
        # each of its vertices (computed at rest); every mesh takes the offset of the patch vertex nearest to it
        self.habitus: tuple | None = None

    def habitus_offsets(self, points: np.ndarray, inside: bool = False) -> np.ndarray:
        """The offset at points of the first frame: that of the nearest vertex of the patch; `inside` the breast, where
        neighbours may have theirs far apart, the mean of those about as near."""
        if self.habitus is None:
            return np.zeros_like(points)
        tree, offsets = self.habitus
        if not inside:
            return offsets[tree.query(points)[1]]
        distance, near = tree.query(points, k=min(256, len(offsets)))
        weight = np.exp(-(((distance - distance[:, :1]) / (0.35 * distance[:, :1] + 0.5)) ** 2))
        return np.einsum("ij,ijk->ik", weight / weight.sum(1, keepdims=True), offsets[near])

    def apply_habitus(self) -> None:
        """Adds the offset of the habitus to every frame of every mesh (the trunk round the patch moves with it). A tube
        takes the one of its own place at rest, ring by ring, as the vessels of the torso do."""
        if self.habitus is None:
            return
        for m in self.meshes:
            offset = m["tube"]["offset"] if "tube" in m else self.habitus_offsets(m["full"][0], inside=m["tissue"] == "piece")
            m["full"] = [f + offset for f in m["full"]]
            m["frames"] = {k: f + offset for k, f in m["frames"].items()}

    def moving(self, full: list[np.ndarray]) -> dict[int, np.ndarray]:
        """The frames where a mesh is not where it was in the one before."""
        stored, previous = {0: full[0]}, full[0]
        for k in range(1, self.count):
            if np.abs(full[k] - previous).max() > 0.005:
                stored[k] = previous = full[k]
        return stored

    def add(self, name: str, structure: str, label: str, color: str, opacity: float, tissue: str, faces: np.ndarray, frames: list) -> None:
        assert len(frames) == self.count, name
        faces = np.asarray(faces)
        if not len(faces):
            return  # a part this technique does not have (no excised skin in a periareolar pattern, say)
        used = np.unique(faces)
        remap = -np.ones(max(int(faces.max()) + 1, 1), int)
        remap[used] = np.arange(len(used))
        frames = [np.asarray(f, float)[used] for f in frames]
        self.meshes.append({"name": name, "structure": structure, "label": label, "color": color, "opacity": opacity, "tissue": tissue, "faces": remap[faces], "frames": self.moving(frames), "full": frames})

    def add_tube(self, name: str, structure: str, label: str, color: str, opacity: float, tissue: str, radii: np.ndarray, courses: list, offset: np.ndarray) -> None:
        """A vessel or nerve: its course in every frame, meshed when everything is in its place (`mesh_tubes`), so that
        whatever moves it moves its rings whole. `offset`: that of the habitus along it."""
        assert len(courses) == self.count, name
        self.meshes.append({"name": name, "structure": structure, "label": label, "color": color, "opacity": opacity, "tissue": tissue, "faces": None, "frames": self.moving(courses), "full": courses, "tube": {"radii": radii, "offset": offset}})

    def mesh_tubes(self) -> None:
        """Every course becomes a round tube with closed ends, whose rings turn as little as they can from frame to frame."""
        for m in self.meshes:
            tube = m.pop("tube", None)
            if tube is None:
                continue
            courses = [evened(course, tube["radii"]) for course in m["full"]]
            rings = needed(courses, THREAD["offMm"], THREAD["apartMm"])
            courses, radii = [course[rings] for course in courses], tube["radii"][rings]
            full, normals = [], None
            for k, course in enumerate(courses):
                if k and np.array_equal(course, courses[k - 1]):
                    full.append(full[-1])
                    continue
                normals = ring_normals(course) if normals is None else turned_normals(courses[k - 1], normals, course)
                full.append(tube_mesh(course, radii, TUBE_SIDES, capped=True, normals=normals)[0])
            m["faces"] = tube_mesh(courses[0], radii, TUBE_SIDES, capped=True)[1]
            m["full"], m["frames"] = full, self.moving(full)

    def settle(self, disc_name: str, structures: set[str], apart: bool = False) -> None:
        """Every mesh of `structures` kept behind the disc of the areola in every frame (keep_behind; or, when it is not
        what carries the areola, `apart`, out of its way: mammaplasty_flaps.make_room), then clear_front for the triangles
        that still cross in front of it (a tube: its course, by its radius further back). The frames where each mesh
        moves are then stored again."""
        disc = next((m for m in self.meshes if m["name"] == disc_name), None)
        if disc is None:
            return
        for m in self.meshes:
            if m["structure"] not in structures:
                continue
            full = []
            for k, frame in enumerate(m["full"]):
                ring = disc["full"][k]
                if "tube" in m:
                    full.append(frame + carried(frame, keep_behind(frame, ring, disc["faces"], depth=BEHIND + m["tube"]["radii"]) - frame))
                    continue
                put = mf.make_room if apart else keep_behind
                full.append(clear_front(put(frame, ring, disc["faces"]), m["faces"], ring, disc["faces"], spread=not apart))
            m["full"], m["frames"] = full, self.moving(full)

    def write(self, path: Path) -> tuple[list[dict], dict]:
        self.apply_habitus()
        self.mesh_tubes()
        allpos = np.vstack([p for m in self.meshes for p in m["frames"].values()]) * MM
        lo, hi = allpos.min(0) - 1e-4, allpos.max(0) + 1e-4
        blobs, offset, records = [], 0, []
        for m in self.meshes:
            n = len(m["full"][0])
            assert n < 65536, m["name"]
            record = {"name": m["name"], "vertices": int(n), "triangles": int(len(m["faces"])), "frames": [int(k) for k in m["frames"]], "byteOffset": offset}
            for positions in m["frames"].values():
                q = np.round((positions * MM - lo) / (hi - lo) * 65535).astype("<u2")
                blobs.append(q.tobytes())
                offset += q.nbytes
            idx = m["faces"].astype("<u2")
            blobs.append(idx.tobytes())
            offset += idx.nbytes
            if offset % 4:
                blobs.append(b"\0" * (4 - offset % 4))
                offset += 4 - offset % 4
            records.append(record)
        path.write_bytes(b"".join(blobs))
        return records, {"min": [round(float(x), 5) for x in lo], "max": [round(float(x), 5) for x in hi], "byteLength": offset}


# --------------------------------------------------------------------------------------------------
# small geometry
# --------------------------------------------------------------------------------------------------
def headings(points: np.ndarray) -> np.ndarray:
    """Where a polyline goes at each of its points (unit vectors)."""
    d = np.gradient(np.asarray(points, float), axis=0)
    return d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)


def ring_normals(points: np.ndarray, normal0=None) -> np.ndarray:
    """Where the first vertex of every cross-section of a tube lies from its middle: carried along the line by parallel
    transport (no flips where it turns), starting from `normal0` when given."""
    d = headings(points)
    ref = np.asarray(normal0, float) if normal0 is not None else (np.array([0.0, 0.0, 1.0]) if abs(d[0, 2]) < 0.9 else np.array([1.0, 0.0, 0.0]))
    a = np.zeros_like(d)
    first = ref - (ref @ d[0]) * d[0]
    a[0] = first / max(float(np.linalg.norm(first)), 1e-9)
    for i in range(1, len(d)):
        v = a[i - 1] - (a[i - 1] @ d[i]) * d[i]
        norm = float(np.linalg.norm(v))
        a[i] = v / norm if norm > 1e-9 else a[i - 1]
    return a


def turned_normals(before: np.ndarray, normals: np.ndarray, points: np.ndarray, stiff: float = 6.0) -> np.ndarray:
    """The `ring_normals` of a tube that was on the line `before` with `normals` and goes to the line `points`: every
    cross-section turns no more than its line does, or the tube, drawn straight between the two, would wring itself thin on
    the way. The turns of neighbours are evened (`stiff`: over the square root of that many of them)."""
    was, now, own = headings(before), headings(points), ring_normals(points)
    if np.linalg.norm(np.ptp(points, axis=0)) < 1e-6:
        return normals  # gathered to a point
    axis, c = np.cross(was, now), np.einsum("ij,ij->i", was, now)[:, None]
    # the least turn that takes one heading to the other
    there = normals * c + np.cross(axis, normals) + axis * np.einsum("ij,ij->i", axis, normals)[:, None] / np.maximum(1 + c, 1e-3)
    other = np.cross(now, own)
    angle = np.unwrap(np.arctan2(np.einsum("ij,ij->i", there, other), np.einsum("ij,ij->i", there, own)))
    n = len(angle)
    band = np.zeros((3, n))
    band[1] = 1 + stiff * np.r_[1.0, np.full(n - 2, 2.0), 1.0]
    band[0, 1:] = band[2, :-1] = -stiff
    angle = solve_banded((1, 1), band, angle)
    return np.cos(angle)[:, None] * own + np.sin(angle)[:, None] * other


def tube_mesh(points: np.ndarray, radii, sides: int = 6, normal0=None, capped: bool = False, normals=None):
    """Tube round a polyline, its cross-sections turned as `ring_normals` says, from `normal0` when given, so that every key
    frame of a tube starts the same way; or as `normals`. `capped`: its two ends closed (triangles between the vertices it
    has)."""
    p = np.asarray(points, float)
    n = len(p)
    radii = np.broadcast_to(np.asarray(radii, float), (n,))
    d = headings(p)
    a = ring_normals(p, normal0) if normals is None else normals
    b = np.cross(d, a)
    ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    verts = (p[:, None, :] + radii[:, None, None] * (np.cos(ang)[None, :, None] * a[:, None, :] + np.sin(ang)[None, :, None] * b[:, None, :])).reshape(-1, 3)
    i, k = np.meshgrid(np.arange(n - 1), np.arange(sides), indexing="ij")
    i, k = i.ravel(), k.ravel()
    k1 = (k + 1) % sides
    faces = np.r_[np.c_[i * sides + k, i * sides + k1, (i + 1) * sides + k], np.c_[i * sides + k1, (i + 1) * sides + k1, (i + 1) * sides + k]]
    if capped:
        j, last = np.arange(1, sides - 1), (n - 1) * sides
        faces = np.r_[faces, np.c_[0 * j, j + 1, j], np.c_[0 * j, j, j + 1] + last]
    return verts, faces


def evened(course: np.ndarray, radii: np.ndarray, rounds: int = 200) -> np.ndarray:
    """A course without a turn too tight for its tube, whose rings would cross: there it is rounded, the ends in place."""
    p = np.array(course, float)
    for _ in range(rounds):
        way = np.diff(p, axis=0)
        step = np.linalg.norm(way, axis=1)
        if step.max() < 1e-6:
            break  # gathered to a point
        way /= np.maximum(step, 1e-9)[:, None]
        half = np.arccos(np.clip(np.einsum("ij,ij->i", way[1:], way[:-1]), -1.0, 1.0)) / 2
        tight = 2 * radii[1:-1] * np.tan(np.minimum(half, 1.5)) > 0.8 * np.minimum(step[1:], step[:-1])
        if not tight.any():
            break
        tight = np.convolve(tight, np.ones(3))[1:-1] > 0  # with its neighbours
        p[1:-1][tight] += 0.5 * ((p[:-2] + p[2:]) / 2 - p[1:-1])[tight]
    return p


def carried(course: np.ndarray, push: np.ndarray) -> np.ndarray:
    """A push on some points of a vessel with what its neighbours take of it, over twice its size: it bends out of the way
    instead of being pulled out at one spot."""
    size = np.linalg.norm(push, axis=1)
    if size.max() < 0.1:
        return push
    way = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(course, axis=0), axis=1))]
    share = smooth01(1 - np.abs(way[:, None] - way[None]) / np.maximum(2 * size, 1e-9))
    whose = (share * size).argmax(1)
    return push[whose] * share[np.arange(len(way)), whose][:, None]


def needed(courses: list, off: float, apart: float) -> np.ndarray:
    """The points a line cannot do without, the same in all its positions: straight between them it is never more than `off`
    mm from where it was, nor are they more than `apart` mm from each other (indices, the two ends first and last)."""
    lines = np.stack(courses)
    keep, open_ = {0, lines.shape[1] - 1}, [(0, lines.shape[1] - 1)]
    while open_:
        a, b = open_.pop()
        if b - a < 2:
            continue
        start, chord = lines[:, a, None], lines[:, b, None] - lines[:, a, None]
        within = lines[:, a + 1:b] - start
        along = np.clip((within * chord).sum(-1, keepdims=True) / np.maximum((chord ** 2).sum(-1, keepdims=True), 1e-12), 0.0, 1.0)
        far = np.linalg.norm(within - along * chord, axis=-1).max(0)
        if far.max() <= off and np.linalg.norm(chord, axis=-1).max() <= apart:
            continue
        middle = a + 1 + (int(far.argmax()) if far.max() > off else (b - a - 1) // 2)
        keep.add(middle)
        open_ += [(a, middle), (middle, b)]
    return np.array(sorted(keep))


def vertex_normals(positions: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Vertex normals of a surface, on the side its triangles turn."""
    p = np.asarray(positions, float)
    a, b, c = p[faces[:, 0]], p[faces[:, 1]], p[faces[:, 2]]
    face_n = np.cross(b - a, c - a)
    normals = np.zeros_like(p)
    for k in range(3):
        np.add.at(normals, faces[:, k], face_n)
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)


INWARDS, OUTWARDS = -1.0, 1.0  # where the triangles face: those of a patch of skin into the body, those of the discs and rings of the areola out of it


def outward(positions: np.ndarray, faces: np.ndarray, distance: float, side: float) -> np.ndarray:
    """A surface moved `distance` mm off the body along its vertex normals. `side`: where its triangles face. (The side has
    to be told: the skin of the lower pole of a ptotic breast looks down and backwards.)"""
    return np.asarray(positions, float) + distance * side * vertex_normals(positions, faces)


def tucked(points: np.ndarray, faces: np.ndarray, covers: list, gap: float = 0.9, reach: float = 5.0) -> np.ndarray:
    """A piece with its outer face `gap` mm or more behind the surfaces that lie on it (`covers`: positions and triangles
    of skin or dermis, and where these face): corners, middles of the edges and of the triangles. The triangles of a piece are larger than those
    of the skin, and both follow the same surface: without this they show through each other in patches. In a tight crease
    the pushes of its edges can send a corner from one wall to the other: the last rounds see to the corners alone."""
    p = np.array(points, float)
    edges = mr.unique_edges(faces)[0]
    surfaces = [(Surface(v, f), side * vertex_normals(v, f), f) for v, f, side in covers if len(f)]
    corner = np.concatenate([np.arange(len(p)), edges.T.ravel(), faces.T.ravel()])
    sample = np.concatenate([np.arange(len(p)), np.tile(np.arange(len(edges)), 2) + len(p), np.tile(np.arange(len(faces)), 3) + len(p) + len(edges)])
    for turn in range(12):
        at = np.vstack([p, p[edges].mean(1), p[faces].mean(1)]) if turn < 8 else p
        push, size = np.zeros_like(at), np.zeros(len(at))
        for surface, normals, tri in surfaces:
            on, distance, face, weight = surface.locate(at)
            n = (weight[:, :, None] * normals[tri[face]]).sum(1)
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
            over = np.einsum("ij,ij->i", at - on, n)
            beside = np.linalg.norm(at - on - over[:, None] * n, axis=1)  # past the border of the skin: nothing covers it
            need = np.where((distance < reach) & (beside < 1.0), np.clip(over + gap, 0, None), 0.0)
            more = need > size
            push[more], size[more] = -need[more, None] * n[more], need[more]
        if size.max() < 0.05:
            break
        if turn >= 8:
            p += push
            continue
        order = np.argsort(size[sample], kind="stable")  # the largest push a corner gets from what is round it
        move = np.zeros_like(p)
        move[corner[order]] = push[sample[order]]
        p += move
    return p


def eased(points: np.ndarray, covers: list, gap: float, reach: float = 12.0, radius: float = 14.0) -> np.ndarray:
    """A soft piece brought back `gap` mm under what lies on it (`covers`, as in `tucked`): what stands out is pushed in
    together with the tissue round it (`radius` mm), so that the piece gives way there and is not crumpled."""
    p = np.array(points, float)
    surfaces = [(Surface(v, f), side * vertex_normals(v, f), f) for v, f, side in covers if len(f)]
    for _ in range(16):
        push, size = np.zeros_like(p), np.zeros(len(p))
        for surface, normals, tri in surfaces:
            on, distance, face, weight = surface.locate(p)
            n = (weight[:, :, None] * normals[tri[face]]).sum(1)
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
            over = np.einsum("ij,ij->i", p - on, n)
            beside = np.linalg.norm(p - on - over[:, None] * n, axis=1)  # past the border of the skin: nothing covers it
            need = np.where((distance < reach) & (beside < 1.0), np.clip(over + gap, 0, None), 0.0)
            more = need > size
            push[more], size[more] = -need[more, None] * n[more], need[more]
        push[size <= 0.05] = 0.0
        if not push.any():
            break
        p = given_way(p, push, radius)
    return p


def clipped(points: np.ndarray, faces: np.ndarray, region) -> tuple:
    """The part of a flat mesh inside a region, its triangles cut along the border: the new triangles, and what gives the
    values of their vertices from those of the vertices of the mesh."""
    triangles = shapely.polygons(points[faces])
    shapely.prepare(region)
    whole = np.nonzero(shapely.contains_properly(region, triangles))[0]
    cut = np.nonzero(~shapely.contains_properly(region, triangles) & shapely.intersects(region, triangles))[0]
    corners, source = [points[faces[whole]].reshape(-1, 2)], [np.repeat(whole, 3)]
    for index, shape in zip(cut, shapely.intersection(region, triangles[cut])):
        for part in getattr(shape, "geoms", [shape]):
            if part.geom_type != "Polygon" or part.area < 1e-4:
                continue
            for piece in shapely.get_parts(shapely.constrained_delaunay_triangles(part)):
                corners.append(np.array(piece.exterior.coords)[:3])
                source.append(np.full(3, index))
    corners, source = np.vstack(corners), np.concatenate(source)
    _, first, inverse = np.unique(np.round(corners, 3), axis=0, return_index=True, return_inverse=True)
    out, at, source = inverse.reshape(-1, 3), corners[first], source[first]
    a, b, c = (points[faces[source, k]] for k in range(3))
    cross = lambda p, q: p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]  # noqa: E731
    size = cross(b - a, c - a)
    weight = np.stack([cross(b - at, c - at), cross(c - at, a - at), cross(a - at, b - at)], 1) / size[:, None]
    # every triangle turned as those of the mesh
    area = cross(at[out[:, 1]] - at[out[:, 0]], at[out[:, 2]] - at[out[:, 0]])
    turned = np.sign(area) != np.sign(np.median(size))
    out[turned] = out[turned][:, ::-1]
    # (a point left without triangles would hang from nothing in what is solved on the mesh)
    used, out = np.unique(out[np.abs(area) > 1e-6], return_inverse=True)
    source, weight = source[used], weight[used]
    return out.reshape(-1, 3), lambda values: (np.asarray(values, float)[faces[source]] * weight[..., None]).sum(1)


def merge(parts: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    verts, faces, offset = [], [], 0
    for v, f in parts:
        verts.append(v)
        faces.append(f + offset)
        offset += len(v)
    return np.vstack(verts), np.vstack(faces)


def dashes(points: np.ndarray, on: float = 3.0, off: float = 2.0) -> list[np.ndarray]:
    """The pieces of a dashed polyline."""
    p = np.asarray(points, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    out, start = [], 0.0
    while start < s[-1] - 0.3:
        end = min(start + on, s[-1])
        t = np.linspace(start, end, max(2, int((end - start) / 0.75) + 1))
        out.append(np.stack([np.interp(t, s, p[:, c]) for c in range(3)], 1))
        start = end + off
    return out


def resample(points: np.ndarray, step: float) -> np.ndarray:
    """A polyline resampled every `step` mm (the first three columns are the position; any further columns, values
    carried along it, are interpolated the same way)."""
    p = np.asarray(points, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1))]
    t = np.linspace(0, s[-1], max(4, int(np.ceil(s[-1] / step)) + 1))
    return np.stack([np.interp(t, s, p[:, c]) for c in range(p.shape[1])], 1)


def mean_width(loop: np.ndarray, count: int = 72) -> float:
    """Mean diameter of a closed line, nearly a circle: the chords between points half its length apart."""
    closed = np.vstack([loop, loop[:1]])
    at = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))]
    even = np.column_stack([np.interp(np.linspace(0, at[-1], count, endpoint=False), at, closed[:, k]) for k in range(3)])
    return float(np.linalg.norm(even[: count // 2] - even[count // 2:], axis=1).mean())


def nipple_grid(st, centre: np.ndarray, radii: list[float], n: int = 48) -> np.ndarray:
    """Points of the standing skin at true distances `radii` (mm) from a chart point along n headings: (rings, n, 2)."""
    out = np.zeros((len(radii), n, 2))
    for j, heading in enumerate(np.linspace(0, 360, n, endpoint=False)):
        path = st.march(centre, heading, max(radii) + 0.5, step=0.5)
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(st.model(st.skin(path)), axis=0), axis=1))]
        for i, r in enumerate(radii):
            out[i, j] = [np.interp(r, s, path[:, 0]), np.interp(r, s, path[:, 1])]
    return out


def polar_faces(rings: int, n: int, centre: bool) -> np.ndarray:
    """Triangles of a polar grid: optional centre vertex (index 0) then `rings` rings of n vertices."""
    base = 1 if centre else 0
    faces = []
    if centre:
        faces += [[0, 1 + (j + 1) % n, 1 + j] for j in range(n)]  # the same way round as the rings
    for r in range(rings - 1):
        a, b = base + r * n, base + (r + 1) * n
        for j in range(n):
            j1 = (j + 1) % n
            faces += [[a + j, a + j1, b + j], [a + j1, b + j1, b + j]]
    return np.array(faces)


def sector_faces(rings: int, rays: int) -> np.ndarray:
    """Triangles of a polar sector: centre vertex (index 0), then `rings` rings of `rays` vertices from one border ray
    to the other (not joined: the two border rays meet only when the sector is closed into a cone)."""
    faces = [[0, 2 + j, 1 + j] for j in range(rays - 1)]
    for r in range(rings - 1):
        a, b = 1 + r * rays, 1 + (r + 1) * rays
        for j in range(rays - 1):
            faces += [[a + j, a + j + 1, b + j], [a + j + 1, b + j + 1, b + j]]
    return np.array(faces)


LIP = (3.0, 0.5)  # mm: how far a disc of skin goes on under the skin round it, and how deep (the vertical limbs part 2 mm before they meet it)


def lipped(frames: list, faces: np.ndarray, n: int, outside: np.ndarray, closed: bool = True) -> tuple[list, np.ndarray]:
    """A disc (or sector) of skin that goes on a little under the skin round it. Its border, the last `n` points, runs along
    that of the skin, but their sides do not match, and what lies behind showed through the slits. The lip has points of
    its own, so the disc keeps its shading. `outside`: a direction out of the body."""
    count = len(frames[0])
    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)  # noqa: E731
    out = []
    for points in frames:
        rim, inner = points[-n:], points[-2 * n:-n]
        away = unit(rim - inner)
        along = np.roll(rim, -1, 0) - np.roll(rim, 1, 0) if closed else np.gradient(rim, axis=0)
        face = unit(np.cross(away, along))
        face *= np.sign((face @ outside).sum()) or 1.0
        out.append(np.r_[points, rim, rim + LIP[0] * away - LIP[1] * face])
    j = np.arange(n if closed else n - 1)
    a, b, c, d = count + j, count + (j + 1) % n, count + n + j, count + n + (j + 1) % n
    return out, np.r_[faces, np.c_[a, b, c], np.c_[b, d, c]]


def measure(tech: Technique, before: dict, notch: np.ndarray) -> dict:
    """Clinical measurements of the result, taken on the result skin as a tape would."""
    st, ch, breast = tech.st, tech.ch, tech.breast
    fold_v = float(np.interp(st.um, st.us, st.V[:, -1]))
    nipple = mr.state_map(breast, ch.nipple[None], tech.result)[0]
    skin = lambda u, v: np.c_[u, v, st.skin_r(u, v)]  # noqa: E731
    notch_chart = ch.to_chart(notch[None])[0]
    t = np.linspace(0, 1, 160)
    upper = skin(notch_chart[0] + (st.um - notch_chart[0]) * t, notch_chart[1] + (0 - notch_chart[1]) * t)
    lower_v = np.linspace(0, fold_v, 80)
    lower = skin(np.full(80, st.um), lower_v)
    sn = bb.polyline_length(tech.skin_final(upper))
    nimf = bb.polyline_length(tech.skin_final(lower))
    after = {
        "nippleToFoldMm": round(float(nipple[1] - fold_v), 1),
        "notchToNippleMm": round(sn),
        "nippleToFoldSkinMm": round(nimf),
        "projectionMm": round(float(nipple[2] - breast.base(nipple[:1], nipple[1:2])[0])),
        "volumeMl": round(mr.mound(breast, tech.result)[0]),
    }
    keys = ("nippleToFoldMm", "notchToNippleMm", "nippleToFoldSkinMm", "projectionMm", "volumeMl")
    return {"before": {k: before[k] for k in keys}, "after": after}


# --------------------------------------------------------------------------------------------------
# the closure, stage by stage
# --------------------------------------------------------------------------------------------------
def buried_share(f: dict) -> float:
    """How much of its way under the flaps the pedicle has gone at a stage of the closure: a little ahead of them (their
    "deep" fraction), or the part of it that still hangs where the breast did would stand in front of what covers it."""
    return max(f["global"], min(1.0, 1.35 * f["deep"]))


def staged_skin(tech: Technique, k0: np.ndarray, final: np.ndarray, schedule: list) -> list[np.ndarray]:
    """The skin patch at every key frame. Nothing moves before the closure; at a stage of the closure every group of
    suture lines has gone the fraction the schedule gives it, and the skin between follows: all of it goes the
    "global" fraction, plus the extra of the lines, spread harmonically (mean value weights) over the skin that stays.
    The outline (and the skirt round it) goes as far as the fold. The last stages are the result itself."""
    patch, closure = tech.patch, tech.closure
    n = len(patch.iso)
    disp = final - k0
    verts = closure.vertices
    group = np.full(n, "", object)
    for name, g in LINE_GROUPS[tech.skin].items():
        if name in patch.lines:
            ids, _ = patch.on_line(name)
            group[ids] = g
    t_weight = np.zeros(n)
    if tech.fold_ends is not None:
        ends = np.array([tech.named["med"][-1], tech.named["lat"][-1]])
        dist = np.min(np.linalg.norm(patch.iso[:, None, :] - ends[None], axis=2), axis=1)
        t_weight = (1 - smooth01(dist / T_RADIUS)) * (group != "")
    skin = patch.standing[verts]
    frames = []
    for _, _, f in schedule:
        if f is ZERO:
            frames.append(k0.copy())
            continue
        if f is ONE:
            frames.append(final.copy())
            continue
        p = f["global"]
        q = max(p, f["fold"]) if tech.fold_ends is not None else p
        pos = k0 + q * disp
        c = np.full(n, np.nan)
        for g in ("vertical", "fold", "areola"):
            c[group == g] = f[g]
        c = np.where(t_weight > 0, np.fmax(c, f["T"] * t_weight), c)
        c[patch.on_outline] = q
        local = c[verts]
        fixed = ~np.isnan(local)
        extra = np.zeros((len(verts), 3))
        extra[fixed] = (local[fixed] - p)[:, None] * disp[verts][fixed]
        pos[verts] = k0[verts] + p * disp[verts] + mr.mean_value_solve(skin, closure.tri, fixed, extra)
        frames.append(pos)
    return frames


def opening_places(tech: Technique, skin: list, final: np.ndarray) -> list:
    """Where the place of the new areola is at every key frame, as a rigid motion of points of the result: the one that best
    brings the top of the line sutured round it (all of it, in a periareolar pattern) to where the skin has it then."""
    ids, fraction = line_track(tech, OPENING_LINE[tech.skin])
    top = ids[np.abs(fraction - 0.5) <= (0.5 if tech.skin == "ring" else 0.2)]
    goal = final[top].mean(0)
    places = []
    for frame in skin:
        here = frame[top].mean(0)
        u, _, vt = np.linalg.svd((frame[top] - here).T @ (final[top] - goal))
        turn = u @ np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))]) @ vt
        places.append(lambda points, turn=turn, here=here: (points - goal) @ turn.T + here)
    return places


def transposed(ids: list[str], i: int) -> float:
    """How far the transposition has gone at key frame i: 0 before it, k / (SUB + 1) at its in-between frames, 1 from the
    transposition on."""
    if ids[i].startswith("transposicao:"):
        return int(ids[i].split(":")[1]) / (SUB + 1)
    return 1.0 if "transposicao" in ids and i >= ids.index("transposicao") else 0.0


def keep_behind(points: np.ndarray, disc: np.ndarray, disc_faces: np.ndarray, depth: float | np.ndarray = BEHIND, reach: float = 10.0) -> np.ndarray:
    """Tissue under the areola kept behind it: a point in front of the disc of the areola, or less than `depth` behind it,
    goes back along the disc's normal (its triangles face out of the breast: OUTWARDS. Not "away from the chest": when the
    areola of a pendulous breast looks up on its way, part of its rim faces back); fully over the disc, fading to nothing
    `reach` mm beyond its rim."""
    import trimesh

    centre = disc.mean(0)
    radius = float(np.linalg.norm(disc - centre, axis=1).max())
    near = np.nonzero(np.linalg.norm(points - centre, axis=1) < radius + reach + 25.0)[0]
    if not len(near):
        return points
    mesh = trimesh.Trimesh(disc, disc_faces, process=False)
    closest, _, face = trimesh.proximity.closest_point(mesh, points[near])
    normal = OUTWARDS * mesh.face_normals[face]
    offset = points[near] - closest
    height = np.einsum("ij,ij->i", offset, normal)
    lateral = np.linalg.norm(offset - height[:, None] * normal, axis=1)
    push = np.maximum(height + np.broadcast_to(depth, len(points))[near], 0.0) * (1.0 - smooth01(lateral / reach))
    out = points.copy()
    out[near] -= normal * push[:, None]
    return out


def clear_front(points: np.ndarray, faces: np.ndarray, disc: np.ndarray, disc_faces: np.ndarray, depth: float = BEHIND, reach: float = 25.0, rounds: int = 4, spread: bool = True) -> np.ndarray:
    """What keep_behind leaves in front of the areola. It moves vertices, and fades beside the disc: a long triangle
    (the pillars of the large breasts have edges of several centimetres) with corners beside the disc can still cross
    the column in front of it. Rays from the disc (its vertices and face centres, along the normal of its plane and, with
    `spread`, of each face, which on a domed disc leave the column) find such triangles up to `reach` mm in front, and
    their corners go back along the ray until the triangle is `depth` behind the disc, with the tissue round them (in the
    last round alone); repeated while a ray hits something."""
    import trimesh

    disc_mesh = trimesh.Trimesh(disc, disc_faces, process=False)
    centre = disc.mean(0)
    face_normal = OUTWARDS * disc_mesh.face_normals
    axis = np.linalg.svd(disc - centre, full_matrices=False)[2][2]
    axis = axis if axis @ face_normal.sum(0) >= 0 else -axis
    centres = disc_mesh.triangles_center
    dirs = np.vstack([np.repeat(axis[None], len(disc) + len(centres), 0), *([face_normal] if spread else [])])
    starts = np.vstack([disc, centres, *([centres] if spread else [])]) - dirs * depth
    radius = float(np.linalg.norm(disc - centre, axis=1).max())
    out = points.copy()
    for turn in range(rounds):
        corners = out[faces]
        middle = corners.mean(1)
        size = np.linalg.norm(corners - middle[:, None], axis=2).max(1)
        near = np.nonzero(np.linalg.norm(middle - centre, axis=1) < radius + reach + size)[0]
        if not len(near):
            break
        loc, ray, hit = trimesh.Trimesh(out, faces[near], process=False).ray.intersects_location(starts, dirs, multiple_hits=True)
        if not len(loc):
            break
        dist = np.einsum("ij,ij->i", loc - starts[ray], dirs[ray])
        keep = dist < reach + depth
        if not keep.any():
            break
        push, way = np.zeros(len(out)), np.zeros_like(out)
        for r, t, d in zip(ray[keep], hit[keep], dist[keep]):
            for v in faces[near[t]]:
                if d > push[v]:
                    push[v], way[v] = d, dirs[r]
        back = -way * (push + 0.05 * (push > 0))[:, None]
        out = given_way(out, back, 10.0) if turn < rounds - 1 else out + back
    return out


def line_track(tech: Technique, name: str) -> tuple[np.ndarray, np.ndarray]:
    """Vertices of the skin that stays along a line of the marking that borders it, in order, with their fraction of its
    length. (Other pieces, and the inside of that skin, may have a vertex next to the line: it does not go with it.)"""
    ids, fraction = tech.patch.on_line(name)
    border = np.isin(ids, tech.closure.vertices[tech.closure.fixed])
    order = np.argsort(fraction[border])
    return ids[border][order], fraction[border][order]


def at_fraction(ids: np.ndarray, fraction: np.ndarray, f: float) -> tuple[np.ndarray, np.ndarray]:
    """The two vertices of a line round fraction f and their weights."""
    j = int(np.clip(np.searchsorted(fraction, f), 1, len(fraction) - 1))
    a = float(np.clip((f - fraction[j - 1]) / max(fraction[j] - fraction[j - 1], 1e-9), 0, 1))
    return np.array([ids[j - 1], ids[j]]), np.array([1 - a, a])


def follow(frames: list[np.ndarray], idx: np.ndarray, weights: np.ndarray) -> list[np.ndarray]:
    return [(np.asarray(weights)[:, None] * frame[np.asarray(idx)]).sum(0) for frame in frames]


def sutures(tech: Technique, skin: list[np.ndarray], disc: list[np.ndarray], rim: np.ndarray, rim_theta: np.ndarray, pillar_frames: dict) -> dict:
    """What is sutured to what. Per group: the stitches (pairs of points that meet, followed through every key
    frame) and the two edges that come together. Returns {group: (stitches, edges)}; points as frame lists.
    `pillar_frames`: what meets in the middle, medial and lateral (the pedicle itself where it is the medial pillar)."""
    patch, closure = tech.patch, tech.closure
    outline_ids = np.nonzero(patch.on_outline)[0]
    out = {}
    tracks = {name: line_track(tech, name) for name in LINE_GROUPS[tech.skin]}

    def outline_point(theta: float) -> int:
        goal = closure.polar_to_iso(theta, 1.0)
        return int(outline_ids[np.argmin(np.linalg.norm(patch.iso[outline_ids] - goal, axis=1))])

    def spaced(name: str) -> np.ndarray:
        length = float(patch.lines[name]["true"][-1])
        return np.arange(STITCH_STEP / 2, length, STITCH_STEP) / length

    def on_line(name: str, f: float):
        ids, fraction = tracks[name]
        return follow(skin, *at_fraction(ids, fraction, f))

    def line_frames(name: str):
        ids, _ = tracks[name]
        return [frame[ids] for frame in skin]

    # vertical: the two limbs meet along the meridian, fraction to fraction (a periareolar ring has none)
    if "med" in tracks:
        stitches = [(on_line("med", f), on_line("lat", f)) for f in spaced("med")]
        out["vertical"] = (stitches, [line_frames("med"), line_frames("lat")])
    if tech.fold_ends is not None:
        bottom = outline_point(np.pi)
        b_end, c_end = on_line("med", 1.0), on_line("lat", 1.0)
        t_point = follow(skin, np.array([bottom]), np.array([1.0]))
        out["T"] = ([(b_end, t_point), (c_end, t_point)], [])
        for side, name in (("fold-medial", "bd"), ("fold-lateral", "ce")):
            target = tech.targets[name]
            stitches = [(on_line(name, f), follow(skin, np.array([outline_point(target(f)[0])]), np.array([1.0]))) for f in spaced(name)]
            lip = []
            for f in np.linspace(0, 1, 80):
                v = outline_point(target(f)[0])
                if not lip or lip[-1] != v:
                    lip.append(v)
            out[side] = (stitches, [line_frames(name), [frame[np.array(lip)] for frame in skin]])
    # areola: the opening of the pattern round the border of the new areola
    opening = OPENING_LINE[tech.skin]
    stitches = []
    for f in np.arange(0, 1, 1 / 16):
        theta = -np.pi + 2 * np.pi * f
        j = int(np.argmin(np.abs(np.angle(np.exp(1j * (rim_theta - theta))))))
        stitches.append((on_line(opening, f), [frame[rim[j]] for frame in disc]))
    out["areola"] = (stitches, [line_frames(opening), [frame[np.r_[rim, rim[:1]]] for frame in disc]])
    # deep: the pillars (or flaps) that meet in the middle, where they touch in the result
    medial, lateral = pillar_frames["medial"], pillar_frames["lateral"]
    distance, nearest = cKDTree(lateral[-1]).query(medial[-1])
    close = np.nonzero(distance < max(3.0, distance.min() + 2.0))[0]
    if len(close):
        close = close[np.argsort(medial[-1][close, 1])]
        pick = close[np.linspace(0, len(close) - 1, min(8, len(close))).round().astype(int)]
        stitches = [([frame[i] for frame in medial], [frame[nearest[i]] for frame in lateral]) for i in pick]
        out["deep"] = (stitches, [])
    return out


def suture_mesh(stitches: list, edges: list, frame_count: int) -> tuple[list[np.ndarray], np.ndarray]:
    """One mesh per group: thin tubes for the stitches and slightly thicker ones along the edges, at every frame."""
    frames, faces = [], None
    for k in range(frame_count):
        parts = []
        for a, b in stitches:
            parts.append(tube_mesh(np.array([a[k], b[k]]), 0.5, 4, normal0=[0.0, 0.0, 1.0], capped=True))
        for edge in edges:
            parts.append(tube_mesh(edge[k], 0.6, 5, normal0=[0.0, 0.0, 1.0]))
        verts, f = merge(parts)
        frames.append(verts)
        faces = f
    return frames, faces


# --------------------------------------------------------------------------------------------------
# vessels and nerves of the pedicle
# --------------------------------------------------------------------------------------------------
def leaving(item: dict, front: bm.Front, course: np.ndarray, depth: np.ndarray) -> np.ndarray:
    """What of a branch the operation cuts off leaves with the specimen: the points of its course (seen from the front, the
    patient standing) that lie in it, or right under the skin that leaves with it (LEAVES), without crumbs. `depth`: how
    far inside the specimen they are (mm; less than 0 outside)."""
    uv = course[:, :2]
    under = shapely.contains_xy(item["pattern"], uv[:, 0], uv[:, 1]) & ~shapely.contains_xy(item["footprint"].buffer(1.0), uv[:, 0], uv[:, 1])
    out = (depth > 0) | (under & (course[:, 2] >= front.below(uv, bm.FLAP_THICKNESS)) & (depth > -LEAVES["besideMm"]))
    way = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(course, axis=0), axis=1))]
    while True:
        cuts = np.r_[0, np.nonzero(out[1:] != out[:-1])[0] + 1, len(out)]
        length = np.diff((way[np.maximum(cuts - 1, 0)] + way[np.minimum(cuts, len(out) - 1)]) / 2)
        shortest = int(length.argmin())
        if len(length) == 1 or length[shortest] >= LEAVES["shortestMm"]:
            return out
        out[cuts[shortest]:cuts[shortest + 1]] ^= True


def threaded(course: np.ndarray, moves: np.ndarray, held: tuple[bool, bool]) -> np.ndarray:
    """How a vessel on `course` moves in a tissue that moves by `moves`: with it, but as a thread that gives along
    THREAD["giveMm"] of its length where the tissue parts or folds, instead of being pulled out at one spot. `held`: its
    ends that stay where the tissue takes them (its origin, the nipple); a cut end is free."""
    step = np.maximum(np.linalg.norm(np.diff(course, axis=0), axis=1), 1e-3)
    pull, weight = THREAD["giveMm"] ** 2 / step, (np.r_[step, 0.0] + np.r_[0.0, step]) / 2
    weight[[0, -1]] = np.where(held, 1e9, weight[[0, -1]])
    band = np.zeros((3, len(course)))
    band[1] = weight + np.r_[pull, 0.0] + np.r_[0.0, pull]
    band[0, 1:] = band[2, :-1] = -pull
    return solve_banded((1, 1), band, weight[:, None] * moves)


def neurovascular_tracks(tech: Technique, item: dict, pillar_pieces: dict, anatomy: dict, report: dict, schedule: list, out_dir: np.ndarray, motion, pillar_motion: dict) -> list[dict]:
    """Every schematic branch (src/data/breastAnatomy.json) through the key frames, as the tissue it runs in goes. What lies
    in the resection leaves with it (`leaving`) and is gone once it is put aside;
    the part in the pedicle goes where the pedicle goes (folded in the transposition, buried in the closure); the parts in
    the pillars, and in the rest of the breast, follow them; the origin on the chest wall stays put. A branch is cut where
    it passes from removed tissue into tissue that stays. Returns one record per piece of branch: its course in every frame."""
    st, ch, breast, front = tech.st, tech.ch, tech.breast, tech.front
    key = tech.kind
    ids = [fid for fid, _, _ in schedule]
    fr = [f for _, _, f in schedule]
    t2 = ids.index("resseccao")
    t3 = ids.index("transposicao") if "transposicao" in ids else t2  # free graft: nothing is transposed
    tissue_of = {m["name"]: m["tissue"] for m in anatomy["meshes"]}
    specimen = Surface(item["resection"].model, item["resection"].faces)

    def smooth(x: np.ndarray, width: int = 7) -> np.ndarray:
        pad = width // 2
        return np.convolve(np.pad(x, pad, mode="edge"), np.ones(width) / width, mode="valid")

    out = []
    for name, geometry in anatomy["geometry"].items():
        if geometry["kind"] != "tube":
            continue
        kept = not (report[name][key]["insideMm"] >= 4.0 or report[name][key]["incisions"] > 0)
        rest_pts = np.array(geometry["points"]).reshape(-1, 3) / MM
        # the push that keeps the course under the skin in this state, carried along by the resampling
        push = np.zeros_like(rest_pts)
        for index, *shift in geometry.get("clearance", {}).get(bb.STATES[st.k]["id"], []):
            push[index] = np.array(shift) / MM
        dense = resample(np.c_[rest_pts, push], THREAD["restMm"])
        for halving in range(6):  # a ptotic breast is in some places ten times as long as at rest
            pts, push = dense[:, :3], dense[:, 3:]
            q = ch.to_chart(pts)
            k0 = ch.to_model(bb.deform(breast, q, only=st.k)[st.k]) + push
            far = np.nonzero(np.linalg.norm(np.diff(k0, axis=0), axis=1) > THREAD["standingMm"])[0]
            if not len(far) or halving == 5:
                break
            dense = np.insert(dense, far + 1, (dense[far] + dense[far + 1]) / 2, axis=0)
        standing = st.model_to_seen(k0)
        # (what the pedicle keeps is whole: it only grazes the piece, or runs under the skin of the pattern beside the pedicle)
        removed = np.zeros(len(pts), bool) if kept else leaving(item, front, standing, specimen.query(k0)[1])
        habitus = bh.displacements(pts)[st.k] if bh.OUT_JSON.exists() else np.zeros_like(pts)
        m_ped = smooth(item["pedicle"].contains(standing).astype(float))
        m_pil = {side: smooth(piece.contains(standing).astype(float)) for side, piece in pillar_pieces.items()}
        total = m_ped + sum(m_pil.values())
        scale = np.where(total > 1, 1 / np.maximum(total, 1e-9), 1.0)
        m_ped = m_ped * scale
        m_pil = {side: value * scale for side, value in m_pil.items()}
        m_stay = np.clip(1 - m_ped - sum(m_pil.values()), 0, 1)
        anchor = smooth01((q[:, 2] - breast.base(q[:, 0], q[:, 1])) / 8.0)
        # where each tissue takes the point
        with_pedicle = motion.frames(k0) if motion is not None else [k0] * len(fr)
        with_pillar = {side: pillar_motion[side].frames(k0) for side, share in m_pil.items() if share.any()}
        later = tech.final(q, "stay")
        frames = []
        for i, f in enumerate(fr):
            move = m_ped[:, None] * (with_pedicle[i] - k0)
            if i > t3:
                move += sum(m_pil[side][:, None] * (gone[i] - k0) for side, gone in with_pillar.items())
                move += m_stay[:, None] * f["global"] * (later - k0)
            frames.append(k0 + anchor[:, None] * move)
        radii = np.linspace(geometry["radiusMm"][0], geometry["radiusMm"][1], len(pts)) * 0.8
        # pieces of the branch: runs of removed or remaining tissue (the cut is the gap between two runs)
        bounds = np.r_[0, np.nonzero(removed[1:] != removed[:-1])[0] + 1, len(pts)]
        for run, (a, b) in enumerate(zip(bounds[:-1], bounds[1:])):
            if b - a < 2:
                continue
            gone = bool(removed[a])
            if gone:
                # with the specimen: out at the resection, then gathered to a point once the specimen is put aside
                centre = (k0[a:b] + out_dir).mean(0)
                piece_frames = [k0[a:b] if i < t2 else (k0[a:b] + out_dir if i <= t3 else np.repeat(centre[None], b - a, 0)) for i in range(len(fr))]
            else:
                piece_frames = [k0[a:b] + threaded(k0[a:b], frame[a:b] - k0[a:b], (a == 0, b == len(pts))) for frame in frames]
            out.append({
                "name": f"{name}_{run}", "branch": name, "tissue": tissue_of[name], "kept": kept, "removed": gone,
                "courses": piece_frames, "radii": radii[a:b], "habitus": habitus[a:b],
            })
    return out


# --------------------------------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------------------------------
KINDS = {
    "skin": "Pele, passo a passo ({label})",
    "excised": "Pele ressecada ({label})",
    "dermis": "Derme do pedículo {pedicle}",
    "pedicle": "Pedículo {pedicle}, passo a passo",
    "resection": "Ressecção {resection}, passo a passo",
    "pillar-medial": "{pillar} medial ({label})",
    "pillar-lateral": "{pillar} lateral ({label})",
    "nac": "Complexo areolopapilar ({label})",
    "areola-ring": "Aréola excedente ({label})",
    "areolotome": "Areolótomo: nova aréola ({label})",
    "measures": "Medidas da marcação ({label})",
    "arteries": "Artérias que chegam ao mamilo ({label})",
    "arteries-cut": "Artérias cortadas ({label})",
    "nerves": "Nervos que chegam ao mamilo ({label})",
    "nerves-cut": "Nervos cortados ({label})",
    "sutures": "Suturas ({label})",
    "sutures-areola": "Sutura da aréola ({label})",
    "disc": "Pele sobre a aréola ({label})",
    "disc-ring": "Marcação da nova aréola ({label})",
    "scars": "Cicatrizes ({label})",
}
# the parts that mean something else with a free graft or in a periareolar pattern
GRAFT_KINDS = {
    "dermis": "Leito do enxerto ({label})",
    "nac": "Enxerto do complexo areolopapilar ({label})",
    "disc-ring": "Marcação do leito do enxerto ({label})",
    "sutures-areola": "Sutura do enxerto ({label})",
}
RING_KINDS = {
    "dermis": "Anel desepitelizado ({label})",
    "sutures-areola": "Cerclagem e sutura da aréola ({label})",
}


def build(kind: str, case: str, item: dict, st, front, inverse, rest, mound_ml: float, anatomy: dict, report: dict, before: dict, notch: np.ndarray):
    info = bm.TECHNIQUES[kind]
    tech = Technique(kind, case, item, st, front, inverse, rest, mound_ml)
    key = tech.key
    areola_now = bm.CASES[case]["areolaNowMm"]
    patch, closure, ch, breast = tech.patch, tech.closure, tech.ch, tech.breast
    schedule = SCHEDULES[kind]
    ids = [fid for fid, _, _ in schedule]
    fr = [f for _, _, f in schedule]
    nf = len(schedule)
    t2 = ids.index("resseccao")
    t3 = ids.index("transposicao") if "transposicao" in ids else t2  # free graft: nothing is transposed
    t_harvest = ids.index("incisao")
    graft = tech.graft
    pillar_word = "Retalho" if kind in FLAP_TECHNIQUES else "Pilar"
    print(f"{info['label']}: pele {tech.refined[0]} → {len(patch.iso)} vértices; aréola nova {2 * tech.areola_r:.1f} na carta; fechamento: {closure.unassigned} sem condição, {closure.flipped} triângulos invertidos (degenerados no sulco)")
    print(f"   resultado: descida {tech.result['descent']} mm, crescimento {tech.result['growth']}")
    w = Writer(nf)
    sid = lambda kind: f"mamo-step-{kind}-{key}"  # noqa: E731

    def waiting(i: int) -> bool:
        """Pitanguy: once the flaps start to close over them, the areola and the pedicle under it wait deeper, under the
        skin, until the opening."""
        return kind == "pitanguy" and i > t3 and ids[i] != "abertura"

    def nac_like(q, k0, final):
        """Skin of the areola (rest chart q): carried by the pedicle along its arc into its opening, where that is with the
        breast still open, and with it from there on as the skin closes (Pitanguy: deeper until opened)."""
        inside = tech.skin_final(tech.inset(q))
        there = opening[t3](final)
        out = []
        for i in range(nf):
            if i < t3:
                s_ = transposed(ids, i)
                out.append(k0 if s_ == 0 else on_areola(k0, there, s_))
            else:
                out.append(opening[i](inside if waiting(i) else final))
        return out

    def removed(k0, shift):
        return [k0 if i < t2 else k0 + shift for i in range(nf)]

    def static(points):
        return [points] * nf

    # where a free graft waits between its harvest and the grafting: forwards, laterally and up from the breast
    nipple_now = ch.to_model(bb.deform(breast, ch.nipple[None], only=st.k)[st.k])[0]
    graft_dir = radial_of(ch, nipple_now) * GRAFT_ASIDE["radial"] + np.array([-ch.s, 0.0, 0.0]) * GRAFT_ASIDE["lateral"] + np.array([0.0, GRAFT_ASIDE["up"], 0.0])

    def graft_like(k0, final):
        """Free graft: lifted off at the incision, kept aside while the breast is amputated and closed, brought in front
        of its bed and laid on it in the last frame."""
        hover = radial_of(ch, final.mean(0)) * GRAFT_HOVER
        out = []
        for i in range(nf):
            if i < t_harvest:
                out.append(k0)
            elif i == nf - 1:
                out.append(final)
            elif ids[i].startswith("enxerto:"):
                out.append(final + hover)
            else:
                out.append(k0 + graft_dir)
        return out

    # ---- skin -------------------------------------------------------------------------------------------------
    k0 = tech.standing(patch.rest_chart)
    from scipy.spatial import cKDTree

    if bh.OUT_JSON.exists():
        w.habitus = (cKDTree(k0), bh.displacements(ch.to_model(patch.rest_chart), skin=True)[st.k])
    uv_final = patch.rest_uv.copy()
    uv_final[closure.vertices] = closure.target_uv
    stay_final = tech.skin_final(np.c_[uv_final, st.skin_r(uv_final[:, 0], uv_final[:, 1]) + patch.lift])
    # the skirt: trunk skin round the outline, where the result fades into the skin that stays as it is. Every point goes
    # the mean way of the outline round it (harmonic), less and less: following its nearest point alone, neighbours that
    # follow different points folded over each other
    skirt, border = np.unique(patch.faces("skirt"), return_inverse=True)
    border = border.reshape(-1, 3)
    rim_ids = np.nonzero(patch.on_outline)[0]
    inner = np.isin(skirt, np.union1d(rim_ids, patch.faces("stay", "excised", "dermis", "nac")))
    edges, of_tri = mr.unique_edges(patch.tri)
    held = inner | np.isin(skirt, edges[np.bincount(of_tri.ravel(), minlength=len(edges)) == 1])
    way = np.where(inner[:, None], np.c_[stay_final[skirt] - k0[skirt], np.ones(len(skirt))], 0.0)
    way = mr.mean_value_solve(np.c_[patch.iso[skirt], np.zeros(len(skirt))], border, held, way)
    stay_final[skirt] = k0[skirt] + smooth01(way[:, 3:]) * way[:, :3] / np.maximum(way[:, 3:], 1e-6)
    print(f"   contorno: o resultado se afasta até {float(np.linalg.norm(stay_final[rim_ids] - k0[rim_ids], axis=1).max()):.1f} mm da pele em pé; a saia de {tech.skirt:.0f} mm absorve")
    skin = staged_skin(tech, k0, stay_final, schedule)
    opening = opening_places(tech, skin, stay_final)
    w.add(f"mamo_{key}_step_skin", sid("skin"), "Pele que fica", COLORS["skin"], 1.0, "skin", patch.faces("stay", "skirt"), skin)
    nac_final = tech.skin_final(patch.rest_chart)
    excised_ids = np.unique(patch.faces("excised"))
    res_k0 = item["resection"].model
    # where the specimen is put aside (a periareolar pattern excises no skin: the wedge alone shows the way)
    out_dir = out_direction(ch, (k0[excised_ids] if len(excised_ids) else res_k0).mean(0), st, item["resection"].volume)
    # the skin that leaves and the dermis lie on the pieces under them: a little off their surface once they are cut, or
    # the two would flicker into each other
    raised = lambda frames, faces, by=0.8, side=INWARDS: [f if i == 0 or not len(faces) else outward(f, faces, by, side) for i, f in enumerate(frames)]  # noqa: E731
    if graft:
        # free graft: the skin the graft was taken from leaves with the specimen
        w.add(f"mamo_{key}_step_nac_skin", sid("excised"), "Área doadora do enxerto", COLORS["skin"], 1.0, "skin", patch.faces("nac"), raised(removed(k0, out_dir), patch.faces("nac")))
    # skin coloured: the views of the incision onwards tint them (excised skin, de-epithelialised dermis)
    w.add(f"mamo_{key}_step_excised", sid("excised"), "Pele ressecada", COLORS["skin"], 1.0, "skin", patch.faces("excised"), raised(removed(k0, out_dir), patch.faces("excised")))
    # ---- the areola: the areolotome marks the new one on the larger areola of the case ----------------------------
    nipple = st.chart_of_rest(st.um, 0.0)
    n = 48
    disc_radii = [AREOLA_NEW / 2 * k / 6 for k in range(1, 7)]
    ring_radii = np.linspace(AREOLA_NEW / 2, areola_now / 2, 5).tolist()
    grid = nipple_grid(st, nipple, disc_radii + ring_radii[1:], n)
    lift_areola = 0.4
    disc_xs = np.vstack([nipple[None], grid[:6].reshape(-1, 2)])
    q_disc = st.skin(disc_xs, lift_areola)
    disc_k0 = st.model(q_disc)
    iso = rest.iso(q_disc[:, :2])
    theta = np.arctan2(iso[:, 0], iso[:, 1])
    theta[0] = 0.0
    rho = np.r_[0.0, np.repeat(np.arange(1, 7) / 6, n)]
    final_iso = tech.areola.points(theta, rho)
    uv = rest.uv(final_iso)
    disc_chart = np.c_[uv, st.skin_r(uv[:, 0], uv[:, 1]) + lift_areola]
    disc_final = tech.skin_final(disc_chart)
    on_areola = tech.plate(disc_k0, opening[t3](disc_final))
    disc = graft_like(disc_k0, disc_final) if graft else nac_like(disc_chart, disc_k0, disc_final)
    disc_faces = polar_faces(6, n, centre=True)
    w.add(f"mamo_{key}_step_areola", sid("nac"), "Nova aréola", COLORS["nac"], 1.0, "areola", disc_faces, disc)
    # the skin under it, as far as the areolotome
    within_tome = Polygon(rest.iso(st.skin(grid[5])[:, :2])).buffer(0)
    everywhere = shapely.box(*patch.iso.min(0) - 1, *patch.iso.max(0) + 1)
    if not graft:
        under_faces, under = clipped(patch.iso, patch.faces("nac"), within_tome)
        w.add(f"mamo_{key}_step_nac_skin", sid("skin"), "Pele sob a aréola", COLORS["skin"], 1.0, "skin", under_faces, [under(f) for f in nac_like(patch.rest_chart, k0, nac_final)])
    rim = 1 + 5 * n + np.arange(n)
    rim_theta = theta[rim]
    ring_xs = grid[5:].reshape(-1, 2)
    q_ring = st.skin(ring_xs, lift_areola)
    ring_k0 = st.model(q_ring)
    tech.ring_at = ring_k0[48 * 2 + 12], ring_k0[48 * 3 + 36]  # where its labels go
    ring_faces = polar_faces(5, n, centre=False)
    old_areola = Polygon(rest.iso(st.skin(grid[-1])[:, :2])).buffer(0)
    if not graft:
        # the rest of the old areola, beyond the pedicle, leaves with the skin round it
        old_areola = old_areola.intersection(tech.dermis.buffer(-0.2))
        ring_faces, on_pedicle = clipped(rest.iso(q_ring[:, :2]), ring_faces, old_areola)
        ring_k0 = on_pedicle(ring_k0)

    # ---- the pedicle, a soft body that the areola takes along (mammaplasty_pedicle.py); its dermis on it --------------------
    def disc_at(t: float) -> np.ndarray:
        """The areola at the time t, in frames: along its arc in the transposition (a graft has none), straight from frame to
        frame after it."""
        if t <= t3:
            return on_areola(disc_k0, disc[t3], float(np.clip((t - t2) / (t3 - t2), 0, 1))) if t3 > t2 else disc[t3]
        i = min(int(t), nf - 2)
        return disc[i] + (t - i) * (disc[i + 1] - disc[i])

    # in the crease of the fold, where skin and tissue are gathered, the pieces would come out of the closed skin by some
    # millimetres: in the frames where it is closed they are pushed back under it
    closed_skin = [(stay_final, patch.faces("stay", "skirt"), INWARDS), (disc[-1], disc_faces, OUTWARDS)]
    covered = lambda frames, gap: [eased(p, closed_skin, gap) if np.abs(s - stay_final).max() < 0.05 else p for p, s in zip(frames, skin)]  # noqa: E731

    motion = None
    if not graft:
        # the dermis of the pedicle, all round the areolotome (the skin under the new areola, in the chart of the result, is
        # not what the areolotome marks on the standing breast)
        dermis_faces, on_patch = clipped(patch.iso, patch.faces("dermis", "nac"), everywhere.difference(within_tome))
        dermis_k0 = on_patch(k0)
        shares = [(0.0, 0.0) if i <= t3 else (f["global"], buried_share(f)) for i, f in enumerate(fr)]
        motion = mp.Motion(mp.inputs(tech, item, k0, skin, stay_final, disc_at, disc_faces, rim, shares, t2, t3, (dermis_k0, dermis_faces), [ring_k0]), BURY, BEHIND)
        # it goes on into the areola and, along the base, into the skin that stays
        with_skin = mp.attached_edge(tech, bm.TECHNIQUES[kind]["pedicle"])
        motion.join(disc_k0[rim], [f[rim] for f in disc])
        motion.join(k0[with_skin], [f[with_skin] for f in skin], mp.EDGE_GIVES)
        # what is seen of it: it ends a little under the border of the old areola, which lies on the pedicle like it (one over
        # the other they would come through each other)
        drawn_faces, on_patch = clipped(patch.iso, patch.faces("dermis", "nac"), everywhere.difference(unary_union([within_tome, old_areola.buffer(-UNDER_AREOLA)])))
        dermis_frames = covered(motion.sheet(on_patch(k0)), 0.3)
        w.add(f"mamo_{key}_step_dermis", sid("dermis"), "Derme desepitelizada do pedículo", COLORS["skin"], 1.0, "skin", drawn_faces, dermis_frames)
        ring_frames = raised(motion.sheet(ring_k0), ring_faces, 0.3, OUTWARDS)
    else:
        ring_frames = raised(removed(ring_k0, out_dir), ring_faces, 0.8, OUTWARDS)  # (its dermis, the bed of the graft, is drawn further on)
    # the areola beyond the areolotome is de-epithelialised with the pedicle (free graft: it leaves with the specimen)
    w.add(f"mamo_{key}_step_areola_ring", sid("areola-ring"), "Aréola além do areolótomo", COLORS["areola-ring"], 1.0, "areola", ring_faces, ring_frames)
    tome = st.model(st.raised(grid[5], 1.0))
    v_, f_ = tube_mesh(np.vstack([tome, tome[:1]]), 0.5, 6)
    w.add(f"mamo_{key}_step_areolotome", sid("areolotome"), "Areolótomo", COLORS["marking"], 1.0, "marking", f_, static(v_))
    # the nipple stands on the disc and goes with it, neither stretched nor flattened (nipple_areola.py)
    nipple_frames, nipple_faces = na.on_disc(disc, n, na.NIPPLE_SCALE[case])
    w.add(f"mamo_{key}_step_nipple", sid("nac"), "Mamilo", COLORS["nac"], 1.0, "nipple", nipple_faces, nipple_frames)

    # ---- pieces -------------------------------------------------------------------------------------------------
    ped, res = item["pedicle"], item["resection"]
    size = lambda p, f: abs(float(np.einsum("ij,ij->", p[f[:, 0]], np.cross(p[f[:, 1]], p[f[:, 2]])))) / 6000  # noqa: E731
    pedicle_frames = None
    if ped.volume > 0:
        pedicle_frames = covered(motion.drawn(), 0.8)
        print(f"   pedículo: {len(ped.standing)} vértices sobre {len(motion.body.rest)} nós; volume da malha {size(pedicle_frames[0], ped.faces):.0f} mL, na transposição {size(pedicle_frames[t3], ped.faces):.0f}, no fim {size(pedicle_frames[-1], ped.faces):.0f}")
        # see-through, so that the vessels it keeps show inside it; the other pieces are opaque
        w.add(f"mamo_{key}_step_pedicle", sid("pedicle"), f"Pedículo {info['pedicle']}", COLORS["pedicle"], PEDICLE_OPACITY, "piece", ped.faces, pedicle_frames)
    # the specimen, under the skin that leaves with it
    leaving = [patch.faces("excised"), *([patch.faces("nac")] if graft else [])]
    res_k0 = tucked(res_k0, res.faces, [(outward(k0, f, 0.8, INWARDS), f, INWARDS) for f in leaving if len(f)] + ([(ring_frames[1], ring_faces, OUTWARDS)] if graft else []))
    w.add(f"mamo_{key}_step_resection", sid("resection"), f"Ressecção {info['resection']}", COLORS["resection"], 1.0, "piece", res.faces, removed(res_k0, out_dir))
    volumes, pillar_frames = {"medial": 0, "lateral": 0}, {}
    pillar_pieces = pillars(item["wedgeFlapMm"] if kind in FLAP_TECHNIQUES else None, item, front, inverse, st)
    pillar_motion = {}
    buried = [0.0 if i <= t3 else buried_share(f) for i, f in enumerate(fr)]
    for side, piece in pillar_pieces.items():
        edges = np.unique(np.concatenate([line_track(tech, name)[0] for name in SIDE_LINES[side] if name in LINE_GROUPS[tech.skin]] or [np.zeros(0, int)]))
        pillar_motion[side] = moves = mf.motion(mf.inputs(tech, item, side, pillar_pieces, kind in FLAP_TECHNIQUES, skin, stay_final, edges, [f["deep"] for f in fr], buried, (ped.faces, pedicle_frames) if pedicle_frames else None, t3, (disc_at, disc_faces, t2)))
        k0p, piece_faces = tech.refine_piece(piece, lambda points: moves.frames(points)[-1])
        pillar_frames[side] = covered(moves.frames(k0p), 0.3)
        print(f"   {pillar_word.lower()} {side}: {len(k0p)} vértices sobre {len(moves.body.rest)} nós, com a pele até {moves.deep:.0f} mm; volume da malha {size(k0p, piece_faces):.0f} mL, no fim {size(pillar_frames[side][-1], piece_faces):.0f}")
        w.add(f"mamo_{key}_step_pillar_{side}", sid(f"pillar-{side}"), f"{pillar_word} {side}", COLORS[f"pillar-{side}"], 1.0, "piece", piece_faces, pillar_frames[side])
        volumes[side] = round(piece.volume)

    # ---- vessels and nerves of the breast, as the tissue they run in goes ---------------------------------------------
    branches = {"artery": [], "nerve": []}
    for record in neurovascular_tracks(tech, item, pillar_pieces, anatomy, report, schedule, out_dir, motion, pillar_motion):
        tissue = record["tissue"]
        if record["kept"] and record["branch"] not in branches[tissue]:
            branches[tissue].append(record["branch"])
        # the branches the pedicle keeps are bright; the others, cut on the way to the nipple, darker
        # (two structures each: the views after the resection show only what reaches the nipple)
        color = COLORS[tissue] if record["kept"] else COLORS[f"{tissue}-cut"]
        part = ("arteries" if tissue == "artery" else "nerves") + ("" if record["kept"] else "-cut")
        w.add_tube(f"mamo_{key}_step_{record['name']}", sid(part), record["branch"], color, 1.0, tissue, record["radii"], record["courses"], record["habitus"])

    # ---- Pitanguy: the skin closes over the areola, which is marked and opened at the end ------------------------
    extra_points = {}
    if kind == "pitanguy":
        e_ids, e_frac = line_track(tech, "edge")
        cover_theta = np.linspace(-np.pi, np.pi, n, endpoint=False)
        cover_rho = np.r_[0.0, np.repeat(np.arange(1, 7) / 6, n)]
        cover_th = np.r_[0.0, np.tile(cover_theta, 6)]
        c_iso = tech.areola.points(cover_th, cover_rho)
        c_uv = rest.uv(c_iso)
        cover_final = tech.skin_final(np.c_[c_uv, st.skin_r(c_uv[:, 0], c_uv[:, 1]) + 0.25])
        # the skin of the flaps closes over the areola like a curtain hung on the edge of the pedicle's dermis: every
        # point of the disc starts on the point of that edge that the closure brings to its angle
        rim_at = cover_final[1 + 5 * n: 1 + 6 * n]
        angle_index = np.r_[n // 2, np.tile(np.arange(n), 6)]
        fraction = (cover_theta[angle_index] + np.pi) / (2 * np.pi)
        frames = []
        for i, f in enumerate(fr):
            edge_now = skin[i][e_ids]
            edge_at = np.stack([np.interp(fraction, e_frac, edge_now[:, c]) for c in range(3)], 1)
            if ids[i] == "abertura":
                # the disc of skin is cut out and lifted off: the areola comes out through the opening
                frames.append(cover_final + 28.0 * radial_of(ch, cover_final.mean(0)) + np.array([0.0, 12.0, 0.0]))
            elif f["areola"] == 0.0:
                # not there yet, and no view shows it: spread as it will lie, the rest position its relief and tone are read from
                frames.append(cover_final)
            else:
                frames.append(edge_at + f["areola"] * (cover_final - rim_at[angle_index]))
        frames, faces = lipped(frames, polar_faces(6, n, centre=True), n, radial_of(ch, cover_final.mean(0)))
        w.add(f"mamo_{key}_step_cover", sid("disc"), "Pele sobre a nova aréola", COLORS["skin"], 1.0, "skin", faces, frames)
        ring_uv = rest.uv(tech.areola.points(np.linspace(-np.pi, np.pi, 97), 0.97))
        v_, f_ = tube_mesh(tech.skin_final(np.c_[ring_uv, st.skin_r(ring_uv[:, 0], ring_uv[:, 1]) + 0.7]), 0.5, 6)
        w.add(f"mamo_{key}_step_cover_ring", sid("disc-ring"), "Marcação da nova aréola", COLORS["marking"], 1.0, "marking", f_, static(v_))
        extra_points["cover"] = [round(float(x) * MM, 5) for x in frames[0][1 + 2 * n + n // 4]]
        extra_points["cover-ring"] = [round(float(x) * MM, 5) for x in v_[len(v_) // 4]]

    # ---- free graft: its bed, the skin round point A outside the pattern, closes into the apex of the cone --------------
    if graft:
        e_ids, e_frac = line_track(tech, "edge")
        rays, rings_ = n + 1, 6
        t_ray = np.linspace(0, 1, rays)
        headings = -bm.T_ANGLE / 2 - (360 - bm.T_ANGLE) * t_ray  # from the medial limb, over the top, to the lateral one
        site_r = AREOLA_NEW / 2
        ray_points = [st.march(np.array([0.0, 0.0]), heading, site_r) for heading in headings]
        bed_xs = [np.array([0.0, 0.0])]
        for k in range(1, rings_ + 1):
            bed_xs += [ray[min(int(round(site_r * k / rings_)), len(ray) - 1)] for ray in ray_points]
        bed_k0 = st.model(st.skin(np.array(bed_xs), 0.25))
        rho_b = np.r_[0.0, np.repeat(np.arange(1, rings_ + 1) / rings_, rays)]
        th_b = np.r_[0.0, np.tile(-np.pi + 2 * np.pi * t_ray, rings_)]
        b_uv = rest.uv(tech.areola.points(th_b, rho_b))
        bed_final = tech.skin_final(np.c_[b_uv, st.skin_r(b_uv[:, 0], b_uv[:, 1]) + 0.25])
        rim_b = 1 + (rings_ - 1) * rays + np.arange(rays)
        ray_of = np.r_[0, np.tile(np.arange(rays), rings_)]
        frames = []
        for i, f in enumerate(fr):
            blend = bed_k0 + f["areola"] * (bed_final - bed_k0)
            edge_now = skin[i][e_ids]
            edge_at = np.stack([np.interp(t_ray, e_frac, edge_now[:, c]) for c in range(3)], 1)
            # the border of the bed is the edge of the skin that stays: it follows that edge in every frame
            frames.append(blend + rho_b[:, None] * (edge_at[ray_of] - blend[rim_b][ray_of]))
        frames, faces = lipped(frames, sector_faces(rings_, rays), rays, radial_of(ch, bed_final.mean(0)), closed=False)
        w.add(f"mamo_{key}_step_bed", sid("dermis"), "Leito do enxerto", COLORS["skin"], 1.0, "skin", faces, frames)
        ring_uv = rest.uv(tech.areola.points(np.linspace(-np.pi, np.pi, 97), 0.97))
        v_, f_ = tube_mesh(tech.skin_final(np.c_[ring_uv, st.skin_r(ring_uv[:, 0], ring_uv[:, 1]) + 0.7]), 0.5, 6)
        w.add(f"mamo_{key}_step_bed_ring", sid("disc-ring"), "Marcação do leito do enxerto", COLORS["marking"], 1.0, "marking", f_, static(v_))
        extra_points["bed"] = [round(float(x) * MM, 5) for x in frames[0][1 + 2 * rays + rays // 2]]
        extra_points["cover-ring"] = [round(float(x) * MM, 5) for x in v_[len(v_) // 4]]

    # ---- sutures --------------------------------------------------------------------------------------------------
    seams = sutures(tech, skin, disc, rim, rim_theta, {side: pillar_frames.get(side) or pedicle_frames for side in ("medial", "lateral")})
    for group, (stitches, edges) in seams.items():
        frames, faces = suture_mesh(stitches, edges, nf)
        # the areola has its own structure: in Pitanguy's technique it is only sutured once the skin over it is opened
        w.add(f"mamo_{key}_step_suture_{group.replace('-', '_')}", sid("sutures-areola" if group == "areola" else "sutures"), {"T": "Ponto em T", "vertical": "Sutura vertical", "fold-medial": "Sutura no sulco, medial", "fold-lateral": "Sutura no sulco, lateral", "areola": "Sutura da aréola", "deep": "Pontos profundos"}[group], SEAM_COLORS[group], 1.0, "marking", faces, frames)
        # its label is on the middle stitch: a vertex of it, where the first frame has it (anchors). Half way between the two
        # edges, still apart in that frame, the nearest thing may be another suture (a stitch has 8 vertices, suture_mesh)
        extra_points[f"seam-{group}"] = [round(float(x) * MM, 5) for x in frames[0][8 * (len(stitches) // 2)]]

    # ---- arrows: where things go in every step, drawn while it plays ---------------------------------------------------
    arrows = []

    def arrow(frame: int, a, b, color: str) -> None:
        a, b = np.asarray(a, float), np.asarray(b, float)
        if np.linalg.norm(b - a) >= 4.0:
            arrows.append({"frame": frame, "from": [round(float(x) * MM, 5) for x in a], "to": [round(float(x) * MM, 5) for x in b], "color": color})

    arrow(t2, res_k0.mean(0), res_k0.mean(0) + out_dir, COLORS["resection"])
    if graft:
        # the graft is lifted off at the incision and laid on its bed in the last frame
        arrow(t_harvest, disc_k0[0], disc[t_harvest][0], COLORS["nac"])
        arrow(nf - 1, disc[ids.index("leito")][0], disc[nf - 1][0], COLORS["nac"])
    else:
        arrow(t3, disc[t2][0], disc[t3][0], COLORS["nac"])
    for i in range(t3 + 1, nf):
        if ":" in ids[i]:
            continue
        prev = max(j for j in range(i) if ":" not in ids[j])
        for side, frames_ in pillar_frames.items():
            arrow(i, frames_[prev].mean(0), frames_[i].mean(0), COLORS[f"pillar-{side}"])
        for group, (stitches, _) in seams.items():
            if group == "deep":
                continue
            # the two edges of the middle stitch of a suture that closes in this stage, going to meet
            a, b = stitches[len(stitches) // 2]
            if np.linalg.norm(a[prev] - b[prev]) - np.linalg.norm(a[i] - b[i]) > 4.0:
                arrow(i, a[prev], a[i], SEAM_COLORS[group])
                arrow(i, b[prev], b[i], SEAM_COLORS[group])
        if ids[i] == "abertura":
            arrow(i, disc[prev][0], disc[i][0], COLORS["nac"])

    # ---- measurements of the marking ---------------------------------------------------------------------------------
    measures, values = [], {"areolaNowMm": areola_now, "areolaNewMm": AREOLA_NEW}
    climb = np.c_[np.zeros(80), np.linspace(nipple[1], 0.0, 80)]
    values["ascensionMm"] = round(float(bb.polyline_length(st.model(st.skin(climb)))), 1)
    climb_k0 = st.model(st.raised(climb, 1.0))
    measures += [tube_mesh(piece, 0.45, 5, capped=True) for piece in dashes(climb_k0)]
    extra_points["measure-ascension"] = [round(float(x) * MM, 5) for x in climb_k0[len(climb_k0) // 2]]
    points_xs = {name: np.asarray(xs, float) for name, xs in item["points"].items()}
    if "B" in points_xs and "C" in points_xs:
        across = points_xs["B"] + np.linspace(0, 1, 80)[:, None] * (points_xs["C"] - points_xs["B"])
        across_k0 = st.model(st.raised(across, 1.0))
        values["bcMm"] = round(float(np.linalg.norm(across_k0[0] - across_k0[-1])), 1)
        measures += [tube_mesh(piece, 0.45, 5, capped=True) for piece in dashes(across_k0)]
        extra_points["measure-bc"] = [round(float(x) * MM, 5) for x in across_k0[len(across_k0) // 2]]
    v_, f_ = merge(measures)
    w.add(f"mamo_{key}_step_measures", sid("measures"), "Medidas", COLORS["measure"], 1.0, "marking", f_, static(v_))
    for name, xs in item["lines"].items():
        xs = np.asarray(xs, float)
        s_ = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xs, axis=0), axis=1))]
        mid = np.array([np.interp(s_[-1] / 2, s_, xs[:, 0]), np.interp(s_[-1] / 2, s_, xs[:, 1])])
        # the marking of the plans is a rest-pose structure: its anchors are rest points
        extra_points[f"line:{name}"] = [round(float(x) * MM, 5) for x in ch.to_model(st.skin(mid[None]))[0]]

    # ---- scars of the result ---------------------------------------------------------------------------------------
    scars = scar_lines(tech)
    for n_, (label, iso_line) in enumerate(scars):
        uv_ = rest.uv(iso_line)
        pts = tech.skin_final(np.c_[uv_, st.skin_r(uv_[:, 0], uv_[:, 1]) + SCAR_LIFT])
        v_, f_ = tube_mesh(pts, SCAR_RADIUS, 6, capped=np.linalg.norm(pts[0] - pts[-1]) > SCAR_RADIUS)
        w.add(f"mamo_{key}_step_scar_{n_}", sid("scars"), label, COLORS["scar"], 1.0, "marking", f_, static(v_))
        extra_points[f"scar-{n_}"] = [round(float(x) * MM, 5) for x in v_[(len(v_) // 12) * 6]]
        if label == "Cicatriz vertical":
            values["verticalScarMm"] = round(float(bb.polyline_length(pts)), 1)
    values["areolaResultMm"] = round(mean_width(disc_final[rim]), 1)
    # the pedicle, its dermis, the areola beyond the areolotome, the vessels and nerves (and a graft's bed) lie behind the
    # areola in every frame: the transposition and the closure may not bring any of them over it
    w.settle(f"mamo_{key}_step_areola", {sid("pedicle"), sid("dermis"), sid("areola-ring"), sid("arteries"), sid("nerves"), sid("arteries-cut"), sid("nerves-cut")})
    # (the pillars and flaps make room for it by themselves, mammaplasty_flaps.py: only what is left right over it goes)
    w.settle(f"mamo_{key}_step_areola", {sid("pillar-medial"), sid("pillar-lateral")}, apart=True)
    # points of labels and measures go with the habitus too
    for name, point in extra_points.items():
        at = np.array(point) / MM
        extra_points[name] = [round(float(x) * MM, 5) for x in at + w.habitus_offsets(at[None])[0]]
    return tech, w, volumes, branches, extra_points, values, arrows


def radial_of(ch, point: np.ndarray) -> np.ndarray:
    theta = ch.to_chart(point[None])[0][0] / bb.RREF
    return np.array([-ch.s * np.sin(theta), 0.0, np.cos(theta)])


def anchors(tech: Technique, writer: Writer) -> dict:
    """Label anchors of the step views: a vertex of every piece near its middle, where its first frame puts it
    (model units). The viewer snaps a label to that vertex and then follows it through the key frames
    (scripts/app/check_views.mjs: every point is on its piece in that frame)."""
    key = tech.key
    by_name = {m["name"]: m for m in writer.meshes}

    def nearest(name: str, target=None) -> list[float]:
        p = by_name[name]["full"][0]
        t = p.mean(0) if target is None else target
        return [round(float(x) * MM, 5) for x in p[np.argmin(np.linalg.norm(p - t, axis=1))]]

    def inmost(name: str) -> list[float]:
        """The vertex of a piece of skin farthest from its edges (the middle of all of them, inside the breast, is near any)."""
        p, faces = by_name[name]["full"][0], by_name[name]["faces"]
        edges, times = np.unique(np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1), axis=0, return_counts=True)
        away = cKDTree(p[np.unique(edges[times == 1])]).query(p)[0]
        return [round(float(x) * MM, 5) for x in p[np.argmax(away)]]

    # a technique may lack a part (no pedicle with a free graft, no excised skin in a periareolar pattern)
    out = {part: at(f"mamo_{key}_step_{part}") for part, at in (("pedicle", nearest), ("resection", nearest), ("excised", inmost), ("dermis", inmost)) if f"mamo_{key}_step_{part}" in by_name}
    disc = by_name[f"mamo_{key}_step_areola"]["full"]
    out["nac"] = [round(float(x) * MM, 5) for x in disc[0][1 + 48 * 3]]
    out["areola-ring"] = nearest(f"mamo_{key}_step_areola_ring", tech.ring_at[0])
    out["areola-now"] = nearest(f"mamo_{key}_step_areola_ring", tech.ring_at[1])
    tome = by_name[f"mamo_{key}_step_areolotome"]["full"][0]
    out["areolotome"] = [round(float(x) * MM, 5) for x in tome[len(tome) // 4]]
    out |= {f"pillar-{side}": nearest(f"mamo_{key}_step_pillar_{side}") for side in ("medial", "lateral") if f"mamo_{key}_step_pillar_{side}" in by_name}
    for kind in ("arteries", "nerves"):
        # the label of the vessels sits on one that reaches the nipple, or on a cut one if none does
        meshes = [m for m in writer.meshes if m["structure"] == f"mamo-step-{kind}-{key}"] or [m for m in writer.meshes if m["structure"] == f"mamo-step-{kind}-cut-{key}"]
        if meshes:
            p = meshes[0]["full"][0]
            out[kind] = [round(float(x) * MM, 5) for x in p[int(len(p) * 0.8)]]
    # where the camera of the sequence looks: between the nipple before and after, 30 mm deep to the skin
    out["centre"] = [round(float(x) * MM, 5) for x in (disc[0][0] + disc[-1][0]) / 2 - np.array([0.0, 0.0, 30.0])]
    return out


def main() -> None:
    cases = [c for c in bm.CASES if "--case" not in sys.argv or c == sys.argv[sys.argv.index("--case") + 1]]
    for case in cases:
        write_case(case)


def write_case(case: str) -> None:
    suffix = bm.CASES[case]["suffix"]
    last = Path(str(OUT_JSON).format(suffix=suffix))
    before_this = json.loads(last.read_text()) if last.exists() else None
    if before_this and "--solve" not in sys.argv:
        KNOWN_RESULTS.update({key: mr.from_json(item["result"]) for key, item in before_this["techniques"].items() if item["result"].get("pouch")})
    # `--technique wise`: only that one is built again; the others stay as the last build left them
    chosen = sys.argv[sys.argv.index("--technique") + 1] if "--technique" in sys.argv else None
    breast, st, front, inverse, state = bm.case_setup(case)
    drawn = st.on_the_mesh()  # what the steps draw goes on into the skin of the trunk
    rest = mr.Rest(drawn, bm.Pen(st))
    # the very pieces of build_mammaplasty.py: same design (pedicle thinning, undermining) for this case
    plan = bm.techniques(st, front, inverse, bm.load_design(case), bm.CASES[case]["techniques"])
    mound_ml = bb.mound_volumes(breast)[state + 1]
    model = json.loads(bb.OUT_JSON.read_text())
    before = model["measurements"]["op"][case]
    notch = bb.layer_landmark("esterno.incisura-jugular")
    anatomy = json.loads(bm.ANATOMY_JSON.read_text())
    report = bm.neurovascular(st, front, plan)
    structures, manifest, techniques = {}, [], {}
    figures_dir = Path(sys.argv[sys.argv.index("--figures") + 1]) if "--figures" in sys.argv else None
    for kind, item in plan.items():
        info = bm.TECHNIQUES[kind]
        if chosen not in (None, kind):
            key = bm.case_key(kind, case)
            own = lambda structure: structure.startswith("mamo-step-") and structure.endswith(f"-{key}")  # noqa: B023, E731
            techniques[key] = before_this["techniques"][key]
            structures |= {ident: value for ident, value in before_this["structures"].items() if own(ident)}
            manifest += [mesh for mesh in before_this["meshes"] if own(mesh["structure"])]
            continue
        tech, writer, volumes, branches, extra_points, values, arrows = build(kind, case, item, drawn, front, inverse, rest, mound_ml, anatomy, report, before, notch)
        key = tech.key
        out_bin = Path(str(OUT_BIN).format(key=key))
        records, box_ = writer.write(out_bin)
        m = measure(tech, before, notch)
        width, length = mr.lower_pole(breast, tech.result)
        print(f"   mamilo {NIPPLE_ABOVE_FOLD:.0f} mm acima do sulco; polo inferior de {width:.0f} mm de largura por {length:.0f} mm: razão {width / length:.2f}")
        print(f"   antes {m['before']}\n   depois {m['after']}\n   medidas {values}")
        print(f"   vasos e nervos do pedículo: {branches}")
        # the content hash keeps the service worker (cache first) from serving an older binary with newer data
        digest = hashlib.sha1(out_bin.read_bytes()).hexdigest()[:10]
        techniques[key] = {
            "technique": kind, "case": case,
            "bin": f"models/hybrid/{out_bin.name}?v={digest}", **box_,
            "frames": [{"id": fid, "label": label} for fid, label, _ in SCHEDULES[kind]],
            "result": mr.to_json(tech.result), "nippleAboveFoldMm": NIPPLE_ABOVE_FOLD, "lowerPoleMm": [round(width), round(length)], "measurements": m, "measures": values, "pillarsMl": volumes, "branches": branches, "arrows": arrows,
            "points": {**anchors(tech, writer), **extra_points},
            "meshes": records,
        }
        words = {"label": info["label"], "pedicle": info["pedicle"], "resection": info["resection"], "pillar": "Retalho" if kind in FLAP_TECHNIQUES else "Pilar"}
        labels = {**KINDS, **(GRAFT_KINDS if tech.graft else {}), **(RING_KINDS if tech.skin == "ring" else {})}
        for mesh in writer.meshes:
            part = mesh["structure"][len("mamo-step-"): -len(key) - 1]
            structures.setdefault(mesh["structure"], {"label": labels[part].format(**words), "group": "Mamoplastia", "visible": False, "labelAnchor": [round(float(x) * MM, 4) for x in mesh["full"][0].mean(0)], "meshNames": []})["meshNames"].append(mesh["name"])
            manifest.append({"name": mesh["name"], "structure": mesh["structure"], "tissue": mesh["tissue"], "source": bm.SOURCE, "sourceName": mesh["label"], "license": bm.LICENSE, "triangles": int(len(mesh["faces"])), "color": mesh["color"], "opacity": mesh["opacity"]})
        if figures_dir is not None:
            review(tech, writer, figures_dir)
    # where the skin of the trunk gives way to the patch of each technique (rest chart u, v of the operated side)
    hole = rest.uv(np.array(tech.patch.mesh_domain.buffer(-1.5).simplify(0.3).exterior.coords))
    out = {
        "version": 5, "source": bm.SOURCE, "case": case, "state": case,
        "hole": [[round(float(u), 2), round(float(v), 2)] for u, v in hole],
        "techniques": techniques, "structures": structures, "meshes": manifest,
    }
    out_json = Path(str(OUT_JSON).format(suffix=suffix))
    out_json.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    sizes = ", ".join(f"{k} {v['byteLength'] / 1e3:.0f} kB" for k, v in techniques.items())
    print(f"wrote {out_json.relative_to(bb.ROOT)} ({out_json.stat().st_size / 1e3:.0f} kB) and binaries: {sizes}")


def out_direction(ch, centre: np.ndarray, st, specimen_ml: float = OUT_REFERENCE_ML) -> np.ndarray:
    """Where the specimen is put aside: forwards, medially and down, further for a larger specimen (cube root of its
    volume), so that it lies below the breast and in front of the epigastrium, seen whole from the front."""
    scale = float(np.clip((specimen_ml / OUT_REFERENCE_ML) ** (1 / 3), 1.0, 2.2))
    radial = radial_of(ch, centre)
    medial = np.array([ch.s, 0.0, 0.0])  # the operated side lies towards -x
    return scale * (radial * OUT_OFFSET["radial"] + medial * OUT_OFFSET["medial"] + np.array([0.0, -OUT_OFFSET["down"], 0.0]))


def scar_lines(tech: Technique) -> list[tuple[str, np.ndarray]]:
    """Suture lines of the result in the isotropic rest chart (the skin the result state then shapes)."""
    rest, r = tech.rest, float(tech.areola(np.pi))
    circle = tech.areola.points(np.linspace(-np.pi, np.pi, 120))
    fold_bottom = np.array([0.0, float(np.interp(tech.st.um, tech.st.us, tech.st.V[:, -1]))])
    out = [("Cicatriz periareolar", circle)]
    if tech.skin == "ring":
        return out  # the only scar of a periareolar pattern
    if tech.fold_ends is not None:
        out.append(("Cicatriz vertical", np.c_[np.zeros(60), np.linspace(-r, fold_bottom[1] + 0.5, 60)]))
        d, e = tech.fold_ends
        out.append(("Cicatriz no sulco", rest.outline_between(e, d, below=True)))
    else:
        f_y = float(tech.named["seam"][0, 1])
        out.append(("Cicatriz vertical", np.c_[np.zeros(40), np.linspace(-r, f_y, 40)]))
    return out


def review(tech: Technique, writer: Writer, out: Path) -> None:
    """Renders of every key frame (pieces inside the see-through skin) and of the result (opaque skin, scars)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from pilot_mammaplasty import splat

    out.mkdir(parents=True, exist_ok=True)
    ch, st, breast = tech.ch, tech.st, tech.breast
    other = bb.Breast("contra", (ch.xc, ch.zc))
    skin_pos, skin_idx = bb.mesh(bb.SKIN)
    q = ch.to_chart(skin_pos)
    iso = tech.rest.iso(q[:, :2])
    inside = shapely.contains_xy(tech.patch.mesh_domain.buffer(-1.5), iso[:, 0], iso[:, 1])
    trunk = ch.to_model(bb.deform(breast, q, only=st.k)[st.k])
    trunk = other.ch.to_model(bb.deform(other, other.ch.to_chart(trunk), only=st.k)[st.k])
    trunk_idx = skin_idx[~inside[skin_idx].all(1)]
    rgb = lambda h: tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))  # noqa: E731
    centre = tuple(ch.to_model(bb.deform(breast, ch.nipple[None], only=st.k)[st.k])[0] + np.array([10.0, 10.0, -40.0]))
    hidden = ("measures", "areolotome", "disc-ring", "scars")

    def frame(k: int, solid: bool):
        layers = [(trunk, trunk_idx, rgb(COLORS["skin"]), 1.0)]
        for m in writer.meshes:
            kind = m["structure"][len("mamo-step-"): -len(tech.key) - 1]
            if (kind in hidden and not (solid and kind == "scars")) or (solid and m["tissue"] in ("piece", "artery", "nerve")):
                continue
            alpha = 1.0 if (solid or m["tissue"] != "skin") else 0.3
            layers.append((m["full"][k], m["faces"], rgb(m["color"]), alpha))
        return np.hstack([splat(layers, yaw, pitch, centre, half=150, size=360, spacing=0.75) for yaw, pitch in ((0, 0), (45, 0), (88, 0))])

    rows = [frame(k, False) for k in range(3, writer.count)] + [frame(writer.count - 1, True)]
    plt.imsave(out / f"passos-{tech.key}.png", np.vstack(rows))


if __name__ == "__main__":
    main()
