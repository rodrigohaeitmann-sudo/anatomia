/**
 * The opening of the trunk skin where the skin of an operation takes its place, cut along its outline: a fragment inside
 * it is left out, also from the depth pass of the see-through skin and from the shadow. Taking out whole triangles left a
 * jagged border lying over the patch, with creases and dark teeth where the patch had moved.
 *
 * `window` (vertex attribute): distance to the outline in mm, more than 0 inside it. Meshes without it stay whole.
 */
import * as THREE from "three";

/** How far from an outline its distance is worked out (mm): beyond, the skin is simply outside. */
export const WINDOW_REACH = 25;

/** Makes a material leave out what lies inside the opening. Chains the shader changes the material already has. */
export function withWindow<M extends THREE.Material>(material: M): M {
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute float window;\nvarying float vWindow;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvWindow = window;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nvarying float vWindow;")
      .replace("#include <clipping_planes_fragment>", "if ( vWindow > 0.0 ) discard;\n#include <clipping_planes_fragment>");
  };
  material.customProgramCacheKey = () => `${previousKey.call(material)}-window`;
  material.userData.window = true;
  return material;
}

/** The material that draws the skin into the shadow map, without what lies inside the opening. */
export const windowDepthMaterial = () => withWindow(new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking }));

/** Distance from (u, v) to a closed outline, in its units: more than 0 inside. */
export function signedDistance(u: number, v: number, outline: [number, number][]) {
  let nearest = Infinity;
  let inside = false;
  for (let i = 0, j = outline.length - 1; i < outline.length; j = i++) {
    const [ax, ay] = outline[j];
    const [bx, by] = outline[i];
    const dx = bx - ax, dy = by - ay;
    const t = Math.max(0, Math.min(1, ((u - ax) * dx + (v - ay) * dy) / (dx * dx + dy * dy || 1)));
    nearest = Math.min(nearest, Math.hypot(u - ax - t * dx, v - ay - t * dy));
    if (ay > v !== by > v && u < ((bx - ax) * (v - ay)) / (by - ay) + ax) inside = !inside;
  }
  return inside ? nearest : -nearest;
}
