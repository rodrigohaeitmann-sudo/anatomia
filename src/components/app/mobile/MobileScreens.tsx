"use client";

import { useMemo, useState, type ReactNode } from "react";
import {
  folderById,
  folderOf,
  folderTechniqueCount,
  folderViewCount,
  groupById,
  groupIcon,
  groupShort,
  hitKey,
  libraryEntries,
  packEntry,
  search,
  techniquesOf,
  viewCount,
  type LibraryEntry,
  type MammaplastyTechnique,
  type Pack,
  type PackGroup,
  type SearchHit,
} from "@/lib/catalog";
import { setSettings, toggleSaved, useNotes, useSettings, type Quality, type StartScreen, type TextSize } from "@/lib/store";
import { Cover } from "@/components/ui/Cover";
import { Icon, type IconName } from "@/components/ui/Icon";
import { useDialog } from "@/components/ui/focus";
import { BackHeader, Btn, Card, Chip, Circ, cx, Empty, Group, H1, Highlight, Lbl, Pick, SearchField, Seg, Switch, Brand } from "@/components/ui/kit";
import type { AppNav } from "../nav";
import { HistoryContent, ReviewContent, SourcesContent } from "../AboutScreens";
import { AboutContent, NoteCard, PurposeLine, useContinue, usePackProgress, usePractice } from "../shared";

// ---- frame -----------------------------------------------------------------------------------------------

const tabs: { id: "home" | "library" | "notes" | "profile"; icon: IconName; label: string }[] = [
  { id: "home", icon: "home", label: "Início" },
  { id: "library", icon: "book", label: "Biblioteca" },
  { id: "notes", icon: "pen", label: "Anotações" },
  { id: "profile", icon: "user", label: "Perfil" },
];

/** Floating tab bar of the phone app. */
export function MTabs({ nav }: { nav: AppNav }) {
  const active = nav.route.name;
  return (
    <nav aria-label="Navegação principal" className="fixed inset-x-4 bottom-[max(10px,env(safe-area-inset-bottom))] z-30 mx-auto flex h-[74px] max-w-[528px] items-center justify-around rounded-[30px] bg-surface px-2 shadow-up">
      {tabs.map((tab) => {
        const on = tab.id === active;
        return (
          <button
            key={tab.id}
            type="button"
            aria-current={on ? "page" : undefined}
            onClick={() => (on ? undefined : nav.go({ name: tab.id }))}
            className={cx("flex flex-col items-center gap-[5px] rounded-[20px] px-3.5 py-[9px] transition-colors", on ? "bg-warm text-ink" : "text-ink-2")}
          >
            <Icon name={tab.icon} size={22} stroke={on ? 2 : 1.6} />
            <span className={cx("text-[12.5px]", on ? "font-semibold" : "font-medium")}>{tab.label}</span>
          </button>
        );
      })}
    </nav>
  );
}

/** A column that scrolls. Its blocks keep their height: one that clips its corners (overflow-hidden) would be flattened to make room for the rest. */
const scrolling = "flex flex-1 flex-col overflow-y-auto px-[22px] [&>*]:shrink-0";

/** Scrolling page of a tab (content width capped on tablets). */
function Page({ children, header, tabbed = true }: { children: ReactNode; header?: ReactNode; tabbed?: boolean }) {
  return (
    <main className="fixed inset-0 flex flex-col bg-paper pt-safe">
      <div className="mx-auto flex w-full max-w-[560px] flex-1 flex-col overflow-hidden">
        {header}
        <div className={cx(scrolling, "gap-[18px]", tabbed ? "pb-[110px]" : "pb-8")}>{children}</div>
      </div>
    </main>
  );
}

// ---- Início ----------------------------------------------------------------------------------------------

