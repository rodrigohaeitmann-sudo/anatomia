"use client";

import type { ReactNode } from "react";
import { cx } from "@/components/ui/kit";
import { offColors } from "@/components/viewer/SkinPen";
import { landmarkById } from "@/lib/anatomyLayers";
import { landmarkDetail } from "@/lib/landmarkCards";
import type { Layer, Palpation } from "@/lib/palpation";
import { FOUND_MM } from "@/lib/quiz";
import { OFF_MM, type DrawingResult } from "@/lib/skinDrawing";
import { lengthText } from "@/lib/units";
import { QuestionCard } from "./QuestionCard";
import type { QuizState, ViewerController } from "./useViewerController";

type Action = { label: string; onPress: () => void; primary?: boolean };

/** Card over the model for the modes that wait for taps on it: palpation, ruler, self-assessment, adjusting a landmark. */
function PromptCard({ title, detail, actions, children, className, style }: { title: ReactNode; detail?: ReactNode; actions: Action[]; children?: ReactNode; className?: string; style?: React.CSSProperties }) {
  const buttons = actions.map((action) => (
    <button key={action.label} type="button" onClick={action.onPress} className={cx("shrink-0 rounded-xl px-3 py-2 text-xs font-semibold", action.primary ? "bg-ink text-on-ink" : "bg-surface-alt text-ink")}>
      {action.label}
    </button>
  ));
  return (
    <section className={cx("glass z-30 rounded-[20px] border border-line p-2.5 pl-3.5 shadow-menu", className)} style={style} aria-live="polite">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1 py-1 text-sm leading-snug text-ink">
          <p className="font-semibold">{title}</p>
          {detail && <div className="mt-0.5 text-xs text-ink-2">{detail}</div>}
        </div>
        {buttons}
      </div>
      {children && <div className="pb-1 pr-1">{children}</div>}
    </section>
  );
}

// ---- palpation -------------------------------------------------------------------------------------------------------
/** colours of the layers under the finger, by what they are: told apart also with colour-blind eyes (skill dataviz) */
const FAT = "#BE8420";
const BREAST = "#C0669E";
const MUSCLES = ["#92332D", "#C9705F"];
const OTHER = "#5F87A8";

function coloured(layers: Layer[]) {
  let muscles = 0;
  return layers.map((layer) => ({
    ...layer,
    mm: layer.to - layer.from,
    color: layer.tissue === "subcutaneous" ? FAT : layer.id === "breast" ? BREAST : layer.tissue === "muscle" ? MUSCLES[muscles++ % MUSCLES.length] : OTHER,
  }));
}

