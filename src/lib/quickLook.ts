import * as THREE from "three";
import { zipSync } from "three/examples/jsm/libs/fflate.module.js";
import { TRUNK_AXIS } from "@/lib/ar";
import { hybridTorsoModel, meshColor, tissueColors, type Tissue } from "@/lib/modelConfig";
import { filledTissues, fromSection, shapesFor, type SectionLoop, type SectionResult } from "@/lib/sectioning";
import { APONEUROSIS, onAponeurosis, skinRegion, skinUniforms, type NacUniforms } from "@/lib/skinShader";

/**
 * The model on the screen as a file for Quick Look, the viewer of the iPhone, which can put it on a table (Safari has no
 * WebXR). The file is a USDZ: a zip that compresses nothing, with the scene in the text form of USD and the pictures of
 * its materials. Quick Look knows neither our clipping planes nor our shaders. So what is cut is cut here, in the
 * triangles, with real faces on the cut; the tone of the skin and the areolas come from a small picture; and a muscle and
 * its aponeurosis go apart, each with its colour.
 */

/** what a mesh of the still copy tells about itself (HybridModel.freeze) */
export type CopyNotes = {
  name: string;
  tissue: Tissue;
  /** its triangles look into the body */
  inward: boolean;
  /** the areolas painted on it; `toMm`: from where the mesh is now, otherwise from its rest position */
  nac: { uniforms: NacUniforms; toMm?: THREE.Matrix4 } | null;
};
export type StillCopy = { root: THREE.Group; planes: { rest: THREE.Plane; world: THREE.Plane }[]; section: SectionResult | null; facing: THREE.Vector3 | null };

const mm = hybridTorsoModel.landmarks.unitsPerMm;
/** the positions are whole numbers of this (mm): shorter to write than decimals */
const STEP = 0.01;
/** between the faces of the cut of two structures that lie one over the other, and from the plane to the first (mm) */
const CAP_LIFT = { first: 0.2, next: 0.04 };
/** The picture of a skin: along it the distance to the nipple, up to this many radii of the areola; up it the tone of the region, whose green goes down to `darkest`. */
const PAINT = { width: 128, height: 16, reach: 1.6, darkest: 0.68 };
/** how much of the skin's own colour is left at each tone (skinRegion takes about this way from pale to dark) */
const toneAt = (share: number): [number, number, number] => [1 - 0.37 * share * (1 - PAINT.darkest), 1 - share * (1 - PAINT.darkest), 1 - 1.3 * share * (1 - PAINT.darkest)];

type Look = { color: THREE.Color; opacity: number; roughness: number; clearcoat: number; emissive: THREE.Color; painted: boolean };
/** what is drawn with one material */
type Part = Look & { points: number[]; normals: number[]; st: number[]; faces: number[] };

const lookKey = (look: Look) => [look.color.getHexString(), look.opacity.toFixed(2), look.roughness.toFixed(2), look.clearcoat.toFixed(2), look.emissive.getHexString(), look.painted].join("|");
function partOf(parts: Map<string, Part>, look: Look): Part {
  const key = lookKey(look);
  let part = parts.get(key);
  if (!part) parts.set(key, (part = { ...look, points: [], normals: [], st: [], faces: [] }));
  return part;
}

/** Whether every edge belongs to two triangles: the surface has an inside. */
function isClosed(index: ArrayLike<number>, count: number) {
  const open = new Set<number>();
  for (let f = 0; f < index.length; f += 3) {
    for (let k = 0; k < 3; k++) {
      const a = index[f + k], b = index[f + ((k + 1) % 3)];
      const key = a < b ? a * count + b : b * count + a;
      if (!open.delete(key)) open.add(key);
    }
  }
  return open.size === 0;
}

