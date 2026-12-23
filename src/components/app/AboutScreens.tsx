"use client";

import { useMemo, useRef, useState, type ReactNode } from "react";
import { references } from "@/data/literature";
import { allPacks, groupShort } from "@/lib/catalog";
import { landmarkReferenceList } from "@/lib/landmarkCards";
import { hybridTorsoModel, modelStructures } from "@/lib/modelConfig";
import { modelVersion, modelVersions, versionDay, type ModelVersion } from "@/lib/modelHistory";
import { modelSources, sourceOf } from "@/lib/modelSources";
import { importReview, packReview, reviewFile, setReviewer, useReview } from "@/lib/review";
import { saveFile } from "@/lib/saveFile";
import { FREE_PACK } from "@/lib/store";
import { Btn, cx, Empty, Lbl, Pick, Stat } from "@/components/ui/kit";
import type { AppNav } from "./nav";
import { FindingCard } from "./ReviewPanel";

/** Pages about the model, the same on phones and on the desktop: sources and licences, versions, specialist review. */

const number = (value: number, digits = 0) => value.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const plural = (count: number, one: string, many: string) => `${number(count)} ${count === 1 ? one : many}`;

function Link({ url, children }: { url?: string; children: ReactNode }) {
  if (!url) return <>{children}</>;
  return (
    <a href={url} target="_blank" rel="noreferrer" className="underline decoration-line underline-offset-4 hover:text-ink">
      {children}
    </a>
  );
}

function Fold({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <details className="rounded-card border border-line bg-surface">
      <summary className="flex cursor-pointer items-center gap-3 px-4 py-3.5 text-[15px] font-semibold text-ink">
        <span className="min-w-0 flex-1">{title}</span>
        {count !== undefined && <span className="shrink-0 rounded-full bg-surface-alt px-2.5 py-0.5 text-[12.5px] font-medium text-ink-2">{number(count)}</span>}
      </summary>
      <div className="border-t border-line-soft px-4 py-3.5">{children}</div>
    </details>
  );
}

// ---- Fontes ------------------------------------------------------------------------------------------------

const evidenceLabel = { resumo: "lido o resumo", "fonte secundária": "fonte secundária", método: "método", "fonte de dados": "fonte de dados" } as const;

