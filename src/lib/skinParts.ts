/**
 * The skin of the model in parts (docs/plano-revisao-modelos.md, 1.1): the trunk, both arms and, on the operated side,
 * the two faces of the axilla, which lie against each other while the arm hangs and part when it is raised. Where the
 * scanned body ends (neck, thighs) and where an arm is not shown, a flat face closes the skin, as in a mannequin.
 */
import type { PackView, ViewOrientation } from "@/data/packs";
import type { ModelMeshRecord } from "@/lib/modelConfig";

export const TRUNK_SKIN = "skin";
export const ARM_SKIN = "arm-skin";
export const SKIN_CLOSURES = "skin-closures";

/**
 * The skin of the arms goes with that of the trunk where it is seen from the front or from behind, and in the arm
 * positions; from the side the hanging arm would cover the breast, the axilla and the back that are being studied, and
 * the trunk is drawn closed at the shoulder instead.
 */
const armsFrom = new Set<ViewOrientation>(["anterior", "frontal", "inferior", "posterior"]);
export const showsArms = (view: PackView, pose: string | null) => Boolean(pose) || armsFrom.has(view.orientation);

export type SkinPart = "trunk" | "arm" | "axilla-chest" | "axilla-arm" | "end" | "armhole";

/** Part of the skin a mesh is, or null when it is not skin of the body (the steps of the operations have their own). */
export function skinPartOf(record: ModelMeshRecord): SkinPart | null {
  if (record.structure === TRUNK_SKIN) return "trunk";
  if (record.structure === ARM_SKIN) return record.name.includes("axilla") ? (record.name.endsWith("chest") ? "axilla-chest" : "axilla-arm") : "arm";
  if (record.structure === SKIN_CLOSURES) return record.name.includes("armhole") ? "armhole" : "end";
  return null;
}

/** The skin of the operations is stored with its triangles looking into the body, unlike the scanned one and the areolas. */
export const looksInward = (record: ModelMeshRecord) => record.tissue === "skin" && (record.structure.startsWith("mamo-step-") || record.structure.startsWith("recon-"));

export type SkinShown = {
  trunk: boolean;
  arms: boolean;
  /** the skin of the trunk is opaque and has no window: only then its ends are closed */
  closed: boolean;
  /** the arm is off its resting place (or on its way) */
  posed: boolean;
};

export function skinPartShown(part: SkinPart, { trunk, arms, closed, posed }: SkinShown): boolean {
  if (part === "trunk") return trunk;
  if (part === "arm") return arms;
  if (part === "axilla-arm") return arms && posed;
  if (part === "axilla-chest") return arms && trunk && posed;
  return part === "end" ? closed : closed && !arms;
}

/**
 * Above this height the open border of the trunk skin is the neck, below the other the thighs; between them it is the
 * line where the arms join (mm, model space, rest).
 */
export const NECK_ABOVE_MM = 190;
export const THIGHS_BELOW_MM = -440;
/** height of the flat faces that close the thighs */
export const THIGHS_CUT_MM = -498;
export const isArmLine = (yMm: number) => yMm < NECK_ABOVE_MM && yMm > THIGHS_BELOW_MM;
