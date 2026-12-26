# Movimento do membro superior: posições cirúrgicas com músculos deformados

## Objetivo

Levar o braço a posições predefinidas que facilitam o estudo da axila e da musculatura do ombro. Os músculos, vasos e nervos devem ser **deformados** de acordo com o movimento, e não apenas girados ou afastados como nas manipulações rígidas da aba Dissecar.

Posições implementadas (`src/data/armPoses.json`):

| Posição | Uso cirúrgico | Cinemática (alvo) |
|---|---|---|
| Anatômica | braço pendente, como no modelo original | — |
| Abdução 90° (braçadeira) | dissecção axilar, linfonodo sentinela, mastectomia | elevação umerotorácica 90° no plano coronal, rotação externa 30° |
| Flexão 90° (decúbito lateral) | retalho do grande dorsal, retalhos toracolaterais | elevação 90° no plano sagital |
| Mão na nuca | acesso axilar amplo, parede torácica lateral | elevação 130° (plano 10°), rotação externa 60° |

## Plano em etapas e situação

| # | Etapa | Como | Situação |
|---|---|---|---|
| 1 | Articulações a partir dos ossos do próprio modelo | Centro glenoumeral por ajuste de esfera à cabeça do úmero (raio 21,1 mm); esternoclavicular e acromioclavicular pelos marcos da clavícula; plano da escápula por PCA; eixo do úmero da cabeça aos epicôndilos | feito |
| 2 | Cinemática da cintura escapular | A cintura é uma cadeia fechada e é resolvida inteira, de uma vez: três ângulos da clavícula na esternoclavicular (elevação, retração e rotação sobre o próprio eixo) e três da escápula na acromioclavicular (inclinação posterior, rotação interna e superior). Valem juntos: a margem medial desliza sobre o gradil, a escápula não entra nas costelas, os ligamentos coracoclaviculares mantêm o comprimento, o coracoide não encosta na clavícula e a rotação superior é a publicada para aquela elevação. O úmero completa o movimento na glenoide até a elevação umerotorácica pedida | feito |
| 3 | Contato escapulotorácico | Entra na conta da etapa 2: a raiz da espinha e o ângulo inferior mantêm a folga de repouso até as costelas, e o resto da lâmina fica fora delas. Antes a inclinação posterior era ajustada depois, sozinha, e a escápula atravessava as costelas | feito |
| 4 | Pesos anatômicos de deformação | Por músculo: campo harmônico na própria superfície entre o(s) osso(s) de origem e o de inserção. O músculo só fica preso onde se fixa; o ventre que apenas encosta num osso desliza sobre ele. As partes do trapézio, do peitoral maior e do deltoide são pesadas como uma folha só. Vasos, nervos, linfonodos e fáscias herdam os pesos dos músculos e ossos vizinhos, suavizados ao longo da malha. Do braço para baixo, as estruturas do membro acompanham o úmero; os vasos das costelas ficam com o tórax, assim como a mama. Um campo volumétrico euclidiano foi descartado: "vaza" pelo ar entre o braço e o tronco | feito |
| 5 | Deformação | Skinning por quatérnios duais (sem o colapso do ombro do skinning linear) | feito |
| 6 | Músculos esticados em linha reta | O skinning gira o meio de um músculo em torno da articulação e cria alças. Correção por "corda": cada vértice é recolocado entre as extremidades da sua fibra, mantendo o afastamento de repouso girado. Peitoral maior, grande dorsal, redondo maior, trapézio, peitoral menor e coracobraquial | feito |
| 7 | Volume muscular | Ventre que encurta engrossa e o que alonga afina (secção ∝ 1/√estiramento, perfil sen(πu) entre origem e inserção) | feito |
| 8 | Colisões e camadas | O que fica junto do gradil mantém a maior parte da folga; o que cai dentro de um osso é empurrado para fora; e os músculos superficiais continuam por cima dos profundos. Cada correção se espalha pelo músculo, em vez de ser feita vértice a vértice | feito |
| 9 | Vasos e nervos que deslizam | `scripts/hybrid/pose_tubes.py`. Cada malha vira uma sequência de secções de 3 mm, e a rede inteira de vasos (ou de nervos) é resolvida junto: as secções correm ao longo do trajeto quase sem custo e repartem o alongamento por todo o percurso, em vez de esticar só na axila. Entre o tórax e o braço, onde o tecido em volta se separa, as artérias axilar e braquial tomam o caminho curto; os nervos e as veias do feixe mantêm o lugar que têm em volta delas, como numa bainha, e os ramos cedem com o seu tronco. Onde o trajeto encurta, o vaso encurta por igual e não se dobra sobre si. Os ramos seguem presos ao tronco, e onde dois vasos ou dois nervos se encontram as pontas giram juntas e dividem o que uma correção pede a um deles: as junções do plexo não abrem. A torção do braço se reparte por 60 mm para cada lado e cada secção mantém o seu calibre | feito |
| 10 | Vasos e nervos do lado certo | `scripts/hybrid/body_courses.py`. Cada secção guarda o lado em que está, em repouso, de cada músculo e osso (à frente, atrás, fora), e é devolvida a ele se a posição a levar para o outro. O alongamento é então repartido de novo: as etapas 9 e 10 se alternam quatro vezes por quadro. Ver [plano de revisão](plano-revisao-modelos.md), seção 11.3 | feito |
| 11 | Pele | `scripts/hybrid/pose_skin.py`. Tronco, braço e axila são uma superfície só: o braço vai com o úmero, a mama e o abdome ficam com o tórax, e o ombro, a axila e o dorso acompanham os músculos já deformados. A pele é assentada sobre eles e desliza até esticar por igual | feito |
| 12 | Pacote para o app | Deltas por vértice (int16, passo de 0,04 mm) em 3 quadros-chave por posição, só para os vértices que se movem; versões para computador e celular. Carregados sob demanda | feito |
| 13 | Execução no app | Morph targets do three.js com normais deformadas; animação de ~1 s; marcos ósseos e áreas de fixação acompanham os ossos; fibras e hilos acompanham os músculos já deformados; os ramos esquemáticos da mama que saem de vasos posados seguem o vaso de origem junto à raiz; rótulos, zonas, régua, desenhos na pele e a câmera acompanham o tecido deformado; corte e seleção funcionam na posição | feito |
| 14 | Interface | Botão **Braço** (celular e computador); vistas com posição nos packs: Axila → Dissecção axilar → *Braço a 90°*; Axila → Marcos → *Mão atrás da cabeça*; Retalhos → Grande dorsal → *Decúbito lateral* | feito |
| 15 | Validação anatômica | Automática: `npm run check:poses` (abaixo). Falta a revisão por especialista das relações na posição (plexo, pedículo toracodorsal, pregas axilares), com a ferramenta Revisão do visualizador | pendente |

