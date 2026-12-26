# Revisão dos modelos: pele, anatomia e marcos

**Situação:** as seções 1 a 10 são o diagnóstico e o plano de dezembro de 2026, feitos sobre o `main` depois do [PR 17](https://github.com/rodrigohaeitmann-sudo/anatomia/pull/17). As medidas delas são as do modelo antigo. O que já foi aplicado, com o antes e o depois, está na [seção 11](#11-o-que-já-foi-aplicado).

**Para refazer as medidas** (o script `review_model.py`, da revisão, virou a conferência de marcos):

```bash
node scripts/hybrid/decode_model.mjs
```

```bash
npm run check:landmarks
```

A tabela sai na tela e em `assets/build/checks/landmarks.json`.

## Resumo

- **As conferências automáticas passam.** As cinco suítes do repositório (mama, pele, hábito, poses e retalhos) passam. Elas medem o que foram feitas para medir: mapas, emendas e estiramentos. Não medem se o corpo inteiro está coerente.
- **O problema principal é a pele.**
  - É uma casca só do tronco, com quatro aberturas: pescoço, os dois ombros e o quadril.
  - Pelas aberturas aparecem a borda cortada e o interior oco.
  - O braço não tem pele.
  - A pele também não tem coordenadas de textura. O aspecto vem só de um shader procedural, e de perto ela parece plástica.
- **A pele é feminina e o corpo por baixo é masculino.**
  - Pele e mamas vêm do Visible Human feminino (HRA). Esqueleto, músculos, vasos e nervos vêm do BodyParts3D, que é masculino.
  - O registro entre as duas fontes é rígido, com erro médio de 7 mm.
  - No dorso isso aparece direto: a espinha ilíaca posterossuperior atravessa a pele em até 23 mm, e o grande dorsal em até 6 mm na região lombar. O ângulo inferior da escápula fica 47 mm abaixo da pele; o esperado é até cerca de 20 mm.
- **Os marcos ósseos estão no lugar.** Os níveis vertebrais conferem com a referência dentro de 2 cm: incisura jugular, ângulo esternal, escápula, crista ilíaca, margem costal, umbigo.
- **Os desvios estão nas relações locais:**
  - a mama fica cerca de uma costela abaixo do padrão;
  - a torácica interna corre rente ao esterno;
  - o nervo axilar fica longe do colo cirúrgico;
  - o peitoral maior não chega à origem no esterno;
  - esterno e coluna se desviam até 14 mm para o lado.
- **Proposta em cinco fases.**
  1. Pele: fechar braços, pescoço e quadril, dar textura e um material próprio.
  2. Base anatômica coerente com o corpo feminino.
  3. Validação contínua dos marcos.
  4. Interatividade de nível profissional.
  5. Governança do conteúdo.

## 1. O que foi revisado e como

| Modelo | Conteúdo | Fonte |
|---|---|---|
| Tronco híbrido (`public/models/hybrid/torso-female-hybrid.glb`) | 223 malhas, 52 estruturas, 2,0 milhões de triângulos; 8,7 MB (celular: 3,3 MB) | BodyParts3D 4.3 (191 malhas), BodyParts3D 3.0 (grande dorsal), Z-Anatomy (14), HRA (17) |
| Anatomia esquemática da mama | 10 estruturas traçadas por regras da literatura (perfurantes, septo de Würinger, ramos cutâneos) | pipeline próprio |
| Estados da mama | sem ptose, ptose I–III, G3 e G4, com o hábito corporal que acompanha os graus maiores | mapa sobre a mama HRA |
| Passo a passo | 19 sequências de mamoplastia e 3 de reconstrução (mastectomia, grande dorsal, TRAM) | pipeline próprio |
| Poses do braço | abdução de 90° e de 130°, flexão de 90° | pipeline próprio |
| Aba Estudo | 71 marcos, 55 áreas de origem e inserção | Z-Anatomy e cálculo próprio |

**Métodos:**

1. **Suítes do repositório.** As cinco suítes de conferência (seção 3).
2. **Medições novas** (`review_model.py`, hoje `scripts/hybrid/check_landmarks.py`):
   - os marcos contra a anatomia de superfície;
   - as relações de nervos e vasos com o osso;
   - as fixações musculares;
   - as partes moles sobre os marcos palpáveis;
   - a topologia da pele;
   - as estruturas que atravessam a pele.
3. **Capturas no app (desktop).** A câmera gira em volta do tronco com a pele opaca, e as vistas de camadas são feitas com a pele translúcida.
4. **Leitura do código** de material, luz e rótulos.
5. **Comparação** com as bases de origem e com a literatura (seção 2 e referências).

## 2. Bases de referência

| Base | O que oferece | Uso aqui |
|---|---|---|
| [BodyParts3D](https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/README_e.html) (DBCLS) | Corpo inteiro masculino em malhas, cada uma com o identificador da FMA. O manifesto registra CC BY-SA 2.1 JP; o arquivo oficial hoje lista CC BY 4.0 | Esqueleto, músculos, vasos e nervos |
| [Z-Anatomy](https://github.com/Z-Anatomy/Models-of-human-anatomy) | Atlas em Blender derivado do BodyParts3D, com nomes da Terminologia Anatômica; CC BY-SA 4.0 | Fáscias, linfonodos, áreas de origem e inserção, marcos |
| [Human Reference Atlas](https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html) (CCF 3D Reference Object Library) | Órgãos de referência feitos a partir do Visible Human masculino e feminino (NLM); CC BY 4.0 | Pele e mamas (VH Female v1.3) |
| Foundational Model of Anatomy e Terminologia Anatômica 2 (FIPAT) | Ontologia e terminologia oficiais | Nomes e hierarquia das estruturas |
| Anatomia de superfície e estudos de imagem e de cadáver | Níveis vertebrais, posição da mama, distâncias de vasos | Valores de referência (seção 6) |

## 3. Conferências automáticas do repositório

| Suíte | O que mede | Resultado |
|---|---|---|
| `check:breast` | Mapa da mama no app comparado ao pipeline | ok, erro máximo de 0,0009 mm |
| `check:skin` | Vincos do mapa, pele movida fora da mama, bordas do recorte, refinamento e normais no app | ok. Vinco pior 5,9° (limite 8°); dente das bordas p95 0,12–0,18 mm; aresta máxima 5,1 mm (desktop) e 7,0 mm (celular); normais p95 1,1–2,1°, máximo 13–32° nas dobras |
| `check:habitus` | Hábito no app comparado ao pipeline; vasos e nervos sob a pele | ok, erro máximo de 0,0003 mm |
| `check:poses` | Vasos e nervos nas posições do braço | ok pelos limites atuais. O pior estiramento chega a ×6,4 (nervo toracodorsal em abdução de 130°) e o p99 a ×2,6 |
| `check:flaps` | Mastectomia e retalhos | ok |

As suítes garantem que cada peça faz o que foi desenhada para fazer. O que segue é o que elas não cobrem.

## 4. Pele: achados

| # | Achado | Evidência | Impacto | Gravidade |
|---|---|---|---|---|
| P1 | **Casca só do tronco, com quatro aberturas** | Malha única de 54.899 vértices e 55 cm de altura. Aberturas planas: pescoço (42 cm de perímetro), ombros (58 e 59 cm) e quadril (97 cm). Nas capturas de lado, de cima e de baixo aparecem o interior oco e a borda. A pele de origem tem o corpo inteiro, mas os braços estão abduzidos; por isso o pipeline cortou só o tronco | O braço não tem pele: úmero, deltoide, bíceps, tríceps, vasos e nervos ficam expostos. Os epicôndilos e o tubérculo maior, palpáveis, ficam sem pele por cima. Visualmente o modelo parece um manequim cortado | Alta |
| P2 | **Sem coordenadas de textura nem mapas** | As 223 malhas do GLB têm só posição e normal; 15 materiais de cor lisa, um por tecido | Não há como aplicar textura de pele, poros, aréola pintada nem mapa de normal | Alta |
| P3 | **Aspecto plástico de perto** | O shader (`src/lib/skinShader.ts`) faz luz que contorna o terminador com tom avermelhado, manchas suaves, microrrelevo por ruído e borda escura nos cortes. Não há espalhamento real sob a pele, nem variação de tom por região, nem dobras finas | A pele parece emborrachada no zoom | Média |
| P4 | **Partes moles erradas no dorso e na pelve** | Pele feminina sobre esqueleto masculino com registro rígido (rms 7,1 mm; o do Z-Anatomy é 2,0 mm). Espinha ilíaca posterossuperior 15 mm fora da pele; ângulo inferior da escápula 47 mm e borda medial 45 mm abaixo da pele; espinha ilíaca anterossuperior 43 mm | Os marcos palpáveis do dorso e da pelve não correspondem ao que se sente na paciente | Alta |
| P5 | **Estruturas que atravessam a pele** | Longe das aberturas: osso do quadril até 23 mm, na espinha ilíaca posterossuperior; grande dorsal até 6 mm na região lombar (2.582 vértices). O resto que fica fora está além das aberturas: braço, base do pescoço (trapézio, elevador da escápula, plexo braquial), abaixo do quadril (oblíquo externo) | Aparecem pela pele opaca nas vistas do dorso | Média |
| P6 | **Emendas de tom** | A pele dos passos tem cor própria: no resultado do dorso o retalho aparece mais escuro que o tronco. Na vista `ptose-mamaria/frente`, uma fileira vertical de pontos escuros corre no vale entre as mamas. Pode ser a emenda dos mapas das duas mamas ou triângulos que viram de lado na dobra; a origem está a confirmar | Emendas visíveis nas vistas de resultado | Média |
| P7 | **Luz presa à cena** | Luz principal fixa na frente, em cima, à direita; o preenchimento azulado vem de trás (`AnatomyViewer.tsx`, linhas 849–853). Ao girar para as costas, o dorso fica escuro e acastanhado | O dorso fica difícil de ler (grande dorsal, escápula) | Média |
| P8 | **Rótulos através do corpo** | O rótulo só some fora do enquadramento (`PinOverlay.tsx`, linha 21). Não há teste de oclusão: de costas, os rótulos das mamas aparecem sobre o dorso | Confunde a leitura das vistas giradas | Média |
| P9 | **Transparência ordenada por objeto** | A pele translúcida (opacidade 0,28) não grava profundidade, e a ordem de desenho é por malha (padrão do three.js). Não apareceu erro nas capturas desta revisão, mas camadas translúcidas sobrepostas podem trocar de ordem conforme o ângulo | Risco nas vistas de camadas | Baixa |
| P10 | **Qualidade da malha** | Sem vértices duplicados nem arestas não manifold; orientação consistente; 101 triângulos finos (ângulo < 5°); aresta mediana 3,6 mm. O mamilo se projeta até 5 mm, como esperado | Boa | — |

## 5. Anatomia: achados

| # | Achado | Evidência | Gravidade |
|---|---|---|---|
| A1 | **Fontes de sexos diferentes** | Pele e mamas são femininas (Visible Human, 59 anos). Esqueleto, músculos, vasos e nervos são masculinos. Os músculos da parede abdominal ficavam cerca de 10 cm atrás da pele e só foram trazidos à frente nos passos do TRAM (`docs/plano-retalhos-miocutaneos.md`) | Alta |
| A2 | **Conteúdo assimétrico e incompleto** | Só o lado operado tem anatomia profunda completa; do outro lado ficam a mama, os peitorais, a escápula e as costelas. Faltam o úmero contralateral, L3–L5, o sacro, o osso do quadril contralateral, a coluna cervical, o pescoço e o antebraço. A parede abdominal do modelo livre só tem o oblíquo externo; reto, oblíquo interno, transverso e bainha aparecem só nos passos do TRAM | Alta |
| A3 | **Linha mediana desalinhada** | Esterno e processos espinhosos (T3, T7, T12) se desviam até 14 mm no sentido lateral; o esperado é o mesmo plano sagital, ±5 mm | Média |
| A4 | **Mama baixa e lateral em relação ao tórax** | Sulco sobre a 7ª costela (referência: 6ª). Topo da mama 3,9 cm acima da 4ª costela, perto da 3ª (referência: 2ª). Mamilo no 5º espaço, a 11,0 cm da linha do esterno e 4 cm lateral ao ponto médio da clavícula. As costelas 4–6 chegam só a 11,1–12,7 cm da linha do esterno, então o mamilo fica quase na borda lateral da caixa torácica. Fúrcula–mamilo de 22,1 cm em linha reta e 22,6 cm sobre a pele (ideal 19–21,5 cm). É a mama real da doadora sobre um tórax masculino | Média |
| A5 | **Torácica interna rente ao esterno** | 0,3 cm da borda (mediana do 2º ao 4º espaço). Referência: 1,0 cm no 1º espaço e 1,9 cm no 6º, em cadáveres; 1,2 cm no 3º, em necropsias | Média (pedículos e perfurantes mediais) |
| A6 | **Fixações musculares** | 51 de 55 áreas de origem ou inserção ficam a até 10 mm do músculo (mediana de 3 mm). As que não ficam: peitoral maior na origem esternal (19 e 31 mm), oblíquo externo na crista ilíaca (28 mm) e infraespinal na origem (16 mm) | Média |
| A7 | **Nervo axilar afastado do colo cirúrgico** | 19 mm do marco, quando deveria contorná-lo. O radial está no sulco (8 mm) e o ulnar atrás do epicôndilo medial (11 mm) | Baixa |
| A8 | **Nervos que faltam** | Os intercostais do 3º ao 11º e seus ramos cutâneos existem só como esquemas da mama. Não há nervo supraescapular | Média (inervação da mama e do complexo areolopapilar) |
| A9 | **Nervos esticados nas poses** | p99 de ×1,3 a ×2,6 nas poses do braço; nervos reais deslizam em vez de esticar | Média |

## 6. Marcos anatômicos: validação

As medidas são feitas no lado operado. "Acima" e "abaixo" valem com o tronco em pé. Os níveis abaixo de L2 são extrapolados, porque o modelo não tem L3–L5.

| Marco | Medido | Referência | Situação |
|---|---|---|---|
| Incisura jugular | corpo de T3, 9 mm abaixo do disco T2–T3 | disco T2–T3 (TC de 1.035 pacientes: T2 ou T3) | ok |
| Ângulo esternal | 1 mm abaixo do disco T4–T5 | disco T4–T5 | ok |
| Junção xifoesternal | corpo de T8, 18 mm acima do centro de T9 | T9 | ok, no limite |
| Ângulo inferior da escápula | ponta do processo espinhoso de T7 (+1 mm) | T7, braço ao lado do corpo | ok |
| Ângulo superior da escápula | 7 mm acima da ponta de T2 | T2 | ok |
| Espinha da escápula (marco do app) | 14 mm acima da ponta de T3 | raiz da espinha em T3 | ok |
| Ponto mais alto da crista ilíaca | 7 mm acima da ponta de L4 (extrapolada) | L4 (plano supracristal) | ok |
| Margem costal (ponto mais baixo) | corpo de L2, 21 mm acima do centro de L3 | L3 (plano subcostal) | ok, no limite |
| Umbigo | 7 mm abaixo do disco L3–L4; 8 cm acima das espinhas ilíacas anterossuperiores; 0,2 cm da linha do esterno | disco L3–L4, na linha mediana | ok |
| Mamilo | 5º espaço intercostal; 11,0 cm da linha do esterno | 4ª costela ou 4º espaço na linha hemiclavicular (4º–5º na mulher); 9–11 cm | ok, no limite |
| Mamilo e sulco | mamilo 5,2 cm acima do sulco | mamilo acima do sulco, sem ptose | ok |
| Sulco inframamário | sobre a 7ª costela | 6ª costela | atenção |
| Topo da mama | 3,9 cm acima da 4ª costela (a 2ª e a 3ª não chegam a essa linha) | 2ª costela | atenção |
| Fúrcula–mamilo | 22,1 cm em linha reta; 22,6 cm sobre a pele | ideal 19–21,5 cm | atenção |
| Hilo do grande dorsal | 10,4 cm abaixo da artéria axilar | cerca de 10 cm | ok |
| Artéria toracodorsal | 2,6 mm do hilo | entra no hilo | ok |
| Artéria supraescapular | 6,5 mm da incisura da escápula | sobre o ligamento transverso | ok |
| Nervo torácico longo | 3,2 cm da linha axilar média | sobre o serrátil, perto da linha | ok |
| Partes moles sobre marcos palpáveis | ângulo esternal 5 mm; acrômio 15 mm; incisura jugular 15 mm; T7 18 mm; clavícula 21 mm; espinha da escápula 33 mm; borda medial 45 mm; ângulo inferior 47 mm; espinha ilíaca anterossuperior 43 mm; posterossuperior 15 mm fora da pele | marcos subcutâneos 3–20 mm; crista e espinhas ilíacas 10–40 mm | atenção |
| Marcos palpáveis do braço | epicôndilos e tubérculo maior sem pele por cima | todo marco palpável sob a pele | fora |

## 7. Interatividade: o que existe e o que falta

**Já existe:**
- **Navegação guiada:** packs com marcadores numerados, texto e relações; modo livre.
- **Ferramentas do modelo:**
  - camadas;
  - corte com face preenchida e vista 2D do corte, em que se toca para identificar;
  - forma da mama, com medidas sobre a pele (fúrcula–mamilo, mamilo–sulco, volume);
  - braço;
  - dissecção: profundidade, janelas de pele, estruturas rebatidas e espaços cirúrgicos;
  - anotações.
- **Aba Estudo:** marcos (com os palpáveis destacados), fibras, zonas de perfurantes, régua em linha reta e autoavaliação "encontre o marco", com erro em mm e histórico salvo no aparelho.
- **Outros:** revisão do especialista, foco cirúrgico, isolar, modo aula, versão de celular e o identificador da FMA na ficha.

**Falta para um nível profissional:**
- **Pele sobre o osso:** tocar a pele e ver o marco ósseo embaixo, com a profundidade e o nível vertebral.
- **Medida livre sobre a pele:** a régua mede em linha reta; falta a distância ao longo da pele entre quaisquer dois pontos.
- **Marcação pelo usuário:** desenhar a marcação cirúrgica (padrão de Wise, elipse do TRAM, fuso do grande dorsal) e comparar com a de referência.
- **Controle dos passos:** a animação entre passos roda inteira; falta arrastar, pausar no meio com a câmera livre e voltar.
- **Comparação:** antes e depois, ou duas técnicas lado a lado.
- **Rótulos e luz:** rótulos que respeitam a oclusão (P8) e luz que acompanha a câmera (P7).
- **Avaliação além dos marcos:** identificar estruturas, ordenar passos, relações.
- **Terminologia:** nomes da Terminologia Anatômica 2 (latim, português, inglês).
- **Realidade aumentada** no celular.

## 8. Plano de melhoria

Esforço: P (dias), M (1–2 semanas), G (3 semanas ou mais). Cada fase termina com a conferência de marcos e capturas de antes e depois.

### Fase 1 — Pele profissional (prioridade)

| Tarefa | Solução | Aceite | Esforço |
|---|---|---|---|
| 1.1 Fechar braço, pescoço e quadril | Recuperar a pele do braço da própria HRA e trazê-la à posição anatômica com os pesos do sistema de poses (o mesmo que já move músculos, vasos e nervos). Estender a pele até a base do pescoço e a raiz das coxas, fechando com tampas lisas | Nenhuma abertura visível nas vistas giradas; todos os marcos palpáveis do braço sob a pele; "Estruturas além das aberturas" vazio | G |
| 1.2 Coordenadas de textura e mapas | Desdobrar a pele (UV com xatlas ou Blender, emendas nas costas e nas axilas). Gerar os mapas de cor (com variação de tom por região), normal (poros e dobras finas), rugosidade e espessura. Comprimir em KTX2: 2k no desktop, 1k no celular | Pele sem aspecto plástico no zoom; até 4 MB a mais no desktop | G |
| 1.3 Material de pele | Espalhamento sob a pele (pré-integrado ou em espaço de tela) guiado pelo mapa de espessura, mais sheen. A pele dos passos usa o mesmo material, com transição suave na emenda | Sem emenda de tom nos resultados (dorso e abdome); linha do vale entre as mamas explicada e resolvida | M |
| 1.4 Luz e rótulos | Luz principal presa à câmera, com contraluz suave. Rótulos com teste de oclusão (profundidade ou raio): esmaecem quando a âncora fica atrás do corpo | Dorso legível de costas; nenhum rótulo sobre o lado oposto | P |
| 1.5 Transparência correta | Transparência independente da ordem (weighted blended OIT) ou dithering para a pele e as camadas translúcidas | Nenhuma troca de camadas nas vistas de camadas, girando 360° | M |
| 1.6 Aréola na pele | Aréola pintada na textura da pele, com relevo no mapa de normal; o mamilo continua como malha | Borda da aréola sem degrau | P |

### Fase 2 — Base anatômica coerente

| Tarefa | Solução | Aceite | Esforço |
|---|---|---|---|
| 2.1 Corpo feminino sob a pele feminina | Duas vias, a decidir (seção 10). **A)** Deformar esqueleto e músculos do BodyParts3D para a pele HRA por registro não rígido guiado por marcos (pelve feminina mais larga, caixa torácica, escápulas). **B)** Licenciar um modelo feminino completo (esqueleto, músculos, vasos e nervos) e manter a HRA onde ela for melhor | Partes moles de 3 a 40 mm em todos os marcos palpáveis; "Estruturas que atravessam a pele" só no mamilo | G |
| 2.2 Registro por marcos | Trocar o ICP rígido (rms de 7 mm) por registro com marcos pareados: incisura jugular, xifoide, processos espinhosos, espinhas ilíacas, acrômios | rms de até 3 mm nos marcos | M |
| 2.3 Linha mediana | Alinhar esterno e coluna no plano sagital | Desvio de até 5 mm | P |
| 2.4 Mama sobre o tórax | Manter a mama real da doadora e oferecer uma mama de referência didática: sulco na 6ª costela, mamilo no 4º–5º espaço perto da linha hemiclavicular, fúrcula–mamilo de 19–21 cm | As duas no seletor Forma, com as medidas na ficha | M |
| 2.5 Correções locais | Torácica interna a 1–2 cm da borda do esterno; peitoral maior até a origem esternal; oblíquo externo até a crista; infraespinal na fossa; nervo axilar contornando o colo cirúrgico | Todas as relações da seção 6 em "ok" | M |
| 2.6 Completar o corpo | Espelhar a anatomia profunda para o lado contralateral (com o úmero). Acrescentar L3–L5, sacro, quadril contralateral e coluna cervical. Levar a parede abdominal completa ao modelo livre. Fazer os intercostais 3–11 a partir dos existentes e acrescentar o nervo supraescapular | Os dois lados navegáveis; sem buracos ao girar | G |
| 2.7 Nervos que deslizam | Nos movimentos do braço, nervos e vasos deslizam ao longo do trajeto em vez de esticar | p99 de estiramento até ×1,15 em todas as poses | M |

