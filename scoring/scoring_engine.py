import os
import re
import pandas as pd
import numpy as np
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from pathlib import Path
from datetime import datetime

load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

PRIORITY_HIGH   = 70
PRIORITY_MEDIUM = 40
MAX_THEORIQUE   = 103.0  # 30+25+15+10+10+10+8 pts max

# ── Réseaux sociaux ──────────────────────────────────────────────────────────
SOCIAL_DOMAINS = [
    "facebook.com", "fb.com", "instagram.com", "tiktok.com",
    "twitter.com", "x.com", "linkedin.com", "youtube.com",
    "snapchat.com", "pinterest.com", "wa.me", "t.me",
]

# ── Villes stratégiques ──────────────────────────────────────────────────────
HIGH_VALUE_CITIES = [
    "tunis centre", "centre ville", "lac 1", "lac 2", "berges du lac",
    "les berges", "la marsa", "marsa", "carthage", "sidi bou said",
    "gammarth", "ennasr", "menzah", "jardins de carthage",
    "jardins du lac", "centre urbain nord", "cun",
    "soukra", "ariana", "sfax", "sousse", "monastir",
    "hammamet", "nabeul", "bizerte", "gabes",
]

# ── Score secteur — Barème officiel détaillé ────────────────────────────────
#
#  +3 à +5 pts  : Architecture, Law Firms, Coffee Shops, Restaurants,
#                 Barber Shops, Beauty Salons, Bakeries
#  +4 à +6 pts  : Ecommerce, Clothing Stores, Car Rental
#  +7 à +8 pts  : Gyms, Spa, Clinics, Real Estate, Travel, Training Centers
#  +9 à +10 pts : Hotels, Industrial, Event Venues, Private Schools, Construction

SECTEUR_SCORES = {
    # ── +3 pts ──────────────────────────────────────────────────────────────
    "architecture":        3,   # Architecture Offices
    "avocat":              3,   # Law Firms
    "coiffeur":            3,   # Barber Shops
    "spa_beaute":          3,   # Beauty Salons  (sera surchargé à 7 dans OVERRIDES)
    "boulangerie":         3,   # Bakeries

    # ── +5 pts ──────────────────────────────────────────────────────────────
    "cafe":                5,   # Coffee Shops
    "restaurant":          5,   # Restaurants

    # ── +5 pts (groupe 4-6) ──────────────────────────────────────────────────
    "boutique_mode":       5,   # Clothing Stores
    "location_voitures":   5,   # Car Rental Companies

    # ── +6 pts ──────────────────────────────────────────────────────────────
    "ecommerce":           6,   # Ecommerce

    # ── +7 pts ──────────────────────────────────────────────────────────────
    "salle_sport":         7,   # Gyms & Fitness Centers
    "clinique":            7,   # Clinics
    "agence_voyage":       7,   # Travel Agencies
    "ecole_formation":     7,   # Training Centers / Private Schools (écoles)

    # ── +8 pts ──────────────────────────────────────────────────────────────
    "agence_immobiliere":  8,   # Real Estate Agencies

    # ── +9 pts ──────────────────────────────────────────────────────────────
    "industrie":           9,   # Industrial
    "event":               9,   # Event Venues
    "ecole_privee":        9,   # Private Schools

    # ── +10 pts ─────────────────────────────────────────────────────────────
    "hotel":              10,   # Hotels & Resorts
    "construction":       10,   # Construction Companies

    # ── Autres ──────────────────────────────────────────────────────────────
    "dentiste":            7,   # (clinique médicale assimilée)
    "pharmacie":           5,
    "opticien":            5,
    "garage":              5,
    "expert_comptable":    5,
    "agence_digitale":     2,
    "other":               3,
}

