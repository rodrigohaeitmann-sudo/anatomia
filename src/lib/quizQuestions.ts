/**
 * Questions with options of the self-assessment (docs/plano-revisao-modelos.md, 4.6): which ones belong to a pack, and
 * how each one is put on the screen. Their contents are in src/data/quizFacts.ts and in the packs themselves. Pure: the
 * random numbers are given, so the check (scripts/app/check_quiz.mjs) can go through all of them.
 */
import { anatomyDetails } from "@/data/anatomyDetails";
import { techniqueOf } from "@/data/mammaplasty";
import type { Pack } from "@/data/packs";
import { facts, muscleFacts, nodeGroups, packTopics, sequences, type Topic } from "@/data/quizFacts";
import { modelStructures, type ModelStructureConfig } from "@/lib/modelConfig";
import type { QuizKind } from "@/lib/quiz";

export type OptionKind = "identify" | "order" | "relation";
export const optionKinds: OptionKind[] = ["identify", "relation", "order"];
export type Question = {
  kind: OptionKind;
  id: string;
  ask: string;
  /** as they are shown */
  options: string[];
  /** indexes of `options`: the right one, or all of them in the right order */
  right: number[];
  /** said with the answer */
  why: string | null;
  /** structures (or meshes) in colour: from the start in "identify", with the answer in the others */
  about: string[];
  /** identify, in a pack: the view in which the structure is seen, and the point that shows it (annotationAnchors) */
  at: Place | null;
};
type Place = { view: number; pin: string };

const CHOICES = 4;
/** steps asked at a time, of a sequence that may have eleven */
const STEPS = 5;

const structureById = new Map(modelStructures.map((item) => [item.id, item]));
const factById = new Map(facts.map((fact) => [fact.id, fact]));
const sequenceById = new Map(sequences.map((item) => [item.id, item]));

