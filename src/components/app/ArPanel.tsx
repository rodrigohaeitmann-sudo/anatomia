"use client";

import { Icon } from "@/components/ui/Icon";
import { Btn, Seg } from "@/components/ui/kit";
import { arSizes } from "@/lib/ar";
import type { ViewerController } from "./useViewerController";

/** Panel "Realidade aumentada": on Android it opens the camera in the app; on the iPhone it writes the view to a file that the viewer of the phone opens. */
export function ArPanel({ ctl }: { ctl: ViewerController }) {
  const { ar } = ctl;
  if (ar.way === null) return <p className="text-[13.5px] text-muted">Vendo o que este aparelho permite…</p>;
  if (ar.way === "none")
    return (
      <p className="text-[14px] leading-normal text-ink-2">
        Este navegador não abre a realidade aumentada. No Android, use o Chrome, com o Google Play Services para RA instalado. No iPhone e no iPad, use o Safari.
      </p>
    );
  const live = ar.way === "live";
  return (
    <div className="flex flex-col gap-4">
      <p className="text-[13.5px] leading-normal text-ink-2">
        {live
          ? "O modelo desta vista aparece sobre a mesa ou no chão, pela câmera, com os rótulos. Ande em volta dele, arraste para girar, pince para mudar o tamanho e toque numa estrutura para ver o nome."
          : "O modelo desta vista abre no visualizador do aparelho, que o põe sobre a mesa pela câmera. Vai uma cópia parada, sem rótulos: para outra vista, volte aqui e prepare de novo."}
      </p>
      <Seg label="Tamanho do modelo" options={arSizes.map((size) => ({ value: size.id as string, label: size.label }))} value={arSizes.find((size) => size.scale === ar.scale)?.id ?? ""} onChange={(id) => ar.setScale(arSizes.find((size) => size.id === id)!.scale)} />
      {live ? (
        <Btn leading="cube" className="h-[50px] text-[15px]" onClick={ar.start}>
          Abrir a câmera
        </Btn>
      ) : ar.file ? (
        <div className="flex flex-col gap-2">
          {/* Safari opens Quick Look from a link that holds a picture and nothing else */}
          <a rel="ar" href={ar.file.url} download={`${ctl.free ? "modelo-completo" : ctl.view.id}.usdz`} className="block overflow-hidden rounded-2xl border border-line bg-surface-alt">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={ar.file.picture} alt="Abrir o modelo desta vista na câmera" className="h-40 w-full object-cover" />
          </a>
          <p className="flex items-center gap-2 text-[13.5px] font-semibold" role="status">
            <Icon name="touch" size={17} color="#8A5864" /> Pronto: toque na imagem para abrir.
          </p>
        </div>
      ) : (
        <Btn leading="cube" className="h-[50px] text-[15px]" onClick={ar.prepare} disabled={ar.making}>
          {ar.making ? "Preparando o modelo…" : "Preparar o modelo"}
        </Btn>
      )}
      {ar.problem && (
        <p className="rounded-2xl bg-amber-tint px-4 py-3 text-[13px] leading-snug text-amber-deep" role="alert">
          {ar.problem}
        </p>
      )}
      {live && <p className="text-[12.5px] leading-snug text-muted">O app não recebe a imagem da câmera: ela fica no aparelho.</p>}
    </div>
  );
}
