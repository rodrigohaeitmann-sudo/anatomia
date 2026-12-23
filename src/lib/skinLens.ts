/**
 * A round window in the skin over what a finger feels (docs/plano-revisao-modelos.md, 4.1): within a radius of a point the
 * skin is left out, and the inner side of the far skin turns dark, the ground on which the bones stand out. One lens for the
 * whole scene, in its coordinates; radius 0: none.
 */
import * as THREE from "three";

/** centre (scene) and radius (scene units) */
export const lens = { value: new THREE.Vector4(0, 0, 0, 0) };
/** width of its pale rim, in parts of the radius */
const RIM = 0.045;

/**
 * Makes a material of the skin leave out what lies in the lens. Chains the shader changes the material already has.
 * `inward`: a skin whose triangles look into the body (the sheets of the operations).
 */
export function withLens<M extends THREE.Material>(material: M, shaded = true, inward = false): M {
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    shader.uniforms.uLens = lens;
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec3 vLensAt;")
      .replace("#include <project_vertex>", "#include <project_vertex>\nvLensAt = (modelMatrix * vec4(transformed, 1.0)).xyz;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform vec4 uLens;\nvarying vec3 vLensAt;")
      .replace("#include <clipping_planes_fragment>", "if ( uLens.w > 0.0 && distance( vLensAt, uLens.xyz ) < uLens.w ) discard;\n#include <clipping_planes_fragment>");
    if (!shaded) return;
    shader.fragmentShader = shader.fragmentShader.replace(
      "#include <opaque_fragment>",
      `#include <opaque_fragment>
if ( uLens.w > 0.0 ) {
  // the inner side is dark only where it is seen through the window: elsewhere a thread of it shows along the outline of the
  // body (and a triangle seen almost edge-on may flip in screen space: its normal decides, as in skinShader.ts)
  bool through = length( cross( uLens.xyz - cameraPosition, normalize( vLensAt - cameraPosition ) ) ) < uLens.w;
  if ( through && ${inward ? "gl_FrontFacing && dot( vNormal, vViewPosition ) >= 0.0" : "! gl_FrontFacing && dot( vNormal, vViewPosition ) <= 0.0"} ) gl_FragColor.rgb = vec3( 0.075, 0.036, 0.036 );
  else gl_FragColor.rgb = mix( vec3( 0.95 ), gl_FragColor.rgb, smoothstep( 0.55, 1.0, ( distance( vLensAt, uLens.xyz ) / uLens.w - 1.0 ) / ${RIM.toFixed(3)} ) );
}`,
    );
  };
  material.customProgramCacheKey = () => `${previousKey.call(material)}-lens${inward ? "-inward" : ""}`;
  return material;
}

/** The material that draws a piece of skin into the shadow map, without the lens: the light goes in through it. */
export const lensDepthMaterial = () => withLens(new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking }), false);
