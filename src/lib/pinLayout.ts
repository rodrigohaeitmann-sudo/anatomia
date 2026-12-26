import type { AnnotationEntry } from "./annotations";
import { MAX_COMPACT_TEXT, MAX_TEXT, pillText, pillTextWidth } from "./pillText";
import type { ProjectedPin } from "./pinStore";
import { textWidth } from "./textWidth";

/**
 * Where the labels go on the picture: each is a dot on its point with a pill beside it, which says its name, or a numbered
 * disc where the name has no room. It needs no browser: the size of a pill is worked out from its text.
 */

/** a rectangle of the picture (px) */
export type Area = { x: number; y: number; w: number; h: number };
export type PlacedPin = Area & {
  key: string;
  /** its point */
  ax: number;
  ay: number;
  /** a pill, with the dot at one end (the right one when flipped); if not, a disc */
  dot: boolean;
  flip: boolean;
  /** the pill lies over or under its point, slid to the side: its line goes straight to it, and it has no dot */
  slid?: boolean;
  offscreen: boolean;
  covered: boolean;
};
export type PinRoom = {
  width: number;
  height: number;
  /** what the bars and the buttons of the interface take; `rightUntil`: how far down those at the right go (all the way if not given) */
  insets: { top: number; bottom: number; right?: number; rightUntil?: number };
  /** what the viewer writes over the picture */
  written: Area[];
};

const GAP = 4;
const DISC = 28;
/** a point this near to the side of the picture is out of it */
const EDGE = 4;
/** room left free round the point of another pin, and how far past the middle a point goes before its pill changes side */
const POINT = 6;
/** a line this near to its own point is under the dot, whatever the place of the pill */
const UNDER_DOT = 12;
const SWAY = 24;
/** names of the lines, points and zones of the skin: a small tag with a swatch of their colour */
const TAG_H = 21;
const tagWidth = (text: string) => Math.ceil(textWidth(text, 11)) + 34;
/** a note keeps its pill short (px of text): the full text opens on tap */
const NOTE_TEXT = 155;
/** the name that answers a question is read whole */
const ANSWER_TEXT = 330;

/** px of text in the pill of an entry, at most */
export const maxText = (entry: AnnotationEntry, compact: boolean) => (entry.kind === "note" ? NOTE_TEXT : entry.mark ? ANSWER_TEXT : compact ? MAX_COMPACT_TEXT : MAX_TEXT);
/** what a pill says: a note its own words, a label its text or, where it is long, the beginning of it */
export const pinText = (entry: AnnotationEntry, compact: boolean) => (entry.kind === "note" ? entry.text : pillText(entry.text, compact, maxText(entry, compact)));

/** a pin with a pill: dot, gap, border, badge with its number, gap, text (and a little more than the text needs) */
function pillWidth(entry: AnnotationEntry, compact: boolean) {
  const chrome = compact ? 12 + 8 + 2 + 3 + 18 + 6 + 9 : 12 + 8 + 2 + 4 + 20 + 6 + 11;
  return Math.ceil(Math.min(maxText(entry, compact), pillTextWidth(pinText(entry, compact), compact) + 2)) + chrome;
}

/** where a pin may go from its point, the nearest first */
const offsets: [number, number][] = [[0, 0]];
for (const dy of [30, 60, 90, 120]) offsets.push([0, -dy], [0, dy]);
for (const dx of [40, 80]) for (const dy of [0, -30, 30, -60, 60]) offsets.push([dx, dy], [-dx, dy]);
offsets.sort((a, b) => Math.hypot(...a) - Math.hypot(...b));

/**
 * How a pin may be drawn, the best way first. `clear`: it hides the point of no other pin. `aside`: nor any of the line it
 * names. `slid`: over or under its own point, as far to the side as it needs to fit in the picture (a long name in the
 * middle of a phone).
 */
type Way = { pill: boolean; clear: boolean; aside?: boolean; slid?: boolean };
const AS_NAME_OF_LINE: Way[] = [{ pill: true, clear: true, aside: true }, { pill: true, clear: true, aside: true, slid: true }];
const AS_NAME: Way[] = [{ pill: true, clear: true }, { pill: true, clear: true, slid: true }, { pill: true, clear: false }, { pill: false, clear: true }, { pill: false, clear: false }];
const AS_NUMBER: Way[] = [{ pill: false, clear: true }, { pill: false, clear: false }];
const AS_TAG: Way[] = [{ pill: true, clear: true }];

/**
 * Greedy screen-space declutter: each pin takes the nearest free slot. The pill grows away from the middle of the screen,
 * where the model is, or to the other side where there is no room, and never back over its own anchor, nor over the line it
 * names while there is another place; it covers the anchor of another pin only when nothing else is left, and becomes a
 * disc when it finds no room at all. Anchors outside the visible area are held at the edge with a dashed leader, and a pin
 * with no free slot at all is drawn on its anchor.
 * Points on the other side of the body have no pin (unless it is the open one, or the view points at them on purpose);
 * those behind another structure come after the others and are drawn pale. All of them keep off what is written over the
 * picture (the caption of a step, the names of zones). What a question asks for always has its pin.
 * The names of the lines of the skin come last, each at the first of its places that is seen, and only where there is room.
 *
 * `left` remembers on which side of the middle each pin is.
 */
