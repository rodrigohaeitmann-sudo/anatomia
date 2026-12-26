/**
 * What lies under the finger (docs/plano-revisao-modelos.md, 4.1): from a point of the skin, the bone below and how deep, the
 * intercostal space, the nearest landmark, the vertebral level and the layers between the skin and the bone. All of it is
 * measured on the meshes of the model as they are at the moment (shape of the breast, position of the arm).
 *
 * Coordinates are mm on the axes of the model: x across (the operated side at smaller x), y up, z forward.
 */
import raw from "@/data/landmarkCards.json";
import type { Tissue } from "@/lib/modelConfig";
import type { Vec3 } from "@/lib/surfaceMesh";

/** A mesh of the model where it is at the moment. */
export type Solid = {
  structure: string;
  label: string;
  tissue: Tissue;
  /** the bone it is, with its article ("a 6ª costela"), and the number of its rib */
  bone?: { label: string; the: string; rib?: number };
  /** tissue of a breast the operation has reshaped: where it lay there is breast, but not in these layers */
  operated?: boolean;
  positions: Float32Array;
  index: ArrayLike<number>;
};

export type Layer = { id: string; label: string; tissue: Tissue | "subcutaneous"; from: number; to: number };
/** Landmarks a finger is told about: those of the bones (the ribs name themselves, the hila of the muscles are not felt). */
export const feltCategories = new Set(["osseo"]);
export type NearLandmark = {
  id: string;
  name: string;
  palpable: boolean;
  /** where it is, and the skin over it */
  point: Vec3;
  /** how far from the finger it lies, seen square to the skin, and to which side */
  offMm: number;
  toward: string;
  /** below the skin at the finger */
  depthMm: number;
};
export type Palpation = {
  at: Vec3;
  /** into the body */
  way: Vec3;
  under: { label: string; the: string; depthMm: number; point: Vec3 } | null;
  /** number of the intercostal space, when the finger is between two ribs */
  space: number | null;
  landmark: NearLandmark | null;
  /** vertebral body or disc at this height (null on the arm) */
  level: string | null;
  midlineMm: number;
  /** down to the bone, one after the other */
  layers: Layer[];
  /** fasciae met on the way: they have a depth, no thickness */
  sheets: Layer[];
  /** vessels, nerves and lymph nodes met on the way */
  passing: { id: string; label: string; atMm: number }[];
};

// ---- heights --------------------------------------------------------------------------------------------------------
const heights = (raw as unknown as { levels: { bodies: [string, number, number][]; sacrum: [number, number]; sacralLimits: number[]; sternalLineMm: number } }).levels;
/** x of the midline of the sternum (mm) */
export const sternalLineMm = heights.sternalLineMm;

/** Vertebral level of a height (mm): the body it lies at, or the disc between two (as body_reference.py). */
export function levelAt(y: number): string {
  const { bodies, sacrum, sacralLimits } = heights;
  for (let i = 0; i < bodies.length; i++) {
    const [name, top, bottom] = bodies[i];
    if (y >= bottom && y <= top) return name;
    if (i + 1 < bodies.length && y < bottom && y > bodies[i + 1][1]) return `${name}–${bodies[i + 1][0]}`;
  }
  const last = bodies[bodies.length - 1][2];
  if (y >= sacrum[1] && y < last) {
    const share = Math.max((sacrum[0] - y) / (sacrum[0] - sacrum[1]), 0);
    return `S${1 + sacralLimits.filter((limit) => limit < share).length}`;
  }
  return y > bodies[0][1] ? "acima de C3" : "cóccix ou abaixo";
}

// ---- meshes ----------------------------------------------------------------------------------------------------------
/** Where a line crosses a mesh: distances from its start up to `far`, in order, and whether it goes in there. */
export function crossings({ positions: p, index }: Pick<Solid, "positions" | "index">, from: Vec3, way: Vec3, far: number): { at: number; into: boolean }[] {
  const out: { at: number; into: boolean }[] = [];
  const [ox, oy, oz] = from;
  const [dx, dy, dz] = way;
  for (let f = 0; f < index.length; f += 3) {
    const a = 3 * index[f], b = 3 * index[f + 1], c = 3 * index[f + 2];
    const e1x = p[b] - p[a], e1y = p[b + 1] - p[a + 1], e1z = p[b + 2] - p[a + 2];
    const e2x = p[c] - p[a], e2y = p[c + 1] - p[a + 1], e2z = p[c + 2] - p[a + 2];
    const hx = dy * e2z - dz * e2y, hy = dz * e2x - dx * e2z, hz = dx * e2y - dy * e2x;
    const det = e1x * hx + e1y * hy + e1z * hz;
    if (det === 0) continue;
    const sx = ox - p[a], sy = oy - p[a + 1], sz = oz - p[a + 2];
    const u = (sx * hx + sy * hy + sz * hz) / det;
    if (u < 0 || u > 1) continue;
    const qx = sy * e1z - sz * e1y, qy = sz * e1x - sx * e1z, qz = sx * e1y - sy * e1x;
    const v = (dx * qx + dy * qy + dz * qz) / det;
    if (v < 0 || u + v > 1) continue;
    const t = (e2x * qx + e2y * qy + e2z * qz) / det;
    // (det > 0: the triangle looks towards the start of the line)
    if (t >= 0 && t <= far) out.push({ at: t, into: det > 0 });
  }
  return out.sort((x, y) => x.at - y.at);
}

