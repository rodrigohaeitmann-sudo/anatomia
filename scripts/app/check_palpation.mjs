#!/usr/bin/env node
/**
 * Checks what the tools that work on the skin measure (docs/plano-revisao-modelos.md, 4.1 and 4.2):
 *
 *   npm run check:palpation
 *
 * 1. The shortest way over a surface against surfaces whose answer is known: a sphere, a cylinder, a folded sheet.
 * 2. The skin of the model put together from its parts (trunk and arms; with an operated area, its patch): no gap is left
 *    along the seams, a way is as long there as back, never shorter than the straight line, and the same over the patch
 *    as over the whole skin.
 * 3. A finger on the skin over each palpable landmark finds its bone, at the depth its card gives, and names it. Down
 *    the chest wall the ribs and the spaces come in their order.
 *
 * Needs the meshes of the model decoded (assets/build/model-meshes: node scripts/hybrid/decode_model.mjs).
 */
import { readFileSync } from "node:fs";
import { register } from "node:module";
import { fileURLToPath } from "node:url";

register("./ts-hook.mjs", import.meta.url);
const { SurfaceMesh } = await import("@/lib/surfaceMesh");
const { joinSkin } = await import("@/lib/skinSurface");
const { feltCategories, levelAt, palpate, sternalLineMm } = await import("@/lib/palpation");
const { boneName } = await import("@/data/boneNames");
const { layerLandmarks } = await import("@/lib/anatomyLayers");
const { landmarkMeasure } = await import("@/lib/landmarkCards");
const { hybridTorsoModel, modelLandmarks, modelStructures } = await import("@/lib/modelConfig");

const MM = modelLandmarks.unitsPerMm;
const meshes = fileURLToPath(new URL("../../assets/build/model-meshes/", import.meta.url));
const failures = [];
const rows = [];
/** `value` has to be in [lo, hi] */
function row(what, value, lo, hi, unit = "mm", digits = 2) {
  const ok = value >= lo && value <= hi;
  rows.push(`[${ok ? "ok  " : "FORA"}] ${what.padEnd(74)} ${value.toFixed(digits)} ${unit} (${lo} a ${hi})`);
  if (!ok) failures.push(what);
}
const apart = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const quantile = (values, q) => [...values].sort((a, b) => a - b)[Math.min(values.length - 1, Math.floor(values.length * q))];
let seed = 7;
const random = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;

