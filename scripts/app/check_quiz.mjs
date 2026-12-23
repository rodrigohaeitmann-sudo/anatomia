#!/usr/bin/env node
/**
 * Checks the questions of the self-assessment (docs/plano-revisao-modelos.md, 4.6):
 *
 *   npm run check:quiz
 *
 * 1. The written ones (src/data/quizFacts.ts): ids once, one right answer that is not among the wrong ones, structures
 *    that exist, sequences without repeats, and texts that fit their buttons.
 * 2. What they say of the muscles is what the cards of the muscles say (src/data/anatomyDetails.ts).
 * 3. The generated ones, for every pack and for the free mode, drawn many times over: options without repeats, the right
 *    one among them, a view that shows the structure, an order that never comes solved.
 * 4. Every pack has something to ask, and questionKey(kind, id) tells every question apart.
 */
import { register } from "node:module";

register("./ts-hook.mjs", import.meta.url);
const { facts, muscleFacts, packTopics, sequences } = await import("@/data/quizFacts");
const { anatomyDetails } = await import("@/data/anatomyDetails");
const { allPacks } = await import("@/data/packs");
const { modelMeshes, modelStructures } = await import("@/lib/modelConfig");
const { surgicalSpaces } = await import("@/data/surgicalSpaces");
const { nextKind, nextQuestion, questionKey, recorded, learned } = await import("@/lib/quiz");
const { isRight, questionIds, questionOf } = await import("@/lib/quizQuestions");

const failures = [];
const rows = [];
const need = (ok, what) => ok || failures.push(what);
const structures = new Map(modelStructures.map((item) => [item.id, item]));
/** what the viewer can colour: a structure, or one mesh */
const known = new Set([...structures.keys(), ...modelMeshes.map((mesh) => mesh.name)]);
/** packs that only compare techniques: nothing in them is told by name */
const NOTHING_TO_NAME = new Set(["mamoplastia-tecnica-por-grau"]);
/** longest texts that fit: a question in three lines and an option in two, on a phone */
const LONGEST = { ask: 100, option: 64, step: 48, why: 170 };
const DRAWS = 60;

// a repeatable source of random numbers (mulberry32)
let seed = 20261223;
const random = () => {
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const plain = (text) =>
  text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[^a-z0-9ª ]/g, " ");
const repeated = (items) => items.filter((item, i) => items.indexOf(item) !== i);

// ---- 1. what is written ----------------------------------------------------------------------------------------------
const topics = new Set(Object.values(packTopics).flat());
topics.add("mamoplastia");
for (const id of repeated([...facts, ...sequences].map((item) => item.id))) failures.push(`pergunta repetida: ${id}`);
for (const fact of facts) {
  const options = [fact.answer, ...fact.wrong];
  need(fact.wrong.length >= 3, `${fact.id}: menos de três respostas erradas`);
  need(!repeated(options.map(plain)).length, `${fact.id}: resposta repetida`);
  need(fact.ask.endsWith("?"), `${fact.id}: a pergunta não termina em "?"`);
  need(fact.ask.length <= LONGEST.ask, `${fact.id}: pergunta com ${fact.ask.length} letras`);
  need(fact.why.length <= LONGEST.why, `${fact.id}: explicação com ${fact.why.length} letras`);
  for (const text of options) need(text.length <= LONGEST.option, `${fact.id}: resposta com ${text.length} letras: ${text}`);
  // the right one must not stand out as the only long one
  const longest = Math.max(...fact.wrong.map((text) => text.length));
  need(fact.answer.length <= longest * 1.9 + 8, `${fact.id}: a resposta certa é bem mais longa que as outras`);
}
for (const item of sequences) {
  need(item.steps.length >= 3 && item.steps.length <= 6, `${item.id}: ${item.steps.length} itens`);
  need(!repeated(item.steps.map(plain)).length, `${item.id}: item repetido`);
  need(item.why.length <= LONGEST.why, `${item.id}: explicação com ${item.why.length} letras`);
  for (const text of item.steps) need(text.length <= LONGEST.step, `${item.id}: item com ${text.length} letras: ${text}`);
}
for (const item of [...facts, ...sequences]) {
  need(item.topics.length > 0 && item.topics.every((topic) => topics.has(topic)), `${item.id}: assunto que nenhum pack tem`);
  for (const id of item.about) need(structures.has(id), `${item.id}: estrutura que não existe: ${id}`);
}
for (const id of Object.keys(packTopics)) need(allPacks.some(({ pack }) => pack.id === id), `packTopics: pack que não existe: ${id}`);
rows.push(`${facts.length} perguntas de relação e ${sequences.length} sequências escritas`);

