"use client";

import { Icon } from "@/components/ui/Icon";
import { Btn, cx, Lbl, Pick } from "@/components/ui/kit";
import type { Comparison } from "@/lib/comparisons";
import type { ViewerController } from "./useViewerController";

/** Panel "Comparar": what to put beside the view, and the two sides while they are seen together. */
export function ComparePanel({ ctl }: { ctl: ViewerController }) {
  const { comparing } = ctl;
  /** the live side already shows it */
  const on = ({ right }: Comparison) => {
    if (!comparing) return false;
    if ("packId" in right) return !ctl.free && right.packId === ctl.pack.id && right.index === ctl.viewIndex;
    return "breast" in right ? right.breast === ctl.breast : right.pose === ctl.armPose;
  };
  return (
    <div className="flex flex-col gap-4">
      {comparing ? (
        <section className="flex flex-col gap-2.5 rounded-2xl bg-surface-alt px-3.5 py-3" aria-label="Lados da comparação">
          {[
            { role: "Parada", title: comparing.still.title, detail: comparing.still.detail },
            { role: "Ao vivo", ...ctl.liveCaption },
          ].map((side) => (
            <div key={side.role} className="grid grid-cols-[62px_1fr] text-sm leading-snug">
              <span className="text-muted">{side.role}</span>
              <span className="min-w-0">
                <span className="font-semibold">{side.title}</span>
                <span className="block text-xs text-muted">{side.detail}</span>
              </span>
            </div>
          ))}
          <p className="text-[12.5px] leading-snug text-ink-2">Os rótulos, os toques e as ferramentas valem no lado ao vivo. Troque os lados para ler os do outro.</p>
          <div className="flex flex-wrap gap-2">
            <Btn variant="ghost" full={false} leading="swap" className="h-10 gap-2 px-3.5 text-sm" onClick={ctl.swapSides}>
              Trocar lados
            </Btn>
            {comparing.from && (
              <Btn variant="ghost" full={false} className="h-10 px-3.5 text-sm" onClick={() => ctl.stopComparing(true)}>
                Ficar no lado ao vivo
              </Btn>
            )}
            <Btn full={false} className="h-10 px-3.5 text-sm" onClick={() => ctl.stopComparing()}>
              {comparing.from ? "Sair e voltar" : "Sair da comparação"}
            </Btn>
          </div>
        </section>
      ) : (
        <>
          <p className="text-[13.5px] leading-normal text-ink-2">Dois modelos com a mesma câmera: gire um e o outro acompanha. Escolha o que vai ao lado desta vista.</p>
          <Row icon="pin" label="Fixar esta vista" hint="Ela fica parada de um lado; no outro, mude de vista, de forma ou de braço" onClick={() => ctl.compareWith(null)} />
        </>
      )}
      {ctl.comparisons.map((group) => (
        <section key={group.title}>
          <Lbl as="h3" className={group.short ? "mb-2" : "mb-1"}>{group.title}</Lbl>
          {group.short ? (
            <div className="flex flex-wrap gap-2">
              {group.items.map((item) => (
                <Pick key={item.id} size="s" on={on(item)} onClick={() => ctl.compareWith(item)}>
                  {item.label}
                </Pick>
              ))}
            </div>
          ) : (
            group.items.map((item) => <Row key={item.id} label={item.label} hint={item.hint} on={on(item)} onClick={() => ctl.compareWith(item)} />)
          )}
        </section>
      ))}
    </div>
  );
}

function Row({ icon, label, hint, on = false, onClick }: { icon?: "pin"; label: string; hint: string; on?: boolean; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on} className={cx("flex w-full items-center gap-3 border-t border-line-soft py-2.5 text-left first-of-type:border-t-0", icon && "rounded-2xl border border-line bg-surface px-3.5 first-of-type:border-t")}>
      {icon && (
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-rose-tint text-rose-deep">
          <Icon name={icon} size={18} />
        </span>
      )}
      <span className="min-w-0 flex-1">
        <span className={cx("block text-[14.5px] leading-snug", on ? "font-semibold text-rose-deep" : "font-medium")}>{label}</span>
        {hint && <span className="block text-xs leading-snug text-muted">{hint}</span>}
      </span>
      <Icon name={on ? "check" : "chevR"} size={15} color={on ? "#8A5864" : "#B6ADB1"} />
    </button>
  );
}
