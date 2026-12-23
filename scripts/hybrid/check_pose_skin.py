#!/usr/bin/env python3
"""Skin of the trunk, the axilla and the arm in the arm poses (docs/plano-revisao-modelos.md, 1.1), read back from what
the app loads: the decoded meshes of both variants, src/data/armPoses.json and public/models/hybrid/poses.

In every keyframe of every pose:
  * closed: every border vertex of the line where trunk, arm and the two faces of the axilla meet lies on a border vertex
    of another of them (<= SEAM_MAX_MM): no hole opens;
  * nothing through the skin: the vertices of the posed muscles, bones, vessels, nerves, nodes and fasciae are inside the
    surface made of trunk, arms, axilla and closures. Inside or outside is counted along a line (signed crossings, in
    three directions, the majority), which stays right where the skin folds over itself; how far out is the distance to
    the skin. Limit: OUT_MAX_MM;
  * stretch: length of the edges against rest, p99 of each mesh weighted by their length (<= STRETCH_P99_MAX, per pose).
    The scan has the arm by the side: the hollow of the axilla is folded on itself there and opens as the arm rises, so
    the few centimetres round it stretch far more than skin does (x1.5-2). The limits hold what the model reaches;
  * smooth: of the length of the edges that move, the share where the skin folds SHARP_DEG more than at rest
    (<= SHARP_SHARE), a sharp crease or a rough patch;
  * the skin away from the arm and the open edges at the neck, the thighs and the other arm do not move.

Writes assets/build/checks/pose-skin.json; exits 1 when a limit is exceeded, unless --report.
Usage: node scripts/hybrid/decode_model.mjs && node scripts/hybrid/decode_model.mjs --mobile && python3 scripts/hybrid/check_pose_skin.py
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
from surface import Surface, inside  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "src/data/hybridTorsoManifest.json").read_text())
MM = MANIFEST["landmarks"]["unitsPerMm"]
POSES = json.loads((ROOT / "src/data/armPoses.json").read_text())
OUT = ROOT / "assets/build/checks/pose-skin.json"
VARIANTS = {"desktop": "model-meshes", "mobile": "model-meshes-mobile"}
TRUNK, ARM, CHEST, INNER = "hra_VH_F_skin", "hra_arm-left", "hra_axilla-left-chest", "hra_axilla-left-arm"
SHELL = [TRUNK, ARM, "hra_arm-right", CHEST, INNER, "hra_closure-neck", "hra_closure-thigh-left", "hra_closure-thigh-right"]
DEEP = {"muscle", "bone", "cartilage", "artery", "vein", "nerve", "lymph-node", "fascia"}
SEAM_MAX_MM = 0.1
OUT_MAX_MM = {"desktop": 1.0, "mobile": 2.0}  # the simplified skin of the phone model cuts across by about a millimetre more
STRETCH_P99_MAX = {
    "abducao-90": {TRUNK: 1.9, ARM: 2.0, CHEST: 2.4, INNER: 2.4},
    "flexao-90": {TRUNK: 2.0, ARM: 2.1, CHEST: 2.7, INNER: 2.5},
    "abducao-130": {TRUNK: 2.4, ARM: 2.6, CHEST: 3.2, INNER: 3.3},
}
SHARP_DEG, SHARP_SHARE = 30.0, 0.01
SHARP_MORE = {"flexao-90": 0.03}  # the groove between the arm and the chest, where the skin does fold
STILL_MM = 240.0  # skin farther than this from the arm (mm, rest) does not move


def mesh(variant: str, name: str) -> tuple[np.ndarray, np.ndarray]:
    base = ROOT / f"assets/build/{VARIANTS[variant]}/{name}"
    return np.fromfile(f"{base}.pos.bin", np.float32).reshape(-1, 3).astype(float) / MM, np.fromfile(f"{base}.idx.bin", np.uint32).reshape(-1, 3).astype(np.int64)


def share(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    """Weighted quantile: with the lengths of the edges as weights, the slivers of the simplified meshes do not count
    more than the skin they cover."""
    order = np.argsort(values)
    total = np.cumsum(weights[order])
    return float(values[order][np.searchsorted(total, q * total[-1])])


def border(idx: np.ndarray) -> np.ndarray:
    """Vertices of the edges with one triangle."""
    e = np.sort(np.concatenate([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]]), 1)
    u, n = np.unique(e, axis=0, return_counts=True)
    return np.unique(u[n == 1])


def hinges(pos: np.ndarray, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The pairs of triangles with a common edge, without slivers, and the length of that edge."""
    e = np.sort(np.concatenate([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]]), 1)
    order = np.lexsort(e.T)
    twin = np.nonzero((e[order][1:] == e[order][:-1]).all(1))[0]
    pairs = np.stack([order[twin], order[twin + 1]], 1) % len(idx)
    area = np.linalg.norm(np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]]), axis=1) / 2
    fair = (area[pairs] > 0.05).all(1)
    return pairs[fair], np.linalg.norm(pos[e[order[twin[fair]], 0]] - pos[e[order[twin[fair]], 1]], axis=1)


