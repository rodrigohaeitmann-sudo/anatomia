"""Review of the hybrid torso against surface anatomy (docs/plano-revisao-modelos.md).

Covers landmarks and vertebral levels, the breast on the chest wall, nerve and vessel relations, muscle attachments,
soft tissue over palpable bone, the openings of the skin, and the deep structures that come out through it.

Not a pass/fail check yet: phase 3 of the plan turns it into one. It prints a table with a status per row and
writes assets/build/checks/review-model.json. It needs the decoded model (node scripts/hybrid/decode_model.mjs).

Coordinates are model space in mm: y up, z anterior, and the operative side (the source left) at negative x. The
norms and their references are in the plan.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_breast as bb  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets/build/checks/review-model.json"
MAN = json.loads((ROOT / "src/data/hybridTorsoManifest.json").read_text())
STEPS = json.loads((ROOT / "src/data/reconstructionSteps.json").read_text())
MU = bb.MM  # model units per mm
BY_SOURCE: dict[str, list[str]] = {}
for _m in MAN["meshes"]:
    BY_SOURCE.setdefault(_m["sourceName"], []).append(_m["name"])
LM = {x["id"]: np.array(x["point"]) / MU for x in bb.LAYERS["landmarks"]}
LM_META = {x["id"]: x for x in bb.LAYERS["landmarks"]}
MLM = {k: (np.array(v) / MU if isinstance(v, list) and len(v) == 3 and not isinstance(v[0], list) else v) for k, v in MAN["landmarks"].items()}
OP_SIDE = "Left"  # the source left is the operative side (shown as the right)


def mesh(source_name: str) -> tuple[np.ndarray, np.ndarray]:
    """All the meshes of one source structure (some are split), as one: positions (mm) and triangles."""
    parts = [bb.mesh(n) for n in BY_SOURCE[source_name]]
    pos = np.vstack([p for p, _ in parts])
    off = np.cumsum([0] + [len(p) for p, _ in parts[:-1]])
    return pos, np.vstack([i + o for (_, i), o in zip(parts, off)])


def structure_points(sid: str) -> np.ndarray:
    return np.vstack([bb.mesh(n)[0] for n in MAN["structures"][sid]["meshNames"]])


rows: list[dict] = []


def report(group: str, item: str, measured: str, norm: str, status: str, note: str = "") -> None:
    rows.append({"group": group, "item": item, "measured": measured, "norm": norm, "status": status, "note": note})


def verdict(off: float, tol: float) -> str:
    return "ok" if abs(off) <= tol else ("atenção" if abs(off) <= 2 * tol else "fora")


# ---- 1. vertebral levels ---------------------------------------------------------------------------------------
# body: the anterior third of each vertebra; spinous tip: its most posterior point
ORD = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth", "Eleventh", "Twelfth"]
vert = {f"T{i + 1}": f"{w} thoracic vertebra" for i, w in enumerate(ORD)}
vert["L1"], vert["L2"] = "First lumbar vertebra", "Second lumbar vertebra"
V: dict[str, dict] = {}
for key, name in vert.items():
    p, _ = mesh(name)
    body = p[p[:, 2] >= np.quantile(p[:, 2], 0.66)]
    V[key] = {"top": float(body[:, 1].max()), "bottom": float(body[:, 1].min()), "centre": body.mean(0), "tip": p[np.argmin(p[:, 2])]}
keys = list(V)
# the model has no L3-L5: extrapolated from the spacing of T10..L2
spacing = float(np.mean([V[keys[i]]["centre"][1] - V[keys[i + 1]]["centre"][1] for i in range(keys.index("T10"), keys.index("L2"))]))
for k, name in ((3, "L3"), (4, "L4"), (5, "L5")):
    c = V["L2"]["centre"].copy()
    c[1] -= spacing * (k - 2)
    h = V["L2"]["top"] - V["L2"]["bottom"]
    tip = V["L2"]["tip"].copy()
    tip[1] -= spacing * (k - 2)
    V[name] = {"top": c[1] + h / 2, "bottom": c[1] - h / 2, "centre": c, "tip": tip}
order = keys + ["L3", "L4", "L5"]


def level_of(y: float, use: str = "body") -> str:
    """Vertebral level of a height: the body (or spinous tip) it lies at, or the disc between two bodies."""
    if use == "tip":
        best = min(order, key=lambda k: abs(V[k]["tip"][1] - y))
        return f"ponta de {best} ({y - V[best]['tip'][1]:+.0f} mm)"
    for i, k in enumerate(order):
        if V[k]["bottom"] <= y <= V[k]["top"]:
            return f"corpo de {k}"
        if i + 1 < len(order) and V[order[i + 1]]["top"] < y < V[k]["bottom"]:
            return f"disco {k}–{order[i + 1]}"
    return "fora de T1–L5"


def offset_to(y: float, target: str, use: str) -> float:
    """Height above (+) or below (-) a level: a spinous tip, a disc ("T4–T5") or the centre of a body."""
    if use == "tip":
        return y - V[target]["tip"][1]
    if "–" in target:
        a, b = target.split("–")
        return y - 0.5 * (V[a]["bottom"] + V[b]["top"])
    return y - V[target]["centre"][1]


xiph, _ = mesh("Xiphoid process")
xiphisternal = xiph[np.argmax(xiph[:, 1])]
for name, p, target, use, tol, norm in [
    ("Incisura jugular", LM["esterno.incisura-jugular"], "T2–T3", "body", 15, "disco T2–T3"),
    ("Ângulo esternal", LM["esterno.angulo-esternal"], "T4–T5", "body", 15, "disco T4–T5 (2ª cartilagem costal)"),
    ("Junção xifoesternal", xiphisternal, "T9", "body", 20, "corpo de T9"),
    ("Ângulo inferior da escápula", LM["escapula.angulo-inferior"], "T7", "tip", 20, "processo espinhoso de T7 (braço ao lado do corpo)"),
    ("Espinha da escápula (marco)", LM["escapula.espinha"], "T3", "tip", 25, "raiz da espinha no processo espinhoso de T3"),
    ("Ângulo superior da escápula", LM["escapula.angulo-superior"], "T2", "tip", 20, "T2"),
    ("Ponto mais alto da crista ilíaca", LM["quadril.crista-iliaca"], "L4", "tip", 25, "processo espinhoso de L4 (plano supracristal)"),
]:
    off = offset_to(float(p[1]), target, use)
    report("Níveis vertebrais", name, f"{level_of(float(p[1]), use)}; {off:+.0f} mm do alvo (+ acima)", norm, verdict(off, tol))

# subcostal plane: the lowest point of the costal margin (10th rib or costal cartilage) at L3
lows = []
for side in ("Left", "Right"):
    for nm in (f"{side} tenth costal cartilage", f"{side} ninth costal cartilage", f"{side} tenth rib"):
        if nm in BY_SOURCE:
            p, _ = mesh(nm)
            lows.append(p[np.argmin(p[:, 1])])
low = min(lows, key=lambda q: q[1])
off = offset_to(float(low[1]), "L3", "body")
report("Níveis vertebrais", "Margem costal (ponto mais baixo)", f"{level_of(float(low[1]))}; {off:+.0f} mm do centro de L3 (extrapolado)", "plano subcostal em L3", verdict(off, 30))

# ---- 2. midline ------------------------------------------------------------------------------------------------
sternum_x = [LM["esterno.incisura-jugular"][0], LM["esterno.angulo-esternal"][0], xiphisternal[0]]
spine_x = [V[k]["tip"][0] for k in ("T3", "T7", "T12")]
mid_x = float(np.median(sternum_x))  # the sternal line: the reference of the breast measurements
spread = float(np.ptp(sternum_x + spine_x))
report("Linha mediana", "Esterno × processos espinhosos (T3, T7, T12)", f"desvio lateral de até {spread:.1f} mm", "no mesmo plano sagital (±5 mm)", verdict(spread, 5))

# ---- 3. the breast on the chest wall -----------------------------------------------------------------------------
nipple, imf, notch = MLM["nipple"], MLM["inframammaryFold"], LM["esterno.incisura-jugular"]
WORDS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"]


def rib_span_at(x: float, word: str) -> tuple[float, float] | None:
    """Height span of a rib (with its cartilage) on the front of the chest, at a sagittal line x."""
    heights = []
    for nm in (f"{OP_SIDE} {word} rib", f"{OP_SIDE} {word} costal cartilage"):
        if nm not in BY_SOURCE:
            continue
        p, _ = mesh(nm)
        q = p[np.abs(p[:, 0] - x) < 8.0]
        if len(q):
            heights.append(q[q[:, 2] > q[:, 2].max() - 25.0][:, 1])  # the front of the rib at this line
    if not heights:
        return None
    a = np.concatenate(heights)
    return float(a.min()), float(a.max())


def rib_level(point: np.ndarray) -> str:
    """Rib or intercostal space at the height of a point, along its own sagittal line."""
    spans = [(i + 1, s) for i, w in enumerate(WORDS) if (s := rib_span_at(float(point[0]), w))]
    if not spans:
        return "sem costelas nesta linha"
    y = float(point[1])
    for n, (lo, hi) in spans:
        if lo <= y <= hi:
            return f"sobre a {n}ª costela"
    for (n1, (lo1, _)), (_, (_, hi2)) in zip(spans, spans[1:]):
        if hi2 < y < lo1:
            return f"{n1}º espaço intercostal"
    n, (_, hi) = spans[0]
    if y > hi:
        missing = f"; as costelas 1–{n - 1} não chegam a esta linha" if n > 1 else ""
        return f"{(y - hi) / 10:.1f} cm acima da {n}ª costela{missing}"
    return "abaixo das costelas 1–8"


nip_level, imf_level = rib_level(nipple), rib_level(imf)
report("Mama", "Mamilo: nível costal (na linha do mamilo)", nip_level, "4ª costela / 4º espaço na linha hemiclavicular; 4º–5º espaço na mulher", "ok" if any(t in nip_level for t in ("4ª", "4º", "5º")) else "atenção")
report("Mama", "Sulco inframamário: nível costal (ponto mais baixo)", imf_level, "6ª costela / 5º–6º espaço", "ok" if any(t in imf_level for t in ("6ª", "5º", "6º")) else "atenção")
fat = structure_points("breast-fat")
meridian = fat[np.abs(fat[:, 0] - nipple[0]) < 15.0]
top = meridian[np.argmax(meridian[:, 1])]
top_level = rib_level(np.array([nipple[0], top[1], nipple[2]]))
report("Mama", "Topo da mama no meridiano do mamilo", top_level, "2ª costela", "ok" if "2ª" in top_level else "atenção")
d_mid = abs(float(nipple[0]) - mid_x)
lateral = {}
for w in ("fourth", "fifth", "sixth"):
    p, _ = mesh(f"{OP_SIDE} {w} rib")
    lateral[w] = abs(float(p[:, 0].min()) - mid_x)
report("Mama", "Mamilo: distância à linha do esterno", f"{d_mid / 10:.1f} cm (as costelas 4–6 chegam a {lateral['fourth'] / 10:.1f}–{lateral['sixth'] / 10:.1f} cm)", "9–11 cm", "ok" if 90 <= d_mid <= 110 else "atenção")
straight = float(np.linalg.norm(nipple - notch))
report("Mama", "Fúrcula–mamilo (reta)", f"{straight / 10:.1f} cm", "ideal 19–21,5 cm; maior sugere ptose", "ok" if straight <= 215 else "atenção")
report("Mama", "Mamilo acima do sulco", f"{(nipple[1] - imf[1]) / 10:.1f} cm", "acima do sulco (sem ptose)", "ok" if nipple[1] > imf[1] else "fora")
cl, _ = mesh(f"{OP_SIDE} clavicle")
cx = 0.5 * (cl[:, 0].min() + cl[:, 0].max())
side = "lateral" if abs(nipple[0] - mid_x) > abs(cx - mid_x) else "medial"
report("Mama", "Mamilo × linha hemiclavicular", f"{abs(nipple[0] - cx) / 10:.1f} cm {side} ao ponto médio da clavícula", "perto da linha (±2 cm)", "ok" if abs(nipple[0] - cx) <= 20 else "atenção")

# ---- 4. abdomen --------------------------------------------------------------------------------------------------
navel = np.array(STEPS["techniques"]["tram"]["points"]["navel"]) / MU
off = offset_to(float(navel[1]), "L3–L4", "body")
report("Abdome", "Umbigo: nível vertebral", f"{level_of(float(navel[1]))}; {off:+.0f} mm do disco L3–L4 (extrapolado)", "disco L3–L4 (mais baixo no obeso)", verdict(off, 30))
asis = LM["quadril.eias"]
report("Abdome", "Umbigo acima das espinhas ilíacas anterossuperiores", f"{(navel[1] - asis[1]) / 10:.1f} cm", "alguns cm acima", "ok" if navel[1] > asis[1] else "fora")
report("Abdome", "Umbigo × linha do esterno", f"{(navel[0] - mid_x) / 10:+.1f} cm", "na linha mediana (±1 cm)", "ok" if abs(navel[0] - mid_x) <= 10 else "atenção")


# ---- 5. nerves and vessels against bone --------------------------------------------------------------------------
def min_dist(source_names: list[str], point: np.ndarray) -> float:
    return min(float(np.min(np.linalg.norm(mesh(nm)[0] - point, axis=1))) for nm in source_names)


for name, srcs, lm, tol, norm in [
    ("Nervo axilar × colo cirúrgico do úmero", ["Left axillary nerve"], "umero.colo-cirurgico", 15, "contorna o colo cirúrgico"),
    ("Nervo radial × sulco do nervo radial", ["Left radial nerve"], "umero.sulco-radial", 10, "no sulco"),
    ("Nervo ulnar × epicôndilo medial", ["Left ulnar nerve"], "umero.epicondilo-medial", 15, "atrás do epicôndilo medial"),
    ("Artéria toracodorsal × hilo do grande dorsal", ["Left thoracodorsal artery"], "hilo.grande-dorsal", 5, "entra no hilo"),
    ("Artéria supraescapular × incisura da escápula", ["Left suprascapular artery"], "escapula.incisura", 20, "sobre o ligamento transverso"),
]:
    d = min_dist(srcs, LM[lm])
    report("Relações", name, f"{d:.1f} mm", norm, verdict(d, tol))

ax_c, hil = MLM["axillaryArteryCenter"], LM["hilo.grande-dorsal"]
drop = float(ax_c[1] - hil[1])
report("Relações", "Hilo do grande dorsal abaixo da artéria axilar", f"{drop / 10:.1f} cm", "cerca de 10 cm", "ok" if 70 <= drop <= 130 else "atenção")

# internal thoracic artery: lateral distance from the edge of the sternum, 2nd to 4th intercostal spaces
ita, _ = mesh(f"Trunk of {OP_SIDE.lower()} internal thoracic artery")
st = np.vstack([mesh(n)[0] for n in ("Manubrium", "Body of sternum")])
gaps = []
for y in np.linspace(LM["esterno.angulo-esternal"][1] - 10, LM["esterno.angulo-esternal"][1] - 80, 8):
    a, s = ita[np.abs(ita[:, 1] - y) < 4], st[np.abs(st[:, 1] - y) < 4]
    if len(a) and len(s):
        edge = s[:, 0].min() if nipple[0] < mid_x else s[:, 0].max()
        gaps.append(abs(float(np.median(a[:, 0])) - edge))
report("Relações", "Torácica interna × borda do esterno (2º–4º espaços)", f"{np.median(gaps) / 10:.1f} cm", "1,0 cm (1º espaço) a 1,9 cm (6º)", "ok" if 7 <= np.median(gaps) <= 25 else "atenção")

# long thoracic nerve against the lateral points of ribs 2-8 (mid-axillary line)
ltn, _ = mesh(f"Trunk of {OP_SIDE.lower()} long thoracic nerve")
d_ltn = []
for q in (LM[f"costela.{n}"] for n in range(2, 9)):
    a = ltn[np.abs(ltn[:, 1] - q[1]) < 6]
    if len(a):
        d_ltn.append(float(np.min(np.linalg.norm(a[:, [0, 2]] - q[[0, 2]], axis=1))))
report("Relações", "Nervo torácico longo × linha axilar média", f"{np.median(d_ltn) / 10:.1f} cm", "sobre o serrátil, perto da linha (0–3,5 cm)", "ok" if np.median(d_ltn) <= 35 else "atenção")

# ---- 6. muscles on their attachments -----------------------------------------------------------------------------
att = []
for a in bb.LAYERS["attachments"]:
    names = MAN["structures"].get(a["muscle"].split("#")[0], {}).get("meshNames")
    if not names:
        att.append((a["id"], None))
        continue
    c = np.array(a["centroid"]) / MU
    att.append((a["id"], min(float(np.min(np.linalg.norm(bb.mesh(n)[0] - c, axis=1))) for n in names)))
known = [d for _, d in att if d is not None]
far = [(i, d) for i, d in att if d is not None and d > 10]
report("Fixações", "Músculo sobre a área de origem ou inserção", f"{sum(d <= 10 for d in known)}/{len(att)} a ≤ 10 mm; mediana {np.median(known):.1f} mm", "≤ 10 mm do centro da área", "ok" if not far else "atenção", "; ".join(f"{i} {d:.0f} mm" for i, d in far))

# ---- 7. soft tissue over palpable bone ---------------------------------------------------------------------------
skin, sidx = bb.mesh(bb.SKIN)
fn = np.cross(skin[sidx[:, 1]] - skin[sidx[:, 0]], skin[sidx[:, 2]] - skin[sidx[:, 0]])
nrm = np.zeros_like(skin)
for k in range(3):
    np.add.at(nrm, sidx[:, k], fn)
nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
axis_pt = np.c_[np.full(len(skin), mid_x), skin[:, 1], np.full(len(skin), -20.0)]
nrm = np.where(((nrm * (skin - axis_pt)).sum(1) < 0)[:, None], -nrm, nrm)  # outward, away from the trunk axis
tree = cKDTree(skin)
depths = []
for lid, meta in LM_META.items():
    if not meta.get("palpable"):
        continue
    p = LM[lid]
    d, i = tree.query(p, k=8)
    covered = meta.get("bone") != "Úmero" and d[0] < 80
    depths.append((lid, meta["name"], float(np.median(((skin[i] - p) * nrm[i]).sum(1))), covered))  # > 0: under the skin
cov = sorted((r for r in depths if r[3]), key=lambda r: r[2])
outside = [r for r in cov if r[2] < 0]
deep = [r for r in cov if r[2] > 40 and not r[0].startswith("costela.")]  # the ribs under the breast are deep anyway
report("Pele × osso", "Partes moles sobre marcos palpáveis do tronco", "; ".join(f"{n} {v:.0f} mm" for _, n, v, _ in cov), "marcos subcutâneos 3–20 mm; crista e espinhas ilíacas 10–40 mm", "ok" if not outside and not deep else "atenção",
       " | ".join(filter(None, ["fora da pele: " + ", ".join(f"{n} ({v:.0f} mm)" for _, n, v, _ in outside) if outside else "", "profundos: " + ", ".join(f"{n} ({v:.0f} mm)" for _, n, v, _ in deep) if deep else ""])))
bare = [n for _, n, _, c in depths if not c]
report("Pele × osso", "Marcos palpáveis sem pele por cima", f"{len(bare)} de {len(depths)}", "todos sob a pele", "fora" if bare else "ok", ", ".join(bare))

# ---- 8. openings of the skin -------------------------------------------------------------------------------------
edges = np.sort(np.vstack([sidx[:, [0, 1]], sidx[:, [1, 2]], sidx[:, [2, 0]]]), axis=1)
uniq, cnt = np.unique(edges, axis=0, return_counts=True)
border = uniq[cnt == 1]
_, label = connected_components(coo_matrix((np.ones(len(border)), (border[:, 0], border[:, 1])), shape=(len(skin), len(skin))), directed=False)
loops = []
for k in np.unique(label[np.unique(border)]):
    e = border[label[border[:, 0]] == k]
    v = skin[np.unique(e)]
    loops.append((float(np.linalg.norm(skin[e[:, 0]] - skin[e[:, 1]], axis=1).sum()), v.mean(0), np.ptp(v, axis=0)))
loops.sort(key=lambda t: -t[0])
report("Pele", "Aberturas da casca", f"{len(loops)}: " + "; ".join(f"{per / 10:.0f} cm de perímetro em ({c[0]:.0f}, {c[1]:.0f}, {c[2]:.0f})" for per, c, _ in loops), "pele fechada (ou tampas)", "fora" if loops else "ok",
       f"{int((cnt > 2).sum())} arestas não manifold; {len(skin)} vértices, {len(sidx)} triângulos")

# ---- 9. deep structures out through the skin ----------------------------------------------------------------------
# Through the skin: 2-30 mm out of it, near it (< 35 mm), and the nearest skin point more than 40 mm from any opening.
# What is farther out goes on past an opening of the shell (the arm, the neck, below the hips): reported apart.
near_open = cKDTree(skin[np.unique(border)])
through, beyond = [], []
for sid in MAN["structures"]:
    if sid == "skin":
        continue
    pts = structure_points(sid)
    d, i = tree.query(pts)
    out = ((pts - skin[i]) * nrm[i]).sum(1)
    local = (out > 2.0) & (out <= 30.0) & (d < 35.0) & (near_open.query(skin[i])[0] > 40.0)
    if local.sum() >= 5:
        o = pts[local]
        through.append((sid, int(local.sum()), float(out[local].max()), np.median(o, axis=0)))
    if ((out > 2.0) & ~local).sum() >= 50:
        beyond.append((sid, int(((out > 2.0) & ~local).sum())))
through.sort(key=lambda r: -r[2])
AT_NIPPLE = {"breast", "nipple-areola", "contralateral-breast"}  # the nipple stands out of the skin of the breast
report("Pele", "Estruturas que atravessam a pele (2–30 mm, longe das aberturas)", "; ".join(f"{s} {n} vértices, até {m:.0f} mm em ({c[0]:.0f}, {c[1]:.0f}, {c[2]:.0f})" for s, n, m, c in through), "nenhuma (no mamilo é esperado)", "ok" if all(s in AT_NIPPLE for s, *_ in through) else "atenção")
report("Pele", "Estruturas além das aberturas (braço, pescoço, pelve)", ", ".join(f"{s} ({n})" for s, n in sorted(beyond, key=lambda r: -r[1])), "nenhuma com a pele fechada", "fora" if beyond else "ok")

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps({"rows": rows, "depthsMm": [(a, b, round(c, 1)) for a, b, c, _ in depths], "attachmentsMm": att}, ensure_ascii=False, indent=1))
width = max(len(r["item"]) for r in rows)
for r in rows:
    print(f"[{r['status']:7s}] {r['group'][:17]:17s} {r['item']:{width}s} | {r['measured']} | norma: {r['norm']}" + (f" | {r['note']}" if r["note"] else ""))
print("wrote", OUT.relative_to(ROOT))
