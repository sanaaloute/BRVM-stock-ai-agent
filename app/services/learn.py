"""Curated BRVM investor education library (static, local, zero network/LLM).

Short, practical French guides written for retail investors in UEMOA, linked to
the ratios and scorecards shown in the app.
"""
from __future__ import annotations

from typing import Any

ARTICLES: list[dict[str, Any]] = [
    {
        "slug": "juste-valeur-marge-securite",
        "title": "Juste valeur, sous-évaluation et marge de sécurité",
        "category": "Valorisation",
        "minutes": 5,
        "summary": "Comprendre ce qu'on paie réellement pour une action et pourquoi un cours bas n'est pas forcément une affaire.",
        "sections": [
            {
                "heading": "Cours ≠ valeur",
                "body": "Le cours de bourse est le prix de la dernière transaction. La valeur intrinsèque (ou « juste valeur ») est une estimation de ce que vaut l'entreprise aujourd'hui au regard des bénéfices et dividendes qu'elle distribuera dans le futur. Quand le cours est inférieur à cette estimation avec une marge confortable, on parle de sous-évaluation ; quand il est nettement supérieur, de surévaluation.",
            },
            {
                "heading": "Les trois approches de notre modèle",
                "body": "Aucune formule ne donne LA vérité. Notre modèle combine trois approches complémentaires pour limiter les angles morts :",
                "bullets": [
                    "Actualisation des dividendes (DDM) : utile pour les sociétés qui distribuent régulièrement (banques, télécoms), sensible au taux d'actualisation et à la croissance supposée.",
                    "Bénéfice par action × PER justifié : compare le bénéfice actuel à un multiple cohérent avec la croissance et le coût du capital.",
                    "PBR justifié par le ROE : relie la valeur comptable à la rentabilité des fonds propres ; une banque qui gagne 20 % sur ses fonds propres mérite un PBR supérieur à 1,0.",
                ],
            },
            {
                "heading": "La marge de sécurité d'abord",
                "body": "Une juste valeur est une estimation, pas une promesse. Exigez une marge de sécurité (par exemple un potentiel de 20 % à 30 % ou plus) pour absorber une croissance plus faible que prévu, une hausse des taux d'intérêt ou une mauvaise surprise du résultat net. Vérifiez toujours le niveau de confiance de l'estimation et la fourchette basse–haute.",
            },
        ],
        "key_takeaways": [
            "Sous-évalué = cours inférieur à la juste valeur estimée avec marge de sécurité, pas simplement cours « bas en FCFA ».",
            "Croisez au moins deux méthodes et regardez la fourchette d'estimation, pas un chiffre unique.",
            "Méfiez-vous des décotes spectaculaires : vérifiez que le bénéfice n'est pas en train de s'effondrer (« value trap »).",
        ],
    },
    {
        "slug": "per-pbr-ev-ebitda",
        "title": "PER, PBR, PEG et EV/EBITDA : les multiples essentiels",
        "category": "Valorisation",
        "minutes": 6,
        "summary": "Comment lire un multiple de valorisation, à quoi le comparer et ses pièges classiques.",
        "sections": [
            {
                "heading": "PER (Price / Earnings) = Cours / BPA",
                "body": "Le PER indique combien d'années de bénéfices actuels vous payez. Un PER de 8x signifie que le cours vaut 8 fois le bénéfice par action. Il se compare TOUJOURS à la médiane du secteur et à l'historique de la société : un PER de 7 pour une banque peut être normal ou décoté selon le contexte, tandis qu'un PER de 7 pour une société en déclin peut cacher une baisse future des profits.",
            },
            {
                "heading": "PBR (Price / Book) = Cours / Valeur comptable par action",
                "body": "Le PBR compare la capitalisation aux capitaux propres comptables. Très utilisé pour les banques et les sociétés industrielles à fort actif, il n'a d'intérêt que combiné au ROE : payer 2 fois la valeur comptable pour une entreprise qui dégage 20 % de ROE peut être plus rentable que payer 0,8 fois une entreprise à 4 % de ROE.",
            },
            {
                "heading": "PEG et EV/EBITDA",
                "body": "Le PEG divise le PER par la croissance du BPA : un PEG proche ou inférieur à 1 signale qu'on paie raisonnablement pour la croissance. L'EV/EBITDA compare la valeur d'entreprise (capitalisation + dette nette) à l'excédent brut d'exploitation, utile pour comparer des entreprises avec des structures financières différentes.",
            },
        ],
        "key_takeaways": [
            "Un PER sans bénéfice positif n'a pas de sens (BPA négatif -> PER à éviter).",
            "Comparez toujours un multiple à un groupe comparable (secteur, taille, pays), jamais dans le vide.",
            "Les actions les « moins chères » du palmarès en FCFA ne sont pas les moins chères en valorisation : une action à 300 F peut coûter 40x son bénéfice !",
        ],
    },
    {
        "slug": "roe-marges-endettement",
        "title": "ROE, marges et endettement : tester la solidité d'une société",
        "category": "Fondamentaux",
        "minutes": 6,
        "summary": "Les trois piliers fondamentaux avant d'investir : rentabilité du capital, pouvoir de marge et résistance du bilan.",
        "sections": [
            {
                "heading": "Le ROE (Return on Equity)",
                "body": "Le ROE = Résultat net / Capitaux propres. Il mesure la rentabilité dégagée par les fonds apportés par les actionnaires. Sur la BRVM et en UEMOA, un coût du capital autour de 12–14 % est un repère courant : une société qui dégage durablement plus de 15 % de ROE crée de la valeur ; une société à 4 % de ROE en détruit économiquement.",
            },
            {
                "heading": "Marges nette et opérationnelle",
                "body": "La marge opérationnelle (résultat d'exploitation / CA) révèle le pouvoir de fixation des prix et la maîtrise des coûts. La marge nette intègre les charges financières et l'impôt. Regardez la TENDANCE sur 3 à 5 ans : une marge qui s'érode malgré une croissance du CA signale une concurrence plus dure ou un problème de coûts.",
            },
            {
                "heading": "Endettement et cash",
                "body": "Pour une entreprise non bancaire, rapportez la dette nette aux capitaux propres (gearing) : sous 30–50 % le risque est généralement contenu ; au-delà de 80–100 %, un choc de taux ou de bénéfice peut réduire le dividende ou forcer une augmentation de capital. Pour les banques, n'utilisez pas ce ratio industriel : regardez plutôt la solvabilité (fonds propres réglementaires), le ROA et le coefficient d'exploitation.",
            },
        ],
        "key_takeaways": [
            "Un ROE élevé dû uniquement à une dette énorme est un risque, pas une qualité.",
            "Comparez la croissance du résultat net à celle du chiffre d'affaires sur plusieurs années.",
            "Adaptez les ratios au secteur : ratios industriels pour l'industrie, ratios prudentiels pour les banques.",
        ],
    },
    {
        "slug": "dividendes-irvm-rendement",
        "title": "Dividendes, rendement net et IRVM en zone UEMOA",
        "category": "Dividendes & Revenus",
        "minutes": 6,
        "summary": "Rendement brut vs net, retenue à la source (IRVM), payout ratio et dates clés (ex-dividende, paiement).",
        "sections": [
            {
                "heading": "Rendement brut et rendement net",
                "body": "Rendement brut = dividende par action / cours de l'action. Un dividende de 1 000 FCFA pour une action à 20 000 FCFA offre un rendement brut de 5 %. En zone UEMOA, les dividendes des sociétés cotées sont généralement soumis à l'IRVM (impôt sur les revenus de valeurs mobilières) — taux réduit courant de 10 % selon la nature du revenu et la résidence : vérifiez la retenue appliquée par votre SGI. Sur l'exemple ci-dessus, un dividende de 1 000 F brut devient 900 F nets de cette retenue (soit 4,5 % net sur 20 000 F).",
            },
            {
                "heading": "Le payout ratio : la durabilité avant tout",
                "body": "Le payout = dividendes / bénéfice net. Entre 25 % et 70 %, la distribution est en général confortable : la société récompense ses actionnaires tout en conservant de quoi financer son développement. Un payout supérieur à 90 % (ou un dividende payé malgré des pertes) est une alerte rouge : le dividende risque d'être réduit l'année suivante.",
            },
            {
                "heading": "Dates à connaître absolument",
                "body": "L'AG décide du dividende, le détachement (date ex-dividende) fixe à partir de quand l'acheteur n'a plus droit au dividende de l'exercice (le cours s'ajuste théoriquement du montant du dividende ce jour-là), et la date de mise en paiement indique quand les fonds arrivent chez votre SGI. Acheter juste avant le détachement pour « empocher le dividende » n'est pas une recette magique : le cours s'ajuste et la fiscalité s'applique.",
            },
        ],
        "key_takeaways": [
            "Un rendement élevé n'est intéressant que si le dividende est soutenable et si le cours est raisonnable.",
            "Vérifiez si les montants affichés sont bruts ou nets d'IRVM (le calendrier précise la convention).",
            "Diversifiez aussi vos sources de revenu : dividendes d'actions et coupons d'obligations.",
        ],
    },
    {
        "slug": "obligations-coupons-maturite",
        "title": "Obligations BRVM : coupon, maturité et risque de taux",
        "category": "Obligations",
        "minutes": 5,
        "summary": "Comment lire une obligation cotée (taux facial, échéance, prix) et son rôle dans un portefeuille.",
        "sections": [
            {
                "heading": "Coupon et échéance",
                "body": "Une obligation est un prêt consenti à un État (souverains UEMOA) ou à une entreprise/institution (FCTC, BOAD, etc.). Le taux facial (« coupon ») est le pourcentage du nominal versé périodiquement à l'investisseur. La maturité (date d'échéance) est la date de remboursement du capital nominal.",
            },
            {
                "heading": "Relation inverse entre prix et taux",
                "body": "Si les taux du marché montent après votre achat, les anciennes obligations qui paient un coupon plus bas valent moins cher sur le marché secondaire (et inversement). Si vous détenez l'obligation jusqu'à l'échéance et que l'émetteur honore sa dette, le remboursement du nominal neutralise ces fluctuations de cours intermédiaires.",
            },
            {
                "heading": "Risque de crédit et rôle en portefeuille",
                "body": "Une dette souveraine ou garantie d'un État n'a pas le même risque de défaut qu'une émission d'entreprise : un coupon plus élevé rémunère presque toujours un risque perçu plus fort (crédit, liquidité, durée). Les obligations apportent des revenus contractuels plus prévisibles que les dividendes et stabilisent un portefeuille majoritairement en actions.",
            },
        ],
        "key_takeaways": [
            "Ne comparez pas un coupon à un rendement d'action sans tenir compte du prix d'achat de l'obligation sur le marché.",
            "Plus la maturité est longue, plus le cours de l'obligation est sensible aux variations de taux.",
            "Vérifiez la liquidité de l'obligation avant de compter sur une revente rapide.",
        ],
    },
    {
        "slug": "frais-sgi-courtage-net",
        "title": "Frais SGI, droits de garde et rendement net",
        "category": "Pratique BRVM",
        "minutes": 4,
        "summary": "Pourquoi le rendement brut de vos positions n'est pas ce que vous encaissez réellement.",
        "sections": [
            {
                "heading": "Les frais invisibles qui grignotent la performance",
                "body": "Sur BRVM, vos ordres passent par une SGI (Société de Gestion et d'Intermédiation). Chaque achat ou vente supporte une commission de courtage (souvent de l'ordre de 0,5 % à 1 % selon le barème et le plafond), des redevances boursières et des frais liés à la garde des titres (droits de garde annuels sur la valorisation de vos titres).",
            },
            {
                "heading": "Impact sur la rotation de portefeuille",
                "body": "Avec des frais aller-retour de l'ordre de 1,5 % à 2 %, acheter puis revendre fréquemment pour viser des gains de 2 % ou 3 % détruit de la valeur nette. La bourse régionale récompense davantage la sélection patiente et la détention à moyen/long terme (6 mois à plusieurs années) que le va-et-vient quotidien.",
            },
            {
                "heading": "Choisir et comparer sa SGI",
                "body": "Au-delà du dépôt minimum à l'ouverture et de la note publique, demandez à la SGI sa grille tarifaire complète : commission de courtage par palier, plafonds, droits de garde, frais de tenue de compte, frais de virement et qualité de l'application/du reporting. Toutes les SGI cotées en activité doivent être agréées et supervisées par la CREPMF.",
            },
        ],
        "key_takeaways": [
            "Comparez toujours le rendement NET de frais et d'impôts, pas seulement la variation de cours.",
            "Limitez les petits achats répétés très fractionnés si les minimums de commission pèsent sur le montant.",
            "Utilisez notre bascule Brut / Net pour visualiser l'effet indicatif des frais de sortie.",
        ],
    },
    {
        "slug": "diversification-concentration",
        "title": "Diversification, concentration et construction d'un portefeuille",
        "category": "Stratégie",
        "minutes": 5,
        "summary": "Combien de lignes détenir, quel poids maximum par titre et comment équilibrer les secteurs.",
        "sections": [
            {
                "heading": "Diversifier sans se disperser",
                "body": "Sur une place avec une cinquantaine d'actions, détenir 8 à 15 lignes réparties sur 3 à 5 secteurs différents capture déjà l'essentiel de l'effet de diversification. Posséder 40 lignes minuscules rend le suivi illisible sans éliminer vraiment le risque de marché BRVM.",
            },
            {
                "heading": "Surveiller la première ligne et les corrélations",
                "body": "Une position qui dépasse 25–30 % du portefeuille fait dépendre votre performance de la bonne santé d'une seule société. Attention aussi aux faux échanges de diversité : acheter trois banques différentes (BOA, SGBC, NSBC) augmente le nombre de lignes mais concentre le risque sur un seul secteur bancaire.",
            },
            {
                "heading": "L'indice de Herfindahl et les secteurs effectifs",
                "body": "Notre onglet Analyse IA calcule la concentration du portefeuille (somme des carrés des poids, ou HHI) et en déduit un nombre de « secteurs effectifs ». Un portefeuille de 4 banques à poids égal n'a que ~1 secteur effectif : d'où l'importance de lire les poids par secteur, pas seulement le nombre de titres.",
            },
        ],
        "key_takeaways": [
            "Ciblez une exposition par titre limitée et des secteurs réellement distincts.",
            "Inclure une poche obligataire réduit la volatilité globale et apporte des revenus réguliers.",
            "Rééquilibrez périodiquement au lieu de laisser une ligne gagnante prendre 50 % du portefeuille.",
        ],
    },
    {
        "slug": "analyse-technique-rsi-mm",
        "title": "Analyse technique sur BRVM : moyennes mobiles, RSI et liquidité",
        "category": "Analyse technique",
        "minutes": 5,
        "summary": "Utiliser les signaux techniques comme aide au timing, jamais comme boule de cristal.",
        "sections": [
            {
                "heading": "Moyennes mobiles (MM20, MM50, MM200)",
                "body": "Une moyenne mobile lisse les cours passés. Lorsque le cours se maintient au-dessus de ses MM50 et MM200 et que la MM20 passe au-dessus de la MM50 (« croisement haussier »), la tendance de fond est plutôt porteuse. À l'inverse, un cours durablement sous MM50 et MM200 signale une pression vendeuse dominante.",
            },
            {
                "heading": "RSI (14 jours) et surachat/survente",
                "body": "Le RSI mesure la vitesse des hausses par rapport aux baisses sur 14 séances (0 à 100). Au-dessus de 70, le titre est dit « suracheté » (risque de pause ou consolidation — ce n'est PAS un signal automatique de vente dans une tendance très forte) ; sous 30, il est « survendu » (rebond technique possible, ou poursuite de baisse en cas de mauvaise nouvelle fondamentale).",
            },
            {
                "heading": "Spécificité BRVM : liquidité et fourchettes",
                "body": "Sur la BRVM, de nombreux titres côtent avec peu de transactions (« marché étroit »). Un indicateur technique calculé sur un titre qui n'a pas côté pendant 5 jours est moins fiable, et les écarts achat-vente (carnet d'ordres) peuvent être larges. Placez des ordres limités (à prix maximum/minimum), jamais des ordres « au marché » sur les petites capitalisations.",
            },
        ],
        "key_takeaways": [
            "La technique aide à choisir QUAND acheter une valeur fondamentalement intéressante.",
            "Méfiez-vous des signaux sur des titres très peu traités (volume faible).",
            "Combinez toujours plusieurs signaux (tendance + RSI + volumes), jamais un seul indicateur.",
        ],
    },
    {
        "slug": "grilles-investisseurs-explication",
        "title": "Grilles Graham, Lynch, Buffett : comment lire nos scorecards",
        "category": "Méthodologie",
        "minutes": 4,
        "summary": "Ce que mesurent réellement les quatre grilles mécaniques de la fiche titre, et leurs limites.",
        "sections": [
            {
                "heading": "Quatre philosophies, pas des personnes réelles",
                "body": "Nos scorecards appliquent des règles chiffrées inspirées des philosophies de Benjamin Graham (décotes prudentes et bilans solides), Peter Lynch (croissance à prix raisonnable — GARP), Warren Buffett (rentabilité élevée du capital et marges durables) et de la discipline de rendement associée à R. G. Higgins. Ce sont des filtres mécaniques éducatifs appliqués aux chiffres publiés : ils ne représentent pas l'opinion réelle de ces investisseurs sur une action cotée à Abidjan.",
            },
            {
                "heading": "Lecture des statuts",
                "body": "Chaque règle reçoit un statut : vert (critère respecté), gris (zone neutre ou intermédiaire) ou rouge (critère non respecté). « Donnée manquante » exclut le critère du calcul plutôt que de le compter comme réussi. Le score global est une moyenne pondérée entre 0 et 100 % sur les seuls critères notés.",
            },
        ],
        "key_takeaways": [
            "Aucune grille ne remplace la lecture des rapports annuels et la connaissance du secteur.",
            "Une société peut être très « Buffett » (qualité) mais trop chère pour « Graham » (prix) : les deux messages sont complémentaires.",
            "Utilisez les critères rouges comme liste de points à vérifier, pas comme veto automatique.",
        ],
    },
]


_ARTICLES_BY_SLUG = {a["slug"]: a for a in ARTICLES}


def list_articles() -> list[dict[str, Any]]:
    return [
        {
            "slug": a["slug"],
            "title": a["title"],
            "category": a["category"],
            "minutes": a["minutes"],
            "summary": a["summary"],
        }
        for a in ARTICLES
    ]


def get_article(slug: str) -> dict[str, Any] | None:
    a = _ARTICLES_BY_SLUG.get((slug or "").strip())
    return dict(a) if a else None
