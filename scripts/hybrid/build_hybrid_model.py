"""Builds the hybrid female torso model used by the viewer.

Sources (all real, segmented anatomy):
  * HRA / NIH Visible Human Female: the skin (trunk and arms) and both mammary glands
    (adipose body, lobes, lactiferous ducts and sinuses, suspensory ligaments) and the place of the nipples; the
    nipple-areola complex itself is modelled (nipple_areola.py).
  * BodyParts3D 4.3 (DBCLS): skeleton, muscles, and every named vessel and nerve of the axilla, chest wall, abdominal
    wall and arm.
  * BodyParts3D 3.0 (DBCLS): latissimus dorsi (absent from 4.x).
  * Z-Anatomy: axillary lymph-node groups, fasciae, abdominal wall muscles, neck muscles, radius and ulna, sixth
    cervical vertebra and coccyx, intercostal, suprascapular, axillary and lateral pectoral nerves (absent from BP3D 4.3).

How the references are kept (docs/plano-revisao-modelos.md, phase 2):
  * BodyParts3D is one body in one frame; Z-Anatomy is brought into it with one similarity estimated from shared
    muscles (RMS ~2 mm).
  * The HRA skin and breasts are placed with one rigid transform at true scale (skin-to-skin ICP on the trunk, then the
    symmetry plane of the donor on that of the source). They are never reshaped, but for the back of the breast.
  * The deep anatomy is male; the skin is female. One smooth, invertible map of space (body_fit.py) gives all the deep
    structures, together, the shape of her body: depth under the skin, breast base, pelvis, spine, shoulder and arms.
  * Relations that the source has wrong are corrected locally, by the same kind of map (body_local.py).
  * The posterior face of the breast is compressed in depth so it rests on the chest wall (front surface, nipple and
    areola stay fixed); its magnitude is in the manifest.
  * The operative side is modelled on the source LEFT side, where BodyParts3D 4.3 contains the complete brachial plexus
    branches (thoracodorsal, long thoracic, pectoral, intercostobrachial nerves). What the source only has on that side
    is mirrored to the other one, at lower resolution, in structures of their own (`contralateral-*`).
  * The whole assembly is then reflected as one rigid body so the operative side is presented as the RIGHT side used by
    the surgical atlas (frame.py). A global reflection keeps every spatial relationship.

Usage: python3 scripts/hybrid/build_hybrid_model.py
Sources are expected under assets/source/hybrid/ (see scripts/hybrid/README.md).
"""

from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path

import fast_simplification
import pyfqmr
import numpy as np
import trimesh
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
import nipple_areola  # noqa: E402
from body_fasciae import lay_fasciae  # noqa: E402
from body_fit import BodyFit  # noqa: E402
from body_local import clear_skin, correct  # noqa: E402
from body_skin import border_edges, clip_mesh, neck_field, push_off, skin_pieces  # noqa: E402
from frame import VIEW_SCALE, from_view, to_view  # noqa: E402
from meshio_utils import apply, dump_json, icp, load_glb_meshes, load_obj, load_stl, load_za, sample_surface, weld  # noqa: E402
from surface import Surface  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assets" / "source" / "hybrid"
OUT_GLB = ROOT / "assets" / "build" / "hybrid-torso.raw.glb"
OUT_MANIFEST = ROOT / "src" / "data" / "hybridTorsoManifest.json"

LICENSES = {
    "HRA": "CC BY 4.0",
    "BodyParts3D 4.3": "CC BY-SA 2.1 JP (DBCLS); official archive now lists CC BY 4.0",
    "BodyParts3D 3.0": "CC BY-SA 2.1 JP (DBCLS); official archive now lists CC BY 4.0",
    "Z-Anatomy": "CC BY-SA 4.0",
}

# --------------------------------------------------------------------------------------
# Structure catalogue: id -> (label, tissue default, default visible)
# --------------------------------------------------------------------------------------
STRUCTURES: dict[str, dict] = {
    "skin": {"label": "Pele do tronco", "group": "Superfície", "visible": True},
    "arm-skin": {"label": "Pele do braço e da mão", "group": "Superfície", "visible": True},
    "skin-closures": {"label": "Fechamento dos cortes da pele", "group": "Superfície", "visible": True},
    "breast": {"label": "Glândula mamária: lobos, ductos e seios", "group": "Mama", "visible": True},
    "breast-fat": {"label": "Tecido adiposo mamário", "group": "Mama", "visible": True},
    "breast-ligaments": {"label": "Ligamentos suspensores (Cooper)", "group": "Mama", "visible": False},
    "nipple-areola": {"label": "Mamilo, aréola e tubérculos", "group": "Mama", "visible": True},
    "contralateral-breast": {"label": "Mama contralateral", "group": "Mama", "visible": True},
    "latissimus-dorsi": {"label": "Músculo grande dorsal", "group": "Músculos", "visible": True},
    "serratus-anterior": {"label": "Serrátil anterior", "group": "Músculos", "visible": False},
    "pectoralis-major": {"label": "Peitoral maior", "group": "Músculos", "visible": False},
    "pectoralis-minor": {"label": "Peitoral menor", "group": "Músculos", "visible": False},
    "subclavius": {"label": "Subclávio", "group": "Músculos", "visible": False},
    "trapezius": {"label": "Trapézio", "group": "Músculos", "visible": False},
    "rhomboids": {"label": "Romboides", "group": "Músculos", "visible": False},
    "levator-scapulae": {"label": "Levantador da escápula", "group": "Músculos", "visible": False},
    "teres-major": {"label": "Redondo maior", "group": "Músculos", "visible": False},
    "teres-minor": {"label": "Redondo menor", "group": "Músculos", "visible": False},
    "subscapularis": {"label": "Subescapular", "group": "Músculos", "visible": False},
    "infraspinatus": {"label": "Infraespinhal", "group": "Músculos", "visible": False},
    "supraspinatus": {"label": "Supraespinhal", "group": "Músculos", "visible": False},
    "deltoid": {"label": "Deltoide", "group": "Músculos", "visible": False},
    "coracobrachialis-biceps": {"label": "Coracobraquial e bíceps", "group": "Músculos", "visible": False},
    "triceps": {"label": "Tríceps braquial", "group": "Músculos", "visible": False},
    "neck-muscles": {"label": "Esternocleidomastóideo e escalenos", "group": "Músculos", "visible": False},
    "external-oblique": {"label": "Oblíquo externo", "group": "Músculos", "visible": False},
    "internal-oblique": {"label": "Oblíquo interno", "group": "Músculos", "visible": False},
    "transversus-abdominis": {"label": "Transverso do abdome", "group": "Músculos", "visible": False},
    "rectus-abdominis": {"label": "Retos do abdome e piramidais", "group": "Músculos", "visible": False},
    "serratus-posterior": {"label": "Serráteis posteriores", "group": "Músculos", "visible": False},
    "intercostal-muscles": {"label": "Músculos intercostais", "group": "Músculos", "visible": False},
    "contralateral-pectoral": {"label": "Peitorais contralaterais", "group": "Músculos", "visible": False},
    "contralateral-superficial-muscles": {"label": "Músculos superficiais contralaterais", "group": "Músculos", "visible": False},
    "contralateral-deep-muscles": {"label": "Músculos profundos contralaterais", "group": "Músculos", "visible": False},
    "pectoral-fascia": {"label": "Fáscia peitoral", "group": "Fáscias", "visible": False},
    "clavipectoral-fascia": {"label": "Fáscia clavipeitoral", "group": "Fáscias", "visible": False},
    "thoracolumbar-fascia": {"label": "Fáscia toracolombar", "group": "Fáscias", "visible": False},
    "deltoid-fascia": {"label": "Fáscia deltoidea", "group": "Fáscias", "visible": False},
    "abdominal-fascia": {"label": "Fáscia do abdome, linha alba e ligamentos inguinais", "group": "Fáscias", "visible": False},
    "contralateral-fasciae": {"label": "Fáscias contralaterais", "group": "Fáscias", "visible": False},
    "axillary-vessels": {"label": "Artéria e veia axilares", "group": "Vasos", "visible": False},
    "subclavian-vessels": {"label": "Artéria e veia subclávias", "group": "Vasos", "visible": False},
    "thoracoacromial-vessels": {"label": "Artéria toracoacromial e ramos", "group": "Vasos", "visible": False},
    "lateral-thoracic-vessels": {"label": "Vasos torácicos laterais", "group": "Vasos", "visible": False},
    "subscapular-vessels": {"label": "Vasos subescapulares e circunflexos da escápula", "group": "Vasos", "visible": False},
    "thoracodorsal-vessels": {"label": "Vasos toracodorsais (pedículo)", "group": "Vasos", "visible": True},
    "circumflex-humeral-vessels": {"label": "Vasos circunflexos do úmero", "group": "Vasos", "visible": False},
    "brachial-vessels": {"label": "Vasos braquiais, cefálica e basílica", "group": "Vasos", "visible": False},
    "internal-thoracic-vessels": {"label": "Vasos torácicos internos", "group": "Vasos", "visible": False},
    "intercostal-vessels": {"label": "Vasos intercostais", "group": "Vasos", "visible": False},
    "scapular-cervical-vessels": {"label": "Vasos supraescapulares e cervicais transversos", "group": "Vasos", "visible": False},
    "epigastric-vessels": {"label": "Vasos epigástricos e ilíacos externos", "group": "Vasos", "visible": False},
    "contralateral-vessels": {"label": "Vasos e linfonodos contralaterais", "group": "Vasos", "visible": False},
    "thoracodorsal-nerve": {"label": "Nervo toracodorsal", "group": "Nervos", "visible": True},
    "long-thoracic-nerve": {"label": "Nervo torácico longo", "group": "Nervos", "visible": False},
    "pectoral-nerves": {"label": "Nervos peitorais medial e lateral", "group": "Nervos", "visible": False},
    "intercostobrachial-nerve": {"label": "Nervo intercostobraquial", "group": "Nervos", "visible": False},
    "intercostal-nerves": {"label": "Nervos intercostais", "group": "Nervos", "visible": False},
    "brachial-plexus": {"label": "Plexo braquial (troncos, fascículos, ramos) e supraescapular", "group": "Nervos", "visible": False},
    "arm-nerves": {"label": "Nervos axilar, radial, mediano, ulnar e musculocutâneo", "group": "Nervos", "visible": False},
    "contralateral-nerves": {"label": "Nervos contralaterais", "group": "Nervos", "visible": False},
    "axillary-lymph-nodes": {"label": "Linfonodos axilares e paraesternais", "group": "Linfáticos", "visible": False},
    "chest-wall": {"label": "Costelas, esterno, coluna e sacro", "group": "Esqueleto", "visible": True},
    "costal-cartilages": {"label": "Cartilagens costais", "group": "Esqueleto", "visible": True},
    "axilla": {"label": "Escápula, clavícula e úmero", "group": "Esqueleto", "visible": True},
    "forearm-bones": {"label": "Rádio e ulna", "group": "Esqueleto", "visible": False},
    "iliac-crest": {"label": "Ossos do quadril (crista ilíaca)", "group": "Esqueleto", "visible": False},
}

