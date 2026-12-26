# Modelo híbrido feminino do tronco

Pipeline que gera `public/models/hybrid/torso-female-hybrid.glb` e `src/data/hybridTorsoManifest.json`.

Nenhuma estrutura anatômica é modelada à mão: vasos, nervos, músculos, ossos, pele e mama são malhas segmentadas das fontes abaixo.

| Camada | Fonte | Malhas | Triângulos |
|---|---|---:|---:|
| Pele (tronco e braços) com as tampas dos cortes, mamas (gordura, lobos, ductos, seios lactíferos, ligamentos de Cooper, mamilo, aréola) | HRA / NIH – Visible Human Female v1.3 | 24 | 690 mil |
| Esqueleto, músculos, **todos os vasos e nervos nomeados** da axila, das paredes do tórax e do abdome, do dorso e do braço | BodyParts3D 4.3 (DBCLS) | 310 | 1,17 milhão |
| Grande dorsal (ausente no 4.x), dos dois lados | BodyParts3D 3.0 (DBCLS), FMA13359 | 2 | 66 mil |
| Linfonodos axilares e paraesternais, fáscias, músculos do pescoço e da parede abdominal, rádio e ulna, C6 e cóccix, nervos intercostais, supraescapular, axilar e peitoral lateral | Z-Anatomy | 77 | 300 mil |

São 413 malhas em 67 estruturas. A anatomia profunda completa é a do lado operado; a do outro lado é o espelho dela, com menos triângulos, em estruturas próprias (`contralateral-*`).

## Como as referências anatômicas são preservadas

1. **BodyParts3D é um corpo só, num referencial só.** As malhas 4.3 e 3.0 são do mesmo indivíduo (mm). Nada é escalado nem remodelado peça a peça.
2. **Z-Anatomy entra com uma única transformação de similaridade**, estimada por ICP sobre o serrátil anterior e o grande dorsal, dos dois lados. Erro: RMS de 2,2 mm, p95 de 5,7 mm.
3. **A pele e as mamas do HRA entram com uma única transformação rígida, em escala real** (ICP pele a pele no tronco, depois o plano de simetria da doadora sobre a linha média). Elas nunca mudam de forma, a não ser a face posterior da mama (item 6).
4. **O corpo profundo toma a forma do corpo da doadora** (`body_fit.py`). A fonte dele é masculina; antes, a pelve saía pelas costas da pele feminina e a escápula ficava 45 mm abaixo dela. Um único mapa suave e invertível do espaço, o mesmo para todos os tecidos, leva ossos, músculos, vasos e nervos juntos, então as relações entre eles se mantêm. Os alvos são a profundidade esperada em cada altura e direção, a base da mama, a pelve feminina, as pontas dos processos espinhosos no sulco mediano e a cintura escapular; as vértebras giram com a curva da coluna. O braço vai de articulação a articulação até os braços da doadora, abduzidos cerca de 20°.
5. **O que a fonte traz errado é corrigido no lugar** (`body_local.py`), com mapas suaves de alcance curto: torácica interna a 10–19 mm da borda do esterno, veias companheiras dos retalhos junto das artérias, hilo do grande dorsal, origem do peitoral maior no esterno, grande dorsal na crista ilíaca, torácico longo na linha axilar média, feixe do braço medial ao coracobraquial e musculocutâneo atravessando esse músculo; plano entre os dois peitorais aberto (3,4 mm), serrátil posterior inferior sob o grande dorsal, nervos intercostais no sulco da sua costela, abaixo da artéria; vasos intercostais dos dois lados trocados, porque o conjunto é apresentado espelhado e a aorta fica à esquerda. Uma aresta de vaso ou nervo que cresça mais de 12 mm interrompe a construção. No fim, nada profundo fica a menos de 2,5 a 4 mm da pele.
   **Vasos e nervos** (`body_courses.py`): na fonte, e mais ainda depois do ajuste, muitos passavam por dentro de músculos e ossos ou do lado errado deles (a veia axilar à frente do peitoral menor, o nervo peitoral lateral à frente do peitoral maior, a veia cefálica através dele, o nervo radial através do tendão do grande dorsal, os vasos subclávios e axilares através da clavícula e do subclávio, os fascículos do plexo por baixo da primeira digitação do serrátil). Os trajetos do lado errado são dados ponto a ponto (`ROUTES`, `BETWEEN`); depois cada tubo sai de tudo o que não atravessa nem inerva, para o lado que lhe cabe (`SIDES`, `ENTERS`), por um deslocamento suave ao longo do trajeto. Entre a clavícula e o serrátil sobra menos espaço do que o feixe tem de largura: ali os grandes vasos se deitam nos músculos (`SOFT`), não no osso. O mesmo cálculo mantém os lados nas poses do braço. O que andou mais de 1,5 mm leva uma nota na ficha. Pedaços soltos da fonte com menos de 3 mm (8 mm nos vasos e nervos) ficam de fora (`drop_crumbs`).
   **Fáscias** (`body_fasciae.py`): as lâminas do Z-Anatomy são de outro corpo e corriam em parte dentro dos músculos. A peitoral, a deltoidea e a do tronco são assentadas como um pano, 0,7 mm sobre os músculos e ossos que cobrem, esticadas sobre os sulcos; a peitoral é antes prolongada até o tendão. A clavipeitoral vai por folhas (à frente e atrás do peitoral menor) e bainhas (subclávio; coracobraquial com a porção curta do bíceps). A camada posterior da toracolombar passa sob o grande dorsal com a forma que tem. No celular elas são simplificadas sem mexer na borda.
6. **A base posterior da mama** é comprimida em profundidade, coluna a coluna, para repousar sobre a parede torácica (espaço retromamário de 2 mm). A superfície anterior, o mamilo e a aréola ficam fixos. A magnitude está em `registration.breastConformation` no manifesto: avanço máximo de 16 mm e razão mínima de profundidade de 0,39.
7. **Lado operatório.** O BodyParts3D 4.3 só tem os ramos do plexo braquial (toracodorsal, torácico longo, peitorais, intercostobraquial) no lado **esquerdo**. Por isso o modelo é montado com o lado esquerdo da fonte, e o conjunto inteiro é refletido como um corpo único para ser apresentado como **direito**, como no roteiro cirúrgico. A reflexão global preserva todas as distâncias e relações espaciais.
8. **Referencial do viewer** (`frame.py`): os eixos do corpo, uma escala uniforme e uma translação. Os marcos anatômicos usados pelos guias cirúrgicos (mamilo, sulco inframamário, borda anterior do grande dorsal, ângulo inferior da escápula, crista ilíaca, origem do pedículo toracodorsal etc.) são calculados a partir das malhas e gravados em `landmarks`.

Cada malha do GLB tem nó próprio. Os `extras` do nó registram a fonte, o nome original, o ID FMA e a licença. O manifesto repete isso em `meshes`.