Pipeline: `scripts/hybrid/build_poses.py` (`npm run poses:hybrid`). Execução no app: `src/lib/armPoses.ts`, `HybridModel.tsx` (morph targets) e `AnatomyViewer.tsx` (animação e camadas).

## Resultado medido no modelo

- **Elevação umerotorácica atingida:** 90,0°, 90,0° e 130,0°.
- **Cintura escapular**, em graus a partir do repouso, e comprimento dos ligamentos coracoclaviculares:

  | Posição | Clavícula: elevação, retração, rotação posterior | Escápula: rotação superior, inclinação posterior, rotação externa | Conoide e trapezoide |
  |---|---|---|---|
  | Abdução a 90° | 9, 19, 15 | 18, 6, 11 | 14,6 e 10,9 mm |
  | Flexão a 90° | 9, 16, 15 | 16, 5, 10 | 14,7 e 11,2 mm |
  | Mão na nuca | 12, 28, 22 | 25, 10, 16 | 12,1 e 9,4 mm |

  A retração da clavícula na mão na nuca (28°) passa da média publicada (15 a 16°): neste gradil, é o que o contato da escápula e o comprimento dos ligamentos pedem juntos.
- **Comprimento dos músculos** (distância entre as extremidades), mostrado no painel Braço:
  - na abdução a 90° alongam-se o peitoral maior (partes esternocostal e abdominal, 31% e 35%), o redondo maior (28%), o grande dorsal (24%) e o peitoral menor (23%), e encurtam-se o trapézio (parte descendente, 29%), o supraespinal (18%) e o deltoide acromial (14%);
  - na flexão encurtam-se as partes claviculares do peitoral maior (39%) e do deltoide (37%), o coracobraquial (33%) e a cabeça curta do bíceps (27%), e alongam-se o redondo maior (30%), o grande dorsal (20%), a cabeça longa do tríceps (15%) e o deltoide espinal (14%);
  - a cabeça longa do bíceps fica fora dessa medida: o tendão desliza no sulco intertubercular e a inserção (tuberosidade do rádio) não está no modelo.
- **Vasos e nervos** (141 estruturas, 56 delas se movem; limites do plano: p99 até ×1,6 e máximo até ×4,0):

  | Posição | p99, pior caso | Máximo | Estruturas com p99 acima de ×1,15 |
  |---|---|---|---|
  | Abdução a 90° | ×1,51 | ×2,54 | 8 |
  | Flexão a 90° | ×1,71 | ×2,14 | 9 |
  | Mão na nuca | ×1,57 | ×2,35 | 11 |

  Antes de deslizarem, o pior p99 era ×3,6 e o máximo, ×6,4. A mediana do p99 é ×1,00. Os que mais alongam são trechos curtos presos nas duas pontas: os fascículos do plexo, a artéria subclávia junto dos seus ramos e o nervo torácico longo. A raiz dos ramos esquemáticos fica a no máximo 2,4 mm do vaso de origem.
