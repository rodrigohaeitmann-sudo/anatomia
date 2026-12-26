#!/usr/bin/env python3
"""Landmarks and surface anatomy of the hybrid body (docs/plano-revisao-modelos.md, 3.1 and 3.2).

Every row is a measurement with the range it has to stay in and where the range comes from (REFERENCES; the full list is
in the plan):
  1. vertebral levels of the surface landmarks;            2. midline, front against back;
  3. the breast of the donor on the chest wall;            4. abdomen and pelvis;
  5. nerves and vessels against bone and muscle, lymph nodes along their vessels and at their level;
  6. muscles on their attachment areas;
  7. soft tissue over every palpable landmark, and against the depths the body was fitted to;
  8. the skin closed, and nothing out through it but the nipples;
  9. both sides of the body present, and the landmark cards up to date.

Writes assets/build/checks/landmarks.json; exits 1 when a row is out of its range, unless --report.
Usage: node scripts/hybrid/decode_model.mjs && python3 scripts/hybrid/check_landmarks.py [--report]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_fit  # noqa: E402
from body_reference import MANIFEST, MM, ORDINALS, ROOT, SHELL, body  # noqa: E402
from pose_tubes import Skeleton  # noqa: E402
from surface import Surface, inside, pierced, slice_segments  # noqa: E402

OUT = ROOT / "assets/build/checks/landmarks.json"
LAYERS = json.loads((ROOT / "src/data/anatomyLayers.json").read_text())
STEPS = json.loads((ROOT / "src/data/reconstructionSteps.json").read_text())
CARDS = ROOT / "src/data/landmarkCards.json"
LANDMARKS = {x["id"]: x for x in LAYERS["landmarks"]}
AT = {k: np.array(x["point"]) / MM for k, x in LANDMARKS.items()}

REFERENCES = {
    "TC-1035": "Níveis vertebrais em TC de 1.035 pacientes, 2023 (pubmed 37866208)",
    "UAMS": "Anatomia topográfica do tórax, UAMS",
    "Loyola": "Níveis vertebrais, Loyola University",
    "Moore": "Moore, Anatomia orientada para a clínica",
    "McGaugh": "McGaugh et al., Clin Anat 2007 (100 TCs: espinha posterossuperior em S2 em 81%)",
    "StatPearls": "StatPearls, anatomia da mama",
    "Sulco-TC": "Sulco inframamário em TC de 80 mulheres, 2020 (pubmed 31087339)",
    "Sulco-peitoral": "Sulco na 6ª costela em 50,6% e na 7ª em 45,9% (pubmed 37701295)",
    "Liu": "Liu et al., 2011 (pubmed 21301308)",
    "ATI-1997": "Artéria torácica interna em cadáveres, 1997 (1,0 cm no 1º espaço a 1,9 cm no 6º)",
    "Saber": "Saber et al., Ann Surg 2004 (100 TCs: vasos epigástricos a 4–8 cm da linha mediana)",
    "Epigastrica-angioTC": "Epigástrica inferior em angiotomografia (4,5 cm no umbigo; 1,1 a 7,0)",
    "Axilar-acromio": "Nervo axilar abaixo do acrômio em cadáveres (média 6,0 cm, 4,5–6,5; outra série 5,3 cm, 4,3–6,4)",
    "Toracico-longo": "Nervo torácico longo em 32 lados de cadáveres: na linha axilar média ou atrás dela (PMC3642740)",
    "Flatow": "Flatow et al., 1989 (musculocutâneo a 31–82 mm do coracoide, média 56)",
    "Grande-dorsal": "StatPearls, retalho do grande dorsal (hilo a 1–4 cm da borda lateral)",
    "Linfonodos": "StatPearls, linfonodos axilares (NBK559188): 20 a 30, cinco grupos, níveis pelo peitoral menor",
    "Linfonodos-R": "Radiopaedia, linfonodos axilares: vaso que cada grupo acompanha",
    "Intercostobraquial": "Nervo intercostobraquial: sai do 2º espaço 34,3 ± 8,5 mm lateral à linha hemiclavicular; em outra série 33,4 ± 12,7 mm",
    "Intercostobraquial-R": "Nervo intercostobraquial: perfura os músculos intercostais e o serrátil anterior na linha axilar média",
    "Peitoral-lateral": "Nervo peitoral lateral: entra no espaço interpeitoral com a artéria toracoacromial e corre na face profunda do peitoral maior (Surg Radiol Anat 2010)",
    "Intercostais-posteriores": "Radiopaedia, artérias intercostais posteriores: as direitas são mais longas, porque a aorta fica à esquerda, e passam à frente das vértebras",
    "Modelo": "limite do próprio modelo",
}
LINKS = {  # (Moore is a book)
    "TC-1035": "https://pubmed.ncbi.nlm.nih.gov/37866208/",
    "UAMS": "https://medicine.uams.edu/neuroscience/education/medical-school-courses/human-structure-module/anatomy-tables/topographical-anatomy-tables/topographical-anatomy-of-the-thorax/",
    "Loyola": "https://www.meddean.luc.edu/lumen/meded/grossanatomy/2010/VertebralLevels.pdf",
    "McGaugh": "https://researchexperts.utmb.edu/en/publications/comparing-the-anatomical-consistency-of-the-posterior-superior-il/",
    "StatPearls": "https://www.statpearls.com/point-of-care/18562",
    "Sulco-TC": "https://pubmed.ncbi.nlm.nih.gov/31087339/",
    "Sulco-peitoral": "https://pubmed.ncbi.nlm.nih.gov/37701295/",
    "Liu": "https://pubmed.ncbi.nlm.nih.gov/21301308/",
    "ATI-1997": "https://doaj.org/article/2d31a501f12e42dab72bb8c8bfd96df3",
    "Saber": "https://pmc.ncbi.nlm.nih.gov/articles/PMC1356210",
    "Axilar-acromio": "https://pmc.ncbi.nlm.nih.gov/articles/PMC2840821/",
    "Toracico-longo": "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC3642740/",
    "Flatow": "https://scholars.mssm.edu/en/publications/an-anatomic-study-of-the-musculocutaneous-nerve-and-its-relations-2/",
    "Grande-dorsal": "https://www.ncbi.nlm.nih.gov/books/NBK448120/",
    "Linfonodos": "https://www.ncbi.nlm.nih.gov/books/NBK559188/",
    "Linfonodos-R": "https://radiopaedia.org/articles/axillary-nodes",
    "Intercostobraquial": "https://journals.lww.com/annalsplasticsurgery/Abstract/2014/03000/The_Course_of_the_Intercostobrachial_Nerve_in_the.17.aspx",
    "Intercostobraquial-R": "https://pmc.ncbi.nlm.nih.gov/articles/PMC10123002/",
    "Peitoral-lateral": "https://link.springer.com/article/10.1007/s00276-010-0712-7",
    "Intercostais-posteriores": "https://radiopaedia.org/articles/posterior-intercostal-arteries",
}
POSTERIOR_INTERCOSTALS = {"direitas": "bp43_FJ1975", "esquerdas": "bp43_FJ1961"}  # of the patient: the operated side is her right

AXIS_Z = -36.0  # of the upright axis of the thoracic cage, in the frame of the app
ANGLE_MM = 50.0  # of the angles of the ribs from the midline of the back, where the intercostal nerves come into the groove
rows: list[dict] = []


def record(group: str, item: str, measured: str, norm: str, ok: bool, refs: tuple[str, ...], note: str = "", value: float | None = None, marks: tuple[str, ...] = ()) -> None:
    """`marks`: the landmarks whose card shows the row (build_landmark_cards.py)."""
    unknown = [m for m in marks if m not in LANDMARKS]
    if unknown:
        raise SystemExit(f"{item}: no such landmark: {unknown}")
    rows.append({"group": group, "item": item, "measured": measured, "norm": norm, "ok": bool(ok), "refs": list(refs), "marks": list(marks), **({"value": round(float(value), 2)} if value is not None else {}), **({"note": note} if note else {})})


def within(group: str, item: str, value: float, lo: float, hi: float, refs: tuple[str, ...], unit: str = "mm", what: str = "", norm: str = "", note: str = "", digits: int = 0, marks: tuple[str, ...] = ()) -> None:
    """A row whose value has to stay between lo and hi."""
    shown = f"{value:.{digits}f} {unit}" + (f" {what}" if what else "")
    limits = f"{lo:g} a {hi:g} {unit}" if lo > -1e8 else f"até {hi:g} {unit}"
    record(group, item, shown, norm + (f" ({limits})" if norm else limits), lo <= value <= hi, refs, note, value, marks)


# ---- 1. vertebral levels ---------------------------------------------------------------------------------------
def levels() -> None:
    b = body()
    xiphoid, _ = b.source("Xiphoid process")
    for item, point, target, use, tolerance, norm, refs, *mark in [
        ("Incisura jugular", AT["esterno.incisura-jugular"], "T2–T3", "body", 15, "disco T2–T3", ("TC-1035", "UAMS"), "esterno.incisura-jugular"),
        ("Ângulo esternal", AT["esterno.angulo-esternal"], "T4–T5", "body", 15, "disco T4–T5", ("TC-1035", "UAMS"), "esterno.angulo-esternal"),
        ("Junção xifoesternal", xiphoid[np.argmax(xiphoid[:, 1])], "T9", "body", 20, "corpo de T9", ("UAMS", "Loyola"), "esterno.xifoide"),
        ("Ângulo superior da escápula", AT["escapula.angulo-superior"], "T2", "tip", 20, "processo espinhoso de T2", ("Moore",), "escapula.angulo-superior"),
        ("Espinha da escápula", AT["escapula.espinha"], "T3", "tip", 25, "raiz no processo espinhoso de T3", ("Moore",), "escapula.espinha", "vertebra.t3-espinhoso"),
        ("Ângulo inferior da escápula", AT["escapula.angulo-inferior"], "T7", "tip", 20, "processo espinhoso de T7, braço ao lado do corpo", ("Moore",), "escapula.angulo-inferior", "vertebra.t7-espinhoso"),
        ("Ponto mais alto da crista ilíaca", AT["quadril.crista-iliaca"], "L4", "tip", 25, "processo espinhoso de L4", ("Moore", "McGaugh"), "quadril.crista-iliaca"),
        ("Espinha ilíaca posterossuperior", AT["quadril.eips"], "S2", "tip", 20, "processo espinhoso de S2", ("McGaugh",), "quadril.eips"),
    ]:
        off = b.offset(float(point[1]), target, use)
        record("Níveis vertebrais", item, f"{b.level(float(point[1]), use)}; {off:+.0f} mm do alvo", f"{norm} (±{tolerance} mm)", abs(off) <= tolerance, refs, value=off, marks=tuple(mark))
    lowest = min((float(b.source(n)[0][:, 1].min()) for s in ("Left", "Right") for n in (f"{s} tenth costal cartilage", f"{s} ninth costal cartilage", f"{s} tenth rib")))
    off = b.offset(lowest, "L3")
    record("Níveis vertebrais", "Ponto mais baixo da margem costal", f"{b.level(lowest)}; {off:+.0f} mm do alvo", "corpo de L3 (±30 mm)", abs(off) <= 30, ("Moore",), value=off, marks=("costela.10",))
    navel = np.array(STEPS["techniques"]["tram"]["points"]["navel"]) / MM
    off = b.offset(float(navel[1]), "L3–L4")
    record("Níveis vertebrais", "Umbigo", f"{b.level(float(navel[1]))}; {off:+.0f} mm do alvo", "disco L3–L4 (±30 mm; mais baixo na obesidade)", abs(off) <= 30, ("Moore",), value=off)


# ---- 2. midline ------------------------------------------------------------------------------------------------
def midline() -> None:
    b = body()
    front = [b.sternal_line, float(AT["esterno.incisura-jugular"][0])]
    back = [float(b.vertebrae[k]["tip"][0]) for k in ("C7", "T3", "T7", "T12", "L3", "S2")]
    within("Linha mediana", "Esterno, C7, T3, T7, T12, L3 e S2 no mesmo plano", float(np.ptp(front + back)), 0, 5, ("Modelo",), digits=1,
           marks=("esterno.incisura-jugular", "vertebra.t3-espinhoso", "vertebra.t7-espinhoso", "vertebra.t12-espinhoso"))
    navel = np.array(STEPS["techniques"]["tram"]["points"]["navel"]) / MM
    within("Linha mediana", "Umbigo", float(navel[0] - b.sternal_line), -10, 10, ("Moore",), what="da linha do esterno", digits=1)


# ---- 3. the breast on the chest wall -----------------------------------------------------------------------------
def breast() -> None:
    """The breast is the donor's own (a woman of 59 with some ptosis): the ranges are those found in women, not the ideal ones."""
    b = body()
    marks = MANIFEST["landmarks"]
    nipple, fold = np.array(marks["nipple"]) / MM, np.array(marks["inframammaryFold"]) / MM
    mid, notch = b.sternal_line, AT["esterno.incisura-jugular"]
    number, name = b.rib_level(float(nipple[0]), float(nipple[1]))
    record("Mama da doadora", "Mamilo na linha do mamilo", name, "4ª costela ao 5º espaço", number is not None and 4 <= number <= 5.5, ("StatPearls",), marks=("costela.4", "costela.5"))
    number, name = b.rib_level(float(fold[0]), float(fold[1]))
    record("Mama da doadora", "Sulco inframamário, ponto mais baixo", name, "5ª à 7ª costela", number is not None and 5 <= number <= 7, ("Sulco-TC", "Sulco-peitoral"), marks=("costela.6", "costela.7"))
    clavicle, _ = b.source("Left clavicle")
    centre = 0.5 * (clavicle[:, 0].min() + clavicle[:, 0].max())  # mid-clavicular line
    fat = np.vstack([b.mesh(n)[0] for n in MANIFEST["structures"]["breast-fat"]["meshNames"]])
    number, name = b.rib_level(centre, float(fat[np.abs(fat[:, 0] - centre) < 15][:, 1].max()))
    record("Mama da doadora", "Topo da mama na linha hemiclavicular", name, "2ª ou 3ª costela", number is not None and 1.5 <= number <= 3.5, ("StatPearls",), marks=("costela.2", "costela.3"))
    within("Mama da doadora", "Mamilo à linha do esterno", abs(float(nipple[0]) - mid) / 10, 8.5, 12, ("Liu",), "cm", digits=1)
    within("Mama da doadora", "Mamilo à linha hemiclavicular", (centre - float(nipple[0])) / 10, -2, 4, ("StatPearls",), "cm", "para o lado", digits=1, marks=("clavicula.corpo",))
    within("Mama da doadora", "Fúrcula–mamilo em linha reta", float(np.linalg.norm(nipple - notch)) / 10, 18, 24, ("Liu",), "cm", digits=1, note="o ideal é de 19 a 21,5 cm", marks=("esterno.incisura-jugular",))
    within("Mama da doadora", "Mamilo acima do sulco", float(nipple[1] - fold[1]) / 10, 0.5, 8, ("Moore",), "cm", digits=1)


