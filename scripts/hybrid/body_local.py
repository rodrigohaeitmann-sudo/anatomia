"""Local corrections of the fitted anatomy (docs/plano-revisao-modelos.md, 2.5) and its clearance under the skin.

Each one is a smooth displacement of space with a short reach, applied to the structures it concerns; all work on the
records of build_hybrid_model.MESHES (source frame: mm, +x left, -y anterior, +z cranial).

* `aorta_on_its_side`: the app shows the mirror image of the source, so what is not the same on both sides of a body has to
  change sides. That is the intercostal vessels beside the spine: the arteries of the right side cross it to the aorta.
* `internal_thoracic`: the source has the internal thoracic artery behind the edge of the sternum. Cadaver and CT studies
  put it 10 mm lateral to the edge in the first space and 19 mm in the sixth, and its continuation, the superior
  epigastric artery, about 4 cm from the midline (ITA_LINE). Artery, veins, parasternal nodes and the anterior ends of
  the intercostal nerves move together along the inner face of the wall. Only what lies at the front wall: the same
  intercostals reach back to the spine, where they stay (ITA_DEEP_MM).
* `companion_veins`: three veins of the flaps follow their arteries. The source draws its "superior epigastric vein" on
  the superficial one, has no trunk of the internal thoracic vein (its tributaries end 5 mm medial to the artery) and
  leads the thoracodorsal vein over the serratus, 40 mm from the muscle it drains.
* `thoracodorsal_hilum`: the end of the thoracodorsal artery reaches the deep face of the latissimus.
* `pectoral_origin`: the sternocostal head runs inside the sternum in the source; it is brought to its anterior surface.
* `latissimus_crest`: the lower border of the latissimus reaches the posterior third of the iliac crest.
* `serratus_posterior`: once in the donor's back, the inferior serratus posterior came out through the latissimus that
  covers it, by up to 8 mm. It goes back between that muscle and the ribs.
* `long_thoracic`: the source has the long thoracic nerve 25 to 45 mm in front of the mid-axillary line, before the
  lateral thoracic vessels. It runs in that line or behind it, on the serratus, and that is where it goes.
* `coracobrachialis`: the source draws the median nerve and the axillary and brachial arteries through this muscle. Its
  belly goes lateral, against the short head of the biceps, and the bundle comes out on its medial side.
* `musculocutaneous`: the nerve pierces the coracobrachialis NERVE_ENTRY_MM from the coracoid and goes on deep to the
  biceps; in the source it runs in front of the first and inside the second.
* `lymph_nodes`: the axillary groups of the source do not lie where their names say (its "apical", "central" and
  "lateral" nodes are together on the posterior wall, its "posterior" ones on the axillary vein beside the humerus), and
  its nodes are spheres 2.4 mm wide. They are laid again along the vessels each group follows.
* `to_the_tendon` (body_fasciae.py): the pectoral fascia goes on over the muscle up to its tendon.
* `clear_skin`: nothing deep lies closer to the skin than MIN_DEPTH.

No correction may pull a vessel or a nerve apart: an edge that grows by more than STRETCH_MM stops the build.
"""
from __future__ import annotations

import numpy as np
import trimesh
from scipy.interpolate import CubicSpline
from scipy.ndimage import distance_transform_edt, gaussian_filter, gaussian_filter1d, map_coordinates, maximum_filter, maximum_filter1d
from scipy.sparse import coo_matrix, diags
from scipy.sparse.csgraph import dijkstra
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

from body_courses import Obstacle, clear_courses
from body_fasciae import to_the_tendon
from meshio_utils import sample_surface, weld
from pose_tubes import Skeleton
from surface import Inside, Surface, slice_segments

STERNUM = {"Manubrium", "Body of sternum", "Xiphoid process"}
INTERCOSTAL_SETS = [("bp43_FJ1975", "bp43_FJ1961"), ("bp43_FJ1985", "bp43_FJ1994")]  # arteries and veins, left and right
AORTA_NOTE = "Conjuntos dos dois lados trocados, cada um em espelho: o modelo mostra a fonte espelhada, e quem cruza a coluna, vindo da aorta, são as artérias do lado direito."
# height -> distance from the midline of the internal thoracic artery and, below the xiphoid, of the superior epigastric
ITA_LINE = {
    1345: 33.0, 1325: 31.0, 1305: 30.5, 1290: 30.0, 1262: 30.0, 1240: 32.5, 1212: 36.0, 1190: 37.0, 1172: 36.5, 1150: 39.0,
    1100: 41.0, 1050: 38.0, 1020: 33.0, 1000: 31.0,
}
ITA_REACH = 78.0  # the shift fades out laterally at this distance from the midline
ITA_DEEP_MM = (40.0, 80.0)  # and with the depth behind the front wall: the intercostals reach back to the spine, and stay there
ITA_STRUCTURES = {"internal-thoracic-vessels", "intercostal-vessels", "intercostal-nerves"}
ITA_NAMES = {"Left parasternal nodes", "Right superior epigastric artery"}
NERVE_ENTRY_MM = 56.0  # musculocutaneous nerve: mean distance from the coracoid to the coracobrachialis (31 to 82 in 93 cadavers)
LTN_BEHIND_MM = 6.0  # long thoracic nerve: behind the most lateral point of the ribs
# its way from the roots to there: behind the cords of the plexus, over the first digitation of the serratus
LTN_BEHIND_PLEXUS = [(43, -66, 1362), (50, -63, 1359.5), (60, -62, 1358), (70, -62, 1356.5), (80, -62, 1353.5), (87.5, -63, 1347), (92, -65, 1340), (96, -67, 1334),
                     (101.5, -69.5, 1328), (107.5, -72, 1322), (111, -74.5, 1316)]
# intercostobrachial nerve: out of the second space 34 mm lateral to the mid-clavicular line, 25 to 30 mm below the
# axillary vein, 5 mm under the medial skin of the arm; a twig to the floor of the axilla and one to the back of the arm
ICB_PATH = [(91, -87, 1311), (95, -92, 1307), (102, -95, 1302.5), (112, -91, 1290), (125, -86, 1272), (138, -83, 1250), (150, -84, 1222), (160, -83, 1196), (167, -82, 1170),
            (172, -83, 1150), (178, -84, 1135), (184.5, -83, 1120), (191, -82, 1105), (199, -81, 1090), (207.5, -80, 1075), (217.5, -80, 1060)]
ICB_TWIGS = [[(146, -83.5, 1232), (153, -78, 1212), (157, -70, 1192), (160, -62, 1174)], [(176, -83.5, 1140), (182, -78, 1123), (189, -73, 1107), (198, -69, 1092)]]
# Axillary nodes (StatPearls NBK559188; Radiopaedia, axillary lymph nodes): anterior, along the lateral thoracic vessels
# at the border of the pectoralis minor; posterior, along the subscapular and thoracodorsal vessels; lateral, behind and
# medial to the axillary vein beside the humerus; central, in the fat behind the pectoralis minor; apical, along the vein
# medial to that muscle, up to the first rib. 20 to 30 nodes in all; 6-7 posterior, 3-4 central and 4-5 apical (Kenhub).
# Their sizes (semi-axes, mm) are drawn.
NODES = {"anterior": 5, "posterior": 6, "lateral": 5, "central": 4, "apical": 5}
NODE_MM = (4.6, 2.9, 2.3)
SMALL_NODE_MM = {"Left interpectoral nodes": (3.0, 2.1, 1.6), "Left parasternal nodes": (2.6, 1.8, 1.5)}
NODE_GAP = 0.7  # between a node and what is round it
LEVEL_MM = 1.5  # of every node from the border of the pectoralis minor that tells its level
INTERPECTORAL_MM = 3.4  # between the two pectorales: a nerve and an artery run there
ORIGIN_MM = 0.6  # of the deltoid and the pectoralis major over the clavicle, at their origin
RIBS = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
CAGE_AXIS = np.array([0.0, -95.0])  # x, y of the upright axis of the thoracic cage
UNDER_RIB_MM = (0.5, -3.4)  # of an intercostal nerve from the lower inner border of its rib: outwards, up
EASE_MM = 70.0  # past the end of the bone, back to the course it has
INTERCOSTAL_RADIUS_MM = 0.9
UNDER_COVER_MM = (1.0, 0.4)  # a covered muscle: least depth under the outer face of its cover, and wanted under the deep one
# clearance under the skin by tissue (mm)
MIN_DEPTH = {"bone": 4.0, "cartilage": 4.0, "muscle": 3.0}
MIN_DEPTH_OTHER = 2.5
CLEAR_REACH = 9.0
STRETCH_MM = 12.0  # the most an edge of a vessel or a nerve may grow in all the corrections together


def smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


class Relief:
    """Height map of a surface seen from the front: y as a function of (|x|, z), filled and smoothed."""

    STEP = 2.0

    def __init__(self, points: np.ndarray, x: tuple[float, float], z: tuple[float, float], front: bool, sigma: float):
        self.x0, self.z0 = x[0], z[0]
        shape = (int((x[1] - x[0]) / self.STEP) + 1, int((z[1] - z[0]) / self.STEP) + 1)
        i = np.round((np.abs(points[:, 0]) - x[0]) / self.STEP).astype(int)
        j = np.round((points[:, 2] - z[0]) / self.STEP).astype(int)
        ok = (i >= 0) & (i < shape[0]) & (j >= 0) & (j < shape[1])
        grid = np.full(shape, np.inf if front else -np.inf)
        (np.minimum if front else np.maximum).at(grid, (i[ok], j[ok]), points[ok, 1])
        self.known = np.isfinite(grid)
        if sigma > 0:
            nearest = distance_transform_edt(~self.known, return_distances=False, return_indices=True)
            grid = gaussian_filter(grid[tuple(nearest)], sigma / self.STEP, mode="nearest")
        self.grid = grid

    def __call__(self, x: np.ndarray, z: np.ndarray, grid: np.ndarray | None = None, order: int = 1) -> np.ndarray:
        at = np.stack([(np.abs(x) - self.x0) / self.STEP, (z - self.z0) / self.STEP])
        return map_coordinates(self.grid if grid is None else grid, at, order=order, mode="nearest")


def by_name(meshes: list[dict]) -> dict[str, dict]:
    first: dict[str, dict] = {}
    for m in meshes:
        first.setdefault(m["sourceName"], m)
    return first


def by_height(v: np.ndarray, levels: np.ndarray, half: float = 2.0) -> np.ndarray:
    """Centre of a vessel that runs mostly vertically, at each height."""
    return np.array([v[np.abs(v[:, 2] - z) < half].mean(0) * [1, 1, 0] + [0, 0, z] for z in levels])


def centreline(v: np.ndarray, levels: np.ndarray) -> np.ndarray:
    """`by_height` for a mesh whose rings may lie further apart than the levels: the gaps are interpolated."""
    rows = [(z, *v[k, :2].mean(0)) for z in levels if (k := np.abs(v[:, 2] - z) < 2.0).any()]
    z, x, y = np.array(rows).T
    return np.stack([np.interp(levels, z, x), np.interp(levels, z, y), levels], 1)


