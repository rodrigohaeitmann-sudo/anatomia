#!/usr/bin/env node
/**
 * Checks the tool that draws on the skin (docs/plano-revisao-modelos.md, 4.3) and the skin of the operations it draws on:
 *
 *   npm run check:drawing
 *
 * 1. The comparison against lines whose distance is known.
 * 2. The lines of the body lie on the skin, and the marking of every operation is found, with the lengths of its plan.
 * 3. In the view of each marking the skin put together from the trunk and the pieces of the operation looks outwards, so
 *    that a line drawn over the marking comes out at no distance from it, and above the skin.
 * 4. With the operation finished that skin hangs together: from the notch to the new areola and to the skin under the fold.
 *
 * Needs the meshes of the model decoded (assets/build/model-meshes: node scripts/hybrid/decode_model.mjs).
 */
import { readFileSync } from "node:fs";
import { register } from "node:module";
import { fileURLToPath } from "node:url";

register("./ts-hook.mjs", import.meta.url);
const publicFile = (url) => readFileSync(fileURLToPath(new URL(`../../public/${String(url).replace(/\?.*$/, "").replace(/^\/+/, "")}`, import.meta.url)));
globalThis.fetch = async (url) => new Response(publicFile(url));

const THREE = await import("three");
const { compareDrawing, lineLength, resampled } = await import("@/lib/skinDrawing");
const { bodyReferences, drawingReferences } = await import("@/lib/drawingReferences");
const { landmarkById, skinMarkings } = await import("@/lib/anatomyLayers");
const { allPacks } = await import("@/data/packs");
const { modelLandmarks, modelMeshes } = await import("@/lib/modelConfig");
const { breastDisplacements, breastLevel, breastSkinMesh, loadBreastSides } = await import("@/lib/breastStates");
const { buildSchematicMeshes } = await import("@/lib/breastAnatomy");
const { loadSteps, stepHolesOf } = await import("@/lib/mammaplastySteps");
const { signedDistance, WINDOW_REACH } = await import("@/lib/skinWindow");
const { BodyNow } = await import("@/components/viewer/bodyNow");
const cases = await Promise.all(["", "-g3", "-g4", "-p1", "-p3"].map((end) => import(`@/data/mammaplasty${end}.json`)));

const MM = modelLandmarks.unitsPerMm;
const failures = [];
const rows = [];
/** `value` has to be in [lo, hi] */
function row(what, value, lo, hi, unit = "mm", digits = 2) {
  const ok = value >= lo && value <= hi;
  rows.push(`[${ok ? "ok  " : "FORA"}] ${what.padEnd(80)} ${value.toFixed(digits)} ${unit} (${lo} a ${hi})`);
  if (!ok) failures.push(what);
}
const must = (what, ok) => ok || failures.push(what);
const apart = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

// ---- 1. the comparison ------------------------------------------------------------------------------------------------
{
  const line = (y, from = 0, to = 400, z = 0) => Array.from({ length: 41 }, (_, i) => [from + ((to - from) * i) / 40, y, z]);
  const reference = [{ id: "a", label: "a", points: line(0) }];
  const same = compareDrawing([line(0)], reference);
  row("A mesma linha: desvio", same.meanMm, 0, 1e-6);
  row("A mesma linha: parte desenhada", 100 * same.covered, 100, 100, "%", 0);
  for (const [off, share] of [[4, 0], [7, 1], [15, 2]]) {
    const result = compareDrawing([line(off)], reference);
    row(`A ${off} mm da linha: desvio médio`, result.meanMm, off - 1e-6, off + 1e-6);
    must(`a ${off} mm, toda a linha na faixa ${share}`, result.shares[share] === 1);
    must(`a ${off} mm: ${share < 2 ? "" : "não "}conta como certa`, result.ok === share < 2);
  }
  const half = compareDrawing([line(0, 0, 200)], reference);
  row("Metade da linha: parte desenhada", 100 * half.covered, 50, 54, "%", 0);
  must("metade da linha não conta como certa", !half.ok);
  const two = compareDrawing([line(0)], [...reference, { id: "b", label: "b", points: line(80) }]);
  must("a linha que faltou é dita", two.lines[0].covered === 1 && two.lines[1].meanMm === null && two.lines[1].covered === 0);
  must("sem traço não há comparação", compareDrawing([], reference) === null && compareDrawing([line(0)], []) === null);
  const bent = [[0, 0, 0], [30, 0, 0], [30, 40, 0], [31, 40, 0]];
  const even = resampled(bent);
  row("Pontos a intervalos iguais: comprimento perdido nas quinas", lineLength(bent) - lineLength(even), 0, 1.5);
  must("os extremos do traço ficam", apart(even[0], bent[0]) + apart(even[even.length - 1], bent[3]) < 1e-9);
}

