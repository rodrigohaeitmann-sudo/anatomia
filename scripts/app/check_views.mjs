#!/usr/bin/env node
/**
 * Checks the content of every view of the app against the model (docs/plano-revisao-modelos.md, 1.4 and phase 3):
 *
 *   npm run check:views
 *
 * A view is a list of names: structures, landmarks, steps, poses. A name with a typo or left behind by a change of the
 * model gives no error in the app, only a label that never shows or points to something else. Here each of them has to
 * exist, what a view emphasises, tints or labels has to be among the structures it shows, and no list says a thing twice.
 * Every view names something on the picture.
 * The pill of every label says a whole name, on the computer and on the phone (src/lib/pillText.ts), and the titles of the
 * packs and of the views fit in the viewer on a phone (src/lib/textWidth.ts). The labels are laid out on phones of three
 * sizes with their points here and there (src/lib/pinLayout.ts): no name over another, under a button or over what is
 * written on the picture, on a usual phone hardly any reduced to its number, and the name of a line never over that line.
 * With the meshes of the model decoded (assets/build/model-meshes), labels are also placed: one that lands far from
 * where it was meant to is reported, and so is the name of a face of a cut that the plane does not open there. The cards are checked too: every structure of the anatomy has its name in English
 * (and in Latin, where the Terminologia Anatomica has one), its source and licence; every landmark a whole card.
 * And no view draws more triangles, nor makes anybody download more, than the budget of each kind of device. Every
 * picture of the library exists and belongs to a view (scripts/app/covers.mjs makes them). The address of every view opens
 * that view, and one that is cut, old or mistyped still opens something.
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { register } from "node:module";
import { fileURLToPath } from "node:url";

register("./ts-hook.mjs", import.meta.url);
const THREE = await import("three");
const { axisComponent, computeSection, sectionPlane } = await import("@/lib/sectioning");
const { cutFaceOf } = await import("@/lib/sectionPlaces");
const { allPacks, packFolders, packGroups, shortName } = await import("@/data/packs");
const { hybridTorsoModel, modelMeshes, modelStructures, modelLandmarks } = await import("@/lib/modelConfig");
const { cutPoint, resolvePoint } = await import("@/components/viewer/shared");
const { surgicalSpaces, manipulations } = await import("@/data/surgicalSpaces");
const { armPoseById } = await import("@/lib/armPoses");
const { breastDisplacements, breastMeshSides, breastSkinMesh, breastStateById, breastStates, loadBreastSides, nacDisplacements, nacMeshes } = await import("@/lib/breastStates");
const { isReconstruction, loadSteps, stepCaseOf, stepFramesOf, stepMeshTechnique, stepPoints, stepTriangles } = await import("@/lib/mammaplastySteps");
const { ARM_SKIN, showsArms, TRUNK_SKIN } = await import("@/lib/skinParts");
const { hiddenInSteps } = await import("@/lib/surgeryVisibility");
const { StepTrack } = await import("@/lib/stepPlayer");
const { captionOf, comparisonsOf } = await import("@/lib/comparisons");
const { planPoints } = await import("@/data/mammaplasty");
const { planFiles } = await import("@/data/planCases");
const { structureNames } = await import("@/data/nomenclature");
const { layerLandmarks } = await import("@/lib/anatomyLayers");
const { landmarkDetail, landmarkFacts, landmarkMeasure, landmarkReference } = await import("@/lib/landmarkCards");
const { modelSources, sourceOf } = await import("@/lib/modelSources");
const { coverFiles, coverView } = await import("@/lib/catalog");
const { MAX_COMPACT_TEXT, MAX_TEXT, pillText, pillTextWidth } = await import("@/lib/pillText");
const { placePins } = await import("@/lib/pinLayout");
const { viewAnnotations } = await import("@/lib/annotations");
const { linesOf, PACK_ROOM, PACK_ROOM_390, PACK_SIZES, textWidth, VIEW_ROOM, VIEW_SIZES } = await import("@/lib/textWidth");
const { formatRoute, parseHash } = await import("@/components/app/router");

/** a label may land this far from the point it names, between its place in the text and the nearest vertex of its structure */
const FAR_MM = 90;
/** the name of a face of a cut stands this near to where it was meant to, along the plane, and this far from the other names */
const FACE_MM = 15;
const APART_MM = 2;
/** it is written for the plane of the view, on it (with ptosis, for the breast as scanned: the shape carries it a little off) */
const OFF_PLANE_MM = 2;
const OFF_PLANE_MOVED_MM = 15;

/** a label on a piece of an operation is given at one of its vertices (mm), where the first frame has it: the app follows it from there */
const OFF_PIECE_MM = 4;
/** the lines of a marking are drawn this thick (mm, radius) */
const MARK_RADIUS_MM = 0.75;