def tube(path: np.ndarray, radii: np.ndarray, sides: int = 12, spacing: float = 2.5) -> tuple[np.ndarray, np.ndarray]:
    """Closed tube around a smooth curve through `path`; the radii go with its points."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    t = np.linspace(0, s[-1], max(4, int(s[-1] / spacing)))
    curve = CubicSpline(s, path)
    c, tangent = curve(t), curve(t, 1)
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    r = np.interp(t, s, radii)
    side = np.cross(tangent[0], [1.0, 0.0, 0.0] if abs(tangent[0][0]) < 0.8 else [0.0, 1.0, 0.0])
    rings = []
    angle = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    for centre, along, radius in zip(c, tangent, r):
        side = side - (side @ along) * along  # carried along the curve without twist
        side /= np.linalg.norm(side)
        rings.append(centre + radius * (np.cos(angle)[:, None] * side + np.sin(angle)[:, None] * np.cross(along, side)))
    v = np.vstack([*rings, c[:1] - 0.4 * r[0] * tangent[:1], c[-1:] + 0.4 * r[-1] * tangent[-1:]])
    n, k, j = len(c), np.arange(sides), (np.arange(sides) + 1) % sides
    f = [np.vstack([np.stack([i * sides + k, i * sides + j, (i + 1) * sides + k], 1), np.stack([i * sides + j, (i + 1) * sides + j, (i + 1) * sides + k], 1)]) for i in range(n - 1)]
    f.append(np.stack([j, k, np.full(sides, n * sides)], 1))
    f.append(np.stack([(n - 1) * sides + k, (n - 1) * sides + j, np.full(sides, n * sides + 1)], 1))
    return v, np.vstack(f)


# --------------------------------------------------------------------------------------------------
def companion_veins(meshes: list[dict], report: dict) -> None:
    """Internal thoracic vein and, below it, the superior epigastric veins, medial to their arteries down to the top of
    the inferior epigastric vein; after `internal_thoracic` has placed the arteries."""
    named = by_name(meshes)
    note = "Trajeto refeito ao longo da artéria que ela acompanha (a fonte não traz esta veia no lugar certo)."
    trunk, epigastric = named["Trunk of left internal thoracic artery"]["verts"], named["Left superior epigastric artery"]["verts"]
    subclavian, lower = named["Left subclavian vein"]["verts"], named["Left inferior epigastric vein"]["verts"]
    end = subclavian[np.abs(subclavian[:, 0] - 31) < 3].mean(0)
    chest = by_height(trunk, np.arange(1328.0, 1179.0, -8.0)) + [-5.2, 0, 0]
    v, f = tube(np.vstack([end, chest, chest[-1] + [-0.2, -2.0, -8.0]]), np.r_[1.9, np.linspace(1.8, 1.5, len(chest)), 1.4])
    meshes.append({**{k: named["Left musculophrenic vein"][k] for k in ("structure", "tissue", "source", "license")}, "id": "derived_internal_thoracic_vein",
                   "sourceName": "Left internal thoracic vein", "verts": v, "faces": f, "derived": note})
    belly = by_height(epigastric, np.arange(1170.0, 1045.0, -9.0)) + [-4.6, -0.3, 0]
    top = lower[lower[:, 2] > lower[:, 2].max() - 2.5].mean(0)
    v, f = tube(np.vstack([chest[-1] + [-0.2, -2.0, -8.0], belly, top]), np.r_[1.4, np.linspace(1.35, 1.1, len(belly)), 0.9])
    for side, name in ((1.0, "Left superior epigastric vein"), (-1.0, "Right superior epigastric vein")):
        named[name].update(verts=v * [side, 1, 1], faces=f if side > 0 else f[:, ::-1], derived=note)
    report["companionVeins"] = {"internalThoracicMm": round(float(np.linalg.norm(np.diff(chest, axis=0), axis=1).sum())), "medialToArteryMm": 5.2}


def thoracodorsal_hilum(meshes: list[dict], report: dict) -> None:
    named = by_name(meshes)
    artery, vein = named["Left thoracodorsal artery"], named["Left thoracodorsal vein"]
    muscle = Surface(named["Left latissimus dorsi"]["verts"], named["Left latissimus dorsi"]["faces"])
    v = artery["verts"]
    low = v[:, 2].min()
    end = v[v[:, 2] < low + 5].mean(0)
    point, depth, _ = muscle.query(end)
    move = (point[0] - end) * (1 - 1.3 / abs(depth[0]))
    artery["verts"] = v + smoothstep((low + 45 - v[:, 2]) / 45)[:, None] * move
    # the vein: from its confluence, over 30 mm, to a course beside the artery on the deep face of the muscle
    w = vein["verts"]
    levels = np.arange(w[:, 2].min() + 2, w[:, 2].max() - 1, 4.0)
    own = by_height(w, levels)
    beside = by_height(artery["verts"], np.clip(levels, low + 2, artery["verts"][:, 2].max() - 2))
    normal = gaussian_filter(muscle.query(beside)[2], [2.0, 0], mode="nearest")
    aside = np.cross([0.0, 0.0, 1.0], normal)
    aside *= np.sign(-aside[:, 1:2]) / np.linalg.norm(aside, axis=1, keepdims=True)
    shift = (beside + 3.8 * aside - own) * smoothstep((w[:, 2].max() - 6 - levels) / 30)[:, None] * [1, 1, 0]
    vein["verts"] = w + np.stack([np.interp(w[:, 2], levels, shift[:, k]) for k in range(3)], 1)
    vein["derived"] = "Trajeto distal refeito ao lado da artéria toracodorsal (na fonte ela desce sobre o serrátil, longe do grande dorsal)."
    report["thoracodorsal"] = {"arteryEndMm": round(float(np.linalg.norm(move)), 1), "veinMm": round(float(np.linalg.norm(shift, axis=1).max()), 1)}


def aorta_on_its_side(meshes: list[dict], report: dict) -> None:
    """The sets of intercostal vessels of both sides change places, each as its own mirror image. Lateral to the spine they
    are the same (median 0.4 mm apart); beside it only those of one side cross the midline."""
    flip = np.array([-1.0, 1.0, 1.0])
    named = {m["id"]: m for m in meshes}
    for pair in INTERCOSTAL_SETS:
        a, b = (named[k] for k in pair)
        (va, fa), (vb, fb) = (a["verts"], a["faces"]), (b["verts"], b["faces"])
        a["verts"], a["faces"], b["verts"], b["faces"] = vb * flip, fb[:, ::-1], va * flip, fa[:, ::-1]
        a["sourceId"], b["sourceId"] = b["sourceId"], a["sourceId"]
        a["derived"] = b["derived"] = AORTA_NOTE
    report["aortaOnItsSide"] = {"swapped": [k for pair in INTERCOSTAL_SETS for k in pair]}


def internal_thoracic(meshes: list[dict], report: dict) -> None:
    named = by_name(meshes)
    wall = [m for m in meshes if m["sourceName"] in STERNUM or "costal cartilage" in m["sourceName"] or m["sourceName"] in ("Internal intercostal muscle", "Innermost intercostal muscle") or m["sourceName"].endswith(" rib")]
    front = np.vstack([sample_surface(m["verts"], m["faces"], 40000) for m in wall])
    belly = named["Left rectus abdominis"]
    front = np.vstack([front[front[:, 1] < -75], sample_surface(belly["verts"], belly["faces"], 60000)])
    # the inner face: the most posterior point of the layers that lie within 40 mm of the front of the wall
    outer = Relief(front, (0, 100), (990, 1350), True, 6.0)
    inner = Relief(front[front[:, 1] < outer(front[:, 0], front[:, 2]) + 40], (0, 100), (990, 1350), False, 5.0)

    artery = np.vstack([named["Trunk of left internal thoracic artery"]["verts"], named["Left superior epigastric artery"]["verts"]])
    levels = np.arange(1006.0, 1346.0, 6.0)
    axis = np.array([artery[np.abs(artery[:, 2] - z) < 6, 0].mean() for z in levels])
    axis = gaussian_filter(axis, 1.5, mode="nearest")
    heights = np.array(sorted(ITA_LINE), float)
    shift = np.interp(levels, heights, [ITA_LINE[int(z)] for z in heights]) - axis

    def move(v: np.ndarray, nerve: bool) -> np.ndarray:
        x, z = np.abs(v[:, 0]), v[:, 2]
        full = np.interp(z, levels, shift, left=0.0) * smoothstep((1352 - z) / 25)
        at = np.interp(z, levels, axis)
        gain = 1 - smoothstep((x - at) / (ITA_REACH - at))
        gain = gain * (1 - smoothstep((v[:, 1] - inner(x, z) - ITA_DEEP_MM[0]) / (ITA_DEEP_MM[1] - ITA_DEEP_MM[0])))
        if nerve:  # the lower nerves end in the sheath of the rectus: they stay
            gain = gain * smoothstep((z - 1100) / 50)
        new = x + full * gain
        out = v.copy()
        out[:, 0] = np.sign(v[:, 0]) * new
        moved = np.abs(new - x) > 0.01
        out[moved, 1] += (inner(new, z) - inner(x, z))[moved]
        return out

    for m in meshes:
        if (m["structure"] in ITA_STRUCTURES or m["sourceName"] in ITA_NAMES) and "umbar" not in m["sourceName"]:
            m["verts"] = move(m["verts"], m["tissue"] == "nerve")

    companion_veins(meshes, report)
    named = by_name(meshes)
    # what the shift left inside a cartilage or the sternum goes behind it
    solid = Relief(np.vstack([sample_surface(m["verts"], m["faces"], 60000) for m in wall if m["tissue"] in ("bone", "cartilage") and not m["sourceName"].endswith(" rib")]), (0, 100), (990, 1350), False, 0.0)
    pushed = 0.0
    for name in ("Trunk of left internal thoracic artery", "Left internal thoracic vein", "Left musculophrenic artery", "Left musculophrenic vein", "Left parasternal nodes"):
        m = named[name]
        v = m["verts"]
        back = solid(v[:, 0], v[:, 2], np.where(solid.known, solid.grid, -1e3), order=0)
        near = (back > -900) & (v[:, 1] < back + 1.0) & (v[:, 1] > back - 14)
        need = np.where(near, back + 1.0 - v[:, 1], 0.0)
        need = spread(v, need, 7.0, 6.0)
        m["verts"] = v + np.stack([0 * need, need, 0 * need], 1)
        pushed = max(pushed, float(need.max()))
    report["internalThoracic"] = {"shiftMm": [round(float(shift.min()), 1), round(float(shift.max()), 1)], "behindCartilageMm": round(pushed, 1)}


def pectoral_origin(meshes: list[dict], report: dict) -> None:
    """Both pectorales (and the fascia over the left one) forward, out of the sternum and the costal cartilages."""
    rib_cage = np.vstack([sample_surface(m["verts"], m["faces"], 60000) for m in meshes if m["sourceName"] in STERNUM or "costal cartilage" in m["sourceName"]])
    window = (0, 110), (1090, 1330)
    bone = Relief(rib_cage[rib_cage[:, 1] < -110], *window, True, 0.0)
    heads = [m for m in meshes if "pectoralis major" in m["sourceName"]]
    deep = Relief(np.vstack([sample_surface(m["verts"], m["faces"], 60000) for m in heads]), *window, False, 0.0)
    both = bone.known & deep.known
    need = np.where(both, np.where(both, deep.grid, 0) - np.where(both, bone.grid, 0) + 0.6, 0.0)
    need = np.clip(np.where(need < 14, need, 0), 0, None)  # beyond that the muscle is behind the wall of another level
    field = gaussian_filter(maximum_filter(need, 5), 2.5)
    for m in heads + [m for m in meshes if m["sourceName"] == "Left pectoral fascia"]:
        v = m["verts"]
        push = bone(v[:, 0], v[:, 2], field)
        m["verts"] = v - np.stack([0 * push, push, 0 * push], 1)
    report["pectoralOrigin"] = {"forwardMm": round(float(field.max()), 1)}


def interpectoral(meshes: list[dict], report: dict) -> None:
    """The deep face of the pectoralis major off the pectoralis minor, the ribs and the intercostals: the plane where the
    lateral pectoral nerve and the pectoral branch run. The front of the muscle stays where it is."""
    named = by_name(meshes)
    window = (40, 175), (1165, 1345)
    heads = [m for m in meshes if "part of left pectoralis major" in m["sourceName"]]
    points = np.vstack([sample_surface(m["verts"], m["faces"], 90000) for m in heads])
    deep, front = Relief(points, *window, False, 0.0), Relief(points, *window, True, 0.0)
    wall = [m for m in meshes if m["sourceName"] == "External intercostal muscle" or m["sourceName"].startswith("Left") and m["sourceName"].endswith(" rib")]
    need = np.zeros_like(deep.grid)
    for bed, room in ((["Left pectoralis minor"], INTERPECTORAL_MM), (wall, 0.8)):
        sampled = np.vstack([sample_surface(m["verts"], m["faces"], 60000) for m in (named[x] if isinstance(x, str) else x for x in bed)])
        under = Relief(sampled[(sampled[:, 0] > 0) & (sampled[:, 1] < -80)], *window, True, 0.0)
        both = deep.known & under.known
        lack = np.where(both, np.where(both, deep.grid, 0) - np.where(both, under.grid, 0) + room, 0.0)
        need = np.maximum(need, np.where(lack < 14, lack, 0))  # beyond that the muscle goes round the edge of the other
    field = gaussian_filter(maximum_filter(np.clip(need, 0, None), 5), 2.0)
    known = distance_transform_edt(~deep.known, return_distances=False, return_indices=True)
    faces = [gaussian_filter(r.grid[tuple(known)], 1.5) for r in (deep, front)]
    for m in heads:
        v = m["verts"]
        y0, y1 = (deep(v[:, 0], v[:, 2], g) for g in faces)
        push = deep(v[:, 0], v[:, 2], field) * smoothstep((v[:, 1] - y1) / np.maximum(0.7 * (y0 - y1), 1.0))
        m["verts"] = v - np.stack([0 * push, push, 0 * push], 1)
    report["interpectoral"] = {"forwardMm": round(float(field.max()), 1), "roomMm": INTERPECTORAL_MM}


def clavicular_origin(meshes: list[dict], skin: Surface, report: dict) -> None:
    """The deltoid and the pectoralis major where they lie flush with the front of the clavicle: a hair over the bone,
    which showed through them in specks."""
    named = by_name(meshes)
    bone = Obstacle(named["Left clavicle"], skin)
    lifted = {}
    for name in ("Clavicular part of left deltoid", "Clavicular part of left pectoralis major"):
        muscle = named[name]
        for _ in range(3):
            v = muscle["verts"]
            rows, way, missing = bone(v, np.full(len(v), ORIGIN_MM), "over", 2.5)
            need, by = np.zeros(len(v)), np.zeros((len(v), 3))
            need[rows], by[rows] = np.maximum(missing, 0.0), way
            if need.max() < 0.05:
                break
            muscle["verts"] = v + (need + 0.05 * (need > 0))[:, None] * by
            lifted[name] = lifted.get(name, 0) or int((need > 0).sum())
    report["clavicularOrigin"] = {"overMm": ORIGIN_MM, "vertices": lifted}


def latissimus_crest(meshes: list[dict], report: dict) -> None:
    named = by_name(meshes)
    muscle, hip = named["Left latissimus dorsi"], named["Left hip bone"]["verts"]
    p = sample_surface(muscle["verts"], muscle["faces"], 200000)
    sources, targets = [], []
    for k in range(9):
        a, b = 34 + 6 * k, 41 + 6.5 * k
        border = p[np.abs(p[:, 0] - a) < 2.5]
        crest = hip[np.abs(hip[:, 0] - b) < 4]
        sources.append(border[np.argmin(border[:, 2])])
        targets.append(crest[np.argmax(crest[:, 2])] + [0.0, 2.5, -1.0])  # the outer lip, behind the bone
    sources, moves = np.array(sources), np.array(targets) - np.array(sources)
    moves = gaussian_filter(moves, [1.2, 0], mode="nearest")
    v = muscle["verts"]
    w = np.exp(-0.5 * ((v[:, None] - sources[None]) ** 2).sum(-1) / 22.0**2)
    muscle["verts"] = v + w @ moves / np.maximum(w.sum(1), 1.0)[:, None]
    report["latissimusCrest"] = {"moveMm": round(float(np.linalg.norm(moves, axis=1).max()), 1)}


def serratus_posterior(meshes: list[dict], skin: Surface, report: dict) -> None:
    named = by_name(meshes)
    muscle, cover = named["Left serratus posterior inferior"], named["Left latissimus dorsi"]
    cage = [m for m in meshes if m["tissue"] in ("bone", "cartilage") and any(word in m["sourceName"].lower() for word in ("rib", "vertebra", "thoracic", "lumbar"))]
    start = np.cumsum([0] + [len(m["verts"]) for m in cage])
    bones = trimesh.Trimesh(np.vstack([m["verts"] for m in cage]), np.vstack([m["faces"] + a for m, a in zip(cage, start)]), process=False)
    whole = weld(muscle["verts"], muscle["faces"])
    v = np.asarray(whole.vertices)
    out = skin.query(v)[2]
    reach = 25.0

    def crossings(mesh: trimesh.Trimesh, origin: np.ndarray, way: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        at, ray, _ = mesh.ray.intersects_location(origin, way, multiple_hits=True)
        return ray, np.linalg.norm(at.reshape(-1, 3) - origin[ray], axis=1)

    # on the line to the skin through every vertex: the two faces of the cover, and the first bone under it
    deep, outer, floor = np.full(len(v), np.inf), np.full(len(v), -np.inf), np.full(len(v), np.inf)
    ray, d = crossings(trimesh.Trimesh(cover["verts"], cover["faces"], process=False), v - reach * out, out)
    near = d < 2 * reach
    np.minimum.at(deep, ray[near], d[near] - reach)
    np.maximum.at(outer, ray[near], d[near] - reach)
    ray, d = crossings(bones, v + 2.0 * out, -out)
    np.minimum.at(floor, ray, np.maximum(d - 2.0, 0.0))
    # the smoothest way in that takes it under the outer face, not into a bone and, where there is room, under the deep face
    covered = np.isfinite(deep)
    must, wanted = np.where(covered, UNDER_COVER_MM[0] - outer, -np.inf), np.where(covered, UNDER_COVER_MM[1] - deep, -np.inf)
    most = floor - 0.3
    d, k = cKDTree(v).query(v, k=16, distance_upper_bound=7.0)
    i = np.repeat(np.arange(len(v)), k.shape[1])
    d, k = d.ravel(), k.ravel()
    pair = np.isfinite(d) & (k != i)
    ties = coo_matrix((np.exp(-0.5 * (d[pair] / 3.0) ** 2), (i[pair], k[pair])), shape=(len(v),) * 2).tocsr()
    ties = 0.5 * (ties + ties.T)
    smooth = 6.0 * (diags(np.asarray(ties.sum(1)).ravel()) - ties)
    push = np.zeros(len(v))
    for _ in range(30):
        pulls = [(100.0 * (push < must), must), (3.0 * (push < wanted), wanted), (100.0 * (push > most), most)]
        new = spsolve((diags(sum(w for w, _ in pulls) + 0.02) + smooth).tocsc(), sum(w * np.where(w > 0, goal, 0.0) for w, goal in pulls))
        done = np.abs(new - push).max() < 0.02
        push = new
        if done:
            break
    out_before, out_after = int((covered & (outer < 0)).sum()), int((covered & (outer + push < 0)).sum())
    if not np.isfinite(push).all() or out_after:
        raise SystemExit(f"serratus posterior: {out_after} vertices still over the latissimus")
    back = cKDTree(v).query(muscle["verts"])[1]
    muscle["verts"] = muscle["verts"] - (push[:, None] * out)[back]
    report["serratusPosterior"] = {"inMm": round(float(push.max()), 1), "verticesOutside": [out_before, out_after]}


# --------------------------------------------------------------------------------------------------
def section(mesh: dict, z: float) -> np.ndarray:
    """Outline of a mesh at a height: points (x, y), 0.7 mm apart at most."""
    s = slice_segments(mesh["verts"], mesh["faces"], 2, z)[:, :, :2]
    if not len(s):
        return np.zeros((0, 2))
    n = int(np.ceil(np.linalg.norm(s[:, 1] - s[:, 0], axis=1).max() / 0.7)) + 1
    return (s[:, None, 0] + np.linspace(0, 1, n)[None, :, None] * (s[:, 1] - s[:, 0])[:, None]).reshape(-1, 2)


def along(values: np.ndarray, levels: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Values given at ascending levels, at the heights z."""
    return np.stack([np.interp(z, levels, column) for column in np.atleast_2d(np.asarray(values).T)], 1)


