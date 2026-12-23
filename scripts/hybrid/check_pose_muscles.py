#!/usr/bin/env python3
"""Bones and muscles of the shoulder in the arm poses, read back from the files the app loads (every keyframe, desktop).

  * The scapula glides on the thorax: no vertex of it inside a rib (beyond RIB_MM), and the two points of its medial border
    that touch the cage at rest (root of the spine, inferior angle) keep their rest clearance within GLIDE_MM.
  * The other bones of the shoulder do not go into each other by more than JOINT_MM.
  * No muscle is torn: share of the triangles with an edge more than three times its rest length and longer than TORN_MM.
  * The bundles a muscle mesh is made of stay side by side: where two of them touch at rest (TOUCH_MM), the space between
    them grows by SEAM_MM at most (p95 of the points of the seam).
  * No bone comes through a muscle: share of its points more than BONE_MM deeper in a bone than at rest.
  * The layers keep their order (build_poses.COVERS): of the points under a superficial muscle, the share that comes out
    through it (OUT_SHARE), and the share that presses into its deep face by more than LAYER_MM (LAYER_SHARE). What was so
    at rest does not count.

Writes assets/build/checks/pose-muscles.json and exits 1 when a limit is exceeded, unless --report.
Usage: npm run poses:hybrid && python3 scripts/hybrid/check_pose_muscles.py
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
import build_poses as bp  # noqa: E402
from surface import Surface  # noqa: E402

MM = bp.MM
OUT = bp.ROOT / "assets/build/checks/pose-muscles.json"
RIB_MM, GLIDE_MM = 1.0, 2.0
TORN_MM, TORN_SHARE = 8.0, 0.02
TOUCH_MM, SEAM_MM = 3.0, 5.0
# the tendon of the latissimus turns round the teres major, and its bundles fan out there as the arm goes forward
SEAM_WIDER_MM = {"Left latissimus dorsi": 11.0}
BONE_MM, BONE_SHARE = 2.0, 0.03
LAYER_MM, LAYER_SHARE = 3.0, 0.06
OUT_MM, OUT_SHARE = 0.5, 0.01
JOINT_MM = 0.5
BONES = {"Left scapula": bp.S, "Left clavicle": bp.C, "Left humerus": bp.H}


def stored(pose: str) -> dict[str, np.ndarray]:
    """Displacement (model units) of the meshes that move, [keyframes, vertices, 3]."""
    data = json.loads(bp.OUT_JSON.read_text())
    info = data["variants"]["desktop"]
    public = bp.ROOT / "public"
    index = np.fromfile(public / info["index"].split("?")[0], dtype=np.uint32)
    file = info["poses"][pose]["file"].split("?")[0]
    deltas = np.fromfile(public / file, dtype=np.int16).reshape(data["keyframes"], -1, 3) * data["stepMm"] * MM
    out = {}
    for entry in info["meshes"]:
        rows = slice(entry["offset"], entry["offset"] + entry["count"])
        d = np.zeros((data["keyframes"], len(bp.raw_mesh("desktop", entry["name"])[0]), 3))
        d[:, index[rows]] = deltas[:, rows]
        out[entry["name"]] = d
    return out


def edges(pos: np.ndarray, idx: np.ndarray) -> np.ndarray:
    return np.stack([np.linalg.norm(pos[idx[:, a]] - pos[idx[:, b]], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], 1) / MM


def seams(rest: np.ndarray, idx: np.ndarray) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """The places where two bundles of a muscle mesh touch at rest: the vertices of one, all those of the other and the
    distance between them (mm)."""
    wpos, widx, winv = bp.weld(rest, idx)
    piece = bp.pieces_of(len(wpos), widx)[winv]
    size = np.bincount(piece)
    out = []
    for b in np.nonzero(size >= 20)[0]:
        other = np.nonzero(piece == b)[0]
        far = cKDTree(rest[other]).query(rest)[0] / MM
        for a in np.nonzero(size >= 20)[0]:
            near = np.nonzero((piece == a) & (far < TOUCH_MM))[0]
            if a != b and len(near) >= 20:
                out.append((near, other, far[near]))
    return out


def come_through(covers: "bp.Covers", name: str, posed: dict[str, np.ndarray]) -> tuple[int, np.ndarray, np.ndarray]:
    """Of the points under a sheet: how many face it, those pressed into its deep face and those out on its other side."""
    rest, idx = bp.raw_mesh("desktop", name)
    deep, border, first, used, _, under = covers._sheet(name)
    now = posed.get(name, rest)
    points = np.vstack([(posed.get(other, bp.raw_mesh("desktop", other)[0])[c] * w[..., None]).sum(1) for other, c, w, _ in under])
    rows, gap, *_ = covers._gap(now[first[used]], deep, border, points)
    pressed, out = np.zeros(len(points), bool), np.zeros(len(points), bool)
    pressed[rows] = np.concatenate([room for *_, room in under])[rows] - gap > LAYER_MM * MM
    behind = rows[gap < -OUT_MM * MM]
    if len(behind):
        out[behind] = Surface(now, idx).query(points[behind])[1] < -OUT_MM * MM
    return max(len(rows), 1), pressed, out


def check(pose: str) -> dict:
    moves = stored(pose)
    data = json.loads(bp.OUT_JSON.read_text())
    frames = [[np.array(m) for m in mats] for mats in next(p for p in data["poses"] if p["id"] == pose)["frames"]]
    ribs = [Surface(*bp.raw_mesh("desktop", r["name"])) for r in bp.MANIFEST["meshes"] if r["tissue"] == "bone" and "rib" in r["sourceName"] and r["sourceName"].startswith("Left")]
    scapula = bp.BY_SOURCE["Left scapula"]["name"]
    scapula_rest = bp.raw_mesh("desktop", scapula)[0]
    glide = np.stack([bp.landmark(ident) for ident in bp.GLIDING])
    colliders, covers = bp.BoneColliders("desktop"), bp.Covers("desktop")
    solid = {bone: Surface(*bp.by_source("desktop", bone)) for bone in BONES}
    probes = {}
    for bone in BONES:
        pos, idx = bp.by_source("desktop", bone)
        corners, weights = bp.points_on(pos, idx)
        probes[bone] = (pos[corners] * weights[..., None]).sum(1)
    touching = {source: seams(*bp.by_source("desktop", source)) for source in bp.MUSCLES}
    at_rest = {source: come_through(covers, bp.BY_SOURCE[source]["name"], {})[2] for source in bp.COVERS}
    out: dict = {"scapula": [], "joints": [], "muscles": {}}
    for k, mats in enumerate(frames):
        at = scapula_rest + moves[scapula][k]
        depth = np.max([np.where(rib.may_hold(at), rib.query(at)[1], 0) for rib in ribs], axis=0) / MM
        m = mats[bp.S]
        kept = (bp.thorax_clearance(glide @ m[:3, :3].T + m[:3, 3]) - bp.thorax_clearance(glide)) / MM
        out["scapula"].append({"deepestInRibMm": round(float(depth.max()), 2), "glideMm": [round(float(x), 2) for x in kept]})
        joint = {}
        for one, other in (("Left scapula", "Left clavicle"), ("Left humerus", "Left scapula"), ("Left humerus", "Left clavicle")):
            m = np.linalg.inv(mats[BONES[other]]) @ mats[BONES[one]]
            at = probes[one] @ m[:3, :3].T + m[:3, 3]
            near = np.nonzero(solid[other].may_hold(at))[0]
            joint[f"{one[5:]}/{other[5:]}"] = round(float(max(solid[other].query(at[near])[1].max() / MM, 0.0)) if len(near) else 0.0, 2)
        out["joints"].append(joint)
        posed = {name: bp.raw_mesh("desktop", name)[0] + d[k] for name, d in moves.items()}
        for source in bp.MUSCLES:
            name = bp.BY_SOURCE[source]["name"]
            rest, idx = bp.raw_mesh("desktop", name)
            now = posed[name]
            before, after = edges(rest, idx), edges(now, idx)
            torn = ((after > 3 * np.maximum(before, 1)) & (after > TORN_MM)).any(1)
            wide = before > 1
            corners, weights = bp.points_on(rest, idx)
            points, points_rest = (now[corners] * weights[..., None]).sum(1), (rest[corners] * weights[..., None]).sum(1)
            fixed, _ = colliders.push_out(name, points_rest, points, np.arange(len(points)), mats, clearance_mm=0.0)
            sunk = np.linalg.norm(fixed - points, axis=1) / MM
            opened = max((float(np.quantile(cKDTree(now[other]).query(now[own])[0] / MM - far, 0.95)) for own, other, far in touching[source]), default=0.0)
            row = {"tornShare": round(float(torn.mean()), 5), "stretchP99": round(float(np.quantile(after[wide] / before[wide], 0.99)), 2),
                   "inBoneShare": round(float((sunk > BONE_MM).mean()), 5), "seamMm": round(max(opened, 0.0), 1)}
            if source in bp.COVERS:
                facing, pressed, through = come_through(covers, name, posed)
                row["pressedShare"], row["outShare"] = round(float(pressed.sum() / facing), 5), round(float((through & ~at_rest[source]).sum() / facing), 5)
            worst = out["muscles"].setdefault(source, row)
            for key, value in row.items():
                worst[key] = max(worst[key], value)
    return out


def main() -> None:
    report_only = "--report" in sys.argv
    poses = [p["id"] for p in json.loads(bp.OUT_JSON.read_text())["poses"]]
    with ProcessPoolExecutor(3, mp_context=get_context("fork")) as pool:
        report = dict(zip(poses, pool.map(check, poses)))
    failures = []
    for pose, r in report.items():
        for k, s in enumerate(r["scapula"]):
            if s["deepestInRibMm"] > RIB_MM:
                failures.append(f"{pose} {k + 1}/3: escápula {s['deepestInRibMm']} mm dentro de uma costela (limite {RIB_MM})")
            for ident, d in zip(bp.GLIDING, s["glideMm"]):
                if abs(d) > GLIDE_MM:
                    failures.append(f"{pose} {k + 1}/3: {ident} a {d:+.1f} mm da folga de repouso (limite {GLIDE_MM})")
        for k, joint in enumerate(r["joints"]):
            failures += [f"{pose} {k + 1}/3: {pair}: {d} mm um dentro do outro (limite {JOINT_MM})" for pair, d in joint.items() if d > JOINT_MM]
        for source, m in r["muscles"].items():
            for key, limit, text in (("tornShare", TORN_SHARE, "dos triângulos rasgados"), ("inBoneShare", BONE_SHARE, "dos pontos dentro de osso"),
                                     ("pressedShare", LAYER_SHARE, f"dos pontos profundos mais de {LAYER_MM:.0f} mm dentro dele"), ("outShare", OUT_SHARE, "dos pontos profundos por cima dele"),
                                     ("seamMm", SEAM_MM, "mm abertos entre os feixes")):
                if m.get(key, 0) > (SEAM_WIDER_MM.get(source, limit) if key == "seamMm" else limit):
                    value = f"{m[key]:.1f}" if key == "seamMm" else f"{100 * m[key]:.2f}%"
                    failures.append(f"{pose}: {source}: {value} {text}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    print(f"{'pose':12s} escápula: pior em costela, folga dos dois pontos (mm) por quadro")
    for pose, r in report.items():
        print(f"{pose:12s} " + "  ".join(f"{s['deepestInRibMm']:.1f} [{s['glideMm'][0]:+.1f} {s['glideMm'][1]:+.1f}]" for s in r["scapula"]))
    print("pior entre as articulações: " + "; ".join(f"{pose} " + ", ".join(f"{pair} {max(j[pair] for j in r['joints'])}" for pair in r["joints"][0]) for pose, r in report.items()))
    print(f"\n{'músculo':44s} " + " | ".join(f"{pose[:12]:>36s}" for pose in report))
    print(f"{'':44s} " + " | ".join(f"{'rasgo% p99  osso% aperta% sai%  feixe':>36s}" for _ in report))
    for source in bp.MUSCLES:
        cells = []
        for r in report.values():
            m = r["muscles"][source]
            cells.append(f"{100 * m['tornShare']:5.2f} {m['stretchP99']:4.2f} {100 * m['inBoneShare']:5.2f} {100 * m.get('pressedShare', 0):6.2f} {100 * m.get('outShare', 0):5.2f} {m['seamMm']:5.1f}")
        print(f"{source[:44]:44s} " + " | ".join(f"{c:>36s}" for c in cells))
    if failures:
        print("\n" + "\n".join(f"FALHA {f}" for f in failures))
        sys.exit(0 if report_only else 1)
    print("\nposes do braço: a escápula desliza sobre as costelas e os músculos ficam inteiros e na ordem")


if __name__ == "__main__":
    main()