# ---- 4. abdomen and pelvis -----------------------------------------------------------------------------------------
def abdomen() -> None:
    b = body()
    navel = np.array(STEPS["techniques"]["tram"]["points"]["navel"]) / MM
    within("Abdome", "Umbigo acima das espinhas ilíacas anterossuperiores", float(navel[1] - AT["quadril.eias"][1]) / 10, 2, 12, ("Moore",), "cm", digits=1, marks=("quadril.eias",))
    for name in ("Left inferior epigastric artery", "Right inferior epigastric artery"):
        p, _ = b.source(name)
        # the highest section of the trunk of the artery at or under the height of the navel
        y = min(float(navel[1]), float(p[:, 1].max()) - 4)
        near = p[np.abs(p[:, 1] - y) < 6]
        side = "lado operado" if name.startswith("Left") else "outro lado"
        within("Abdome", f"Epigástrica inferior na altura do umbigo ({side})", abs(float(np.median(near[:, 0])) - b.sternal_line) / 10, 3, 8, ("Saber", "Epigastrica-angioTC"), "cm", "da linha mediana", digits=1,
               note="" if y > navel[1] - 1 else f"medida {navel[1] - y:.0f} mm abaixo, onde a artéria termina no modelo")


# ---- 5. nerves and vessels -------------------------------------------------------------------------------------------
def relations() -> None:
    b = body()
    for item, sources, mark, most, norm, refs in [
        ("Nervo radial ao sulco do nervo radial", ["Left radial nerve"], "umero.sulco-radial", 10, "corre no sulco", ("Moore",)),
        ("Nervo ulnar ao epicôndilo medial", ["Left ulnar nerve"], "umero.epicondilo-medial", 15, "passa por trás dele", ("Moore",)),
        ("Nervo supraescapular à incisura da escápula", ["Left suprascapular nerve"], "escapula.incisura", 12, "passa sob o ligamento transverso", ("Moore",)),
        ("Artéria supraescapular à incisura da escápula", ["Left suprascapular artery"], "escapula.incisura", 20, "passa sobre o ligamento", ("Moore",)),
        ("Artéria toracodorsal ao hilo do grande dorsal", ["Left thoracodorsal artery"], "hilo.grande-dorsal", 5, "entra no hilo", ("Grande-dorsal",)),
        ("Nervo toracodorsal ao grande dorsal", ["Left thoracodorsal nerve"], "hilo.nervo-toracodorsal", 5, "entra no músculo", ("Grande-dorsal",)),
    ]:
        within("Relações", item, b.distance(sources, AT[mark]), 0, most, refs, norm=norm, digits=1, marks=(mark,))
    acromion = AT["escapula.acromio"]
    # the nerve turns round the back of the surgical neck: how far it runs from the bone there, and how high
    axillary = np.vstack([b.source(n)[0] for n in ("Left axillary nerve", "Muscular branches of left axillary nerve")])
    humerus, neck = b.source("Left humerus")[0], AT["umero.colo-cirurgico"]
    shaft = humerus[np.abs(humerus[:, 1] - neck[1]) < 4]
    behind = axillary[(axillary[:, 0] > shaft[:, 0].min()) & (axillary[:, 0] < shaft[:, 0].max()) & (axillary[:, 2] < np.median(shaft[:, 2]))]
    within("Relações", "Nervo axilar atrás do colo cirúrgico do úmero, distância ao osso", float(np.median(b.surface("Left humerus").locate(behind, k=6)[1])), 0, 12, ("Moore",), norm="contorna o colo", digits=1, marks=("umero.colo-cirurgico",))
    within("Relações", "Nervo axilar atrás do colo cirúrgico do úmero, altura", float(np.median(behind[:, 1]) - neck[1]), -12, 12, ("Moore",), norm="na altura do colo", digits=1, marks=("umero.colo-cirurgico",))
    outermost = axillary[np.argmin(axillary[:, 0])]
    within("Relações", "Nervo axilar abaixo do acrômio, na face lateral", float(acromion[1] - outermost[1]) / 10, 4, 7, ("Axilar-acromio",), "cm", digits=1, marks=("escapula.acromio",))
    nerve, _ = b.source("Left musculocutaneous nerve")
    muscle, faces = b.source("Left coracobrachialis")
    within_muscle = inside(nerve, muscle, faces) & (b.surface("Left coracobrachialis").locate(nerve, k=6)[1] > 1.0)
    gaps = np.linalg.norm(nerve[within_muscle] - AT["escapula.coracoide"], axis=1)
    within("Relações", "Nervo musculocutâneo entra no coracobraquial", float(gaps.min()) / 10 if len(gaps) else 99.0, 3.1, 8.2, ("Flatow",), "cm", "do coracoide", digits=1, marks=("escapula.coracoide",))
    bundle = {"mediano": "Left median nerve", "artéria axilar": "Left axillary artery", "artéria braquial": "Left brachial artery"}
    through = {k: int(inside(b.source(n)[0], muscle, faces).sum()) for k, n in bundle.items()}
    record("Relações", "Feixe vasculonervoso medial ao coracobraquial", "por fora do músculo" if not any(through.values()) else "; ".join(f"{k}: {n} vértices dentro" for k, n in through.items() if n), "nada atravessa o músculo", sum(through.values()) <= 20, ("Moore",), value=sum(through.values()))
    hilum = AT["hilo.grande-dorsal"]
    artery, _ = b.source("Left axillary artery")
    within("Relações", "Hilo do grande dorsal abaixo da artéria axilar", float(np.median(artery[:, 1]) - hilum[1]) / 10, 6, 13, ("Grande-dorsal",), "cm", digits=1, marks=("hilo.grande-dorsal",))
    within("Relações", "Hilo do grande dorsal à borda lateral do músculo", LAYERS["measurements"]["ldHilum"]["toBorderMm"] / 10, 1, 4, ("Grande-dorsal",), "cm", digits=1, marks=("hilo.grande-dorsal",))
    # internal thoracic artery: from the edge of the sternum, first to sixth space
    trunk = b.source("Trunk of left internal thoracic artery")[0]
    sternum = np.vstack([b.source(n)[0] for n in ("Manubrium", "Body of sternum")])
    gaps = []
    for y in np.linspace(AT["esterno.angulo-esternal"][1] - 10, AT["esterno.angulo-esternal"][1] - 80, 8):
        a, s = trunk[np.abs(trunk[:, 1] - y) < 4], sternum[np.abs(sternum[:, 1] - y) < 4]
        if len(a) and len(s):
            gaps.append(float(s[:, 0].min() - np.median(a[:, 0])))
    within("Relações", "Torácica interna à borda do esterno, 2º ao 4º espaço", float(np.median(gaps)) / 10, 0.8, 2.2, ("ATI-1997",), "cm", digits=1, marks=("esterno.incisuras-costais",))
    nerve = b.source("Trunk of left long thoracic nerve")[0]
    behind = [float(AT[f"costela.{n}"][2] - np.median(near[:, 2])) for n in range(4, 9) if len(near := nerve[np.abs(nerve[:, 1] - AT[f"costela.{n}"][1]) < 6])]
    within("Relações", "Nervo torácico longo atrás da linha axilar média, 4ª à 8ª costela", float(np.median(behind)) / 10, -0.5, 3, ("Toracico-longo",), "cm", digits=1, marks=tuple(f"costela.{n}" for n in range(4, 9)))
    artery = b.source("Left lateral thoracic artery")[0]
    before = [float(np.median(a[:, 2]) - np.median(n[:, 2])) for y in np.arange(20, 90, 10) if len(a := artery[np.abs(artery[:, 1] - y) < 5]) and len(n := nerve[np.abs(nerve[:, 1] - y) < 5])]
    within("Relações", "Artéria torácica lateral à frente do nervo torácico longo", float(min(before)) / 10, 0.3, 8, ("Moore",), "cm", digits=1)
    sides()


