"use client";

import { useState } from "react";
import { FREE_PACK } from "@/lib/store";
import { modelStructures } from "@/lib/modelConfig";
import { answerFinding, aspectLabel, aspects, findingStateLabel, packReview, reviewView, setReviewer, viewKey, type Finding, type FindingState } from "@/lib/review";
import { Icon } from "@/components/ui/Icon";
import { Btn, cx, Lbl, Pick } from "@/components/ui/kit";
import { TapPrompt } from "./ToolPanels";
import type { ViewerController } from "./useViewerController";

const labelOf = new Map(modelStructures.map((item) => [item.id, item.label]));
export const reviewDay = (at: string) => new Date(at).toLocaleDateString("pt-BR");
const stateTone: Record<FindingState, string> = { aberto: "bg-amber-tint text-amber-deep", corrigido: "bg-sage-tint text-sage-deep", mantido: "bg-surface-alt text-ink-2" };
const field = "w-full resize-none rounded-2xl border border-line bg-surface px-3.5 py-3 text-[15px] leading-[1.45] text-ink outline-none placeholder:text-muted focus:border-ink";

export function StateChip({ state }: { state: FindingState }) {
  return <span className={cx("shrink-0 rounded-full px-2 py-0.5 text-[11.5px] font-semibold", stateTone[state])}>{findingStateLabel[state]}</span>;
}

/** A finding with its answer; whoever keeps the model answers it here. */
export function FindingCard({ item, where, onOpen, onEdit }: { item: Finding; where?: string; onOpen?: () => void; onEdit?: () => void }) {
  const [answering, setAnswering] = useState(false);
  const [state, setState] = useState<FindingState>(item.state);
  const [answer, setAnswer] = useState(item.answer ?? "");
  const place = item.structure ? labelOf.get(item.structure) : null;
  return (
    <li className="flex flex-col gap-2 rounded-2xl bg-surface-alt px-3.5 py-3 text-sm text-ink">
      <div className="flex items-start gap-2">
        <span className="min-w-0 flex-1 text-[12.5px] font-semibold text-ink-2">
          {aspectLabel[item.about]}
          {place ? ` · ${place}` : ""}
          {where && <span className="block font-normal text-muted">{where}</span>}
        </span>
        <StateChip state={item.state} />
      </div>
      <p className="whitespace-pre-line leading-[1.45]">{item.text}</p>
      <p className="text-xs text-muted">
        {item.by ? `${item.by} · ` : ""}
        {reviewDay(item.at)}
      </p>
      {item.answer && !answering && (
        <p className="border-l-2 border-line pl-2.5 text-[13.5px] leading-[1.45] text-ink-2">
          {item.answer}
          {item.answeredAt && <span className="block text-xs text-muted">Resposta de {reviewDay(item.answeredAt)}</span>}
        </p>
      )}
      {answering ? (
        <div className="flex flex-col gap-2.5">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Estado do achado">
            {(Object.keys(findingStateLabel) as FindingState[]).map((id) => (
              <Pick key={id} size="s" on={state === id} onClick={() => setState(id)}>
                {findingStateLabel[id]}
              </Pick>
            ))}
          </div>
          <textarea value={answer} onChange={(event) => setAnswer(event.target.value)} aria-label="Resposta" placeholder="O que foi corrigido, ou por que fica como está" rows={2} maxLength={600} className={cx(field, "text-sm")} />
          <div className="flex gap-2">
            <Btn variant="ghost" className="h-10 text-sm" onClick={() => setAnswering(false)}>
              Cancelar
            </Btn>
            <Btn
              className="h-10 text-sm"
              onClick={() => {
                answerFinding(item.id, state, answer);
                setAnswering(false);
              }}
            >
              Salvar resposta
            </Btn>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-[13px] font-semibold text-ink-2">
          {onOpen && (
            <button type="button" onClick={onOpen} className="underline decoration-line underline-offset-4">
              Abrir a vista
            </button>
          )}
          {onEdit && (
            <button type="button" onClick={onEdit} className="underline decoration-line underline-offset-4">
              Editar
            </button>
          )}
          <button type="button" onClick={() => setAnswering(true)} className="underline decoration-line underline-offset-4">
            {item.answer || item.state !== "aberto" ? "Mudar a resposta" : "Responder"}
          </button>
        </div>
      )}
    </li>
  );
}

