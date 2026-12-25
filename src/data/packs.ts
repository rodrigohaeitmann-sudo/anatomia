/**
 * Packs de visualização: conjuntos sistematizados de vistas do modelo, organizados por grupo.
 * Cada vista define exatamente quais estruturas aparecem, o enquadramento, rótulos ancorados em
 * estruturas reais e, quando útil, um corte, um espaço cirúrgico, uma manipulação rígida ou uma
 * zona projetada (polígono cujos vértices são pontos reais das estruturas de referência).
 */
import { mammaplastyFolder, mammaplastyGroups, mammaplastyOverviewPack } from "@/data/mammaplasty";
import { latissimusArc, reconstructionGroup } from "@/data/reconstruction";
import { atLevel, betweenNipples, breastStates, measurementsOf, referenceBreast } from "@/lib/breastStates";
import type { SectionAxis } from "@/lib/sectioning";
import type { SkinWindow } from "@/lib/viewerTypes";

export type ViewOrientation = "anterior" | "anterolateral" | "frontal" | "inferior" | "lateral" | "profile" | "axillary" | "posterior" | "posterolateral";

/** A point: nearest vertex of `structure` to `near` (landmark key, "landmark.index" or structure id), plus an optional offset in mm. */
export type AnchoredPoint = { structure: string; near: string; nearOffsetMm?: [number, number, number]; offsetMm?: [number, number, number] };

export type PackLabel = AnchoredPoint & {
  text: string;
  /** what it points at lies behind something at the camera of the view, on purpose: always drawn, pale, and never asked by name */
  behind?: true;
  /** it names a face of the cut: the pin stands on what the plane opens of the structure, nearest to `near`, and goes with it */
  onCut?: true;
  /** with `onCut`, the name of one piece of the structure (a bone, a vessel), the nearest to `near`: the pin never goes to another */
  part?: true;
  /**
   * It tells a place and not the whole structure: when something covers it in the view, the pin may go this far (mm) to be
   * seen. Without it the pin goes to the nearest part of the mesh that is seen; on the skin it goes SKIN_ROAM_MM at most.
   */
  roamMm?: number;
};

export type PackZone = {
  label: string;
  color: string;
  corners: AnchoredPoint[];
  /** draw each edge with its own caption (e.g. the dissection limits); null: the edge goes on the one before */
  edgeLabels?: (string | null)[];
};

export type PackView = {
  id: string;
  title: string;
  description: string;
  structures: string[];
  /** structures emphasised (glow); the rest stays for context */
  focus?: string[];
  orientation: ViewOrientation;
  /** landmark key or structure id the camera orbits around, and how far (mm) from it */
  anchor?: string;
  anchorOffsetMm?: [number, number, number];
  /** < 1 = closer */
  distance?: number;
  /**
   * how much farther the camera stands on an upright phone; a small window of a computer goes as far back as it takes to
   * show the same width. If not given, 1.45 in a step of an operation (the breast and what was taken from it, side by
   * side), 1.3 in a profile, 1.2 in a cut and 1 in the others
   */
  narrow?: number;
  /** degrees the camera goes to its right and up from where the orientation puts it */
  turn?: [right: number, up: number];
  labels?: PackLabel[];
  /** points the self-assessment asks by name although the view has no label there (src/lib/quizQuestions.ts) */
  ask?: AnchoredPoint[];
  zones?: PackZone[];
  cut?: { axis: SectionAxis; at: string; offsetMm?: number; flip?: boolean; scope?: "all" | "superficial" };
  skinWindow?: SkinWindow;
  manipulations?: Record<string, number>;
  space?: string;
  /** key spatial relationships shown beside the view */
  relations: string[];
  /** upper-limb position (src/data/armPoses.json); omitted = anatomical position */
  pose?: string;
  /** breast state (src/data/breastModel.json: ptosis grades); omitted = breast as scanned */
  breast?: string;
  /** structures drawn opaque in this view (the skin, when the view is about the surface) */
  solid?: string[];
  /** false: the camera stays where it is when the arm pose or the breast state changes (default: it follows the anchor) */
  follow?: boolean;
  /**
   * step of a reduction mammaplasty (src/data/mammaplastySteps.json): technique and key frame, 0 = marking ... 4 = closure.
   * Moving between such views animates the tissue from one frame to the other (`instant`: the view shows its frame at
   * once, for views that hide the pieces); `replayFrom` is where "Rever" starts (default: the frame before; null: no replay).
   */
  surgery?: { technique: string; frame: number; replayFrom?: number | null; instant?: boolean; caption?: string };
  /** colours given to structures in this view (e.g. the skin to be removed, the de-epithelialised dermis) */
  tint?: Record<string, string>;
  /** structures drawn see-through in this view (the skin, to show the pieces under it) */
  translucent?: string[];
};

export type Pack = {
  id: string;
  title: string;
  /** where the whole title has no room (the top of the viewer on a phone, the list of the last packs): a name, and what it leaves out */
  short?: { title: string; detail?: string };
  summary: string;
  views: PackView[];
};
/** What names a pack where there is little room. */
export const shortName = (pack: Pack): { title: string; detail?: string } => pack.short ?? { title: pack.title };
export type PackGroup = { id: string; title: string; description: string; packs: Pack[] };
/**
 * A folder of groups: on phones the library shows it as one entry whose groups are its subfolders (the reduction
 * mammaplasty: one subfolder per degree of ptosis, each with its techniques). The desktop lists the groups themselves.
 */
export type PackFolder = { id: string; title: string; short: string; description: string; groups: string[] };

const breastParts = ["breast", "breast-fat", "breast-ligaments", "nipple-areola"];
const thoracicCage = ["chest-wall", "costal-cartilages"];
/** the groups of axillary nodes by level: their colours are those of the space (surgicalSpaces.ts, nodeTints) */
const bergLabels: PackLabel[] = [
  { structure: "axillary-lymph-nodes", near: "nodesAnterior", text: "Nível I: anterior" },
  { structure: "axillary-lymph-nodes", near: "nodesPosterior", text: "Nível I: posterior" },
  { structure: "axillary-lymph-nodes", near: "nodesLateral", text: "Nível I: lateral" },
  { structure: "axillary-lymph-nodes", near: "nodesCentral", text: "Nível II: central" },
  { structure: "axillary-lymph-nodes", near: "nodesApical", text: "Nível III: apical" },
  { structure: "axillary-lymph-nodes", near: "nodesInterpectoral", text: "Interpeitorais (Rotter)" },
];
const axillaryNerves = ["thoracodorsal-nerve", "long-thoracic-nerve", "intercostobrachial-nerve", "pectoral-nerves"];
const axillaryVessels = ["axillary-vessels", "lateral-thoracic-vessels", "subscapular-vessels", "thoracodorsal-vessels", "thoracoacromial-vessels"];
// Schematic structures traced from the literature (src/data/breastAnatomy.json).
const mammaryArteries = ["internal-thoracic-perforators", "lateral-mammary-branches", "intercostal-perforators", "thoracoacromial-mammary-branch"];
const mammaryNerves = ["fourth-intercostal-lateral-branch", "lateral-cutaneous-branches", "anterior-cutaneous-branches"];
const breastSuspension = ["horizontal-septum", "septum-ligaments", "inframammary-ligament"];
const arterialSources = ["internal-thoracic-vessels", "lateral-thoracic-vessels", "thoracoacromial-vessels"];
const schematicNote = "Camada esquemática: trajetos típicos da literatura, traçados sobre as costelas, os vasos de origem, a parede e a pele do modelo";

const cm = (mm: number) => (mm / 10).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
/** Measurements taken on the deformed model by scripts/hybrid/build_breast.py, as one sentence. */
const breastFacts = (state: string | null) => {
  const m = measurementsOf(state);
  const level = Math.round(Math.abs(m.nippleToFoldMm));
  const nipple = level < 3 ? "mamilo na altura do sulco" : `mamilo ${level} mm ${m.nippleToFoldMm > 0 ? "acima" : "abaixo"} do sulco`;
  const volume = `volume ≈ ${Math.round(m.volumeMl / 10) * 10} mL${m.volumeGainPct > 0 ? ` (+${m.volumeGainPct}%)` : ""}`;
  const reduction = m.berrocal ? `; uma redução a ${m.reductionToMl} mL retiraria ≈ ${m.reductionG} g (hipertrofia ${m.berrocal} de Berrocal Revueltas)` : "";
  return `${nipple}, fúrcula–mamilo ${cm(m.notchToNippleMm)} cm, mamilo–sulco ${cm(m.nippleToFoldSkinMm)} cm, ${volume}${reduction}`;
};
/** The tip of the nipple. From the landmark, at its base, the plate of the areola is nearer, and that lies under the skin. */
const atNipple = (text: string): PackLabel => ({ structure: "nipple-areola", near: "nipple", nearOffsetMm: [0, 0, 6], text });
/** The lower pole, on the half that a profile sees: on the meridian it is the lowest contour, and looks away from every side. */
const atLowerPole = (text: string, roamMm: number): PackLabel => ({ structure: "skin", near: "nipple", nearOffsetMm: [-18, -30, -10], text, roamMm });
// Surface views: opaque skin with the nipple-areola complex on it. Profiles leave the far nipple out:
// at eye level it would show beside the near breast.
const ptosisProfileStructures = ["skin", "nipple-areola"];
const ptosisSurface = [...ptosisProfileStructures, "contralateral-breast"];
const ptosisLabels = (hanging: boolean): PackLabel[] => [
  atNipple("Mamilo"),
  // (the breast that hangs over the fold hides it)
  { structure: "skin", near: "inframammaryFold", text: "Sulco inframamário (fixo)", ...(hanging && { behind: true }) },
  { structure: "skin", near: "nipple", nearOffsetMm: [0, 60, -25], text: "Polo superior" },
  atLowerPole("Polo inferior", 40),
];
const ptosisProfile = (index: number, extra: string[]): PackView => {
  const state = breastStates[index];
  return {
    id: state.id,
    title: state.short,
    description: state.description,
    structures: ptosisProfileStructures,
    solid: ["skin"],
    orientation: "profile",
    // same fixed frame for every grade, wide enough for the largest: the nipple is seen going down past the fold
    anchor: "breastProfile",
    anchorOffsetMm: [0, 0, 25],
    follow: false,
    distance: 0.9,
    breast: state.id,
    labels: ptosisLabels(true),
    relations: [`No modelo: ${breastFacts(state.id)}`, ...extra],
  };
};