/** The triangles of one mesh, cut, turned the right way out, in the part of its material. */
function addMesh(parts: Map<string, Part>, copy: THREE.Mesh, still: StillCopy, place: THREE.Matrix4, capped: Set<string>) {
  const { name, tissue, inward, nac } = copy.userData as CopyNotes;
  const material = copy.material as THREE.MeshPhysicalMaterial;
  const { position, normal, restMm, window: within } = copy.geometry.attributes as Record<string, THREE.BufferAttribute | undefined>;
  if (!position || !normal) return;
  const count = position.count;
  const index: ArrayLike<number> = copy.geometry.index?.array ?? Uint32Array.from({ length: count }, (_, i) => i);
  const ofSkin = tissue === "skin" || tissue === "areola" || tissue === "nipple";
  const painted = ofSkin && Boolean(restMm);

  const toFile = new THREE.Matrix4().multiplyMatrices(place, copy.matrix);
  const turn = new THREE.Matrix3().getNormalMatrix(toFile);
  const points: number[] = [], normals: number[] = [], st: number[] = [];
  /** 1 on the aponeurosis that the shader draws at the end of the muscle */
  const pale = material.userData.aponeurosis && restMm ? Array.from({ length: count }, (_, i) => Number(onAponeurosis(restMm.getX(i), restMm.getY(i)))) : null;
  const p = new THREE.Vector3();
  for (let i = 0; i < count; i++) {
    p.fromBufferAttribute(position, i).applyMatrix4(toFile);
    points.push(p.x, p.y, p.z);
    p.fromBufferAttribute(normal, i).applyMatrix3(turn).normalize();
    normals.push(p.x, p.y, p.z);
    if (!painted) continue;
    const share = (1 - skinRegion(restMm!.getX(i), restMm!.getY(i), restMm!.getZ(i))[1]) / (1 - PAINT.darkest);
    let away = PAINT.reach;
    if (nac) {
      const { uNacC, uNacR, uNacOn } = nac.uniforms;
      if (nac.toMm) p.fromBufferAttribute(position, i).applyMatrix4(nac.toMm);
      else p.fromBufferAttribute(restMm!, i);
      for (const side of [0, 1]) if (uNacOn.value.getComponent(side) > 0) away = Math.min(away, p.distanceTo(uNacC.value[side]) / uNacR.value.getComponent(side));
    }
    st.push(away / PAINT.reach, Math.min(Math.max(share, 0), 1));
  }

  // what is kept is where all of these are 0 or more
  const fields: number[][] = [];
  if (within && material.userData.window) fields.push(Array.from({ length: count }, (_, i) => -within.getX(i)));
  for (const plane of material.clippingPlanes ?? []) {
    const rest = still.planes.find((item) => item.world === plane)?.rest;
    if (rest) fields.push(Array.from({ length: count }, (_, i) => rest.distanceToPoint(p.fromBufferAttribute(position, i).applyMatrix4(copy.matrix)) / mm));
  }
  let triangles: number[] = Array.from(index);
  let cut = false;
  fields.forEach((field, own) => {
    /** the point of an edge where the field is 0 */
    const made = new Map<number, number>();
    const between = (from: number, to: number) => {
      const [a, b] = from < to ? [from, to] : [to, from];
      const key = a * 2 ** 26 + b;
      let id = made.get(key);
      if (id === undefined) {
        const t = field[a] / (field[a] - field[b]);
        const put = (values: number[], size: number) => {
          for (let c = 0; c < size; c++) values.push(values[a * size + c] + t * (values[b * size + c] - values[a * size + c]));
        };
        id = points.length / 3;
        put(points, 3);
        put(normals, 3);
        if (painted) put(st, 2);
        if (pale) put(pale, 1);
        fields.forEach((other, k) => (k >= own ? put(other, 1) : other.push(0)));
        made.set(key, id);
      }
      return id;
    };
    const kept: number[] = [];
    for (let f = 0; f < triangles.length; f += 3) {
      const corners = [triangles[f], triangles[f + 1], triangles[f + 2]];
      const inside = corners.map((i) => field[i] >= 0);
      if (inside[0] && inside[1] && inside[2]) kept.push(...corners);
      else {
        cut = true;
        if (!inside[0] && !inside[1] && !inside[2]) continue;
        const ring: number[] = [];
        corners.forEach((a, k) => {
          const next = (k + 1) % 3;
          if (inside[k]) ring.push(a);
          if (inside[k] !== inside[next]) ring.push(between(a, corners[next]));
        });
        for (let k = 2; k < ring.length; k++) kept.push(ring[0], ring[k - 1], ring[k]);
      }
    }
    triangles = kept;
  });
  if (!triangles.length) return;

  // Quick Look draws one face of a triangle. A closed surface shows its outer one; an open one is written twice, back to
  // back; and of a skin that is seen through, only what looks outwards counts
  const closed = isClosed(index, count);
  let away = inward;
  if (closed) {
    let volume = 0;
    for (let f = 0; f < index.length; f += 3) {
      const [a, b, c] = [3 * index[f], 3 * index[f + 1], 3 * index[f + 2]];
      volume += points[a] * (points[b + 1] * points[c + 2] - points[b + 2] * points[c + 1]) - points[a + 1] * (points[b] * points[c + 2] - points[b + 2] * points[c]) + points[a + 2] * (points[b] * points[c + 1] - points[b + 1] * points[c]);
    }
    away = volume < 0;
  }
  const both = closed ? cut && !capped.has(name) : !(ofSkin && material.transparent);
  const look: Look = {
    color: material.vertexColors ? new THREE.Color(tissueColors[tissue]) : material.color,
    opacity: material.transparent ? material.opacity : 1,
    roughness: material.roughness,
    clearcoat: material.clearcoat ?? 0,
    emissive: material.emissive,
    painted,
  };
  const onSheet = (corner: number) => {
    const f = corner - (corner % 3);
    return pale !== null && pale[triangles[f]] + pale[triangles[f + 1]] + pale[triangles[f + 2]] > 1.5;
  };
  const sheet = pale ? triangles.filter((_, corner) => onSheet(corner)) : [];
  const muscle = sheet.length ? triangles.filter((_, corner) => !onSheet(corner)) : triangles;
  if (muscle.length) addFaces(partOf(parts, look), muscle, { points, normals, st }, both, away);
  if (sheet.length) addFaces(partOf(parts, { ...look, color: APONEUROSIS.color }), sheet, { points, normals, st }, both, away);
}