export function MHome({ nav }: { nav: AppNav }) {
  const next = useContinue();
  // whoever arrives reads first what the atlas is for
  const purpose = <PurposeLine onOpen={() => nav.go({ name: "profile", section: "sobre" })} />;
  return (
    <>
      <Page
        header={
          <div className="flex shrink-0 items-center gap-3 px-[22px] pb-3.5 pt-2.5">
            <Brand />
            <div className="flex-1" />
            <Circ icon="search" size={42} onClick={() => nav.go({ name: "search" })} label="Buscar" />
          </div>
        }
      >
        <H1 sub={next.fresh ? "Escolha um pack ou abra o modelo inteiro." : `Você parou no pack ${next.pack.title}.`}>{next.fresh ? "Comece por aqui" : "Continue de onde parou"}</H1>
        {next.fresh && purpose}
        <Card padded={false} className="overflow-hidden">
          <button type="button" onClick={() => nav.continueLast()} className="relative block w-full text-left">
            <Cover packId={next.pack.id} groupId={next.group.id} viewId={next.view.id} className="h-[164px] w-full" rounded="rounded-none" label={next.pack.title} />
            <Chip tone="ink" size="s" className="absolute left-3.5 top-3.5">
              Guiado · vista {next.index + 1} de {next.pack.views.length}
            </Chip>
          </button>
          <div className="px-[18px] pb-[18px] pt-4">
            <Lbl className="text-rose-deep">{next.pack.title}</Lbl>
            <h2 className="mt-1 text-[22px] font-semibold tracking-[-0.5px]">{next.view.title}</h2>
            <div className="mt-1 text-sm text-ink-2">{next.meta}</div>
            <div className="mt-3.5 flex gap-2.5">
              <Btn icon="arrowR" className="h-[50px] flex-1" onClick={() => nav.continueLast()}>
                {next.fresh ? "Começar" : "Continuar"}
              </Btn>
              <Btn variant="ghost" full={false} leading="present" className="h-[50px] gap-2 px-4 text-[15px]" onClick={() => nav.continueLast(true)}>
                Aula
              </Btn>
            </div>
          </div>
        </Card>
        <div>
          <Lbl as="h2" className="mb-2.5">Como quer estudar</Lbl>
          <div className="grid grid-cols-2 gap-2.5">
            {[
              { icon: "flow" as const, title: "Guiado", text: "Pack vista a vista, com rótulos e texto", run: () => nav.go({ name: "library" }) },
              { icon: "cube" as const, title: "Livre", text: "Modelo inteiro: toque em qualquer estrutura", run: () => nav.openFree() },
            ].map((item) => (
              <Card key={item.title} as="button" onClick={item.run} className="p-4 active:bg-surface-alt">
                <div className="grid h-10 w-10 place-items-center rounded-xl bg-rose-tint text-rose-deep">
                  <Icon name={item.icon} size={20} />
                </div>
                <div className="mt-3 text-base font-semibold">{item.title}</div>
                <div className="mt-1 text-[13px] leading-[1.4] text-ink-2">{item.text}</div>
              </Card>
            ))}
          </div>
        </div>
        <div>
          <Lbl as="h2" className="mb-2.5">Áreas</Lbl>
          <Group>
            {libraryEntries.map((entry) => {
              const id = entry.kind === "group" ? entry.group.id : entry.folder.id;
              return (
                <button key={id} type="button" onClick={() => nav.go({ name: "library", group: id })} className="flex w-full items-center gap-3.5 px-4 py-3 text-left active:bg-surface-alt">
                  <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-rose-tint text-rose-deep">
                    <Icon name={entry.kind === "group" ? groupIcon(entry.group.id) : "scalpel"} size={19} />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="text-base font-semibold tracking-[-0.2px]">{entry.kind === "group" ? entry.group.title : entry.folder.title}</div>
                    <div className="mt-0.5 text-[13.5px] text-muted">{entryCounts(entry)}</div>
                  </div>
                  <Icon name="chevR" size={18} color="#B6ADB1" />
                </button>
              );
            })}
          </Group>
        </div>
        {!next.fresh && purpose}
      </Page>
      <MTabs nav={nav} />
    </>
  );
}

// ---- Biblioteca ------------------------------------------------------------------------------------------

function PackRow({ pack, group, first, onOpen }: { pack: Pack; group: PackGroup; first: boolean; onOpen: () => void }) {
  const progress = usePackProgress(pack.id);
  return (
    <button type="button" onClick={onOpen} className={cx("flex w-full items-center gap-3.5 px-3.5 py-3 text-left active:bg-surface-alt", !first && "border-t border-line-soft")}>
      <Cover packId={pack.id} groupId={group.id} className="h-[60px] w-[60px]" />
      <div className="min-w-0 flex-1">
        <div className="text-[15.5px] font-semibold tracking-[-0.2px]">{pack.title}</div>
        <div className="mt-0.5 text-[13px] leading-[1.35] text-ink-2" style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
          {pack.summary}
        </div>
      </div>
      <div className="shrink-0 whitespace-nowrap text-right text-xs font-semibold text-muted">
        {pack.views.length} vistas
        {progress.count > 0 && <div className="mt-0.5 font-medium text-rose-deep">{progress.count}/{progress.total}</div>}
      </div>
    </button>
  );
}

/** "3 packs · 20 vistas", or for a folder "5 graus · 19 técnicas · 230 vistas". */
function entryCounts(entry: LibraryEntry) {
  if (entry.kind === "group") return `${entry.group.packs.length} packs · ${viewCount(entry.group)} vistas`;
  return `${entry.groups.length} graus · ${folderTechniqueCount(entry.folder)} técnicas · ${folderViewCount(entry.folder)} vistas`;
}

