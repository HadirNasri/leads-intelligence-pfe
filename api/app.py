import os
import sys
import math
import logging
import bcrypt
from pathlib import Path
from datetime import datetime, timedelta

import psycopg2
from psycopg2 import pool as pg_pool
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_jwt_extended import (
    JWTManager, jwt_required, create_access_token, get_jwt_identity, get_jwt
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# ═══════════════════════════════════════════════════════════════════════════
# INITIALISATION
# ═══════════════════════════════════════════════════════════════════════════

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("leads_api")

app = Flask(__name__)

ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
CORS(app, origins=ALLOWED_ORIGINS, supports_credentials=True)

_jwt_secret = os.getenv("JWT_SECRET_KEY")
if not _jwt_secret:
    raise RuntimeError(
        "❌ JWT_SECRET_KEY manquante dans .env\n"
        "   Ajoutez JWT_SECRET_KEY=<une_clé_longue> dans votre .env"
    )
app.config["JWT_SECRET_KEY"] = _jwt_secret
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=8)
jwt = JWTManager(app)
@app.errorhandler(500)
def handle_500(e):
    import traceback
    logger.error("ERREUR 500:\n%s", traceback.format_exc())
    return jsonify({"success": False, "error": str(e), "trace": traceback.format_exc()}), 500

# Après — force memory:// si Redis non disponible
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["200 per hour", "30 per minute"],
    storage_uri="memory://",   # ← force memory, ignore .env
)

API_VERSION      = "1.0"
DEFAULT_PER_PAGE = 20
MAX_PER_PAGE     = 100

# ═══════════════════════════════════════════════════════════════════════════
# BASE DE DONNÉES — Pool de connexions
# ═══════════════════════════════════════════════════════════════════════════

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

_pool: pg_pool.ThreadedConnectionPool = None


def get_pool() -> pg_pool.ThreadedConnectionPool:
    global _pool
    if _pool is None or _pool.closed:
        _pool = pg_pool.ThreadedConnectionPool(minconn=2, maxconn=10, **DB_CONFIG)
        logger.info("Pool PostgreSQL initialisé (min=2, max=10)")
    return _pool


def get_conn():
    return get_pool().getconn()


def release_conn(conn):
    get_pool().putconn(conn)


def query(sql: str, params=None) -> list:
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params or ())
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:
        conn.rollback()
        logger.error("Erreur SQL: %s | err=%s", sql[:80], e)
        raise
    finally:
        release_conn(conn)


