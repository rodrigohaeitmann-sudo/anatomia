#!/usr/bin/env python3
"""Vessels and nerves of the operated side at rest, against every muscle, bone and cartilage of the model the app loads.

Of the course of each one, how much runs deeper than DEEP_MM inside something it neither supplies nor pierces
(body_courses.ENTERS): at most LENGTH_MM of it, and SHARE of all of them together. Where the muscles leave no room between
them, a vessel may lie sunk in one by less than that. The branches of the thoracodorsal and lateral pectoral nerves run in the
muscles they supply (SUPPLIES); that they stay under the outer face of these, and on which side of a muscle the others run,
is checked in check_landmarks.py.

Writes assets/build/checks/courses.json and exits 1 when a limit is exceeded, unless --report.
Usage: node scripts/hybrid/decode_model.mjs && python3 scripts/hybrid/check_courses.py [--report]
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from body_courses import ENTERS, MAJOR, TUBES, matches  # noqa: E402
from body_reference import MANIFEST, ROOT, body  # noqa: E402
from pose_tubes import STEP_MM, Skeleton  # noqa: E402
from surface import Surface, within  # noqa: E402

OUT = ROOT / "assets/build/checks/courses.json"
DEEP_MM = 1.5
LENGTH_MM = 12.0
SHARE = 0.01
SUPPLIES = [(r"lateral pectoral nerve|Pectoral branch", MAJOR), (r"thoracodorsal nerve", r"latissimus")]


def ours(m: dict) -> bool:
    """Not the mirrored side, which copies this one with fewer triangles."""
    return not m["name"].startswith("mirror") and not m["sourceName"].startswith("Right ") and " right " not in m["sourceName"]


def sections(name: str) -> tuple[np.ndarray, np.ndarray]:
    """Places of the sections of a tube and their lengths."""
    v, f = body().mesh(name)
    part = Skeleton(v, f)
    length = np.zeros(len(part.pos))
    each = np.linalg.norm(part.pos[part.edges[:, 0]] - part.pos[part.edges[:, 1]], axis=1)
    np.add.at(length, part.edges.ravel(), np.repeat(each / 2, 2))
    return part.pos, np.where(length > 0, length, STEP_MM)


def depth(name: str, p: np.ndarray) -> np.ndarray:
    """How deep points are inside a mesh (mm, 0 outside)."""
    v, f = body().mesh(name)
    if np.einsum("ij,ij->", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])) < 0:
        f = f[:, ::-1]
    out = np.zeros(len(p))
    near = np.nonzero(((p > v.min(0)) & (p < v.max(0))).all(1))[0]
    if len(near):
        far = np.abs(Surface(v, f).query(p[near])[1])
        near, far = near[far > DEEP_MM], far[far > DEEP_MM]
        out[near] = np.where(within(p[near], v[f]), far, 0.0) if len(near) else 0.0
    return out


def main() -> None:
    meshes = [m for m in MANIFEST["meshes"] if ours(m)]
    tubes = [m for m in meshes if m["tissue"] in TUBES]
    solids = [m for m in meshes if m["tissue"] in ("muscle", "bone", "cartilage")]
    with ProcessPoolExecutor(mp_context=get_context("fork")) as pool:
        parts = list(pool.map(sections, [m["name"] for m in tubes], chunksize=4))
        p = np.vstack([a for a, _ in parts])
        deep = list(pool.map(depth, [m["name"] for m in solids], [p] * len(solids)))
    start = np.cumsum([0] + [len(a) for a, _ in parts])
    rows, total, wrong = [], 0.0, 0.0
    for i, (m, (_, length)) in enumerate(zip(tubes, parts)):
        d = np.zeros(len(length))
        within_of: dict[str, float] = {}
        for solid, found in zip(solids, deep):
            if matches(ENTERS + SUPPLIES, m["sourceName"], solid["sourceName"]):
                continue
            here = found[start[i]:start[i + 1]]
            if (here > 0).any():
                within_of[solid["sourceName"]] = round(float(length[here > 0].sum()), 1)
            d = np.maximum(d, here)
        total += length.sum()
        wrong += length[d > 0].sum()
        if (d > 0).any():
            rows.append({"tube": m["sourceName"], "insideMm": round(float(length[d > 0].sum()), 1), "deepestMm": round(float(d.max()), 1), "in": within_of})
    rows.sort(key=lambda r: -r["insideMm"])
    failed = [r for r in rows if r["insideMm"] > LENGTH_MM]
    result = {"tubes": len(tubes), "courseMm": round(total), "insideMm": round(wrong, 1), "limits": {"deepMm": DEEP_MM, "lengthMm": LENGTH_MM, "share": SHARE}, "rows": rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(f"{len(tubes)} vasos e nervos, {total / 1000:.1f} m de trajeto: {wrong:.0f} mm ({wrong / total:.2%}) a mais de {DEEP_MM} mm dentro do que não atravessam")
    for r in rows[:15]:
        print(f"  {'FALHA' if r in failed else 'ok':6s}{r['tube'][:56]:58s}{r['insideMm']:5.1f} mm, até {r['deepestMm']:.1f} mm, em {', '.join(r['in'])[:110]}")
    if (failed or wrong > SHARE * total) and "--report" not in sys.argv:
        raise SystemExit("vasos ou nervos dentro de músculos ou ossos que não atravessam")


if __name__ == "__main__":
    main()
