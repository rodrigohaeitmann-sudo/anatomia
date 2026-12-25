"use client";

import { useEffect, useRef, useState, type RefObject } from "react";
import { Cover } from "@/components/ui/Cover";
import { typing, useDialog, usePanelFocus } from "@/components/ui/focus";
import { Icon } from "@/components/ui/Icon";
import { Btn, Circ, cx, Empty, Lbl, ModeToggle, ToolButton } from "@/components/ui/kit";
import { dockTools, modeOptions, toolBadge } from "../mobile/MobileViewer";
import { ArOverlay } from "../ArOverlay";
import type { AppNav } from "../nav";
import { isPrompting, ViewerPrompts } from "../Prompts";
import { QuestionCard } from "../QuestionCard";
import { MoreList, NoteCard, ViewDetails, usePackProgress, usePractice } from "../shared";
import { StepTimeline } from "../StepTimeline";
import { LandmarkCard, StructureCard } from "../StructureCard";
import { ToolBody } from "../ToolBody";
import { toolMeta } from "../ToolPanels";
import type { ViewerController } from "../useViewerController";

/** Keyboard of the viewer: ← → views, space plays an operation, L labels, A note, P palpation, G ruler, D pen (Ctrl+Z takes a line back), C comparison, R centre, F focus, Esc closes; in a question, 1 to 9 choose and Enter goes on. */
function useViewerKeys(ctl: ViewerController, setFocus: (update: (on: boolean) => boolean) => void) {
  const latest = useRef(ctl);
  latest.current = ctl;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const c = latest.current;
      if (c.drawing && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
        c.undoStroke();
        event.preventDefault();
        return;
      }
      // (with Shift the arrows turn the model)
      if (typing(event.target) || event.metaKey || event.ctrlKey || event.altKey || (event.shiftKey && event.key.startsWith("Arrow"))) return;
      if (c.quiz?.question) {
        if (/^[1-9]$/.test(event.key)) {
          c.chooseOption(Number(event.key) - 1);
          event.preventDefault();
          return;
        }
        // (a focused button answers to Enter by itself)
        if (event.key === "Enter" && !(event.target instanceof HTMLButtonElement)) {
          if (c.quiz.result) c.nextQuiz();
          else c.checkOrder();
          event.preventDefault();
          return;
        }
        // the card of a structure lies over the question
        if (event.key === "Escape" && c.selected) {
          c.deselect();
          return;
        }
      }
      switch (event.key) {
        case "ArrowRight":
          if (!c.free) c.nextView();
          break;
        case "ArrowLeft":
          if (!c.free) c.prevView();
          break;
        case " ":
          // (a focused button answers to it by itself)
          if (!c.steps || event.target instanceof HTMLButtonElement) return;
          c.steps.play();
          break;
        case "l":
        case "L":
          c.toggleLabels();
          break;
        case "a":
        case "A":
          if (c.tool !== "note") c.openTool("note");
          break;
        case "p":
        case "P":
          c.chooseStudy({ ...c.study, palpate: !c.study.palpate });
          break;
        case "g":
        case "G":
          c.chooseStudy({ ...c.study, ruler: !c.study.ruler });
          break;
        case "d":
        case "D":
          if (c.drawing) c.leaveTools();
          else c.startDrawing(null);
          break;
        case "c":
        case "C":
          c.openTool("compare");
          break;
        case "r":
        case "R":
          c.resetCamera();
          break;
        case "f":
        case "F":
          setFocus((on) => !on);
          break;
        case "Escape":
          if (c.tool === "note") c.cancelNote();
          else if (c.leaveTools()) break;
          else if (c.tool && !c.free) c.setTool(null);
          else if (c.selected || c.selectedLandmark) c.deselect();
          else if (c.comparing) c.stopComparing();
          else setFocus(() => false);
          break;
        default:
          return;
      }
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setFocus]);
}

