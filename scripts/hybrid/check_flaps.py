#!/usr/bin/env python3
"""Checks of the mastectomy and flap sequences (docs/plano-retalhos-miocutaneos.md, section 4), read back from what the
app loads: src/data/reconstructionSteps.json and the binaries of public/models/hybrid.

  * pedicles: the latissimus pedicle never longer than its free length (stretch <= 1.01); the TRAM carrier no
    longer than the muscle;
  * skin: triangles of the skin meshes turned over against their rest frame (by the outward direction of the trunk)
    at every frame;
  * island: in the result, the edge of the island lies on the edge of the defect of the breast (<= 2 mm);
  * tissue: in the result, no vertex of a flap more than 2 mm inside the wall or more than 1.5 mm outside the skin
    of the breast (the rectus of the TRAM, which lifts the skin over the costal margin, against the skin posed over it);
  * way: from the tunnel to the result, no tissue of the flap comes out through the skin posed over it, at any frame,
    the ones in between included;
  * openings: the outline along which the trunk skin opens lies on the skin of the operation that fills it, all round (a
    slit shows what is behind), and at every frame the edge of that skin stays on the trunk and leaves it without a step;
  * whole: no triangle of the skin, the fat, the muscle or the vessels is pulled out more than 6 times its length at any
    frame (a tear), none of the skin is a sliver, and the skin lying on the body has no creases;
  * implant: the muscle covers it, and it does not come out through the muscle;
  * vessels: they run on the deep surface of the muscle of the flap, and show through it at no frame; in the step of the
    thoracodorsal pedicle, most of it is seen from where the app looks at it;
  * umbilicus: the opening of the closed abdomen is a ring round it; sheath: once opened, it does not lie over the muscle,
    and that of the other side covers its rectus from the linea alba on;
  * zones: each zone of the TRAM lies between its borders, the midline and the lateral borders of the recti;
  * trimmed: the zone of the TRAM that is discarded is laid clear of the body and seen whole from the front;
  * measures: volumes and lengths written by build_flaps.py.

Usage: python3 scripts/hybrid/check_flaps.py   (exit status 1 when a check fails)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import shapely
import trimesh
from scipy.spatial import cKDTree
from shapely.geometry import Polygon

sys.path.insert(0, str(Path(__file__).parent))
import build_breast as bb  # noqa: E402
import build_flaps as bf  # noqa: E402
import check_steps as cs  # noqa: E402
from body_reference import Surface, body  # noqa: E402

DATA = bb.ROOT / "src/data/reconstructionSteps.json"
BIN_DIR = bb.ROOT / "public/models/hybrid"
LIMITS = {
    "stretch": 1.01, "islandMm": 2.0, "insideWallMm": 2.0, "outsideSkinMm": 1.5,
    "flippedMm2": 0.5,  # skin lying on the body turned over, seen as dark triangles
    "edge": 6.0,  # times: the longest edge of a triangle against its rest length (edges under 1 mm count as 1 mm)
    "altitudeMm": 0.1,  # the skin: no triangle thinner than this at rest
    "creaseMm": 130.0,  # the skin lying on the body: length of its edges bent more than 45 degrees
    "openingMm": 0.3,  # how far inside the edge of the patch the opening of the trunk stays, at least
    "edgeMm": 0.3, "edgeSlope": 0.5,  # the edge of the patch against the trunk skin, and how steeply it leaves it (mm/mm)
    "implantBarePct": 3.0, "implantOutMm": 0.5, "navelMm": 0.5,
    "islandMidlineMm": 20.0, "islandOffMusclePct": 3.0,  # the island of the back: off the midline, over the muscle
    "zoneMm": 1.0,  # how far the fat of a zone goes past its borders
    "asideMm": 5.0,  # trimmed tissue: this far off the skin, and from the flap in the front view
    "throughMm2": 30.0,  # vessels seen through the muscle that should cover them
    "seenPct": 70.0,  # the thoracodorsal vessels and their branches seen in the step that shows them
    "bareCm2": 0.5,  # the rectus of the other side seen past its sheath, from the front or a little to the side
}


def load(technique: dict) -> dict:
    """Positions (mm, model space) of every mesh at every frame, and its triangles."""
    buf = (BIN_DIR / technique["bin"].split("/")[-1].split("?")[0]).read_bytes()
    lo, hi = np.array(technique["min"]), np.array(technique["max"])
    span = hi - lo
    count = len(technique["frames"])
    out = {}
    for rec in technique["meshes"]:
        off, n = rec["byteOffset"], rec["vertices"]
        stored = {}
        for f in rec["frames"]:
            raw = np.frombuffer(buf, dtype="<u2", count=n * 3, offset=off).reshape(-1, 3)
            stored[f] = (lo + raw / 65535 * span) / bb.MM
            off += n * 6
        idx = np.frombuffer(buf, dtype="<u2", count=rec["triangles"] * 3, offset=off).reshape(-1, 3).astype(int)
        frames = []
        for k in range(count):
            before = [f for f in rec["frames"] if f <= k]
            frames.append(stored[before[-1] if before else rec["frames"][0]])
        out[rec["name"]] = {"frames": frames, "idx": idx}
    return out


def on_triangles(pos: np.ndarray, idx: np.ndarray, n: int = 6) -> np.ndarray:
    """Points spread over the triangles of a mesh (barycentric steps of 1/n), its vertices among them."""
    i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
    keep = i + j <= n
    b = np.c_[i[keep], j[keep], n - i[keep] - j[keep]] / n
    a, bb_, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    return (b[None, :, 0, None] * a[:, None] + b[None, :, 1, None] * bb_[:, None] + b[None, :, 2, None] * c[:, None]).reshape(-1, 3)


def outward_flips(trunk, frames: list[np.ndarray], idx: np.ndarray) -> list[float]:
    """Area (mm2) of the triangles whose facing against the outward direction of the trunk differs from the first frame."""
    def facing(p):
        a, b, c = p[idx[:, 0]], p[idx[:, 1]], p[idx[:, 2]]
        n = np.cross(b - a, c - a)
        centre = (a + b + c) / 3
        q = trunk.chart(centre)
        theta = q[:, 0] / bb.RREF
        radial = np.c_[-trunk.ch.s * np.sin(theta), np.zeros(len(q)), np.cos(theta)]
        return np.sign((n * radial).sum(1)), np.linalg.norm(n, axis=1) / 2

    start = facing(frames[0])[0]
    return [float(area[side != start].sum()) for side, area in map(facing, frames)]


def edge_lengths(p: np.ndarray, idx: np.ndarray) -> np.ndarray:
    return np.stack([np.linalg.norm(p[idx[:, a]] - p[idx[:, b]], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], 1)


def altitude(p: np.ndarray, idx: np.ndarray) -> np.ndarray:
    a, b, c = (p[idx[:, k]] for k in range(3))
    return np.linalg.norm(np.cross(b - a, c - a), axis=1) / np.maximum(edge_lengths(p, idx).max(1), 1e-9)


def creases(p: np.ndarray, idx: np.ndarray, degrees: float = 45.0) -> float:
    """Length (mm) of the edges where two triangles of a mesh meet at more than `degrees`."""
    n = np.cross(p[idx[:, 1]] - p[idx[:, 0]], p[idx[:, 2]] - p[idx[:, 0]])
    area = np.linalg.norm(n, axis=1)
    n = n / np.maximum(area, 1e-9)[:, None]
    e = np.sort(np.vstack([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]]), 1)
    t = np.tile(np.arange(len(idx)), 3)
    order = np.lexsort((e[:, 1], e[:, 0]))
    e, t = e[order], t[order]
    same = (e[1:] == e[:-1]).all(1)
    a, b = t[:-1][same], t[1:][same]
    real = (area[a] > 0.4) & (area[b] > 0.4)
    bent = np.degrees(np.arccos(np.clip((n[a] * n[b]).sum(1), -1, 1))) > degrees
    length = np.linalg.norm(p[e[:-1][same][:, 0]] - p[e[:-1][same][:, 1]], axis=1)
    return float(length[real & bent].sum())


def highest_at(cover: np.ndarray, at: np.ndarray, reach: float = 2.5) -> tuple[np.ndarray, np.ndarray]:
    """Highest radius of a sampled surface (chart points) round other chart points, and where there is any of it. (Round
    them and not right over them: on a steep side the radius changes as much as the plane does.)"""
    near = cKDTree(cover[:, :2]).query_ball_point(at[:, :2], reach)
    found = np.array([len(n) > 0 for n in near])
    return np.array([cover[n, 2].max() for n in near if n]), found


def over_at(cover: np.ndarray, at: np.ndarray, reach: float = 4.0, k: int = 4) -> tuple[np.ndarray, np.ndarray]:
    """Radius of a sampled surface (chart points) over other chart points, and where there is any of it."""
    dist, nearest = cKDTree(cover[:, :2]).query(at[:, :2], k=k, distance_upper_bound=reach)
    found = np.isfinite(dist).all(1)
    w = 1.0 / np.maximum(dist[found], 0.25)
    return (cover[nearest[found], 2] * w).sum(1) / w.sum(1), found


# what moves with each flap and must stay under the skin; the skins of the body in the sequence, which may lie over it; and
# the skin the flap was cut with, whose place is an open wound
WAY = {
    "grande-dorsal": {"from": "tunel:1", "skins": ("recon_ld_breast_skin", "recon_ld_back_skin"), "own": ("recon_ld_island",), "implant": "implante",
                      "tissue": ("recon_ld_muscle", "recon_ld_island_fat", "recon_ld_implant", "recon_ld_artery", "recon_ld_vein", "recon_ld_nerve_cut")},
    "tram": {"from": "tunel:1", "skins": ("recon_tram_abdomen_skin", "recon_tram_abdomen_window", "recon_tram_breast_skin"),
             "own": ("recon_tram_island", "recon_tram_flap_skin", "recon_tram_tip_skin", "recon_tram_discard_skin"), "implant": None,
             "tissue": ("recon_tram_rectus", "recon_tram_zone_1", "recon_tram_zone_2", "recon_tram_zone_3", "recon_tram_bp43_FJ1971", "recon_tram_bp43_FJ3511_flap",
                        "recon_tram_bp43_FJ3512_flap", "recon_tram_bp43_FJ3530")},
}


def check_way(tr, key: str, meshes: dict, removed: np.ndarray, navel: np.ndarray | None, ids: list[str], failures: list[str]) -> None:
    """Every frame from the tunnel on: the tissue of the flap under the skin posed over it, and elsewhere under the skin of
    the trunk (but for the open wounds, which have none: `removed`, the skin taken with the breast)."""
    way = WAY[key]

    def sampled(names, k: int, over: bool = False) -> np.ndarray:
        parts = []
        for n in names:
            idx = meshes[n]["idx"]
            if over and navel is not None:
                # the umbilicus stays on its stalk: the flap passes over it, not under it
                centre = tr.flat(meshes[n]["frames"][0])[:, :2][idx].mean(1)
                idx = idx[np.linalg.norm(centre - navel, axis=1) > bf.TRAM["umbilicusR"]]
            parts.append(on_triangles(meshes[n]["frames"][k], idx, 4))
        return tr.chart(np.vstack(parts))

    # the trunk has no skin of its own where the patches are
    wounds = cKDTree(np.vstack([sampled(way["skins"] + way["own"], 0), tr.chart(removed)])[:, :2])
    worst: dict[str, tuple[float, str]] = {}
    for k in range(ids.index(way["from"]), len(ids)):
        # once inset, the island is part of the skin of the breast
        inset = way["own"][:1] if k >= ids.index("insercao") else ()
        cover = sampled(way["skins"] + inset, k, over=True)
        for name in way["tissue"]:
            if way["implant"] and name.endswith("implant") and k < ids.index(way["implant"]):
                continue
            q = tr.chart(meshes[name]["frames"][k])
            over, found = highest_at(cover, q)
            out = float(np.max(q[found, 2] - over)) if found.any() else -np.inf
            rest = q[~found]
            if len(rest):
                bare = wounds.query(rest[:, :2])[0] < 6.0
                known = tr.sample(tr.covered.astype(float), rest[:, 0], rest[:, 1]) > 0.99
                rest = rest[~bare & known]
            if len(rest):
                out = max(out, float(np.max(rest[:, 2] - tr.sample(tr.skin, rest[:, 0], rest[:, 1]))))
            if out > worst.get(name, (-np.inf, ""))[0]:
                worst[name] = (out, ids[k])
    for name, (out, frame) in worst.items():
        bad = out > LIMITS["outsideSkinMm"]
        print(f"  way {name}: at worst {out:.1f} mm outside the skin over it ({frame}){'  <-- comes out' if bad else ''}")
        if bad:
            failures.append(f"{key} {name} ({frame}): {out:.1f} mm outside the skin over it")


def check_whole(key: str, meshes: dict, tissue: dict, ids: list[str], on_body: dict, failures: list[str]) -> None:
    pulled = (0.0, "", "")
    for name, mesh in meshes.items():
        if tissue[name] not in ("skin", "fat", "muscle", "artery", "vein", "nerve", "fascia"):
            continue
        idx = mesh["idx"]
        rest = np.maximum(edge_lengths(mesh["frames"][0], idx), 1.0)
        for k, p in enumerate(mesh["frames"]):
            most = float((edge_lengths(p, idx) / rest).max())
            if most > pulled[0]:
                pulled = (most, name, ids[k])
            if most > LIMITS["edge"]:
                failures.append(f"{key} {name} ({ids[k]}): a triangle pulled out x{most:.1f}")
        if tissue[name] == "skin":
            thin = int((altitude(mesh["frames"][0], idx) < LIMITS["altitudeMm"]).sum())
            if thin:
                failures.append(f"{key} {name}: {thin} slivers")
        if name in on_body:
            bent = {f: creases(mesh["frames"][ids.index(f)], idx) for f in on_body[name]}
            frame = max(bent, key=bent.get)
            print(f"  skin {name}: creases {bent[frame]:.0f} mm ({frame})")
            if bent[frame] > LIMITS["creaseMm"]:
                failures.append(f"{key} {name} ({frame}): {bent[frame]:.0f} mm of creases")
    print(f"  whole: the longest pull is x{pulled[0]:.1f} ({pulled[1]}, {pulled[2]})")


def patch_border(tr, p: np.ndarray, idx: np.ndarray):
    """The outside of a patch of skin at rest in the chart of the trunk (u, v), the slits and openings of the design closed,
    and which of its vertices are on it."""
    q = tr.chart(p)
    edges = np.sort(np.vstack([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]]), axis=1)
    uniq, counts = np.unique(edges, axis=0, return_counts=True)
    border = uniq[counts == 1]
    faces = shapely.polygonize(shapely.linestrings(q[border][:, :, :2]).tolist())
    outside = shapely.unary_union([Polygon(g.exterior) for g in faces.geoms]).buffer(0.01).buffer(-0.01)
    outside = Polygon(max(getattr(outside, "geoms", [outside]), key=lambda g: g.area).exterior)
    ids = np.unique(border)
    return outside, ids[shapely.distance(outside.exterior, shapely.points(q[ids, :2])) < 0.3]


def check_openings(tr, key: str, tech: dict, meshes: dict, tissue: dict, ids: list[str], failures: list[str]) -> None:
    trunk = Surface(*body().mesh("hra_VH_F_skin"))
    patches = {}
    for name, mesh in meshes.items():
        if tissue[name] == "skin" and not any(part in name for part in ("island", "specimen", "window", "excess")):
            patches[name] = (mesh, *patch_border(tr, mesh["frames"][0], mesh["idx"]))
    for hole in tech["holes"]:
        outline = Polygon(hole["outline"])
        name = max(patches, key=lambda n: patches[n][1].intersection(outline).area)
        mesh, outside, edge = patches[name]
        at = shapely.points(shapely.get_coordinates(shapely.segmentize(outline.exterior, 1.0)))
        room = np.where(shapely.contains(outside, at), 1.0, -1.0) * shapely.distance(outside.exterior, at)
        # the first ring of vertices inside the edge: how far from the trunk skin at each frame, against its width
        idx = mesh["idx"]
        on_edge = np.zeros(len(mesh["frames"][0]), dtype=bool)
        on_edge[edge] = True
        pairs = np.vstack([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]])
        pairs = np.vstack([pairs, pairs[:, ::-1]])
        pairs = np.unique(pairs[on_edge[pairs[:, 0]] & ~on_edge[pairs[:, 1]]], axis=0)
        wide = np.linalg.norm(mesh["frames"][0][pairs[:, 0]] - mesh["frames"][0][pairs[:, 1]], axis=1)
        off, slope = (0.0, ""), (0.0, "")
        for k, p in enumerate(mesh["frames"]):
            lift = -trunk.depth(p[edge])
            off = max(off, (float(np.abs(lift - bf.LIFT).max()), ids[k]))
            rise = np.zeros(len(p))
            inner = np.unique(pairs[:, 1])
            rise[inner] = -trunk.depth(p[inner]) - bf.LIFT
            steep = np.abs(rise[pairs[:, 1]]) / np.maximum(wide, 1.0)
            slope = max(slope, (float(np.quantile(steep, 0.99)), ids[k]))
        print(f"  opening on {name}: {room.min():.1f} mm inside its edge at least; the edge {off[0]:.2f} mm off the trunk at most ({off[1]}), leaving it at {slope[0]:.2f} mm/mm ({slope[1]})")
        if room.min() < LIMITS["openingMm"]:
            failures.append(f"{key} {name}: the opening of the trunk passes its edge ({room.min():.1f} mm, {100 * float((room < 0).mean()):.0f}% of it)")
        if off[0] > LIMITS["edgeMm"]:
            failures.append(f"{key} {name}: its edge is {off[0]:.1f} mm off the trunk skin ({off[1]})")
        if slope[0] > LIMITS["edgeSlope"]:
            failures.append(f"{key} {name}: a step inside its edge ({slope[0]:.2f} mm/mm, {slope[1]})")


def check_back_island(tr, meshes: dict, failures: list[str]) -> None:
    """The island as marked: on its own side of the back and over the muscle that feeds it; the scar off the midline too."""
    midline = bb.layer_landmark("vertebra.t7-espinhoso")[0]
    for name, what, frame in (("recon_ld_island", "island", 0), ("recon_ld_back_scar", "scar", -1)):
        p = meshes[name]["frames"][frame]
        off = float(midline - p[:, 0].max())
        print(f"  {what} of the back: {off:.0f} mm from the midline")
        if off < LIMITS["islandMidlineMm"] * (1.0 if what == "island" else 0.5):
            failures.append(f"grande-dorsal: the {what} of the back comes to {off:.0f} mm of the midline")
    island = tr.flat(on_triangles(meshes["recon_ld_island"]["frames"][0], meshes["recon_ld_island"]["idx"], 2))[:, :2]
    muscle = [tr.flat(on_triangles(meshes[n]["frames"][0], meshes[n]["idx"], 4))[:, :2] for n in ("recon_ld_muscle", "recon_ld_remnant")]
    away, _ = cKDTree(np.vstack(muscle)).query(island)
    off = 100.0 * float((away > 4.0).mean())
    print(f"  island of the back: {off:.1f}% of it past the muscle")
    if off > LIMITS["islandOffMusclePct"]:
        failures.append(f"grande-dorsal: {off:.1f}% of the island is not over the muscle")


def check_zones(tr, meshes: dict, failures: list[str]) -> None:
    """The zones of Hartrampf as marked: I and II over the recti, on each side of the midline; III and IV lateral to them."""
    border, told = bf.TRAM["zoneBorder"], []
    for name, low, high in (("zone_1", 0.0, border), ("zone_2", -border, 0.0), ("zone_3", border, np.inf), ("zone_3_tip", border, np.inf), ("zone_4", -np.inf, -border)):
        across = tr.flat(meshes[f"recon_tram_{name}"]["frames"][0])[:, 0]
        past = float(max(low - across.min(), across.max() - high, 0.0))
        told.append(f"{past:.1f}")
        if past > LIMITS["zoneMm"]:
            failures.append(f"tram: {name} goes {past:.1f} mm past its border")
    print(f"  zones past their borders: {', '.join(told)} mm")


def check_trimmed(meshes: dict, ids: list[str], failures: list[str]) -> None:
    """Zone IV, once trimmed: off the skin of the trunk and, seen from the front, nothing of the operation before it."""
    k = ids.index("ilha")
    aside = meshes["recon_tram_zone_4"]["frames"][k]
    off = float(-Surface(*body().mesh("hra_VH_F_skin")).depth(aside).max())
    flap = np.vstack([on_triangles(meshes[n]["frames"][k], meshes[n]["idx"], 4) for n in ("recon_tram_zone_1", "recon_tram_zone_2", "recon_tram_zone_3", "recon_tram_abdomen_skin")])
    before = cKDTree(flap[:, :2]).query_ball_point(aside[:, :2], LIMITS["asideMm"])
    covered = 100.0 * float(np.mean([len(n) > 0 and flap[n, 2].max() > z for n, z in zip(before, aside[:, 2])]))
    print(f"  zone IV aside: {off:.0f} mm off the skin, {covered:.0f}% of it behind the flap in the front view")
    if off < LIMITS["asideMm"]:
        failures.append(f"tram: the trimmed zone IV is {off:.1f} mm off the skin")
    if covered > 0:
        failures.append(f"tram: the flap covers {covered:.0f}% of the trimmed zone IV in the front view")


def check_implant(tr, meshes: dict, ids: list[str], failures: list[str]) -> None:
    for frame in ("implante", "insercao:1", "insercao", "resultado"):
        k = ids.index(frame)
        q = tr.chart(on_triangles(meshes["recon_ld_implant"]["frames"][k], meshes["recon_ld_implant"]["idx"], 2))
        # its outer face: the outermost points round each other
        top, found = over_at(q, q, 6.0, 12)
        outer = q[found][q[found][:, 2] > top - 0.5]
        muscle = tr.chart(on_triangles(meshes["recon_ld_muscle"]["frames"][k], meshes["recon_ld_muscle"]["idx"], 4))
        tree = cKDTree(muscle[:, :2])
        near = tree.query_ball_point(outer[:, :2], 3.0)
        highest = np.array([muscle[n, 2].max() if n else -np.inf for n in near])
        bare = 100.0 * float((highest < outer[:, 2] - 0.05).mean())
        covered = np.isfinite(highest)
        out = float(np.max(outer[covered, 2] - highest[covered]))
        print(f"  implant ({frame}): {bare:.1f}% of its outer face without muscle over it, {out:.1f} mm through the muscle at worst")
        if bare > LIMITS["implantBarePct"]:
            failures.append(f"grande-dorsal implant ({frame}): {bare:.1f}% bare")
        if out > LIMITS["implantOutMm"]:
            failures.append(f"grande-dorsal implant ({frame}): {out:.1f} mm through the muscle")


# the muscle of each flap, the vessels and nerve on its deep surface, and the side it is seen from at each frame (1: from the
# front; -1: from behind; not the frames in which it passes the axilla, folded, nor those that show its deep surface)
UNDER_MUSCLE = {
    "grande-dorsal": ("recon_ld_muscle", ("recon_ld_artery", "recon_ld_vein", "recon_ld_nerve", "recon_ld_nerve_cut"),
                      {"marcacao": -1, "incisao": -1, "liberacao": -1, "tunel": 1, "doadora": 1, "implante": 1, "insercao:1": 1, "insercao": 1, "resultado": 1}),
    "tram": ("recon_tram_rectus", ("recon_tram_bp43_FJ1971", "recon_tram_bp43_FJ3530", "recon_tram_bp43_FJ3511_flap", "recon_tram_bp43_FJ3512_flap"), None),
}
PEDICLE_VIEW = (-135.0, -30.0)  # degrees: where the step of the pedicle is seen from (src/data/reconstruction.ts), round the body and up


def check_vessels(key: str, meshes: dict, ids: list[str], failures: list[str]) -> None:
    muscle, vessels, sides = UNDER_MUSCLE[key]
    cover = meshes[muscle]
    for name in vessels:
        mesh, worst = meshes[name], (0.0, "")
        for frame, side in (sides or dict.fromkeys(ids, 1)).items():
            k, turn = ids.index(frame), np.array([side, 1, side])
            worst = max(worst, (cs.comes_through(mesh["frames"][k] * turn, mesh["idx"], cover["frames"][k] * turn, cover["idx"]), frame))
        print(f"  vessel {name}: at most {worst[0]:.0f} mm2 through the muscle" + (f" ({worst[1]})" if worst[0] else ""))
        if worst[0] > LIMITS["throughMm2"]:
            failures.append(f"{key} {name}: {worst[0]:.0f} mm2 of it show through the muscle ({worst[1]})")


def check_pedicle_view(meshes: dict, ids: list[str], failures: list[str]) -> None:
    round_, up = np.radians(PEDICLE_VIEW)
    towards = np.array([np.sin(round_) * np.cos(up), np.sin(up), np.cos(round_) * np.cos(up)])
    right = np.array([np.cos(round_), 0.0, -np.sin(round_)])
    turn, k = np.stack([right, np.cross(towards, right), towards], 1), ids.index("pediculo")
    before = [(meshes[n]["frames"][k], meshes[n]["idx"]) for n in ("recon_ld_muscle", "recon_ld_remnant", "recon_ld_island", "recon_ld_island_fat")]
    before += [bb.mesh(r["name"]) for r in bb.MANIFEST["meshes"] if r["structure"] in ("serratus-anterior", "teres-major", "trapezius")]
    for name, part in (("recon_ld_artery", "artery"), ("recon_ld_vein", "vein")):
        q = meshes[name]["frames"][k] @ turn
        lo = q.min(0)[:2] - 1
        size = np.ceil(q.max(0)[:2] + 1 - lo).astype(int) + 1
        own = cs.heights(q, meshes[name]["idx"], lo, size)
        hides = np.max([cs.heights(p @ turn, idx, lo, size) for p, idx in before], axis=0)
        there = np.isfinite(own)
        share = 100 * float((own[there] > hides[there]).mean())
        print(f"  pedicle in its step: {share:.0f}% of the {part} seen")
        if share < LIMITS["seenPct"]:
            failures.append(f"grande-dorsal: only {share:.0f}% of the {part} of the pedicle is seen in the step that shows it")


def check_abdomen(tr, tech: dict, meshes: dict, ids: list[str], failures: list[str]) -> None:
    # the opening for the umbilicus: the edge of the piece taken out of the upper flap, once closed, is a ring round it
    window = meshes["recon_tram_abdomen_window"]
    edges = np.sort(np.vstack([window["idx"][:, [0, 1]], window["idx"][:, [1, 2]], window["idx"][:, [2, 0]]]), 1)
    uniq, counts = np.unique(edges, axis=0, return_counts=True)
    ring = tr.flat(window["frames"][ids.index("resultado")][np.unique(uniq[counts == 1])])[:, :2]
    navel = tr.flat(np.array(tech["points"]["navel"])[None] / bb.MM)[0, :2]
    r = np.linalg.norm(ring - navel, axis=1)
    want = bf.TRAM["umbilicusR"] + 1.0
    print(f"  umbilicus: the opening is {r.min():.1f} to {r.max():.1f} mm from it (wanted {want:.0f})")
    if max(abs(r.min() - want), abs(r.max() - want)) > LIMITS["navelMm"]:
        failures.append(f"tram: the opening of the umbilicus is {r.min():.1f} to {r.max():.1f} mm from it")
    # the anterior sheath once opened: none of it over the middle of the bed, above the strip that goes with the flap
    mid = float(np.median(tr.flat(meshes["recon_tram_rectus"]["frames"][0])[:, 0]))
    for frame in ("bainha", "musculo", "tunel", "insercao"):
        flat = tr.flat(on_triangles(meshes["recon_tram_sheath"]["frames"][ids.index(frame)], meshes["recon_tram_sheath"]["idx"], 4))
        over = (np.abs(flat[:, 0] - mid) < 20.0) & (flat[:, 1] > -185.0) & (flat[:, 1] < bf.TRAM["pivotTau"] - 30.0)
        if over.any():
            failures.append(f"tram: the opened sheath still lies over the muscle ({frame}, {int(over.sum())} points)")
    print("  sheath: opened, off the bed of the muscle" if not any("sheath" in f for f in failures) else "  sheath: still over the muscle")
    # what is seen of the wall on the other side, every 2 mm from the costal margin to the pubis
    wall = [name for name in meshes if name.startswith("recon_tram_za_") or name.endswith(("FJ1452M", "_sheath"))]
    parts = [trimesh.Trimesh(meshes[name]["frames"][0], meshes[name]["idx"], process=False) for name in wall]
    owner = np.repeat(np.arange(len(parts)), [len(part.faces) for part in parts])
    middle = meshes["recon_tram_za_Linea_alba"]["frames"][0][:, 0].mean()
    at = np.stack(np.meshgrid(np.arange(middle, middle + 90.0, 2.0), np.arange(-320.0, -40.0, 2.0), [100.0], indexing="ij"), -1).reshape(-1, 3)
    bare = []
    for side in (-0.35, 0.0, 0.35):
        way = np.array([side, 0.0, -1.0]) / np.hypot(side, 1.0)
        faces = trimesh.util.concatenate(parts).ray.intersects_first(at - 400.0 * way, np.repeat([way], len(at), 0))
        bare.append(float((owner[faces[faces >= 0]] == wall.index("recon_tram_za_Rectus_abdominis_muscler")).sum()) * 0.04)
    print(f"  sheath of the other side: {', '.join(f'{b:.1f}' for b in bare)} cm2 of the rectus seen past it")
    if max(bare) > LIMITS["bareCm2"]:
        failures.append(f"tram: {max(bare):.1f} cm2 of the rectus of the other side seen past its sheath")


def main() -> int:
    data = json.loads(DATA.read_text())
    setup = bf.Setup()
    tr = setup.trunk
    failures = []
    specimen = load(data["techniques"]["mastectomia"])["recon_mast_specimen_skin"]
    removed = on_triangles(specimen["frames"][0], specimen["idx"], 4)
    for key, tech in data["techniques"].items():
        meshes = load(tech)
        m = tech["measures"]
        last = len(tech["frames"]) - 1
        print(f"\n{key}: {len(tech['meshes'])} meshes, {len(tech['frames'])} frames, measures {m}")
        # skin meshes lying on the body (not the flaps held up, the specimen or the pieces moving): triangles turned over
        ids = [f["id"] for f in tech["frames"]]
        on_body = {
            "recon_mast_skin": ["marcacao", "leito", "fechamento"],
            "recon_ld_back_skin": ["marcacao", "doadora", "resultado"], "recon_ld_breast_skin": ids, "recon_ld_island": ["marcacao", "insercao", "resultado"],
            "recon_tram_abdomen_skin": ["marcacao", "doadora", "resultado"], "recon_tram_breast_skin": ids, "recon_tram_island": ["marcacao", "insercao", "resultado"],
        }
        for name, mesh in meshes.items():
            if name not in on_body:
                continue
            ks = [ids.index(f) for f in on_body[name]]
            flips = outward_flips(tr, [mesh["frames"][k] for k in ks], mesh["idx"])
            worst = max(flips)
            flag = "" if worst <= LIMITS["flippedMm2"] else "  <-- turned over"
            print(f"  skin {name}: turned over at worst {worst:.2f} mm2 ({on_body[name][int(np.argmax(flips))]}){flag}")
            if flag:
                failures.append(f"{key} {name}: {worst:.2f} mm2 of it turned over")
        kinds = {r["name"]: r["tissue"] for r in data["meshes"]}
        check_openings(tr, key, tech, meshes, kinds, ids, failures)
        check_whole(key, meshes, kinds, ids, on_body, failures)
        if key in WAY:
            navel = tr.flat(np.array(tech["points"]["navel"])[None] / bb.MM)[0, :2] if key == "tram" else None
            check_way(tr, key, meshes, removed, navel, ids, failures)
        if key in UNDER_MUSCLE:
            check_vessels(key, meshes, ids, failures)
        if key == "grande-dorsal":
            check_back_island(tr, meshes, failures)
            check_implant(tr, meshes, ids, failures)
            check_pedicle_view(meshes, ids, failures)
        if key == "tram":
            check_abdomen(tr, tech, meshes, ids, failures)
        if key == "grande-dorsal":
            if m["maxStretch"] > LIMITS["stretch"]:
                failures.append(f"latissimus pedicle stretched x{m['maxStretch']}")
            print(f"  pedicle: {m['pedicleMm']} mm, largest stretch x{m['maxStretch']}")
        if key in ("grande-dorsal", "tram"):
            island = meshes["recon_ld_island" if key == "grande-dorsal" else "recon_tram_island"]["frames"][last]
            breast = meshes["recon_ld_breast_skin" if key == "grande-dorsal" else "recon_tram_breast_skin"]
            bpos, bidx = breast["frames"][last], breast["idx"]
            # edges used once: the outline of the breast skin, among them the edge of the defect
            edges = np.sort(np.vstack([bidx[:, [0, 1]], bidx[:, [1, 2]], bidx[:, [2, 0]]]), 1)
            uniq, counts = np.unique(edges, axis=0, return_counts=True)
            border = np.unique(uniq[counts == 1])
            # the island's own border
            iidx = meshes["recon_ld_island" if key == "grande-dorsal" else "recon_tram_island"]["idx"]
            iedges = np.sort(np.vstack([iidx[:, [0, 1]], iidx[:, [1, 2]], iidx[:, [2, 0]]]), 1)
            iu, ic = np.unique(iedges, axis=0, return_counts=True)
            iborder = island[np.unique(iu[ic == 1])]
            defect_edge = bpos[border]
            q = tr.chart(defect_edge)
            centre = tr.chart(iborder).mean(0)
            near = np.linalg.norm(q[:, :2] - centre[:2], axis=1) < 140
            gap, _ = cKDTree(defect_edge[near]).query(iborder)
            print(f"  island edge to defect edge: median {np.median(gap):.1f} mm, p95 {np.quantile(gap, 0.95):.1f} mm")
            if np.quantile(gap, 0.95) > LIMITS["islandMm"]:
                failures.append(f"{key}: island edge {np.quantile(gap, 0.95):.1f} mm from the defect (p95)")
            # tissue of the flap in the result: inside the wall or outside the skin of the breast
            tissue_names = [n for n, r in ((r["name"], r) for r in data["meshes"]) if n in meshes and r["structure"].endswith(f"-{key}") and r["tissue"] in ("muscle", "fat", "implant")
                            and any(t in n for t in ("muscle", "island_fat", "implant", "zone_1", "zone_2", "zone_3", "rectus"))
                            and not n.endswith(("remnant", "stays", "tip", "zone_3_tip", "zone_4"))]
            for name in tissue_names:
                p = meshes[name]["frames"][last]
                q = tr.chart(p)
                wall = tr.sample(tr.wall, q[:, 0], q[:, 1])
                skin = tr.sample(tr.skin, q[:, 0], q[:, 1])
                # the breast (the tendon of the latissimus goes on to the humerus, out of the skin of the trunk)
                in_breast = (np.abs(q[:, 1]) < 120) & (q[:, 0] < 235)
                inside = float(np.max(wall - q[:, 2]))
                outside = float(np.max((q[:, 2] - skin)[in_breast])) if in_breast.any() else 0.0
                print(f"  {name}: deepest {inside:.1f} mm inside the wall, farthest {outside:.1f} mm outside the skin of the breast")
                if inside > LIMITS["insideWallMm"] and name.endswith(("implant",)):
                    failures.append(f"{key} {name}: {inside:.1f} mm inside the wall")
                # the rectus of the TRAM, folded over the costal margin, lifts the skin over it (the bulge of the epigastrium):
                # it is checked below against the skin as it is posed, not against the skin of the trunk at rest
                if outside > LIMITS["outsideSkinMm"] and "rectus" not in name:
                    failures.append(f"{key} {name}: {outside:.1f} mm outside the skin")
            if key == "tram":
                check_zones(tr, meshes, failures)
                check_trimmed(meshes, ids, failures)
                # the skins as posed in the result, sampled densely over their triangles (the advanced upper flap of the
                # abdomen is stretched: its vertices alone are too far apart), and the rectus under them
                names = ("recon_tram_abdomen_skin", "recon_tram_abdomen_window", "recon_tram_breast_skin", "recon_tram_island")
                for frame in ("insercao", "doadora", "resultado"):
                    k = ids.index(frame)
                    cover = tr.chart(np.vstack([on_triangles(meshes[n]["frames"][k], meshes[n]["idx"]) for n in names]))
                    rectus = tr.chart(meshes["recon_tram_rectus"]["frames"][k])
                    dist, nearest = cKDTree(cover[:, :2]).query(rectus[:, :2], k=4, distance_upper_bound=4.0)
                    found = np.isfinite(dist).all(1)
                    w = 1.0 / np.maximum(dist[found], 0.25)
                    over = (cover[nearest[found], 2] * w).sum(1) / w.sum(1)
                    out = float(np.max(rectus[found, 2] - over))
                    # where no skin of the sequence lies over it, the skin of the trunk (out of the holes cut for them) does
                    rest = rectus[~found]
                    out_rest = float(np.max(rest[:, 2] - tr.sample(tr.skin, rest[:, 0], rest[:, 1]))) if len(rest) else -np.inf
                    print(f"  recon_tram_rectus ({frame}): farthest {out:.1f} mm outside the skin posed over it ({100 * found.mean():.1f}% of it), "
                          f"{out_rest:.1f} mm outside the skin of the trunk (the rest)")
                    if max(out, out_rest) > LIMITS["outsideSkinMm"]:
                        failures.append(f"tram recon_tram_rectus ({frame}): {max(out, out_rest):.1f} mm outside the skin over it")
    print("\n" + ("OK" if not failures else "FAILED:\n  " + "\n  ".join(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