/** The name of a face of the cut, at a place told from a landmark (mm). */
const onCut = (structure: string, near: string, nearOffsetMm: [number, number, number], text: string, more?: Partial<PackLabel>): PackLabel => ({ structure, near, nearOffsetMm, text, onCut: true, ...more });
/** The chest wall on the plane through the nipple. */
const chestLayers: PackLabel[] = [
  onCut("pectoralis-major", "breastCenter", [-11, 58, -62], "Peitoral maior"),
  onCut("pectoralis-minor", "breastCenter", [-11, 57, -90], "Peitoral menor"),
  onCut("chest-wall", "breastCenter", [-11, 9, -81], "5ª costela", { part: true }),
];
/** The same with the breast before it. */
const sagittalLayers: PackLabel[] = [
  onCut("breast-fat", "breastCenter", [-11, 32, -4], "Tecido adiposo"),
  onCut("breast", "nipple", [0, -16, -35], "Lobos da glândula"),
  ...chestLayers,
];
/** With ptosis II, where the nipple stands 15 mm further to the side: the plane opens the pectoralis minor and the ribs further up and back. */
const ptosisLayers: PackLabel[] = [
  onCut("skin", "nipple", [0, 60, -30], "Pele do polo superior", { roamMm: 40 }),
  atNipple("Papila"),
  onCut("breast-fat", "breastCenter", [-14, 53, -8], "Tecido adiposo"),
  onCut("breast", "nipple", [4, -19, -22], "Lobos da glândula"),
  onCut("pectoralis-major", "breastCenter", [-27, 60, -72], "Peitoral maior"),
  onCut("pectoralis-minor", "breastCenter", [-27, 90, -114], "Peitoral menor"),
  onCut("chest-wall", "breastCenter", [-27, 35, -130], "5ª costela", { part: true }),
  onCut("skin", "inframammaryFold", [-33, 14, -19], "Sulco inframamário (fixo)", { roamMm: 15 }),
];
/**
 * With G4 the nipple stands beside the ribs, and a plane through it would leave them whole: the cut follows the meridian
 * of the breast on the chest wall. What grew there came from nearer the midline.
 */
const giantLayers: PackLabel[] = [
  onCut("skin", "nipple", [26, 57, -35], "Pele do polo superior", { roamMm: 40 }),
  onCut("nipple-areola", "nipple", [17, 2, -4], "Aréola"),
  onCut("breast-fat", "breastCenter", [18, 17, 10], "Tecido adiposo"),
  onCut("breast", "nipple", [23, -23, -28], "Lobos da glândula"),
  ...chestLayers,
  onCut("skin", "inframammaryFold", [-17, 0, 0], "Sulco inframamário (fixo)", { roamMm: 15 }),
];

