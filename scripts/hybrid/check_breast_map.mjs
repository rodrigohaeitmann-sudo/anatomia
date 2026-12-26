// Checks that the app's breast map (src/lib/breastMap.ts) reproduces the pipeline (build_breast.py):
// breast-test-vectors.json carries rest points and their deformed positions computed in Python, also those of the nipple
// and of the plate of the areola (nipple_areola.py).
// Usage: node scripts/hybrid/check_breast_map.mjs   (Node >= 22.18 runs the TypeScript module directly)
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { BreastSide, NippleAreola } from "../../src/lib/breastMap.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const model = JSON.parse(readFileSync(join(root, "src/data/breastModel.json"), "utf8"));
const vectors = JSON.parse(readFileSync(join(root, "scripts/hybrid/breast-test-vectors.json"), "utf8"));
const file = readFileSync(join(root, "public", model.bin));
const bin = file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
const toleranceMm = 0.02;
let worst = 0;
const compare = (label, rest, states, deltas) =>
  states.forEach((expected, k) => {
    let max = 0;
    expected.forEach((point, i) => {
      const error = Math.hypot(...[0, 1, 2].map((c) => rest[i][c] + deltas[k][i * 3 + c] - point[c])) / model.unitsPerMm;
      max = Math.max(max, error);
    });
    worst = Math.max(worst, max);
    console.log(`${label} ${model.states[k].id}: ${rest.length} pontos, erro máximo ${max.toFixed(4)} mm`);
  });
for (const [name, data] of Object.entries(model.sides)) {
  const side = new BreastSide(data, model, bin);
  const { rest, states } = vectors[name];
  const deltas = side.displacements(rest.flat());
  if (!deltas) throw new Error(`${name}: no point moved`);
  compare(name, rest, states, deltas);
  // the nipple and the plate of the areola, which stand on the skin instead of following the map
  const complex = new NippleAreola(data.nac, bin);
  // the ducts, which end in the nipple: near it they go with it
  const ducts = vectors[name].ducts;
  const carried = side.displacements(ducts.rest.flat());
  complex.gather(ducts.rest.flat(), carried, model.unitsPerMm);
  compare(`${name} ductos`, ducts.rest, ducts.states, carried);
  for (const [part, points] of Object.entries(vectors[name].nac)) compare(`${name} ${part}`, points.rest, points.states, complex.displacements(points.rest.flat(), part, model.unitsPerMm));
}
if (worst > toleranceMm) {
  console.error(`FALHOU: erro máximo ${worst.toFixed(4)} mm > ${toleranceMm} mm`);
  process.exit(1);
}
console.log(`ok: erro máximo ${worst.toFixed(4)} mm`);