// ---- 2. against the cards --------------------------------------------------------------------------------------------
/** words of the short answer that the card has to have (without the small ones and the plural endings) */
const words = (text) => plain(text).split(/\s+/).filter((word) => word.length > 3 || /^\d/.test(word)).map((word) => word.replace(/(res|is|es|s)$/, "").slice(0, 9));
let compared = 0;
for (const [id, item] of Object.entries(muscleFacts)) {
  const card = anatomyDetails[id];
  need(card, `${id}: sem ficha`);
  need(structures.get(id)?.group === "Músculos", `${id}: não é um músculo do modelo`);
  for (const [field, text] of [["innervation", item.nerve], ["insertion", item.insertion]]) {
    if (!text || !card) continue;
    compared++;
    const said = plain(card[field] ?? "");
    const missing = words(text).filter((word) => !said.includes(word));
    need(!missing.length, `${id}, ${field}: a ficha não diz "${missing.join(", ")}" (ficha: ${card[field]})`);
  }
}
rows.push(`${compared} respostas sobre músculos iguais às das fichas`);

// ---- 3. what is generated --------------------------------------------------------------------------------------------
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
let drawn = 0;
for (const pack of [null, ...allPacks.map((entry) => entry.pack)]) {
  const name = pack?.id ?? "modo livre";
  const ids = questionIds(pack);
  for (const [kind, list] of Object.entries(ids)) {
    need(!repeated(list).length, `${name}: ${kind} repete ${repeated(list)[0]}`);
    for (const id of list) {
      const firstAt = new Set();
      for (let i = 0; i < DRAWS; i++) {
        const question = questionOf(kind, id, pack, Math.floor(random() * (pack?.views.length ?? 1)), random);
        const where = `${name}: ${kind} ${id}`;
        if (!question) {
          failures.push(`${where}: sem pergunta`);
          break;
        }
        drawn++;
        const { options, right, at, about } = question;
        const wrong = [
          repeated(options.map(plain)).length && `opção repetida (${options.join(" | ")})`,
          right.some((option) => option < 0 || option >= options.length) && "resposta fora das opções",
          kind !== "order" && options.length !== 4 && `${plural(options.length, "opção", "opções")} (${options.join(" | ")})`,
          kind !== "order" && right.length !== 1 && "não tem uma só resposta",
          kind === "order" && (new Set(right).size !== options.length || options.length < 3) && "ordem incompleta",
          kind === "order" && right.every((option, k) => option === k) && "já vem em ordem",
          !isRight(question, right) && "a resposta certa não é aceita",
          isRight(question, [...right].reverse()) && right.length > 1 && "aceita a ordem contrária",
          options.some((text) => text.length > LONGEST.option) && `opção longa demais (${options.find((text) => text.length > LONGEST.option)})`,
          question.ask.length > LONGEST.ask && "pergunta longa demais",
          about.some((item) => !known.has(item)) && "colore uma estrutura que não existe",
        ].filter(Boolean);
        if (kind === "identify" && pack) {
          const view = at && pack.views[at.view];
          const [list, index] = at?.pin.split(":") ?? [];
          const point = (list === "ask" ? view?.ask : view?.labels)?.[index];
          const hidden = new Set(surgicalSpaces.find((space) => space.id === view?.space)?.hide ?? []);
          if (!point || !(point.structure === id || id === `nodos:${point.near}`)) wrong.push("o ponto não é o da estrutura");
          else if (!view.structures.includes(point.structure) && !surgicalSpaces.some((space) => space.id === view.space && [...space.contents, ...space.walls.flatMap((wall) => wall.structures)].includes(point.structure))) wrong.push(`a vista ${view.id} não mostra a estrutura`);
          else if (hidden.has(point.structure)) wrong.push(`o espaço da vista ${view.id} esconde a estrutura`);
        }
        if (wrong.length) {
          failures.push(`${where}: ${wrong.join("; ")}`);
          break;
        }
        firstAt.add(right[0]);
      }
      // the right answer does not keep to one place
      need(firstAt.size > 1 || list.length === 0, `${name}: ${kind} ${id}: a resposta certa cai sempre no mesmo lugar`);
    }
  }
  const count = `${name.padEnd(46)} identificar ${String(ids.identify.length).padStart(2)}, relações ${String(ids.relation.length).padStart(3)}, ordem ${String(ids.order.length).padStart(2)}`;
  rows.push(count);
  need(ids.identify.length >= 3 || NOTHING_TO_NAME.has(name), `${name}: só ${plural(ids.identify.length, "estrutura", "estruturas")} para identificar`);
  need(ids.relation.length >= 5, `${name}: só ${plural(ids.relation.length, "pergunta", "perguntas")} de relação`);
  need(ids.order.length >= 1, `${name}: nada para ordenar`);
}