/** Title of a group inside its folder: "Mamoplastia redutora: ptose grau II" → "Ptose grau II". */
function subTitle(group: PackGroup) {
  const folder = folderOf(group.id);
  const short = folder && group.title.startsWith(`${folder.title}: `) ? group.title.slice(folder.title.length + 2) : group.title;
  return short.charAt(0).toUpperCase() + short.slice(1);
}

/** A subfolder of the library: a degree of the reduction mammaplasty, with its techniques. */
function FolderRow({ group, first, onOpen }: { group: PackGroup; first: boolean; onOpen: () => void }) {
  const items = techniquesOf(group.id);
  return (
    <button type="button" onClick={onOpen} className={cx("flex w-full items-center gap-3.5 px-3.5 py-3 text-left active:bg-surface-alt", !first && "border-t border-line-soft")}>
      <Cover packId={group.packs[0]?.id ?? ""} groupId={group.id} className="h-[60px] w-[60px]" />
      <div className="min-w-0 flex-1">
        <div className="text-[15.5px] font-semibold tracking-[-0.2px]">{subTitle(group)}</div>
        <div className="mt-0.5 text-[13px] leading-[1.35] text-ink-2" style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
          {items.map((item) => item.short).join(" · ")}
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-1 whitespace-nowrap text-xs font-semibold text-muted">
        {items.length} técnicas
        <Icon name="chevR" size={16} color="#B6ADB1" />
      </div>
    </button>
  );
}

export function MLibrary({ nav, group }: { nav: AppNav; group: string | null }) {
  const settings = useSettings();
  const [filter, setFilter] = useState<string | null>(group);
  const saved = settings.saved.map((id) => packEntry(id)).filter((entry): entry is NonNullable<ReturnType<typeof packEntry>> => Boolean(entry));
  const entries = libraryEntries.filter((entry) => !filter || filter === (entry.kind === "group" ? entry.group.id : entry.folder.id));
  const folderAlone = filter ? folderById(filter) : null;
  return (
    <>
      <Page header={<div className="shrink-0 px-[22px] pt-2.5"><H1>Biblioteca</H1></div>}>
        <div className="flex flex-col gap-3.5 pt-4">
          <button type="button" onClick={() => nav.go({ name: "search" })} className="flex h-[54px] items-center gap-3 rounded-full border border-line bg-surface px-[18px] text-left text-base text-muted">
            <Icon name="search" size={20} />
            Estrutura, vista ou pack
          </button>
          <div className="no-scrollbar -mx-[22px] flex gap-2 overflow-x-auto px-[22px]">
            <Pick on={!filter} onClick={() => setFilter(null)}>
              Todos
            </Pick>
            {libraryEntries.map((entry) => {
              const id = entry.kind === "group" ? entry.group.id : entry.folder.id;
              return (
                <Pick key={id} on={filter === id} onClick={() => setFilter(id)}>
                  {entry.kind === "group" ? groupShort[id] ?? entry.group.title : entry.folder.short}
                </Pick>
              );
            })}
            {saved.length > 0 && (
              <Pick on={filter === "salvos"} onClick={() => setFilter("salvos")}>
                Salvos
              </Pick>
            )}
          </div>
        </div>
        {filter === "salvos" ? (
          <section>
            <Lbl as="h2" className="mb-2.5 mt-1">Salvos · {saved.length}</Lbl>
            <Card padded={false} className="overflow-hidden">
              {saved.map((entry, index) => (
                <PackRow key={entry.pack.id} pack={entry.pack} group={entry.group} first={index === 0} onOpen={() => nav.openPack(entry.pack.id)} />
              ))}
            </Card>
          </section>
        ) : (
          entries.map((entry) =>
            entry.kind === "group" ? (
              <section key={entry.group.id}>
                <Lbl as="h2" className="mb-2.5 mt-1">
                  {entry.group.title} · {entry.group.packs.length} packs
                </Lbl>
                <Card padded={false} className="overflow-hidden">
                  {entry.group.packs.map((pack, index) => (
                    <PackRow key={pack.id} pack={pack} group={entry.group} first={index === 0} onOpen={() => nav.openPack(pack.id)} />
                  ))}
                </Card>
              </section>
            ) : (
              <section key={entry.folder.id}>
                <Lbl as="h2" className="mb-2.5 mt-1">
                  {entry.folder.title} · {entry.groups.length} graus de ptose
                </Lbl>
                {folderAlone && <p className="mb-3 text-pretty text-[14.5px] leading-normal text-ink-2">{entry.folder.description}</p>}
                <Card padded={false} className="overflow-hidden">
                  {entry.groups.map((item, index) => (
                    <FolderRow key={item.id} group={item} first={index === 0} onOpen={() => nav.go({ name: "library", group: item.id })} />
                  ))}
                </Card>
              </section>
            ),
          )
        )}
      </Page>
      <MTabs nav={nav} />
    </>
  );
}

