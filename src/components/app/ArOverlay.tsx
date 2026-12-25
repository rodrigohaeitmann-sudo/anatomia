"use client";

import { useEffect, useRef } from "react";
import { anatomyDetails } from "@/data/anatomyDetails";
import { structureNames } from "@/data/nomenclature";
import { shortName } from "@/data/packs";
import { arSizes } from "@/lib/ar";
import { modelStructures } from "@/lib/modelConfig";
import { Btn, Circ, cx, Pick, Seg } from "@/components/ui/kit";
import { Icon } from "@/components/ui/Icon";
import { ViewNav } from "./shared";
import type { ViewerController } from "./useViewerController";

/** a finger that moves less than this (px), for less than this (ms), taps */
const TAP = { px: 9, ms: 450 };
const sizeOf = (scale: number) => arSizes.find((size) => Math.abs(size.scale - scale) < 0.02)?.id ?? null;
/** the size as a person would say it: "45% do tamanho real" */
const spoken = (scale: number) => (sizeOf(scale) === "life" ? "tamanho real" : `${Math.round(scale * 100)}% do tamanho real`);

/** What is drawn over the picture of the camera while the model stands on the table: the way out, the views, and the fingers. */
export function ArOverlay({ ctl }: { ctl: ViewerController }) {
  const { ar } = ctl;
  return (
    <div ref={ar.root} className={cx("fixed inset-0 z-[100] touch-none select-none overflow-hidden", !ar.run && "pointer-events-none invisible")}>
      {ar.run && <OverCamera ctl={ctl} />}
    </div>
  );
}

