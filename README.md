# Anatomia Cirúrgica em Mastologia

Atlas anatômico 3D interativo para mastologia, organizado em packs de visualização.

## Stack

- Next.js App Router
- React + TypeScript
- Tailwind CSS
- Three.js, React Three Fiber e Drei
- Export estático preparado para GitHub Pages

## Funcionalidades

- Instalável como app (PWA): no Android, "Instalar app"; no iPhone, Safari → Compartilhar → "Adicionar à Tela de Início". Funciona offline após o primeiro acesso.
- Interface **MamaFlow Anatomia** (tema do MamaFlow: areia, tinta e rosa, fonte Geist), com dois modos de estudo: **Guiado** (pack vista a vista, com câmera, rótulos e texto prontos) e **Livre** (o modelo inteiro aberto; a estrutura tocada abre a ficha).
  - Celular (abaixo de 1024 px): abas Início, Biblioteca, Anotações e Perfil; busca por estrutura, vista ou pack; tela do pack com progresso. O visualizador ocupa a tela, com título e Guiado/Livre no topo, botões de centralizar, rótulos, modo aula e "mais" ao lado, texto da vista com navegação entre vistas e um dock com Camadas, Corte, Forma, Braço e Anotar. A ficha anatômica abre numa folha inferior (Isolar, Ocultar, Transparência, Anotar; abas Resumo, Relações e Cirurgia).
  - Web: barra lateral com busca (⌘K), visualizador em três painéis (vistas, modelo com barra de ferramentas, texto da vista ou ficha), modo livre com coluna de ferramentas e atalhos de teclado (← → vistas, L rótulos, A anotar, R centralizar, F foco, Esc).
  - **Continuar de onde parei** (última vista, com forma da mama e posição do braço), **anotações pessoais** presas a um ponto do modelo na vista e **modo aula** (paisagem no celular, tela cheia na web, com laser, caneta e rótulos). Progresso, anotações e ajustes ficam no aparelho (localStorage).
  - Estudo (marcos, régua, autoavaliação, revisão), Dissecção e a lista de estruturas ficam em "Mais ferramentas". Rótulos viram pinos com nome e desobstrução automática.
- Cortes transversal, sagital e coronal com tampas coloridas no 3D e vista 2D do corte (estilo TC) com identificação por toque.
- Seleção por toque com ficha anatômica: origem, inserção, inervação, vascularização, ação, marcos e relevância cirúrgica. Porções musculares selecionáveis (partes do peitoral maior, deltoide e trapézio; cabeças do tríceps e do bíceps; digitações do serrátil anterior e fascículos do peitoral menor por costela).
- Aba **Estudo** (`docs/plano-marcos-anatomicos.md`): 71 marcos ósseos e hilos com ficha; áreas de origem e inserção sobre os ossos; direção das fibras; marcação pré-operatória na pele; zonas probabilísticas de perfurantes (LICAP, TDAP, IMAP); régua em mm; mapa de distância até nervos e vasos; quadro "Modelo × literatura" e variações com referências; autoavaliação "encontre o marco"; revisão do especialista exportável.
- Packs de visualização por grupo (`src/data/packs.ts`), cada um com várias vistas:
  - Mama: anatomia da mama (camadas, parênquima, cortes sagital e transversal), ptose mamária (perfis sem ptose e graus I–III de Regnault, frente, por dentro, corte sagital), mamoplastia redutora por grau de ptose (que técnica para que mama), irrigação e inervação (fontes, ramos que entram na mama, septo de Würinger, nervos do complexo areolopapilar), drenagem linfática, planos de reconstrução.
  - Mamoplastia redutora, um grupo por grau (ptose I, II e III, G3 e G4), com o passo a passo de cada técnica, da marcação ao resultado. No celular, a mamoplastia é uma pasta com uma subpasta por grau, e cada técnica abre o seu passo a passo.
  - Reconstrução mamária: mastectomia total com incisão elíptica e reconstrução imediata com os retalhos miocutâneos pediculados do grande dorsal (com implante) e TRAM, passo a passo.
  - Axila: dissecção axilar (fáscia e músculos → limites sem fáscia → zona de dissecção projetada → níveis de Berg) e marcos anatômicos (nervos a preservar, eixo vascular, Rotter, corte transversal).
  - Retalhos: grande dorsal (músculo, pedículo, plano GD–serrátil, triângulos, arco de rotação) e toracolateral (pedículos, zona doadora, corte).
  - Parede torácica e ombro.
  Cada vista define as estruturas, o enquadramento, rótulos e zonas ancorados em pontos reais das estruturas, e opcionalmente corte, espaço ou manipulação. Link direto: `#pack/vista`.