def pieces(v: np.ndarray, f: np.ndarray) -> list[np.ndarray]:
    """The vertices of each connected part of a mesh (one point where the model has several with different normals)."""
    _, first, same = np.unique(np.round(v, 2), axis=0, return_index=True, return_inverse=True)
    v, f = v[first], same.reshape(-1)[f]
    _, label = connected_components(coo_matrix((np.ones(2 * len(f)), (np.r_[f[:, 0], f[:, 1]], np.r_[f[:, 1], f[:, 2]])), shape=(len(v),) * 2), directed=False)
    return [v[label == k] for k in np.unique(label)]


def sides() -> None:
    """On which side of the muscles the vessels and nerves run (body_courses.py puts them there)."""
    b = body()
    course = lambda name: Skeleton(*b.source(name)).pos  # noqa: E731
    ahead = np.array([0.0, 0.0, 1.0])
    front = lambda q, names: any((pierced(*b.source(n), q, ahead) > 0).any() for n in names)  # noqa: E731
    back = lambda q, names: any((pierced(*b.source(n), q, ahead) < 0).any() for n in names)  # noqa: E731
    minor = ["Left pectoralis minor"]
    major = [f"{part} part of left pectoralis major" for part in ("Clavicular", "Sternocostal", "Abdominal")]
    for item, name in (("Veia axilar", "Left axillary vein"), ("Artéria axilar", "Left axillary artery")):
        line = course(name)
        behind, before = [front(q, minor) for q in line], [back(q, minor) and not front(q, minor) for q in line]
        record("Relações", f"{item} atrás do tendão do peitoral menor", f"{sum(behind)} secções atrás, {sum(before)} à frente", "atrás", sum(behind) >= 3 and sum(before) == 0, ("Linfonodos",), value=sum(before), marks=("escapula.coracoide",))
    # the strait under the clavicle: the bundle runs below the bone and the subclavius, and over the first slip of the serratus
    up, out = np.array([0.0, 1.0, 0.0]), np.array([-1.0, 0.0, 0.0])
    cords = [f"{part} cord of left brachial nerve plexus" for part in ("Lateral", "Medial", "Posterior")]
    over_it, under_it = 0, 0
    for name in ["Trunk of left subclavian artery", "Left subclavian vein", "Left axillary artery", "Left axillary vein", *cords]:
        met = [pierced(*b.source("Left subclavius"), q, up) for q in course(name)]
        over_it += sum((t < -2).any() for t in met)  # (they lie against it: nothing more than contact)
    for name in cords:
        met = [pierced(*b.source("Left serratus anterior"), q, out) for q in course(name)]
        under_it += sum((t > 0).any() and not (t < 0).any() for t in met)
    record("Relações", "Vasos subclávios e axilares e fascículos do plexo sob a clavícula e o subclávio", f"{over_it} secções acima do subclávio", "todas abaixo ou encostadas nele", over_it == 0, ("Moore",), value=over_it, marks=("clavicula.sulco-subclavio", "clavicula.corpo"))
    record("Relações", "Fascículos do plexo por fora do serrátil anterior", f"{under_it} secções entre ele e as costelas", "todas por fora: é a parede medial da axila", under_it == 0, ("Moore",), value=under_it)
    for item, name in (("Nervo peitoral lateral", "Left lateral pectoral nerve"), ("Ramo peitoral da toracoacromial", "Pectoral branch of left thoraco-acromial artery")):
        line = course(name)
        over = [back(q, minor) for q in line if back(q, minor) or front(q, minor)]
        cover = [np.concatenate([pierced(*b.source(n), q, ahead) for n in major]) for q in line]
        under = [t.max() > 2 for t in cover if len(t)]  # they end in the muscle, well under its outer face
        within("Relações", f"{item} à frente do peitoral menor", 100 * float(np.mean(over)), 90, 100, ("Peitoral-lateral",), "%", norm="entre os dois peitorais")
        within("Relações", f"{item} sob o peitoral maior", 100 * float(np.mean(under)), 90, 100, ("Peitoral-lateral",), "%", norm="entre os dois peitorais")
    line = course("Left cephalic vein")
    line = line[(line[:, 1] > 65) & (line[:, 1] < 125)]
    gap = np.maximum(b.surface("Clavicular part of left pectoralis major").locate(line, k=6)[1], b.surface("Clavicular part of left deltoid").locate(line, k=6)[1])
    within("Relações", "Veia cefálica ao sulco deltopeitoral", float(np.median(gap)), 0, 6, ("Moore",), norm="corre no sulco", digits=1)
    # the intercostobrachial nerve: where it comes out of the wall of the chest, and how far below the axillary vein it crosses
    line, vein = course("Left second intercostobrachial nerve"), course("Left axillary vein")
    line = line[np.argsort(-line[:, 0])]  # from the middle of the body outwards
    wall = ("Left second rib", "Left third rib", "Left serratus anterior", "External intercostal muscle")
    inside_of_it = [any((pierced(*b.source(n), q, np.array([-1.0, 0.0, 0.0])) > 0).any() for n in wall) for q in line]
    out = line[np.nonzero(inside_of_it)[0].max() + 1]
    clavicle = b.source("Left clavicle")[0]
    # on the frontal plane: with the depth of the chest wall counted in, a nerve in the mid-axillary line could not be 3.4 cm off
    lateral = (clavicle[:, 0].min() + clavicle[:, 0].max()) / 2 - out[0]
    within("Relações", "Nervo intercostobraquial sai lateral à linha hemiclavicular", lateral / 10, 1.7, 5.2, ("Intercostobraquial",), "cm", what="no plano frontal", digits=1)
    within("Relações", "Nervo intercostobraquial sai na linha axilar média", (out[2] - AXIS_Z) / 10, -2, 3, ("Intercostobraquial-R",), "cm", what="à frente dela", digits=1)
    shared = line[(line[:, 0] < vein[:, 0].max()) & (line[:, 0] > vein[:, 0].min())]
    below = [float(vein[np.argmin(np.abs(vein[:, 0] - q[0])), 1] - q[1]) for q in shared]
    within("Relações", "Nervo intercostobraquial abaixo da veia axilar", min(below) / 10, 0.5, 8, ("Intercostobraquial", "Moore"), "cm", norm="cruza a axila abaixo da veia", digits=1)
    # the intercostal nerves from the angle of their ribs to the end of the bone, in planes through the axis of the cage (square
    # to the ribs): from the lower border of the rib down
    below = []
    for n in map(str.lower, ORDINALS[2:11]):
        v, f = b.source(f"Left {n} rib")
        for q in course(f"Trunk of left {n} intercostal nerve"):
            out_of_it = np.array([q[0] - b.sternal_line, q[2] - AXIS_Z])
            if out_of_it[1] < 0 and abs(out_of_it[0]) < ANGLE_MM:
                continue
            c, s = out_of_it / np.linalg.norm(out_of_it)
            turned = np.c_[c * (v[:, 0] - b.sternal_line) + s * (v[:, 2] - AXIS_Z), v[:, 1], c * (v[:, 2] - AXIS_Z) - s * (v[:, 0] - b.sternal_line)]
            cut = np.asarray(slice_segments(turned, f, 2, 0.0)).reshape(-1, 3)
            cut = cut[np.linalg.norm(cut - [np.linalg.norm(out_of_it), q[1], 0.0], axis=1) < 30]
            if len(cut) > 6:
                below.append(float(cut[:, 1].min() - q[1]))
    below = np.array(below)
    within("Relações", "Nervos intercostais (3º ao 11º) na borda inferior da costela", 100 * float(np.mean((below > 0) & (below < 8))), 90, 100, ("Moore",), "%", what="do trajeto", norm="no sulco da costela, abaixo da artéria", note=f"mediana {np.median(below):.1f} mm abaixo da borda")
    # the posterior intercostal arteries at the spine: those of the right side come across it from the aorta
    spine = [b.source(n) for n in b.sources if "horacic vertebra" in n]
    for side, mesh in POSTERIOR_INTERCOSTALS.items():
        own = -1.0 if side == "direitas" else 1.0
        vessels = [p for p in pieces(*b.mesh(mesh)) if len(p) >= 30]
        start = np.array([float(((p[:, 0] - b.sternal_line) * own).min()) for p in vessels])  # below 0: beyond the midline
        if side == "esquerdas":
            within("Relações", "Artérias intercostais posteriores esquerdas nascem do seu lado da linha mediana", float(start.min()), -3, 25, ("Intercostais-posteriores",), what="da linha", norm="aorta à esquerda da linha mediana", note=f"{len(start)} artérias")
            continue
        within("Relações", "Artérias intercostais posteriores direitas nascem à esquerda da linha mediana", float(-start.max()), 2, 25, ("Intercostais-posteriores",), what="além da linha", norm="aorta à esquerda da linha mediana", note=f"{len(start)} artérias")
        at = np.vstack([p[np.abs(p[:, 0] - b.sternal_line) < 8] for p in vessels])[::7]
        ahead = [not any((pierced(v, f, q, np.array([0.0, 0.0, 1.0])) > 1).any() for v, f in spine) for q in at]
        off = np.min([np.abs(Surface(v, f).query(at, k=6)[1]) for v, f in spine], axis=0)
        record("Relações", "Artérias intercostais posteriores direitas cruzam à frente dos corpos vertebrais", f"{100 * np.mean(ahead):.0f} % à frente, a {np.median(off):.1f} mm do osso (mediana)", "todas à frente, rentes ao osso (até 8 mm)", all(ahead) and np.median(off) <= 8, ("Intercostais-posteriores",), value=np.median(off))
    # the thoracodorsal nerve: how deep it is under the outer face of the latissimus, straight out from the axis of the cage
    v, f = b.source("Left latissimus dorsi")
    cover = []
    for q in course("Left thoracodorsal nerve"):
        out_of_it = np.array([q[0] - b.sternal_line, 0.0, q[2] - AXIS_Z])
        t = pierced(v, f, q, out_of_it / np.linalg.norm(out_of_it))
        t = t[np.abs(t) < 40]
        if len(t):
            cover.append(float(t.max()))
    within("Relações", "Nervo toracodorsal sob a face superficial do grande dorsal", 100 * float(np.mean(np.array(cover) > 2)), 98, 100, ("Grande-dorsal",), "%", what="do trajeto", norm="entra pela face profunda")
    nerve = course("Trunk of left long thoracic nerve")
    deeper = [float(np.median(vein[:, 2]) - q[2]) for q in nerve if vein[:, 1].min() < q[1] < vein[:, 1].max()]
    within("Relações", "Nervo torácico longo atrás da veia axilar", min(deeper) / 10, 0.3, 8, ("Moore",), "cm", digits=1)