/** Where every mesh comes from, what was changed in it, what the texts rest on and under which licence the model goes on. */
export function SourcesContent() {
  const bySource = useMemo(
    () =>
      modelSources
        .map((source) => {
          const meshes = hybridTorsoModel.meshes.filter((mesh) => sourceOf(mesh) === source);
          return { source, meshes: meshes.length, triangles: meshes.reduce((sum, mesh) => sum + mesh.triangles, 0) };
        })
        .sort((a, b) => b.triangles - a.triangles),
    [],
  );
  const redrawn = useMemo(() => {
    const notes = new Map<string, Set<string>>();
    for (const mesh of hybridTorsoModel.meshes) if (mesh.derived) notes.set(mesh.structure, (notes.get(mesh.structure) ?? new Set()).add(mesh.derived));
    return modelStructures.filter((item) => notes.has(item.id)).map((item) => ({ id: item.id, label: item.label, notes: [...notes.get(item.id)!] }));
  }, []);
  const literature = Object.values(references);
  return (
    <div className="flex flex-col gap-5 text-[14.5px] leading-relaxed text-ink-2">
      <section>
        <Lbl as="h2" className="mb-2">Malhas do modelo</Lbl>
        <ul className="flex flex-col gap-2.5">
          {bySource.map(({ source, meshes, triangles }) => (
            <li key={source.id} className="rounded-card border border-line bg-surface px-4 py-3.5">
              <p className="text-[15.5px] font-semibold text-ink">
                <Link url={source.url}>{source.name}</Link>
              </p>
              <p className="mt-0.5">{source.gives}</p>
              <p className="mt-1.5 text-[13px] text-muted">
                {meshes ? `${plural(meshes, "malha", "malhas")} · ${number(triangles)} triângulos · ` : ""}
                <Link url={source.licenseUrl}>{source.license}</Link>
              </p>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <Lbl as="h2" className="mb-1.5">Licença deste modelo</Lbl>
        <p>
          O modelo combinado é uma obra derivada e sai sob <Link url="https://creativecommons.org/licenses/by-sa/4.0/deed.pt-br">CC BY-SA 4.0</Link>, com a atribuição das fontes acima. A forma foi alterada: o esqueleto e as partes moles, de um homem na fonte, foram
          deformados para o corpo da doadora da pele.
        </p>
        <p className="mt-2">
          O arquivo oficial do BodyParts3D informa hoje CC BY 4.0; as versões usadas citam CC BY-SA 2.1 Japão. Por precaução, vale aqui a condição mais restrita, a de compartilhar pela mesma licença. Citação pedida: Mitsuhashi N, et al. BodyParts3D: 3D structure database for
          anatomical concepts. <Link url="https://doi.org/10.1093/nar/gkn613">Nucleic Acids Res 2009;37:D782–5</Link>.
        </p>
      </section>
      <Fold title="Trechos refeitos neste projeto" count={redrawn.length}>
        <p className="mb-3 text-[13.5px]">Estruturas em que ao menos uma malha foi corrigida ou desenhada de novo sobre os marcos do modelo.</p>
        <ul className="flex flex-col gap-3 text-[13.5px]">
          {redrawn.map((item) => (
            <li key={item.id}>
              <p className="font-semibold text-ink">{item.label}</p>
              {item.notes.map((note) => (
                <p key={note} className="mt-0.5 leading-snug">
                  {note}
                </p>
              ))}
            </li>
          ))}
        </ul>
      </Fold>
      <Fold title="Literatura das fichas e das zonas" count={literature.length}>
        <ul className="flex flex-col gap-3 text-[13.5px]">
          {literature.map((item) => (
            <li key={item.id}>
              <p className="font-semibold text-ink">
                <Link url={item.url}>{item.label}</Link>
              </p>
              <p className="mt-0.5 leading-snug">
                {item.detail} <span className="text-muted">({evidenceLabel[item.evidence]})</span>
              </p>
            </li>
          ))}
        </ul>
      </Fold>
      <Fold title="Referências dos marcos anatômicos" count={landmarkReferenceList.length}>
        <ul className="flex flex-col gap-2 text-[13.5px] leading-snug">
          {landmarkReferenceList.map((item) => (
            <li key={item.label}>
              <Link url={item.url}>{item.label}</Link>
            </li>
          ))}
        </ul>
      </Fold>
    </div>
  );
}

// ---- Histórico do modelo -----------------------------------------------------------------------------------

function VersionCard({ version, before, current }: { version: ModelVersion; before: ModelVersion | undefined; current: boolean }) {
  const { checks } = version;
  const old = before?.checks ?? null;
  const fixed = version.changed.filter((row) => row.ok && !row.okBefore).length;
  return (
    <li className="flex flex-col gap-3 rounded-card border border-line bg-surface px-4 py-4">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-[13px] text-muted">{versionDay(version.id)}</p>
          <p className="text-[16.5px] font-semibold text-ink">{version.title}</p>
        </div>
        {current && <span className="shrink-0 rounded-full bg-sage-tint px-2.5 py-1 text-[12px] font-semibold text-sage-deep">Em uso</span>}
      </div>
      <ul className="flex list-disc flex-col gap-1 pl-5 text-[14px] leading-snug text-ink-2">
        {version.changes.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      {checks && (
        <div className="grid grid-cols-2 gap-3 rounded-2xl bg-surface-alt px-4 py-3">
          <div>
            <Stat label="Medidas na faixa" value={checks.landmarksOk} unit={`de ${checks.landmarks}`} size={20} />
            {old && <p className="mt-0.5 text-xs text-muted">antes, {`${old.landmarksOk} de ${old.landmarks}`}</p>}
          </div>
          <div>
            <Stat label="Vasos e nervos fora do lugar" value={number(checks.coursesInsidePct, 1)} unit="% do trajeto" size={20} />
            {old && <p className="mt-0.5 text-xs text-muted">antes, {number(old.coursesInsidePct, 1)} %</p>}
          </div>
        </div>
      )}
      {version.changed.length > 0 && (
        <details className="text-[13.5px] text-ink-2">
          <summary className="cursor-pointer font-semibold text-ink">
            {plural(version.changed.length, "medida mudou", "medidas mudaram")}
            {fixed > 0 ? `; ${number(fixed)} ${fixed === 1 ? "entrou" : "entraram"} na faixa` : ""}
          </summary>
          <ul className="mt-2.5 flex flex-col gap-2.5">
            {version.changed.map((row) => (
              <li key={`${row.group}/${row.item}`} className="border-t border-line-soft pt-2.5">
                <p className="flex items-start gap-2 font-semibold text-ink">
                  <span className="min-w-0 flex-1">{row.item}</span>
                  <span className={cx("shrink-0 rounded-full px-2 py-0.5 text-[11.5px] font-semibold", !row.ok ? "bg-amber-tint text-amber-deep" : row.okBefore ? "bg-surface-alt text-ink-2" : "bg-sage-tint text-sage-deep")}>
                    {!row.ok ? "fora da faixa" : row.okBefore ? "na faixa" : "entrou na faixa"}
                  </span>
                </p>
                <p className="mt-0.5">
                  {row.before} → <span className="font-semibold text-ink">{row.after}</span>
                </p>
                <p className="text-xs text-muted">Esperado: {row.norm}</p>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}

/** What changed from one version of the model to the next, with the anatomy checks before and after. */
export function HistoryContent() {
  return (
    <div className="flex flex-col gap-4">
      <p className="text-[14.5px] leading-relaxed text-ink-2">
        As medidas comparam o modelo com faixas da literatura: marcos ósseos, relações entre vasos, nervos e músculos, linfonodos, mama e pele. As duas últimas versões foram medidas com a mesma conferência, por isso o antes e o depois são comparáveis. As anteriores não
        têm todas as malhas que ela usa.
      </p>
      <ol className="flex flex-col gap-3">
        {modelVersions.map((version, index) => (
          <VersionCard key={version.id} version={version} before={modelVersions[index + 1]} current={index === 0} />
        ))}
      </ol>
    </div>
  );
}

// ---- Revisão -----------------------------------------------------------------------------------------------

type Filter = "aberto" | "todos";

/** The specialist review of the whole app: how far each pack is, every finding with its state, and the file that carries them. */
export function ReviewContent({ nav }: { nav: AppNav }) {
  const review = useReview();
  const [filter, setFilter] = useState<Filter>("aberto");
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const rows = useMemo(
    () =>
      allPacks.map(({ group, pack }) => ({
        group,
        pack,
        at: packReview(
          review,
          pack.id,
          pack.views.map((view) => view.id),
        ),
      })),
    [review],
  );
  const landmarks = Object.values(review.landmarks);
  const open = review.findings.filter((item) => item.state === "aberto").length;
  const seen = rows.reduce((sum, row) => sum + row.at.seen, 0);
  const views = rows.reduce((sum, row) => sum + row.at.views, 0);
  const some = landmarks.length > 0 || review.findings.length > 0 || Object.keys(review.views).length > 0;
  const shown = review.findings.filter((item) => filter === "todos" || item.state === "aberto");
  const save = (packId?: string) => saveFile(`revisao-anatomia-${packId ? `${packId}-` : ""}${new Date().toISOString().slice(0, 10)}.json`, reviewFile(review, modelVersion.id, packId));
  const load = async (input: HTMLInputElement) => {
    const chosen = input.files?.[0];
    input.value = "";
    if (!chosen) return;
    try {
      const added = importReview(await chosen.text());
      const total = added.landmarks + added.views + added.findings;
      setSaid({ ok: true, text: total ? `Recebidos: ${plural(added.findings, "achado", "achados")}, ${plural(added.views, "vista revista", "vistas revistas")} e ${plural(added.landmarks, "marco", "marcos")}.` : "Nada novo neste arquivo." });
    } catch (error) {
      setSaid({ ok: false, text: error instanceof Error ? error.message : "Não foi possível ler o arquivo." });
    }
  };
  const openAt = (packId: string, viewId: string, state?: { breast: string | null; pose: string | null }) => {
    if (packId === FREE_PACK) return nav.review(null);
    const index = allPacks.find((entry) => entry.pack.id === packId)?.pack.views.findIndex((view) => view.id === viewId) ?? -1;
    if (index >= 0) nav.review(packId, index, state);
  };
  const where = (packId: string, viewId: string) => {
    if (packId === FREE_PACK) return "Modelo completo";
    const pack = allPacks.find((entry) => entry.pack.id === packId)?.pack;
    return `${pack?.title ?? packId} · ${pack?.views.find((view) => view.id === viewId)?.title ?? viewId}`;
  };
  return (
    <div className="flex flex-col gap-5 text-[14.5px] leading-relaxed text-ink-2">
      <p>
        Para quem revisa: abra um pack, confira cada vista e anote os erros com a ferramenta Revisão. No fim, exporte o arquivo e envie a quem mantém o modelo. Para quem mantém: importe o arquivo, corrija ou responda cada achado e exporte de volta.
      </p>
      <div className="grid grid-cols-3 gap-3 rounded-2xl bg-surface-alt px-4 py-3.5">
        <Stat label="Vistas revistas" value={number(seen)} unit={`de ${views}`} size={20} />
        <Stat label="Achados abertos" value={number(open)} unit={`de ${review.findings.length}`} size={20} />
        <Stat label="Marcos revistos" value={number(landmarks.length)} size={20} />
      </div>
      <label className="flex flex-col gap-1.5 text-[13px] font-semibold">
        Quem revisa (vai no arquivo exportado)
        <input value={review.by} onChange={(event) => setReviewer(event.target.value)} maxLength={80} placeholder="Nome ou especialidade" className="h-11 rounded-2xl border border-line bg-surface px-3.5 text-[15px] font-normal text-ink outline-none placeholder:text-muted focus:border-ink" />
      </label>
      <div className="grid grid-cols-2 gap-2.5">
        <Btn leading="download" className="h-12 gap-2 text-[15px]" disabled={!some} onClick={() => save()}>
          Exportar tudo
        </Btn>
        <Btn variant="ghost" leading="plus" className="h-12 gap-2 text-[15px]" onClick={() => file.current?.click()}>
          Importar
        </Btn>
        <input ref={file} type="file" accept="application/json,.json" className="hidden" aria-label="Arquivo de revisão" onChange={(event) => load(event.target)} />
      </div>
      {said && (
        <p role="status" className={cx("rounded-2xl px-4 py-3 text-[13.5px]", said.ok ? "bg-sage-tint text-sage-deep" : "bg-danger-tint text-danger-deep")}>
          {said.text}
        </p>
      )}
      <section>
        <div className="mb-2 flex items-center gap-2">
          <Lbl as="h2" className="min-w-0 flex-1">Achados</Lbl>
          {(["aberto", "todos"] as Filter[]).map((id) => (
            <Pick key={id} size="s" on={filter === id} onClick={() => setFilter(id)}>
              {id === "aberto" ? "Abertos" : "Todos"}
            </Pick>
          ))}
        </div>
        {shown.length ? (
          <ul className="flex flex-col gap-2">
            {shown.map((item) => (
              <FindingCard key={item.id} item={item} where={where(item.packId, item.viewId)} onOpen={() => openAt(item.packId, item.viewId, { breast: item.breast, pose: item.pose })} />
            ))}
          </ul>
        ) : (
          <Empty icon="check" title={review.findings.length ? "Nenhum achado aberto" : "Nenhum achado"} sub="Os achados anotados nas vistas aparecem aqui, com o estado e a resposta de cada um." />
        )}
      </section>
      <section>
        <Lbl as="h2" className="mb-2">Por pack</Lbl>
        <ul className="divide-y divide-line-soft rounded-card border border-line bg-surface">
          {rows.map(({ group, pack, at }) => (
            <li key={pack.id} className="flex items-center gap-3 px-4 py-3">
              <button type="button" onClick={() => openAt(pack.id, pack.views.find((view) => !review.views[`${pack.id}/${view.id}`])?.id ?? pack.views[0].id)} className="min-w-0 flex-1 text-left">
                <span className="block text-[15px] font-semibold leading-snug text-ink">{pack.title}</span>
                <span className="block text-[13px] text-muted">
                  {groupShort[group.id] ?? group.title} · {at.seen} de {at.views} vistas
                  {at.open ? ` · ${plural(at.open, "achado aberto", "achados abertos")}` : ""}
                </span>
              </button>
              {at.seen + at.open + at.closed > 0 && (
                <Btn variant="ghost" full={false} className="h-9 px-3 text-[13px]" onClick={() => save(pack.id)}>
                  Exportar
                </Btn>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