- Dissecção livre: profundidade por camadas, janelas de pele, estruturas rebatidas e transpostas (transformações rígidas), vista explodida e espaços cirúrgicos com paredes destacadas.
- Posição do membro superior (botão **Braço** e vistas com posição nos packs): anatômica, abdução 90° na braçadeira, flexão 90° em decúbito lateral e mão na nuca. Músculos, vasos e nervos são deformados pela posição (pesos anatômicos, quatérnios duais, fibras esticadas entre origem e inserção, volume muscular, deslizamento sobre o tórax), com animação; marcos, fixações, fibras, rótulos e corte acompanham. Plano, método e limitações: `docs/movimento-membro-superior.md`.

- Forma da mama (botão **Mama** e pack Ptose mamária): sem ptose ou ptose graus I, II e III, cada grau com a hipertrofia que costuma acompanhá-lo (leve, moderada, acentuada), e as mamas G3 e G4 (hipertrofia graus III e IV de Berrocal Revueltas). O seletor mostra também o peso que uma redução retiraria e o grau que isso dá. Pele, corpo adiposo, lobos, ductos e ligamentos das duas mamas são deformados por um mesmo mapa (fluxo incompressível preso à parede torácica, mais o crescimento do monte), calculado no aparelho a partir de parâmetros medidos nas malhas; o mamilo acompanha sem esticar e a aréola é um círculo em todos os estados; rótulos, marcação na pele, zonas e corte acompanham. Cada estado mostra as medidas tiradas no próprio modelo (mamilo × sulco, fúrcula–mamilo, mamilo–sulco, volume) e o grau de Regnault que resulta delas. Plano, especificação das técnicas e limitações: `docs/plano-mamoplastia.md`.
- Mamoplastia redutora por grau de ptose (um grupo da biblioteca por grau; `docs/plano-mamoplastia-tecnicas.md`): sete técnicas em 19 combinações de técnica e mama. Ptose I: periareolar de Benelli (round block, pedículo central e cunha central inferior) e Lejour (vertical com pedículo superior). Ptose II: Pitanguy, Wise com pedículo inferior, vertical com pedículo superomedial e Lejour. Ptose III e G3: Pitanguy, Wise com pedículo inferior, vertical com pedículo superomedial e Wise com pedículo superomedial (Orlando e Guthrie). G4: essas quatro e o enxerto livre do complexo areolopapilar (Thorek), com a coleta do enxerto, a amputação do polo inferior, o leito no vértice do cone e a enxertia. O pack "Mamoplastia redutora: técnica por grau de ptose" (grupo Mama) resume, por mama, o que cada técnica tira, deixa e conserva. Para cada técnica, três vistas: a **marcação** na pele em pé, desenhada ao longo do eixo da própria mama (ponto A pela projeção do sulco no meridiano, pontos nomeados, comprimentos medidos sobre a pele), o **pedículo** como volume 3D com os vasos e nervos que conserva e os que perde, e a **ressecção** com volume e peso estimados. As peças são malhas fechadas geradas pelo pipeline (de 46 a 526 kB por mama) e acompanham a forma da mama; o binário de cada mama só é baixado quando uma peça dela aparece.
- Mamoplastia passo a passo (um pack por técnica e por mama), com a paciente em pé: marcação com as medidas (ascensão do complexo areolopapilar, A–B, A–C, B–D, C–E, D–E, B–C, pilares verticais), redução da aréola com o areolótomo, incisão e desepitelização, ressecção, transposição do complexo areolopapilar com os vasos do pedículo, o fechamento em etapas próprias de cada técnica (pilares, ponto em T, sutura vertical, sutura no sulco, aréola; no Pitanguy, a pele fechada sobre a aréola, a marcação no vértice do cone e a abertura; na periareolar, os pilares e a cerclagem em bolsa; no Thorek, o leito e o enxerto) e o resultado esperado. Passar de um passo ao seguinte anima o tecido; nas suturas, cada cor liga as duas bordas que se encontram e os fios mostram os pontos. Todos os vasos e nervos da mama acompanham a cirurgia trecho a trecho (o que está na peça sai com ela; o que está no pedículo se dobra e é sepultado com ele) e podem ser ocultados ou ligados no grupo **Passo a passo: esta técnica** do menu de estruturas; a pele pode ser deixada opaca ou transparente em qualquer passo, e essas escolhas valem para todos os passos da técnica. A troca de passo é suave (fades, câmera deslizando) e setas mostram o movimento de cada passo; o botão **Rever** repete a animação. O resultado traz as cicatrizes e as medidas antes e depois (mamilo × sulco, fúrcula–mamilo, mamilo–sulco, pilar vertical, aréola, projeção, volume), com o polo inferior redondo, como numa mama em repouso. O pedículo é mostrado inteiro, da entrada das suas artérias pela parede torácica até o complexo areolopapilar, com a base presa à parede em todos os passos; a transposição o gira em arco sobre a base, com um colar de tecido que vai com a aréola, e, em todos os quadros, pedículo, derme, pilares, vasos e nervos ficam atrás da aréola. Com a pele transparente, a pele da mama operada é um contorno (densa na borda, quase invisível de frente), as peças são opacas e o pedículo é translúcido, com as artérias que conserva à vista; depois da ressecção, só as artérias que chegam ao mamilo ficam na vista. Cada técnica baixa 0,8–1,2 MB de quadros-chave quando é aberta. Como é calculado e limitações: `docs/plano-mamoplastia.md`, fase 4.
- Mastectomia e reconstrução com retalhos miocutâneos (grupo **Reconstrução mamária**; `docs/plano-retalhos-miocutaneos.md`), na mama do modelo (443 mL). **Mastectomia** (6 passos): elipse transversa de 17,7 × 6,1 cm com o complexo areolopapilar, retalhos com 6 mm de subcutâneo erguidos sobre os limites da dissecção, peça em bloco com a fáscia do peitoral maior, leito côncavo e fechamento. **Grande dorsal com implante** (10 passos): fuso transverso na linha do sutiã, com perfurantes ligando a ilha ao músculo, liberação do músculo, pedículo toracodorsal na face profunda (ramo do serrátil ligado, nervo seccionado), túnel axilar alto com o pedículo sem tração, fechamento do dorso com cicatriz horizontal, implante de 210 mL e inserção com a ilha girada sobre o músculo até deitar no defeito. **TRAM pediculado** (10 passos): lente do abdome inferior com as zonas de Hartrampf e os volumes de cada uma, perfurantes, bainha anterior aberta, reto levantado da bainha posterior com os vasos epigástricos superiores, subida pelo túnel do lado da mama girando 180°, com o músculo girando junto, enrolado num feixe que faz a curva sob o rebordo costal (o abaulamento epigástrico), inserção, fechamento da bainha e abdominoplastia com o umbigo exteriorizado. A parede abdominal (retos, oblíquos, vasos epigástricos e ilíacos, osso do quadril) vem do Z-Anatomy e do BodyParts3D, acomodada sob a pele feminina. Os quadros são gerados e conferidos por `npm run flaps:hybrid` e somam 4,0 MB, baixados por técnica.
- Mamoplastia em G3 e G4: mamas com ptose grau III e hipertrofia grau III (G3, 1,7 L) ou gigantomastia (G4, 2,1 L) de Berrocal Revueltas, pelo peso que a redução retira, com marcação, pedículo, ressecção e passo a passo completo de cada técnica. Os pedículos são afinados e os retalhos de pele deixados com 15 mm ou mais até uma mama de 700 ou 850 mL, sem cortar a camada dos vasos em que cada pedículo se apoia. As peças pesam de 728 a 1.192 g, cada uma com o seu grau de Berrocal. Vasos e nervos alongados (a perfurante do 2º espaço passa de 241 mm na ptose II para 343 mm em G4) e mantidos sob a pele em todos os estados, com o comprimento de cada ramo na ficha. Detalhes, volumes e limitações: `docs/plano-mamoplastia-g3-g4.md`.
- Anatomia da mama enriquecida pela literatura (pack Irrigação e inervação da mama): perfurantes da torácica interna (2º–4º espaços), ramos mamários da torácica lateral, perfurantes intercostais anteriores (4º–6º), ramo mamário da toracoacromial, septo horizontal de Würinger com os ligamentos medial e lateral, ligamento do sulco inframamário, ramo cutâneo lateral do 4º nervo intercostal (profundo e superficial) e ramos cutâneos laterais e anteriores do 3º ao 5º. São 10 estruturas **esquemáticas**: linhas de centro e lâminas traçadas por regras da literatura sobre marcos medidos nas malhas reais (costelas e espaços intercostais, troncos de origem, parede, pele, mamilo, sulco), 67 kB. As malhas são construídas no aparelho e acompanham a forma da mama mantendo o calibre. Cada ficha traz o aviso, o trajeto, a relevância para os pedículos e as referências.