def lymph_nodes() -> None:
    """Every group along the vessels it is named after, at its level of Berg: lateral to, behind or medial to the pectoralis minor."""
    b = body()
    nodes = {}
    for key in ("anterior", "posterior", "lateral", "central", "apical"):
        v, f = b.source(f"Left {key} axillary nodes")
        nodes[key] = np.array([part.vertices.mean(0) for part in trimesh.Trimesh(v, f, process=True).split(only_watertight=False)])
    total = sum(map(len, nodes.values()))
    within("Linfonodos", "Linfonodos axilares", total, 20, 30, ("Linfonodos",), "", norm="cinco grupos")
    minor = b.source("Left pectoralis minor")[0]
    heights = np.arange(minor[:, 1].min() + 4, minor[:, 1].max() - 2, 4.0)
    edges = np.array([[np.percentile(x, 2), np.percentile(x, 98)] for y in heights for x in [minor[np.abs(minor[:, 1] - y) < 3, 0]]])  # lateral (smaller x), medial
    names = {"anterior": ("I", ["Left lateral thoracic vein", "Left lateral thoracic artery"], "vasos torácicos laterais"), "posterior": ("I", ["Left thoracodorsal vein", "Left subscapular vein", "Left thoracodorsal artery", "Trunk of left subscapular artery"], "vasos subescapulares e toracodorsais"),
             "lateral": ("I", ["Left axillary vein"], "veia axilar"), "central": ("II", ["Left axillary vein"], "veia axilar"), "apical": ("III", ["Left axillary vein"], "veia axilar")}
    for key, (level, vessels, called) in names.items():
        p = nodes[key]
        lateral, medial = (np.interp(p[:, 1], heights, edges[:, k]) for k in (0, 1))
        at = np.where(p[:, 0] > medial, "III", np.where(p[:, 0] < lateral, "I", "II"))
        right = int((at == level).sum())
        record("Linfonodos", f"Grupo {key}: nível de Berg", f"{right} de {len(p)} no nível {level}", f"nível {level}", right == len(p), ("Linfonodos",), value=right)
        behind_minor = key == "central"
        within("Linfonodos", f"Grupo {key}: o mais distante, até {called}", max(b.distance(vessels, q) for q in p), 0, 35 if behind_minor else 18, ("Linfonodos-R",), norm="na gordura atrás do peitoral menor" if behind_minor else "acompanha o vaso")
    vein = b.source("Left axillary vein")[0]
    behind = [float(np.median(near[:, 2])) - q[2] for q in nodes["lateral"] if len(near := vein[np.linalg.norm(vein[:, :2] - q[:2], axis=1) < 14])]
    record("Linfonodos", "Grupo lateral atrás da veia axilar", f"{np.median(behind):.0f} mm atrás", "posteromedial à veia", np.median(behind) > 0, ("Linfonodos-R",), value=float(np.median(behind)))