// ---- 1. known surfaces -----------------------------------------------------------------------------------------------
/** a sheet of n x m cells, bent by `place` */
function sheet(n, m, place) {
  const positions = [];
  const index = [];
  for (let j = 0; j <= m; j++) for (let i = 0; i <= n; i++) positions.push(...place(i / n, j / m));
  for (let j = 0; j < m; j++)
    for (let i = 0; i < n; i++) {
      const a = j * (n + 1) + i;
      // (the diagonals turn round, or every way along them would come out right)
      if ((i + j) % 2) index.push(a, a + 1, a + n + 2, a, a + n + 2, a + n + 1);
      else index.push(a, a + 1, a + n + 1, a + 1, a + n + 2, a + n + 1);
    }
  return new SurfaceMesh(new Float32Array(positions), new Uint32Array(index));
}
{
  const R = 100;
  const ball = sheet(120, 60, (u, v) => {
    const [a, b] = [(u * 1.6 - 0.8) * Math.PI, (v * 0.8 - 0.4) * Math.PI];
    return [R * Math.cos(b) * Math.sin(a), R * Math.sin(b), R * Math.cos(b) * Math.cos(a)];
  });
  const off = [];
  for (let k = 0; k < 40; k++) {
    const on = () => {
      const [a, b] = [(random() * 1.2 - 0.6) * Math.PI, (random() * 0.6 - 0.3) * Math.PI];
      return [R * Math.cos(b) * Math.sin(a), R * Math.sin(b), R * Math.cos(b) * Math.cos(a)];
    };
    const [p, q] = [on(), on()];
    const angle = Math.acos(Math.min(1, (p[0] * q[0] + p[1] * q[1] + p[2] * q[2]) / R ** 2));
    // (past these angles the shortest way leaves the piece of the ball that is there)
    if (angle < 0.15 || angle > 1.6) continue;
    const way = ball.path(ball.closest(p), ball.closest(q));
    off.push((100 * Math.abs(way.length - R * angle)) / (R * angle));
  }
  row("Esfera de 100 mm: erro do caminho mais curto, p95", quantile(off, 0.95), 0, 1.2, "%");
  // a cylinder unrolls into a plane: the way is a straight line there
  const tube = sheet(90, 60, (u, v) => [80 * Math.sin((u - 0.5) * 4), 240 * (v - 0.5), 80 * Math.cos((u - 0.5) * 4)]);
  const tubeOff = [];
  for (let k = 0; k < 40; k++) {
    const flat = [0, 1].map(() => [(random() - 0.5) * 3.4, (random() - 0.5) * 200]);
    const [p, q] = flat.map(([a, y]) => [80 * Math.sin(a), y, 80 * Math.cos(a)]);
    const truth = Math.hypot(80 * (flat[0][0] - flat[1][0]), flat[0][1] - flat[1][1]);
    if (truth < 15) continue;
    tubeOff.push((100 * Math.abs(tube.path(tube.closest(p), tube.closest(q)).length - truth)) / truth);
  }
  row("Cilindro de 80 mm: erro do caminho mais curto, p95", quantile(tubeOff, 0.95), 0, 0.6, "%");
  // a sheet folded at a right angle: over the edge, not through the air
  const fold = sheet(40, 40, (u, v) => (u < 0.5 ? [0, 100 * v, 100 * (0.5 - u)] : [100 * (u - 0.5), 100 * v, 0]));
  const way = fold.path(fold.closest([0, 20, 40]), fold.closest([30, 80, 0]));
  row("Folha dobrada em ângulo reto: erro", Math.abs(way.length - Math.hypot(70, 60)), 0, 0.05);
}

