/**
 * How the see-through layers are drawn (docs/plano-revisao-modelos.md, 1.5).
 *
 * three.js sorts them by the distance of the centre of each mesh, so two layers whose centres are at nearly the same
 * distance swapped while the figure turned. Here the order is fixed: from the deepest layer to the skin, one place per
 * mesh. And each layer shows only its face nearest to the eye: a pass that writes nothing but depth goes first, so the
 * far wall of a shell, or a fold behind another, does not add its colour in the order the triangles happen to have.
 */
import * as THREE from "three";
import { modelMeshes, type ModelMeshRecord, type Tissue } from "@/lib/modelConfig";
import { withWindow } from "@/lib/skinWindow";

const DEPTH: Record<Tissue, number> = {
  bone: 0,
  cartilage: 1,
  muscle: 2,
  artery: 3,
  vein: 3,
  nerve: 3,
  "lymph-node": 3,
  gland: 4,
  duct: 4,
  piece: 5,
  ligament: 5,
  fascia: 6,
  fat: 7,
  closure: 8,
  nipple: 9,
  areola: 9,
  skin: 11,
  marking: 12,
};
/** skin of a flap, which passes under the skin of the trunk */
const FLAP_SKIN = /^recon-(island|flap-skin|tip-skin|discard-skin|zone-)/;
const LAYERS = 13;

const place = new Map(modelMeshes.map((record, index) => [record.name, index]));
/** the lines and dots drawn on the opaque meshes have the orders 1 and 2, those over everything 5 and more */
const FIRST = 3;

/** renderOrder of a mesh while it is see-through: between 3 and 4. */
export function layerOrder(record: ModelMeshRecord) {
  const depth = record.tissue === "skin" && FLAP_SKIN.test(record.structure) ? DEPTH.skin - 1 : DEPTH[record.tissue];
  return FIRST + (depth + (place.get(record.name) ?? 0) / modelMeshes.length) / LAYERS;
}

type Hook = (renderer: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.Camera, geometry: THREE.BufferGeometry, object: THREE.Object3D, group: THREE.Group) => void;

/**
 * Makes a see-through material draw only the surface nearest to the eye. The depth pass keeps the planes, the morph
 * targets, the sides and the opening (skinWindow.ts) of the material. Call it again on a clone: cloning leaves it out.
 */
export function nearestFaceOnly<M extends THREE.Material>(material: M): M {
  const depth = new THREE.MeshBasicMaterial({ colorWrite: false, side: material.side, polygonOffset: true, polygonOffsetFactor: 0.5, polygonOffsetUnits: 2 });
  depth.clippingPlanes = material.clippingPlanes;
  if (material.userData.window) withWindow(depth);
  material.forceSinglePass = true;
  material.depthWrite = false;
  (material as unknown as { onBeforeRender: Hook }).onBeforeRender = (renderer, scene, camera, geometry, object, group) => {
    if (!material.transparent) return;
    renderer.renderBufferDirect(camera, scene, geometry, depth, object, group);
  };
  material.addEventListener("dispose", () => depth.dispose());
  return material;
}
