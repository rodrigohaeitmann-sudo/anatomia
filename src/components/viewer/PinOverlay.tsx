"use client";

import { useRef } from "react";
import { inkOn, type AnnotationEntry } from "@/lib/annotations";
import { maxText, pinText, placePins, type PinRoom } from "@/lib/pinLayout";
import { usePins, type PinStore } from "@/lib/pinStore";

const ink = "#221C20";
const roseDeep = "#8A5864";
/** `sparse`: the names come when a mm of the model takes this many px of the screen (the trunk, some 300), and go below the second */
const NAMED = { come: 0.65, go: 0.5 };
/** opacity of the pins whose point is behind another structure */
const PALE = 0.66;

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
  insets: PinRoom["insets"];
  written?: PinRoom["written"];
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
export function PinOverlay({ store, entries, activePin, onPin, onOpenDetails, onOpenNote, showNames: namesOn, sparse = false, compact = false, width, height, insets, written = [] }: OverlayProps) {
  const pins = usePins(store);
  const large = useRef(true);
  const left = useRef(new Map<string, boolean>());
  if (!width || !height) return null;
  large.current = store.pxPerMm > (large.current ? NAMED.go : NAMED.come);
  const small = sparse && !large.current;
  const showNames = namesOn && !small;
  const shown = small ? pins.filter((pin) => pin.state === "front" || pin.key === activePin) : pins;
  const right = insets.right ?? 0;
  const placed = placePins(shown, entries, { width, height, insets, written }, showNames, compact, activePin, left.current);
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
          const [from, to] = pin.flip ? [pin.x, pin.x + pin.w - 20] : [pin.x + 20, pin.x + pin.w];
          const dotX = pin.slid ? Math.max(from + 14, Math.min(to - 14, pin.ax)) : pin.dot ? (pin.flip ? pin.x + pin.w - 6 : pin.x + 6) : pin.x + pin.w / 2;
          const dotY = pin.slid ? (pin.y > pin.ay ? pin.y + 2 : pin.y + pin.h - 2) : pin.y + pin.h / 2;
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
              data-pin={pin.key}
              data-covered={pin.covered || undefined}
              data-outside={pin.offscreen || undefined}
              style={{ opacity: pin.covered && !isActive ? PALE : undefined, width: pin.w, height: pin.h, left: pin.x, top: pin.y, borderColor: filled ? roseDeep : tone, background: filled ? roseDeep : "#FFFFFF", color: filled ? "#FCF9F6" : "#221C20" }}
            >
              {note ? <PenGlyph size={13} color="#FCF9F6" /> : entry.mark ?? entry.number}
            </button>
          );
        }
        const badge = compact ? 18 : 20;
        const text = pinText(entry, compact);
        return (
          <button
            key={pin.key}
            type="button"
            aria-label={note || text !== entry.text ? spoken(entry) : undefined}
            onClick={press}
            title={pin.offscreen ? "Estrutura fora da área visível" : pin.covered ? `${entry.text} (atrás de outra estrutura)` : entry.text}
            className={`pointer-events-auto absolute flex w-max items-center gap-2 ${pin.flip ? "flex-row-reverse" : ""} ${isActive ? "z-10" : ""}`}
            // the dot sits on the slot's anchor side; the pill grows away from it
            data-pin={pin.key}
            data-covered={pin.covered || undefined}
            data-outside={pin.offscreen || undefined}
            style={{ top: pin.y, height: pin.h, opacity: pin.covered && !isActive ? PALE : undefined, transition: "opacity .2s", ...(pin.flip ? { right: width - (pin.x + pin.w) } : { left: pin.x }) }}
          >
            <span className={`h-3 w-3 shrink-0 rounded-full bg-white ${pin.slid ? "invisible" : ""}`} style={{ border: `2.5px solid ${strong ? roseDeep : tone}`, boxShadow: strong ? "0 0 0 6px #F4E1E5" : "none" }} />
            <span
              className={`flex min-w-0 items-center gap-1.5 rounded-full border font-semibold shadow-pin ${pin.flip ? "flex-row-reverse" : ""} ${compact ? "py-[3px] text-[12px]" : "py-1 text-[13px]"} ${pin.flip ? (compact ? "pl-[9px] pr-[3px]" : "pl-[11px] pr-1") : compact ? "pl-[3px] pr-[9px]" : "pl-1 pr-[11px]"}`}
              style={{ background: strong ? roseDeep : "#FFFFFF", color: strong ? "#FCF9F6" : "#221C20", borderColor: strong ? "transparent" : "#E3D8CB" }}
            >
              <span className="grid shrink-0 place-items-center rounded-full text-[11px] font-bold" style={{ width: badge, height: badge, background: strong ? "#FFFFFF" : tone, color: strong ? roseDeep : inkOn(tone) }}>
                {note ? <PenGlyph size={11} color={roseDeep} /> : entry.mark ?? entry.number}
              </span>
              <span className="truncate" style={{ maxWidth: maxText(entry, compact) }}>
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
