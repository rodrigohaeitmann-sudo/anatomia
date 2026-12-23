/**
 * Catalogue helpers over the packs (src/data/packs.ts): lookups, covers, search index.
 */
import { mammaplastyTechniques, type MammaplastyTechnique } from "@/data/mammaplasty";
import { landmarkDetails } from "@/data/landmarkDetails";
import { structureNames } from "@/data/nomenclature";
import { allPacks, packFolders, packGroups, type Pack, type PackFolder, type PackGroup, type PackView } from "@/data/packs";
import type { IconName } from "@/components/ui/Icon";
import { layerLandmarks } from "@/lib/anatomyLayers";
import { fold } from "@/lib/text";
import { modelStructures } from "@/lib/modelConfig";

/**
 * Cover of each pack (public/covers). Provisional crops of the renders in docs/img where one exists;
 * packs without a cover get a tile in the colour of their group. Replace or add files here.
 */
const covers: Record<string, string> = {
  "ptose-mamaria": "/covers/ptose-2.jpg",
  "mamoplastia-pitanguy-passo-a-passo": "/covers/passos-pitanguy.jpg",
  "mamoplastia-wise-passo-a-passo": "/covers/passos-wise.jpg",
  "mamoplastia-vertical-passo-a-passo": "/covers/passos-vertical.jpg",
  "vascular-mama": "/covers/irrigacao-0.jpg",
  // reduction mammaplasty by degree of ptosis: the overview and each technique step by step
  "mamoplastia-tecnica-por-grau": "/covers/tecnica-por-grau.jpg",
  ...Object.fromEntries(
    [
      "lejour",
      "periareolar-p1",
      "lejour-p1",
      "pitanguy-p3",
      "wise-p3",
      "vertical-p3",
      "orlando-p3",
      "pitanguy-g3",
      "wise-g3",
      "vertical-g3",
      "orlando-g3",
      "pitanguy-g4",
      "wise-g4",
      "vertical-g4",
      "orlando-g4",
      "thorek-g4",
    ].map((key) => [`mamoplastia-${key}-passo-a-passo`, `/covers/passos-${key}.jpg`]),
  ),
  // mastectomy and the flap reconstructions (src/data/reconstruction.ts)
  "mastectomia-passo-a-passo": "/covers/passos-mastectomia.jpg",
  "grande-dorsal-passo-a-passo": "/covers/passos-grande-dorsal.jpg",
  "tram-passo-a-passo": "/covers/passos-tram.jpg",
};
/** Optional per-view covers (thumbnails in the view list); default: the pack cover. */
const viewCovers: Record<string, string> = {
  "ptose-mamaria/sem-ptose": "/covers/ptose-0.jpg",
  "ptose-mamaria/ptose-1": "/covers/ptose-1.jpg",
  "ptose-mamaria/ptose-2": "/covers/ptose-2.jpg",
  "ptose-mamaria/ptose-3": "/covers/ptose-3.jpg",
  "vascular-mama/ramos-mamarios": "/covers/irrigacao-0.jpg",
  "vascular-mama/septo": "/covers/irrigacao-1.jpg",
  "vascular-mama/inervacao-cap": "/covers/irrigacao-2.jpg",
  "vascular-mama/septo-ptose": "/covers/irrigacao-3.jpg",
  // the overview: the marking of each degree (captured in the app)
  ...Object.fromEntries(["ptose-1", "ptose-2", "ptose-3", "g3", "g4"].map((planCase) => [`mamoplastia-tecnica-por-grau/tecnicas-${planCase}`, `/covers/tecnicas-${planCase}.jpg`])),
};

export const coverOf = (packId: string): string | null => covers[packId] ?? null;
export const viewCoverOf = (packId: string, viewId: string): string | null => viewCovers[`${packId}/${viewId}`] ?? covers[packId] ?? null;

/** Groups of the reduction mammaplasty, one per degree of ptosis (src/data/mammaplasty.ts). */
const mammaplastyShort: Record<string, string> = {
  "mamoplastia-ptose-1": "Redutora: ptose I",
  "mamoplastia-ptose-2": "Redutora: ptose II",
  "mamoplastia-ptose-3": "Redutora: ptose III",
  "mamoplastia-g3": "Redutora: G3",
  "mamoplastia-g4": "Redutora: G4",
};
const mammaplastyIcons = Object.fromEntries(Object.keys(mammaplastyShort).map((id) => [id, "scalpel" as IconName]));
export const groupIcons: Record<string, IconName> = { mama: "heart", ...mammaplastyIcons, "reconstrucao-mamaria": "scalpel", axila: "target", retalhos: "layers", "parede-ombro": "cube" };
export const groupIcon = (groupId: string): IconName => groupIcons[groupId] ?? "book";

/** Short title of each group for filter chips. */
export const groupShort: Record<string, string> = { mama: "Mama", ...mammaplastyShort, "reconstrucao-mamaria": "Reconstrução", axila: "Axila", retalhos: "Retalhos", "parede-ombro": "Parede e ombro" };

export const packEntry = (packId: string) => allPacks.find((entry) => entry.pack.id === packId) ?? null;
export const viewCount = (group: PackGroup) => group.packs.reduce((sum, pack) => sum + pack.views.length, 0);

export type { MammaplastyTechnique, Pack, PackFolder, PackGroup, PackView };
export { allPacks, packFolders, packGroups };