# ---- 6. muscles on their attachments ------------------------------------------------------------------------------------
def attachments() -> None:
    b = body()
    raw = (ROOT / "public" / LAYERS["bin"]).read_bytes()
    q = LAYERS["quantization"]
    span = LAYERS["layout"]["positions"]
    positions = np.frombuffer(raw, np.uint16, offset=span["byteOffset"], count=span["length"]).reshape(-1, 3) * np.array(q["step"]) + np.array(q["min"])
    names = {m["name"]: m["sourceName"] for m in MANIFEST["meshes"]}
    far, all_ = [], []
    for a in LAYERS["attachments"]:
        start, count = a["positions"]
        area = positions[start:start + count] / MM
        sources = {names[n] for n in MANIFEST["structures"][a["muscle"].split("#")[0]]["meshNames"]}
        d = np.min([b.surface(s).locate(area, k=6)[1] for s in sources], axis=0)
        all_.append(float(np.median(d)))
        if not all_[-1] <= 10:  # (an undefined distance is out of range too)
            far.append(f"{a['id']} {all_[-1]:.0f} mm")
    record("Fixações", "Músculos sobre as áreas de origem e inserção", f"{len(all_) - len(far)} de {len(all_)} a até 10 mm; mediana {np.median(all_):.1f} mm, pior {max(all_):.1f} mm", "todas a até 10 mm", not far, ("Modelo",), "; ".join(far), value=max(all_))