/** Writes triangles in the part of a material, on one face or on both; `away`: their order looks into the body. */
function addFaces(part: Part, triangles: number[], { points, normals, st }: Pick<Part, "points" | "normals" | "st">, both: boolean, away: boolean) {
  for (const back of both ? [false, true] : [false]) {
    const flip = back !== away;
    const sign = flip ? -1 : 1;
    const placed = new Map<number, number>();
    const at = (i: number) => {
      let id = placed.get(i);
      if (id === undefined) {
        id = part.points.length / 3;
        part.points.push(points[3 * i], points[3 * i + 1], points[3 * i + 2]);
        part.normals.push(sign * normals[3 * i], sign * normals[3 * i + 1], sign * normals[3 * i + 2]);
        if (part.painted) part.st.push(st[2 * i], st[2 * i + 1]);
        placed.set(i, id);
      }
      return id;
    };
    for (let f = 0; f < triangles.length; f += 3) part.faces.push(at(triangles[f]), at(triangles[f + (flip ? 2 : 1)]), at(triangles[f + (flip ? 1 : 2)]));
  }
}

/** The faces of the cut, as viewer/SectionCaps.tsx draws them: a smaller structure lies over a larger one. */
function addCaps(parts: Map<string, Part>, section: SectionResult, facing: THREE.Vector3, place: THREE.Matrix4) {
  const byMesh = new Map<string, SectionLoop[]>();
  section.loops.forEach((loop) => byMesh.set(loop.meshName, [...(byMesh.get(loop.meshName) ?? []), loop]));
  const ranked = [...byMesh.values()].sort((a, b) => Math.max(...b.map((loop) => loop.area)) - Math.max(...a.map((loop) => loop.area)));
  const outwards = facing.clone().negate().transformDirection(place);
  const [p, q, r] = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()];
  ranked.forEach((own, rank) => {
    const { tissue, meshName } = own[0];
    if (!filledTissues.has(tissue)) return;
    const part = partOf(parts, { color: new THREE.Color(meshColor(meshName, tissue) ?? "#cbd5e1").multiplyScalar(0.92), opacity: 1, roughness: 0.9, clearcoat: 0, emissive: new THREE.Color(0), painted: false });
    const to3 = fromSection(section, facing, (CAP_LIFT.first + CAP_LIFT.next * rank) * mm);
    for (const { outer, holes } of shapesFor(own)) {
      const [contour, ...inner] = [outer, ...holes].map((loop) => Array.from({ length: loop.points.length / 2 }, (_, i) => new THREE.Vector2(loop.points[2 * i], loop.points[2 * i + 1])));
      const first = part.points.length / 3;
      for (const { x, y } of [contour, ...inner].flat()) {
        to3(x, y, p).applyMatrix4(place);
        part.points.push(p.x, p.y, p.z);
        part.normals.push(outwards.x, outwards.y, outwards.z);
      }
      for (const [a, b, c] of THREE.ShapeUtils.triangulateShape(contour, inner)) {
        const [i, j, k] = [a, b, c].map((id) => first + id);
        p.fromArray(part.points, 3 * i);
        q.fromArray(part.points, 3 * j).sub(p);
        r.fromArray(part.points, 3 * k).sub(p);
        if (q.cross(r).dot(outwards) > 0) part.faces.push(i, j, k);
        else part.faces.push(i, k, j);
      }
    }
  });
}