## Desenvolvimento

```bash
npm install
npm run dev
```

Validações locais:

```bash
npm run lint
npm run typecheck
npm run build
```

## Modelo anatômico

O visualizador usa um **modelo híbrido feminino** (`public/models/hybrid/torso-female-hybrid.glb`, 8,9 MB com meshopt, 2,0 milhões de triângulos, 223 malhas). Ele combina:

- **pele e mamas do Visible Human Female (NIH/HRA)**: gordura, lobos, ductos, seios lactíferos, ligamentos de Cooper, mamilo e aréola;
- **esqueleto, músculos, vasos e nervos reais do BodyParts3D 4.3**: pedículo toracodorsal, vasos axilares, subescapulares, torácicos laterais, toracoacromiais e intercostais; plexo braquial, nervos toracodorsal, torácico longo, peitorais e intercostobraquial;
- **grande dorsal do BodyParts3D 3.0**;
- **linfonodos axilares e fáscias do Z-Anatomy**.

As malhas do modelo vêm de exames e atlas publicados e não são redesenhadas. A exceção é a camada esquemática da mama (ver "Forma da mama" acima e `ATTRIBUTIONS.md`), identificada como tal na lista de estruturas e nas fichas. Os guias cirúrgicos (ilha de pele, incisões, loja, dreno) são marcações didáticas ancoradas em marcos anatômicos calculados das malhas.