### Fase 3 — Marcos e validação contínua

| Tarefa | Solução | Aceite | Esforço |
|---|---|---|---|
| 3.1 Conferência de marcos | Transformar o script da revisão em `npm run check:landmarks`, com tolerâncias por linha e saída de erro | Roda no CI e falha fora da tolerância | P |
| 3.2 Penetrações por estrutura | Incluir a pele do braço (depois de 1.1) e travar "Estruturas que atravessam a pele" | Zero fora do mamilo | P |
| 3.3 Ficha do marco | Em cada um dos 71 marcos: referência bibliográfica, nível vertebral, palpabilidade e profundidade medida | Ficha completa nos 71 | M |
| 3.4 Terminologia | Nome da Terminologia Anatômica 2 (latim, português, inglês), ao lado do identificador da FMA que a ficha já mostra, com fonte e licença por estrutura | 100% das estruturas | M |

### Fase 4 — Interatividade

| Tarefa | Solução | Esforço |
|---|---|---|
| 4.1 Palpação | Tocar a pele mostra o marco ósseo mais próximo embaixo, a profundidade e o nível vertebral. Inclui o exercício "palpe e confirme" na autoavaliação | M |
| 4.2 Medida sobre a pele | Régua geodésica, ao longo da pele, entre dois pontos quaisquer, que acompanha o estado da mama e a pose do braço; acrescentar linha média–mamilo e mamilo–mamilo às medidas da Forma | M |
| 4.3 Marcação cirúrgica | O usuário desenha na pele; o app compara com a marcação de referência e mostra o desvio em mm | G |
| 4.4 Linha do tempo dos passos | Controle arrastável da animação, pausa com câmera livre e retorno | M |
| 4.5 Comparação | Antes e depois, ou duas técnicas lado a lado, com a câmera sincronizada | M |
| 4.6 Autoavaliação ampliada | Além de "encontre o marco": identificar estruturas, ordenar passos, relações; por pack, com progresso | M |
| 4.7 Realidade aumentada | WebXR no celular, para pôr o modelo sobre a mesa | M |
| 4.8 Acessibilidade e desempenho | Navegação por teclado e leitor de tela nos painéis; níveis de detalhe e carregamento progressivo, com orçamento de triângulos por aparelho | M |