function TopBar({ ctl, nav, menu, onMenu }: { ctl: ViewerController; nav: AppNav; menu: boolean; onMenu: (open: boolean) => void }) {
  const box = useDialog(menu, () => onMenu(false));
  return (
    <header className="relative z-40 flex h-[60px] shrink-0 items-center gap-3.5 border-b border-line bg-surface px-5">
      <button type="button" onClick={() => (ctl.free ? nav.go({ name: "home" }) : nav.go({ name: "library", group: ctl.group.id }))} className="min-w-0 truncate text-sm text-muted hover:text-ink narrow:max-w-[170px]">
        {ctl.free ? "Modo livre" : ctl.group.title}
      </button>
      <Icon name="chevR" size={14} color="#B6ADB1" />
      <h1 className="min-w-0 truncate text-base font-semibold" title={ctl.free ? undefined : ctl.pack.title}>{ctl.free ? "Modelo completo" : ctl.pack.title}</h1>
      <div className="flex-1" />
      <ModeToggle options={modeOptions} value={ctl.mode} onChange={ctl.setMode} className="shrink-0 [&>button]:px-4 [&>button]:py-[7px] [&>button]:text-[13.5px]" />
      <Btn variant="ghost" full={false} leading="present" className="h-10 shrink-0 gap-2 whitespace-nowrap px-3.5 text-sm" onClick={() => nav.present(true)}>
        Modo aula
      </Btn>
      <Circ icon="more" size={40} onClick={() => onMenu(!menu)} label="Mais ferramentas" opens={menu} />
      {menu && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => onMenu(false)} aria-hidden />
          <div ref={box} tabIndex={-1} className="absolute right-5 top-[56px] z-40 max-h-[calc(100vh-72px)] w-[360px] overflow-y-auto rounded-[18px] border border-line bg-surface px-4 py-2 shadow-menu outline-none" role="dialog" aria-label="Mais ferramentas">
            <MoreList
              ctl={ctl}
              onClose={() => onMenu(false)}
              onTool={(tool) => {
                ctl.setTool(tool);
                onMenu(false);
              }}
            />
            <button type="button" onClick={() => nav.go({ name: "profile" })} className="flex w-full items-center gap-3 border-t border-line-soft py-3 text-left text-[14.5px] font-semibold">
              <Icon name="info" size={19} color="#8A5864" />
              Sobre o modelo e créditos
            </button>
          </div>
        </>
      )}
    </header>
  );
}

/** `box`: takes the focus when the tool that stood in its place closes and what opened it is gone. */
function ViewList({ ctl, box }: { ctl: ViewerController; box: RefObject<HTMLElement> }) {
  // the current view stays in sight, however long the list is
  const current = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    current.current?.scrollIntoView({ block: "nearest" }); // (it returns a promise in new browsers: never from an effect)
  }, [ctl.viewIndex]);
  const progress = usePackProgress(ctl.pack.id);
  const practice = usePractice(ctl.pack.id);
  const noteCount = ctl.viewNotes.length;
  return (
    <aside ref={box} tabIndex={-1} aria-label="Vistas do pack" className="flex w-[280px] shrink-0 flex-col border-r border-line bg-surface outline-none narrow:w-[236px]">
      <div className="px-[18px] pb-3 pt-[18px]">
        <Lbl as="h2">
          {ctl.pack.views.length} vistas · {progress.count} já {progress.count === 1 ? "vista" : "vistas"}
        </Lbl>
      </div>
      <div className="flex flex-col overflow-y-auto pb-4">
        {ctl.pack.views.map((view, index) => {
          const here = index === ctl.viewIndex;
          const seen = progress.seen.includes(view.id);
          return (
            <button key={view.id} ref={here ? current : undefined} type="button" onClick={() => ctl.setViewIndex(index)} aria-current={here ? "step" : undefined} className={cx("mx-2 flex items-center gap-3 rounded-[14px] px-3.5 py-[9px] text-left transition-colors", here ? "bg-warm" : "hover:bg-surface-alt")}>
              <Cover packId={ctl.pack.id} groupId={ctl.group.id} viewId={view.id} className="h-[52px] w-[52px]" rounded="rounded-[11px]" />
              <span className="min-w-0 flex-1">
                <span className={cx("block text-[14.5px] leading-snug", here ? "font-semibold" : "font-medium")}>{view.title}</span>
                <span className={cx("block text-xs", here ? "text-ink-2" : "text-muted")}>{here ? `Atual${noteCount ? ` · ${noteCount} ${noteCount === 1 ? "nota" : "notas"}` : ""}` : `Vista ${index + 1}`}</span>
              </span>
              {seen && !here && (
                <>
                  <Icon name="check" size={16} stroke={2} color="#3F5E51" />
                  <span className="sr-only">já vista</span>
                </>
              )}
            </button>
          );
        })}
      </div>
      <button type="button" onClick={() => ctl.openTool("quiz")} aria-pressed={ctl.tool === "quiz"} className="mt-auto flex shrink-0 items-center gap-3 border-t border-line-soft px-[22px] py-3.5 text-left transition-colors hover:bg-surface-alt">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-sage-tint text-sage-deep">
          <Icon name="check" size={17} stroke={2} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[14.5px] font-semibold leading-snug">Autoavaliação</span>
          <span className="block text-xs text-muted">
            {practice.known} de {practice.total} certas
          </span>
        </span>
        <Icon name="chevR" size={15} color="#B6ADB1" />
      </button>
    </aside>
  );
}

