"use client";

import { useMemo } from "react";
import { surgicalSpaces } from "@/data/surgicalSpaces";
import { inkOn } from "@/lib/annotations";
import { allPacks, packEntry } from "@/lib/catalog";
import { hybridTorsoModel, modelStructures } from "@/lib/modelConfig";
import { learned } from "@/lib/quiz";
import { optionKinds, questionIds, type OptionKind } from "@/lib/quizQuestions";
import { FREE_PACK, useNotes, useProgress, useQuizStore, useSettings, type Note, type TextSize } from "@/lib/store";
import { poseShort } from "@/lib/armPoses";
import { breastShort, measurementsOf } from "@/lib/breastStates";
import { stepMeasurements } from "@/lib/mammaplastySteps";
import { relativeDay } from "@/lib/text";
import { isLong, VIEW_ROOM, VIEW_SIZES } from "@/lib/textWidth";
import { Cover } from "@/components/ui/Cover";
import { Icon, type IconName } from "@/components/ui/Icon";
import { Circ, cx, Dots, Lbl, Stat, Switch } from "@/components/ui/kit";
import { StepTimeline } from "./StepTimeline";
import { breastStats } from "./ToolPanels";
import type { ToolId, ViewerController } from "./useViewerController";

export const textSizes: Record<TextSize, string> = { s: "text-[13.5px]", m: "text-[14.5px]", l: "text-[16px]" };
export const presentSizes: Record<TextSize, string> = { s: "text-[16px]", m: "text-[19px]", l: "text-[22px]" };

/** "Continue where I left off": the last guided view, or the first pack for a first visit. */
export function useContinue() {
  const progress = useProgress();
  const notes = useNotes();
  return useMemo(() => {
    const last = progress.last;
    const entry = (last && packEntry(last.packId)) || allPacks[0];
    const index = last && entry.pack.id === last.packId ? Math.max(0, entry.pack.views.findIndex((view) => view.id === last.viewId)) : 0;
    const view = entry.pack.views[index];
    const breast = last ? last.breast : view.breast ?? null;
    const pose = last ? last.pose : view.pose ?? null;
    const noteCount = notes.filter((note) => note.packId === entry.pack.id && note.viewId === view.id).length;
    const meta = [`Forma ${breastShort(breast).toLowerCase()}`, pose ? `braço: ${poseShort(pose).toLowerCase()}` : "braço anatômico", noteCount ? `${noteCount} ${noteCount === 1 ? "anotação sua" : "anotações suas"}` : null].filter(Boolean).join(" · ");
    return { fresh: !last, group: entry.group, pack: entry.pack, view, index, breast, pose, meta };
  }, [progress.last, notes]);
}

/** Questions of a pack (null: of the whole model) and how many were last answered right. */
export function usePractice(packId: string | null) {
  const store = useQuizStore();
  return useMemo(() => {
    const ids = questionIds(packId ? packEntry(packId)?.pack ?? null : null);
    const sum = (count: (kind: OptionKind) => number) => optionKinds.reduce((total, kind) => total + count(kind), 0);
    return { total: sum((kind) => ids[kind].length), known: sum((kind) => learned(kind, ids[kind], store)) };
  }, [packId, store]);
}

/** Views seen in a pack and where the user stopped. */
export function usePackProgress(packId: string) {
  const progress = useProgress();
  const entry = packEntry(packId);
  const seen = progress.visited[packId] ?? [];
  const total = entry?.pack.views.length ?? 0;
  const lastIndex = progress.last?.packId === packId ? entry?.pack.views.findIndex((view) => view.id === progress.last!.viewId) ?? -1 : -1;
  return { seen, count: seen.length, total, percent: total ? Math.round((seen.length / total) * 100) : 0, lastIndex };
}