// ---- the model as the app has it in a view -----------------------------------------------------------------------------
const bin = (name) => {
  const file = readFileSync(fileURLToPath(new URL(`../../assets/build/model-meshes/${name}`, import.meta.url)));
  return file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
};
const recordByName = new Map(modelMeshes.map((item) => [item.name, item]));
const trunk = { positions: new Float32Array(bin(`${breastSkinMesh}.pos.bin`)), index: new Uint32Array(bin(`${breastSkinMesh}.idx.bin`)) };
const sides = await loadBreastSides();
const inStates = breastDisplacements(sides, ["op"], trunk.positions);
const moved = (positions, deltas, state) => (state ? positions.map((x, i) => x + deltas[state - 1][i]) : positions);
const tubes = new Map(buildSchematicMeshes(MM, 8).map((mesh) => [mesh.name, mesh]));

const openings = new Map();
/** How far every vertex of the trunk is inside the opening of an operation (HybridModel.setSkinHole). */
function openingOf(technique) {
  const outlines = stepHolesOf(technique);
  let within = openings.get(outlines);
  if (within) return within;
  within = new Float32Array(trunk.positions.length / 3).fill(-WINDOW_REACH);
  const boxes = outlines.map(({ outline }) => [0, 1].map((c) => [Math.min(...outline.map((p) => p[c])) - WINDOW_REACH, Math.max(...outline.map((p) => p[c])) + WINDOW_REACH]));
  for (let i = 0; i < within.length; i++) {
    const [chartU, v, depth] = sides.op.chart(...trunk.positions.subarray(3 * i, 3 * i + 3));
    const u = chartU < -360 ? chartU + 2 * Math.PI * 170 : chartU;
    outlines.forEach((item, k) => {
      const [[u0, u1], [v0, v1]] = boxes[k];
      if ((item.depth && depth <= -30) || u < u0 || u > u1 || v < v0 || v > v1) return;
      within[i] = Math.max(within[i], signedDistance(u, v, item.outline));
    });
  }
  openings.set(outlines, within);
  return within;
}

async function bodyOf(view) {
  const root = new THREE.Group();
  const add = (name, positions, index, extra = {}) => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    if (index) geometry.setIndex(new THREE.BufferAttribute(index, 1));
    if (extra.window) geometry.setAttribute("window", new THREE.BufferAttribute(extra.window, 1));
    const mesh = new THREE.Mesh(geometry);
    mesh.name = name;
    if (extra.tube) mesh.userData.tube = extra.tube;
    root.add(mesh);
  };
  const state = breastLevel(view.breast);
  add(breastSkinMesh, moved(trunk.positions, inStates, state), trunk.index, { window: view.surgery ? openingOf(view.surgery.technique) : null });
  if (view.surgery) for (const [name, step] of await loadSteps(view.surgery.technique)) if (view.structures.includes(recordByName.get(name).structure)) add(name, step.positions[view.surgery.frame], step.index);
  for (const [name, mesh] of tubes) {
    if (!mesh.userData.tube || recordByName.get(name)?.tissue !== "marking" || !view.structures.includes(recordByName.get(name).structure)) continue;
    const positions = mesh.geometry.attributes.position.array;
    add(name, moved(positions, state ? breastDisplacements(sides, ["op"], positions, "skin") : null, state), null, { tube: mesh.userData.tube });
  }
  return new BodyNow(root, () => true);
}