/** The colours of a skin (see PAINT), as a PNG. */
async function paint(base: THREE.Color): Promise<Uint8Array> {
  const canvas = document.createElement("canvas");
  Object.assign(canvas, { width: PAINT.width, height: PAINT.height });
  const context = canvas.getContext("2d")!;
  const image = context.createImageData(PAINT.width, PAINT.height);
  const grey = 0.2126 * base.r + 0.7152 * base.g + 0.0722 * base.b;
  const pale = new THREE.Color(grey, grey, grey).lerp(base, skinUniforms.uSkinSaturation.value);
  const [over, under] = [new THREE.Color(tissueColors.areola), new THREE.Color(tissueColors.skin)];
  const tint = [over.r / under.r, over.g / under.g, over.b / under.b];
  const color = new THREE.Color();
  for (let y = 0; y < PAINT.height; y++) {
    // (the first row of the picture is the top one)
    const tone = toneAt(1 - y / (PAINT.height - 1));
    for (let x = 0; x < PAINT.width; x++) {
      const rho = (PAINT.reach * x) / (PAINT.width - 1);
      const areola = (1 - THREE.MathUtils.smoothstep(rho, 0.87, 1.13)) * (1 - 0.14 * THREE.MathUtils.smoothstep(rho, 0.3, 1));
      color.setRGB(...([pale.r, pale.g, pale.b].map((value, c) => value * tone[c] * (1 + areola * (tint[c] - 1))) as [number, number, number]));
      image.data.set([...color.convertLinearToSRGB().toArray().map((value) => Math.round(255 * Math.min(Math.max(value, 0), 1))), 255], 4 * (y * PAINT.width + x));
    }
  }
  context.putImageData(image, 0, 0);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  return new Uint8Array(await blob!.arrayBuffer());
}

