"""
sectors_config.py — Configuration des secteurs et villes à scraper

Utilisation dans main_multi.py :
    from extraction.sectors_config import SEARCH_TARGETS, get_all_queries
"""

# ── Villes cibles (par ordre de priorité) ───────────────────────────────────
VILLES = [
    "Tunis",
    "La Marsa",
    "Ariana",
    "Sfax",
    "Sousse",
    "Hammamet",
]

# ── Secteurs cibles avec leurs mots-clés de recherche ───────────────────────
# Format : { "secteur_label": ["requête 1", "requête 2", ...] }
SECTEURS = {

    # 🦷 Santé
    "dentiste": [
        "cabinet dentaire",
        "dentiste",
        "clinique dentaire",
    ],
    "clinique": [
        "clinique médicale",
        "polyclinique",
        "centre médical",
    ],
    "pharmacie": [
        "pharmacie",
    ],
    "opticien": [
        "opticien",
        "centre optique",
    ],

    # 🏨 Hôtellerie / Restauration
    "hotel": [
        "hôtel",
        "hotel",
        "résidence hôtelière",
    ],
    "restaurant": [
        "restaurant",
        "pizzeria",
        "fast food",
        "sushi",
        "brasserie",
    ],
    "cafe": [
        "café",
        "pâtisserie",
        "coffee shop",
    ],

    # 💪 Sport / Bien-être
    "salle_sport": [
        "salle de sport",
        "gym",
        "fitness",
        "CrossFit",
    ],
    "spa_beaute": [
        "spa",
        "hammam",
        "salon de beauté",
        "institut de beauté",
        "coiffeur",
    ],

    # ⚖️ Juridique / Finance
    "avocat": [
        "cabinet d'avocat",
        "avocat",
        "notaire",
    ],
    "expert_comptable": [
        "expert comptable",
        "cabinet comptable",
        "fiduciaire",
    ],

    # 🏗️ Immobilier / Construction
    "agence_immobiliere": [
        "agence immobilière",
        "promoteur immobilier",
    ],
    "construction": [
        "entreprise de construction",
        "entrepreneur bâtiment",
        "architecture",
    ],

    # 🚗 Automobile
    "location_voitures": [
        "location de voitures",
        "rent a car",
        "location voiture",
    ],
    "garage": [
        "garage automobile",
        "mécanique auto",
        "carrosserie",
    ],

    # 🎓 Éducation
    "ecole_formation": [
        "école privée",
        "centre de formation",
        "académie",
        "cours particuliers",
    ],

    # 🛍️ Commerce
    "boutique_mode": [
        "boutique vêtements",
        "prêt-à-porter",
        "bijouterie",
    ],
}

# ── Génération de toutes les requêtes ────────────────────────────────────────
def get_all_queries(
    secteurs: list = None,
    villes:   list = None,
    max_per_secteur: int = None,
) -> list[dict]:
    """
    Retourne la liste de toutes les requêtes à lancer.

    Chaque entrée :
        {
            "query":   "cabinet dentaire Tunis",
            "secteur": "dentiste",
            "ville":   "Tunis",
        }

    Args:
        secteurs        : liste de clés SECTEURS à inclure (None = tous)
        villes          : liste de villes (None = toutes)
        max_per_secteur : limiter le nb de requêtes par secteur
    """
    secteurs_cibles = secteurs or list(SECTEURS.keys())
    villes_cibles   = villes   or VILLES

    queries = []
    for sect in secteurs_cibles:
        if sect not in SECTEURS:
            continue
        mots_cles = SECTEURS[sect]
        if max_per_secteur:
            mots_cles = mots_cles[:max_per_secteur]

        for ville in villes_cibles:
            for mc in mots_cles:
                queries.append({
                    "query":   f"{mc} {ville}",
                    "secteur": sect,
                    "ville":   ville,
                })

    return queries


def get_quick_queries(villes: list = None) -> list[dict]:
    """
    Sélection rapide : 1 requête par secteur prioritaire × villes choisies.
    Idéal pour un premier test rapide (~20-30 min).
    """
    SECTEURS_PRIORITAIRES = {
        "dentiste":           "cabinet dentaire",
        "hotel":              "hôtel",
        "restaurant":         "restaurant",
        "salle_sport":        "salle de sport",
        "spa_beaute":         "spa beauté",
        "avocat":             "cabinet avocat",
        "agence_immobiliere": "agence immobilière",
        "location_voitures":  "location voitures",
        "clinique":           "clinique médicale",
        "expert_comptable":   "expert comptable",
    }

    villes_cibles = villes or ["Tunis", "La Marsa", "Ariana"]

    queries = []
    for sect, mc in SECTEURS_PRIORITAIRES.items():
        for ville in villes_cibles:
            queries.append({
                "query":   f"{mc} {ville}",
                "secteur": sect,
                "ville":   ville,
            })
    return queries


if __name__ == "__main__":
    all_q  = get_all_queries()
    quick  = get_quick_queries()
    print(f"Total requêtes complètes  : {len(all_q)}")
    print(f"Total requêtes rapides    : {len(quick)}")
    print(f"\nExemples (rapides) :")
    for q in quick[:5]:
        print(f"  → {q['query']:40s}  [{q['secteur']}]")