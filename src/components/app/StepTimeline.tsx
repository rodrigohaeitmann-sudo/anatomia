"use client";

import { useRef, useState, useSyncExternalStore, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import { Circ, cx } from "@/components/ui/kit";
import type { ViewerController } from "./useViewerController";

/** px on either side of a stage where it holds the finger */
const MAGNET = 7;
/** share of a step moved by an arrow key */
const NUDGE = 0.125;

/**
 * The operation as a film: played with a stop at every view, stopped anywhere, or dragged. The finger opens the view of
 * the stage it lies in; between two stages the tissue is on its way to the next one and the labels wait.
 */
export function StepTimeline({ ctl, card = false, className }: { ctl: ViewerController; /** on a card of its own, over the model */ card?: boolean; className?: string }) {
  return ctl.steps ? <Timeline key={ctl.steps.track.technique} steps={ctl.steps} card={card} className={className} /> : null;
}

function Timeline({ steps, card, className }: { steps: NonNullable<ViewerController["steps"]>; card: boolean; className?: string }) {
  const { player, track } = steps;
  const moment = useSyncExternalStore(player.subscribe, player.now, player.now);
  const bar = useRef<HTMLDivElement>(null);
  const [held, setHeld] = useState(false);
  const ready = moment.technique === track.technique;
  const level = ready ? moment.level : steps.frame;
  const time = track.timeOf(level);
  const stage = track.stageAt(level);
  const start = track.timeOf(track.before(stage).frame);
  const done = stage.frame === track.before(stage).frame ? 1 : (time - start) / (track.timeOf(stage.frame) - start);
  const playing = steps.touring || moment.moving;

  const levelUnder = (event: ReactPointerEvent) => {
    const { left, width } = bar.current!.getBoundingClientRect();
    const x = (event.clientX - left) / width;
    const near = track.stages.find((item) => Math.abs(track.timeOf(item.frame) - x) * width <= MAGNET);
    return near ? near.frame : track.levelAt(Math.max(0, Math.min(1, x)));
  };
  const drop = () => {
    if (!held) return;
    setHeld(false);
    steps.settle();
  };
  const onKey = (event: KeyboardEvent) => {
    const stages = track.stages;
    const nudge = (way: 1 | -1) => {
      const near = way > 0 ? (done < 1 ? stage : track.after(stage)) : stage;
      const step = track.timeOf(near.frame) - track.timeOf(track.before(near).frame);
      const goal = time + way * step * NUDGE;
      // (a stage is not jumped over)
      const passed = stages.find((item) => (track.timeOf(item.frame) - time) * way > 1e-6 && (track.timeOf(item.frame) - goal) * way < 1e-6);
      return passed ? passed.frame : track.levelAt(Math.max(0, Math.min(1, goal)));
    };
    const goal = {
      ArrowRight: () => nudge(1),
      ArrowUp: () => nudge(1),
      ArrowLeft: () => nudge(-1),
      ArrowDown: () => nudge(-1),
      Home: () => stages[0].frame,
      End: () => stages[stages.length - 1].frame,
    }[event.key];
    if (!goal || !ready) return;
    // the arrows of the page go from view to view
    event.preventDefault();
    event.stopPropagation();
    steps.seek(goal());
    steps.settle();
  };

  return (
    <div className={cx("flex items-center gap-1.5", card && "glass rounded-full border border-line py-1 pl-1 pr-5 shadow-glass", className)} role="group" aria-label="Animação da cirurgia">
      <Circ icon="again" size={36} iconSize={17} tone={card ? "clear" : "warm"} onClick={steps.replay} disabled={!steps.replayable || !ready} label="Rever este passo" />
      <Circ icon={playing ? "pause" : steps.ended ? "again" : "play"} size={36} iconSize={18} tone="rose" onClick={steps.play} label={playing ? "Pausar" : steps.ended ? "Reproduzir do início" : "Reproduzir a cirurgia"} />
      <div
        ref={bar}
        role="slider"
        tabIndex={0}
        aria-label="Linha do tempo da cirurgia"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(time * 100)}
        aria-valuetext={done < 1 ? `A caminho de ${stage.title}, ${Math.round(done * 100)}%` : stage.title}
        aria-disabled={!ready}
        onKeyDown={onKey}
        // (a mouse or a finger does not leave the focus here, where the arrows and a presenter's remote would stop changing views)
        onMouseDown={(event) => event.preventDefault()}
        onPointerDown={(event) => {
          if (!ready || event.button > 0) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          setHeld(true);
          steps.seek(levelUnder(event));
        }}
        onPointerMove={(event) => held && steps.seek(levelUnder(event))}
        onPointerUp={drop}
        onPointerCancel={drop}
        onLostPointerCapture={drop}
        className={cx("relative ml-2.5 mr-2 h-9 min-w-0 flex-1 touch-none select-none rounded-full outline-none focus-visible:ring-2 focus-visible:ring-rose-deep", ready ? "cursor-pointer" : "opacity-50")}
      >
        <div className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-line" />
        <div className="absolute left-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-rose-deep" style={{ width: `${time * 100}%` }} />
        {track.stages.map((item) => {
          const x = track.timeOf(item.frame);
          return <span key={item.frame} title={item.title} className={cx("absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2", x <= time + 1e-6 ? "border-rose-deep bg-rose-deep" : "border-line bg-surface")} style={{ left: `${x * 100}%` }} />;
        })}
        <span className={cx("absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] border-rose-deep bg-surface shadow-card transition-[width,height]", held ? "h-6 w-6" : "h-[18px] w-[18px]")} style={{ left: `${time * 100}%` }} />
        {held && (
          // the name goes with the finger, and stays on the line
          <span className="pointer-events-none absolute bottom-[38px] whitespace-nowrap rounded-full bg-ink px-3 py-1.5 text-[13px] font-semibold text-on-ink shadow-pop" style={{ left: `${time * 100}%`, transform: `translateX(-${time * 100}%)` }}>
            {stage.title}
          </span>
        )}
      </div>
    </div>
  );
}
