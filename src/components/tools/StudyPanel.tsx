"use client";

import { Bone, Crosshair, Download, Hand, Map as MapIcon, MapPin, PenLine, Radar, Ruler, Spline, Waypoints } from "lucide-react";
import { sessionText } from "@/components/app/Prompts";
import type { ViewerController } from "@/components/app/useViewerController";
import { proximityRamp } from "@/components/viewer/HybridModel";
import { landmarkColors } from "@/components/viewer/StudyLayers";
import { references } from "@/data/literature";
import { boneFit, layerLandmarks, perforatorZones, skinMarkings } from "@/lib/anatomyLayers";
import { modelStructures } from "@/lib/modelConfig";
import { learned, type QuizKind } from "@/lib/quiz";
import { useQuizStore } from "@/lib/store";
import type { StudyState } from "@/lib/viewerTypes";

const structureLabel = new Map(modelStructures.map((item) => [item.id, item.label]));
/** landmarks by bone, in the order of the model, for the list of cards */
const landmarkGroups = [...new Set(layerLandmarks.map((item) => (item.category === "costela" ? "Costelas" : item.category === "hilo" ? "Hilos neurovasculares" : item.bone)))].map((bone) => ({
  bone,
  items: layerLandmarks.filter((item) => (item.category === "costela" ? "Costelas" : item.category === "hilo" ? "Hilos neurovasculares" : item.bone) === bone),
}));
const proximityTargets = modelStructures.filter((item) => item.group === "Nervos" || item.group === "Vasos");

const exercises: { kind: QuizKind; icon: typeof Bone; title: string; text: string }[] = [
  { kind: "palpate", icon: Hand, title: "Palpe e confirme", text: "O app pede um marco e você toca a pele onde o sentiria. A janela mostra então o osso e quanto faltou." },
  { kind: "landmark", icon: MapPin, title: "Encontre o marco no osso", text: "Toque o marco direto no esqueleto; o erro é medido em mm." },
];
const sectionTitle = "text-[11.5px] font-semibold uppercase tracking-[1.5px]";

/** Exercises with what was learned so far; the ones answered wrong come back first. */
function Exercises({ ctl }: { ctl: ViewerController }) {
  const store = useQuizStore();
  const { quiz } = ctl;
  return (
    <section className="space-y-2">
      <h3 className={`${sectionTitle} text-muted`}>Autoavaliação</h3>
      {exercises.map(({ kind, icon: Icon, title, text }) => {
        const ids = ctl.quizIds[kind];
        const known = learned(kind, ids, store);
        const running = quiz?.kind === kind;
        return (
          <div key={kind} className={`rounded-2xl border p-2.5 ${running ? "border-transparent bg-warm" : "border-line bg-surface"}`}>
            <div className="flex items-start gap-3">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-surface-alt text-ink-2">
                <Icon size={18} />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold text-ink">{title}</p>
                <p className="text-xs leading-snug text-muted">{running ? sessionText(quiz) ?? "Responda sobre o modelo." : text}</p>
              </div>
              <button type="button" onClick={() => (running ? ctl.stopQuiz() : ctl.startQuiz(kind))} disabled={!ids.length} className={`shrink-0 rounded-xl px-3 py-2 text-xs font-semibold disabled:opacity-40 ${running ? "bg-surface text-ink" : "bg-ink text-on-ink"}`}>
                {running ? "Encerrar" : "Começar"}
              </button>
            </div>
            <div className="mt-2 flex items-center gap-2" title="Perguntas cuja última resposta foi certa">
              <span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-line-soft">
                <span className="block h-full rounded-full bg-sage-deep" style={{ width: `${(100 * known) / (ids.length || 1)}%` }} />
              </span>
              <span className="text-[11px] text-muted">
                {known} de {ids.length} certas
              </span>
            </div>
          </div>
        );
      })}
    </section>
  );
}

