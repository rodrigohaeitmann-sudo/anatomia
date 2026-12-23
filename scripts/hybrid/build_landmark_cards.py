#!/usr/bin/env python3
"""What the card of every landmark says about it on the model (docs/plano-revisao-modelos.md, 3.3): how deep under the skin
it lies, its vertebral level, the rib or space at its height and the rows of the anatomy check that are about it
(check_landmarks.py, `marks`), with the source of each range. The text of the cards (names, how to find it, why it matters)
is written by hand in src/data/landmarkDetails.ts. Also from where the camera sees every landmark on the bare skeleton, and
every structure among the others (sight.py), for when they are opened by name. And the heights of the vertebral bodies and
the sternal line, from which the app tells the level of any point the user palpates (src/lib/palpation.ts).

Writes src/data/landmarkCards.json; check_landmarks.py fails when it no longer matches the model.
Usage: node scripts/hybrid/decode_model.mjs && python3 scripts/hybrid/build_landmark_cards.py [--keep-cameras]
--keep-cameras: the directions of the file as they are (they take most of the time, and change only with the meshes).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_landmarks as cl  # noqa: E402
import sight  # noqa: E402
from body_reference import MANIFEST, MM, ROOT, SACRAL_LIMITS, body  # noqa: E402

SHOWN_REFERENCES = {k: v for k, v in cl.REFERENCES.items() if k != "Modelo"}
OF_THE_TRUNK = ("escapula.", "clavicula.", "esterno.", "quadril.", "costela", "vertebra.")  # those with a vertebral level


SKELETON = ("axilla", "forearm-bones", "chest-wall", "costal-cartilages", "iliac-crest")
COVERS = ("Superfície", "Fáscias")  # groups that the free mode does not show
AROUND = 90.0  # mm round the anchor of a structure that its camera frames


def cameras(points: np.ndarray) -> tuple[np.ndarray, dict[str, list[float]]]:
    """Where the camera goes for every landmark, on the bare skeleton, and for every structure, with the whole model shown."""
    b, ways = body(), sight.directions()
    skin_point = b.skin.query(points, k=6)[0]
    outwards = skin_point - points
    outwards /= np.maximum(np.linalg.norm(outwards, axis=1, keepdims=True), 1e-9)
    of = lambda ids: b.join([n for i in ids for n in MANIFEST["structures"][i]["meshNames"]])  # noqa: E731
    bones = sight.dense(*of(SKELETON))
    seen_from, before = sight.best_for_points([sight.DepthMap(bones, w) for w in ways], ways, points, outwards)
    print(f"marcos à vista no esqueleto: {(before <= sight.IN_FRONT).sum()} de {len(points)}")
    shown_ids = [i for i, s in MANIFEST["structures"].items() if s["group"] not in COVERS]
    maps = [sight.DepthMap(sight.dense(*of(shown_ids)), w) for w in ways]
    out = {}
    for i in shown_ids:
        surface = sight.dense(*of([i]))
        near = surface[np.linalg.norm(surface - np.array(MANIFEST["structures"][i]["labelAnchor"]) / MM, axis=1) < AROUND]
        way, share = sight.best_for_patch(maps, ways, near if len(near) > 50 else surface)
        out[i] = np.round(way, 2).tolist()
        if share < 0.05:
            print(f"   {i}: coberta pelas outras ({share:.0%} à vista)")
    return seen_from, out


def heights(b) -> dict:
    """Of every vertebral body (top, bottom), of the sacrum and the limits of its vertebrae, and the sternal line (mm)."""
    sacrum = b.source("Sacrum")[0][:, 1]
    return {
        "bodies": [[k, round(b.vertebrae[k]["top"], 1), round(b.vertebrae[k]["bottom"], 1)] for k in b.order],
        "sacrum": [round(float(sacrum.max()), 1), round(float(sacrum.min()), 1)],
        "sacralLimits": SACRAL_LIMITS,
        "sternalLineMm": round(b.sternal_line, 1),
    }


def shown(value):
    """As the card writes it: decimal comma."""
    return re.sub(r"(?<=\d)\.(?=\d)", ",", value) if isinstance(value, str) else value


def main() -> None:
    b = body()
    for part in (cl.levels, cl.midline, cl.breast, cl.abdomen, cl.relations, cl.soft_tissue):
        part()
    ids, points = list(cl.AT), np.array(list(cl.AT.values()))
    depth = b.depth(points)
    old = json.loads(cl.CARDS.read_text()) if "--keep-cameras" in sys.argv[1:] else None
    seen_from, structures = ([old["landmarks"][k]["seenFrom"] for k in ids], old["structures"]) if old else cameras(points)
    out, used = {}, set()
    for k, p, d, way in zip(ids, points, depth, seen_from):
        card = {"depthMm": round(float(d), 1), "level": b.level(float(p[1]), "body"), "seenFrom": np.round(way, 2).tolist()}
        if k.startswith(OF_THE_TRUNK):
            tip = min((v for v in b.vertebrae), key=lambda v: abs(b.vertebrae[v]["tip"][1] - p[1]))
            card["spinous"], card["spinousOffMm"] = tip, round(float(p[1] - b.vertebrae[tip]["tip"][1]))
        if k.startswith("clavicula.") or k in ("esterno.angulo-esternal", "escapula.coracoide"):
            card["sternalLineMm"] = round(abs(float(p[0]) - b.sternal_line))
        rows = [r for r in cl.rows if k in r["marks"]]
        if rows:
            card["checks"] = [{key: shown(r[key]) for key in ("item", "measured", "norm", "ok", "note") if key in r} | {"refs": [x for x in r["refs"] if x in SHOWN_REFERENCES]} for r in rows]
            used.update(x for r in card["checks"] for x in r["refs"])
        out[k] = card
    data = {"version": 1, "source": "scripts/hybrid/build_landmark_cards.py", "references": {k: {"label": v} | ({"url": cl.LINKS[k]} if k in cl.LINKS else {}) for k, v in SHOWN_REFERENCES.items() if k in used}, "levels": heights(b), "landmarks": out, "structures": structures}
    cl.CARDS.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print(f"wrote {cl.CARDS.relative_to(ROOT)}: {len(out)} marcos, {sum('checks' in c for c in out.values())} com conferência")


if __name__ == "__main__":
    main()