def query_one(sql: str, params=None) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params=None) -> None:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error("Erreur execute: %s | err=%s", sql[:80], e)
        raise
    finally:
        release_conn(conn)


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS RÉPONSE
# ═══════════════════════════════════════════════════════════════════════════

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
    ALWAYS = [
        "id", "nom", "telephone", "adresse", "ville",
        "secteur", "site_web", "note_moyenne", "nb_avis",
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
# SCORING ENGINE
# ═══════════════════════════════════════════════════════════════════════════

sys.path.insert(0, str(Path(__file__).parent.parent))
try:
    import pandas as pd
    from scoring.scoring_engine import validate_scoring, compute_confidence

    def compute_score(lead: dict) -> dict:
        df = pd.DataFrame([lead])
        _, df_out = validate_scoring(df)
        row = df_out.iloc[0]

        score    = float(row.get("score", 0))
        priorite = str(row.get("priorite", "Faible"))
        confiance = compute_confidence(row)

        recommandations = {
            "Haute":   "Contact immédiat — fort potentiel de conversion.",
            "Moyenne": "À relancer sous 48h — potentiel moyen.",
            "Faible":  "À garder en base — potentiel faible pour l'instant.",
        }
        recommandation = row.get("recommandation") or recommandations.get(priorite, "")

        return {
            "score":          round(score, 1),
            "priorite":       priorite,
            "recommandation": recommandation,
            "confiance":      round(confiance, 1),
            **{k: float(row[k]) for k in row.index if k.startswith("score_") and pd.notna(row[k])},
        }

    logger.info("Scoring engine chargé ✅")

except ImportError as e:
    compute_score = None
    logger.warning("Scoring engine non disponible: %s", e)

# ═══════════════════════════════════════════════════════════════════════════
# AUTH — helpers (définis AVANT les routes qui les utilisent)
# ═══════════════════════════════════════════════════════════════════════════

def get_user(username: str) -> dict | None:
    """Récupère un utilisateur actif depuis la table utilisateurs."""
    return query_one("""
        SELECT id, username, password_hash, role
        FROM utilisateurs
        WHERE username = %s AND actif = TRUE;
    """, (username,))


def verify_password(plain: str, hashed: str) -> bool:
    """Vérifie un mot de passe contre son hash bcrypt."""
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


# ═══════════════════════════════════════════════════════════════════════════
# ROUTES — AUTH
# ═══════════════════════════════════════════════════════════════════════════

@app.route("/api/auth/login", methods=["POST"])
def login():
    try:
        data     = request.get_json(silent=True) or {}
        username = data.get("username", "").strip()
        password = data.get("password", "")

        if not username or not password:
            return error("Username et mot de passe requis.", 400)

        user = get_user(username)

        if user is None:
            return error("Identifiants incorrects.", 401)

        if not verify_password(password, user["password_hash"]):
            return error("Identifiants incorrects.", 401)

        execute("UPDATE utilisateurs SET last_login = NOW() WHERE id = %s;", (user["id"],))

        token = create_access_token(
            identity=username,
            additional_claims={"role": user["role"]}
        )
        return success({"access_token": token, "token_type": "Bearer", "role": user["role"]})

    except Exception as e:
        import traceback
        return jsonify({"success": False, "error": str(e), "trace": traceback.format_exc()}), 500


@app.route("/api/auth/me", methods=["GET"])
@jwt_required()
def me():
    username = get_jwt_identity()
    user = get_user(username)
    if not user:
        return error("Utilisateur introuvable.", 404)
    return success({"username": user["username"], "role": user["role"]})


@app.route("/api/cache/clear", methods=["POST"])
@jwt_required()
def clear_cache():
    claims = get_jwt()
    if claims.get("role") != "admin":
        return error("Réservé aux administrateurs.", 403)
    logger.info("Cache vidé par %s", get_jwt_identity())
    return success({"message": "Cache vidé avec succès."})


# ═══════════════════════════════════════════════════════════════════════════
# ROUTES — LEADS
# ═══════════════════════════════════════════════════════════════════════════

@app.route("/api/health", methods=["GET"])
def health():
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


@app.route("/api/leads", methods=["GET"])
@jwt_required()
@limiter.limit("60 per minute")
def get_leads():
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

    sort  = request.args.get("sort", "score")
    order = request.args.get("order", "desc").upper()
    if sort not in SORTABLE_COLS:
        sort = "score"
    if order not in ("ASC", "DESC"):
        order = "DESC"

    page     = max(1, request.args.get("page", 1, type=int))
    per_page = min(MAX_PER_PAGE, max(1, request.args.get("per_page", DEFAULT_PER_PAGE, type=int)))
    offset   = (page - 1) * per_page

    count_row = query_one(f"SELECT COUNT(*) as nb FROM leads {where};", params)
    total     = count_row["nb"] if count_row else 0
    pages     = math.ceil(total / per_page) if total else 1

    leads = query(f"""
        SELECT {LEAD_COLUMNS}
        FROM leads {where}
        ORDER BY {sort} {order} NULLS LAST
        LIMIT %s OFFSET %s;
    """, params + [per_page, offset])

    return success(leads, meta={
        "total": total, "page": page, "per_page": per_page,
        "pages": pages, "sort": sort, "order": order,
        "filters": {k: v for k, v in {
            "secteur": secteur, "priorite": priorite,
            "cluster_id": cluster_id, "site_type": site_type,
            "ville": ville, "score_min": score_min,
            "score_max": score_max, "search": search,
        }.items() if v is not None},
    })


@app.route("/api/leads/top", methods=["GET"])
@jwt_required()
@limiter.limit("60 per minute")
def get_top_leads():
    n       = min(50, max(1, request.args.get("n", 10, type=int)))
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


@app.route("/api/leads/stats", methods=["GET"])
@jwt_required()
@limiter.limit("20 per minute")
def get_stats():
    stats = query_one("""
        SELECT
            COUNT(*)                                               AS total_leads,
            ROUND(AVG(score)::numeric, 1)                          AS score_moyen,
            ROUND(MAX(score)::numeric, 1)                          AS score_max,
            ROUND(MIN(score)::numeric, 1)                          AS score_min,
            SUM(CASE WHEN priorite = 'Haute'   THEN 1 ELSE 0 END)  AS haute,
            SUM(CASE WHEN priorite = 'Moyenne' THEN 1 ELSE 0 END)  AS moyenne,
            SUM(CASE WHEN priorite = 'Faible'  THEN 1 ELSE 0 END)  AS faible,
            SUM(CASE WHEN site_type = 'none'   THEN 1 ELSE 0 END)  AS sans_site,
            SUM(CASE WHEN site_type = 'social' THEN 1 ELSE 0 END)  AS social_only,
            SUM(CASE WHEN site_type = 'real'   THEN 1 ELSE 0 END)  AS avec_site,
            SUM(CASE WHEN bonus_strat > 0      THEN 1 ELSE 0 END)  AS leads_bonus,
            ROUND(AVG(nb_avis)::numeric, 1)                        AS nb_avis_moyen,
            ROUND(AVG(note_moyenne)::numeric, 2)                   AS note_moyenne_globale
        FROM leads WHERE score IS NOT NULL;
    """)

    par_secteur = query("""
        SELECT
            COALESCE(secteur_detected, secteur, 'other') AS secteur,
            COUNT(*)                        AS nb_leads,
            ROUND(AVG(score)::numeric, 1)   AS score_moyen,
            SUM(CASE WHEN priorite = 'Haute' THEN 1 ELSE 0 END) AS priorite_haute
        FROM leads WHERE score IS NOT NULL
        GROUP BY COALESCE(secteur_detected, secteur, 'other')
        ORDER BY score_moyen DESC;
    """)

    par_cluster = query("""
        SELECT cluster_id, cluster_label,
            COUNT(*)                      AS nb_leads,
            ROUND(AVG(score)::numeric, 1) AS score_moyen
        FROM leads WHERE cluster_id IS NOT NULL
        GROUP BY cluster_id, cluster_label
        ORDER BY score_moyen DESC;
    """)

    nlp = query_one("""
        SELECT
            COUNT(*) FILTER (WHERE pct_avis_positif IS NOT NULL) AS leads_avec_nlp,
            ROUND(AVG(pct_avis_positif)::numeric, 1)             AS pct_positif_moyen,
            COUNT(*) FILTER (WHERE pct_avis_negatif > 30)        AS alertes_nlp
        FROM leads;
    """)

    return success({
        "global":       stats,
        "par_secteur":  par_secteur,
        "par_cluster":  par_cluster,
        "nlp":          nlp,
        "generated_at": datetime.now().isoformat(),
    })


@app.route("/api/leads/secteurs", methods=["GET"])
@jwt_required()
def get_secteurs():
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


@app.route("/api/leads/clusters", methods=["GET"])
@jwt_required()
def get_clusters():
    clusters = query("""
        SELECT cluster_id, cluster_label,
            COUNT(*)                        AS nb_leads,
            ROUND(AVG(score)::numeric, 1)   AS score_moyen,
            ROUND(MIN(score)::numeric, 1)   AS score_min,
            ROUND(MAX(score)::numeric, 1)   AS score_max,
            SUM(CASE WHEN site_type='none'  THEN 1 ELSE 0 END) AS sans_site,
            SUM(CASE WHEN priorite='Haute'  THEN 1 ELSE 0 END) AS priorite_haute
        FROM leads WHERE cluster_id IS NOT NULL
        GROUP BY cluster_id, cluster_label
        ORDER BY score_moyen DESC;
    """)
    return success(clusters)


@app.route("/api/leads/alertes", methods=["GET"])
@jwt_required()
def get_alertes():
    alertes = query("""
        SELECT id, nom, secteur_detected, ville, score, priorite,
               pct_avis_negatif, pct_avis_positif, nb_avis, note_moyenne, recommandation
        FROM leads WHERE pct_avis_negatif > 30
        ORDER BY pct_avis_negatif DESC;
    """)
    return success(alertes, meta={"nb_alertes": len(alertes)})


@app.route("/api/leads/<int:lead_id>", methods=["GET"])
@jwt_required()
def get_lead(lead_id: int):
    lead = query_one(f"SELECT {LEAD_COLUMNS} FROM leads WHERE id = %s;", (lead_id,))
    if not lead:
        return error(f"Lead {lead_id} introuvable.", 404)

    avis = query("""
        SELECT id, auteur, note_avis, date_avis, texte, sentiment, sentiment_score
        FROM avis WHERE lead_id = %s ORDER BY id;
    """, (lead_id,))

    lead["avis"] = avis
    lead["nb_avis_collectes"] = len(avis)
    return success(lead)


@app.route("/api/leads/<int:lead_id>/score", methods=["POST"])
@jwt_required()
def rescore_lead(lead_id: int):
    if compute_score is None:
        return error("Scoring engine non disponible", 503)

    lead = query_one("SELECT * FROM leads WHERE id = %s;", (lead_id,))
    if not lead:
        return error(f"Lead {lead_id} introuvable.", 404)

    try:
        result = compute_score(lead)
        execute("""
            UPDATE leads SET
                score          = %s,
                priorite       = %s,
                recommandation = %s,
                date_scoring   = NOW()
            WHERE id = %s;
        """, (result["score"], result["priorite"], result["recommandation"], lead_id))

        logger.info("Lead %s rescoré → %s (%s)", lead_id, result["score"], result["priorite"])
        return success({
            "lead_id":        lead_id,
            "nom":            lead.get("nom"),
            "score":          result["score"],
            "priorite":       result["priorite"],
            "recommandation": result["recommandation"],
            "detail":         {k: v for k, v in result.items() if k.startswith("score_")},
        })
    except Exception as e:
        logger.exception("Erreur lors du scoring du lead %s", lead_id)
        return error(f"Erreur scoring : {e}", 500)


# ── Swagger UI ────────────────────────────────────────────────────────────
import json as _json


@app.route("/docs")
def swagger_ui():
    return """<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <title>Leads Intelligence API</title>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/swagger-ui/5.17.14/swagger-ui.min.css">
</head>
<body>
    <div id="swagger-ui"></div>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/swagger-ui/5.17.14/swagger-ui-bundle.min.js"></script>
    <script>
        SwaggerUIBundle({
            url: "/api/openapi.json",
            dom_id: "#swagger-ui",
            presets: [SwaggerUIBundle.presets.apis, SwaggerUIBundle.SwaggerUIStandalonePreset],
            layout: "BaseLayout",
            deepLinking: true,
            persistAuthorization: true,
        });
    </script>
</body>
</html>"""

@app.route("/api/openapi.json")
def openapi_spec():
    return jsonify({
        "openapi": "3.0.0",
        "info": {"title": "Leads Intelligence API", "version": "1.0.0"},
        "components": {
            "securitySchemes": {
                "BearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
            }
        },
        "security": [{"BearerAuth": []}],
        "paths": {
            "/api/health":          {"get":  {"tags": ["Système"],         "summary": "Santé API",                    "security": []}},
            "/api/auth/login": {
    "post": {
        "tags": ["Auth"],
        "summary": "Login → token JWT",
        "security": [],
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["username", "password"],
                        "properties": {
                            "username": {"type": "string", "example": "fatma arfaoui"},
                            "password": {"type": "string", "example": "Fatouma123."}
                        }
                    }
                }
            }
        },
        "responses": {
            "200": {"description": "Token JWT retourné"},
            "401": {"description": "Identifiants incorrects"}
        }
    }
},
            "/api/auth/me":         {"get":  {"tags": ["Auth"],            "summary": "Profil connecté"}},
            "/api/leads":           {"get":  {"tags": ["Leads"],           "summary": "Liste paginée avec filtres"}},
            "/api/leads/top":       {"get":  {"tags": ["Leads"],           "summary": "Top N leads par score"}},
            "/api/leads/stats":     {"get":  {"tags": ["Statistiques"],    "summary": "Stats globales du pipeline"}},
            "/api/leads/secteurs":  {"get":  {"tags": ["Statistiques"],    "summary": "Secteurs disponibles"}},
            "/api/leads/clusters":  {"get":  {"tags": ["Statistiques"],    "summary": "Clusters K-Means"}},
            "/api/leads/alertes":   {"get":  {"tags": ["Leads"],           "summary": "Alertes NLP > 30% négatifs"}},
            "/api/leads/{lead_id}": {"get":  {"tags": ["Leads"],           "summary": "Détail lead + avis",
                "parameters": [{"name": "lead_id", "in": "path", "required": True, "schema": {"type": "integer"}}]}},
            "/api/leads/{lead_id}/score": {"post": {"tags": ["Scoring"],  "summary": "Rescorer un lead",
                "parameters": [{"name": "lead_id", "in": "path", "required": True, "schema": {"type": "integer"}}]}},
        }
    })
# ═══════════════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=5000)