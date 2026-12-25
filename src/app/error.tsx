"use client";

/** Something failed outside the 3D model, which has its own guard (viewer/ModelSwap.tsx): the app can be opened again from here. */
export default function Fault({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="grid min-h-[100dvh] place-items-center px-6">
      <div role="alert" className="flex max-w-[340px] flex-col items-center gap-3 text-center">
        <h1 className="text-[22px] font-semibold leading-tight tracking-[-0.5px]">Esta tela não pôde ser mostrada</h1>
        <p className="text-[15px] leading-snug text-muted">Suas anotações e respostas continuam guardadas neste aparelho.</p>
        <button
          type="button"
          onClick={() => {
            window.history.replaceState(null, "", "#/");
            reset();
          }}
          className="mt-2 rounded-full bg-ink px-5 py-2.5 text-sm font-semibold text-on-ink"
        >
          Voltar ao início
        </button>
      </div>
    </main>
  );
}