function ViewInfo({ ctl }: { ctl: ViewerController }) {
  const next = ctl.pack.views[ctl.viewIndex + 1];
  return (
    <>
      <div className="flex flex-col gap-4 overflow-y-auto px-6 pb-4 pt-[22px]">
        <div>
          <Lbl className="text-rose-deep">
            Vista {ctl.viewIndex + 1} de {ctl.pack.views.length}
          </Lbl>
          <h2 className="mt-1 text-[28px] font-semibold leading-tight tracking-[-0.8px]">{ctl.view.title}</h2>
        </div>
        <ViewDetails ctl={ctl} />
      </div>
      <div className="mt-auto shrink-0 border-t border-line-soft px-6 pb-4 pt-3.5">
        <div className="flex gap-2.5">
          <Btn variant="warm" full={false} className="h-12 w-14" onClick={ctl.prevView} disabled={ctl.viewIndex === 0} aria-label="Vista anterior">
            <Icon name="arrowL" size={19} />
          </Btn>
          <Btn icon={next ? "arrowR" : "check"} className="h-12 min-w-0 text-[15px]" onClick={next ? ctl.nextView : () => ctl.openTool("quiz")}>
            <span className="truncate">{next ? next.title : "Autoavaliação do pack"}</span>
          </Btn>
        </div>
        <div className="mt-2.5 text-center text-[12.5px] text-muted">← → vistas{ctl.steps ? " · espaço reproduz" : ""} · L rótulos · A anotar · P palpar · G régua · D desenhar · C comparar · Shift + setas giram</div>
      </div>
    </>
  );
}

function FreeHint({ ctl, nav }: { ctl: ViewerController; nav: AppNav }) {
  return (
    <div className="flex flex-1 flex-col overflow-y-auto">
      <Empty icon="cube" title="Toque em uma estrutura" sub="A ficha abre aqui: origem, inserção, inervação, irrigação, relações e relevância cirúrgica. Use as ferramentas à esquerda para camadas, corte, forma e braço." />
      {ctl.viewNotes.length > 0 && (
        <div className="flex flex-col gap-3 px-6 pb-6">
          <Lbl as="h2">Suas notas no modo livre</Lbl>
          {ctl.viewNotes.map((note) => (
            <NoteCard key={note.id} note={note} compact onOpen={() => nav.openNote(note)} />
          ))}
        </div>
      )}
    </div>
  );
}

/** Header (eyebrow, title, action, close) and body of the open tool. */
function ToolFrame({ ctl, closable = true }: { ctl: ViewerController; closable?: boolean }) {
  const meta = toolMeta(ctl);
  if (!meta) return null;
  return (
    <>
      <div className="flex shrink-0 items-center gap-3 px-5 pb-1 pt-4">
        <div className="min-w-0 flex-1">
          <Lbl className="text-rose-deep">{meta.eyebrow}</Lbl>
          <h2 className="mt-0.5 text-lg font-semibold leading-tight tracking-[-0.3px]">{meta.title}</h2>
        </div>
        {meta.action && (
          <button type="button" onClick={meta.action.run} className="shrink-0 text-sm font-semibold text-ink-2 hover:text-ink">
            {meta.action.label}
          </button>
        )}
        {closable && <Circ icon="x" size={34} iconSize={16} onClick={() => (ctl.tool === "note" ? ctl.cancelNote() : ctl.setTool(null))} label="Fechar ferramenta" />}
      </div>
      <div className="min-h-0 overflow-y-auto px-5 pb-5 pt-3">
        <ToolBody ctl={ctl} wide />
      </div>
    </>
  );
}