// ---- 2. the skin of the model ----------------------------------------------------------------------------------------
const load = (name) => {
  const read = (path) => {
    const file = readFileSync(path);
    return file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
  };
  return { positions: new Float32Array(read(`${meshes}${name}.pos.bin`)).map((x) => x / MM), index: new Uint32Array(read(`${meshes}${name}.idx.bin`)) };
};
const parts = ["hra_VH_F_skin", "hra_arm-left", "hra_arm-right"].map(load);
const skin = joinSkin(parts);
const { surface } = skin;
{
  row("Pele do modelo: costura entre tronco e braços", skin.sewnMm, 300, 1200, "mm", 0);
  const nipple = modelLandmarks.nipple.map((x) => x / MM);
  const spot = (p) => surface.closest(p);
  const wrist = spot([nipple[0] - 230, nipple[1] - 260, nipple[2] - 120]);
  const over = surface.path(spot(nipple), wrist);
  row("Do mamilo ao antebraço: caminho pela pele / linha reta", over ? over.length / apart(nipple, wrist.point) : 0, 1, 2.2, "vezes");
  const both = [];
  const shorter = [];
  for (let k = 0; k < 16; k++) {
    const [a, b] = [0, 1].map(() => spot([sternalLineMm + (random() - 0.5) * 300, (random() - 0.6) * 300, random() > 0.35 ? 180 : -180]));
    const there = surface.path(a, b);
    const back = surface.path(b, a);
    if (!there || !back) {
      failures.push("caminho que não se fecha na pele do tronco");
      continue;
    }
    both.push((100 * Math.abs(there.length - back.length)) / there.length);
    shorter.push(there.length - apart(a.point, b.point));
  }
  row("Ida e volta pela pele: maior diferença", Math.max(...both), 0, 1, "%");
  row("Caminho pela pele menos a linha reta: menor", Math.min(...shorter), -0.01, 1000);

  // an operated area: a round opening in the trunk and a patch with other vertices that overlaps it by 1.5 mm
  const trunk = parts[0];
  // (on the abdomen, where the skin crosses the ball that cuts it out at a right angle: elsewhere the overlap would be wider)
  const centre = spot([sternalLineMm - 10, -190, 400]).point;
  const R = 60;
  const inside = Float32Array.from({ length: trunk.positions.length / 3 }, (_, i) => R - Math.hypot(trunk.positions[3 * i] - centre[0], trunk.positions[3 * i + 1] - centre[1], trunk.positions[3 * i + 2] - centre[2]));
  const patch = joinSkin([{ ...trunk, window: inside.map((x) => -(x + 1.5)) }]).surface;
  const finer = (() => {
    const positions = [...patch.positions];
    const index = [];
    const middles = new Map();
    const middle = (a, b) => {
      const key = a < b ? `${a},${b}` : `${b},${a}`;
      let v = middles.get(key);
      if (v === undefined) {
        v = positions.length / 3;
        for (let c = 0; c < 3; c++) positions.push((positions[3 * a + c] + positions[3 * b + c]) / 2);
        middles.set(key, v);
      }
      return v;
    };
    for (let f = 0; f < patch.index.length; f += 3) {
      const [a, b, c] = patch.index.subarray(f, f + 3);
      const [x, y, z] = [middle(a, b), middle(b, c), middle(c, a)];
      index.push(a, x, z, x, b, y, z, y, c, x, y, z);
    }
    return { positions: new Float32Array(positions), index: new Uint32Array(index) };
  })();
  const operated = joinSkin([{ ...trunk, window: inside }, finer, parts[1], parts[2]]);
  row("Área operada: comprimento aberto a mais", operated.openMm - skin.openMm, -5, 5, "mm", 1);
  const off = [];
  for (let k = 0; k < 24; k++) {
    const a = spot([centre[0] + (random() * 2 - 1) * 50, centre[1] + (random() * 2 - 1) * 50, centre[2]]).point;
    const b = spot([centre[0] + (random() * 2 - 1) * 150, centre[1] + (random() * 2 - 1) * 150, centre[2]]).point;
    const whole = surface.path(surface.closest(a), surface.closest(b));
    const seamed = operated.surface.path(operated.surface.closest(a), operated.surface.closest(b));
    if (!whole || !seamed) {
      failures.push("caminho cortado pela costura da área operada");
      continue;
    }
    off.push(Math.abs(whole.length - seamed.length));
  }
  row("Caminhos através da costura contra a pele inteira: p95", quantile(off, 0.95), 0, 1.5);
}