/** width of regular text against that of semibold, which is measured */
const REGULAR = 0.95;

/** what a view may draw (triangles) and the model file weigh (bytes), by its two levels of detail */
const BUDGET = {
  computador: { file: "torso-female-hybrid.glb", triangles: 1.4e6, bytes: 10.5e6 },
  celular: { file: "torso-female-hybrid-mobile.glb", triangles: 0.42e6, bytes: 3.6e6 },
};

const structures = new Map(modelStructures.map((structure) => [structure.id, structure]));
const meshNames = new Map(modelMeshes.map((mesh) => [mesh.name, mesh.structure]));
const spaces = new Map(surgicalSpaces.map((space) => [space.id, space]));
const moves = new Set(manipulations.map((item) => item.id));
const axes = new Set(["transverse", "sagittal", "coronal"]);
const orientations = new Set(["anterior", "anterolateral", "frontal", "inferior", "lateral", "profile", "axillary", "posterior", "posterolateral"]);

const problems = [];
let where = "";
const say = (text) => problems.push(`${where}: ${text}`);
const repeated = (items) => [...new Set(items.filter((item, i) => items.indexOf(item) !== i))];
const once = (what, items) => repeated(items).forEach((item) => say(`${what} repetido: ${item}`));

// ---- decoded meshes, when there are any -----------------------------------------------------------------------------
const meshes = fileURLToPath(new URL("../../assets/build/model-meshes/", import.meta.url));
const mm = modelLandmarks.unitsPerMm;
const vertices = new Map();
const pointsOf = (id) => {
  if (!vertices.has(id)) {
    const lists = modelMeshes
      .filter((mesh) => mesh.structure === id && existsSync(`${meshes}${mesh.name}.pos.bin`))
      .map((mesh) => {
        const bytes = readFileSync(`${meshes}${mesh.name}.pos.bin`);
        return new Float32Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 4);
      });
    vertices.set(id, lists);
  }
  return vertices.get(id);
};
/** distance (mm) from a point to the nearest vertex of a structure; null without its mesh */
const distanceTo = (id, point) => {
  let best = Infinity;
  for (const list of pointsOf(id)) {
    for (let i = 0; i < list.length; i += 3) best = Math.min(best, (list[i] - point[0]) ** 2 + (list[i + 1] - point[1]) ** 2 + (list[i + 2] - point[2]) ** 2);
  }
  return best < Infinity ? Math.sqrt(best) / mm : null;
};
const placed = new Map();
const publicFile = (url) => readFileSync(fileURLToPath(new URL(`../../public/${String(url).replace(/\?.*$/, "").replace(/^\/+/, "")}`, import.meta.url)));
globalThis.fetch = async (url) => new Response(publicFile(url));
const sides = existsSync(meshes) ? await loadBreastSides() : null;
const solids = new Map();
/** a mesh in the shape of the breast of the view (null = as scanned); `rest` keeps where its vertices come from */
const solidOf = ({ name }, breast = null) => {
  const key = `${name}|${breast}`;
  if (!solids.has(key)) {
    const [positions, index] = ["pos", "idx"].map((part) => new Uint8Array(readFileSync(`${meshes}${name}.${part}.bin`)).buffer);
    const rest = new Float32Array(positions);
    const moved = breast && (nacMeshes.has(name) ? nacDisplacements(name, rest) : breastDisplacements(sides, breastMeshSides.get(name) ?? [], rest, name === breastSkinMesh ? "skin" : "depth"));
    const shift = moved && moved[breastStates.findIndex((state) => state.id === breast)];
    const now = shift ? rest.map((value, i) => value + shift[i]) : rest;
    const geometry = new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(now, 3)).setIndex(new THREE.BufferAttribute(new Uint32Array(index), 1));
    solids.set(key, Object.assign(new THREE.Mesh(geometry), { rest }));
  }
  return solids.get(key);
};
const nearestVertex = ({ rest }, { x, y, z }) => {
  let [best, at] = [Infinity, 0];
  for (let i = 0; i < rest.length; i += 3) {
    const far = (rest[i] - x) ** 2 + (rest[i + 1] - y) ** 2 + (rest[i + 2] - z) ** 2;
    if (far < best) [best, at] = [far, i];
  }
  return [best, at];
};
/** how far the shape of the breast took a vertex of a mesh */
const shiftOf = ({ rest, geometry }, i) => {
  const now = geometry.getAttribute("position").array;
  return new THREE.Vector3(now[i] - rest[i], now[i + 1] - rest[i + 1], now[i + 2] - rest[i + 2]);
};
/** pieces of the operations at their first frame, by structure */
const pieces = new Map();
for (const technique of new Set(stepMeshTechnique.values())) {
  const steps = await loadSteps(technique);
  for (const { name, structure } of modelMeshes.filter((mesh) => stepMeshTechnique.get(mesh.name) === technique)) pieces.set(structure, [...(pieces.get(structure) ?? []), { rest: steps.get(name).positions[0] }]);
}
let stepLabels = 0;
let lineLabels = 0;
let faces = 0;
/** The lines and marks of a marking (their middle, at rest) by their distance to a place: the app gives the label to the nearest. */
const nearestMarks = (structure, place) =>
  planFiles
    .filter((plan) => plan.structures[structure])
    .flatMap(({ structures: own, geometry }) => own[structure].meshNames.map((mesh) => ({ mesh, mm: nearestVertex({ rest: geometry[mesh].points }, { x: place[0], y: place[1], z: place[2] })[0] ** 0.5 / mm })))
    .sort((a, b) => a.mm - b.mm);