/** The point of a mesh nearest to another, if nearer than `within`. */
export function nearestOn({ positions: p, index }: Pick<Solid, "positions" | "index">, at: Vec3, within: number): { point: Vec3; distance: number } | null {
  let best = within * within;
  let point: Vec3 | null = null;
  for (let f = 0; f < index.length; f += 3) {
    const a = 3 * index[f], b = 3 * index[f + 1], c = 3 * index[f + 2];
    // too far on some axis
    let out = false;
    let least = 0;
    for (let k = 0; k < 3; k++) {
      const lo = Math.min(p[a + k], p[b + k], p[c + k]) - at[k];
      const hi = at[k] - Math.max(p[a + k], p[b + k], p[c + k]);
      const d = Math.max(lo, hi, 0);
      least += d * d;
      if (least >= best) {
        out = true;
        break;
      }
    }
    if (out) continue;
    const near = nearestInTriangle(p, a, b, c, at);
    const d = (near[0] - at[0]) ** 2 + (near[1] - at[1]) ** 2 + (near[2] - at[2]) ** 2;
    if (d < best) [best, point] = [d, near];
  }
  return point && { point, distance: Math.sqrt(best) };
}

/** Ericson, Real-Time Collision Detection, 5.1.5. */
function nearestInTriangle(p: Float32Array, a: number, b: number, c: number, at: Vec3): Vec3 {
  const A: Vec3 = [p[a], p[a + 1], p[a + 2]];
  const ab = [p[b] - A[0], p[b + 1] - A[1], p[b + 2] - A[2]];
  const ac = [p[c] - A[0], p[c + 1] - A[1], p[c + 2] - A[2]];
  const ap = [at[0] - A[0], at[1] - A[1], at[2] - A[2]];
  const mix = (v: number, w: number): Vec3 => [A[0] + v * ab[0] + w * ac[0], A[1] + v * ab[1] + w * ac[1], A[2] + v * ab[2] + w * ac[2]];
  const d1 = dot(ab, ap), d2 = dot(ac, ap);
  if (d1 <= 0 && d2 <= 0) return A;
  const d3 = d1 - dot(ab, ab), d4 = d2 - dot(ab, ac);
  if (d3 >= 0 && d4 <= d3) return mix(1, 0);
  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) return mix(d1 / (d1 - d3), 0);
  const d5 = d1 - dot(ab, ac), d6 = d2 - dot(ac, ac);
  if (d6 >= 0 && d5 <= d6) return mix(0, 1);
  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) return mix(0, d2 / (d2 - d6));
  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) {
    const w = (d4 - d3) / (d4 - d3 + (d5 - d6));
    return mix(1 - w, w);
  }
  const sum = va + vb + vc;
  return mix(vb / sum, vc / sum);
}
const dot = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

// ---- the examination ----------------------------------------------------------------------------------------------------
/** the finger feels through this much tissue at most (mm): a breast of 2 L lies that deep on its wall */
const REACH = 160;
/** a bone the finger meets this much deeper than the nearest one is another: the finger is between two ribs, or beside it */
const BESIDE = 9;
/** a landmark farther from the finger than this is of no use to it (mm) */
const LANDMARK_WITHIN = 120;
/** one that cannot be felt is told only when it lies right under the finger (mm) */
const DEEP_WITHIN = 12;
const VESSELS = new Set<Tissue>(["artery", "vein", "nerve", "lymph-node"]);
/** the fat and the gland of the breast are told as one layer; what lies in it (ducts, ligaments) is not told */
const BREAST = new Set<Tissue>(["gland", "fat"]);
const SKIPPED = new Set<Tissue>(["skin", "closure", "marking", "duct", "ligament", "nipple", "areola"]);
/** meshes that are sheets, with no inside: met, but with no thickness */
const SHEETS = new Set<Tissue>(["fascia"]);