## Reproduzir

```bash
pip install -r scripts/hybrid/requirements.txt
npm run fetch:hybrid   # baixa as fontes (~140 MB) em assets/source/hybrid/ e extrai o Z-Anatomy
npm run build:hybrid   # registra, monta, gera o manifesto e comprime com meshopt (gltfpack)
```

Os alvos do ajuste do corpo ficam em `body-fit.json` (versionado, para o modelo sair igual em qualquer máquina); `python3 scripts/hybrid/body_fit.py` os resolve de novo.

**Pele** (`body_skin.py`). Da pele inteira da doadora ficam o tronco, com a base do pescoço e a raiz das coxas, e os dois braços com as mãos. Tronco e braço são cortados na mesma linha, da axila ao alto do ombro, e aparecem contínuos quando estão os dois na tela. Cada corte tem uma tampa lisa (`hra_closure-*`), que não é anatomia: o app a mostra só com a pele opaca, para esconder o interior oco. A pele escaneada não tem axila, porque o braço encosta no tórax; as duas faces que se tocam ali são modeladas (`hra_axilla-*`) e só aparecem com o braço levantado. O GLB do celular sai do próprio pipeline, simplificado por tecido (`MOBILE_KEEP`: pele, aréola e mamilo inteiros).

Ordem completa, depois de mudar o modelo: `build:hybrid` → `layers:hybrid` → `breast:hybrid` → `habitus:hybrid` → `mammaplasty:hybrid` → `flaps:hybrid` → `poses:hybrid` → `build_landmark_cards.py` → `history:hybrid` → `npm run check`. Os comandos `:hybrid` decodificam o modelo antes de começar: não rode dois ao mesmo tempo (os scripts Python, chamados direto, podem correr em paralelo).

**Dentro ou fora de uma malha** (`surface.py`). `Surface` acha o ponto mais próximo da superfície e a distância com sinal; `Inside` diz se um ponto está dentro de um músculo ou osso mesmo quando a malha é aberta ou dobrada (número de voltas, com os triângulos distantes somados em grupos e a conta exata só onde a soma fica em dúvida).

`select_bp3d43.py` regenera `bp3d43-selection.json`, a lista curada de malhas do 4.3 com regras explícitas por nome. Rode-o só para mudar a seleção. O arquivo versionado garante builds idênticos; `--check` confere, sem rede, que cada malha dele tem a sua regra (faz parte da suíte `historico`).

## Camadas de estudo (marcos, fixações, fibras, marcação, zonas)

```bash
npm run layers:hybrid  # extract_zanatomy_skeleton.mjs → decode_model.mjs → build_anatomy_layers.py → build_skin_lines.py (~3 min)
```

Gera `src/data/anatomyLayers.json` (metadados, pontos, linhas, medidas) e `public/models/hybrid/anatomy-layers.bin` (áreas de fixação, fibras e amostras de partição, quantizadas em 16 bits). Tudo é calculado sobre a geometria publicada no GLB desktop, que `decode_model.mjs` decodifica.

| Camada | Como é obtida |
|---|---|
| Marcos ósseos | Rótulos do esqueleto do Z-Anatomy. Cada osso do Z-Anatomy é ajustado ao osso do BodyParts3D (similaridade global + ajuste rígido por osso; erro mediano 0,1–1,4 mm). A ponta da linha-guia que toca o osso é projetada na superfície do osso do modelo. Incisura jugular, xifoide, processos espinhosos e rótulos das costelas são calculados nas malhas. |
| Áreas de fixação | Superfícies de origem/inserção do Z-Anatomy, transferidas pelo mesmo ajuste e projetadas no osso. A classificação origem/inserção vem de tabela própria (o rótulo o/e da fonte diverge em ~1/3 das áreas). Grande dorsal, redondo maior e coracobraquial no úmero e cabeça curta do bíceps no coracoide: contato < 1,6 mm entre as malhas do músculo e do osso. |
| Fibras | Campo harmônico na superfície de cada músculo (Laplaciano cotangente; u = 0 na origem, 1 na inserção; Choi & Blemker 2013) e linhas de corrente do gradiente, espaçadas pelo lado da origem. |
| Digitações / fascículos | Partição harmônica do serrátil anterior e do peitoral menor pela costela de origem. |
| Hilos | Primeiro contato (< 3 mm) da artéria/nervo com o músculo, a partir da origem da artéria subescapular. |
| Marcação na pele | Pontos (processos ósseos e espaços intercostais) projetados na pele e sete linhas, feitas em separado por `build_skin_lines.py` como se palpam ou se veem: sulco inframamário na prega da própria pele, clavícula sobre a parte do osso mais perto da pele, margem medial da escápula vista de trás, linhas esternal e hemiclavicular nos seus planos verticais, prega axilar anterior onde a borda do peitoral maior está a menos de 20 mm da pele, borda livre do grande dorsal da prega axilar posterior à crista ilíaca. São o gabarito da ferramenta "Desenhar na pele". |
| Zonas de perfurantes | Faixas desenhadas com as distâncias da literatura (`src/data/literature.ts`) medidas ao longo do contorno da pele a partir das referências do modelo. São probabilísticas; nenhum vaso é modelado. |

## Anatomia esquemática da mama

```bash
npm run anatomy:breast   # decode_model.mjs → build_breast_anatomy.py (~1 min; `-- --figures DIR` grava renders de conferência)
```

Gera `src/data/breastAnatomy.json`: 10 estruturas que as fontes não trazem e que diferenciam os pedículos da mamoplastia. São as únicas estruturas do app que não vêm de segmentação; aparecem com a fonte "Esquemático (literatura)" e com aviso na ficha.

| Estrutura | Regra do traçado | Referência |
|---|---|---|
| Perfurantes da torácica interna (2º–4º espaços) | Do tronco real, pelo meio do espaço intercostal ao lado da borda esternal, através do peitoral maior; depois no subcutâneo (10 → 6 mm da pele) até as bordas superomedial e medial da aréola | van Deventer 2004; O'Dey et al. 2007 |
| Ramos mamários laterais | Do tronco real da torácica lateral, contornando a borda medida do peitoral maior; subcutâneo até a borda lateral da aréola | idem |
| Perfurantes intercostais anteriores (4º–6º espaços) | Do espaço intercostal, 1,5–2 cm medial ao meridiano, através da parede; seguem o septo até a região retroareolar | Würinger et al. 1998 |
| Ramo mamário da toracoacromial | Da ponta do ramo peitoral real, sob o peitoral maior até o 4º espaço; perfura e segue a face cranial do septo | Würinger et al. 1998 |
| Septo horizontal | Lâmina da parede, ao longo da linha medida da 5ª costela, até 9 mm atrás do mamilo | Würinger et al. 1998 |
| Ligamentos medial e lateral | Lâminas verticais nos limites medidos do corpo adiposo, da parede à derme, do septo até a 2ª/3ª costela | Würinger et al. 1998 |
| Ligamento do sulco inframamário | Faixa da parede (9 mm acima) à derme, ao longo do sulco medido na pele | Bayati & Seckel 1995 |
| Ramo cutâneo lateral do 4º intercostal | Emerge no 4º espaço perto da linha axilar média; ramo profundo sobre a parede (fáscia) até o meio da mama e daí ao mamilo junto ao septo; ramo superficial pelo subcutâneo | Schlenz et al. 2000 |
| Ramos cutâneos laterais (3º, 5º) e anteriores (3º–5º) | Dos espaços correspondentes, pelo subcutâneo, até a pele lateral/medial e a borda da aréola | Schlenz et al. 2000 |

