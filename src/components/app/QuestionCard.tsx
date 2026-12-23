"use client";

import { useEffect, useRef } from "react";
import { cx, Lbl } from "@/components/ui/kit";
import { Icon } from "@/components/ui/Icon";
import { meshRecordByName } from "@/components/viewer/shared";
import { askedColor } from "@/lib/annotations";
import { modelStructures } from "@/lib/modelConfig";
import type { OptionKind } from "@/lib/quizQuestions";
import type { QuizState, ViewerController } from "./useViewerController";

export const optionTitles: Record<OptionKind, string> = { identify: "Identifique a estrutura", relation: "Relações", order: "Coloque em ordem" };
const structureById = new Map(modelStructures.map((item) => [item.id, item]));

type Row = { option: number; mark: string; tone: "plain" | "placed" | "right" | "wrong" | "rest"; note?: string };

/** The options as they are on the screen: while the question waits, and once it was answered. */
function rowsOf({ question, given, result }: QuizState): Row[] {
  if (!question) return [];
  if (question.kind === "order") {
    if (!result) return question.options.map((_, option) => ({ option, mark: given.includes(option) ? String(given.indexOf(option) + 1) : "", tone: given.includes(option) ? "placed" : "plain" }));
    // the right order, with the place each one had been given
    return question.right.map((option, place) => {
      const was = given.indexOf(option);
      return { option, mark: String(place + 1), tone: was === place ? "right" : "wrong", note: was === place ? undefined : `você: ${was + 1}` };
    });
  }
  return question.options.map((_, option) => {
    const mark = String(option + 1);
    if (!result) return { option, mark, tone: "plain" };
    if (option === question.right[0]) return { option, mark: "✓", tone: "right" };
    return { option, mark: given[0] === option ? "×" : mark, tone: given[0] === option ? "wrong" : "rest" };
  });
}

const rowTones: Record<Row["tone"], string> = {
  plain: "border-line bg-surface text-ink enabled:hover:bg-surface-alt",
  placed: "border-transparent bg-warm text-ink",
  right: "border-transparent bg-sage-tint font-semibold text-sage-deep",
  wrong: "border-transparent bg-amber-tint font-semibold text-amber-deep",
  rest: "border-line-soft bg-surface text-muted",
};
const markTones: Record<Row["tone"], string> = {
  plain: "border border-line bg-surface-alt text-muted",
  placed: "bg-ink text-on-ink",
  right: "bg-sage-deep text-on-ink",
  wrong: "bg-amber-deep text-on-ink",
  rest: "border border-line-soft text-faint",
};

/**
 * A question with options (src/lib/quizQuestions.ts): over the model on the phone, in the column of the view on the
 * desktop, whose text would give the answers away. Keys: 1 to 6 choose, Enter goes on.
 */