export function ViewText({ ctl, clamp, className }: { ctl: ViewerController; clamp?: number; className?: string }) {
  const settings = useSettings();
  return (
    <p className={cx("text-pretty leading-normal text-ink-2", textSizes[settings.textSize], className)} style={clamp ? { display: "-webkit-box", WebkitLineClamp: clamp, WebkitBoxOrient: "vertical", overflow: "hidden" } : undefined}>
      {ctl.view.description}
    </p>
  );
}

/** Previous / title with progress dots / next, and the timeline of an operation; after the last view, the self-assessment of the pack. */
export function ViewNav({ ctl, className }: { ctl: ViewerController; className?: string }) {
  const count = ctl.pack.views.length;
  const last = ctl.viewIndex >= count - 1;
  return (
    <div className={cx("rounded-[22px] border border-line bg-surface p-2 shadow-card", className)}>
      <div className="flex items-center gap-2.5">
        <Circ icon="chevL" tone="warm" onClick={ctl.prevView} disabled={ctl.viewIndex === 0} label="Vista anterior" />
        <div className="min-w-0 flex-1 text-center">
          <div className={cx("font-semibold", isLong(ctl.view.title, VIEW_SIZES, VIEW_ROOM) ? "line-clamp-2 text-balance text-sm leading-[1.2] [@media(min-width:460px)]:text-base [@media(min-width:460px)]:leading-[1.2]" : "truncate text-base")}>{ctl.view.title}</div>
          {/* (in an operation the timeline tells how far it is) */}
          {!ctl.steps && (
            <div className="mt-1.5 flex justify-center">
              <Dots count={count} active={ctl.viewIndex} />
            </div>
          )}
        </div>
        <Circ icon={last ? "check" : "chevR"} tone="ink" onClick={last ? () => ctl.openTool("quiz") : ctl.nextView} label={last ? "Autoavaliação do pack" : "Próxima vista"} />
      </div>
      <StepTimeline ctl={ctl} className="mt-1 pr-1" />
    </div>
  );
}