Alturas das costelas e dos espaços, troncos de origem, borda do peitoral maior, parede (envoltória externa de músculos, costelas e cartilagens), pele, aréola, mamilo e sulco são **medidos nas malhas**; profundidades no subcutâneo, calibres (ampliados 1,35× para leitura) e espessuras são valores de desenho. O script confere que todo trajeto fica sob a pele e fora dos ossos. Em cada estado da mama ele mede o comprimento de cada ramo e, onde o mapa afina a camada sob a pele, empurra a linha de centro para dentro (suave ao longo do ramo) até o tubo ficar a 0,5 mm da pele (`state_courses`; `clearance` e `lengthsMm` no JSON). No app, `src/lib/breastAnatomy.ts` constrói tubos e lâminas e os reconstrói em cada estado da mama a partir da linha de centro deformada, mais esse deslocamento.

## Mamoplastia redutora: marcações e peças

```bash
npm run mammaplasty:hybrid   # decode_model.mjs → build_breast_anatomy.py → build_mammaplasty.py → build_mammaplasty_steps.py (peças: 1 a 7 min por caso; passos: 3 a 10 min por caso)
```

Gera, por caso (`CASES`: ptose I, II e III, G3, G4), `src/data/mammaplasty<-caso>.json` (linhas das marcações, pontos nomeados, medidas, desenho, o que cada técnica conserva e secciona) e `public/models/hybrid/mammaplasty<-caso>.bin` (pedículos e ressecções: posições em repouso em 16 bits e índices; o endereço leva o hash; o app baixa cada um quando uma peça do caso fica visível). Cada técnica é um padrão de pele (T invertido, Wise, vertical, anel periareolar), um pedículo e uma ressecção (`TECHNIQUES`): Pitanguy, Wise com pedículo inferior, vertical com pedículo superomedial, Lejour, Wise com pedículo superomedial, periareolar de Benelli e Thorek (enxerto livre); cada caso tem as técnicas do seu grau (`CASES[caso]["techniques"]`, `docs/plano-mamoplastia-tecnicas.md`). O ponto A fica pelo menos 20 mm acima do mamilo (`MIN_RISE`). `--case g3` gera um caso só.

| Etapa | Como |
|---|---|
| Mama a operar | Ptose grau II com hipertrofia moderada (estado `ptose-2` de `build_breast.py`), G3 ou G4, em pé |
| Desenho das mamas grandes | `design_for`: pedículo afinado por trás até a fração do resultado que tem na ptose II (nunca menos de 20 mm, nunca abaixo da camada dos seus vasos nem do plano do septo) e retalhos de pele em volta do padrão afinados até o volume final do caso (nunca menos de 12 mm, medidos na perpendicular da pele; até 10 mm a mais acima de A; um corredor de 12 mm de cada lado dos vasos do pedículo fica inteiro); onde só as cunhas já deixariam uma mama pequena demais, os retalhos sobre elas ficam mais grossos (até 60 mm); a menos de 10 % do volume pedido, nada é afinado. O volume vem das peças medidas, por bissecção |
| Carta da pele em pé | A pele do estado é desenrolada (X através da mama, s ao longo do meridiano a partir do ponto A); cada ponto guarda a pré-imagem em repouso (`pilot_mammaplasty.Standing`) |
| Marcação vertical | Os ramos ficam a pelo menos 2 cm do sulco (`LIMB_MARGIN`) e terminam 3 cm acima dele (`VERTICAL_STOP`): o sulco sobe para o esterno, então o ramo medial é menos largo nas mamas menores |
| Marcação | Ponto A = projeção do sulco no meridiano. Linhas traçadas com comprimento verdadeiro (a mais reta a partir de um ponto, com rumo e comprimento). A abertura para a aréola (fechadura do Wise, cúpula da vertical) mede 14 cm sobre a pele em pé em todas as mamas (`DOME_ARC`). O traço (`Pen`) é assentado na pele que o app mostra em pé (a da malha, com o hábito do caso), regular ao longo de 4 mm como a mão o faz, preso à sua folha de pele onde a mama encosta no tronco. Sai como linha de centro em repouso, 0,8 mm sobre a pele, e o app a leva à mama em pé. As medidas são desse traço, ponto a ponto a cada 5 mm, como a fita |
| Peças | Tecido atrás de uma região da mama vista de frente, da pele reto para trás: até a parede (face posterior do corpo adiposo), até a pele da face inferior onde a mama pende, ou até uma espessura de retalho. A mama é amostrada numa grade de 2 mm dentro da pele; cada peça é um conjunto de amostras, contado ali (o volume) e desenhado como um corpo fechado e liso (`solid.py`; uma lâmina da espessura da grade não ganha furinhos onde a cruza em diagonal, `whole_sheets`), invertido para o repouso (Newton sobre o mapa da mama); fica 0,6 mm sob a pele. O pedículo superior tem 25 mm de espessura, mas a sua ponta, onde a mama pende, chega perto da pele da face inferior, que sai com a peça: ali a lâmina deixa com essa pele 10 mm de tecido, no máximo 40% do que há (`superior_floor`); sem isso a peça tinha um furo no lugar da ponta |
| Pedículo inteiro | Além da parte sob a pele desepitelizada, uma haste em volta das artérias de origem (`PEDICLE_SOURCES`), de onde saem da parede até a parte desepitelizada: espessura total sobre a parede, sob 5 mm de gordura, de 12 mm de cada lado das artérias a 28 mm junto ao pedículo (`Planner.stalk`); o desenho das mamas grandes afina só o pedículo propriamente dito. O pedículo inferior envolve o septo horizontal com os seus vasos (12 mm à frente deles), com 8 cm de base no sulco e a pele desepitelizada da face inferior |
| Volume e peso | Volume da malha na mama em pé × 0,95 g/mL |
| Conserva × secciona | Cada vaso e nervo de `breastAnatomy.json` é seguido até o mamilo: seccionado se passa pela peça ressecada ou se cruza a linha da marcação ainda superficial, fora da base do pedículo |