# Surcharges spécifiques (prioritaires sur SECTEUR_SCORES)
SECTEUR_OVERRIDES = {
    "spa_beaute":          7,   # Spa & Wellness Centers → +7
    "salle_sport":         7,   # Gyms → +7
    "hotel":              10,   # Hotels → +10
    "construction":       10,   # Construction → +10
    "agence_immobiliere":  8,   # Real Estate → +8
    "ecommerce":           6,   # Ecommerce → +6
    "restaurant":          5,   # Restaurants → +5
    "cafe":                5,   # Coffee Shops → +5
    "boutique_mode":       5,   # Clothing → +5
    "location_voitures":   5,   # Car Rental → +5
    "avocat":              3,   # Law Firms → +3
    "architecture":        3,
    "coiffeur":            3,
    "boulangerie":         3,
}

# ── Détection secteur par mots-clés ─────────────────────────────────────────
SECTEUR_KEYWORDS = {
    # +10 pts
    "hotel":              ["hôtel", "hotel", "résidence hôtelière", "guest house", "resort",
                           "dar ", "riad"],
    "construction":       ["construction", "btp", "entrepreneur bâtiment", "génie civil",
                           "travaux publics", "menuiserie", "plomberie", "électricien",
                           "carrelage", "peinture bâtiment"],
    # +9 pts
    "industrie":          ["industrie", "industriel", "fabrication", "usine", "manufacture",
                           "production", "manufacturing"],
    "event":              ["event", "salle des fêtes", "salle de réception", "wedding",
                           "mariage", "réception", "banquet", "traiteur"],
    "ecole_privee":       ["école privée", "lycée privé", "collège privé", "enseignement privé"],
    # +8 pts
    "agence_immobiliere": ["immobil", "tecnocasa", "century 21", "remax", "re/max",
                           "promoteur immobilier"],
    # +7 pts
    "salle_sport":        ["gym", "fitness", "salle de sport", "crossfit", "sport center",
                           "fight", "mma", "musculation", "boxe", "yoga", "pilates"],
    "spa_beaute":         ["spa", "hammam", "wellness", "beauty", "beauté", "esthétique",
                           "massage", "lounge", "institut de beauté"],
    "clinique":           ["clinique", "polyclinique", "centre médical", "centre hospitalier",
                           "radiologie", "imagerie", "cabinet médical", "chirurgie",
                           "dentaire", "dentiste", "dentist", "طبيب اسنان",
                           "ophtalmologie", "gynécologie", "pédiatrie", "dermatologie"],
    "agence_voyage":      ["agence de voyage", "travel", "tourisme", "tour operator",
                           "voyage", "excursion", "circuit touristique"],
    "ecole_formation":    ["académie", "formation", "centre de formation", "université",
                           "cours particuliers", "école de langue", "école de conduite"],
    # +6 pts
    "ecommerce":          ["ecommerce", "e-commerce", "boutique en ligne", "online shop",
                           "vente en ligne", "marketplace"],
    # +5 pts
    "cafe":               ["café", "coffee", "coffee shop", "tea", "salon de thé"],
    "restaurant":         ["restaurant", "pizzeria", "trattoria", "brasserie", "bistro",
                           "bistrot", "fast food", "sushi", "burger", "مطعم", "brochette",
                           "grill", "kebab", "rôtisserie"],
    "boutique_mode":      ["boutique", "vêtements", "mode", "bijouterie", "prêt-à-porter",
                           "maroquinerie", "chaussures", "accessoires mode",
                           "clothing", "fashion"],
    "location_voitures":  ["rent a car", "rent car", "location voiture", "location de voiture",
                           "car rental", "كراء السيارات"],
    # +3 pts
    "avocat":             ["avocat", "avocate", "law firm", "cabinet juridique",
                           "maître ", "محامي", "notaire", "huissier"],
    "architecture":       ["architecte", "architecture", "bureau d'études", "design intérieur",
                           "décoration", "aménagement"],
    "coiffeur":           ["coiffeur", "coiffeuse", "barber", "barbier", "coiffure",
                           "salon de coiffure", "barbershop"],
    "boulangerie":        ["boulangerie", "pâtisserie", "bakery", "confiserie", "gâteau",
                           "pâtissier"],
    # Autres
    "dentiste":           ["dentaire", "dentiste", "dentist", "implantologie", "طبيب اسنان"],
    "pharmacie":          ["pharmacie", "parapharmacie"],
    "opticien":           ["opticien", "optique", "lunetterie"],
    "garage":             ["garage", "carrosserie", "mécanique auto", "auto service",
                           "concessionnaire"],
    "expert_comptable":   ["expert comptable", "expertise comptable", "audit", "fiduciaire",
                           "commissaire aux comptes", "comptabl"],
    "agence_digitale":    ["agence digital", "agence web", "seo", "marketing digital",
                           "référencement", "développement web", "web agency"],
}


