import os
import argparse
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from datetime import datetime

load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# ── Seuils de priorité ────────────────────────────────────────────────────────
SEUIL_HAUTE   = 70
SEUIL_MOYENNE = 45

# ── Catalogue d'offres ────────────────────────────────────────────────────────
OFFRES = {

    # ─── HAUTE PRIORITÉ ───────────────────────────────────────────────────────
    "H1": {
        "action":     "Création site vitrine professionnel + SEO local",
        "type_offre": "Pack Premium",
        "urgence":    "Immédiate",
        "detail":     "Business populaire sans présence web — opportunité maximale",
    },
    "H2": {
        "action":     "Pack complet : Site web + Réseaux sociaux + Google Ads",
        "type_offre": "Pack 360°",
        "urgence":    "Immédiate",
        "detail":     "Fort potentiel, forte réputation, aucune présence digitale",
    },
    "H3": {
        "action":     "Gestion réputation + Réponse aux avis + SEO",
        "type_offre": "Pack Réputation",
        "urgence":    "Immédiate",
        "detail":     "Avis très positifs non exploités — levier marketing puissant",
    },
    "H4": {
        "action":     "Création site vitrine + Campagne Google Maps",
        "type_offre": "Pack Visibilité",
        "urgence":    "Immédiate",
        "detail":     "Business très visible sur Maps mais sans site web",
    },
    "H5": {
        "action":     "Refonte site web + Stratégie digitale complète",
        "type_offre": "Pack Transformation",
        "urgence":    "Immédiate",
        "detail":     "Site obsolète malgré un business actif et bien noté",
    },

    # ─── MOYENNE PRIORITÉ ─────────────────────────────────────────────────────
    "M1": {
        "action":     "Stratégie réseaux sociaux + Community management",
        "type_offre": "Pack Social Media",
        "urgence":    "Planifiée",
        "detail":     "Présence digitale partielle — renforcer l'engagement client",
    },
    "M2": {
        "action":     "Optimisation SEO local + Google Business Profile",
        "type_offre": "Service SEO",
        "urgence":    "Planifiée",
        "detail":     "Site existant mais peu visible localement",
    },
    "M3": {
        "action":     "Campagne Google Ads + Facebook Ads ciblée",
        "type_offre": "Pack Publicité",
        "urgence":    "Planifiée",
        "detail":     "Potentiel commercial identifié, manque de visibilité payante",
    },
    "M4": {
        "action":     "Gestion et collecte d'avis clients + E-réputation",
        "type_offre": "Service Réputation",
        "urgence":    "Planifiée",
        "detail":     "Peu d'avis Google — améliorer la crédibilité en ligne",
    },
    "M5": {
        "action":     "Création page professionnelle + contenu régulier",
        "type_offre": "Pack Réseaux Sociaux",
        "urgence":    "Planifiée",
        "detail":     "Présence sociale absente ou inactive",
    },

    # ─── FAIBLE PRIORITÉ ──────────────────────────────────────────────────────
    "F1": {
        "action":     "Audit digital complet + rapport recommandations",
        "type_offre": "Audit",
        "urgence":    "Long terme",
        "detail":     "Lead digitalisé — identifier des axes d'amélioration",
    },
    "F2": {
        "action":     "Newsletter mensuelle + veille concurrentielle",
        "type_offre": "Nurturing",
        "urgence":    "Long terme",
        "detail":     "Lead non prioritaire — maintenir le contact",
    },
    "F3": {
        "action":     "Proposition de partenariat ou référencement croisé",
        "type_offre": "Partenariat",
        "urgence":    "Long terme",
        "detail":     "Agence ou business déjà digital — opportunité de co-marketing",
    },
    "F4": {
        "action":     "Optimisation des performances site existant",
        "type_offre": "Service Technique",
        "urgence":    "Long terme",
        "detail":     "Site présent mais améliorable (vitesse, mobile, UX)",
    },
}