As dimensões (aréola, ramos, ângulo, bases, espessuras, tecido deixado sobre a fáscia) estão no topo do script e foram aceitas na revisão; as dos casos G3 e G4 estão em `CASES` (`docs/plano-mamoplastia-g3-g4.md`). `pilot_mammaplasty.py` guarda a carta da pele em pé e o renderizador de conferência usados aqui; seu `main()` é o piloto original das fases 2 e 3.

## Mamoplastia redutora: passo a passo e resultado

```bash
python3 scripts/hybrid/build_mammaplasty_steps.py                 # 3 a 10 min por caso; último passo de `npm run mammaplasty:hybrid`
python3 scripts/hybrid/build_mammaplasty_steps.py --case g3 --technique wise   # um caso, ou uma técnica dele
python3 scripts/hybrid/build_mammaplasty_steps.py --figures DIR   # renders dos quadros e do resultado, para conferência (requer matplotlib)
```

Gera, por caso, `src/data/mammaplastySteps<-caso>.json` (os quadros de cada técnica, contorno da área operada na carta da mama, estruturas, âncoras dos rótulos, medidas da marcação e medidas antes e depois, vasos e nervos do pedículo) e `public/models/hybrid/mammaplasty-<técnica><-caso>.bin` (para cada malha, as posições nos quadros em que ela muda, em 16 bits sobre a caixa da técnica, e os índices). O endereço leva o hash do conteúdo (`?v=`), porque o service worker serve modelos do cache primeiro. Os quadros de cada técnica e quanto cada grupo de suturas fecha em cada um estão em `SCHEDULES`, no topo do script (o Lejour usa os da vertical e o Wise superomedial os do Wise; a periareolar tem a cerclagem em bolsa e o Thorek o leito e o enxerto, sem transposição). Quadros intermediários (`transposicao:1`, `transposicao:2`, o primeiro passo do fechamento com `:1`, `enxerto:1`) não são vistas: põem a transposição e o fechamento em arco sobre a base do pedículo e dos pilares, para o app, que interpola em linha reta, não cortar caminho. O polo inferior do resultado é redondo, visto de frente (`LOWER_POLE_RATIO`).

| Etapa | Como (`mammaplasty_result.py`) |
|---|---|
| Carta de trabalho | A pele da mama operada na carta em repouso, isotrópica em torno do mamilo: ((u − u<sub>m</sub>)·κ, v), κ = raio da pele no mamilo / 170 (`Rest`) |
| Malha | Delaunay conforme sobre a área toda (contorno da mama + saia de 15 mm; 25 mm em G3 e G4), com as linhas da marcação como arestas; triângulos rotulados: fica, ressecada, derme do pedículo, aréola (`SkinPatch`). Depois do fechamento, a malha é refinada onde não acompanha a superfície, em pé ou no resultado (`REFINE`, `Technique.refine_skin`): arestas cortadas ao meio e diagonais trocadas pelo critério de Delaunay medido nos dois estados (`swap_edges`). Sem isso, a última fileira de triângulos acima do sulco, que vira toda a face inferior da mama, aparecia como uma serra. A pele vem da malha em repouso, lida triângulo a triângulo (`Breast.skin`, `Standing.on_the_mesh`): o raio das cartas (`RS`) é a amostra mais alta de cada célula de 2 mm, fica 0,5 mm para fora e é áspero onde a pele se afasta da carta, junto da clavícula, o que deixava ali uma borda pontilhada |
| Fechamento | Destinos nas bordas de sutura (ramos na linha vertical, ramos horizontais no sulco, abertura da aréola em volta de A); harmônico (valor médio) perto das bordas e polar em volta do mamilo, misturados de 30 a 55 mm, os dois distribuídos sobre a pele em pé, não sobre a carta (`Closure`). Triângulos que ainda se viram são abertos juntos, com o menor movimento que basta, por um programa linear (`turned_back`): na faixa estreita de pele abaixo do padrão vertical eles faziam uma ruga ao lado da cicatriz |
| Forma do resultado | Novo estado do mapa da mama: descida que deixa o mamilo 15 mm acima do sulco, crescimento em volta do mamilo até o volume que restou (`GROWTH`: a largura ganha 0,8 do que ganha a projeção; o polo superior sobe 0,4 do que o inferior desce) e polo inferior redondo visto de frente, com a medida de Swanson: a sua largura a meia altura dividida pelo seu comprimento, do nível do mamilo ao ponto mais baixo, é 2,05 (1,9 na cicatriz vertical, `LOWER_POLE_RATIO`), as médias publicadas depois da operação; meio círculo dá 1,73 e acima de 2 a mama começa a parecer quadrada (`mammaplasty_result.result_state`, `lower_pole`). O estado da última construção é reaproveitado enquanto ainda satisfaz volume, altura do mamilo e forma; `--solve` resolve de novo |
| Pedículo | Um corpo mole (`mammaplasty_pedicle.py` sobre `soft_piece.py`): células que querem manter forma e volume, presas na base (na mama que fica ou, no inferior, na parede e no sulco), levadas pela aréola ao longo do seu arco, à frente da parede, atrás da aréola e, em cada etapa do fechamento, sob a pele daquela etapa, à espessura dos retalhos (o central da periareolar não). A célula apertada pede o volume de volta (`insist`). No superior e no superomedial, a derme que sobra entre a borda e a aréola dobra-se para dentro, num bolso de até 48 mm atrás da aréola (`Fold`): ali o pedículo se dobra sobre si mesmo e guarda de 43 a 62% do volume desenhado; os inferiores guardam 82% ou mais. Fechada a pele, cada ponto que ficou para fora volta para baixo dela (`tucked`); se isso amassa a superfície, ela é alisada ao longo da pele (`under_skin`). Derme e vasos vão com ele |
| Pilares e retalhos | São o tecido que de fato resta ao lado da ressecção, com o volume contado (`pillarsMl`; um lado com menos de 4 mL não tem pilar). São corpos moles, como o pedículo (`mammaplasty_flaps.py` sobre `soft_piece.py`): a beira suturada vai com a borda da pele e gira com ela, o tecido logo abaixo acompanha a pele que fica mais perto, a face cortada é puxada para o meio da mama e a base fica onde está presa; o resto se acomoda, guardando o volume, entre a pele, a parede, o pedículo e o plano médio da mama. Um pilar pequeno (< 120 mL) quase todo sob pele que sai pende da borda dela e gira como um bloco só. A aréola que sobe abre caminho: o tecido vai para o lado ou para trás dela (`make_room`) |
| Quadros-chave | Marcação, incisão (mesma geometria), ressecção (pele e peça saem 30 mm para a frente, 65 mm medial, 95 mm para baixo), transposição (o complexo areolopapilar vai em arco, com dois quadros intermediários, como uma placa que gira inteira (`Technique.plate`), e o pedículo o acompanha dobrando-se sobre a base) e as etapas do fechamento de cada técnica (a primeira com um quadro intermediário); cicatrizes como tubos sobre a pele final |
| Aréola por cima | Em todos os quadros, pedículo, derme, anel da aréola, vasos e nervos ficam ao menos 0,6 mm atrás do disco da aréola, empurrados ao longo da normal dele, de forma suave até 10 mm além da borda (`keep_behind`), e pilares e retalhos saem da frente com o tecido em volta (`make_room`); os triângulos longos que ainda cruzam a frente dela são achados por raios lançados da aréola e empurrados para trás ao longo do raio (`clear_front`, `Writer.settle`). Fechada a pele, o pedículo fica a 2 mm ou mais dela |
| Etapas do fechamento | Cada etapa dá a fração fechada de cada grupo (ponto em T, vertical, sulco, aréola, pontos profundos) e a da pele em geral; a diferença nas linhas é espalhada por um mapa harmônico sobre a pele que fica (`staged_skin`) |
| Pontos | Pares tirados do fechamento: fração a fração nos ramos verticais, ramo horizontal com o ponto do sulco aonde vai, B e C com o meio do sulco, abertura com a borda da aréola no mesmo ângulo, pilares onde se tocam no resultado; fios e bordas seguem as pontas em todos os quadros (`sutures`) |
| Aréola | Disco de 5,6 cm (7,5 em G3, 9,0 em G4) na pele em pé com o areolótomo de 4,2 cm; o anel externo segue a derme do pedículo, o disco interno vai à linha da carta que o resultado mostra como um círculo de 4,2 cm, medido na aréola pronta (`Technique.areola_rim`): na carta ela não é um círculo, porque a pele fecha mais num sentido que no outro |
| Vasos e nervos | Todos os ramos da camada esquemática, trecho a trecho: o que está na ressecção (ou superficial sob a pele ressecada) sai com a peça e se recolhe, cortando o ramo; o que fica segue pedículo, pilares ou o resto da mama, com a origem na parede fixa. Um ramo é seguido em pontos a até 3 mm na mama em pé; onde dois tecidos se separam ele cede como um fio, ao longo de 8 mm (`THREAD`, `threaded`), e desvia da aréola em curva (`carried`); o tubo é feito de anéis sempre redondos, só onde o trajeto pede (`mesh_tubes`), e é fechado nas pontas cortadas. Cor viva para os ramos que o pedículo conserva (regra de `build_mammaplasty.neurovascular`) (`neurovascular_tracks`); os que chegam ao mamilo e os cortados são estruturas separadas (`arteries`, `arteries-cut`, `nerves`, `nerves-cut`), para as vistas depois da ressecção mostrarem só os primeiros. Peças opacas, pedículo translúcido (62%) |
| Resultado | Mamilo 1,5 cm acima do sulco (`NIPPLE_ABOVE_FOLD`) e polo inferior redondo; o pilar vertical (da aréola ao sulco, sobre a pele) é o que essa forma dá: cresce com o volume que fica |
| Setas | Para cada quadro, de onde a onde vão a peça, o complexo areolopapilar, os pilares e as bordas de cada sutura que fecha nele (`arrows` no JSON) |
| Pitanguy | Pele dos retalhos fechada sobre a aréola (um disco preso à borda da derme), marcação do círculo no vértice do cone e abertura; durante o fechamento o complexo areolopapilar e o pedículo, a derme e os vasos sob ele ficam 9 mm abaixo (`Technique.inset`) até a exteriorização |
| Medidas | Mamilo × sulco, fúrcula–mamilo e mamilo–sulco sobre a pele do resultado, projeção, volume do monte |