// ---- 3. the finger ---------------------------------------------------------------------------------------------------
{
  const labels = new Map(modelStructures.map((item) => [item.id, item]));
  const solids = hybridTorsoModel.meshes
    .filter((mesh) => mesh.tissue !== "skin" && mesh.tissue !== "closure" && !labels.get(mesh.structure)?.schematic)
    .map((mesh) => {
      const { positions, index } = load(mesh.name);
      const lo = [Infinity, Infinity, Infinity];
      const hi = [-Infinity, -Infinity, -Infinity];
      for (let i = 0; i < positions.length; i++) {
        lo[i % 3] = Math.min(lo[i % 3], positions[i]);
        hi[i % 3] = Math.max(hi[i % 3], positions[i]);
      }
      const bone = mesh.tissue === "bone" || mesh.tissue === "cartilage" ? boneName(mesh.sourceName) : undefined;
      if (bone === null) failures.push(`osso sem nome em português: ${mesh.sourceName}`);
      const solid = { structure: mesh.structure, label: labels.get(mesh.structure)?.label ?? mesh.sourceName, tissue: mesh.tissue, bone, positions, index };
      return { lo, hi, bone: Boolean(bone), get: () => solid };
    });
  const inMm = (item) => ({ id: item.id, name: item.name, palpable: item.palpable, point: item.point.map((x) => x / MM) });
  const landmarks = layerLandmarks.filter((item) => feltCategories.has(item.category)).map(inMm);
  const touch = (at, way) => {
    const spot = way ? surface.raycast(at, way) : surface.closest(at);
    const out = surface.normal(spot, 14);
    return palpate({ at: spot.point, way: out.map((x) => -x), solids, landmarks });
  };
  const started = performance.now();
  const palpable = layerLandmarks.filter((item) => item.palpable).map(inMm);
  const wrong = [];
  const depths = [];
  for (const item of palpable) {
    const found = touch(item.point);
    const card = landmarkMeasure(item.id);
    depths.push(Math.abs((found.under?.depthMm ?? 99) - card.depthMm));
    // its bone: the landmark lies on the bone the finger meets
    const apartMm = found.under ? apart(found.under.point, item.point) : 99;
    const number = item.id.match(/^costela\.(\d+)$/)?.[1];
    // (a rib is named by itself, not as a landmark)
    if (!number && found.landmark?.id !== item.id && !(found.landmark && found.landmark.offMm < 10)) wrong.push(`${item.id}: o mais próximo seria ${found.landmark?.id ?? "nenhum"}`);
    if (apartMm > 14 && !(number && found.under?.label.startsWith(`${number}ª`))) wrong.push(`${item.id}: osso sob o dedo a ${apartMm.toFixed(0)} mm do marco (${found.under?.label})`);
    const total = found.layers.reduce((sum, layer) => sum + layer.to - layer.from, 0);
    if (total > (found.under?.depthMm ?? 0) + 1) wrong.push(`${item.id}: camadas somam ${total.toFixed(0)} mm até um osso a ${found.under?.depthMm.toFixed(0)} mm: ${found.layers.map((layer) => `${layer.label} ${layer.from.toFixed(0)}–${layer.to.toFixed(0)}`).join(", ")}`);
    if (levelAt(item.point[1]) !== card.level) wrong.push(`${item.id}: nível ${levelAt(item.point[1])}, na ficha ${card.level}`);
  }
  rows.push(...wrong.map((text) => `       ${text}`));
  row(`Dedo sobre os ${palpable.length} marcos palpáveis: achados errados`, wrong.length, 0, 0, "", 0);
  row("Profundidade sob o dedo contra a da ficha: mediana", quantile(depths, 0.5), 0, 2.5);
  rows.push(`       ${((performance.now() - started) / palpable.length).toFixed(0)} ms por toque`);
  // all over the trunk, front and back: the layers never add up to more than the depth of the bone
  let over = 0;
  let touched = 0;
  for (let y = 140; y > -200; y -= 34)
    for (let x = -110; x < 200; x += 38)
      for (const side of [1, -1]) {
        if (!surface.raycast([x, y, 400 * side], [0, 0, -side])) continue;
        const found = touch([x, y, 400 * side], [0, 0, -side]);
        if (!found.under) continue;
        touched++;
        over = Math.max(over, found.layers.reduce((sum, layer) => sum + layer.to - layer.from, 0) - found.under.depthMm);
      }
  row(`Camadas além da profundidade do osso, em ${touched} toques no tronco: a maior`, over, -200, 1);
  // down the chest wall, 6 cm off the midline: every rib and space from the 2nd rib on, in their order
  const seen = [];
  for (let y = 120; y > -40; y -= 3) {
    const found = touch([sternalLineMm - 60, y, 400], [0, 0, -1]);
    const here = found.space ? `${found.space}º espaço` : found.under?.label.match(/(\d+)ª costela/)?.[0];
    if (here && seen[seen.length - 1] !== here) seen.push(here);
  }
  const wanted = [2, 3, 4, 5].flatMap((n) => [`${n}ª costela`, `${n}º espaço`]);
  const at = seen.indexOf(wanted[0]);
  const matches = wanted.filter((name, i) => seen[at + i] === name).length;
  rows.push(`       a 6 cm da linha média, de cima para baixo: ${seen.join(", ")}`);
  row("Costelas e espaços na ordem, do 2º ao 5º", matches, wanted.length, wanted.length, `de ${wanted.length}`, 0);
}

console.log(rows.join("\n"));
if (failures.length) {
  console.log(`FALHOU:\n  ${failures.join("\n  ")}`);
  process.exit(1);
}
console.log("ok");
