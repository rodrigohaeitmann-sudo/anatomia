/** For an address of the site that has no page (404.html of the static export). */
export default function NotFound() {
  return (
    <main className="grid min-h-[100dvh] place-items-center px-6">
      <div className="flex max-w-[340px] flex-col items-center gap-3 text-center">
        <h1 className="text-[22px] font-semibold leading-tight tracking-[-0.5px]">Esta página não existe</h1>
        <p className="text-[15px] leading-snug text-muted">O MamaFlow Anatomia, atlas de anatomia e cirurgia da mama, fica em outro endereço deste site.</p>
        <a href={`${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/`} className="mt-2 rounded-full bg-ink px-5 py-2.5 text-sm font-semibold text-on-ink">
          Abrir o atlas
        </a>
      </div>
    </main>
  );
}
