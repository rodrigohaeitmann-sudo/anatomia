/**
 * Procedural surface looks for the skin and the tissues of the breast (docs/plano-pele-habito-vasos.md, phase G).
 *
 * The HRA skin has no texture coordinates, so the detail is computed in the shader from the REST position of every
 * point (the position attribute, before the morph targets, in mm): the pattern stays on the tissue in every breast
 * state and arm pose instead of sliding through it.
 *  - skin: light scattered under the skin (the edge of the shade is soft, and reddens where the surface bends sharply: a
 *    finger, the nipple, a fold), a tone that changes from region to region, low-frequency mottling, the fine relief of a
 *    tile (build_skin_detail.py), a darker rim at the cut borders of the trunk and, in gigantomastia, dilated veins;
 *  - skin on phones: the same with one lay of the tile;
 *  - areola: painted on the skin about the nipple (docs/plano-revisao-modelos.md, 1.6), with its folds and the glands of
 *    Montgomery as relief. On the trunk it is drawn from the CURRENT position of the skin, in the frame of the breast at
 *    its level (nipple_areola.py): a circle in every state, where paint that stayed on the tissue would be stretched;
 *  - nipple: a mesh that rises from that skin, so it is lit and coloured as the areola, with papillae and furrows;
 *  - fat: lobules (cellular noise) with paler septa; gland: fine mottling.
 */
import * as THREE from "three";
import { assetUrl } from "@/lib/assets";
import { openBorder } from "@/lib/meshTopology";

export type SurfaceLook = "skin" | "nipple" | "fat" | "gland" | "aponeurosis";

/** a texture of one colour, until the real one is there */
function plain(...rgb: [number, number, number]): THREE.Texture {
  const texture = new THREE.DataTexture(new Uint8Array([...rgb, 255]), 1, 1);
  texture.needsUpdate = true;
  return texture;
}

/**
 * Shared by every skin material: the dilated veins of gigantomastia fade in with the breast level (HybridModel); the
 * saturation of the skin is set by the tone mapping of the viewer (the neutral one shows the base colour as it is).
 */
export const skinUniforms = {
  uVeins: { value: 0 },
  uSkinSaturation: { value: 1 },
  uSkinDetail: { value: plain(127, 127, 0) },
  uSkinVeins: { value: plain(0, 0, 0) },
};

/** The tile with the fine relief of the skin (scripts/hybrid/build_skin_detail.py): its side (mm) and the slope its colours span. */
const DETAIL_MM = 24;
const DETAIL_SLOPE = 0.6;
/** The superficial veins of a breast on its chart (same script): what the picture spans about the nipple (mm). */
const VEINS_U = [-120, 136];
const VEINS_V = [-116, 140];
let textures: Promise<unknown> | null = null;
/** Loads both once; until then the skin is smooth and has no veins. */
export function loadSkinTextures(anisotropy: number) {
  const load = async (path: string, wrap: THREE.Wrapping, into: { value: THREE.Texture }) => {
    const texture = await new THREE.TextureLoader().loadAsync(assetUrl(path));
    texture.wrapS = texture.wrapT = wrap;
    texture.colorSpace = THREE.NoColorSpace;
    texture.anisotropy = anisotropy;
    into.value = texture;
  };
  textures ??= Promise.all([load("models/hybrid/skin-detail.webp", THREE.RepeatWrapping, skinUniforms.uSkinDetail), load("models/hybrid/skin-veins.webp", THREE.ClampToEdgeWrapping, skinUniforms.uSkinVeins)]);
  return textures;
}
/** The chart of a breast at rest: x and z of its axis, height and place of the nipple (mm), 1 where lateral is towards -x or -1. */
export type VeinChart = { xc: number; zc: number; y0: number; s: number; u: number };

/**
 * Where the areolas are, for a material that paints them: of each breast (operated, other) the centre on the skin and the
 * lateral and upward axes (mm, model space), the radius (mm), whether it is painted and whether it glows (selected).
 */
export type NacUniforms = {
  uNacC: { value: [THREE.Vector3, THREE.Vector3] };
  uNacX: { value: [THREE.Vector3, THREE.Vector3] };
  uNacY: { value: [THREE.Vector3, THREE.Vector3] };
  uNacR: { value: THREE.Vector2 };
  uNacOn: { value: THREE.Vector2 };
  uNacGlow: { value: THREE.Vector2 };
};
type NacPlace = { centre: number[]; lateral: number[]; up: number[]; radius: number };
const pair = () => ({ value: [new THREE.Vector3(), new THREE.Vector3()] as [THREE.Vector3, THREE.Vector3] });
export const makeNacUniforms = (): NacUniforms => ({ uNacC: pair(), uNacX: pair(), uNacY: pair(), uNacR: { value: new THREE.Vector2(20, 20) }, uNacOn: { value: new THREE.Vector2(1, 1) }, uNacGlow: { value: new THREE.Vector2(0, 0) } });
export function placeNac(uniforms: NacUniforms, places: [NacPlace, NacPlace]) {
  places.forEach((place, i) => {
    uniforms.uNacC.value[i].fromArray(place.centre);
    uniforms.uNacX.value[i].fromArray(place.lateral);
    uniforms.uNacY.value[i].fromArray(place.up);
    uniforms.uNacR.value.setComponent(i, place.radius);
  });
  return uniforms;
}