### Fase 5 — Conteúdo e governança

- **Revisão por especialista:** usar o fluxo exportável que já existe, por pack, com o estado de cada achado.
- **Versionamento:** registro de mudanças dos modelos, com a saída da conferência de marcos antes e depois de cada versão.
- **Licenças:** BodyParts3D, HRA (CC BY 4.0) e Z-Anatomy (CC BY-SA 4.0, que exige compartilhar derivados com a mesma licença), atribuídas na ficha e numa página "Fontes". Confirmar a licença vigente do BodyParts3D.

## 9. Prioridade

| Ordem | O quê | Por quê |
|---|---|---|
| 1 | 1.1 fechar a pele; 1.4 luz e rótulos | É o que mais denuncia o modelo como amador, em qualquer vista |
| 2 | 3.1 conferência de marcos | Trava os ganhos e mede as fases seguintes; o script já existe |
| 3 | 1.2–1.3 textura e material de pele | Realismo de perto, sem emendas |
| 4 | 2.1–2.2 corpo feminino coerente | Resolve P4, P5, A1 e parte de A4 de uma vez |
| 5 | 2.5–2.6 correções e corpo completo | Relações finas e os dois lados |
| 6 | Fase 4 | Diferencial didático |

## 10. Decisões que dependem de você

- **Base do corpo feminino (2.1):** deformar a base masculina (sem custo de licença, mais trabalho, menos fiel) ou licenciar um modelo feminino completo (mais fiel, com custo e restrições).
- **Mama de referência (2.4):** manter só a mama real da doadora ou oferecer também uma mama didática.
- **Escopo do corpo (1.1 e 2.6):** tronco com os dois braços, ou também pescoço, cabeça e coxas.