export function placePins(pins: ProjectedPin[], entries: Map<string, AnnotationEntry>, { width, height, insets, written }: PinRoom, names: boolean, compact: boolean, active: string | null, left: Map<string, boolean>): PlacedPin[] {
  const { right = 0, rightUntil } = insets;
  const placed: PlacedPin[] = [];
  const taken = right && rightUntil !== undefined ? [...written, { x: width - right, y: insets.top, w: right, h: rightUntil - insets.top }] : written;
  const minX = 8;
  const maxX = width - (rightUntil === undefined ? right : 0) - 8;
  const minY = insets.top + 6;
  const maxY = height - insets.bottom - 6;
  const middle = (minX + maxX) / 2;
  const order = [...entries.keys()];
  const always = (pin: ProjectedPin) => pin.key === active || Boolean(entries.get(pin.key)?.mark);
  const seen = (pin: ProjectedPin) => pin.state !== "far" || always(pin) || Boolean(entries.get(pin.key)?.behind);
  const isMark = (pin: ProjectedPin) => entries.get(pin.key)?.kind === "mark";
  const later = (pin: ProjectedPin) => (isMark(pin) ? 2 : Number(pin.state !== "front" && !always(pin)));
  const named = new Set<string>();
  const sorted = [...pins]
    .filter((pin) => pin.visible && entries.has(pin.key) && seen(pin) && (pin.state === "front" || !isMark(pin)))
    .sort((a, b) => later(a) - later(b) || order.indexOf(a.key) - order.indexOf(b.key));
  const meets = (a: Area) => (b: Area) => a.x < b.x + b.w + GAP && b.x < a.x + a.w + GAP && a.y < b.y + b.h + GAP && b.y < a.y + a.h + GAP;
  const hit = (a: Area) => placed.some(meets(a)) || taken.some(meets(a));
  const points = sorted.filter((pin) => !isMark(pin) && pin.state === "front");
  const hides = (a: Area, own: ProjectedPin) => points.some((pin) => pin !== own && pin.x > a.x - POINT && pin.x < a.x + a.w + POINT && pin.y > a.y - POINT && pin.y < a.y + a.h + POINT);
  for (const pin of sorted) {
    const entry = entries.get(pin.key)!;
    const mark = entry.kind === "mark";
    if (mark && (named.has(entry.group!) || pin.x < minX || pin.x > maxX || pin.y < minY || pin.y > maxY)) continue;
    const pillW = mark ? tagWidth(entry.text) : pillWidth(entry, compact);
    const pillH = mark ? TAG_H : compact ? 26 : 28;
    const cx = Math.min(maxX - DISC / 2, Math.max(minX + DISC / 2, pin.x));
    const cy = Math.min(maxY - DISC / 2, Math.max(minY + DISC / 2, pin.y));
    // (under the buttons at the side a point is still seen, between the bars it is not)
    const offscreen = pin.x < EDGE || pin.x > width - EDGE || Math.abs(cy - pin.y) > 1;
    const covered = pin.state !== "front" && !entry.mark;
    if (Math.abs(pin.x - middle) > SWAY || !left.has(pin.key)) left.set(pin.key, pin.x < middle);
    const outwards = left.get(pin.key)!;
    const course = pin.course?.filter(([x, y]) => Math.hypot(x - pin.x, y - pin.y) > UNDER_DOT) ?? [];
    const slot = ({ pill, clear, aside, slid }: Way): PlacedPin | null => {
      const [w, h] = pill ? [pillW, pillH] : [DISC, DISC];
      for (const [dx, dy] of offsets) {
        if (slid && (dx || !dy)) continue;
        const x0 = cx + dx;
        for (const flip of !pill ? [false] : dx ? [dx < 0] : [outwards, !outwards]) {
          // pill: the dot sits on the slot (x0) and the pill extends to the right (or to the left when flipped)
          const beside = pill ? (flip ? x0 - w + 6 : x0 - 6) : x0 - w / 2;
          const x = slid ? Math.max(minX, Math.min(maxX - w, beside)) : beside;
          const box = { x, y: cy + dy - h / 2, w, h };
          if (box.x < minX || box.x + w > maxX || box.y < minY || box.y + h > maxY) continue;
          if (hit(box) || (clear && hides(box, pin)) || (aside && course.some(([px, py]) => px > box.x && px < box.x + w && py > box.y && py < box.y + h))) continue;
          return { key: pin.key, ax: pin.x, ay: pin.y, ...box, flip, offscreen, dot: pill, covered, slid };
        }
      }
      return null;
    };
    let best: PlacedPin | null = null;
    for (const way of mark ? AS_TAG : names || entry.kind === "note" ? [...(course.length ? AS_NAME_OF_LINE : []), ...AS_NAME] : AS_NUMBER) if ((best = slot(way))) break;
    if (mark) {
      if (!best) continue;
      named.add(entry.group!);
    }
    placed.push(best ?? { key: pin.key, ax: pin.x, ay: pin.y, x: cx - DISC / 2, y: cy - DISC / 2, w: DISC, h: DISC, flip: false, offscreen, dot: false, covered });
  }
  return placed;
}
