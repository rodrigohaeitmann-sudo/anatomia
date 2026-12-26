import * as THREE from "three";
import { modelLandmarks, type Landmark } from "@/lib/modelConfig";
import { filledTissues, fromSection, pointInLoop, shapesFor, type SectionLoop, type SectionResult } from "@/lib/sectioning";

/**
 * Where a label can point at on the cut face of a structure, the nearest to a wanted point of the model first: on all of
 * its meshes or on one, no further along the plane than `withinMm`.
 */
export type CutFace = (structure: string, near: Landmark, count: number, only?: { mesh?: string; withinMm?: number }) => Landmark[];

const mm = modelLandmarks.unitsPerMm;
/** the label stands this far over the plane: on the filled faces (viewer/SectionCaps.tsx) */
const LIFT_MM = 0.5;
/** a face is best told in its middle: one thinner than twice this counts as further away, THIN mm for each mm it lacks */
const ROOM_MM = 3;
const THIN = 4;
/** contours are walked in steps of this size, or of a share of their length */
const STEP_MM = 2;
const STEPS = 240;

/** a place of a face, and how far (mm) from its border */
type Spot = { x: number; y: number; room: number };

/** The two sides of every edge of some closed contours, one after the other: x, y, x, y. */
function edgesOf(loops: SectionLoop[]) {
  const edges: number[] = [];
  for (const { points } of loops) {
    const count = points.length / 2;
    for (let i = 0, j = count - 1; i < count; j = i++) edges.push(points[2 * j], points[2 * j + 1], points[2 * i], points[2 * i + 1]);
  }
  return edges;
}

/** The middles of a cut face: from the contour straight inwards, half the way to the other side. */
function middles(outer: SectionLoop, holes: SectionLoop[], add: (x: number, y: number, room: number) => void) {
  const edges = edgesOf([outer, ...holes]);
  const within = (x: number, y: number) => pointInLoop(x, y, outer.points) && !holes.some((hole) => pointInLoop(x, y, hole.points));
  let length = 0;
  for (let e = 0; e < edges.length; e += 4) length += Math.hypot(edges[e + 2] - edges[e], edges[e + 3] - edges[e + 1]);
  const step = Math.max(STEP_MM * mm, length / STEPS);
  let walked = step / 2;
  for (let e = 0; e < edges.length; e += 4) {
    const [ax, ay, bx, by] = [edges[e], edges[e + 1], edges[e + 2], edges[e + 3]];
    const size = Math.hypot(bx - ax, by - ay);
    for (; walked <= size; walked += step) {
      const t = walked / size;
      const [x, y] = [ax + (bx - ax) * t, ay + (by - ay) * t];
      let [nx, ny] = [-(by - ay) / size, (bx - ax) / size];
      const touch = 0.02 * mm;
      if (!within(x + nx * touch, y + ny * touch)) {
        [nx, ny] = [-nx, -ny];
        if (!within(x + nx * touch, y + ny * touch)) continue;
      }
      let across = Infinity;
      for (let k = 0; k < edges.length; k += 4) {
        if (k === e) continue;
        const [dx, dy] = [edges[k + 2] - edges[k], edges[k + 3] - edges[k + 1]];
        const turn = nx * dy - ny * dx;
        if (!turn) continue;
        const [ox, oy] = [edges[k] - x, edges[k + 1] - y];
        const far = (ox * dy - oy * dx) / turn;
        const along = (ox * ny - oy * nx) / turn;
        if (along >= 0 && along <= 1 && far > touch && far < across) across = far;
      }
      if (across < Infinity) add(x + (nx * across) / 2, y + (ny * across) / 2, across / 2);
    }
    walked -= size;
  }
}

/**
 * Labels on a section: each points at the face the plane opens in its structure, wherever the plane is. `facing` is the
 * normal of the plane, that looks at the half that stays. A structure drawn as a line (skin, fascia) is told on the line.
 */
export function cutFaceOf(section: SectionResult, facing: THREE.Vector3): CutFace {
  const { u, v } = section.basis;
  const place = fromSection(section, facing, LIFT_MM * mm);
  const target = new THREE.Vector3();
  const byMesh = new Map<string, SectionLoop[]>();
  section.loops.forEach((loop) => byMesh.set(loop.meshName, [...(byMesh.get(loop.meshName) ?? []), loop]));
  // (many labels ask, and more than once: the places of a face are looked for only the first time)
  const known = new Map<string, Spot[]>();
  const spotsOf = (mesh: string, loops: SectionLoop[]) => {
    const spots: Spot[] = known.get(mesh) ?? [];
    if (known.has(mesh)) return spots;
    known.set(mesh, spots);
    if (!filledTissues.has(loops[0].tissue)) loops.forEach(({ points }) => points.forEach((x, i) => i % 2 || spots.push({ x, y: points[i + 1], room: ROOM_MM })));
    else shapesFor(loops).forEach(({ outer, holes }) => middles(outer, holes, (x, y, room) => spots.push({ x, y, room: room / mm })));
    return spots;
  };
  return (structure, near, count, { mesh, withinMm = Infinity } = {}) => {
    const [x0, y0] = [target.fromArray(near).dot(u), target.dot(v)];
    const ranked: { x: number; y: number; cost: number }[] = [];
    byMesh.forEach((loops, name) => {
      if (loops[0].structure !== structure || (mesh && name !== mesh)) return;
      for (const { x, y, room } of spotsOf(name, loops)) {
        const far = Math.hypot(x - x0, y - y0) / mm;
        if (far <= withinMm) ranked.push({ x, y, cost: far + THIN * Math.max(0, ROOM_MM - room) });
      }
    });
    ranked.sort((a, b) => a.cost - b.cost);
    const kept: typeof ranked = [];
    for (const spot of ranked) {
      if (kept.length >= count) break;
      const spacing = Math.max(3, 0.25 * spot.cost) * mm;
      if (kept.every((other) => Math.hypot(other.x - spot.x, other.y - spot.y) >= spacing)) kept.push(spot);
    }
    return kept.map(({ x, y }) => place(x, y).toArray());
  };
}