## Referências

- Níveis vertebrais da incisura jugular e do ângulo esternal, TC de 1.035 pacientes: https://pubmed.ncbi.nlm.nih.gov/37866208/
- Anatomia topográfica do tórax (UAMS): https://medicine.uams.edu/neuroscience/education/medical-school-courses/human-structure-module/anatomy-tables/topographical-anatomy-tables/topographical-anatomy-of-the-thorax/
- Níveis vertebrais (Loyola): https://www.meddean.luc.edu/lumen/meded/grossanatomy/2010/VertebralLevels.pdf
- Moore, K. L. *Anatomia orientada para a clínica*: planos subcostal e supracristal, umbigo, escápula.
- Artéria torácica interna e borda do esterno (cadáveres, 1997): https://doaj.org/article/2d31a501f12e42dab72bb8c8bfd96df3
- Artéria torácica interna e borda do esterno (necropsias, 2015): https://www.pubmed.gov/26488008/
- Mama da 2ª à 6ª costela; mamilo na 4ª costela, na linha hemiclavicular (StatPearls): https://www.statpearls.com/point-of-care/18562
- Medidas ideais da mama (Liu et al., 2011): https://pubmed.ncbi.nlm.nih.gov/21301308/
- BodyParts3D (DBCLS): https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/README_e.html
- Z-Anatomy: https://github.com/Z-Anatomy/Models-of-human-anatomy
- CCF 3D Reference Object Library (Human Reference Atlas): https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html
- Visualização 3D no ensino de anatomia, metanálise de estudos randomizados: https://link.springer.com/article/10.1186/s12909-024-05403-4
- Espalhamento sob a pele em three.js: https://threejs.org/docs/pages/module-SubsurfaceScatteringShader.html.md

## 11. O que já foi aplicado

### 11.1 Andamento

| Tarefa | Estado | Observação |
|---|---|---|
| 1.1 Fechar braço, pescoço e quadril | feito | Pele dos dois braços com as mãos, até a base do pescoço e a raiz das coxas |
| 1.2 Textura da pele; 1.3 material | feito | Relevo fino em tamanho real, tom por região, luz difundida sob a pele, sombras suaves, bordas da pele operada sem frestas nem degraus; 0,5 MB a mais |
| 1.6 Aréola e mamilo | feito | Aréola circular pintada na pele em todos os estados; mamilo em malha própria, sem degrau na borda; `npm run check:nipple` |
| 1.4 Luz e rótulos | feito | A luz acompanha a câmera, com sombra suave. O rótulo só aponta para o que está desenhado: se a estrutura está coberta, procura o ponto visível mais próximo dela (se não houver, fica pálido); se foi cortada, vai para a face do corte; se está oculta ou do outro lado do corpo, some |
| 1.5 Transparência | feito | Por ordem fixa das camadas mais a face mais próxima, em vez de transparência independente da ordem |
| 2.1 Corpo feminino sob a pele feminina | feito, via A | Base masculina deformada para o corpo da doadora |
| 2.2 Registro por marcos; 2.3 linha mediana; 2.5 correções locais; 2.6 completar o corpo | feito | Inclui os linfonodos axilares, refeitos ao longo dos vasos, e as fáscias, assentadas sobre os músculos |
| 2.4 Mama de referência | feito | Na ferramenta Forma, ao lado da mama real da doadora, e na vista "Topografia no tórax" (Anatomia da mama) |
| 2.7 Nervos que deslizam | feito, meta em parte | `pose_tubes.py`: correm ao longo do trajeto, repartem o alongamento e seguem a artéria numa bainha. Das 56 estruturas que se movem, 8, 9 e 11 ainda passam de ×1,15 (abdução a 90°, flexão e mão na nuca), quase todas troncos curtos presos nas duas pontas |
| 3.1 Conferência de marcos; 3.2 penetrações | feito | 105 medidas; vasos e nervos contra músculos e ossos (`check:courses`); fáscias contra os músculos que cobrem (`check:fasciae`); `npm run check` roda tudo, também no CI |
| 3.3 Ficha do marco; 3.4 terminologia | feito | As 71 fichas trazem nível vertebral, profundidade medida no modelo, como palpar e as fontes. Todas as estruturas têm o nome em português, latim e inglês (Terminologia Anatômica 2; as sem nome próprio nela ficam sem latim) e a origem de cada malha |
| 4.1 Palpação; 4.2 régua ao longo da pele | feito | Com o exercício "palpe e confirme"; a régua acompanha a mama e o braço |
| 4.3 Marcação cirúrgica | feito | O usuário desenha na pele; o app mostra o desvio em mm, linha a linha |
| 4.4 Linha do tempo; 4.5 comparação | feito | Pausa em qualquer ponto com a câmera livre; a câmera acompanha cada tempo da cirurgia; duas técnicas, antes e depois, ou duas posições lado a lado |
| 4.6 Autoavaliação | feito | Identificar, relacionar e pôr em ordem, por pack, com progresso |
| 4.7 Realidade aumentada | feito, sem teste em aparelho | No Android (Chrome), o modelo da vista fica sobre a mesa, com rótulos, troca de vista, giro, tamanho e toque para ver o nome (WebXR). No iPhone e no iPad (Safari), o app grava a vista num arquivo USDZ, que abre no Quick Look como cópia parada, sem rótulos. A sessão foi testada num emulador, e o arquivo, nos validadores do OpenUSD; falta um celular de verdade |
| 4.8 Acessibilidade e desempenho | feito | Teclado e leitor de tela nos painéis (axe-core sem achados nas telas conferidas); modelo leve primeiro em conexão lenta; orçamento por vista de 1,4 milhão de triângulos no computador e 420 mil no celular |
| 5 Revisão por especialista, histórico e fontes | feito | A ferramenta está pronta; a revisão em si depende de um anatomista |
| Mamoplastias, quarta revisão | feito | Polo inferior redondo visto de frente, vasos inteiros, pele lisa até a borda, aréola que sobe como uma placa, linhas da marcação medidas no traço ([plano das técnicas](plano-mamoplastia-tecnicas.md), "Quarta revisão") |
| Finalidade à vista | feito | O que o app é e para quem aparece no início, em "Sobre o modelo", no README e na descrição do app instalado; cada vista diz o que se estuda nela |
| Figuras da biblioteca | feito | São as próprias vistas do modelo atual, feitas por script (`npm run covers`): uma por vista de anatomia, uma por operação |

### 11.2 Antes e depois

