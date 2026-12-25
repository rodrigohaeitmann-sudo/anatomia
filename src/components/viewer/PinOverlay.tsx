"use client";

import { useRef } from "react";
import { inkOn, type AnnotationEntry } from "@/lib/annotations";
import { usePins, type PinStore, type ProjectedPin } from "@/lib/pinStore";

const ink = "#221C20";
const roseDeep = "#8A5864";
const GAP = 4;
const MAX_TEXT = 210;
/** on the phone a longer pill would hide the model */
const MAX_COMPACT_TEXT = 160;
/** the name that answers a question is read whole */
const maxText = (entry: AnnotationEntry, compact: boolean) => (entry.mark ? 330 : compact ? MAX_COMPACT_TEXT : MAX_TEXT);
/** estimated width of a letter (Geist semibold, 12 or 13 px) */
const letter = (compact: boolean) => (compact ? 6.8 : 7.3);

/**
 * Width of a pin with a pill (dot, gap, badge, text), estimated from the text for the declutter. The pill itself takes
 * its natural width.
 */
function pillWidth(text: string, compact: boolean, most: number) {
  const chrome = compact ? 12 + 8 + 2 + 3 + 18 + 6 + 9 : 12 + 8 + 2 + 4 + 20 + 6 + 11;
  return Math.round(Math.min(most, text.length * letter(compact)) + chrome);
}