/** Text that grows without ever being one long string. */
class Text {
  private readonly done: Uint8Array[] = [];
  private now = "";
  private readonly encoder = new TextEncoder();
  add(text: string) {
    this.now += text;
    if (this.now.length > 1 << 16) this.flush();
  }
  list(count: number, item: (i: number) => string) {
    for (let i = 0; i < count; i++) this.add(i ? `, ${item(i)}` : item(i));
  }
  private flush() {
    this.done.push(this.encoder.encode(this.now));
    this.now = "";
  }
  bytes() {
    this.flush();
    const all = new Uint8Array(this.done.reduce((sum, piece) => sum + piece.length, 0));
    let at = 0;
    for (const piece of this.done) {
      all.set(piece, at);
      at += piece.length;
    }
    return all;
  }
}

const three = (values: number[], i: number, unit: number) => `(${Math.round(values[3 * i] / unit)}, ${Math.round(values[3 * i + 1] / unit)}, ${Math.round(values[3 * i + 2] / unit)})`;
const short = (value: number, digits: number) => String(Number(value.toFixed(digits)));
const rgb = (color: THREE.Color) => `(${color.toArray().map((value) => short(value, 4)).join(", ")})`;

function writeMesh(text: Text, part: Part, id: number) {
  const { points, normals, st, faces } = part;
  const count = points.length / 3;
  const [low, high] = [Math.min, Math.max].map((pick) => [0, 1, 2].map((c) => Math.round(points.reduce((best, value, i) => (i % 3 === c ? pick(best, value) : best), points[c]) / STEP)));
  text.add(`\n\t\t\t\tdef Mesh "Part_${id}" (\n\t\t\t\t\tprepend apiSchemas = ["MaterialBindingAPI"]\n\t\t\t\t)\n\t\t\t\t{\n\t\t\t\t\trel material:binding = </Root/Materials/Material_${id}>\n\t\t\t\t\tuniform token subdivisionScheme = "none"\n`);
  text.add(`\t\t\t\t\tfloat3[] extent = [(${low.join(", ")}), (${high.join(", ")})]\n\t\t\t\t\tint[] faceVertexCounts = [`);
  text.list(faces.length / 3, () => "3");
  text.add("]\n\t\t\t\t\tint[] faceVertexIndices = [");
  text.list(faces.length, (i) => String(faces[i]));
  text.add("]\n\t\t\t\t\tpoint3f[] points = [");
  text.list(count, (i) => three(points, i, STEP));
  text.add("]\n\t\t\t\t\tnormal3f[] normals = [");
  text.list(count, (i) => `(${short(normals[3 * i], 3)}, ${short(normals[3 * i + 1], 3)}, ${short(normals[3 * i + 2], 3)})`);
  text.add('] (\n\t\t\t\t\t\tinterpolation = "vertex"\n\t\t\t\t\t)\n');
  if (part.painted) {
    text.add("\t\t\t\t\ttexCoord2f[] primvars:st = [");
    text.list(count, (i) => `(${short(st[2 * i], 3)}, ${short(st[2 * i + 1], 3)})`);
    text.add('] (\n\t\t\t\t\t\tinterpolation = "vertex"\n\t\t\t\t\t)\n');
  }
  text.add("\t\t\t\t}\n");
}

function materialText(part: Part, id: number) {
  const here = `/Root/Materials/Material_${id}`;
  const picture = part.painted
    ? `
			def Shader "Place"
			{
				uniform token info:id = "UsdPrimvarReader_float2"
				string inputs:varname = "st"
				float2 outputs:result
			}

			def Shader "Picture"
			{
				uniform token info:id = "UsdUVTexture"
				asset inputs:file = @textures/skin_${id}.png@
				token inputs:sourceColorSpace = "sRGB"
				float2 inputs:st.connect = <${here}/Place.outputs:result>
				token inputs:wrapS = "clamp"
				token inputs:wrapT = "clamp"
				float3 outputs:rgb
			}
`
    : "";
  return `
		def Material "Material_${id}"
		{
			token outputs:surface.connect = <${here}/Surface.outputs:surface>

			def Shader "Surface"
			{
				uniform token info:id = "UsdPreviewSurface"
				color3f inputs:diffuseColor${part.painted ? `.connect = <${here}/Picture.outputs:rgb>` : ` = ${rgb(part.color)}`}
				color3f inputs:emissiveColor = ${rgb(part.emissive)}
				float inputs:roughness = ${short(part.roughness, 2)}
				float inputs:metallic = 0
				float inputs:clearcoat = ${short(part.clearcoat, 2)}
				float inputs:opacity = ${short(part.opacity, 2)}
				token outputs:surface
			}
${picture}		}
`;
}

