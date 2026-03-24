import os
import math
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from flask import Flask, jsonify, request, abort
from flask_cors import CORS
from datetime import datetime
import argparse

load_dotenv()

app = Flask(__name__)
CORS(app)  # Autoriser les requêtes cross-origin (dashboard, front-end)

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

API_VERSION = "1.0"
DEFAULT_PER_PAGE = 20
MAX_PER_PAGE     = 100


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS DB
# ═══════════════════════════════════════════════════════════════════════════

def get_conn():
    return psycopg2.connect(**DB_CONFIG)


def query(sql: str, params=None) -> list:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params or ())
            return [dict(r) for r in cur.fetchall()]


def query_one(sql: str, params=None) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def success(data, meta: dict = None, status: int = 200):
    resp = {"success": True, "data": data}
    if meta:
        resp["meta"] = meta
    return jsonify(resp), status


def error(message: str, status: int = 400):
    return jsonify({"success": False, "error": message}), status


# ═══════════════════════════════════════════════════════════════════════════
# COLONNES DISPONIBLES
# ═══════════════════════════════════════════════════════════════════════════

def get_lead_columns() -> str:
    """Retourne les colonnes disponibles dans la table leads."""
    ALWAYS = [
        "id", "nom", "telephone", "adresse", "ville",
        "secteur", "site_web",
        "note_moyenne", "nb_avis",
        "score", "priorite",
    ]
    OPTIONAL = [
        "email", "secteur_detected", "site_type",
        "pct_avis_positif", "pct_avis_negatif",
        "score_raw", "recommandation",
        "cluster_id", "cluster_label",
        "score_besoin_digital", "score_capacite_payer",
        "score_reputation", "score_joignabilite",
        "score_secteur", "score_ville",
        "bonus_strat", "bonus_nlp_pos", "malus_nlp_neg", "malus_social",
        "date_scoring",
    ]
    try:
        rows = query("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'leads';
        """)
        existing = {r["column_name"] for r in rows}
        cols = ALWAYS + [c for c in OPTIONAL if c in existing]
        return ", ".join(cols)
    except Exception:
        return ", ".join(ALWAYS)

LEAD_COLUMNS = get_lead_columns()

SORTABLE_COLS = {
    "score", "nb_avis", "note_moyenne", "nom",
    "score_besoin_digital", "score_capacite_payer",
    "score_reputation", "date_scoring", "id",
}


# ═══════════════════════════════════════════════════════════════════════════
# ROUTES
# ═══════════════════════════════════════════════════════════════════════════

@app.route("/api/health", methods=["GET"])
def health():
    """Santé de l'API et de la base de données."""
    try:
        row = query_one("SELECT COUNT(*) as nb FROM leads;")
        return success({
            "status":      "ok",
            "api_version": API_VERSION,
            "timestamp":   datetime.now().isoformat(),
            "db":          "connected",
            "nb_leads":    row["nb"] if row else 0,
        })
    except Exception as e:
        return error(f"DB error: {e}", 503)


# ── GET /api/leads ──────────────────────────────────────────────────────────
@app.route("/api/leads", methods=["GET"])
def get_leads():
    """
    Liste paginée des leads avec filtres.

    Query params :
        secteur, priorite, cluster_id, site_type, ville
        score_min, score_max
        page (défaut 1), per_page (défaut 20, max 100)
        sort (défaut score), order (asc|desc)
        search  → recherche dans le nom
    """
    # ── Filtres ─────────────────────────────────────────────────────────────
    filters = []
    params  = []

    secteur    = request.args.get("secteur")
    priorite   = request.args.get("priorite")
    cluster_id = request.args.get("cluster_id")
    site_type  = request.args.get("site_type")
    ville      = request.args.get("ville")
    score_min  = request.args.get("score_min", type=float)
    score_max  = request.args.get("score_max", type=float)
    search     = request.args.get("search")

    if secteur:
        filters.append("(secteur = %s OR secteur_detected = %s)")
        params += [secteur, secteur]
    if priorite:
        filters.append("priorite = %s")
        params.append(priorite)
    if cluster_id is not None:
        filters.append("cluster_id = %s")
        params.append(int(cluster_id))
    if site_type:
        filters.append("site_type = %s")
        params.append(site_type)
    if ville:
        filters.append("ville ILIKE %s")
        params.append(f"%{ville}%")
    if score_min is not None:
        filters.append("score >= %s")
        params.append(score_min)
    if score_max is not None:
        filters.append("score <= %s")
        params.append(score_max)
    if search:
        filters.append("nom ILIKE %s")
        params.append(f"%{search}%")

    where = ("WHERE " + " AND ".join(filters)) if filters else ""

    # ── Tri ─────────────────────────────────────────────────────────────────
    sort  = request.args.get("sort", "score")
    order = request.args.get("order", "desc").upper()
    if sort not in SORTABLE_COLS:
        sort = "score"
    if order not in ("ASC", "DESC"):
        order = "DESC"

    # ── Pagination ───────────────────────────────────────────────────────────
    page     = max(1, request.args.get("page", 1, type=int))
    per_page = min(MAX_PER_PAGE,
                   max(1, request.args.get("per_page", DEFAULT_PER_PAGE, type=int)))
    offset   = (page - 1) * per_page

    # ── Count total ──────────────────────────────────────────────────────────
    count_row = query_one(f"SELECT COUNT(*) as nb FROM leads {where};", params)
    total     = count_row["nb"] if count_row else 0
    pages     = math.ceil(total / per_page) if total else 1

    # ── Données ──────────────────────────────────────────────────────────────
    sql = f"""
        SELECT {LEAD_COLUMNS}
        FROM leads
        {where}
        ORDER BY {sort} {order} NULLS LAST
        LIMIT %s OFFSET %s;
    """
    leads = query(sql, params + [per_page, offset])

    return success(leads, meta={
        "total":    total,
        "page":     page,
        "per_page": per_page,
        "pages":    pages,
        "sort":     sort,
        "order":    order,
        "filters":  {k: v for k, v in {
            "secteur": secteur, "priorite": priorite,
            "cluster_id": cluster_id, "site_type": site_type,
            "ville": ville, "score_min": score_min,
            "score_max": score_max, "search": search,
        }.items() if v is not None},
    })


# ── GET /api/leads/top ──────────────────────────────────────────────────────
@app.route("/api/leads/top", methods=["GET"])
def get_top_leads():
    """Top N leads par score (défaut N=10)."""
    n = min(50, max(1, request.args.get("n", 10, type=int)))
    secteur = request.args.get("secteur")

    where  = "WHERE score IS NOT NULL"
    params = []
    if secteur:
        where += " AND (secteur = %s OR secteur_detected = %s)"
        params += [secteur, secteur]

    leads = query(f"""
        SELECT {LEAD_COLUMNS}
        FROM leads {where}
        ORDER BY score DESC NULLS LAST
        LIMIT %s;
    """, params + [n])

    return success(leads, meta={"n": n, "secteur": secteur})


# ── GET /api/leads/stats ────────────────────────────────────────────────────
@app.route("/api/leads/stats", methods=["GET"])
def get_stats():
    """Statistiques globales du pipeline."""
    stats = query_one("""
        SELECT
            COUNT(*)                                            AS total_leads,
            ROUND(AVG(score)::numeric, 1)                       AS score_moyen,
            ROUND(MAX(score)::numeric, 1)                       AS score_max,
            ROUND(MIN(score)::numeric, 1)                       AS score_min,
            SUM(CASE WHEN priorite = 'Haute'   THEN 1 ELSE 0 END) AS haute,
            SUM(CASE WHEN priorite = 'Moyenne' THEN 1 ELSE 0 END) AS moyenne,
            SUM(CASE WHEN priorite = 'Faible'  THEN 1 ELSE 0 END) AS faible,
            SUM(CASE WHEN site_type = 'none'   THEN 1 ELSE 0 END) AS sans_site,
            SUM(CASE WHEN site_type = 'social' THEN 1 ELSE 0 END) AS social_only,
            SUM(CASE WHEN site_type = 'real'   THEN 1 ELSE 0 END) AS avec_site,
            SUM(CASE WHEN bonus_strat > 0      THEN 1 ELSE 0 END) AS leads_bonus,
            ROUND(AVG(nb_avis)::numeric, 1)                     AS nb_avis_moyen,
            ROUND(AVG(note_moyenne)::numeric, 2)                 AS note_moyenne_globale
        FROM leads
        WHERE score IS NOT NULL;
    """)

    # Stats par secteur
    par_secteur = query("""
        SELECT
            COALESCE(secteur_detected, secteur, 'other') AS secteur,
            COUNT(*)                        AS nb_leads,
            ROUND(AVG(score)::numeric, 1)   AS score_moyen,
            SUM(CASE WHEN priorite = 'Haute' THEN 1 ELSE 0 END) AS priorite_haute
        FROM leads
        WHERE score IS NOT NULL
        GROUP BY COALESCE(secteur_detected, secteur, 'other')
        ORDER BY score_moyen DESC;
    """)

    # Stats par cluster
    par_cluster = query("""
        SELECT
            cluster_id,
            cluster_label,
            COUNT(*)                        AS nb_leads,
            ROUND(AVG(score)::numeric, 1)   AS score_moyen
        FROM leads
        WHERE cluster_id IS NOT NULL
        GROUP BY cluster_id, cluster_label
        ORDER BY score_moyen DESC;
    """)

    # NLP stats
    nlp = query_one("""
        SELECT
            COUNT(*) FILTER (WHERE pct_avis_positif IS NOT NULL) AS leads_avec_nlp,
            ROUND(AVG(pct_avis_positif)::numeric, 1)             AS pct_positif_moyen,
            COUNT(*) FILTER (WHERE pct_avis_negatif > 30)        AS alertes_nlp
        FROM leads;
    """)

    return success({
        "global":      stats,
        "par_secteur": par_secteur,
        "par_cluster": par_cluster,
        "nlp":         nlp,
        "generated_at": datetime.now().isoformat(),
    })


# ── GET /api/leads/secteurs ─────────────────────────────────────────────────
@app.route("/api/leads/secteurs", methods=["GET"])
def get_secteurs():
    """Liste des secteurs disponibles avec comptage."""
    secteurs = query("""
        SELECT
            COALESCE(secteur_detected, secteur, 'other') AS secteur,
            COUNT(*)                      AS nb_leads,
            ROUND(AVG(score)::numeric, 1) AS score_moyen,
            ROUND(MAX(score)::numeric, 1) AS score_max
        FROM leads
        GROUP BY COALESCE(secteur_detected, secteur, 'other')
        ORDER BY nb_leads DESC;
    """)
    return success(secteurs)


# ── GET /api/leads/clusters ─────────────────────────────────────────────────
@app.route("/api/leads/clusters", methods=["GET"])
def get_clusters():
    """Résumé des clusters K-Means."""
    clusters = query("""
        SELECT
            cluster_id,
            cluster_label,
            COUNT(*)                        AS nb_leads,
            ROUND(AVG(score)::numeric, 1)   AS score_moyen,
            ROUND(MIN(score)::numeric, 1)   AS score_min,
            ROUND(MAX(score)::numeric, 1)   AS score_max,
            SUM(CASE WHEN site_type='none'   THEN 1 ELSE 0 END) AS sans_site,
            SUM(CASE WHEN priorite='Haute'   THEN 1 ELSE 0 END) AS priorite_haute
        FROM leads
        WHERE cluster_id IS NOT NULL
        GROUP BY cluster_id, cluster_label
        ORDER BY score_moyen DESC;
    """)
    return success(clusters)


# ── GET /api/leads/<id> ─────────────────────────────────────────────────────
@app.route("/api/leads/<int:lead_id>", methods=["GET"])
def get_lead(lead_id: int):
    """Détail complet d'un lead + ses avis."""
    lead = query_one(f"""
        SELECT {LEAD_COLUMNS}
        FROM leads WHERE id = %s;
    """, (lead_id,))

    if not lead:
        return error(f"Lead {lead_id} introuvable.", 404)

    # Avis associés
    avis = query("""
        SELECT id, auteur, note_avis, date_avis, texte, sentiment, sentiment_score
        FROM avis
        WHERE lead_id = %s
        ORDER BY id;
    """, (lead_id,))

    lead["avis"] = avis
    lead["nb_avis_collectes"] = len(avis)

    return success(lead)


# ── POST /api/leads/<id>/score ──────────────────────────────────────────────
@app.route("/api/leads/<int:lead_id>/score", methods=["POST"])
def rescore_lead(lead_id: int):
    """
    Rescorer un lead manuellement via l'API.
    Importe et appelle compute_score() du scoring engine.
    """
    lead = query_one("SELECT * FROM leads WHERE id = %s;", (lead_id,))
    if not lead:
        return error(f"Lead {lead_id} introuvable.", 404)

    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent.parent))
        from scoring.scoring_engine import compute_score

        result = compute_score(lead)

        # Mettre à jour en base
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE leads SET
                        score        = %s,
                        priorite     = %s,
                        recommandation = %s,
                        date_scoring = NOW()
                    WHERE id = %s;
                """, (result["score"], result["priorite"],
                      result["recommandation"], lead_id))
            conn.commit()

        return success({
            "lead_id":       lead_id,
            "nom":           lead.get("nom"),
            "score":         result["score"],
            "priorite":      result["priorite"],
            "recommandation": result["recommandation"],
            "detail":        {k: v for k, v in result.items()
                              if k.startswith("score_")},
        })
    except Exception as e:
        return error(f"Erreur scoring : {e}", 500)


# ── GET /api/leads/alertes ──────────────────────────────────────────────────
@app.route("/api/leads/alertes", methods=["GET"])
def get_alertes():
    """Leads avec alertes NLP (> 30% avis négatifs)."""
    alertes = query("""
        SELECT id, nom, secteur_detected, ville, score, priorite,
               pct_avis_negatif, pct_avis_positif, nb_avis, note_moyenne,
               recommandation
        FROM leads
        WHERE pct_avis_negatif > 30
        ORDER BY pct_avis_negatif DESC;
    """)
    return success(alertes, meta={"nb_alertes": len(alertes)})

# ════════════════════════════════════════════════════════════════════════════
# PATCH app.py — Ajouter ces 2 endpoints dans api/app.py
# Coller après l'endpoint /api/leads/alertes
# ════════════════════════════════════════════════════════════════════════════

# ── GET /api/leads/recommandations ──────────────────────────────────────────
@app.route("/api/leads/recommandations", methods=["GET"])
def get_recommandations():
    """
    Recommandations commerciales groupées par priorité.

    Query params :
        ?priorite=Haute|Moyenne|Faible
        ?urgence=Immédiate|Planifiée|Long terme
        ?secteur=restaurant
        ?n=20  (nombre max de leads, défaut 50)
    """
    priorite = request.args.get("priorite")
    urgence  = request.args.get("urgence")
    secteur  = request.args.get("secteur")
    n        = min(200, max(1, request.args.get("n", 50, type=int)))

    filters = ["urgence_reco IS NOT NULL", "score IS NOT NULL"]
    params  = []

    if priorite:
        filters.append("urgence_reco = %s")
        params.append(priorite)
    if urgence:
        filters.append("urgence_reco = %s")
        params.append(urgence)
    if secteur:
        filters.append("(secteur = %s OR secteur_detected = %s)")
        params += [secteur, secteur]

    where = "WHERE " + " AND ".join(filters)

    # Données leads avec recommandations
    leads = query(f"""
        SELECT
            id, nom, secteur_detected, ville, score, priorite,
            site_type, nb_avis, note_moyenne,
            recommandation, code_recommandation, type_offre,
            urgence_reco, raison_reco,
            pct_avis_positif, pct_avis_negatif,
            cluster_id, cluster_label
        FROM leads
        {where}
        ORDER BY
            CASE urgence_reco
                WHEN 'Immédiate'  THEN 1
                WHEN 'Planifiée'  THEN 2
                WHEN 'Long terme' THEN 3
                ELSE 4
            END,
            score DESC NULLS LAST
        LIMIT %s;
    """, params + [n])

    # Résumé par priorité
    resume = query("""
        SELECT
            urgence_reco,
            type_offre,
            COUNT(*) as nb_leads,
            ROUND(AVG(score)::numeric, 1) as score_moyen,
            ROUND(MAX(score)::numeric, 1) as score_max
        FROM leads
        WHERE urgence_reco IS NOT NULL AND score IS NOT NULL
        GROUP BY urgence_reco, type_offre
        ORDER BY
            CASE urgence_reco
                WHEN 'Immédiate'  THEN 1
                WHEN 'Planifiée'  THEN 2
                WHEN 'Long terme' THEN 3
            END, nb_leads DESC;
    """)

    # KPIs
    kpis = query_one("""
        SELECT
            COUNT(*) FILTER (WHERE urgence_reco = 'Immédiate')  AS haute_priorite,
            COUNT(*) FILTER (WHERE urgence_reco = 'Planifiée')  AS moyenne_priorite,
            COUNT(*) FILTER (WHERE urgence_reco = 'Long terme') AS faible_priorite,
            COUNT(*) FILTER (WHERE urgence_reco IS NOT NULL)    AS total_avec_reco
        FROM leads WHERE score IS NOT NULL;
    """)

    return success({
        "leads":  leads,
        "resume": resume,
        "kpis":   kpis,
    }, meta={
        "total":    len(leads),
        "filters":  {"priorite": priorite, "urgence": urgence, "secteur": secteur},
    })


# ── GET /api/leads/<id>/recommandation ──────────────────────────────────────
@app.route("/api/leads/<int:lead_id>/recommandation", methods=["GET", "POST"])
def get_lead_recommandation(lead_id: int):
    """
    GET  → Recommandation actuelle d'un lead
    POST → Recalculer la recommandation d'un lead
    """
    lead = query_one("SELECT * FROM leads WHERE id = %s;", (lead_id,))
    if not lead:
        return error(f"Lead {lead_id} introuvable.", 404)

    if request.method == "POST":
        # Recalculer via le moteur
        try:
            import sys
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).parent.parent))
            from recommandation_engine import generer_recommandation

            reco = generer_recommandation(lead)

            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        UPDATE leads SET
                            recommandation      = %s,
                            code_recommandation = %s,
                            type_offre          = %s,
                            urgence_reco        = %s,
                            raison_reco         = %s
                        WHERE id = %s;
                    """, (
                        reco["action"], reco["code"], reco["type_offre"],
                        reco["urgence"], reco["raison"], lead_id
                    ))
                conn.commit()

            return success({
                "lead_id":      lead_id,
                "nom":          lead.get("nom"),
                "score":        reco["score"],
                "priorite":     reco["priorite_reco"],
                "recommandation": reco,
            })
        except Exception as e:
            return error(f"Erreur recommandation : {e}", 500)

    # GET — retourner la recommandation existante
    return success({
        "lead_id":           lead_id,
        "nom":               lead.get("nom"),
        "score":             lead.get("score"),
        "priorite":          lead.get("priorite"),
        "recommandation":    lead.get("recommandation"),
        "code":              lead.get("code_recommandation"),
        "type_offre":        lead.get("type_offre"),
        "urgence":           lead.get("urgence_reco"),
        "raison":            lead.get("raison_reco"),
    })