Os estados da mama (ptose) não alteram o arquivo do modelo: são deformações das malhas reais aplicadas no app (`npm run breast:hybrid` regenera a carta e os parâmetros).

O processo (registro entre fontes, preservação das referências anatômicas, limitações) está em `scripts/hybrid/README.md`. As atribuições estão em `ATTRIBUTIONS.md`.

Para regenerar:

```bash
pip install -r scripts/hybrid/requirements.txt
npm run fetch:hybrid
npm run build:hybrid
```

## Deploy no GitHub Pages

O deploy está configurado para GitHub Pages via GitHub Actions. O arquivo `next.config.mjs` usa `output: "export"` e configura `basePath`/`assetPrefix` durante GitHub Actions para publicar o app no subcaminho do repositório.

Para acessar o app pelo link do GitHub Pages:

1. Envie a branch `main` para o GitHub.
2. No GitHub, acesse **Settings → Pages**.
3. Em **Build and deployment**, selecione **Source: GitHub Actions**.
4. Execute ou aguarde o workflow **Deploy GitHub Pages**.
5. Acesse `https://rodrigohaeitmann-sudo.github.io/anatomia/`.

O workflow `.github/workflows/deploy.yml` instala dependências, gera o export estático em `out`, adiciona `.nojekyll`, envia o artefato e publica com `actions/deploy-pages`.

## Aviso

Este MVP usa conteúdo e geometria demonstrativos. O material deve ser revisado por especialistas antes de uso educacional formal ou clínico.