def lower_border(meshes: list[dict], angles: np.ndarray) -> np.ndarray:
    """The lower inner border of a rib (with its cartilage) in the half planes at `angles` round the axis of the cage:
    distance from the axis and height, NaN where there is no rib."""
    out = np.full((len(angles), 2), np.nan)
    for k, a in enumerate(angles):
        along, across = np.array([np.sin(a), -np.cos(a)]), np.array([np.cos(a), np.sin(a)])
        points = []
        for m in meshes:
            q = m["verts"][:, :2] - CAGE_AXIS
            side = q @ across
            i, j = np.concatenate([m["faces"][:, [0, 1]], m["faces"][:, [1, 2]], m["faces"][:, [2, 0]]]).T
            cut = (side[i] < 0) & (side[j] >= 0)
            i, j = i[cut], j[cut]
            t = (side[i] / (side[i] - side[j]))[:, None]
            at = m["verts"][i] * (1 - t) + m["verts"][j] * t
            r = (at[:, :2] - CAGE_AXIS) @ along
            points.append(np.c_[r, at[:, 2]][r > 0])
        points = np.vstack(points)
        if len(points) > 5:
            out[k] = points[np.argmax(points @ [-0.6, -0.8])]
    return out


def intercostal_nerves(meshes: list[dict], report: dict) -> None:
    """The third to eleventh intercostal nerves under their ribs. They come from Z-Anatomy, whose ribs slope otherwise: on
    these they left the spine beside the neck and ran along the upper border. Now each goes from below the neck of its rib
    to the front end of the bone along the lower inner border, under the artery, and eases into the course it has."""
    named = by_name(meshes)
    angles = np.radians(np.arange(172, 18, -3.0))
    lowered = []
    for n, rib in enumerate(RIBS[2:11], 3):
        nerve = named[f"Trunk of left {rib} intercostal nerve"]
        part = Skeleton(nerve["verts"], nerve["faces"])
        i, j = part.edges.T
        graph = coo_matrix((np.linalg.norm(part.pos[i] - part.pos[j], axis=1), (i, j)), shape=(len(part.pos),) * 2).tocsr()
        ends = np.nonzero(np.bincount(part.edges.ravel(), minlength=len(part.pos)) <= 1)[0]
        far = dijkstra(graph, directed=False, indices=int(ends[np.argmax(part.pos[ends, 1])]))
        far = np.where(np.isfinite(far), far, 0.0)
        order = np.argsort(far)
        p, s = part.pos[order], far[order]
        bone = [named[f"Left {rib} rib"]] + ([named[f"Left {rib} costal cartilage"]] if n < 6 else [])
        border = lower_border(bone, angles)
        known = np.nonzero(np.isfinite(border[:, 0]))[0][1:-1]  # its ends are round
        border = gaussian_filter1d(border[known], 1.2, axis=0, mode="nearest")
        a = np.arctan2(p[:, 0], -(p[:, 1] - CAGE_AXIS[1]))
        goal = np.stack([np.interp(-a, -angles[known], border[:, k]) for k in range(2)], 1) + UNDER_RIB_MM
        move = np.c_[(goal[:, 0] * np.sin(a)) - p[:, 0], (-goal[:, 0] * np.cos(a) + CAGE_AXIS[1]) - p[:, 1], goal[:, 1] - p[:, 2]]
        under = np.nonzero((a <= angles[known[0]]) & (a >= angles[known[-1]]))[0]
        first, last = under[0], under[-1]
        move[:first] = move[first]
        move[last + 1:] = move[last] * (1 - smoothstep((s[last + 1:] - s[last]) / EASE_MM))[:, None]
        path = gaussian_filter1d(p + move, 2.0, axis=0, mode="nearest")[::2]
        nerve["verts"], nerve["faces"] = tube(path, np.full(len(path), INTERCOSTAL_RADIUS_MM))
        nerve["derived"] = "Trajeto levado ao sulco da sua costela, abaixo da artéria intercostal (na fonte, com outras costelas, ele corria pela borda superior)."
        lowered.append(float(-np.median(move[under, 2])))
    report["intercostalNerves"] = {"loweredMm": [round(min(lowered), 1), round(max(lowered), 1)]}


