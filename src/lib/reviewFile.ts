/**
 * What a specialist's review holds and the file it travels in (no browser and no "@/" values here: npm run check reads it).
 */
type Point = [number, number, number];

export type ReviewStatus = "confirmado" | "ajustado" | "incorreto";
export type ReviewEntry = { status: ReviewStatus; point?: Point; comment?: string; by?: string; at: string };

export const aspects = [
  { id: "forma", label: "Forma ou posição" },
  { id: "rotulo", label: "Rótulo" },
  { id: "texto", label: "Texto" },
  { id: "medida", label: "Medida" },
  { id: "aparencia", label: "Aparência" },
] as const;
export type FindingAspect = (typeof aspects)[number]["id"];
export const aspectLabel = Object.fromEntries(aspects.map((item) => [item.id, item.label])) as Record<FindingAspect, string>;

/** open until the model or the text was corrected, or until it is said why it stays as it is */
export type FindingState = "aberto" | "corrigido" | "mantido";
export const findingStateLabel: Record<FindingState, string> = { aberto: "Aberto", corrigido: "Corrigido", mantido: "Mantido como está" };

export type Finding = {
  id: string;
  packId: string;
  viewId: string;
  about: FindingAspect;
  text: string;
  /** point of the model as shown when it was marked, and what it lies on */
  point: Point | null;
  structure: string | null;
  /** shape of the breast and position of the arm the finding was made in */
  breast: string | null;
  pose: string | null;
  by?: string;
  at: string;
  state: FindingState;
  answer?: string;
  answeredAt?: string;
};
export type ReviewedView = { by?: string; at: string };
export type Review = { by: string; landmarks: Record<string, ReviewEntry>; views: Record<string, ReviewedView>; findings: Finding[] };

const KIND = "revisao";
type ReviewFile = { app: "anatomia"; kind: typeof KIND; version: 2; exportedAt: string; model: string; by?: string; packs?: string[]; landmarks: Review["landmarks"]; views: Review["views"]; findings: Finding[] };

/** The review as a file: all of it, or what was said of one pack (the landmarks belong to the model, not to a pack). */
export function reviewFile(review: Review, model: string, packId?: string): string {
  const mine = (key: string) => !packId || key.startsWith(`${packId}/`);
  const file: ReviewFile = {
    app: "anatomia",
    kind: KIND,
    version: 2,
    exportedAt: new Date().toISOString(),
    model,
    ...(review.by.trim() ? { by: review.by.trim() } : {}),
    ...(packId ? { packs: [packId] } : {}),
    landmarks: packId ? {} : review.landmarks,
    views: Object.fromEntries(Object.entries(review.views).filter(([key]) => mine(key))),
    findings: review.findings.filter((item) => !packId || item.packId === packId),
  };
  return JSON.stringify(file, null, 2);
}

const isObject = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown, most = 2000) => (typeof value === "string" ? value.slice(0, most) : undefined);
const date = (value: unknown) => (typeof value === "string" && !Number.isNaN(Date.parse(value)) ? value : undefined);
const point = (value: unknown): Point | undefined => (Array.isArray(value) && value.length === 3 && value.every((v) => typeof v === "number" && Number.isFinite(v)) ? (value as Point) : undefined);
/** ids of landmarks and of views ("pack/view"), as the app writes them */
const isKey = (key: string) => key.length <= 240 && /^[a-z0-9][\w.:/-]*$/i.test(key);
const oneOf = <T extends string>(value: unknown, all: readonly T[]) => all.find((item) => item === value);

function landmarkEntry(value: unknown): ReviewEntry | null {
  if (!isObject(value)) return null;
  const status = oneOf(value.status, ["confirmado", "ajustado", "incorreto"] as const);
  const at = date(value.at);
  if (!status || !at) return null;
  return { status, at, ...(point(value.point) && { point: point(value.point) }), ...(text(value.comment) && { comment: text(value.comment) }), ...(text(value.by, 120) && { by: text(value.by, 120) }) };
}

function findingEntry(value: unknown): Finding | null {
  if (!isObject(value)) return null;
  const id = text(value.id, 60);
  const packId = text(value.packId, 120);
  const viewId = text(value.viewId, 120);
  const about = oneOf(
    value.about,
    aspects.map((item) => item.id),
  );
  const said = text(value.text);
  const at = date(value.at);
  if (!id || !packId || !viewId || !about || !said || !at) return null;
  return {
    id,
    packId,
    viewId,
    about,
    text: said,
    at,
    point: point(value.point) ?? null,
    structure: text(value.structure, 120) ?? null,
    breast: text(value.breast, 60) ?? null,
    pose: text(value.pose, 60) ?? null,
    state: oneOf(value.state, ["aberto", "corrigido", "mantido"] as const) ?? "aberto",
    ...(text(value.by, 120) && { by: text(value.by, 120) }),
    ...(text(value.answer) && { answer: text(value.answer) }),
    ...(date(value.answeredAt) && { answeredAt: date(value.answeredAt) }),
  };
}

const last = (item: { at: string; answeredAt?: string }) => Math.max(Date.parse(item.at), item.answeredAt ? Date.parse(item.answeredAt) : 0);
export type Added = { landmarks: number; views: number; findings: number };

/** What a file adds to a review: what was changed last wins, nothing is ever taken away. */
export function importedReview(current: Review, file: string): { review: Review; added: Added } {
  let read: unknown;
  try {
    read = JSON.parse(file);
  } catch {
    throw new Error("O arquivo não é um JSON válido.");
  }
  // (version 1 held the landmarks alone, under `items`)
  const old = isObject(read) && read.kind === "revisao-camadas";
  if (!isObject(read) || read.app !== "anatomia" || !(old || read.kind === KIND)) throw new Error("O arquivo não é uma revisão exportada por este aplicativo.");
  const added: Added = { landmarks: 0, views: 0, findings: 0 };
  const landmarks = { ...current.landmarks };
  for (const [id, value] of Object.entries(isObject(old ? read.items : read.landmarks) ? ((old ? read.items : read.landmarks) as Record<string, unknown>) : {})) {
    const entry = landmarkEntry(value);
    if (!entry || !isKey(id) || (landmarks[id] && last(landmarks[id]) >= last(entry))) continue;
    landmarks[id] = entry;
    added.landmarks++;
  }
  const views = { ...current.views };
  for (const [key, value] of Object.entries(isObject(read.views) ? read.views : {})) {
    const at = isObject(value) ? date(value.at) : undefined;
    if (!at || !isObject(value) || !isKey(key) || (views[key] && last(views[key]) >= Date.parse(at))) continue;
    views[key] = { at, ...(text(value.by, 120) && { by: text(value.by, 120) }) };
    added.views++;
  }
  const findings = new Map(current.findings.map((item) => [item.id, item]));
  for (const value of Array.isArray(read.findings) ? read.findings : []) {
    const entry = findingEntry(value);
    const known = entry && findings.get(entry.id);
    if (!entry || (known && last(known) >= last(entry))) continue;
    findings.set(entry.id, entry);
    added.findings++;
  }
  return { review: { by: current.by, landmarks, views, findings: [...findings.values()].sort((a, b) => Date.parse(b.at) - Date.parse(a.at)) }, added };
}