def generer_recommandation(lead: dict) -> dict:
    """
    Génère une recommandation commerciale personnalisée pour un lead.

    Retourne un dict avec :
        - code          : code de l'offre (H1, M2, F3...)
        - priorite_reco : Haute / Moyenne / Faible
        - action        : texte de l'action recommandée
        - type_offre    : type de pack/service
        - urgence       : niveau d'urgence
        - raison        : justification personnalisée
        - score         : score du lead
        - emoji         : indicateur visuel
    """
    score         = lead.get("score") or 0
    site_type     = lead.get("site_type") or "none"
    nb_avis       = lead.get("nb_avis") or 0
    note          = lead.get("note_moyenne") or 0
    pct_pos       = lead.get("pct_avis_positif") or 0
    pct_neg       = lead.get("pct_avis_negatif") or 0
    cluster_id    = lead.get("cluster_id")
    secteur       = (lead.get("secteur_detected") or lead.get("secteur") or "").lower()

    # ─── HAUTE PRIORITÉ (score ≥ 70) ─────────────────────────────────────────
    if score >= SEUIL_HAUTE:
        emoji = "🔴"
        priorite_reco = "Haute"

        if site_type == "none" and nb_avis >= 50 and note >= 4.0:
            code = "H2"
            raison = (f"Business très populaire ({nb_avis} avis, note {note}/5) "
                      f"sans aucune présence web — ROI maximal garanti")

        elif site_type == "none" and pct_pos >= 70:
            code = "H3"
            raison = (f"{pct_pos:.0f}% d'avis positifs non exploités digitalement — "
                      f"levier e-réputation puissant")

        elif site_type == "none" and nb_avis >= 20:
            code = "H1"
            raison = (f"Business actif ({nb_avis} avis Google) sans site web — "
                      f"opportunité immédiate de création site vitrine")

        elif site_type == "none":
            code = "H4"
            raison = (f"Aucune présence web malgré un score fort ({score:.0f}/100) — "
                      f"acquisition client possible via Google Maps + site")

        elif site_type in ("basic", "old"):
            code = "H5"
            raison = (f"Site web obsolète pour un business actif (score {score:.0f}/100) — "
                      f"refonte urgente pour capter la clientèle en ligne")

        else:
            code = "H3"
            raison = (f"Haute priorité (score {score:.0f}/100) — "
                      f"optimiser la présence digitale existante")

    # ─── MOYENNE PRIORITÉ (45 ≤ score < 70) ──────────────────────────────────
    elif score >= SEUIL_MOYENNE:
        emoji = "🟡"
        priorite_reco = "Moyenne"

        if site_type == "social":
            code = "M1"
            raison = (f"Présence uniquement sur réseaux sociaux — "
                      f"créer un site web pour crédibiliser le business")

        elif site_type == "none" and nb_avis < 20:
            code = "M4"
            raison = (f"Peu d'avis Google ({nb_avis}) — "
                      f"stratégie de collecte d'avis pour booster la visibilité")

        elif site_type in ("real", "basic") and nb_avis < 30:
            code = "M2"
            raison = (f"Site présent mais faible notoriété locale ({nb_avis} avis) — "
                      f"SEO local et Google Business Profile")

        elif pct_neg > 30:
            code = "M4"
            raison = (f"{pct_neg:.0f}% d'avis négatifs détectés — "
                      f"gestion de l'e-réputation prioritaire")

        elif secteur in ("restaurant", "spa", "hotel", "clinique"):
            code = "M3"
            raison = (f"Secteur à fort potentiel ({secteur}) — "
                      f"campagne publicitaire ciblée pour augmenter la visibilité")

        else:
            code = "M5"
            raison = (f"Potentiel moyen (score {score:.0f}/100) — "
                      f"développer la présence sur les réseaux sociaux")

    # ─── FAIBLE PRIORITÉ (score < 45) ────────────────────────────────────────
    else:
        emoji = "🟢"
        priorite_reco = "Faible"

        if secteur in ("agence digitale", "digital", "marketing"):
            code = "F3"
            raison = (f"Agence digitale — opportunité de partenariat "
                      f"plutôt que de prestation directe")

        elif site_type == "real" and nb_avis >= 30:
            code = "F1"
            raison = (f"Business digitalisé ({nb_avis} avis, site présent) — "
                      f"audit pour identifier des axes d'amélioration")

        elif cluster_id == 1:  # Cluster "Digital établi"
            code = "F4"
            raison = (f"Lead du cluster 'Digital établi' — "
                      f"optimisation technique du site existant")

        else:
            code = "F2"
            raison = (f"Score faible ({score:.0f}/100) — "
                      f"maintenir le contact via newsletter, recontacter dans 6 mois")

    offre = OFFRES[code]
    return {
        "code":          code,
        "priorite_reco": priorite_reco,
        "emoji":         emoji,
        "action":        offre["action"],
        "type_offre":    offre["type_offre"],
        "urgence":       offre["urgence"],
        "raison":        raison,
        "score":         round(score, 1),
    }


def get_conn():
    return psycopg2.connect(**DB_CONFIG)


def ajouter_colonne_si_manquante():
    """Ajoute les colonnes de recommandation si elles n'existent pas."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT column_name FROM information_schema.columns
                WHERE table_name = 'leads';
            """)
            cols = {r[0] for r in cur.fetchall()}

            if "code_recommandation" not in cols:
                cur.execute("ALTER TABLE leads ADD COLUMN code_recommandation VARCHAR(5);")
            if "type_offre" not in cols:
                cur.execute("ALTER TABLE leads ADD COLUMN type_offre VARCHAR(50);")
            if "urgence_reco" not in cols:
                cur.execute("ALTER TABLE leads ADD COLUMN urgence_reco VARCHAR(20);")
            if "raison_reco" not in cols:
                cur.execute("ALTER TABLE leads ADD COLUMN raison_reco TEXT;")
            if "recommandation" not in cols:
                cur.execute("ALTER TABLE leads ADD COLUMN recommandation TEXT;")

        conn.commit()
    print("✅ Colonnes de recommandation vérifiées/ajoutées.")


