/**
 * The model as it is at the moment, on the CPU, for the tools that work on the skin: the skin as one surface
 * (src/lib/skinSurface.ts) and the meshes that lie under a finger (src/lib/palpation.ts). Made anew whenever the model
 * changes its shape; each part is worked out when a tool first asks for it.
 */
import * as THREE from "three";
import { boneName } from "@/data/boneNames";
import type { ModelMeshRecord } from "@/lib/modelConfig";
import { palpate, type Palpation, type PalpateInput, type Solid } from "@/lib/palpation";
import { joinSkin, weightsIn, type JoinedSkin } from "@/lib/skinSurface";
import { looksInward, skinPartOf } from "@/lib/skinParts";
import type { SurfaceSpot, Vec3 } from "@/lib/surfaceMesh";
import type { SkinAnchor } from "@/lib/viewerTypes";
import { isMesh, mm, recordFor, structureNamed } from "./shared";

/** how far (mm) the normal of the skin is evened out: a finger does not feel the pores nor the edge of the areola */
const FINGER = 14;
/** a point kept on one mesh is looked for this near on the skin (mm): the tip of the nipple stands 12 mm above it */
const OFF_SKIN = 30;
/** sheets of skin lie on one another (mm): the areola and what an operation takes away, on the skin of the breast */
const SHEETS = 5;
/** sides of the tubes of the step-by-step meshes (tube_mesh in scripts/hybrid/build_mammaplasty_steps.py) */
const STEP_TUBE_SIDES = 6;

export type WayOnSkin = {
  from: Vec3;
  to: Vec3;
  lineMm: number;
  /** along the skin; null when the two points are not on skin that hangs together, or it was not asked for */
  skinMm: number | null;
  /** the way (mm, axes of the model), along the skin or straight */
  points: Vec3[];
};

/**
 * Whether a mesh is part of the body now: a structure the operation removed is not, nor an arm that is not shown. The breast
 * as scanned is "operated" in the steps of a mammaplasty: they carry their own pieces, and it only tells where breast is.
 */
export type Presence = boolean | "operated";

const boneTissues = new Set(["bone", "cartilage"]);
const skinTissues = new Set(["skin", "areola"]);

export class BodyNow {
  private root: THREE.Object3D;
  private present: (record: ModelMeshRecord) => Presence;
  private toModel = new THREE.Matrix4();
  private meshes: { mesh: THREE.Mesh; record: ModelMeshRecord }[] = [];
  private byName = new Map<string, THREE.Mesh>();
  private places = new Map<THREE.Mesh, Float32Array>();
  private sheets: { mesh: THREE.Mesh; record: ModelMeshRecord }[] = [];
  private joined: JoinedSkin | null = null;
  private under: { lo: Vec3; hi: Vec3; bone: boolean; get: () => Solid }[] | null = null;

  constructor(root: THREE.Object3D, present: (record: ModelMeshRecord) => Presence) {
    this.root = root;
    this.present = present;
    root.updateMatrixWorld(true);
    this.toModel.copy(root.matrixWorld).invert();
    root.traverse((object) => {
      if (!isMesh(object)) return;
      const record = recordFor(object);
      if (!record || !object.geometry.attributes.position?.count) return;
      this.meshes.push({ mesh: object, record });
      if (!this.byName.has(record.name)) this.byName.set(record.name, object);
    });
  }

  private matrixOf(mesh: THREE.Mesh) {
    return new THREE.Matrix4().makeScale(1 / mm, 1 / mm, 1 / mm).multiply(this.toModel).multiply(mesh.matrixWorld);
  }

  /** Where the vertices of a mesh are (mm). */
  private positionsOf(mesh: THREE.Mesh): Float32Array {
    let out = this.places.get(mesh);
    if (out) return out;
    const matrix = this.matrixOf(mesh);
    const count = mesh.geometry.attributes.position.count;
    out = new Float32Array(count * 3);
    const v = new THREE.Vector3();
    for (let i = 0; i < count; i++) mesh.getVertexPosition(i, v).applyMatrix4(matrix).toArray(out, 3 * i);
    this.places.set(mesh, out);
    return out;
  }

