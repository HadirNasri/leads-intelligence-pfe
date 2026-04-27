"""
Documentation Swagger — interface /docs interactive
S'enregistre sur l'app Flask existante sans modifier app.py
"""
from flask import Blueprint, jsonify

docs_bp = Blueprint("docs", __name__)

# ═══════════════════════════════════════════════════════════════════════════
# SPÉCIFICATION OPENAPI 3.0
# ═══════════════════════════════════════════════════════════════════════════

OPENAPI_SPEC = {
    "openapi": "3.0.0",
    "info": {
        "title": "Leads Intelligence API",
        "version": "1.0.0",
        "description": """
## API de Lead Scoring pour agences digitales

Pipeline complet : **Scraping → NLP → Scoring → Clustering → API REST**

### Authentification
Toutes les routes (sauf `/api/health` et `/api/auth/login`) nécessitent un token JWT.

1. Appeler `POST /api/auth/login` pour obtenir un token
2. Inclure le token dans le header : `Authorization: Bearer <token>`
        """,
        "contact": {
            "name": "Leads Intelligence",
            "email": "hadirnasri50@gmail.com"
        }
    },
    "servers": [
        {"url": "http://localhost:5000", "description": "Développement local"},
        {"url": "http://192.168.100.22:5000", "description": "Réseau local"}
    ],
    "components": {
        "securitySchemes": {
            "BearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
                "description": "Token JWT obtenu via POST /api/auth/login"
            }
        },
        "schemas": {
            "LoginRequest": {
                "type": "object",
                "required": ["username", "password"],
                "properties": {
                    "username": {"type": "string", "example": "fatma arfaoui"},
                    "password": {"type": "string", "example": "Fatouma123."}
                }
            },
            "LoginResponse": {
                "type": "object",
                "properties": {
                    "success": {"type": "boolean", "example": True},
                    "data": {
                        "type": "object",
                        "properties": {
                            "access_token": {"type": "string"},
                            "token_type": {"type": "string", "example": "Bearer"},
                            "role": {"type": "string", "example": "lecteur"}
                        }
                    }
                }
            },
            "Lead": {
                "type": "object",
                "properties": {
                    "id":            {"type": "integer"},
                    "nom":           {"type": "string"},
                    "ville":         {"type": "string"},
                    "secteur":       {"type": "string"},
                    "score":         {"type": "number"},
                    "priorite":      {"type": "string", "enum": ["Haute", "Moyenne", "Faible"]},
                    "note_moyenne":  {"type": "number"},
                    "nb_avis":       {"type": "integer"},
                    "site_type":     {"type": "string"},
                    "recommandation":{"type": "string"}
                }
            },
            "ErrorResponse": {
                "type": "object",
                "properties": {
                    "success": {"type": "boolean", "example": False},
                    "error":   {"type": "string"}
                }
            },
            "SuccessResponse": {
                "type": "object",
                "properties": {
                    "success": {"type": "boolean", "example": True},
                    "data":    {"type": "object"}
                }
            }
        }
    },
    "security": [{"BearerAuth": []}],
    "paths": {
        "/api/health": {
            "get": {
                "tags": ["Système"],
                "summary": "Santé de l'API",
                "description": "Vérifie que l'API et la base de données sont opérationnelles.",
                "security": [],
                "responses": {
                    "200": {
                        "description": "API opérationnelle",
                        "content": {"application/json": {"example": {
                            "success": True,
                            "data": {"status": "ok", "nb_leads": 15420, "db": "connected"}
                        }}}
                    }
                }
            }
        },
        "/api/auth/login": {
            "post": {
                "tags": ["Authentification"],
                "summary": "Connexion — obtenir un token JWT",
                "security": [],
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/LoginRequest"}}}
                },
                "responses": {
                    "200": {"description": "Token JWT", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/LoginResponse"}}}},
                    "401": {"description": "Identifiants incorrects", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}}}
                }
            }
        },
        "/api/auth/me": {
            "get": {
                "tags": ["Authentification"],
                "summary": "Profil de l'utilisateur connecté",
                "responses": {
                    "200": {"description": "Profil utilisateur"},
                    "401": {"description": "Token manquant ou invalide"}
                }
            }
        },
        "/api/leads": {
            "get": {
                "tags": ["Leads"],
                "summary": "Liste paginée des leads avec filtres",
                "parameters": [
                    {"name": "page",      "in": "query", "schema": {"type": "integer", "default": 1}},
                    {"name": "per_page",  "in": "query", "schema": {"type": "integer", "default": 20}},
                    {"name": "priorite",  "in": "query", "schema": {"type": "string", "enum": ["Haute", "Moyenne", "Faible"]}},
                    {"name": "secteur",   "in": "query", "schema": {"type": "string"}},
                    {"name": "ville",     "in": "query", "schema": {"type": "string"}},
                    {"name": "score_min", "in": "query", "schema": {"type": "number"}},
                    {"name": "score_max", "in": "query", "schema": {"type": "number"}},
                    {"name": "search",    "in": "query", "schema": {"type": "string"}, "description": "Recherche par nom"},
                    {"name": "sort",      "in": "query", "schema": {"type": "string", "default": "score"}},
                    {"name": "order",     "in": "query", "schema": {"type": "string", "enum": ["asc", "desc"], "default": "desc"}}
                ],
                "responses": {
                    "200": {"description": "Liste des leads avec pagination"},
                    "401": {"description": "Non authentifié"}
                }
            }
        },
        "/api/leads/top": {
            "get": {
                "tags": ["Leads"],
                "summary": "Top N leads par score",
                "parameters": [
                    {"name": "n",       "in": "query", "schema": {"type": "integer", "default": 10}},
                    {"name": "secteur", "in": "query", "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "Top leads"}}
            }
        },
        "/api/leads/stats": {
            "get": {
                "tags": ["Statistiques"],
                "summary": "Statistiques globales du pipeline",
                "description": "Retourne : total leads, score moyen, distribution Haute/Moyenne/Faible, stats par secteur et cluster.",
                "responses": {"200": {"description": "Statistiques complètes"}}
            }
        },
        "/api/leads/secteurs": {
            "get": {
                "tags": ["Statistiques"],
                "summary": "Liste des secteurs avec comptage",
                "responses": {"200": {"description": "Secteurs disponibles"}}
            }
        },
        "/api/leads/clusters": {
            "get": {
                "tags": ["Statistiques"],
                "summary": "Résumé des clusters K-Means",
                "responses": {"200": {"description": "Clusters K-Means"}}
            }
        },
        "/api/leads/alertes": {
            "get": {
                "tags": ["Leads"],
                "summary": "Leads avec alertes NLP (> 30% avis négatifs)",
                "responses": {"200": {"description": "Leads en alerte"}}
            }
        },
        "/api/leads/{lead_id}": {
            "get": {
                "tags": ["Leads"],
                "summary": "Détail complet d'un lead + ses avis",
                "parameters": [{"name": "lead_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                "responses": {
                    "200": {"description": "Lead avec avis"},
                    "404": {"description": "Lead introuvable"}
                }
            }
        },
        "/api/leads/{lead_id}/score": {
            "post": {
                "tags": ["Scoring"],
                "summary": "Rescorer un lead manuellement",
                "description": "Recalcule le score d'un lead via le scoring engine et met à jour la base.",
                "parameters": [{"name": "lead_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                "responses": {
                    "200": {"description": "Lead rescoré avec détail des dimensions"},
                    "404": {"description": "Lead introuvable"},
                    "503": {"description": "Scoring engine non disponible"}
                }
            }
        }
    }
}


@docs_bp.route("/api/openapi.json")
def openapi_spec():
    """Retourne la spécification OpenAPI en JSON."""
    return jsonify(OPENAPI_SPEC)


@docs_bp.route("/docs")
def swagger_ui():
    """Interface Swagger UI interactive."""
    return """<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Leads Intelligence API — Documentation</title>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/swagger-ui/5.17.14/swagger-ui.min.css">
    <style>
        body { margin: 0; background: #fafafa; }
        .topbar { background: #1a1a2e !important; }
        .topbar-wrapper img { display: none; }
        .topbar-wrapper::after {
            content: "🎯 Leads Intelligence API";
            color: white;
            font-size: 18px;
            font-weight: bold;
            padding: 10px 20px;
        }
    </style>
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
            displayRequestDuration: true,
            filter: true,
            tryItOutEnabled: true,
        });
    </script>
</body>
</html>"""