/** Glands of Montgomery: distance to the nipple (radii of the areola), heading (degrees), radius (mm). There are 4 to 25 in a breast. */
const GLANDS: [number, number, number][] = [
  [0.63, 12, 1.5], [0.8, 47, 1.2], [0.57, 78, 1.1], [0.74, 101, 1.6], [0.84, 139, 1.1], [0.61, 160, 1.4], [0.78, 188, 1.3],
  [0.56, 214, 1.0], [0.82, 231, 1.5], [0.67, 262, 1.2], [0.86, 288, 1.0], [0.6, 312, 1.5], [0.79, 338, 1.2],
];
/**
 * The external oblique goes on as its aponeurosis (the anterior sheath of the rectus) in one mesh. The mesh itself tells
 * where: 4 to 8 mm thick as far as 8 mm beside the rectus and down to the level of the anterior superior iliac spine, 2 to
 * 3 mm from there on. In mm of the model: the midline, the half width, the level and how much the fibres stagger; the
 * colour is that of the sheath in the TRAM (COLORS in scripts/hybrid/build_flaps.py).
 */
export const APONEUROSIS = { midline: 42, half: 89, level: -297, stagger: 5, color: new THREE.Color("#d9dde3") };
/** that mesh, its mirror image and its pieces in the operations */
export const withAponeurosis = (meshName: string) => meshName.endsWith("FJ1452M");
/** whether a point (mm of the model, at rest) of that mesh is on the aponeurosis: what the shader draws, without the fibres */
export const onAponeurosis = (x: number, y: number) => Math.abs(x - APONEUROSIS.midline) < APONEUROSIS.half || y < APONEUROSIS.level;
const float = (value: number) => value.toFixed(4);
const rgb = (color: THREE.Color) => `vec3(${float(color.r)}, ${float(color.g)}, ${float(color.b)})`;

/** The areola: sk_nac() works out where the point is on it, its share of the colour and its relief (mm). */
const NAC_PARS = /* glsl */ `
uniform vec3 uNacC[2];
uniform vec3 uNacX[2];
uniform vec3 uNacY[2];
uniform vec2 uNacR;
uniform vec2 uNacOn;
uniform vec2 uNacGlow;
uniform vec3 uNacTint;
varying vec3 vNacMm;
const vec3 NAC_GLANDS[${GLANDS.length}] = vec3[${GLANDS.length}](${GLANDS.map(([rho, deg, r]) => `vec3(${float(rho * Math.cos((deg * Math.PI) / 180))}, ${float(rho * Math.sin((deg * Math.PI) / 180))}, ${float(r)})`).join(", ")});
float nacMask = 0.0;   // how much of the pigment of the areola
float nacRelief = 0.0; // height of its folds and glands (mm)
float nacGland = 0.0;  // 1 on top of a gland
float nacFurrow = 0.0; // 1 at the bottom of a furrow between the papillae of the nipple
float nacLight = 0.0;  // glow of the selected areola
void sk_nac(float pixelMm) {
  vec2 near = vec2(distance(vNacMm, uNacC[0]), distance(vNacMm, uNacC[1])) / uNacR;
  int i = near.x < near.y ? 0 : 1;
  float rho = min(near.x, near.y);
  float radius = i == 0 ? uNacR.x : uNacR.y;
  float on = i == 0 ? uNacOn.x : uNacOn.y;
  if (rho > 1.35 || on <= 0.0) return;
  vec3 d = vNacMm - uNacC[i];
  vec2 heading = vec2(dot(d, uNacX[i]), dot(d, uNacY[i]));
  heading /= max(length(heading), 1e-4);
  float mm = rho * radius;
  vec2 p = heading * mm;
  // the pigment thins out over some 6 mm about an uneven line, and is a little denser round the nipple
  float border = 1.0 + 0.045 * sk_snoise(vec3(heading * 1.5, 3.0 + float(i))) + 0.02 * sk_snoise(vec3(heading * 4.0, 9.0 + float(i))) + (0.7 * sk_snoise(vec3(p / 5.0, 4.0)) + 0.35 * sk_snoise(vec3(p / 1.9, 6.0))) / radius;
  float soft = 3.2 / radius;
  nacMask = (1.0 - smoothstep(border - soft, border + soft, rho)) * on * (1.0 - 0.14 * smoothstep(0.3, 1.0, rho));
  nacLight = nacMask * (i == 0 ? uNacGlow.x : uNacGlow.y);
#ifdef SK_NIPPLE
  // the nipple: rounded papillae with furrows between them, from where it rises on (the skirt is areola)
  float rise = smoothstep(0.4, 2.2, dot(d, cross(uNacX[i], uNacY[i])) * (i == 0 ? -1.0 : 1.0));
  vec2 cells = sk_cells((vRestMm + 0.35 * vec3(sk_snoise(vRestMm / 2.2), sk_snoise(vRestMm / 2.2 + 7.0), sk_snoise(vRestMm / 2.2 + 13.0))) / 1.9);
  float papilla = smoothstep(0.0, 0.75, cells.y - cells.x);
  nacFurrow = (1.0 - papilla) * rise * (1.0 - smoothstep(0.45, 1.1, pixelMm));
  nacRelief = -0.13 * nacFurrow;
#else
  float rise = 0.0;
#endif
  for (int k = 0; k < ${GLANDS.length}; k++) {
    float away = distance(p, NAC_GLANDS[k].xy * radius) / NAC_GLANDS[k].z;
    nacGland = max(nacGland, 1.0 - smoothstep(0.1, 1.3, away));
  }
  // folds that run round the nipple, crossed by finer ones
  float folds = 0.05 * sk_snoise(vec3(heading * (1.2 + mm * 0.12), mm / 1.5)) * (1.0 - smoothstep(0.35, 0.8, pixelMm));
#ifndef SK_LITE
  folds += 0.018 * sk_snoise(vec3(p / 0.8, 1.0)) * (1.0 - smoothstep(0.2, 0.42, pixelMm));
#endif
  nacRelief += nacMask * (1.0 - rise) * (folds + 0.42 * nacGland * (1.0 - smoothstep(0.7, 1.6, pixelMm)));
}
`;