def folds(pos: np.ndarray, idx: np.ndarray, pairs: np.ndarray) -> np.ndarray:
    """Degrees between the two triangles of each pair."""
    n = np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return np.degrees(np.arccos(np.clip((n[pairs[:, 0]] * n[pairs[:, 1]]).sum(1), -1, 1)))


def check(job: tuple[str, str]) -> dict:
    variant, pose = job
    info = POSES["variants"][variant]
    index = np.fromfile(ROOT / "public" / info["index"].split("?")[0].lstrip("/"), np.uint32)
    stored = {m["name"]: m for m in info["meshes"]}
    raw = np.fromfile(ROOT / "public" / info["poses"][pose]["file"].split("?")[0].lstrip("/"), np.int16)
    per = info["vertices"] * 3
    geometry = {m["name"]: mesh(variant, m["name"]) for m in MANIFEST["meshes"] if m["name"] in SHELL or (m["tissue"] in DEEP and m["name"] in stored)}
    source = {m["name"]: m["sourceName"] for m in MANIFEST["meshes"]}
    borders = {n: border(geometry[n][1]) for n in (TRUNK, ARM, CHEST, INNER)}
    arm_line = cKDTree(geometry[ARM][0][borders[ARM]])
    borders[TRUNK] = borders[TRUNK][arm_line.query(geometry[TRUNK][0][borders[TRUNK]])[0] < 0.1]  # the line of this arm only
    away = arm_line.query(geometry[TRUNK][0])[0]
    open_edge = border(geometry[TRUNK][1])
    still = away > STILL_MM
    still[open_edge[away[open_edge] > 20]] = True
    joint = {n: hinges(*geometry[n]) for n in (TRUNK, ARM, CHEST, INNER)}
    bent = {n: folds(*geometry[n], joint[n][0]) for n in joint}
    result = {"variant": variant, "pose": pose, "frames": []}
    for k in range(POSES["keyframes"]):
        shift = raw[k * per:(k + 1) * per].reshape(-1, 3).astype(float) * POSES["stepMm"]
        posed = {}
        for n, (pos, _) in geometry.items():
            p = pos.copy()
            if n in stored:
                entry = stored[n]
                rows = slice(entry["offset"], entry["offset"] + entry["count"])
                p[index[rows]] += shift[rows]
            posed[n] = p
        seam = 0.0
        for n, rows in borders.items():
            others = np.vstack([posed[o][r] for o, r in borders.items() if o != n])
            seam = max(seam, float(cKDTree(others).query(posed[n][rows])[0].max()))
        stretch = {}
        for n in (TRUNK, ARM, CHEST, INNER):
            pos, idx = geometry[n]
            e = np.vstack([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]])
            rest = np.linalg.norm(pos[e[:, 0]] - pos[e[:, 1]], axis=1)
            now = np.linalg.norm(posed[n][e[:, 0]] - posed[n][e[:, 1]], axis=1)
            moved = np.linalg.norm(posed[n] - pos, axis=1) > 0.5
            ok = (rest > 0.3) & (moved[e[:, 0]] | moved[e[:, 1]])
            ratio = now[ok] / rest[ok]
            stretch[n] = [round(share(ratio, rest[ok], 0.01), 2), round(share(ratio, rest[ok], 0.99), 2), round(float(ratio.max()), 2)]
        moving = {n: (np.linalg.norm(posed[n] - geometry[n][0], axis=1) > 0.5)[geometry[n][1]].any(1)[joint[n][0]].any(1) for n in joint}
        sharp = sum(joint[n][1][moving[n] & (folds(posed[n], geometry[n][1], joint[n][0]) > bent[n] + SHARP_DEG)].sum() for n in joint) / sum(joint[n][1][moving[n]].sum() for n in joint)
        offsets = np.cumsum([0] + [len(posed[n]) for n in SHELL])
        shell_v, shell_f = np.vstack([posed[n] for n in SHELL]), np.vstack([geometry[n][1] + offsets[i] for i, n in enumerate(SHELL)])
        deep = [n for n in geometry if n not in SHELL]
        starts = np.cumsum([0] + [len(posed[n]) for n in deep])
        points = np.vstack([posed[n] for n in deep])
        within = inside(points, shell_v, shell_f)
        loose = np.nonzero(~within)[0]
        out = {}
        if len(loose):
            far = np.abs(Surface(shell_v, shell_f).query(points[loose], k=6)[1])
            owner = np.searchsorted(starts, loose, side="right") - 1
            for o in np.unique(owner):
                d = far[owner == o]
                at = loose[owner == o][np.argmax(d)] - starts[o]
                out[source[deep[o]]] = {"vertices": int((d > 0.25).sum()), "maxMm": round(float(d.max()), 1), "at": posed[deep[o]][at].round().tolist(), "rest": geometry[deep[o]][0][at].round().tolist()}
        result["frames"].append({"seamMm": round(seam, 3), "stretch": stretch, "sharpShare": round(float(sharp), 4), "stillMovedMm": round(float(np.linalg.norm(posed[TRUNK] - geometry[TRUNK][0], axis=1)[still].max()), 2),
                                 "through": dict(sorted(out.items(), key=lambda x: -x[1]["maxMm"]))})
    return result