/** To which side a point lies, in words: the one or two directions that say it best. */
export function towards(from: Vec3, to: Vec3): string {
  const d = [to[0] - from[0], to[1] - from[1], to[2] - from[2]];
  const size = Math.hypot(...d);
  if (size < 1) return "";
  const inwards = Math.sign(sternalLineMm - from[0]) || 1;
  const words = [
    { share: d[1], word: ["caudal", "cranial"] },
    { share: d[0] * inwards, word: ["lateral", "medial"] },
    { share: d[2], word: ["posterior", "anterior"] },
  ]
    .map(({ share, word }) => ({ size: Math.abs(share) / size, word: word[share > 0 ? 1 : 0] }))
    .filter((item) => item.size > 0.38)
    .sort((a, b) => b.size - a.size)
    .slice(0, 2);
  return words.map((item) => item.word).join(" e ");
}

export type PalpateInput = {
  at: Vec3;
  /** square to the skin, into the body */
  way: Vec3;
  /** meshes that may lie under the finger, by a box that holds them */
  solids: Iterable<{ lo: Vec3; hi: Vec3; bone: boolean; get: () => Solid }>;
  landmarks: { id: string; name: string; palpable: boolean; point: Vec3 }[];
  /** the finger is on the arm: no vertebral level there */
  onArm?: boolean;
};

/** Distance from a point to a box. */
const toBox = (at: Vec3, lo: Vec3, hi: Vec3) => Math.hypot(...at.map((x, c) => Math.max(lo[c] - x, x - hi[c], 0)));
/** Whether a line of length `far` meets a box. */
function meetsBox(from: Vec3, way: Vec3, far: number, lo: Vec3, hi: Vec3) {
  let [near, end] = [0, far];
  for (let c = 0; c < 3; c++) {
    if (Math.abs(way[c]) < 1e-9) {
      if (from[c] < lo[c] || from[c] > hi[c]) return false;
      continue;
    }
    const [a, b] = [(lo[c] - from[c]) / way[c], (hi[c] - from[c]) / way[c]];
    near = Math.max(near, Math.min(a, b));
    end = Math.min(end, Math.max(a, b));
  }
  return near <= end;
}

