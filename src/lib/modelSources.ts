import manifest from "@/data/hybridTorsoManifest.json";
import type { ModelMeshRecord } from "@/lib/modelConfig";

/** Where the meshes come from, with the licence each source gives (the manifest of the model keeps both). */
export type ModelSource = { id: string; name: string; gives: string; license: string; licenseUrl: string; url?: string };

const described: Record<string, Omit<ModelSource, "id" | "url">> = {
  HRA: {
    name: "Human Reference Atlas (HRA), Visible Human Female, NIH",
    gives: "Pele e glândulas mamárias",
    license: "CC BY 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by/4.0/deed.pt-br",
  },
  "BodyParts3D 4.3": {
    name: "BodyParts3D 4.3, © The Database Center for Life Science",
    gives: "Esqueleto, músculos, vasos e nervos",
    license: "CC BY-SA 2.1 JP (o arquivo oficial hoje informa CC BY 4.0)",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/2.1/jp/deed.en",
  },
  "BodyParts3D 3.0": {
    name: "BodyParts3D 3.0, © The Database Center for Life Science",
    gives: "Grande dorsal",
    license: "CC BY-SA 2.1 JP (o arquivo oficial hoje informa CC BY 4.0)",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/2.1/jp/deed.en",
  },
  "Z-Anatomy": {
    name: "Z-Anatomy",
    gives: "Linfonodos, fáscias, músculos do pescoço e do abdome, alguns nervos e os marcos ósseos",
    license: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0/deed.pt-br",
  },
};

const urls = manifest.sources as Record<string, string>;

/** What this project draws or computes on those meshes: schematic branches, plans of operations, sequences. */
const ownSources = new Set(["Esquemático (literatura)", "Plano cirúrgico (este projeto)", "Reconstrução mamária (este projeto)"]);
const own: ModelSource = {
  id: "projeto",
  name: "Este projeto, sobre as malhas do modelo",
  gives: "Estruturas esquemáticas, planos cirúrgicos e sequências de operações",
  license: "CC BY-SA 4.0, como a obra derivada",
  licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0/deed.pt-br",
};

export const modelSources: ModelSource[] = [...Object.entries(described).map(([id, item]) => ({ id, ...item, url: urls[id]?.split(" ")[0] })), own];
const byId = new Map(modelSources.map((source) => [source.id, source]));
export const sourceOf = (mesh: Pick<ModelMeshRecord, "source">) => byId.get(ownSources.has(mesh.source) ? own.id : mesh.source);

/** Sources of some meshes, most used first. */
export function sourcesOf(meshes: Pick<ModelMeshRecord, "source">[]): { source: ModelSource; meshes: number }[] {
  return modelSources
    .map((source) => ({ source, meshes: meshes.filter((mesh) => sourceOf(mesh) === source).length }))
    .filter((item) => item.meshes > 0)
    .sort((a, b) => b.meshes - a.meshes);
}
