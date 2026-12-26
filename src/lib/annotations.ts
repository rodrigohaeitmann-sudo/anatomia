import type { PackView } from "@/data/packs";
import type { SurgicalSpace, SpaceWall } from "@/data/surgicalSpaces";

export const labelColor = "#221C20";
/** Of the walls of a space: none of them the red, blue, yellow or green of vessels, nerves and lymph nodes, and apart for colour-blind eyes too. */
const wallColors = ["#00899b", "#7a5bd0", "#f090b8", "#e08a1f"];
export const wallColor = (wall: SpaceWall, index: number) => wall.color ?? wallColors[index % wallColors.length];

const linear = (value: number) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
/** The number on a coloured disc: light on the dark colours, dark on the light ones. */
export const inkOn = (color: string) =>
  [0.2126, 0.7152, 0.0722].reduce((sum, share, i) => sum + share * linear(parseInt(color.slice(1 + 2 * i, 3 + 2 * i), 16) / 255), 0) > 0.25 ? labelColor : "#FCF9F6";

export type AnnotationEntry = {
  /** stable key shared by the 3D pin and the legend row */
  key: string;
  number: number;
  text: string;
  color: string;
  /** "mark": the name of a line, a point or a zone drawn on the skin; it has no number, and `group` tells the candidate places of one name */
  kind: "label" | "edge" | "wall" | "note" | "mark";
  /** structure to select when the entry is tapped */
  structure?: string;
  /** heading the entry belongs to (zone title / space name) */
  group?: string;
  /** shown on the pin in place of the number: the question mark of an exercise */
  mark?: string;
  /** what it points at is behind something on purpose (PackLabel.behind): it has its pin although nothing of it is seen */
  behind?: boolean;
};

/** What a question of the self-assessment is about: a hue that no tissue of the model has. */
export const askedColor = "#16b4dd";

/**
 * Every annotation of a view, numbered once, so the pins drawn on the model and the legend shown in
 * the panel always agree: view labels first, then zone limits, then the walls of the active space.
 */
export function viewAnnotations(view: PackView, space: SurgicalSpace | null): AnnotationEntry[] {
  const entries: AnnotationEntry[] = [];
  const push = (entry: Omit<AnnotationEntry, "number">) => entries.push({ ...entry, number: entries.length + 1 });
  view.labels?.forEach((label, index) => push({ key: `label:${index}`, text: label.text, color: labelColor, kind: "label", structure: label.structure, behind: label.behind }));
  view.zones?.forEach((zone, zoneIndex) =>
    zone.edgeLabels?.forEach((text, edgeIndex) => text && push({ key: `zone:${zoneIndex}:${edgeIndex}`, text, color: zone.color, kind: "edge", group: zone.label })),
  );
  space?.walls.forEach((wall, index) => push({ key: `wall:${index}`, text: wall.label, color: wallColor(wall, index), kind: "wall", structure: wall.structures[0], group: space.label }));
  return entries;
}

export type LabelMode = "pins" | "names" | "hidden";
export const labelModeCaption: Record<LabelMode, string> = { pins: "Pinos", names: "Nomes", hidden: "Ocultos" };
export const nextLabelMode: Record<LabelMode, LabelMode> = { pins: "names", names: "hidden", hidden: "pins" };