# ---- 7. soft tissue over palpable bone ------------------------------------------------------------------------------------
# depth ranges (mm) of the palpable landmarks; the others 3 to 25
DEPTHS = {"quadril.": (3, 40), "costela.": (3, 40), "escapula.margem-medial": (3, 40), "escapula.angulo-inferior": (3, 40), "escapula.coracoide": (3, 40), "esterno.xifoide": (3, 40), "umero.tuberculo-maior": (3, 30)}


def pairs() -> list[tuple[str, np.ndarray, float]]:
    """Paired landmarks of skin and bone and the depth the body was fitted to at each (body_fit.py), found on the model."""
    b = body()
    x, y = (lambda source: 41.77 - source), (lambda source: source - 1187.17)  # frame of the source to that of the viewer
    out = []
    for name, depth in body_fit.SPINOUS_DEPTH.items():
        p, _ = b.source(f"{name} vertebra")
        out.append((name, p[np.argmin(p[:, 2])], depth))
    hip, scapula, clavicle, humerus = (b.source(f"Left {n}")[0] for n in ("hip bone", "scapula", "clavicle", "humerus"))
    front = hip[(hip[:, 1] > y(870)) & (hip[:, 1] < y(925))]
    for name, p, depth in (("EIPS", hip[np.argmin(hip[:, 2])], 15), ("EIAS", front[np.argmax(front[:, 2])], 22), ("crista, topo", hip[np.argmax(hip[:, 1])], 24), ("crista, lateral", hip[np.argmin(hip[:, 0])], 24)):
        out.append((name, p, depth))
    out.append(("acrômio", scapula[np.argmin(scapula[:, 0])], body_fit.ACROMION_DEPTH))
    out.append(("ângulo inferior da escápula", scapula[np.argmin(scapula[:, 1])], body_fit.SCAPULA_TIP_DEPTH))
    for at, depth in body_fit.CLAVICLE_DEPTH:
        p = clavicle[np.abs(clavicle[:, 0] - x(at)) < 4]
        out.append((f"clavícula {at}", p[np.argmin(b.depth(p))], depth))
    for at, depth in body_fit.SCAPULAR_SPINE_DEPTH:
        p = scapula[(np.abs(scapula[:, 0] - x(at)) < 4) & (scapula[:, 1] > y(1285))]
        out.append((f"espinha da escápula {at}", p[np.argmin(p[:, 2] - 0.5 * p[:, 1])], depth))
    for at, depth in body_fit.MEDIAL_BORDER_DEPTH:
        p = scapula[np.abs(scapula[:, 1] - y(at)) < 5]
        out.append((f"margem medial {at}", p[np.argmax(p[:, 0])], depth))
    low = humerus[humerus[:, 1] < y(1075)]
    return out + [("epicôndilo medial", low[np.argmax(low[:, 0])], 9), ("epicôndilo lateral", low[np.argmin(low[:, 0])], 9)]