def appliquer_recommandations(lead_id: int = None, verbose: bool = True):
    """Calcule et sauvegarde les recommandations en base."""

    ajouter_colonne_si_manquante()

    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if lead_id:
                cur.execute("SELECT * FROM leads WHERE id = %s;", (lead_id,))
            else:
                cur.execute("SELECT * FROM leads WHERE score IS NOT NULL ORDER BY score DESC;")
            leads = [dict(r) for r in cur.fetchall()]

    if not leads:
        print("⚠️  Aucun lead trouvé.")
        return

    print(f"\n{'═'*65}")
    print(f"  🎯  MOTEUR DE RECOMMANDATIONS — {len(leads)} leads")
    print(f"{'═'*65}\n")

    stats = {"Haute": 0, "Moyenne": 0, "Faible": 0}
    resultats = []

    with get_conn() as conn:
        with conn.cursor() as cur:
            for lead in leads:
                reco = generer_recommandation(lead)
                stats[reco["priorite_reco"]] += 1

                cur.execute("""
                    UPDATE leads SET
                        recommandation      = %s,
                        code_recommandation = %s,
                        type_offre          = %s,
                        urgence_reco        = %s,
                        raison_reco         = %s
                    WHERE id = %s;
                """, (
                    reco["action"],
                    reco["code"],
                    reco["type_offre"],
                    reco["urgence"],
                    reco["raison"],
                    lead["id"],
                ))

                resultats.append({**lead, **reco})

                if verbose:
                    print(f"  {reco['emoji']} [{reco['code']}] {lead['nom'][:40]:<40} "
                          f"score={reco['score']:>5.1f}  {reco['urgence']:<12}  "
                          f"{reco['action'][:45]}")

        conn.commit()

    # Résumé
    print(f"\n{'─'*65}")
    print(f"  ✅ Recommandations appliquées à {len(leads)} leads")
    print(f"  🔴 Haute priorité  : {stats['Haute']:>3} leads → Contacter immédiatement")
    print(f"  🟡 Moyenne priorité: {stats['Moyenne']:>3} leads → Planifier cette semaine")
    print(f"  🟢 Faible priorité : {stats['Faible']:>3} leads → Nurturing long terme")
    print(f"{'─'*65}\n")

    return resultats


def afficher_resume():
    """Affiche un résumé des recommandations par type d'offre."""
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT
                    urgence_reco,
                    type_offre,
                    COUNT(*) as nb,
                    ROUND(AVG(score)::numeric, 1) as score_moyen
                FROM leads
                WHERE urgence_reco IS NOT NULL
                GROUP BY urgence_reco, type_offre
                ORDER BY
                    CASE urgence_reco
                        WHEN 'Immédiate'  THEN 1
                        WHEN 'Planifiée'  THEN 2
                        WHEN 'Long terme' THEN 3
                    END,
                    nb DESC;
            """)
            rows = cur.fetchall()

    print(f"\n{'═'*65}")
    print(f"  📊  RÉSUMÉ DES RECOMMANDATIONS PAR TYPE D'OFFRE")
    print(f"{'═'*65}")
    col_offre = "Type d'offre"
    print(f"  {'Urgence':<14} {col_offre:<28} {'Leads':>6}  {'Score moy':>9}")
    print(f"  {'─'*60}")
    for r in rows:
        emoji = {"Immédiate": "🔴", "Planifiée": "🟡", "Long terme": "🟢"}.get(r["urgence_reco"], "⚪")
        print(f"  {emoji} {r['urgence_reco']:<12} {r['type_offre']:<28} {r['nb']:>6}  {r['score_moyen']:>8.1f}/100")
    print(f"{'─'*65}\n")


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Moteur de recommandations leads")
    parser.add_argument("--lead_id", type=int, help="Traiter un seul lead (par ID)")
    parser.add_argument("--resume",  action="store_true", help="Afficher le résumé seulement")
    parser.add_argument("--quiet",   action="store_true", help="Mode silencieux")
    args = parser.parse_args()

    if args.resume:
        afficher_resume()
    else:
        appliquer_recommandations(
            lead_id=args.lead_id,
            verbose=not args.quiet
        )
        if not args.lead_id:
            afficher_resume()


def run_recommandation_pipeline():
    appliquer_recommandations(verbose=True)
    afficher_resume()