// ---- Busca -----------------------------------------------------------------------------------------------

type SearchFilter = "all" | "structure" | "landmark" | "view" | "pack";
const searchSuggestions = ["Peitoral maior", "Pedículo", "Rotter", "Torácico longo", "Ptose"];

export function SearchResults({ hits, query, onPick, filter }: { hits: SearchHit[]; query: string; onPick: (hit: SearchHit) => void; filter: SearchFilter }) {
  const sections: { kind: SearchHit["kind"]; title: string }[] = [
    { kind: "structure", title: "Estruturas · abre no modo livre" },
    { kind: "landmark", title: "Marcos · abre no modo livre" },
    { kind: "view", title: "Vistas" },
    { kind: "pack", title: "Packs" },
  ];
  return (
    <>
      {sections
        .filter((section) => filter === "all" || filter === section.kind)
        .map((section) => {
          const items = hits.filter((hit) => hit.kind === section.kind).slice(0, filter === "all" ? 8 : 40);
          if (!items.length) return null;
          return (
            <section key={section.kind}>
              <Lbl as="h2" className="mb-2">{section.title}</Lbl>
              <Group>
                {items.map((hit) => (
                  <button key={hitKey(hit)} type="button" onClick={() => onPick(hit)} className="flex w-full items-center gap-3 px-4 py-3 text-left active:bg-surface-alt">
                    <div className="grid h-9 w-9 shrink-0 place-items-center rounded-[11px] border border-line-soft bg-surface-alt text-ink-2">
                      {hit.kind === "structure" ? <span className="h-3 w-3 rounded-full shadow-[inset_0_0_0_1px_rgba(34,28,32,.18)]" style={{ background: hit.color }} /> : <Icon name={hitIcon[hit.kind]} size={18} />}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="line-clamp-2 text-[15.5px] font-semibold leading-snug">
                        <Highlight text={hit.title} query={query} />
                      </div>
                      <div className="mt-px line-clamp-2 text-[13px] leading-snug text-muted">{hit.sub}</div>
                    </div>
                    <Icon name="chevR" size={17} color="#B6ADB1" />
                  </button>
                ))}
              </Group>
            </section>
          );
        })}
    </>
  );
}

export const hitIcon: Record<SearchHit["kind"], IconName> = { structure: "layers", landmark: "pin", view: "flow", pack: "book" };

export const openHit = (nav: AppNav, hit: SearchHit) => {
  if (hit.kind === "structure" || hit.kind === "landmark") nav.openFree(hit.id);
  else if (hit.kind === "view") nav.openView(hit.packId, hit.viewIndex);
  else nav.openPack(hit.packId);
};

export function MSearch({ nav }: { nav: AppNav }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<SearchFilter>("all");
  const hits = useMemo(() => search(query), [query]);
  const count = (kind: SearchHit["kind"]) => hits.filter((hit) => hit.kind === kind).length;
  return (
    <main className="fixed inset-0 flex flex-col bg-paper pt-safe">
      <h1 className="sr-only">Buscar</h1>
      <div className="mx-auto flex w-full max-w-[560px] flex-1 flex-col overflow-hidden">
        <div className="flex shrink-0 items-center gap-2.5 px-[18px] pb-3.5 pt-2">
          <Circ icon="chevL" onClick={() => nav.back()} label="Voltar" />
          <SearchField value={query} onChange={setQuery} autoFocus placeholder="Estrutura, marco, vista ou pack" className="flex-1" />
        </div>
        {query.trim().length >= 2 && (
          <div className="no-scrollbar flex shrink-0 gap-2 overflow-x-auto px-[22px] pb-4">
            <Pick on={filter === "all"} onClick={() => setFilter("all")}>
              Tudo · {hits.length}
            </Pick>
            <Pick on={filter === "structure"} onClick={() => setFilter("structure")}>
              Estruturas · {count("structure")}
            </Pick>
            <Pick on={filter === "landmark"} onClick={() => setFilter("landmark")}>
              Marcos · {count("landmark")}
            </Pick>
            <Pick on={filter === "view"} onClick={() => setFilter("view")}>
              Vistas · {count("view")}
            </Pick>
            <Pick on={filter === "pack"} onClick={() => setFilter("pack")}>
              Packs · {count("pack")}
            </Pick>
          </div>
        )}
        <div className={cx(scrolling, "gap-[18px] pb-8")}>
          {query.trim().length < 2 ? (
            <Empty icon="search" title="Busque no atlas" sub="Estruturas e marcos abrem no modo livre, já selecionados; vistas abrem no pack, no ponto certo. Vale o nome em português, latim ou inglês.">
              <div className="flex flex-wrap justify-center gap-2">
                {searchSuggestions.map((item) => (
                  <Pick key={item} size="s" onClick={() => setQuery(item)}>
                    {item}
                  </Pick>
                ))}
              </div>
            </Empty>
          ) : hits.length ? (
            <SearchResults hits={hits} query={query} filter={filter} onPick={(hit) => openHit(nav, hit)} />
          ) : (
            <Empty icon="search" title="Nada encontrado" sub={`Nenhuma estrutura, vista ou pack com “${query.trim()}”.`} />
          )}
        </div>
      </div>
    </main>
  );
}