export function QuestionCard({ ctl, quiz, panel = false, className, style }: { ctl: ViewerController; quiz: QuizState; panel?: boolean; className?: string; style?: React.CSSProperties }) {
  const { question, given, result, session } = quiz;
  const next = useRef<HTMLButtonElement>(null);
  // the answer is read, and Enter goes on
  useEffect(() => {
    if (result) next.current?.focus({ preventScroll: true });
  }, [result]);
  if (!question) return null;

  const { kind, at } = question;
  const order = kind === "order";
  const rightOnes = session.filter((item) => item.ok).length;
  const elsewhere = at && at.view !== ctl.viewIndex ? ctl.pack.views[at.view].title : null;
  const placed = result && order ? question.right.filter((option, place) => given[place] === option).length : 0;
  const cards = result ? [...new Set(question.about.map((id) => meshRecordByName.get(id)?.structure ?? id))].flatMap((id) => structureById.get(id) ?? []).slice(0, 4) : [];
  const coloured = new Set(ctl.asked?.about.map((id) => meshRecordByName.get(id)?.structure ?? id));
  // (a line that stays with the answer, or the options would move from under the finger)
  const hint = elsewhere
    ? `A pergunta é sobre a vista “${elsewhere}”.`
    : kind === "identify"
      ? ctl.free
        ? "Em azul, sobre os ossos. Gire o modelo à vontade."
        : "Em azul no modelo, onde está o pino."
      : order
        ? result
          ? "A ordem certa, com o lugar que você tinha dado."
          : "Toque do primeiro ao último; toque de novo para desfazer."
        : null;

  return (
    <section aria-label="Autoavaliação" className={cx(panel ? "flex flex-col gap-4 px-6 py-[22px]" : "glass flex max-h-[62dvh] flex-col gap-2.5 overflow-y-auto rounded-[20px] border border-line p-3.5 shadow-menu", className)} style={style}>
      <div className="flex items-center gap-2">
        <Lbl className="min-w-0 flex-1 truncate text-rose-deep">{optionTitles[kind]}</Lbl>
        {session.length > 0 && (
          <span className="shrink-0 text-xs font-medium text-muted">
            {rightOnes} de {session.length} {session.length === 1 ? "certa" : "certas"}
          </span>
        )}
        <button type="button" onClick={ctl.stopQuiz} className="-my-1 shrink-0 rounded-lg px-2 py-1 text-xs font-semibold text-ink-2 hover:text-ink">
          Sair
        </button>
      </div>
      <div>
        <h2 className={cx("text-pretty font-semibold leading-snug text-ink", panel ? "text-[21px] tracking-[-0.4px]" : "text-[15.5px]")}>{question.ask}</h2>
        {hint && <p className="mt-1 text-xs leading-snug text-muted">{hint}</p>}
      </div>
      <div role="group" aria-label={question.ask} className={cx("grid gap-1.5", !panel && !order && question.options.every((option) => option.length < 22) && "grid-cols-2")}>
        {rowsOf(quiz).map(({ option, mark, tone, note }) => (
          <button
            key={option}
            type="button"
            aria-disabled={Boolean(result)}
            aria-pressed={order && !result ? given.includes(option) : undefined}
            onClick={() => ctl.chooseOption(option)}
            className={cx("flex min-w-0 items-center gap-2.5 rounded-xl border px-2.5 text-left leading-snug transition-colors", panel ? "py-2.5 text-[14.5px]" : "py-2 text-[13.5px]", result && "cursor-default", rowTones[tone])}
          >
            <span aria-hidden className={cx("grid h-[22px] w-[22px] shrink-0 place-items-center rounded-full text-[11.5px] font-bold", markTones[tone])}>
              {mark}
            </span>
            <span className="min-w-0 flex-1">{question.options[option]}</span>
            {result && <span className="sr-only">{tone === "right" ? "certo" : tone === "wrong" ? "errado" : ""}</span>}
            {note && <span className="shrink-0 text-[11.5px] font-medium">{note}</span>}
          </button>
        ))}
      </div>
      <div aria-live="polite">
        {result && (
          <p className={cx("text-pretty leading-snug text-ink-2", panel ? "text-[14px]" : "text-[13px]")}>
            <span className={cx("font-semibold", result.ok ? "text-sage-deep" : "text-amber-deep")}>{result.ok ? "Certo." : order ? `${placed} de ${question.options.length} no lugar.` : "Ainda não."}</span> {question.why}
          </p>
        )}
      </div>
      {cards.length > 0 && (
        <div className="flex flex-wrap gap-1.5" aria-label="Fichas">
          {cards.map((item) => (
            <button key={item.id} type="button" onClick={() => ctl.openDetails(item.id)} title="Abrir a ficha" className="flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 text-left text-[12px] font-medium text-ink-2 hover:bg-surface-alt">
              <span className="h-2 w-2 shrink-0 rounded-full shadow-[inset_0_0_0_1px_rgba(34,28,32,.18)]" style={{ background: coloured.has(item.id) ? askedColor : item.color }} />
              {item.label}
              <Icon name="chevR" size={12} />
            </button>
          ))}
        </div>
      )}
      <div className="flex gap-2">
        {elsewhere && !result && (
          <button type="button" onClick={() => ctl.showQuestionView(question)} className="flex-1 rounded-xl bg-warm px-3 py-2.5 text-[13.5px] font-semibold text-ink">
            Voltar a ela
          </button>
        )}
        {order && !result && (
          <button type="button" onClick={ctl.checkOrder} disabled={given.length < question.options.length} className="flex-1 rounded-xl bg-ink px-3 py-2.5 text-[13.5px] font-semibold text-on-ink disabled:opacity-35">
            Conferir
          </button>
        )}
        <button ref={next} type="button" onClick={ctl.nextQuiz} className={cx("flex-1 rounded-xl px-3 py-2.5 text-[13.5px] font-semibold", result ? "bg-ink text-on-ink" : "bg-surface-alt text-ink")}>
          {result ? "Próxima" : "Pular"}
        </button>
      </div>
      {panel && <p className="text-center text-[12.5px] text-muted">{order ? "1 a 6 põem em ordem · Enter confere e segue · Esc sai" : "1 a 4 respondem · Enter segue · Esc sai"}</p>}
    </section>
  );
}
