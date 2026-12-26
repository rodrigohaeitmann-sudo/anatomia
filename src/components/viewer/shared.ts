import * as THREE from "three";
import { planPoints } from "@/data/mammaplasty";
import type { PackView } from "@/data/packs";
import { measurementsOf } from "@/lib/breastStates";
import { stepPoints } from "@/lib/mammaplastySteps";
import { modelLandmarks as L, modelMeshes, modelStructures, type Landmark, type ModelLandmarks, type ModelMeshRecord } from "@/lib/modelConfig";
import { skinPartOf } from "@/lib/skinParts";

export const meshRecordByName = new Map(modelMeshes.map((mesh) => [mesh.name, mesh]));
export const structureById = new Map(modelStructures.map((structure) => [structure.id, structure]));
/** a scar, a cut, stitches or a mark of the pen: drawn as lines, not a piece of the body */
export const isLine = (structureId: string) => {
  const names = structureById.get(structureId)?.meshNames ?? [];
  return names.length > 0 && names.every((name) => meshRecordByName.get(name)?.tissue === "marking");
};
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

/** A mesh as the snapper knows it: some 3000 of its vertices (model space), and what they were read from. */
type Sampled = {
  name: string;
  rest: Float32Array;
  /** where they are now: the same array as `rest` while no morph target moves the mesh */
  posed: Float32Array;
  position: THREE.BufferAttribute | THREE.InterleavedBufferAttribute;
  matrix: THREE.Matrix4;
  /** the morph targets that move the mesh, with their weights (arm poses, breast states, stages of an operation) */
  moved: { target: THREE.BufferAttribute | THREE.InterleavedBufferAttribute; weight: number }[];
};
/**
 * One set per mesh, read again only when the mesh changed, and in its place: every change of view makes a snapper of the
 * whole body, and one that is still held somewhere keeps no copy of the body as it was.
 */
const sampled = new WeakMap<THREE.Mesh, Sampled>();
const SAMPLES = 3000;

function samplesOf(mesh: THREE.Mesh, toModel: THREE.Matrix4, name: string): Sampled {
  const { position } = mesh.geometry.attributes;
  const targets = mesh.geometry.morphAttributes.position ?? [];
  const moved = (mesh.morphTargetInfluences ?? []).flatMap((weight, k) => (weight !== 0 && targets[k] ? [{ target: targets[k], weight }] : []));
  const known = sampled.get(mesh);
  const atRest = known !== undefined && known.position === position && known.matrix.elements.every((value, k) => Math.abs(value - toModel.elements[k]) < 1e-9);
  if (known && atRest && known.moved.length === moved.length && moved.every(({ target, weight }, k) => known.moved[k].target === target && known.moved[k].weight === weight)) return known;
  const stride = Math.max(1, Math.floor(position.count / SAMPLES));
  const vertex = new THREE.Vector3();
  const read = (place: (i: number) => THREE.Vector3) => {
    const out = new Float32Array(Math.ceil(position.count / stride) * 3);
    for (let i = 0, k = 0; i < position.count; i += stride, k += 3) place(i).applyMatrix4(toModel).toArray(out, k);
    return out;
  };
  const rest = known && atRest ? known.rest : read((i) => vertex.fromBufferAttribute(position, i));
  const posed = moved.length ? read((i) => mesh.getVertexPosition(i, vertex)) : rest;
  const samples = Object.assign(known ?? ({} as Sampled), { name, rest, posed, position, matrix: toModel.clone(), moved });
  sampled.set(mesh, samples);
  return samples;
}

/** Builds the snapper from the meshes as they are now (rigid manipulations and arm-pose morphs included). */
export function buildSnapper(root: THREE.Object3D): Snapper {
  root.updateMatrixWorld(true);
  const toModel = root.matrixWorld.clone().invert();
  const matrix = new THREE.Matrix4();
  const meshesOf = new Map<string, Sampled[]>();
  let posedAny = false;
  root.traverse((object) => {
    if (!isMesh(object)) return;
    const record = recordFor(object);
    if (!record) return;
    // labels never hang on the closing faces of the skin nor on the faces of the closed axilla
    const part = skinPartOf(record);
    if (part && part !== "trunk" && part !== "arm") return;
    const samples = samplesOf(object, matrix.copy(toModel).multiply(object.matrixWorld), record.name);
    posedAny ||= samples.moved.length > 0;
    const list = meshesOf.get(record.structure);
    if (list) list.push(samples);
    else meshesOf.set(record.structure, [samples]);
  });
  type Found = { mesh: Sampled; at: number; far: number };
  /** the sample of some meshes nearest to a rest-pose point */
  const nearestIn = (meshes: Sampled[], near: Landmark): Found | undefined => {
    let mesh: Sampled | undefined;
    let at = -1;
    let far = Infinity;
    for (const samples of meshes) {
      const { rest } = samples;
      for (let i = 0; i < rest.length; i += 3) {
        const d = (rest[i] - near[0]) ** 2 + (rest[i + 1] - near[1]) ** 2 + (rest[i + 2] - near[2]) ** 2;
        if (d < far) {
          far = d;
          at = i;
          mesh = samples;
        }
      }
    }
    return mesh && { mesh, at, far };
  };
  const placeNow = ({ mesh: { posed }, at }: Found): Landmark => [posed[at], posed[at + 1], posed[at + 2]];
  /** the meshes of a structure: those asked for, or all if it has none of these */
  const meshesAmong = (structureId: string, parts?: string[]) => {
    const all = meshesOf.get(structureId) ?? [];
    const asked = parts ? all.filter(({ name }) => parts.includes(name)) : [];
    return asked.length ? asked : all;
  };
  const snap = ((structureId: string, near: Landmark, parts?: string[]) => {
    const found = nearestIn(meshesAmong(structureId, parts), near);
    return found && placeNow(found);
  }) as Snapper;
  snap.follow = (point) => {
    if (!posedAny) return point;
    let nearest: Found | undefined;
    for (const meshes of meshesOf.values()) {
      const found = nearestIn(meshes, point);
      if (found && (!nearest || found.far < nearest.far)) nearest = found;
    }
    if (!nearest) return point;
    const now = placeNow(nearest);
    const { mesh: { rest }, at } = nearest;
    return [point[0] + now[0] - rest[at], point[1] + now[1] - rest[at + 1], point[2] + now[2] - rest[at + 2]];
  };
  snap.owner = (structureId, near) => nearestIn(meshesAmong(structureId), near)?.mesh.name;
  /** `from` and up to `count` − 1 of the samples round it, thinned out the more the further away they are */
  const thinned = (from: Landmark, count: number, withinMm: number, samples: { structure: string; mesh: Sampled }[], keep?: (structureId: string, point: Landmark) => boolean) => {
    const apart = (a: Landmark, b: Landmark) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) / mm;
    if (count < 2) return [from];
    const others: { point: Landmark; far: number }[] = [];
    samples.forEach(({ structure, mesh: { posed } }) => {
      for (let i = 0; i < posed.length; i += 3) {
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
    const found = nearestIn(meshesAmong(structureId), near);
    return found ? thinned(placeNow(found), count, withinMm, [{ structure: structureId, mesh: found.mesh }]) : [];
  };
  snap.over = (structureIds, from, count, keep, parts) =>
    thinned(from, count, Infinity, structureIds.flatMap((structure) => meshesAmong(structure, parts).map((mesh) => ({ structure, mesh }))), keep);
  return snap;
}