def soft_tissue() -> None:
    b = body()
    ids = [k for k, x in LANDMARKS.items() if x["palpable"]]
    depth = dict(zip(ids, b.depth(np.array([AT[k] for k in ids]))))
    for k in ids:
        lo, hi = next((r for start, r in DEPTHS.items() if k.startswith(start)), (3, 25))
        name = LANDMARKS[k]["name"]
        within("Partes moles", f"{name} ({LANDMARKS[k]['bone']})" if LANDMARKS[k]["bone"] and LANDMARKS[k]["bone"] not in name else name, float(depth[k]), lo, hi, ("Modelo",), digits=0, marks=(k,))
    paired = pairs()
    off = b.depth(np.array([p for _, p, _ in paired])) - [w for *_, w in paired]
    within("Partes moles", f"{len(paired)} marcos pareados: espessura medida menos a pretendida (rms)", float(np.sqrt(np.mean(np.square(off)))), 0, 3, ("Modelo",), digits=1,
           note="; ".join(f"{name} {d:+.0f}" for (name, *_), d in zip(paired, off) if abs(d) > 5))


# ---- 8. the skin ------------------------------------------------------------------------------------------------------------
ARMLESS = ("hra_VH_F_skin", "hra_closure-armhole-left", "hra_closure-armhole-right", "hra_closure-neck", "hra_closure-thigh-left", "hra_closure-thigh-right")
LIP_MM = 3.0  # the skin goes on this far past the closures of the neck and the thighs


