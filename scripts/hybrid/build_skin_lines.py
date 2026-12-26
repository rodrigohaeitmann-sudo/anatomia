#!/usr/bin/env python3
"""Lines a surgeon finds on the skin before marking an operation, as they are palpated or seen on the body.

    python3 scripts/hybrid/build_skin_lines.py

Runs after build_anatomy_layers.py (it needs the landmarks) and replaces the lines among the `markings` of
src/data/anatomyLayers.json; the points there (ribs, spaces, processes) stay. The user draws these lines on the model and
the app measures how far off they are (src/lib/drawingReferences.ts), so they have to run where a finger finds them:

* midline of the sternum and midclavicular line: in their vertical planes, on the skin seen from the front;
* clavicle and medial border of the scapula: over the bone, evened out along its length;
* inframammary fold: the crease of the skin itself, as measured by the breast map (build_breast.py);
* anterior axillary fold: the lower lateral border of the pectoralis major where it lies close to the skin;
* free border of the latissimus dorsi: from the posterior axillary fold to the iliac crest.

What the face closing the arm would cover is left out: it is inside the armpit, where nothing can be drawn.
All points are at rest (arm at the side, breast as scanned), in units of the model, 1.2 mm off the skin.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_breast as bb  # noqa: E402
from surface import Surface  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LAYERS = ROOT / "src/data/anatomyLayers.json"
MANIFEST = json.loads((ROOT / "src/data/hybridTorsoManifest.json").read_text())
MM = MANIFEST["landmarks"]["unitsPerMm"]
NAME = {item["sourceName"]: item["name"] for item in MANIFEST["meshes"]}
SPACING = 4.0  # mm between the points of a line
OFF_SKIN = 1.2  # mm
# the border of a muscle can be felt through this much (mm); deeper it is only inferred
PALPABLE = 20.0


def part(source: str) -> np.ndarray:
    return bb.mesh(NAME[source])[0]


def evened(points: np.ndarray, sigma: float = 0.0, spacing: float = SPACING) -> np.ndarray:
    """The line at even distances, smoothed along its length by `sigma` mm; its ends stay."""
    arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    keep = np.r_[True, np.diff(arc) > 1e-9]
    at = np.linspace(0, arc[-1], max(3, int(round(arc[-1])) + 1))
    line = np.stack([np.interp(at, arc[keep], points[keep, c]) for c in range(3)], axis=1)
    if sigma:
        pad = min(len(line) - 1, int(4 * sigma))
        line = np.vstack([2 * line[0] - line[pad:0:-1], line, 2 * line[-1] - line[-2 : -pad - 2 : -1]])
        line = gaussian_filter1d(line, sigma, axis=0)[pad:-pad]
    return line[np.unique(np.linspace(0, len(line) - 1, max(2, int(round(arc[-1] / spacing)) + 1)).round().astype(int))]


class Skin:
    def __init__(self) -> None:
        self.v, self.f = bb.mesh(NAME["VH_F_skin (trunk region)"])[:2]
        self.surface = Surface(self.v, self.f)
        self.corners = self.v[self.f]

    def seen_at(self, x: float, y: float, behind: bool = False) -> np.ndarray | None:
        """The skin seen from the front, or from behind, at (x, y)."""
        t = self.corners
        near = np.nonzero((t[:, :, 0].min(1) <= x) & (t[:, :, 0].max(1) >= x) & (t[:, :, 1].min(1) <= y) & (t[:, :, 1].max(1) >= y))[0]
        a, b, c = t[near, 0], t[near, 1], t[near, 2]
        area = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
        with np.errstate(divide="ignore", invalid="ignore"):
            s = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y - c[:, 1])) / area
            r = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y - c[:, 1])) / area
        ok = (s >= -1e-9) & (r >= -1e-9) & (s + r <= 1 + 1e-9)
        z = (s * a[:, 2] + r * b[:, 2] + (1 - s - r) * c[:, 2])[ok]
        return np.array([x, y, z.min() if behind else z.max()]) if ok.any() else None

    def over(self, line: np.ndarray, sigma: float) -> np.ndarray:
        """A line under the skin, carried to the nearest skin and evened out there."""
        for _ in range(3):
            line = evened(self.surface.query(line)[0], sigma)
        return self.surface.query(line)[0]

    def lifted(self, line: np.ndarray) -> np.ndarray:
        # (the way out is that of the skin around, not of a pore)
        at, _, normal = self.surface.query(line)
        normal = gaussian_filter1d(normal, 1.5, axis=0, mode="nearest")
        return at + OFF_SKIN * normal / np.linalg.norm(normal, axis=1, keepdims=True)


def outside(line: np.ndarray, face: np.ndarray, away: np.ndarray) -> np.ndarray:
    """Whether each point is clear of the face that closes the arm, seen from outside (`away`: from the body to the arm)."""
    centre = face.mean(0)
    normal = np.linalg.svd(face - centre, full_matrices=False)[2][2]
    normal *= np.sign(normal @ away)
    e1 = np.cross(normal, [0.0, 1.0, 0.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(normal, e1)
    flat = lambda p: np.stack([(p - centre) @ e1, (p - centre) @ e2], axis=1)  # noqa: E731
    from matplotlib.path import Path as Outline
    from scipy.spatial import ConvexHull

    rim = flat(face)
    hull = Outline(rim[ConvexHull(rim).vertices])
    return ~(hull.contains_points(flat(line), radius=2.0) & ((line - centre) @ normal < 4.0))


def longest(ok: np.ndarray) -> slice:
    """The longest run of points that are all right."""
    best, start = slice(0, 0), None
    for i, good in enumerate([*ok, False]):
        if good and start is None:
            start = i
        if not good and start is not None:
            best = max(best, slice(start, i), key=lambda s: s.stop - s.start)
            start = None
    return best


def main() -> None:
    layers = json.loads(LAYERS.read_text())
    landmark = {item["id"]: np.array(item["point"]) / MM for item in layers["landmarks"]}
    skin = Skin()
    axis = bb.trunk_axis()
    midline = axis[0]
    armhole = bb.mesh("hra_closure-armhole-left")[0]
    lines: dict[str, tuple[str, str, str, np.ndarray]] = {}

    def add(ident: str, label: str, color: str, note: str, points: np.ndarray) -> None:
        lines[ident] = (label, color, note, points)
        length = np.linalg.norm(np.diff(points, axis=0), axis=1).sum()
        print(f"{label:62s} {length:5.0f} mm  {points[0].round(0)} … {points[-1].round(0)}")

    # ---- anterior axillary fold: lowest point of the pectoralis major at each step from the arm to the chest
    pectoralis = np.vstack([part(f"{name} part of left pectoralis major") for name in ("Clavicular", "Sternocostal", "Abdominal")])
    border = []
    for x in np.arange(pectoralis[:, 0].min() + 4, midline, 4.0):
        band = pectoralis[np.abs(pectoralis[:, 0] - x) < 3]
        if len(band):
            border.append(band[np.argmin(band[:, 1])])
    border = evened(np.array(border), 8.0)
    _, depth, normal = skin.surface.query(border)
    fold = skin.over(border[longest((depth < PALPABLE) & (normal[:, 0] < 0))], 6.0)
    add("prega-axilar-anterior", "Borda inferolateral do peitoral maior (prega axilar anterior)", "#db2777",
        "Limite anterior da axila, da prega à margem lateral da mama; a incisão axilar costuma ficar posterior a ela.", fold[longest(outside(fold, armhole, np.array([-1.0, 0, 0])))])

    # ---- free border of the latissimus: its foremost point at each height, down to the crest it is attached to
    latissimus = part("Left latissimus dorsi")
    latissimus = latissimus[latissimus[:, 0] < midline]
    turn = np.arctan2(latissimus[:, 2] - axis[1], midline - latissimus[:, 0])
    border = []
    for y in np.arange(latissimus[:, 1].max() - 6, latissimus[:, 1].min(), -4.0):
        band = np.nonzero(np.abs(latissimus[:, 1] - y) < 3)[0]
        if len(band):
            border.append(latissimus[band[np.argmax(turn[band])]])
    border = evened(np.array(border), 14.0)
    crest = np.vstack([bb.mesh(item["name"])[0] for item in MANIFEST["meshes"] if item["structure"] == "iliac-crest"])
    crest = crest[crest[:, 0] < midline]
    top_of_crest = np.array([crest[np.linalg.norm(crest[:, [0, 2]] - p[[0, 2]], axis=1) < 12][:, 1].max(initial=-np.inf) for p in border])
    _, _, normal = skin.surface.query(border)
    fold = skin.over(border[longest((border[:, 1] > top_of_crest) & (normal[:, 2] < 0.6) & (normal[:, 0] < 0))], 14.0)
    add("borda-grande-dorsal", "Borda anterior (livre) do grande dorsal", "#7c3aed",
        "Projeção na pele da borda livre do grande dorsal, da prega axilar posterior à crista ilíaca. Referência para retalhos do grande dorsal, TDAP e perfurantes laterais.", fold[longest(outside(fold, armhole, np.array([-1.0, 0, 0])))])

    # ---- bones
    clavicle = part("Left clavicle")
    way = np.linalg.svd(clavicle - clavicle.mean(0), full_matrices=False)[2][0]
    along = (clavicle - clavicle.mean(0)) @ way
    along *= -np.sign(way[0])  # from the sternum to the acromion
    near, depth, _ = skin.surface.query(clavicle)
    ridge = []
    for t in np.arange(along.min() + 3, along.max() - 2, 4.0):  # where the bone lies closest to the skin
        band = np.nonzero(np.abs(along - t) < 4)[0]
        weight = np.exp(-(depth[band] - depth[band].min()) / 1.5)
        ridge.append((near[band] * weight[:, None]).sum(0) / weight.sum())
    add("clavicula", "Clavícula", "#334155", "", skin.over(np.array(ridge), 10.0))
    scapula = part("Left scapula")
    border = []
    for y in np.arange(scapula[:, 1].max() - 2, scapula[:, 1].min(), -4.0):
        band = scapula[np.abs(scapula[:, 1] - y) < 3]
        if len(band):
            border.append(band[np.argmax(band[:, 0])])
    border = evened(np.array(border), 8.0)
    add("margem-medial-escapula", "Margem medial da escápula", "#334155", "", evened(np.array([skin.seen_at(x, y, behind=True) for x, y, _ in border]), 6.0))

    # ---- vertical lines on the front
    def vertical(x: float, top: float, bottom: float) -> np.ndarray:
        points = [skin.seen_at(x, y) for y in np.arange(top, bottom, -1.0)]
        return evened(np.array([p for p in points if p is not None]))

    add("linha-esternal", "Linha esternal mediana", "#334155", "", vertical(midline, landmark["esterno.incisura-jugular"][1], landmark["esterno.xifoide"][1]))
    x = (landmark["clavicula.extremidade-esternal"][0] + landmark["clavicula.extremidade-acromial"][0]) / 2
    cartilages = np.vstack([bb.mesh(item["name"])[0] for item in MANIFEST["meshes"] if item["structure"] in ("chest-wall", "costal-cartilages") and item["sourceName"].startswith("Left")])
    margin = cartilages[(np.abs(cartilages[:, 0] - x) < 4) & (cartilages[:, 2] > axis[1])][:, 1].min()
    middle = clavicle[np.abs(clavicle[:, 0] - x) < 4]
    add("linha-hemiclavicular", "Linha hemiclavicular", "#0f766e", "Vertical pelo ponto médio da clavícula.", vertical(x, middle[:, 1].min(), margin))

    # ---- inframammary fold: the crease of the skin
    breast = bb.Breast("op", axis)
    lo, hi = breast.fold_range
    us = np.arange(lo, hi + 0.5, 2.0)
    vs = np.interp(us, breast.ch.us, breast.fold)
    r = map_coordinates(breast.RS, [(us - bb.U_RANGE[0]) / bb.CELL, (vs - bb.V_RANGE[0]) / bb.CELL], order=1, mode="nearest")
    add("sulco-inframamario", "Sulco inframamário", "#be123c", "A prega da pele sob a mama, medida no modelo.", skin.over(breast.ch.to_model(np.c_[us, vs, r]), 3.0))

    order = [item["id"] for item in layers["markings"] if item["kind"] == "line"]
    order += [ident for ident in lines if ident not in order]
    made = [{"id": ident, "label": lines[ident][0], "kind": "line", "color": lines[ident][1], "points": [[round(float(c) * MM, 5) for c in p] for p in skin.lifted(lines[ident][3])], "note": lines[ident][2]} for ident in order if ident in lines]
    layers["markings"] = made + [item for item in layers["markings"] if item["kind"] != "line"]
    LAYERS.write_text(json.dumps(layers, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(made)} linhas em {LAYERS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