/**
 * The names of a view with a cut, in the shape of the breast it shows: those of the faces, each on its structure, near the
 * place it was written for; and of the others none that the cut took away with all of its mesh.
 */
function checkFaces(view) {
  const { axis, offsetMm = 0, flip = false } = view.cut;
  const plane = sectionPlane(axis, cutPoint(view)[axisComponent(axis)] + offsetMm * mm, flip);
  const [names, others] = [true, false].map((onCut) => (view.labels ?? []).filter((label) => Boolean(label.onCut) === onCut));
  const named = new Set((view.labels ?? []).map((label) => label.structure));
  const targets = modelMeshes.filter((mesh) => named.has(mesh.structure) && existsSync(`${meshes}${mesh.name}.pos.bin`)).map((mesh) => ({ mesh: solidOf(mesh, view.breast), structure: mesh.structure, tissue: mesh.tissue, meshName: mesh.name, toModel: new THREE.Matrix4() }));
  const face = cutFaceOf(computeSection(targets, axis, plane), plane.normal);
  const placeOf = ({ near, nearOffsetMm = [0, 0, 0] }) => new THREE.Vector3(...resolvePoint(near).map((value, i) => value + nearOffsetMm[i] * mm));
  /** the mesh nearest to a place at rest, of a structure or of any, and its vertex */
  const nearest = (place, structure) =>
    targets.filter((item) => !structure || item.structure === structure).map(({ mesh, meshName }) => ({ mesh, meshName, at: nearestVertex(mesh, place) })).sort((a, b) => a.at[0] - b.at[0])[0];
  for (const label of others) {
    const own = nearest(placeOf(label), label.structure);
    if (!own) continue;
    const point = new THREE.Vector3(...own.mesh.rest.slice(own.at[1], own.at[1] + 3)).add(shiftOf(own.mesh, own.at[1]));
    if (plane.distanceToPoint(point) < 0 && !face(label.structure, point.toArray(), 1, { mesh: own.meshName }).length) say(`rótulo "${label.text}": o corte tira ${label.structure} da vista`);
  }
  const spots = [];
  for (const label of names) {
    const { structure, text, part } = label;
    faces += 1;
    const wanted = placeOf(label);
    // the name of a bone or of a vessel goes with the mesh nearest to it, as in the app (Snapper.owner)
    const mesh = part && nearest(wanted, structure)?.meshName;
    // the place goes where the nearest part of the model went (Snapper.follow)
    const carrier = view.breast && nearest(wanted);
    if (carrier) wanted.add(shiftOf(carrier.mesh, carrier.at[1]));
    const height = Math.abs(plane.distanceToPoint(wanted)) / mm;
    if (height > (view.breast ? OFF_PLANE_MOVED_MM : OFF_PLANE_MM)) say(`rótulo "${text}": escrito a ${Math.round(height)} mm do plano do corte`);
    const [found] = face(structure, wanted.toArray(), 1, { mesh });
    if (!found) {
      say(`rótulo "${text}": o plano não abre ${structure}`);
      continue;
    }
    const spot = new THREE.Vector3(...found);
    const off = plane.projectPoint(wanted, new THREE.Vector3()).distanceTo(plane.projectPoint(spot, new THREE.Vector3())) / mm;
    if (off > FACE_MM) say(`rótulo "${text}": a face está a ${Math.round(off)} mm do lugar escrito`);
    spots.filter((other) => other.spot.distanceTo(spot) < APART_MM * mm).forEach((other) => say(`rótulos "${other.text}" e "${text}" no mesmo ponto do corte`));
    spots.push({ spot, text });
  }
}