  // ---- skin --------------------------------------------------------------------------------------------------------
  /** The skin that is drawn, as one surface; the trunk is always part of it. */
  skin(): JoinedSkin {
    if (this.joined) return this.joined;
    this.sheets = this.meshes.filter(({ record }) => {
      if (!skinTissues.has(record.tissue)) return false;
      const part = skinPartOf(record);
      if (part === "trunk") return true;
      if (part === "end" || part === "armhole") return false;
      return (part !== null || record.structure.startsWith("mamo-step-") || record.structure.startsWith("recon-")) && this.present(record) === true;
    });
    this.joined = joinSkin(
      this.sheets.map(({ mesh, record }) => {
        const { index, attributes } = mesh.geometry;
        const positions = this.positionsOf(mesh);
        return { positions, index: index ? index.array : Uint32Array.from({ length: positions.length / 3 }, (_, i) => i), window: attributes.window ? (attributes.window.array as Float32Array) : null, inward: looksInward(record) };
      }),
    );
    return this.joined;
  }

  /** Where a kept point is now (mm), or null when its mesh is not in this model. */
  pointOf({ mesh: name, corners, weights }: SkinAnchor): Vec3 | null {
    const mesh = this.byName.get(name);
    const count = mesh?.geometry.attributes.position.count ?? 0;
    if (!mesh || corners.some((corner) => corner >= count)) return null;
    const matrix = this.matrixOf(mesh);
    const out = new THREE.Vector3();
    const v = new THREE.Vector3();
    corners.forEach((corner, k) => out.addScaledVector(mesh.getVertexPosition(corner, v), weights[k]));
    return out.applyMatrix4(matrix).toArray();
  }

  /** The skin over a point (mm): where it is nearest to it. */
  over(at: Vec3, within = OFF_SKIN) {
    return this.skin().surface.closest(at, within);
  }

  /**
   * Where a line of sight (mm) meets the skin from outside. Through the face that closes the arm, or an open wound, it would
   * go on to the inner side of the skin across the body: that is not a place one touches.
   */
  seen(origin: Vec3, way: Vec3): Vec3 | null {
    const { surface } = this.skin();
    const hit = surface.raycast(origin, way);
    if (!hit) return null;
    const out = surface.normal(hit, 2);
    return out[0] * way[0] + out[1] * way[1] + out[2] * way[2] < 0 ? hit.point : null;
  }

  /** Keeps a spot of the skin by the triangle of the mesh it is on, so that it stays there when the model changes its shape. */
  anchorOf(spot: SurfaceSpot): SkinAnchor {
    const { surface, sheet, source } = this.skin();
    const { mesh, record } = this.sheets[sheet[spot.face]];
    const { index } = mesh.geometry;
    const corners = [0, 1, 2].map((k) => (index ? index.getX(3 * source[spot.face] + k) : 3 * source[spot.face] + k)) as [number, number, number];
    const p = this.positionsOf(mesh);
    const [a, b, c] = corners.map((i): Vec3 => [p[3 * i], p[3 * i + 1], p[3 * i + 2]]);
    return { mesh: record.name, corners, weights: weightsIn(surface.point(spot), a, b, c) };
  }

  /** From one point (mm) to another: straight and, when both have skin over them within `within` mm, along it. */
  way(a: Vec3, b: Vec3, onSkin: boolean, within = OFF_SKIN): WayOnSkin {
    const apart = (p: Vec3, q: Vec3) => Math.hypot(q[0] - p[0], q[1] - p[1], q[2] - p[2]);
    const straight = { from: a, to: b, lineMm: apart(a, b), skinMm: null, points: [a, b] };
    if (!onSkin) return straight;
    const [start, end] = [this.over(a, within), this.over(b, within)];
    if (!start || !end) return straight;
    const { surface } = this.skin();
    const way = surface.path(start, end);
    if (!way) return { ...straight, from: start.point, to: end.point, lineMm: apart(start.point, end.point), points: [start.point, end.point] };
    return { from: start.point, to: end.point, lineMm: apart(start.point, end.point), skinMm: way.length, points: this.raised(way.points) };
  }

