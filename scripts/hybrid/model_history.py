#!/usr/bin/env python3
"""History of the model: what each version changed and what the anatomy checks measure on it (docs/plano-revisao-modelos.md,
phase 5).

  model_history.py          keeps the reports of the checks as those of the newest version and writes the app's file
  model_history.py --check  fails when the shipped model is not the newest version (needs no reports)

The texts are written by hand in history/versions.json, newest first. The reports come from check_landmarks.py and
check_courses.py (run both before this); those of an older version were made by running today's checks on that model, so
that before and after are the same measure. history/<id>.json keeps them whole, the app gets what changed between them.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent / "history"
CHECKS = ROOT / "assets/build/checks"
MODELS = [ROOT / "public/models/hybrid" / name for name in ("torso-female-hybrid.glb", "torso-female-hybrid-mobile.glb")]
OUT = ROOT / "src/data/modelHistory.json"
KEPT = ("group", "item", "measured", "norm", "ok", "value")


def fingerprint() -> str:
    """The two models as one short text: another model, another text."""
    digest = hashlib.sha256()
    for path in MODELS:
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def read(path: Path):
    return json.loads(path.read_text())


def report() -> dict:
    """What the checks measured on the model of assets/build/model-meshes."""
    manifest = read(ROOT / "src/data/hybridTorsoManifest.json")
    courses = read(CHECKS / "courses.json")
    return {
        "model": fingerprint(),
        "meshes": len(manifest["meshes"]),
        "triangles": manifest["totalTriangles"],
        "landmarks": [{k: row[k] for k in KEPT if k in row} for row in read(CHECKS / "landmarks.json")["rows"]],
        "courses": {k: courses[k] for k in ("tubes", "courseMm", "insideMm")},
    }


def changed(before: dict | None, after: dict) -> list[dict]:
    """Rows that came into or went out of their range, or whose measure moved, those that changed state first."""
    if before is None:
        return []
    old = {(r["group"], r["item"]): r for r in before["landmarks"]}
    rows = []
    for row in after["landmarks"]:
        was = old.get((row["group"], row["item"]))
        if was is not None and (was["measured"] != row["measured"] or was["ok"] != row["ok"]):
            rows.append({"group": row["group"], "item": row["item"], "norm": row["norm"], "before": was["measured"], "after": row["measured"], "okBefore": was["ok"], "ok": row["ok"]})
    return sorted(rows, key=lambda r: r["okBefore"] == r["ok"])


def tally(kept: dict | None) -> dict | None:
    if kept is None:
        return None
    rows, courses = kept["landmarks"], kept["courses"]
    return {"meshes": kept["meshes"], "triangles": kept["triangles"], "landmarksOk": sum(r["ok"] for r in rows), "landmarks": len(rows),
            "coursesM": round(courses["courseMm"] / 1000, 1), "coursesInsidePct": round(100 * courses["insideMm"] / courses["courseMm"], 2)}


def app_file(versions: list[dict], kept: dict[str, dict | None]) -> str:
    out = []
    for i, version in enumerate(versions):
        older = versions[i + 1]["id"] if i + 1 < len(versions) else None
        now, before = kept[version["id"]], kept.get(older) if older else None
        out.append({**version, "checks": tally(now), "changed": changed(before, now) if now else []})
    return json.dumps({"versions": out}, ensure_ascii=False, indent=1) + "\n"


def main() -> None:
    versions = read(HERE / "versions.json")
    newest = HERE / f"{versions[0]['id']}.json"
    if "--check" in sys.argv:
        now = read(newest) if newest.exists() else {}
        if now.get("model") != fingerprint():
            raise SystemExit(f"o modelo em public/ não é a versão {versions[0]['id']} do histórico: descreva a mudança em scripts/hybrid/history/versions.json, rode check:landmarks e check:courses e depois npm run history:hybrid")
    else:
        now = report()
        newest.write_text(json.dumps(now, ensure_ascii=False, indent=1) + "\n")
    kept = {v["id"]: read(HERE / f"{v['id']}.json") if (HERE / f"{v['id']}.json").exists() else None for v in versions}
    text = app_file(versions, kept)
    if "--check" in sys.argv:
        if OUT.read_text() != text:
            raise SystemExit("src/data/modelHistory.json não corresponde a scripts/hybrid/history: rode npm run history:hybrid")
    else:
        OUT.write_text(text)
    last = tally(now)
    print(f"versão {versions[0]['id']} ({now['model']}): marcos {last['landmarksOk']} de {last['landmarks']}, vasos e nervos {last['coursesInsidePct']} % dentro do que não atravessam; {len(versions)} versões")


if __name__ == "__main__":
    main()