type Random = () => number;
function shuffled<T>(items: T[], random: Random): T[] {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

// ---- identify --------------------------------------------------------------------------------------------------------
/** groups whose structures are asked by name; bones are asked by their landmarks, in exercises of their own */
const askedGroups = new Set(["Mama", "Músculos", "Fáscias", "Vasos", "Nervos", "Linfáticos", "Mamoplastia", "Reconstrução mamária"]);
/** lines and measures drawn on the skin, which are no structure */
const drawn = /marking|measures|reference|limits|incision/;
const askable = (item: ModelStructureConfig | undefined): item is ModelStructureConfig => Boolean(item && askedGroups.has(item.group) && !item.id.startsWith("contralateral-") && !drawn.test(item.id));

/** Name of a structure on a button: without the technique, which is on the screen, nor the stage of the piece. */
export const plainName = (label: string) =>
  label
    .replace(/, passo a passo$/, "")
    .replace(/ \((Pitanguy|Wise|Vertical|Lejour|Periareolar|Thorek).*\)$/, "")
    .replace(/^Músculo grande/, "Grande");

type Asked = { name: string; about: string; why: string | null; places: Place[] };
const NODES = "axillary-lymph-nodes";
const firstSentence = (text: string | undefined) => text?.match(/^.*?[.;](?=\s|$)/)?.[0].replace(/;$/, ".") ?? text ?? null;

/** What the views of a pack point at, by structure; the groups of lymph nodes are asked one by one. */
function pointedAt(pack: Pack): Map<string, Asked> {
  const out = new Map<string, Asked>();
  pack.views.forEach((view, index) => {
    const points = [...(view.labels ?? []).map((label, i) => ({ ...label, pin: `label:${i}` })), ...(view.ask ?? []).map((point, i) => ({ ...point, behind: false, pin: `ask:${i}` }))];
    for (const { structure, near, behind, pin } of points) {
      const item = structureById.get(structure);
      const group = structure === NODES ? nodeGroups[near] : undefined;
      if (behind || !askable(item) || (structure === NODES && !group)) continue;
      const id = group ? `nodos:${near}` : structure;
      const asked = out.get(id) ?? (group ? { name: group.name, about: group.mesh, why: group.why, places: [] } : { name: plainName(item.label), about: structure, why: firstSentence(anatomyDetails[structure]?.summary), places: [] });
      // one point of each structure per view
      if (!asked.places.some((place) => place.view === index)) asked.places.push({ view: index, pin });
      out.set(id, asked);
    }
  });
  return out;
}
/** In the free mode, muscles, vessels and nerves on the bare skeleton. */
const freeGroups = new Set(["Músculos", "Vasos", "Nervos", "Linfáticos"]);
const freeStructures = modelStructures.filter((item) => item.listed && !item.plan && !item.schematic && freeGroups.has(item.group) && askable(item)).map((item) => item.id);

/** Names that could be taken for this one: of the same group, first those of the pack. */
function otherNames(id: string, pack: Pack | null, random: Random) {
  if (id.startsWith("nodos:")) return shuffled(Object.entries(nodeGroups).filter(([near]) => id !== `nodos:${near}`), random).map(([, group]) => group.name);
  const item = structureById.get(id)!;
  const near = pack ? [...pointedAt(pack).keys()].flatMap((key) => structureById.get(key) ?? []) : [];
  const piece = item.plan || item.group === "Reconstrução mamária";
  const alike = (other: ModelStructureConfig) => other.group === item.group || (item.group === "Linfáticos" && (other.group === "Vasos" || other.group === "Nervos"));
  // the pieces of a surgery are told apart from each other
  const all = piece ? [] : modelStructures.filter((other) => other.listed && !other.plan && askable(other));
  const names: string[] = [];
  for (const other of [...shuffled(near.filter(alike), random), ...shuffled(all.filter(alike), random), ...shuffled(near, random)]) {
    const text = plainName(other.label);
    if (other.id !== id && text !== plainName(item.label) && !names.includes(text)) names.push(text);
  }
  return names;
}

// ---- relations -------------------------------------------------------------------------------------------------------
/** nerves told apart only by "medial", "superior"...: never options of the same question */
const stem = (text: string) => text.slice(0, 7);

/** Topics of a pack, and the technique it is about. */
function subjectOf(pack: Pack): { topics: Topic[]; technique: string | undefined } {
  const surgery = pack.views.find((view) => view.surgery)?.surgery?.technique;
  const technique = surgery ? techniqueOf(surgery) : undefined;
  return { topics: packTopics[pack.id] ?? (technique ? ["mamoplastia"] : []), technique };
}

function relationIds(pack: Pack | null): string[] {
  const subject = pack && subjectOf(pack);
  const within = (topics: Topic[]) => !subject || topics.some((topic) => subject.topics.includes(topic));
  const muscles = Object.entries(muscleFacts).filter(([, item]) => within(item.topics));
  return [
    ...facts.filter((fact) => within(fact.topics) && (!subject?.technique || !fact.techniques || fact.techniques.some((item) => item === subject.technique))).map((fact) => fact.id),
    ...muscles.filter(([, item]) => item.nerve).map(([id]) => `nervo:${id}`),
    ...muscles.filter(([, item]) => item.insertion).map(([id]) => `insercao:${id}`),
  ];
}

// ---- order -----------------------------------------------------------------------------------------------------------
/** Steps of the surgery of a pack, without their numbers nor the result, which comes last anyway. */
const stepsOf = (pack: Pack) => (pack.views[0].surgery ? pack.views.map((view) => view.title.replace(/^\d+\.\s*/, "")).filter((title) => !title.startsWith("Resultado")) : []);
/** where the windows of STEPS steps begin: they cover the surgery, and share some steps */
function windowsOf(count: number): number[] {
  if (count < 4) return [];
  if (count <= STEPS) return [0];
  const last = count - STEPS;
  return last > STEPS - 2 ? [0, Math.round(last / 2), last] : [0, last];
}

function orderIds(pack: Pack | null): string[] {
  if (!pack) return sequences.map((item) => item.id);
  const { topics } = subjectOf(pack);
  return [...windowsOf(stepsOf(pack).length).map((start) => `passos:${pack.id}:${start}`), ...sequences.filter((item) => item.topics.some((topic) => topics.includes(topic))).map((item) => item.id)];
}

// ---- both ------------------------------------------------------------------------------------------------------------
/** Questions of a pack, or of the whole model in the free mode. */
export const questionIds = (pack: Pack | null): Record<OptionKind, string[]> => ({
  identify: pack ? [...pointedAt(pack).keys()] : freeStructures,
  relation: relationIds(pack),
  order: orderIds(pack),
});

/** One question with its options shuffled (null for the kinds without options); `view` is the one on the screen, kept when the question can be asked there. */
export function questionOf(kind: QuizKind, id: string, pack: Pack | null, view: number, random: Random = Math.random): Question | null {
  const choose = (answer: string, wrong: string[]) => {
    const options = shuffled([answer, ...wrong.slice(0, CHOICES - 1)], random);
    return { options, right: [options.indexOf(answer)] };
  };

  if (kind === "identify") {
    const item = structureById.get(id);
    const asked = pack ? pointedAt(pack).get(id) : item && { name: plainName(item.label), about: id, why: firstSentence(anatomyDetails[id]?.summary), places: [] };
    if (!asked || (pack && !asked.places.length)) return null;
    return {
      kind,
      id,
      ask: id.startsWith("nodos:") ? "Que linfonodos são estes?" : "Que estrutura está em destaque?",
      ...choose(asked.name, otherNames(id, pack, random)),
      why: asked.why,
      about: [asked.about],
      at: pack ? (asked.places.find((place) => place.view === view) ?? asked.places[Math.floor(random() * asked.places.length)]) : null,
    };
  }

  if (kind === "order") {
    const [, packId, start] = id.match(/^passos:(.+):(\d+)$/) ?? [];
    const steps = packId ? (pack?.id === packId ? stepsOf(pack).slice(Number(start), Number(start) + STEPS) : []) : sequenceById.get(id)?.steps ?? [];
    if (!steps.length) return null;
    let options = shuffled(steps, random);
    // never shown already in order
    while (options.every((step, i) => step === steps[i])) options = shuffled(steps, random);
    const sequence = sequenceById.get(id);
    return {
      kind,
      id,
      ask: sequence?.ask ?? (Number(start) === 0 ? "Em que ordem vêm os primeiros passos desta cirurgia?" : "Em que ordem vêm estes passos da cirurgia?"),
      options,
      right: steps.map((step) => options.indexOf(step)),
      why: sequence?.why ?? null,
      about: sequence?.about ?? [],
      at: null,
    };
  }

  if (kind !== "relation") return null;
  const [, about, muscle] = id.match(/^(nervo|insercao):(.+)$/) ?? [];
  if (muscle) {
    const item = muscleFacts[muscle];
    const nerve = about === "nervo";
    const answer = nerve ? item?.nerve : item?.insertion;
    if (!item || !answer) return null;
    const wrong = new Map<string, string>();
    for (const other of shuffled(Object.values(muscleFacts), random)) {
      const text = nerve ? other.nerve : other.insertion;
      if (!text || other === item || text === answer) continue;
      const key = nerve ? stem(text) : (other.end ?? text);
      if (key === (nerve ? stem(answer) : (item.end ?? answer)) || wrong.has(key)) continue;
      wrong.set(key, text);
    }
    const detail = anatomyDetails[muscle];
    const { the } = item;
    return {
      kind,
      id,
      ask: nerve ? `Que nervo inerva ${the}?` : `Onde se insere ${the}?`,
      ...choose(answer, [...wrong.values()]),
      why: (nerve ? detail?.innervation : detail?.insertion) ?? null,
      about: [muscle],
      at: null,
    };
  }
  const fact = factById.get(id);
  if (!fact) return null;
  return { kind, id, ask: fact.ask, ...choose(fact.answer, shuffled(fact.wrong, random)), why: fact.why, about: fact.about, at: null };
}

/** Whether the options tapped (their indexes, in the order they were tapped) are the answer. */
export const isRight = (question: Question, given: number[]) => given.length === question.right.length && given.every((option, i) => option === question.right[i]);
