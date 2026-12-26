/**
 * Ficha de cada marco (docs/plano-revisao-modelos.md, 3.3): nome em latim e em inglês, como achar e por que importa.
 *
 * Nomes em latim da Terminologia Anatomica (2ª edição); os que ela não tem ficam sem latim. O texto é anatomia descritiva
 * clássica, conferida nas fontes citadas, e deve ser revisto por especialista antes de uso formal. O que é medido no
 * modelo (profundidade, nível vertebral, conferência com a literatura) não está aqui: vem de
 * scripts/hybrid/build_landmark_cards.py (src/data/landmarkCards.json).
 */
export type LandmarkDetail = {
  /** Terminologia Anatomica; ausente quando o termo é só clínico */
  latin?: string;
  english: string;
  /** como achar no paciente */
  find: string;
  /** por que importa */
  matters: string;
  refs: LandmarkReferenceId[];
};

export const landmarkReferences = {
  ta2: { label: "Terminologia Anatomica, 2ª ed. (FIPAT)", url: "https://fipat.library.dal.ca/TA2" },
  "sp-umero": { label: "StatPearls, úmero", url: "https://pubmed.ncbi.nlm.nih.gov/30521242/" },
  "sp-axilar": { label: "StatPearls, nervo axilar", url: "https://pubmed.ncbi.nlm.nih.gov/29630264" },
  "sp-escapula": { label: "StatPearls, escápula", url: "https://www.ncbi.nlm.nih.gov/books/NBK531475/" },
  "sp-clavicula": { label: "StatPearls, clavícula", url: "https://pubmed.ncbi.nlm.nih.gov/30252246/" },
  "sp-louis": { label: "StatPearls, ângulo de Louis", url: "https://www.ncbi.nlm.nih.gov/books/NBK459336/" },
  "sp-xifoide": { label: "StatPearls, processo xifoide", url: "https://www.ncbi.nlm.nih.gov/books/NBK526082/" },
  "sp-costelas": { label: "StatPearls, costelas", url: "https://www.ncbi.nlm.nih.gov/books/NBK538328/" },
  "sp-interescaleno": { label: "StatPearls, triângulo interescaleno", url: "https://www.ncbi.nlm.nih.gov/books/NBK544222/" },
  "kh-umero": { label: "Kenhub, úmero", url: "https://www.kenhub.com/en/library/anatomy/the-humerus" },
  "kh-escapula": { label: "Kenhub, escápula", url: "https://www.kenhub.com/en/library/anatomy/scapula" },
  "kh-clavicula": { label: "Kenhub, clavícula", url: "https://www.kenhub.com/en/library/anatomy/the-clavicle" },
  "kh-crista": { label: "Kenhub, crista ilíaca", url: "https://www.kenhub.com/en/library/anatomy/iliac-crest" },
  "el-escapula": { label: "Complete Anatomy, escápula", url: "https://www.elsevier.com/resources/anatomy/skeletal-system/appendicular-skeleton/scapula/23344" },
  "el-sulco": { label: "Complete Anatomy, sulco intertubercular", url: "https://www.elsevier.com/resources/anatomy/skeletal-system/appendicular-skeleton/intertubercular-sulcus/24211" },
  "el-esterno": { label: "Complete Anatomy, esterno", url: "https://www.elsevier.com/resources/anatomy/skeletal-system/axial-skeleton/sternum/16892" },
  "uams-torax": { label: "UAMS, ossos do tórax", url: "https://medicine.uams.edu/neuroscience/education/medical-school-courses/human-structure-module/anatomy-tables/bone-tables/bones-of-the-thorax/" },
  "supraescapular-2014": { label: "Forame supraescapular em 106 ombros (KSSTA, 2014)", url: "https://link.springer.com/article/10.1007/s00167-014-2937-1" },
  "espinoglenoidal-1998": { label: "Ligamento espinoglenoidal e nervo supraescapular (1998)", url: "https://pubmed.ncbi.nlm.nih.gov/9658348/" },
  "coluna-marcos": { label: "Marcos da coluna em 60 pacientes (J Anat, 2007)", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC2100271" },
  "t7-revisao": { label: "Níveis dos marcos do dorso, revisão (tabela)", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC2647093/table/tbl2" },
  "crista-l4": { label: "Nível da crista ilíaca, meta-análise", url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC6493207" },
  "peitoral-medial": { label: "Nervo peitoral medial em 35 plexos", url: "https://www.qxmd.com/r/25177552" },
  "gd-hilo": { label: "Tobin 1981 e Bartlett 1981, em revisão de tese", url: "https://cuir.car.chula.ac.th/bitstream/123456789/67535/3/Samang_wa_ch2_p.pdf" },
} as const;
export type LandmarkReferenceId = keyof typeof landmarkReferences;

const rib = (number: number, latin: string, english: string, find: string, matters: string): [string, LandmarkDetail] => [
  `costela.${number}`,
  { latin, english, find, matters, refs: ["ta2", "sp-costelas", "sp-louis"] },
];

export const landmarkDetails: Record<string, LandmarkDetail> = {
  // ---- úmero ----------------------------------------------------------------------------------------------------------
  "umero.epicondilo-medial": {
    latin: "Epicondylus medialis humeri",
    english: "Medial epicondyle of humerus",
    find: "Saliência óssea na face medial do cotovelo, a mais evidente das duas. Atrás dela sente-se o nervo ulnar rolar no sulco.",
    matters: "Origem comum dos flexores do antebraço. O nervo ulnar é superficial ali: proteja-o de apoios no posicionamento em decúbito.",
    refs: ["ta2", "sp-umero"],
  },
  "umero.epicondilo-lateral": {
    latin: "Epicondylus lateralis humeri",
    english: "Lateral epicondyle of humerus",
    find: "Face lateral do cotovelo, melhor com ele semifletido, logo acima da cabeça do rádio.",
    matters: "Origem comum dos extensores do antebraço.",
    refs: ["ta2", "sp-umero"],
  },
  "umero.colo-anatomico": {
    latin: "Collum anatomicum humeri",
    english: "Anatomical neck of humerus",
    find: "Não é palpável: é o sulco que separa a cabeça dos tubérculos.",
    matters: "Linha de inserção da cápsula do ombro.",
    refs: ["ta2", "sp-umero"],
  },
  "umero.tuberculo-maior": {
    latin: "Tuberculum majus humeri",
    english: "Greater tubercle of humerus",
    find: "Logo abaixo da borda lateral do acrômio, através do deltoide, com o braço ao lado do corpo. É o ponto ósseo mais lateral do ombro.",
    matters: "Inserções do supraespinal, do infraespinal e do redondo menor.",
    refs: ["ta2", "kh-umero"],
  },
  "umero.tuberosidade-deltoidea": {
    latin: "Tuberositas deltoidea humeri",
    english: "Deltoid tuberosity of humerus",
    find: "Face lateral do braço, na ponta do V do deltoide contraído, perto do meio do úmero.",
    matters: "Inserção do deltoide. O nervo radial cruza a face posterior do úmero perto desta altura.",
    refs: ["ta2", "sp-umero"],
  },
  "umero.tuberculo-menor": {
    latin: "Tuberculum minus humeri",
    english: "Lesser tubercle of humerus",
    find: "Face anterior do ombro. Rode o braço para fora: ele passa sob o dedo, medial ao sulco intertubercular.",
    matters: "Inserção do subescapular.",
    refs: ["ta2", "kh-umero"],
  },
  "umero.crista-tuberculo-maior": {
    latin: "Crista tuberculi majoris; labium laterale",
    english: "Crest of greater tubercle; lateral lip",
    find: "Não é palpável isoladamente: fica sob o tendão do peitoral maior, que se sente na prega axilar anterior.",
    matters: "Inserção do peitoral maior. É a referência para desinserir ou reinserir o tendão.",
    refs: ["ta2", "kh-umero"],
  },
  "umero.sulco-radial": {
    latin: "Sulcus nervi radialis",
    english: "Radial groove; spiral groove",
    find: "Não é palpável: desce em espiral na face posterior do úmero, entre as cabeças lateral e medial do tríceps.",
    matters: "O nervo radial e os vasos braquiais profundos correm junto ao osso. É onde o nervo se lesa nas fraturas da diáfise.",
    refs: ["ta2", "sp-umero"],
  },
  "umero.colo-cirurgico": {
    latin: "Collum chirurgicum humeri",
    english: "Surgical neck of humerus",
    find: "Não é palpável: estreitamento logo abaixo dos tubérculos, cerca de 5 a 6 cm abaixo do acrômio.",
    matters: "Limite lateral do espaço quadrangular. O nervo axilar e os vasos circunflexos posteriores do úmero o contornam, e é um local frequente de fratura.",
    refs: ["ta2", "sp-axilar", "kh-umero"],
  },
  "umero.crista-tuberculo-menor": {
    latin: "Crista tuberculi minoris; labium mediale",
    english: "Crest of lesser tubercle; medial lip",
    find: "Não é palpável: fica no fundo da axila, sob o tendão do redondo maior.",
    matters: "Inserção do redondo maior, junto à do grande dorsal.",
    refs: ["ta2", "kh-umero"],
  },
  "umero.sulco-intertubercular": {
    latin: "Sulcus intertubercularis",
    english: "Intertubercular sulcus; bicipital groove",
    find: "Face anterior do ombro, entre os dois tubérculos, rodando o braço para dentro e para fora.",
    matters: "Leva o tendão da cabeça longa do bíceps. O grande dorsal insere-se no assoalho: é ali que se secciona o tendão do retalho quando se quer mais alcance.",
    refs: ["ta2", "kh-umero", "el-sulco"],
  },
  "umero.cabeca": {
    latin: "Caput humeri",
    english: "Head of humerus",
    find: "No fundo da axila, com o braço abduzido, sente-se o seu contorno.",
    matters: "Articula-se com a cavidade glenoidal.",
    refs: ["ta2", "sp-umero"],
  },
  // ---- escápula --------------------------------------------------------------------------------------------------------
  "escapula.espinha": {
    latin: "Spina scapulae",
    english: "Spine of scapula",
    find: "Siga com os dedos a crista transversal do dorso, do acrômio até a margem medial. A raiz fica perto do processo espinhoso de T3.",
    matters: "Separa as fossas supraespinal e infraespinal. É limite de referência no desenho dos retalhos do dorso.",
    refs: ["ta2", "el-escapula", "sp-escapula"],
  },
  "escapula.angulo-superior": {
    latin: "Angulus superior scapulae",
    english: "Superior angle of scapula",
    find: "Coberto pelo trapézio, à altura de T2, com o braço ao lado do corpo.",
    matters: "Inserção do levantador da escápula.",
    refs: ["ta2", "el-escapula"],
  },
  "escapula.margem-lateral": {
    latin: "Margo lateralis scapulae",
    english: "Lateral border of scapula",
    find: "Sente-se em profundidade na prega axilar posterior, com o paciente relaxado, coberta pelos redondos e pelo grande dorsal.",
    matters: "Os vasos circunflexos da escápula a contornam no espaço triangular: base dos retalhos escapular e paraescapular.",
    refs: ["ta2", "kh-escapula"],
  },
  "escapula.tuberculo-infraglenoidal": {
    latin: "Tuberculum infraglenoidale",
    english: "Infraglenoid tubercle",
    find: "Não é palpável: fica logo abaixo da cavidade glenoidal.",
    matters: "Origem da cabeça longa do tríceps, que separa os espaços triangular e quadrangular.",
    refs: ["ta2", "kh-escapula"],
  },
  "escapula.margem-medial": {
    latin: "Margo medialis scapulae",
    english: "Medial border of scapula",
    find: "Peça a mão nas costas: a margem se destaca do tórax e pode ser seguida até o ângulo inferior.",
    matters: "Inserção dos romboides e do serrátil anterior. Quando se afasta do tórax ao empurrar a parede, pense em lesão do nervo torácico longo (escápula alada).",
    refs: ["ta2", "sp-escapula"],
  },
  "escapula.angulo-inferior": {
    latin: "Angulus inferior scapulae",
    english: "Inferior angle of scapula",
    find: "Ponta inferior da escápula, em geral no nível de T7 com o braço ao lado do corpo. Desloca-se para o lado quando o braço sobe.",
    matters: "A borda superior do grande dorsal passa sobre ele: é ponto de partida da marcação do retalho e da contagem das vértebras.",
    refs: ["ta2", "el-escapula", "t7-revisao"],
  },
  "escapula.tuberculo-supraglenoidal": {
    latin: "Tuberculum supraglenoidale",
    english: "Supraglenoid tubercle",
    find: "Não é palpável: fica no polo superior da glenoide, dentro da articulação.",
    matters: "Origem da cabeça longa do bíceps.",
    refs: ["ta2", "kh-escapula"],
  },
  "escapula.glenoide": {
    latin: "Cavitas glenoidalis",
    english: "Glenoid cavity",
    find: "Não é palpável.",
    matters: "Face articular do ombro, rasa: a estabilidade depende do lábio, da cápsula e dos músculos do manguito.",
    refs: ["ta2", "kh-escapula"],
  },
  "escapula.tuberculo-deltoideo": {
    latin: "Tuberculum deltoideum",
    english: "Deltoid tubercle of spine of scapula",
    find: "Espessamento na parte medial da crista da espinha.",
    matters: "Onde se insere a parte ascendente do trapézio e começa a origem espinal do deltoide.",
    refs: ["ta2", "kh-escapula"],
  },
  "escapula.incisura": {
    latin: "Incisura scapulae",
    english: "Suprascapular notch",
    find: "Não é palpável: na margem superior, medial à base do coracoide.",
    matters: "O nervo supraescapular passa sob o ligamento transverso superior; a artéria costuma passar por cima. Ponto de bloqueio e de compressão do nervo.",
    refs: ["ta2", "supraescapular-2014"],
  },
  "escapula.coracoide": {
    latin: "Processus coracoideus",
    english: "Coracoid process",
    find: "Pressione fundo logo abaixo da clavícula, na borda lateral do triângulo deltopeitoral.",
    matters: "Inserção do peitoral menor, que define os níveis de Berg. O plexo braquial e os vasos axilares passam inferomedialmente a ele.",
    refs: ["ta2", "el-escapula"],
  },
  "escapula.fossa-subescapular": {
    latin: "Fossa subscapularis",
    english: "Subscapular fossa",
    find: "Não é palpável: face da escápula voltada para as costelas.",
    matters: "Origem do subescapular, que forma a parede posterior da axila e o leito do nervo toracodorsal no alto.",
    refs: ["ta2", "sp-escapula"],
  },
  "escapula.margem-superior": {
    latin: "Margo superior scapulae",
    english: "Superior border of scapula",
    find: "Coberta pelo trapézio e pelo supraespinal.",
    matters: "Nela ficam a incisura da escápula e, perto dela, a origem do omo-hióideo.",
    refs: ["ta2", "kh-escapula"],
  },
  "escapula.angulo-acromio": {
    latin: "Angulus acromii",
    english: "Acromial angle",
    find: "Canto ósseo posterior do ombro, onde a crista da espinha dobra para a frente e vira a borda lateral do acrômio.",
    matters: "Ponto fixo para medir o braço e para localizar, abaixo dele, o espaço quadrangular.",
    refs: ["ta2", "sp-escapula"],
  },
  "escapula.fossa-supraespinal": {
    latin: "Fossa supraspinata",
    english: "Supraspinous fossa",
    find: "Depressão acima da espinha, sob o trapézio.",
    matters: "Origem do supraespinal. O nervo supraescapular corre no seu fundo.",
    refs: ["ta2", "kh-escapula"],
  },
  "escapula.colo": {
    latin: "Collum scapulae",
    english: "Neck of scapula",
    find: "Não é palpável: estreitamento atrás da glenoide.",
    matters: "Liga a glenoide ao corpo da escápula. O nervo supraescapular passa atrás dele, na incisura espinoglenoidal.",
    refs: ["ta2", "kh-escapula"],
  },
  "escapula.acromio": {
    latin: "Acromion",
    english: "Acromion",
    find: "Ponto mais alto do ombro: siga a clavícula para o lado, ou a espinha da escápula para a frente.",
    matters: "Referência do nervo axilar, que cruza o deltoide poucos centímetros abaixo dele.",
    refs: ["ta2", "sp-escapula", "sp-axilar"],
  },
  "escapula.incisura-espinoglenoidal": {
    english: "Spinoglenoid notch",
    find: "Não é palpável: lateral à raiz da espinha, entre ela e o colo da escápula. É um termo clínico.",
    matters: "O nervo supraescapular a contorna para chegar ao infraespinal. A compressão ali atrofia só esse músculo.",
    refs: ["espinoglenoidal-1998", "kh-escapula"],
  },
  "escapula.fossa-infraespinal": {
    latin: "Fossa infraspinata",
    english: "Infraspinous fossa",
    find: "Superfície plana abaixo da espinha, coberta pelo infraespinal e pela fáscia.",
    matters: "Origem do infraespinal. O retalho escapular é levantado sobre a fáscia que o cobre.",
    refs: ["ta2", "kh-escapula"],
  },
  // ---- clavícula -------------------------------------------------------------------------------------------------------
  "clavicula.tuberculo-conoide": {
    latin: "Tuberculum conoideum",
    english: "Conoid tubercle",
    find: "Não é palpável: face inferior da clavícula, a cerca de 4,5 cm da extremidade acromial.",
    matters: "Fixação do ligamento conoide.",
    refs: ["ta2", "sp-clavicula", "kh-clavicula"],
  },
  "clavicula.extremidade-acromial": {
    latin: "Extremitas acromialis claviculae",
    english: "Acromial end of clavicle",
    find: "Siga a clavícula para o lado até o pequeno degrau da articulação acromioclavicular.",
    matters: "Limite lateral da clavícula, útil para marcar a linha hemiclavicular.",
    refs: ["ta2", "kh-clavicula"],
  },
  "clavicula.sulco-subclavio": {
    latin: "Sulcus musculi subclavii",
    english: "Subclavian groove; groove for subclavius",
    find: "Não é palpável: face inferior, no terço médio.",
    matters: "Inserção do subclávio, que separa a clavícula dos vasos subclávios e do plexo.",
    refs: ["ta2", "kh-clavicula"],
  },
  "clavicula.corpo": {
    latin: "Corpus claviculae",
    english: "Shaft of clavicle",
    find: "Subcutâneo em todo o comprimento.",
    matters: "Limite superior da mastectomia e da dissecção. O seu ponto médio dá a linha hemiclavicular, que serve de eixo para a mama.",
    refs: ["ta2", "kh-clavicula"],
  },
  "clavicula.impressao-costoclavicular": {
    latin: "Impressio ligamenti costoclavicularis",
    english: "Impression for costoclavicular ligament",
    find: "Não é palpável: face inferior, perto da extremidade esternal.",
    matters: "Fixação do ligamento costoclavicular, o principal estabilizador da articulação esternoclavicular.",
    refs: ["ta2", "sp-clavicula"],
  },
  "clavicula.linha-trapezoide": {
    latin: "Linea trapezoidea",
    english: "Trapezoid line",
    find: "Não é palpável: face inferior, lateral ao tubérculo conoide.",
    matters: "Fixação do ligamento trapezoide.",
    refs: ["ta2", "sp-clavicula", "kh-clavicula"],
  },
  "clavicula.extremidade-esternal": {
    latin: "Extremitas sternalis claviculae",
    english: "Sternal end of clavicle",
    find: "Saliência ao lado da incisura jugular. Move-se quando o paciente eleva o ombro.",
    matters: "Limita dos lados a incisura jugular, de onde partem as medidas da mama.",
    refs: ["ta2", "kh-clavicula"],
  },
  // ---- esterno ---------------------------------------------------------------------------------------------------------
  "esterno.incisura-clavicular": {
    latin: "Incisura clavicularis",
    english: "Clavicular notch",
    find: "Coberta pela extremidade esternal da clavícula.",
    matters: "Face do manúbrio na articulação esternoclavicular.",
    refs: ["ta2", "el-esterno"],
  },
  "esterno.incisuras-costais": {
    latin: "Incisurae costales",
    english: "Costal notches",
    find: "Bordas laterais do esterno: sente-se cada cartilagem chegar a ele, da 2ª para baixo.",
    matters: "Entre elas saem as perfurantes da torácica interna. As do 2º ao 4º espaço nutrem os pedículos superior e superomedial.",
    refs: ["ta2", "el-esterno"],
  },
  "esterno.angulo-esternal": {
    latin: "Angulus sterni",
    english: "Sternal angle; angle of Louis",
    find: "Desça o dedo da incisura jugular cerca de 5 cm até a crista transversal do esterno. Para o lado está a 2ª cartilagem costal.",
    matters: "Ponto de partida para contar costelas e espaços. Corresponde ao disco T4–T5.",
    refs: ["ta2", "sp-louis"],
  },
  "esterno.incisura-jugular": {
    latin: "Incisura jugularis",
    english: "Jugular notch; suprasternal notch",
    find: "Depressão na base do pescoço, entre as duas clavículas.",
    matters: "Origem da medida fúrcula–mamilo. Fica no nível de T2 a T3.",
    refs: ["ta2", "el-esterno"],
  },
  "esterno.xifoide": {
    latin: "Processus xiphoideus",
    english: "Tip of xiphoid process",
    find: "Siga o esterno para baixo até o ângulo entre as margens costais. A ponta é estreita e varia muito de forma.",
    matters: "Extremo superior da linha alba e da marcação do abdome. O túnel do TRAM passa ao lado dele.",
    refs: ["ta2", "sp-xifoide"],
  },
  // ---- quadril ---------------------------------------------------------------------------------------------------------
  "quadril.eias": {
    latin: "Spina iliaca anterior superior",
    english: "Anterior superior iliac spine",
    find: "Siga a crista ilíaca para a frente até a ponta. É a saliência óssea anterior da bacia.",
    matters: "Limite lateral da elipse do TRAM e do DIEP. O ligamento inguinal e o sartório partem dela, e o nervo cutâneo femoral lateral passa junto.",
    refs: ["ta2", "kh-crista"],
  },
  "quadril.tuberculo-iliaco": {
    latin: "Tuberculum iliacum",
    english: "Iliac tubercle; tuberculum of iliac crest",
    find: "Saliência no lábio externo da crista, cerca de 5 cm atrás da espinha ilíaca anterossuperior.",
    matters: "Ponto mais largo da bacia à palpação, usado nas linhas do abdome.",
    refs: ["ta2", "kh-crista"],
  },
  "quadril.eips": {
    latin: "Spina iliaca posterior superior",
    english: "Posterior superior iliac spine",
    find: "Sob a covinha da região sacral, no extremo posterior da crista.",
    matters: "A linha entre as duas passa em geral em S2, às vezes em S1. Perto dela começa a origem do grande dorsal na crista.",
    refs: ["ta2", "coluna-marcos", "kh-crista"],
  },
  "quadril.crista-iliaca": {
    latin: "Crista iliaca",
    english: "Iliac crest",
    find: "Apoie as mãos na cintura: a crista fica sob elas. O ponto mais alto corresponde a L4 ou ao disco L4–L5.",
    matters: "Origem do grande dorsal na parte posterior e inserção do oblíquo externo na anterior. Entre os dois fica o triângulo lombar.",
    refs: ["ta2", "crista-l4", "kh-crista"],
  },
  // ---- 6ª costela ------------------------------------------------------------------------------------------------------
  "costela6.angulo": {
    latin: "Angulus costae",
    english: "Angle of rib",
    find: "No dorso, lateral à musculatura paravertebral, onde a costela dobra para a frente.",
    matters: "Ponto mais posterior da costela e local usual do bloqueio intercostal.",
    refs: ["ta2", "uams-torax"],
  },
  "costela6.tuberculo": {
    latin: "Tuberculum costae",
    english: "Tubercle of rib",
    find: "Não é palpável: coberto pela musculatura paravertebral.",
    matters: "Articula-se com o processo transverso da vértebra de mesmo número.",
    refs: ["ta2", "sp-costelas", "uams-torax"],
  },
  "costela6.sulco-costal": {
    latin: "Sulcus costae",
    english: "Costal groove",
    find: "Não é palpável: face interna, junto à margem inferior da costela.",
    matters: "Abriga veia, artéria e nervo, de cima para baixo. Por isso a punção do espaço é feita rente à margem superior da costela de baixo.",
    refs: ["ta2", "uams-torax", "sp-costelas"],
  },
  "costela6.cabeca": {
    latin: "Caput costae",
    english: "Head of rib",
    find: "Não é palpável.",
    matters: "Articula-se com os corpos de T5 e T6 e com o disco entre eles.",
    refs: ["ta2", "sp-costelas"],
  },
  "costela6.colo": {
    latin: "Collum costae",
    english: "Neck of rib",
    find: "Não é palpável: entre a cabeça e o tubérculo.",
    matters: "Fica diante do processo transverso, preso a ele por ligamento.",
    refs: ["ta2", "sp-costelas"],
  },
  // ---- processos espinhosos --------------------------------------------------------------------------------------------
  "vertebra.t1-espinhoso": {
    latin: "Processus spinosus vertebrae thoracicae I",
    english: "Spinous process of T1",
    find: "Flexione o pescoço: C7 costuma ser a saliência mais alta e T1 vem logo abaixo, às vezes mais saliente.",
    matters: "Começo da contagem das vértebras torácicas.",
    refs: ["ta2", "t7-revisao"],
  },
  "vertebra.t3-espinhoso": {
    latin: "Processus spinosus vertebrae thoracicae III",
    english: "Spinous process of T3",
    find: "Na linha mediana, à altura da raiz da espinha da escápula, com os braços ao lado do corpo.",
    matters: "Confere a contagem feita a partir de C7.",
    refs: ["ta2", "t7-revisao"],
  },
  "vertebra.t7-espinhoso": {
    latin: "Processus spinosus vertebrae thoracicae VII",
    english: "Spinous process of T7",
    find: "Na linha mediana, à altura do ângulo inferior da escápula. A postura pode deslocar essa relação em um nível.",
    matters: "Início da origem vertebral do grande dorsal.",
    refs: ["ta2", "t7-revisao"],
  },
  "vertebra.t12-espinhoso": {
    latin: "Processus spinosus vertebrae thoracicae XII",
    english: "Spinous process of T12",
    find: "Conte para baixo a partir de T7, ou para cima a partir de L4, na altura das cristas ilíacas.",
    matters: "Limite inferior do trapézio, que cobre a parte alta do grande dorsal.",
    refs: ["ta2", "t7-revisao", "crista-l4"],
  },
  // ---- costelas --------------------------------------------------------------------------------------------------------
  "costela.1": {
    latin: "Costa prima [I]",
    english: "First rib",
    find: "Não é palpável no tórax: fica sob a clavícula. Por isso a contagem começa na 2ª.",
    matters: "Na borda lateral dela a artéria subclávia passa a se chamar axilar. O escaleno anterior separa a veia, na frente, da artéria e do plexo.",
    refs: ["ta2", "sp-interescaleno", "sp-louis"],
  },
  ...Object.fromEntries([
    rib(2, "Costa secunda [II]", "Second rib", "Ao lado do ângulo esternal. O ponto marcado aqui é o mais lateral, que fica dentro da axila.", "Primeira costela da contagem. Nível do topo habitual da mama."),
    rib(3, "Costa III", "Third rib", "Conte a partir da 2ª, junto ao esterno.", "O 2º e o 3º espaços são os acessos usuais aos vasos torácicos internos."),
    rib(4, "Costa IV", "Fourth rib", "Conte a partir da 2ª, junto ao esterno.", "Altura habitual do mamilo na mama sem ptose. A 4ª intercostal lateral é a principal inervação do complexo areolopapilar."),
    rib(5, "Costa V", "Fifth rib", "Conte a partir da 2ª, junto ao esterno.", "Do 4º ao 6º espaço saem os vasos do septo horizontal, que nutrem o pedículo inferior."),
    rib(6, "Costa VI", "Sixth rib", "Conte a partir da 2ª. Na lateral é palpável abaixo da axila.", "Altura mais comum do sulco inframamário."),
    rib(7, "Costa VII", "Seventh rib", "Última que chega sozinha ao esterno. Na lateral, conte a partir da 6ª.", "Última costela verdadeira. O sulco inframamário pode estar na sua altura."),
    rib(8, "Costa VIII", "Eighth rib", "Face lateral do tórax, logo acima da margem costal.", "Primeira costela falsa. O reto do abdome prende-se logo acima, da 5ª à 7ª cartilagem."),
    rib(9, "Costa IX", "Ninth rib", "Face lateral do tórax, na margem costal.", "Daqui para baixo o grande dorsal também se prende às costelas."),
    rib(10, "Costa X", "Tenth rib", "Ponto mais baixo da margem costal, na linha axilar média.", "Referência do limite inferior do tórax, perto de L3 na frente."),
    rib(11, "Costa XI", "Eleventh rib", "Ponta livre na parede lateral, atrás da linha axilar média. Nem sempre é palpável.", "Costela flutuante: não chega à margem costal."),
    rib(12, "Costa XII", "Twelfth rib", "Curta e variável, coberta pelos músculos lombares. Pode faltar.", "Costela flutuante. Origem mais baixa do grande dorsal nas costelas."),
  ]),
  // ---- hilos -----------------------------------------------------------------------------------------------------------
  "hilo.grande-dorsal": {
    english: "Neurovascular hilum of latissimus dorsi",
    find: "Não é palpável. Na dissecção, siga a borda anterior do músculo para cima e procure o pedículo na face profunda, a cerca de 2 cm da borda.",
    matters: "Ponto a preservar no retalho do grande dorsal. Ali a artéria toracodorsal se divide nos ramos descendente e transverso.",
    refs: ["gd-hilo"],
  },
  "hilo.nervo-toracodorsal": {
    english: "Entry of the thoracodorsal nerve into latissimus dorsi",
    find: "Não é palpável. O nervo entra no músculo junto com a artéria e a veia.",
    matters: "Seccioná-lo evita a contração da mama reconstruída, ao custo de atrofia do músculo.",
    refs: ["gd-hilo"],
  },
  "hilo.peitoral-medial": {
    english: "Medial pectoral nerve at pectoralis minor",
    find: "Não é palpável. Na dissecção axilar, procure-o na borda lateral ou através do peitoral menor.",
    matters: "Supre a parte inferior do peitoral maior. Perfurou o peitoral menor em 80% de 35 plexos dissecados: preserve-o ao afastar o músculo.",
    refs: ["peitoral-medial"],
  },
};