// ---- 2. what can be drawn ----------------------------------------------------------------------------------------------
{
  const body = await bodyOf({ structures: [] });
  const { surface } = body.skin();
  row("Linhas do corpo que se podem desenhar", bodyReferences.length, 7, 7, "", 0);
  let most = 0;
  let shaking = 0;
  for (const { label, line } of bodyReferences) {
    const { points, kind } = skinMarkings.find((item) => item.id === line.marking);
    must(`${label}: linha com pontos`, kind === "line" && points.length > 2);
    most = Math.max(most, ...points.map((p) => surface.closest(p.map((x) => x / MM)).distance));
    // what the line has more than the one through its points every 24 mm: they are what the user is measured against
    const own = resampled(points.map((p) => p.map((x) => x / MM)), 4);
    const plain = own.filter((_, i) => i % 6 === 0 || i === own.length - 1);
    shaking = Math.max(shaking, 100 * (lineLength(own) / lineLength(plain) - 1));
  }
  row("Linhas do corpo: maior distância à pele", most, 0, 3);
  row("Linhas do corpo: comprimento a mais por tremor", shaking, 0, 2.5, "%");
  // from each side, all over the trunk: the pen never goes through the body, as it did over the open armhole
  let through = 0;
  let met = 0;
  const middle = 41.6;
  for (let y = -250; y <= 170; y += 6) {
    // (in front of the sternum, and behind the spine, one does see the far breast and the far side of the back)
    const [front, back] = [1, -1].map((way) => surface.raycast([middle, y, way * 600], [0, 0, -way])?.point[2]);
    for (const side of [-1, 1])
      for (let z = -130; z <= 110; z += 6) {
        const at = body.seen([middle + side * 600, y, z], [-side, 0, 0]);
        if (at) met += 1;
        if (at && z < front && z > back && (at[0] - middle) * side < 0) through += 1;
      }
  }
  row("Vistas de lado: pontos da pele sob o traço", met, 3000, 6000, "", 0);
  row("Vistas de lado: pontos do outro lado do corpo", through, 0, 0, "", 0);
}

// ---- 3 and 4. the markings and the skin of the operations --------------------------------------------------------------
const planned = new Map(cases.flatMap(({ default: item }) => Object.entries(item.techniques).map(([key, technique]) => [`mamo-marking-${key}`, technique.measurements.linesMm])));
const packs = allPacks.map(({ pack }) => pack);
const marked = packs.map((pack) => ({ pack, reference: drawingReferences(pack).find((item) => item.marking) })).filter((item) => item.reference);
row("Cirurgias com marcação para desenhar", marked.length, 23, 60, "", 0);
const worst = { length: 0, skin: 0, off: 0 };
const heights = [];
for (const { pack, reference } of marked) {
  const { marking, id } = reference;
  const body = await bodyOf(pack.views[marking.view]);
  const lines = marking.meshes.flatMap(({ name, label }) => body.tubeLines(name).map((points) => ({ id: name, label, points })));
  must(`${pack.id}: linhas da marcação`, lines.length >= marking.meshes.length);
  for (const { name } of marking.meshes) {
    const told = planned.get(id)?.[recordByName.get(name).sourceName.split(": ")[1]];
    if (!told) continue;
    // what the plan tells is a tape of 5 mm steps along the same line (Pen, scripts/hybrid/build_mammaplasty.py)
    const length = lines.filter((item) => item.id === name).reduce((sum, { points }) => sum + lineLength(points), 0);
    worst.length = Math.max(worst.length, (100 * Math.abs(length - told)) / told);
  }
  const { surface } = body.skin();
  const strokes = lines.map(({ points }) => resampled(points).map((point) => surface.closest(point, 8)).filter(Boolean));
  worst.skin = Math.max(worst.skin, ...strokes.flat().map((spot) => spot.distance));
  // as the pen does: spots of the tissue, and from them the points again
  const kept = strokes.map((stroke) => stroke.map((spot) => body.pointOf(body.anchorOf(spot))));
  const result = compareDrawing(kept, lines);
  worst.off = Math.max(worst.off, result.meanMm);
  must(`${pack.id}: marcação desenhada por cima dela mesma`, result.ok && result.covered > 0.99);
  // the tubes stand over the skin: with it turned inside out they would be under it, and the drawn line would sink
  const above = strokes.flatMap((stroke, s) => stroke.map((spot, i) => {
    const out = surface.normal(spot, 2);
    const raised = body.raised([kept[s][i]])[0];
    return (raised[0] - spot.point[0]) * out[0] + (raised[1] - spot.point[1]) * out[1] + (raised[2] - spot.point[2]) * out[2];
  }));
  const tube = lines.flatMap(({ points }) => resampled(points)).map((point) => {
    const spot = surface.closest(point, 8);
    const out = spot && surface.normal(spot, 2);
    return out ? (point[0] - spot.point[0]) * out[0] + (point[1] - spot.point[1]) * out[1] + (point[2] - spot.point[2]) * out[2] : 0;
  });
  must(`${pack.id}: a pele da marcação olha para fora`, tube.filter((x) => x > 0).length > 0.9 * tube.length);
  heights.push(...above);
}
row("Marcações: maior diferença de comprimento para o plano", worst.length, 0, 5, "%", 1);
row("Marcações: maior distância do eixo da linha à pele", worst.skin, 0, 2);
row("Marcações desenhadas por cima delas mesmas: maior desvio médio", worst.off, 0, 1.5);
// (in the crease under the breast the two sides of the skin are nearer than that)
row("Traço levantado: pontos a menos de 0,5 mm da pele", (100 * heights.filter((x) => x < 0.5).length) / heights.length, 0, 1, "%", 2);