function Toggle({ on, onClick, icon: Icon, title, text }: { on: boolean; onClick: () => void; icon: typeof Bone; title: string; text: string }) {
  return (
    <button onClick={onClick} aria-pressed={on} className={`flex w-full items-start gap-3 rounded-2xl border p-2.5 text-left transition ${on ? "border-transparent bg-warm" : "border-line bg-surface hover:bg-surface-alt"}`}>
      <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-xl ${on ? "bg-ink text-on-ink" : "bg-surface-alt text-ink-2"}`}>
        <Icon size={18} />
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-ink">{title}</span>
        <span className="block text-xs leading-snug text-muted">{text}</span>
      </span>
      <span className={`ml-auto mt-1 h-5 w-9 shrink-0 rounded-full p-0.5 transition ${on ? "bg-ink" : "bg-line"}`}>
        <span className={`block h-4 w-4 rounded-full bg-white transition ${on ? "translate-x-4" : ""}`} />
      </span>
    </button>
  );
}

/** Panel "Estudo": tools that work on the model, self-assessment, bony landmarks, attachments, fibres, marking and zones. */
export function StudyPanel({ ctl }: { ctl: ViewerController }) {
  const { study } = ctl;
  const set = (patch: Partial<StudyState>) => ctl.chooseStudy({ ...study, ...patch });
  const reviewed = Object.values(ctl.review.store);

  return (
    <div className="space-y-4">
      <section className="space-y-2">
        <h3 className={`${sectionTitle} text-muted`}>Ferramentas</h3>
        <Toggle on={study.palpate} onClick={() => set({ palpate: !study.palpate })} icon={Hand} title="Palpar" text="Toque a pele para saber o que há sob o dedo: osso e profundidade, marco mais próximo, altura da coluna e camadas." />
        <Toggle on={study.ruler} onClick={() => set({ ruler: !study.ruler })} icon={Ruler} title="Régua" text="Toque dois pontos do modelo, que está em escala real. Eles acompanham a forma da mama e a posição do braço." />
        {study.ruler && (
          <div role="radiogroup" aria-label="Como a régua mede" className="flex gap-1 rounded-xl bg-surface-alt p-1 text-[13px]">
            {[
              { onSkin: true, label: "Ao longo da pele" },
              { onSkin: false, label: "Em linha reta" },
            ].map(({ onSkin, label }) => (
              <button key={label} type="button" role="radio" aria-checked={study.rulerOnSkin === onSkin} onClick={() => set({ rulerOnSkin: onSkin })} className={`flex-1 rounded-lg px-2 py-1.5 ${study.rulerOnSkin === onSkin ? "bg-ink font-semibold text-on-ink" : "font-medium text-ink-2"}`}>
                {label}
              </button>
            ))}
          </div>
        )}
        <div className="rounded-2xl border border-line bg-surface p-2.5">
          <p className="flex items-center gap-2 text-sm font-semibold text-ink">
            <Radar size={16} /> Mapa de distância
          </p>
          <p className="mt-0.5 text-xs text-muted">Colore músculos, gordura e ossos pela distância até a estrutura escolhida. Também disponível na ficha de nervos e vasos.</p>
          <select
            aria-label="Estrutura do mapa de distância"
            value={study.proximity?.[0] ?? ""}
            onChange={(event) => set({ proximity: event.target.value ? [event.target.value] : null })}
            className="mt-2 w-full rounded-xl border border-line bg-surface p-2 text-sm text-ink"
          >
            <option value="">Desligado</option>
            {proximityTargets.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
          {study.proximity && (
            <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-ink-2">
              {proximityRamp.map((step) => (
                <span key={step.label} className="flex items-center gap-1">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: step.color }} />
                  {step.label}
                </span>
              ))}
              <span className="text-faint">até {study.proximity.map((id) => structureLabel.get(id)).join(", ")}</span>
            </div>
          )}
        </div>
      </section>

      <Exercises ctl={ctl} />

      <section className="space-y-2">
        <h3 className={`${sectionTitle} text-muted`}>Camadas</h3>
        <Toggle on={study.landmarks} onClick={() => set({ landmarks: !study.landmarks })} icon={Bone} title="Marcos ósseos" text={`${layerLandmarks.length} pontos nomeados: tubérculos, cristas, ângulos, costelas e hilos. Toque num ponto para a ficha.`} />
        {study.landmarks && (
          <p className="flex flex-wrap gap-x-3 gap-y-1 px-1 text-[11px] text-ink-2">
            {[
              [landmarkColors.palpable, "palpável"],
              [landmarkColors.deep, "profundo"],
              [landmarkColors.rib, "costela"],
              [landmarkColors.hilum, "hilo neurovascular"],
            ].map(([color, label]) => (
              <span key={label} className="flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: color }} />
                {label}
              </span>
            ))}
          </p>
        )}
        <button onClick={ctl.showSkeleton} className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-xs font-semibold text-ink hover:bg-surface-alt">
          Mostrar só os ossos (com marcos e fixações)
        </button>
        <label className="block text-xs text-muted">
          Ficha de um marco: nomes, como achar, por que importa e medidas
          <select value="" onChange={(event) => event.target.value && ctl.openLandmark(event.target.value)} className="mt-1 w-full rounded-xl border border-line bg-surface p-2 text-sm text-ink">
            <option value="">Escolher pelo nome…</option>
            {landmarkGroups.map((group) => (
              <optgroup key={group.bone} label={group.bone}>
                {group.items.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                    {item.palpable ? " (palpável)" : ""}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
        <Toggle
          on={study.attachments === "all"}
          onClick={() => set({ attachments: study.attachments === "all" ? "selected" : "all" })}
          icon={Crosshair}
          title="Todas as áreas de fixação"
          text="Origens (vermelho) e inserções (azul) sobre os ossos visíveis. Desligado: só as do músculo selecionado (botão “Ver fixações” na ficha)."
        />
        <Toggle
          on={study.fibres === "all"}
          onClick={() => set({ fibres: study.fibres === "all" ? "selected" : "all" })}
          icon={Spline}
          title="Direção das fibras"
          text="Linhas calculadas entre origem e inserção (campo laplaciano) nos músculos peitorais, serrátil, grande dorsal, redondo maior, subescapular e deltoide."
        />
        <Toggle on={study.markings} onClick={() => set({ markings: !study.markings })} icon={PenLine} title="Marcação na pele" text={`${skinMarkings.length} referências pré-operatórias projetadas na pele: borda do grande dorsal, pregas axilares, sulco inframamário, linha hemiclavicular, EIC.`} />
      </section>

      <section className="space-y-2">
        <h3 className={`${sectionTitle} text-muted`}>Zonas de perfurantes (probabilísticas)</h3>
        <p className="text-xs text-muted">Faixas onde a literatura encontra as perfurantes, desenhadas a partir das referências do modelo. Não são vasos modelados.</p>
        {perforatorZones.map((zone) => {
          const on = study.zones.includes(zone.id);
          return (
            <button
              key={zone.id}
              onClick={() => set({ zones: on ? study.zones.filter((id) => id !== zone.id) : [...study.zones, zone.id] })}
              className={`w-full rounded-2xl border p-2.5 text-left ${on ? "border-ink bg-warm" : "border-line bg-surface"}`}
            >
              <span className="flex items-center gap-2 text-sm font-semibold text-ink">
                <span className="h-3 w-3 rounded-full" style={{ backgroundColor: zone.color }} />
                {zone.label}
              </span>
              <span className="mt-1 block text-xs leading-snug text-muted">{zone.note}</span>
              {zone.emphasisLabel && <span className="mt-1 block text-xs font-semibold text-ink-2">Faixa mais intensa: {zone.emphasisLabel}</span>}
              <span className="mt-1 block text-[11px] text-faint">{zone.refs.map((id) => references[id]?.label).join(" · ")} (resumo)</span>
            </button>
          );
        })}
      </section>

      <section className="space-y-2">
        <h3 className={`${sectionTitle} text-muted`}>Revisão do especialista</h3>
        <p className="text-xs text-muted">Na ficha de cada marco: confirmar, ajustar a posição (toque no osso) ou marcar como incorreto. Fica salvo neste aparelho; exporte para incorporar ao modelo.</p>
        <div className="flex items-center justify-between rounded-xl bg-surface-alt px-3 py-2 text-sm text-ink">
          <span>
            {reviewed.length} revisado(s) · {reviewed.filter((item) => item.status === "confirmado").length} confirmados · {reviewed.filter((item) => item.status === "ajustado").length} ajustados ·{" "}
            {reviewed.filter((item) => item.status === "incorreto").length} incorretos
          </span>
        </div>
        <button onClick={ctl.exportReview} disabled={!reviewed.length} className="flex w-full items-center justify-center gap-2 rounded-xl bg-ink px-3 py-2 text-sm font-semibold text-on-ink disabled:opacity-40">
          <Download size={16} /> Exportar revisão (JSON)
        </button>
      </section>

      <section className="space-y-1 rounded-2xl border border-line p-2.5 text-xs text-muted">
        <h3 className={`${sectionTitle} flex items-center gap-1.5 text-muted`}>
          <MapIcon size={13} /> Precisão dos dados
        </h3>
        <p>
          Marcos e áreas de fixação vêm do Z-Anatomy, cujos ossos derivam do mesmo BodyParts3D do modelo. Cada osso foi ajustado ao do modelo; erro mediano:
        </p>
        <p className="text-ink-2">
          {Object.entries(boneFit)
            .filter(([bone]) => !bone.includes("costela") || bone.startsWith("1ª") || bone.startsWith("6ª"))
            .map(([bone, fit]) => `${bone} ${fit.medianMm.toLocaleString("pt-BR")} mm`)
            .join(" · ")}
        </p>
        <p className="flex items-start gap-1.5">
          <Waypoints size={13} className="mt-0.5 shrink-0" /> Limites: o esqueleto e os músculos são de um homem (BodyParts3D), deformados para o corpo da mulher de quem vêm a pele e a mama (Visible Human); úmero e clavícula têm malha de baixa resolução, que suaviza cristas e tubérculos.
        </p>
      </section>
    </div>
  );
}
