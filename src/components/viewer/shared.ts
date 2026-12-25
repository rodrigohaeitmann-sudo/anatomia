import * as THREE from "three";
import { planPoints } from "@/data/mammaplasty";
import type { PackView } from "@/data/packs";
import { measurementsOf } from "@/lib/breastStates";
import { stepPoints } from "@/lib/mammaplastySteps";
import { modelLandmarks as L, modelMeshes, modelStructures, type Landmark, type ModelLandmarks, type ModelMeshRecord } from "@/lib/modelConfig";
import { skinPartOf } from "@/lib/skinParts";

export const meshRecordByName = new Map(modelMeshes.map((mesh) => [mesh.name, mesh]));
export const structureById = new Map(modelStructures.map((structure) => [structure.id, structure]));
export const mm = L.unitsPerMm;
/**
 * Material of a line drawn on the skin: where it is seen aslant, the skin beside it stands nearer than its middle and would
 * hide half its width, so it goes before what is up to about 2 mm nearer.
 */
export const beforeSkin = { polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -300 };
export const v3 = (p: Landmark) => new THREE.Vector3(...p);

export function isMesh(object: THREE.Object3D): object is THREE.Mesh {
  return (object as THREE.Mesh).isMesh === true;
}

/** gltfpack keeps the source node name on the parent of each quantised mesh. */
export function namedNode(object: THREE.Object3D): THREE.Object3D | undefined {
  if (meshRecordByName.has(object.name)) return object;
  if (object.parent && meshRecordByName.has(object.parent.name)) return object.parent;
  return undefined;
}

export function recordFor(object: THREE.Object3D) {
  const node = namedNode(object);
  return node ? meshRecordByName.get(node.name) : undefined;
}

/**
 * What a mesh is, by the names of the operated side: the other side is kept in a few groups of mirrored meshes ("Músculos
 * superficiais contralaterais"), and a finger on it wants to hear of the trapezius.
 */
export function structureNamed(record: ModelMeshRecord) {
  const twin = record.name.startsWith("mirror_") ? meshRecordByName.get(record.name.slice("mirror_".length)) : undefined;
  const id = twin?.structure ?? (record.structure === "contralateral-pectoral" ? (/minor/i.test(record.sourceName) ? "pectoralis-minor" : "pectoralis-major") : record.structure);
  return { id, label: structureById.get(id)?.label ?? record.sourceName };
}

/**
 * Snaps a point to the nearest real vertex of a structure (model space). `near` is a rest-pose point
 * (landmarks are defined on the anatomical position): the search runs on the rest positions and the
 * answer is where that vertex is now, so labels and zones ride on the deformed muscles of an arm pose.
 */
export type Snapper = {
  /** the place of a structure nearest to a point: on all of its meshes or on some of them */
  (structureId: string, near: Landmark, parts?: string[]): Landmark | undefined;
  /** where a rest-pose point is carried by the current arm pose (displacement of the nearest sampled vertex) */
  follow: (point: Landmark) => Landmark;
  /** places of the mesh `snap` answers with, thinned out: its answer first, then further and further away, up to `withinMm` */
  around: (structureId: string, near: Landmark, count: number, withinMm?: number) => Landmark[];
  /** the same over all the meshes (or the ones of `parts`) of several structures, without the places `keep` refuses */
  over: (structureIds: string[], from: Landmark, count: number, keep: (structureId: string, point: Landmark) => boolean, parts?: string[]) => Landmark[];
  /** the mesh of the structure that `snap` answers with */
  owner: (structureId: string, near: Landmark) => string | undefined;
};

const derived: Record<string, () => Landmark> = {
  breastLateral: () => [L.breastBounds.min[0], L.breastCenter[1], L.breastCenter[2]],
  breastMedial: () => [L.breastBounds.max[0], L.breastCenter[1], L.breastCenter[2]],
  /** middle of the axilla: of its five groups of lymph nodes, from the base to the apex */
  axillaCenter: () => {
    const groups = [L.nodesAnterior, L.nodesPosterior, L.nodesLateral, L.nodesCentral, L.nodesApical];
    return [0, 1, 2].map((k) => groups.reduce((sum, at) => sum + at[k], 0) / groups.length) as Landmark;
  },
  /** where the lower border of the trapezius meets the upper border of the latissimus, medial and cranial to the tip of the scapula */
  auscultationTriangle: () => {
    const [x, y, z] = L.scapulaInferiorAngle;
    return [x + 25 * L.unitsPerMm, y + 45 * L.unitsPerMm, z - 8 * L.unitsPerMm];
  },
  /** middle of the breast profile: halfway between the fold and the nipple tip, a little above the fold */
  breastProfile: () => [(L.inframammaryFold[0] + L.nipple[0]) / 2, L.inframammaryFold[1] + 15 * L.unitsPerMm, (L.inframammaryFold[2] + L.nipple[2]) / 2],
};