export function palpate({ at, way, solids, landmarks, onArm = false }: PalpateInput): Palpation {
  const all = [...solids];
  // the bone nearest to the finger, and the first one straight below it
  let nearest: { solid: Solid; point: Vec3; distance: number } | null = null;
  for (const item of all.filter((entry) => entry.bone).sort((a, b) => toBox(at, a.lo, a.hi) - toBox(at, b.lo, b.hi))) {
    if (toBox(at, item.lo, item.hi) >= (nearest?.distance ?? REACH)) continue;
    const solid = item.get();
    const hit = nearestOn(solid, at, nearest?.distance ?? REACH);
    if (hit) nearest = { solid, ...hit };
  }
  let below: Solid | null = null;
  let belowMm = REACH;
  for (const item of all) {
    if (!item.bone || !meetsBox(at, way, belowMm, item.lo, item.hi)) continue;
    const solid = item.get();
    const [first] = crossings(solid, at, way, belowMm);
    if (first) [below, belowMm] = [solid, first.at];
  }
  const down = (depth: number): Vec3 => [at[0] + way[0] * depth, at[1] + way[1] * depth, at[2] + way[2] * depth];
  const straight = below && nearest && belowMm <= nearest.distance + BESIDE;
  const bone = below && straight ? { solid: below, depth: belowMm, point: down(belowMm) } : nearest && { solid: nearest.solid, depth: nearest.distance, point: nearest.point };
  // between two ribs: the nearest ones to the point of the wall under the finger
  let space: number | null = null;
  if (bone && !straight && bone.solid.bone?.rib) {
    const inWall = down(bone.depth + 4);
    const ribs = new Map<number, { distance: number; point: Vec3 }>();
    for (const item of all) {
      if (!item.bone || toBox(inWall, item.lo, item.hi) > 40) continue;
      const solid = item.get();
      const rib = solid.bone?.rib;
      if (!rib) continue;
      const hit = nearestOn(solid, inWall, ribs.get(rib)?.distance ?? 40);
      if (hit) ribs.set(rib, hit);
    }
    const [one, other] = [...ribs].sort((a, b) => a[1].distance - b[1].distance);
    // on either side of the finger
    if (one && other && Math.abs(one[0] - other[0]) === 1 && (one[1].point[1] - inWall[1]) * (other[1].point[1] - inWall[1]) < 0) space = Math.min(one[0], other[0]);
  }

  // the layers as far down as the bone lies: straight on, or towards the bone when it lies to one side (from the top of a
  // breast that hangs, straight on is down into the breast)
  const far = bone?.depth ?? 60;
  const aside = bone && !straight && space === null && far > 1;
  const along: Vec3 = aside ? [(bone.point[0] - at[0]) / far, (bone.point[1] - at[1]) / far, (bone.point[2] - at[2]) / far] : way;
  const layers: Layer[] = [];
  const sheets: Layer[] = [];
  const passing: Palpation["passing"] = [];
  let breastWithin = false;
  for (const item of all) {
    if (item.bone || !meetsBox(at, along, far, item.lo, item.hi)) continue;
    const solid = item.get();
    if (SKIPPED.has(solid.tissue)) continue;
    const hits = crossings(solid, at, along, far + 60);
    if (!hits.length || hits[0].at > far) continue;
    if (solid.operated) {
      breastWithin = true;
      continue;
    }
    if (VESSELS.has(solid.tissue)) {
      if (!passing.some((entry) => entry.id === solid.structure)) passing.push({ id: solid.structure, label: solid.label, atMm: hits[0].at });
      continue;
    }
    if (SHEETS.has(solid.tissue)) {
      sheets.push({ id: solid.structure, label: solid.label, tissue: solid.tissue, from: hits[0].at, to: hits[0].at });
      continue;
    }
    // in and out, in pairs. The finger starts inside the breast where its fat touches the skin
    const breast = BREAST.has(solid.tissue) && !solid.structure.startsWith("recon-zone-") && !solid.structure.startsWith("recon-island-");
    const edges = hits.map((hit) => hit.at);
    if (breast && !hits[0].into) edges.unshift(0);
    for (let i = 0; i + 1 < edges.length; i += 2) {
      const [from, to] = [edges[i], Math.min(edges[i + 1], far)];
      if (to - from > 0.4) layers.push({ id: breast ? "breast" : solid.structure, label: breast ? "Mama" : solid.label, tissue: solid.tissue, from, to });
    }
  }
  // pieces of the same layer one behind the other are one; two that overlap by a few mm (the meshes are not cut to each
  // other) part half way; what lies between the skin and the first is subcutaneous fat
  const joined: Layer[] = [];
  for (const layer of layers.sort((a, b) => a.from - b.from)) {
    const same = joined.findLast((item) => item.id === layer.id && layer.from - item.to < 6);
    if (same) same.to = Math.max(same.to, layer.to);
    else joined.push({ ...layer });
  }
  const told: Layer[] = [];
  for (const layer of joined.sort((a, b) => a.from - b.from)) {
    const last = told[told.length - 1];
    if (last && layer.to <= last.to) continue;
    if (last && layer.from < last.to) last.to = layer.from = (layer.from + last.to) / 2;
    told.push(layer);
  }
  const top = told.length ? told[0].from : far;
  if (top > 1) told.unshift({ id: breastWithin ? "breast" : "subcutaneous", label: breastWithin ? "Pele, subcutâneo e mama" : "Pele e subcutâneo", tissue: breastWithin ? "gland" : "subcutaneous", from: 0, to: top });

  // the nearest landmark, seen square to the skin
  let landmark: NearLandmark | null = null;
  for (const item of landmarks) {
    const d: Vec3 = [item.point[0] - at[0], item.point[1] - at[1], item.point[2] - at[2]];
    const depth = dot(d, way);
    if (depth < -15 || depth > 110) continue;
    const off = Math.sqrt(Math.max(dot(d, d) - depth * depth, 0));
    if (off > (item.palpable ? LANDMARK_WITHIN : DEEP_WITHIN) || off >= (landmark?.offMm ?? Infinity)) continue;
    const beside: Vec3 = [at[0] + d[0] - depth * way[0], at[1] + d[1] - depth * way[1], at[2] + d[2] - depth * way[2]];
    landmark = { id: item.id, name: item.name, palpable: item.palpable, point: item.point, offMm: off, depthMm: Math.max(depth, 0), toward: towards(at, beside) };
  }
  return {
    at,
    way,
    under: bone && { label: bone.solid.bone!.label, the: bone.solid.bone!.the, depthMm: bone.depth, point: bone.point },
    space,
    landmark,
    level: onArm ? null : levelAt(at[1]),
    midlineMm: Math.abs(at[0] - sternalLineMm),
    layers: told,
    sheets: sheets.sort((a, b) => a.from - b.from),
    passing: passing.sort((a, b) => a.atMm - b.atMm),
  };
}