/** The finding being written: what it is about, the text and, if wanted, the place on the model. */
function FindingForm({ ctl }: { ctl: ViewerController }) {
  const [sure, setSure] = useState(false);
  const draft = ctl.finding;
  if (!draft) return null;
  if (draft.awaitingPoint) return <TapPrompt text="Toque no lugar do achado, no modelo." back="Voltar" onBack={() => ctl.setFinding({ ...draft, awaitingPoint: false })} />;
  const place = draft.structure ? labelOf.get(draft.structure) : null;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Sobre o quê">
        {aspects.map((item) => (
          <Pick key={item.id} size="s" on={draft.about === item.id} onClick={() => ctl.setFinding({ ...draft, about: item.id })}>
            {item.label}
          </Pick>
        ))}
      </div>
      <textarea
        value={draft.text}
        onChange={(event) => ctl.setFinding({ ...draft, text: event.target.value })}
        aria-label="Achado"
        placeholder="O que está errado e como deveria ser"
        rows={3}
        maxLength={1000}
        className={cx(field, "min-h-[84px]")}
      />
      <button
        type="button"
        onClick={() => ctl.setFinding({ ...draft, awaitingPoint: true })}
        className="flex items-center gap-2.5 rounded-2xl bg-surface-alt px-3.5 py-2.5 text-left text-[13.5px] leading-snug text-ink-2"
      >
        <Icon name="pin" size={18} />
        <span className="flex-1">{draft.point ? `Lugar marcado${place ? `: ${place}` : ""}. Tocar aqui para mudar.` : "Marcar o lugar no modelo (opcional)"}</span>
      </button>
      <div className="flex gap-2.5">
        {draft.id && (
          <Btn variant="danger" full={false} className="h-[46px] px-4 text-[15px]" aria-label="Apagar achado" onClick={() => (sure ? ctl.removeFinding(draft.id!) : setSure(true))}>
            {sure ? "Apagar" : <Icon name="trash" size={19} />}
          </Btn>
        )}
        <Btn variant="ghost" className="h-[46px] text-[15px]" onClick={() => ctl.setFinding(null)}>
          Cancelar
        </Btn>
        <Btn className="h-[46px] text-[15px]" disabled={!draft.text.trim()} onClick={ctl.saveFinding}>
          Salvar achado
        </Btn>
      </div>
    </div>
  );
}

/** Tool "Revisão": the specialist goes through the views of the pack and writes down what is wrong in each. */
export function ReviewPanel({ ctl }: { ctl: ViewerController }) {
  const { review, noteScope } = ctl;
  const seen = review.views[viewKey(noteScope.packId, noteScope.viewId)];
  const free = noteScope.packId === FREE_PACK;
  const views = ctl.pack.views;
  const progress = packReview(
    review,
    noteScope.packId,
    free ? [noteScope.viewId] : views.map((item) => item.id),
  );
  /** the next one not yet read, from here on and then from the beginning */
  const rest = free ? undefined : [...views.keys()].map((step) => (ctl.viewIndex + 1 + step) % views.length).find((index) => index !== ctl.viewIndex && !review.views[viewKey(ctl.pack.id, views[index].id)]);
  if (ctl.finding) return <FindingForm ctl={ctl} />;
  return (
    <div className="flex flex-col gap-4">
      <section className="flex flex-col gap-2.5">
        <p className="text-[13.5px] leading-snug text-ink-2" role="status">
          {seen ? `Vista revista${seen.by ? ` por ${seen.by}` : ""} em ${reviewDay(seen.at)}.` : "Confira o modelo, os rótulos, o texto e as medidas desta vista. Anote cada erro como um achado e, no fim, marque a vista como revista."}
        </p>
        <div className="grid grid-cols-2 gap-2">
          <Btn variant="ghost" leading="pen" className="h-11 gap-2 text-sm" onClick={() => ctl.startFinding()}>
            Novo achado
          </Btn>
          <Btn leading="check" variant={seen ? "ghost" : "primary"} className="h-11 gap-2 text-sm" aria-pressed={Boolean(seen)} onClick={() => reviewView(noteScope.packId, noteScope.viewId, seen ? null : true)}>
            {seen ? "Desmarcar" : "Vista revista"}
          </Btn>
        </div>
      </section>
      {ctl.viewFindings.length > 0 && (
        <section>
          <Lbl as="h3" className="mb-2">Achados desta vista</Lbl>
          <ul className="flex flex-col gap-2">
            {ctl.viewFindings.map((item) => (
              <FindingCard key={item.id} item={item} onEdit={() => ctl.startFinding(item)} />
            ))}
          </ul>
        </section>
      )}
      {!free && (
        <section>
          <Lbl as="h3" className="mb-2">Neste pack</Lbl>
          <div className="h-1.5 overflow-hidden rounded-full bg-warm" role="img" aria-label={`${progress.seen} de ${progress.views} vistas revistas`}>
            <div className="h-full rounded-full bg-sage" style={{ width: `${(100 * progress.seen) / Math.max(1, progress.views)}%` }} />
          </div>
          <p className="mt-2 text-[13.5px] text-ink-2">
            {progress.seen} de {progress.views} vistas revistas
            {progress.open + progress.closed > 0 ? ` · ${progress.open} ${progress.open === 1 ? "achado aberto" : "achados abertos"} · ${progress.closed} ${progress.closed === 1 ? "encerrado" : "encerrados"}` : ""}
          </p>
          {rest !== undefined && (
            <Btn variant="ghost" icon="arrowR" className="mt-2.5 h-11 text-sm" onClick={() => ctl.setViewIndex(rest)}>
              Próxima por rever: {views[rest].title}
            </Btn>
          )}
        </section>
      )}
      <label className="flex flex-col gap-1.5 text-[13px] font-semibold text-ink-2">
        Quem revisa (vai no arquivo exportado)
        <input value={review.by} onChange={(event) => setReviewer(event.target.value)} maxLength={80} placeholder="Nome ou especialidade" className="h-11 rounded-2xl border border-line bg-surface px-3.5 text-[15px] font-normal text-ink outline-none placeholder:text-muted focus:border-ink" />
      </label>
      <p className="text-[12.5px] leading-snug text-muted">Fica salvo neste aparelho. Para enviar ou receber uma revisão, abra Ajustes, Revisão.</p>
    </div>
  );
}