// ---- packs ----------------------------------------------------------------------------------------------------------
where = "biblioteca";
once("grupo", packGroups.map((group) => group.id));
once("conjunto", allPacks.map(({ pack }) => pack.id));
for (const folder of packFolders) folder.groups.filter((id) => !packGroups.some((group) => group.id === id)).forEach((id) => say(`a pasta ${folder.id} cita o grupo ${id}, que não existe`));

let views = 0;
let labels = 0;
for (const { pack } of allPacks) {
  where = pack.id;
  once("vista", pack.views.map((view) => view.id));
  if (!pack.title || !pack.summary) say("sem título ou resumo");
  // on a phone: its name and how far the reader is at the top, one line each; the title of each view below, in two lines at most
  const { title: name, detail } = shortName(pack);
  if (textWidth(name, PACK_SIZES[1]) > PACK_ROOM || textWidth(name, PACK_SIZES[0]) > PACK_ROOM_390) say(`"${name}" não cabe no alto da tela do celular`);
  if (textWidth(`${detail ? `${detail} ·` : "Vista"} ${pack.views.length} de ${pack.views.length}`, 12) * REGULAR > PACK_ROOM) say(`"${detail}" não cabe no alto da tela do celular`);
  for (const view of pack.views) {
    views += 1;
    where = `${pack.id}/${view.id}`;
    const shown = new Set(view.structures);
    const known = (what, id) => structures.has(id) || (say(`${what}: a estrutura ${id} não existe`), false);
    const among = (what, ids) => {
      once(what, ids);
      for (const id of ids) if (known(what, id) && !shown.has(id)) say(`${what}: ${id} não está entre as estruturas da vista`);
    };
    if (!view.title || !view.description) say("sem título ou descrição");
    if (linesOf(view.title, VIEW_SIZES[1], VIEW_ROOM) > 2) say(`o título "${view.title}" não cabe em duas linhas no celular`);
    if (!orientations.has(view.orientation)) say(`orientação ${view.orientation}`);
    view.structures.forEach((id) => known("estruturas", id));
    once("estrutura", view.structures);
    among("destaque", view.focus ?? []);
    among("opaca", view.solid ?? []);
    among("translúcida", view.translucent ?? []);
    // a colour is given to a structure or to one of its meshes
    among("cor", [...new Set(Object.keys(view.tint ?? {}).map((id) => meshNames.get(id) ?? id))]);
    (view.solid ?? []).filter((id) => view.translucent?.includes(id)).forEach((id) => say(`${id} é opaca e translúcida`));
    once("relação", view.relations);
    if (!view.labels?.length && !view.zones?.length && !view.space) say("não nomeia nada na figura");
    if (view.anchor && !resolvePoint(view.anchor)) say(`câmera: o ponto ${view.anchor} não existe`);
    if (view.cut && !resolvePoint(view.cut.at)) say(`corte: o ponto ${view.cut.at} não existe`);
    if (view.cut && !axes.has(view.cut.axis)) say(`corte: eixo ${view.cut.axis}`);
    if (view.pose && !armPoseById.has(view.pose)) say(`a pose ${view.pose} não existe`);
    if (view.breast && !breastStateById.has(view.breast)) say(`a forma da mama ${view.breast} não existe`);
    if (view.space && !spaces.has(view.space)) say(`o espaço ${view.space} não existe`);
    Object.entries(view.manipulations ?? {}).forEach(([id, amount]) => {
      if (!moves.has(id)) say(`a manipulação ${id} não existe`);
      if (!(amount >= 0 && amount <= 1)) say(`manipulação ${id}: ${amount} fora de 0 a 1`);
    });

    let hidden = () => false;
    if (view.surgery) {
      const { technique, frame, replayFrom } = view.surgery;
      const frames = stepFramesOf(technique);
      if (!frames.length) say(`a técnica ${technique} não existe`);
      for (const at of [frame, replayFrom]) if (at != null && !(at >= 0 && at < frames.length)) say(`passo ${at} fora da sequência ${technique} (${frames.length} quadros)`);
      const cut = frames.findIndex((item) => item.id === "resseccao");
      hidden = (id) => hiddenInSteps(id, frame, cut, technique);
      view.structures.filter(hidden).forEach((id) => say(`${id} nunca aparece neste passo, mas está na lista`));
    }

    const points = [
      ...(view.labels ?? []).map((label) => ({ what: `rótulo "${label.text}"`, point: label })),
      ...(view.ask ?? []).map((point) => ({ what: `rótulo perguntado (${point.structure})`, point })),
      ...(view.zones ?? []).flatMap((zone) => zone.corners.map((corner, i) => ({ what: `zona "${zone.label}", ponto ${i + 1}`, point: corner }))),
    ];
    once("rótulo", (view.labels ?? []).map((label) => label.text));
    // what the pills say on each kind of screen: a whole name, and never the same one twice
    for (const [compact, most] of [[false, MAX_TEXT], [true, MAX_COMPACT_TEXT]]) {
      const pills = (view.labels ?? []).map((label) => pillText(label.text, compact));
      pills.filter((text) => pillTextWidth(text, compact) > most).forEach((text) => say(`rótulo "${text}": cortado ${compact ? "no celular" : "no computador"} (${Math.round(pillTextWidth(text, compact))} px, cabem ${most})`));
      once(`rótulo ${compact ? "no celular" : "no computador"}`, pills);
    }
    const onCut = (view.labels ?? []).filter((label) => label.onCut);
    if (onCut.length && !view.cut) say("nomes de faces numa vista sem corte");
    if (view.cut && !onCut.length) say("corte sem nomes nas faces");
    (view.labels ?? []).filter((label) => label.part && !label.onCut).forEach((label) => say(`rótulo "${label.text}": "part" só vale numa face do corte`));
    if (view.cut && existsSync(meshes)) checkFaces(view);
    for (const zone of view.zones ?? []) if (zone.edgeLabels && zone.edgeLabels.length !== zone.corners.length) say(`zona "${zone.label}": ${zone.edgeLabels.length} nomes para ${zone.corners.length} lados`);
    for (const { what, point } of points) {
      labels += 1;
      const near = resolvePoint(point.near);
      if (!near) say(`${what}: o ponto ${point.near} não existe`);
      if (!known(what, point.structure)) continue;
      if (what.startsWith("rótulo") && !shown.has(point.structure)) say(`${what}: aponta para ${point.structure}, que a vista não mostra`);
      else if (hidden(point.structure)) say(`${what}: ${point.structure} fica escondida neste passo`);
      if (point.near in stepPoints && pieces.has(point.structure)) {
        stepLabels += 1;
        const off = Math.sqrt(Math.min(...pieces.get(point.structure).map((piece) => nearestVertex(piece, { x: near[0], y: near[1], z: near[2] })[0]))) / mm;
        if (off > OFF_PIECE_MM) say(`${what}: ${point.near} está a ${Math.round(off)} mm da peça no primeiro quadro`);
      }
      // the name of a line of a marking (a point has a note, a line has none) stands on that line, and no other mark is nearer
      if (planPoints[point.near]?.note === "") {
        lineLabels += 1;
        const [own, other] = nearestMarks(point.structure, near);
        if (own.mm > 0.1) say(`${what}: ${point.near} está a ${own.mm.toFixed(1)} mm de ${own.mesh}`);
        if (other && other.mm < 2 * MARK_RADIUS_MM) say(`${what}: ${other.mesh} passa a ${other.mm.toFixed(1)} mm do ponto do rótulo`);
      }
      // where it lands, at rest (points of a plan or of a step belong to that state of the breast)
      if (!near || point.near in stepPoints || point.near in planPoints || !existsSync(meshes)) continue;
      const target = near.map((value, i) => value + (point.nearOffsetMm?.[i] ?? 0) * mm);
      const key = `${point.structure}|${target.join()}`;
      if (!placed.has(key)) placed.set(key, distanceTo(point.structure, target));
      const far = placed.get(key);
      if (far !== null && far > FAR_MM) say(`${what}: a ${Math.round(far)} mm de ${point.near}`);
    }
  }
}

