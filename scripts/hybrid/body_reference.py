"""The decoded model as a body: vertebral levels, the midline, the ribs, the closed skin and the depth of a point under it.

What check_landmarks.py measures the anatomy against, and where build_landmark_cards.py takes the level and the depth of
every landmark from. Coordinates are viewer mm: y up, z anterior, the operative side (the source left) at negative x.
Needs the decoded model (node scripts/hybrid/decode_model.mjs).
"""
from __future__ import annotations

import json
import sys
from functools import cached_property, lru_cache
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surface import Surface, inside  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "src/data/hybridTorsoManifest.json").read_text())
MM = MANIFEST["landmarks"]["unitsPerMm"]  # model units per mm
ORDINALS = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth", "Eleventh", "Twelfth"]
# the skin one sees or touches, and the surfaces that close it (the axilla of the operated side is a fold between trunk and arm)
OUTER = ("hra_VH_F_skin", "hra_arm-left", "hra_arm-right", "hra_axilla-left-chest", "hra_axilla-left-arm")
SHELL = (*OUTER, "hra_closure-neck", "hra_closure-thigh-left", "hra_closure-thigh-right")
# the sacrum of the model, as shares of its height from the top: tubercles of the median crest and lower limits of its vertebrae
SACRAL_TUBERCLES = {"S1": 0.18, "S2": 0.325, "S3": 0.485, "S4": 0.645}
SACRAL_LIMITS = [0.305, 0.44, 0.60, 0.74]


def crossings(p: np.ndarray, f: np.ndarray, start: np.ndarray, way: np.ndarray) -> np.ndarray:
    """Where a line crosses a mesh: distances from its start, in order (less than 0: behind it)."""
    a, e1, e2 = p[f[:, 0]], p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]
    h = np.cross(way, e2)
    det = (e1 * h).sum(1)
    use = np.abs(det) > 1e-12
    a, e1, e2, h, det = a[use], e1[use], e2[use], h[use], det[use]
    s = start - a
    q = np.cross(s, e1)
    u, w = (s * h).sum(1) / det, (q @ way) / det
    return np.sort(((e2 * q).sum(1) / det)[(u >= 0) & (w >= 0) & (u + w <= 1)])


def vertebral_body(p: np.ndarray, f: np.ndarray) -> dict:
    """Top, bottom and centre of the body of a vertebra: between its end plates, on a line through its middle. (The extent of
    the front part of the bone takes in the articular processes and the lips of a tilted body, and neighbours overlapped by
    more than half a vertebra: a level told from it was one too high.)"""
    front = p[:, 2].max()
    near = p[front - p[:, 2] < 12]
    x = float(np.median(near[:, 0]))
    face = near[np.abs(near[:, 0] - x) < 9][:, 1]
    y = float(face.max() + face.min()) / 2
    # from the front of the body to the vertebral canal, then up and down from half way
    through = [h for dx in (-4, 0, 4) for dy in (-3, 0, 3) if len(h := crossings(p, f, np.array([x + dx, y + dy, front + 5.0]), np.array([0.0, 0.0, -1.0]))) >= 2]
    if not through:
        return {"top": float(face.max()), "bottom": float(face.min()), "centre": np.array([x, y, front - 5.0])}
    z = front + 5.0 - float(np.median([(h[0] + h[1]) / 2 for h in through]))
    column = [crossings(p, f, np.array([x + dx, y, z + dz]), np.array([0.0, 1.0, 0.0])) for dx in (-5, 0, 5) for dz in (-3, 0, 3)]
    up, down = [h[h > 0].min() for h in column if (h > 0).any()], [h[h < 0].max() for h in column if (h < 0).any()]
    top, bottom = y + float(np.median(up)) if up else float(face.max()), y + float(np.median(down)) if down else float(face.min())
    return {"top": top, "bottom": bottom, "centre": np.array([x, (top + bottom) / 2, z])}