// ---- 4. every question comes up, and is learned once answered right ----------------------------------------------------
const ids = questionIds(allPacks.find(({ pack }) => pack.id === "marcos-axila").pack).relation;
let store = {};
let last = null;
const seen = new Set();
for (let i = 0; i < ids.length; i++) {
  last = nextQuestion("relation", ids, store, last, random);
  seen.add(last);
  store = recorded(store, "relation", last, { ok: i % 3 > 0 });
}
need(seen.size === ids.length, `em ${ids.length} sorteios saíram ${seen.size} perguntas diferentes`);
const missed = ids.length - learned("relation", ids, store);
for (let i = 0; i < missed; i++) {
  last = nextQuestion("relation", ids, store, last, random);
  store = recorded(store, "relation", last, { ok: true });
}
need(learned("relation", ids, store) === ids.length, "as erradas não voltam primeiro");
// "Praticar tudo": every kind has its turn, and one with nothing left waits for the others
const mixed = { identify: ["a", "b", "c", "d"], relation: Array.from({ length: 30 }, (_, i) => `r${i}`), order: ["o"], landmark: [], palpate: [] };
const turns = (of) => {
  const count = { identify: 0, relation: 0, order: 0 };
  for (let i = 0; i < 2000; i++) count[nextKind(["identify", "relation", "order"], mixed, of, random)] += 1;
  return count;
};
const fresh = turns({});
need(fresh.identify > 300 && fresh.order > 100 && fresh.relation > fresh.identify, `exercícios mal alternados: ${JSON.stringify(fresh)}`);
const known4 = mixed.identify.reduce((of, id) => recorded(of, "identify", id, { ok: true }), {});
need(turns(known4).identify === 0, "pergunta o que já se sabe enquanto falta o resto");
need(nextKind(["landmark"], mixed, {}, random) === null, "um exercício sem perguntas foi sorteado");
need(new Set(["identify", "relation", "order"].map((kind) => questionKey(kind, "a"))).size === 3, "perguntas de exercícios diferentes com a mesma chave");

console.log(rows.join("\n"));
console.log(`${drawn} perguntas sorteadas`);
if (failures.length) {
  console.log(`\n${failures.length} problema(s):\n- ${[...new Set(failures)].slice(0, 60).join("\n- ")}`);
  process.exit(1);
}
console.log("\nok");
