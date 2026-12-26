import { shortName, type Pack, type PackView } from "@/data/packs";
import { armPoses, poseShort } from "@/lib/armPoses";
import { allPacks, packEntry } from "@/lib/catalog";
import { breastChoices, breastShort } from "@/lib/breastStates";
import { isReconstruction, stepCaseOf, stepFramesOf } from "@/lib/mammaplastySteps";
import { StepTrack } from "@/lib/stepPlayer";

/** One side of a comparison: a view of a pack. */
export type Side = { packId: string; index: number };
/** What the other side shows: a view, or the same one with another shape of the breast or position of the arm. */
export type Other = Side | { breast: string | null } | { pose: string | null };
/** Two sides to be seen together; without `left`, what is on the screen stays there. */
export type Comparison = { id: string; label: string; hint: string; left: Side | null; right: Other };
export type ComparisonGroup = { title: string; items: Comparison[]; /** names of a word or two, that stand in a row */ short?: boolean };

/** stages that do the same with another name in another technique */
const ALIKE = [
  ["pilares", "ponto-t", "round-block"],
  ["areola", "abertura", "enxerto"],
];
const alike = (a: string, b: string) => a === b || ALIKE.some((ids) => ids.includes(a) && ids.includes(b));

/** "Wise com pedículo inferior na ptose grau II: passo a passo" -> "Wise com pedículo inferior", for a list of one degree */
export const techniqueName = (title: string) => packName(title).replace(/ (na ptose grau [IVX]+|em G\d)$/, "");
const packName = (title: string) => title.replace(/: passo a passo$/, "");

/** What a side shows, for its caption: the view, and over it its pack (by its short name) with the shape and the arm, which may be all that differs. */
export function captionOf(pack: Pack | null, view: PackView, breast: string | null, pose: string | null) {
  const { title, detail } = pack ? { detail: undefined, ...shortName(pack) } : { title: "Modo livre", detail: undefined };
  const state = view.surgery ? [detail] : [breastShort(breast), pose && poseShort(pose)];
  // (a grade does not go to the next line without its word)
  return { title: view.title, detail: [title, ...state.map((part) => part?.replace(/ /g, "\u00a0"))].filter(Boolean).join(" · ") };
}

/** the operation a pack goes through from its first view on (a view of the anatomy may show one movement of an operation) */
const surgeryOf = (views: PackView[]) => views[0].surgery?.technique ?? null;
/** key of a technique whatever the degree it is applied to */
const family = (technique: string) => technique.split("-")[0];

/** The view of another operation that shows the same moment: its result, the stage that does the same, or the one nearest in time. */
export function sameMoment(from: PackView, fromViews: PackView[], views: PackView[]) {
  const technique = surgeryOf(views);
  if (!technique || !from.surgery) return -1;
  if (from.surgery.instant) return views.findIndex((view) => view.surgery?.instant);
  // the views that show no new stage (the areolotome) have the same place in the id of the view
  const ending = from.id.split("-passo-")[1];
  const named = ending ? views.findIndex((view) => view.id.split("-passo-")[1] === ending) : -1;
  const frame = stepFramesOf(from.surgery.technique)[from.surgery.frame].id;
  const frames = stepFramesOf(technique);
  const same = views.findIndex((view) => view.surgery && alike(frames[view.surgery.frame].id, frame));
  if (named >= 0 && (same < 0 || views[named].surgery?.frame === views[same].surgery?.frame)) return named;
  if (same >= 0) return same;
  const time = new StepTrack(from.surgery.technique, fromViews).timeOf(from.surgery.frame);
  const track = new StepTrack(technique, views);
  return track.stages.reduce((best, stage) => (Math.abs(track.timeOf(stage.frame) - time) < Math.abs(track.timeOf(best.frame) - time) ? stage : best)).index;
}

/** With what an operation is worth comparing: its beginning with its end, and the same moment of the others. */
function ofOperation(pack: Pack, view: PackView, technique: string): ComparisonGroup[] {
  const result = pack.views.findIndex((item) => item.surgery?.instant);
  const end = result >= 0 ? result : pack.views.length - 1;
  const groups: ComparisonGroup[] = [
    { title: "Esta cirurgia", items: [{ id: "antes-depois", label: "Antes e depois", hint: `${pack.views[0].title} × ${pack.views[end].title}`, left: { packId: pack.id, index: 0 }, right: { packId: pack.id, index: end } }] },
  ];
  const others = allPacks
    .map((entry) => ({ pack: entry.pack, technique: surgeryOf(entry.pack.views) }))
    .filter((item) => item.technique && item.technique !== technique && isReconstruction(item.technique) === isReconstruction(technique))
    .map((item) => ({ ...item, technique: item.technique!, at: sameMoment(view, pack.views, item.pack.views) }))
    .filter((item) => item.at >= 0);
  const side = (item: (typeof others)[number], label: string): Comparison => ({ id: item.technique, label, hint: item.pack.views[item.at].title, left: null, right: { packId: item.pack.id, index: item.at } });
  const beside = others.filter((item) => stepCaseOf(item.technique) === stepCaseOf(technique));
  if (beside.length) groups.push({ title: isReconstruction(technique) ? "Outra cirurgia, no mesmo momento" : "Outra técnica, no mesmo momento", items: beside.map((item) => side(item, techniqueName(item.pack.title))) });
  const degrees = isReconstruction(technique) ? [] : others.filter((item) => family(item.technique) === family(technique) && stepCaseOf(item.technique) !== stepCaseOf(technique));
  if (degrees.length) groups.push({ title: "Esta técnica em outra mama", items: degrees.map((item) => side(item, breastShort(stepCaseOf(item.technique)))) });
  return groups;
}

/** What a view is worth comparing with, as it is seen; without a pack, the whole model of the free mode. */
export function comparisonsOf(packId: string | null, index: number, breast: string | null, pose: string | null): ComparisonGroup[] {
  const pack = packId ? packEntry(packId)?.pack : undefined;
  const view = pack?.views[index];
  if (pack && view?.surgery && surgeryOf(pack.views)) return ofOperation(pack, view, view.surgery.technique);
  const with_ = (id: string, label: string, right: Other): Comparison => ({ id, label, hint: "", left: null, right });
  // (a movement of an operation is on the body it was planned on)
  const groups: ComparisonGroup[] = view?.surgery ? [] : [
    { title: "Outra forma da mama", short: true, items: breastChoices.filter((id) => id !== breast).map((id) => with_(`forma:${id ?? "exame"}`, breastShort(id), { breast: id })) },
    { title: "Outra posição do braço", short: true, items: [null, ...armPoses.map((item) => item.id)].filter((id) => id !== pose).map((id) => with_(`braco:${id ?? "anatomica"}`, poseShort(id), { pose: id })) },
  ];
  const others = pack?.views.flatMap((item, k): Comparison[] => (k === index ? [] : [{ id: item.id, label: item.title, hint: item.breast ? breastShort(item.breast) : "", left: null, right: { packId: pack.id, index: k } }])) ?? [];
  if (others.length) groups.push({ title: "Outra vista deste pack", items: others });
  return groups;
}
