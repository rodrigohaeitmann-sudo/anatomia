/**
 * Nome de cada estrutura do modelo em latim e em inglês (docs/plano-revisao-modelos.md, 3.4). Latim da Terminologia
 * Anatomica (2ª edição, FIPAT; os termos são de domínio público): https://fipat.library.dal.ca/TA2. O que ela não nomeia
 * (tecido adiposo da mama, fechamentos da pele, conjuntos do lado oposto) fica sem latim.
 */
export type StructureName = { latin?: string; english: string };

const muscle = (latin: string, english = latin): StructureName => ({ latin: `Musculus ${latin}`, english: english[0].toUpperCase() + english.slice(1) });

export const structureNames: Record<string, StructureName> = {
  // superfície e mama
  skin: { latin: "Cutis", english: "Skin of the trunk" },
  "arm-skin": { latin: "Cutis", english: "Skin of the arm and hand" },
  "skin-closures": { english: "Closures of the cut skin" },
  breast: { latin: "Glandula mammaria: lobi, ductus lactiferi, sinus lactiferi", english: "Mammary gland: lobes, lactiferous ducts and sinuses" },
  "breast-fat": { english: "Adipose tissue of the breast" },
  "breast-ligaments": { latin: "Ligamenta suspensoria mammaria", english: "Suspensory ligaments of breast (Cooper)" },
  "nipple-areola": { latin: "Papilla mammaria; areola mammae", english: "Nipple and areola" },
  "contralateral-breast": { latin: "Mamma", english: "Breast, opposite side" },
  // mama, esquemáticas (o septo e seus ligamentos não têm termo na Terminologia Anatomica)
  "horizontal-septum": { english: "Horizontal septum of the breast (Würinger)" },
  "septum-ligaments": { english: "Medial and lateral ligaments of the breast (Würinger)" },
  "inframammary-ligament": { english: "Inframammary fold ligament" },
  "internal-thoracic-perforators": { latin: "Rami mammarii mediales arteriae thoracicae internae", english: "Medial mammary branches (internal thoracic perforators)" },
  "lateral-mammary-branches": { latin: "Rami mammarii laterales arteriae thoracicae lateralis", english: "Lateral mammary branches (lateral thoracic artery)" },
  "intercostal-perforators": { english: "Anterior intercostal perforators, 4th to 6th spaces" },
  "thoracoacromial-mammary-branch": { english: "Mammary branch of the thoraco-acromial artery" },
  "fourth-intercostal-lateral-branch": { latin: "Ramus cutaneus lateralis pectoralis nervi intercostalis quarti", english: "Lateral cutaneous branch of the 4th intercostal nerve" },
  "lateral-cutaneous-branches": { latin: "Rami cutanei laterales pectorales nervorum intercostalium", english: "Lateral cutaneous branches of the 3rd and 5th intercostal nerves" },
  "anterior-cutaneous-branches": { latin: "Rami cutanei anteriores pectorales nervorum intercostalium", english: "Anterior cutaneous branches of the 3rd to 5th intercostal nerves" },
  // músculos
  "latissimus-dorsi": muscle("latissimus dorsi"),
  "serratus-anterior": muscle("serratus anterior"),
  "pectoralis-major": muscle("pectoralis major"),
  "pectoralis-minor": muscle("pectoralis minor"),
  subclavius: muscle("subclavius"),
  trapezius: muscle("trapezius"),
  rhomboids: { latin: "Musculus rhomboideus major; musculus rhomboideus minor", english: "Rhomboid major and minor" },
  "levator-scapulae": muscle("levator scapulae"),
  "teres-major": muscle("teres major"),
  "teres-minor": muscle("teres minor"),
  subscapularis: muscle("subscapularis"),
  infraspinatus: muscle("infraspinatus"),
  supraspinatus: muscle("supraspinatus"),
  deltoid: muscle("deltoideus", "deltoid"),
  "coracobrachialis-biceps": { latin: "Musculus coracobrachialis; musculus biceps brachii", english: "Coracobrachialis and biceps brachii" },
  triceps: muscle("triceps brachii"),
  "neck-muscles": { latin: "Musculus sternocleidomastoideus; musculi scaleni", english: "Sternocleidomastoid and scalenes" },
  "external-oblique": muscle("obliquus externus abdominis", "external oblique of abdomen"),
  "internal-oblique": muscle("obliquus internus abdominis", "internal oblique of abdomen"),
  "transversus-abdominis": muscle("transversus abdominis"),
  "rectus-abdominis": { latin: "Musculus rectus abdominis; musculus pyramidalis", english: "Rectus abdominis and pyramidalis" },
  "serratus-posterior": { latin: "Musculus serratus posterior superior; musculus serratus posterior inferior", english: "Serratus posterior superior and inferior" },
  "intercostal-muscles": { latin: "Musculi intercostales externi et interni", english: "External and internal intercostal muscles" },
  "contralateral-pectoral": { latin: "Musculus pectoralis major; musculus pectoralis minor", english: "Pectoral muscles, opposite side" },
  "contralateral-superficial-muscles": { english: "Superficial muscles, opposite side" },
  "contralateral-deep-muscles": { english: "Deep muscles, opposite side" },
  // fáscias
  "pectoral-fascia": { latin: "Fascia pectoralis", english: "Pectoral fascia" },
  "clavipectoral-fascia": { latin: "Fascia clavipectoralis", english: "Clavipectoral fascia" },
  "thoracolumbar-fascia": { latin: "Fascia thoracolumbalis", english: "Thoracolumbar fascia" },
  "deltoid-fascia": { latin: "Fascia deltoidea", english: "Deltoid fascia" },
  "abdominal-fascia": { latin: "Fascia investiens abdominis; linea alba; ligamentum inguinale", english: "Investing abdominal fascia, linea alba and inguinal ligament" },
  "contralateral-fasciae": { english: "Fasciae, opposite side" },
  // vasos
  "axillary-vessels": { latin: "Arteria axillaris; vena axillaris", english: "Axillary artery and vein" },
  "subclavian-vessels": { latin: "Arteria subclavia; vena subclavia", english: "Subclavian artery and vein" },
  "thoracoacromial-vessels": { latin: "Arteria thoracoacromialis", english: "Thoraco-acromial artery and branches" },
  "lateral-thoracic-vessels": { latin: "Arteria thoracica lateralis; vena thoracica lateralis", english: "Lateral thoracic artery and vein" },
  "subscapular-vessels": { latin: "Arteria subscapularis; arteria circumflexa scapulae", english: "Subscapular and circumflex scapular vessels" },
  "thoracodorsal-vessels": { latin: "Arteria thoracodorsalis; vena thoracodorsalis", english: "Thoracodorsal artery and vein" },
  "circumflex-humeral-vessels": { latin: "Arteria circumflexa humeri anterior; arteria circumflexa humeri posterior", english: "Anterior and posterior circumflex humeral vessels" },
  "brachial-vessels": { latin: "Arteria brachialis; venae brachiales; vena cephalica; vena basilica", english: "Brachial vessels, cephalic and basilic veins" },
  "internal-thoracic-vessels": { latin: "Arteria thoracica interna; venae thoracicae internae", english: "Internal thoracic vessels" },
  "intercostal-vessels": { latin: "Arteriae et venae intercostales anteriores et posteriores", english: "Anterior and posterior intercostal vessels" },
  "scapular-cervical-vessels": { latin: "Arteria suprascapularis; arteria transversa cervicis; arteria dorsalis scapulae", english: "Suprascapular, transverse cervical and dorsal scapular vessels" },
  "epigastric-vessels": { latin: "Arteria epigastrica inferior; arteria epigastrica superficialis; arteria iliaca externa", english: "Epigastric and external iliac vessels" },
  "contralateral-vessels": { english: "Vessels and lymph nodes, opposite side" },
  // nervos
  "thoracodorsal-nerve": { latin: "Nervus thoracodorsalis", english: "Thoracodorsal nerve" },
  "long-thoracic-nerve": { latin: "Nervus thoracicus longus", english: "Long thoracic nerve" },
  "pectoral-nerves": { latin: "Nervus pectoralis medialis; nervus pectoralis lateralis", english: "Medial and lateral pectoral nerves" },
  "intercostobrachial-nerve": { latin: "Nervi intercostobrachiales", english: "Intercostobrachial nerves" },
  "intercostal-nerves": { latin: "Nervi intercostales", english: "Intercostal nerves" },
  "brachial-plexus": { latin: "Plexus brachialis; nervus suprascapularis", english: "Brachial plexus and suprascapular nerve" },
  "arm-nerves": { latin: "Nervus axillaris; nervus radialis; nervus medianus; nervus ulnaris; nervus musculocutaneus", english: "Axillary, radial, median, ulnar and musculocutaneous nerves" },
  "contralateral-nerves": { english: "Nerves, opposite side" },
  // linfáticos
  "axillary-lymph-nodes": { latin: "Nodi lymphoidei axillares; nodi lymphoidei parasternales", english: "Axillary and parasternal lymph nodes" },
  // esqueleto
  "chest-wall": { latin: "Costae; sternum; columna vertebralis; os sacrum", english: "Ribs, sternum, vertebral column and sacrum" },
  "costal-cartilages": { latin: "Cartilagines costales", english: "Costal cartilages" },
  axilla: { latin: "Scapula; clavicula; humerus", english: "Scapula, clavicle and humerus" },
  "forearm-bones": { latin: "Radius; ulna", english: "Radius and ulna" },
  "iliac-crest": { latin: "Os coxae", english: "Hip bones (iliac crest)" },
};