const ways = { notch: 0, open: 0 };
// (triangles without area, where the skin is gathered, folded the way back over itself: shorter than what was drawn)
let mislaid = 0;
const operated = packs.filter((pack) => pack.views.some((view) => view.surgery));
for (const pack of operated) {
  const view = pack.views.filter((item) => item.surgery).at(-1);
  const body = await bodyOf(view);
  const { surface } = body.skin();
  const notch = surface.closest(landmarkById.get("esterno.incisura-jugular").point.map((x) => x / MM), 40);
  const areola = [...(await loadSteps(view.surgery.technique))].find(([name]) => /_step_areola$/.test(name) && view.structures.includes(recordByName.get(name).structure));
  const goals = [["a pele abaixo do sulco", modelLandmarks.nipple.map((x, c) => x / MM - (c === 1 ? 140 : 0))]];
  if (areola) {
    // (a point of its own surface: the old skin lies close under it)
    const p = areola[1].positions[view.surgery.frame].map((x) => x / MM);
    const middle = [0, 1, 2].map((c) => p.filter((_, i) => i % 3 === c).reduce((a, b) => a + b, 0) / (p.length / 3));
    const points = Array.from({ length: p.length / 3 }, (_, i) => [...p.subarray(3 * i, 3 * i + 3)]);
    goals.push(["a nova aréola", points.reduce((best, q) => (apart(q, middle) < apart(best, middle) ? q : best))]);
  }
  for (const [name, at] of goals) {
    const end = surface.closest(at, 60);
    const way = end && surface.path(notch, end);
    must(`${pack.id}, ${view.id}: caminho pela pele da fúrcula até ${name}`, way);
    if (way) mislaid = Math.max(mislaid, Math.abs(way.length - way.points.slice(1).reduce((sum, q, i) => sum + apart(q, way.points[i]), 0)));
    if (way) must(`${pack.id}, ${view.id}: o caminho até ${name} não é mais curto que a linha reta`, way.length > apart(notch.point, end.point) - 0.01);
    ways.notch += way ? 1 : 0;
  }
}
row("Caminhos pela pele operada: diferença entre a medida e a linha desenhada", mislaid, 0, 0.05);
rows.push(`       caminhos conferidos na pele operada: ${ways.notch}, em ${operated.length} sequências`);

console.log(rows.join("\n"));
if (failures.length) {
  console.log(`FALHOU:\n  ${failures.join("\n  ")}`);
  process.exit(1);
}
console.log("ok");