/** A landmark name ("key" or "key.index"), a derived landmark, a point of a surgical plan or a structure id, resolved to a model-space point. */
export function resolvePoint(key: string): Landmark | undefined {
  if (derived[key]) return derived[key]();
  if (planPoints[key]) return planPoints[key].rest;
  if (stepPoints[key]) return stepPoints[key];
  const [name, index] = key.split(".");
  const value = (L as unknown as Record<string, unknown>)[name];
  if (Array.isArray(value)) {
    if (index !== undefined && Array.isArray(value[Number(index)])) return value[Number(index)] as Landmark;
    if (value.length === 3 && typeof value[0] === "number") return value as Landmark;
  }
  return structureById.get(key)?.labelAnchor;
}

/** Where the plane of the cut of a view passes. Through the nipple, it goes with it: with ptosis that lies lower and further to the side. */
export const cutPoint = ({ cut, breast }: Pick<PackView, "cut" | "breast">): Landmark | undefined =>
  cut && (cut.at === "nipple" && breast ? measurementsOf(breast).nipple : resolvePoint(cut.at));

export type LandmarkKey = keyof ModelLandmarks;

/** Builds the snapper from the meshes as they are now (rigid manipulations and arm-pose morphs included). */
export function buildSnapper(root: THREE.Object3D): Snapper {
  root.updateMatrixWorld(true);
  const toModel = root.matrixWorld.clone().invert();
  const restLists = new Map<string, number[]>();
  const posedLists = new Map<string, number[]>();
  /** the meshes of a structure, and where the samples of each begin */
  const starts = new Map<string, number[]>();
  const names = new Map<string, string[]>();
  const vertex = new THREE.Vector3();
  const matrix = new THREE.Matrix4();
  let posedAny = false;
  root.traverse((object) => {
    if (!isMesh(object)) return;
    const record = recordFor(object);
    if (!record) return;
    // labels never hang on the closing faces of the skin nor on the faces of the closed axilla
    const part = skinPartOf(record);
    if (part && part !== "trunk" && part !== "arm") return;
    matrix.copy(toModel).multiply(object.matrixWorld);
    const position = object.geometry.attributes.position;
    const stride = Math.max(1, Math.floor(position.count / 3000));
    const rest = restLists.get(record.structure) ?? [];
    const posed = posedLists.get(record.structure) ?? [];
    starts.set(record.structure, [...(starts.get(record.structure) ?? []), rest.length]);
    names.set(record.structure, [...(names.get(record.structure) ?? []), record.name]);
    // posed meshes (arm poses are morph targets): remember both the rest and the deformed position
    const morphed = Boolean(object.morphTargetInfluences?.some((value) => value !== 0));
    posedAny ||= morphed;
    for (let i = 0; i < position.count; i += stride) {
      vertex.fromBufferAttribute(position, i).applyMatrix4(matrix);
      rest.push(vertex.x, vertex.y, vertex.z);
      if (morphed) object.getVertexPosition(i, vertex).applyMatrix4(matrix);
      posed.push(vertex.x, vertex.y, vertex.z);
    }
    restLists.set(record.structure, rest);
    posedLists.set(record.structure, posed);
  });
  const restSamples = new Map([...restLists].map(([id, list]) => [id, new Float32Array(list)]));
  const posedSamples = posedAny ? new Map([...posedLists].map(([id, list]) => [id, new Float32Array(list)])) : restSamples;
  const nearestIn = (pts: Float32Array, near: Landmark, from = 0, to = pts.length) => {
    let best = -1;
    let bestDistance = Infinity;
    for (let i = from; i < to; i += 3) {
      const d = (pts[i] - near[0]) ** 2 + (pts[i + 1] - near[1]) ** 2 + (pts[i + 2] - near[2]) ** 2;
      if (d < bestDistance) {
        bestDistance = d;
        best = i;
      }
    }
    return { best, bestDistance };
  };
  /** where the samples of a structure lie in its list: all of them, or those of the meshes asked for if it has any of these */
  const stretches = (structureId: string, parts?: string[]): [number, number][] => {
    const all = restSamples.get(structureId)?.length ?? 0;
    const first = starts.get(structureId) ?? [0];
    const asked = (names.get(structureId) ?? []).flatMap((name, i): [number, number][] => (parts?.includes(name) ? [[first[i], first[i + 1] ?? all]] : []));
    return asked.length ? asked : [[0, all]];
  };
  const snap = ((structureId: string, near: Landmark, parts?: string[]) => {
    const pts = restSamples.get(structureId);
    if (!pts?.length) return undefined;
    const { best } = stretches(structureId, parts).map(([from, to]) => nearestIn(pts, near, from, to)).reduce((a, b) => (b.bestDistance < a.bestDistance ? b : a));
    const posed = posedSamples.get(structureId)!;
    return [posed[best], posed[best + 1], posed[best + 2]] as Landmark;
  }) as Snapper;
  snap.follow = (point) => {
    if (!posedAny) return point;
    let owner = "";
    let at = -1;
    let bestDistance = Infinity;
    restSamples.forEach((pts, id) => {
      const { best, bestDistance: d } = nearestIn(pts, point);
      if (d < bestDistance) {
        bestDistance = d;
        at = best;
        owner = id;
      }
    });
    if (at < 0) return point;
    const rest = restSamples.get(owner)!;
    const posed = posedSamples.get(owner)!;
    return [point[0] + posed[at] - rest[at], point[1] + posed[at + 1] - rest[at + 1], point[2] + posed[at + 2] - rest[at + 2]];
  };
  /** where the samples of the mesh that has the sample `best` end, in the list of `starts` with the end of the last one */
  const meshAt = (structureId: string, best: number) => {
    const ends = [...(starts.get(structureId) ?? [0]), restSamples.get(structureId)!.length];
    return { ends, mesh: ends.findIndex((end) => end > best) };
  };
  snap.owner = (structureId, near) => {
    const rest = restSamples.get(structureId);
    return rest?.length ? names.get(structureId)?.[meshAt(structureId, nearestIn(rest, near).best).mesh - 1] : undefined;
  };
  /** `from` and up to `count` − 1 of the samples round it, thinned out the more the further away they are */
  const thinned = (from: Landmark, count: number, withinMm: number, samples: { structure: string; range: [number, number] }[], keep?: (structureId: string, point: Landmark) => boolean) => {
    const apart = (a: Landmark, b: Landmark) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) / mm;
    if (count < 2) return [from];
    const others: { point: Landmark; far: number }[] = [];
    samples.forEach(({ structure, range: [start, end] }) => {
      const posed = posedSamples.get(structure)!;
      for (let i = start; i < end; i += 3) {
        const point: Landmark = [posed[i], posed[i + 1], posed[i + 2]];
        const far = apart(point, from);
        if (far <= withinMm && (!keep || keep(structure, point))) others.push({ point, far });
      }
    });
    others.sort((a, b) => a.far - b.far);
    // as close together as still lets them reach all there is: a line is followed from end to end, and on a wide surface
    // some 100 places reach about 10 cm (a wide part of the body may lie before the point)
    let out = [from];
    for (const looser of [0, 0.15, 0.35]) {
      out = [from];
      for (const { point, far } of others) {
        if (out.length >= count) break;
        const spacing = Math.max(4, looser * far);
        if (out.every((kept) => apart(kept, point) >= spacing)) out.push(point);
      }
      if (out.length < count) break;
    }
    return out;
  };
  snap.around = (structureId, near, count, withinMm = Infinity) => {
    const rest = restSamples.get(structureId);
    if (!rest?.length) return [];
    const { best } = nearestIn(rest, near);
    const { ends, mesh } = meshAt(structureId, best);
    const posed = posedSamples.get(structureId)!;
    return thinned([posed[best], posed[best + 1], posed[best + 2]], count, withinMm, [{ structure: structureId, range: [ends[mesh - 1], ends[mesh]] }]);
  };
  snap.over = (structureIds, from, count, keep, parts) =>
    thinned(from, count, Infinity, structureIds.filter((id) => restSamples.get(id)?.length).flatMap((structure) => stretches(structure, parts).map((range) => ({ structure, range }))), keep);
  return snap;
}