def long_thoracic(meshes: list[dict], report: dict) -> None:
    named = by_name(meshes)
    nerve = named["Trunk of left long thoracic nerve"]
    ribs = [named[f"Left {n} rib"]["verts"] for n in ("second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")]
    sides = np.array([r[np.argmax(r[:, 0])] for r in ribs])
    line = np.poly1d(np.polyfit(sides[:, 2], sides[:, 1], 2))  # the mid-axillary line
    wall = [named["Left serratus anterior"], *[m for m in meshes if m["structure"] == "intercostal-muscles" or m["sourceName"].startswith("Left") and m["sourceName"].endswith(" rib")]]
    part = Skeleton(nerve["verts"], nerve["faces"])
    radius = float(np.median(part.radius))
    own = part.pos[np.argsort(-part.pos[:, 2])]
    down = []
    for z in np.arange(LTN_BEHIND_PLEXUS[-1][2] - 8, own[-1, 2], -6.0):
        y = line(z) + LTN_BEHIND_MM
        outline = np.vstack([section(m, z) for m in wall])
        near = outline[(np.abs(outline[:, 1] - y) < 2.5) & (outline[:, 0] > 0)]
        if len(near):
            down.append((near[:, 0].max() + radius + 0.6, y, z))
    down = np.array(down)
    down[:, 0] = gaussian_filter(down[:, 0], 1.0, mode="nearest")
    path = np.vstack([own[own[:, 2] > LTN_BEHIND_PLEXUS[0][2] + 3][::3], LTN_BEHIND_PLEXUS, down])
    nerve["verts"], nerve["faces"] = tube(path, np.full(len(path), radius))
    nerve["derived"] = "Trajeto refeito: atrás do plexo e dos vasos e pela linha axilar média, sobre o serrátil (na fonte ele desce à frente deles)."
    report["longThoracic"] = {"behindMidAxillaryLineMm": LTN_BEHIND_MM}


def intercostobrachial(meshes: list[dict], report: dict) -> None:
    nerve = by_name(meshes)["Left second intercostobrachial nerve"]
    v, f = tube(np.array(ICB_PATH, float), np.linspace(1.1, 0.8, len(ICB_PATH)))
    for path in ICB_TWIGS:
        start = np.argmin(np.linalg.norm(v - path[0], axis=1))
        tv, tf = tube(np.vstack([v[start], path[1:]]), np.full(len(path), 0.55))
        cap = len(tv) - 2  # the closing point of the first ring: the twig hangs on the trunk by it
        tf = np.where(tf == cap, start, tf + len(v))
        v, f = np.vstack([v, tv]), np.vstack([f, tf])
    used, f = np.unique(f, return_inverse=True)
    nerve["verts"], nerve["faces"] = v[used], f.reshape(-1, 3)
    nerve["derived"] = "Trajeto refeito: sai do 2º espaço intercostal, cruza a axila abaixo da veia axilar e termina sob a pele medial do braço (na fonte ele passa atrás da veia e entra no bíceps)."
    report["intercostobrachial"] = {"lengthMm": round(float(np.linalg.norm(np.diff(ICB_PATH, axis=0), axis=1).sum()))}


