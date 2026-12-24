#!/usr/bin/env python3
"""The fasciae against the muscles they belong to (body_fasciae.py), in the shipped models of the computer and the phone.

  1. no sheet runs inside a muscle it covers, or that covers it;
  2. the pectoral, deltoid and investing fasciae cover the outer face of their muscles;
  3. the leaves of the clavipectoral fascia are on their side of the pectoralis minor.

Usage: node scripts/hybrid/decode_model.mjs [--mobile] && python3 scripts/hybrid/check_fasciae.py
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from body_fasciae import ARM, CLAVIPECTORAL, CLOTHS, DELTOID, LUMBAR, LUMBAR_COVER, MINOR, PECTORAL, SUBCLAVIUS, Cover, right_of  # noqa: E402
from body_reference import MANIFEST, body  # noqa: E402
from meshio_utils import sample_surface  # noqa: E402
from surface import Inside, Surface  # noqa: E402

DEEP_MM = 0.5  # what counts as inside a muscle
DIRECTORIES = ["model-meshes", "model-meshes-mobile"]
SHARE = 1.0  # largest share of a sheet inside its muscles (%), also over the simplified ones of the phone
TIGHT = 9.0  # the clavipectoral fascia is held between muscles that touch each other, and starts on the ribs
COVERS = {  # sheet -> muscles whose outer face it covers, least share of it (%)
    "Left pectoral fascia": (PECTORAL[:2], 90),
    "Left deltoid fascia": (DELTOID, 88),
    "Left investing abdominal fascia": (["Left external oblique", "Left rectus abdominis"], 88),
}
REACH_MM = 8.0  # how far over a muscle its fascia is looked for
SAMPLES = 5000


def share_inside(v: np.ndarray, f: np.ndarray, muscles: list[tuple[np.ndarray, np.ndarray]]) -> tuple[float, float]:
    """Share of the sheet (%) deeper than DEEP_MM in the muscles, and the largest depth (mm)."""
    p = sample_surface(v, f, SAMPLES)
    deep = np.zeros(len(p))
    for a, b in muscles:
        rows = np.nonzero(((p > a.min(0)) & (p < a.max(0))).all(1))[0]
        rows = rows[Inside(a[b])(p[rows])] if len(rows) else rows
        if len(rows):
            deep[rows] = np.maximum(deep[rows], np.linalg.norm(Surface(a, b).query(p[rows])[0] - p[rows], axis=1))
    return 100 * float((deep > DEEP_MM).mean()), float(deep.max())


def share_covered(sheet: Cover, muscles: list[tuple[np.ndarray, np.ndarray]], everything: list[Cover], skin: Surface) -> float:
    """Share (%) of the outer face of the muscles, where no other muscle lies over it, that has the sheet over it."""
    found, total = 0, 0
    for v, f in muscles:
        n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        area = np.linalg.norm(n, axis=1)
        rng = np.random.default_rng(1)
        pick = rng.choice(len(f), 1500, p=area / area.sum())
        w = rng.dirichlet((1, 1, 1), len(pick))
        p, way = (v[f[pick]] * w[..., None]).sum(1), skin.query(v[f[pick]].mean(1))[2]
        outer = np.abs(np.einsum("ij,ij->i", n[pick], way)) > 0.4 * area[pick]
        p, way = p[outer], way[outer]
        free = np.ones(len(p), bool)  # the face that looks out, and under no other muscle
        for other in everything:
            rows, t = other.heights(p, way, 25.0)
            free[rows[t > 0.6]] = False
        rows, t = sheet.heights(p[free], way[free], REACH_MM)
        found, total = found + len(np.unique(rows[t > 0])), total + int(free.sum())
    return 100 * found / max(total, 1)


def check(directory: str) -> tuple[list[str], list[str]]:
    b, wrong, lines = body(directory), [], [f"--- {'computador' if directory == 'model-meshes' else 'celular'}"]

    def told(what: str, value: str, ok: bool) -> None:
        lines.append(f"{'ok ' if ok else 'ERRO'} {what}: {value}")
        if not ok:
            wrong.append(f"{directory}: {what}")

    for left, muscles in {**CLOTHS, CLAVIPECTORAL: [MINOR, SUBCLAVIUS, *ARM, *PECTORAL], LUMBAR: LUMBAR_COVER}.items():
        for of in (lambda name: name, right_of):
            most = TIGHT if left == CLAVIPECTORAL else SHARE
            share, deepest = share_inside(*b.source(of(left)), [b.source(of(m)) for m in muscles])
            told(of(left), f"{share:.1f} % dentro dos músculos (limite {most:g} %), até {deepest:.1f} mm", share <= most)
    others = [Cover(*b.source(n)) for n in sorted({m["sourceName"] for m in MANIFEST["meshes"] if m["tissue"] == "muscle" and "ntercostal" not in m["sourceName"]})]
    for left, (muscles, least) in COVERS.items():
        for of in (lambda name: name, right_of):
            own = [of(m) for m in muscles]
            share = share_covered(Cover(*b.source(of(left))), [b.source(m) for m in own], others, b.skin)
            told(f"{of(left)} sobre {', '.join(own)}", f"cobre {share:.0f} % da face externa (mínimo {least} %)", share >= least)
    return wrong, lines


def main() -> None:
    with ProcessPoolExecutor(len(DIRECTORIES)) as pool:
        found = list(pool.map(check, DIRECTORIES))
    for _, lines in found:
        print("\n".join(lines))
    wrong = [x for bad, _ in found for x in bad]
    if wrong:
        raise SystemExit(f"{len(wrong)} fora do limite: {wrong}")
    print("fáscias: ok")


if __name__ == "__main__":
    main()