// ---- Pack ------------------------------------------------------------------------------------------------

/** Way to the self-assessment of a pack, with what was learned. */
function PracticeButton({ nav, packId }: { nav: AppNav; packId: string }) {
  const { known, total } = usePractice(packId);
  return (
    <Btn variant="ghost" leading="check" onClick={() => nav.practice(packId)}>
      Autoavaliação{known > 0 ? ` · ${known} de ${total}` : ""}
    </Btn>
  );
}

export function MPack({ nav, packId }: { nav: AppNav; packId: string }) {
  const settings = useSettings();
  const entry = packEntry(packId);
  const progress = usePackProgress(packId);
  if (!entry) return null;
  const { pack, group } = entry;
  const saved = settings.saved.includes(pack.id);
  const resume = progress.lastIndex >= 0 ? progress.lastIndex : 0;
  return (
    <main className="fixed inset-0 flex flex-col bg-paper pt-safe">
      <div className="mx-auto flex w-full max-w-[560px] flex-1 flex-col overflow-hidden">
        <BackHeader eyebrow={group.title} title={pack.title} onBack={() => nav.back({ name: "library" })} action={<Circ icon="bookmark" size={44} tone={saved ? "ink" : "surface"} active={saved} onClick={() => toggleSaved(pack.id)} label={saved ? "Remover dos salvos" : "Salvar pack"} />} />
        <div className={cx(scrolling, "gap-4 pb-8")}>
          <Cover packId={pack.id} groupId={group.id} className="h-[190px] w-full" rounded="rounded-[22px]" label={pack.title} />
          <p className="text-pretty text-[15.5px] leading-normal text-ink-2">{pack.summary}</p>
          <div className="flex items-center justify-between">
            <Lbl as="h2">{pack.views.length} vistas</Lbl>
            <span className="text-[13px] text-muted">{progress.count ? `${progress.count} vistas · ${progress.percent}%` : "Nada visto ainda"}</span>
          </div>
          <Group>
            {pack.views.map((view, index) => {
              const seen = progress.seen.includes(view.id);
              const here = index === progress.lastIndex;
              return (
                <button key={view.id} type="button" onClick={() => nav.openView(pack.id, index)} className={cx("flex w-full items-center gap-3.5 px-4 py-3 text-left active:bg-surface-alt", here && "bg-surface-alt")}>
                  <span
                    className={cx("grid h-[30px] w-[30px] shrink-0 place-items-center rounded-full text-[13px] font-bold", here ? "bg-ink text-on-ink" : seen ? "bg-sage-tint text-sage-deep" : "border border-line bg-surface-alt text-muted")}
                  >
                    {seen && !here ? <Icon name="check" size={15} stroke={2.2} /> : index + 1}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[15.5px] font-semibold leading-snug">{view.title}</span>
                    {here && <span className="mt-px block text-[13px] font-medium text-rose-deep">Você parou aqui</span>}
                  </span>
                  <Icon name="chevR" size={17} color="#B6ADB1" />
                </button>
              );
            })}
          </Group>
          <Btn icon="arrowR" onClick={() => nav.openView(pack.id, resume)}>
            {progress.lastIndex >= 0 ? `Continuar na vista ${resume + 1}` : "Começar"}
          </Btn>
          <PracticeButton nav={nav} packId={pack.id} />
        </div>
      </div>
    </main>
  );
}

// ---- Mamoplastia: um grau de ptose e as suas técnicas (subpastas) ---------------------------------------------------

/** Pushed screen of the phone app: back header and a scrolling column. */
function Pushed({ header, children }: { header: ReactNode; children: ReactNode }) {
  return (
    <main className="fixed inset-0 flex flex-col bg-paper pt-safe">
      <div className="mx-auto flex w-full max-w-[560px] flex-1 flex-col overflow-hidden">
        {header}
        <div className={cx(scrolling, "gap-4 pb-8")}>{children}</div>
      </div>
    </main>
  );
}