// ---- timelines of the operations ------------------------------------------------------------------------------------
let tracks = 0;
for (const { pack } of allPacks) {
  for (const technique of new Set(pack.views.flatMap((view) => view.surgery?.technique ?? []))) {
    where = `linha do tempo de ${pack.id}`;
    tracks++;
    const track = new StepTrack(technique, pack.views);
    const { stages } = track;
    // an operation from its first view on, whole; or, in a pack of the anatomy, the one movement that a view shows
    const whole = Boolean(pack.views[0].surgery);
    const { replayFrom, frame } = pack.views.find((view) => view.surgery).surgery;
    const [first, last] = whole ? [0, stepFramesOf(technique).length - 1] : [replayFrom, frame];
    if (whole ? stages.length < 3 : stages.length !== 2) say(`${stages.length} etapas`);
    if (stages[0].frame !== first || stages.at(-1).frame !== last) say(`vai do quadro ${stages[0].frame} ao ${stages.at(-1).frame}, e devia ir do ${first} ao ${last}`);
    if (whole && stages.some((stage, k) => k && stage.index <= stages[k - 1].index)) say("as vistas não estão na ordem dos quadros");
    // the finger from one end to the other: time and level agree, never go back, and every stage is reached
    let before = -1;
    for (let k = 0; k <= 1000; k++) {
      const level = track.levelAt(k / 1000);
      const time = track.timeOf(level);
      const stage = track.stageAt(level);
      if (level < before) say(`em ${k / 10}% o nível volta de ${before} para ${level}`);
      before = level;
      // (only a stage reached at once has no way to it)
      const jumped = pack.views[stage.index].surgery.instant || pack.views[track.after(stage).index].surgery.instant;
      if (!jumped && Math.abs(time - k / 1000) > 1e-6) say(`em ${k / 10}% o tempo volta como ${time}`);
      if (level > stage.frame + 1e-6 || (stage !== stages[0] && level <= track.before(stage).frame - 1e-6)) say(`em ${k / 10}% o nível ${level} cai na etapa ${stage.title}`);
    }
    for (const stage of stages) if (Math.abs(track.levelAt(track.timeOf(stage.frame)) - stage.frame) > 1e-6) say(`a etapa ${stage.title} não é alcançada`);
  }
}