// 3D simplex noise: Ian McEwan, Ashima Arts / Stefan Gustavson (MIT license, https://github.com/ashima/webgl-noise)
const SIMPLEX = /* glsl */ `
vec3 sk_mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 sk_mod289(vec4 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 sk_permute(vec4 x) { return sk_mod289(((x * 34.0) + 10.0) * x); }
vec4 sk_taylorInvSqrt(vec4 r) { return 1.79284291400159 - 0.85373472095314 * r; }
float sk_snoise(vec3 v) {
  const vec2 C = vec2(1.0 / 6.0, 1.0 / 3.0);
  const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
  vec3 i = floor(v + dot(v, C.yyy));
  vec3 x0 = v - i + dot(i, C.xxx);
  vec3 g = step(x0.yzx, x0.xyz);
  vec3 l = 1.0 - g;
  vec3 i1 = min(g.xyz, l.zxy);
  vec3 i2 = max(g.xyz, l.zxy);
  vec3 x1 = x0 - i1 + C.xxx;
  vec3 x2 = x0 - i2 + C.yyy;
  vec3 x3 = x0 - D.yyy;
  i = sk_mod289(i);
  vec4 p = sk_permute(sk_permute(sk_permute(i.z + vec4(0.0, i1.z, i2.z, 1.0)) + i.y + vec4(0.0, i1.y, i2.y, 1.0)) + i.x + vec4(0.0, i1.x, i2.x, 1.0));
  float n_ = 0.142857142857;
  vec3 ns = n_ * D.wyz - D.xzx;
  vec4 j = p - 49.0 * floor(p * ns.z * ns.z);
  vec4 x_ = floor(j * ns.z);
  vec4 y_ = floor(j - 7.0 * x_);
  vec4 x = x_ * ns.x + ns.yyyy;
  vec4 y = y_ * ns.x + ns.yyyy;
  vec4 h = 1.0 - abs(x) - abs(y);
  vec4 b0 = vec4(x.xy, y.xy);
  vec4 b1 = vec4(x.zw, y.zw);
  vec4 s0 = floor(b0) * 2.0 + 1.0;
  vec4 s1 = floor(b1) * 2.0 + 1.0;
  vec4 sh = -step(h, vec4(0.0));
  vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy;
  vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;
  vec3 p0 = vec3(a0.xy, h.x);
  vec3 p1 = vec3(a0.zw, h.y);
  vec3 p2 = vec3(a1.xy, h.z);
  vec3 p3 = vec3(a1.zw, h.w);
  vec4 norm = sk_taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));
  p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
  vec4 m = max(0.5 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.0);
  m = m * m;
  return 105.0 * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));
}
// distance to the nearest and second nearest feature point of a jittered grid (cellular noise)
vec2 sk_cells(vec3 p) {
  vec3 cell = floor(p);
  vec3 f = fract(p);
  float d1 = 8.0, d2 = 8.0;
  for (int z = -1; z <= 1; z++) for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    vec3 o = vec3(float(x), float(y), float(z));
    vec3 h = fract(sin(vec3(dot(cell + o, vec3(127.1, 311.7, 74.7)), dot(cell + o, vec3(269.5, 183.3, 246.1)), dot(cell + o, vec3(113.5, 271.9, 124.6)))) * 43758.5453);
    float d = length(o + h - f);
    if (d < d1) { d2 = d1; d1 = d; } else if (d < d2) { d2 = d; }
  }
  return vec2(d1, d2);
}
// the normal of a surface with a relief on it, from the screen derivatives of its height (Mikkelsen 2010). Height and
// position in the same unit: three.js normalises the two sigmas, and there a relief in true size vanishes
vec3 sk_bump(vec3 surfPos, vec3 surfNorm, vec2 dHdxy, float faceDirection) {
  vec3 sigmaX = dFdx(surfPos);
  vec3 sigmaY = dFdy(surfPos);
  vec3 r1 = cross(sigmaY, surfNorm);
  vec3 r2 = cross(surfNorm, sigmaX);
  float det = dot(sigmaX, r1) * faceDirection;
  vec3 grad = sign(det) * (dHdxy.x * r1 + dHdxy.y * r2);
  return normalize(abs(det) * surfNorm - grad);
}
`;