# BP3D 4.3 selection ids -> viewer structure ids (where they differ)
BP43_STRUCTURE_MAP = {"spine": "chest-wall", "scapula-clavicle": "axilla", "humerus": "axilla"}
# Heavy meshes that are reduced (share kept, by structure or by name); every other mesh of the operated side keeps its
# full source resolution. For the three muscles, 99% of the source vertices stay within 0.2 mm of the reduced surface.
DECIMATE = {"intercostal-muscles": 0.3, "contralateral-breast-fat": 0.2, "Left latissimus dorsi": 0.25, "Left external oblique": 0.4, "Left serratus anterior": 0.5}

# Phone model: share of the triangles kept per tissue (the skin keeps all of its own, the nipple and areola most) and
# the largest simplification error accepted (relative to the mesh diagonal, absolute cap in mm), as gltfpack -se did.
OUT_GLB_MOBILE = ROOT / "assets" / "build" / "hybrid-torso-mobile.raw.glb"
MOBILE_KEEP = {
    "skin": 1.0, "closure": 1.0, "nipple": 1.0, "areola": 1.0, "lymph-node": 0.5, "nerve": 0.45, "fat": 0.4, "gland": 0.35, "duct": 0.35,
    "ligament": 0.35, "fascia": 0.35, "artery": 0.3, "vein": 0.3, "cartilage": 0.3, "bone": 0.2, "muscle": 0.17,
}
MOBILE_MAX_ERROR = (0.015, 2.0)
MOBILE_LOOSE = {"intercostal-muscles": (0.015, 3.6)}  # thin sheets behind the others: 99% of the surface within 2 mm
MOBILE_CONTEXT_KEEP = 0.5  # on top of that, for what is only context: the mirrored side and the inside of the other breast
# the skin has its own rule (reduce_skin): the breasts, their surroundings and the borders keep every triangle
ARM_SKIN_KEEP, MOBILE_ARM_SKIN_KEEP, MOBILE_TRUNK_SKIN_KEEP = 0.6, 0.27, 0.45
BREAST_SKIN_MM = 165.0  # around each nipple
SEAM_MM = 7.0  # beside every border
# Structures of the side that is not operated: context, so they are reduced on the desktop too
MIRROR_KEEP = {"muscle": 0.17, "fascia": 0.35, "artery": 0.3, "vein": 0.3, "nerve": 0.4, "lymph-node": 0.5, "bone": 0.4, "ligament": 0.5}
MIRROR_MAX_ERROR = (0.02, 1.2)