O script imprime, por técnica, quantos triângulos do fechamento invertem (só lascas degeneradas no sulco), quanto o contorno se afasta da pele em pé e as medidas antes e depois.

## Mastectomia e reconstrução com retalhos (grande dorsal e TRAM)

```bash
npm run flaps:hybrid   # decode_model.mjs → build_flaps.py → check:flaps (as três sequências levam cerca de 1 min)
python3 scripts/hybrid/build_flaps.py --only tram --figures DIR   # uma sequência só; renders de todos os quadros
```

Plano e resultados: [docs/plano-retalhos-miocutaneos.md](../../docs/plano-retalhos-miocutaneos.md).

| Script | O que faz |
|---|---|
| `flap_geometry.py` | Carta do tronco (a da mama, estendida ao dorso e ao abdome, sem costura na linha média posterior do lado operado), campos de raio da pele e da parede, plano desenrolado (σ = comprimento de arco sobre a parede suavizada, τ = altura, h = altura sobre a parede), malha de Delaunay conforme no plano, blocos fechados (pele + gordura), dobra em página (`curl`), linha central de vasos e curva de pedículo com comprimento fixo |
| `build_flaps.py` | As três sequências no formato dos passos da mamoplastia: `src/data/reconstructionSteps.json` e `public/models/hybrid/reconstruction-<mastectomia\|grande-dorsal\|tram>.bin`. Cada técnica traz os contornos onde a pele do tronco se abre (`holes`: mama, dorso, abdome) e o que do tronco ela substitui (`replaces`) |
| `check_flaps.py` | Pedículo do grande dorsal nunca mais longo que o livre; pele deitada no corpo com ≤ 1% de triângulos invertidos; borda da ilha na borda do defeito (p95 ≤ 2 mm); tecido do retalho dentro da pele da mama, o reto do TRAM sob a pele posta sobre ele e o implante fora da parede; vasos e nervo na face profunda do músculo (≤ 30 mm² através dele) e o pedículo toracodorsal à vista no passo que o mostra (≥ 70%); no TRAM, a bainha do lado não operado cobrindo o reto (≤ 0,5 cm² à vista) (`npm run check:flaps`) |

Como as peças se movem:

- Mastectomia: retalhos levantados girando em volta dos limites (38°), peça rígida para fora, leito = parede + 6 mm (o coxim retromamário sai), fechamento por mapa harmônico com a cicatriz 12 mm além das pontas.
- Grande dorsal: a ilha é um fuso transverso na linha do sutiã (6,6 cm abaixo da ponta da escápula, sobre o músculo e fora da linha onde a pele do braço começa), do tamanho do defeito na pele; a transposição é uma rotação no plano que leva o centro do fuso ao centro do defeito e põe o hilo na direção da origem do pedículo; o músculo é tomado na medida da loja; erguido pela ponta distal (80°, em volta de uma linha 22 mm antes do hilo) para mostrar o pedículo na face profunda, e depois dobrado em página; túnel = giro em volta do ponto fixo da transposição, recolhido pela metade no meio do caminho e sob a pele fora da loja; o tendão fica no úmero. O fuso chega inclinado e, na inserção, gira sobre o músculo em volta do centro (o segundo arco da ilha, pontas descoladas no quadro `insercao:1`) e é levado ao defeito por um mapa afim; o músculo é moldado à loja por spline de placa fina. Perfurantes esquemáticas no terço central da ilha. O implante é o espaço que sobra no envelope da mama em repouso descontadas as coberturas.
- TRAM: ilha em lente da prega suprapúbica a 15 mm acima do umbigo, de espinha a espinha; zonas por linha média e bordas dos retos; o retalho sobe pelo túnel do lado da mama girando 180° no caminho (4 quadros intermediários; centro num caminho curvo para a linha média, que cruza o rebordo no túnel; estreitado à metade no meio), com as peles do abdome e da mama sobre ele; a gordura enche o envelope da mama e cede mais que o músculo, que fica por baixo dela com 73% do volume. O reto entre o rebordo e a ilha (mais longo que o caminho) se enrola num feixe com um terço da largura e faz a curva no plano, acompanhando o giro do retalho desde o primeiro quadro; no fim segue o mapa dele. A pele do abdome e a da mama são postas sobre a dobra (o abaulamento epigástrico). Os vasos epigástricos são tubos refeitos em cada quadro ao longo da linha central das malhas. A bainha anterior fica logo acima da aponeurose do oblíquo externo; aberta, suas folhas se afastam até as bordas do leito, onde aparecem a bainha posterior e, abaixo da linha arqueada (a um terço do caminho do umbigo ao púbis), a fáscia transversal. O oblíquo externo é cortado na linha semilunar. Fechamento do abdome coluna a coluna (o retalho superior estica até a incisão suprapúbica).

## Posições do membro superior

```bash
npm run poses:hybrid   # decode_model.mjs (desktop e celular) → build_poses.py (~30 min)
```

Gera `src/data/armPoses.json` (posições, cinemática, matrizes dos ossos por quadro-chave, pesos das camadas) e, em `public/models/hybrid/poses/`, os deltas por vértice de cada posição (int16, 3 quadros-chave) para as versões desktop e celular. O app os toca como morph targets. Plano em etapas, resultados e limitações: `docs/movimento-membro-superior.md`.

| Etapa | Como é feita |
|---|---|
| Articulações | Centro glenoumeral por ajuste de esfera à cabeça do úmero; SC e AC pelos marcos da clavícula; plano da escápula por PCA |
| Cinemática | Tórax → clavícula → escápula → úmero. A cintura escapular é uma cadeia fechada, resolvida inteira (seis ângulos juntos): contato da escápula com o gradil, comprimento dos ligamentos coracoclaviculares, coracoide longe da clavícula e rotação superior publicada; o úmero completa a elevação umerotorácica pedida |
| Pesos | Campo harmônico na superfície de cada músculo entre os ossos de origem e inserção (as partes do trapézio, do peitoral maior e do deltoide como uma folha só); vasos, nervos, linfonodos e fáscias herdam dos músculos e ossos vizinhos |
| Deformação | Quatérnios duais; fibras alongadas recolocadas na corda entre as extremidades; volume muscular; deslizamento sobre o tórax; colisão com os ossos; os músculos superficiais por cima dos profundos |
| Vasos e nervos | Cada malha vira uma sequência de secções de 3 mm e a rede inteira é resolvida junta (`pose_tubes.py`): as secções correm ao longo do trajeto quase sem custo e repartem o alongamento por todo ele. Onde o tecido se divide entre o tórax e o braço, a artéria toma o caminho curto e os nervos e veias do feixe guardam o lugar que têm em volta dela, como numa bainha. O trajeto é tirado de dentro dos músculos e ossos que não atravessa e devolvido ao lado que tem em repouso (`body_courses.py`), quatro vezes, alternando com a repartição do comprimento; o que corre lado a lado em repouso cede junto (`TOGETHER`) |
| Pele | Tronco, braço e as duas faces da axila são uma superfície só (`pose_skin.py`): o tórax segura as mamas e o abdome, o úmero segura o braço, e entre eles a pele segue os músculos e ossos de baixo, alisada como uma placa fina. A axila se abre numa cavidade; onde algo profundo ainda sairia, a pele cede sobre ele |

## Mama: carta e ptose

```bash
npm run breast:hybrid  # decode_model.mjs → build_breast.py (~10 s) → check_breast_map.mjs
```

Gera `src/data/breastModel.json` (carta dos dois lados, curvas do sulco, parâmetros dos estados e medidas clínicas), `public/models/hybrid/breast-chart.bin` (superfície-base das duas mamas, uint16, passo de 0,005 mm) e `scripts/hybrid/breast-test-vectors.json` (pontos de teste). A deformação não é gravada: o app avalia o mapa em cada vértice (`src/lib/breastMap.ts`) e `check_breast_map.mjs` confere que ele reproduz o pipeline (tolerância de 0,02 mm). Plano em fases, especificação das técnicas e limitações: `docs/plano-mamoplastia.md`.

| Etapa | Como é feita |
|---|---|
| Eixo e carta | Eixo vertical pela linha média do esterno (incisura jugular e xifoide) e pelo meio do tronco na altura do mamilo; coordenadas cilíndricas (arco, altura, raio), uma carta por lado |
| Superfície-base | Raio da pele fora da pegada do corpo adiposo e continuação harmônica (membrana) por dentro, suavizada: o tronco sem o monte mamário |
| Sulco inframamário | Maior concavidade vertical da pele junto ao limite inferior do corpo adiposo, coluna a coluna |
| Ptose | Mapa de fluxo de um campo incompressível preso à parede (camada de cisalhamento, afinamento do polo superior, acúmulo abaixo do sulco); grau III com giro polar em torno do sulco |
| Hipertrofia | Também um fluxo (campo integrado em 6 passos RK4, `GROWTH.steps`): espessura, largura em torno do meridiano, comprimento abaixo do sulco e bolsa pendente. Não dobra o tecido; o script falha se o jacobiano do mapa ficar abaixo de 0,1 em algum ponto do monte |
| Estados | Ptose I, II e III com hipertrofia leve, moderada e acentuada; G3 e G4 (hipertrofia graus III e IV de Berrocal Revueltas, com ptose III). Para cada estado, a redução esperada (`resultMl`) e o grau de Berrocal que ela dá |
| Mama de referência | O último estado (`referencia`): a mama da própria doadora, com o mesmo volume, deslizada sobre o tórax (`shift`: 26 mm para cima e 14 mm para a linha média) até o mamilo ficar no 4º espaço intercostal e o sulco na 6ª costela. Uma rampa em altura e outra em arco apagam o deslizamento longe da mama. `Chest.level` diz o nível de cada ponto na frente das costelas, à distância dele da linha média |
| Medidas | Tiradas no modelo deformado: mamilo × sulco, contorno inferior, fúrcula–mamilo e mamilo–sulco sobre a pele; a classificação de Regnault sai delas |

`--figures DIR` grava os perfis de cada estado no meridiano da mama, para revisão.