  /** A line on the skin drawn a little above it, over the outermost sheet, so that the skin does not swallow it. */
  raised(points: Vec3[], by = 0.9): Vec3[] {
    const { surface } = this.skin();
    return points.map((point) => {
      const spot = surface.closest(point, SHEETS);
      if (!spot) return point;
      const out = surface.normal(spot, 2);
      const over = (up: number): Vec3 => [point[0] + up * out[0], point[1] + up * out[1], point[2] + up * out[2]];
      const top = surface.raycast(over(SHEETS), [-out[0], -out[1], -out[2]]);
      return over(by + (top && top.distance < SHEETS ? SHEETS - top.distance : 0));
    });
  }

  /** The centre lines (mm) of a mesh made of tubes: rings of points one after the other, and perhaps the two end points. */
  tubeLines(name: string): Vec3[][] {
    const mesh = this.byName.get(name);
    if (!mesh) return [];
    const p = this.positionsOf(mesh);
    const sides = (mesh.userData.tube as { sides: number } | undefined)?.sides ?? STEP_TUBE_SIDES;
    const rings = Math.floor(p.length / 3 / sides);
    const centres = Array.from({ length: rings }, (_, ring): Vec3 => {
      const at: Vec3 = [0, 0, 0];
      for (let i = 3 * ring * sides; i < 3 * (ring + 1) * sides; i++) at[i % 3] += p[i] / sides;
      return at;
    });
    // several tubes may follow one another in a mesh: the line breaks where the next ring is far
    const gap = (i: number) => Math.hypot(centres[i][0] - centres[i - 1][0], centres[i][1] - centres[i - 1][1], centres[i][2] - centres[i - 1][2]);
    const usual = Array.from({ length: Math.max(0, rings - 1) }, (_, i) => gap(i + 1)).sort((a, b) => a - b)[rings >> 1] ?? 0;
    const lines: Vec3[][] = [];
    centres.forEach((centre, i) => {
      if (!i || gap(i) > 6 * usual + 2) lines.push([]);
      lines[lines.length - 1].push(centre);
    });
    return lines.filter((line) => line.length > 2);
  }

  // ---- under the finger ---------------------------------------------------------------------------------------------
  private below() {
    if (this.under) return this.under;
    this.under = [];
    for (const { mesh, record } of this.meshes) {
      const presence = record.tissue !== "skin" && record.tissue !== "closure" && this.present(record);
      if (!presence) continue;
      const bone = boneTissues.has(record.tissue);
      const box = new THREE.Box3();
      if (mesh.morphTargetInfluences?.some((value) => value !== 0)) {
        const p = this.positionsOf(mesh);
        box.setFromArray(p);
      } else {
        if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
        box.copy(mesh.geometry.boundingBox!).applyMatrix4(this.matrixOf(mesh));
      }
      this.under.push({
        lo: box.min.toArray(),
        hi: box.max.toArray(),
        bone,
        get: () => {
          const { index } = mesh.geometry;
          const positions = this.positionsOf(mesh);
          const { id, label } = structureNamed(record);
          return {
            structure: id,
            label,
            tissue: record.tissue,
            bone: bone ? boneName(record.sourceName) ?? { label, the: "o osso" } : undefined,
            operated: presence === "operated",
            positions,
            index: index ? index.array : Uint32Array.from({ length: positions.length / 3 }, (_, i) => i),
          };
        },
      });
    }
    return this.under;
  }

  /** What a finger on this spot of the skin finds below it. */
  palpate(anchor: SkinAnchor, landmarks: PalpateInput["landmarks"]): Palpation | null {
    const at = this.pointOf(anchor);
    const spot = at && this.over(at);
    if (!spot) return null;
    const { surface, sheet } = this.skin();
    const out = surface.normal(spot, FINGER);
    const part = skinPartOf(this.sheets[sheet[spot.face]].record);
    return palpate({ at: spot.point, way: [-out[0], -out[1], -out[2]], solids: this.below(), landmarks, onArm: part === "arm" || part === "axilla-arm" });
  }
}