/** The views of a pack, with what was seen. */
function useViewsOf(packId: string) {
  const entry = packEntry(packId);
  const progress = usePackProgress(packId);
  const views = (entry?.pack.views ?? []).map((view, index) => ({ view, index }));
  return { views, progress, total: views.length, seen: views.filter(({ view }) => progress.seen.includes(view.id)).length };
}

function TechniqueRow({ item, group, first, onOpen }: { item: MammaplastyTechnique; group: PackGroup; first: boolean; onOpen: () => void }) {
  const { seen, total } = useViewsOf(item.stepPack);
  return (
    <button type="button" onClick={onOpen} className={cx("flex w-full items-center gap-3.5 px-3.5 py-3 text-left active:bg-surface-alt", !first && "border-t border-line-soft")}>
      <Cover packId={item.stepPack} groupId={group.id} className="h-[60px] w-[60px]" />
      <div className="min-w-0 flex-1">
        <div className="text-[15.5px] font-semibold tracking-[-0.2px]">{item.title}</div>
        <div className="mt-0.5 text-[13px] leading-[1.35] text-ink-2" style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
          {item.summary}
        </div>
      </div>
      <div className="shrink-0 whitespace-nowrap text-right text-xs font-semibold text-muted">
        {total} vistas
        {seen > 0 && <div className="mt-0.5 font-medium text-rose-deep">{seen}/{total}</div>}
      </div>
    </button>
  );
}

/** A degree of ptosis of the reduction mammaplasty: its techniques, each a subfolder. */
export function MDegree({ nav, group }: { nav: AppNav; group: string }) {
  const entry = groupById(group);
  const folder = folderOf(group);
  if (!entry || !folder) return null;
  const items = techniquesOf(group);
  return (
    <Pushed header={<BackHeader eyebrow={folder.title} title={subTitle(entry)} onBack={() => nav.back({ name: "library", group: folder.id })} />}>
      <p className="text-pretty text-[15px] leading-normal text-ink-2">{entry.description}</p>
      <section>
        <Lbl as="h2" className="mb-2.5">Técnicas · {items.length}</Lbl>
        <Card padded={false} className="overflow-hidden">
          {items.map((item, index) => (
            <TechniqueRow key={item.key} item={item} group={entry} first={index === 0} onOpen={() => nav.go({ name: "library", group, technique: item.key })} />
          ))}
        </Card>
      </section>
    </Pushed>
  );
}

/** One technique of a degree: its step by step, from the marking to the result. */
export function MTechnique({ nav, group, technique }: { nav: AppNav; group: string; technique: string }) {
  const entry = groupById(group);
  const item = techniquesOf(group).find((candidate) => candidate.key === technique);
  const steps = useViewsOf(item?.stepPack ?? "");
  if (!entry || !item) return null;
  const resume = steps.progress.lastIndex >= 0 ? steps.progress.lastIndex : 0;
  // the steps carry their number in the title ("3. Incisão")
  const rows = (packId: string, list: typeof steps, label: (title: string, position: number) => [string, string]) =>
    list.views.map(({ view, index }, position) => {
      const seen = list.progress.seen.includes(view.id);
      const here = index === list.progress.lastIndex;
      const [number, text] = label(view.title, position);
      return (
        <button key={view.id} type="button" onClick={() => nav.openView(packId, index)} className={cx("flex w-full items-center gap-3.5 px-4 py-3 text-left active:bg-surface-alt", here && "bg-surface-alt")}>
          <span className={cx("grid h-[30px] w-[30px] shrink-0 place-items-center rounded-full text-[13px] font-bold", here ? "bg-ink text-on-ink" : seen ? "bg-sage-tint text-sage-deep" : "border border-line bg-surface-alt text-muted")}>
            {seen && !here ? <Icon name="check" size={15} stroke={2.2} /> : number}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-[15.5px] font-semibold leading-snug">{text}</span>
            {here && <span className="mt-px block text-[13px] font-medium text-rose-deep">Você parou aqui</span>}
          </span>
          <Icon name="chevR" size={17} color="#B6ADB1" />
        </button>
      );
    });
  return (
    <Pushed header={<BackHeader eyebrow={subTitle(entry)} title={item.short} onBack={() => nav.back({ name: "library", group })} />}>
      <Cover packId={item.stepPack} groupId={group} className="h-[170px] w-full" rounded="rounded-[22px]" label={item.title} />
      <div>
        <div className="text-[19px] font-semibold tracking-[-0.3px]">{item.title}</div>
        <p className="mt-1 text-pretty text-[14.5px] leading-normal text-ink-2">{item.summary}</p>
      </div>
      <section>
        <Lbl as="h2" className="mb-2.5">Passo a passo · {steps.total} vistas</Lbl>
        <Group>
          {rows(item.stepPack, steps, (title, position) => {
            const match = /^(\d+)\. (.*)$/.exec(title);
            return match ? [match[1], match[2]] : [String(position + 1), title];
          })}
        </Group>
      </section>
      <Btn icon="arrowR" onClick={() => nav.openView(item.stepPack, resume)}>
        {steps.progress.lastIndex >= 0 ? `Continuar o passo a passo na vista ${resume + 1}` : "Começar o passo a passo"}
      </Btn>
      <PracticeButton nav={nav} packId={item.stepPack} />
    </Pushed>
  );
}