/**
 * The fine relief of the skin, laid on it by the rest position from three sides: sk_detail() gives its slope as a gradient in
 * the rest space (height per mm, both in mm) and how deep in a furrow the point lies.
 */
const SKIN_DETAIL = /* glsl */ `
uniform sampler2D uSkinDetail;
varying vec3 vRestNormal;
vec4 sk_three(vec3 p, vec3 w) {
  vec3 x = texture2D(uSkinDetail, p.zy).xyz;
  vec3 y = texture2D(uSkinDetail, p.xz).xyz;
  vec3 z = texture2D(uSkinDetail, p.xy).xyz;
  x.xy = x.xy * 2.0 - 1.0;
  y.xy = y.xy * 2.0 - 1.0;
  z.xy = z.xy * 2.0 - 1.0;
  return vec4(vec3(0.0, x.y, x.x) * w.x + vec3(y.x, 0.0, y.y) * w.y + vec3(z.x, z.y, 0.0) * w.z, dot(vec3(x.z, y.z, z.z), w));
}
vec4 sk_detail() {
  // a point whose triangles have no area at rest has no normal there: the three pictures count the same
  vec3 w = pow(abs(vRestNormal), vec3(5.0)) + 1e-5;
  w /= w.x + w.y + w.z;
  vec3 p = vRestMm / ${float(DETAIL_MM)};
  vec4 d = sk_three(p, w);
#ifndef SK_LITE
  // a second lay of the tile takes over here and there, or its repeats would show
  d = mix(d, sk_three(p * 0.83 + vec3(0.37, 0.61, 0.13), w), smoothstep(-0.25, 0.25, sk_snoise(vRestMm / 19.0 + 5.0)));
#endif
  d.xyz *= ${float(DETAIL_SLOPE)};
  return d;
}
`;

/** The veins of a breast at the point: its chart at rest (breastMap.ts), about the nipple, is the picture. */
const veinPars = (radius: number) => /* glsl */ `
uniform float uVeins;
uniform sampler2D uSkinVeins;
uniform vec3 uVeinAxis[2];
uniform vec2 uVeinNipple[2];
float sk_vein(vec3 axis, vec2 nipple) {
  vec2 at = vec2(${float(radius)} * atan(-axis.z * (vRestMm.x - axis.x), vRestMm.z - axis.y), vRestMm.y) - nipple;
  return texture2D(uSkinVeins, (at - vec2(${float(VEINS_U[0])}, ${float(VEINS_V[0])})) / vec2(${float(VEINS_U[1] - VEINS_U[0])}, ${float(VEINS_V[1] - VEINS_V[0])})).r;
}
`;

/**
 * The tone of the skin by region, over that of the breasts and the abdomen, which clothes cover: warmer and deeper on the
 * neck, the upper chest, the nape and the shoulders, down the arms and on the hands; a little darker in the armpit and on
 * the elbow. A function of the rest position alone (mm of the viewer; midline at x = 41.7), so that the trunk, the arms
 * and the pieces of skin of the operations agree where they meet.
 */