| Medida | Antes | Agora |
|---|---|---|
| Aberturas da pele | 4 | nenhuma |
| Estruturas que atravessam a pele, fora dos mamilos | osso do quadril (23 mm), grande dorsal (6 mm) e 21 estruturas além das aberturas | nenhuma |
| Desvio da linha mediana | 14 mm | 3 mm |
| Espinha ilíaca posterossuperior | 15 mm fora da pele | 21 mm abaixo dela |
| Espinha ilíaca anterossuperior | 43 mm abaixo da pele | 26 mm |
| Borda medial da escápula | 45 mm | 27 mm |
| Ângulo inferior da escápula | 47 mm | 26 mm |
| Marcos palpáveis do braço sem pele por cima | 3 de 31 | nenhum |
| Torácica interna à borda do esterno | 0,3 cm | 1,2 cm |
| Nervo axilar ao colo cirúrgico do úmero | 19 mm | 6 mm |
| Nervo torácico longo | 3,2 cm à frente da linha axilar média | 0,7 cm atrás dela |
| Músculos sobre as áreas de fixação (até 10 mm) | 51 de 55 | 53 de 53 |
| Topo da mama na linha hemiclavicular | 3,9 cm acima da 4ª costela | 2º espaço intercostal |
| Linfonodos axilares | 18; o grupo posterior ficava junto da veia axilar, e o lateral, o central e o apical, amontoados junto dos vasos toracodorsais | 25, cada grupo junto do seu vaso e no seu nível de Berg |
| Sulco inframamário; mamilo (mama real da doadora) | 7ª costela; 5º espaço, a 11,0 cm da linha do esterno | os mesmos, agora ditos pela frente das costelas: 6º espaço e 5º espaço, a 11,2 cm da linha mediana |
| Sulco inframamário; mamilo (mama de referência) | não existia | 6ª costela; 4º espaço, a 10,0 cm da linha mediana; fúrcula–mamilo de 21,0 cm |
| Medidas do corpo dentro da faixa da literatura (conferência atual) | 84 de 103 na versão de 22/12 | 105 de 105 |
| Área das fáscias dentro dos músculos que cobrem (mais de 0,3 mm) | peitoral 53%, deltoide 55%, do tronco 25%, toracolombar posterior 22% na versão de 22/12 | nenhuma |
| Trajeto de vasos e nervos por dentro de músculo ou osso que eles não atravessam | 6,5% (2,1 m de 32,3) na versão de 22/12 | 0,06% (2 cm de 32,3) |
| Nervos do braço na axila, com o braço levantado: quanto se afastam da artéria | até 24 mm a 90° e 36 mm na mão na nuca | até 10 mm e 9 mm |
| Encontros entre vasos ou entre nervos (junções do plexo, ramos), nas três posições do braço | abriam até 5,7 mm numa versão intermediária; a de 22/12 não foi medida | até 1,1 mm |

As fixações passaram de 55 para 53 porque duas áreas da origem do peitoral maior eram da metade oposta do esterno.

### 11.3 O que mudou em relação ao plano

- **Decisões da seção 10.** Sem resposta, segui o que não tem custo nem fecha portas: via A em 2.1; manter a mama da doadora e acrescentar a didática em 2.4; escopo de tronco com os dois braços, base do pescoço e raiz das coxas.
- **Braço (1.1).** A pele do braço não foi trazida para a posição do BodyParts3D. Foi o contrário: ossos, músculos, vasos e nervos do braço foram para o braço da doadora, que fica uns 20° afastado do tronco. Assim a pele real não é deformada em repouso.
- **Mama de referência (2.4).** É a mama da própria doadora deslizada sobre o tórax, com o mesmo volume (450 mL), até as posições dos livros: mamilo no 4º espaço intercostal, sulco na 6ª costela, fúrcula–mamilo de 21,0 cm e mamilo–sulco de 7,8 cm. A distância de 21 cm vem do triângulo de Penn; numa série de tomografias, o sulco fica mais perto da 6ª costela. A mama ao abrir o app continua a ser a real.
- **Axila.** No exame o braço encosta no tórax e a pele da axila não existe. As duas faces foram modeladas e só aparecem com o braço levantado.
- **Linha mediana (A3).** A causa era uma rotação de 2,65° no registro entre as fontes, não um desvio do esterno.
- **Peitoral maior (A6).** Parte do desvio vinha de comparar o músculo com a metade oposta do esterno; o resto era a origem dentro do osso, corrigida.
- **Textura da pele (1.2).** Em vez de desdobrar a pele num mapa UV com texturas de 4K, o relevo vem de um azulejo de 24 mm, em tamanho real, aplicado de três lados pela posição em repouso. Assim ele não tem emenda, acompanha o tecido em qualquer posição, serve a todas as peles (tronco, braços e peças das cirurgias) e pesa 0,47 MB em vez de até 4 MB.
- **Material da pele (1.3).** A luz difundida sob a pele alarga a borda da sombra e avermelha onde a superfície se curva muito (dedos, mamilo, dobras). O tom muda por região com uma função só da posição em repouso, a mesma para todas as peças: por isso não há emenda de cor no dorso nem no abdome dos resultados. Ficaram de fora, de propósito, o segundo brilho (dava aspecto molhado) e o mapa de espessura (só aparece em orelhas e dedos contra a luz).
- **Veias da pele.** As manchas azuladas que apareciam em G4 viraram veias superficiais desenhadas, que saem da aréola para a axila, o esterno e a clavícula. Crescem sobre a forma de G4: desenhadas na mama em repouso, a pele esticada as deixava retas e com cantos. Somem onde a pele se franze, junto da axila. São ilustrativas.
- **Aréola e mamilo (1.6).** O complexo da fonte tem 26 mm de largura, e ao ser levado pelo mapa da mama saía oval (65 × 39 mm em G4) e com um degrau na borda. Agora só o lugar do mamilo vem da fonte. A aréola é um círculo em volta dele, com os tubérculos de Montgomery em relevo: 40 mm em repouso, que é a média publicada, e de 50 a 90 mm nos graus de ptose, que são os valores do desenho cirúrgico (não achei série que os meça). O mamilo tem 13 × 7 mm e não estica com a pele.
- **Linfonodos axilares (2.5).** Na fonte (Z-Anatomy) os grupos não ficam onde o nome diz. Foram refeitos como grãos de 5 a 14 mm: o grupo anterior ao longo dos vasos torácicos laterais, o posterior ao longo dos subescapulares e toracodorsais, o lateral atrás da veia axilar, o central na gordura atrás do peitoral menor e o apical junto da veia, medial ao músculo. Nas vistas dos níveis de Berg, a cor de cada grupo é a do seu nível, e os linfonodos acompanham o braço nas poses. Número e tamanho são de desenho, dentro da faixa publicada (20 a 30).
- **Mama ptótica.** A bolsa pendente tinha uma quina no polo inferior; agora é redonda, com o mesmo volume. No alto, a pele virava até 35° em 10 mm, uma aresta que atravessava o tórax em todos os graus. A descida agora começa acima do limite da mama e entra aos poucos, e a pele não vira mais que 14° em 10 mm. Graus, volumes e medidas ficaram os mesmos.
- **Mamoplastia.**
  - Os ramos da marcação vertical passavam a 1,5 mm do sulco na ptose I; agora ficam a pelo menos 2 cm.
  - A pele dos passos foi refinada onde não acompanhava a superfície. A face inferior da mama aparecia serrilhada nas técnicas verticais.
  - No resultado, retalhos e pedículos atravessavam a pele em até 28% dos pontos, por até 53 mm. Agora nenhum ponto fica mais de 2 mm fora dela, em nenhuma das 19 técnicas.
  - Ao fechar, pilares e retalhos se amassavam como papel e perdiam quase todo o volume (o pilar lateral do Pitanguy em G3 ia de 121 para 10 mL). Agora são corpos moles, como o pedículo: guardam ao menos 60% do volume em todos os quadros, com dobras em no máximo 7% das arestas, e saem do caminho quando a aréola passa. Os pedículos superior e superomedial, que se dobram na bolsa atrás da aréola, ainda guardam só de 34 a 59% do volume desenhado.
  - Em 14 das 19 técnicas sobrava pele fechada dentro do círculo da nova aréola; agora o círculo fica livre.
  - No Pitanguy, um tracejado escuro contornava a aréola coberta: eram frestas entre os lados retos do disco e a pele. O disco agora continua 3 mm por baixo dela. Os pontos escuros na pele fechada vinham de triângulos minúsculos virados, iluminados pelo lado errado.
  - A peça ressecada furava a pele que sai com ela (12 a 37% dos pontos, por até 18 mm) em 17 das 19 técnicas; agora fica sob ela.
  - A aréola nova saía oval em G3 e G4 (33 × 51 mm). Agora é um círculo de 42 mm em todas as técnicas.
  - As linhas da marcação ficavam de 0,01 a 5 mm da pele, ora afundadas, ora soltas; agora ficam a 0,8 mm da pele em pé. Os comprimentos que o app dizia eram tomados numa pele mais áspera que a mostrada: a incisão no sulco saía até 28% maior. Agora são medidos no próprio traço.
  - Nos passos do fechamento de G3 e G4, o pedículo passava pela frente dos retalhos; agora entra sob eles um pouco antes de fecharem.
  - A pele retirada e a peça ressecada ocupavam a mesma superfície e apareciam em manchas; a peça agora fica 0,9 mm sob a pele que sai com ela, e o pedículo, sob a derme.
  - O polo inferior da mama operada parecia uma caixa: a sua largura era de 2,35 a 2,98 vezes o seu comprimento, visto de frente, contra 1,9 a 2,05 nas médias publicadas. Agora são essas médias que dão a forma.
  - Em alguns passos, pontos do pedículo e da sua derme saltavam do tecido como espinhos, por até 50 mm (Orlando e Pitanguy em G4, periareolar, Lejour). Agora o tecido em volta vai junto com o ponto empurrado, e nenhum fica mais de 14 mm fora do que o cerca.
  - As bordas da pele cortada apareciam em serra junto do sulco (até 1.400° de vai e vem em 20 mm de corte). Agora a pele é cortada na própria linha da caneta.
  - Em cinco técnicas a derme do pedículo não passava por baixo da aréola, e no Wise terminava antes do sulco. Agora ela é traçada na pele, com 1 cm em toda a volta da aréola, e não disputa mais o lugar com o anel da aréola antiga, o que dava um tracejado.
  - Na vertical e no Lejour das ptoses I e II, o quadrante medial de baixo ficava fora da peça e contava como pilar medial. A peça do Lejour foi de 62 para 69 mL na ptose I e de 95 para 115 mL na II, e a da vertical, de 130 para 139 mL.
  - Os vasos e nervos dos passos amassavam nas pregas, sumiam entre dois quadros ou saíam com a peça a até 27 mm dela; agora são tubos redondos e inteiros em todos os quadros.
  - A borda de cima da pele operada era pontilhada, e havia uma ruga ao lado da cicatriz vertical. A pele agora é lida da própria malha e os triângulos virados são abertos.
  - A bolsa redonda se inclina para a linha média com a profundidade, e a marcação era desenhada pelos raios do tronco: o retalho medial do T invertido saía com 4 mL em G4. O desenho agora segue o eixo da própria mama (61 mL medial e 185 mL lateral no Wise em G4).