**Mamilo e aréola** (`nipple_areola.py`). Da fonte fica só a ponta de cada mamilo, que é também a origem da carta. A aréola é um círculo em volta dela, medido em linha reta e pintado na pele pelo app; o mamilo é uma malha rígida que nasce da pele sem degrau; sob a aréola há uma placa (derme e músculo liso), visível quando a pele está oculta ou cortada. `build_breast.py` grava em `breastModel.json` (`nac`), por estado, o centro, os eixos, o raio, a escala do mamilo e a altura da pele em volta, e `breastMap.ts` leva as duas malhas com eles. Nas operações, o mamilo fica de pé sobre o disco da nova aréola (`on_disc`).

**Relevo da pele** (`build_skin_detail.py`, ~10 s). Gera `skin-detail.webp`, um azulejo de 24 mm com os sulcos, os óstios e o grão da pele em tamanho real, gravados como inclinação e não como normal (assim a média se mantém em cada nível do mipmap e o relevo some com a distância sem cintilar), e `skin-veins.webp`, as veias superficiais das mamas gigantes na carta da mama. As veias crescem sobre a forma de G4, medidas ao longo da pele: rodar de novo quando o desenho ou as formas mudarem, depois de `breast:hybrid`.

O mapa é suave e limitado (`docs/plano-pele-habito-vasos.md`, fase C): transições C² (`smootherstep`) nas velocidades e nas faixas medial (55 mm) e lateral (50 mm), escaladas pela largura do sulco de cada mama (`TAPER_REFERENCE_MM`); base, curvas e espessura interpoladas por Catmull–Rom; altura da pele sobre a base suavizada acima do sulco (`SKIN_LAYER`); crescimento em profundidade apagado onde o monte tem menos de 8 mm (`GROWTH.fadeMm`); a bolsa pendente é redonda (o meridiano de cada coluna é um arco, sem quina no polo inferior); nada se move fora da janela nem mais de 120 mm abaixo da dobradiça (`GATE`). A mama contralateral tem fatores de profundidade próprios (`SIDE_DEPTH`), para os dois lados terem o mesmo volume em cada estado.

## Hábito corporal

```bash
npm run habitus:hybrid   # decode_model.mjs → build_habitus.py (~5 s) → check:habitus; depois de breast:hybrid e antes de mammaplasty:hybrid
```

Gera `src/data/habitusModel.json`, `public/models/hybrid/habitus.bin` (≈ 0,2 MB) e `scripts/hybrid/habitus-test-vectors.json`. Ptose III, G3 e G4 vêm com obesidade, que acompanha o grau: a cintura cresce 3, 10 e 18 cm sobre o modelo (`WAIST_GAIN_MM`, medida em y = −240 mm).

| Etapa | Como |
|---|---|
| Carta | Cilíndrica em volta do eixo do tronco: θ a partir da linha média anterior e altura y, grade de 3° × 5 mm |
| Por célula | Raio da pele em repouso; espessura subcutânea (pele até músculo, osso ou cartilagem; 25 mm no abdome, sem parede próxima); normal da pele suavizada (20 mm); máscara dos montes das mamas (σ = 15 mm), onde manda o mapa da mama |
| Deslocamento | Para fora, por estado: pesos por região (abdome, flancos, rolos lateral e dorsal, axila, infraclavicular), suavizados por 25 mm e escalados até o perímetro da cintura chegar ao alvo; nulo nas aberturas dos braços |
| Contato | O abdome fica pelo menos 1 mm atrás da face de trás da bolsa de cada mama: o sulco de contato da paciente obesa em pé |
| No app | `src/lib/habitusMap.ts` avalia o campo em cada vértice. A pele do tronco recebe o deslocamento inteiro; a do braço, nenhum (os braços não engrossam com o hábito). Vasos, nervos, linfonodos e fáscias recebem a fração da sua profundidade na tela subcutânea (nada na fáscia profunda) e nada fora da pele do tronco. Músculos, ossos e as estruturas do braço não se movem |

O passo a passo da mamoplastia (`build_mammaplasty_steps.py`) soma o hábito do caso às malhas que grava.

## Conferências

Todas de uma vez, em paralelo (cerca de 1 min):

```bash
npm run check                    # lint, tipos e todas as conferências do modelo
npm run check -- pele poses      # só algumas (npm run check -- --list mostra os nomes)
```

O CI roda as mesmas conferências sobre o modelo publicado em cada pull request (`.github/workflows/ci.yml`).

