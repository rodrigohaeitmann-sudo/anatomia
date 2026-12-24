#!/usr/bin/env python3
"""Vessels and nerves in the arm poses (docs/plano-pele-habito-vasos.md, phases A and H).

For every pose (last keyframe, desktop variant) and every vessel and nerve of the operated side:
  * share of vertices that stay put (< 0.5 mm) and share of the limb beyond the elbow that stays put;
  * largest displacement;
  * stretch of the mesh edges (p99 and largest), the measure of a part left behind while the rest moves.
For the nerves of the arm and the cords, where they lie within SHEATH_MM of the axillary or brachial artery at rest: how much
farther from it the pose takes them (AWAY_MAX_MM). In the body they share its sheath; shared between the bones of the chest
and of the arm, they would hang in loops across the axilla (36 mm away, before they were carried by the artery).
For every joint of two vessels or of two nerves (their surfaces meet at rest, within JOINED_MM): how far it opens in the pose
(OPENED_MAX_MM). A cord must not come off its trunk, nor a branch off its vessel.
And, for the schematic branches of the breast that follow their source vessel (`follow` in breastAnatomy.json):
the source vertex nearest the root must lie within ROOT_GAP_MAX_MM of it.

Limits: STRETCH_P99_MAX, STRETCH_MAX, no static vertex of the limb beyond the elbow (within LIMB_RADIUS_MM of the
humeral axis carried past the elbow: the vessels of the trunk wall below that level stay with the thorax on purpose).
The limits guard against regressions. Two targets are reported: x1.6 (p99) and x4 (largest), and the x1.15 (p99) of
docs/plano-revisao-modelos.md, 2.7, which a few short trunks at the root of the neck and of the arm do not reach. Writes
assets/build/checks/poses.json and exits 1 when a limit is exceeded, unless --report.
Usage: npm run poses:hybrid && python3 scripts/hybrid/check_pose_followers.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from pose_tubes import TubeNetwork, strangers

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "src/data/hybridTorsoManifest.json").read_text())
MM = MANIFEST["landmarks"]["unitsPerMm"]
POSES = json.loads((ROOT / "src/data/armPoses.json").read_text())
ANATOMY = json.loads((ROOT / "src/data/breastAnatomy.json").read_text())
OUT = ROOT / "assets/build/checks/poses.json"
STRETCH_P99_MAX = 2.0
STRETCH_MAX = 3.5
TARGET_P99, TARGET_MAX = 1.6, 4.0  # the first plan's target, reported
CLOSE_P99 = 1.15  # that of the second
LIMB_RADIUS_MM = 60.0
ROOT_GAP_MAX_MM = 3.0
STATIC_MM = 0.5
MIN_EDGE_MM = 0.3
ARTERY = re.compile(r"^Left (axillary|brachial) artery")
BUNDLE = re.compile(r"cord of left brachial|^Left (median|ulnar|radial|musculocutaneous) nerve")
SHEATH_MM = 30.0
AWAY_MAX_MM = 15.0
JOINED_MM = 1.0
OPENED_MAX_MM = 1.5


def mesh(name: str) -> tuple[np.ndarray, np.ndarray]:
    pos = np.fromfile(ROOT / f"assets/build/model-meshes/{name}.pos.bin", dtype=np.float32).reshape(-1, 3).astype(np.float64) / MM
    idx = np.fromfile(ROOT / f"assets/build/model-meshes/{name}.idx.bin", dtype=np.uint32).reshape(-1, 3).astype(np.int64)
    return pos, idx


class Joints:
    """Where the vessels, or the nerves, meet at rest: pairs of sections (pose_tubes.py) whose surfaces touch."""

    def __init__(self, geometry: dict[str, tuple[np.ndarray, np.ndarray]], tissue: dict[str, str], called: dict[str, str]):
        self.network = TubeNetwork(geometry, tissue)
        names = self.network.names
        owner = np.concatenate([np.full(len(self.network.parts[n].pos), i) for i, n in enumerate(names)])
        near = {k: {k} for k in range(len(owner))}
        for a, b in self.network.edges:
            near[a].add(b)
            near[b].add(a)
        self.pairs = []
        for a, b in self.network.ties:
            first, second = names[owner[a]], names[owner[b]]
            if strangers(called[first], called[second]):
                continue
            rows = [np.nonzero(np.isin(self.network.parts[n].section + self.network.start[n], list(near[k])))[0] for n, k in ((first, a), (second, b))]
            self.pairs.append((first, second, *rows))
        self.rest = self.gaps({n: geometry[n][0] for n in names})
        self.met = self.rest < JOINED_MM

    def gaps(self, places: dict[str, np.ndarray]) -> np.ndarray:
        """Between the two surfaces of every pair, with the vertices at `places`."""
        fine = {}
        for name, part in self.network.parts.items():
            at = np.zeros_like(part.rest)
            at[part.inverse] = places[name]
            fine[name] = part.to_fine @ at
        return np.array([cKDTree(fine[b][rb]).query(fine[a][ra])[0].min() for a, b, ra, rb in self.pairs])

    def opened(self, places: dict[str, np.ndarray]) -> list[tuple[float, str, str]]:
        more = np.where(self.met, self.gaps(places) - self.rest, 0.0)
        return [(float(more[k]), *self.pairs[k][:2]) for k in np.argsort(-more)]


def main() -> None:
    info = POSES["variants"]["desktop"]
    index = np.fromfile(ROOT / "public" / info["index"].lstrip("/"), dtype=np.uint32)
    stored = {m["name"]: m for m in info["meshes"]}
    keyframes, step = POSES["keyframes"], POSES["stepMm"]
    joints = {k: np.array(v) / MM for k, v in POSES["joints"].items() if isinstance(v, list) and len(v) == 3}
    gh, elbow = joints.get("gh"), joints.get("elbow")
    axis = (elbow - gh) / np.linalg.norm(elbow - gh) if gh is not None and elbow is not None else None
    reach = float(np.linalg.norm(elbow - gh)) if axis is not None else np.inf
    followers = [m for m in MANIFEST["meshes"] if m["tissue"] in ("artery", "vein", "nerve") and not m["sourceName"].startswith("Right")]
    geometry = {m["name"]: mesh(m["name"]) for m in followers}
    called = {m["name"]: m["sourceName"] for m in followers}
    meetings = Joints(geometry, {m["name"]: m["tissue"] for m in followers}, called)
    report: dict = {"poses": {}, "roots": {}}
    failures = []
    for pose in POSES["poses"]:
        raw = np.fromfile(ROOT / "public" / info["poses"][pose["id"]]["file"].lstrip("/"), dtype=np.int16)
        per = info["vertices"] * 3
        last = raw[(keyframes - 1) * per: keyframes * per].reshape(-1, 3).astype(np.float64) * step
        rows, places = {}, {}
        for m in followers:
            pos, idx = geometry[m["name"]]
            disp = np.zeros_like(pos)
            entry = stored.get(m["name"])
            if entry:
                ids = index[entry["offset"]: entry["offset"] + entry["count"]]
                disp[ids] = last[entry["offset"]: entry["offset"] + entry["count"]]
            places[m["name"]] = pos + disp
            magnitude = np.linalg.norm(disp, axis=1)
            edges = np.vstack([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]])
            rest = np.linalg.norm(pos[edges[:, 0]] - pos[edges[:, 1]], axis=1)
            posed = np.linalg.norm((pos + disp)[edges[:, 0]] - (pos + disp)[edges[:, 1]], axis=1)
            ok = rest > MIN_EDGE_MM  # slivers of a few hundredths of a mm make any ratio meaningless
            stretch = posed[ok] / rest[ok]
            if axis is not None:
                along = (pos - gh) @ axis
                radial = np.linalg.norm((pos - gh) - np.outer(along, axis), axis=1)
                beyond = (along > reach) & (radial < LIMB_RADIUS_MM)
            else:
                beyond = np.zeros(len(pos), bool)
            row = {
                "structure": m["sourceName"],
                "staticPct": round(float((magnitude < STATIC_MM).mean() * 100), 1),
                "beyondElbowStaticPct": round(float((magnitude[beyond] < STATIC_MM).mean() * 100), 1) if beyond.any() else 0.0,
                "maxMm": round(float(magnitude.max()), 1),
                "stretchP99": round(float(np.percentile(stretch, 99)), 2),
                "stretchMax": round(float(stretch.max()), 2),
            }
            rows[m["name"]] = row
            if row["stretchP99"] > STRETCH_P99_MAX or row["stretchMax"] > STRETCH_MAX:
                failures.append(f"{pose['id']}: {m['sourceName']} estica ×{row['stretchP99']} (p99), ×{row['stretchMax']} (máx)")
            if row["beyondElbowStaticPct"] > 0:
                failures.append(f"{pose['id']}: {m['sourceName']} tem {row['beyondElbowStaticPct']}% parado além do cotovelo")
        artery = [m["name"] for m in followers if ARTERY.search(m["sourceName"])]
        before, now = (cKDTree(np.vstack([at[n] for n in artery])) for at in ({n: geometry[n][0] for n in artery}, places))
        apart = []
        for m in followers:
            if m["tissue"] != "nerve" or not BUNDLE.search(m["sourceName"]):
                continue
            rest_mm = before.query(geometry[m["name"]][0])[0]
            near = rest_mm < SHEATH_MM
            if near.any():
                away = float((now.query(places[m["name"]][near])[0] - rest_mm[near]).max())
                rows[m["name"]]["awayFromArteryMm"] = round(away, 1)
                apart.append((away, m["sourceName"]))
                if away > AWAY_MAX_MM:
                    failures.append(f"{pose['id']}: {m['sourceName']} afasta-se {away:.0f} mm da artéria, além do que já estava em repouso")
        opened = meetings.opened(places)
        failures += [f"{pose['id']}: a junção de {called[a]} com {called[b]} abre {mm:.1f} mm" for mm, a, b in opened if mm > OPENED_MAX_MM]
        report["poses"][pose["id"]] = rows
        worst = sorted(rows.values(), key=lambda r: -r["stretchMax"])[:5]
        print(f"== {pose['id']}: piores " + "; ".join(f"{r['structure']} ×{r['stretchMax']} (p99 ×{r['stretchP99']}, {r['staticPct']}% parado)" for r in worst))
        p99 = np.array([r["stretchP99"] for r in rows.values()])
        largest = np.array([r["stretchMax"] for r in rows.values()])
        print(f"   {len(rows)} estruturas: p99 mediana ×{np.median(p99):.2f}, pior ×{p99.max():.2f}; máximo pior ×{largest.max():.2f}; dentro da meta do plano (×{TARGET_P99} / ×{TARGET_MAX}): {int(((p99 <= TARGET_P99) & (largest <= TARGET_MAX)).sum())}; acima de ×{CLOSE_P99}: {int((p99 > CLOSE_P99).sum())} de {int(np.sum([r['maxMm'] > STATIC_MM for r in rows.values()]))} que se movem")
        print("   quanto os nervos do braço se afastam da artéria: " + "; ".join(f"{name} {away:.0f} mm" for away, name in sorted(apart, reverse=True)[:3]))
        print(f"   {int(meetings.met.sum())} junções; as que mais abrem: " + "; ".join(f"{called[a]} com {called[b]} {mm:.1f} mm" for mm, a, b in opened[:3]))
    # schematic branches that follow their source vessel
    for item in ANATOMY["meshes"]:
        follow = ANATOMY["geometry"].get(item["name"], {}).get("follow")
        if not follow:
            continue
        points = np.array(ANATOMY["geometry"][item["name"]]["points"]).reshape(-1, 3) / MM
        parent = mesh(follow["parent"])[0]
        gap = float(cKDTree(parent).query(points[0])[0])
        report["roots"][item["name"]] = {"parent": follow["parent"], "gapMm": round(gap, 2)}
        print(f"raiz de {item['name']}: {gap:.2f} mm do vértice mais próximo de {follow['parent']}")
        if gap > ROOT_GAP_MAX_MM:
            failures.append(f"raiz de {item['name']} a {gap:.1f} mm do vaso de origem")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}")
    if failures and "--report" not in sys.argv:
        print("FALHOU:\n  " + "\n  ".join(failures[:40]))
        sys.exit(1)
    print("ok" if not failures else f"{len(failures)} limites excedidos (--report)")


if __name__ == "__main__":
    main()
