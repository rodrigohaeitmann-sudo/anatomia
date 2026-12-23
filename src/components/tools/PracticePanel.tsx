"use client";

import { Hand, ListOrdered, MapPin, PenLine, ScanSearch, Waypoints, type LucideIcon } from "lucide-react";
import { optionTitles } from "@/components/app/QuestionCard";
import { sessionText } from "@/components/app/Prompts";
import type { ViewerController } from "@/components/app/useViewerController";
import { learned, type QuizKind } from "@/lib/quiz";
import { optionKinds } from "@/lib/quizQuestions";
import { useQuizStore } from "@/lib/store";

type Exercise = { kind: QuizKind; icon: LucideIcon; title: string; text: string };
const ofPack: Exercise[] = [
  { kind: "identify", icon: ScanSearch, title: optionTitles.identify, text: "Uma estrutura fica em azul no modelo; escolha o nome dela." },
  { kind: "relation", icon: Waypoints, title: optionTitles.relation, text: "O que inerva, irriga, limita ou passa junto, e por que se faz assim." },
  { kind: "order", icon: ListOrdered, title: optionTitles.order, text: "Passos, camadas e trajetos, do primeiro ao último." },
];
const ofBody: Exercise[] = [
  { kind: "palpate", icon: Hand, title: "Palpe e confirme", text: "O app pede um marco e você toca a pele onde o sentiria. A janela mostra então o osso e quanto faltou." },
  { kind: "draw", icon: PenLine, title: "Desenhe na pele", text: "Trace a linha ou a marcação pedida. O app mostra a referência, o desvio em mm e o que faltou." },
  { kind: "landmark", icon: MapPin, title: "Encontre o marco no osso", text: "Toque o marco direto no esqueleto; o erro é medido em mm." },
];

function Progress({ known, total }: { known: number; total: number }) {
  return (
    <div className="mt-2 flex items-center gap-2" title="Perguntas cuja última resposta foi certa">
      <span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-line-soft">
        <span className="block h-full rounded-full bg-sage-deep" style={{ width: `${(100 * known) / (total || 1)}%` }} />
      </span>
      <span className="shrink-0 text-[11px] text-muted">
        {known} de {total} certas
      </span>
    </div>
  );
}

/** Panel "Autoavaliação": the exercises of the pack and of the body, with what was learned; what was answered wrong comes back first. */
export function PracticePanel({ ctl }: { ctl: ViewerController }) {
  const store = useQuizStore();
  const { quiz, quizIds } = ctl;
  const mixed = Boolean(quiz && quiz.kinds.length > 1);
  const known = (kind: QuizKind) => learned(kind, quizIds[kind], store);
  const sum = (count: (kind: QuizKind) => number) => optionKinds.reduce((total, kind) => total + count(kind), 0);

  const row = ({ kind, icon: Icon, title, text }: Exercise) => {
    const total = quizIds[kind].length;
    if (!total) return null;
    const drawing = kind === "draw" && ctl.drawing !== null;
    const session = quiz && !mixed && quiz.kind === kind ? sessionText(quiz) : null;
    const running = drawing || Boolean(quiz && !mixed && quiz.kind === kind);
    return (
      <div key={kind} className={`rounded-2xl border p-2.5 ${running ? "border-transparent bg-warm" : "border-line bg-surface"}`}>
        <div className="flex items-center gap-2.5">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-surface-alt text-ink-2">
            <Icon size={18} />
          </span>
          <p className="min-w-0 flex-1 text-sm font-semibold leading-snug text-ink">{title}</p>
          <button type="button" onClick={() => (running ? ctl.leaveTools() : ctl.startQuiz([kind]))} aria-label={`${running ? "Encerrar" : "Começar"}: ${title}`} className={`shrink-0 rounded-xl px-3 py-2 text-xs font-semibold ${running ? "bg-surface text-ink" : "bg-ink text-on-ink"}`}>
            {running ? "Encerrar" : "Começar"}
          </button>
        </div>
        <p className="mt-1.5 text-xs leading-snug text-muted">{running ? session ?? "Em andamento." : text}</p>
        <Progress known={known(kind)} total={total} />
      </div>
    );
  };
  const heading = "text-[11.5px] font-semibold uppercase tracking-[1.5px] text-muted";

  return (
    <div className="space-y-4">
      <section className="space-y-2">
        <h3 className={heading}>{ctl.free ? "Do modelo inteiro" : "Deste pack"}</h3>
        <button type="button" onClick={() => (mixed ? ctl.stopQuiz() : ctl.startQuiz(optionKinds))} className={`w-full rounded-2xl px-4 py-3 text-left ${mixed ? "bg-warm text-ink" : "bg-ink text-on-ink"}`}>
          <span className="block text-sm font-semibold">{mixed ? "Encerrar" : "Praticar tudo"}</span>
          <span className={`block text-xs leading-snug ${mixed ? "text-ink-2" : "text-on-ink/75"}`}>{mixed && quiz ? sessionText(quiz) ?? "Em andamento." : "Os exercícios abaixo se alternam. O que você errou volta primeiro."}</span>
        </button>
        <Progress known={sum(known)} total={sum((kind) => quizIds[kind].length)} />
        {ofPack.map(row)}
      </section>
      <section className="space-y-2">
        <h3 className={heading}>No corpo</h3>
        {ofBody.map(row)}
      </section>
      <p className="px-1 text-xs leading-snug text-muted">As respostas ficam só neste aparelho. As perguntas saem das fichas e das vistas do app; como o resto do conteúdo, ainda pedem a revisão de um especialista.</p>
    </div>
  );
}
