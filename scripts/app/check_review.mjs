#!/usr/bin/env node
/**
 * Checks the file in which a specialist's review travels (docs/plano-revisao-modelos.md, phase 5; src/lib/reviewFile.ts):
 *
 *   node scripts/app/check_review.mjs
 *
 * 1. What is exported comes back the same, and importing it again adds nothing.
 * 2. What was changed last wins, on either side; nothing of what is here is ever taken away.
 * 3. The file of one pack holds what was said of that pack and nothing else.
 * 4. Files of the first version (landmarks alone) are still read; what is not a review is refused with a reason, and
 *    what is broken inside one is left out without losing the rest.
 * 5. The ids of the packs, of their views and of the landmarks can be the keys of the file.
 */
import { register } from "node:module";
import { deepStrictEqual } from "node:assert";

register("./ts-hook.mjs", import.meta.url);
const { aspects, importedReview, reviewFile } = await import("@/lib/reviewFile");
const { allPacks } = await import("@/data/packs");
const { landmarkById } = await import("@/lib/anatomyLayers");

const failures = [];
const need = (ok, what) => ok || failures.push(what);
const same = (a, b, what) => {
  try {
    deepStrictEqual(a, b);
  } catch (error) {
    failures.push(`${what}: ${String(error.message).split("\n").slice(0, 12).join(" ")}`);
  }
};
const refused = (file, what) => {
  try {
    importedReview(empty(), file);
  } catch (error) {
    return need(/O arquivo não é/.test(error.message), `${what}: recusado sem dizer por quê (${error.message})`);
  }
  return need(false, `${what}: devia ser recusado`);
};

const empty = () => ({ by: "", landmarks: {}, views: {}, findings: [] });
const day = (n, hour = 12) => new Date(Date.UTC(2026, 11, n, hour)).toISOString();
const finding = (id, packId, viewId, more = {}) => ({ id, packId, viewId, about: "forma", text: `Achado ${id}`, point: [0.1, -0.2, 0.3], structure: "latissimus-dorsi", breast: null, pose: "abducao-90", at: day(1), state: "aberto", ...more });

const [packA, packB] = allPacks.map((item) => item.pack);
const viewA = `${packA.id}/${packA.views[0].id}`;
const viewB = `${packB.id}/${packB.views[0].id}`;
const review = {
  by: " Revisão A ",
  landmarks: {
    "esterno.incisura-jugular": { status: "confirmado", at: day(2), by: "Revisão A" },
    "umero.cabeca": { status: "ajustado", point: [1, 2, 3], comment: "2 mm mais lateral", at: day(3), by: "Revisão A" },
  },
  views: { [viewA]: { at: day(3), by: "Revisão A" }, [viewB]: { at: day(4) } },
  findings: [
    finding("b1", packB.id, packB.views[0].id, { at: day(4), about: "texto", point: null, structure: null, pose: null, by: "Revisão A" }),
    finding("a2", packA.id, packA.views[0].id, { at: day(3), state: "corrigido", answer: "Refeito na versão seguinte.", answeredAt: day(5) }),
    finding("a1", packA.id, packA.views[0].id),
  ],
};

// 1. out and back
const file = reviewFile(review, "modelo-x");
const back = importedReview(empty(), file);
same(back.review, { ...review, by: "" }, "ida e volta");
same(back.added, { landmarks: 2, views: 2, findings: 3 }, "contagem do que entrou");
same(importedReview(back.review, file).added, { landmarks: 0, views: 0, findings: 0 }, "importar duas vezes");
const parsed = JSON.parse(file);
need(parsed.model === "modelo-x" && parsed.by === "Revisão A" && parsed.version === 2, "o arquivo diz de que modelo é, de quem e a versão");

