"use client";

import { useEffect, useRef, useState } from "react";
import { stretchSummary } from "@/lib/armPoseSummary";
import { armPoseById, armPoses } from "@/lib/armPoses";
import { atLevel, betweenNipples, breastChoices, breastShort, breastStateById, habitusOf, measurementsOf } from "@/lib/breastStates";
import { modelStructures } from "@/lib/modelConfig";
import { deleteNote } from "@/lib/store";
import { hiddenByLayer } from "@/lib/viewerTypes";
import { onGroupKeys } from "@/components/ui/focus";
import { Icon } from "@/components/ui/Icon";
import { Btn, cx, Lbl, Pick, Stat, Switch, toneOfGroup } from "@/components/ui/kit";
import { layerGroups, type LayerPreset, type ViewerController } from "./useViewerController";

const cm = (mm: number) => (mm / 10).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const signed = (n: number) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(Math.round(n))}`;

/** Measurements of the operated breast, as measured on the deformed model (build_breast.py) or on the result of an operation (build_mammaplasty_steps.py). */
export function breastStats(m: { nippleToFoldMm: number; notchToNippleMm: number; nippleToFoldSkinMm: number; volumeMl: number }) {
  return [
    { label: "Mamilo × sulco", value: signed(m.nippleToFoldMm), unit: "mm" },
    { label: "Fúrcula–mamilo", value: cm(m.notchToNippleMm), unit: "cm" },
    { label: "Mamilo–sulco", value: cm(m.nippleToFoldSkinMm), unit: "cm" },
    { label: "Volume", value: String(Math.round(m.volumeMl / 10) * 10), unit: "mL" },
  ];
}

/** The same with the two distances across the chest: what the tape is laid for before a mammaplasty. */
const allStats = (state: string | null) => {
  const [nipple, notch, fold, volume] = breastStats(measurementsOf(state));
  return [nipple, notch, fold, { label: "Linha média–mamilo", value: cm(measurementsOf(state).nippleToMidlineMm), unit: "cm" }, { label: "Mamilo–mamilo", value: cm(betweenNipples(state)), unit: "cm" }, volume];
};

// ---- Forma da mama ---------------------------------------------------------------------------------------

export function ShapePanel({ ctl, columns = 3 }: { ctl: ViewerController; columns?: 2 | 3 }) {
  const state = ctl.breast;
  const active = state ? breastStateById.get(state) : undefined;
  const settled = ctl.breastSettled === state;
  const stats = allStats(settled ? state : ctl.breastSettled);
  const measured = measurementsOf(settled ? state : ctl.breastSettled);
  const regnault = measured.regnault;
  // what a reduction to the breast this state aims at would remove: the hypertrophy grade (Berrocal Revueltas)
  const reduction = measured.berrocal ? `Redução a ${measured.reductionToMl} mL: ≈ ${measured.reductionG} g, hipertrofia ${measured.berrocal} de Berrocal.` : null;
  // the large states come with obesity: the trunk widens with them (build_habitus.py)
  const habitus = habitusOf(settled ? state : ctl.breastSettled);
  const habitusText = habitus ? `Tronco com obesidade: cintura ${cm(habitus.waistGainMm)} cm maior que a do modelo.` : null;
  return (
    <div className="flex flex-col gap-3.5">
      <div className="flex flex-wrap gap-2">
        {breastChoices.map((id) => (
          <Pick key={id ?? "exame"} size="s" on={state === id} disabled={Boolean(ctl.breastLock) && state !== id} onClick={() => ctl.chooseBreast(id)} title={id ? breastStateById.get(id)?.label : "Mama do modelo, sem ptose"}>
            {breastShort(id).replace(/^Ptose /, "Grau ")}
          </Pick>
        ))}
      </div>
      {ctl.breastLock && <p className="rounded-2xl bg-rose-bg px-3.5 py-2.5 text-[13px] font-medium leading-snug text-rose-deep">{ctl.breastLock}</p>}
      <div className={cx("grid gap-x-3 gap-y-3 rounded-2xl bg-surface-alt px-3.5 py-3", columns === 2 ? "grid-cols-2" : "grid-cols-3")}>
        {stats.map((item) => (
          <Stat key={item.label} label={item.label} value={item.value} unit={item.unit} size={20} />
        ))}
      </div>
      <p className="text-[13.5px] leading-normal text-ink-2">
        {!settled && <span className="font-semibold text-ink">Ajustando a forma… </span>}
        {active ? active.description : "Mama como no exame de origem (Visible Human Female): mamilo acima do sulco inframamário. É mais baixa e lateral que a descrita nos livros: compare com a Referência."}
        {!active?.shift && measured.nippleLevel && measured.foldLevel && <span> No tórax, o mamilo fica na altura {atLevel(measured.nippleLevel, "d")} e o sulco, na altura {atLevel(measured.foldLevel, "d")}.</span>}
        <span className="text-muted"> Regnault: {regnault}. Fúrcula–mamilo e mamilo–sulco ao longo da pele; as outras distâncias, em linha reta.</span>
        {reduction && <span className="text-muted"> {reduction}</span>}
        {habitusText && <span className="text-muted"> {habitusText}</span>}
      </p>
    </div>
  );
}

// ---- Posição do braço ------------------------------------------------------------------------------------

const poseTiles = [{ id: null as string | null, degrees: "0°", name: "Anatômica" }, ...armPoses.map((pose) => ({ id: pose.id as string | null, degrees: `${pose.elevation}°`, name: pose.short.replace(/ \d+°$/, "") }))];

/** First sentences of a description, as short facts. */
const facts = (text: string, count: number) =>
  text
    .split(/(?<=\.)\s+/)
    .map((item) => item.trim().replace(/\.$/, ""))
    .filter(Boolean)
    .slice(0, count);

export function ArmPanel({ ctl, factCount = 2, columns = 4 }: { ctl: ViewerController; factCount?: number; columns?: 2 | 4 }) {
  const pose = ctl.armPose;
  const active = pose ? armPoseById.get(pose) : undefined;
  const summary = ctl.poseSettled && ctl.poseSettled === pose ? stretchSummary(ctl.poseSettled, 4) : [];
  return (
    <div className="flex flex-col gap-3.5">
      <div className={cx("grid gap-2", columns === 2 ? "grid-cols-2" : "grid-cols-4")} role="radiogroup" aria-label="Posição do braço" onKeyDown={onGroupKeys}>
        {poseTiles.map((tile) => {
          const on = tile.id === pose;
          return (
            <button
              key={tile.id ?? "anatomica"}
              type="button"
              role="radio"
              aria-checked={on}
              tabIndex={on ? 0 : -1}
              onClick={() => ctl.choosePose(tile.id)}
              className={cx("rounded-2xl px-1.5 py-3 text-center transition-colors", on ? "bg-ink text-on-ink" : "border border-line-soft bg-surface-alt text-ink active:bg-warm")}
            >
              <div className="text-lg font-semibold">{tile.degrees}</div>
              <div className="mt-[3px] truncate text-[11.5px] opacity-80">{tile.name}</div>
            </button>
          );
        })}
      </div>
      <div className="text-[13px] text-muted">{active ? active.label : "Braço ao lado do corpo, um pouco afastado, como no exame de origem"}</div>
      {active && (
        <ul className="flex flex-col gap-2">
          {facts(active.description, factCount).map((fact) => (
            <li key={fact} className="flex gap-2.5 text-sm leading-[1.45] text-ink-2">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-rose" />
              {fact}
            </li>
          ))}
        </ul>
      )}
      {summary.length > 0 && (
        <p className="text-[12.5px] leading-snug text-muted">
          No modelo:{" "}
          {summary.map((item, index) => (
            <span key={item.label}>
              {index > 0 ? " · " : ""}
              {item.label} <span className={item.change > 0 ? "font-semibold text-sage-deep" : "font-semibold text-amber-deep"}>{item.change > 0 ? `+${item.change}` : item.change}%</span>
            </span>
          ))}
        </p>
      )}
      {active && <p className="text-[12px] leading-snug text-muted">Pele, músculos, vasos e nervos acompanham a posição. É um modelo geométrico, sem força nem contração, e ainda não foi conferido com imagem de um braço levantado.</p>}
    </div>
  );
}

// ---- Camadas ---------------------------------------------------------------------------------------------

const presets: { id: LayerPreset; label: string }[] = [
  { id: "all", label: "Pele → osso" },
  { id: "breast", label: "Só a mama" },
  { id: "neuro", label: "Neurovascular" },
];

export function LayersPanel({ ctl, onStructures }: { ctl: ViewerController; onStructures?: () => void }) {
  const hidden = hiddenByLayer(ctl.dissection.layer);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        {presets.map((preset) => (
          <Pick key={preset.id} size="s" onClick={() => ctl.applyPreset(preset.id)}>
            {preset.label}
          </Pick>
        ))}
      </div>
      <div className="flex flex-col">
        {layerGroups.map((entry) => {
          const ids = entry.ids.filter(ctl.allowed);
          if (!ids.length) return null;
          const shown = ids.filter((id) => ctl.visibility[id] && !hidden.has(id)).length;
          const on = shown > 0;
          const translucentSkin = entry.group === "Superfície" && on;
          return (
            <div key={entry.group} className="flex items-center gap-3 border-t border-line-soft py-[9px]">
              <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: toneOfGroup(entry.group), opacity: on ? 1 : 0.35 }} />
              <div className={cx("min-w-0 flex-1 text-[15.5px] font-semibold", on ? "text-ink" : "text-muted")}>
                {entry.name}
                <span className="text-[13.5px] font-normal text-muted">
                  {" "}
                  · {shown} de {ids.length}
                  {translucentSkin ? " · translúcida" : ""}
                </span>
              </div>
              <Switch on={on} onChange={(next) => ctl.setGroupShown(entry.group, next)} label={`Mostrar ${entry.name}`} />
            </div>
          );
        })}
      </div>
      {ctl.dissection.layer > 0 && (
        <p className="rounded-2xl bg-amber-tint px-3.5 py-2.5 text-[13px] leading-snug text-amber-deep">
          Dissecção ativa: algumas camadas estão removidas.{" "}
          <button type="button" className="font-semibold underline underline-offset-2" onClick={() => ctl.setDissection({ ...ctl.dissection, layer: 0 })}>
            Restaurar
          </button>
        </p>
      )}
      {onStructures && (
        <button type="button" onClick={onStructures} className="flex items-center justify-between rounded-2xl border border-line px-4 py-3 text-left text-[14.5px] font-semibold text-ink active:bg-surface-alt">
          Escolher estrutura por estrutura
          <Icon name="chevR" size={17} color="#B6ADB1" />
        </button>
      )}
    </div>
  );
}

/** While a tool waits for a tap on the model, its panel keeps out of the way: what to do and the way back, nothing else. */
export function TapPrompt({ text, back, onBack }: { text: string; back: string; onBack: () => void }) {
  return (
    <div className="flex items-center gap-2.5 rounded-2xl bg-rose-bg px-3.5 py-2.5 text-[13.5px] leading-snug text-rose-deep">
      <Icon name="pin" size={18} />
      <span className="flex-1" role="status">
        {text}
      </span>
      <button type="button" onClick={onBack} className="shrink-0 font-semibold text-ink underline underline-offset-2">
        {back}
      </button>
    </div>
  );
}

// ---- Anotar ----------------------------------------------------------------------------------------------

export function NotePanel({ ctl }: { ctl: ViewerController }) {
  const draft = ctl.draft;
  const area = useRef<HTMLTextAreaElement>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  useEffect(() => setConfirmDelete(false), [draft?.id]);
  if (!draft) return null;
  if (draft.awaitingPoint) return <TapPrompt text="Toque no modelo para marcar o ponto da nota." back={draft.point ? "Voltar" : "Sem ponto"} onBack={() => ctl.setDraft({ ...draft, awaitingPoint: false })} />;
  const pointMode = Boolean(draft.point);
  const structureLabel = draft.structure ? modelStructures.find((item) => item.id === draft.structure)?.label : null;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-2">
        {[
          { id: "point", label: "Ponto", icon: "pin" as const, on: pointMode },
          { id: "text", label: "Texto", icon: "label" as const, on: !pointMode },
        ].map((kind) => (
          <button
            key={kind.id}
            type="button"
            aria-pressed={kind.on}
            onClick={() => ctl.setDraft({ ...draft, awaitingPoint: kind.id === "point" && !draft.point, point: kind.id === "point" ? draft.point : null })}
            className={cx("flex items-center gap-[7px] rounded-full border px-3.5 py-2.5 text-sm font-semibold transition-colors", kind.on ? "border-transparent bg-ink text-on-ink" : "border-line bg-surface text-ink")}
          >
            <Icon name={kind.icon} size={17} />
            {kind.label}
          </button>
        ))}
      </div>
      {draft.point && (
        <div className="flex items-center gap-2.5 rounded-2xl bg-surface-alt px-3.5 py-2.5 text-[13.5px] leading-snug text-ink-2">
          <Icon name="pin" size={18} />
          <span className="flex-1">{`Ponto marcado${structureLabel ? ` em ${structureLabel}` : ""}.`}</span>
          <button type="button" onClick={() => ctl.setDraft({ ...draft, awaitingPoint: true })} className="shrink-0 font-semibold text-ink underline underline-offset-2">
            Mudar
          </button>
        </div>
      )}
      <textarea
        ref={area}
        value={draft.text}
        onChange={(event) => ctl.setDraft({ ...draft, text: event.target.value })}
        placeholder="Escreva sua nota (fica presa a esta vista)"
        rows={3}
        maxLength={600}
        className="min-h-[76px] w-full resize-none rounded-2xl border border-line bg-surface px-3.5 py-3 text-[15px] leading-[1.45] text-ink outline-none placeholder:text-muted focus:border-ink"
      />
      <div className="flex gap-2.5">
        {draft.id && (
          <Btn
            variant="danger"
            full={false}
            className="h-[50px] px-4 text-[15px]"
            onClick={() => {
              if (!confirmDelete) {
                setConfirmDelete(true);
                return;
              }
              deleteNote(draft.id!);
              ctl.cancelNote();
            }}
          >
            {confirmDelete ? "Confirmar" : <Icon name="trash" size={19} />}
          </Btn>
        )}
        <Btn variant="ghost" className="h-[50px] text-[15px]" onClick={ctl.cancelNote}>
          Cancelar
        </Btn>
        <Btn className="h-[50px] text-[15px]" disabled={!draft.text.trim()} onClick={ctl.saveNote}>
          {draft.id ? "Salvar" : "Salvar nota"}
        </Btn>
      </div>
    </div>
  );
}

/** Eyebrow, title and header action of each tool (shared by the phone panel and the desktop popover). */
export function toolMeta(ctl: ViewerController): { eyebrow: string; title: string; action?: { label: string; run: () => void } } | null {
  switch (ctl.tool) {
    case "layers":
      return { eyebrow: "Ferramenta", title: "Camadas", action: { label: "Redefinir", run: ctl.showViewStructures } };
    case "cut":
      return { eyebrow: "Ferramenta", title: "Corte", action: ctl.cut.axis ? { label: "Sem corte", run: () => ctl.setCut({ ...ctl.cut, axis: null }) } : undefined };
    case "shape":
      return { eyebrow: "Ferramenta", title: "Forma da mama", action: ctl.breastLock ? undefined : { label: "Redefinir", run: () => ctl.chooseBreast(ctl.view.breast ?? null) } };
    case "arm":
      return { eyebrow: "Ferramenta", title: "Posição do braço", action: { label: "Redefinir", run: () => ctl.choosePose(ctl.view.pose ?? null) } };
    case "note":
      return { eyebrow: "Anotação pessoal", title: ctl.draft?.id ? "Editar nota" : "Nova nota nesta vista" };
    case "study":
      return { eyebrow: "Estudo", title: "Palpar, medir e marcar" };
    case "quiz":
      return { eyebrow: "Autoavaliação", title: ctl.free ? "Modelo completo" : ctl.pack.title };
    case "dissection":
      return { eyebrow: "Dissecção", title: "Planos e espaços" };
    case "structures":
      return { eyebrow: "Camadas", title: "Estruturas", action: { label: "Redefinir", run: ctl.showViewStructures } };
    case "compare":
      return { eyebrow: "Lado a lado", title: "Comparar" };
    case "ar":
      return { eyebrow: "Sobre a mesa", title: "Realidade aumentada" };
    case "review":
      return { eyebrow: "Revisão por especialista", title: ctl.finding ? (ctl.finding.id ? "Editar achado" : "Novo achado") : ctl.view.title };
    default:
      return null;
  }
}

export function Eyebrow({ children }: { children: React.ReactNode }) {
  return <Lbl className="text-rose-deep">{children}</Lbl>;
}