class Body:
    def __init__(self, directory: str = "model-meshes") -> None:
        self.directory = ROOT / "assets/build" / directory
        self.sources: dict[str, list[str]] = {}
        for m in MANIFEST["meshes"]:
            self.sources.setdefault(m["sourceName"], []).append(m["name"])

    # ---- meshes ------------------------------------------------------------------------------------
    @lru_cache(maxsize=None)
    def mesh(self, name: str) -> tuple[np.ndarray, np.ndarray]:
        """Positions (mm) and triangles of one mesh of the model."""
        base = self.directory / name
        return np.fromfile(f"{base}.pos.bin", np.float32).reshape(-1, 3).astype(float) / MM, np.fromfile(f"{base}.idx.bin", np.uint32).reshape(-1, 3).astype(np.int64)

    def join(self, names) -> tuple[np.ndarray, np.ndarray]:
        parts = [self.mesh(n) for n in names]
        start = np.cumsum([0] + [len(p) for p, _ in parts])
        return np.vstack([p for p, _ in parts]), np.vstack([f + start[i] for i, (_, f) in enumerate(parts)])

    @lru_cache(maxsize=None)
    def source(self, name: str) -> tuple[np.ndarray, np.ndarray]:
        """All the meshes of one source structure (some are split), as one."""
        return self.join(self.sources[name])

    @lru_cache(maxsize=None)
    def surface(self, name: str) -> Surface:
        return Surface(*self.source(name))

    def has(self, name: str) -> bool:
        return name in self.sources

    def distance(self, names, point: np.ndarray) -> float:
        """Distance (mm) from a point to the surface of the nearest of these source structures."""
        return min(float(self.surface(n).locate(point[None], k=6)[1][0]) for n in names)

    # ---- skin --------------------------------------------------------------------------------------
    @cached_property
    def skin(self) -> Surface:
        return Surface(*self.join(OUTER))

    @cached_property
    def shell(self) -> tuple[np.ndarray, np.ndarray]:
        return self.join(SHELL)

    def inside(self, points: np.ndarray) -> np.ndarray:
        return inside(np.atleast_2d(points), *self.shell)

    def depth(self, points: np.ndarray) -> np.ndarray:
        """Distance to the nearest skin (mm), negative outside the body."""
        points = np.atleast_2d(points)
        return np.where(self.inside(points), 1.0, -1.0) * np.abs(self.skin.query(points, k=6)[1])

    # ---- vertebral levels ----------------------------------------------------------------------------
    @cached_property
    def vertebrae(self) -> dict[str, dict]:
        """Of every vertebra, from C3 to L5: top, bottom and centre of the body and the tip of the spinous process; of S1
        to S4, the tubercle of the median crest."""
        names = {f"C{i}": f"{ORDINALS[i - 1]} cervical vertebra" for i in range(3, 8)}
        names |= {f"T{i}": f"{ORDINALS[i - 1]} thoracic vertebra" for i in range(1, 13)}
        names |= {f"L{i}": f"{ORDINALS[i - 1]} lumbar vertebra" for i in range(1, 6)}
        out = {}
        for key, name in names.items():
            p, f = self.source(name)
            out[key] = {**vertebral_body(p, f), "tip": p[np.argmin(p[:, 2])]}
        sacrum, _ = self.source("Sacrum")
        top, bottom = float(sacrum[:, 1].max()), float(sacrum[:, 1].min())
        for key, share in SACRAL_TUBERCLES.items():
            y = top - share * (top - bottom)
            crest = sacrum[(np.abs(sacrum[:, 1] - y) < 5) & (np.abs(sacrum[:, 0] - np.median(sacrum[:, 0])) < 12)]
            out[key] = {"top": y + 12, "bottom": y - 12, "centre": crest.mean(0), "tip": np.array([crest[np.argmin(crest[:, 2])][0], y, crest[:, 2].min()])}
        return out

    @cached_property
    def order(self) -> list[str]:
        return [k for k in self.vertebrae if k[0] != "S"]

    def level(self, y: float, use: str = "body") -> str:
        """Vertebral level of a height: the body it lies at, the disc between two bodies, or the nearest spinous process."""
        v, order = self.vertebrae, self.order
        if use == "tip":
            best = min(v, key=lambda k: abs(v[k]["tip"][1] - y))
            return f"processo espinhoso de {best}"
        sacrum = self.source("Sacrum")[0][:, 1]
        for i, k in enumerate(order):
            if v[k]["bottom"] <= y <= v[k]["top"]:
                return k
            if i + 1 < len(order) and v[order[i + 1]]["top"] < y < v[k]["bottom"]:
                return f"{k}–{order[i + 1]}"
        if sacrum.min() <= y < v["L5"]["bottom"]:
            share = (sacrum.max() - y) / np.ptp(sacrum)
            return f"S{1 + int(np.searchsorted(SACRAL_LIMITS, max(share, 0)))}"
        return "acima de C3" if y > v["C3"]["top"] else "cóccix ou abaixo"

    def offset(self, y: float, target: str, use: str = "body") -> float:
        """Height above (+) or below (-) a level: a spinous process, a disc ("T4–T5") or the centre of a body."""
        v = self.vertebrae
        if use == "tip":
            return y - float(v[target]["tip"][1])
        if "–" in target:
            a, b = target.split("–")
            return y - 0.5 * (v[a]["bottom"] + v[b]["top"])
        return y - float(v[target]["centre"][1])

    # ---- midline and ribs ------------------------------------------------------------------------------
    @cached_property
    def sternal_line(self) -> float:
        """x of the sternal line: the middle of the manubrium, the body and the xiphoid process."""
        return float(np.median([0.5 * (p[:, 0].min() + p[:, 0].max()) for p in (self.source(n)[0] for n in ("Manubrium", "Body of sternum", "Xiphoid process"))]))

    def rib_heights(self, x: float, rib: int, side: str = "Left") -> tuple[float, float] | None:
        """Lowest and highest point of a rib (with its cartilage) on the front of the chest, at a sagittal line x."""
        word, heights = ORDINALS[rib - 1].lower(), []
        for name in (f"{side} {word} rib", f"{side} {word} costal cartilage"):
            if not self.has(name):
                continue
            p, _ = self.source(name)
            q = p[np.abs(p[:, 0] - x) < 8.0]
            if len(q):
                heights.append(q[q[:, 2] > q[:, 2].max() - 25.0][:, 1])
        if not heights:
            return None
        a = np.concatenate(heights)
        return float(a.min()), float(a.max())

    def rib_level(self, x: float, y: float, side: str = "Left", ribs=range(1, 11)) -> tuple[float | None, str]:
        """Rib or intercostal space at a height, along a sagittal line: a number (n for the rib, n + 0.5 for the space
        under it, None past the ribs that reach the line) and its name."""
        spans = [(n, s) for n in ribs if (s := self.rib_heights(x, n, side))]
        for n, (lo, hi) in spans:
            if lo <= y <= hi:
                return float(n), f"{n}ª costela"
        for (n, (lo, _)), (_, (_, below)) in zip(spans, spans[1:]):
            if below < y < lo:
                return n + 0.5, f"{n}º espaço intercostal"
        if spans and y > spans[0][1][1]:
            n, (_, hi) = spans[0]
            return None, f"{(y - hi) / 10:.1f} cm acima da {n}ª costela, a primeira que chega a esta linha"
        return None, "abaixo das costelas desta linha"


@lru_cache(maxsize=2)
def body(directory: str = "model-meshes") -> Body:
    return Body(directory)