/** Numbered legend of the pins of the view ("Nesta vista"). */
export function ViewLegend({ ctl }: { ctl: ViewerController }) {
  if (!ctl.entries.length) return null;
  return (
    <div>
      <Lbl as="h3" className="mb-2">Nesta vista</Lbl>
      {ctl.entries.map((entry) => {
        const on = ctl.activePin === entry.key;
        return (
          <button key={entry.key} type="button" onClick={() => ctl.pickLegend(entry)} className={cx("flex w-full items-center gap-2.5 border-t border-line-soft py-2 text-left", on && "text-rose-deep")}>
            <span className="grid h-[22px] w-[22px] shrink-0 place-items-center rounded-full text-[11.5px] font-bold" style={on ? { background: "#8A5864", color: inkOn("#8A5864") } : { background: entry.color, color: inkOn(entry.color) }}>
              {entry.number}
            </span>
            <span className="min-w-0 flex-1 text-[14.5px] font-medium leading-snug">
              {entry.text}
              {entry.group && <span className="block text-xs font-normal text-muted">{entry.group}</span>}
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** Measurements of the breast in views about its shape (ptosis), as on the model; in those of an operation, before it, and in its result what is expected beside what there was. */
export function ViewMeasures({ ctl, columns = 2 }: { ctl: ViewerController; columns?: 2 | 4 }) {
  if (!ctl.breastSettled && !ctl.view.breast) return null;
  const { surgery } = ctl.view;
  const result = (surgery?.instant && stepMeasurements(surgery.technique)) || null; // (a reconstruction has none)
  const before = breastStats(result ? result.before : measurementsOf(ctl.breastSettled));
  const stats = result ? breastStats(result.after) : before;
  return (
    <div className={cx("grid gap-3 rounded-2xl bg-surface-alt px-4 py-3.5", columns === 4 ? "grid-cols-4" : "grid-cols-2")}>
      {surgery && <Lbl as="h3" className="col-span-full">{result ? "Resultado esperado" : "Antes da cirurgia"}</Lbl>}
      {stats.map((item, k) => (
        <Stat key={item.label} label={item.label} value={item.value} unit={item.unit} note={result ? `antes, ${before[k].value}` : undefined} size={20} />
      ))}
    </div>
  );
}

/** Everything the view has to say: text, legend, measurements, spatial relations and its structures. */
export function ViewDetails({ ctl, showText = true }: { ctl: ViewerController; showText?: boolean }) {
  const space = surgicalSpaces.find((item) => item.id === ctl.view.space);
  const shown = [...new Set([...ctl.view.structures, ...(space ? [...space.walls.flatMap((wall) => wall.structures), ...space.contents] : [])])].filter((id) => !space?.hide?.includes(id));
  return (
    <div className="flex flex-col gap-5">
      {showText && <ViewText ctl={ctl} />}
      <ViewLegend ctl={ctl} />
      <ViewMeasures ctl={ctl} />
      {(ctl.view.relations.length > 0 || space) && (
        <div>
          <Lbl as="h3" className="mb-2">Relações</Lbl>
          <ul className="flex flex-col gap-2">
            {[...new Set([...ctl.view.relations, ...(space?.pearls ?? [])])].map((item) => (
              <li key={item} className="flex gap-2.5 text-sm leading-[1.45] text-ink-2">
                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-rose" />
                {item}
              </li>
            ))}
          </ul>
        </div>
      )}
      {!ctl.free && (
        <div>
          <Lbl as="h3" className="mb-2">Estruturas nesta vista</Lbl>
          <div className="flex flex-wrap gap-1.5">
            {shown.map((id) => {
              const structure = modelStructures.find((item) => item.id === id);
              if (!structure) return null;
              return (
                <button key={id} type="button" onClick={() => ctl.openDetails(id)} className={cx("flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12.5px] font-medium", id === ctl.selected ? "border-transparent bg-ink text-on-ink" : "border-line bg-surface text-ink-2")}>
                  <span className="h-2 w-2 rounded-full shadow-[inset_0_0_0_1px_rgba(34,28,32,.18)]" style={{ background: structure.color }} />
                  {structure.label}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

/** `closes`: what it turns on is done on the model, not in the menu */
type MoreItem = { id: string; icon: IconName; label: string; sub: string; tool?: ToolId; on?: boolean; toggle?: () => void; closes?: boolean };

/** Panels and switches that do not fit the five tools: palpation, study layers, dissection, single structures, skin, vessels. */
export function moreItems(ctl: ViewerController): MoreItem[] {
  return [
    { id: "palpate", icon: "touch", label: "Palpar", sub: "Toque a pele: osso, marco mais próximo, altura e camadas sob o dedo", on: ctl.study.palpate, toggle: () => ctl.chooseStudy({ ...ctl.study, palpate: !ctl.study.palpate }), closes: true },
    { id: "study", icon: "study", label: "Estudo", sub: "Régua, desenho na pele, marcos ósseos, fibras, linhas de referência e zonas de perfurantes", tool: "study" },
    { id: "quiz", icon: "check", label: "Autoavaliação", sub: "Identificar, relacionar, pôr em ordem, palpar e desenhar, com o seu progresso", tool: "quiz" },
    { id: "dissection", icon: "scalpel", label: "Dissecção", sub: "Profundidade, janelas de pele, rebater estruturas e espaços cirúrgicos", tool: "dissection" },
    { id: "compare", icon: "compare", label: "Comparar", sub: "Antes e depois, duas técnicas ou duas formas da mama lado a lado, com a mesma câmera", tool: "compare" },
    // (a computer has no camera to walk about with; on a phone whose browser cannot, the panel says which one can)
    ...(ctl.compact || (ctl.ar.way && ctl.ar.way !== "none") ? [{ id: "ar", icon: "cube", label: "Realidade aumentada", sub: "Pôr o modelo desta vista sobre a mesa, pela câmera do celular", tool: "ar" } satisfies MoreItem] : []),
    { id: "structures", icon: "layers", label: "Estruturas", sub: "Ligar e desligar cada estrutura do modelo", tool: "structures" },
    { id: "skin", icon: "skin", label: "Pele", sub: "Mostrar a pele (nas vistas de lado, sem os braços)", on: Boolean(ctl.visibility.skin), toggle: () => ctl.toggleStructure("skin") },
    { id: "neuro", icon: "vessel", label: "Vasos e nervos", sub: "Acrescentar os feixes neurovasculares à vista", on: ctl.neuro, toggle: ctl.toggleNeuro },
    { id: "focus", icon: "target", label: "Foco cirúrgico", sub: "Destaca as estruturas da vista e esmaece o resto", on: ctl.viewMode === "surgical", toggle: () => ctl.setViewMode(ctl.viewMode === "surgical" ? "anatomical" : "surgical") },
    { id: "review", icon: "doc", label: "Revisão", sub: "Para especialistas: conferir cada vista e anotar o que corrigir", tool: "review" },
  ];
}

export function MoreList({ ctl, onTool, onClose }: { ctl: ViewerController; onTool: (tool: ToolId) => void; onClose: () => void }) {
  return (
    <div className="flex flex-col">
      {moreItems(ctl).map((item, index) => (
        <div key={item.id} className={cx("flex items-center gap-3 py-3", index > 0 && "border-t border-line-soft")}>
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-rose-tint text-rose-deep">
            <Icon name={item.icon} size={19} />
          </div>
          {item.toggle ? (
            <>
              <div className="min-w-0 flex-1">
                <div className="text-[15.5px] font-semibold">{item.label}</div>
                <div className="text-[13px] leading-snug text-muted">{item.sub}</div>
              </div>
              <Switch
                on={Boolean(item.on)}
                onChange={() => {
                  item.toggle!();
                  if (item.closes) onClose();
                }}
                label={item.label}
              />
            </>
          ) : (
            <button type="button" onClick={() => onTool(item.tool!)} className="flex min-w-0 flex-1 items-center gap-3 text-left">
              <div className="min-w-0 flex-1">
                <div className="text-[15.5px] font-semibold">{item.label}</div>
                <div className="text-[13px] leading-snug text-muted">{item.sub}</div>
              </div>
              <Icon name="chevR" size={17} color="#B6ADB1" />
            </button>
          )}
        </div>
      ))}
    </div>
  );
}

/** What the app is for, in a line, on the two home screens (the rest is in "Sobre o modelo"). */
export function PurposeLine({ onOpen }: { onOpen: () => void }) {
  return (
    <p className="text-[13.5px] leading-relaxed text-muted">
      Atlas de anatomia e cirurgia da mama, para estudo e ensino médico. As figuras são de um modelo anatômico, não de pacientes.{" "}
      <button type="button" onClick={onOpen} className="font-semibold text-ink-2 underline decoration-line underline-offset-4 hover:text-ink">
        Sobre o modelo
      </button>
    </p>
  );
}

/** What the app is for, how it is used, model description, credits and licences. */
export function AboutContent() {
  return (
    <div className="flex flex-col gap-5 text-[14.5px] leading-relaxed text-ink-2">
      <section>
        <Lbl as="h2" className="mb-1.5">Finalidade</Lbl>
        <p>
          Atlas para estudo e ensino da anatomia e da cirurgia da mama, dirigido a quem se forma, ensina ou trabalha em mastologia, cirurgia plástica e áreas próximas: as camadas, os vasos, os nervos e a drenagem, as formas que a mama assume e a sequência das operações.
        </p>
        <p className="mt-2">
          A mama, o tórax e a axila aparecem descobertos porque é sobre a pele que se palpa, se mede e se marca. A pele e as mamas foram segmentadas das imagens de um corpo doado à ciência (Visible Human Project). Nenhuma figura é de paciente, e as operações são
          reconstruções didáticas feitas sobre esse modelo, com os planos e as medidas de cada técnica.
        </p>
      </section>
      <section>
        <Lbl as="h2" className="mb-1.5">Como usar</Lbl>
        <ul className="flex list-disc flex-col gap-1 pl-5">
          <li>Arraste para girar, pince ou role para aproximar, dois dedos (ou botão direito) para deslocar.</li>
          <li>Toque numa estrutura para abrir a ficha. Os pinos numerados são os rótulos da vista.</li>
          <li>No modo guiado as vistas trazem câmera, rótulos e texto prontos; no modo livre o modelo inteiro fica aberto.</li>
        </ul>
      </section>
      <section>
        <Lbl as="h2" className="mb-1.5">Modelo</Lbl>
        <p>
          Modelo híbrido feminino com {(hybridTorsoModel.totalTriangles / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} milhões de triângulos: pele e mamas do Visible Human Female (HRA/NIH); esqueleto, músculos, vasos e nervos do BodyParts3D 4.3 (DBCLS); grande dorsal do
          BodyParts3D 3.0; linfonodos, fáscias, músculos do pescoço e do abdome e alguns nervos do Z-Anatomy. As malhas vêm de exames e atlas publicados. A exceção, marcada como esquemática, são os ramos vasculares e nervosos que entram na mama, o septo
          de Würinger e seus ligamentos, traçados pela literatura sobre marcos das malhas reais.
        </p>
        <p className="mt-2">
          Esqueleto e músculos são de um homem na fonte. Aqui eles foram deformados, todos juntos, para o corpo da doadora da pele, e algumas relações foram corrigidas segundo a literatura. O lado oposto ao operado é a imagem espelhada dele, com menos detalhe.
          A pele da axila é modelada, porque no exame o braço encosta no tórax.
        </p>
      </section>
      <section>
        <Lbl as="h2" className="mb-1.5">Créditos e licenças</Lbl>
        <ul className="flex list-disc flex-col gap-1 pl-5">
          <li>HRA / NIH Visible Human Female — CC BY 4.0</li>
          <li>BodyParts3D, © The Database Center for Life Science</li>
          <li>Z-Anatomy — CC BY-SA 4.0</li>
          <li>Obra derivada distribuída sob CC BY-SA 4.0</li>
        </ul>
      </section>
      <p className="rounded-2xl bg-amber-tint px-4 py-3 text-[13px] text-amber-deep">Conteúdo didático. Textos, zonas e relações devem ser revisados por especialistas antes de uso formal ou clínico.</p>
    </div>
  );
}

/** Where a note lives (pack and view titles), for lists. */
export function noteWhere(note: Note) {
  if (note.packId === FREE_PACK) return { packTitle: "Modo livre", viewTitle: "Modelo completo", groupId: "parede-ombro", index: -1 };
  const entry = packEntry(note.packId);
  const index = entry ? entry.pack.views.findIndex((view) => view.id === note.viewId) : -1;
  return { packTitle: entry?.pack.title ?? note.packId, viewTitle: index >= 0 ? entry!.pack.views[index].title : note.viewId, groupId: entry?.group.id ?? "mama", index };
}

export function NoteCard({ note, onOpen, compact = false }: { note: Note; onOpen: () => void; compact?: boolean }) {
  const where = noteWhere(note);
  const structure = note.structure ? modelStructures.find((item) => item.id === note.structure)?.label : null;
  return (
    <button type="button" onClick={onOpen} className="flex w-full gap-3 rounded-card border border-line bg-surface p-3 text-left shadow-card active:bg-surface-alt">
      <Cover packId={note.packId} groupId={where.groupId} viewId={note.viewId} className={compact ? "h-[72px] w-[64px]" : "h-[84px] w-[72px]"} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <Lbl className="min-w-0 flex-1 truncate text-rose-deep">
            {where.packTitle} · {where.viewTitle}
          </Lbl>
          <span className="shrink-0 text-xs text-muted">{relativeDay(note.updatedAt)}</span>
        </div>
        <p className="mt-1.5 text-[14.5px] leading-[1.4] text-ink" style={{ display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
          {note.text}
        </p>
        {structure && <p className="mt-1 truncate text-xs text-muted">{structure}</p>}
      </div>
    </button>
  );
}