- **Sombra e pele dos retalhos.** As peças de pele das cirurgias, e parte dos músculos e fáscias do Z-Anatomy, têm as faces viradas para dentro. O teste de sombra caía atrás da própria superfície e elas escureciam quando a câmera chegava perto. O teste agora vai sempre para o lado da luz. No corte, essas malhas são viradas para fora, para a face cortada aparecer cheia. A borda da sombra sobre a mama e o tórax também saía em dentes, com a forma dos triângulos da malha: agora o teste usa a direção lisa da superfície e não muda de repente onde a luz passa rente à pele.
- **Abertura da pele do tronco.** Era feita tirando triângulos inteiros e deixava uma borda serrilhada sobre o retalho; agora é cortada na linha do retalho, com 1,5 mm de sobreposição. `npm run check` confere, nos três retalhos e nas 19 mamoplastias, que a abertura nunca passa da borda da peça de pele.
- **Pele opaca e fechada.** O que está por baixo não é desenhado: músculos e ossos que seguem para o braço saíam pela face plana que fecha o tronco onde o braço não aparece.
- **Vasos e nervos em repouso (2.5).** Muitos corriam por dentro de músculos e ossos, ou do lado errado deles, já na fonte e mais ainda depois do ajuste ao corpo feminino:
  - à frente do tendão do peitoral menor, em vez de atrás: a veia axilar e o nervo musculocutâneo;
  - na face anterior do peitoral maior, o nervo peitoral lateral; através do peitoral menor, o ramo peitoral da toracoacromial;
  - através do peitoral maior e do deltoide, a veia cefálica;
  - através dos tendões do grande dorsal e do redondo maior, o nervo radial; dentro do subescapular, o nervo axilar;
  - através da clavícula e do subclávio, a artéria e a veia, onde a subclávia continua na axilar; por baixo da primeira digitação do serrátil, em vez de por cima, os fascículos do plexo;
  - atrás da veia axilar, o nervo intercostobraquial; à frente do plexo, a raiz do torácico longo;
  - na borda superior das costelas, os nervos intercostais do 5º ao 11º.

  Cada um foi levado ao lado certo por pontos de referência e depois afastado de tudo o que não atravessa nem inerva. O que andou mais de 1,5 mm leva uma nota na ficha.