/** Desktop viewer, "three panels" layout: views or the open tool | model with its dock | view text or anatomical card. */
export function WebViewer({ ctl, nav }: { ctl: ViewerController; nav: AppNav }) {
  const [focus, setFocus] = useState(false);
  const [menu, setMenu] = useState(false);
  useViewerKeys(ctl, setFocus);
  const card = Boolean(ctl.selected || ctl.selectedLandmark);
  // a question with options takes the column of the view, whose text would answer it
  const question = ctl.quiz?.question && !focus ? ctl.quiz : null;
  /** the operation of the view as a film, over the dock */
  const timeline = Boolean(ctl.steps) && !question && !isPrompting(ctl);
  const toolBox = usePanelFocus<HTMLElement>(ctl.free ? null : ctl.tool);
  const side = usePanelFocus<HTMLElement>(card ? `${ctl.selectedLandmark ?? ctl.selected}` : question ? question.question?.id ?? "pergunta" : null);
  // the free mode keeps a tool in its left column (Camadas by default)
  useEffect(() => {
    if (ctl.free && !ctl.tool) ctl.setTool("layers");
  }, [ctl, ctl.free, ctl.tool]);

  return (
    <div className="flex min-w-0 flex-1 flex-col">
      <TopBar ctl={ctl} nav={nav} menu={menu} onMenu={setMenu} />
      <div className="flex min-h-0 flex-1">
        {ctl.free ? (
          !focus && (
            <aside aria-label="Ferramentas" className="flex w-[300px] shrink-0 flex-col border-r border-line bg-surface">
              <div className="grid shrink-0 grid-cols-5 gap-0.5 border-b border-line-soft px-2 py-2">
                {dockTools.map((item) => (
                  <ToolButton key={item.id} icon={item.icon} label={item.label} on={ctl.tool === item.id || (item.id === "layers" && ctl.tool === "structures")} badge={toolBadge(ctl, item.id)} onClick={() => (item.id === "note" ? ctl.openTool("note") : ctl.setTool(item.id))} />
                ))}
              </div>
              <div className="flex min-h-0 flex-1 flex-col">
                <ToolFrame ctl={ctl} closable={ctl.tool !== "layers"} />
              </div>
            </aside>
          )
        ) : ctl.tool ? (
          // beside the model, never over what it changes, also in focus; closed, the list of the views comes back
          <aside ref={toolBox} tabIndex={-1} aria-label={toolMeta(ctl)?.title} className="flex w-[300px] shrink-0 flex-col border-r border-line bg-surface outline-none narrow:w-[272px]">
            <ToolFrame ctl={ctl} />
          </aside>
        ) : (
          !focus && <ViewList ctl={ctl} box={toolBox} />
        )}
        <main className="relative min-w-0 flex-1">
          {ctl.renderViewer("desktop", { top: 0, bottom: ctl.free ? 16 : timeline ? 140 : 92, right: 72 })}
          {timeline && <StepTimeline ctl={ctl} card className="absolute inset-x-[18px] bottom-[86px] z-20 mx-auto max-w-[560px]" />}
          <div className="absolute right-[18px] top-[18px] z-20 flex flex-col gap-2">
            <Circ icon="rotate" tone="glass" size={40} iconSize={18} onClick={ctl.resetCamera} label="Centralizar o modelo (R)" />
            <Circ icon={ctl.labelsHidden ? "eyeOff" : "label"} tone="glass" size={40} iconSize={18} onClick={ctl.toggleLabels} label={ctl.labelsHidden ? "Mostrar rótulos (L)" : "Ocultar rótulos (L)"} />
            <Circ icon={focus ? "collapse" : "expand"} tone="glass" size={40} iconSize={18} onClick={() => setFocus((on) => !on)} label={focus ? "Mostrar painéis (F)" : "Foco no modelo (F)"} />
          </div>
          {!question && <ViewerPrompts ctl={ctl} className={cx("absolute inset-x-[18px] mx-auto max-w-[520px]", ctl.free ? "bottom-[18px]" : "bottom-[86px]")} />}
          {!ctl.free && (
            <nav aria-label="Ferramentas" className="absolute bottom-[18px] left-1/2 z-20 flex -translate-x-1/2 gap-0.5 rounded-[18px] border border-line bg-surface p-[5px] shadow-card">
              {dockTools.map((item) => (
                <ToolButton key={item.id} row="dock" icon={item.icon} label={item.label} on={ctl.tool === item.id || (item.id === "layers" && ctl.tool === "structures")} badge={toolBadge(ctl, item.id)} onClick={() => ctl.openTool(item.id)} />
              ))}
            </nav>
          )}
        </main>
        {!focus && (
          <aside ref={side} tabIndex={-1} aria-label={card ? "Ficha anatômica" : question ? "Pergunta" : "Vista"} className="flex w-[360px] shrink-0 flex-col border-l border-line bg-surface outline-none narrow:w-[320px]">
            {card ? (
              <div className="overflow-y-auto px-6 pb-6 pt-[22px]">{ctl.selectedLandmark ? <LandmarkCard key={ctl.selectedLandmark} ctl={ctl} /> : <StructureCard key={`${ctl.selected}`} ctl={ctl} variant="panel" />}</div>
            ) : question ? (
              <QuestionCard ctl={ctl} quiz={question} panel className="overflow-y-auto" />
            ) : ctl.free ? (
              <FreeHint ctl={ctl} nav={nav} />
            ) : (
              <ViewInfo ctl={ctl} />
            )}
          </aside>
        )}
      </div>
      <ArOverlay ctl={ctl} />
    </div>
  );
}
