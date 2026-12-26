/**
 * Fichas anatômicas exibidas ao selecionar uma estrutura no modelo.
 * Conteúdo didático de referência (anatomia descritiva e cirúrgica clássica); deve ser revisado
 * por especialistas antes de uso formal. Lado descrito: o do modelo (direito).
 */
import anatomy from "@/data/breastAnatomy.json";
import { planDetails } from "@/data/mammaplasty";
import { reconstructionDetails } from "@/data/reconstruction";
import { tubeLengths } from "@/lib/breastAnatomy";
import { breastStates } from "@/lib/breastStates";

export type AnatomyDetail = {
  summary: string;
  origin?: string;
  insertion?: string;
  course?: string;
  innervation?: string;
  vascularization?: string;
  action?: string;
  branches?: string;
  drainage?: string;
  landmarks?: string[];
  surgical?: string[];
};

export const anatomyDetails: Record<string, AnatomyDetail> = {
  ...planDetails,
  ...reconstructionDetails,
  "latissimus-dorsi": {
    summary: "Músculo largo e plano do dorso, em leque, que converge da região toracolombar para o sulco intertubercular do úmero. Unidade doadora do retalho do grande dorsal.",
    origin: "Processos espinhosos de T7–T12 e vértebras lombares/sacrais via fáscia toracolombar, terço posterior da crista ilíaca, 3–4 últimas costelas e, frequentemente, o ângulo inferior da escápula.",
    insertion: "Assoalho do sulco intertubercular do úmero, por tendão achatado que se enrola em torno do redondo maior.",
    innervation: "Nervo toracodorsal (C6–C8), ramo do fascículo posterior do plexo braquial.",
    vascularization: "Dominante: artéria toracodorsal (ramo terminal da subescapular), que se divide no hilo em ramos lateral (descendente) e medial (transverso). Secundárias: perfurantes das intercostais posteriores e lombares (base de retalhos em turbina reversa). Classificação de Mathes-Nahai tipo V.",
    action: "Extensão, adução e rotação medial do úmero; auxilia a expiração forçada e a elevação do tronco (escalada).",
    landmarks: ["Borda anterior livre: forma a prega axilar posterior", "Borda superior cruza o ângulo inferior da escápula", "Triângulo de ausculta entre a borda superior do GD, o trapézio e a borda medial da escápula", "Triângulo lombar (Petit) entre o GD, o oblíquo externo e a crista ilíaca"],
    surgical: ["Hilo do pedículo na face profunda, ~8–10 cm do ápice axilar, 2–3 cm medial à borda anterior", "Ramo do serrátil anterior sai da toracodorsal: permite perfusão retrógrada se o tronco for ligado", "Preservar o nervo toracodorsal evita atrofia, mas pode causar contrações (animação) no retalho", "Seroma na área doadora é a complicação mais comum; pontos de adesão (quilting) reduzem incidência"],
  },
  "serratus-anterior": {
    summary: "Músculo da parede lateral do tórax, com digitações que se interdigitam com o oblíquo externo; parede medial da axila.",
    origin: "Faces externas das 8–9 primeiras costelas, por digitações.",
    insertion: "Face costal da borda medial da escápula, do ângulo superior ao inferior (maior concentração no ângulo inferior).",
    innervation: "Nervo torácico longo (C5–C7), que desce na sua face superficial, na linha axilar média.",
    vascularization: "Artéria torácica lateral e ramo do serrátil da artéria toracodorsal; superiormente, ramos da toracoacromial e supraescapular.",
    action: "Protração da escápula e rotação superior (abdução acima de 90°); mantém a escápula aplicada ao tórax.",
    landmarks: ["Digitações inferiores visíveis entre o GD e o oblíquo externo", "Forma a parede medial da axila"],
    surgical: ["Lesão do nervo torácico longo causa escápula alada", "Plano de descolamento do GD passa superficialmente a ele; cuidado com o ramo do serrátil ao isolar o pedículo"],
  },
  "pectoralis-major": {
    summary: "Músculo em leque da parede anterior do tórax, com partes clavicular, esternocostal e abdominal; forma a parede anterior da axila e a prega axilar anterior.",
    origin: "Parte clavicular: metade medial da clavícula. Parte esternocostal: esterno e cartilagens costais 1–6. Parte abdominal: aponeurose do oblíquo externo.",
    insertion: "Crista do tubérculo maior (lábio lateral do sulco intertubercular) do úmero, com tendão bilaminar em U.",
    innervation: "Nervos peitorais lateral (C5–C7; parte clavicular) e medial (C8–T1; parte esternocostal inferior).",
    vascularization: "Ramo peitoral da artéria toracoacromial (dominante), perfurantes da torácica interna (segmentares), torácica lateral e intercostais anteriores. Mathes-Nahai tipo V.",
    action: "Adução, rotação medial e flexão do úmero (parte clavicular).",
    landmarks: ["Sulco deltopeitoral com a veia cefálica", "Borda inferolateral forma a prega axilar anterior", "Origem inferior define o sulco inframamário medial"],
    surgical: ["Plano pré-peitoral: entre a fáscia peitoral e a glândula", "Plano subpeitoral: entre peitoral maior e menor/parede costal", "Preservar os nervos peitorais evita atrofia do músculo em cirurgias axilares"],
  },
  "pectoralis-minor": {
    summary: "Músculo triangular profundo ao peitoral maior; referência para os níveis axilares de Berg.",
    origin: "Faces anteriores das costelas 3–5, próximo às cartilagens.",
    insertion: "Processo coracoide da escápula (borda medial e face superior).",
    innervation: "Nervo peitoral medial (C8–T1), que o perfura; às vezes também o lateral.",
    vascularization: "Ramo peitoral da toracoacromial e artéria torácica lateral.",
    action: "Abaixa e protrai a escápula; eleva as costelas na inspiração forçada.",
    landmarks: ["Cruza anteriormente a artéria axilar, dividindo-a em três partes", "Nível I: lateral à sua borda lateral; nível II: posterior; nível III: medial à borda medial"],
    surgical: ["Afastado ou seccionado para acessar o nível III", "Espaço de Rotter (interpeitoral) entre ele e o peitoral maior"],
  },
  subclavius: {
    summary: "Pequeno músculo entre a clavícula e a primeira costela, envolto pela fáscia clavipeitoral.",
    origin: "Junção da 1ª costela com sua cartilagem.",
    insertion: "Sulco na face inferior do terço médio da clavícula.",
    innervation: "Nervo para o subclávio (C5–C6), do tronco superior.",
    action: "Estabiliza e abaixa a clavícula.",
    landmarks: ["Limite superior da fáscia clavipeitoral", "Referência do ápice da axila (nível III)"],
  },
  trapezius: {
    summary: "Músculo superficial do dorso e pescoço, em partes descendente, transversa e ascendente.",
    origin: "Linha nucal superior, protuberância occipital externa, ligamento nucal e processos espinhosos de C7–T12.",
    insertion: "Terço lateral da clavícula, acrômio e espinha da escápula.",
    innervation: "Nervo acessório (NC XI; motor) e ramos de C3–C4 (proprioceptivos).",
    vascularization: "Artéria cervical transversa (ramo superficial), supraescapular e perfurantes intercostais posteriores.",
    action: "Elevação, retração e rotação superior da escápula; a parte ascendente a abaixa.",
    landmarks: ["Borda inferolateral da parte ascendente recobre a porção superomedial do GD", "Limite medial do triângulo de ausculta"],
    surgical: ["Na colheita do GD, identificar a borda do trapézio e não descolá-lo junto (plano diferente)"],
  },
  rhomboids: {
    summary: "Romboides maior e menor, profundos ao trapézio, entre a coluna e a borda medial da escápula.",
    origin: "Menor: ligamento nucal e processos espinhosos de C7–T1. Maior: processos espinhosos de T2–T5.",
    insertion: "Borda medial da escápula (menor na raiz da espinha; maior abaixo, até o ângulo inferior).",
    innervation: "Nervo dorsal da escápula (C5).",
    vascularization: "Artéria dorsal da escápula.",
    action: "Retração e rotação inferior da escápula.",
    landmarks: ["Assoalho do triângulo de ausculta (romboide maior)"],
  },
  "levator-scapulae": {
    summary: "Músculo do pescoço que eleva a escápula.",
    origin: "Processos transversos de C1–C4.",
    insertion: "Borda medial da escápula, do ângulo superior à raiz da espinha.",
    innervation: "Nervo dorsal da escápula (C5) e ramos de C3–C4.",
    action: "Eleva e roda inferiormente a escápula.",
  },
  "teres-major": {
    summary: "Músculo espesso da borda lateral da escápula; parede posterior da axila e limite inferior dos espaços quadrangular e triangular.",
    origin: "Face posterior do ângulo inferior da escápula.",
    insertion: "Lábio medial do sulco intertubercular do úmero, medial e posterior ao tendão do GD.",
    innervation: "Nervo subescapular inferior (C5–C7).",
    vascularization: "Artéria circunflexa da escápula e ramos da toracodorsal.",
    action: "Adução, extensão e rotação medial do úmero.",
    landmarks: ["O GD envolve sua borda inferior em direção ao úmero", "Limite superior da dissecção do GD"],
    surgical: ["Separar GD do redondo maior na parte superior do retalho; o plano entre eles leva ao pedículo"],
  },
  "teres-minor": {
    summary: "Músculo do manguito rotador na borda lateral da escápula.",
    origin: "Dois terços superiores da borda lateral da escápula (face posterior).",
    insertion: "Faceta inferior do tubérculo maior do úmero.",
    innervation: "Nervo axilar (C5–C6).",
    action: "Rotação lateral do úmero; estabiliza a articulação do ombro.",
    landmarks: ["Limite superior dos espaços quadrangular e triangular"],
  },
  subscapularis: {
    summary: "Músculo do manguito rotador que ocupa a fossa subescapular; parede posterior da axila.",
    origin: "Fossa subescapular.",
    insertion: "Tubérculo menor do úmero.",
    innervation: "Nervos subescapulares superior e inferior (C5–C6).",
    action: "Rotação medial do úmero; estabiliza a cabeça umeral.",
    landmarks: ["Os vasos subescapulares e o nervo toracodorsal descem sobre sua face anterior"],
  },
  infraspinatus: {
    summary: "Músculo do manguito rotador na fossa infraespinal.",
    origin: "Fossa infraespinal da escápula.",
    insertion: "Faceta média do tubérculo maior do úmero.",
    innervation: "Nervo supraescapular (C5–C6).",
    vascularization: "Artérias supraescapular e circunflexa da escápula.",
    action: "Rotação lateral do úmero.",
  },
  supraspinatus: {
    summary: "Músculo do manguito rotador na fossa supraespinal.",
    origin: "Fossa supraespinal da escápula.",
    insertion: "Faceta superior do tubérculo maior do úmero.",
    innervation: "Nervo supraescapular (C5–C6).",
    action: "Inicia a abdução do braço (0–15°).",
  },
  deltoid: {
    summary: "Músculo que forma o contorno do ombro, com partes clavicular, acromial e espinal.",
    origin: "Terço lateral da clavícula, acrômio e espinha da escápula.",
    insertion: "Tuberosidade deltoidea do úmero.",
    innervation: "Nervo axilar (C5–C6), que o penetra pela face profunda após passar pelo espaço quadrangular.",
    vascularization: "Artéria circunflexa posterior do úmero e ramo deltoideo da toracoacromial.",
    action: "Abdução do braço (15–90°); flexão (anterior) e extensão (posterior).",
    landmarks: ["Sulco deltopeitoral com a veia cefálica"],
  },
  "coracobrachialis-biceps": {
    summary: "Coracobraquial e cabeças do bíceps braquial; parede lateral da axila.",
    origin: "Coracobraquial e cabeça curta do bíceps: processo coracoide. Cabeça longa: tubérculo supraglenoidal.",
    insertion: "Coracobraquial: face medial do úmero (terço médio). Bíceps: tuberosidade do rádio e aponeurose bicipital.",
    innervation: "Nervo musculocutâneo (C5–C7), que perfura o coracobraquial.",
    action: "Flexão e adução do braço; o bíceps flexiona o cotovelo e supina o antebraço.",
    landmarks: ["O feixe neurovascular axilar corre medial ao coracobraquial"],
  },
  triceps: {
    summary: "Tríceps braquial; a cabeça longa separa os espaços quadrangular e triangular.",
    origin: "Cabeça longa: tubérculo infraglenoidal. Lateral e medial: face posterior do úmero.",
    insertion: "Olécrano da ulna.",
    innervation: "Nervo radial (C6–C8).",
    action: "Extensão do cotovelo; a cabeça longa auxilia adução do braço.",
  },
  "external-oblique": {
    summary: "Músculo mais superficial da parede anterolateral do abdome.",
    origin: "Faces externas das 8 últimas costelas, interdigitando com o serrátil anterior e o GD.",
    insertion: "Lábio externo da crista ilíaca, linha alba e ligamento inguinal (aponeurose).",
    innervation: "Nervos toracoabdominais (T7–T11) e subcostal (T12).",
    action: "Flexão e rotação contralateral do tronco; compressão abdominal.",
    landmarks: ["Limite anterior do triângulo lombar (Petit)"],
  },
  "internal-oblique": {
    summary: "Camada média da parede anterolateral do abdome, com fibras que sobem para a frente, cruzadas com as do oblíquo externo.",
    origin: "Fáscia toracolombar, dois terços anteriores da crista ilíaca e parte lateral do ligamento inguinal.",
    insertion: "Bordas inferiores das costelas 10–12, linha alba (pela bainha do reto) e, com o transverso, púbis (foice inguinal ou tendão conjunto).",
    innervation: "Nervos toracoabdominais (T7–T12), ílio-hipogástrico e ilioinguinal (L1).",
    vascularization: "Intercostais inferiores, subcostal, lombares e circunflexa ilíaca profunda.",
    action: "Flexão e inclinação do tronco para o mesmo lado e rotação para o mesmo lado; aumenta a pressão abdominal.",
    landmarks: ["Acima da linha arqueada, sua aponeurose se divide e participa das duas lâminas da bainha do reto; abaixo dela passa inteira à frente do músculo"],
    surgical: ["No fechamento da bainha após o TRAM, incluir a aponeurose do oblíquo interno na sutura reduz o risco de abaulamento", "O plano entre ele e o transverso contém os nervos toracoabdominais"],
  },
  "transversus-abdominis": {
    summary: "Camada profunda da parede anterolateral do abdome, com fibras horizontais.",
    origin: "Face interna das cartilagens costais 7–12, fáscia toracolombar, crista ilíaca e parte lateral do ligamento inguinal.",
    insertion: "Linha alba (pela bainha do reto) e, com o oblíquo interno, púbis (foice inguinal ou tendão conjunto).",
    innervation: "Nervos toracoabdominais (T7–T12), ílio-hipogástrico e ilioinguinal (L1).",
    vascularization: "Intercostais inferiores, subcostal, lombares, circunflexa ilíaca profunda e epigástrica inferior.",
    action: "Comprime o conteúdo abdominal e tensiona a fáscia toracolombar.",
    surgical: ["Plano do bloqueio do transverso do abdome (TAP): entre ele e o oblíquo interno", "A fáscia transversal, na sua face profunda, é a camada que resta atrás do reto abaixo da linha arqueada"],
  },
  "rectus-abdominis": {
    summary: "Retos do abdome, um de cada lado da linha alba dentro da bainha dos retos, e piramidais, pequenos e inconstantes, à frente da sua parte inferior. O reto é o músculo carreador do retalho TRAM.",
    origin: "Crista e sínfise do púbis.",
    insertion: "Cartilagens costais 5–7 e processo xifoide.",
    innervation: "Ramos anteriores de T7–T12, que entram pela face profunda do músculo, a partir da sua borda lateral.",
    vascularization: "Dois pedículos dominantes que se anastomosam dentro do músculo: epigástrica superior (continuação da torácica interna) e epigástrica inferior (ramo da ilíaca externa, em geral a mais calibrosa). Classificação de Mathes-Nahai tipo III.",
    action: "Flexão do tronco; aumenta a pressão abdominal.",
    landmarks: ["Interseções tendíneas, em geral três: junto ao xifoide, na altura do umbigo e entre os dois", "Linha arqueada, entre o umbigo e o púbis: abaixo dela não há lâmina posterior da bainha"],
    surgical: ["TRAM pediculado: o músculo gira sobre a epigástrica superior", "As perfurantes periumbilicais, lateral e medial, sustentam a ilha de pele do TRAM e do DIEP", "A perda do músculo ou da bainha favorece fraqueza, abaulamento e hérnia da parede abdominal"],
  },
  "neck-muscles": {
    summary: "Esternocleidomastóideo e escalenos anterior, médio e posterior, cortados na altura em que o modelo termina, no pescoço.",
    origin: "Esternocleidomastóideo: manúbrio e terço medial da clavícula. Escalenos: processos transversos das vértebras cervicais.",
    insertion: "Esternocleidomastóideo: processo mastoide e linha nucal superior (fora do modelo). Escalenos anterior e médio: 1ª costela. Escaleno posterior: 2ª costela.",
    innervation: "Esternocleidomastóideo: nervo acessório (XI) e ramos de C2–C3. Escalenos: ramos anteriores dos nervos cervicais.",
    action: "Rotação e inclinação da cabeça e do pescoço; os escalenos elevam as duas primeiras costelas na inspiração.",
    landmarks: ["O plexo braquial e a artéria subclávia passam entre os escalenos anterior e médio", "A veia subclávia passa à frente do escaleno anterior"],
    surgical: ["Limite cranial e medial do ápice da axila (nível III de Berg) na dissecção em direção à fossa supraclavicular"],
  },
  "serratus-posterior": {
    summary: "Serráteis posteriores superior e inferior, músculos respiratórios finos profundos aos romboides e ao GD.",
    origin: "Superior: C7–T3. Inferior: T11–L2.",
    insertion: "Superior: costelas 2–5. Inferior: costelas 9–12.",
    innervation: "Nervos intercostais correspondentes.",
    landmarks: ["O inferior fica logo profundo ao GD na região lombar: não incluí-lo no retalho"],
  },
  "intercostal-muscles": {
    summary: "Músculos intercostais externos, internos e íntimos, que ocupam os espaços intercostais.",
    innervation: "Nervos intercostais.",
    vascularization: "Artérias intercostais anteriores (da torácica interna) e posteriores (da aorta).",
    landmarks: ["O feixe intercostal (veia, artéria, nervo) corre no sulco costal entre intercostais internos e íntimos"],
  },
  "contralateral-pectoral": { summary: "Peitorais maior e menor do lado contralateral, para referência de simetria." },
  "contralateral-superficial-muscles": {
    summary: "Músculos superficiais do outro lado do tronco e do braço (grande dorsal, trapézio, deltoide e oblíquo externo), para orientação e simetria. São a imagem espelhada dos músculos do lado operado, com menos detalhe.",
  },
  "contralateral-deep-muscles": {
    summary: "Músculos profundos do outro lado (cintura escapular, braço, serráteis, parede abdominal e pescoço), para orientação e simetria. São a imagem espelhada dos músculos do lado operado, com menos detalhe.",
  },
  "pectoral-fascia": {
    summary: "Fáscia que recobre a face anterior do peitoral maior. Presa à clavícula e ao esterno, continua lateralmente com a fáscia axilar.",
    surgical: ["A glândula mamária repousa sobre ela, separada pelo espaço retromamário", "Muitos protocolos de mastectomia a retiram junto com a peça"],
  },
  "clavipectoral-fascia": {
    summary: "Fáscia atrás do peitoral maior: envolve o subclávio, desce até o peitoral menor, envolve-o e continua até a fáscia axilar como ligamento suspensor da axila.",
    landmarks: ["Entre o subclávio e o peitoral menor é perfurada pela veia cefálica, pela artéria toracoacromial e pelo nervo peitoral lateral"],
    surgical: ["Parede posterior do espaço de Rotter, com o peitoral menor", "Aberta junto à borda lateral do peitoral menor, dá acesso à axila e à veia axilar"],
  },
  "thoracolumbar-fascia": {
    summary: "Fáscia toracolombar com lâminas anterior, média e posterior; a lâmina posterior dá origem à aponeurose do GD.",
    surgical: ["Limite inferomedial da colheita do GD; incisar a aponeurose junto às origens para liberar o músculo"],
  },
  "deltoid-fascia": { summary: "Fáscia que recobre o deltoide, contínua com a fáscia peitoral e a braquial." },
  "abdominal-fascia": {
    summary: "Fáscia de revestimento do abdome, linha alba e ligamentos inguinais.",
    landmarks: ["Linha alba: do processo xifoide à sínfise púbica, mais larga acima do umbigo", "Ligamento inguinal: da espinha ilíaca anterossuperior ao tubérculo púbico"],
    surgical: ["Na abdominoplastia e no TRAM o retalho de pele e gordura é descolado logo acima desta fáscia", "A linha alba é a referência para repor o umbigo na linha média"],
  },
  "contralateral-fasciae": { summary: "Fáscias peitoral, clavipeitoral, deltoidea e toracolombar do outro lado: imagem espelhada das do lado operado." },
  "axillary-vessels": {
    summary: "Artéria e veia axilares: eixo vascular da axila, da borda lateral da 1ª costela à borda inferior do redondo maior.",
    course: "A artéria é dividida pelo peitoral menor em três partes: 1ª (medial) — torácica superior; 2ª (posterior) — toracoacromial e torácica lateral; 3ª (lateral) — subescapular e circunflexas anterior e posterior do úmero. A veia situa-se anteromedialmente à artéria.",
    branches: "Torácica superior, toracoacromial, torácica lateral, subescapular, circunflexas do úmero.",
    landmarks: ["A veia axilar é o limite superior da linfadenectomia axilar (níveis I–II)"],
    surgical: ["Dissecar abaixo da veia axilar, de lateral para medial, preservando o pedículo toracodorsal e o nervo torácico longo"],
  },
  "subclavian-vessels": {
    summary: "Artéria e veia subclávias, que se continuam como axilares na borda lateral da 1ª costela.",
    branches: "Artéria: vertebral, torácica interna, tronco tireocervical, tronco costocervical, dorsal da escápula.",
  },
  "thoracoacromial-vessels": {
    summary: "Tronco curto da 2ª parte da artéria axilar que perfura a fáscia clavipeitoral.",
    branches: "Peitoral (entre os peitorais), deltoideo, acromial e clavicular.",
    surgical: ["Ramo peitoral é o pedículo dominante do peitoral maior", "Encontrado no espaço interpeitoral (Rotter) com o nervo peitoral lateral"],
  },
  "lateral-thoracic-vessels": {
    summary: "Artéria torácica lateral (2ª parte da axilar) e veia correspondente, descendo ao longo da borda lateral do peitoral menor sobre o serrátil.",
    course: "Supre serrátil anterior, peitorais e a porção lateral da mama (ramos mamários laterais).",
    surgical: ["Contribui para a irrigação do quadrante lateral da mama; ligada na linfadenectomia de nível I"],
  },
  "subscapular-vessels": {
    summary: "Artéria subescapular, maior ramo da axilar (3ª parte), e veia correspondente; bifurcam-se em circunflexa da escápula e toracodorsal.",
    course: "Desce pela borda lateral do subescapular. A circunflexa da escápula passa pelo espaço triangular para o dorso.",
    surgical: ["Eixo subescapular permite retalhos quiméricos (GD, serrátil, escapular, paraescapular) com pedículo único"],
  },
  "thoracodorsal-vessels": {
    summary: "Pedículo dominante do grande dorsal: continuação da subescapular após a origem da circunflexa da escápula.",
    course: "Desce sobre o subescapular e o redondo maior, acompanhado do nervo toracodorsal, e entra na face profunda do GD cerca de 8–10 cm abaixo da axila. Emite o ramo para o serrátil anterior antes do hilo.",
    branches: "Ramo para o serrátil anterior; no hilo, ramos lateral (descendente, paralelo à borda anterior) e medial (transverso).",
    landmarks: ["Comprimento do pedículo: ~8–12 cm", "Calibre arterial: ~1,5–3 mm; veia: ~3–4 mm"],
    surgical: ["Isolar o pedículo até a origem da circunflexa da escápula aumenta o arco de rotação", "Ligar o ramo do serrátil só após confirmar a patência do tronco toracodorsal", "Evitar tração e torção ao tunelizar pela axila"],
  },
  "circumflex-humeral-vessels": {
    summary: "Artérias circunflexas anterior e posterior do úmero (3ª parte da axilar) e veias correspondentes.",
    course: "A posterior acompanha o nervo axilar pelo espaço quadrangular; a anterior contorna o colo cirúrgico anteriormente.",
  },
  "brachial-vessels": {
    summary: "Artéria braquial (continuação da axilar abaixo do redondo maior), artéria braquial profunda e veias superficiais (cefálica, basílica) e braquiais.",
    landmarks: ["Veia cefálica no sulco deltopeitoral; basílica perfura a fáscia no meio do braço"],
  },
  "internal-thoracic-vessels": {
    summary: "Artéria e veia torácicas internas, ~1–2 cm lateral ao esterno, profundas às cartilagens costais.",
    branches: "Perfurantes mamárias mediais (2º–4º espaços), intercostais anteriores, musculofrênica e epigástrica superior.",
    surgical: ["Principal fonte arterial da mama (~60%) via perfurantes mediais", "Vasos receptores para retalhos livres (DIEP)", "Linfonodos paraesternais acompanham os vasos"],
  },
  "intercostal-vessels": {
    summary: "Vasos intercostais anteriores e posteriores e subcostais, no sulco costal.",
    surgical: ["Perfurantes laterais irrigam a porção lateral da mama e o GD (retalhos baseados em perfurantes intercostais)"],
  },
  "scapular-cervical-vessels": {
    summary: "Artérias supraescapular, dorsal da escápula e cervical transversa (e veias), que formam a anastomose periescapular.",
    surgical: ["A anastomose periescapular pode manter o fluxo distal se a axilar for obstruída"],
  },
  "epigastric-vessels": {
    summary: "Artérias e veias epigástricas superiores, inferiores e superficiais e vasos ilíacos externos, de onde saem as inferiores. São a base dos retalhos do abdome.",
    course: "A epigástrica superior é o ramo terminal da torácica interna: entra na bainha do reto atrás da 7ª cartilagem costal e desce na face profunda do músculo. A inferior nasce da ilíaca externa logo acima do ligamento inguinal, sobe entre o peritônio e a fáscia transversal e entra na bainha junto à linha arqueada. As duas se anastomosam no músculo, acima do umbigo.",
    branches: "Perfurantes musculocutâneas, mais numerosas e calibrosas em torno do umbigo; ramo cremastérico e ramo púbico da inferior.",
    surgical: ["TRAM pediculado: nutrido pela epigástrica superior, que recebe o fluxo pelas anastomoses dentro do músculo", "TRAM livre e DIEP: epigástrica inferior profunda, com vasos torácicos internos ou toracodorsais como receptores", "A epigástrica superficial corre no subcutâneo do abdome inferior: base do retalho SIEA e reserva de drenagem venosa"],
  },
  "contralateral-vessels": { summary: "Vasos e linfonodos do outro lado (axila, braço, parede torácica e abdome), para orientação e simetria. São a imagem espelhada dos do lado operado, com menos detalhe." },
  "thoracodorsal-nerve": {
    summary: "Nervo motor do grande dorsal.",
    course: "Origina-se do fascículo posterior (C6–C8), cruza a axila posterior e desce com os vasos toracodorsais, lateral a eles, até o hilo do GD.",
    innervation: "Grande dorsal.",
    surgical: ["Identificado na linfadenectomia axilar junto ao pedículo; preservá-lo", "Secção opcional no retalho de GD para reduzir animação"],
  },
  "long-thoracic-nerve": {
    summary: "Nervo motor do serrátil anterior (nervo de Bell).",
    course: "Raízes C5–C7; desce posterior ao plexo braquial e percorre a face superficial do serrátil anterior, na linha axilar média ou logo atrás dela, aderido à fáscia.",
    landmarks: ["Fica atrás da artéria torácica lateral e à frente do pedículo toracodorsal", "No modelo o trajeto foi corrigido: na fonte ele corria 2,5 a 4,5 cm à frente da linha axilar média"],
    innervation: "Serrátil anterior.",
    surgical: ["Lesão causa escápula alada", "Na axila, fica medial e profundo; identificá-lo junto à parede torácica antes de dissecar o tecido linfonodal"],
  },
  "pectoral-nerves": {
    summary: "Nervos peitorais medial (do fascículo medial, C8–T1) e lateral (do fascículo lateral, C5–C7).",
    course: "O lateral perfura a fáscia clavipeitoral com os vasos toracoacromiais; o medial perfura o peitoral menor ou passa pela sua borda lateral.",
    innervation: "Peitoral maior e menor.",
    surgical: ["Preservá-los na dissecção do espaço de Rotter e no nível II evita atrofia do peitoral maior"],
  },
  "intercostobrachial-nerve": {
    summary: "Ramo cutâneo lateral do 2º nervo intercostal (T2) que cruza a axila até a face medial do braço.",
    course: "Emerge no 2º espaço intercostal, na linha axilar média, e atravessa a gordura axilar transversalmente, abaixo da veia axilar.",
    innervation: "Sensibilidade da axila e face medial/posterior do braço.",
    surgical: ["Frequentemente sacrificado na linfadenectomia: causa hipoestesia na face medial do braço"],
  },
  "intercostal-nerves": {
    summary: "Nervos intercostais (ramos anteriores torácicos) com ramos cutâneos laterais e anteriores.",
    surgical: ["Ramo cutâneo lateral do 4º nervo intercostal é a principal inervação sensitiva do complexo areolopapilar"],
  },
  "brachial-plexus": {
    summary: "Plexo braquial (C5–T1): raízes, troncos (superior, médio, inferior), divisões e fascículos (lateral, medial, posterior) ao redor da artéria axilar.",
    branches: "Fascículo posterior: toracodorsal, subescapulares, axilar, radial. Lateral: peitoral lateral, musculocutâneo. Medial: peitoral medial, ulnar, cutâneos mediais. Mediano: dos fascículos lateral e medial.",
    landmarks: ["Fascículos nomeados pela posição em relação à 2ª parte da artéria axilar"],
    surgical: ["Nível III da axila está próximo ao plexo: dissecção cuidadosa com tração mínima"],
  },
  "arm-nerves": {
    summary: "Ramos terminais do plexo braquial para o membro superior: axilar, radial, mediano, ulnar e musculocutâneo.",
    course: "Axilar: contorna o colo cirúrgico do úmero, por trás, e chega à face profunda do deltoide. Musculocutâneo: perfura o coracobraquial e segue entre o bíceps e o braquial. Mediano: desce medial ao bíceps, com os vasos braquiais. Ulnar: passa atrás do epicôndilo medial. Radial: corre no sulco posterior do úmero, sob o tríceps.",
    landmarks: ["Axilar passa pelo espaço quadrangular com a circunflexa posterior do úmero, a cerca de 5 a 6 cm da borda do acrômio", "Musculocutâneo entra no coracobraquial 3 a 8 cm abaixo do processo coracoide"],
    surgical: ["Afastamento do coracobraquial ou da cabeça curta do bíceps pode lesar o musculocutâneo", "Posição na mesa: abdução acima de 90° traciona o plexo; no cotovelo, o ulnar fica exposto à compressão e deve ser protegido"],
  },
  "contralateral-nerves": { summary: "Nervos do outro lado (plexo braquial, ramos para os músculos do ombro, nervos do braço e intercostais), para orientação e simetria. São a imagem espelhada dos do lado operado, com menos detalhe." },
  "axillary-lymph-nodes": {
    summary: "Linfonodos axilares (grupos anterior/peitoral, posterior/subescapular, lateral/umeral, central e apical), interpeitorais (Rotter) e paraesternais.",
    drainage: "Recebem ~75% da drenagem linfática da mama; os paraesternais drenam os quadrantes mediais.",
    landmarks: [
      "Anterior: ao longo dos vasos torácicos laterais, na borda do peitoral menor",
      "Posterior: ao longo dos vasos subescapulares e toracodorsais, sobre a parede posterior",
      "Lateral: atrás e medial à veia axilar, junto ao braço",
      "Central: na gordura atrás do peitoral menor; recebe os três anteriores",
      "Apical: ao longo da veia axilar, medial ao peitoral menor, até a primeira costela",
      "Níveis de Berg: I lateral, II posterior e III medial ao peitoral menor",
    ],
    surgical: ["Linfonodo sentinela geralmente no nível I (grupo anterior)", "Linfadenectomia clássica: níveis I e II, abaixo da veia axilar, preservando toracodorsal e torácico longo"],
  },
  skin: {
    summary: "Pele do tronco feminino, do pescoço à raiz das coxas, segmentada do Visible Human Female (NIH).",
    landmarks: ["O corpo escaneado termina no pescoço e nas coxas: ali a pele é fechada por uma face plana", "Os ossos, músculos e vasos vêm de outros modelos e foram ajustados para ficar dentro desta pele"],
    surgical: ["Ilha de pele do retalho de GD desenhada sobre o músculo, orientada nas linhas de tensão (transversal/oblíqua) para cicatriz no sutiã", "Sulco inframamário: referência para simetria e posicionamento do retalho"],
  },
  "arm-skin": {
    summary: "Pele dos dois braços e das mãos, contínua com a do tronco. No lado operado ela acompanha o braço nas posições cirúrgicas.",
    landmarks: ["Prega axilar anterior: borda inferior do peitoral maior", "Prega axilar posterior: grande dorsal e redondo maior", "Sulco deltopeitoral: trajeto da veia cefálica"],
    surgical: ["Na abdução a pele da axila se estica e o oco axilar se abre entre as duas pregas", "As faces internas da axila foram modeladas: no exame de origem o braço encosta no tórax e as duas aparecem fundidas", "Nas vistas de lado o braço em repouso fica oculto, para não cobrir a mama e a axila"],
  },
  "skin-closures": {
    summary: "Faces planas que fecham a pele onde o corpo escaneado termina (pescoço e coxas) ou onde o braço não é mostrado. São um recurso de desenho, como o corte de um manequim: não representam anatomia.",
  },
  breast: {
    summary: "Glândula mamária: lobos, ductos lactíferos principais e seios lactíferos convergindo para o mamilo.",
    vascularization: "Artéria torácica interna (perfurantes mediais, ~60%), torácica lateral (~30%), ramos peitorais da toracoacromial e intercostais laterais.",
    drainage: "Veias acompanhantes e plexo subareolar; linfa para axila (~75%) e cadeia paraesternal.",
    innervation: "Ramos cutâneos anteriores e laterais dos nervos intercostais T2–T6 (complexo areolopapilar principalmente T4).",
    landmarks: ["Estende-se da 2ª à 6ª costela, da borda esternal à linha axilar média", "Cauda axilar (de Spence) em direção à axila"],
  },
  "breast-fat": {
    summary: "Corpo adiposo da mama, que envolve o parênquima e dá o volume e contorno.",
    surgical: ["Plano pré-peitoral: posterior ao corpo adiposo, sobre a fáscia peitoral", "A espessura do retalho de mastectomia depende da camada subcutânea preservada"],
  },
  "breast-ligaments": {
    summary: "Ligamentos suspensores de Cooper: septos fibrosos da fáscia superficial até a pele e a fáscia peitoral.",
    surgical: ["Seu estiramento contribui para a ptose", "Retração por tumor produz a depressão cutânea (sinal da covinha)"],
  },
  "nipple-areola": {
    summary: "Complexo areolopapilar: mamilo, aréola e tubérculos de Montgomery. Na pele, a aréola é um círculo pintado em volta do mamilo; por baixo fica a placa de derme e músculo liso, visível nas vistas sem pele e nos cortes.",
    innervation: "Principalmente o ramo cutâneo lateral do 4º nervo intercostal.",
    landmarks: [
      "Geralmente no 4º espaço intercostal, na linha hemiclavicular (varia com a ptose)",
      "Neste modelo, em repouso: 5º espaço, a 11 cm da linha mediana. É a posição da mama real da doadora",
      "Com a forma da mama, o complexo muda de lugar e a aréola alarga; o mamilo quase não muda de tamanho",
    ],
    surgical: [
      "Os tubérculos de Montgomery são glândulas areolares: o relevo e o pigmento deles ajudam a reconhecer a borda real da aréola antes de marcar",
      "A borda da aréola é marcada com a pele esticada pelo areolótomo: solta, a aréola retrai",
    ],
  },
  // Estruturas esquemáticas (scripts/hybrid/build_breast_anatomy.py): traçadas pela literatura sobre marcos das malhas reais.
  "internal-thoracic-perforators": {
    summary: "Ramos perfurantes da artéria torácica interna que atravessam os espaços intercostais junto ao esterno e entram na mama pela borda medial (ramos mamários mediais). São a fonte arterial mais constante do complexo areolopapilar.",
    course: "Saem do tronco atrás das cartilagens costais, cruzam o 2º, o 3º e o 4º espaços intercostais ao lado da borda esternal, perfuram o peitoral maior e correm no subcutâneo, obliquamente para baixo e para fora, até as bordas superomedial e medial da aréola.",
    landmarks: ["O ramo do 2º espaço costuma ser o de maior calibre e chega à aréola por cima e por dentro", "São superficiais: no modelo foram traçados a 10 mm da pele na periferia e a 6 mm junto à aréola (valor de desenho, não medida)"],
    surgical: ["Base vascular dos pedículos superomedial (2º–3º espaços) e medial (3º–4º espaços)", "O pedículo superior depende do ramo do 2º espaço e do plexo subdérmico: por isso tolera mal subidas longas e afinamento excessivo", "Ficam na ponte dérmica e no subcutâneo: desepitelizar preserva, ressecar em espessura total junto ao esterno secciona"],
  },
  "lateral-mammary-branches": {
    summary: "Ramos mamários laterais da artéria torácica lateral: contornam a borda do peitoral maior e entram na mama pelo lado lateral.",
    course: "A torácica lateral desce sobre o serrátil anterior, junto à borda lateral do peitoral menor. Os ramos mamários contornam a borda inferolateral do peitoral maior e seguem no subcutâneo até a borda lateral da aréola.",
    surgical: ["Base vascular do pedículo lateral e contribuição dos pedículos central e inferior", "São seccionados na ressecção lateral das técnicas de pedículo medial e superomedial", "A fonte é inconstante: ver Variações"],
  },
  "intercostal-perforators": {
    summary: "Perfurantes das artérias intercostais anteriores do 4º ao 6º espaços: entram pela face profunda da mama e chegam ao mamilo acompanhando o septo horizontal.",
    course: "Atravessam o peitoral maior perto do meridiano da mama, entre o 4º espaço e o sulco inframamário, e seguem pelo septo de Würinger (camada caudal) até a região retroareolar.",
    landmarks: ["No modelo foram traçadas 1,5–2 cm medialmente ao meridiano (valor de desenho)", "A do 6º espaço entra logo acima do sulco inframamário"],
    surgical: ["Base vascular do pedículo inferior e do pedículo central (monte glandular)", "Por isso o pedículo inferior mantém base larga sobre a parede e não é descolado da fáscia peitoral", "São seccionadas quando a glândula é descolada da fáscia no polo inferior, como na ressecção em quilha do pedículo superior"],
  },
  "thoracoacromial-mammary-branch": {
    summary: "Ramo do ramo peitoral da artéria toracoacromial que atravessa o peitoral maior e alcança a mama pela face profunda, na camada cranial do septo horizontal.",
    course: "O ramo peitoral desce entre os peitorais. Na altura do 4º espaço intercostal, um ramo perfura o peitoral maior e corre sobre a face cranial do septo de Würinger até o mamilo, ao lado de um ramo da torácica lateral.",
    surgical: ["Contribui para o pedículo central e para pedículos superiores que mantêm a glândula sobre a fáscia", "É seccionado quando a glândula é descolada da fáscia peitoral no polo superior"],
  },
  "horizontal-septum": {
    summary: "Septo fibroso horizontal descrito por Würinger: sai da fáscia peitoral ao longo da 5ª costela e vai até o mamilo, separando a glândula em uma parte cranial e uma caudal. Conduz vasos e o principal nervo do mamilo.",
    origin: "Fáscia peitoral, ao longo da 5ª costela, de medial a lateral.",
    insertion: "Região retroareolar, na altura do meio do mamilo.",
    vascularization: "Camada cranial: ramo da toracoacromial e um ramo da torácica lateral. Camada caudal: perfurantes das intercostais anteriores (4º–6º espaços).",
    innervation: "O ramo profundo do ramo cutâneo lateral do 4º nervo intercostal acompanha o septo até o mamilo.",
    landmarks: ["Nas bordas medial e lateral, o septo se espessa e continua para cima como os ligamentos verticais", "Na ptose o mamilo desce e o septo deixa de ser horizontal: no modelo ele acompanha a forma da mama"],
    surgical: ["Base anatômica dos pedículos central e inferior e das técnicas baseadas no septo", "Serve de guia: dissecar acima ou abaixo dele preserva a camada vascular correspondente", "No modelo é uma lâmina lisa entre a 5ª costela e o mamilo; na dissecção é fina e irregular"],
  },
  "septum-ligaments": {
    summary: "Ligamentos verticais medial e lateral: continuação das bordas do septo horizontal para cima. Com o septo, formam a tipoia que suspende a glândula.",
    origin: "Medial: borda esternal, da 2ª à 5ª costela. Lateral: fáscia peitoral junto à borda lateral do peitoral menor.",
    insertion: "Pele das bordas medial e lateral da mama; o lateral continua com a fáscia axilar.",
    surgical: ["Definem os limites medial e lateral da mama", "Também conduzem vasos e nervos próprios (Würinger, 1998)", "No modelo acompanham os limites medidos do corpo adiposo; a espessura é de desenho"],
  },
  "inframammary-ligament": {
    summary: "Ligamento do sulco inframamário (Bayati e Seckel): faixa de tecido conjuntivo da parede torácica à derme profunda do sulco. Sua existência como ligamento verdadeiro é discutida.",
    origin: "Periósteo da 5ª costela medialmente; fáscia entre a 5ª e a 6ª costelas lateralmente.",
    insertion: "Derme profunda do sulco inframamário.",
    landmarks: ["No modelo foi traçado sobre o sulco medido na pele, que nesta doadora fica na altura da 7ª costela"],
    surgical: ["Fixa o sulco: é o ponto que não desce na ptose", "Rompê-lo na dissecção inferior da loja pode produzir a deformidade em dupla bolha", "As incisões horizontais do T invertido ficam sobre ele"],
  },
  "fourth-intercostal-lateral-branch": {
    summary: "Ramo cutâneo lateral do 4º nervo intercostal: principal inervação sensitiva do mamilo e da aréola.",
    course: "Emerge no 4º espaço intercostal perto da linha axilar média e perfura o serrátil anterior. O ramo profundo corre na fáscia peitoral até o meio da mama, vira para a frente e chega ao mamilo por trás, junto ao septo horizontal. Em uma minoria, o trajeto é superficial, pelo subcutâneo, até a borda lateral da aréola.",
    innervation: "Mamilo, aréola e pele lateral da mama.",
    surgical: ["Ressecções laterais e profundas junto à fáscia, na altura do 4º espaço, colocam o ramo profundo em risco", "Pedículos de espessura total com base na parede (inferior, central) tendem a preservá-lo", "Deixar uma camada de tecido sobre a fáscia peitoral protege o trajeto"],
  },
  "lateral-cutaneous-branches": {
    summary: "Ramos cutâneos laterais do 3º e do 5º nervos intercostais: sensibilidade da pele lateral da mama, com contribuição ao complexo areolopapilar.",
    course: "Emergem perto da linha axilar média, perfuram o serrátil anterior e seguem para a frente no subcutâneo.",
    surgical: ["Somam-se ao ramo do 4º intercostal: a sensibilidade do complexo areolopapilar não depende de um único nervo"],
  },
  "anterior-cutaneous-branches": {
    summary: "Ramos cutâneos anteriores do 3º ao 5º nervos intercostais: sensibilidade da pele medial da mama e da borda medial da aréola.",
    course: "Emergem junto ao esterno, perto dos perfurantes da torácica interna, e correm superficialmente no subcutâneo para lateral, até a borda medial da aréola.",
    surgical: ["Preservados nos pedículos medial e superomedial", "Por serem superficiais, ficam na ponte dérmica desepitelizada"],
  },
  "contralateral-breast": { summary: "Mama contralateral (tecido adiposo, glândula e complexo areolopapilar) para referência de simetria." },
  "chest-wall": {
    summary: "Costelas, esterno (manúbrio, corpo, processo xifoide), coluna de C3 ao cóccix e sacro.",
    landmarks: ["Ângulo de Louis (junção manúbrio-esternal) marca a 2ª cartilagem costal", "Ponta da escápula ao nível de T7–T8"],
  },
  "costal-cartilages": { summary: "Cartilagens costais que unem as costelas ao esterno; os vasos torácicos internos correm profundamente a elas." },
  axilla: {
    summary: "Escápula, clavícula e úmero: esqueleto da cintura escapular e limites ósseos da axila.",
    landmarks: ["Ângulo inferior da escápula: referência superior do GD", "Processo coracoide: inserção do peitoral menor e origem do coracobraquial/bíceps curto", "Sulco intertubercular: inserções do GD, redondo maior e peitoral maior"],
  },
  "forearm-bones": { summary: "Rádio e ulna, que dão sequência ao braço dentro da pele. O modelo não traz os ossos da mão." },
  "iliac-crest": {
    summary: "Ossos do quadril com as cristas ilíacas.",
    landmarks: ["Terço posterior da crista: origem do GD e limite inferior da colheita"],
  },
};

// Schematic vessels and nerves: the length of every branch at rest and in each breast state (the map carries the centre
// line, the calibre is kept), measured by build_breast_anatomy.py.
const mm = (value: number) => Math.round(value).toLocaleString("pt-BR");
const diameter = (radiusMm: number) => ((2 * radiusMm) / 1.35).toLocaleString("pt-BR", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
for (const mesh of anatomy.meshes) {
  const entry = tubeLengths[mesh.name];
  const detail = anatomyDetails[mesh.structure];
  if (!entry || !detail) continue;
  const states = [`sem ptose ${mm(entry.lengths.rest)}`, ...breastStates.filter((state) => entry.lengths[state.id]).map((state) => `${state.short} ${mm(entry.lengths[state.id])}`)];
  detail.landmarks = [
    ...(detail.landmarks ?? []),
    `${mesh.sourceName}: ${states.join(" · ")} mm da origem ao fim; calibre de desenho Ø ${diameter(entry.radiusMm[0])} → ${diameter(entry.radiusMm[1])} mm, o mesmo em todas as formas da mama`,
  ];
}