- **Plano entre os peitorais.** A face profunda do peitoral maior entrava 3 a 5 mm no menor e nas costelas, e não havia espaço interpeitoral. Agora há, com o nervo peitoral lateral e o ramo da toracoacromial dentro dele.
- **Fáscias.** Elas vêm do Z-Anatomy, que é outro corpo: metade da peitoral e da deltoidea e um quarto da do tronco estavam dentro dos músculos. `body_fasciae.py` assenta cada lâmina de novo, nos dois lados, 0,7 mm acima do que ela cobre e esticada sobre os sulcos entre os músculos. A peitoral, que parava antes da prega axilar, vai agora até o tendão. A clavipeitoral vinha na mesma estrutura da peitoral e passou a ser uma só dela: uma folha à frente e outra atrás do peitoral menor, uma bainha no subclávio e outra no coracobraquial com a porção curta do bíceps (na fonte, esta atravessava o tríceps e o grande dorsal). Ela forma, com o peitoral menor, a parede posterior do espaço de Rotter, vai com ele quando é rebatido e sai com os músculos intermediários na dissecção. Os septos que a fáscia deltoidea manda para dentro do músculo ficaram de fora.
- **Aponeurose do oblíquo externo.** A malha da fonte traz o músculo e a sua aponeurose numa peça só, e o app pintava tudo de vermelho, até a linha média. A própria malha mostra onde um acaba: ela tem 4 a 8 mm de espessura até uns 8 mm antes da borda lateral do reto e até a altura da espinha ilíaca anterossuperior, e 2 a 3 mm dali em diante, o mesmo limite dos tratados (11.4). Agora essa parte tem a cor da bainha do reto (também na face dos cortes e no arquivo que vai para a câmera do iPhone), com nome na vista da parede torácica. No TRAM, a bainha anterior do lado não operado passou a ser desenhada como a do outro; antes, a lâmina da fonte parava 6 a 12 mm à frente da linha alba e deixava ver uma faixa do reto (até 11,8 cm² olhando de lado; agora nada, e `npm run check:flaps` mede).
- **Vasos intercostais junto à coluna.** Um erro desta própria revisão, presente na versão de 22/12: a correção da artéria torácica interna, que só devia valer na parede da frente, também alcançava as costas e deslocava os vasos e nervos intercostais e subcostais em até 31 mm; as artérias que cruzam a coluna viravam barras sobre as vértebras. A correção agora some atrás da parede da frente, e a construção do modelo para quando algum vaso ou nervo é esticado mais de 12 mm num ponto. Havia mais um problema: o app mostra a fonte espelhada, e com isso as artérias que cruzam a coluna eram as do lado errado. Os dois lados foram trocados. As artérias direitas agora vêm da esquerda, onde fica a aorta, pela frente das vértebras. A aorta, a veia ázigos e a hemiázigos não existem nas fontes usadas, então esses vasos começam soltos à frente da coluna.
- **Cortes.** A face cortada tem a cor que a estrutura tem no modelo, e os nomes ficam sobre ela, no meio de cada estrutura, e acompanham o plano enquanto é arrastado. Os cortes transversais eram vistos quase de perfil; agora são vistos de cima. `npm run check:views` confere que cada nome cai na sua malha. Na mama com ptose II o plano passava pelo lugar do mamilo sem ptose, 15 mm medial à papila, que saía junto com a metade retirada; agora acompanha o mamilo da forma mostrada. Em G4 a papila fica ao lado das costelas, e um plano por ela não abriria a parede torácica: o corte segue o meridiano da mama, e o texto da vista diz isso.
- **Câmera nas cirurgias.** Cada tempo tem o seu enquadramento e a câmera vai até ele, do lado em que a pessoa estiver olhando. No fechamento das mamas grandes, ela chega mais perto: a distância segue o volume que ficou, e não o de antes da ressecção. Girar o modelo com a mão interrompe o movimento.
- **Ferramentas no computador.** O painel da ferramenta cobria parte do modelo. Agora abre ao lado, no lugar da lista de vistas, e a lista volta quando ele fecha.
- **Espaços cirúrgicos.** As paredes de cada espaço têm quatro cores que não são as de artérias, veias, nervos nem linfonodos, e só o osso que faz a parede é colorido (antes, o esqueleto dos dois lados). O rótulo de uma parede procura um lugar aberto em qualquer malha dela. No espaço de Rotter e no subpeitoral o peitoral maior já aparece rebatido; no plano entre o grande dorsal e o serrátil, o músculo é translúcido. O centro da axila é o meio dos cinco grupos de linfonodos. A marca do ponto da parede mais próximo do centro era desenhada por cima do que a cobria: na axila, discos das paredes medial e posterior apareciam sobre o úmero, longe dos seus rótulos. Agora só aparece onde o ponto está à vista.
- **Posições do braço (2.7).** Refeitas por inteiro ([movimento do membro superior](movimento-membro-superior.md)): cintura escapular resolvida como cadeia fechada, escápula sobre as costelas sem atravessá-las, músculos superficiais sempre por cima dos profundos, pele do tronco e do braço numa superfície só. Os nervos do braço pendiam em alças de até 5 cm abaixo da artéria; agora a artéria toma o caminho curto e o feixe a acompanha.
- **Volume dos músculos.** O ajuste ao corpo da doadora mudou o lugar e o contorno dos músculos, não a espessura: eles continuam sendo os de um homem. Medidos no modelo: peitoral maior 392 mL, com espessura média de 9,8 mm e até 25–28 mm acima do mamilo; peitoral menor 38 mL (6,4 mm); serrátil anterior 161 mL; grande dorsal 347 mL (4,7 mm); trapézio 184 mL; oblíquo externo 264 mL. Não encontrei um valor de referência acessível para mulheres. Fica como limitação para o especialista avaliar, sobretudo nas vistas dos planos subpeitoral e pré-peitoral.
- **Fragmentos soltos.** Pedaços das malhas de origem com menos de 3 mm (8 mm nos vasos e nervos) saíram do modelo.
- **Rótulos.** Em vez de só sumirem quando cobertos, eles procuram, uma vez por vista, o ponto visível mais próximo da própria estrutura. Algumas vistas ganharam uma câmera virada alguns graus. O nome do mamilo apontava para a placa da aréola, por baixo da pele, e o do polo inferior para o contorno que some de perfil: os dois apareciam pálidos, como se algo os cobrisse. E quando a placa gráfica demorava a responder, o rótulo ficava com o estado da imagem anterior até o modelo ser girado. Nas operações, o ponto do rótulo tem de estar na peça como ela está no primeiro quadro, de onde o app a acompanha; o das suturas ficava no meio do vão entre as duas bordas ainda separadas, e 24 dos 93 rótulos de sutura das mamoplastias caíam em outra sutura (o do ponto em T, na sutura vertical, a até 10 cm). Nas marcações, o nome da linha B–D ficava na linha do sulco em cinco técnicas, porque na mama sem ptose as duas correm a 2–5 mm uma da outra; agora cada nome fica no meio do próprio traço. O dos pontos profundos, que somem dentro da mama quando se fecham, fica na peça de onde eles partem. O nome da zona cirúrgica, no celular, saía da tela; agora está no alto, com o do espaço. Rótulos longos terminavam em reticências (13 no computador, 29 no celular); agora o nome da estrutura vem primeiro e aparece inteiro, e o resto do texto fica na lista ao lado (`npm run check:views` confere com a largura das letras). No celular, 203 dos 932 rótulos mostravam só o número, porque a largura do nome era estimada pela contagem das letras e saía maior que a real; com a largura certa, a faixa abaixo dos botões também em uso e o nome longo podendo ficar acima ou abaixo do ponto, sobrou 1. E nenhum rótulo fica mais sobre a legenda do passo (`src/lib/pinLayout.ts`). O nome de uma cicatriz, incisão, sutura ou marcação deitava sobre a própria linha e a escondia; agora procura primeiro um lugar ao lado dela.
- **Revisão das vistas de anatomia, uma a uma.** As 56 vistas foram abertas com os seus rótulos e comparadas com o que dizem mostrar. O "Arco de rotação" do grande dorsal levava o músculo como um bloco rígido até a mama: o tendão ia parar a 22 cm do úmero, depois da linha média, e o hilo a 23 cm dos vasos toracodorsais. Agora a vista usa a geometria da operação: o tendão e o pedículo ficam na axila e a parte distal gira 92° em volta deles, com uma linha do tempo que vai do músculo liberado à parede anterior. Na dissecção livre, "Elevar e transpor o grande dorsal", que fazia o mesmo movimento, virou "Rebater o grande dorsal", em torno do tendão. Duas vistas não nomeavam nada (o arco e a parede torácica), e a conferência passou a exigir nomes em todas. Alguns pontos mudaram de lugar: a prega axilar posterior e a borda anterior do grande dorsal eram apontadas junto do úmero, e o nervo torácico longo, sem nome na axila aberta, confundia-se com o intercostobraquial.
- **Fase 5.** O histórico do modelo (Ajustes → Histórico) mostra, para cada versão, as medidas antes e depois, refeitas com a conferência atual.
- **Grande dorsal.** O fuso desceu de 3,5 para 6,6 cm abaixo da ponta da escápula, para a ilha não encostar na linha onde começa a pele do braço; fica mais perto da altura da faixa do sutiã, a 3 cm da linha média.
- **Mastectomia e retalhos.** As três sequências foram refeitas ([plano dos retalhos](plano-retalhos-miocutaneos.md), seção 7.3). As peles e os músculos rasgavam ou amassavam nos quadros do meio da animação, o implante atravessava o músculo e a bainha aberta cobria o reto. Agora nenhum triângulo estica mais de 5 vezes (antes, até 60), nada sai da pele em nenhum quadro e o reto do TRAM gira junto com o retalho do começo ao fim. `npm run check:flaps` confere tudo isso. No TRAM, a zona IV descartada ia para trás do retalho e não se via: agora fica ao lado do corpo. Na elevação da ilha, as perfurantes aparecem através da zona I. A gordura sob a ilha de pele contava inteira como zona I, que por isso passava até 19 mm da linha média e entrava na zona III; agora cada zona termina na linha média ou na borda lateral do reto (I e II com 635 mL cada, antes 678 e 602), e a conferência mede isso. No abdome fechado, a pele junto às duas pontas da cicatriz virava do avesso num triângulo de cada lado (2 mm² ao todo, vistos como pontos escuros); a conferência olhava só a porcentagem de triângulos e não acusava, e passou a medir a área. Na mastectomia, a fáscia do peitoral que sai com a peça aparecia sem nome.
- **Figuras da biblioteca.** As capas eram de novembro, com o modelo anterior, e os grupos sem capa mostravam só um ladrilho de cor. Agora um script abre cada vista no app, tira a figura do que ela mostra e a enquadra, e `npm run check:views` acusa a que faltar.
- **Enquadramento no celular e em janelas pequenas.** Em dez vistas, um ou dois nomes apontavam para estruturas fora da tela em pé do celular: nos pedículos do retalho toracolateral, os vasos toracodorsais e a borda anterior do grande dorsal; no corte sagital da ptose, o peitoral menor e a 5ª costela; nas vistas do septo, as perfurantes mediais. A câmera agora se centra no que a vista nomeia e recua o necessário, e o nome da artéria torácica lateral fica junto da origem dela. Numa janela pequena de computador, com os painéis dos dois lados, o quadro do modelo é quase tão estreito quanto o do celular, e a câmera ficava à distância de uma tela larga. Agora recua o quanto falta de largura, e abrir ou fechar um painel não desfaz o giro que a pessoa deu ao modelo. `npm run audit:labels` abre todas as vistas no tamanho de tela pedido e acusa rótulo ausente, coberto ou fora da área visível. Nas 268 vistas, os 946 rótulos estão à vista no celular (390 × 844) e na janela de 1024 × 700.
- **Títulos no celular.** O alto da tela cortava o nome da operação antes do grau ("Pitanguy na ptose…"), e duas operações ficavam iguais. Agora mostra o nome curto e, embaixo, o caso e o passo ("Pitanguy", "Ptose III · 1 de 11"). Dos 268 títulos de vista, 35 também saíam cortados; os longos passam para duas linhas, como nos resultados da busca (`npm run check:views` confere que cabem num celular de 360 px).
- **Início no celular.** O primeiro cartão aparecia achatado, com 2 px de altura, em telas baixas; e quem chega pela primeira vez vê primeiro a que o app se destina.
- **Memória ao passar de uma operação a outra.** Cada mudança de vista refazia a lista de pontos em que os rótulos se prendem, do corpo inteiro, e as listas antigas nunca eram soltas; e as peças de cada operação aberta ficavam até a página ser fechada. Depois de dez operações no computador, a memória de JavaScript ia de 67 a 742 MB, e a do processo da página, de 0,3 a 1,6 GB. Agora cada malha guarda um só conjunto de pontos, relido apenas quando ela muda, e ficam prontas as três últimas operações: a memória para em 30 MB, e o processo, em 0,5 GB (0,4 GB no tamanho de celular). Uma operação que saiu da memória volta idêntica quando é reaberta.
- **Medidas no resultado das operações.** O quadro ao lado do modelo mostrava as medidas de antes da operação sem dizer isso, também na vista do resultado. Agora leva o título "Antes da cirurgia" e, no resultado, "Resultado esperado", com o valor de antes embaixo de cada medida.
- **Menos movimento.** Para quem pede isso ao aparelho, dois deslizes ainda aconteciam: o da câmera que acompanha a mama quando a forma muda e o do ajuste ao painel do celular. Agora a vista troca de uma vez.
- **Uso sem internet.** O app só abria sem internet a partir da segunda visita, embora o texto prometesse depois da primeira: o que a página carrega antes de o service worker assumir não ficava guardado. Agora fica. O nome do cache sai dos arquivos do modelo (`scripts/asset-versions.mjs`); antes era escrito à mão e continuava igual ao da versão publicada, o que deixaria o modelo antigo ocupando espaço no aparelho. Testado como o site fica no ar, em `/anatomia/`, inclusive na passagem da versão publicada para esta: o cache antigo sai, nada é pedido em endereço errado e as 267 vistas publicadas mantêm o endereço.
- **Safari antigo.** O painel "Braço" usava uma expressão que o Safari anterior ao 16.4 não aceita e quebrava ao abrir uma posição. Trocada. As conferências no navegador são todas no Chromium; nada foi testado num iPhone ou num Safari de verdade.
- **Links e falhas.** Um link cortado no meio de um caractere codificado derrubava o app, com uma mensagem em inglês. Agora abre o início; o de uma vista que não existe abre a primeira do pack. Se uma tela falhar, aparece um aviso em português com a volta ao início, e um dado guardado com tipo errado é ignorado, sem prender o app no erro. `npm run check:views` confere que o endereço de cada vista a abre.