/** From the skin to the bone, to scale; the list under the bar names the parts and gives their thickness. */
function DepthBar({ layers, end }: { layers: Layer[]; end: string }) {
  const parts = coloured(layers);
  return (
    <div className="mt-2">
      <div className="flex h-2 gap-[2px]" aria-hidden>
        {parts.map((part, i) => (
          <span key={i} title={`${part.label}: ${lengthText(part.mm)}`} className={cx("h-full min-w-[3px]", i === 0 && "rounded-l-full", i === parts.length - 1 && "rounded-r-full")} style={{ flexGrow: part.mm, flexBasis: 0, background: part.color }} />
        ))}
      </div>
      <ul className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-ink-2" aria-label={`Camadas da pele ${end}`}>
        {parts.map((part, i) => (
          <li key={i} className="flex items-center gap-1.5">
            <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: part.color }} />
            {part.label} <span className="font-semibold text-ink">{lengthText(part.mm)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
/** "corpo de T8", "disco T7–T8", or what lies beyond the spine */
const levelText = (level: string) => (/^[CTLS]\d/.test(level) ? (level.includes("–") ? `disco ${level}` : level.startsWith("S") ? level : `corpo de ${level}`) : level);

/** What the finger meets, in one line. */
function titleOf({ under, space }: Palpation) {
  if (!under) return "Só partes moles sob o dedo";
  return `${space !== null ? `${space}º espaço intercostal` : capital(under.label)}, a ${lengthText(under.depthMm)} da pele`;
}

function PalpationPrompt({ ctl, className, style }: { ctl: ViewerController; className?: string; style?: React.CSSProperties }) {
  const found = ctl.palpation;
  const leave: Action = { label: "Sair", primary: true, onPress: ctl.leaveTools };
  if (!found) {
    return <PromptCard className={className} style={style} title="Palpar: toque a pele" detail="Mostra o osso sob o dedo e a que profundidade, o marco ósseo mais próximo, a altura da coluna e as camadas até ele." actions={[leave]} />;
  }
  const { landmark, level, midlineMm, layers, passing } = found;
  return (
    <PromptCard className={className} style={style} title={titleOf(found)} actions={[leave]}>
      <dl className="grid grid-cols-[auto_1fr] gap-x-2.5 gap-y-0.5 text-xs leading-snug text-ink-2">
        <dt className="text-muted">Marco</dt>
        <dd>
          {landmark ? (
            <>
              <button type="button" onClick={() => ctl.openLandmark(landmark.id)} title="Abrir a ficha do marco" className="font-semibold text-ink underline decoration-line underline-offset-2">
                {landmark.name}
              </button>
              {landmark.offMm < 8 ? ", sob o dedo" : `, ${lengthText(landmark.offMm)}${landmark.toward ? ` ${landmark.toward}` : ""}`}
              {!landmark.palpable && " (não se palpa)"}
            </>
          ) : (
            "nenhum a menos de 12 cm"
          )}
        </dd>
        {level && (
          <>
            <dt className="text-muted">Altura</dt>
            <dd>
              {levelText(level)}, {midlineMm < 5 ? "na linha mediana" : `a ${lengthText(midlineMm)} da linha mediana`}
            </dd>
          </>
        )}
        {passing.length > 0 && (
          <>
            <dt className="text-muted">No trajeto</dt>
            <dd>{passing.slice(0, 3).map((item) => `${item.label.toLowerCase()} (${lengthText(item.atMm)})`).join(", ")}</dd>
          </>
        )}
      </dl>
      {layers.length > 0 && <DepthBar layers={layers} end={found.under ? `até ${found.under.the}` : "para dentro"} />}
    </PromptCard>
  );
}

// ---- ruler -----------------------------------------------------------------------------------------------------------
function RulerPrompt({ ctl, className, style }: { ctl: ViewerController; className?: string; style?: React.CSSProperties }) {
  const { rulerEnds: ends, rulerWay: way } = ctl;
  const title = !ends.length ? "Régua: toque o primeiro ponto" : ends.length === 1 ? "Régua: toque o segundo ponto" : !way ? "Medindo…" : way.skinMm === null ? `${lengthText(way.lineMm)} em linha reta` : `${lengthText(way.skinMm)} ao longo da pele`;
  const detail =
    way && ends.length === 2
      ? way.skinMm !== null
        ? `${lengthText(way.lineMm)} em linha reta. Os pontos acompanham a forma da mama e o braço.`
        : ctl.rulerAlongSkin
          ? "Os dois pontos não estão na mesma pele: medida em linha reta."
          : "Os pontos acompanham a forma da mama e o braço."
      : ctl.study.rulerOnSkin && !ctl.rulerAlongSkin
        ? "A pele não está à mostra: a medida sai em linha reta."
        : ctl.rulerAlongSkin
          ? "Mede ao longo da pele, como a fita métrica."
          : "Mede em linha reta, através do corpo.";
  return (
    <PromptCard
      className={className}
      style={style}
      title={title}
      detail={detail}
      actions={[...(ends.length ? [{ label: "Limpar", onPress: ctl.clearRuler }] : []), { label: "Sair", primary: true, onPress: ctl.leaveTools }]}
    />
  );
}

// ---- drawing on the skin ---------------------------------------------------------------------------------------------
const percent = (share: number) => `${Math.round(100 * share)}%`;

/** How much of what was drawn lies on the line, near it and off it; for a marking of several lines, how each one went. */
function DrawingReport({ result }: { result: DrawingResult }) {
  const names = [`até ${OFF_MM[0]} mm`, `${OFF_MM[0]} a ${OFF_MM[1]} mm`, `mais de ${OFF_MM[1]} mm`];
  return (
    <div className="mt-1.5">
      <div className="flex h-2 gap-[2px]" aria-hidden>
        {result.shares.map((share, i) => share > 0 && <span key={i} title={`${names[i]}: ${percent(share)}`} className="h-full min-w-[3px] first:rounded-l-full last:rounded-r-full" style={{ flexGrow: share, flexBasis: 0, background: offColors[i] }} />)}
      </div>
      <ul className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-ink-2" aria-label="Distância do traço à referência">
        {result.shares.map((share, i) => (
          <li key={i} className="flex items-center gap-1.5">
            <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: offColors[i] }} />
            {names[i]} <span className="font-semibold text-ink">{percent(share)}</span>
          </li>
        ))}
      </ul>
      {result.lines.length > 1 && (
        <ul className="mt-2 grid max-h-[92px] grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-0.5 overflow-y-auto border-t border-line-soft pt-1.5 text-xs text-ink-2 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_auto]" aria-label="Cada linha">
          {result.lines.map((line) => (
            <li key={line.id} className="contents">
              <span className="min-w-0 truncate first-letter:uppercase">{line.label}</span>
              <span className="text-right">{line.meanMm === null || line.covered < 0.15 ? "faltou" : `${lengthText(line.meanMm)}, ${percent(line.covered)}`}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function DrawPrompt({ ctl, className, style }: { ctl: ViewerController; className?: string; style?: React.CSSProperties }) {
  const { drawing, drawn, reference, drawable, lowPower, compact } = ctl;
  if (!drawing) return null;
  const result = drawing.compared ? drawn?.result : null;
  const some = drawing.strokes.length > 0;
  const actions: Action[] = drawing.compared
    ? [
        { label: "De novo", onPress: ctl.clearDrawing },
        ...(drawable.length > 1 ? [{ label: "Próxima", onPress: ctl.nextDrawing, primary: true }] : []),
      ]
    : [...(some ? [{ label: "Desfazer", onPress: ctl.undoStroke }] : []), ...(some && reference ? [{ label: "Comparar", onPress: ctl.compareDrawn, primary: true }] : [])];
  // the result leaves the model as much room as it can: where there is width, its buttons stand beside the title
  const beside = drawing.compared && !compact;
  const title = result ? (
    <>
      <span className={result.ok ? "text-sage-deep" : "text-amber-deep"}>{lengthText(result.meanMm)} de desvio médio</span>
      {`, ${percent(result.covered)} da linha`}
    </>
  ) : reference ? (
    <>
      Desenhe: <span className="text-rose-deep">{reference.label}</span>
    </>
  ) : some && drawn ? (
    `${lengthText(drawn.lengthMm)} ao longo da pele`
  ) : (
    "Desenhe na pele"
  );
  const hand = lowPower ? "Um dedo desenha, dois giram o modelo." : "O botão esquerdo desenha, o direito gira o modelo.";
  return (
    <PromptCard
      className={className}
      style={style}
      title={title}
      detail={result ? `${reference?.label}: maior desvio, ${lengthText(result.mostMm)}. ${result.covered < 0.8 ? "Parte da linha ficou sem traço." : ""}` : `${reference ? `${reference.hint} ` : ""}${some && reference && drawn ? `Traço de ${lengthText(drawn.lengthMm)}. ` : ""}${some ? "" : hand}`}
      actions={[...(beside ? actions : []), { label: "Sair", onPress: ctl.leaveTools }]}
    >
      {result && <DrawingReport result={result} />}
      <div className={cx("mt-2 flex items-center gap-2", beside && "hidden")}>
        {!drawing.compared && (
          <select aria-label="O que desenhar" value={drawing.reference ?? ""} onChange={(event) => ctl.startDrawing(event.target.value || null)} className="min-w-0 flex-1 rounded-xl border border-line bg-surface px-2 py-2 text-xs text-ink">
            <option value="">À vontade (só mede)</option>
            {drawable.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        )}
        {actions.map((action) => (
          <button key={action.label} type="button" onClick={action.onPress} className={cx("rounded-xl px-3 py-2 text-xs font-semibold", drawing.compared ? "flex-1" : "shrink-0", action.primary ? "bg-ink text-on-ink" : "bg-surface-alt text-ink")}>
            {action.label}
          </button>
        ))}
      </div>
    </PromptCard>
  );
}

// ---- self-assessment --------------------------------------------------------------------------------------------------
/** "3 de 4 certas, erro médio 14 mm" */
export function sessionText({ session }: QuizState) {
  if (!session.length) return null;
  const errors = session.flatMap((item) => (item.errorMm === undefined ? [] : [item.errorMm]));
  const right = session.filter((item) => item.ok).length;
  return `${right} de ${session.length} ${session.length === 1 ? "certa" : "certas"}${errors.length ? `, erro médio ${lengthText(errors.reduce((a, b) => a + b, 0) / errors.length)}` : ""}`;
}

function QuizPrompt({ ctl, quiz, className, style }: { ctl: ViewerController; quiz: QuizState; className?: string; style?: React.CSSProperties }) {
  const target = quiz.id ? landmarkById.get(quiz.id) : undefined;
  const { result } = quiz;
  const session = sessionText(quiz);
  const palpate = quiz.kind === "palpate";
  const actions: Action[] = [
    ...(target ? [{ label: result ? "Próximo" : "Pular", primary: true, onPress: ctl.nextQuiz }] : []),
    { label: "Sair", onPress: ctl.stopQuiz },
  ];
  if (!target) return <PromptCard className={className} style={style} title="Sem marcos visíveis" detail="Mostre os ossos para continuar." actions={actions} />;
  const find = palpate ? landmarkDetail(target.id)?.find : undefined;
  return (
    <PromptCard
      className={className}
      style={style}
      title={
        result ? (
          <>
            <span className={result.ok ? "text-sage-deep" : "text-amber-deep"}>{result.ok ? "Certo" : "Ainda não"}</span>: {lengthText(result.errorMm ?? 0)} {palpate ? "de distância na pele" : "de distância"}
          </>
        ) : (
          <>
            {palpate ? "Palpe" : "Toque no osso"}: <span className="text-rose-deep">{target.name}</span>
          </>
        )
      }
      detail={
        result ? (
          <>
            {target.name} ({target.bone}). {session}.
          </>
        ) : (
          <>
            {target.bone}. {palpate ? `Toque a pele onde o sentiria. Vale até ${FOUND_MM.palpate} mm, a largura de um dedo.` : `Vale até ${FOUND_MM.landmark} mm.`}
          </>
        )
      }
      actions={actions}
    >
      {result && find && <p className="mt-1 text-xs leading-snug text-ink-2">{find}</p>}
    </PromptCard>
  );
}

/** Whether a tool or an exercise is on, to which the phone then gives the bottom of the screen. */
export const isPrompting = (ctl: ViewerController) => Boolean(ctl.quiz || ctl.adjusting || ctl.drawing || ctl.study.palpate || ctl.study.ruler);

/** Card over the model while a tool or an exercise is on. */
export function ViewerPrompts({ ctl, className, style }: { ctl: ViewerController; className?: string; style?: React.CSSProperties }) {
  if (ctl.quiz?.question) return <QuestionCard ctl={ctl} quiz={ctl.quiz} className={className} style={style} />;
  if (ctl.quiz) return <QuizPrompt ctl={ctl} quiz={ctl.quiz} className={className} style={style} />;
  if (ctl.adjusting) {
    return (
      <PromptCard
        className={className}
        style={style}
        title={
          <>
            Toque no osso: nova posição de <span className="text-rose-deep">{landmarkById.get(ctl.adjusting)?.name}</span>
          </>
        }
        actions={[{ label: "Cancelar", onPress: () => ctl.setAdjusting(null) }]}
      />
    );
  }
  if (ctl.drawing) return <DrawPrompt ctl={ctl} className={className} style={style} />;
  if (ctl.study.palpate) return <PalpationPrompt ctl={ctl} className={className} style={style} />;
  if (ctl.study.ruler) return <RulerPrompt ctl={ctl} className={className} style={style} />;
  return null;
}