const SKIN_REGIONS = /* glsl */ `
vec3 sk_region(vec3 p) {
  float off = abs(p.x - 41.7);
  // along the arm from the shoulder, and across it (0 on its axis, negative towards the trunk)
  float along = 0.409 * (off - 180.0) + 0.912 * (140.0 - p.y);
  float arm = smoothstep(-105.0, -50.0, 0.912 * (off - 180.0) + 0.409 * (p.y - 140.0));
  float front = smoothstep(-90.0, 0.0, p.z);
  float open = smoothstep(-20.0, 90.0, p.y - mix(165.0, 85.0 + 0.45 * off, front)); // the neckline, lower in front
  float sun = max(open, arm * (0.45 + 0.55 * smoothstep(120.0, 420.0, along)));
  float hand = arm * smoothstep(470.0, 560.0, along);
  float armpit = 1.0 - smoothstep(12.0, 48.0, distance(vec3(off, p.y, p.z), vec3(172.0, 38.0, -62.0)));
  float elbow = 1.0 - smoothstep(10.0, 46.0, distance(vec3(off, p.y, p.z), vec3(246.0, -112.0, -72.0)));
  vec3 tone = mix(vec3(1.0), vec3(0.95, 0.865, 0.81), sun);
  tone *= mix(vec3(1.0), vec3(0.985, 0.9, 0.89), hand);
  tone *= mix(vec3(1.0), vec3(0.93, 0.88, 0.86), 0.8 * armpit);
  tone *= mix(vec3(1.0), vec3(0.95, 0.87, 0.85), 0.8 * elbow);
  return tone;
}
`;
/** The same, for what is drawn without this shader (quickLook.ts). */
export function skinRegion(x: number, y: number, z: number): [number, number, number] {
  const { lerp, smoothstep } = THREE.MathUtils;
  const off = Math.abs(x - 41.7);
  const along = 0.409 * (off - 180) + 0.912 * (140 - y);
  const arm = smoothstep(0.912 * (off - 180) + 0.409 * (y - 140), -105, -50);
  const open = smoothstep(y - lerp(165, 85 + 0.45 * off, smoothstep(z, -90, 0)), -20, 90);
  const near = (from: number, to: number, px: number, py: number, pz: number) => 0.8 * (1 - smoothstep(Math.hypot(off - px, y - py, z - pz), from, to));
  const shares: [number, [number, number, number]][] = [
    [Math.max(open, arm * (0.45 + 0.55 * smoothstep(along, 120, 420))), [0.95, 0.865, 0.81]],
    [arm * smoothstep(along, 470, 560), [0.985, 0.9, 0.89]],
    [near(12, 48, 172, 38, -62), [0.93, 0.88, 0.86]],
    [near(10, 46, 246, -112, -72), [0.95, 0.87, 0.85]],
  ];
  return shares.reduce((tone, [share, to]) => tone.map((value, c) => value * lerp(1, to[c], share)) as [number, number, number], [1, 1, 1] as [number, number, number]);
}

const SKIN_TINT = /* glsl */ `
diffuseColor.rgb = mix(vec3(dot(diffuseColor.rgb, vec3(0.2126, 0.7152, 0.0722))), diffuseColor.rgb, uSkinSaturation);
diffuseColor.rgb *= vSkinTone;
// mottling: a few percent of luminance, slightly warmer patches
float sk_m = 0.6 * sk_snoise(vRestMm / 35.0) + 0.4 * sk_snoise(vRestMm / 11.0 + 3.1);
diffuseColor.rgb *= 1.0 + 0.04 * sk_m;
diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * vec3(1.04, 0.96, 0.95), 0.5 + 0.5 * sk_snoise(vRestMm / 55.0 + 7.0));
#ifdef SK_VEINS
  // dilated superficial veins of gigantomastia: they take the red out of the light that comes back through the skin
  float skVein = uVeins > 0.0 ? uVeins * max(sk_vein(uVeinAxis[0], uVeinNipple[0]), sk_vein(uVeinAxis[1], uVeinNipple[1])) : 0.0;
  diffuseColor.rgb *= 1.0 - vec3(0.46, 0.27, 0.12) * skVein;
#endif
// the furrows of the fine relief hold less light
vec4 skDetail = sk_detail();
diffuseColor.rgb *= 1.0 - vec3(0.07, 0.1, 0.11) * skDetail.w;
// the cut borders of the trunk: a slice of skin, a little darker
diffuseColor.rgb *= 1.0 - 0.25 * vRim;
`;

/** The colour of the areola over that of the skin (uNacTint: the one divided by the other); the nipple a little deeper. */
const NAC_TINT = /* glsl */ `
sk_nac(length(fwidth(vNacMm)));
{
  vec3 skPigment = uNacTint * (1.0 + 0.045 * sk_snoise(vNacMm / 6.0 + 2.0) + 0.05 * sk_snoise(vNacMm / 2.1 + 5.0));
#ifdef SK_NIPPLE
  skPigment *= mix(vec3(1.0), vec3(0.93, 0.87, 0.87), smoothstep(0.3, 2.6, length(vNacMm - uNacC[0]) < length(vNacMm - uNacC[1]) ? -dot(vNacMm - uNacC[0], cross(uNacX[0], uNacY[0])) : dot(vNacMm - uNacC[1], cross(uNacX[1], uNacY[1]))));
#endif
  skPigment = mix(skPigment, vec3(1.0), 0.16 * nacGland) * (1.0 - 0.12 * nacFurrow);
  diffuseColor.rgb *= mix(vec3(1.0), skPigment, nacMask);
}
`;

/**
 * Vertex declarations: the rest position in model mm (attribute restMm, see restAttributes) and normal (the meshes keep the
 * axes of the model), the rim weight, how sharply the skin bends, its regional tone and, for the areola, the place it is
 * drawn from: the rest position or, with `toMm` (mesh to model mm), where the morph targets take the point.
 */