/**
 * The file. `yaw`: heading, in the body, of the side that will look at whoever puts it down (radians about its axis);
 * `scale`: 1 for life size.
 */
export async function quickLookFile(still: StillCopy, yaw: number, scale: number): Promise<Blob> {
  // the foot of the axis of the trunk becomes the origin, in mm
  const place = new THREE.Matrix4().makeRotationY(-yaw).multiply(new THREE.Matrix4().makeTranslation(-TRUNK_AXIS.x, 0, -TRUNK_AXIS.z)).multiply(new THREE.Matrix4().makeScale(1 / mm, 1 / mm, 1 / mm));
  const parts = new Map<string, Part>();
  const capped = new Set(still.section?.loops.filter((loop) => filledTissues.has(loop.tissue)).map((loop) => loop.meshName));
  still.root.children.forEach((copy) => addMesh(parts, copy as THREE.Mesh, still, place, capped));
  if (still.section && still.facing) addCaps(parts, still.section, still.facing, place);
  // it stands on what is lowest
  let floor = Infinity;
  parts.forEach(({ points }) => {
    for (let i = 1; i < points.length; i += 3) floor = Math.min(floor, points[i]);
  });
  if (!Number.isFinite(floor)) throw new Error("nothing to show");
  parts.forEach(({ points }) => {
    for (let i = 1; i < points.length; i += 3) points[i] -= floor;
  });

  const unit = short(STEP * 1e-3 * scale, 9);
  const text = new Text();
  text.add(`#usda 1.0
(
	customLayerData = {
		string creator = "Anatomia"
	}
	defaultPrim = "Root"
	metersPerUnit = 1
	upAxis = "Y"
)

def Xform "Root"
{
	def Scope "Scenes" (
		kind = "sceneLibrary"
	)
	{
		def Xform "Scene" (
			customData = {
				bool preliminary_collidesWithEnvironment = 0
				string sceneName = "Scene"
			}
			sceneName = "Scene"
		)
		{
			token preliminary:anchoring:type = "plane"
			token preliminary:planeAnchoring:alignment = "horizontal"

			def Xform "Model"
			{
				matrix4d xformOp:transform = ( (${unit}, 0, 0, 0), (0, ${unit}, 0, 0), (0, 0, ${unit}, 0), (0, 0, 0, 1) )
				uniform token[] xformOpOrder = ["xformOp:transform"]
`);
  const all = [...parts.values()].filter((part) => part.faces.length);
  all.forEach((part, id) => writeMesh(text, part, id));
  text.add('\t\t\t}\n\t\t}\n\t}\n\n\tdef Scope "Materials"\n\t{');
  all.forEach((part, id) => text.add(materialText(part, id)));
  text.add("\t}\n}\n");

  const files: Record<string, Uint8Array> = { "model.usda": text.bytes() };
  for (const [id, part] of all.entries()) if (part.painted) files[`textures/skin_${id}.png`] = await paint(part.color);
  // in a USDZ every file starts at a multiple of 64 bytes: what is missing goes into the extra field of its header
  let at = 0;
  const aligned = Object.entries(files).map(([name, bytes]) => {
    const start = at + 30 + name.length + 4;
    const missing = (64 - (start % 64)) % 64;
    at = start + missing + bytes.length;
    return [name, [bytes, { extra: { 0x1986: new Uint8Array(missing) } }]] as const;
  });
  return new Blob([zipSync(Object.fromEntries(aligned) as unknown as Parameters<typeof zipSync>[0], { level: 0 })], { type: "model/vnd.usdz+zip" });
}