# ═══════════════════════════════════════════════════════════════════════════
# UTILITAIRES
# ═══════════════════════════════════════════════════════════════════════════

def _is_nan(val) -> bool:
    try:
        return val is None or (isinstance(val, float) and np.isnan(val))
    except Exception:
        return False


def _is_social_url(url: str) -> bool:
    if not url or _is_nan(url):
        return False
    return any(d in str(url).lower() for d in SOCIAL_DOMAINS)


def _classify_website(row) -> str:
    """'none' | 'social' | 'basic' | 'real'"""
    site    = row.get("site_web")
    has_web = row.get("has_website")

    if _is_nan(site) or site is None or str(site).strip() == "":
        return "none"
    url = str(site).lower().strip()
    if any(d in url for d in SOCIAL_DOMAINS):
        return "social"
    if has_web is False or has_web == 0:
        return "none"
    if re.search(r'\.(wix|weebly|jimdo|webnode|blogger|wordpress\.com)', url):
        return "basic"
    return "real"


def _detect_secteur(row) -> str:
    # 1. Colonne secteur directe
    sect = row.get("secteur") or row.get("secteur_clean")
    if sect and not _is_nan(sect):
        s = str(sect).lower().strip()
        if s in SECTEUR_SCORES:
            return s
    # 2. Mots-clés dans nom + secteur
    text = " ".join([
        str(row.get("nom", "") or ""),
        str(row.get("secteur", "") or ""),
    ]).lower()
    for secteur, keywords in SECTEUR_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            return secteur
    return "other"


def _city_is_high_value(row) -> bool:
    for field in ("ville", "adresse", "nom"):
        val = row.get(field)
        if val and not _is_nan(val):
            if any(c in str(val).lower() for c in HIGH_VALUE_CITIES):
                return True
    return False


# ═══════════════════════════════════════════════════════════════════════════
# DIMENSIONS
# ═══════════════════════════════════════════════════════════════════════════

def score_besoin_digital(row) -> tuple:
    """Dimension 1 — Besoin digital (0-30 pts)"""
    site_type = _classify_website(row)
    if site_type == "none":
        return 30.0, site_type, "❌ Aucun site web"
    elif site_type == "social":
        return 28.0, site_type, "📱 Réseau social seulement"
    elif site_type == "basic":
        return 15.0, site_type, "⚠️ Site basique (Wix/Weebly…)"
    else:
        return 0.0,  site_type, "✅ Vrai site web"


def score_capacite_payer(row) -> float:
    """Dimension 2 — Capacité à payer via popularité (0-25 pts)"""
    nb = row.get("nb_avis")
    if _is_nan(nb) or nb is None:
        return 0.0
    nb = float(nb)
    if nb > 100:  return 25.0
    elif nb >= 50: return 20.0
    elif nb >= 10: return 12.0
    else:          return 5.0


def score_reputation(row) -> float:
    """Dimension 3 — Réputation Google (0-15 pts)"""
    note = row.get("note_moyenne")
    if _is_nan(note) or note is None:
        return 0.0
    n = float(note)
    if n >= 4.5:   return 15.0
    elif n >= 4.0: return 10.0
    elif n >= 3.5: return 5.0
    else:          return 0.0


def score_joignabilite(row) -> float:
    """Dimension 4 — Joignabilité (0-10 pts)"""
    pts = 0.0
    tel   = row.get("telephone")
    email = row.get("email")
    if tel   and not _is_nan(tel)   and str(tel).strip():   pts += 6.0
    if email and not _is_nan(email) and str(email).strip(): pts += 4.0
    return pts