// ---- Anotações -------------------------------------------------------------------------------------------

export function MNotes({ nav }: { nav: AppNav }) {
  const notes = useNotes();
  const [byPack, setByPack] = useState(false);
  const groups = useMemo(() => {
    const map = new Map<string, typeof notes>();
    notes.forEach((note) => map.set(note.packId, [...(map.get(note.packId) ?? []), note]));
    return [...map.entries()];
  }, [notes]);
  return (
    <>
      <Page header={<div className="shrink-0 px-[22px] pt-2.5"><H1 sub="Ficam presas à vista (e ao ponto do modelo) onde foram feitas.">Anotações</H1></div>}>
        {notes.length === 0 ? (
          <Empty icon="pen" title="Nenhuma anotação ainda" sub="Abra uma vista e toque em Anotar, ou use Anotar na ficha de uma estrutura.">
            <Btn full={false} className="h-12 px-5 text-[15px]" icon="arrowR" onClick={() => nav.continueLast()}>
              Abrir a última vista
            </Btn>
          </Empty>
        ) : (
          <>
            <div className="flex gap-2 pt-4">
              <Pick on={!byPack} onClick={() => setByPack(false)}>
                Todas · {notes.length}
              </Pick>
              <Pick on={byPack} onClick={() => setByPack(true)}>
                Por pack
              </Pick>
            </div>
            {byPack
              ? groups.map(([packId, items]) => (
                  <section key={packId} className="flex flex-col gap-3">
                    <Lbl>{packEntry(packId)?.pack.title ?? "Modo livre"} · {items.length}</Lbl>
                    {items.map((note) => (
                      <NoteCard key={note.id} note={note} onOpen={() => nav.openNote(note)} />
                    ))}
                  </section>
                ))
              : notes.map((note) => <NoteCard key={note.id} note={note} onOpen={() => nav.openNote(note)} />)}
          </>
        )}
      </Page>
      <MTabs nav={nav} />
    </>
  );
}

// ---- Perfil ----------------------------------------------------------------------------------------------

function Line({ title, sub, right, below }: { title: string; sub?: string; right?: ReactNode; below?: ReactNode }) {
  return (
    <div className="px-4 py-[13px]">
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1">
          <div className="text-[15.5px] font-semibold">{title}</div>
          {sub && <div className="mt-px text-[13px] leading-snug text-muted">{sub}</div>}
        </div>
        {right}
      </div>
      {below && <div className="mt-3">{below}</div>}
    </div>
  );
}

export const startOptions: { value: StartScreen; label: string }[] = [
  { value: "home", label: "Início" },
  { value: "guided", label: "Guiado" },
  { value: "free", label: "Livre" },
];
export const sizeOptions: { value: TextSize; label: string }[] = [
  { value: "s", label: "P" },
  { value: "m", label: "M" },
  { value: "l", label: "G" },
];
export const qualityOptions: { value: Quality; label: string }[] = [
  { value: "auto", label: "Automática" },
  { value: "low", label: "Leve" },
  { value: "high", label: "Completa" },
];

/** pages about the model, each with its own address (#/ajustes/<id>) */
export const aboutTitles = {
  sobre: { title: "Sobre o modelo", sub: "Para que serve, como usar, de que é feito e o que é esquemático" },
  fontes: { title: "Fontes e licenças", sub: "Visible Human, BodyParts3D, Z-Anatomy e literatura" },
  historico: { title: "Histórico do modelo", sub: "O que mudou em cada versão, com as medidas" },
  revisao: { title: "Revisão por especialista", sub: "Achados por pack, com o estado e a resposta de cada um" },
} as const;

export function MAbout({ nav, section }: { nav: AppNav; section: keyof typeof aboutTitles }) {
  return (
    <Page tabbed={false} header={<BackHeader title={aboutTitles[section].title} onBack={() => nav.back({ name: "profile" })} />}>
      {section === "sobre" ? <AboutContent /> : section === "fontes" ? <SourcesContent /> : section === "historico" ? <HistoryContent /> : <ReviewContent nav={nav} />}
    </Page>
  );
}