| Comando | O que confere |
|---|---|
| `npm run check:views` | As 268 vistas: estruturas, âncoras, poses, estados e passos existem; o que tem foco, cor ou rótulo está na tela; nada repetido; cada rótulo cai na sua estrutura a no máximo 90 mm do ponto pedido e, nas operações, o ponto está na peça dele no primeiro quadro (até 4 mm), de onde o app a acompanha; o nome de cada linha da marcação está no próprio traço, sem outra marca mais perto; o nome no rótulo aparece inteiro no computador e no celular e não se repete na vista (`src/lib/pillText.ts`); os títulos dos conjuntos e das vistas cabem num celular de 360 px (`src/lib/textWidth.ts`); em três tamanhos de celular, com os pontos em posições sorteadas, nenhum nome fica sobre outro, sob os botões ou sobre a legenda, e quase todos aparecem por extenso (`src/lib/pinLayout.ts`); a figura da biblioteca de cada vista existe; e o orçamento de triângulos e de bytes por aparelho (`scripts/app/check_views.mjs`) |
| `npm run check:courses` | Vasos e nervos do lado operado em repouso: quanto do trajeto corre a mais de 1,5 mm dentro de músculo, osso ou cartilagem que ele não atravessa nem inerva (até 12 mm por vaso ou nervo e 1 % do total; `check_courses.py`) |
| `npm run check:fasciae` | As fáscias dos dois lados, no computador e no celular: até 1% da área a mais de 0,5 mm dentro dos músculos (9% na clavipeitoral, que corre entre músculos encostados) e pelo menos 88% da face externa do músculo coberta (`check_fasciae.py`) |
| `npm run check:landmarks` | 105 medidas do corpo contra as faixas da literatura: níveis vertebrais, linha média, mama sobre o tórax, abdome e pelve, nervos e vasos contra osso e músculo, linfonodos por grupo e nível de Berg, músculos nas áreas de fixação, partes moles sobre os marcos palpáveis; pele fechada e nada através dela além dos mamilos (`check_landmarks.py`) |
| `npm run check:breast` | O mapa da mama do app (`breastMap.ts`) contra o pipeline, nos vetores de teste (≤ 0,02 mm) |
| `npm run check:nipple` | Mamilo e aréola: borda do mamilo logo abaixo da pele em repouso e nos seis estados, placa toda sob a pele, tamanhos contra a literatura, mamilo rígido sobre a nova aréola em todos os quadros das 19 mamoplastias (`check_nipple_areola.py`) |
| `npm run check:habitus` | O hábito do app contra o pipeline (`check_habitus_map.mjs`), os perímetros, a folga entre bolsa e abdome, faces que o hábito viraria e quanto ele move vasos, nervos e fáscias (`check_habitus.py`) |
| `npm run check:skin` | Vincos do mapa, pele movida fora da mama, arestas e bordas do recorte (`check_skin.py`); refinamento e normais da pele como o app os faz, no desktop e no celular (`check_skin_app.mjs`) |
| `npm run check:palpation` | Palpação e régua: caminhos conhecidos sobre plano, cilindro e esfera; marcos palpáveis achados pelo dedo; costelas em ordem (`scripts/app/check_palpation.mjs`) |
| `npm run check:quiz` | Autoavaliação: respostas iguais às das fichas, estruturas à vista, opções sem segunda resposta certa (`scripts/app/check_quiz.mjs`) |
| `npm run check:review` | O arquivo em que a revisão por especialista viaja: ida e volta sem perda, a última mudança vale, nada daqui é apagado, arquivos estranhos recusados (`scripts/app/check_review.mjs`) |
| `npm run check:history` | O modelo publicado (os dois GLBs) é a última versão registrada no histórico, e o arquivo do app é o que sai dela (`model_history.py --check`) |
| `npm run check:drawing` | Desenho na pele: a comparação contra desvios conhecidos; as linhas do corpo lisas e sobre a pele; a marcação de cada cirurgia sobre a pele, com o comprimento que o app diz (até 5% de diferença), e desenhada por cima dela mesma; a pele operada voltada para fora e sem emendas, da fúrcula à nova aréola (`scripts/app/check_drawing.mjs`) |
| `npm run check:steps` | Passos da mamoplastia: arestas longas e dobras da pele, pele lisa até a borda de cima (até 0,5% das arestas do terço superior dobradas em mais de 20°), borda parada no tronco, aréola nova sem pele por dentro e sem fresta em volta, peça ressecada, pedículo e pilares fechados e sem furo de lado a lado, peça sob a pele que sai com ela, retalhos e pedículo dentro da pele fechada, sem amassar (dobras > 60° em ≤ 8% das arestas) e sem perder volume (≥ 60% nos pilares, ≥ 40% no pedículo) em nenhum quadro, sem pontas soltas (nenhum ponto deles, ou da derme do pedículo, a mais de 14 mm do que tem em volta, além do que já havia em repouso), bordas da pele cortada sem serra (até 230° de vai e vem em 20 mm de corte), derme de 7 mm ou mais em toda a volta da aréola e fora do lugar do anel da aréola antiga, pedículo por baixo dela na ressecção (até 30 mm² à mostra, vistos de frente), medidas do resultado, polo inferior redondo visto de frente (razão de Swanson entre 1,75 e 2,2), vasos e nervos (anéis redondos em todos os quadros e no meio de cada transição, sem migalhas, os que saem com a peça dentro dela) (`check_steps.py`) |
| `npm run check:flaps` | Mastectomia e retalhos: pedículo, pele deitada no corpo, encaixe da ilha, tecido dentro da pele e da parede, vasos na face profunda do músculo e o pedículo toracodorsal à vista no seu passo, a zona IV descartada do TRAM à vista, fora da pele e do retalho (`check_flaps.py`) |
| `npm run check:poses` | As posições do braço, quadro a quadro. Ossos e músculos: escápula sobre as costelas, sem entrar nelas; músculos inteiros, na ordem das camadas e fora dos ossos (`check_pose_muscles.py`). Vasos e nervos: estiramento, nada parado além do cotovelo, nervos do braço junto da artéria (até 15 mm mais longe que em repouso), raiz dos ramos esquemáticos no vaso de origem (`check_pose_followers.py`). Pele: sem frestas, sem pregas e nada através dela (`check_pose_skin.py`) |

**Histórico do modelo** (`npm run history:hybrid`, `model_history.py`). Cada vez que os GLBs mudam: acrescente uma entrada no topo de `history/versions.json` (data, título e o que mudou, escrito à mão) e rode o comando, com `check:landmarks` e `check:courses` já rodados sobre o modelo novo. Ele guarda o relatório inteiro das duas conferências em `history/<versão>.json` e grava em `src/data/modelHistory.json` só o que mudou de uma versão para a outra, que o app mostra em Ajustes → Histórico do modelo. As versões antigas são medidas com as conferências de hoje, para que antes e depois sejam a mesma medida.

Todas falham quando um limite é excedido. As que leem o modelo precisam das malhas decodificadas (`node scripts/hybrid/decode_model.mjs`, com e sem `--mobile`; `npm run check` decodifica sozinho). As de marcos, pele, poses e hábito gravam `assets/build/checks/*.json` e, com `--report`, só relatam.

`pilot_mammaplasty.py` é o piloto das fases 2 e 3 do plano (marcação de Wise e volumes de pedículo e de ressecção sobre a mama ptótica). Não gera dados para o app: imprime medidas e volumes, grava `assets/build/mammaplasty-pilot.json` e, com `--figures DIR`, as figuras.

## Limitações conhecidas

- A musculatura e o esqueleto são de um homem (BodyParts3D), deformados para o corpo de uma mulher de outra fonte (Visible Human Female). As medidas ficam nas faixas da literatura, mas o encaixe não foi validado por anatomista.
- O lado contralateral é o espelho do operado: não traz as variações que um corpo real teria.
- A axila é modelada (a pele escaneada não a tem), e a pele em volta dela estica mais que a de verdade quando o braço sobe.
- As camadas anterior e média da fáscia toracolombar são superfícies de baixa resolução (160 e 176 triângulos), mantidas como estão na fonte.
- A aorta, a veia ázigos e a hemiázigos não existem nas fontes usadas: os vasos intercostais posteriores começam soltos à frente da coluna.
- A ptose é um modelo geométrico (fluxo com volume preservado), não uma simulação física, e parte de uma única mama, de cadáver em decúbito.
- O hábito obeso é um campo geométrico sobre o tronco do modelo: espessa a tela subcutânea por região, mas não muda músculos nem ossos, e os braços não engrossam.
- Os linfonodos axilares são desenhados (`body_local.lymph_nodes`): cada grupo segue o seu vaso e fica no seu nível de Berg, mas o número, o tamanho e o lugar de cada um variam muito entre pessoas.
- Nas posições do braço, vasos e nervos deslizam e repartem o alongamento, mas o trajeto é geométrico: não foi conferido com imagem de um braço levantado. Onde sobra pouco espaço entre as camadas (mão na nuca), trechos curtos ainda passam alguns milímetros do lado errado de um músculo.
- Os retalhos se movem por mapas suaves, não por simulação de tecidos: a dobra do reto no TRAM estica parte dos triângulos do músculo. No TRAM, as zonas I a III (mais de 3 vezes a mama nesta paciente) são comprimidas no envelope da mama em vez de aparadas.