- **Feixe com a artéria.** Os nervos do braço e os fascículos que, em repouso, correm a até 3 cm da artéria axilar ou da braquial se afastam dela no máximo 10 mm nas duas posições a 90° e 9 mm na mão na nuca. Antes de seguirem a artéria, pendiam em alças: o nervo ulnar chegava a 24 e 36 mm.
- **Junções.** Onde dois vasos, ou dois nervos, se encontram em repouso (266 encontros), as superfícies se afastam no máximo 0,8 mm na abdução a 90°, 0,7 mm na flexão e 1,1 mm na mão na nuca. Antes de as pontas se moverem juntas, abriam até 5,7 mm. O que se liga a um vaso ou nervo que não se move (torácica interna, raízes do plexo na coluna) fica preso ali.
- **Lado dos vasos e nervos.** Trajeto que fica mais de 1,5 mm do lado errado de algum músculo ou osso, na posição final: sem a etapa 10, de 0,9 a 1,6 m; com ela, 0,2 m na abdução a 90°, 0,1 m na flexão e 0,3 m na mão na nuca, onde sobra menos espaço entre as camadas. São sobretudo o nervo torácico longo, os vasos supraescapulares, a artéria subclávia junto dos seus ramos e a veia cefálica.
- **Pele:** estiramento p99 de ×1,6 a ×2,1 no tronco e de ×2,1 a ×3,0 na axila; no máximo 2,1% da pele que se move faz prega (flexão, na versão do celular). Nenhuma fresta entre tronco, braço e axila.

`npm run check:poses` confere músculos (inteiros, em ordem, fora dos ossos), vasos e nervos (esticamento, ramos presos ao tronco, junções fechadas em até 1,5 mm, distância dos nervos do braço à artéria) e pele (emendas, pregas, nada por fora dela).

## Limitações

- **Não é simulação física.** Não há contração ativa. A deformação é geométrica (pesos anatômicos e correções) e serve para a topografia, não para biomecânica.
- **Mama.** Permanece na posição anatômica; o deslocamento da mama com a abdução não é modelado.
- **Escápula na flexão.** A escápula do modelo pouco avança sobre o gradil na flexão: o ângulo inferior vai 8 mm para lateral, 5 mm para cima e 4 mm para a frente. A protração vista na clínica é maior.
- **Vasos e nervos.** O trajeto é plausível, mas não foi validado contra imagem em posição cirúrgica. Na mão na nuca, o nervo supraclavicular faz uma pequena volta sobre a clavícula, e a veia cefálica entra na axilar em curva fechada.
- **Mão na nuca** é a posição de maior amplitude: a deformação é mais aproximada.
- **Tamanho.** Cada posição baixa 1,1 MB no celular e 3,5 MB no computador, uma única vez (fica em cache).
- **Tempo.** Refazer as três posições leva cerca de meia hora em quatro núcleos.

## Referências

- Inman VT, Saunders JB, Abbott LC. Observations on the function of the shoulder joint. *J Bone Joint Surg* 1944;26:1–30 (ritmo escapuloumeral).
- McClure PW et al. Direct 3-dimensional measurement of scapular kinematics during dynamic movements in vivo. *J Shoulder Elbow Surg* 2001;10:269–277.
- Ludewig PM et al. Motion of the shoulder complex during multiplanar humeral elevation. *J Bone Joint Surg Am* 2009;91:378–389.
- Rotação posterior da clavícula (média de 31°) e inclinação posterior da escápula na acromioclavicular (19°) na elevação completa: Ludewig et al., 2009, https://pmc.ncbi.nlm.nih.gov/articles/PMC2657311 (só o resumo foi lido).
- Retração (cerca de 15°) e elevação (menos de 10°) da clavícula: https://pmc.ncbi.nlm.nih.gov/articles/PMC3327809 e https://pmc.ncbi.nlm.nih.gov/articles/PMC3010321 (só os resumos).
- Ligamentos coracoclaviculares no movimento: https://www.pubmed.gov/22632573/ e https://pmc.ncbi.nlm.nih.gov/articles/PMC9520165 (só os resumos).
- Plano de deslizamento escapulotorácico em modelos de ombro: https://pmc.ncbi.nlm.nih.gov/articles/PMC4712143 e https://pmc.ncbi.nlm.nih.gov/articles/PMC11788122/ (só os resumos).
- Kavan L et al. Geometric skinning with approximate dual quaternion blending. *ACM Trans Graph* 2008;27(4):105.
- Choi HF, Blemker SS. Skeletal muscle fascicle arrangements can be reconstructed using a Laplacian vector field simulation. *PLoS One* 2013;8:e77576 (campo harmônico de fibras).