# Z-Anatomy object -> structure, tissue, name (its trailing l and r are the left and the right side)
ZA_MESHES = {
    "Pectoral_fascial": ("pectoral-fascia", "fascia", "Left pectoral fascia"),
    "Clavipectoral_fascial": ("clavipectoral-fascia", "fascia", "Left clavipectoral fascia"),
    "Anterior_layer_of_thoracolumbar_fascial": ("thoracolumbar-fascia", "fascia", "Anterior layer of left thoracolumbar fascia"),
    "Middle_layer_of_thoracolumbar_fascial": ("thoracolumbar-fascia", "fascia", "Middle layer of left thoracolumbar fascia"),
    "Posterior_layer_of_thoracolumbar_fascial": ("thoracolumbar-fascia", "fascia", "Posterior layer of left thoracolumbar fascia"),
    "Deltoid_fascial": ("deltoid-fascia", "fascia", "Left deltoid fascia"),
    "Anterior_axillary_nodesl": ("axillary-lymph-nodes", "lymph-node", "Left anterior axillary nodes"),
    "Posterior_axillary_nodesl": ("axillary-lymph-nodes", "lymph-node", "Left posterior axillary nodes"),
    "Lateral_axillary_nodesl": ("axillary-lymph-nodes", "lymph-node", "Left lateral axillary nodes"),
    "Central_axillary_nodesl": ("axillary-lymph-nodes", "lymph-node", "Left central axillary nodes"),
    "Apical_axillary_nodesl": ("axillary-lymph-nodes", "lymph-node", "Left apical axillary nodes"),
    "Interpectoral_nodesl": ("axillary-lymph-nodes", "lymph-node", "Left interpectoral nodes"),
    "Parasternal_nodesl": ("axillary-lymph-nodes", "lymph-node", "Left parasternal nodes"),
    "Lateral_pectoral_nervel": ("pectoral-nerves", "nerve", "Left lateral pectoral nerve"),
    # the abdominal wall, the neck, the forearm and the nerves that BodyParts3D 4.3 does not have
    "Rectus_abdominis_musclel": ("rectus-abdominis", "muscle", "Left rectus abdominis"),
    "Rectus_abdominis_muscler": ("rectus-abdominis", "muscle", "Right rectus abdominis"),
    "Pyramidalis_musclel": ("rectus-abdominis", "muscle", "Left pyramidalis"),
    "Pyramidalis_muscler": ("rectus-abdominis", "muscle", "Right pyramidalis"),
    "Internal_abdominal_oblique_musclel": ("internal-oblique", "muscle", "Left internal oblique"),
    "Transversus_abdominis_musclel": ("transversus-abdominis", "muscle", "Left transversus abdominis"),
    "Linea_alba": ("abdominal-fascia", "fascia", "Linea alba"),
    "Investing_abdominal_fascial": ("abdominal-fascia", "fascia", "Left investing abdominal fascia"),
    "Investing_abdominal_fasciar": ("abdominal-fascia", "fascia", "Right investing abdominal fascia"),
    "Sternocleidomastoid_musclel": ("neck-muscles", "muscle", "Left sternocleidomastoid"),
    "Scalenus_anterior_musclel": ("neck-muscles", "muscle", "Left scalenus anterior"),
    "Scalenus_medius_musclel": ("neck-muscles", "muscle", "Left scalenus medius"),
    "Scalenus_posterior_musclel": ("neck-muscles", "muscle", "Left scalenus posterior"),
    "Vertebra_C6": ("chest-wall", "bone", "Sixth cervical vertebra"),
    "Coccyx": ("chest-wall", "bone", "Coccyx"),
    "Radiusl": ("forearm-bones", "bone", "Left radius"),
    "Ulnal": ("forearm-bones", "bone", "Left ulna"),
    "Intercostal_nervesl": ("intercostal-nerves", "nerve", "Left intercostal nerves"),
    "Suprascapular_nervel": ("brachial-plexus", "nerve", "Left suprascapular nerve"),
    "Axillary_nervel": ("arm-nerves", "nerve", "Left axillary nerve"),
    "Muscular_branches_of_axillary_nervel": ("arm-nerves", "nerve", "Muscular branches of left axillary nerve"),
}
# BodyParts3D meshes left out: replaced by the ones above, or by the mirror image of the corrected side like its trunk vessels
REPLACED = {"Left axillary nerve", *(f"{part} of right thoraco-acromial artery" for part in ("Trunk", "Pectoral branch", "Acromial branch", "Deltoid branch"))}
CRUMB_MM = {"artery": 8.0, "vein": 8.0, "nerve": 8.0}  # loose pieces shorter than this (3 mm in the other tissues) are left out
# Where the mirrored structures go: by structure (the superficial layer), else by tissue
MIRROR_STRUCTURE = {**{s: "contralateral-superficial-muscles" for s in ("latissimus-dorsi", "trapezius", "deltoid", "external-oblique")}, "axilla": "axilla", "forearm-bones": "forearm-bones"}
MIRROR_TISSUE = {"muscle": "contralateral-deep-muscles", "fascia": "contralateral-fasciae", "artery": "contralateral-vessels", "vein": "contralateral-vessels", "lymph-node": "contralateral-vessels", "nerve": "contralateral-nerves"}
NECK_GAP_MM = 3.0

HRA_PART_MAP = {
    "fat": ("breast-fat", "fat"),
    "mammary_lobes": ("breast", "gland"),
    "main_lactiferous_ducts": ("breast", "duct"),
    "main_lactiferous_sinuses": ("breast", "duct"),
    "suspensory_ligaments": ("breast-ligaments", "ligament"),
    "nipple": ("nipple-areola", "nipple"),
    "areola": ("nipple-areola", "areola"),
    "areolar_tubercles": ("nipple-areola", "areola"),
}

MESHES: list[dict] = []  # final records (vertices in BP3D mm frame until export)
# The complex of HRA gives its place only (nipple_areola.py): vertices of its nipple, per side
SOURCE_NIPPLE: dict[str, np.ndarray] = {}
NAC_NOTE = {
    "nipple": "Mamilo modelado: fica no lugar e no eixo do modelo do HRA, com medidas próximas das médias publicadas (Sanuki e colaboradores, 2009).",
    "areola": "Aréola modelada: a derme e o músculo areolar sob a pele. O diâmetro em repouso é a média publicada (Sanuki e colaboradores, 2009); nas mamas maiores, valor de desenho.",
}


def tissue_for(name: str, category: str) -> str:
    low = name.lower()
    if category == "vessel":
        return "vein" if "vein" in low or "venous" in low else "artery"
    if category == "bone":
        return "cartilage" if "cartilage" in low else "bone"
    return category


def add_mesh(mesh_id: str, verts: np.ndarray, faces: np.ndarray, structure: str, tissue: str, source: str, source_name: str, extra: dict | None = None) -> None:
    MESHES.append({
        "id": re.sub(r"[^A-Za-z0-9_-]", "_", mesh_id),
        "verts": verts,
        "faces": faces,
        "structure": structure,
        "tissue": tissue,
        "source": source,
        "sourceName": source_name,
        "license": LICENSES[source],
        **(extra or {}),
    })


def decimate(verts: np.ndarray, faces: np.ndarray, keep: float) -> tuple[np.ndarray, np.ndarray]:
    v, f = fast_simplification.simplify(verts.astype(np.float32), faces.astype(np.int32), target_reduction=1 - keep)
    return v.astype(np.float64), f.astype(np.int64)


def decimate_sheet(verts: np.ndarray, faces: np.ndarray, keep: float) -> tuple[np.ndarray, np.ndarray]:
    """For an open sheet, whose border has to stay where it is (`decimate` eats into it)."""
    engine = pyfqmr.Simplify()
    engine.setMesh(verts, faces)
    engine.simplify_mesh(target_count=int(keep * len(faces)), aggressiveness=5, preserve_border=True, verbose=False)
    v, f, _ = engine.getMesh()
    return np.asarray(v, float), np.asarray(f, np.int64)


def decimate_bounded(verts: np.ndarray, faces: np.ndarray, keep: float, max_error: tuple[float, float] = MOBILE_MAX_ERROR, by=decimate) -> tuple[np.ndarray, np.ndarray]:
    """Decimation that keeps the shape: the share is raised by half while any source vertex lies farther from the
    simplified surface than `max_error` (relative to the diagonal, capped in mm)."""
    if keep >= 1 or len(faces) < 200:
        return verts, faces
    diagonal = float(np.linalg.norm(verts.max(0) - verts.min(0)))
    limit = min(max_error[0] * diagonal, max_error[1])
    while keep < 0.9:
        v, f = by(verts, faces, keep)
        if len(f) >= 4:
            samples = sample_surface(v, f, max(2000, int(trimesh.Trimesh(v, f, process=False).area / 0.25)))
            error = float(cKDTree(np.vstack([samples, v])).query(verts)[0].max())
            if error <= limit:
                return v, f
        keep *= 1.5
    return verts, faces


