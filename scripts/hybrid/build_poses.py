#!/usr/bin/env python3
"""Upper-limb poses for the hybrid torso: deformed (not only rotated) muscles, vessels and nerves.

Pipeline (see docs/movimento-membro-superior.md):

1. Joints from the model's own bones: glenohumeral centre (sphere fit to the humeral head),
   sternoclavicular and acromioclavicular joints (clavicle landmarks), scapular plane (PCA) and
   humeral long axis (head centre to epicondyles).
2. Kinematics: the elevation asked for is that of the humerus on the thorax, in a plane of the thorax. The shoulder girdle
   is a closed chain and is solved as one (shoulder_girdle): the clavicle turns about the sternoclavicular joint (elevation,
   retraction and rotation about its own axis) and the scapula about the acromioclavicular one (posterior tilt, internal and
   upward rotation). The six angles are found together: two points of the medial border (the root of the spine and the
   inferior angle) keep gliding on the thoracic cage, the rest of the blade stays out of the ribs, the coracoclavicular
   ligaments keep their length, the coracoid process stays clear of the clavicle and the scapula turns upwards as much as is
   published for that elevation; the published angles of each joint are what it goes to where the body leaves it free.
   The humerus then turns in the glenoid until it reaches its place on the thorax, with axial rotation.
3. Skinning weights over four rigid bodies (thorax, clavicle, scapula, humerus), anatomically
   constrained instead of Euclidean (which would leak across the air between arm and trunk):
   * muscles: harmonic field on the muscle's own surface between its origin and insertion bones (Dirichlet on the
     vertices attached to each bone: a belly that only lies on a bone slides over it), evened along the fibres, and, round
     the head of the humerus, by the angle seen from its centre; the parts of the trapezius, of the pectoralis major and of
     the deltoid are weighed as one sheet each; loose bundles of a mesh go with the muscle round them, and the scapular slip
     of the latissimus with the teres major;
   * vessels, nerves, lymph nodes, fasciae: weights of the nearest muscles/bones, smoothed over all of
     them together so cross-sections and branch junctions move as one;
   * bones: rigid; breast and thoracic wall stay with the thorax;
   * skin: trunk, arm and axilla as one surface (pose_skin.py): the arm goes with the humerus, the breast and the abdomen
     with the thorax, and the shoulder, the axilla and the back smoothly with the posed muscles under them.
4. Deformation per keyframe: dual-quaternion skinning (no "candy-wrapper" collapse), then
   * fibre chords: stretched fibres of the muscles spanning the axilla run straight between their moved
     attachments instead of swinging around the joint (pectoralis major, latissimus dorsi, teres major);
   * volume preservation: the belly of a muscle that shortens thickens and one that lengthens thins
     (cross-section ~ 1/sqrt(stretch), profile sin(pi*u) from origin to insertion);
   * settling (Settle): tissue near the chest wall keeps most of its rest clearance from it, what ends up inside a bone is
     pushed out, and the superficial muscles stay over the deep ones (Covers), each correction spread over the muscle; what a
     superficial muscle cannot be lifted over goes back under it;
   * the corrections of each muscle are carried over to the vessels, nerves and fasciae around it;
   * vessels, nerves, nodes and fasciae: weights smoothed by heat flow on each mesh, the limb structures with the
     humerus from the axilla down, and sliding and collisions taken over whole cross-sections and spread along them;
     vessels and nerves then glide along their course, sharing the elongation over it (pose_tubes.py);
   * the skin is draped over all that and slides over it until it stretches evenly (pose_skin.py); what it cannot give way
     to (over the breast, which stays with the thorax) is put back under it.
5. Output per model variant (desktop/mobile GLB, decoded by decode_model.mjs): sparse morph deltas
   (int16, STEP_MM) per keyframe, loaded on demand by the app and played as morph targets. The poses are computed on the
   full meshes; the vertices of the phone model take the displacement of the full mesh at the same place, so both models
   have the same shape.

Outputs:
  src/data/armPoses.json                         poses, kinematics, bone transforms, overlay weights
  public/models/hybrid/poses/<variant>-index.bin vertex indices that move (uint32, per mesh)
  public/models/hybrid/poses/<variant>-<pose>.bin deltas (int16 x3 x keyframes)
  public/models/hybrid/poses/fibres-<pose>.bin   displacement of the fibre polylines (int16 x3, final keyframe)

`--overlays` recomputes only the fibre and hila offsets from the pose files already written.
"""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from multiprocessing import get_context
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import trimesh
from scipy.optimize import least_squares
from scipy.sparse import coo_matrix, diags, identity
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu
from scipy.spatial import ConvexHull, cKDTree

sys.path.insert(0, str(Path(__file__).parent))
from body_courses import Courses  # noqa: E402
from build_anatomy_layers import cotan_laplacian  # noqa: E402
from frame import from_view, to_view  # noqa: E402
from pose_skin import PoseSkin  # noqa: E402
from pose_tubes import TubeNetwork, strangers  # noqa: E402
from surface import Surface  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "src/data/hybridTorsoManifest.json").read_text())
LAYERS = json.loads((ROOT / "src/data/anatomyLayers.json").read_text())
MM = MANIFEST["landmarks"]["unitsPerMm"]
BY_SOURCE = {m["sourceName"]: m for m in MANIFEST["meshes"]}
BY_NAME = {m["name"]: m for m in MANIFEST["meshes"]}
OUT_JSON = ROOT / "src/data/armPoses.json"
OUT_DIR = ROOT / "public/models/hybrid/poses"
VARIANTS = {"desktop": "assets/build/model-meshes", "mobile": "assets/build/model-meshes-mobile"}
KEYFRAMES = 3
MOVES_MM = 0.05  # a vertex that moves less than this in every pose is left out
STEP_MM = 0.04  # delta quantisation: the hand moves more than a metre when the arm goes over the head

BONES = ["thorax", "clavicle", "scapula", "humerus"]
T, C, S, H = range(4)
MOVING_BONES = {"Left clavicle": C, "Left scapula": S, "Left humerus": H, "Left radius": H, "Left ulna": H}

# Origin and insertion bodies of every muscle that crosses a moving joint.
MUSCLES: dict[str, tuple[tuple[int, ...], int]] = {
    "Clavicular part of left pectoralis major": ((C,), H),
    "Sternocostal part of left pectoralis major": ((T,), H),
    "Abdominal part of left pectoralis major": ((T,), H),
    "Left pectoralis minor": ((T,), S),
    "Left subclavius": ((T,), C),
    "Clavicular part of left deltoid": ((C,), H),
    "Acromial part of left deltoid": ((S,), H),
    "Spinal part of left deltoid": ((S,), H),
    "Descending part of left trapezius": ((T,), C),
    "Transverse part of left trapezius": ((T,), S),
    "Ascending part of left trapezius": ((T,), S),
    "Left rhomboid major": ((T,), S),
    "Left rhomboid minor": ((T,), S),
    "Left levator scapulae": ((T,), S),
    "Left serratus anterior": ((T,), S),
    "Left latissimus dorsi": ((T, S), H),
    "Left teres major": ((S,), H),
    "Left teres minor": ((S,), H),
    "Left infraspinatus": ((S,), H),
    "Left supraspinatus": ((S,), H),
    "Left subscapularis": ((S,), H),
    "Left coracobrachialis": ((S,), H),
    "Short head of left biceps brachii": ((S,), H),
    "Long head of left biceps brachii": ((S,), H),
    "Long head of left triceps brachii": ((S,), H),
    "Lateral head of left triceps brachii": ((H,), H),
    "Medial head of left triceps brachii": ((H,), H),
}
# Where the muscles that arise from the thorax are held to it: the bones they arise from (words of the source names) and,
# for the slips that end on ribs and cartilages, how much of the end on each bone (mm, from the point farthest from the
# insertion). Touching is not enough: the deep face of the serratus, the latissimus, the pectoralis or the rhomboid lies on
# ribs that it glides over, and holding it there tore the muscle between that face and the rest when the arm rose.
HELD_BY: dict[str, tuple[tuple[str, ...], float | None]] = {
    "Sternocostal part of left pectoralis major": (("sternum", "Manubrium", "costal cartilage"), 25.0),
    "Abdominal part of left pectoralis major": (("costal cartilage",), 25.0),
    "Left pectoralis minor": (("rib",), 20.0),
    "Left serratus anterior": (("rib",), 20.0),
    "Descending part of left trapezius": (("vertebra",), None),
    "Transverse part of left trapezius": (("vertebra",), None),
    "Ascending part of left trapezius": (("vertebra",), None),
    "Left rhomboid major": (("vertebra",), None),
    "Left rhomboid minor": (("vertebra",), None),
    "Left latissimus dorsi": (("vertebra", "hip bone", "eleventh rib", "twelfth rib"), None),
}
HELD_CONTACT_MM = 8.0  # a slip is thin at its end: both its faces are held
# Muscles that lie along the bone they end on, or on the one they arise from, before their tendon ends: how much of the end
# the insertion holds (mm, from the point farthest from the origin) and how far from it the origin does. Between the two they
# glide over the bones: the cuff over the neck of the scapula and the head of the humerus, turning with both about its
# centre; the pectoralis minor under the coracoid process; the subclavius between the clavicle and the first rib, which move
# apart when the arm rises.
HELD_ENDS = {
    "Left subscapularis": (14.0, 45.0), "Left supraspinatus": (14.0, 45.0), "Left infraspinatus": (14.0, 45.0), "Left teres minor": (14.0, 45.0),
    "Left pectoralis minor": (12.0, 0.0), "Left subclavius": (45.0, 20.0),
}
# The latissimus arises from the inferior angle of the scapula by a slip that runs with the teres major to the humerus, partly
# inside its mesh: with weights of its own it came out through it in the poses.
CARRIED = {"Left latissimus dorsi": "Left teres major"}
PLAIN = False  # native_weights: every contact holds and the weights are the plain harmonic ones
GROOVE_MM = 60.0  # the long head of the biceps goes with the humerus from about the lower end of its groove
# The harmonic field spends its change where a muscle is narrow: the slips of the serratus were squeezed and its belly went
# whole with the scapula, and the rhomboids opened at one place. The weights of these muscles follow the length of their
# fibres instead, so that every part of a fibre stretches alike (measured one by one: the others do better without it).
EVEN_MUSCLES = {
    "Clavicular part of left pectoralis major", "Sternocostal part of left pectoralis major", "Abdominal part of left pectoralis major",
    "Left serratus anterior", "Left pectoralis minor", "Left rhomboid major", "Left rhomboid minor", "Left levator scapulae",
    "Descending part of left trapezius", "Transverse part of left trapezius", "Ascending part of left trapezius", "Left teres major", "Left coracobrachialis",
}
# Muscles that wrap the head of the humerus and shorten or twist round it: their weights follow the angle at which every
# point of a fibre is seen from the centre of the head, so that the turn of the arm is shared evenly along it. With the
# harmonic weights the deltoid took most of the turn beside the acromion, more than it had length for, and folded over
# itself when the arm rose above the shoulder.
ROUND_THE_HEAD = {
    "Clavicular part of left deltoid", "Acromial part of left deltoid", "Spinal part of left deltoid",
    "Left supraspinatus", "Left infraspinatus", "Left teres minor", "Left subscapularis",
}
# Muscles that the source keeps in parts and the body has as one sheet: the weights and the fibres are those of the whole.
# Each part moved by itself opened holes between them: the transverse trapezius, which ends on the scapula, went down from
# the descending one, which ends on the clavicle, and the slips of the pectoralis parted like the strings of a harp.
SHEETS: dict[str, tuple[str, ...]] = {
    "trapezius": ("Descending part of left trapezius", "Transverse part of left trapezius", "Ascending part of left trapezius"),
    "pectoralis major": ("Clavicular part of left pectoralis major", "Sternocostal part of left pectoralis major", "Abdominal part of left pectoralis major"),
    "deltoid": ("Clavicular part of left deltoid", "Acromial part of left deltoid", "Spinal part of left deltoid"),
}
STITCH_MM = 2.0  # bundles of one muscle that the source keeps as separate pieces move together where they touch
SEAM_MM = 4.0  # and so do the parts of a sheet
# soft tissue that follows its neighbours (vessels, nerves, nodes, fasciae)
FOLLOWER_TISSUES = {"artery", "vein", "nerve", "lymph-node", "fascia"}
TUBE_TISSUES = {"artery", "vein", "nerve"}  # they glide along their course (pose_tubes.py)
# vessels, nerves and fasciae of the trunk wall (intercostal spaces, inner face of the wall, abdomen), which the arm does
# not move: borrowing weights from the muscles over them dragged parts of them (docs/plano-pele-habito-vasos.md, phase H)
RIB_BOUND = {"intercostal-vessels", "internal-thoracic-vessels", "intercostal-nerves", "epigastric-vessels", "abdominal-fascia"}
# smoothing of the follower weights along each mesh: the change from thorax to arm spreads over about this length (a
# vessel or nerve that crosses the axilla stretches along its course instead of at one place)
FOLLOWER_SMOOTH_MM = 25.0
# then a heat-flow smoothing on the surface of each mesh (implicit step, cotangent Laplacian: the same length whatever the
# triangles), which evens out the two sides of each tube: the arm swings 200-500 mm away from the thorax, so a weight
# difference of 1% across a nerve opens it by millimetres (docs/plano-pele-habito-vasos.md, phase H)
FOLLOWER_HEAT_MM = 10.0
# Structures of the limb: from the axilla down they go with the humerus. Their weights came from the muscles and bones
# nearby, and the arm hangs against the chest at rest, so the medial arm took up to a third of thorax weight (from the
# ribs and the serratus) and the forearm, past the last muscle of the model, a few % of scapula: the arm part lagged
# behind the arm and tore at both sides of each tube. LIMB_BAND_MM: distance along the humerus from the glenohumeral
# centre over which the weights pass to the humerus (the axilla; the arm proper starts about 100 mm down).
LIMB_STRUCTURES = {"arm-nerves", "brachial-vessels", "axillary-vessels", "circumflex-humeral-vessels", "intercostobrachial-nerve"}
LIMB_SOURCES = ("cord of left brachial nerve plexus",)  # the cords; not the trunks (neck) nor the subscapular nerves
LIMB_BAND_MM = (20.0, 120.0)
# The sliding over the thorax and the push out of the bones move single vertices; on a vessel or nerve that tore the tube
# (the half inside the clavicle moved out, the other half stayed). For the followers the correction is taken over each
# cross-section (the largest within SPREAD_DILATE_MM), spread along the mesh by a heat step of SPREAD_HEAT_MM and
# recomputed at the new positions SPREAD_ROUNDS times. What is left (a few mm inside a bone at most) stays.
SPREAD_DILATE_MM = 8.0
SPREAD_HEAT_MM = 4.0
SPREAD_ROUNDS = 2
# On a muscle the same correction is spread over the sheet (heat step of SETTLE_HEAT_MM, nothing at its attachments) and
# repeated, and only what is left is given vertex by vertex: the latissimus, whose straight fibres cross the cage when the
# arm goes forward, was torn where neighbours went to different facets of the cage or to different sides of the scapula.
SETTLE_HEAT_MM = 15.0
SETTLE_ROUNDS = 5
HELD = 0.999  # share of one bone from which a vertex is an attachment, which nothing moves off it
SETTLE_FULL = 0.35  # share of the neighbourhood that asks for a correction from which it is given whole
# The superficial muscles and what they cover (deepest first: each is settled after what lies under it)
_PECTORAL = ("Left pectoralis minor", "Left subclavius", "Left serratus anterior", "Left coracobrachialis", "Short head of left biceps brachii",
             "Long head of left biceps brachii", "Left scapula", "Left clavicle", "Left humerus", "Left external oblique", "Left rectus abdominis")
_TRAPEZIUS = ("Left rhomboid major", "Left rhomboid minor", "Left levator scapulae", "Left supraspinatus", "Left infraspinatus", "Left latissimus dorsi",
              "Left scapula", "Left clavicle", "Left serratus posterior superior", "Left scalenus medius", "Left scalenus posterior")