export function MProfile({ nav }: { nav: AppNav }) {
  const settings = useSettings();
  const notes = useNotes();
  return (
    <>
      <Page header={<div className="shrink-0 px-[22px] pt-2.5"><H1>Perfil</H1></div>}>
        <div className="pt-4">
          <Card className="flex items-center gap-3.5 p-4">
            <div className="grid h-[54px] w-[54px] shrink-0 place-items-center rounded-full bg-ink text-on-ink">
              <Icon name="user" size={24} />
            </div>
            <div className="min-w-0 flex-1">
              <div className="text-lg font-semibold">Neste aparelho</div>
              <div className="text-[13.5px] text-muted">Progresso, {notes.length} {notes.length === 1 ? "anotação" : "anotações"} e ajustes ficam salvos neste navegador</div>
            </div>
          </Card>
        </div>
        <section>
          <Lbl as="h2" className="mb-2">Estudo</Lbl>
          <Group>
            <Line title="Ao abrir o app" sub="Início, a última vista guiada ou o modelo inteiro" below={<Seg size="s" options={startOptions} value={settings.startScreen} onChange={(value) => setSettings({ startScreen: value })} label="Ao abrir o app" />} />
            <Line title="Rótulos na vista" sub="Mostrar nomes junto aos pinos" right={<Switch on={settings.labelNames} onChange={(value) => setSettings({ labelNames: value })} label="Rótulos na vista" />} />
            <Line title="Texto da vista" sub="Tamanho no painel e no modo aula" right={<Seg size="s" className="w-[150px]" options={sizeOptions} value={settings.textSize} onChange={(value) => setSettings({ textSize: value })} label="Texto da vista" />} />
          </Group>
        </section>
        <section>
          <Lbl as="h2" className="mb-2">Visualizador</Lbl>
          <Group>
            <Line title="Qualidade do modelo" sub="Automática: modelo leve (0,7 milhão de triângulos) no celular, completo no computador" below={<Seg size="s" options={qualityOptions} value={settings.quality} onChange={(value) => setSettings({ quality: value })} label="Qualidade do modelo" />} />
            <Line title="Uso sem internet" sub="Instale o app (menu do navegador → Instalar app). Depois do primeiro acesso, os packs abertos funcionam offline." />
            <Line title="Anotações no modo aula" sub="Mostrar suas notas pessoais durante a apresentação" right={<Switch on={settings.presentNotes} onChange={(value) => setSettings({ presentNotes: value })} label="Anotações no modo aula" />} />
          </Group>
        </section>
        <section>
          <Lbl as="h2" className="mb-2">Sobre</Lbl>
          <Group>
            {(Object.keys(aboutTitles) as (keyof typeof aboutTitles)[]).map((id) => (
              <button key={id} type="button" onClick={() => nav.go({ name: "profile", section: id })} className="w-full text-left active:bg-surface-alt">
                <Line title={aboutTitles[id].title} sub={aboutTitles[id].sub} right={<Icon name="chevR" size={17} color="#B6ADB1" />} />
              </button>
            ))}
          </Group>
        </section>
      </Page>
      <MTabs nav={nav} />
    </>
  );
}

// ---- sheet -----------------------------------------------------------------------------------------------

/** Modal bottom sheet (scrim, handle, title, close). */
export function MSheet({ open, onClose, eyebrow, title, children, maxHeight = "85dvh" }: { open: boolean; onClose: () => void; eyebrow?: string; title: string; children: ReactNode; maxHeight?: string }) {
  const box = useDialog(open, onClose);
  return (
    <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title} className={cx("fixed inset-0 z-50 flex items-end justify-center bg-[rgba(20,15,17,.45)] outline-none transition-opacity duration-300", open ? "pointer-events-auto opacity-100" : "pointer-events-none opacity-0")} onClick={onClose}>
      <div className={cx("flex w-full max-w-[640px] flex-col rounded-t-[28px] bg-surface shadow-sheet-lg transition-transform duration-300", open ? "translate-y-0" : "translate-y-12")} style={{ maxHeight }} onClick={(event) => event.stopPropagation()}>
        <div className="flex justify-center pb-1.5 pt-2.5">
          <div className="h-[5px] w-12 rounded-[3px] bg-line" />
        </div>
        <div className="flex items-start gap-3 border-b border-line-soft px-[22px] pb-4 pt-1.5">
          <div className="min-w-0 flex-1">
            {eyebrow && <Lbl className="mb-1 text-rose-deep">{eyebrow}</Lbl>}
            <h2 className="text-2xl font-semibold tracking-[-0.6px]">{title}</h2>
          </div>
          <Circ icon="x" size={40} iconSize={17} onClick={onClose} label="Fechar" />
        </div>
        <div className="overflow-y-auto px-[22px] pb-[calc(22px+env(safe-area-inset-bottom))] pt-[18px]">{children}</div>
      </div>
    </div>
  );
}
