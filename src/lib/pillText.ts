/**
 * What the pill of a label says. A pill has little room on the picture: a long text is cut to its beginning, the name of
 * the structure, and read whole in the list of the panel. scripts/app/check_views.mjs checks that no pill ends in "…".
 */
import { textWidth } from "./textWidth";

/** width of a text of a pill (px): 13 px letters, 12 on the phone (`compact`) */
export const pillTextWidth = (text: string, compact: boolean) => textWidth(text, compact ? 12 : 13);

/** px of text in a pill; on the phone a longer one would hide the model */
export const MAX_TEXT = 210;
export const MAX_COMPACT_TEXT = 168;

/** the whole text or, where it is too long, its beginning up to one of these ("Zona I: sobre o reto…"), but not up to one inside parentheses */
const pauses = /: | \(|; |, /g;
const closed = (part: string) => part.split("(").length === part.split(")").length;
export function pillText(text: string, compact: boolean, most = compact ? MAX_COMPACT_TEXT : MAX_TEXT) {
  const fits = (part: string) => pillTextWidth(part, compact) <= most;
  if (fits(text)) return text;
  const heads = [...text.matchAll(pauses)].map(({ index }) => text.slice(0, index)).filter((head) => head.length > 3 && closed(head));
  return heads.reverse().find(fits) ?? heads.pop() ?? text;
}