def coracobrachialis(meshes: list[dict], report: dict) -> None:
    named = by_name(meshes)
    muscle, biceps, humerus = named["Left coracobrachialis"], named["Short head of left biceps brachii"], named["Left humerus"]
    bundle = [named[n] for n in ("Left axillary artery", "Left brachial artery", "Left median nerve")]
    v = muscle["verts"]
    bottom, top = v[:, 2].min(), v[:, 2].max()
    levels = np.arange(bottom + 3, top - 2, 3.0)
    rows = []
    for z in levels:
        own = section(muscle, z)
        medial, lateral = own[:, 0].min(), own[:, 0].max()
        in_reach = lambda s: s[(s[:, 1] > own[:, 1].min() - 1) & (s[:, 1] < own[:, 1].max() + 1)]  # noqa: E731
        need = max([0.0, *[s[:, 0].max() + 1.0 - medial for m in bundle if len(s := in_reach(section(m, z))) and s[:, 0].min() < lateral]])
        room = min([12.0, *[s[:, 0].min() - 0.5 - lateral for m in (biceps, humerus) if len(s := in_reach(section(m, z)))]])
        move = min(need, max(room, 0.0))
        rows.append((medial, lateral, move, min(need - move, 0.45 * (lateral - medial))))
    rows = np.array(rows)
    ends = smoothstep((top - levels) / 22) * smoothstep((levels - bottom) / 25)
    rows[:, 2:] = gaussian_filter(maximum_filter1d(rows[:, 2:], 5, axis=0), [2.5, 0], mode="nearest") * ends[:, None]
    medial, lateral, move, squeeze = along(rows, levels, v[:, 2]).T
    x = lateral + move - (lateral - v[:, 0]) * (1 - squeeze / np.maximum(lateral - medial, 1.0))
    muscle["verts"] = np.c_[x, v[:, 1:]]
    moved = untangle(
        {"artery": [named["Left axillary artery"], named["Left brachial artery"]], "median": [named["Left median nerve"]], "vein": [named["Left axillary vein"], named["Left medial brachial vein"]]},
        {"artery": 0.5}, [muscle, biceps, humerus], [named["Left basilic vein"], named["Left ulnar nerve"]], (1080.0, 1325.0))
    report["coracobrachialis"] = {"lateralMm": round(float(rows[:, 2].max()), 1), "thinnerMm": round(float(rows[:, 3].max()), 1), "bundleMm": moved}


def untangle(tubes: dict[str, list[dict]], mobility: dict[str, float], solids: list[dict], still: list[dict], reach: tuple[float, float], gap: float = 0.4) -> dict[str, float]:
    """Moves the vessels and nerves of a bundle that runs mostly vertically out of the solids around it and off each
    other and of the ones that stay `still`, section by section and by the shortest way. Returns the largest moves."""
    levels = np.arange(reach[0], reach[1], 3.0)
    ends = smoothstep((levels - reach[0]) / 18) * smoothstep((reach[1] - levels) / 18)
    surfaces = [Surface(m["verts"], m["faces"]) for m in solids + still]
    ropes = {}
    for name, parts in tubes.items():
        v = np.vstack([m["verts"] for m in parts])
        line = centreline(v, levels)
        here = (levels > v[:, 2].min()) & (levels < v[:, 2].max())
        radius = float(np.median(np.linalg.norm(v[:, :2] - along(line[:, :2], levels, v[:, 2]), axis=1)[(v[:, 2] > reach[0]) & (v[:, 2] < reach[1])]))
        ropes[name] = {"line": line, "here": here, "radius": radius, "move": np.zeros((len(levels), 2)), "mobility": mobility.get(name, 1.0)}
    for _ in range(40):
        for name, rope in ropes.items():
            push = np.zeros((len(levels), 2))
            at = rope["line"] + np.c_[rope["move"], np.zeros(len(levels))]
            for surface in surfaces:
                _, depth, normal = surface.query(at)
                push += normal[:, :2] * np.clip(depth + rope["radius"] + gap, 0, 6)[:, None]
            for other, rival in ropes.items():
                if other == name:
                    continue
                apart = at[:, :2] - rival["line"][:, :2] - rival["move"]
                distance = np.maximum(np.linalg.norm(apart, axis=1), 1e-6)
                need = np.clip(rope["radius"] + rival["radius"] + gap - distance, 0, None) * rival["here"]
                push += (need / distance)[:, None] * apart * rope["mobility"] / (rope["mobility"] + rival["mobility"])
            rope["move"] = gaussian_filter(rope["move"] + 0.5 * push * (rope["here"] * ends)[:, None], [1.5, 0], mode="nearest")
    for name, parts in tubes.items():
        for m in parts:
            v = m["verts"]
            inside = (v[:, 2] > reach[0]) & (v[:, 2] < reach[1])
            m["verts"] = v + np.c_[along(ropes[name]["move"] * ends[:, None], levels, v[:, 2]) * inside[:, None], np.zeros(len(v))]
    return {name: round(float(np.linalg.norm(rope["move"], axis=1).max()), 1) for name, rope in ropes.items()}


def musculocutaneous(meshes: list[dict], report: dict) -> None:
    named = by_name(meshes)
    nerve, muscle, humerus = named["Left musculocutaneous nerve"], named["Left coracobrachialis"], named["Left humerus"]
    biceps = [named["Short head of left biceps brachii"], named["Long head of left biceps brachii"]]
    v = nerve["verts"]
    origin = muscle["verts"][np.argmax(muscle["verts"][:, 2])]  # tip of the coracoid
    levels = np.arange(v[:, 2].min() + 2, v[:, 2].max() - 1, 4.0)
    own = centreline(v, levels)[:, :2]
    outline = {z: section(muscle, z) for z in levels}
    reach = np.array([np.hypot(np.linalg.norm(o.mean(0) - origin[:2]), z - origin[2]) if len(o := outline[z]) else np.nan for z in levels])
    entry = float(levels[np.nanargmin(np.abs(np.where(levels < origin[2], reach, np.nan) - NERVE_ENTRY_MM))])
    path = own.copy()
    weight = np.zeros(len(levels))
    for i, z in enumerate(levels):
        across = (entry - z) / 14 - 1  # -1 where it enters, on the medial side of the muscle, 1 where it comes out on the lateral side
        if -3.2 < across <= 1 and len(outline[z]):
            o = outline[z]
            side = np.clip(0.5 * (across + 1), 0, 1)
            x = (1 - side) * (o[:, 0].min() - 1.6) + side * (o[:, 0].max() + 1.6)
            near = o[np.abs(o[:, 0] - np.clip(x, o[:, 0].min() + 1, o[:, 0].max() - 1)) < 1.5]
            path[i], weight[i] = [x, 0.5 * (near[:, 1].min() + near[:, 1].max())], smoothstep((across + 3.2) / 2.0)
        elif across > 1 and z > 1085:  # deep to the biceps, from its medial third to its lateral border at the elbow
            belly = np.vstack([section(m, z) for m in biceps])
            t = smoothstep((entry - 28 - z) / (entry - 28 - 1100))
            lo, hi = belly[:, 0].min(), belly[:, 0].max()
            x = lo + (0.35 + 0.6 * t) * (hi - lo)
            y = belly[np.abs(belly[:, 0] - x) < 1.5][:, 1].max() + 1.6
            bone = section(humerus, z)
            bone = bone[np.abs(bone[:, 0] - x) < 1.5]
            if len(bone):
                y = min(y, bone[:, 1].min() - 1.4)
            path[i], weight[i] = [x, y], smoothstep((z - 1085) / 35)
    shift = gaussian_filter((path - own) * weight[:, None], [1.8, 0], mode="nearest")
    nerve["verts"] = v + np.c_[along(shift, levels, v[:, 2]), np.zeros(len(v))]
    nerve["derived"] = "Trajeto refeito no braço: atravessa o coracobraquial e segue sob o bíceps (na fonte ele passa por dentro do bíceps)."
    report["musculocutaneous"] = {"moveMm": round(float(np.linalg.norm(shift, axis=1).max()), 1), "entryHeight": round(entry), "fromCoracoidMm": NERVE_ENTRY_MM}