# --------------------------------------------------------------------------------------
# 1. BodyParts3D (native frame: mm, +x = left, -y = anterior, +z = cranial)
# --------------------------------------------------------------------------------------
def load_bodyparts3d() -> None:
    selection = json.loads((Path(__file__).parent / "bp3d43-selection.json").read_text())
    for item in selection:
        if item["name"] in REPLACED:
            continue
        v, f = load_obj(SRC / "bp3d-4.3" / "obj" / f"{item['fj']}.obj")
        mesh = weld(v, f)
        v, f = np.asarray(mesh.vertices), np.asarray(mesh.faces)
        structure = BP43_STRUCTURE_MAP.get(item["structure"], item["structure"])
        if item["structure"] in DECIMATE:
            v, f = decimate(v, f, DECIMATE[item["structure"]])
        add_mesh(f"bp43_{item['fj']}", v, f, structure, tissue_for(item["name"], item["category"]), "BodyParts3D 4.3", item["name"],
                 {"fma": item["fma"], "sourceId": item["fj"]})
    v, f = load_stl(SRC / "bp3d-3.0" / "FMA13359.stl")
    mesh = weld(v, f)
    add_mesh("bp30_FMA13359", np.asarray(mesh.vertices), np.asarray(mesh.faces), "latissimus-dorsi", "muscle", "BodyParts3D 3.0",
             "Left latissimus dorsi", {"fma": "FMA13359", "sourceId": "FMA13359"})