COVERS: dict[str, tuple[str, ...]] = {
    "Abdominal part of left pectoralis major": _PECTORAL, "Sternocostal part of left pectoralis major": _PECTORAL, "Clavicular part of left pectoralis major": _PECTORAL,
    "Left latissimus dorsi": ("Left serratus anterior", "Left rhomboid major", "Left infraspinatus", "Left teres major", "Left scapula", "Left external oblique", "Left serratus posterior inferior"),
    "Ascending part of left trapezius": _TRAPEZIUS, "Transverse part of left trapezius": _TRAPEZIUS, "Descending part of left trapezius": _TRAPEZIUS,
}
COVER_GAP_MM = 0.3  # room kept under a sheet, or what there is at rest where that is less
COVER_REACH_MM = 20.0  # farther than this from the sheet, a point is not something that came through it
COVER_SINK_MM = 8.0  # what comes through a sheet by less than this after it was lifted is pushed back under it,
SINK_ROUNDS = 4  # so many times, spread like the other corrections
COVER_NEAR_MM = 80.0  # what lies farther than this from the sheet at rest does not reach it in any pose
THROUGH = 5.0  # how firmly the two faces of a muscle go together there (against the mass of the heat step)
# Muscles whose belly spans the axilla between trunk and arm. Blended skinning swings their middle
# portion around the glenohumeral centre (an arc, a hook at large elevations); a stretched muscle runs
# straight between its attachments instead. Strength of the fibre-chord correction (see chord_correct).
CHORD_MUSCLES = {
    "Clavicular part of left pectoralis major": 1.0,
    "Sternocostal part of left pectoralis major": 1.0,
    "Abdominal part of left pectoralis major": 1.0,
    "Left latissimus dorsi": 0.6,
    "Left teres major": 0.6,
    "Long head of left triceps brachii": 1.0,  # from the scapula to the ulna, straight behind the humerus
    "Descending part of left trapezius": 1.0,
    "Transverse part of left trapezius": 1.0,
    "Ascending part of left trapezius": 1.0,
    "Left coracobrachialis": 1.0,
    "Left pectoralis minor": 1.0,
}
# Muscles with nothing to wrap, whose fibres run straight whatever their length: the trapezius from the spine, the
# coracobrachialis, which hung in an arc under the raised arm, and the pectoralis minor, which went through the coracoid
# process and was put on its wrong side.
CHORD_ALWAYS = {"Descending part of left trapezius", "Transverse part of left trapezius", "Ascending part of left trapezius", "Left coracobrachialis",
                "Left pectoralis minor"}
# The long head of the biceps slides in the intertubercular groove and inserts on the radius (outside
# the model): its end-to-end distance is not a muscle length, so neither stretch nor volume apply.
STRETCH_UNRELIABLE = {"Long head of left biceps brachii"}

# Skin of the trunk, of the arm, of the two faces of the axilla and the closure shown when the arm is hidden (pose_skin.py)
SKIN_PARTS = {"trunk": "hra_VH_F_skin", "arm": "hra_arm-left", "chest": "hra_axilla-left-chest", "inner": "hra_axilla-left-arm"}
SKIN_TRUNK, SKIN_CLOSURE = SKIN_PARTS["trunk"], "hra_closure-armhole-left"
SKIN_OTHERS = ("hra_arm-right", "hra_closure-neck", "hra_closure-thigh-left", "hra_closure-thigh-right")  # they close it
SKIN_CLEAR_MM = 2.0  # skin kept over the posed structures (less where they are nearer at rest)
PROBE_MM = 4.0  # a structure is compared with the skin at points about this far apart
TUCK_HEAT_MM = 6.0  # a muscle put back under the skin of the breast is flattened over about this length round the place
SAME_VERTEX_MM = 0.15  # a vertex of the phone model this near a vertex of the full mesh is that vertex (two quantisation grids)
# what carries the skin of one side of the axilla only
LIMB_ONLY = {"Left humerus", "Left radius", "Left ulna"} | {m for m in MUSCLES if "biceps" in m or "triceps" in m or "coracobrachialis" in m}
CHEST_ONLY = {"Left serratus anterior", "Left pectoralis minor", "Left latissimus dorsi", "Left teres major", "Left subscapularis"}

# Surgical positions. Angles in degrees; the humerothoracic elevation and its plane (0 = coronal, 90 = sagittal, measured
# on the thorax) are solved exactly, clavicle and scapular upward rotation are typical values inside the ranges reported
# by 3D kinematic studies (see the doc) and the scapular internal rotation and posterior tilt are solved from the
# scapulothoracic contact.
POSES = [
    {
        "id": "abducao-90",
        "label": "Abdução 90° (braçadeira)",
        "short": "Abdução 90°",
        "description": "Decúbito dorsal com o braço na braçadeira: posição da dissecção axilar, da biópsia do linfonodo sentinela e da mastectomia. A axila se abre, o peitoral maior e o grande dorsal se alongam e a prega axilar anterior sobe.",
        "plane": 8, "elevation": 90, "external": 30,
        "clavicle": {"elevation": 8, "retraction": 12}, "scapula": {"upward": 24},
    },
    {
        "id": "flexao-90",
        "label": "Flexão 90° (decúbito lateral, braço no apoio)",
        "short": "Flexão 90°",
        "description": "Decúbito lateral com o braço em flexão anterior sobre o apoio: posição do retalho do grande dorsal e dos retalhos toracolaterais. A borda anterior do grande dorsal fica tensa e acessível e a escápula roda para cima.",
        "plane": 90, "elevation": 90, "external": 0,
        "clavicle": {"elevation": 8, "retraction": 6}, "scapula": {"upward": 24},
    },
    {
        "id": "abducao-130",
        "label": "Mão atrás da cabeça (abdução 130° + rotação externa)",
        "short": "Mão na nuca",
        "description": "Abdução acima do ombro com rotação externa, como na mão apoiada atrás da cabeça: abre ao máximo a axila e a parede torácica lateral. Grande amplitude: a deformação é mais aproximada.",
        "plane": 2, "elevation": 130, "external": 60,
        "clavicle": {"elevation": 14, "retraction": 18}, "scapula": {"upward": 34},
    },
]


# --------------------------------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------------------------------
@lru_cache(maxsize=None)
def raw_mesh(variant: str, name: str) -> tuple[np.ndarray, np.ndarray]:
    base = ROOT / VARIANTS[variant]
    pos = np.fromfile(base / f"{name}.pos.bin", dtype=np.float32).reshape(-1, 3).astype(np.float64)
    idx = np.fromfile(base / f"{name}.idx.bin", dtype=np.uint32).reshape(-1, 3).astype(np.int64)
    return pos, idx


def by_source(variant: str, source: str):
    return raw_mesh(variant, BY_SOURCE[source]["name"])


def weld(pos: np.ndarray, idx: np.ndarray):
    """Merge duplicated vertices (normal/uv seams) so fields are continuous; returns map raw->welded."""
    key = np.round(pos / (0.01 * MM)).astype(np.int64)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    return pos[first], inverse.ravel()[idx], inverse.ravel()


def vertex_normals(pos: np.ndarray, idx: np.ndarray) -> np.ndarray:
    fn = np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]])
    vn = np.zeros_like(pos)
    for k in range(3):
        np.add.at(vn, idx[:, k], fn)
    return vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)


def adjacency(n: int, idx: np.ndarray):
    rows = np.concatenate([idx[:, 0], idx[:, 1], idx[:, 2], idx[:, 1], idx[:, 2], idx[:, 0]])
    cols = np.concatenate([idx[:, 1], idx[:, 2], idx[:, 0], idx[:, 0], idx[:, 1], idx[:, 2]])
    a = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    a.data[:] = 1.0
    deg = np.asarray(a.sum(1)).ravel()
    return diags(1 / np.maximum(deg, 1)) @ a


_heat_cache: dict[tuple, tuple] = {}


def mesh_heat(key: tuple, pos: np.ndarray, idx: np.ndarray, sigma_mm: float):
    """Smoothing of per-vertex values on the surface of a mesh: one implicit heat-flow step (M + t L) v = M v0 with the
    cotangent Laplacian L and lumped areas M, t = sigma^2 / 2. Works on the welded mesh (seams do not cut it). Cached."""
    cache_key = (*key, sigma_mm)
    if cache_key not in _heat_cache:
        wpos, widx, winv = weld(pos, idx)
        lap = cotan_laplacian(wpos, widx)
        area = np.linalg.norm(np.cross(wpos[widx[:, 1]] - wpos[widx[:, 0]], wpos[widx[:, 2]] - wpos[widx[:, 0]]), axis=1) / 6
        mass = np.zeros(len(wpos))
        for k in range(3):
            np.add.at(mass, widx[:, k], area)
        mass = np.maximum(mass, 1e-12 * MM**2)
        lu = splu((diags(mass) + 0.5 * (sigma_mm * MM) ** 2 * lap).tocsc())
        _heat_cache[cache_key] = (lu, mass, winv, np.bincount(winv, minlength=len(wpos)).astype(float))
    lu, mass, winv, count = _heat_cache[cache_key]

    def apply(values: np.ndarray) -> np.ndarray:
        v = np.zeros((len(count), values.shape[1]))
        np.add.at(v, winv, values)
        v /= count[:, None]
        return np.column_stack([lu.solve(mass * v[:, c]) for c in range(values.shape[1])])[winv]

    return apply


