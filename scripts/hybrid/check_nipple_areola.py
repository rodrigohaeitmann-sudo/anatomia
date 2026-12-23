#!/usr/bin/env python3
"""Checks of the nipple-areola complex (nipple_areola.py), read back from what the app loads.

  * on the skin: at rest and in the five states of the breast, on both sides, the border of the nipple lies just under the
    skin (no gap, no step), the plate of the areola lies wholly under it, and the nipple is as tall as its scale says: the
    skin stretches, the nipple does not;
  * ducts: in every state they go into the nipple through its neck and stay under the plate of the areola round it;
  * sizes: the areola at rest against the published mean, and in every surgical case the painted areola is the one the plan
    of the operation measures;
  * operations: in every key frame of every mammaplasty the nipple stands on the disc of the new areola and keeps its shape.

Usage: node scripts/hybrid/decode_model.mjs && python3 scripts/hybrid/check_nipple_areola.py   (exit status 1 when one fails)
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_breast as bb  # noqa: E402
import nipple_areola as na  # noqa: E402
from check_steps import load  # noqa: E402
from surface import Surface  # noqa: E402

LIMITS = {
    "borderMm": (0.4, 1.9),  # the border of the nipple under the skin, as deep as the plate or deeper
    "plateMm": 0.3,  # the plate under the skin, at least
    "ductsMm": 1.2,  # the ducts under the skin past the neck of the nipple, at least
    "ductsDeepMm": 45.0,  # as far behind the areola as they are looked at (further back the skin round the nipple is not the nearest)
    "heightPct": 6.0,  # the height of the nipple against that at rest times its scale
    "areolaCm": (3.0, 5.0),  # at rest: the mean of 600 breasts is 4.0 cm (Sanuki, Fukuma and Uchida 2009)
    "nippleWidthCm": (0.9, 1.7),  # mean 1.3 cm
    "nippleHeightCm": (0.5, 1.3),  # mean 0.9 cm
    "discMm": (0.4, 1.9),  # the border of the nipple under the disc of an operation
    "shapeMm": 0.5,  # the shape of what stands over it: furthest any vertex goes from the rigid motion that fits best
}
BORDER = slice(0, na.NIPPLE_SECTORS)  # the first ring of the nipple is its border


def shipped_complex(side: dict) -> na.Complex:
    """The complex as the app reads it: breastModel.json and breast-chart.bin."""
    nac, raw = side["nac"], (bb.ROOT / "public/models/hybrid/breast-chart.bin").read_bytes()
    count = (nac["rings"] + 1) * nac["sectors"]
    heights = np.frombuffer(raw, "<i2", count * len(nac["centre"]), nac["byteOffset"]).reshape(-1, nac["rings"] + 1, nac["sectors"]) * nac["step"]
    return na.Complex([na.Frame(np.array(c), np.array(a).reshape(3, 3), r, s, h) for c, a, r, s, h in zip(nac["centre"], nac["axes"], nac["radius"], nac["scale"], heights)])


def on_skin(side: str) -> tuple[list[str], list[str]]:
    model, lines, failed = json.loads(bb.OUT_JSON.read_text()), [], []
    complex_ = shipped_complex(model["sides"][side])
    breast = bb.Breast(side, bb.trunk_axis())
    skin, faces = na.patch(*bb.mesh(bb.SKIN), np.array(na.NIPPLE_TIP[side]))
    places = [skin] + [breast.ch.to_model(q) for q in bb.deform(breast, breast.ch.to_chart(skin))]
    nipple, plate = (bb.mesh(bb.NAC_MESHES[side][part])[0] for part in ("nipple", "areola"))
    # (the app reads which meshes go with the nipple, and within which reach, from breastModel.json)
    ducts = np.vstack([bb.mesh(name)[0] for name in model["sides"][side]["nac"]["ducts"]])
    if tuple(model["sides"][side]["nac"]["gathered"]) != na.GATHERED:
        failed.append(f"{side}: breastModel.json junta os ductos em {model['sides'][side]['nac']['gathered']} mm, o desenho em {na.GATHERED}")
    # the decoded mesh keeps the vertices, not their order: the border is the ring furthest from the axis
    at_rest = depth_under(places[0], faces, complex_.frames[0], nipple)
    out = np.hypot(*complex_.frames[0].local(nipple)[:, :2].T)
    border, tall = out > na.PROFILE[:2, 0].mean() * complex_.frames[0].scale, -float(at_rest.min())
    for k, (name, place) in enumerate(zip(na.STATE_IDS, places)):
        frame = complex_.frames[k]
        under = depth_under(place, faces, frame, complex_.carry(nipple, "nipple", k))
        plate_under = depth_under(place, faces, frame, complex_.carry(plate, "areola", k))
        low, high, height = float(under[border].min()), float(under[border].max()), -float(under.min())
        lines.append(f"{side} {name}: aréola de {2 * frame.radius / 10:.1f} cm, mamilo de {height:.1f} mm; borda do mamilo {low:.2f} a {high:.2f} mm e placa {plate_under.min():.2f} mm ou mais sob a pele")
        if low < LIMITS["borderMm"][0] or high > LIMITS["borderMm"][1]:
            failed.append(f"{side} {name}: borda do mamilo de {low:.2f} a {high:.2f} mm sob a pele")
        if plate_under.min() < LIMITS["plateMm"]:
            failed.append(f"{side} {name}: placa da aréola a {plate_under.min():.2f} mm da pele")
        through = ducts if k == 0 else bb.ducts_in(breast, complex_, ducts, k)
        local = frame.local(through)
        beside = np.hypot(local[:, 0], local[:, 1])
        round_it = (beside > na.DUCT_NECK[1] * frame.scale) & (beside < 1.3 * frame.radius) & (local[:, 2] > -LIMITS["ductsDeepMm"])
        covered = float(depth_under(place, faces, frame, through[round_it]).min())
        lines[-1] += f"; ductos {covered:.1f} mm ou mais"
        if covered < LIMITS["ductsMm"]:
            failed.append(f"{side} {name}: ducto a {covered:.1f} mm da pele ao lado do mamilo")
        wanted = tall * frame.scale / complex_.frames[0].scale
        if abs(height / wanted - 1) * 100 > LIMITS["heightPct"]:
            failed.append(f"{side} {name}: mamilo de {height:.1f} mm, esperado {wanted:.1f}")
    # sizes at rest: the width at half height
    frame = complex_.frames[0]
    local = frame.local(nipple)
    body = np.abs(-at_rest - tall / 2) < 0.8
    width = 2 * float(np.hypot(*local[body][:, :2].T).mean())
    for what, value, key in (("aréola", 2 * frame.radius, "areolaCm"), ("largura do mamilo", width, "nippleWidthCm"), ("altura do mamilo", tall, "nippleHeightCm")):
        lo, hi = LIMITS[key]
        lines.append(f"{side}: {what} em repouso {value / 10:.1f} cm (faixa {lo} a {hi})")
        if not lo <= value / 10 <= hi:
            failed.append(f"{side}: {what} de {value / 10:.1f} cm")
    return lines, failed


def depth_under(v: np.ndarray, f: np.ndarray, frame: na.Frame, points: np.ndarray) -> np.ndarray:
    """How far under the skin every point is (mm, negative over it)."""
    surface = Surface(v, f)
    ahead = surface.depth((frame.c + 30 * frame.outward)[None])[0]
    return surface.depth(points) * (1.0 if ahead < 0 else -1.0)


def in_operation(job: tuple[str, dict, str, float]) -> tuple[list[str], list[str]]:
    key, technique, case, units = job
    meshes, failed = load(technique, units), []
    nipple, disc = meshes["nipple"][0], meshes["areola"]
    # the skirt follows the curve of the disc; what stands over it is the body
    body = np.ones(len(nipple[0]), bool)
    polar = na.nipple_local()[0]
    body[polar[:, 2] < na.STANDS_MM + 0.05] = False
    first = nipple[0][body] - nipple[0][body].mean(0)
    low, high, loose = np.inf, -np.inf, 0.0
    for points, place in zip(nipple, disc[0]):
        # over the disc: its centre is the first vertex, its rings follow
        centre = points[BORDER].mean(0)
        surface = Surface(place, disc[1])
        ahead = surface.depth((centre + 3 * (points.mean(0) - centre))[None])[0]
        under = surface.depth(points[BORDER]) * (1.0 if ahead < 0 else -1.0)
        low, high = min(low, float(under.min())), max(high, float(under.max()))
        moved = points[body] - points[body].mean(0)
        u, _, vt = np.linalg.svd(first.T @ moved)
        turn = u @ np.diag([1, 1, np.sign(np.linalg.det(u @ vt))]) @ vt
        loose = max(loose, float(np.linalg.norm(first @ turn - moved, axis=1).max()))
    now, planned = na.AREOLA_MM[case], technique["measures"]["areolaNowMm"]
    if low < LIMITS["discMm"][0] or high > LIMITS["discMm"][1]:
        failed.append(f"{key}: borda do mamilo de {low:.2f} a {high:.2f} mm sob a nova aréola")
    if loose > LIMITS["shapeMm"]:
        failed.append(f"{key}: o mamilo se deforma {loose:.1f} mm")
    if abs(now - planned) > 0.05:
        failed.append(f"{key}: aréola de {planned} mm no plano e de {now} mm na pele")
    return [f"{key}: mamilo sobre a nova aréola em {len(nipple)} quadros (borda {low:.2f} a {high:.2f} mm sob ela), forma mantida em {loose:.2f} mm"], failed


def main() -> None:
    units = bb.MANIFEST["landmarks"]["unitsPerMm"]
    jobs = []
    for path in sorted((bb.ROOT / "src/data").glob("mammaplastySteps*.json")):
        data = json.loads(path.read_text())
        jobs += [(key, technique, data["case"], units) for key, technique in data["techniques"].items()]
    failed: list[str] = []
    with ProcessPoolExecutor(max_workers=3) as pool:
        for lines, wrong in [*pool.map(on_skin, ("op", "contra")), *pool.map(in_operation, jobs)]:
            print("\n".join(lines), flush=True)
            failed += wrong
    print("\n".join(f"FALHA: {line}" for line in failed) or "ok")
    sys.exit(1 if failed or not jobs else 0)


if __name__ == "__main__":
    main()