def open_edges(v: np.ndarray, f: np.ndarray) -> tuple[int, int]:
    """Edges that belong to one face only: those of a hole, and those at the end of the lip beyond a closure."""
    _, first, weld = np.unique(np.round(v, 2), axis=0, return_index=True, return_inverse=True)
    t = weld.ravel()[f]
    edges = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), 1)
    edges, count = np.unique(edges[edges[:, 0] != edges[:, 1]], axis=0, return_counts=True)
    middle = v[first][edges].mean(1)
    if not (count == 1).any():
        return 0, 0
    if not (count == 3).any():
        return int((count == 1).sum()), 0
    apart = cKDTree(middle[count == 3]).query(middle[count == 1])[0]
    return int((apart > LIP_MM + 0.5).sum()), int((apart <= LIP_MM + 0.5).sum())


def skin() -> None:
    b = body()
    for item, names in (("Tronco, braços, axila e tampas", SHELL), ("Tronco e tampas, com os braços ocultos", ARMLESS)):
        loose, lip = open_edges(*b.join(names))
        record("Pele", f"{item}: superfície fechada", f"{loose} arestas abertas", f"nenhuma, fora a borda de {LIP_MM:g} mm além das tampas", loose == 0, ("Modelo",), f"borda: {lip} arestas" if lip else "", value=loose)
    nipples = [np.array(MANIFEST["landmarks"]["nipple"]) / MM]
    nipples.append(nipples[0] * [-1, 1, 1] + [2 * b.sternal_line, 0, 0])
    skin_meshes = set(SHELL) | {"hra_closure-armhole-left", "hra_closure-armhole-right"}
    records = [m for m in MANIFEST["meshes"] if m["name"] not in skin_meshes]
    parts = [b.mesh(m["name"])[0] for m in records]
    owner = np.repeat(np.arange(len(parts)), [len(p) for p in parts])
    points = np.vstack(parts)
    loose = np.nonzero(~b.inside(points))[0]
    out = np.abs(b.skin.query(points[loose], k=6)[1])
    keep = out > 0.5
    loose, out = loose[keep], out[keep]
    at_nipple = np.min([np.linalg.norm(points[loose] - n, axis=1) for n in nipples], axis=0) < 40
    breast_tissue = np.array([records[o]["structure"] in ("breast", "nipple-areola", "contralateral-breast") for o in owner[loose]], bool)
    wrong = ~(at_nipple & breast_tissue)
    named = {}
    for o, d in zip(owner[loose][wrong], out[wrong]):
        named[records[o]["sourceName"]] = max(named.get(records[o]["sourceName"], 0.0), float(d))
    record("Pele", "Estruturas que atravessam a pele fora do mamilo", f"{len(named)}", "nenhuma", not named, ("Modelo",), "; ".join(f"{k} {d:.1f} mm" for k, d in sorted(named.items(), key=lambda x: -x[1])), value=len(named))
    if (~wrong).any():
        within("Pele", "Mamilos além da pele", float(out[~wrong].max()), 0, 8, ("Modelo",), digits=1)


# ---- 9. completeness -----------------------------------------------------------------------------------------------------------
def completeness() -> None:
    b = body()
    names = set(b.sources)
    bones = {m["sourceName"] for m in MANIFEST["meshes"] if m["tissue"] in ("bone", "cartilage", "muscle")}
    lone = [n for n in sorted(bones) for a, c in (("Left ", "Right "), ("Right ", "Left "), ("left ", "right "), ("right ", "left ")) if a in n and n.replace(a, c, 1) not in names]
    record("Corpo", "Ossos, cartilagens e músculos dos dois lados", f"{len(bones) - len(lone)} de {len(bones)} com par ou na linha mediana", "todos", not lone, ("Modelo",), ", ".join(lone[:12]), value=len(lone))
    if CARDS.exists():
        file = json.loads(CARDS.read_text())
        cards = file["landmarks"]
        depth = b.depth(np.array(list(AT.values())))
        stale = [k for k, d in zip(AT, depth) if k not in cards or abs(cards[k]["depthMm"] - d) > 0.6 or cards[k]["level"] != b.level(float(AT[k][1]), "body")]
        record("Corpo", "Fichas dos marcos com o nível e a profundidade medidos", f"{len(AT) - len(stale)} de {len(AT)} em dia", "todas", not stale, ("Modelo",), ", ".join(stale[:8]), value=len(stale))
        # the heights from which the app tells the level of what the user palpates
        off = max(abs(b.vertebrae[k][end] - value) for k, *ends in file["levels"]["bodies"] for end, value in zip(("top", "bottom"), ends))
        overlap = min(a[2] - c[1] for a, c in zip(file["levels"]["bodies"], file["levels"]["bodies"][1:]) if a[0] != "C3")
        record("Corpo", "Alturas dos corpos vertebrais nas fichas", f"a {off:.1f} mm das medidas; espaço mínimo entre dois corpos {overlap:.1f} mm", "0 a 0.3 mm; nenhum corpo sobre o vizinho", off <= 0.3 and overlap > 0, ("Modelo",), value=round(off, 2))


def main() -> None:
    for part in (levels, midline, breast, abdomen, relations, lymph_nodes, attachments, soft_tissue, skin, completeness):
        part()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"rows": rows, "references": REFERENCES}, ensure_ascii=False, indent=1) + "\n")
    width = max(len(r["item"]) for r in rows)
    for r in rows:
        print(f"[{'ok  ' if r['ok'] else 'FORA'}] {r['group'][:17]:17s} {r['item']:{width}s} | {r['measured']} | {r['norm']}" + (f" | {r['note']}" if r.get("note") else ""))
    bad = [r for r in rows if not r["ok"]]
    print(f"wrote {OUT.relative_to(ROOT)}: {len(rows) - len(bad)} de {len(rows)} dentro da faixa")
    if bad and "--report" not in sys.argv:
        print("FALHOU:\n  " + "\n  ".join(f"{r['group']}: {r['item']}: {r['measured']} (esperado: {r['norm']})" for r in bad))
        sys.exit(1)
    print("ok" if not bad else f"{len(bad)} limites excedidos (--report)")


if __name__ == "__main__":
    main()