def smootherstep(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * x * (x * (6 * x - 15) + 10)


# --------------------------------------------------------------------------------------------------
# 1-2. joints and kinematics
# --------------------------------------------------------------------------------------------------
def landmark(ident: str) -> np.ndarray:
    return np.array(next(item["point"] for item in LAYERS["landmarks"] if item["id"] == ident))


def rotation(axis, angle_deg: float) -> np.ndarray:
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    a = np.radians(angle_deg)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(a) * k + (1 - np.cos(a)) * k @ k


def about(pivot, r: np.ndarray) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = r
    m[:3, 3] = pivot - r @ pivot
    return m


def joints() -> dict:
    hum = by_source("desktop", "Left humerus")[0]
    head = landmark("umero.cabeca")
    sel = hum[np.linalg.norm(hum - head, axis=1) < 30 * MM]
    a = np.c_[2 * sel, np.ones(len(sel))]
    c = np.linalg.lstsq(a, (sel**2).sum(1), rcond=None)[0]
    gh = c[:3]
    radius = float(np.sqrt(c[3] + gh @ gh) / MM)
    elbow = (landmark("umero.epicondilo-medial") + landmark("umero.epicondilo-lateral")) / 2
    hum_axis = (gh - elbow) / np.linalg.norm(gh - elbow)  # points up, towards the head
    scap = by_source("desktop", "Left scapula")[0]
    _, _, vt = np.linalg.svd(scap - scap.mean(0), full_matrices=False)
    normal = vt[2] if vt[2][2] > 0 else -vt[2]  # anterior-facing scapular normal
    ac = landmark("clavicula.extremidade-acromial")
    root = landmark("escapula.margem-medial")
    spine_axis = (ac - root) / np.linalg.norm(ac - root)
    return {
        "gh": gh, "ghRadiusMm": radius, "sc": landmark("clavicula.extremidade-esternal"), "ac": ac,
        "humAxis": hum_axis, "scapNormal": normal, "spineAxis": spine_axis,
        "inferiorAngle": landmark("escapula.angulo-inferior"), "elbow": elbow,
    }


def elevation_of(m_hum: np.ndarray, j: dict) -> float:
    down = -(m_hum[:3, :3] @ j["humAxis"])
    return float(np.degrees(np.arccos(np.clip(-down[1], -1, 1))))


# The shoulder girdle. The motion asked for is that of the thorax: how far the clavicle rises and goes back and how far the
# scapula turns upwards. How the joints share it comes from what holds the bones together (`shoulder_girdle`), near the means
# measured with pins in the bones of volunteers (Ludewig et al. 2009), reached at GIRDLE_FULL degrees of elevation.
SOLVED: dict[tuple[str, float], dict] = {}  # what was found, by pose and fraction
GIRDLE_FULL = 150.0
CLAVICLE_ROLL = 31.0  # posterior rotation of the clavicle about its own axis: it lifts the border the deltoid arises from
SCAPULA_AT_AC = (19.0, 8.0, 11.0)  # posterior tilt, internal and upward rotation of the scapula on the clavicle
CONOID_LONGER_MM = 3.0  # how much longer the conoid ligament gets in abduction (magnetic resonance of volunteers, 2012)
CORACOID_CLEAR_MM = 6.0  # room kept between the coracoid process and the clavicle, or what there is at rest
GLIDING = ("escapula.angulo-inferior", "escapula.margem-medial")  # the points of the scapula that glide on the thorax
BLADE_CLEAR_MM = 4.0  # the rest of the blade keeps this clearance from the cage, or its own at rest where that is smaller


@lru_cache(maxsize=None)
def thorax_hull() -> tuple[np.ndarray, np.ndarray]:
    """Convex envelope of the thoracic cage (ribs, sternum, costal cartilages): outward facet normals, offsets."""
    pts = []
    for rec in MANIFEST["meshes"]:
        name = rec["sourceName"]
        cage = rec["tissue"] == "cartilage" or (rec["tissue"] == "bone" and ("rib" in name or name in ("Body of sternum", "Manubrium", "Xiphoid process")))
        if cage:
            pts.append(raw_mesh("desktop", rec["name"])[0])
    hull = ConvexHull(np.vstack(pts))
    return hull.equations[:, :3].copy(), hull.equations[:, 3].copy()


def thorax_clearance(points: np.ndarray, with_normals: bool = False):
    """Signed distance (outside > 0) of points to the thoracic envelope, and the normal of the closest facet."""
    a, b = thorax_hull()
    dist = np.empty(len(points))
    facet = np.empty(len(points), np.int64)
    for c in range(0, len(points), 20000):
        d = points[c:c + 20000] @ a.T + b
        facet[c:c + 20000] = np.argmax(d, 1)
        dist[c:c + 20000] = d[np.arange(len(d)), facet[c:c + 20000]]
    return (dist, a[facet]) if with_normals else dist


def tilt_sign(j: dict) -> float:
    """Sign of the rotation about the scapular spine axis that tilts the scapula posteriorly (inferior angle forward)."""
    test = about(j["ac"], rotation(j["spineAxis"], 10)) @ np.r_[j["inferiorAngle"], 1]
    return -1.0 if test[2] < j["inferiorAngle"][2] else 1.0


@lru_cache(maxsize=None)
def blade_samples() -> tuple[np.ndarray, np.ndarray]:
    """Points of the scapula that lie near the cage, and the clearance each keeps."""
    points = by_source("desktop", "Left scapula")[0]
    rest = thorax_clearance(points)
    near = np.nonzero(rest < 25 * MM)[0]
    near = near[np.linspace(0, len(near) - 1, min(len(near), 900)).astype(int)]
    return points[near], np.minimum(rest[near], BLADE_CLEAR_MM * MM)


def scapular_angles(m: np.ndarray) -> np.ndarray:
    """Internal rotation, upward rotation and posterior tilt of the scapula moved by `m`, on the thorax (degrees)."""
    root, inferior, corner = (m[:3, :3] @ landmark("escapula." + k) for k in ("margem-medial", "angulo-inferior", "angulo-acromio"))
    lateral = (corner - root) / np.linalg.norm(corner - root)
    normal = np.cross(lateral, root - inferior)
    normal *= np.sign(normal[2]) / np.linalg.norm(normal)
    level = np.cross([0, 1, 0], lateral)
    level *= np.sign(level[2]) / np.linalg.norm(level)
    up = np.cross(level, lateral)
    up *= np.sign(up[1])
    return np.degrees([np.arctan2(lateral[2], -lateral[0]), np.arcsin(np.clip(lateral[1], -1, 1)), np.arctan2(normal @ up, normal @ level)])


@lru_cache(maxsize=None)
def coracoclavicular() -> dict:
    """The conoid and trapezoid ligaments (clavicle, coracoid process) and the surfaces that must not meet."""
    scapula = by_source("desktop", "Left scapula")[0]
    process = scapula[np.linalg.norm(scapula - landmark("escapula.coracoide"), axis=1) < 32 * MM]
    process = process[np.linspace(0, len(process) - 1, min(len(process), 220)).astype(int)]
    on_clavicle = np.stack([landmark("clavicula.tuberculo-conoide"), landmark("clavicula.linha-trapezoide")])
    far, foot = cKDTree(process).query(on_clavicle)
    pos, idx = by_source("desktop", "Left clavicle")
    corners, weights = points_on(pos, idx)
    clavicle = cKDTree((pos[corners] * weights[..., None]).sum(1))
    return {"clavicle": on_clavicle, "process": process, "foot": foot, "length": far, "surface": clavicle, "room": clavicle.query(process)[0]}


def shoulder_girdle(pose: dict, f: float, j: dict) -> tuple[np.ndarray, np.ndarray]:
    """Transforms of the clavicle and of the scapula at fraction f of a pose.

    Six angles: elevation, retraction and rotation of the clavicle about its own axis at the sternoclavicular joint;
    posterior tilt, internal and upward rotation of the scapula at the acromioclavicular one. They are the least that keep
    the root of the spine and the inferior angle gliding on the thoracic cage at the clearance they have at rest, as in the
    gliding-plane models of the shoulder (van der Helm 1994), the rest of the blade out of the ribs, the coracoclavicular
    ligaments near their length and the coracoid process clear of the clavicle, with the upward rotation asked for. Without
    the ligaments the coracoid process ran into the clavicle and the head of the humerus went 3 cm forward under the deltoid;
    with the tilt alone (one contact) the medial border sank 24 to 37 mm into the ribs.
    """
    glide = np.stack([landmark(ident) for ident in GLIDING])
    target = thorax_clearance(glide)
    blade, keep = blade_samples()
    ties = coracoclavicular()
    room = np.minimum(ties["room"], CORACOID_CLEAR_MM * MM)
    sign = tilt_sign(j)
    share = pose["elevation"] / GIRDLE_FULL * f
    length = ties["length"] + np.array([CONOID_LONGER_MM, 0.0]) * MM * share
    axis = (j["ac"] - j["sc"]) / np.linalg.norm(j["ac"] - j["sc"])
    rest = scapular_angles(np.eye(4))
    lifted, drawn = pose["clavicle"]["elevation"] * f, pose["clavicle"]["retraction"] * f

    def make(x) -> tuple[np.ndarray, np.ndarray]:
        clav = about(j["sc"], rotation([0, 1, 0], -x[4]) @ rotation([0, 0, 1], -x[3]) @ rotation(axis, x[5]))
        turned = about(j["ac"], rotation([0, 1, 0], x[1]) @ rotation(j["spineAxis"], sign * x[0]) @ rotation(j["scapNormal"], -x[2]))
        return clav, clav @ turned

    def moved(m: np.ndarray, p: np.ndarray) -> np.ndarray:
        return p @ m[:3, :3].T + m[:3, 3]

    def misfit(x) -> np.ndarray:
        clav, scap = make(x)
        process = moved(np.linalg.inv(clav) @ scap, ties["process"])
        now = np.linalg.norm(process[ties["foot"]] - ties["clavicle"], axis=1)
        internal, upward, _ = scapular_angles(scap) - rest
        return np.concatenate([
            (thorax_clearance(moved(scap, glide)) - target) / MM,
            0.12 * np.minimum(thorax_clearance(moved(scap, blade)) - keep, 0) / MM,
            0.2 * (now - length) / MM,
            0.3 * np.minimum(ties["surface"].query(process)[0] - room, 0) / MM,
            [0.3 * (upward - pose["scapula"]["upward"] * f), 0.1 * internal],
            0.03 * (np.asarray(x[:3]) - np.array(SCAPULA_AT_AC) * share),
            [0.2 * (x[3] - lifted), 0.2 * (x[4] - drawn), 0.1 * (x[5] - CLAVICLE_ROLL * share)],
        ])

    start = np.r_[np.array(SCAPULA_AT_AC) * share * 0.5, lifted, drawn, CLAVICLE_ROLL * share]
    x = least_squares(misfit, start, bounds=([-15, -20, -15, -15, -15, -5], [35, 45, 35, 35, 45, 45]), ftol=1e-5, xtol=1e-5, max_nfev=80).x
    clav, scap = make(x)
    ligaments = np.linalg.norm(moved(np.linalg.inv(clav) @ scap, ties["process"][ties["foot"]]) - ties["clavicle"], axis=1) / MM
    internal, upward, tilt = scapular_angles(scap) - rest
    SOLVED[(pose["id"], round(f, 4))] = {
        "clavicle": {"elevation": x[3], "retraction": x[4], "rotation": x[5]},
        "scapula": {"upward": upward, "tilt": tilt, "internal": internal},
        "acromioclavicular": {"tilt": x[0], "internal": x[1], "upward": x[2]},
        "ligamentsMm": {"conoid": ligaments[0], "trapezoid": ligaments[1]},
    }
    return clav, scap


def heading_of(direction: np.ndarray) -> float:
    """Plane of elevation of a humerus that points along `direction` (degrees; 0 = lateral, 90 = forward)."""
    return float(np.degrees(np.arctan2(direction[2], -direction[0])))


def bone_transforms(pose: dict, f: float, j: dict) -> list[np.ndarray]:
    """Rigid transforms (4x4, rest model space) of thorax, clavicle, scapula and humerus at fraction f."""
    clav, scap = shoulder_girdle(pose, f, j)
    phi = np.radians(pose["plane"])
    target_dir = np.cos(phi) * np.array([-1.0, 0, 0]) + np.sin(phi) * np.array([0, 0, 1.0])
    down = -j["humAxis"]
    elev_axis = np.cross(down, target_dir)
    axial = about(j["gh"], rotation(j["humAxis"], -pose["external"] * f))
    rest_elev = elevation_of(np.eye(4), j)
    goal = rest_elev + (pose["elevation"] - rest_elev) * f

    def reach(turned) -> float:
        """The angle that takes the humerus to the elevation asked for (degrees)."""
        lo, hi = -40.0, 200.0
        for _ in range(60):
            mid = (lo + hi) / 2
            if elevation_of(turned(mid), j) < goal:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    def hum(e: float) -> np.ndarray:
        return scap @ about(j["gh"], rotation(elev_axis, e)) @ axial

    # the plane is that of the thorax: what the scapula turned about the vertical is given back at the glenohumeral joint
    m = hum(reach(hum))
    free = about(j["gh"], rotation(elev_axis, reach(lambda e: about(j["gh"], rotation(elev_axis, e)))))
    turn = heading_of(free[:3, :3] @ down) - heading_of(m[:3, :3] @ down)
    centre = scap[:3, :3] @ j["gh"] + scap[:3, 3]
    return [np.eye(4), clav, scap, about(centre, rotation([0, 1, 0], turn)) @ m]


# --------------------------------------------------------------------------------------------------
# 3. skinning weights (computed on the desktop meshes, transferred to mobile)
# --------------------------------------------------------------------------------------------------
def bone_samples():
    """Dense surface samples of every bone with its body index (for contacts and carriers) and the name of the bone."""
    pts, lab, names = [], [], []
    gen = np.random.default_rng(3)
    for rec in MANIFEST["meshes"]:
        if rec["tissue"] not in ("bone", "cartilage"):
            continue
        pos, idx = raw_mesh("desktop", rec["name"])
        m = trimesh.Trimesh(pos, idx, process=False)
        n = int(m.area / (1.2 * MM) ** 2) + 50
        f = gen.choice(len(idx), n, p=m.area_faces / m.area_faces.sum())
        u, v = gen.random(n), gen.random(n)
        flip = u + v > 1
        u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
        a, b, c = pos[idx[f, 0]], pos[idx[f, 1]], pos[idx[f, 2]]
        pts.append(a + (b - a) * u[:, None] + (c - a) * v[:, None])
        lab.append(np.full(n, MOVING_BONES.get(rec["sourceName"], T)))
        names.append(np.full(n, rec["sourceName"], dtype=object))
    return np.vstack(pts), np.concatenate(lab), np.concatenate(names)


def pieces_of(n: int, idx: np.ndarray) -> np.ndarray:
    """The connected piece every vertex of a welded mesh belongs to."""
    return connected_components(coo_matrix((np.ones(3 * len(idx)), (idx.ravel(), idx[:, [1, 2, 0]].ravel())), shape=(n, n)), directed=False)[1]


def muscle_laplacian(pos: np.ndarray, idx: np.ndarray, stitch_mm: float | None = None):
    """Cotangent Laplacian of a welded muscle mesh whose separate pieces are tied where they touch (STITCH_MM)."""
    stitch_mm = STITCH_MM if stitch_mm is None else stitch_mm
    lap = cotan_laplacian(pos, idx).tocsr()
    label = pieces_of(len(pos), idx)
    rows, cols = [], []
    for piece in np.nonzero(np.bincount(label) >= 40)[0]:
        own, other = np.nonzero(label == piece)[0], np.nonzero(label != piece)[0]
        if not len(other):
            continue
        d, k = cKDTree(pos[other]).query(pos[own], distance_upper_bound=stitch_mm * MM)
        rows.append(own[np.isfinite(d)])
        cols.append(other[k[np.isfinite(d)]])
    if not sum(map(len, rows)):
        return lap
    r, c = np.concatenate(rows), np.concatenate(cols)
    tie = coo_matrix((np.full(len(r), float(np.median(np.abs(lap.diagonal())))), (r, c)), shape=lap.shape)
    tie = tie + tie.T
    return (lap + np.sign(np.median(lap.diagonal())) * (diags(np.asarray(tie.sum(1)).ravel()) - tie)).tocsr()


class Passengers:
    """Loose pieces of a muscle mesh: bundles that the source left inside the belly without joining them to it. They reach
    no attachment, so nothing says how they move but the muscle round them: they take what its nearest vertices do."""

    NEAREST, SOFT_MM = 32, 3.0

    def __init__(self, pos: np.ndarray, idx: np.ndarray, loose: np.ndarray):
        self.loose, self.held = np.nonzero(loose)[0], np.nonzero(~loose)[0]
        if len(self.loose):
            d, self.near = cKDTree(pos[self.held]).query(pos[self.loose], k=min(self.NEAREST, len(self.held)))
            w = 1 / (d ** 2 + (self.SOFT_MM * MM) ** 2)
            self.w = w / w.sum(1, keepdims=True)

    def carry(self, values: np.ndarray) -> np.ndarray:
        """`values` per vertex, with those of the loose pieces taken from the vertices round them."""
        if not len(self.loose):
            return values
        out = values.copy()
        out[self.loose] = (values[self.held][self.near] * self.w[..., None]).sum(1)
        return out


_passengers: dict[str, Passengers] = {}


class Slip:
    """The part of a muscle that arises with another one and ends with it (CARRIED): it goes as the vertices of that one
    nearest to it do."""

    NEAREST, SOFT_MM = 12, 2.0

    def __init__(self, pos: np.ndarray, own: np.ndarray, carrier: np.ndarray):
        self.rows = np.nonzero(own)[0]
        d, self.near = cKDTree(carrier).query(pos[self.rows], k=self.NEAREST)
        w = 1 / (d ** 2 + (self.SOFT_MM * MM) ** 2)
        self.w = w / w.sum(1, keepdims=True)

    def take(self, values: np.ndarray) -> np.ndarray:
        """`values` per vertex of the carrier, at the vertices `rows` of the slip."""
        return (values[self.near] * self.w[..., None]).sum(1)


_slips: dict[str, Slip] = {}


def harmonic_weights(pos: np.ndarray, idx: np.ndarray, constraints: dict[int, np.ndarray], default: int, stitch_mm: float | None = None) -> np.ndarray:
    """Per-vertex weights over the 4 bodies: harmonic interpolation of the Dirichlet sets."""
    n = len(pos)
    w = np.zeros((n, 4))
    fixed = np.zeros(n, bool)
    for body, verts in constraints.items():
        fixed[verts] = True
    if not fixed.any():
        w[:, default] = 1
        return w
    lap = muscle_laplacian(pos, idx, stitch_mm)
    free = np.nonzero(~fixed)[0]
    fix = np.nonzero(fixed)[0]
    # tiny pull towards the default body keeps components without constraints well-posed
    eps = 1e-6 * float(np.mean(np.abs(lap.diagonal())))
    lu = splu((lap[free][:, free] + identity(len(free)) * eps).tocsc())
    lfc = lap[free][:, fix]
    for body in range(4):
        values = np.zeros(len(fix))
        if body in constraints:
            values = np.isin(fix, constraints[body]).astype(float)
        if not values.any() and body != default:
            continue
        rhs = -lfc @ values + (eps if body == default else 0.0)
        w[fix, body] = values
        w[free, body] = lu.solve(rhs)
    w = np.clip(w, 0, None)
    return w / np.maximum(w.sum(1, keepdims=True), 1e-12)


def held_to_thorax(source: str, wpos: np.ndarray, bones: np.ndarray, contact_mm: np.ndarray, insertion: np.ndarray) -> np.ndarray:
    """Vertices of a muscle at the bones it arises from (HELD_BY): touching them, or, for slips, the end of each on its bone."""
    words, end_mm = HELD_BY[source]
    of_origin = np.array([any(word in name for word in words) for name in bones])
    if end_mm is None:
        return np.nonzero(of_origin & (contact_mm < 3.0))[0]
    away = cKDTree(wpos[insertion]).query(wpos)[0] / MM
    held = np.zeros(len(wpos), bool)
    for bone in sorted(set(bones[of_origin])):
        on = (bones == bone) & (contact_mm < HELD_CONTACT_MM)
        if on.sum() >= 3:
            held |= on & (away > away[on].max() - end_mm)
    return np.nonzero(held)[0]


def hold_the_ends(source: str, origins: tuple[int, ...], insertion: int, constraints: dict[int, np.ndarray], wpos: np.ndarray, widx: np.ndarray, bones: np.ndarray, contact_mm: np.ndarray) -> None:
    """Leaves in `constraints` only the vertices of a muscle that are attached to the bones they touch."""
    if source in HELD_BY and insertion in constraints:
        verts = held_to_thorax(source, wpos, bones, contact_mm, constraints[insertion])
        if len(verts) >= 6:
            constraints[T] = verts
    if source in HELD_ENDS and len(constraints) == 2:
        end_mm, neck_mm = HELD_ENDS[source]
        away = lambda body: cKDTree(wpos[constraints[body]]).query(wpos)[0] / MM  # noqa: E731
        far = away(origins[0])[constraints[insertion]]
        constraints[insertion] = constraints[insertion][far > far.max() - end_mm]
        constraints[origins[0]] = constraints[origins[0]][away(insertion)[constraints[origins[0]]] > neck_mm]
    if source == "Long head of left biceps brachii":
        constraints[insertion] = constraints[insertion][cKDTree(wpos[constraints[origins[0]]]).query(wpos[constraints[insertion]])[0] > GROOVE_MM * MM]
    if len(origins) == 2 and all(o in constraints for o in origins):
        # the latissimus: the scapula holds the slip that arises from its inferior angle, the rest slides over it
        label = pieces_of(len(wpos), widx)
        constraints[origins[1]] = constraints[origins[1]][~np.isin(label[constraints[origins[1]]], label[constraints[origins[0]]])]


def muscle_weights(source: str, origins: tuple[int, ...], insertion: int, bone_tree, bone_lab, bone_names):
    pos, idx = by_source("desktop", source)
    wpos, widx, inverse = weld(pos, idx)
    d, j = bone_tree.query(wpos)
    nearest_body = bone_lab[j]
    contact_mm = d / MM
    constraints: dict[int, np.ndarray] = {}
    for body in set(origins) | {insertion}:
        for r in (3.0, 5.0, 8.0):
            verts = np.nonzero((nearest_body == body) & (contact_mm < r))[0]
            if len(verts) >= 6:
                break
        if len(verts):
            constraints[body] = verts
    if not PLAIN:
        hold_the_ends(source, origins, insertion, constraints, wpos, widx, np.where(nearest_body == T, bone_names[j], ""), contact_mm)
    if insertion not in constraints or not any(o in constraints for o in origins):
        # an end that touches no modelled bone (e.g. trapezius from the neck): use the far end
        known = insertion if insertion in constraints else next((o for o in origins if o in constraints), None)
        if known is not None:
            far = np.linalg.norm(wpos - wpos[constraints[known]].mean(0), axis=1)
            missing = insertion if insertion not in constraints else origins[0]
            constraints[missing] = np.nonzero(far >= np.quantile(far, 0.93))[0]
    if source == "Left latissimus dorsi":
        # vertebral origin via the thoracolumbar fascia: the medial strip of the muscle
        strip = np.nonzero(wpos[:, 0] > wpos[:, 0].max() - 14 * MM)[0]
        constraints[T] = np.union1d(constraints.get(T, np.zeros(0, int)), strip)
    w = harmonic_weights(wpos, widx, constraints, origins[0], 0.0 if PLAIN else STITCH_MM)
    constraints = {body: verts for body, verts in constraints.items() if len(verts)}
    info = {BONES[b]: int(len(v)) for b, v in constraints.items()}
    label = pieces_of(len(wpos), widx)
    if PLAIN:
        # loose pieces of the source mesh that touch no bone go with the nearest vertex of the muscle
        held = np.isin(label, label[np.concatenate(list(constraints.values()))]) if constraints else np.ones(len(wpos), bool)
        if not held.all():
            w[~held] = w[held][cKDTree(wpos[held]).query(wpos[~held])[1]]
        return w[inverse], info, {}
    if source in EVEN_MUSCLES or source in ROUND_THE_HEAD:
        w = even_weights(("weights", source), pos, idx, w[inverse], (insertion,), source in ROUND_THE_HEAD)[first_of(inverse)]
    # loose pieces of the source mesh, without both an origin and an insertion, go with the muscle round them
    at = [set(label[constraints[o]]) for o in origins if o in constraints]
    whole = set.union(*at) & set(label[constraints[insertion]]) if at and insertion in constraints else set()
    loose = ~np.isin(label, sorted(whole)) if whole else np.zeros(len(wpos), bool)
    _passengers[source] = Passengers(pos, idx, loose[inverse])
    if loose.any():
        info["loose"] = int(loose.sum())
    if source in CARRIED and S in constraints:
        _slips[source] = Slip(pos, np.isin(label, label[constraints[S]])[inverse], by_source("desktop", CARRIED[source])[0])
        info["slip"] = len(_slips[source].rows)
    held = {body: np.isin(inverse, verts) for body, verts in constraints.items()}
    return _passengers[source].carry(w[inverse]), info, held


def first_of(inverse: np.ndarray) -> np.ndarray:
    """One vertex of the mesh for every welded one."""
    first = np.zeros(inverse.max() + 1, np.int64)
    first[inverse] = np.arange(len(inverse))
    return first


def even_weights(key: tuple[str, str], pos: np.ndarray, idx: np.ndarray, w: np.ndarray, ends: tuple[int, ...], round_the_head: bool) -> np.ndarray:
    """The weights of the bodies a muscle ends on, `ends`, taken along the length of its fibres, or along the angle at which
    they are seen from the centre of the head of the humerus; the bodies at each end keep their proportions."""
    u = w[:, list(ends)].sum(1)
    along = fibre_fields(key, pos, idx, u)
    if along is None:
        return w
    way = along["s"][along["inverse"]]
    if round_the_head:
        centre = joints()["gh"]
        seen = lambda p: (p - centre) / np.linalg.norm(p - centre, axis=1, keepdims=True)  # noqa: E731
        turn = lambda end: np.arccos(np.clip((seen(pos) * seen(along[end][along["inverse"]])).sum(1), -1, 1))  # noqa: E731
        way = turn("o") / np.maximum(turn("o") + turn("i"), 1e-9)
    share = np.where(u <= 0.02, 0.0, np.where(u >= 0.98, 1.0, way))
    ending = np.isin(np.arange(4), ends)
    out = np.where(ending, w * (share / np.maximum(u, 1e-9))[:, None], w * ((1 - share) / np.maximum(1 - u, 1e-9))[:, None])
    return out / out.sum(1, keepdims=True)


def joined(sources: tuple[str, ...], variant: str = "desktop") -> tuple[np.ndarray, np.ndarray, list[slice]]:
    """The parts of a sheet as one mesh, and the vertices of each."""
    meshes = [by_source(variant, source) for source in sources]
    start = np.cumsum([0] + [len(pos) for pos, _ in meshes])
    return np.vstack([pos for pos, _ in meshes]), np.vstack([idx + a for (_, idx), a in zip(meshes, start)]), [slice(a, b) for a, b in zip(start, start[1:])]


def ends_of(sources: tuple[str, ...]) -> tuple[int, ...]:
    return tuple(sorted({MUSCLES[source][1] for source in sources}))


def sheet_weights(sheet: str, held: dict[str, dict[int, np.ndarray]]) -> dict[str, np.ndarray]:
    """Weights of the parts of a sheet as one muscle (`held`: for each part, the vertices held by each body)."""
    sources = SHEETS[sheet]
    pos, idx, parts = joined(sources)
    wpos, widx, inverse = weld(pos, idx)
    constraints = {}
    for body in sorted({body for source in sources for body in held[source]}):
        constraints[body] = np.unique(inverse[np.concatenate([held[source].get(body, np.zeros(part.stop - part.start, bool)) for source, part in zip(sources, parts)])])
    w = harmonic_weights(wpos, widx, constraints, MUSCLES[sources[0]][0][0], SEAM_MM)[inverse]
    if sources[0] in EVEN_MUSCLES or sources[0] in ROUND_THE_HEAD:
        w = even_weights(("sheet", sheet), pos, idx, w, ends_of(sources), sources[0] in ROUND_THE_HEAD)
    return {source: _passengers[source].carry(w[part]) for source, part in zip(sources, parts)}


class FollowerField:
    """Smooths per-vertex quantities over all the followers (vessels, nerves, nodes, fasciae) of a variant.

    Values are averaged per 4 mm voxel, blurred with a Gaussian over the neighbouring voxels within 16 mm of the
    same tissue (arteries with arteries, nerves with nerves...), read back at each vertex and smoothed along its own
    mesh. Whole cross-sections of a vessel and both sides of a branch junction therefore move together: tubes do
    not open into ribbons (their two sides borrowing weights from different muscles) and branches stay on their
    parent vessel; a vein does not take the weights of the nerve next to it.
    """

    def __init__(self, variant: str, names: list[str], radius_mm: float = 16.0, voxel_mm: float = 4.0, smooth_mm: float = FOLLOWER_SMOOTH_MM):
        self.slices, pts, start, family = {}, [], 0, []
        tissues = sorted({BY_NAME[name]["tissue"] for name in names})
        for name in names:
            p = raw_mesh(variant, name)[0]
            self.slices[name] = (start, len(p))
            start += len(p)
            pts.append(p)
            family.append(np.full(len(p), tissues.index(BY_NAME[name]["tissue"])))
        pts = np.vstack(pts)
        family = np.concatenate(family)
        keys = np.c_[np.floor(pts / (voxel_mm * MM)).astype(np.int64), family]
        _, first, inv, counts = np.unique(keys, axis=0, return_index=True, return_inverse=True, return_counts=True)
        self.inv = inv.ravel()
        na = len(counts)
        self.mean = diags(1 / counts) @ coo_matrix((np.ones(len(pts)), (self.inv, np.arange(len(pts)))), shape=(na, len(pts))).tocsr()
        anchors = self.mean @ pts
        anchor_family = family[first]
        tree = cKDTree(anchors)
        dist = tree.sparse_distance_matrix(tree, radius_mm * MM, output_type="coo_matrix")
        off = (dist.row != dist.col) & (anchor_family[dist.row] == anchor_family[dist.col])
        sigma = 0.5 * radius_mm * MM
        g = coo_matrix(
            (np.r_[np.exp(-(dist.data[off] ** 2) / (2 * sigma**2)) * counts[dist.col[off]], counts.astype(float)], (np.r_[dist.row[off], np.arange(na)], np.r_[dist.col[off], np.arange(na)])),
            shape=(na, na),
        ).tocsr()
        self.blur = diags(1 / np.asarray(g.sum(1)).ravel()) @ g
        self.meshes = {}
        for name in names:
            pos, idx = raw_mesh(variant, name)
            wpos, widx, winv = weld(pos, idx)
            # Jacobi steps of the neighbour mean spread a value over sqrt(steps / 2) edges: as many as reach smooth_mm
            edge = float(np.linalg.norm(wpos[widx[:, 0]] - wpos[widx[:, 1]], axis=1).mean()) if len(widx) else 1.0
            steps = int(np.clip(2 * (smooth_mm * MM / max(edge, 1e-9)) ** 2, 10, 3000))
            self.meshes[name] = (adjacency(len(wpos), widx), winv, np.bincount(winv, minlength=len(wpos)).astype(float), steps)

    def __call__(self, values: np.ndarray) -> np.ndarray:
        """values: stacked per-vertex rows of every follower (in construction order)."""
        blurred = (self.blur @ (self.mean @ values))[self.inv]
        out = np.empty_like(blurred)
        for name, (a, n) in self.slices.items():
            adj, winv, count, steps = self.meshes[name]
            v = np.zeros((len(count), values.shape[1]))
            np.add.at(v, winv, blurred[a:a + n])
            v /= count[:, None]
            for _ in range(steps):
                v = 0.5 * v + 0.5 * (adj @ v)
            out[a:a + n] = v[winv]
        return out

    def split(self, values: np.ndarray) -> dict[str, np.ndarray]:
        return {name: values[a:a + n] for name, (a, n) in self.slices.items()}


def follower_names() -> list[str]:
    return [rec["name"] for rec in MANIFEST["meshes"] if rec["tissue"] in FOLLOWER_TISSUES and not rec["sourceName"].startswith("Right") and rec["structure"] not in RIB_BOUND]


def harmonic_extend(pos: np.ndarray, idx: np.ndarray, w: np.ndarray, known: np.ndarray) -> np.ndarray:
    """Weights of the vertices without a carrier, continued along the mesh from those with one (harmonic, Dirichlet on
    the known ones): the forearm parts of the limb vessels and nerves, beyond any muscle or bone of the model, go with
    the arm instead of staying on the thorax. Parts of a mesh with no known vertex keep the thorax."""
    wpos, widx, winv = weld(pos, idx)
    n = len(wpos)
    acc, cnt = np.zeros((n, 4)), np.zeros(n)
    np.add.at(acc, winv[known], w[known])
    np.add.at(cnt, winv[known], 1)
    fixed = cnt > 0
    out = np.zeros((n, 4))
    out[fixed] = acc[fixed] / cnt[fixed, None]
    free, fix = np.nonzero(~fixed)[0], np.nonzero(fixed)[0]
    lap = cotan_laplacian(wpos, widx)
    eps = 1e-6 * float(np.mean(np.abs(lap.diagonal())))
    lu = splu((lap[free][:, free] + identity(len(free)) * eps).tocsc())
    lfc = lap[free][:, fix]
    for body in range(4):
        out[free, body] = lu.solve(-lfc @ out[fix, body] + (eps if body == T else 0.0))
    out = np.clip(out, 0, None)
    out /= np.maximum(out.sum(1, keepdims=True), 1e-12)
    return out[winv]


def follower_weights(names: list[str], carrier_tree, carrier_w) -> dict[str, np.ndarray]:
    """Weights of the nearest muscles and bones (inverse square, k = 12 within 40 mm), continued along the mesh where
    there is none, then smoothed over the followers of the same tissue."""
    raw = []
    for name in names:
        pos, idx = raw_mesh("desktop", name)  # by mesh name: several meshes share a source name
        d, j = carrier_tree.query(pos, k=12, distance_upper_bound=40 * MM)
        ok = np.isfinite(d)
        inv = np.where(ok, 1 / np.maximum(d, 0.5 * MM) ** 2, 0)
        w = (inv[..., None] * carrier_w[np.where(ok, j, 0)]).sum(1)
        known = w.sum(1) >= 1e-12
        if known.all():
            pass
        elif known.any():
            w = harmonic_extend(pos, idx, w / np.maximum(w.sum(1, keepdims=True), 1e-12), known)
        else:
            w[:, T] = 1
        raw.append(w / w.sum(1, keepdims=True))
    field = FollowerField("desktop", names)
    smoothed = field(np.vstack(raw))
    out = field.split(smoothed / smoothed.sum(1, keepdims=True))
    j = joints()
    axis = (j["elbow"] - j["gh"]) / np.linalg.norm(j["elbow"] - j["gh"])
    for name in names:
        pos, idx = raw_mesh("desktop", name)
        w = np.clip(mesh_heat(("desktop", name), pos, idx, FOLLOWER_HEAT_MM)(out[name]), 0, None)
        w /= np.maximum(w.sum(1, keepdims=True), 1e-12)
        rec = BY_NAME[name]
        if rec["structure"] in LIMB_STRUCTURES or any(k in rec["sourceName"] for k in LIMB_SOURCES):
            along = (pos - j["gh"]) @ axis / MM
            b = smootherstep((along - LIMB_BAND_MM[0]) / (LIMB_BAND_MM[1] - LIMB_BAND_MM[0]))[:, None]
            w = (1 - b) * w + b * np.eye(4)[H]
        out[name] = w
    return out


class MuscleCorrections:
    """Carries the muscle corrections (fibre chords, volume, sliding, collisions) over to the followers.

    Followers are skinned with weights borrowed from the nearby muscles; the corrections applied to those
    muscles after skinning must reach them too, or a nerve on the deep surface of the pectoralis major would
    stay behind on the skinning arc while the muscle straightens. Interpolated from the nearest muscle
    vertices (full within 10 mm, none beyond 25 mm) and smoothed like the weights (FollowerField).
    """

    def __init__(self, variant: str, names: list[str]):
        self.offsets, start, rest = {}, 0, []
        for source in MUSCLES:
            name = BY_SOURCE[source]["name"]
            pos = raw_mesh(variant, name)[0]
            self.offsets[name] = (start, len(pos))
            start += len(pos)
            rest.append(pos)
        self.delta = np.zeros((start, 3))
        tree = cKDTree(np.vstack(rest))
        self.field = FollowerField(variant, names)
        pts = np.vstack([raw_mesh(variant, name)[0] for name in names])
        d, j = tree.query(pts, k=8, distance_upper_bound=25 * MM)
        ok = np.isfinite(d)
        w = np.where(ok, 1 / np.maximum(d, 0.5 * MM) ** 2, 0)
        near = np.where(ok[:, 0], d[:, 0], np.inf)
        fade = np.clip((25 * MM - near) / (15 * MM), 0, 1)
        self.j = np.where(ok, j, 0)
        self.w = w / np.maximum(w.sum(1, keepdims=True), 1e-12) * fade[:, None]
        self.frame: dict[str, np.ndarray] | None = None

    def record(self, name: str, skinned: np.ndarray, final: np.ndarray) -> None:
        if name in self.offsets:
            a, n = self.offsets[name]
            self.delta[a:a + n] = final - skinned
            self.frame = None  # muscles changed: recompute the follower field on next use

    def apply(self, name: str, skinned: np.ndarray) -> np.ndarray:
        if name not in self.field.slices:
            return skinned
        if self.frame is None:
            self.frame = self.field.split(self.field((self.delta[self.j] * self.w[..., None]).sum(1)))
        return skinned + self.frame[name]


def compute_weights() -> dict[str, np.ndarray]:
    bpts, blab, bnames = bone_samples()
    btree = cKDTree(bpts)
    weights: dict[str, np.ndarray] = {}
    report = {}
    for rec in MANIFEST["meshes"]:
        n = len(raw_mesh("desktop", rec["name"])[0])
        if rec["tissue"] in ("bone", "cartilage"):
            w = np.zeros((n, 4))
            w[:, MOVING_BONES.get(rec["sourceName"], T)] = 1
            weights[rec["name"]] = w
    held = {}
    for source, (origins, insertion) in MUSCLES.items():
        w, info, held[source] = muscle_weights(source, origins, insertion, btree, blab, bnames)
        weights[BY_SOURCE[source]["name"]] = w
        report[source] = info
    if not PLAIN:
        for sheet in SHEETS:
            for source, w in sheet_weights(sheet, held).items():
                weights[BY_SOURCE[source]["name"]] = w
        for source, slip in _slips.items():
            weights[BY_SOURCE[source]["name"]][slip.rows] = slip.take(weights[BY_SOURCE[CARRIED[source]]["name"]])
    # carriers: muscles (weighted) and bones
    cpts = [bpts]
    cw = [np.eye(4)[blab]]
    for source in MUSCLES:
        name = BY_SOURCE[source]["name"]
        cpts.append(raw_mesh("desktop", name)[0])
        cw.append(weights[name])
    for rec in MANIFEST["meshes"]:  # the scalenes and the sternocleidomastoid stay, and with them what comes out between them
        if rec["structure"] == "neck-muscles" and rec["sourceName"].startswith("Left"):
            cpts.append(raw_mesh("desktop", rec["name"])[0])
            cw.append(np.tile(np.eye(4)[T], (len(cpts[-1]), 1)))
    ctree = cKDTree(np.vstack(cpts))
    cwa = np.vstack(cw)
    weights.update(follower_weights(follower_names(), ctree, cwa))
    for rec in MANIFEST["meshes"]:
        if rec["name"] in weights:
            continue
        w = np.zeros((len(raw_mesh("desktop", rec["name"])[0]), 4))
        w[:, T] = 1  # trunk skin, breast, thoracic wall, contralateral side
        weights[rec["name"]] = w
    return weights, report


def native_weights(meshes: list[dict]) -> dict[str, np.ndarray]:
    """The same weights on the source meshes, before the model exists (build_hybrid_model.fit_body): what follows the arm
    in the poses is what is carried into the donor's arm. `meshes`: records in the source frame (mm, +x left, -y anterior,
    +z cranial), taken here to axes like those of the viewer, in millimetres."""
    global MM, MANIFEST, BY_SOURCE, BY_NAME, raw_mesh, landmark, PLAIN
    saved = MM, MANIFEST, BY_SOURCE, BY_NAME, raw_mesh, landmark, PLAIN

    def view(p: np.ndarray) -> np.ndarray:
        return np.stack([-p[:, 0], p[:, 2], -p[:, 1]], 1)

    geometry = {m["id"]: (view(m["verts"]), m["faces"][:, ::-1].astype(np.int64)) for m in meshes}
    records = [{"name": m["id"], "sourceName": m["sourceName"], "structure": m["structure"], "tissue": m["tissue"]} for m in meshes]
    first = {}
    for r in records:
        first.setdefault(r["sourceName"], geometry[r["name"]][0])
    humerus, scapula, clavicle = first["Left humerus"], first["Left scapula"], first["Left clavicle"]
    low = humerus[humerus[:, 1] < 1075]
    points = {
        "umero.cabeca": view(np.array([[150.0, -75.8, 1322.0]]))[0],
        "umero.epicondilo-medial": low[np.argmax(low[:, 0])], "umero.epicondilo-lateral": low[np.argmin(low[:, 0])],
        "clavicula.extremidade-acromial": clavicle[np.argmin(clavicle[:, 0])], "clavicula.extremidade-esternal": clavicle[np.argmax(clavicle[:, 0])],
        "escapula.margem-medial": scapula[np.argmax(scapula[:, 0])], "escapula.angulo-inferior": scapula[np.argmin(scapula[:, 1])],
    }
    try:
        MM, MANIFEST = 1.0, {"meshes": records, "landmarks": {"unitsPerMm": 1.0}}
        BY_SOURCE, BY_NAME = {r["sourceName"]: r for r in records}, {r["name"]: r for r in records}
        raw_mesh, landmark = (lambda variant, name: geometry[name]), (lambda ident: points[ident])
        PLAIN = True  # there the arm turns a few degrees only
        return compute_weights()[0]
    finally:
        MM, MANIFEST, BY_SOURCE, BY_NAME, raw_mesh, landmark, PLAIN = saved
        _heat_cache.clear()


def points_on(pos: np.ndarray, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The vertices of a mesh and, on its triangles longer than PROBE_MM, points about that far apart: corners and weights of
    each ([n, 3] both). A bone or the skin can cross a wide triangle without touching its corners."""
    longest = np.max([np.linalg.norm(pos[idx[:, a]] - pos[idx[:, b]], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], axis=0) / MM
    corners = [np.repeat(np.arange(len(pos))[:, None], 3, 1)]
    weights = [np.tile([1.0, 0.0, 0.0], (len(pos), 1))]
    parts = np.clip(np.ceil(longest / PROBE_MM).astype(int), 1, 8)
    for n in range(2, 9):
        w = np.array([(i, j, n - i - j) for i in range(n + 1) for j in range(n + 1 - i) if max(i, j, n - i - j) < n]) / n
        tri = idx[parts == n]
        corners.append(np.repeat(tri, len(w), 0))
        weights.append(np.tile(w, (len(tri), 1)))
    return np.vstack(corners), np.vstack(weights)


def to_corners(count: int, corners: np.ndarray, weights: np.ndarray, delta: np.ndarray) -> np.ndarray:
    """A correction of points on the triangles given to their corners: each takes the largest asked of it."""
    order = np.argsort(np.linalg.norm(delta, axis=1), kind="stable")  # the last to write is the one that asks for most
    order = order[np.linalg.norm(delta[order], axis=1) > 0]
    out = np.zeros((count, 3))
    used = weights[order] > 0.05
    out[corners[order][used]] = np.repeat(delta[order], 3, axis=0).reshape(-1, 3, 3)[used]
    return out


class SkinRig:
    """Skin of the trunk, the arm and the axilla for one variant of the model: how the muscles and bones carry it and what
    lies under it, for the surface of pose_skin.py. Works in mm."""

    def __init__(self, variant: str, muscle_w: dict[str, np.ndarray]):
        import build_habitus as bh  # the mounds of the breasts, which stay with the thorax

        self.variant = variant
        parts = {key: (raw_mesh(variant, name)[0] / MM, raw_mesh(variant, name)[1]) for key, name in SKIN_PARTS.items()}
        j = joints()
        axis = (j["elbow"] - j["gh"]) / np.linalg.norm(j["elbow"] - j["gh"])
        rest = [raw_mesh(variant, name) for name in SKIN_OTHERS]
        start = np.cumsum([0] + [len(v) for v, _ in rest])
        others = np.vstack([v / MM for v, _ in rest]), np.vstack([f + start[i] for i, (_, f) in enumerate(rest)])
        self.skin = PoseSkin(parts, bh.mound(parts["trunk"][0]) > 0.02, (parts["arm"][0] - j["gh"] / MM) @ axis, others)
        limb = self.skin.on["arm"] | self.skin.on["inner"]
        self._carriers(muscle_w, limb)
        self.rest: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

    def _carriers(self, muscle_w: dict[str, np.ndarray], limb: np.ndarray) -> None:
        """The muscles and bones near every vertex: those of the arm for its skin, the others for the trunk. Their weights,
        smoothed over the skin, are its own; their corrections after skinning reach it in `pose`."""
        cage = [r["sourceName"] for r in MANIFEST["meshes"] if r["tissue"] in ("bone", "cartilage") and not r["sourceName"].startswith("Right") and r["sourceName"] not in LIMB_ONLY]
        sources = [*MUSCLES, *cage, "Left humerus", "Left radius", "Left ulna"]
        self.names = [BY_SOURCE[s]["name"] for s in sources]
        points = [raw_mesh(self.variant, name)[0] / MM for name in self.names]
        start = np.cumsum([0] + [len(p) for p in points])
        weights = np.vstack([muscle_w[name] for name in self.names])
        self.near, self.share = np.zeros((len(self.skin.pos), 24), int), np.zeros((len(self.skin.pos), 24))
        for side, leave in ((limb, CHEST_ONLY | set(cage) - {"Left scapula", "Left clavicle"}), (~limb, LIMB_ONLY)):
            used = [i for i, s in enumerate(sources) if s not in leave]
            rows = np.concatenate([np.arange(start[i], start[i + 1]) for i in used])
            d, k = cKDTree(np.vstack([points[i] for i in used])).query(self.skin.pos[side], k=24)
            share = 1 / np.maximum(d, 2.0) ** 2
            self.near[side], self.share[side] = rows[k], share / share.sum(1, keepdims=True)
        w = (self.share[..., None] * weights[self.near]).sum(1)
        thorax, humerus = np.eye(4)[T], np.eye(4)[H]
        w = thorax + self.skin.to_muscles[:, None] * (self.skin.smooth(w) - thorax)
        w = w + self.skin.to_limb[:, None] * (humerus - w)
        w[self.skin.with_trunk], w[self.skin.with_limb] = thorax, humerus
        w = np.clip(w, 0, None)
        self.w = w / w.sum(1, keepdims=True)

    def _probes(self, name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Points of a structure to compare with the skin: its vertices and, on triangles longer than PROBE_MM, points about
        that far apart. Corners and weights of each, its place at rest (mm), the room it keeps under the skin (its own depth
        at rest, up to SKIN_CLEAR_MM) and a sample of the points near the skin that can move."""
        if name not in self.rest:
            skin = self.skin
            pos, idx = raw_mesh(self.variant, name)
            corners, weights = points_on(pos, idx)
            rest = (pos[corners] * weights[..., None]).sum(1) / MM
            d, near = cKDTree(skin.pos).query(rest, k=8)
            depth = -((rest[:, None] - skin.pos[near]) * skin.outward[near]).sum(2)
            over = np.argmax(depth > 0, axis=1)  # the nearest vertex it lies under
            depth = depth[np.arange(len(rest)), over]
            _, first = np.unique(np.floor(rest / 2.5).astype(np.int64), axis=0, return_index=True)
            sample = first[cKDTree(skin.pos[skin.free]).query(rest[first])[0] < 70.0]
            self.rest[name] = (corners, weights, rest, np.clip(depth, 0.3, SKIN_CLEAR_MM), sample)
        return self.rest[name]

    def pose(self, qr: np.ndarray, qd: np.ndarray, deep: dict[str, np.ndarray], corrections: dict[str, np.ndarray]) -> np.ndarray:
        """The posed skin (mm). `deep`: posed vertices of what lies under the skin; `corrections`: how far the muscles went
        from their skinned places."""
        p, outward = dqs(self.skin.pos * MM, self.skin.outward, self.w, qr, qd)
        p = p / MM
        moved = np.vstack([corrections.get(name, np.zeros((len(raw_mesh(self.variant, name)[0]), 3))) for name in self.names]) / MM
        extra = self.skin.smooth((self.share[..., None] * moved[self.near]).sum(1)) * (self.skin.to_muscles * (1 - self.skin.to_limb))[:, None]
        extra[self.skin.with_trunk | self.skin.with_limb] = 0
        p += extra
        points, rest, room = [], [], []
        for name, posed in deep.items():
            corners, weights, at, depth, sample = self._probes(name)
            points.append((posed[corners[sample]] * weights[sample][..., None]).sum(1) / MM)
            rest.append(at[sample])
            room.append(depth[sample])
        return self.skin.cover(p, outward, np.vstack(points), np.vstack(rest), np.concatenate(room))

    def tuck(self, deep: dict[str, np.ndarray], skin: np.ndarray, rounds: int = 6) -> dict[str, np.ndarray]:
        """Puts back under the posed skin what still comes through it: over the breast, which stays with the thorax, and in
        the depth of a crease the skin cannot give way. A muscle flattens there; a vessel or nerve goes back with its whole
        cross-section."""
        out = {name: posed / MM for name, posed in deep.items()}
        probes = {name: self._probes(name) for name in deep}
        start = np.cumsum([0] + [len(probes[name][0]) for name in deep])
        rest = np.vstack([p[2] for p in probes.values()])
        room = np.minimum(np.concatenate([p[3] for p in probes.values()]), 0.6)
        for _ in range(rounds):
            points = np.vstack([(out[name][corners] * weights[..., None]).sum(1) for name, (corners, weights, *_) in probes.items()])
            rows, _, way, amount = self.skin.contacts(skin, points, rest, room)
            if not len(rows) or amount.max() < 0.25:
                break
            owner = np.searchsorted(start, rows, side="right") - 1
            for i, name in enumerate(deep):
                mine = np.nonzero(owner == i)[0]
                if not len(mine) or amount[mine].max() < 0.05:
                    continue
                at = rows[mine] - start[i]
                back = to_corners(len(out[name]), probes[name][0][at], probes[name][1][at], -way[mine] * amount[mine, None])
                pos, idx = raw_mesh(self.variant, name)
                if BY_NAME[name]["tissue"] in FOLLOWER_TISSUES:
                    spread = spread_over(self.variant, name, pos, idx, back * MM) / MM
                else:
                    spread = mesh_heat((self.variant, name), pos, idx, TUCK_HEAT_MM)(back)
                    need = np.linalg.norm(back, axis=1) > np.linalg.norm(spread, axis=1)
                    spread[need] = back[need]
                out[name] += spread
        return {name: p * MM for name, p in out.items()}

    def give(self, deep: dict[str, np.ndarray], skin: np.ndarray) -> np.ndarray:
        """The skin once `tuck` is done: in the depth of the crease of the axilla a nerve pressed between two sheets of skin
        finds no room by itself, and the skin gives way over it by the millimetre or so that is missing."""
        points, rest, room = [], [], []
        for name, posed in deep.items():
            corners, weights, at, depth, _ = self._probes(name)
            points.append((posed[corners] * weights[..., None]).sum(1) / MM)
            rest.append(at)
            room.append(np.minimum(depth, 0.6))
        return self.skin.lift(skin, np.vstack(points), np.vstack(rest), np.concatenate(room))

    def parts(self, skin: np.ndarray) -> dict[str, np.ndarray]:
        """Posed vertices of the meshes of the skin and of the closure of the armhole (model units)."""
        posed = {SKIN_PARTS[key]: q * MM for key, q in self.skin.split(skin).items()}
        posed[SKIN_CLOSURE] = self._closure(posed[SKIN_TRUNK])
        return posed

    def _closure(self, trunk: np.ndarray) -> np.ndarray:
        """The closure of the armhole follows its border (harmonic extension of the displacement)."""
        pos, idx = raw_mesh(self.variant, SKIN_CLOSURE)
        rest = raw_mesh(self.variant, SKIN_TRUNK)[0]
        if not hasattr(self, "border"):
            wpos, widx, winv = weld(pos, idx)
            d, k = cKDTree(rest).query(wpos)
            fix, free = np.nonzero(d < 0.02 * MM)[0], np.nonzero(d >= 0.02 * MM)[0]
            lap = cotan_laplacian(wpos, widx)
            self.border = (winv, len(wpos), fix, free, k[fix], splu(lap[free][:, free].tocsc()), lap[free][:, fix])
        winv, n, fix, free, parent, lu, lfc = self.border
        delta = np.zeros((n, 3))
        delta[fix] = trunk[parent] - rest[parent]
        delta[free] = lu.solve(-lfc @ delta[fix])
        return pos + delta[winv]


def carry_over(name: str, values: np.ndarray) -> np.ndarray:
    """Displacements [frames, vertices, 3] of a full mesh taken at the vertices of the phone model: those of the vertex at
    the same place (borders shared by two meshes stay closed), else interpolated on the nearest triangle."""
    pos, idx = raw_mesh("desktop", name)
    target = raw_mesh("mobile", name)[0] / MM
    surface = Surface(pos / MM, idx)
    _, _, face, weight = surface.locate(target)
    corners = idx[face]
    d, same = surface.tree.query(target)
    at = d < SAME_VERTEX_MM
    corners[at], weight[at] = same[at, None], np.array([1.0, 0.0, 0.0])
    return (values[:, corners] * weight[None, :, :, None]).sum(2)


# --------------------------------------------------------------------------------------------------
# 4. deformation
# --------------------------------------------------------------------------------------------------
def quat_from_matrix(r: np.ndarray) -> np.ndarray:
    tr = np.trace(r)
    if tr > 0:
        s = np.sqrt(tr + 1.0) * 2
        q = np.array([0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s])
    else:
        i = int(np.argmax(np.diag(r)))
        jn, kn = (i + 1) % 3, (i + 2) % 3
        s = np.sqrt(1.0 + r[i, i] - r[jn, jn] - r[kn, kn]) * 2
        q = np.zeros(4)
        q[0] = (r[kn, jn] - r[jn, kn]) / s
        q[1 + i] = 0.25 * s
        q[1 + jn] = (r[jn, i] + r[i, jn]) / s
        q[1 + kn] = (r[kn, i] + r[i, kn]) / s
    return q if q[0] >= 0 else -q


def qmul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    w1, x1, y1, z1 = np.moveaxis(a, -1, 0)
    w2, x2, y2, z2 = np.moveaxis(b, -1, 0)
    return np.stack([w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2], -1)


def dual_quaternions(mats: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    qr = np.array([quat_from_matrix(m[:3, :3]) for m in mats])
    t = np.array([np.r_[0, m[:3, 3]] for m in mats])
    qd = 0.5 * qmul(t, qr)
    return qr, qd


def rotate(q: np.ndarray, v: np.ndarray) -> np.ndarray:
    u = q[:, 1:]
    w = q[:, :1]
    t = 2 * np.cross(u, v)
    return v + w * t + np.cross(u, t)


def dqs(points: np.ndarray, normals: np.ndarray | None, w: np.ndarray, qr: np.ndarray, qd: np.ndarray):
    br = w @ qr
    bd = w @ qd
    n = np.linalg.norm(br, axis=1, keepdims=True)
    br /= n
    bd /= n
    conj = br * np.array([1, -1, -1, -1])
    trans = 2 * qmul(bd, conj)[:, 1:]
    moved = rotate(br, points) + trans
    return moved, (rotate(br, normals) if normals is not None else None)


_fibres: dict[tuple[str, str], dict | None] = {}


def fibre_fields(key: tuple[str, str], pos: np.ndarray, idx: np.ndarray, u: np.ndarray) -> dict | None:
    """Soft fibre end points of every vertex of a muscle (u: harmonic coordinate, 0 origin -> 1 insertion).

    O(x) and I(x) are harmonic extensions over the muscle surface of the attachment positions (Dirichlet on
    the origin, respectively insertion, vertices; free elsewhere): where the fibres through x come from and
    go to, averaged as a random walk on the surface would reach them. They are smooth by construction, so the
    chord correction cannot tear the mesh where discrete fibre paths would branch. s is the fraction of the
    way from O to I. The factorisations are kept to extend the posed attachments of every keyframe.
    """
    if key in _fibres:
        return _fibres[key]
    wpos, widx, inverse = weld(pos, idx)
    n = len(wpos)
    uw = np.zeros(n)
    uw[inverse] = u
    rep = np.zeros(n, np.int64)
    rep[inverse] = np.arange(len(pos))
    lap = muscle_laplacian(wpos, widx, SEAM_MM if key[0] == "sheet" else None)
    eps = 1e-6 * float(np.mean(np.abs(lap.diagonal())))
    solvers = {}
    for end, fixed in (("o", uw < 0.02), ("i", uw > 0.98)):
        fix, free = np.nonzero(fixed)[0], np.nonzero(~fixed)[0]
        if len(fix) < 3 or not len(free):
            _fibres[key] = None
            return None
        solvers[end] = (fix, free, splu((lap[free][:, free] + identity(len(free)) * eps).tocsc()), lap[free][:, fix])

    def extend(end: str, values: np.ndarray) -> np.ndarray:
        """Harmonic extension of `values` (welded vertices) from the attachment; the tiny regulariser pulls
        vertices that cannot reach the attachment towards their own value."""
        fix, free, lu, lfc = solvers[end]
        out = values.astype(float).copy()
        out[free] = lu.solve(-(lfc @ values[fix]) + eps * values[free])
        return out

    reach = np.minimum(extend("o", np.ones((n, 1)) * (uw < 0.02)[:, None]), extend("i", np.ones((n, 1)) * (uw > 0.98)[:, None]))[:, 0]
    o_rest, i_rest = extend("o", wpos), extend("i", wpos)
    to_o, to_i = np.linalg.norm(wpos - o_rest, axis=1), np.linalg.norm(wpos - i_rest, axis=1)
    s = to_o / np.maximum(to_o + to_i, 1e-12)
    info = {"rep": rep, "inverse": inverse, "extend": extend, "o": o_rest, "i": i_rest, "s": s, "valid": np.clip((reach - 0.3) / 0.4, 0, 1)}
    _fibres[key] = info
    return info


def chord_correct(pos, posed, w, qr, info, strength: float, origins: tuple[int, ...], ends: tuple[int, ...], always: bool = False):
    """Straighten the free span of a stretched muscle between its posed attachments.

    A vertex x at fraction s between its soft fibre ends O and I goes to lerp(O', I', s) + R(s) (x - lerp(O, I, s)):
    the fibre is stretched along the straight line between the moved attachments and x keeps its rest offset
    from that line, rotated by the interpolated rotation of the two ends. Blended in where the fibre lengthens;
    fibres that shorten keep the skinning (they bulge and wrap around the joint instead), but for the sheets that cross no
    joint (`always`).
    """
    rep, extend = info["rep"], info["extend"]
    rest, moved = pos[rep], posed[rep]
    o_pose, i_pose = extend("o", moved), extend("i", moved)

    def turned(bodies: tuple[int, ...]) -> np.ndarray:
        share = w[rep][:, list(bodies)] + 1e-6
        q = (share / share.sum(1, keepdims=True)) @ qr[list(bodies)]
        return q / np.linalg.norm(q, axis=1, keepdims=True)

    q_o, q_i = turned(origins), turned(ends)
    q_i = np.where(((q_o * q_i).sum(1) < 0)[:, None], -q_i, q_i)
    s = info["s"][:, None]
    q = (1 - s) * q_o + s * q_i
    q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
    chord = (1 - s) * o_pose + s * i_pose + rotate(q, rest - ((1 - s) * info["o"] + s * info["i"]))
    stretch = np.linalg.norm(i_pose - o_pose, axis=1) / np.maximum(np.linalg.norm(info["i"] - info["o"], axis=1), 1e-9)
    alpha = strength * (1.0 if always else np.clip((stretch - 1.0) / 0.1, 0, 1)) * info["valid"]
    out = moved + alpha[:, None] * (chord - moved)
    return out[info["inverse"]]


def pose_sheets(weights: dict[str, np.ndarray], qr: np.ndarray, qd: np.ndarray) -> dict[str, np.ndarray]:
    """The parts of every sheet, skinned and with the straight fibres of the whole."""
    out = {}
    for sheet, sources in SHEETS.items():
        pos, idx, parts = joined(sources)
        w = np.vstack([weights[BY_SOURCE[source]["name"]] for source in sources])
        posed, _ = dqs(pos, None, w, qr, qd)
        ends = ends_of(sources)
        fibres = fibre_fields(("sheet", sheet), pos, idx, w[:, list(ends)].sum(1)) if sources[0] in CHORD_MUSCLES else None
        if fibres is not None:
            origins = tuple(sorted({body for source in sources for body in MUSCLES[source][0]}))
            posed = chord_correct(pos, posed, w, qr, fibres, CHORD_MUSCLES[sources[0]], origins, ends, sources[0] in CHORD_ALWAYS)
        out.update({source: posed[part] for source, part in zip(sources, parts)})
    return out


def muscle_volume(pos, idx, posed, posed_normals, w, origins, insertion):
    """Thicken shortened bellies and thin stretched ones (cross-section ~ 1/sqrt(stretch))."""
    u = w[:, insertion]
    if insertion in origins:
        return posed, 1.0
    o_sel, i_sel = u < 0.12, u > 0.88
    if o_sel.sum() < 3 or i_sel.sum() < 3:
        return posed, 1.0
    rest_len = np.linalg.norm(pos[i_sel].mean(0) - pos[o_sel].mean(0))
    posed_len = np.linalg.norm(posed[i_sel].mean(0) - posed[o_sel].mean(0))
    stretch = posed_len / max(rest_len, 1e-9)
    scale = float(np.clip(stretch**-0.5, 0.75, 1.35))
    if abs(scale - 1) < 0.01:
        return posed, stretch
    thickness = muscle_thickness(pos, idx)
    profile = np.sin(np.pi * np.clip(u, 0, 1))
    offset = (scale - 1) * 0.5 * thickness * profile
    return posed + posed_normals * offset[:, None], stretch


_thickness_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}  # (the vertices are kept: the number of a freed array is given to another)


def muscle_thickness(pos: np.ndarray, idx: np.ndarray) -> np.ndarray:
    """Distance from each vertex to the opposite face of the muscle along the inward normal.

    Probes points at increasing depths under the vertex and keeps the nearest opposite-facing vertex
    that lies close to the inward ray (memory-light alternative to ray casting on 100k-vertex meshes).
    """
    key = id(pos)
    if key in _thickness_cache:
        return _thickness_cache[key][1]
    mesh = trimesh.Trimesh(pos, idx, process=False)
    sign = 1.0 if mesh.volume >= 0 else -1.0
    normals = vertex_normals(pos, idx) * sign
    tree = cKDTree(pos)
    thickness = np.full(len(pos), np.inf)
    for depth in (1.0, 2.0, 3.5, 5.5, 8.0, 11.0, 15.0, 20.0, 26.0):
        probe = pos - normals * depth * MM
        _, j = tree.query(probe, k=4)
        for c in range(4):
            cand = j[:, c]
            rel = pos[cand] - pos
            along = -(rel * normals).sum(1)
            radial = np.linalg.norm(rel + normals * along[:, None], axis=1)
            ok = ((normals[cand] * normals).sum(1) < -0.2) & (along > 0.2 * MM) & (radial < np.maximum(2.0 * MM, 0.4 * along))
            thickness = np.where(ok & (along < thickness), along, thickness)
    thickness[~np.isfinite(thickness)] = 0
    thickness = np.clip(thickness, 0, 30 * MM)
    _thickness_cache[key] = pos, thickness
    return thickness


_rest_clearance: dict[tuple[str, str], np.ndarray] = {}


def clearance_kept(key: tuple[str, str], rest: np.ndarray, w: np.ndarray, mats: list[np.ndarray], band_mm: float = 30.0, keep: float = 0.85) -> np.ndarray:
    """Clearance from the thoracic envelope that every vertex keeps in a pose (0: none is asked of it).

    Skinning moves tissue in straight lines while the scapula and the arm swing around the curved thorax. A vertex that lay
    outside the envelope, within band_mm of it, keeps at least `keep` of its rest clearance, or of what the bones that carry
    it leave it where they come nearer: the coracoid process does when the arm goes up, and the tendon of the pectoralis
    minor was pushed off it.
    """
    if key not in _rest_clearance:
        _rest_clearance[key] = thorax_clearance(rest)
    d0 = _rest_clearance[key]
    rows = np.nonzero((d0 > 0) & (d0 < band_mm * MM))[0]
    room = w[rows, T] * d0[rows]
    for body in (C, S, H):
        some = np.nonzero(w[rows, body] > 1e-3)[0]
        if len(some):
            m = mats[body]
            carried = thorax_clearance(rest[rows[some]] @ m[:3, :3].T + m[:3, 3])
            room[some] += w[rows[some], body] * np.clip(carried, 0, d0[rows[some]])
    out = np.zeros(len(rest))
    out[rows] = keep * room
    return out


def thorax_layering(kept: np.ndarray, posed: np.ndarray, sel: np.ndarray):
    """Soft tissue near the chest wall slides over it instead of sinking in: where a vertex has less room than it keeps
    (clearance_kept) it is pushed back along the facet normal, so that the layers keep their order and thickness."""
    rows = sel[kept[sel] > 0]
    target = kept[rows]
    out = posed.copy()
    if not len(rows):
        return out, 0
    d1, normal = thorax_clearance(posed[rows], with_normals=True)
    fix = d1 < target
    out[rows[fix]] += normal[fix] * (target - d1)[fix, None]
    return out, int(fix.sum())


class BoneColliders:
    def __init__(self, variant: str):
        self.items = []
        self.rest_depth: dict[tuple[str, int], np.ndarray] = {}
        for rec in MANIFEST["meshes"]:
            if rec["tissue"] != "bone" or rec["sourceName"].startswith("Right"):
                continue
            body = MOVING_BONES.get(rec["sourceName"], T)
            if body == T and not any(k in rec["sourceName"] for k in ("rib", "sternum", "Manubrium", "Xiphoid")):
                continue
            pos, idx = raw_mesh(variant, rec["name"])
            if trimesh.Trimesh(pos, idx, process=False).volume < 0:  # outward normals after the global reflection
                idx = idx[:, ::-1]
            self.items.append((body, Surface(pos, idx), (pos.min(0), pos.max(0))))

    def _allowed(self, key: str, number: int, rest: np.ndarray) -> np.ndarray:
        """How deep every vertex of a mesh lies inside a bone at rest (0 outside it)."""
        if (key, number) not in self.rest_depth:
            _, surface, (low, high) = self.items[number]
            depth = np.zeros(len(rest))
            near = np.nonzero(np.all((rest > low) & (rest < high), axis=1))[0]
            if len(near):
                depth[near] = np.maximum(surface.query(rest[near])[1], 0)
            self.rest_depth[key, number] = depth
        return self.rest_depth[key, number]

    def push_out(self, key: str, rest: np.ndarray, posed: np.ndarray, sel: np.ndarray, mats: list[np.ndarray], clearance_mm: float = 0.6) -> tuple[np.ndarray, int]:
        """The vertices `sel` of the mesh `key` that the pose sinks into a bone are put on its surface; those inside it at
        rest already (an attachment drawn into the bone) stay as deep as there: they jumped out of it and tore the end of
        the muscle."""
        out = posed.copy()
        moved = 0
        for number, (body, surface, bounds) in enumerate(self.items):
            m = mats[body]
            inv = np.linalg.inv(m)
            local = out[sel] @ inv[:3, :3].T + inv[:3, 3]
            near = np.nonzero(np.all((local > bounds[0]) & (local < bounds[1]), axis=1))[0]
            near = near[surface.may_hold(local[near])] if len(near) else near
            if not len(near):
                continue
            closest, depth, normal = surface.query(local[near])
            allowed = self._allowed(key, number, rest)[sel[near]]
            deep = depth > allowed + 0.02 * MM
            if not deep.any():
                continue
            onto = np.where(allowed[deep, None] > 0, local[near[deep]] + normal[deep] * (depth - allowed)[deep, None], closest[deep] + normal[deep] * clearance_mm * MM)
            out[sel[near[deep]]] = onto @ m[:3, :3].T + m[:3, 3]
            moved += int(deep.sum())
        return out, moved


# --------------------------------------------------------------------------------------------------
# 5. output
# --------------------------------------------------------------------------------------------------
_spread_trees: dict[tuple[str, str], cKDTree] = {}


def spread_over(variant: str, name: str, rest: np.ndarray, idx: np.ndarray, delta: np.ndarray) -> np.ndarray:
    """A correction of single vertices taken over whole cross-sections (each vertex takes the largest one within
    SPREAD_DILATE_MM) and spread along the mesh."""
    mag = np.linalg.norm(delta, axis=1)
    moved = np.nonzero(mag > 1e-4 * MM)[0]
    if (variant, name) not in _spread_trees:
        _spread_trees[variant, name] = cKDTree(rest)
    pairs = _spread_trees[variant, name].sparse_distance_matrix(cKDTree(rest[moved]), SPREAD_DILATE_MM * MM, output_type="coo_matrix")
    order = np.lexsort((mag[moved][pairs.col], pairs.row))
    rows, cols = pairs.row[order], pairs.col[order]
    last = np.r_[np.nonzero(np.diff(rows))[0], len(rows) - 1]
    dilated = np.zeros_like(delta)
    dilated[rows[last]] = delta[moved[cols[last]]]
    return mesh_heat((variant, name), rest, idx, SPREAD_HEAT_MM)(dilated)


class CorrectionSpread:
    """Sliding over the thorax and push out of the bones for a follower, taken over whole cross-sections and spread along
    it (SPREAD_*): a vessel under the rising clavicle moves out of it as a tube, without opening."""

    def __init__(self, variant: str, colliders: "BoneColliders"):
        self.variant, self.colliders = variant, colliders

    def __call__(self, name: str, rest: np.ndarray, idx: np.ndarray, w: np.ndarray, posed: np.ndarray, sel: np.ndarray, mats, over_thorax: bool = True) -> tuple[np.ndarray, int, int]:
        """`over_thorax`: also at its distance from the thorax. What already runs on its side of every rib and muscle
        (SidesKept) has no need of that, and the smooth envelope of the thorax would lift the plexus off the first rib."""
        out = posed.copy()
        slid = pushed = 0
        kept = clearance_kept((self.variant, name), rest, w, mats) if over_thorax else np.zeros(len(rest))
        for k in range(SPREAD_ROUNDS):
            fixed, n_slid = thorax_layering(kept, out, sel)
            fixed, n_pushed = self.colliders.push_out(name, rest, fixed, sel, mats)
            if k == 0:
                slid, pushed = n_slid, n_pushed
            delta = fixed - out
            if np.linalg.norm(delta, axis=1).max() <= 1e-4 * MM:
                break
            out = out + spread_over(self.variant, name, rest, idx, delta)
        return out, slid, pushed


class Covers:
    """The superficial muscles stay over what they cover (COVERS): in a pose the deep muscles and the bones under a sheet
    slide and thicken, and strips of the rhomboids came out through the trapezius. A sheet is compared through its deep face
    (the one turned away from the skin) with the points of what lies under it, and lifted where they come through."""

    def __init__(self, variant: str):
        self.variant = variant
        skin = [raw_mesh(variant, name) for name in SKIN_PARTS.values()]
        start = np.cumsum([0] + [len(v) for v, _ in skin])
        self.skin = Surface(np.vstack([v for v, _ in skin]), np.vstack([f + start[i] for i, (_, f) in enumerate(skin)]))
        self.sheets: dict[str, tuple] = {}

    def _gap(self, sheet: np.ndarray, faces: np.ndarray, border: np.ndarray, points: np.ndarray):
        """The points that face the sheet, how far under it they lie (negative: they came through) and where on it."""
        surface = Surface(sheet, faces)
        rows = np.nonzero(np.isfinite(surface.tree.query(points, distance_upper_bound=1.5 * COVER_REACH_MM * MM)[0]))[0]
        at, distance, face, weights = surface.locate(points[rows])
        corners = faces[face]
        normal = (surface.normals[corners] * weights[..., None]).sum(1)
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        away = points[rows] - at
        gap = (away * normal).sum(1)
        aside = np.linalg.norm(away - gap[:, None] * normal, axis=1)
        # beside the sheet, the nearest point of it is on its border: there only what lies right over it has come through
        inner = (weights * ~border[corners]).sum(1) > 0.02
        ok = (distance < COVER_REACH_MM * MM) & (aside < np.where(inner, 1.0 * MM + 0.35 * distance, 0.5 * MM + 0.15 * distance))
        return rows[ok], gap[ok], corners[ok], weights[ok], normal[ok]

    def _sheet(self, name: str):
        """The deep face of a sheet and, for each thing under it, the points that may come near it with the room they keep."""
        if name not in self.sheets:
            rest, idx = raw_mesh(self.variant, name)
            wpos, widx, winv = weld(rest, idx)
            if trimesh.Trimesh(wpos, widx, process=False).volume < 0:
                widx = widx[:, ::-1]
            middle = wpos[widx].mean(1)
            normal = np.cross(wpos[widx[:, 1]] - wpos[widx[:, 0]], wpos[widx[:, 2]] - wpos[widx[:, 0]])
            deep = (normal * self.skin.query(middle)[2]).sum(1) < 0
            if BY_NAME[name]["sourceName"] in _slips:  # (its slip lies in what it covers)
                deep &= ~np.isin(widx, winv[_slips[BY_NAME[name]["sourceName"]].rows]).any(1)
            deep = widx[deep]
            edges, uses = np.unique(np.sort(np.concatenate([deep[:, [0, 1]], deep[:, [1, 2]], deep[:, [2, 0]]]), axis=1), axis=0, return_counts=True)
            first = np.zeros(len(wpos), np.int64)
            first[winv] = np.arange(len(rest))
            used, faces = np.unique(deep, return_inverse=True)  # only the vertices of the deep face
            deep, border = faces.reshape(-1, 3), np.isin(used, edges[uses == 1])
            near = cKDTree(wpos[used])
            under = []
            for source in COVERS[BY_NAME[name]["sourceName"]]:
                other = BY_SOURCE[source]["name"]
                pos, tri = raw_mesh(self.variant, other)
                corners, weights = points_on(pos, tri)
                points = (pos[corners] * weights[..., None]).sum(1)
                close = np.nonzero(near.query(points)[0] < COVER_NEAR_MM * MM)[0]
                if not len(close):
                    continue
                room = np.full(len(close), COVER_GAP_MM * MM)
                rows, gap, *_ = self._gap(wpos[used], deep, border, points[close])
                room[rows] = np.minimum(gap, room[rows])
                under.append((other, corners[close], weights[close], room))
            self.sheets[name] = deep, border, first, used, winv, under
        return self.sheets[name]

    def lift(self, name: str, posed: np.ndarray, others: dict[str, np.ndarray]) -> np.ndarray:
        """Correction of the vertices of the sheet that takes it back over what comes through it."""
        if BY_NAME[name]["sourceName"] not in COVERS:
            return np.zeros_like(posed)
        deep, border, first, used, winv, under = self._sheet(name)
        sheet = posed[first[used]]
        points = np.vstack([(others.get(other, raw_mesh(self.variant, other)[0])[corners] * weights[..., None]).sum(1) for other, corners, weights, _ in under])
        rows, gap, corners, weights, normal = self._gap(sheet, deep, border, points)
        missing = np.concatenate([room for *_, room in under])[rows] - gap
        through = missing > 0.05 * MM
        out = np.zeros((len(first), 3))
        out[used] = to_corners(len(used), corners[through], weights[through], -normal[through] * missing[through, None])
        return out[winv]

    def sink(self, name: str, others: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        """What the sheet could not be lifted over goes under it: displacement asked of the vertices of what it covers."""
        deep, border, first, used, _, under = self._sheet(name)
        sheet, out = others[name][first[used]], {}
        for other, corners, weights, room in under:
            if BY_NAME[other]["sourceName"] not in MUSCLES or other not in others:
                continue
            posed = others[other]
            rows, gap, _, _, normal = self._gap(sheet, deep, border, (posed[corners] * weights[..., None]).sum(1))
            missing = room[rows] - gap
            through = (missing > 0.05 * MM) & (missing < COVER_SINK_MM * MM)
            if through.any():
                out[other] = to_corners(len(posed), corners[rows[through]], weights[rows[through]], normal[through] * missing[through, None])
        return out


class Settle:
    """Sliding over the thorax, push out of the bones and order of the layers for a muscle, spread over the sheet (SETTLE_*)
    and through its thickness: the outer face goes with the inner one that something lifts, or the head of the humerus came
    through the deltoid."""

    def __init__(self, variant: str, colliders: "BoneColliders"):
        self.variant, self.colliders, self.solvers, self.points = variant, colliders, {}, {}
        self.covers = Covers(variant)

    def _heat(self, name: str, v: np.ndarray) -> np.ndarray:
        """The mean of the corrections `v` asked for nearby (per welded vertex), fading beyond the place that asks for them."""
        lu, mass, free, _, winv, count = self.solvers[name]
        asked = (np.linalg.norm(v, axis=1) > 0.05 * MM).astype(float)
        heat = lu.solve(mass[free, None] * np.c_[v, asked][free])
        out = np.zeros((len(count), 3))
        share = np.clip(heat[:, 3], 1e-9, None)
        out[free] = heat[:, :3] / share[:, None] * np.clip(share / SETTLE_FULL, 0, 1)[:, None]
        return out[winv]

    def spread(self, name: str, delta: np.ndarray, ends: bool = False) -> np.ndarray:
        """The same for a muscle already settled; of the copies of a vertex, the one that asks for most counts. `ends`: only
        its attachments, which that leaves where they are, move, each by what is asked of it (into their bone)."""
        free, _, winv, count = self.solvers[name][2:]
        order = np.argsort(np.linalg.norm(delta, axis=1), kind="stable")
        v = np.zeros((len(count), 3))
        v[winv[order]] = delta[order]
        if ends:
            v[free] = 0
            return v[winv]
        return self._heat(name, v)

    def _spread(self, name: str, rest: np.ndarray, idx: np.ndarray, w: np.ndarray):
        """Two functions: the spread of a correction, and the same correction given to both faces of the muscle."""
        if name not in self.solvers:
            wpos, widx, winv = weld(rest, idx)
            area = np.linalg.norm(np.cross(wpos[widx[:, 1]] - wpos[widx[:, 0]], wpos[widx[:, 2]] - wpos[widx[:, 0]]), axis=1) / 6
            mass = np.maximum(np.bincount(widx.ravel(), np.repeat(area, 3), minlength=len(wpos)), 1e-12 * MM**2)
            held = np.zeros(len(wpos), bool)
            held[winv[w.max(1) > HELD]] = True
            free = np.nonzero(~held)[0]
            system = diags(mass) + 0.5 * (SETTLE_HEAT_MM * MM) ** 2 * muscle_laplacian(wpos, widx)
            thickness = muscle_thickness(wpos, widx)
            faced = np.nonzero(thickness > 0)[0]
            outward = vertex_normals(wpos, widx) * (1.0 if trimesh.Trimesh(wpos, widx, process=False).volume >= 0 else -1.0)
            across = cKDTree(wpos).query(wpos[faced] - outward[faced] * thickness[faced, None])[1]
            tie = coo_matrix((THROUGH * mass[faced], (faced, across)), shape=system.shape)
            tie = tie + tie.T
            system = (system + diags(np.asarray(tie.sum(1)).ravel()) - tie).tocsr()
            lu = splu(system[free][:, free].tocsc())
            opposite = np.arange(len(wpos))
            opposite[faced] = across
            self.solvers[name] = (lu, mass, free, opposite, winv, np.bincount(winv, minlength=len(wpos)).astype(float))
        opposite, winv, count = self.solvers[name][3:]
        free = self.solvers[name][2]

        def welded(delta: np.ndarray) -> np.ndarray:
            return np.stack([np.bincount(winv, delta[:, c], minlength=len(count)) for c in range(3)], 1) / count[:, None]

        def spread(delta: np.ndarray) -> np.ndarray:
            return self._heat(name, welded(delta))

        def both(delta: np.ndarray) -> np.ndarray:
            v = welded(delta)
            size = np.linalg.norm(v, axis=1)
            more = size[opposite] > size
            more[np.setdiff1d(np.arange(len(count)), free)] = False
            v[more] = v[opposite[more]]
            return v[winv]

        return spread, both

    def __call__(self, name: str, rest: np.ndarray, idx: np.ndarray, w: np.ndarray, posed: np.ndarray, sel: np.ndarray, mats, others: dict[str, np.ndarray]) -> tuple[np.ndarray, int, int]:
        """`others`: posed vertices of the muscles and bones done before (the rest is where it is at rest)."""
        if name not in self.points:
            corners, weights = points_on(rest, idx)
            moves = np.isin(np.arange(len(rest)), sel)
            self.points[name] = corners, weights, (rest[corners] * weights[..., None]).sum(1), np.nonzero((moves[corners] & (weights > 0.05)).any(1))[0]
        corners, weights, at, rows = self.points[name]
        spread, both = self._spread(name, rest, idx, w)
        out = posed.copy()
        slid = pushed = 0
        # the ends stay on their bones: the subclavius and the infraspinatus had spikes where the cage pushed single vertices
        # of them off the bone that carries them
        sel = sel[w[sel].max(1) <= HELD]
        kept = clearance_kept((self.variant, name), rest, w, mats)
        for k in range(SETTLE_ROUNDS + 1):
            now, n_slid = thorax_layering(kept, out, sel)
            points = (now[corners] * weights[..., None]).sum(1)
            fixed, n_pushed = self.colliders.push_out(name, at, points, rows, mats)
            if k == 0:
                slid, pushed = n_slid, n_pushed
            now = now + to_corners(len(out), corners, weights, fixed - points)
            now[w.max(1) > HELD] = out[w.max(1) > HELD]
            if k == SETTLE_ROUNDS:
                return out + both(now - out), slid, pushed
            now = now + self.covers.lift(name, now, others)
            out = out + spread(now - out)
        return out, slid, pushed


def sink_under_sheets(settle: Settle, under: dict[str, np.ndarray], corrected: dict[str, np.ndarray]) -> None:
    """Last touch to the muscles: what still comes through the one over it goes back under it (updates both arguments)."""
    for k in range(SINK_ROUNDS + 1):
        for source in COVERS:
            for other, delta in settle.covers.sink(BY_SOURCE[source]["name"], under).items():
                delta = settle.spread(other, delta, ends=k == SINK_ROUNDS)
                under[other] = under[other] + delta
                corrected[other] = corrected[other] + delta
    for source, slip in _slips.items():
        name = BY_SOURCE[source]["name"]
        new = under[name][slip.rows] - corrected[name][slip.rows] + slip.take(corrected[BY_SOURCE[CARRIED[source]]["name"]])
        corrected[name][slip.rows] += new - under[name][slip.rows]
        under[name][slip.rows] = new


# what crosses the fat of the axilla from the chest to the arm, and the artery that runs in the middle of it
BUNDLE = re.compile(r"(axillary|brachial) (artery|vein)|basilic vein|cord of left|(median|ulnar|radial|musculocutaneous|intercostobrachial) nerve")
ARTERY = re.compile(r"Left (axillary|brachial) artery")


class SidesKept:
    """The vessels and nerves stay on the side of every muscle and bone on which they run at rest (body_courses.py)."""

    def __init__(self, variant: str, network: TubeNetwork):
        parts = [SimpleNamespace(pos=from_view(p.pos * MM), fine=from_view(p.fine * MM), edges=p.edges, radius=p.radius, section=p.section) for p in network.parts.values()]
        records = [BY_NAME[n] for n in network.names]
        for rec in MANIFEST["meshes"]:
            if rec["tissue"] in ("muscle", "bone", "cartilage") and not rec["name"].startswith("mirror") and not rec["sourceName"].startswith("Right "):
                pos, idx = raw_mesh(variant, rec["name"])
                records.append({**rec, "verts": from_view(pos), "faces": idx.reshape(-1, 3)})
        skin = raw_mesh(variant, SKIN_TRUNK)
        self.courses = Courses(records, Surface(from_view(skin[0]), skin[1].reshape(-1, 3)[:, ::-1]), parts, laid=True)
        self.courses.threads = 1  # every pose has its own process
        self.moved = None

    def __call__(self, course: np.ndarray, posed: dict[str, np.ndarray], again: bool = False) -> np.ndarray:
        """`course` in mm and the vertices of the muscles and bones, in the frame of the app. `again`: they are where they were
        in the last call, and the course is already near its place."""
        at = from_view(course * MM)
        if again:
            return to_view(at + self.courses.settle(at, np.zeros_like(at))[0]) / MM
        self.moved, _ = self.courses.clear(at, {name: from_view(v) for name, v in posed.items()}, self.moved)
        return to_view(at + self.moved) / MM


def doubt_of(pos: np.ndarray, w: np.ndarray, mats: list[np.ndarray]) -> np.ndarray:
    """How far apart (mm) the bones that share each point would take it."""
    each = np.stack([pos @ m[:3, :3].T + m[:3, 3] for m in mats], 1)
    middle = (w[..., None] * each).sum(1, keepdims=True)
    return np.sqrt((w * ((each - middle) ** 2).sum(2)).sum(1)) / MM


def pose_meshes(pose: dict, frames: list, weights: dict[str, np.ndarray]) -> tuple[dict[str, np.ndarray], dict[str, float], str]:
    """Displacement (mm) of every vertex of the meshes that move, [keyframes, vertices, 3], the stretch of the muscles in
    the pose and a line for the log."""
    variant = "desktop"
    moving = {}
    for rec in MANIFEST["meshes"]:
        w = weights[rec["name"]]
        sel = np.nonzero(w[:, T] < 1 - 1e-4)[0]
        if len(sel):  # the spread corrections can reach the parts of a follower that stay with the thorax
            moving[rec["name"]] = np.arange(len(w)) if rec["tissue"] in FOLLOWER_TISSUES else sel
    colliders = BoneColliders(variant)
    corrections = MuscleCorrections(variant, follower_names())
    spread, settle = CorrectionSpread(variant, colliders), Settle(variant, colliders)
    rig = SkinRig(variant, weights)
    pushed = slid = 0
    tucked: dict[str, float] = {}
    stretches: dict[str, float] = {}
    out: dict[str, list[np.ndarray]] = {}
    # muscles first: their corrections after skinning are carried over to the vessels, nerves and fasciae
    # (bones, then the deep muscles, then those that cover them)
    rank = {**{source: 1 for source in MUSCLES}, **{source: 2 + k for k, source in enumerate(COVERS)}}
    order = sorted(moving, key=lambda n: 0 if BY_NAME[n]["tissue"] in ("bone", "cartilage") else rank.get(BY_NAME[n]["sourceName"], 99))
    first_follower = next(n for n in order if BY_NAME[n]["tissue"] in FOLLOWER_TISSUES)
    tubes = [n for n in order if BY_NAME[n]["tissue"] in TUBE_TISSUES]
    every = {rec["name"]: rec["tissue"] for rec in MANIFEST["meshes"] if rec["tissue"] in TUBE_TISSUES}
    in_mm = lambda names: {n: (raw_mesh(variant, n)[0] / MM, raw_mesh(variant, n)[1]) for n in names}
    called = lambda n: BY_NAME[n]["sourceName"]
    network = TubeNetwork(in_mm(tubes), every, in_mm(set(every) - set(tubes)), lambda a, b: strangers(called(a), called(b)))
    sides = SidesKept(variant, network)
    for k, mats in enumerate(frames):
        qr, qd = dual_quaternions(mats)
        sheets = pose_sheets(weights, qr, qd)
        under, corrected = {}, {}
        for name in order:
            sel, w, rec = moving[name], weights[name], BY_NAME[name]
            if name == first_follower:
                sink_under_sheets(settle, under, corrected)
                for muscle, delta in corrected.items():
                    corrections.record(muscle, under[muscle] - delta, under[muscle])
            pos, idx = raw_mesh(variant, name)
            posed, posed_n = dqs(pos, vertex_normals(pos, idx), w, qr, qd)
            skinned = posed
            source = rec["sourceName"]
            if rec["tissue"] in FOLLOWER_TISSUES:
                posed = corrections.apply(name, posed)
            if source in MUSCLES:
                origins, insertion = MUSCLES[source]
                fibres = fibre_fields((variant, name), pos, idx, w[:, insertion]) if source in CHORD_MUSCLES and source not in sheets else None
                if fibres is not None:
                    posed = chord_correct(pos, posed, w, qr, fibres, CHORD_MUSCLES[source], origins, (insertion,))
                    posed_n = vertex_normals(posed, idx)
                elif source in sheets:
                    posed, posed_n = sheets[source], vertex_normals(sheets[source], idx)
                if source not in STRETCH_UNRELIABLE:
                    posed, stretch = muscle_volume(pos, idx, posed, posed_n, w, origins, insertion)
                    if k == KEYFRAMES - 1:
                        stretches[source] = round(float(stretch), 3)
            if rec["tissue"] in FOLLOWER_TISSUES:
                posed, n_slid, n_pushed = spread(name, pos, idx, w, posed, sel, mats)
                slid += n_slid
                pushed += n_pushed
            elif source in MUSCLES:
                posed, n_slid, n_pushed = settle(name, pos, idx, w, posed, sel, mats, under)
                slid += n_slid
                pushed += n_pushed
            elif rec["tissue"] not in ("bone", "cartilage"):
                posed, n_slid = thorax_layering(clearance_kept((variant, name), pos, w, mats), posed, sel)
                slid += n_slid
                posed, n_pushed = colliders.push_out(name, pos, posed, sel, mats)
                pushed += n_pushed
            if source in MUSCLES:
                posed = pos + _passengers[source].carry(posed - pos)
            if source in _slips:
                slip = _slips[source]
                posed[slip.rows] = skinned[slip.rows] + slip.take(corrected[BY_SOURCE[CARRIED[source]]["name"]])
            corrections.record(name, skinned, posed)
            under[name] = posed
            if source in MUSCLES:
                corrected[name] = posed - skinned
        # vessels and nerves glide along their course instead of stretching where it bends, and stay out of the muscles and bones
        solid = {n: v for n, v in under.items() if BY_NAME[n]["tissue"] in ("muscle", "bone", "cartilage")}
        doubt = {n: doubt_of(raw_mesh(variant, n)[0], weights[n], mats) for n in tubes if BUNDLE.search(BY_NAME[n]["sourceName"])}
        artery = [n for n in doubt if ARTERY.search(BY_NAME[n]["sourceName"])]
        glided = network.relax({n: under[n] / MM for n in tubes}, doubt, artery, lambda course, again: sides(course, solid, again))[0]
        cleared = {n: spread(n, *raw_mesh(variant, n), weights[n], v * MM, moving[n], mats, over_thorax=False)[0] / MM for n, v in glided.items()}
        under.update({n: v * MM for n, v in network.joined(glided, cleared).items()})
        # the skin goes with them and is lifted over them; what it cannot give way to goes back under it, first the muscles
        # and then, carried by their corrections, the vessels, nerves and fasciae
        skin = rig.pose(qr, qd, under, corrected)
        soft = [n for n in order if BY_NAME[n]["tissue"] not in ("bone", "cartilage")]
        for group in ([n for n in soft if BY_NAME[n]["tissue"] not in FOLLOWER_TISSUES], [n for n in soft if BY_NAME[n]["tissue"] in FOLLOWER_TISSUES]):
            before = {name: under[name] for name in group}
            after = rig.tuck({name: corrections.apply(name, p) if BY_NAME[name]["tissue"] in FOLLOWER_TISSUES else p for name, p in before.items()}, skin)
            for name in group:
                if BY_NAME[name]["sourceName"] in MUSCLES:
                    rest = raw_mesh(variant, name)[0]
                    after[name] = rest + _passengers[BY_NAME[name]["sourceName"]].carry(after[name] - rest)
                corrections.record(name, before[name], after[name])
                most = float(np.linalg.norm(after[name] - before[name], axis=1).max() / MM)
                if most > 1:
                    tucked[BY_NAME[name]["sourceName"]] = max(tucked.get(BY_NAME[name]["sourceName"], 0.0), round(most, 1))
            if tubes[0] in after:
                after.update({n: v * MM for n, v in network.joined({n: before[n] / MM for n in tubes}, {n: after[n] / MM for n in tubes}).items()})
            under.update(after)
        skin = rig.give({name: under[name] for name in soft}, skin)
        for name, posed in {**under, **rig.parts(skin)}.items():
            out.setdefault(name, []).append((posed - raw_mesh(variant, name)[0]) / MM)
    log = f"{pose['id']}: thoracic sliding {slid}, bone push-outs {pushed}; put back under the skin (mm): {dict(sorted(tucked.items(), key=lambda x: -x[1]))}"
    return {name: np.stack(d).astype(np.float32) for name, d in out.items()}, stretches, log


def write_variant(variant: str, moves: dict[str, dict[str, np.ndarray]]) -> dict:
    """Writes the displacements (mm) of one variant, `moves[pose][mesh]`, for the vertices that move in some keyframe."""
    names = list(next(iter(moves.values())))
    index_chunks, table, kept, cursor = [], [], {}, 0
    for name in names:
        amount = np.max([np.abs(moves[pose][name]).max(axis=(0, 2)) for pose in moves], axis=0)
        if amount.max() > 32767 * STEP_MM:
            raise SystemExit(f"{name} moves {amount.max():.0f} mm: more than STEP_MM can store")
        keep = np.nonzero(amount >= MOVES_MM)[0]
        if not len(keep):
            continue
        kept[name] = keep
        index_chunks.append(keep.astype(np.uint32))
        table.append({"name": name, "offset": cursor, "count": len(keep)})
        cursor += len(keep)
    np.concatenate(index_chunks).tofile(OUT_DIR / f"{variant}-index.bin")
    print(f"[{variant}] {len(table)} meshes, {cursor} moving vertices")
    files = {}
    for pose, meshes in moves.items():
        deltas = np.concatenate([np.round(meshes[entry["name"]][:, kept[entry["name"]]] / STEP_MM) for entry in table], axis=1).astype(np.int16)
        path = OUT_DIR / f"{variant}-{pose}.bin"
        deltas.tofile(path)
        files[pose] = {"file": f"models/hybrid/poses/{path.name}", "bytes": path.stat().st_size}
        print(f"  {variant} {pose}: {path.stat().st_size / 1e6:.2f} MB")
    return {"index": f"models/hybrid/poses/{variant}-index.bin", "meshes": table, "vertices": cursor, "poses": files}


def _frame(job: tuple[dict, float]) -> tuple[list[np.ndarray], dict]:
    pose, f = job
    return bone_transforms(pose, f, joints()), SOLVED[(pose["id"], round(f, 4))]


def pose_frames(j: dict) -> dict[str, list[list[np.ndarray]]]:
    """Transforms of the four bones in every key frame of every pose (each one solved in its own process)."""
    jobs = [(pose, (k + 1) / KEYFRAMES) for pose in POSES for k in range(KEYFRAMES)]
    with ProcessPoolExecutor(4, mp_context=get_context("fork")) as pool:
        done = list(pool.map(_frame, jobs))
    for (pose, f), (_, solved) in zip(jobs, done):
        SOLVED[(pose["id"], round(f, 4))] = solved
    return {pose["id"]: [done[p * KEYFRAMES + k][0] for k in range(KEYFRAMES)] for p, pose in enumerate(POSES)}


def main() -> None:
    j = joints()
    print(f"GH centre {np.round(j['gh'], 4)} (head radius {j['ghRadiusMm']:.1f} mm)")
    frames = pose_frames(j)
    for pose in POSES:
        print(f"{pose['id']}: humeral elevation {elevation_of(frames[pose['id']][-1][H], j):.1f} deg")
        for part, values in SOLVED[(pose["id"], 1.0)].items():
            print(f"  {part}: " + ", ".join(f"{k} {v:.1f}" for k, v in values.items()))

    print("skinning weights …")
    weights, report = compute_weights()
    for source, info in report.items():
        print(f"  {source}: {info}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(len(POSES), mp_context=get_context("fork")) as pool:
        done = list(pool.map(pose_meshes, POSES, [frames[pose["id"]] for pose in POSES], [weights] * len(POSES)))
    for _, _, log in done:
        print(f"  {log}")
    moves = {"desktop": {pose["id"]: meshes for pose, (meshes, _, _) in zip(POSES, done)}}
    moves["mobile"] = {pose: {name: carry_over(name, d) for name, d in meshes.items()} for pose, meshes in moves["desktop"].items()}
    meta_variants = {variant: write_variant(variant, moves[variant]) for variant in VARIANTS}
    stretch_report = {pose["id"]: stretches for pose, (_, stretches, _) in zip(POSES, done)}

    overlays = overlay_offsets(meta_variants["desktop"])

    data = {
        "version": 1,
        "keyframes": KEYFRAMES,
        "stepMm": STEP_MM,
        "bones": BONES,
        "joints": {k: [round(float(c), 5) for c in v] for k, v in j.items() if isinstance(v, np.ndarray)},
        "ghRadiusMm": round(j["ghRadiusMm"], 1),
        "poses": [
            {**{k: v for k, v in pose.items()}, **{part: {k: round(float(v), 1) for k, v in values.items()} for part, values in SOLVED[(pose["id"], 1.0)].items()},
             "frames": [[np.round(m, 6).tolist() for m in mats] for mats in frames[pose["id"]]],
             "humeralElevation": round(elevation_of(frames[pose["id"]][-1][H], j), 1), "muscleStretch": stretch_report.get(pose["id"], {})}
            for pose in POSES
        ],
        "variants": meta_variants,
        **overlays,
    }
    OUT_JSON.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"wrote {OUT_JSON.relative_to(ROOT)} ({OUT_JSON.stat().st_size / 1e3:.0f} kB)")


def overlay_offsets(desktop: dict) -> dict:
    """Displacement of the overlays that lie on muscles: fibre polylines and hila (anatomy layers).

    Read back from the desktop pose deltas, so the overlays follow the muscles as finally deformed (chords,
    volume, sliding), not merely skinned: each point takes the mean displacement of its 4 nearest muscle
    vertices. Fibres: int16 deltas (STEP_MM) per pose, final keyframe; hila: offsets in the JSON.
    """
    index = np.fromfile(OUT_DIR / "desktop-index.bin", np.uint32)
    table = {m["name"]: m for m in desktop["meshes"]}
    names = [BY_SOURCE[source]["name"] for source in MUSCLES]
    rest = [raw_mesh("desktop", name)[0] for name in names]
    tree = cKDTree(np.vstack(rest))
    layer_bin = (ROOT / "public" / LAYERS["bin"]).read_bytes()
    q = LAYERS["quantization"]
    lay = LAYERS["layout"]["positions"]
    qpos = np.frombuffer(layer_bin, np.uint16, lay["length"], lay["byteOffset"]).reshape(-1, 3)
    first = min(f["positions"][0] for f in LAYERS["fibres"])
    last = max(f["positions"][0] + f["positions"][1] for f in LAYERS["fibres"])
    fibre_points = (qpos * np.array(q["step"]) + np.array(q["min"]))[first:last]
    hila = [item for item in LAYERS["landmarks"] if item["category"] == "hilo"]
    _, near_fibre = tree.query(fibre_points, k=4)
    _, near_hila = tree.query(np.array([item["point"] for item in hila]), k=4)
    files, hila_offsets = {}, {}
    for pose in POSES:
        final = np.fromfile(OUT_DIR / f"desktop-{pose['id']}.bin", np.int16).reshape(KEYFRAMES, desktop["vertices"], 3)[-1]
        disp = np.zeros((sum(len(r) for r in rest), 3))
        start = 0
        for name, r in zip(names, rest):
            if name in table:
                m = table[name]
                disp[start + index[m["offset"]: m["offset"] + m["count"]]] = final[m["offset"]: m["offset"] + m["count"]] * STEP_MM * MM
            start += len(r)
        fibre = np.clip(np.round(disp[near_fibre].mean(1) / (STEP_MM * MM)), -32767, 32767).astype(np.int16)
        path = OUT_DIR / f"fibres-{pose['id']}.bin"
        fibre.tofile(path)
        files[pose["id"]] = f"models/hybrid/poses/{path.name}"
        hila_offsets[pose["id"]] = {item["id"]: [round(float(v), 5) for v in d] for item, d in zip(hila, disp[near_hila].mean(1))}
    stale = OUT_DIR / "fibre-weights.bin"
    if stale.exists():
        stale.unlink()
    return {"fibres": {"first": int(first), "count": int(last - first), "poses": files}, "hilaOffsets": hila_offsets}


def refresh_overlays() -> None:
    """--overlays: recompute only the overlay offsets from the pose files already written."""
    data = json.loads(OUT_JSON.read_text())
    data.pop("fibreWeights", None)
    data.pop("landmarkWeights", None)
    data.update(overlay_offsets(data["variants"]["desktop"]))
    OUT_JSON.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"wrote {OUT_JSON.relative_to(ROOT)} ({OUT_JSON.stat().st_size / 1e3:.0f} kB) and fibre offsets")


if __name__ == "__main__":
    refresh_overlays() if "--overlays" in sys.argv else main()