// ---- folders (phones): a folder of groups is one entry of the library; its groups are subfolders -------------------
export const folderById = (id: string | null | undefined) => packFolders.find((folder) => folder.id === id) ?? null;
export const folderOf = (groupId: string | null | undefined) => packFolders.find((folder) => folder.groups.includes(groupId ?? "")) ?? null;
export const groupById = (id: string | null | undefined) => packGroups.find((group) => group.id === id) ?? null;
export const groupsOf = (folder: PackFolder) => folder.groups.map((id) => groupById(id)).filter((group): group is PackGroup => group !== null);
/** Entries of the library on phones, in order: the groups outside folders and each folder where its first group is. */
export type LibraryEntry = { kind: "group"; group: PackGroup } | { kind: "folder"; folder: PackFolder; groups: PackGroup[] };
export const libraryEntries: LibraryEntry[] = packGroups.flatMap((group): LibraryEntry[] => {
  const folder = folderOf(group.id);
  if (!folder) return [{ kind: "group", group }];
  return folder.groups[0] === group.id ? [{ kind: "folder", folder, groups: groupsOf(folder) }] : [];
});
/** The techniques of a group as subfolders (the degrees of the reduction mammaplasty); none for the other groups. */
export const techniquesOf = (groupId: string): MammaplastyTechnique[] => mammaplastyTechniques[groupId] ?? [];
export const folderViewCount = (folder: PackFolder) => groupsOf(folder).reduce((sum, group) => sum + viewCount(group), 0);
export const folderTechniqueCount = (folder: PackFolder) => folder.groups.reduce((sum, id) => sum + techniquesOf(id).length, 0);
/** Whether a group is shown by a library filter (a group id, or a folder id for all of its groups). */
export const inFilter = (group: PackGroup, filter: string | null) => !filter || group.id === filter || folderOf(group.id)?.id === filter;

// ---- search ------------------------------------------------------------------------------------------

/** Views showing each structure (structure lists of the pack views). */
const viewsByStructure = new Map<string, { packId: string; viewIndex: number }[]>();
for (const { pack } of allPacks) {
  pack.views.forEach((view, viewIndex) => {
    for (const id of new Set(view.structures)) viewsByStructure.set(id, [...(viewsByStructure.get(id) ?? []), { packId: pack.id, viewIndex }]);
  });
}
export const viewsOfStructure = (id: string) => viewsByStructure.get(id) ?? [];

export type SearchHit =
  | { kind: "structure"; id: string; title: string; sub: string; group: string; color: string; score: number }
  | { kind: "landmark"; id: string; title: string; sub: string; score: number }
  | { kind: "view"; packId: string; viewIndex: number; title: string; sub: string; score: number }
  | { kind: "pack"; packId: string; title: string; sub: string; score: number };

const searchableStructures = modelStructures.filter((structure) => structure.listed && !structure.plan);

/** Key of a result in a list. */
export const hitKey = (hit: SearchHit) => `${hit.kind}:${hit.kind === "view" ? `${hit.packId}/${hit.viewIndex}` : hit.kind === "pack" ? hit.packId : hit.id}`;

/** Accent-insensitive search over structures and landmarks (by their name in Portuguese, Latin or English), views and
 * packs; prefix matches first. */
export function search(query: string): SearchHit[] {
  const q = fold(query.trim());
  if (q.length < 2) return [];
  const score = (text: string) => {
    const t = fold(text);
    const index = t.indexOf(q);
    if (index < 0) return -1;
    return index === 0 ? 3 : t[index - 1] === " " ? 2 : 1;
  };
  /** the best match among the names of something, and the foreign one that matched better than its label */
  const named = (label: string, names?: { latin?: string; english: string }) => {
    const own = score(label);
    const others = [names?.latin, names?.english].filter((name): name is string => Boolean(name)).map((name) => ({ name, s: score(name) }));
    const best = others.sort((a, b) => b.s - a.s)[0];
    return best && best.s > own ? { s: best.s, by: best.name } : { s: own, by: null };
  };
  const hits: SearchHit[] = [];
  for (const structure of searchableStructures) {
    const { s, by } = named(structure.label, structureNames[structure.id]);
    if (s < 0) continue;
    const count = viewsOfStructure(structure.id).length;
    hits.push({ kind: "structure", id: structure.id, title: structure.label, sub: by ?? `${structure.group}${count ? ` · em ${count} ${count === 1 ? "vista" : "vistas"}` : ""}`, group: structure.group, color: structure.color, score: s });
  }
  for (const item of layerLandmarks) {
    const { s, by } = named(item.name, landmarkDetails[item.id]);
    const bone = score(item.bone);
    if (s < 0 && bone < 0) continue;
    hits.push({ kind: "landmark", id: item.id, title: item.name, sub: by ?? `${item.bone}${item.palpable ? " · palpável" : ""}`, score: s < 0 ? 0 : s });
  }
  for (const { pack } of allPacks) {
    const ps = Math.max(score(pack.title), score(pack.summary) >= 0 ? 0 : -1);
    if (ps >= 0) hits.push({ kind: "pack", packId: pack.id, title: pack.title, sub: `${pack.views.length} vistas`, score: ps });
    pack.views.forEach((view, viewIndex) => {
      const s = score(view.title);
      if (s >= 0) hits.push({ kind: "view", packId: pack.id, viewIndex, title: view.title, sub: `${pack.title} · ${viewIndex + 1}/${pack.views.length}`, score: s });
    });
  }
  return hits.sort((a, b) => b.score - a.score || a.title.localeCompare(b.title, "pt-BR"));
}