// ---- comparisons side by side ---------------------------------------------------------------------------------------
const packs = new Map(allPacks.map(({ pack }) => [pack.id, pack]));
let pairs = 0;
for (const { pack } of allPacks) {
  pack.views.forEach((view, index) => {
    where = `comparações de ${pack.id}/${view.id}`;
    const groups = comparisonsOf(pack.id, index, view.breast ?? null, view.pose ?? null);
    const items = groups.flatMap((group) => group.items);
    pairs += items.length;
    if (!items.length) say("nenhuma");
    for (const group of groups) once(`"${group.title}"`, group.items.map((item) => item.label));
    for (const { label, left, right } of items) {
      if (!("packId" in right)) continue;
      const [other, start] = [packs.get(right.packId)?.views[right.index], left && packs.get(left.packId)?.views[left.index]];
      if (!other || (left && !start)) {
        say(`${label}: a vista não existe`);
        continue;
      }
      if (!left && right.packId === pack.id && right.index === index) say(`${label}: é a própria vista`);
      if (!view.surgery || !pack.views[0].surgery) continue;
      if (!other.surgery) {
        say(`${label}: leva a uma vista fora da cirurgia`);
        continue;
      }
      if (left) {
        if (start.surgery.frame !== 0 || other.surgery.frame !== stepFramesOf(other.surgery.technique).length - 1) say(`${label}: não vai do começo ao fim`);
        continue;
      }
      // the marking beside a marking, a result beside a result, and what comes between beside something that does too
      // (the operations without a view of the result end in their last step)
      const at = ({ surgery }, { views }) => {
        if (surgery.instant || (surgery.frame === stepFramesOf(surgery.technique).length - 1 && !views.some((item) => item.surgery?.instant))) return "resultado";
        return surgery.frame === 0 ? "marcação" : "operação";
      };
      const [here, there] = [at(view, pack), at(other, packs.get(right.packId))];
      if (here !== there) say(`${label}: ${here} ao lado de ${there} (${other.id})`);
      const [ours, theirs] = [view.surgery.technique, other.surgery.technique];
      if (ours === theirs) say(`${label}: é a mesma técnica`);
      if (!isReconstruction(ours) && stepCaseOf(ours) !== stepCaseOf(theirs) && ours.split("-")[0] !== theirs.split("-")[0]) say(`${label}: muda a mama e a técnica ao mesmo tempo`);
    }
    const caption = captionOf(pack, view, view.breast ?? null, view.pose ?? null);
    if (!caption.title || !caption.detail) say("lado sem legenda");
  });
}
if (comparisonsOf(null, 0, null, null).flatMap((group) => group.items).length < 5) say("o modo livre não tem com que comparar");

// ---- spaces ---------------------------------------------------------------------------------------------------------
for (const space of surgicalSpaces) {
  where = `espaço ${space.id}`;
  if (!resolvePoint(space.centre)) say(`o ponto ${space.centre} não existe`);
  [...space.walls.flatMap((wall) => wall.structures), ...space.contents, ...(space.hide ?? [])].filter((id) => !structures.has(id)).forEach((id) => say(`a estrutura ${id} não existe`));
  space.walls.flatMap((wall) => wall.structures).filter((id) => space.hide?.includes(id)).forEach((id) => say(`a parede ${id} está escondida`));
}