def score_potentiel_commercial(row) -> tuple:
    """
    Dimension 5 — Potentiel commercial (0-20 pts)
    Secteur : variable selon SECTEUR_OVERRIDES puis SECTEUR_SCORES
    Ville   : +10 pts si stratégique
    """
    secteur = _detect_secteur(row)
    # Surcharge spécifique société en priorité
    pts_sect = SECTEUR_OVERRIDES.get(secteur, SECTEUR_SCORES.get(secteur, 5))
    pts_ville = 10.0 if _city_is_high_value(row) else 0.0
    return pts_sect, pts_ville, secteur


def score_bonus_nlp(row, site_type: str) -> dict:
    """
    Dimension 6 — Bonus/Malus NLP (-5 à +8 pts)
    + Malus réseau social (-2 pts)
    """
    bonus = {}

    # Bonus stratégique : sans vrai site + >50 avis + note >= 4.0
    nb   = row.get("nb_avis")
    note = row.get("note_moyenne")
    no_real = site_type in ("none", "social")
    has_strat_bonus = (
        no_real
        and not _is_nan(nb)   and nb   is not None and float(nb)   > 50
        and not _is_nan(note) and note is not None and float(note) >= 4.0
    )
    bonus["bonus_strat"] = 5.0 if has_strat_bonus else 0.0

    # Bonus NLP positif
    pct_pos = row.get("pct_avis_positif")
    bonus["bonus_nlp_pos"] = (
        3.0 if not _is_nan(pct_pos) and pct_pos is not None
             and float(pct_pos) > 80 else 0.0
    )

    # Malus NLP négatif
    pct_neg = row.get("pct_avis_negatif")
    bonus["malus_nlp_neg"] = (
        -5.0 if not _is_nan(pct_neg) and pct_neg is not None
              and float(pct_neg) > 30 else 0.0
    )

    # Malus réseau social (lien social au lieu de site web)
    bonus["malus_social"] = -2.0 if site_type == "social" else 0.0

    bonus["total"] = sum(bonus.values())
    return bonus


# ═══════════════════════════════════════════════════════════════════════════
# SCORE TOTAL
# ═══════════════════════════════════════════════════════════════════════════

def compute_score(row) -> dict:
    s_digital, site_type, site_label = score_besoin_digital(row)
    s_payer                          = score_capacite_payer(row)
    s_repute                         = score_reputation(row)
    s_joign                          = score_joignabilite(row)
    s_sect, s_ville, secteur         = score_potentiel_commercial(row)
    bonuses                          = score_bonus_nlp(row, site_type)

    raw = (s_digital + s_payer + s_repute + s_joign +
           s_sect + s_ville + bonuses["total"])

    # Normalisation : max théorique = 103 pts → score sur 100
    score = round(min(100.0, max(0.0, (raw / MAX_THEORIQUE) * 100)), 2)

    if score >= PRIORITY_HIGH:
        priorite = "Haute"
    elif score >= PRIORITY_MEDIUM:
        priorite = "Moyenne"
    else:
        priorite = "Faible"

    recommandation = _build_recommandation(
        row, priorite, site_type, bonuses
    )

    return {
        "score":              score,
        "score_raw":          round(raw, 2),
        "priorite":           priorite,
        "recommandation":     recommandation,
        "site_type":          site_type,
        "site_web_label":     site_label,
        "secteur_detected":   secteur,
        # Détail des dimensions
        "score_besoin_digital":  s_digital,
        "score_capacite_payer":  s_payer,
        "score_reputation":      s_repute,
        "score_joignabilite":    s_joign,
        "score_secteur":         s_sect,
        "score_ville":           s_ville,
        "bonus_strat":           bonuses["bonus_strat"],
        "bonus_nlp_pos":         bonuses["bonus_nlp_pos"],
        "malus_nlp_neg":         bonuses["malus_nlp_neg"],
        "malus_social":          bonuses["malus_social"],
    }