def reduce_skin(m: dict, keep: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Simplifies the skin of the trunk or of an arm away from the breasts and the borders. The border vertices stay where
    they are, so trunk, arms and closures still meet; the normals come from the full surface."""
    v, f, n = m["verts"], m["faces"], m["normals"]
    if n is None:  # the faces of the axilla: small, and all of them open when the arm is raised
        return v, f, np.asarray(trimesh.Trimesh(v, f, process=False).vertex_normals)
    centre = v[f].mean(1)
    borders = np.vstack([v[np.unique(border_edges(f))], *(x["verts"][np.unique(border_edges(x["faces"]))] for x in MESHES if x["tissue"] == "closure")])
    fixed = cKDTree(borders).query(centre)[0] < SEAM_MM
    if m["structure"] == "skin":
        for nipple in SOURCE_NIPPLE.values():
            fixed |= np.linalg.norm(centre - nipple.mean(0), axis=1) < BREAST_SKIN_MM
    free = trimesh.Trimesh(v, f[~fixed], process=False)
    free.remove_unreferenced_vertices()
    engine = pyfqmr.Simplify()
    engine.setMesh(np.asarray(free.vertices), np.asarray(free.faces))
    engine.simplify_mesh(target_count=int(keep * len(free.faces)), aggressiveness=5, preserve_border=True, verbose=False)
    rv, rf, _ = engine.getMesh()
    # the border of the free part is shared with the fixed one: its vertices go back to their own index
    index = np.full(len(rv), -1)
    ring = np.unique(border_edges(rf))
    d, k = cKDTree(v).query(rv[ring])
    if d.max() > 1e-4:
        raise SystemExit(f"{m['sourceName']}: the simplifier moved the border by {d.max():.4f} mm")
    index[ring] = k
    inner = index < 0
    index[inner] = len(v) + np.arange(inner.sum())
    fresh = rv[inner]
    surface = Surface(v, f)
    surface.normals = n
    verts, normals, faces = np.vstack([v, fresh]), np.vstack([n, surface.query(fresh)[2]]), np.vstack([f[fixed], index[rf]])
    used = np.unique(faces)
    remap = np.full(len(verts), -1)
    remap[used] = np.arange(len(used))
    return verts[used], remap[faces], normals[used]


def reduce_heavy() -> None:
    """After the registration and the fit, which use the source meshes: DECIMATE by name."""
    for m in MESHES:
        if m["sourceName"] in DECIMATE:
            m["verts"], m["faces"] = decimate(m["verts"], m["faces"], DECIMATE[m["sourceName"]])


def drop_crumbs(report: dict) -> None:
    """The specks that the cuts of the sources left round the muscles, and the bits of vessels and nerves far from theirs."""
    dropped = 0
    for m in MESHES:
        if m["source"] == "HRA":
            continue
        _, welded = np.unique(np.round(m["verts"], 3), axis=0, return_inverse=True)
        f = welded.reshape(-1)[m["faces"]]
        n = int(f.max()) + 1
        a = np.r_[f[:, 0], f[:, 1]]
        count, label = connected_components(coo_matrix((np.ones(len(a)), (a, np.r_[f[:, 1], f[:, 2]])), shape=(n, n)), directed=False)
        if count == 1:
            continue
        of = label[welded.reshape(-1)]
        low, high = np.full((count, 3), np.inf), np.full((count, 3), -np.inf)
        np.minimum.at(low, of, m["verts"])
        np.maximum.at(high, of, m["verts"])
        size = np.linalg.norm(high - low, axis=1)
        keep = (size >= CRUMB_MM.get(m["tissue"], 3.0)) | (size == size.max())
        faces = m["faces"][keep[label[f[:, 0]]]]
        dropped += count - int(keep.sum())
        used, faces = np.unique(faces, return_inverse=True)
        m["verts"], m["faces"] = m["verts"][used], faces.reshape(-1, 3)
    report["loosePiecesDropped"] = dropped


def bp_points(structures: set[str], side: str | None = None, per_mesh: int = 4000) -> np.ndarray:
    pts = []
    for m in MESHES:
        if m["source"].startswith("BodyParts3D") and m["structure"] in structures:
            p = sample_surface(m["verts"], m["faces"], min(per_mesh, max(300, len(m["faces"]))))
            if side == "left":
                p = p[p[:, 0] > 0]
            elif side == "right":
                p = p[p[:, 0] < 0]
            pts.append(p)
    return np.vstack(pts)


# --------------------------------------------------------------------------------------
# 2. Z-Anatomy -> BodyParts3D (similarity from shared muscles)
# --------------------------------------------------------------------------------------
def register_zanatomy(report: dict) -> np.ndarray:
    """Similarity that takes Z-Anatomy onto BodyParts3D, from the serratus anterior and the latissimus dorsi.

    Both bodies are symmetrical about x = 0, so the two muscles go into the registration with their mirror images: with
    the left side alone the closest points slide along the trunk, and the whole body came out turned by 2.5 degrees
    (linea alba 9 mm off the midline)."""
    za_dir = SRC / "z-anatomy" / "extracted"
    flip = np.array([-1.0, 1.0, 1.0])
    src = np.vstack([sample_surface(*load_za(za_dir, "Serratus_anterior_musclel"), 8000),
                     sample_surface(*load_za(za_dir, "Latissimus_dorsi_musclel"), 8000)])
    serratus = next(m for m in MESHES if m["sourceName"] == "Left serratus anterior")
    latissimus = next(m for m in MESHES if m["id"] == "bp30_FMA13359")
    dst = np.vstack([sample_surface(serratus["verts"], serratus["faces"], 8000), sample_surface(latissimus["verts"], latissimus["faces"], 8000)])
    # Z-Anatomy is Y-up centimetres; BodyParts3D is Z-up millimetres with anterior = -Y.
    rot = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=np.float64)
    init = np.eye(4)
    init[:3, :3] = 9.4 * rot
    init[:3, 3] = (dst.mean(0) - 9.4 * rot @ src.mean(0)) * [0.0, 1.0, 1.0]
    transform, rms = icp(np.vstack([src, src * flip]), np.vstack([dst, dst * flip]), init, 120)
    dist, _ = cKDTree(dst).query(apply(transform, src))
    report["zAnatomyToBodyParts3D"] = {
        "method": "trimmed similarity ICP on serratus anterior + latissimus dorsi, with their mirror images",
        "rmsMm": round(rms, 2), "medianMm": round(float(np.median(dist)), 2), "p95Mm": round(float(np.quantile(dist, 0.95)), 2),
        "scale": round(float(np.cbrt(np.linalg.det(transform[:3, :3]))), 4),
    }
    for name, (structure, tissue, shown) in ZA_MESHES.items():
        v, f = load_za(za_dir, name)
        mesh = weld(apply(transform, v), f)
        v = np.asarray(mesh.vertices)
        if name == "Vertebra_C6":  # onto the curve of its neighbours, which come from BodyParts3D
            level = {n: next(m["verts"].mean(0) for m in MESHES if m["sourceName"] == f"{n} vertebra") for n in ("Fourth cervical", "Fifth cervical", "Seventh cervical", "First thoracic")}
            v = v + CubicSpline([4, 5, 7, 8], np.array(list(level.values())))(6) - v.mean(0)
        if name == "Intercostal_nervesl":
            add_intercostal_nerves(v, np.asarray(mesh.faces))
            continue
        add_mesh(f"za_{name}", v, np.asarray(mesh.faces), structure, tissue, "Z-Anatomy", shown)
    return transform


def add_intercostal_nerves(v: np.ndarray, f: np.ndarray) -> None:
    """The third to eleventh intercostal nerves, one mesh each, named after the rib they run under. The first two of
    Z-Anatomy are left out: BodyParts3D has them, with their cutaneous branches."""
    words = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh"]
    ribs = {w: cKDTree(next(m["verts"] for m in MESHES if m["sourceName"] == f"Left {w} rib")) for w in words}
    label = connected_components(coo_matrix((np.ones(3 * len(f)), (f.ravel(), f[:, [1, 2, 0]].ravel())), shape=(len(v),) * 2), directed=False)[1]
    found = {}
    for part in np.unique(label):
        keep = label == part
        if keep.sum() < 100:
            continue
        word = min(ribs, key=lambda w: np.median(ribs[w].query(v[keep])[0]))
        found[word] = keep
    if set(found) != set(words):
        raise SystemExit(f"intercostal nerves: {sorted(found)}")
    for word in words[2:]:
        keep = found[word]
        remap = np.cumsum(keep) - 1
        add_mesh(f"za_Intercostal_nerve_{words.index(word) + 1}l", v[keep], remap[f[keep[f[:, 0]]]], "intercostal-nerves", "nerve", "Z-Anatomy", f"Trunk of left {word} intercostal nerve")



# --------------------------------------------------------------------------------------
# 3. HRA female skin + breasts -> BodyParts3D (rigid, true scale)
# --------------------------------------------------------------------------------------
def register_hra(report: dict) -> tuple[np.ndarray, trimesh.Trimesh]:
    skin_v, skin_f = list(load_glb_meshes(SRC / "hra" / "VH_F_skin.glb").values())[0]
    male_v, male_f = load_obj(SRC / "bp3d-4.3" / "skin_FJ2810.obj")
    # HRA: metres, +Y cranial, +Z anterior, +X left.
    rot = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=np.float64)
    init = np.eye(4)
    init[:3, :3] = 1000 * rot
    hv = apply(init, skin_v)
    init[:3, 3] = [0, 0, male_v[:, 2].min() - hv[:, 2].min()]

    def torso(p: np.ndarray) -> np.ndarray:
        return p[(p[:, 2] > 960) & (p[:, 2] < 1360) & (np.abs(p[:, 0]) < 150)]

    src = sample_surface(skin_v, skin_f, 200000)
    dst = torso(sample_surface(male_v, male_f, 200000))
    t0 = init.copy()
    moved = torso(apply(t0, src))
    t0[:3, 3] += [0, dst[:, 1].mean() - moved[:, 1].mean(), 0]
    # coarse similarity then rigid at true scale (scale 1 keeps deep anatomy inside the skin)
    step, _ = icp(torso(apply(t0, src)), dst, np.eye(4), 80, trim=0.7, with_scale=False)
    transform = step @ t0
    step, rms = icp(torso(apply(transform, src)), dst, np.eye(4), 80, trim=0.7, with_scale=False)
    transform = step @ transform
    centring, turn, shift = midsagittal(apply(transform, skin_v))
    transform = centring @ transform
    skin = trimesh.Trimesh(apply(transform, skin_v), skin_f, process=True)
    report["hraToBodyParts3D"] = {"method": "rigid ICP, true scale, torso skin (T10-C7 band); then the symmetry plane of the donor on the midline", "rmsMm": round(rms, 2),
                                  "midlineTurnDeg": round(turn, 2), "midlineShiftMm": round(shift, 2)}
    return transform, skin


def midsagittal(v: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Rigid transform that takes the plane of symmetry of the donor's skin to x = 0, its angle (degrees) and the shift of
    the trunk (mm). The plane comes from the skin registered onto its own mirror image."""
    trunk = v[(v[:, 2] > 700) & (v[:, 2] < 1400) & (np.abs(v[:, 0]) < 160)]
    flip = np.diag([-1.0, 1.0, 1.0, 1.0])
    t, _ = icp(apply(flip, trunk[::4]), trunk, np.eye(4), 60, trim=0.9, with_scale=False)
    m = t @ flip  # a reflection: p -> p - 2 (n.p - d) n
    values, vectors = np.linalg.eigh((m[:3, :3] + m[:3, :3].T) / 2)
    n = vectors[:, 0] * np.sign(vectors[0, 0])
    d = float(m[:3, 3] @ n / 2)
    axis = np.cross(n, [1.0, 0, 0])
    c = n[0]
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    out = np.eye(4)
    out[:3, :3] = np.eye(3) + k + k @ k / (1 + c)
    centre = trunk.mean(0)
    on_plane = centre - (centre @ n - d) * n
    out[:3, 3] = [0.0, on_plane[1], on_plane[2]] - out[:3, :3] @ on_plane
    return out, float(np.degrees(np.arccos(np.clip(c, -1, 1)))), float(np.linalg.norm(on_plane * [1, 0, 0]))


def signed_inside(mesh: trimesh.Trimesh, pts: np.ndarray) -> np.ndarray:
    """Positive inside, via nearest-vertex normal (mesh must be dense)."""
    tree = cKDTree(mesh.vertices)
    _, idx = tree.query(pts)
    normals = np.asarray(mesh.vertex_normals)
    return -np.einsum("ij,ij->i", pts - mesh.vertices[idx], normals[idx])


def conform_breast_base(parts: dict[str, tuple[np.ndarray, np.ndarray]], wall: np.ndarray, gap: float = 2.0) -> tuple[dict, dict]:
    """Depth-wise compression of the posterior breast so it rests anterior to the chest wall.

    Per (x, z) column the anterior surface (min y) of the adipose body is fixed and the
    tissue behind it is linearly compressed so the posterior surface stays `gap` mm in
    front of the chest wall. The same monotone column map is applied to every part, so
    lobes, ducts and ligaments keep their positions relative to the breast.
    """
    fat_v = parts["fat"][0]
    cell = 4.0
    lo = fat_v[:, [0, 2]].min(0) - 30
    hi = fat_v[:, [0, 2]].max(0) + 30
    shape = np.ceil((hi - lo) / cell).astype(int) + 1

    def grid_extreme(points: np.ndarray, fn: str) -> np.ndarray:
        ij = np.floor((points[:, [0, 2]] - lo) / cell).astype(int)
        ok = (ij >= 0).all(1) & (ij < shape).all(1)
        g = np.full(shape, np.nan)
        order = np.argsort(points[ok, 1]) if fn == "min" else np.argsort(-points[ok, 1])
        sel = ij[ok][order]
        vals = points[ok, 1][order]
        g_flat = g.reshape(-1)
        lin = np.ravel_multi_index(sel.T, shape)
        _, first = np.unique(lin, return_index=True)
        g_flat[lin[first]] = vals[first]
        return g

    def fill_smooth(g: np.ndarray, sigma: float) -> np.ndarray:
        mask = ~np.isnan(g)
        if not mask.any():
            return g
        ii = np.argwhere(mask)
        tree = cKDTree(ii)
        allij = np.argwhere(np.ones_like(g, bool))
        _, near = tree.query(allij)
        filled = g[tuple(ii[near].T)].reshape(g.shape)
        return gaussian_filter(filled, sigma)

    front = fill_smooth(grid_extreme(fat_v, "min"), 1.5)
    back = fill_smooth(grid_extreme(fat_v, "max"), 1.5)
    wall_front = grid_extreme(wall, "min")
    covered = ~np.isnan(wall_front)
    wall_front = fill_smooth(wall_front, 1.5)
    limit = wall_front - gap
    ratio = np.where(covered & (back > limit), (limit - front) / np.maximum(back - front, 1e-6), 1.0)
    ratio = gaussian_filter(np.clip(ratio, 0.35, 1.0), 2.0)

    def sample(g: np.ndarray, pts: np.ndarray) -> np.ndarray:
        coords = ((pts[:, [0, 2]] - lo) / cell).T
        return map_coordinates(g, coords, order=1, mode="nearest")

    out = {}
    for key, (v, f) in parts.items():
        r = sample(ratio, v)
        fr = sample(front, v)
        nv = v.copy()
        behind = v[:, 1] > fr
        nv[behind, 1] = fr[behind] + (v[behind, 1] - fr[behind]) * r[behind]
        out[key] = (nv, f)
    depth_before = back - front
    stats = {
        "minDepthRatio": round(float(ratio.min()), 3),
        "maxPosteriorAdvanceMm": round(float(((1 - ratio) * depth_before).max()), 1),
        "columnsCompressedPct": round(float((ratio < 0.999).mean() * 100), 1),
    }
    return out, stats


# --------------------------------------------------------------------------------------
# 4. The deep anatomy in the donor's body
# --------------------------------------------------------------------------------------
def fit_body(fit: BodyFit) -> dict[str, np.ndarray]:
    """Carries every deep mesh into the donor's body (body_fit.py). Returns the weight of the humerus at each vertex."""
    import build_poses

    weights = build_poses.native_weights(MESHES)
    for m in MESHES:
        if m["tissue"] == "bone":
            m["verts"] = fit.bone(m["sourceName"], m["verts"])
        else:
            m["verts"] = fit(m["verts"], weights[m["id"]][:, build_poses.H])
    return weights


def mirror_side() -> None:
    """The deep structures that the source has on the operated side only, reflected to the other side at the resolution of
    the phone model: context for both sides of the body, in structures of their own."""
    native = {m["sourceName"] for m in MESHES}
    for m in list(MESHES):
        name = m["sourceName"]
        target = MIRROR_STRUCTURE.get(m["structure"], MIRROR_TISSUE.get(m["tissue"]))
        if not re.search(r"\b[Ll]eft\b", name) or m["source"] == "HRA" or target is None:
            continue
        other = re.sub(r"\bLeft\b", "Right", re.sub(r"\bleft\b", "right", name))
        if other in native:
            continue
        v, f = decimate_bounded(m["verts"], m["faces"], MIRROR_KEEP[m["tissue"]], MIRROR_MAX_ERROR)
        add_mesh(f"mirror_{m['id']}", v * [-1.0, 1.0, 1.0], f[:, ::-1], target, m["tissue"], m["source"], other,
                 {"side": "right", "mirrored": True, **({"derived": m["derived"]} if "derived" in m else {})})


def cut_neck() -> None:
    """Nothing goes past the cut of the neck: the muscles, vessels, nerves and vertebrae that do end NECK_GAP_MM under its
    closure, with their cross-section closed."""
    for m in list(MESHES):
        s = neck_field(m["verts"]) + NECK_GAP_MM
        if m["source"] == "HRA" or not (s > 0).any():
            continue
        if (s > 0).all():
            MESHES.remove(m)
            continue
        m["verts"], m["faces"] = fill_flat(*clip_mesh(m["verts"], m["faces"], push_off(s)))


def fill_flat(v: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Closes the borders of a plane cut with a fan around their centre (cross-sections of muscles, tubes and bones)."""
    extra_v, extra_f = [], []
    edges = border_edges(f)
    on_cut = np.abs(neck_field(v) + NECK_GAP_MM) < 0.75
    edges = edges[on_cut[edges].all(1)]
    if not len(edges):
        return v, f
    label = connected_components(coo_matrix((np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(len(v),) * 2), directed=False)[1]
    for part in np.unique(label[edges[:, 0]]):
        e = edges[label[edges[:, 0]] == part]
        extra_v.append(v[np.unique(e)].mean(0))
        extra_f.append(np.column_stack([e[:, 1], e[:, 0], np.full(len(e), len(v) + len(extra_v) - 1)]))
    return np.vstack([v, np.array(extra_v)]), np.vstack([f, *extra_f])


# --------------------------------------------------------------------------------------
# 5. Skin and breasts of the donor
# --------------------------------------------------------------------------------------
def check_nipple(v: np.ndarray, side: str) -> None:
    """The tip of the nipple of the source is where the breast charts have their origin."""
    p = to_view(v) / VIEW_SCALE
    tip = p[np.argmax(np.hypot(p[:, 0] - nipple_areola.CHART_AXIS[0], p[:, 2] - nipple_areola.CHART_AXIS[1]))]
    off = float(np.linalg.norm(tip - nipple_areola.NIPPLE_TIP[side]))
    if off > nipple_areola.TIP_TOLERANCE_MM:
        raise SystemExit(f"nipple tip ({side}): {np.round(tip, 3)} is {off:.2f} mm off NIPPLE_TIP (nipple_areola.py)")


def load_hra(transform: np.ndarray, skin: trimesh.Trimesh, report: dict) -> None:
    def around(names: tuple[str, ...], structures: set[str] = frozenset()) -> np.ndarray:
        found = [m["verts"] for m in MESHES if m.get("side") != "right" and (m["structure"] in structures or any(n in m["sourceName"] for n in names))]
        return np.vstack([v for v in found if v[:, 0].mean() > 0])

    chest = around(("Left latissimus dorsi", "Left teres major", "Left serratus anterior", "Left subscapularis", "left pectoralis major", "Left pectoralis minor"))
    limb = around(("left triceps brachii", "left biceps brachii", "Left coracobrachialis", "Left humerus", "left deltoid"), {"brachial-vessels", "arm-nerves"})
    pieces = skin_pieces(np.asarray(skin.vertices), np.asarray(skin.faces), chest, limb)
    for key, piece in pieces.items():
        side = {"side": key.rsplit("-", 1)[1]} if key.endswith(("left", "right")) else {}
        if key == "trunk":
            mesh_id, structure, tissue, name = "hra_VH_F_skin", "skin", "skin", "VH_F_skin (trunk region)"
        elif key.startswith("arm-"):
            mesh_id, structure, tissue, name = f"hra_{key}", "arm-skin", "skin", f"VH_F_skin ({side['side']} arm)"
        elif key.startswith("axilla-"):
            mesh_id, structure, tissue = f"hra_{key}", "arm-skin", "skin"
            name = "Left axilla, side of the chest" if key.endswith("chest") else "Left axilla, side of the arm"
            side = {"side": "left", "derived": "Superfície modelada: no escaneamento o braço está encostado no tórax. Só aparece com o braço elevado."}
        else:
            mesh_id, structure, tissue, name = f"hra_{key}", "skin-closures", "closure", f"Closure of the cut skin ({key[8:].replace('-', ', ')})"
        add_mesh(mesh_id, piece["verts"], piece["faces"], structure, tissue, "HRA", name, {**side, "normals": piece["normals"]})

    trunk = next(m for m in MESHES if m["structure"] == "skin")
    trunk_view = to_view(trunk["verts"]) / VIEW_SCALE
    breast_report = {}
    for side, fname in (("left", "VH_F_mammary_gland_L.glb"), ("right", "VH_F_mammary_gland_R.glb")):
        breast = "op" if side == "left" else "contra"
        complex_ = nipple_areola.complex_on(trunk_view, trunk["faces"], breast).frames[0]
        nac = nipple_areola.rest_meshes(complex_)
        raw = load_glb_meshes(SRC / "hra" / fname)
        parts: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        names = {}
        for node, (v, f) in raw.items():
            key = next(k for k in sorted(HRA_PART_MAP, key=len, reverse=True) if k in node)
            parts[key] = (apply(transform, v), f)
            names[key] = node
        wall_structs = {"pectoralis-major", "pectoralis-minor", "chest-wall", "costal-cartilages", "intercostal-muscles", "serratus-anterior", "external-oblique"} if side == "left" else {"contralateral-pectoral", "chest-wall", "costal-cartilages", "intercostal-muscles"}
        wall = bp_points(wall_structs, side=side, per_mesh=6000)
        before = signed_inside(trimesh.Trimesh(*parts["fat"], process=True), wall)
        parts, stats = conform_breast_base(parts, wall)
        fat_after = trimesh.Trimesh(*parts["fat"], process=True)
        after = signed_inside(fat_after, wall)
        stats["chestWallPointsInsideFatBefore"] = int((before > 2).sum())
        stats["chestWallPointsInsideFatAfter"] = int((after > 2).sum())
        breast_report[side] = stats
        for key, (v, f) in parts.items():
            mesh = weld(v, f)
            v, f = np.asarray(mesh.vertices), np.asarray(mesh.faces)
            structure, tissue = HRA_PART_MAP[key]
            extra = {"side": side}
            if tissue in ("nipple", "areola"):
                if key == "nipple":
                    check_nipple(v, breast)
                    SOURCE_NIPPLE[side] = v
                if key not in nac:  # the tubercles are relief of the painted areola
                    continue
                v, f = nac[key]
                v, f = from_view(v * VIEW_SCALE), f[:, ::-1]  # the reflection turns the faces over
                extra["derived"] = NAC_NOTE[key]
            if tissue == "duct":
                v = from_view(nipple_areola.under_plate(to_view(v) / VIEW_SCALE, complex_) * VIEW_SCALE)
            if side == "right":
                structure = "contralateral-breast"
                if key == "fat":
                    v, f = decimate(v, f, DECIMATE["contralateral-breast-fat"])
            add_mesh(f"hra_{names[key]}", v, f, structure, tissue, "HRA", names[key], extra)
    report["breastConformation"] = breast_report
    for m in MESHES:
        if m["structure"] == "arm-skin":
            m["verts"], m["faces"], m["normals"] = reduce_skin(m, ARM_SKIN_KEEP)


# --------------------------------------------------------------------------------------
# 6. Landmarks of the viewer
# --------------------------------------------------------------------------------------
LYMPH_NODES = {**{key.capitalize(): f"Left {key} axillary nodes" for key in ("anterior", "posterior", "lateral", "central", "apical")}, "Interpectoral": "Left interpectoral nodes", "Parasternal": "Left parasternal nodes"}


def landmarks() -> dict:
    def pts(pred) -> np.ndarray:
        return np.vstack([m["verts"] for m in MESHES if pred(m)])

    def v(p: np.ndarray) -> list[float]:
        return [round(float(x), 4) for x in to_view(p[None, :])[0]]

    def box(p: np.ndarray) -> dict:
        q = to_view(p)
        return {"min": [round(float(x), 4) for x in q.min(0)], "max": [round(float(x), 4) for x in q.max(0)]}

    nipple = SOURCE_NIPPLE["left"]
    fat = pts(lambda m: m["structure"] == "breast-fat")
    lat = pts(lambda m: m["structure"] == "latissimus-dorsi")
    scap = pts(lambda m: m["sourceName"] == "Left scapula")
    hip = pts(lambda m: m["sourceName"] == "Left hip bone")
    td_a = pts(lambda m: m["sourceName"] == "Left thoracodorsal artery")
    td_n = pts(lambda m: m["sourceName"] == "Left thoracodorsal nerve")
    ax_a = pts(lambda m: m["sourceName"] == "Left axillary artery")
    trap = pts(lambda m: m["sourceName"] == "Ascending part of left trapezius")
    skin = pts(lambda m: m["structure"] == "skin")
    lat_c = lat.mean(0)
    # skin point over the latissimus (posterolateral), for the skin paddle
    lat_dir = lat_c - np.array([0.0, lat_c[1], lat_c[2]])
    ring = skin[(np.abs(skin[:, 2] - lat_c[2]) < 15) & (skin[:, 0] > 60) & (skin[:, 1] > -40)]
    paddle = ring[np.argmax(ring[:, 0] + 0.6 * ring[:, 1])] if len(ring) else lat_c
    # free border of the latissimus: at the posterior axillary fold and at the height of the eighth rib
    border = [band[np.argmax(np.arctan2(-(band[:, 1] + 100.0), band[:, 0]))] for band in (lat[np.abs(lat[:, 2] - z) < 4] for z in (1276.0, 1125.0))]
    return {
        "frame": "viewer (frame.py): y cranial, z anterior; operative side presented as right, at negative x",
        "nipple": v(nipple.mean(0)),
        "breastCenter": v(fat.mean(0)),
        "breastBounds": box(fat),
        "inframammaryFold": v(fat[np.argmin(fat[:, 2])]),
        "latissimusCenter": v(lat_c),
        "latissimusBounds": box(lat),
        "latissimusAnteriorBorder": [v(p) for p in border],
        "latissimusInferior": v(lat[np.argmin(lat[:, 2])]),
        "scapulaInferiorAngle": v(scap[np.argmin(scap[:, 2])]),
        "trapeziusInferiorBorder": v(trap[np.argmin(trap[:, 2])]),
        "iliacCrestTop": v(hip[np.argmax(hip[:, 2])]),
        "thoracodorsalArteryOrigin": v(td_a[np.argmax(td_a[:, 2])]),
        "thoracodorsalArteryDistal": v(td_a[np.argmin(td_a[:, 2])]),
        "thoracodorsalNerveDistal": v(td_n[np.argmin(td_n[:, 2])]),
        "axillaryArteryCenter": v(ax_a.mean(0)),
        "skinPaddleCenter": v(paddle),
        # one point per group of lymph nodes (body_local.lymph_nodes): the middle of the group
        **{f"nodes{key}": v(pts(lambda m, name=name: m["sourceName"] == name).mean(0)) for key, name in LYMPH_NODES.items()},
        "unitsPerMm": VIEW_SCALE,
    }


# --------------------------------------------------------------------------------------
# 7. glTF writer (one node + mesh per source structure, provenance in extras)
# --------------------------------------------------------------------------------------
TISSUE_COLORS = {
    "skin": [0.90, 0.71, 0.61], "closure": [0.80, 0.60, 0.52], "fat": [0.95, 0.81, 0.48], "gland": [0.91, 0.54, 0.65], "duct": [0.85, 0.27, 0.48],
    "ligament": [0.95, 0.94, 0.90], "nipple": [0.54, 0.29, 0.23], "areola": [0.61, 0.35, 0.28], "muscle": [0.70, 0.26, 0.23],
    "bone": [0.91, 0.86, 0.77], "cartilage": [0.72, 0.83, 0.86], "fascia": [0.91, 0.89, 0.83], "artery": [0.78, 0.16, 0.16],
    "vein": [0.12, 0.31, 0.64], "nerve": [0.95, 0.82, 0.29], "lymph-node": [0.50, 0.75, 0.42],
}


def write_glb(path: Path, keep: dict[str, float] | None = None) -> list[dict]:
    """Writes the GLB; with `keep`, every mesh is simplified to that share of its triangles per tissue (phone model)."""
    tissues = sorted({m["tissue"] for m in MESHES})
    materials = [{"name": t, "pbrMetallicRoughness": {"baseColorFactor": TISSUE_COLORS[t] + [1.0], "metallicFactor": 0.0, "roughnessFactor": 0.6}, "doubleSided": True} for t in tissues]
    buffers = bytearray()
    views, accessors, meshes, nodes, records = [], [], [], [], []

    def push(data: bytes, target: int) -> int:
        nonlocal buffers
        while len(buffers) % 4:
            buffers.append(0)
        views.append({"buffer": 0, "byteOffset": len(buffers), "byteLength": len(data), "target": target})
        buffers.extend(data)
        return len(views) - 1

    for m in MESHES:
        source_verts, source_faces, source_normals = m["verts"], m["faces"], m.get("normals")
        if m["tissue"] == "skin":
            share = MOBILE_ARM_SKIN_KEEP if m["structure"] == "arm-skin" else MOBILE_TRUNK_SKIN_KEEP
            if keep is not None:
                source_verts, source_faces, source_normals = reduce_skin(m, share)
        elif keep is not None:
            share = 1.0 if m.get("mirrored") else keep.get(m["tissue"], 1.0)  # the mirrored side is already reduced
            if (m.get("mirrored") or m["structure"] == "contralateral-breast") and m["tissue"] not in ("nipple", "areola"):
                share *= MOBILE_CONTEXT_KEEP
            source_verts, source_faces = decimate_bounded(source_verts, source_faces, share, MOBILE_LOOSE.get(m["structure"], MOBILE_MAX_ERROR), decimate_sheet if m["tissue"] == "fascia" else decimate)
        verts = to_view(source_verts).astype(np.float32)
        faces = source_faces[:, ::-1].astype(np.uint32)  # reflection flips winding
        mesh = trimesh.Trimesh(verts, faces, process=False)
        normals = np.asarray(mesh.vertex_normals, dtype=np.float32)
        if source_normals is not None:  # those of the uncut skin
            normals = (source_normals[:, [0, 2, 1]] * [-1.0, 1.0, -1.0]).astype(np.float32)
        pv = push(verts.tobytes(), 34962)
        accessors.append({"bufferView": pv, "componentType": 5126, "count": len(verts), "type": "VEC3", "min": verts.min(0).tolist(), "max": verts.max(0).tolist()})
        pos_acc = len(accessors) - 1
        nv = push(normals.tobytes(), 34962)
        accessors.append({"bufferView": nv, "componentType": 5126, "count": len(normals), "type": "VEC3"})
        nrm_acc = len(accessors) - 1
        iv = push(faces.reshape(-1).tobytes(), 34963)
        accessors.append({"bufferView": iv, "componentType": 5125, "count": int(faces.size), "type": "SCALAR"})
        extras = {k: m[k] for k in ("structure", "tissue", "source", "sourceName", "license", "fma", "sourceId", "side", "mirrored", "derived") if k in m}
        meshes.append({"name": m["id"], "primitives": [{"attributes": {"POSITION": pos_acc, "NORMAL": nrm_acc}, "indices": len(accessors) - 1, "material": tissues.index(m["tissue"])}]})
        nodes.append({"name": m["id"], "mesh": len(meshes) - 1, "extras": extras})
        records.append({"name": m["id"], **extras, "triangles": int(len(faces))})
    gltf = {
        "asset": {"version": "2.0", "generator": "anatomia hybrid torso builder"},
        "scene": 0,
        "scenes": [{"name": "HybridFemaleTorso", "nodes": list(range(len(nodes)))}],
        "nodes": nodes, "meshes": meshes, "materials": materials, "accessors": accessors, "bufferViews": views,
        "buffers": [{"byteLength": len(buffers)}],
    }
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    while len(buffers) % 4:
        buffers.append(0)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(buffers)))
        fh.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        fh.write(struct.pack("<II", len(buffers), 0x004E4942) + bytes(buffers))
    return records


def load_sources() -> tuple[tuple[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]:
    """What body_fit.py solves on: the deep anatomy in MESHES (source frame), the donor's skin and the fat body of her left breast."""
    report: dict = {}
    load_bodyparts3d()
    register_zanatomy(report)
    transform, skin = register_hra(report)
    fat = next(mesh for node, mesh in load_glb_meshes(SRC / "hra" / "VH_F_mammary_gland_L.glb").items() if "fat" in node)
    return (np.asarray(skin.vertices), np.asarray(skin.faces)), (apply(transform, fat[0]), fat[1])


def main() -> None:
    report: dict = {}
    load_bodyparts3d()
    register_zanatomy(report)
    t_hra, skin = register_hra(report)
    fit = BodyFit.load()
    fit_body(fit)
    report["bodyFit"] = {"method": "radial basis displacement field from control points, joint-to-joint map of the arm (body_fit.py)", "controls": len(fit.data["controls"])}
    reduce_heavy()
    drop_crumbs(report)
    surface = Surface(np.asarray(skin.vertices), np.asarray(skin.faces))
    report["localCorrections"] = correct(MESHES, surface)
    mirror_side()
    lay_fasciae(MESHES, surface, report["localCorrections"])
    clear_skin(MESHES, surface, report["localCorrections"])
    cut_neck()
    load_hra(t_hra, skin, report)
    records = write_glb(OUT_GLB)
    mobile = write_glb(OUT_GLB_MOBILE, MOBILE_KEEP)
    print(f"phone model: {sum(r['triangles'] for r in mobile)} triangles ({sum(r['triangles'] for r in mobile) / sum(r['triangles'] for r in records):.0%})")
    structures = {}
    for sid, meta in STRUCTURES.items():
        names = [r["name"] for r in records if r["structure"] == sid]
        if not names:
            raise SystemExit(f"structure without meshes: {sid}")
        pts = to_view(np.vstack([m["verts"] for m in MESHES if m["structure"] == sid]))
        centre = pts.mean(0)
        # label anchor: the structure's own surface point nearest to its centroid
        anchor = pts[np.argmin(((pts - centre) ** 2).sum(1))]
        structures[sid] = {**meta, "labelAnchor": [round(float(x), 4) for x in anchor], "meshNames": names}
    unknown = {r["structure"] for r in records} - set(STRUCTURES)
    if unknown:
        raise SystemExit(f"meshes with unknown structure: {unknown}")
    manifest = {
        "modelPath": "models/hybrid/torso-female-hybrid.glb",
        "operativeSide": "right (source left side, globally reflected)",
        "sources": {
            "HRA": "https://github.com/hubmapconsortium/ccf-3d-reference-object-library (VH_Female v1.3 skin, mammary glands)",
            "BodyParts3D 4.3": "https://github.com/olivercase/body_parts_3d_api (DBCLS Anatomography 4.3 meshes)",
            "BodyParts3D 3.0": "https://github.com/Kevin-Mattheus-Moerman/BodyParts3D (FMA13359 left latissimus dorsi)",
            "Z-Anatomy": "https://github.com/LluisV/Z-Anatomy/tree/PC-Version/Resources/Models/FBX",
        },
        "licenses": LICENSES,
        "registration": report,
        "totalTriangles": int(sum(r["triangles"] for r in records)),
        "landmarks": landmarks(),
        "structures": structures,
        "meshes": records,
    }
    dump_json(OUT_MANIFEST, manifest)
    print(json.dumps(report, indent=2))
    print("meshes", len(records), "triangles", manifest["totalTriangles"])


if __name__ == "__main__":
    main()
