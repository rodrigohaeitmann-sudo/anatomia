/**
 * Self-assessment (docs/plano-revisao-modelos.md, 4.1 and 4.6): the kinds of question, which one comes next and what is
 * remembered of the answers. The questions with options are made in quizQuestions.ts.
 */
import { layerLandmarks } from "@/lib/anatomyLayers";

/**
 * landmark: touch it on the bones; palpate: put the finger over it, on closed skin; identify: name the structure in
 * colour; order: put steps or layers in their order; relation: what innervates, feeds, limits or lies beside what; draw:
 * trace a line of the body or the marking of an operation on the skin (skinDrawing.ts).
 */
export type QuizKind = "landmark" | "palpate" | "identify" | "order" | "relation" | "draw";
export type QuizResult = { ok: boolean; errorMm?: number };
/** What is remembered of a question: times asked and answered right, and how the last answer was. */
export type QuizRecord = { n: number; right: number; ok: boolean; errorMm?: number };
export type QuizStore = Record<string, QuizRecord>;

/** A landmark is found within this distance (mm): on the bone, and with the breadth of a finger on the skin. */
export const FOUND_MM = { landmark: 15, palpate: 20 };

export const questionKey = (kind: QuizKind, id: string) => `${kind}:${id}`;

/** Landmarks that can be felt through the skin. The ribs are counted, not found by a point of theirs. */
export const palpableLandmarks = layerLandmarks.filter((item) => item.palpable && item.category !== "costela").map((item) => item.id);
/** Landmarks to be touched on the bones of the structures shown. */
export const landmarksOn = (shown: (structure: string) => boolean) => layerLandmarks.filter((item) => item.category !== "costela" && shown(item.structure)).map((item) => item.id);

const oneOf = <T>(items: T[], random: () => number) => items[Math.floor(random() * items.length)];

/** The next question: first those never asked, then those last answered wrong (the farthest first), then the least asked. */
export function nextQuestion(kind: QuizKind, ids: string[], store: QuizStore, last: string | null, random: () => number = Math.random): string | null {
  const pool = ids.length > 1 ? ids.filter((id) => id !== last) : ids;
  if (!pool.length) return null;
  const known = (id: string) => store[questionKey(kind, id)];
  const fresh = pool.filter((id) => !known(id));
  if (fresh.length) return oneOf(fresh, random);
  const missed = pool.filter((id) => !known(id).ok).sort((a, b) => (known(b).errorMm ?? 0) - (known(a).errorMm ?? 0));
  if (missed.length) return oneOf(missed.slice(0, 3), random);
  const least = Math.min(...pool.map((id) => known(id).n));
  return oneOf(pool.filter((id) => known(id).n === least), random);
}

/** Which of these kinds asks next: more often those with more left to answer, by the root of it, so that the few have their turn. */
export function nextKind(kinds: QuizKind[], ids: Record<QuizKind, string[]>, store: QuizStore, random: () => number = Math.random): QuizKind | null {
  const open = kinds.filter((kind) => ids[kind].length);
  if (open.length < 2) return open[0] ?? null;
  const left = open.map((kind) => ids[kind].length - learned(kind, ids[kind], store));
  const weights = left.map((count, i) => Math.sqrt(left.some(Boolean) ? count : ids[open[i]].length));
  let at = random() * weights.reduce((a, b) => a + b, 0);
  const chosen = weights.findIndex((weight) => (at -= weight) < 0);
  return open[chosen < 0 ? open.length - 1 : chosen];
}

export function recorded(store: QuizStore, kind: QuizKind, id: string, { ok, errorMm }: QuizResult): QuizStore {
  const key = questionKey(kind, id);
  const before = store[key];
  return { ...store, [key]: { n: (before?.n ?? 0) + 1, right: (before?.right ?? 0) + (ok ? 1 : 0), ok, ...(errorMm === undefined ? {} : { errorMm: Math.round(errorMm) }) } };
}

/** How many of these questions were last answered right. */
export const learned = (kind: QuizKind, ids: string[], store: QuizStore) => ids.filter((id) => store[questionKey(kind, id)]?.ok).length;

/** The answers kept by the first version, which only asked for landmarks on the bones: { id: { n, lastMm } }. */
export function fromFirstVersion(raw: Record<string, { n?: number; lastMm?: number }>): QuizStore {
  return Object.fromEntries(
    Object.entries(raw)
      .filter(([, item]) => typeof item?.lastMm === "number")
      .map(([id, item]) => {
        const ok = item.lastMm! <= FOUND_MM.landmark;
        return [questionKey("landmark", id), { n: item.n ?? 1, right: ok ? 1 : 0, ok, errorMm: Math.round(item.lastMm!) }];
      }),
  );
}