// ---- cards ----------------------------------------------------------------------------------------------------------
where = "nomes";
const anatomy = modelStructures.filter((structure) => !structure.plan && (structure.listed || structure.id === "skin-closures"));
anatomy.filter(({ id }) => !structureNames[id]?.english).forEach(({ id }) => say(`a estrutura ${id} não tem nome em inglês`));
Object.keys(structureNames).filter((id) => !structures.has(id)).forEach((id) => say(`a estrutura ${id} não existe`));
where = "fontes";
for (const source of new Set(modelMeshes.filter((mesh) => !sourceOf(mesh)).map((mesh) => mesh.source))) say(`${source} não está em modelSources.ts`);
for (const source of modelSources) if ((!source.url && source.id !== "projeto") || !source.licenseUrl) say(`${source.id} sem endereço ou licença`);
for (const { id } of layerLandmarks) {
  where = `marco ${id}`;
  const card = landmarkDetail(id);
  if (!card) {
    say("sem ficha");
    continue;
  }
  for (const field of ["english", "find", "matters"]) if (!card[field]?.trim()) say(`sem ${field}`);
  if (!landmarkMeasure(id) || !landmarkFacts(id).length) say("sem medida no modelo (scripts/hybrid/build_landmark_cards.py)");
  for (const ref of [...card.refs, ...(landmarkMeasure(id)?.checks ?? []).flatMap((row) => row.refs)]) if (!landmarkReference(ref)?.label) say(`a referência ${ref} não existe`);
}

// ---- what the devices have to draw ----------------------------------------------------------------------------------
/** triangles of every mesh of a GLB, by the name of its node */
function trianglesOf(bytes) {
  const { nodes, meshes: parts, accessors } = JSON.parse(bytes.subarray(20, 20 + bytes.readUInt32LE(12)).toString());
  const inside = ({ mesh, children = [] }) => (mesh === undefined ? 0 : parts[mesh].primitives.reduce((sum, item) => sum + accessors[item.indices].count / 3, 0)) + children.reduce((sum, child) => sum + inside(nodes[child]), 0);
  return new Map(nodes.filter((node) => node.name).map((node) => [node.name, inside(node)]));
}
const heaviest = [];
for (const [device, { file, triangles, bytes }] of Object.entries(BUDGET)) {
  where = `orçamento do ${device}`;
  const model = readFileSync(new URL(`../../public/models/hybrid/${file}`, import.meta.url));
  if (model.length > bytes) say(`o modelo pesa ${(model.length / 1e6).toFixed(1)} MB, mais que ${(bytes / 1e6).toFixed(1)}`);
  const counts = trianglesOf(model);
  for (const { name } of hybridTorsoModel.meshes) if (!counts.get(name)) say(`falta a malha ${name}`);
  let most = { count: 0, id: "" };
  for (const { pack } of allPacks) {
    for (const view of pack.views) {
      const shown = new Set(view.structures);
      if (shown.has(TRUNK_SKIN) && showsArms(view, view.pose ?? null)) shown.add(ARM_SKIN);
      const count = modelMeshes.reduce((sum, mesh) => sum + (shown.has(mesh.structure) ? counts.get(mesh.name) ?? 0 : 0), view.surgery ? stepTriangles(view.surgery.technique) : 0);
      if (count > triangles) say(`${pack.id}/${view.id} desenha ${Math.round(count / 1000)} mil triângulos, mais que ${Math.round(triangles / 1000)}`);
      if (count > most.count) most = { count, id: `${pack.id}/${view.id}` };
    }
  }
  heaviest.push(`${device} ${Math.round(most.count / 1000)} mil (${most.id})`);
}

// ---- the pictures of the library: one for every view that has a cover, and no other ----
where = "capas";
const covers = coverFiles().map(({ file }) => file.replace("covers/", ""));
const kept = new Set(readdirSync(new URL("../../public/covers", import.meta.url)));
for (const { pack } of allPacks) if (!covers.includes(`${pack.id}--${coverView(pack.id)}.webp`)) say(`"${pack.id}" não tem capa`);
for (const file of covers) if (!kept.delete(file)) say(`falta public/covers/${file}: npm run covers`);
for (const file of kept) say(`public/covers/${file} não é de nenhuma vista`);