/** What a pill says: the whole text, or, where it is too long, its beginning up to one of these ("Zona I: sobre o reto…"). */
const pauses = /: | \(|; |, /g;
function pillText(entry: AnnotationEntry, compact: boolean) {
  const { text } = entry;
  if (entry.kind === "note") return text;
  const fits = (part: string) => part.length * letter(compact) <= maxText(entry, compact);
  if (fits(text)) return text;
  const heads = [...text.matchAll(pauses)].map(({ index }) => text.slice(0, index)).filter((head) => head.length > 3);
  return heads.reverse().find(fits) ?? heads.pop() ?? text;
}

type Box = { key: string; ax: number; ay: number; x: number; y: number; w: number; h: number; flip: boolean; offscreen: boolean; dot: boolean; covered: boolean };

/** where a pin may go from its point, the nearest first */
const offsets: [number, number][] = [[0, 0]];
for (const dy of [30, 60, 90, 120]) offsets.push([0, -dy], [0, dy]);
for (const dx of [40, 80]) for (const dy of [0, -30, 30, -60, 60]) offsets.push([dx, dy], [-dx, dy]);
offsets.sort((a, b) => Math.hypot(...a) - Math.hypot(...b));
const DISC = 28;
/** a point this near to the side of the picture is out of it */
const EDGE = 4;
/** room left free round the point of another pin, and how far past the middle a point goes before its pill changes side */
const POINT = 6;
const SWAY = 24;
/** names of the lines, points and zones of the skin: a small tag with a swatch of their colour */
const TAG_H = 21;
const tagWidth = (text: string) => Math.round(text.length * 6.2 + 31);
/** notes keep their pill short: the full text opens on tap */
const NOTE_TEXT = 22;
/** `sparse`: the names come when a mm of the model takes this many px of the screen (the trunk, some 300), and go below the second */
const NAMED = { come: 0.65, go: 0.5 };
/** opacity of the pins whose point is behind another structure */
const PALE = 0.66;

/**
 * Greedy screen-space declutter: each pin (a dot on its anchor and a pill beside it, or a numbered disc) takes the
 * nearest free slot. The pill grows away from the middle of the screen, where the model is, or to the other side where
 * there is no room, and never back over its own anchor; it covers the anchor of another pin only when nothing else is
 * left, and becomes a disc when it finds no room at all. Anchors outside the visible area are held at the edge with a dashed leader, and a pin with no
 * free slot at all is drawn on its anchor. Points on the other side of the body have no pin (unless it is the open one, or
 * the view points at them on purpose);
 * those behind another structure come after the others and are drawn pale. What a question asks for always has its pin.
 * The names of the lines of the skin come last, each at the first of its places that is seen, and only where there is room.
 */
function declutter(pins: ProjectedPin[], entries: Map<string, AnnotationEntry>, width: number, height: number, safe: { top: number; bottom: number; right: number }, names: boolean, compact: boolean, order: string[], active: string | null, left: Map<string, boolean>): Box[] {
  const placed: Box[] = [];
  const minX = 8;
  const maxX = width - safe.right - 8;
  const minY = safe.top + 6;
  const maxY = height - safe.bottom - 6;
  const always = (pin: ProjectedPin) => pin.key === active || Boolean(entries.get(pin.key)?.mark);
  const seen = (pin: ProjectedPin) => pin.state !== "far" || always(pin) || Boolean(entries.get(pin.key)?.behind);
  const isMark = (pin: ProjectedPin) => entries.get(pin.key)?.kind === "mark";
  const later = (pin: ProjectedPin) => (isMark(pin) ? 2 : Number(pin.state !== "front" && !always(pin)));
  const named = new Set<string>();
  const sorted = [...pins]
    .filter((pin) => pin.visible && entries.has(pin.key) && seen(pin) && (pin.state === "front" || !isMark(pin)))
    .sort((a, b) => later(a) - later(b) || order.indexOf(a.key) - order.indexOf(b.key));
  const hit = (a: { x: number; y: number; w: number; h: number }) => placed.some((b) => a.x < b.x + b.w + GAP && b.x < a.x + a.w + GAP && a.y < b.y + b.h + GAP && b.y < a.y + a.h + GAP);
  const points = sorted.filter((pin) => !isMark(pin) && pin.state === "front");
  const hides = (a: { x: number; y: number; w: number; h: number }, own: ProjectedPin) =>
    points.some((pin) => pin !== own && pin.x > a.x - POINT && pin.x < a.x + a.w + POINT && pin.y > a.y - POINT && pin.y < a.y + a.h + POINT);
  const middle = (minX + maxX) / 2;
  for (const pin of sorted) {
    const entry = entries.get(pin.key)!;
    const note = entry.kind === "note";
    const mark = entry.kind === "mark";
    if (mark && (named.has(entry.group!) || pin.x < minX || pin.x > maxX || pin.y < minY || pin.y > maxY)) continue;
    const wantsPill = names || note || mark;
    const pillW = mark ? tagWidth(entry.text) : pillWidth(note ? entry.text.slice(0, NOTE_TEXT) : pillText(entry, compact), compact, maxText(entry, compact));
    const pillH = mark ? TAG_H : compact ? 26 : 28;
    const cx = Math.min(maxX - DISC / 2, Math.max(minX + DISC / 2, pin.x));
    const cy = Math.min(maxY - DISC / 2, Math.max(minY + DISC / 2, pin.y));
    // (under the buttons at the side a point is still seen, between the bars it is not)
    const offscreen = pin.x < EDGE || pin.x > width - EDGE || Math.abs(cy - pin.y) > 1;
    const covered = pin.state !== "front" && !entry.mark;
    if (Math.abs(pin.x - middle) > SWAY || !left.has(pin.key)) left.set(pin.key, pin.x < middle);
    const outwards = left.get(pin.key)!;
    let best: Box | null = null;
    for (const [pill, strict] of mark ? [[true, true]] : wantsPill ? [[true, true], [true, false], [false, true], [false, false]] : [[false, true], [false, false]]) {
      const w = pill ? pillW : DISC;
      const h = pill ? pillH : DISC;
      for (const [dx, dy] of offsets) {
        const x0 = cx + dx;
        const y0 = cy + dy;
        for (const flip of !pill ? [false] : dx ? [dx < 0] : [outwards, !outwards]) {
          // pill: the dot sits on the slot (x0) and the pill extends to the right (or to the left when flipped)
          const x = pill ? (flip ? x0 - w + 6 : x0 - 6) : x0 - w / 2;
          const box = { x, y: y0 - h / 2, w, h };
          if (box.x < minX || box.x + w > maxX || box.y < minY || box.y + h > maxY) continue;
          if (hit(box) || (strict && hides(box, pin))) continue;
          best = { key: pin.key, ax: pin.x, ay: pin.y, ...box, flip, offscreen, dot: pill, covered };
          break;
        }
        if (best) break;
      }
      if (best) break;
    }
    if (mark) {
      if (!best) continue;
      named.add(entry.group!);
    }
    placed.push(best ?? { key: pin.key, ax: pin.x, ay: pin.y, x: cx - DISC / 2, y: cy - DISC / 2, w: DISC, h: DISC, flip: false, offscreen, dot: false, covered });
  }
  return placed;
}

type OverlayProps = {
  store: PinStore;
  entries: Map<string, AnnotationEntry>;
  activePin: string | null;
  onPin: (key: string | null) => void;
  onOpenDetails: (structure: string) => void;
  onOpenNote?: (key: string) => void;
  /** names beside the pins (pills); off: numbered discs, tap to read */
  showNames: boolean;
  /** the model may be small on the screen (on a table, in AR): there the names would hide it, and only the numbers of what is seen stay */
  sparse?: boolean;
  compact?: boolean;
  width: number;
  height: number;
  insets: { top: number; bottom: number; right?: number };
};

function PenGlyph({ size, color }: { size: number; color: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M4 20l1-4L16 5l3 3L8 19z" />
      <path d="M14 7l3 3" />
    </svg>
  );
}

/** what a disc says, which shows only its number; a pill is read as it is */
const spoken = (entry: AnnotationEntry) => (entry.kind === "note" ? `Sua anotação: ${entry.text}` : `${entry.mark ?? entry.number} ${entry.text}`);

/** Pins of the view (MamaFlow style): a dot on the anchor and a pill with the number and the name; the user's notes in rose. */
export function PinOverlay({ store, entries, activePin, onPin, onOpenDetails, onOpenNote, showNames: namesOn, sparse = false, compact = false, width, height, insets }: OverlayProps) {
  const pins = usePins(store);
  const large = useRef(true);
  const left = useRef(new Map<string, boolean>());
  if (!width || !height) return null;
  large.current = store.pxPerMm > (large.current ? NAMED.go : NAMED.come);
  const small = sparse && !large.current;
  const showNames = namesOn && !small;
  const shown = small ? pins.filter((pin) => pin.state === "front" || pin.key === activePin) : pins;
  const order = [...entries.keys()];
  const right = insets.right ?? 0;
  const placed = declutter(shown, entries, width, height, { top: insets.top, bottom: insets.bottom, right }, showNames, compact, order, activePin, left.current);
  const active = placed.find((pin) => pin.key === activePin);
  const activeEntry = activePin ? entries.get(activePin) : undefined;
  const bubbleWidth = Math.min(280, width - right - 24);
  const bubbleLeft = active ? Math.max(12, Math.min(width - right - bubbleWidth - 12, active.x + active.w / 2 - bubbleWidth / 2)) : 0;
  const above = active ? active.y - 10 > insets.top + 90 : true;
  // a pill already shows the name: the bubble only adds the way to the card (or the note text)
  const bubble = active && activeEntry && (!showNames || activeEntry.kind === "note" || activeEntry.structure || activeEntry.group);

  return (
    <div data-pins className="pointer-events-none absolute inset-0 z-[15]">
      <svg className="absolute inset-0 h-full w-full" aria-hidden>
        {placed.map((pin) => {
          const entry = entries.get(pin.key);
          if (!entry) return null;
          const dotX = pin.dot ? (pin.flip ? pin.x + pin.w - 6 : pin.x + 6) : pin.x + pin.w / 2;
          const dotY = pin.y + pin.h / 2;
          if (Math.hypot(dotX - pin.ax, dotY - pin.ay) < 2) return null;
          const color = entry.kind === "note" ? roseDeep : entry.kind === "label" ? ink : entry.color;
          return (
            <g key={pin.key} opacity={pin.covered ? PALE : 1}>
              <line x1={pin.ax} y1={pin.ay} x2={dotX} y2={dotY} stroke={color} strokeOpacity={pin.offscreen ? 0.5 : 0.75} strokeWidth={1.4} strokeDasharray={pin.offscreen || pin.covered ? "4 4" : undefined} />
              {!pin.offscreen && <circle cx={pin.ax} cy={pin.ay} r={3} fill={color} />}
            </g>
          );
        })}
      </svg>
      {placed.map((pin) => {
        const entry = entries.get(pin.key);
        if (!entry) return null;
        if (entry.kind === "mark")
          return (
            <span
              key={pin.key}
              className={`absolute flex w-max items-center gap-1.5 whitespace-nowrap rounded-full border border-line bg-white px-2 text-[11px] font-semibold text-ink shadow-pin ${pin.flip ? "flex-row-reverse" : ""}`}
              style={{ top: pin.y, height: pin.h, ...(pin.flip ? { right: width - (pin.x + pin.w) } : { left: pin.x }) }}
            >
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: entry.color }} />
              {entry.text}
            </span>
          );
        const isActive = pin.key === activePin;
        const note = entry.kind === "note";
        const tone = note ? roseDeep : entry.kind === "label" ? ink : entry.color;
        const strong = isActive || note;
        const press = () => onPin(isActive ? null : pin.key);
        if (!pin.dot) {
          const filled = isActive || note;
          return (
            <button
              key={pin.key}
              type="button"
              aria-label={spoken(entry)}
              onClick={press}
              title={pin.offscreen ? "Fora da área visível" : pin.covered ? `${entry.text} (atrás de outra estrutura)` : entry.text}
              className={`pointer-events-auto absolute grid place-items-center rounded-full border-[2.5px] text-[11px] font-bold shadow-pin transition-transform ${isActive ? "z-10 scale-110" : ""} ${pin.offscreen ? "border-dashed opacity-80" : ""}`}
              data-covered={pin.covered || undefined}
              style={{ opacity: pin.covered && !isActive ? PALE : undefined, width: pin.w, height: pin.h, left: pin.x, top: pin.y, borderColor: filled ? roseDeep : tone, background: filled ? roseDeep : "#FFFFFF", color: filled ? "#FCF9F6" : "#221C20" }}
            >
              {note ? <PenGlyph size={13} color="#FCF9F6" /> : entry.mark ?? entry.number}
            </button>
          );
        }
        const badge = compact ? 18 : 20;
        const text = pillText(entry, compact);
        return (
          <button
            key={pin.key}
            type="button"
            aria-label={note || text !== entry.text ? spoken(entry) : undefined}
            onClick={press}
            title={pin.offscreen ? "Estrutura fora da área visível" : pin.covered ? `${entry.text} (atrás de outra estrutura)` : entry.text}
            className={`pointer-events-auto absolute flex w-max items-center gap-2 ${pin.flip ? "flex-row-reverse" : ""} ${isActive ? "z-10" : ""}`}
            // the dot sits on the slot's anchor side; the pill grows away from it
            data-covered={pin.covered || undefined}
            style={{ top: pin.y, height: pin.h, opacity: pin.covered && !isActive ? PALE : undefined, transition: "opacity .2s", ...(pin.flip ? { right: width - (pin.x + pin.w) } : { left: pin.x }) }}
          >
            <span className="h-3 w-3 shrink-0 rounded-full bg-white" style={{ border: `2.5px solid ${strong ? roseDeep : tone}`, boxShadow: strong ? "0 0 0 6px #F4E1E5" : "none" }} />
            <span
              className={`flex min-w-0 items-center gap-1.5 rounded-full border font-semibold shadow-pin ${pin.flip ? "flex-row-reverse" : ""} ${compact ? "py-[3px] text-[12px]" : "py-1 text-[13px]"} ${pin.flip ? (compact ? "pl-[9px] pr-[3px]" : "pl-[11px] pr-1") : compact ? "pl-[3px] pr-[9px]" : "pl-1 pr-[11px]"}`}
              style={{ background: strong ? roseDeep : "#FFFFFF", color: strong ? "#FCF9F6" : "#221C20", borderColor: strong ? "transparent" : "#E3D8CB" }}
            >
              <span className="grid shrink-0 place-items-center rounded-full text-[11px] font-bold" style={{ width: badge, height: badge, background: strong ? "#FFFFFF" : tone, color: strong ? roseDeep : inkOn(tone) }}>
                {note ? <PenGlyph size={11} color={roseDeep} /> : entry.mark ?? entry.number}
              </span>
              <span className="truncate" style={{ maxWidth: note ? NOTE_TEXT * letter(compact) : maxText(entry, compact) }}>
                {text}
              </span>
            </span>
          </button>
        );
      })}
      {bubble && active && activeEntry && (
        <div
          className="pointer-events-auto absolute z-20 rounded-2xl border border-line bg-surface px-3.5 py-3 text-left text-[13.5px] font-medium leading-snug text-ink shadow-menu"
          style={{ width: "max-content", maxWidth: bubbleWidth, left: bubbleLeft, ...(above ? { bottom: height - (active.y - 8) } : { top: active.y + active.h + 8 }) }}
        >
          {activeEntry.kind === "note" ? (
            <>
              <span className="block text-[10.5px] font-semibold uppercase tracking-[1px] text-rose-deep">Sua anotação</span>
              <span className="mt-1 block whitespace-pre-wrap">{activeEntry.text}</span>
              {onOpenNote && activeEntry.key !== "note:draft" && (
                <button type="button" onClick={() => onOpenNote(activeEntry.key)} className="mt-2 text-[13px] font-semibold text-ink underline decoration-line underline-offset-4">
                  Editar ou apagar
                </button>
              )}
            </>
          ) : (
            <>
              <span className="flex items-start gap-2">
                <span className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: activeEntry.kind === "label" ? ink : activeEntry.color }} />
                <span>
                  {activeEntry.group && <span className="block text-[10.5px] font-semibold uppercase tracking-[1px] text-muted">{activeEntry.group}</span>}
                  {activeEntry.text}
                </span>
              </span>
              {activeEntry.structure && (
                <button type="button" onClick={() => onOpenDetails(activeEntry.structure!)} className="mt-2 text-[13px] font-semibold text-rose-deep">
                  Ver ficha ›
                </button>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