def main() -> None:
    jobs = [(v, p["id"]) for v in VARIANTS for p in POSES["poses"]]
    with ProcessPoolExecutor(4) as pool:
        results = list(pool.map(check, jobs))
    failures = []
    for r in results:
        limit = OUT_MAX_MM[r["variant"]]
        for k, frame in enumerate(r["frames"]):
            name = f"{r['variant']} {r['pose']} {k + 1}/{len(r['frames'])}"
            through = {n: t for n, t in frame["through"].items() if t["maxMm"] > 0.25}
            print(f"{name}: emenda {frame['seamMm']} mm; esticamento p99 " + ", ".join(f"{n.split('_', 1)[1]} ×{s[1]}" for n, s in frame["stretch"].items())
                  + f"; vincos {100 * frame['sharpShare']:.2f}%; através da pele: {len(through)} estruturas" + (": " + "; ".join(f"{n} {t['maxMm']} mm ({t['vertices']}) em {t['at']}" for n, t in list(through.items())[:6]) if through else ""))
            if frame["seamMm"] > SEAM_MAX_MM:
                failures.append(f"{name}: a pele se abre {frame['seamMm']} mm")
            if frame["stillMovedMm"] > 0.05:
                failures.append(f"{name}: a pele longe do braço se move {frame['stillMovedMm']} mm")
            if frame["sharpShare"] > SHARP_MORE.get(r["pose"], SHARP_SHARE):
                failures.append(f"{name}: {100 * frame['sharpShare']:.2f}% da pele que se move faz vincos")
            for n, t in through.items():
                if t["maxMm"] > limit:
                    failures.append(f"{name}: {n} {t['maxMm']} mm para fora da pele")
            for n, most in STRETCH_P99_MAX[r["pose"]].items():
                if frame["stretch"][n][1] > most:
                    failures.append(f"{name}: {n} estica ×{frame['stretch'][n][1]} (p99)")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}")
    if failures and "--report" not in sys.argv:
        print("FALHOU:\n  " + "\n  ".join(failures[:40]))
        sys.exit(1)
    print("ok" if not failures else f"{len(failures)} limites excedidos (--report)")


if __name__ == "__main__":
    main()