function OverCamera({ ctl }: { ctl: ViewerController }) {
  const { ar } = ctl;
  const placed = ar.phase === "placed";
  const now = useRef(ctl);
  useEffect(() => {
    now.current = ctl;
  });
  // the fingers are followed over the whole screen but the bars: a turn or a pinch may start on a label, which lies over the model
  useEffect(() => {
    const root = ar.root.current;
    if (!root) return;
    const fingers = new Map<number, { x: number; y: number }>();
    const touch = { x: 0, y: 0, since: 0, moved: false, label: false };
    let pinch = { spread: 1, scale: 1 };
    const spread = () => {
      const [a, b] = [...fingers.values()];
      return Math.max(1, Math.hypot(a.x - b.x, a.y - b.y));
    };
    const onBar = (event: Event) => Boolean((event.target as Element).closest("[data-bar]"));
    const down = (event: PointerEvent) => {
      // (a tap given on to the canvas is an event of the app, not of a finger)
      if (onBar(event) || !event.isTrusted) return;
      fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (fingers.size === 2) pinch = { spread: spread(), scale: now.current.ar.scale };
      Object.assign(touch, { x: event.clientX, y: event.clientY, since: performance.now(), moved: fingers.size > 1, label: Boolean((event.target as Element).closest("button")) });
    };
    const move = (event: PointerEvent) => {
      const last = fingers.get(event.pointerId);
      if (!last) return;
      fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (Math.hypot(event.clientX - touch.x, event.clientY - touch.y) > TAP.px) touch.moved = true;
      const { ar } = now.current;
      if (ar.phase !== "placed" || !touch.moved) return;
      if (fingers.size === 1) ar.control.current?.turn(((event.clientX - last.x) / window.innerWidth) * Math.PI);
      else if (fingers.size === 2) ar.setScale(pinch.scale * (spread() / pinch.spread));
    };
    const up = (event: PointerEvent) => {
      if (!fingers.delete(event.pointerId) || event.type === "pointercancel") return;
      if (touch.moved || touch.label || performance.now() - touch.since > TAP.ms) return;
      const { ar, deselect } = now.current;
      if (ar.phase !== "placed") ar.control.current?.place();
      else {
        deselect();
        ar.control.current?.tap(event.clientX / window.innerWidth, event.clientY / window.innerHeight);
      }
    };
    // (a drag that starts and ends on a label does not press it)
    const click = (event: MouseEvent) => {
      if (touch.moved && !onBar(event)) event.stopPropagation();
    };
    const listening = new AbortController();
    const options = { capture: true, signal: listening.signal };
    root.addEventListener("pointerdown", down, options);
    root.addEventListener("pointermove", move, options);
    root.addEventListener("pointerup", up, options);
    root.addEventListener("pointercancel", up, options);
    root.addEventListener("click", click, options);
    return () => listening.abort();
  }, [ar.root]);
  const structure = ctl.selected ? modelStructures.find((item) => item.id === ctl.selected) : undefined;
  return (
    <>
      <div className="absolute inset-0" />
      <div data-bar className="pointer-events-none absolute inset-x-3.5 top-[calc(env(safe-area-inset-top)+10px)] z-20 flex items-center gap-2.5">
        <Circ icon="x" onClick={ar.stop} label="Fechar a realidade aumentada" className="pointer-events-auto" />
        <div className="min-w-0 flex-1 rounded-full border border-line bg-surface/95 px-4 py-1.5 shadow-glass">
          <div className="truncate text-[14.5px] font-semibold">{ctl.free ? "Modelo completo" : shortName(ctl.pack).title}</div>
          <div className="truncate text-xs text-muted">{placed ? spoken(ar.scale) : "Realidade aumentada"}</div>
        </div>
        {placed && <Circ icon={ctl.labelsHidden ? "eyeOff" : "label"} onClick={ctl.toggleLabels} label={ctl.labelsHidden ? "Mostrar rótulos" : "Ocultar rótulos"} className="pointer-events-auto" />}
      </div>
      <div data-bar className="pointer-events-none absolute inset-x-3.5 bottom-[calc(env(safe-area-inset-bottom)+12px)] z-20 mx-auto flex max-w-[560px] flex-col gap-2.5">
        {!placed && (
          <div className="pointer-events-auto rounded-[22px] border border-line bg-surface px-4 py-3.5 shadow-card" role="status">
            <div className="text-base font-semibold">{ar.phase === "found" ? "Toque para pôr o modelo aqui" : "Procure uma superfície plana"}</div>
            <p className="mt-1 text-[13.5px] leading-snug text-ink-2">{ar.phase === "found" ? "Ele fica onde está o anel, com o lado desta vista virado para você." : "Aponte o celular para uma mesa ou para o chão e mova-o devagar, até aparecer um anel."}</p>
            {ar.phase === "found" && (
              <Btn className="mt-3 h-12" onClick={() => ar.control.current?.place()}>
                Pôr aqui
              </Btn>
            )}
          </div>
        )}
        {placed && structure && (
          <div className="pointer-events-auto flex items-start gap-3 rounded-[20px] border border-line bg-surface px-4 py-3 shadow-card" role="status">
            <span className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: structure.color }} />
            <div className="min-w-0 flex-1">
              <div className="text-[15.5px] font-semibold leading-tight">{structure.label}</div>
              {structureNames[structure.id]?.latin && <div className="text-[12.5px] italic text-muted">{structureNames[structure.id].latin}</div>}
              {anatomyDetails[structure.id] && <p className="mt-1 line-clamp-3 text-[13px] leading-snug text-ink-2">{anatomyDetails[structure.id].summary}</p>}
            </div>
            <Circ icon="x" size={32} iconSize={15} tone="clear" onClick={ctl.deselect} label="Fechar" />
          </div>
        )}
        {placed && !structure && (
          <div className="pointer-events-auto flex flex-wrap items-center justify-center gap-2">
            <Seg size="s" label="Tamanho" options={arSizes.map((size) => ({ value: size.id as string, label: size.label }))} value={sizeOf(ar.scale) ?? ""} onChange={(id) => ar.setScale(arSizes.find((size) => size.id === id)!.scale)} className="min-w-[206px] !bg-surface shadow-glass" />
            <Pick size="s" onClick={() => ar.control.current?.lift()} className="shadow-glass">
              <span className="flex items-center gap-1.5">
                <Icon name="target" size={15} /> Mudar de lugar
              </span>
            </Pick>
          </div>
        )}
        {placed && !ctl.free && !structure && (
          <div className="pointer-events-auto">
            <ViewNav ctl={ctl} />
          </div>
        )}
        {placed && ctl.free && !structure && <p className="mx-auto rounded-full border border-line bg-surface/95 px-4 py-2 text-[13px] text-ink-2 shadow-glass">Arraste para girar, pince para mudar o tamanho, toque para ver o nome</p>}
      </div>
    </>
  );
}