def _build_recommandation(row, priorite, site_type,
                          bonuses) -> str:
    parts = []
    if priorite == "Haute":
        parts.append("🔥 Lead prioritaire — contacter immédiatement.")
    elif priorite == "Moyenne":
        parts.append("⚡ Lead intéressant — à contacter cette semaine.")
    else:
        parts.append("📋 Lead à surveiller.")

    if site_type == "none":
        parts.append("❌ Aucun site web → proposition création de site.")
    elif site_type == "social":
        parts.append(f"📱 Lien réseau social → vendre un vrai site (-2 pts malus).")
    elif site_type == "basic":
        parts.append("⚠️ Site basique → proposer refonte professionnelle.")

    note = row.get("note_moyenne")
    if not _is_nan(note) and note is not None:
        n = float(note)
        if n >= 4.5:
            parts.append(f"⭐ Note {n}/5 → excellent, client sérieux.")
        elif n < 3.5:
            parts.append(f"⚠️ Note {n}/5 → proposer gestion réputation.")

    nb = row.get("nb_avis")
    if not _is_nan(nb) and nb is not None:
        nb = float(nb)
        if nb > 100:
            parts.append(f"🌟 {int(nb)} avis → business établi, budget solide.")
        elif nb < 10:
            parts.append(f"📢 {int(nb)} avis → peu visible, proposer SEO local.")

    if bonuses.get("bonus_strat", 0) > 0:
        parts.append("💎 Bonus : populaire + sans site → opportunité en or !")
    if bonuses.get("malus_nlp_neg", 0) < 0:
        pct_neg = row.get("pct_avis_negatif", 0)
        parts.append(f"🚨 NLP : {pct_neg:.0f}% avis négatifs → image dégradée.")
    elif bonuses.get("bonus_nlp_pos", 0) > 0:
        pct_pos = row.get("pct_avis_positif", 0)
        parts.append(f"😊 NLP : {pct_pos:.0f}% positifs.")

    return " ".join(parts)


# ═══════════════════════════════════════════════════════════════════════════
# PIPELINE
# ═══════════════════════════════════════════════════════════════════════════

def load_leads_from_db() -> pd.DataFrame:
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM leads ORDER BY id;")
            return pd.DataFrame([dict(r) for r in cur.fetchall()])


