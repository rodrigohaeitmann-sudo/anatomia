# Contexto do projeto

MamaFlow Anatomia é um atlas 3D interativo de **anatomia e cirurgia da mama para estudo e ensino médico** (mastologia, cirurgia plástica e áreas próximas). O app mostra a mama, a parede torácica e a axila camada por camada, as formas da mama (ptose, hipertrofia) e as operações passo a passo (mamoplastia redutora, mastectomia, grande dorsal, TRAM). A pele e as mamas vêm de um corpo doado à ciência (Visible Human Project, NIH); não há imagens de pacientes. A finalidade está descrita no `README.md` e na página "Sobre o modelo" do app.

## Conteúdo

- Tom clínico e didático. Estruturas com o nome da Terminologia Anatômica em português; o que é esquemático aparece como esquemático; o que vem da literatura traz a referência.
- O interesse de cada vista é anatômico ou cirúrgico: título, rótulos, medidas e texto dizem o que se estuda nela. Não criar figuras sem esse contexto.
- Não afirmar validação clínica: a revisão por especialistas ainda não aconteceu.

## Como conferir a forma

1. **Por medidas, primeiro:** `npm run check` (`-- --list` mostra as suítes; `-- <suíte>` roda uma). Marcos, trajetos, fáscias, pele, volumes, passos das operações, posições do braço.
2. **Por pranchas técnicas:** cortes, perfis, curvas de nível e mapas na carta da mama, com título, escala em mm e nomes. Servem melhor que uma figura da pele solta, porque mostram o número do defeito.
3. **Por capturas do app**, quando o que se confere é o acabamento: com a interface e os rótulos, na vista que a pessoa vê; para emendas e pontos na pele, um recorte pequeno transformado em mapa de contraste.

## Trabalho no código

- App: Next.js (exportação estática), React Three Fiber, Tailwind. `npm run dev`, `npm run lint`, `npm run typecheck`, `npm run build`.
- Geometria: scripts Python em `scripts/hybrid` (dependências em `scripts/hybrid/requirements.txt`; processo e ordem no `scripts/hybrid/README.md`). Os dados em `src/data` e `public/models/hybrid` são sempre a saída de um script: corrigir o script e gerar de novo, nunca o arquivo.
- Mudou um arquivo em `public/models` ou `public/covers`: `node scripts/asset-versions.mjs` e versionar `src/data/assetVersions.json` e `public/sw.js` (o cache do uso sem internet leva o nome desse conjunto de arquivos).
- Planos, decisões e limitações: `docs/`. Fontes e licenças: `ATTRIBUTIONS.md`.