function vertexPart(shader: THREE.WebGLProgramParametersWithUniforms, skin: boolean, nac: boolean, toMm: THREE.Matrix4 | undefined) {
  if (toMm) shader.uniforms.uNacToMm = { value: toMm };
  shader.vertexShader = shader.vertexShader
    .replace("#include <common>", `#include <common>\nattribute vec3 restMm;\nvarying vec3 vRestMm;\nattribute float rim;\nvarying float vRim;${skin ? `\nvarying vec3 vRestNormal;\nattribute float bend;\nvarying float vBend;\nvarying vec3 vSkinTone;\n${SKIN_REGIONS}` : ""}${nac ? "\nvarying vec3 vNacMm;" : ""}${toMm ? "\nuniform mat4 uNacToMm;" : ""}`)
    .replace("#include <begin_vertex>", `#include <begin_vertex>\nvRestMm = restMm;\nvRim = rim;${skin ? "\nvRestNormal = normal;\nvBend = bend;\nvSkinTone = sk_region(restMm);" : ""}`)
    .replace("#include <morphtarget_vertex>", `#include <morphtarget_vertex>${nac ? `\nvNacMm = ${toMm ? "(uNacToMm * vec4(transformed, 1.0)).xyz" : "restMm"};` : ""}`);
}

/**
 * Per-vertex attributes the looks read: `restMm`, the rest position in model mm (the pattern stays on the tissue
 * whatever the morph targets, the view rotation or a manipulation do), and, for the trunk skin, `rim`, 1 on the cut
 * borders at the heights (mm) `rimAt` accepts: the neck and the thighs, not the line where the arms join. With `bends`,
 * `bend` too: how sharply the surface turns (1 / radius, 1/mm). `toModel`: mesh-local to model space; `unitsPerMm`: model
 * units per mm. Kept when already there.
 */
export function restAttributes(geometry: THREE.BufferGeometry, toModel: THREE.Matrix4, unitsPerMm: number, rimAt: ((yMm: number) => boolean) | null, bends = false) {
  const position = geometry.attributes.position;
  if (!geometry.attributes.restMm) {
    const out = new Float32Array(position.count * 3);
    const v = new THREE.Vector3();
    for (let i = 0; i < position.count; i++) v.fromBufferAttribute(position, i).applyMatrix4(toModel).divideScalar(unitsPerMm).toArray(out, i * 3);
    geometry.setAttribute("restMm", new THREE.BufferAttribute(out, 3));
  }
  if (rimAt && !geometry.attributes.rim && geometry.index) {
    const border = openBorder(geometry.index.array, position.count);
    const rest = geometry.attributes.restMm;
    const rim = new Float32Array(position.count);
    for (let i = 0; i < rim.length; i++) if (border[i] && rimAt(rest.getY(i))) rim[i] = 1;
    geometry.setAttribute("rim", new THREE.BufferAttribute(rim, 1));
  }
  if (bends && !geometry.attributes.bend && geometry.index && geometry.attributes.normal) geometry.setAttribute("bend", new THREE.BufferAttribute(bendOf(geometry.index.array, geometry.attributes.restMm.array, geometry.attributes.normal), 1));
}

/** How much the normal turns per mm along the edges round every vertex, evened out over some 2 cm of skin. */
function bendOf(index: ArrayLike<number>, at: ArrayLike<number>, normal: THREE.BufferAttribute | THREE.InterleavedBufferAttribute): Float32Array {
  const n = normal.count;
  const count = new Float32Array(n);
  let bend = new Float32Array(n);
  const edges = (visit: (i: number, j: number) => void) => {
    for (let f = 0; f < index.length; f += 3) {
      visit(index[f], index[f + 1]);
      visit(index[f + 1], index[f + 2]);
      visit(index[f + 2], index[f]);
    }
  };
  edges((i, j) => {
    const length = Math.hypot(at[3 * i] - at[3 * j], at[3 * i + 1] - at[3 * j + 1], at[3 * i + 2] - at[3 * j + 2]);
    if (length < 0.05) return;
    const turn = Math.hypot(normal.getX(i) - normal.getX(j), normal.getY(i) - normal.getY(j), normal.getZ(i) - normal.getZ(j)) / length;
    bend[i] += turn;
    bend[j] += turn;
    count[i]++;
    count[j]++;
  });
  for (let i = 0; i < n; i++) bend[i] /= Math.max(count[i], 1);
  for (let round = 0; round < 4; round++) {
    const next = Float32Array.from(bend);
    count.fill(1);
    edges((i, j) => {
      next[i] += bend[j];
      next[j] += bend[i];
      count[i]++;
      count[j]++;
    });
    for (let i = 0; i < n; i++) next[i] /= count[i];
    bend = next;
  }
  return bend;
}

export type SurfaceOptions = {
  /** world units per mm of the model (the height of the relief) */
  worldPerMm: number;
  /** phones: colour and light, no micro-relief but that of the areola */
  lite?: boolean;
  /** a skin whose triangles and normals look into the body (the sheets of the operations) */
  inward?: boolean;
  /** the charts of both breasts at rest and their radius (mm), for the veins of the skin of the trunk */
  veins?: { charts: VeinChart[]; radius: number; amount?: { value: number } };
  /** paints the areolas; `tint`: their colour divided by that of the skin; `toMm`: see vertexPart */
  nac?: { uniforms: NacUniforms; tint: THREE.Color; toMm?: THREE.Matrix4 };
};
/** what a selected structure gives out (as makeMaterial in HybridModel.tsx) */
const GLOW = new THREE.Color("#fde68a").multiplyScalar(0.45);