### 11.4 Referências acrescentadas

- Nomes das estruturas: Terminologia Anatômica 2 (FIPAT): https://fipat.library.dal.ca/TA2
- Fichas dos marcos, como palpar: Kenhub, [úmero](https://www.kenhub.com/en/library/anatomy/the-humerus), [escápula](https://www.kenhub.com/en/library/anatomy/scapula), [clavícula](https://www.kenhub.com/en/library/anatomy/the-clavicle) e [crista ilíaca](https://www.kenhub.com/en/library/anatomy/iliac-crest); StatPearls, [úmero](https://pubmed.ncbi.nlm.nih.gov/30521242/), [escápula](https://www.ncbi.nlm.nih.gov/books/NBK531475/), [clavícula](https://pubmed.ncbi.nlm.nih.gov/30252246/), [ângulo de Louis](https://www.ncbi.nlm.nih.gov/books/NBK459336/), [xifoide](https://www.ncbi.nlm.nih.gov/books/NBK526082/) e [costelas](https://www.ncbi.nlm.nih.gov/books/NBK538328/). Cada ficha diz as suas.
- Nervo intercostobraquial: saída 3,3 a 3,4 cm lateral à linha hemiclavicular (dois estudos em cadáver; só os resumos): https://www.researchgate.net/publication/327355023 e https://journals.lww.com/annalsplasticsurgery/Abstract/2014/03000/The_Course_of_the_Intercostobrachial_Nerve_in_the.17.aspx
- Nervo peitoral lateral entra no espaço interpeitoral com a artéria toracoacromial, a 8,9 cm da linha medioesternal (só os resumos): https://link.springer.com/article/10.1007/s00276-010-0712-7 e https://link.springer.com/doi/10.1007/s00276-012-0990-3
- Ordem veia–artéria–nervo no sulco da costela e trajetos dos nervos radial e axilar: Moore, *Anatomia orientada para a clínica*.
- Artérias intercostais posteriores direitas mais longas, à frente das vértebras, porque a aorta fica à esquerda (só o resumo da busca foi lido): https://radiopaedia.org/articles/posterior-intercostal-arteries
- Fáscia clavipeitoral: bainhas do peitoral menor, do subclávio, do coracobraquial e da porção curta do bíceps, ligamento suspensor da axila (só os resumos): https://www.elsevier.com/resources/anatomy/connective-tissue/fasciae/clavipectoral-fascia/17691, https://www.kenhub.com/en/library/anatomy/the-clavipectoral-fascia e https://gpnotebook.com/pages/dermatology/clavipectoral-fascia-anatomy
- Aréola de 4,0 cm e mamilo de 1,3 × 0,9 cm, em média, em 600 mamas (Sanuki, Fukuma e Uchida, 2009; só o resumo foi lido): https://link.springer.com/doi/10.1007/s00266-008-9194-y
- Mamilo no 4º espaço e mama da 2ª à 6ª costela (StatPearls e UAMS; só os resumos): https://www.statpearls.com/point-of-care/18562 e https://medicine.uams.edu/neuroscience/education/medical-school-courses/human-structure-module/anatomy-tables/topographical-anatomy-tables/topographical-anatomy-of-the-thorax/
- Triângulo de Penn, 21 cm da fúrcula ao mamilo (só os resumos): https://pmc.ncbi.nlm.nih.gov/articles/PMC2690630 e https://link.springer.com/article/10.1007/s00266-020-01777-0
- Sulco inframamário e costelas (tomografia e cadáver; só os resumos): https://pmc.ncbi.nlm.nih.gov/articles/PMC4874278 e https://pmc.ncbi.nlm.nih.gov/articles/PMC6432996
- Tubérculos de Montgomery, de 4 a 25 por lado: https://radiopaedia.org/articles/25745
- Linfonodos axilares: 20 a 30, cinco grupos, três níveis (StatPearls): https://www.ncbi.nlm.nih.gov/books/NBK559188/; grupo lateral atrás e medial à veia: https://radiopaedia.org/articles/axillary-nodes; número por grupo: https://www.kenhub.com/en/library/anatomy/axillary-lymph-nodes
- Epigástrica inferior a 4–8 cm da linha mediana (100 tomografias): https://pmc.ncbi.nlm.nih.gov/articles/PMC1356210
- Nervo axilar abaixo do acrômio: https://pmc.ncbi.nlm.nih.gov/articles/PMC2840821/ e https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4544516/
- Nervo musculocutâneo e coracoide (Flatow et al., 1989): https://scholars.mssm.edu/en/publications/an-anatomic-study-of-the-musculocutaneous-nerve-and-its-relations-2/
- Nervo torácico longo: https://www.ncbi.nlm.nih.gov/pmc/articles/PMC3642740/ (só o resumo foi lido)
- Espinha ilíaca posterossuperior e crista ilíaca (McGaugh et al., 2007): https://researchexperts.utmb.edu/en/publications/comparing-the-anatomical-consistency-of-the-posterior-superior-il/
- Nível da crista ilíaca (Chakraverty et al., 2007): https://pmc.ncbi.nlm.nih.gov/articles/PMC2100271
- Hilo do grande dorsal (StatPearls): https://www.ncbi.nlm.nih.gov/books/NBK448120/
- Limite entre o oblíquo externo e a sua aponeurose (linha da 9ª cartilagem costal à espinha ilíaca anterossuperior; nenhuma fibra muscular abaixo da altura da espinha): Gray, edição de 1918, https://theodora.com/anatomy/the_muscles_and_fasciae_of_the_abdomen.html, e https://digital.lib.ecu.edu/encore/ncgre000/00000027/00026281/00026281.pdf (só os resumos da busca foram lidos)
- Sulco inframamário em ressonância de 120 mulheres: https://gs.amegroups.org/article/view/116761/html