export const packGroups: PackGroup[] = [
  {
    id: "mama",
    title: "Mama",
    description: "Anatomia da glândula, ptose, mamoplastia redutora, irrigação, inervação, drenagem e planos de reconstrução.",
    packs: [
      {
        id: "anatomia-mama",
        title: "Anatomia da mama",
        summary: "Camadas da mama e sua relação com a parede torácica, do tegumento ao plano costal.",
        views: [
          {
            id: "camadas",
            title: "Camadas e relações",
            description: "Pele translúcida, corpo adiposo, parênquima e ligamentos de Cooper sobre a fáscia e o peitoral maior.",
            structures: ["skin", ...breastParts, "pectoral-fascia", "pectoralis-major", "serratus-anterior", ...thoracicCage, "contralateral-breast"],
            focus: ["breast", "breast-fat"],
            orientation: "anterolateral",
            anchor: "breastCenter",
            distance: 0.75,
            labels: [
              { structure: "breast", near: "breastCenter", text: "Parênquima (lobos)" },
              { structure: "breast-fat", near: "breastLateral", text: "Corpo adiposo" },
              atNipple("Complexo areolopapilar"),
              { structure: "pectoralis-major", near: "breastCenter", text: "Peitoral maior" },
              { structure: "serratus-anterior", near: "breastLateral", text: "Serrátil anterior" },
            ],
            relations: [
              "A mama ocupa da 2ª à 6ª costela, da borda esternal à linha axilar média",
              "Cerca de 2/3 repousam sobre o peitoral maior e 1/3 sobre o serrátil anterior",
              "A cauda axilar (Spence) se estende pela borda inferolateral do peitoral maior até a axila",
            ],
          },
          {
            id: "topografia",
            title: "Topografia no tórax",
            description: "A mama de referência sobre as costelas, no lugar em que os livros a descrevem: mamilo no 4º espaço intercostal, pouco lateral à linha hemiclavicular, e sulco inframamário na 6ª costela.",
            structures: ["skin", "breast", "breast-fat", "nipple-areola", "contralateral-breast", ...thoracicCage, "axilla"],
            focus: ["nipple-areola", ...thoracicCage],
            orientation: "anterior",
            anchor: "breastCenter",
            breast: referenceBreast.id,
            labels: [
              atNipple(`Mamilo: ${measurementsOf(referenceBreast.id).nippleLevel}`),
              { structure: "skin", near: "inframammaryFold", text: `Sulco inframamário: ${measurementsOf(referenceBreast.id).foldLevel}` },
              { structure: "costal-cartilages", near: "nipple", nearOffsetMm: [58, 45, -88], text: "4ª cartilagem costal" },
              { structure: "costal-cartilages", near: "nipple", nearOffsetMm: [50, -24, -76], text: "6ª cartilagem costal" },
            ],
            relations: [
              `Nesta forma: ${breastFacts(referenceBreast.id)}`,
              `Fúrcula e mamilos marcam um triângulo quase equilátero: ${cm(measurementsOf(referenceBreast.id).notchToNippleMm)} cm da fúrcula a cada mamilo e ${cm(betweenNipples(referenceBreast.id))} cm entre os mamilos`,
              `A mama do exame de origem é a mesma, mais baixa e mais lateral: mamilo ${atLevel(measurementsOf(null).nippleLevel!)}, a ${cm(measurementsOf(null).nippleToMidlineMm)} cm da linha média, e sulco ${atLevel(measurementsOf(null).foldLevel!)}. A ferramenta Forma troca uma pela outra, e Comparar as põe lado a lado`,
              "A posição varia de pessoa para pessoa, com a idade, o peso e as gestações: na cirurgia mandam as medidas do paciente",
            ],
          },
          {
            id: "parenquima",
            title: "Parênquima e ductos",
            description: "Sem pele e sem gordura: lobos convergindo por ductos e seios lactíferos para o mamilo.",
            structures: ["breast", "breast-ligaments", "nipple-areola", "pectoralis-major", ...thoracicCage],
            focus: ["breast", "nipple-areola"],
            orientation: "anterolateral",
            anchor: "nipple",
            distance: 0.5,
            labels: [
              { structure: "breast", near: "nipple", text: "Seios e ductos lactíferos" },
              { structure: "breast", near: "breastLateral", text: "Lobos" },
              { structure: "breast-ligaments", near: "breastCenter", text: "Ligamentos de Cooper" },
            ],
            relations: ["Os ductos principais convergem radialmente para o mamilo, com dilatação (seio lactífero) subareolar", "Os ligamentos de Cooper unem a fáscia superficial à pele e à fáscia peitoral"],
          },
          {
            id: "sagital",
            title: "Corte sagital pelo mamilo",
            description: "Plano sagital no eixo do mamilo mostrando a espessura da mama sobre o peitoral e as costelas.",
            structures: ["skin", ...breastParts, "pectoral-fascia", "pectoralis-major", "pectoralis-minor", "intercostal-muscles", ...thoracicCage, "internal-thoracic-vessels"],
            orientation: "lateral",
            anchor: "breastCenter",
            distance: 0.7,
            cut: { axis: "sagittal", at: "nipple" },
            labels: [
              onCut("skin", "nipple", [0, 55, -30], "Pele"),
              atNipple("Papila"),
              ...sagittalLayers,
              onCut("pectoral-fascia", "breastCenter", [-11, 12, -40], "Fáscia peitoral, atrás do espaço retromamário"),
              onCut("intercostal-muscles", "breastCenter", [-11, -14, -72], "Intercostais"),
            ],
            relations: ["Sequência anteroposterior: pele → gordura subcutânea → glândula → espaço retromamário → fáscia peitoral → peitoral maior → peitoral menor/costelas", "A espessura do corpo adiposo define a cobertura em reconstrução pré-peitoral"],
          },
          {
            id: "transversal",
            title: "Corte transversal no nível do mamilo",
            description: "Plano axial mostrando mama, peitorais, parede costal, vasos torácicos internos e o grande dorsal no mesmo nível.",
            structures: ["skin", ...breastParts, "contralateral-breast", "pectoralis-major", "contralateral-pectoral", "serratus-anterior", "latissimus-dorsi", "intercostal-muscles", ...thoracicCage, "internal-thoracic-vessels", "axilla"],
            orientation: "anterior",
            turn: [0, 50],
            anchor: "breastCenter",
            anchorOffsetMm: [82, -14, -84],
            distance: 0.8,
            narrow: 1.35,
            cut: { axis: "transverse", at: "nipple" },
            labels: [
              onCut("skin", "nipple", [-28, 0, -24], "Pele"),
              atNipple("Papila"),
              onCut("breast-fat", "breastCenter", [36, -14, 0], "Tecido adiposo"),
              onCut("breast", "nipple", [25, 0, -19], "Lobos da glândula"),
              onCut("pectoralis-major", "breastCenter", [27, -14, -33], "Peitoral maior"),
              onCut("internal-thoracic-vessels", "breastCenter", [63, -14, -38], "Vasos torácicos internos (na bifurcação)", { part: true }),
              onCut("costal-cartilages", "breastCenter", [67, -14, -28], "Cartilagem costal"),
              onCut("intercostal-muscles", "breastCenter", [-3, -14, -68], "Intercostais"),
              onCut("serratus-anterior", "breastCenter", [-36, -14, -172], "Serrátil anterior"),
              onCut("latissimus-dorsi", "latissimusCenter", [-58, 57, 21], "Grande dorsal"),
              onCut("chest-wall", "breastCenter", [98, -14, -179], "9ª vértebra torácica", { part: true }),
            ],
            relations: ["Os vasos torácicos internos ficam ~1–2 cm lateral ao esterno, profundos às cartilagens", "Lateralmente, a mama alcança a borda anterior do grande dorsal"],
          },
        ],
      },
      {
        id: "ptose-mamaria",
        title: "Ptose mamária",
        summary: "Do perfil sem ptose aos graus I–III de Regnault, cada um com a hipertrofia que costuma acompanhá-lo, e as mamas G3 e G4 (hipertrofia graus III e IV de Berrocal Revueltas, com ptose grau III): o que desce, o que cresce e o que continua preso à parede. A forma muda em qualquer vista pelo seletor Forma da mama.",
        views: [
          {
            id: "sem-ptose",
            title: "Sem ptose",
            description: "Perfil de referência: a mama como no exame de origem, com o mamilo acima do sulco inframamário.",
            structures: ptosisProfileStructures,
            solid: ["skin"],
            orientation: "profile",
            anchor: "breastProfile",
            follow: false,
            distance: 0.9,
            labels: ptosisLabels(false),
            relations: [
              `No modelo: ${breastFacts(null)}`,
              "Regnault classifica a ptose pela posição do mamilo em relação ao sulco inframamário e ao contorno inferior da mama",
              "O sulco é uma zona de aderência dermofascial: é o ponto fixo sobre o qual a mama pende",
            ],
          },
          ptosisProfile(0, ["Grau I: mamilo na altura do sulco (até 1 cm), acima do contorno inferior", "Hipertrofia leve: a mama já pesa mais e o polo inferior ultrapassa o sulco", "Pseudoptose é diferente: o mamilo fica acima do sulco e só o polo inferior desce"]),
          ptosisProfile(1, ["Grau II: mamilo 1–3 cm abaixo do sulco, ainda acima do contorno inferior", "Hipertrofia moderada: é o quadro mais comum de quem procura a mamoplastia redutora", "A distância fúrcula–mamilo e o segmento mamilo–sulco definem a pele a ressecar e a subida do complexo areolopapilar"]),
          ptosisProfile(2, ["Grau III: mamilo mais de 3 cm abaixo do sulco, no contorno mais baixo, apontando para baixo", "Hipertrofia acentuada: mama pendente, larga na base e pesada; o eixo da mama aponta para baixo", "Subidas longas do complexo areolopapilar exigem pedículo mais confiável ou enxerto livre de aréola"]),
          ptosisProfile(3, [
            "Hipertrofia grau III de Berrocal Revueltas: a redução retira de 800 a 1.000 g por mama",
            "Ptose grau III: mamilo no contorno mais baixo; a mama, larga e pesada, alonga a pele do polo superior",
            "Fúrcula–mamilo perto de 40 cm e subida do complexo areolopapilar de cerca de 11 cm: pedículos longos",
          ]),
          ptosisProfile(4, [
            "Gigantomastia (hipertrofia grau IV de Berrocal Revueltas: 1.000 g ou mais por mama; mais de 1.500 g pela definição internacional)",
            "Fúrcula–mamilo acima de 40 cm: faixa em que muitos autores consideram o enxerto livre do complexo areolopapilar",
            "No modelo é a mesma mama crescida por um mapa: a proporção entre glândula e gordura não muda",
          ]),
          {
            id: "frente",
            title: "Frente",
            description: "As duas mamas com ptose grau II e hipertrofia moderada: polo superior esvaziado e bolsa pendente sobre o sulco, que passa a ficar oculto.",
            structures: ptosisSurface,
            solid: ["skin"],
            orientation: "anterior",
            anchor: "breastCenter",
            breast: "ptose-2",
            labels: [
              atNipple("Mamilo"),
              { structure: "skin", near: "nipple", nearOffsetMm: [0, 60, -25], text: "Polo superior esvaziado" },
              atLowerPole("Polo inferior pendente", 40),
            ],
            relations: [`No modelo: ${breastFacts("ptose-2")}`, "A base da mama (pegada sobre o tórax) continua no lugar: o volume, agora maior, acumula-se no polo inferior e alarga a mama"],
          },
          {
            id: "por-dentro",
            title: "Por dentro",
            description: "Pele translúcida: corpo adiposo, lobos, ductos e ligamentos de Cooper acompanham a descida sobre a fáscia peitoral, que permanece no lugar.",
            structures: ["skin", "breast", "breast-fat", "breast-ligaments", "nipple-areola", "pectoral-fascia", "pectoralis-major", "serratus-anterior", ...thoracicCage],
            focus: ["breast", "breast-ligaments"],
            orientation: "anterolateral",
            anchor: "nipple",
            anchorOffsetMm: [0, 25, 0],
            distance: 0.7,
            breast: "ptose-2",
            labels: [
              { structure: "breast", near: "nipple", text: "Glândula deslizada" },
              { structure: "breast-ligaments", near: "breastCenter", text: "Ligamentos de Cooper (alongados)" },
              { structure: "pectoralis-major", near: "breastCenter", nearOffsetMm: [0, 60, 0], text: "Peitoral maior (não se move)" },
              { structure: "skin", near: "inframammaryFold", text: "Sulco inframamário", behind: true },
            ],
            relations: [
              "O plano de deslizamento é o espaço retromamário, entre a fáscia superficial profunda e a fáscia peitoral",
              "O tecido junto à parede quase não se desloca; o superficial desce mais (no modelo, camada de cisalhamento de 0,7 cm sobre a fáscia e 2 cm junto ao sulco)",
              "Modelo geométrico: o mesmo mapa é aplicado à pele e a todas as estruturas reais da mama; o deslizamento conserva o volume e a hipertrofia é um crescimento somado a ele",
            ],
          },
          {
            id: "corte-sagital",
            title: "Corte sagital",
            description: "Plano sagital pela papila da mama com ptose grau II e hipertrofia moderada: polo superior fino, polo inferior espesso e pendente à frente da parede abdominal.",
            structures: ["skin", ...breastParts, "pectoral-fascia", "pectoralis-major", "pectoralis-minor", "intercostal-muscles", ...thoracicCage],
            orientation: "lateral",
            anchor: "breastCenter",
            // the middle of what the cut shows, from the ribs to the papilla of the breast that hangs
            anchorOffsetMm: [0, -6, -11],
            follow: false,
            distance: 0.8,
            narrow: 1.35,
            breast: "ptose-2",
            cut: { axis: "sagittal", at: "nipple" },
            labels: ptosisLayers,
            relations: ["O polo inferior pende à frente da pele abaixo do sulco, sem atravessá-la", "Compare com Anatomia da mama → Corte sagital pelo mamilo: sem ptose, a papila fica acima do sulco"],
          },
          {
            id: "frente-g4",
            title: "Frente: G4",
            description: "As duas mamas com gigantomastia (G4): bases largas que avançam para a axila, polo superior esvaziado e bolsas pendentes que escondem o sulco.",
            structures: ptosisSurface,
            solid: ["skin"],
            orientation: "anterior",
            anchor: "breastCenter",
            distance: 1.05,
            breast: "g4",
            labels: [
              atNipple("Mamilo no ponto mais baixo"),
              { structure: "skin", near: "nipple", nearOffsetMm: [0, 60, -25], text: "Polo superior esvaziado" },
              // (seen from the front the lower pole faces down: the front of the pouch is skin from above the areola)
              { structure: "skin", near: "nipple", nearOffsetMm: [-8, 22, -16], text: "Bolsa pendente" },
            ],
            relations: [`No modelo: ${breastFacts("g4")}`, "Na gigantomastia a base da mama se alarga em direção à axila; o sulco continua no lugar"],
          },
          {
            id: "corte-sagital-g4",
            title: "Corte sagital: G4",
            description: "Plano sagital pelo meridiano da mama com gigantomastia: polo superior fino, bolsa espessa e longa pendendo à frente da parede abdominal.",
            structures: ["skin", ...breastParts, "pectoral-fascia", "pectoralis-major", "pectoralis-minor", "intercostal-muscles", ...thoracicCage],
            orientation: "lateral",
            anchor: "breastCenter",
            anchorOffsetMm: [0, 5, 0],
            distance: 0.95,
            breast: "g4",
            cut: { axis: "sagittal", at: "breastCenter", offsetMm: -11 },
            labels: giantLayers,
            relations: [
              "O tecido junto à parede continua no lugar: o crescimento é do tecido à frente da camada de deslizamento",
              `A papila se desvia ${Math.round(measurementsOf("g4").nippleToMidlineMm - measurementsOf(null).nippleToMidlineMm)} mm para o lado e sai deste plano, que segue o meridiano da mama sobre a parede torácica`,
              "Compare com o corte sagital da ptose II",
            ],
          },
        ],
      },
      // which technique for which breast; the techniques themselves are in the groups by degree, after this one
      mammaplastyOverviewPack,
      {
        id: "vascular-mama",
        title: "Irrigação e inervação da mama",
        short: { title: "Vasos e nervos", detail: "Mama" },
        summary: "Fontes arteriais (torácica interna, torácica lateral, toracoacromial, intercostais), os ramos que entram na mama, o septo de Würinger com seus ligamentos e a inervação do complexo areolopapilar.",
        views: [
          {
            id: "arterial",
            title: "Irrigação",
            description: "Mama translúcida sobre as fontes vasculares reais.",
            structures: ["breast", "nipple-areola", "internal-thoracic-vessels", "lateral-thoracic-vessels", "thoracoacromial-vessels", "intercostal-vessels", "axillary-vessels", "subclavian-vessels", ...thoracicCage],
            focus: ["internal-thoracic-vessels", "lateral-thoracic-vessels", "thoracoacromial-vessels"],
            orientation: "anterolateral",
            anchor: "breastCenter",
            distance: 0.85,
            labels: [
              { structure: "internal-thoracic-vessels", near: "breastCenter", text: "Torácica interna (~60%)" },
              { structure: "lateral-thoracic-vessels", near: "breastLateral", text: "Torácica lateral (~30%)" },
              { structure: "thoracoacromial-vessels", near: "axillaryArteryCenter", text: "Toracoacromial (ramo peitoral)" },
              { structure: "intercostal-vessels", near: "breastLateral", text: "Intercostais" },
            ],
            relations: ["Perfurantes mediais da torácica interna emergem do 2º ao 4º espaços intercostais", "A torácica lateral desce pela borda lateral do peitoral menor e irriga o quadrante lateral"],
          },
          {
            id: "inervacao",
            title: "Inervação",
            description: "Nervos intercostais, intercostobraquial e peitorais em relação à mama.",
            structures: ["breast", "nipple-areola", "intercostal-nerves", "intercostobrachial-nerve", "pectoral-nerves", "brachial-plexus", ...thoracicCage],
            focus: ["intercostal-nerves", "intercostobrachial-nerve", "pectoral-nerves"],
            orientation: "anterolateral",
            anchor: "breastCenter",
            distance: 0.85,
            labels: [
              { structure: "intercostal-nerves", near: "breastLateral", text: "Nervos intercostais" },
              { structure: "intercostobrachial-nerve", near: "axillaryArteryCenter", text: "Intercostobraquial" },
              { structure: "pectoral-nerves", near: "axillaryArteryCenter", text: "Nervos peitorais" },
            ],
            relations: ["O CAP recebe principalmente o ramo cutâneo lateral do 4º intercostal", "Os nervos peitorais são motores do peitoral maior e menor (não da mama)"],
          },
          {
            id: "ramos-mamarios",
            title: "Ramos que entram na mama",
            description: "Dos troncos reais ao complexo areolopapilar: perfurantes da torácica interna, ramos da torácica lateral, perfurantes intercostais e ramo da toracoacromial.",
            structures: ["skin", "nipple-areola", ...arterialSources, ...mammaryArteries, ...thoracicCage],
            focus: mammaryArteries,
            orientation: "anterolateral",
            anchor: "nipple",
            distance: 0.5,
            labels: [
              { structure: "internal-thoracic-perforators", near: "breastMedial", nearOffsetMm: [0, 40, 0], text: "Perfurantes mediais (torácica interna, 2º–4º EIC)" },
              { structure: "lateral-mammary-branches", near: "breastLateral", nearOffsetMm: [-20, -10, -30], text: "Ramos mamários laterais" },
              { structure: "intercostal-perforators", near: "inframammaryFold", nearOffsetMm: [35, 55, -9], text: "Perfurantes intercostais (4º–6º EIC)" },
              { structure: "thoracoacromial-mammary-branch", near: "breastLateral", nearOffsetMm: [-20, 60, -30], text: "Ramo da toracoacromial" },
            ],
            relations: [
              "Medial: perfurantes da torácica interna, superficiais, do esterno à borda medial e superior da aréola: base dos pedículos superomedial, medial e superior",
              "Lateral: ramos da torácica lateral contornam a borda do peitoral maior: base do pedículo lateral",
              "Profundo: perfurantes intercostais e ramo da toracoacromial atravessam o peitoral maior e seguem pelo septo: base dos pedículos inferior e central",
              schematicNote,
            ],
          },
          {
            id: "septo",
            title: "Septo de Würinger e ligamentos",
            description: "Septo horizontal da 5ª costela ao mamilo, ligamentos medial e lateral e ligamento do sulco inframamário: a suspensão fascial da glândula.",
            structures: ["skin", "nipple-areola", ...breastSuspension, "intercostal-perforators", "thoracoacromial-mammary-branch", "fourth-intercostal-lateral-branch", "pectoralis-major", "serratus-anterior", ...thoracicCage],
            focus: breastSuspension,
            orientation: "anterolateral",
            anchor: "nipple",
            distance: 0.5,
            labels: [
              { structure: "horizontal-septum", near: "nipple", nearOffsetMm: [10, 0, -30], text: "Septo horizontal" },
              { structure: "septum-ligaments", near: "breastMedial", nearOffsetMm: [0, 50, 0], text: "Ligamento medial" },
              { structure: "septum-ligaments", near: "breastLateral", nearOffsetMm: [0, 50, 0], text: "Ligamento lateral" },
              { structure: "inframammary-ligament", near: "inframammaryFold", text: "Ligamento do sulco" },
              { structure: "fourth-intercostal-lateral-branch", near: "breastLateral", text: "Ramo lateral do 4º (nervo intercostal)" },
            ],
            relations: [
              "O septo nasce da fáscia peitoral ao longo da 5ª costela e vai até o mamilo; suas bordas sobem como ligamentos verticais: o conjunto funciona como uma tipoia",
              "Camada cranial do septo: toracoacromial e ramo da torácica lateral. Camada caudal: perfurantes intercostais do 4º ao 6º espaços",
              "O nervo principal do mamilo corre junto ao septo",
              schematicNote,
            ],
          },
          {
            id: "inervacao-cap",
            title: "Inervação do complexo areolopapilar",
            description: "Ramos cutâneos laterais (3º–5º) e anteriores (3º–5º) dos nervos intercostais convergindo para o mamilo e a aréola.",
            structures: ["skin", "nipple-areola", ...mammaryNerves, "horizontal-septum", "pectoralis-major", "serratus-anterior", ...thoracicCage],
            focus: mammaryNerves,
            orientation: "anterolateral",
            anchor: "nipple",
            distance: 0.55,
            labels: [
              { structure: "fourth-intercostal-lateral-branch", near: "breastLateral", nearOffsetMm: [-30, 20, -50], text: "Ramo lateral do 4º (nervo intercostal)" },
              { structure: "lateral-cutaneous-branches", near: "breastLateral", nearOffsetMm: [-30, -40, -50], text: "Ramo lateral do 5º (e do 3º, acima)" },
              { structure: "anterior-cutaneous-branches", near: "breastMedial", nearOffsetMm: [20, 0, 0], text: "Ramos cutâneos anteriores" },
            ],
            relations: [
              "Ramo profundo do 4º intercostal: na fáscia peitoral até o meio da mama, depois para a frente, chegando ao mamilo por trás (93% em Schlenz et al., 2000)",
              "Ramo superficial: pelo subcutâneo até a borda lateral da aréola (7%)",
              "Ramos anteriores: superficiais, do esterno à borda medial da aréola",
              schematicNote,
            ],
          },
          {
            id: "corte-septo",
            title: "Corte sagital: septo e vasos",
            description: "Plano sagital pelo mamilo: o septo horizontal entre a camada vascular cranial e a caudal, da parede ao mamilo.",
            structures: ["skin", "breast", "nipple-areola", "horizontal-septum", "inframammary-ligament", "intercostal-perforators", "thoracoacromial-mammary-branch", "fourth-intercostal-lateral-branch", "pectoral-fascia", "pectoralis-major", "intercostal-muscles", ...thoracicCage],
            focus: ["horizontal-septum", "intercostal-perforators", "thoracoacromial-mammary-branch"],
            orientation: "lateral",
            anchor: "breastCenter",
            distance: 0.6,
            cut: { axis: "sagittal", at: "nipple" },
            labels: [
              { structure: "horizontal-septum", near: "nipple", nearOffsetMm: [4, 0, -45], text: "Septo horizontal" },
              { structure: "thoracoacromial-mammary-branch", near: "breastCenter", nearOffsetMm: [0, 40, -10], text: "Ramo da toracoacromial" },
              { structure: "intercostal-perforators", near: "breastCenter", nearOffsetMm: [0, -20, -30], text: "Perfurantes intercostais" },
              { structure: "inframammary-ligament", near: "inframammaryFold", text: "Ligamento do sulco" },
              atNipple("Papila"),
              onCut("breast", "nipple", [0, -16, -35], "Lobos da glândula"),
              onCut("pectoralis-major", "breastCenter", [-11, 58, -62], "Peitoral maior"),
              onCut("chest-wall", "breastCenter", [-11, 9, -81], "5ª costela", { part: true }),
            ],
            relations: [
              "Acima do septo: glândula cranial e ramo da toracoacromial. Abaixo: glândula caudal e perfurantes intercostais",
              "O pedículo inferior leva a parte caudal com as perfurantes; o superior, a parte cranial sem a base profunda",
              schematicNote,
            ],
          },
          {
            id: "septo-ptose",
            title: "Septo e vasos na ptose",
            description: "Mama com ptose grau II: o mamilo desce, o septo deixa de ser horizontal e os ramos que chegam ao complexo areolopapilar se alongam.",
            structures: ["skin", "nipple-areola", ...breastSuspension, ...mammaryArteries, "fourth-intercostal-lateral-branch", ...arterialSources, ...thoracicCage],
            focus: ["horizontal-septum", ...mammaryArteries],
            orientation: "anterolateral",
            anchor: "nipple",
            anchorOffsetMm: [-20, 50, -15],
            distance: 0.6,
            narrow: 1.1,
            breast: "ptose-2",
            labels: [
              { structure: "horizontal-septum", near: "nipple", nearOffsetMm: [10, 0, -30], text: "Septo, agora oblíquo" },
              { structure: "internal-thoracic-perforators", near: "breastMedial", nearOffsetMm: [0, 40, 0], text: "Perfurantes mediais (alongadas)" },
              { structure: "lateral-mammary-branches", near: "breastLateral", nearOffsetMm: [-20, -10, -30], text: "Ramos laterais" },
            ],
            relations: [
              "As origens na parede não se movem; o que se alonga é o trecho dentro da mama",
              "Quanto maior a distância até o mamilo, mais longo o pedículo e maior a subida do complexo areolopapilar na cirurgia",
              "Vasos e nervos são levados pelo mesmo mapa da mama e mantêm o calibre; o septo acompanha a glândula",
              schematicNote,
            ],
          },
          ...(["g3", "g4"] as const).map((state): PackView => ({
            id: `septo-${state}`,
            title: `Septo e vasos em ${state.toUpperCase()}`,
            description:
              state === "g3"
                ? "Mama G3 (ptose grau III, hipertrofia grau III): o septo desce quase vertical até o mamilo, no contorno mais baixo, e os ramos que chegam ao complexo areolopapilar ficam cerca de 30% mais longos que na ptose II."
                : "Mama G4 (gigantomastia): os ramos para o complexo areolopapilar passam de 30 cm (perfurante do 2º espaço: 34 cm) e o septo vira uma lâmina longa e oblíqua dentro da bolsa.",
            structures: ["skin", "nipple-areola", ...breastSuspension, ...mammaryArteries, "fourth-intercostal-lateral-branch", "lateral-cutaneous-branches", "anterior-cutaneous-branches", ...arterialSources, ...thoracicCage],
            focus: ["horizontal-septum", ...mammaryArteries],
            orientation: "anterolateral",
            anchor: "nipple",
            anchorOffsetMm: [-25, state === "g3" ? 65 : 75, -20],
            distance: state === "g3" ? 0.75 : 0.85,
            narrow: state === "g3" ? 1.1 : 1.15,
            breast: state,
            labels: [
              { structure: "horizontal-septum", near: "nipple", nearOffsetMm: [10, 0, -30], text: "Septo, quase vertical" },
              { structure: "internal-thoracic-perforators", near: "breastMedial", nearOffsetMm: [0, 40, 0], text: "Perfurantes mediais (mais longas)" },
              { structure: "intercostal-perforators", near: "nipple", nearOffsetMm: [0, 40, -40], text: "Perfurantes intercostais: vão pelo septo" },
              { structure: "lateral-mammary-branches", near: "breastLateral", nearOffsetMm: [-20, -10, -30], text: "Ramos laterais" },
            ],
            relations: [
              `No modelo: ${breastFacts(state)}`,
              "O comprimento de cada ramo em cada forma da mama está na ficha do ramo; o calibre é o mesmo (não há estudo que mostre vasos mais calibrosos na hipertrofia)",
              "O trajeto não muda com o tamanho da mama (Sarhadi et al., 1996); muda o comprimento. A sensibilidade do complexo areolopapilar cai com o tamanho e a ptose (Tairych et al., 1998)",
              "Onde a bolsa afina a camada sob a pele, os ramos superficiais são afastados da pele o bastante para não atravessá-la",
              schematicNote,
            ],
          })),
        ],
      },
      {
        id: "linfatica",
        title: "Drenagem linfática",
        summary: "Linfonodos axilares, interpeitorais e paraesternais e sua referência ao peitoral menor.",
        views: [
          {
            id: "grupos",
            title: "Grupos linfonodais",
            description: "Cada grupo acompanha um vaso: o anterior, a torácica lateral; o posterior, a subescapular e a toracodorsal; o lateral, a veia axilar junto ao braço. O central fica atrás do peitoral menor e o apical, medial a ele.",
            structures: ["breast", "nipple-areola", "axillary-lymph-nodes", "axillary-vessels", "lateral-thoracic-vessels", "subscapular-vessels", "thoracodorsal-vessels", "internal-thoracic-vessels", "pectoralis-minor", ...thoracicCage],
            focus: ["axillary-lymph-nodes"],
            orientation: "anterolateral",
            anchor: "axillaryArteryCenter",
            distance: 0.8,
            labels: [
              { structure: "axillary-lymph-nodes", near: "nodesAnterior", text: "Anterior (peitoral)" },
              { structure: "axillary-lymph-nodes", near: "nodesPosterior", text: "Posterior (subescapular)" },
              { structure: "axillary-lymph-nodes", near: "nodesLateral", text: "Lateral (umeral)" },
              { structure: "axillary-lymph-nodes", near: "nodesCentral", text: "Central" },
              { structure: "axillary-lymph-nodes", near: "nodesApical", text: "Apical" },
              { structure: "axillary-lymph-nodes", near: "nodesInterpectoral", text: "Interpeitorais (Rotter)" },
              { structure: "axillary-lymph-nodes", near: "nodesParasternal", text: "Paraesternais" },
              { structure: "pectoralis-minor", near: "axillaryArteryCenter", text: "Peitoral menor" },
            ],
            relations: ["~75% da linfa mamária drena para a axila; quadrantes mediais também para a cadeia paraesternal", "O sentinela costuma estar no nível I, no grupo anterior"],
          },
          {
            id: "berg",
            title: "Níveis de Berg",
            description: "Peitoral menor como referência para os níveis I, II e III.",
            structures: ["pectoralis-minor", "axillary-lymph-nodes", "axillary-vessels", "serratus-anterior", ...thoracicCage],
            orientation: "anterolateral",
            space: "berg-levels",
            labels: bergLabels,
            relations: ["Nível I: lateral à borda lateral do peitoral menor", "Nível II: posterior ao peitoral menor", "Nível III: medial à borda medial, até o ápice"],
          },
        ],
      },
      {
        id: "planos-reconstrucao",
        title: "Planos de reconstrução",
        short: { title: "Reconstrução", detail: "Planos" },
        summary: "Plano pré-peitoral e loja subpeitoral: limites e estruturas em risco.",
        views: [
          {
            id: "pre-peitoral",
            title: "Plano pré-peitoral",
            description: "Mama afastada medialmente expondo a fáscia peitoral; paredes coloridas.",
            structures: [...breastParts, "pectoral-fascia", "pectoralis-major", "serratus-anterior", "latissimus-dorsi", ...thoracicCage, "internal-thoracic-vessels"],
            orientation: "anterolateral",
            space: "prepectoral",
            ask: [
              { structure: "pectoral-fascia", near: "breastCenter" },
              { structure: "serratus-anterior", near: "breastCenter", nearOffsetMm: [-70, -40, -30] },
              { structure: "latissimus-dorsi", near: "latissimusAnteriorBorder.1" },
            ],
            manipulations: { breast: 0.7 },
            relations: ["Limites: sulco inframamário, clavícula, borda esternal e linha axilar anterior", "Perfurantes da torácica interna na borda medial da loja"],
          },
          {
            id: "subpeitoral",
            title: "Loja subpeitoral",
            description: "Peitoral maior rebatido expondo o peitoral menor e a parede costal.",
            structures: ["pectoralis-major", "pectoralis-minor", "serratus-anterior", "intercostal-muscles", ...thoracicCage, "thoracoacromial-vessels", "pectoral-nerves", "internal-thoracic-vessels"],
            orientation: "anterolateral",
            turn: [35, 0],
            space: "subpectoral",
            ask: [
              { structure: "pectoralis-minor", near: "pectoralis-minor" },
              { structure: "serratus-anterior", near: "breastCenter", nearOffsetMm: [-70, -40, -30] },
              { structure: "intercostal-muscles", near: "breastCenter" },
              { structure: "thoracoacromial-vessels", near: "thoracoacromial-vessels" },
              { structure: "pectoral-nerves", near: "pectoral-nerves" },
            ],
            manipulations: { "pec-major": 1 },
            relations: ["Ramo peitoral da toracoacromial e nervos peitorais na face profunda do peitoral maior", "Liberação das origens inferiores do peitoral maior define o dual-plane"],
          },
        ],
      },
    ],
  },
  // reduction mammaplasty: one group per degree of ptosis (I, II, III) and per hypertrophy (G3, G4)
  ...mammaplastyGroups,
  // mastectomy and immediate reconstruction with pedicled myocutaneous flaps (src/data/reconstruction.ts)
  reconstructionGroup,
  {
    id: "axila",
    title: "Axila",
    description: "Dissecção axilar e seus marcos: fáscias, paredes, conteúdo neurovascular e zona de dissecção.",
    packs: [
      {
        id: "disseccao-axilar",
        title: "Dissecção axilar",
        summary: "Da fáscia aos limites: como a axila se apresenta em cada plano.",
        views: [
          {
            id: "fascia-musculo",
            title: "Fáscia e músculos",
            description: "Fáscias peitoral e clavipeitoral sobre a musculatura que forma as paredes da axila.",
            structures: ["pectoral-fascia", "clavipectoral-fascia", "deltoid-fascia", "pectoralis-major", "pectoralis-minor", "latissimus-dorsi", "serratus-anterior", "teres-major", "subscapularis", "coracobrachialis-biceps", ...thoracicCage, "axilla"],
            focus: ["pectoral-fascia", "clavipectoral-fascia"],
            orientation: "axillary",
            anchor: "axillaryArteryCenter",
            distance: 0.7,
            labels: [
              { structure: "clavipectoral-fascia", near: "axillaryArteryCenter", text: "Fáscia clavipeitoral" },
              { structure: "pectoralis-major", near: "axillaryArteryCenter", text: "Peitoral maior (prega anterior)", roamMm: 50 },
              { structure: "latissimus-dorsi", near: "latissimusAnteriorBorder.0", text: "Grande dorsal (prega posterior)", roamMm: 50 },
            ],
            relations: ["A fáscia clavipeitoral continua como ligamento suspensor da axila até a fáscia axilar", "As pregas axilares anterior e posterior são formadas pelo peitoral maior e pelo grande dorsal"],
          },
          {
            id: "limites",
            title: "Limites sem fáscia",
            description: "Sem fáscias: paredes da pirâmide axilar destacadas por cor e o conteúdo neurovascular.",
            structures: ["pectoralis-major", "pectoralis-minor", "subclavius", "subscapularis", "teres-major", "latissimus-dorsi", "serratus-anterior", "coracobrachialis-biceps", "axilla", ...axillaryVessels, ...axillaryNerves, "brachial-plexus", "axillary-lymph-nodes"],
            orientation: "axillary",
            space: "axilla",
            relations: ["Anterior: peitorais e subclávio · Posterior: subescapular, redondo maior e GD · Medial: serrátil · Lateral: sulco intertubercular"],
          },
          {
            id: "abducao",
            title: "Braço a 90° (braçadeira)",
            description: "Posição operatória da linfadenectomia: abdução de 90° com leve rotação externa. Peitoral maior, grande dorsal e redondo maior alongam-se e a base da axila se abre.",
            structures: ["pectoralis-major", "pectoralis-minor", "latissimus-dorsi", "teres-major", "subscapularis", "serratus-anterior", "coracobrachialis-biceps", "deltoid", "axilla", ...axillaryVessels, ...axillaryNerves, "brachial-plexus", "axillary-lymph-nodes", ...thoracicCage],
            focus: ["pectoralis-major", "latissimus-dorsi", "axillary-vessels"],
            orientation: "axillary",
            anchor: "axillaryArteryCenter",
            distance: 0.95,
            turn: [30, -45],
            pose: "abducao-90",
            labels: [
              { structure: "pectoralis-major", near: "axillaryArteryCenter", nearOffsetMm: [0, -40, 30], text: "Prega anterior (peitoral maior)", roamMm: 50 },
              { structure: "latissimus-dorsi", near: "latissimusAnteriorBorder.0", nearOffsetMm: [8, -60, -5], text: "Prega posterior (GD)", roamMm: 40 },
              { structure: "axillary-vessels", near: "axillaryArteryCenter", text: "Veia/artéria axilares" },
              { structure: "intercostobrachial-nerve", near: "axillaryArteryCenter", text: "Intercostobraquial" },
              { structure: "long-thoracic-nerve", near: "thoracodorsalArteryDistal", text: "Torácico longo (sobre o serrátil)" },
              { structure: "thoracodorsal-vessels", near: "thoracodorsalArteryDistal", text: "Pedículo toracodorsal" },
            ],
            relations: [
              "Na abdução, as pregas axilares (peitoral maior e GD) se afastam e a base da axila se abre",
              "O feixe axilar acompanha o úmero: no modelo, a veia axilar sobe cerca de 4 cm",
              "Abdução acima de 90° na braçadeira tensiona o plexo braquial contra a cabeça do úmero (risco de neuropraxia)",
            ],
          },
          {
            id: "zona",
            title: "Zona de dissecção",
            description: "Polígono projetado cujos vértices são pontos reais das estruturas-limite da linfadenectomia (níveis I–II).",
            structures: ["axillary-vessels", "thoracodorsal-vessels", "thoracodorsal-nerve", "long-thoracic-nerve", "intercostobrachial-nerve", "serratus-anterior", "latissimus-dorsi", "pectoralis-minor", "subscapularis", "axillary-lymph-nodes", ...thoracicCage],
            focus: ["thoracodorsal-nerve", "long-thoracic-nerve", "axillary-vessels"],
            orientation: "axillary",
            anchor: "thoracodorsalArteryOrigin",
            distance: 0.85,
            zones: [
              {
                label: "Zona de dissecção axilar (níveis I–II)",
                color: "#22d3ee",
                corners: [
                  { structure: "axillary-vessels", near: "latissimusAnteriorBorder.0", nearOffsetMm: [-45, 0, 0] },
                  { structure: "axillary-vessels", near: "pectoralis-minor" },
                  { structure: "serratus-anterior", near: "pectoralis-minor", nearOffsetMm: [0, -100, 0] },
                  { structure: "latissimus-dorsi", near: "latissimusAnteriorBorder.0", nearOffsetMm: [16, -84, -5] },
                  { structure: "latissimus-dorsi", near: "latissimusAnteriorBorder.0" },
                ],
                edgeLabels: ["Superior: veia axilar", "Medial: peitoral menor / parede torácica", "Inferior: n. intercostobraquial / 4º espaço", "Lateral: borda anterior do GD", null],
              },
            ],
            relations: ["Limite superior: face inferior da veia axilar", "Medial: parede torácica com o nervo torácico longo aderido ao serrátil", "Lateral: borda anterior do grande dorsal", "Posterior: subescapular com o pedículo toracodorsal", "Zona aproximada: vértices em pontos reais das estruturas, não um volume segmentado"],
          },
          {
            id: "berg",
            title: "Níveis de Berg",
            description: "Peitoral maior removido; peitoral menor como referência dos níveis.",
            structures: ["pectoralis-minor", "axillary-lymph-nodes", "axillary-vessels", "serratus-anterior", "long-thoracic-nerve", "thoracodorsal-nerve", ...thoracicCage],
            orientation: "anterolateral",
            space: "berg-levels",
            labels: bergLabels,
            relations: ["O nível III exige afastar ou seccionar o peitoral menor", "Veia axilar é o limite superior dos níveis I e II"],
          },
        ],
      },
      {
        id: "marcos-axila",
        title: "Marcos anatômicos da axila",
        short: { title: "Marcos da axila" },
        summary: "Nervos a preservar, eixo vascular e espaço interpeitoral.",
        views: [
          {
            id: "nervos",
            title: "Nervos a preservar",
            description: "Torácico longo, toracodorsal, intercostobraquial e peitorais no contexto do plexo braquial.",
            structures: [...axillaryNerves, "brachial-plexus", "axillary-vessels", "serratus-anterior", "subscapularis", ...thoracicCage],
            focus: axillaryNerves,
            orientation: "axillary",
            anchor: "thoracodorsalArteryOrigin",
            distance: 0.6,
            labels: [
              { structure: "long-thoracic-nerve", near: "thoracodorsalArteryDistal", text: "Torácico longo (serrátil)" },
              { structure: "thoracodorsal-nerve", near: "thoracodorsalArteryOrigin", text: "Toracodorsal (GD)" },
              { structure: "intercostobrachial-nerve", near: "axillaryArteryCenter", text: "Intercostobraquial (T2)" },
              { structure: "pectoral-nerves", near: "axillaryArteryCenter", text: "Peitorais medial e lateral" },
            ],
            relations: ["O torácico longo corre na face superficial do serrátil, na linha axilar média", "O toracodorsal acompanha os vasos toracodorsais sobre o subescapular", "O intercostobraquial cruza a axila transversalmente abaixo da veia axilar"],
          },
          {
            id: "axila-aberta",
            title: "Mão atrás da cabeça",
            description: "Abdução de 130° com rotação externa: a axila fica mais rasa e o feixe neurovascular é estirado em torno do coracoide e do peitoral menor.",
            structures: [...axillaryNerves, "brachial-plexus", "arm-nerves", ...axillaryVessels, "brachial-vessels", "pectoralis-minor", "pectoralis-major", "latissimus-dorsi", "serratus-anterior", "subscapularis", "teres-major", "axilla", ...thoracicCage],
            focus: ["brachial-plexus", "arm-nerves", "axillary-vessels", "pectoralis-minor"],
            orientation: "axillary",
            anchor: "axillaryArteryCenter",
            distance: 0.8,
            turn: [30, 0],
            pose: "abducao-130",
            translucent: ["pectoralis-major"],
            labels: [
              { structure: "pectoralis-minor", near: "axillaryArteryCenter", nearOffsetMm: [2, -30, 28], text: "Peitoral menor (fulcro)", roamMm: 25 },
              { structure: "brachial-plexus", near: "axillaryArteryCenter", nearOffsetMm: [37, 38, 1], text: "Plexo braquial estirado", roamMm: 40 },
              { structure: "long-thoracic-nerve", near: "thoracodorsalArteryOrigin", nearOffsetMm: [-8, -32, 0], text: "Torácico longo", roamMm: 60 },
              { structure: "thoracodorsal-nerve", near: "thoracodorsalArteryOrigin", text: "Toracodorsal" },
            ],
            relations: [
              "Em hiperabdução o feixe axilar angula sob o peitoral menor e o coracoide (mecanismo da síndrome de hiperabdução)",
              "A escápula roda para cima: o ângulo inferior e o pedículo toracodorsal deslocam-se lateral e anteriormente",
              "Os nervos torácico longo e toracodorsal permanecem nos seus planos (serrátil e face profunda do GD)",
            ],
          },
          {
            id: "vascular",
            title: "Eixo vascular axilar",
            description: "Artéria e veia axilares e seus ramos em relação ao peitoral menor.",
            structures: [...axillaryVessels, "circumflex-humeral-vessels", "subclavian-vessels", "pectoralis-minor", "axilla", ...thoracicCage],
            focus: ["axillary-vessels"],
            orientation: "anterolateral",
            anchor: "axillaryArteryCenter",
            distance: 0.6,
            labels: [
              { structure: "axillary-vessels", near: "axillaryArteryCenter", text: "Artéria/veia axilares" },
              { structure: "thoracoacromial-vessels", near: "axillaryArteryCenter", text: "Toracoacromial (2ª parte)" },
              { structure: "lateral-thoracic-vessels", near: "axillaryArteryCenter", nearOffsetMm: [0, -45, 20], text: "Torácica lateral (2ª parte)" },
              { structure: "subscapular-vessels", near: "thoracodorsalArteryOrigin", text: "Subescapular (3ª parte)" },
            ],
            relations: ["O peitoral menor divide a artéria axilar em três partes", "A veia axilar fica anteromedial à artéria"],
          },
          {
            id: "rotter",
            title: "Espaço de Rotter",
            description: "Peitoral maior rebatido: espaço entre os peitorais com linfonodos e nervos.",
            structures: ["pectoralis-major", "pectoralis-minor", "pectoral-nerves", "thoracoacromial-vessels", "axillary-lymph-nodes", ...thoracicCage],
            orientation: "anterolateral",
            turn: [35, 0],
            distance: 0.64,
            space: "rotter",
            manipulations: { "pec-major": 1 },
            relations: ["Nervo peitoral lateral e ramos peitorais da toracoacromial atravessam o espaço", "Linfonodos interpeitorais: considerados nível II"],
          },
          {
            id: "corte",
            title: "Corte transversal da axila",
            description: "Plano axial no nível da artéria axilar: paredes e conteúdo no mesmo corte.",
            structures: ["pectoralis-major", "pectoralis-minor", "subscapularis", "teres-major", "latissimus-dorsi", "serratus-anterior", "coracobrachialis-biceps", "axilla", ...thoracicCage, ...axillaryVessels, "brachial-plexus", ...axillaryNerves, "axillary-lymph-nodes", "skin"],
            orientation: "anterior",
            turn: [0, 50],
            anchor: "axillaryArteryCenter",
            anchorOffsetMm: [10, -15, -5],
            distance: 0.6,
            cut: { axis: "transverse", at: "axillaryArteryCenter", offsetMm: -15 },
            labels: [
              onCut("pectoralis-major", "axillaryArteryCenter", [40, -15, 60], "Peitoral maior"),
              onCut("pectoralis-minor", "axillaryArteryCenter", [8, -15, 23], "Peitoral menor"),
              onCut("axillary-vessels", "axillaryArteryCenter", [-19, -15, 8], "Veia axilar", { part: true }),
              onCut("axillary-vessels", "axillaryArteryCenter", [-23, -15, -6], "Artéria axilar", { part: true }),
              onCut("axillary-lymph-nodes", "nodesCentral", [-5, 6, 3], "Linfonodos centrais", { part: true }),
              onCut("long-thoracic-nerve", "axillaryArteryCenter", [6, -15, -6], "Nervo torácico longo"),
              onCut("serratus-anterior", "axillaryArteryCenter", [11, -15, -11], "Serrátil anterior"),
              onCut("subscapularis", "axillaryArteryCenter", [17, -15, -55], "Subescapular"),
              onCut("coracobrachialis-biceps", "axillaryArteryCenter", [-30, -15, 5], "Coracobraquial e bíceps"),
              onCut("axilla", "axillaryArteryCenter", [-53, -15, -7], "Úmero", { part: true }),
              onCut("axilla", "axillaryArteryCenter", [13, -15, -64], "Escápula", { part: true }),
            ],
            relations: ["No corte, o feixe axilar fica entre as paredes anterior (peitorais) e posterior (subescapular)"],
          },
        ],
      },
    ],
  },
  {
    id: "retalhos",
    title: "Retalhos",
    description: "Anatomia aplicada aos retalhos do grande dorsal e toracolateral.",
    packs: [
      {
        id: "grande-dorsal",
        title: "Grande dorsal",
        summary: "Músculo, origens e inserção, pedículo toracodorsal, planos e triângulos de referência.",
        views: [
          {
            id: "musculo",
            title: "Músculo e origens",
            description: "Grande dorsal com trapézio, fáscia toracolombar, crista ilíaca e escápula.",
            structures: ["latissimus-dorsi", "trapezius", "thoracolumbar-fascia", "iliac-crest", "teres-major", "axilla", ...thoracicCage, "skin"],
            focus: ["latissimus-dorsi"],
            orientation: "posterior",
            anchor: "latissimusCenter",
            labels: [
              { structure: "latissimus-dorsi", near: "latissimusInferior", text: "Origem: fáscia toracolombar / crista ilíaca", roamMm: 60 },
              { structure: "latissimus-dorsi", near: "latissimusAnteriorBorder.1", nearOffsetMm: [-8, 50, -5], text: "Borda anterior livre", roamMm: 40 },
              { structure: "latissimus-dorsi", near: "scapulaInferiorAngle", text: "Borda superior: cobre o ângulo inferior da escápula", roamMm: 25 },
              { structure: "trapezius", near: "trapeziusInferiorBorder", text: "Trapézio (borda inferior)", roamMm: 30 },
            ],
            relations: ["O trapézio recobre a porção superomedial do GD", "O tendão contorna o redondo maior até o sulco intertubercular"],
          },
          {
            id: "pediculo",
            title: "Pedículo toracodorsal",
            description: "Eixo subescapular–toracodorsal e ramo do serrátil até o hilo do músculo.",
            structures: ["latissimus-dorsi", "thoracodorsal-vessels", "thoracodorsal-nerve", "subscapular-vessels", "axillary-vessels", "serratus-anterior", "teres-major", "subscapularis", "long-thoracic-nerve", ...thoracicCage],
            focus: ["thoracodorsal-vessels", "thoracodorsal-nerve", "subscapular-vessels"],
            orientation: "axillary",
            anchor: "thoracodorsalArteryOrigin",
            distance: 0.68,
            turn: [52, -4],
            labels: [
              { structure: "subscapular-vessels", near: "thoracodorsalArteryOrigin", text: "Subescapular" },
              { structure: "subscapular-vessels", near: "thoracodorsalArteryOrigin", nearOffsetMm: [-10, 6, -30], text: "Circunflexa da escápula" },
              { structure: "thoracodorsal-vessels", near: "thoracodorsalArteryDistal", text: "Toracodorsais (hilo)", roamMm: 20 },
              { structure: "thoracodorsal-nerve", near: "thoracodorsalNerveDistal", text: "N. toracodorsal" },
            ],
            relations: ["Hilo na face profunda, ~8–10 cm abaixo da axila e 2–3 cm medial à borda anterior", "O ramo do serrátil permite fluxo retrógrado se o tronco for ligado"],
          },
          {
            id: "decubito-lateral",
            title: "Decúbito lateral (braço fletido 90°)",
            description: "Posição de coleta do retalho: ombro fletido a 90° sobre o apoio. A escápula roda para cima com o braço; o grande dorsal e o redondo maior alongam-se.",
            structures: ["latissimus-dorsi", "teres-major", "trapezius", "rhomboids", "serratus-anterior", "infraspinatus", "teres-minor", "deltoid", "triceps", "axilla", "thoracodorsal-vessels", "thoracodorsal-nerve", "subscapular-vessels", ...thoracicCage],
            focus: ["latissimus-dorsi", "teres-major"],
            orientation: "posterolateral",
            anchor: "latissimusCenter",
            pose: "flexao-90",
            labels: [
              { structure: "latissimus-dorsi", near: "latissimusAnteriorBorder.1", nearOffsetMm: [0, 0, -16], text: "Borda anterior do GD", roamMm: 40 },
              { structure: "latissimus-dorsi", near: "scapulaInferiorAngle", text: "Sobre a ponta da escápula", roamMm: 25 },
              { structure: "teres-major", near: "scapulaInferiorAngle", nearOffsetMm: [-41, 48, 28], text: "Redondo maior" },
              { structure: "trapezius", near: "trapeziusInferiorBorder", text: "Trapézio" },
            ],
            relations: [
              "Com o ombro fletido, o ângulo inferior da escápula desliza lateral e anteriormente sobre o tórax",
              "GD e redondo maior (adutores/extensores) alongam-se: a borda anterior do GD fica mais evidente",
              "O tendão do GD gira com o úmero em torno do redondo maior até o sulco intertubercular",
            ],
          },
          {
            id: "plano",
            title: "Plano GD–serrátil",
            description: "Plano de descolamento da face profunda do GD, com o pedículo.",
            structures: ["latissimus-dorsi", "serratus-anterior", "teres-major", "intercostal-muscles", ...thoracicCage, "thoracodorsal-vessels", "thoracodorsal-nerve", "long-thoracic-nerve"],
            orientation: "posterolateral",
            space: "ld-serratus-plane",
            translucent: ["latissimus-dorsi"],
            relations: ["Descolar de lateral para medial a partir da borda anterior", "O serrátil (e o torácico longo) ficam no plano profundo"],
          },
          {
            id: "triangulos",
            title: "Triângulos de ausculta e de Petit",
            description: "Marcos de superfície do dorso relacionados às bordas do GD.",
            structures: ["latissimus-dorsi", "trapezius", "rhomboids", "external-oblique", "iliac-crest", "axilla", ...thoracicCage],
            orientation: "posterolateral",
            space: "auscultation-triangle",
            narrow: 1.25,
            labels: [{ structure: "external-oblique", near: "iliacCrestTop", text: "Triângulo lombar (Petit)" }],
            relations: ["Ausculta: trapézio, borda superior do GD e borda medial da escápula", "Petit: borda anterior do GD, oblíquo externo e crista ilíaca"],
          },
          latissimusArc,
        ],
      },
      {
        id: "toracolateral",
        title: "Retalho toracolateral",
        short: { title: "Toracolateral", detail: "Retalho" },
        summary: "Parede torácica lateral: pedículos (torácica lateral, perfurantes intercostais e toracodorsais) e zona doadora.",
        views: [
          {
            id: "pediculos",
            title: "Pedículos",
            description: "Fontes vasculares da parede torácica lateral entre a mama e a borda anterior do GD.",
            structures: ["lateral-thoracic-vessels", "thoracodorsal-vessels", "intercostal-vessels", "axillary-vessels", "serratus-anterior", "latissimus-dorsi", "pectoralis-major", "breast", "breast-fat", ...thoracicCage],
            focus: ["lateral-thoracic-vessels", "intercostal-vessels", "thoracodorsal-vessels"],
            orientation: "lateral",
            anchor: "breastLateral",
            anchorOffsetMm: [0, 0, -70],
            distance: 0.75,
            narrow: 1.15,
            labels: [
              { structure: "lateral-thoracic-vessels", near: "breastLateral", text: "Torácica lateral" },
              { structure: "intercostal-vessels", near: "breastLateral", text: "Perfurantes laterais (intercostais, LICAP)" },
              { structure: "thoracodorsal-vessels", near: "thoracodorsalArteryDistal", text: "Toracodorsais (TDAP)" },
              { structure: "latissimus-dorsi", near: "latissimusAnteriorBorder.1", nearOffsetMm: [-6, 40, 0], text: "Borda anterior do GD", roamMm: 40 },
            ],
            relations: ["Perfurantes intercostais laterais emergem ao longo da borda anterior do GD (4º–8º espaços)", "A torácica lateral corre sobre o serrátil, na borda lateral do peitoral menor"],
          },
          {
            id: "zona",
            title: "Zona doadora",
            description: "Polígono sobre a pele lateral delimitado por pontos reais: sulco inframamário, mama lateral, axila e borda do GD.",
            structures: ["skin", "breast", "breast-fat", "latissimus-dorsi", "serratus-anterior", "lateral-thoracic-vessels", "intercostal-vessels", ...thoracicCage],
            orientation: "lateral",
            anchor: "breastLateral",
            distance: 0.8,
            zones: [
              {
                label: "Zona doadora toracolateral (aproximada)",
                color: "#f472b6",
                corners: [
                  { structure: "skin", near: "axillaryArteryCenter", offsetMm: [0, -40, 0] },
                  { structure: "skin", near: "latissimusAnteriorBorder.0", offsetMm: [0, -50, 0] },
                  { structure: "skin", near: "inframammaryFold", offsetMm: [-60, -20, -40] },
                  { structure: "skin", near: "inframammaryFold" },
                ],
                edgeLabels: ["Superior: prega axilar", "Posterior: borda anterior do GD", "Inferior: prolongamento do sulco", "Anterior: sulco inframamário / mama"],
              },
            ],
            relations: ["O retalho gira para o quadrante lateral/inferior da mama", "Zona aproximada: depende da frouxidão cutânea (pinch test)"],
          },
          {
            id: "corte",
            title: "Corte transversal lateral",
            description: "Camadas da parede lateral no nível do sulco: pele, gordura, serrátil, GD e costelas.",
            structures: ["skin", ...breastParts, "serratus-anterior", "latissimus-dorsi", "external-oblique", "intercostal-muscles", ...thoracicCage, "intercostal-vessels", "lateral-thoracic-vessels"],
            orientation: "lateral",
            turn: [0, 50],
            anchor: "inframammaryFold",
            anchorOffsetMm: [-24, 20, -92],
            distance: 0.6,
            cut: { axis: "transverse", at: "inframammaryFold", offsetMm: 20 },
            labels: [
              onCut("skin", "inframammaryFold", [-64, 20, -100], "Pele"),
              onCut("breast-fat", "inframammaryFold", [3, 20, 1], "Tecido adiposo"),
              onCut("serratus-anterior", "inframammaryFold", [-46, 20, -95], "Serrátil anterior"),
              onCut("latissimus-dorsi", "latissimusCenter", [-48, 25, 17], "Grande dorsal"),
              onCut("external-oblique", "inframammaryFold", [-45, 20, -114], "Oblíquo externo"),
              onCut("chest-wall", "inframammaryFold", [-38, 20, -100], "7ª costela", { part: true }),
              onCut("intercostal-muscles", "inframammaryFold", [-36, 20, -135], "Intercostais"),
              onCut("intercostal-vessels", "inframammaryFold", [-39, 20, -119], "Vasos intercostais"),
            ],
            relations: ["Da superfície: pele → subcutâneo → fáscia → serrátil/GD → costelas e intercostais"],
          },
        ],
      },
    ],
  },
  {
    id: "parede-ombro",
    title: "Parede torácica e ombro",
    description: "Estruturas de referência da parede torácica e dos espaços posteriores do ombro.",
    packs: [
      {
        id: "parede-toracica",
        title: "Parede torácica",
        summary: "Arcabouço costal, músculos intercostais e feixes intercostais.",
        views: [
          {
            id: "arcabouco",
            title: "Arcabouço e músculos",
            description: "Costelas, cartilagens, esterno e músculos da parede.",
            structures: [...thoracicCage, "intercostal-muscles", "serratus-anterior", "pectoralis-minor", "external-oblique", "axilla"],
            orientation: "anterolateral",
            anchor: "breastCenter",
            labels: [
              { structure: "chest-wall", near: "breastCenter", nearOffsetMm: [99, 50, -35], text: "Esterno", roamMm: 20 },
              { structure: "costal-cartilages", near: "breastCenter", nearOffsetMm: [60, -10, -25], text: "Cartilagem costal", roamMm: 30 },
              { structure: "intercostal-muscles", near: "breastCenter", text: "Intercostais" },
              { structure: "pectoralis-minor", near: "pectoralis-minor", text: "Peitoral menor" },
              { structure: "serratus-anterior", near: "breastCenter", nearOffsetMm: [-42, 0, -100], text: "Serrátil anterior", roamMm: 30 },
              { structure: "external-oblique", near: "inframammaryFold", nearOffsetMm: [-30, -65, -34], text: "Oblíquo externo: interdigita com o serrátil", roamMm: 40 },
              { structure: "external-oblique", near: "inframammaryFold", nearOffsetMm: [65, -85, 35], text: "Aponeurose: lâmina anterior da bainha do reto", roamMm: 40 },
            ],
            relations: ["O serrátil interdigita com o oblíquo externo nas costelas inferiores", "O músculo do oblíquo externo termina pouco antes da borda lateral do reto e na altura da espinha ilíaca anterossuperior; dali em diante é aponeurose, que passa à frente do reto e forma a lâmina anterior da bainha"],
          },
          {
            id: "feixes",
            title: "Feixes intercostais (corte)",
            description: "Corte transversal mostrando vasos e nervos intercostais e torácicos internos.",
            structures: [...thoracicCage, "intercostal-muscles", "intercostal-vessels", "intercostal-nerves", "internal-thoracic-vessels", "serratus-anterior", "pectoralis-major"],
            orientation: "anterior",
            turn: [0, 50],
            anchor: "breastCenter",
            anchorOffsetMm: [50, -4, -90],
            distance: 0.62,
            narrow: 1.35,
            cut: { axis: "transverse", at: "nipple", offsetMm: 10 },
            labels: [
              onCut("intercostal-vessels", "breastCenter", [-7, -4, -76], "Veia intercostal", { part: true }),
              onCut("intercostal-vessels", "breastCenter", [-12, -4, -78], "Artéria intercostal", { part: true }),
              onCut("intercostal-nerves", "breastCenter", [-9, -4, -79], "Nervo intercostal"),
              onCut("internal-thoracic-vessels", "breastCenter", [62, -4, -39], "Vasos torácicos internos", { part: true }),
              onCut("chest-wall", "breastCenter", [99, -4, -26], "Corpo do esterno", { part: true }),
              onCut("costal-cartilages", "breastCenter", [42, -4, -37], "Cartilagem costal"),
              onCut("pectoralis-major", "breastCenter", [25, -4, -35], "Peitoral maior"),
              onCut("intercostal-muscles", "breastCenter", [-18, -4, -91], "Intercostais"),
              onCut("serratus-anterior", "breastCenter", [-40, -4, -170], "Serrátil anterior"),
            ],
            relations: ["O feixe intercostal corre no sulco costal (veia, artéria, nervo de cima para baixo)"],
          },
        ],
      },
      {
        id: "espacos-ombro",
        title: "Espaços posteriores do ombro",
        short: { title: "Espaços do ombro" },
        summary: "Espaços quadrangular e triangular e suas estruturas.",
        views: [
          {
            id: "quadrangular",
            title: "Quadrangular e triangular",
            description: "Redondos, cabeça longa do tríceps e úmero com os vasos circunflexos.",
            structures: ["teres-major", "teres-minor", "triceps", "axilla", "circumflex-humeral-vessels", "subscapular-vessels", "arm-nerves", "infraspinatus"],
            orientation: "posterior",
            space: "quadrangular-space",
            turn: [25, 0],
            distance: 0.5,
            ask: [
              { structure: "teres-minor", near: "teres-minor" },
              { structure: "teres-major", near: "teres-major" },
              { structure: "infraspinatus", near: "infraspinatus" },
              { structure: "triceps", near: "circumflex-humeral-vessels" },
              { structure: "circumflex-humeral-vessels", near: "circumflex-humeral-vessels" },
              { structure: "arm-nerves", near: "circumflex-humeral-vessels" },
            ],
            relations: ["Quadrangular: nervo axilar e circunflexa posterior do úmero", "Triangular: circunflexa da escápula"],
          },
        ],
      },
    ],
  },
];

export const allPacks = packGroups.flatMap((group) => group.packs.map((pack) => ({ group, pack })));
export const packFolders: PackFolder[] = [mammaplastyFolder];