# ── Mettre à jour print_routes() dans app.py — ajouter ces 2 lignes :
# ("GET",  "/api/leads/recommandations",       "Recommandations par priorité"),
# ("GET/POST", "/api/leads/<id>/recommandation", "Recommandation d'un lead"),
# ═══════════════════════════════════════════════════════════════════════════
# GESTION DES ERREURS
# ═══════════════════════════════════════════════════════════════════════════

@app.errorhandler(404)
def not_found(e):
    return error("Route introuvable.", 404)


@app.errorhandler(405)
def method_not_allowed(e):
    return error("Méthode HTTP non autorisée.", 405)


@app.errorhandler(500)
def internal_error(e):
    return error("Erreur interne du serveur.", 500)


# ═══════════════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ═══════════════════════════════════════════════════════════════════════════

def print_routes():
    print("\n  ── Endpoints disponibles ─────────────────────────────────")
    routes = [
        ("GET",  "/api/health",           "Santé de l'API"),
        ("GET",  "/api/leads",            "Liste paginée (filtres, tri)"),
        ("GET",  "/api/leads/top",        "Top N leads par score"),
        ("GET",  "/api/leads/stats",      "Statistiques globales"),
        ("GET",  "/api/leads/secteurs",   "Liste des secteurs"),
        ("GET",  "/api/leads/clusters",   "Résumé des clusters"),
        ("GET",  "/api/leads/alertes",    "Alertes NLP"),
        ("GET",  "/api/leads/<id>",       "Détail d'un lead + avis"),
        ("POST", "/api/leads/<id>/score", "Rescorer un lead"),
    ]
    for method, route, desc in routes:
        print(f"  {method:5s}  {route:35s}  {desc}")
    print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="API Flask — Leads")
    parser.add_argument("--port",  type=int,  default=5000)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--host",  type=str,  default="0.0.0.0")
    args = parser.parse_args()

    print("\n" + "═" * 65)
    print("  🚀  API REST FLASK — SYSTÈME DE LEADS")
    print("═" * 65)
    print(f"  URL     : http://localhost:{args.port}")
    print(f"  Version : {API_VERSION}")
    print(f"  Debug   : {args.debug}")
    print_routes()

    app.run(host=args.host, port=args.port, debug=args.debug)