// ---- the labels of every view on a phone, with their points anywhere between the bars: names whole and apart ----
const PHONES = [[320, 496], [360, 568], [390, 772]];
/** share of the labels that have to show their name on the last of these phones, and tries for each view */
const NAMED = 0.97;
/** on a phone this wide, the name of a line lies over it in this share of the places at most (a long line may leave no other) */
const USUAL = 390;
const HIDDEN = 0.02;
const TRIES = 8;
const BARS = { top: 71, bottom: 205, right: 64, rightUntil: 270 };
const caption = { x: 12, y: 81, w: 220, h: 30 };
let seed = 1;
const random = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
const over = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
let named = 0;
for (const [width, height] of PHONES) {
  const tally = { names: 0, all: 0 };
  const buttons = { x: width - BARS.right, y: BARS.top, w: BARS.right, h: BARS.rightUntil - BARS.top };
  for (const { pack } of allPacks) {
    for (const view of pack.views) {
      where = `${pack.id}/${view.id} num celular de ${width} px`;
      const entries = new Map(viewAnnotations(view, spaces.get(view.space) ?? null).map((entry) => [entry.key, entry]));
      const wrong = new Set();
      for (let i = 0; i < TRIES; i++) {
        const pins = [...entries.keys()].map((key) => ({ key, x: 40 + random() * (width - 80), y: BARS.top + 40 + random() * (height - BARS.top - BARS.bottom - 80), visible: true, state: "front" }));
        const placed = placePins(pins, entries, { width, height, insets: BARS, written: [caption] }, true, true, null, new Map());
        const names = placed.filter((pin) => pin.dot);
        tally.all += placed.length;
        tally.names += names.length;
        names.forEach((pin, j) => {
          if (pin.x < 0 || pin.x + pin.w > width || pin.y < BARS.top || pin.y + pin.h > height - BARS.bottom) wrong.add("um nome sai da área livre");
          if (over(pin, caption) || over(pin, buttons)) wrong.add("um nome fica sobre a legenda ou sob os botões");
          if (names.slice(j + 1).some((other) => over(pin, other))) wrong.add("um nome fica sobre outro");
        });
      }
      wrong.forEach(say);
    }
  }
  named = tally.names / tally.all;
  // a label that names a line (a scar, a cut) keeps off it, whatever way the line runs
  where = `rótulo de uma linha num celular de ${width} px`;
  const line = { number: 1, kind: "label", text: "Cicatriz suprapúbica", structure: "x", color: "#000000" };
  let hidden = 0;
  for (let i = 0; i < 400; i++) {
    const [x, y, way] = [width * (0.3 + 0.4 * random()), BARS.top + (height - BARS.top - BARS.bottom) * (0.3 + 0.4 * random()), Math.PI * random()];
    const course = Array.from({ length: 48 }, (_, k) => [x + (k - 24) * 6 * Math.cos(way), y + (k - 24) * 6 * Math.sin(way)]);
    const [pin] = placePins([{ key: "a", x, y, visible: true, state: "front", course }], new Map([["a", line]]), { width, height, insets: BARS, written: [] }, true, true, null, new Map());
    if (!pin.dot || course.some(([px, py]) => Math.hypot(px - x, py - y) > 12 && px > pin.x && px < pin.x + pin.w && py > pin.y && py < pin.y + pin.h)) hidden += 1;
  }
  if (width >= USUAL && hidden > 400 * HIDDEN) say(`${hidden} de 400 ficam sobre a linha que nomeiam`);
}
where = "rótulos no celular";
if (named < NAMED) say(`só ${Math.round(named * 100)}% mostram o nome (os outros, um número)`);

// ---- addresses ------------------------------------------------------------------------------------
for (const { pack } of allPacks) {
  for (const view of pack.views) {
    where = `${pack.id}/${view.id}`;
    const route = { name: "viewer", mode: "guided", packId: pack.id, viewId: view.id };
    if (JSON.stringify(parseHash(formatRoute(route))) !== JSON.stringify(route) || JSON.stringify(parseHash(`#/vista/${where}`)) !== JSON.stringify(route)) say("o endereço da vista não a abre");
  }
}
const [first] = allPacks;
for (const [address, wanted] of [
  ["#", null],
  ["#/", null],
  ["#nao-existe/x", { name: "home" }],
  ["#/nao-existe", { name: "home" }],
  ["#%E0%A4%A", { name: "home" }],
  [`#${first.pack.id}/%C3`, { name: "viewer", mode: "guided", packId: first.pack.id, viewId: null }],
  [`#${first.pack.id}/nao-existe`, { name: "viewer", mode: "guided", packId: first.pack.id, viewId: null }],
  ["#/vista/nao-existe", { name: "library" }],
]) {
  where = `endereço ${address}`;
  if (JSON.stringify(parseHash(address)) !== JSON.stringify(wanted)) say(`abre ${JSON.stringify(parseHash(address))}, e devia abrir ${JSON.stringify(wanted)}`);
}

problems.forEach((line) => console.log(line));
console.log(`${views} vistas, ${covers.length} capas, ${labels} rótulos e pontos de zona${existsSync(meshes) ? `, ${placed.size} postos sobre as malhas, ${stepLabels} nas peças das operações, ${lineLabels} nas linhas das marcações, ${faces} em faces de corte` : " (sem as malhas decodificadas: posições não conferidas)"}; ${Math.round(named * 100)}% com o nome no celular; ${anatomy.length} nomes de estruturas, ${layerLandmarks.length} fichas de marcos, ${tracks} linhas do tempo, ${pairs} comparações; a vista mais pesada: ${heaviest.join(", ")}: ${problems.length ? `${problems.length} problemas` : "ok"}`);
process.exit(problems.length ? 1 : 0);