// 2. the last change wins, on either side, and nothing goes away
const local = { ...review, by: "Quem recebe", findings: [finding("local", packA.id, packA.views[0].id, { at: day(6) }), ...review.findings] };
const answered = { ...review, findings: review.findings.map((item) => (item.id === "a1" ? { ...item, state: "mantido", answer: "É assim na fonte.", answeredAt: day(7) } : item)) };
const merged = importedReview(local, reviewFile(answered, "modelo-x"));
need(merged.review.by === "Quem recebe", "o nome de quem importa não muda");
need(merged.review.findings.length === 4 && merged.review.findings.some((item) => item.id === "local"), "o que só existe aqui fica");
need(merged.review.findings.find((item) => item.id === "a1").state === "mantido" && merged.added.findings === 1, "a resposta mais nova entra");
const reopened = importedReview(merged.review, file);
need(reopened.review.findings.find((item) => item.id === "a1").state === "mantido" && reopened.added.findings === 0, "um arquivo antigo não reabre o que já foi respondido");
const again = { ...review, landmarks: { "umero.cabeca": { status: "incorreto", at: day(9) } }, views: {}, findings: [] };
const changed = importedReview(review, reviewFile(again, "modelo-x"));
need(changed.review.landmarks["umero.cabeca"].status === "incorreto" && changed.review.landmarks["esterno.incisura-jugular"].status === "confirmado", "marco mudado entra, os outros ficam");
need(changed.review.findings.length === 3 && Object.keys(changed.review.views).length === 2, "um arquivo sem vistas nem achados não apaga os daqui");
const order = merged.review.findings.map((item) => Date.parse(item.at));
need(
  order.every((at, i) => !i || order[i - 1] >= at),
  "achados do mais novo ao mais antigo",
);

// 3. one pack
const one = JSON.parse(reviewFile(review, "modelo-x", packA.id));
same(one.packs, [packA.id], "pack do arquivo");
same(Object.keys(one.views), [viewA], "vistas de um pack");
same(
  one.findings.map((item) => item.id),
  ["a2", "a1"],
  "achados de um pack",
);
need(!Object.keys(one.landmarks).length, "os marcos são do modelo, não de um pack");

// 4. old, foreign and broken files
const old = importedReview(empty(), JSON.stringify({ app: "anatomia", kind: "revisao-camadas", version: 1, items: { "umero.cabeca": { status: "confirmado", at: day(1) } } }));
same(old.added, { landmarks: 1, views: 0, findings: 0 }, "arquivo da primeira versão");
refused("isto não é JSON", "texto solto");
refused("null", "nulo");
refused("[]", "lista");
refused(JSON.stringify({ app: "outro", kind: "revisao" }), "arquivo de outro aplicativo");
refused(JSON.stringify({ app: "anatomia", kind: "outra-coisa" }), "outro tipo de arquivo");
const broken = importedReview(
  empty(),
  `{"app":"anatomia","kind":"revisao","version":2,"landmarks":{"umero.cabeca":{"status":"talvez","at":"${day(1)}"},"umero.corpo":{"status":"confirmado","at":"ontem"},"__proto__":{"status":"confirmado","at":"${day(1)}"},"ulna.olecrano":{"status":"incorreto","at":"${day(1)}","point":[1,"2",3],"comment":7}},"views":{"${viewA}":true,"${viewB}":{"at":"${day(2)}"}},"findings":[null,3,{"id":"x"},${JSON.stringify(finding("bom", packA.id, "v", { state: "resolvido", text: "a".repeat(5000), point: [1, 2] }))}]}`,
);
same(broken.added, { landmarks: 1, views: 1, findings: 1 }, "só o que está inteiro entra");
same(broken.review.landmarks, { "ulna.olecrano": { status: "incorreto", at: day(1) } }, "campo estragado sai, o marco fica");
need(broken.review.findings[0].state === "aberto" && broken.review.findings[0].text.length === 2000 && broken.review.findings[0].point === null, "achado com estado desconhecido, texto enorme e ponto incompleto");
need({}.status === undefined, "nenhum arquivo muda o protótipo dos objetos");

// 5. the ids as keys
for (const { pack } of allPacks) for (const view of pack.views) need(!pack.id.includes("/") && !view.id.includes("/") && importedReview(empty(), reviewFile({ ...empty(), views: { [`${pack.id}/${view.id}`]: { at: day(1) } } }, "m")).added.views === 1, `vista ${pack.id}/${view.id}`);
for (const id of landmarkById.keys()) need(importedReview(empty(), reviewFile({ ...empty(), landmarks: { [id]: { status: "confirmado", at: day(1) } } }, "m")).added.landmarks === 1, `marco ${id}`);
for (const { id } of aspects) need(importedReview(empty(), reviewFile({ ...empty(), findings: [finding("n", packA.id, "v", { about: id })] }, "m")).added.findings === 1, `aspecto ${id}`);

if (failures.length) {
  console.error(`Revisão por especialista: ${failures.length} problema(s)\n  ${failures.join("\n  ")}`);
  process.exit(1);
}
console.log(`Revisão por especialista: arquivo conferido (ida e volta, versões, um pack só, arquivos estranhos; ${allPacks.reduce((sum, item) => sum + item.pack.views.length, 0)} vistas e ${landmarkById.size} marcos como chaves).`);