# --------------------------------------------------------------------------------------------------
def spread(v: np.ndarray, value: np.ndarray, radius: float, sigma: float) -> np.ndarray:
    """A push needed at some vertices, given to their surroundings: the largest one within `radius`, then a Gaussian mean."""
    if value.max(initial=0.0) <= 0:
        return np.zeros(len(v))
    hot = np.nonzero(value > 0)[0]
    reach = radius + 3 * sigma
    out = np.zeros(len(v))
    rows = np.nonzero(cKDTree(v[hot]).query(v, distance_upper_bound=reach)[0] <= reach)[0]
    local = v[rows]
    # on a coarse subset for the big meshes: the field is smooth at the scale of `radius`
    near = cKDTree(v[hot])
    top = np.zeros(len(rows))
    for i, found in enumerate(near.query_ball_point(local, radius)):
        if found:
            top[i] = value[hot[found]].max()
    tree = cKDTree(local)
    for i in range(0, len(rows), 4000):
        part = local[i:i + 4000]
        d, k = tree.query(part, k=min(48, len(rows)), distance_upper_bound=2.5 * sigma)
        ok = np.isfinite(d)
        w = np.where(ok, np.exp(-0.5 * (np.where(ok, d, 0) / sigma) ** 2), 0.0)
        out[rows[i:i + 4000]] = (w * np.where(ok, top[np.where(ok, k, 0)], 0)).sum(1) / w.sum(1)
    return np.maximum(out, value)


def bean(centre: np.ndarray, along: np.ndarray, hilum: np.ndarray, size: tuple[float, float, float], sectors: int = 14, rings: int = 9) -> tuple[np.ndarray, np.ndarray]:
    """A lymph node: an ellipsoid with its long axis `along`, dented on the side of the hilum."""
    along = along / np.linalg.norm(along)
    hilum = hilum - (hilum @ along) * along
    hilum /= np.linalg.norm(hilum)
    polar, turn = np.linspace(0, np.pi, rings + 2)[1:-1], np.linspace(0, 2 * np.pi, sectors, endpoint=False)
    p, t = (g.ravel() for g in np.meshgrid(polar, turn, indexing="ij"))
    unit = np.vstack([np.stack([np.cos(p), np.sin(p) * np.cos(t), np.sin(p) * np.sin(t)], 1), [[1.0, 0, 0], [-1.0, 0, 0]]])
    local = unit * size
    local[:, 1] -= 0.55 * size[1] * np.exp(-((unit[:, 0] / 0.42) ** 2)) * np.clip(unit[:, 1], 0, 1) ** 2  # the hilum
    local[:, 1] -= 0.35 * size[1] * (1 - unit[:, 0] ** 2) - 0.2 * size[1]  # the whole of it bends away from it
    v = centre + local @ np.stack([along, hilum, np.cross(along, hilum)])
    k, j, last = np.arange(sectors), (np.arange(sectors) + 1) % sectors, len(p)
    f = [np.vstack([np.stack([i * sectors + k, (i + 1) * sectors + k, i * sectors + j], 1), np.stack([i * sectors + j, (i + 1) * sectors + k, (i + 1) * sectors + j], 1)]) for i in range(rings - 1)]
    f.append(np.stack([np.full(sectors, last), k, j], 1))
    f.append(np.stack([np.full(sectors, last + 1), (rings - 1) * sectors + j, (rings - 1) * sectors + k], 1))
    return v, np.vstack(f)


