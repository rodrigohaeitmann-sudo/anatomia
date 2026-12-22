"""Local corrections of the fitted anatomy (docs/plano-revisao-modelos.md, 2.5) and its clearance under the skin.

Each one is a smooth displacement of space with a short reach, applied to the structures it concerns; all work on the
records of build_hybrid_model.MESHES (source frame: mm, +x left, -y anterior, +z cranial).

* `internal_thoracic`: the source has the internal thoracic artery behind the edge of the sternum. Cadaver and CT studies
  put it 10 mm lateral to the edge in the first space and 19 mm in the sixth, and its continuation, the superior
  epigastric artery, about 4 cm from the midline (ITA_LINE). Artery, veins, parasternal nodes and the anterior ends of
  the intercostal nerves move together along the inner face of the wall.
* `companion_veins`: three veins of the flaps follow their arteries. The source draws its "superior epigastric vein" on
  the superficial one, has no trunk of the internal thoracic vein (its tributaries end 5 mm medial to the artery) and
  leads the thoracodorsal vein over the serratus, 40 mm from the muscle it drains.
* `thoracodorsal_hilum`: the end of the thoracodorsal artery reaches the deep face of the latissimus.
* `pectoral_origin`: the sternocostal head runs inside the sternum in the source; it is brought to its anterior surface.
* `latissimus_crest`: the lower border of the latissimus reaches the posterior third of the iliac crest.
* `long_thoracic`: the source has the long thoracic nerve 25 to 45 mm in front of the mid-axillary line, before the
  lateral thoracic vessels. It runs in that line or behind it, on the serratus, and that is where it goes.
* `coracobrachialis`: the source draws the median nerve and the axillary and brachial arteries through this muscle. Its
  belly goes lateral, against the short head of the biceps, and the bundle comes out on its medial side.
* `musculocutaneous`: the nerve pierces the coracobrachialis NERVE_ENTRY_MM from the coracoid and goes on deep to the
  biceps; in the source it runs in front of the first and inside the second.
* `clear_skin`: nothing deep lies closer to the skin than MIN_DEPTH.
"""
from __future__ import annotations

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates, maximum_filter, maximum_filter1d
from scipy.spatial import cKDTree

from meshio_utils import sample_surface
from surface import Surface, slice_segments

STERNUM = {"Manubrium", "Body of sternum", "Xiphoid process"}
# height -> distance from the midline of the internal thoracic artery and, below the xiphoid, of the superior epigastric
ITA_LINE = {
    1345: 33.0, 1325: 31.0, 1305: 30.5, 1290: 30.0, 1262: 30.0, 1240: 32.5, 1212: 36.0, 1190: 37.0, 1172: 36.5, 1150: 39.0,
    1100: 41.0, 1050: 38.0, 1020: 33.0, 1000: 31.0,
}
ITA_REACH = 78.0  # the shift fades out laterally at this distance from the midline
ITA_STRUCTURES = {"internal-thoracic-vessels", "intercostal-vessels", "intercostal-nerves"}
ITA_NAMES = {"Left parasternal nodes", "Right superior epigastric artery"}
NERVE_ENTRY_MM = 56.0  # musculocutaneous nerve: mean distance from the coracoid to the coracobrachialis (31 to 82 in 93 cadavers)
LTN_BEHIND_MM = 6.0  # long thoracic nerve: behind the most lateral point of the ribs
# clearance under the skin by tissue (mm)
MIN_DEPTH = {"bone": 4.0, "cartilage": 4.0, "muscle": 3.0}
MIN_DEPTH_OTHER = 2.5
CLEAR_REACH = 9.0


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


def long_thoracic(meshes: list[dict], report: dict) -> None:
    named = by_name(meshes)
    nerve = named["Trunk of left long thoracic nerve"]
    v = nerve["verts"]
    ribs = [named[f"Left {n} rib"]["verts"] for n in ("second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")]
    sides = np.array([r[np.argmax(r[:, 0])] for r in ribs])
    line = np.poly1d(np.polyfit(sides[:, 2], sides[:, 1], 2))  # the mid-axillary line
    wall = [named["Left serratus anterior"], *[m for m in meshes if m["structure"] == "intercostal-muscles" or m["sourceName"].startswith("Left") and m["sourceName"].endswith(" rib")]]
    levels = np.arange(v[:, 2].min() + 2, v[:, 2].max() - 1, 4.0)
    own = centreline(v, levels)[:, :2]
    radius = float(np.median(np.linalg.norm(v[:, :2] - along(own, levels, v[:, 2]), axis=1)))
    path = own.copy()
    share = smoothstep((1345 - levels) / 65)
    for i, z in enumerate(levels):
        if share[i] <= 0:
            continue
        y = (1 - share[i]) * own[i, 1] + share[i] * (line(z) + LTN_BEHIND_MM)
        outline = np.vstack([section(m, z) for m in wall])
        near = outline[(np.abs(outline[:, 1] - y) < 2.5) & (outline[:, 0] > 0)]
        x = near[:, 0].max() + radius + 0.6 if len(near) else own[i, 0]
        path[i] = [(1 - share[i]) * own[i, 0] + share[i] * x, y]
    shift = gaussian_filter(path - own, [2.0, 0], mode="nearest")
    nerve["verts"] = v + np.c_[along(shift, levels, v[:, 2]), np.zeros(len(v))]
    nerve["derived"] = "Trajeto recuado para a linha axilar média, sobre o serrátil (na fonte ele desce à frente dos vasos torácicos laterais)."
    report["longThoracic"] = {"moveMm": round(float(np.linalg.norm(shift, axis=1).max()), 1), "behindMidAxillaryLineMm": LTN_BEHIND_MM}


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


def correct(meshes: list[dict]) -> dict:
    report: dict = {}
    internal_thoracic(meshes, report)
    pectoral_origin(meshes, report)
    latissimus_crest(meshes, report)
    thoracodorsal_hilum(meshes, report)
    long_thoracic(meshes, report)
    coracobrachialis(meshes, report)
    musculocutaneous(meshes, report)
    return report