/** Where the muscle has ended, the colour of its aponeurosis, `shade` times as light. */
const aponeurosisTint = (shade: number) => `
{
  float skEnds = ${float(APONEUROSIS.stagger)} * (sk_snoise(vec3(vRestMm.y / 4.0, 0.0, 1.7)) + sk_snoise(vec3(vRestMm.y / 13.0, 5.0, 3.1)));
  float skBeside = 1.0 - smoothstep(-3.0, 3.0, abs(vRestMm.x - ${float(APONEUROSIS.midline)}) - ${float(APONEUROSIS.half)} + skEnds);
  float skUnder = 1.0 - smoothstep(-3.0, 3.0, vRestMm.y - ${float(APONEUROSIS.level)} + ${float(APONEUROSIS.stagger)} * sk_snoise(vec3(vRestMm.x / 6.0, 2.0, 0.4)));
  diffuseColor.rgb = mix(diffuseColor.rgb, ${rgb(APONEUROSIS.color)} * ${float(shade)}, max(skBeside, skUnder));
}`;

/** The same on what is drawn on the face of a cut (viewer/SectionCaps.tsx), which needs restAttributes too. */
export function applyAponeurosisToCut(material: THREE.Material, shade: number) {
  material.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute vec3 restMm;\nvarying vec3 vRestMm;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvRestMm = restMm;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>\nvarying vec3 vRestMm;\n${SIMPLEX}`)
      .replace("#include <color_fragment>", `#include <color_fragment>${aponeurosisTint(shade)}`);
  };
  material.customProgramCacheKey = () => `aponeurosis-cut-${shade}`;
}