def lymph_nodes(meshes: list[dict], report: dict) -> None:
    named = by_name(meshes)
    path = lambda name, axis, step=4.0: np.array([c for at in np.arange(*np.percentile(named[name]["verts"][:, axis], [1, 99]), step)  # noqa: E731
                                                  if (k := np.abs(named[name]["verts"][:, axis] - at) < step / 2).any() for c in [named[name]["verts"][k].mean(0)]])
    vein = path("Left axillary vein", 0)  # from the first rib to the arm
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(vein, axis=0), axis=1))]
    on_vein = lambda at: np.stack([np.interp(at, s, vein[:, k]) for k in range(3)], -1)  # noqa: E731
    # where the vein passes behind the borders of the pectoralis minor
    minor = named["Left pectoralis minor"]["verts"]
    rows = np.arange(minor[:, 2].min() + 4, minor[:, 2].max() - 2, 4.0)
    borders = np.array([[np.percentile(x, 2), np.percentile(x, 98)] for z in rows for x in [minor[np.abs(minor[:, 2] - z) < 3, 0]]])
    s_in, s_out = (s[np.argmax(vein[:, 0] > np.interp(vein[:, 2], rows, borders[:, side]))] for side in (0, 1))
    scapular = path("Left thoracodorsal vein", 2)[::-1]  # downwards
    thoracic = path("Left lateral thoracic vein", 2)[::-1]
    down = lambda line, a, b, n: np.stack([np.interp(np.linspace(a, b, n), line[0, 2] - line[:, 2], line[:, k]) for k in range(3)], 1)  # noqa: E731

    seeds: dict[str, np.ndarray] = {}
    side = np.array([1.0, -1.0, 1.0, -1.0, 1.0, -1.0])
    n = NODES["apical"]
    seeds["apical"] = on_vein(np.linspace(8, s_in - 5, n)) + np.stack([0 * side[:n], 3 + 3 * side[:n], -8 + 0 * side[:n]], 1)
    seeds["central"] = on_vein((s_in + s_out) / 2) + np.array([[-14.0, 8, -16], [-5, 10, -17], [-12, 13, -28], [-6, 12, -30]])
    n = NODES["lateral"]
    seeds["lateral"] = on_vein(np.linspace(s_out + 8, min(s_out + 54, s[-1]), n)) + np.stack([-6 - 1.5 * side[:n], 7 + 1.5 * side[:n], 0 * side[:n]], 1)
    n = NODES["posterior"]
    seeds["posterior"] = down(scapular, 6, 62, n) + np.stack([1 + 5 * side[:n], -6 + 0 * side[:n], 0 * side[:n]], 1)
    n = NODES["anterior"]
    top = thoracic[0, 2] - (on_vein(s_out)[2] - 34)
    seeds["anterior"] = down(thoracic, top, top + 82, n) + np.stack([2 + 2 * side[:n], 6 + 0 * side[:n], 0 * side[:n]], 1)
    names = {key: f"Left {key} axillary nodes" for key in seeds}
    sizes = {key: NODE_MM for key in seeds}
    for name in SMALL_NODE_MM:
        parts = trimesh.Trimesh(named[name]["verts"], named[name]["faces"], process=True).split(only_watertight=False)
        seeds[name], names[name], sizes[name] = np.array(sorted((q.vertices.mean(0) for q in parts), key=lambda c: -c[2])), name, SMALL_NODE_MM[name]

    centres = np.vstack(list(seeds.values()))
    group = np.repeat(list(seeds), [len(p) for p in seeds.values()])
    size = np.array([sizes[g] for g in group]) * (1 + 0.14 * np.sin(2.4 * np.arange(len(group)))[:, None])  # no two alike
    along = np.empty_like(centres)
    for key, p in seeds.items():
        along[group == key] = np.gradient(p, axis=0) if len(p) > 2 else p[-1:] - p[:1]
    along[group == "central"] = [0.5, 0.3, -1.0]
    along /= np.linalg.norm(along, axis=1, keepdims=True)
    # three balls to a node: pushed out of everything round it, and off the other nodes, near the place it was given
    solids = []
    for m in meshes:
        if m["tissue"] in ("muscle", "bone", "cartilage", "artery", "vein", "nerve") and cKDTree(m["verts"]).query(centres)[0].min() < 25:
            corners = m["verts"][m["faces"]]
            turned = np.sign(trimesh.Trimesh(m["verts"], m["faces"], process=False).volume)  # those of Z-Anatomy face inwards
            normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]) * turned
            normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
            # the interpectoral nodes lie on the pectoralis minor: there is no room for them between the two muscles
            keeps = group != "Left interpectoral nodes" if "pectoralis major" in m["sourceName"] else np.ones(len(group), bool)
            solids.append((Surface(m["verts"], m["faces"]), Inside(corners), normals, m["verts"].min(0) - 6, m["verts"].max(0) + 6, np.repeat(keeps, 3)))
    at, home = centres.copy(), centres.copy()
    balls = lambda p: (p[:, None] + np.array([-0.55, 0.0, 0.55])[None, :, None] * size[:, :1, None] * along[:, None]).reshape(-1, 3)  # noqa: E731
    radius = np.repeat(size[:, 1:].mean(1), 3)

    def overlap(p: np.ndarray, sure: bool = False) -> tuple[np.ndarray, np.ndarray]:
        """How far every ball is into the deepest of the solids round it (mm, with its radius), and the way out. Which
        side it is on is told by the nearest triangle; `sure` asks the winding number for all (slow)."""
        worst, out = np.full(len(p), -np.inf), np.zeros_like(p)
        for solid, inside, normals, low, high, keeps in solids:
            near = np.nonzero(((p > low) & (p < high)).all(1) & keeps)[0]
            if not len(near):
                continue
            surface, distance, face, _ = solid.locate(p[near])
            slope = np.einsum("ij,ij->i", p[near] - surface, normals[face]) / np.maximum(distance, 1e-6)
            sign = np.where(slope < 0, 1.0, -1.0)
            unsure = ((np.abs(slope) < 0.6) | sure) & (distance < 12)  # beside an edge the nearest triangle does not tell
            if unsure.any():
                sign[unsure] = np.where(inside(p[near[unsure]]), 1.0, -1.0)
            sign[distance >= 12] = -1.0
            depth = sign * distance + radius[near]
            deeper = depth > worst[near]
            away = sign[:, None] * (surface - p[near]) / np.maximum(distance, 1e-6)[:, None]
            worst[near[deeper]], out[near[deeper]] = depth[deeper], away[deeper]
        return worst, out

    outer, behind, inner = np.isin(group, ("anterior", "posterior", "lateral")), group == "central", group == "apical"
    for step in range(90):
        worst, out = overlap(balls(at))
        move = (np.clip(worst + NODE_GAP, 0, 5)[:, None] * out).reshape(len(at), 3, 3).mean(1)
        gap = at[:, None] - at[None]
        far = np.linalg.norm(gap, axis=2) + 1e3 * np.eye(len(at))
        close = np.clip(size[:, None, 0] + size[None, :, 0] + 0.5 - far, 0, None)
        move += 0.3 * (close[:, :, None] * gap / far[:, :, None]).sum(1)
        at = at + 0.6 * move + (0.04 if step < 60 else 0.0) * (home - at)
        # every group stays at its level: medial to, behind or lateral to the pectoralis minor
        medial, lateral = (np.interp(at[:, 2], rows, borders[:, k]) for k in (0, 1))
        at[:, 0] = np.clip(at[:, 0], np.where(outer, lateral + LEVEL_MM, np.where(behind, medial + LEVEL_MM, -np.inf)), np.where(inner, medial - LEVEL_MM, np.where(behind, lateral - LEVEL_MM, np.inf)))
    inside = overlap(balls(at), sure=True)[0].reshape(-1, 3).max(1)

    vessels = np.vstack([named[name]["verts"] for name in ("Left axillary vein", "Left thoracodorsal vein", "Left lateral thoracic vein", "Left internal thoracic vein", "Pectoral branch of left thoraco-acromial artery")])
    towards = vessels[cKDTree(vessels).query(at)[1]] - at
    note = "Linfonodos refeitos ao longo dos vasos que cada grupo acompanha (na fonte, os grupos axilares não ficam onde o nome diz). Tamanho e número são de desenho."
    for key, name in names.items():
        parts, base = [bean(at[i], along[i], towards[i], tuple(size[i])) for i in np.nonzero(group == key)[0]], 0
        faces = []
        for v, f in parts:
            faces.append(f + base)
            base += len(v)
        named[name].update(verts=np.vstack([v for v, _ in parts]), faces=np.vstack(faces), derived=note)
    level = np.where(at[:, 0] < np.interp(at[:, 2], rows, borders[:, 0]), 3, np.where(at[:, 0] > np.interp(at[:, 2], rows, borders[:, 1]), 1, 2))
    report["lymphNodes"] = {"nodes": int(len(at)), "movedMm": round(float(np.linalg.norm(at - home, axis=1).max()), 1), "insideMm": {key: round(max(float(inside[group == key].max()), 0.0), 1) for key in seeds},
                            "levels": {key: [int(x) for x in level[group == key]] for key in NODES}}


def clear_skin(meshes: list[dict], skin: Surface, report: dict) -> None:
    """Pushes in, along the normal of the skin, what lies too close to it (or out of it)."""
    moved, worst = {}, 0.0
    for m in meshes:
        limit = MIN_DEPTH.get(m["tissue"], MIN_DEPTH_OTHER)
        total = 0.0
        for _ in range(6):
            _, depth, normal = skin.query(m["verts"])
            need = np.clip(limit - depth, 0, None)
            if need.max() < 0.05:
                break
            push = spread(m["verts"], need + 0.05 * (need > 0), CLEAR_REACH * 0.7, CLEAR_REACH * 0.6)
            m["verts"] = m["verts"] - push[:, None] * normal
            total += float(push.max())
        if total:
            moved[m["sourceName"]] = round(max(total, moved.get(m["sourceName"], 0)), 1)
            worst = max(worst, total)
    report["skinClearance"] = {"largestPushMm": round(worst, 1), "meshes": moved}


def tubes_of(meshes: list[dict]) -> dict[str, np.ndarray]:
    return {m["id"]: m["verts"].copy() for m in meshes if m["tissue"] in ("artery", "vein", "nerve")}


def not_torn(before: dict[str, np.ndarray], meshes: list[dict], report: dict) -> None:
    """Stops where a correction has pulled a vessel or a nerve apart. (Those drawn anew have another number of corners.)"""
    grown = {}
    for m in meshes:
        old, v, f = before.get(m["id"]), m["verts"], m["faces"]
        if old is None or len(old) != len(v):
            continue
        length = lambda p: np.linalg.norm(p[f] - p[f[:, [1, 2, 0]]], axis=2)
        grown[m["sourceName"]] = max(grown.get(m["sourceName"], 0.0), float((length(v) - length(old)).max()))
    worst = max(grown, key=grown.get)
    if grown[worst] > STRETCH_MM:
        raise SystemExit(f"torn by the corrections: {({k: round(x, 1) for k, x in grown.items() if x > STRETCH_MM})} (mm)")
    report["longestGrowth"] = {"name": worst, "mm": round(grown[worst], 1)}


def correct(meshes: list[dict], skin: Surface) -> dict:
    report: dict = {}
    aorta_on_its_side(meshes, report)
    before = tubes_of(meshes)
    internal_thoracic(meshes, report)
    pectoral_origin(meshes, report)
    interpectoral(meshes, report)
    clavicular_origin(meshes, skin, report)
    to_the_tendon(meshes, report)
    latissimus_crest(meshes, report)
    thoracodorsal_hilum(meshes, report)
    serratus_posterior(meshes, skin, report)
    intercostal_nerves(meshes, report)
    long_thoracic(meshes, report)
    coracobrachialis(meshes, report)
    musculocutaneous(meshes, report)
    intercostobrachial(meshes, report)
    clear_courses(meshes, skin, report)
    lymph_nodes(meshes, report)
    not_torn(before, meshes, report)
    return report
