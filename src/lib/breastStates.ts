/**
 * Breast states (ptosis grades with their hypertrophy) of the hybrid model. The chart and the measurements come from
 * scripts/hybrid/build_breast.py; the deformation itself is evaluated here, on the device, by
 * src/lib/breastMap.ts (a few kB of parameters instead of megabytes of per-vertex deltas).
 */
import data from "@/data/breastModel.json";
import habitusData from "@/data/habitusModel.json";
import { assetUrl } from "@/lib/assets";
import { blendStates, BreastSide, nacFrameAt, NippleAreola, REFERENCE_LEVEL, type BreastModelParams, type BreastSideData, type BreastStateData, type NacPart } from "@/lib/breastMap";
import { Habitus, type HabitusData } from "@/lib/habitusMap";

export type BreastSideId = "op" | "contra";

export type BreastMeasurement = {
  /** nipple height relative to the inframammary fold on the breast meridian (mm, + above) */
  nippleToFoldMm: number;
  lowestContourToFoldMm: number;
  nippleAboveLowestContourMm: number;
  /** sternal notch to nipple, over the skin */
  notchToNippleMm: number;
  /** nipple to fold along the lower pole skin */
  nippleToFoldSkinMm: number;
  /** from the plane of the midline to the nipple, straight across */
  nippleToMidlineMm: number;
  projectionMm: number;
  nipple: [number, number, number];
  /** the rib or the intercostal space at the height of the nipple and of the fold ("4º espaço intercostal"); null below the ribs */
  nippleLevel: string | null;
  foldLevel: string | null;
  regnault: string;
  /** volume of the mound in front of the trunk surface, and its gain over the breast as scanned */
  volumeMl: number;
  volumeGainPct: number;
  /** a reduction of this state to `reductionToMl` would remove about `reductionG` grams: hypertrophy grade (Berrocal Revueltas) */
  reductionToMl?: number;
  reductionG?: number;
  berrocal?: string;
};

const raw = data as unknown as BreastModelParams & {
  unitsPerMm: number;
  bin: string;
  skin: string;
  sides: Record<BreastSideId, BreastSideData>;
  measurements: Record<BreastSideId, Record<string, BreastMeasurement>>;
};

export const breastStates: BreastStateData[] = raw.states;
export const breastStateById = new Map(breastStates.map((state) => [state.id, state]));
/** short name of a breast state ("Sem ptose", "Ptose II") */
export const breastShort = (id: string | null) => (id ? breastStateById.get(id)?.short ?? id : "Sem ptose");
export const breastMeasurements = raw.measurements;
export const breastSkinMesh = raw.skin;
/** The chart of each breast at rest (breastMap.ts), for what is drawn on it by the shader: axis and height of the nipple, side, its place (mm). */
export const breastCharts = (["op", "contra"] as const).map((side) => ({ xc: raw.sides[side].xc, zc: raw.sides[side].zc, y0: raw.sides[side].y0, s: raw.sides[side].s, u: raw.sides[side].nippleChart[0] }));
export const breastChartRadius = raw.rref;

/** The breast of reference, a didactic one: that of the model where the books place it (docs/plano-revisao-modelos.md, 2.4). */
export const referenceBreast = breastStates.find((state) => state.shift)!;
/** The shapes to choose from: the two breasts without ptosis (null = the model as scanned) and those with it, by degree. */
export const breastChoices: (string | null)[] = [null, referenceBreast.id, ...breastStates.filter((state) => !state.shift).map((state) => state.id)];

/** Position of a state on the morph axis: 0 = the model as scanned, k = k-th state, -1 = the breast of reference. */
export const breastLevel = (id: string | null | undefined) => (!id ? 0 : id === referenceBreast.id ? REFERENCE_LEVEL : breastStates.findIndex((state) => state.id === id) + 1);
export const breastStateAt = (level: number) => (level <= REFERENCE_LEVEL / 2 ? referenceBreast : level >= 1 ? breastStates[Math.round(level) - 1] ?? null : null);

/** Measurements of the operative breast in a state ("rest" = no state). */
export const measurementsOf = (id: string | null | undefined, side: BreastSideId = "op") => breastMeasurements[side][id ?? "rest"];

/** "no 4º espaço intercostal", "na 6ª costela"; with "d", "do 4º espaço intercostal", "da 6ª costela". */
export const atLevel = (level: string, word: "n" | "d" = "n") => `${word}${level.endsWith("costela") ? "a" : "o"} ${level}`;

/** From one nipple to the other, in a straight line (mm). */
export function betweenNipples(id: string | null | undefined) {
  const [a, b] = [measurementsOf(id).nipple, measurementsOf(id, "contra").nipple];
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) / raw.unitsPerMm;
}

/** Mesh names deformed by each side; the trunk skin carries both breasts. */
export const breastMeshSides = new Map<string, BreastSideId[]>();
(Object.keys(raw.sides) as BreastSideId[]).forEach((side) => {
  raw.sides[side].meshes.forEach((name) => breastMeshSides.set(name, [side]));
});
breastMeshSides.set(raw.skin, ["op", "contra"]);

