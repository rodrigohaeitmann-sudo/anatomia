/**
 * What can be drawn on the skin and compared (docs/plano-revisao-modelos.md, 4.3): the lines a surgeon finds on the body
 * before marking, and the marking of each operation, in the view of its pack that shows it.
 */
import type { Pack } from "@/data/packs";
import { skinMarkings } from "@/lib/anatomyLayers";
import { modelMeshes, modelStructures, type Landmark } from "@/lib/modelConfig";

export type DrawingReference = {
  id: string;
  label: string;
  /** how it is found on the patient */
  hint: string;
  /** a line of the body (src/data/anatomyLayers.json), and the side it is seen from (model axes) */
  line?: { marking: string; from: Landmark };
  /** the lines of a marking, by the mesh each one is; `structure` is what shows them */
  marking?: { structure: string; meshes: { name: string; label: string }[]; view: number };
};

const onBody: Record<string, { hint: string; from: Landmark }> = {
  "sulco-inframamario": { from: [-0.25, -0.35, 1], hint: "A prega em que a pele da mama encontra a do tórax, de um lado ao outro da base." },
  "linha-hemiclavicular": { from: [-0.15, 0, 1], hint: "Do ponto médio da clavícula, na vertical, até o rebordo costal." },
  "linha-esternal": { from: [0, 0, 1], hint: "No meio do esterno, da incisura jugular ao processo xifoide." },
  clavicula: { from: [-0.3, 0.45, 1], hint: "Da articulação esternoclavicular ao acrômio: palpa-se em toda a extensão." },
  "prega-axilar-anterior": { from: [-0.6, 0.05, 1], hint: "Borda inferolateral do peitoral maior, da prega axilar à margem lateral da mama: o músculo salta quando a mão empurra o quadril." },
  "borda-grande-dorsal": { from: [-1, 0, -0.25], hint: "Da prega axilar posterior à crista ilíaca: o músculo salta quando o braço aduz contra resistência." },
  "margem-medial-escapula": { from: [-0.15, 0.1, -1], hint: "Do ângulo superior ao inferior da escápula, paralela à coluna, com o braço ao lado do corpo." },
};

/** Lines of the body, the same in every pack. */
export const bodyReferences: DrawingReference[] = Object.entries(onBody).flatMap(([id, { hint, from }]) => {
  const item = skinMarkings.find((marking) => marking.id === id);
  return item ? [{ id: `linha:${id}`, label: item.label.replace(/ \(.*\)$/, ""), hint, line: { marking: id, from } }] : [];
});

const structureById = new Map(modelStructures.map((item) => [item.id, item]));
const meshByName = new Map(modelMeshes.map((item) => [item.name, item]));
/** names of the lines of the markings, by what the plan calls them */
const lineNames: Record<string, string> = {
  fechadura: "abertura da aréola",
  cúpula: "cúpula sobre a aréola",
  anel: "anel externo",
  sulco: "sulco inframamário",
  "ramo medial": "ramo medial",
  "ramo lateral": "ramo lateral",
  "horizontal medial": "linha horizontal medial",
  "horizontal lateral": "linha horizontal lateral",
};
const reconstructions: Record<string, { label: string; line: string; hint: string }> = {
  "recon-marking-mastectomia": { label: "Elipse da mastectomia", line: "elipse", hint: "Elipse transversa em volta do complexo areolopapilar, oblíqua para a axila." },
  "recon-marking-grande-dorsal": { label: "Fuso do grande dorsal", line: "fuso", hint: "Fuso horizontal na linha do sutiã, sobre o músculo, abaixo do ângulo da escápula." },
  "recon-marking-tram": { label: "Elipse do TRAM", line: "elipse e umbigo", hint: "Elipse transversa do abdome inferior: de um flanco ao outro, do umbigo à prega suprapúbica. O umbigo fica: marque também a volta dele." },
};

/** The marking of the operation of a pack: in the first view that shows one. */
export function markingOf(pack: Pack): DrawingReference | null {
  for (const [view, { structures }] of pack.views.entries()) {
    const id = structures.find((item) => /^(mamo|recon)-marking-/.test(item));
    const structure = id && structureById.get(id);
    if (!structure) continue;
    const names = structure.meshNames.filter((name) => !/_ponto_/.test(name));
    const told = reconstructions[structure.id];
    return {
      id: structure.id,
      label: told?.label ?? structure.label,
      hint: told?.hint ?? "As linhas da pele, na mama em pé: nova aréola, ramos e sulco.",
      marking: {
        structure: structure.id,
        view,
        meshes: names.map((name) => ({ name, label: told?.line ?? lineNames[meshByName.get(name)?.sourceName.split(": ")[1] ?? ""] ?? structure.label })),
      },
    };
  }
  return null;
}

/** What can be drawn in a pack (null: on the whole model). In the steps of an operation, its own marking. */
export function drawingReferences(pack: Pack | null): DrawingReference[] {
  const marking = pack && markingOf(pack);
  if (!marking) return bodyReferences;
  return pack.views[marking.marking!.view].surgery ? [marking] : [marking, ...bodyReferences];
}