def save_scores_to_db(df: pd.DataFrame):
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                ALTER TABLE leads
                ADD COLUMN IF NOT EXISTS recommandation       TEXT,
                ADD COLUMN IF NOT EXISTS date_scoring         TIMESTAMP,
                ADD COLUMN IF NOT EXISTS site_type            TEXT,
                ADD COLUMN IF NOT EXISTS secteur_detected     TEXT,
                ADD COLUMN IF NOT EXISTS score_raw            FLOAT,
                ADD COLUMN IF NOT EXISTS score_besoin_digital FLOAT,
                ADD COLUMN IF NOT EXISTS score_capacite_payer FLOAT,
                ADD COLUMN IF NOT EXISTS score_reputation     FLOAT,
                ADD COLUMN IF NOT EXISTS score_joignabilite   FLOAT,
                ADD COLUMN IF NOT EXISTS score_secteur        FLOAT,
                ADD COLUMN IF NOT EXISTS score_ville          FLOAT,
                ADD COLUMN IF NOT EXISTS bonus_strat          FLOAT,
                ADD COLUMN IF NOT EXISTS bonus_nlp_pos        FLOAT,
                ADD COLUMN IF NOT EXISTS malus_nlp_neg        FLOAT,
                ADD COLUMN IF NOT EXISTS malus_social         FLOAT;
            """)
            conn.commit()
        with conn.cursor() as cur:
            for _, row in df.iterrows():
                cur.execute("""
                    UPDATE leads SET
                        score                = %(score)s,
                        score_raw            = %(score_raw)s,
                        priorite             = %(priorite)s,
                        recommandation       = %(recommandation)s,
                        site_type            = %(site_type)s,
                        secteur_detected     = %(secteur_detected)s,
                        score_besoin_digital = %(score_besoin_digital)s,
                        score_capacite_payer = %(score_capacite_payer)s,
                        score_reputation     = %(score_reputation)s,
                        score_joignabilite   = %(score_joignabilite)s,
                        score_secteur        = %(score_secteur)s,
                        score_ville          = %(score_ville)s,
                        bonus_strat          = %(bonus_strat)s,
                        bonus_nlp_pos        = %(bonus_nlp_pos)s,
                        malus_nlp_neg        = %(malus_nlp_neg)s,
                        malus_social         = %(malus_social)s,
                        date_scoring         = NOW()
                    WHERE id = %(id)s;
                """, {k: (int(v) if k == "id" else v) for k, v in {
                    "id":                   row["id"],
                    "score":                row["score"],
                    "score_raw":            row.get("score_raw", 0),
                    "priorite":             row["priorite"],
                    "recommandation":       row["recommandation"],
                    "site_type":            row.get("site_type", "real"),
                    "secteur_detected":     row.get("secteur_detected", "other"),
                    "score_besoin_digital": row.get("score_besoin_digital", 0),
                    "score_capacite_payer": row.get("score_capacite_payer", 0),
                    "score_reputation":     row.get("score_reputation", 0),
                    "score_joignabilite":   row.get("score_joignabilite", 0),
                    "score_secteur":        row.get("score_secteur", 0),
                    "score_ville":          row.get("score_ville", 0),
                    "bonus_strat":          row.get("bonus_strat", 0),
                    "bonus_nlp_pos":        row.get("bonus_nlp_pos", 0),
                    "malus_nlp_neg":        row.get("malus_nlp_neg", 0),
                    "malus_social":         row.get("malus_social", 0),
                }.items()})
            conn.commit()
    print(f"✅ {len(df)} leads mis à jour en base.")


def save_scores_to_csv(df: pd.DataFrame):
    output_dir = Path(__file__).parent.parent / "data" / "scored"
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"leads_scored_v6_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    cols = [
        "id", "nom", "telephone", "ville", "secteur", "secteur_detected",
        "site_web", "site_type", "note_moyenne", "nb_avis",
        "pct_avis_positif", "pct_avis_negatif",
        "score", "score_raw", "priorite", "recommandation",
        "score_besoin_digital", "score_capacite_payer", "score_reputation",
        "score_joignabilite", "score_secteur", "score_ville",
        "bonus_strat", "bonus_nlp_pos", "malus_nlp_neg", "malus_social",
    ]
    df[[c for c in cols if c in df.columns]].to_csv(
        path, index=False, encoding="utf-8-sig")
    print(f"💾 CSV sauvegardé : {path}")
    return path


def run_scoring_pipeline():
    print("\n" + "═" * 65)
    print("  🎯  MOTEUR DE SCORING v6 — BARÈME LOGIQUE RÉVISÉ")
    print("═" * 65)

    print("\n📥 Chargement des leads…")
    df = load_leads_from_db()
    print(f"   {len(df)} leads chargés.")
    if df.empty:
        print("⚠️  Aucun lead en base.")
        return

    has_nlp = "pct_avis_positif" in df.columns and df["pct_avis_positif"].notna().any()
    print(f"   {'✅' if has_nlp else '⚠️ '} Données NLP : {'disponibles' if has_nlp else 'absentes'}")

    print("\n⚙️  Calcul des scores v6…")
    results = df.apply(compute_score, axis=1, result_type="expand")
    for col in results.columns:
        if col in df.columns:
            df.drop(columns=[col], inplace=True)
    df = pd.concat([df, results], axis=1)

    print("\n" + "═" * 65)
    print("  📊  RAPPORT DE SCORING v6")
    print("═" * 65)
    print(f"  Total leads scorés       : {len(df)}")
    print(f"  Score moyen              : {df['score'].mean():.1f}/100")
    print(f"  Score max                : {df['score'].max():.1f}/100")
    print(f"  Score min                : {df['score'].min():.1f}/100")
    print(f"\n  🔴 Priorité Haute        : {(df['priorite']=='Haute').sum()} leads")
    print(f"  🟡 Priorité Moyenne      : {(df['priorite']=='Moyenne').sum()} leads")
    print(f"  🟢 Priorité Faible       : {(df['priorite']=='Faible').sum()} leads")

    print(f"\n  ── Analyse Site Web ──────────────────────────────────────")
    print(f"  ❌ Aucun site web   : {(df['site_type']=='none').sum():4d} leads (+30 pts)")
    print(f"  📱 Réseau social    : {(df['site_type']=='social').sum():4d} leads (+28 pts, -2 malus)")
    print(f"  ⚠️  Site basique     : {(df['site_type']=='basic').sum():4d} leads (+15 pts)")
    print(f"  ✅ Vrai site web    : {(df['site_type']=='real').sum():4d} leads (+0 pt)")
    print(f"  💎 Bonus strat.     : {(df['bonus_strat']>0).sum():4d} leads (+5 pts)")

    print(f"\n  ── Scores moyens par dimension ───────────────────────────")
    dims = [
        ("score_besoin_digital",  "Besoin digital  ", 30),
        ("score_capacite_payer",  "Capacité à payer", 25),
        ("score_reputation",      "Réputation      ", 15),
        ("score_joignabilite",    "Joignabilité    ", 10),
        ("score_secteur",         "Secteur         ", 10),
        ("score_ville",           "Ville           ", 10),
        ("bonus_strat",           "Bonus strat.    ",  5),
        ("bonus_nlp_pos",         "Bonus NLP +     ",  3),
        ("malus_nlp_neg",         "Malus NLP -     ", -5),
        ("malus_social",          "Malus social    ", -2),
    ]
    for col, label, maxi in dims:
        if col in df.columns:
            print(f"  {label} : {df[col].mean():+5.1f} pts  (max={maxi:+d})")

    # Par secteur
    if "secteur_detected" in df.columns:
        print(f"\n  ── Score moyen par secteur ───────────────────────────────")
        sect_stats = df.groupby("secteur_detected").agg(
            nb=("score", "count"),
            score_moy=("score", "mean"),
            pts_sect=("score_secteur", "first")
        ).sort_values("score_moy", ascending=False)
        for sect, rs in sect_stats.iterrows():
            bar = "█" * int(rs['score_moy'] / 5)
            print(f"  {sect:22s} [{int(rs['nb']):3d}]  {rs['score_moy']:5.1f}/100  {bar}")

    # Top 10
    print("\n" + "─" * 65)
    print("  🏆  TOP 10 LEADS")
    print("─" * 65)
    print(f"  {'Score':>6}  {'Brut':>5}  {'Priorité':8}  {'Secteur':20}  Nom")
    for _, r in df.nlargest(10, "score").iterrows():
        print(f"  [{r['score']:5.1f}] ({r['score_raw']:5.1f})  "
              f"{r['priorite']:8s}  "
              f"{str(r.get('secteur_detected',''))[:18]:18s}  "
              f"{str(r.get('nom',''))[:30]}")

    # Bottom 3
    print("\n" + "─" * 65)
    print("  📋  BOTTOM 3 LEADS")
    print("─" * 65)
    for _, r in df.nsmallest(3, "score").iterrows():
        print(f"  [{r['score']:5.1f}]  {r['priorite']:8s}  {str(r['nom'])[:45]}")

    # Alertes NLP
    if has_nlp and "pct_avis_negatif" in df.columns:
        alertes = df[df["pct_avis_negatif"].fillna(0) > 30]
        if not alertes.empty:
            print("\n" + "─" * 65)
            print("  🚨  ALERTES NLP (> 30% avis négatifs)")
            print("─" * 65)
            for _, r in alertes.iterrows():
                print(f"  😞 {r.get('pct_avis_negatif',0):.0f}%  [{r['score']:5.1f}]  {str(r['nom'])[:40]}")

    print("\n💾 Sauvegarde…")
    save_scores_to_db(df)
    save_scores_to_csv(df)

    print("\n✅ Scoring v6 terminé avec succès !")
    print("   Prochaine étape : python ml/clustering.py\n")
    return df


if __name__ == "__main__":
    df_scored = run_scoring_pipeline()