/** Gives a material one of the procedural looks. */
export function applySurfaceLook(material: THREE.MeshStandardMaterial, look: SurfaceLook, { worldPerMm, lite = false, inward = false, veins, nac }: SurfaceOptions) {
  const skin = look === "skin" || look === "nipple";
  const areola = skin && Boolean(nac);
  // (quickLook.ts, which has no shader, draws it as another colour)
  material.userData.aponeurosis = look === "aponeurosis";
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uWorldPerMm = { value: worldPerMm };
    shader.uniforms.uSkinSaturation = skinUniforms.uSkinSaturation;
    vertexPart(shader, skin, areola, areola ? nac?.toMm : undefined);
    const defines = [lite ? "#define SK_LITE" : "", veins ? "#define SK_VEINS" : "", look === "nipple" ? "#define SK_NIPPLE" : ""].filter(Boolean).join("\n");
    let fragment = shader.fragmentShader.replace(
      "#include <common>",
      `#include <common>\nuniform float uWorldPerMm;\nuniform float uSkinSaturation;\nvarying vec3 vRestMm;\nvarying float vRim;${skin ? "\nvarying float vBend;\nvarying vec3 vSkinTone;" : ""}\n${defines}\n${SIMPLEX}${skin ? SKIN_DETAIL : ""}${veins ? veinPars(veins.radius) : ""}${areola ? NAC_PARS : ""}`,
    );
    if (veins) {
      shader.uniforms.uVeins = veins.amount ?? skinUniforms.uVeins;
      shader.uniforms.uSkinVeins = skinUniforms.uSkinVeins;
      shader.uniforms.uVeinAxis = { value: veins.charts.map((chart) => new THREE.Vector3(chart.xc, chart.zc, chart.s)) };
      shader.uniforms.uVeinNipple = { value: veins.charts.map((chart) => new THREE.Vector2(chart.u, chart.y0)) };
    }
    if (skin) shader.uniforms.uSkinDetail = skinUniforms.uSkinDetail;
    if (nac) {
      Object.assign(shader.uniforms, nac.uniforms);
      shader.uniforms.uNacTint = { value: nac.tint };
    }
    if (skin) {
      fragment = fragment.replace("#include <color_fragment>", `#include <color_fragment>\n${SKIN_TINT}${areola ? NAC_TINT : ""}`);
      if (areola) fragment = fragment.replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>\ntotalEmissiveRadiance += nacLight * ${rgb(GLOW)};`);
      // The light of a wide lamp goes a little past the line where the surface turns away from it. What enters the skin comes
      // out again some mm away, red the farthest (mean free paths of 3.7, 1.4 and 0.7 mm: Jensen et al. 2001): where the
      // surface bends within that distance the edge of the shade widens, and reddens
      fragment = fragment.replace(
        "#include <lights_physical_pars_fragment>",
        THREE.ShaderChunk.lights_physical_pars_fragment.replace(
          "reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseColor );",
          `float skFacing = dot( geometryNormal, directLight.direction );
	vec3 skWide = vec3( 0.42, 0.31, 0.27 ) + min( vec3( 5.5, 2.05, 1.02 ) * vBend, vec3( 0.42 ) );
	vec3 skLit = max( vec3( skFacing ) + skWide, 0.0 );
	skLit = mix( skLit * skLit / ( 4.0 * skWide ), vec3( skFacing ), step( skWide, vec3( skFacing ) ) );
	reflectedLight.directDiffuse += skLit * directLight.color * BRDF_Lambert( material.diffuseColor );`,
        ),
      );
      // the bright line that a mirror has all along its outline, which rough skin has not
      fragment = fragment.replace(
        "#include <lights_fragment_end>",
        `#include <lights_fragment_end>
{
  float skEdge = smoothstep( 0.0, 0.35, dot( geometryNormal, geometryViewDir ) );
  reflectedLight.directSpecular *= skEdge;
  reflectedLight.indirectSpecular *= skEdge;
  #ifdef USE_SHEEN
    sheenSpecularDirect *= skEdge;
    sheenSpecularIndirect *= skEdge;
  #endif
}`,
      );
      // double-sided skin: where a deformed breast turns almost edge-on to the camera, thin triangles flip in screen
      // space and were shaded as the inner side (normal turned inwards), a dotted dark line along the medial wall and
      // the fold. A fragment counts as the inner side only when its normal faces away from the camera too (the inside
      // seen through the cut borders still does). On a skin that looks inwards it is the other way round: a sliver
      // turned over among its neighbours was a dark speck on the closed skin of the operations.
      fragment = fragment.replace(
        "#include <normal_fragment_begin>",
        THREE.ShaderChunk.normal_fragment_begin.replace(
          "float faceDirection = gl_FrontFacing ? 1.0 : - 1.0;",
          `float faceDirection = ${inward ? "gl_FrontFacing && dot( vNormal, vViewPosition ) >= 0.0" : "gl_FrontFacing || dot( vNormal, vViewPosition ) > 0.0"} ? 1.0 : - 1.0;`,
        ),
      );
      // (the camera of an AR session has units of its own, and a mm of the model has another length in them)
      // relief (mm): the fine one by its slope, so that no pixel sees its neighbours' height; raised veins and, on the
      // areola, its folds and glands by their height
      fragment = fragment.replace(
        "#include <normal_fragment_maps>",
        `#include <normal_fragment_maps>
{
  vec3 skX = dFdx(vRestMm), skY = dFdy(vRestMm);
  vec2 skSlope = vec2(dot(skDetail.xyz, skX), dot(skDetail.xyz, skY))${areola ? " * (1.0 - 0.6 * nacMask)" : ""};
  float skH = ${[veins ? "0.25 * skVein" : "", areola ? "nacRelief" : ""].filter(Boolean).join(" + ") || "0.0"};
  normal = sk_bump(-vViewPosition, normal, (skSlope + vec2(dFdx(skH), dFdy(skH))) * uWorldPerMm * length(viewMatrix[0].xyz), faceDirection);
}`,
      );
      // a little variation of the roughness too
      if (!lite) fragment = fragment.replace("#include <roughnessmap_fragment>", "#include <roughnessmap_fragment>\nroughnessFactor = clamp(roughnessFactor * (1.0 + 0.08 * sk_snoise(vRestMm / 18.0 + 2.0) + 0.25 * skDetail.w), 0.04, 1.0);");
    }
    if (look === "fat") {
      fragment = fragment.replace(
        "#include <color_fragment>",
        `#include <color_fragment>
{
  vec2 skC = sk_cells(vRestMm / 7.0);
  float skSeptum = 1.0 - smoothstep(0.02, 0.1, skC.y - skC.x);
  diffuseColor.rgb = mix(diffuseColor.rgb * (0.95 + 0.1 * sk_snoise(vRestMm / 7.0)), mix(diffuseColor.rgb, vec3(1.0, 0.96, 0.86), 0.55), skSeptum);
}`,
      );
    }
    if (look === "gland") {
      fragment = fragment.replace("#include <color_fragment>", "#include <color_fragment>\ndiffuseColor.rgb *= 1.0 + 0.06 * sk_snoise(vRestMm / 3.0) + 0.04 * sk_snoise(vRestMm / 9.0 + 4.0);");
    }
    if (look === "aponeurosis") fragment = fragment.replace("#include <color_fragment>", `#include <color_fragment>${aponeurosisTint(1)}`);
    shader.fragmentShader = fragment;
  };
  material.customProgramCacheKey = () => `surface-${look}${lite ? "-lite" : ""}${inward ? "-inward" : ""}${veins ? "-veins" : ""}${areola ? (nac?.toMm ? "-areola-now" : "-areola") : ""}`;
  return material;
}

/**
 * Filled cut faces for the section tool: where a clipping plane opens a closed mesh, its inner (back) faces are drawn in
 * the flat colour of the tissue (with its pattern), so the cut reads as a solid slice of it instead of a hollow shell.
 * Chains the shader changes the material already has.
 */
export function applyCaps(material: THREE.MeshStandardMaterial) {
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    shader.fragmentShader = shader.fragmentShader.replace("#include <opaque_fragment>", "#include <opaque_fragment>\nif (!gl_FrontFacing) gl_FragColor.rgb = diffuseColor.rgb * 0.9;");
  };
  material.customProgramCacheKey = () => `${previousKey.call(material)}-cap`;
  return material;
}
