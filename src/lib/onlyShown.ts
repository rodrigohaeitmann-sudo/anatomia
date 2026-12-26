import type { PackView } from "@/data/packs";

/**
 * A view with its emphasis, tints and transparency kept to the structures it shows, and nothing said twice. The views of
 * the sequences are made from common lists, in which each technique has some structures and not others.
 */
export function onlyShown(view: PackView): PackView {
  const structures = [...new Set(view.structures)];
  const shown = new Set(structures);
  const among = (ids?: string[]) => ids?.filter((id) => shown.has(id));
  return {
    ...view,
    structures,
    relations: [...new Set(view.relations)],
    ...(view.focus ? { focus: among(view.focus) } : {}),
    ...(view.solid ? { solid: among(view.solid) } : {}),
    ...(view.translucent ? { translucent: among(view.translucent) } : {}),
    ...(view.tint ? { tint: Object.fromEntries(Object.entries(view.tint).filter(([id]) => shown.has(id))) } : {}),
  };
}