export const breastSideIds: BreastSideId[] = ["op", "contra"];
/** The nipple and the plate of the areola of each side: they stand on the skin of every state, the map does not stretch them. */
export const nacMeshes = new Map<string, { side: BreastSideId; part: NacPart }>();
breastSideIds.forEach((side) => (Object.entries(raw.sides[side].nac.meshes) as [NacPart, string][]).forEach(([part, name]) => nacMeshes.set(name, { side, part })));
/** The ducts and their sinuses, which end in the nipple. */
export const ductMeshes = new Map<string, BreastSideId>(breastSideIds.flatMap((side) => raw.sides[side].nac.ducts.map((name) => [name, side] as const)));
export const nacMeshName = (side: BreastSideId, part: NacPart) => raw.sides[side].nac.meshes[part];
/** Centre, axes (mm) and radius of the areola of a side at a breast level (0 = rest). */
export const nacFrame = (side: BreastSideId, level: number) => nacFrameAt(raw.sides[side].nac, level);

let pending: Promise<Record<BreastSideId, BreastSide>> | null = null;
let complexes: Record<BreastSideId, NippleAreola> | null = null;
/** Body habitus of the large states (docs/plano-pele-habito-vasos.md): loaded with the breast sides. */
let habitus: Habitus | null = null;
const habitusMeta = habitusData as unknown as HabitusData;

async function fetchBuffer(path: string) {
  const response = await fetch(assetUrl(path));
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.arrayBuffer();
}

export function loadBreastSides(): Promise<Record<BreastSideId, BreastSide>> {
  if (!pending) {
    pending = Promise.all([fetchBuffer(raw.bin), fetchBuffer(habitusMeta.bin)])
      .then(([buffer, habitusBuffer]) => {
        habitus = new Habitus(habitusMeta, habitusBuffer, breastStates.map((state) => state.id));
        complexes = { op: new NippleAreola(raw.sides.op.nac, buffer), contra: new NippleAreola(raw.sides.contra.nac, buffer) };
        return { op: new BreastSide(raw.sides.op, raw, buffer), contra: new BreastSide(raw.sides.contra, raw, buffer) };
      })
      .catch((error) => {
        pending = null;
        throw error;
      });
  }
  return pending;
}

/** States with a body habitus (the trunk widens with them). */
export const habitusStates = new Set(Object.keys(habitusMeta.states));
export const habitusOf = (id: string | null | undefined) => (id ? habitusMeta.states[id] ?? null : null);

/**
 * Per-state displacements (model units) of rest-pose points: the breast map of the sides that carry them, plus the
 * body habitus ("none" leaves it out; "skin": the points are the skin itself and move by the whole offset; "depth": by
 * their depth in the subcutaneous layer, zero below the deep fascia). The habitus is zero inside the mounds.
 * The two breasts never overlap, so their displacements simply add up.
 */
export function breastDisplacements(sides: Record<BreastSideId, BreastSide>, which: BreastSideId[], positions: ArrayLike<number>, withHabitus: "depth" | "skin" | "none" = "depth"): Float32Array[] | null {
  let total: Float32Array[] | null = null;
  const add = (deltas: Float32Array[] | null) => {
    if (!deltas) return;
    if (!total) total = deltas;
    else total.forEach((frame, k) => frame.forEach((_, i) => (frame[i] += deltas[k][i])));
  };
  for (const side of which) add(sides[side].displacements(positions));
  if (withHabitus !== "none" && habitus) add(habitus.displacements(positions, withHabitus === "skin"));
  return total;
}

/** Per-state displacements (model units) of rest-pose points of a mesh of nacMeshes (after loadBreastSides). */
export function nacDisplacements(name: string, positions: ArrayLike<number>): Float32Array[] | null {
  const mesh = nacMeshes.get(name);
  return mesh && complexes ? complexes[mesh.side].displacements(positions, mesh.part, raw.unitsPerMm) : null;
}

/** Keeps the ducts of a mesh of ductMeshes with the nipple: changes its displacements by the map (after loadBreastSides). */
export function gatherDucts(name: string, positions: ArrayLike<number>, deltas: Float32Array[]) {
  const side = ductMeshes.get(name);
  if (side && complexes) complexes[side].gather(positions, deltas, raw.unitsPerMm);
}

/** Carries loose points (markings, anchors) to a breast level; points outside the breasts are returned as they are. */
export function displacePoints<P extends [number, number, number]>(sides: Record<BreastSideId, BreastSide>, points: P[], level: number): P[] {
  if (!level || !points.length) return points;
  // markings and anchors lie on the skin
  const deltas = breastDisplacements(sides, ["op", "contra"], points.flat(), "skin");
  if (!deltas) return points;
  return points.map((point, index) => {
    const d = blendStates(deltas, index, level);
    return [point[0] + d[0], point[1] + d[1], point[2] + d[2]] as P;
  });
}
