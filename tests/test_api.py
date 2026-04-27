"""
Tests API — routes Flask
Couvre : auth, leads, stats, sécurité JWT
"""
import pytest
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent / "api"))


# ═══════════════════════════════════════════════════════════════════════════
# FIXTURES
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture(scope="session")
def app():
    """Crée l'app Flask en mode test avec DB mockée."""
    # Mock la DB AVANT d'importer app pour éviter la connexion réelle
    with patch("psycopg2.pool.ThreadedConnectionPool") as mock_pool:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.__enter__ = lambda s: s
        mock_cursor.__exit__ = MagicMock(return_value=False)
        mock_cursor.fetchall.return_value = []
        mock_conn.cursor.return_value = mock_cursor
        mock_pool.return_value.getconn.return_value = mock_conn

        from app import app as flask_app
        flask_app.config["TESTING"] = True
        flask_app.config["JWT_SECRET_KEY"] = "test-secret-key"
        yield flask_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_headers(client):
    """Retourne les headers avec un token JWT valide."""
    # Mock get_user pour retourner un utilisateur de test
    import bcrypt
    fake_hash = bcrypt.hashpw(b"TestPass123.", bcrypt.gensalt()).decode()
    fake_user = {
        "id": 1,
        "username": "test_user",
        "password_hash": fake_hash,
        "role": "admin"
    }

    with patch("app.get_user", return_value=fake_user), \
         patch("app.execute"):
        response = client.post("/api/auth/login", json={
            "username": "test_user",
            "password": "TestPass123."
        })
        token = response.get_json()["data"]["access_token"]

    return {"Authorization": f"Bearer {token}"}


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — Health
# ═══════════════════════════════════════════════════════════════════════════

class TestHealth:

    def test_health_status_200(self, client):
        with patch("app.query_one", return_value={"nb": 15420}):
            response = client.get("/api/health")
        assert response.status_code == 200

    def test_health_retourne_nb_leads(self, client):
        with patch("app.query_one", return_value={"nb": 15420}):
            response = client.get("/api/health")
        data = response.get_json()
        assert data["success"] is True
        assert data["data"]["nb_leads"] == 15420

    def test_health_sans_token(self, client):
        """Health est publique — pas besoin de token."""
        with patch("app.query_one", return_value={"nb": 0}):
            response = client.get("/api/health")
        assert response.status_code == 200

    def test_health_db_error(self, client):
        with patch("app.query_one", side_effect=Exception("DB down")):
            response = client.get("/api/health")
        assert response.status_code == 503


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — Auth
# ═══════════════════════════════════════════════════════════════════════════

class TestAuth:

    def test_login_sans_body_400(self, client):
        response = client.post("/api/auth/login", json={})
        assert response.status_code == 400

    def test_login_user_inconnu_401(self, client):
        with patch("app.get_user", return_value=None):
            response = client.post("/api/auth/login", json={
                "username": "inconnu",
                "password": "n'importe"
            })
        assert response.status_code == 401

    def test_login_mauvais_mdp_401(self, client):
        import bcrypt
        fake_hash = bcrypt.hashpw(b"BonMotDePasse", bcrypt.gensalt()).decode()
        with patch("app.get_user", return_value={
            "id": 1, "username": "user", "password_hash": fake_hash, "role": "lecteur"
        }):
            response = client.post("/api/auth/login", json={
                "username": "user",
                "password": "MauvaisMotDePasse"
            })
        assert response.status_code == 401

    def test_login_succes_200(self, client):
        import bcrypt
        fake_hash = bcrypt.hashpw(b"BonMotDePasse", bcrypt.gensalt()).decode()
        with patch("app.get_user", return_value={
            "id": 1, "username": "user", "password_hash": fake_hash, "role": "lecteur"
        }), patch("app.execute"):
            response = client.post("/api/auth/login", json={
                "username": "user",
                "password": "BonMotDePasse"
            })
        assert response.status_code == 200
        data = response.get_json()
        assert data["success"] is True
        assert "access_token" in data["data"]
        assert data["data"]["token_type"] == "Bearer"

    def test_login_retourne_role(self, client):
        import bcrypt
        fake_hash = bcrypt.hashpw(b"Pass123.", bcrypt.gensalt()).decode()
        with patch("app.get_user", return_value={
            "id": 1, "username": "admin", "password_hash": fake_hash, "role": "admin"
        }), patch("app.execute"):
            response = client.post("/api/auth/login", json={
                "username": "admin", "password": "Pass123."
            })
        assert response.get_json()["data"]["role"] == "admin"

    def test_me_sans_token_401(self, client):
        response = client.get("/api/auth/me")
        assert response.status_code == 401

    def test_me_avec_token_200(self, client, auth_headers):
        with patch("app.get_user", return_value={
            "id": 1, "username": "test_user", "role": "admin"
        }):
            response = client.get("/api/auth/me", headers=auth_headers)
        assert response.status_code == 200
        assert response.get_json()["data"]["username"] == "test_user"


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — Sécurité JWT (routes protégées)
# ═══════════════════════════════════════════════════════════════════════════

class TestSecuriteJWT:

    def test_leads_sans_token_401(self, client):
        response = client.get("/api/leads")
        assert response.status_code == 401

    def test_leads_stats_sans_token_401(self, client):
        response = client.get("/api/leads/stats")
        assert response.status_code == 401

    def test_leads_top_sans_token_401(self, client):
        response = client.get("/api/leads/top")
        assert response.status_code == 401

    def test_leads_secteurs_sans_token_401(self, client):
        response = client.get("/api/leads/secteurs")
        assert response.status_code == 401

    def test_leads_clusters_sans_token_401(self, client):
        response = client.get("/api/leads/clusters")
        assert response.status_code == 401

    def test_leads_alertes_sans_token_401(self, client):
        response = client.get("/api/leads/alertes")
        assert response.status_code == 401

    def test_token_invalide_401(self, client):
        response = client.get("/api/leads", headers={
            "Authorization": "Bearer token_completement_faux"
        })
        assert response.status_code == 422  # JWT invalide


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — Routes Leads
# ═══════════════════════════════════════════════════════════════════════════

class TestLeads:

    def test_leads_avec_token_200(self, client, auth_headers):
        fake_leads = [
            {"id": 1, "nom": "Restaurant Test", "score": 75.0, "priorite": "Haute"},
            {"id": 2, "nom": "Café Central",    "score": 45.0, "priorite": "Moyenne"},
        ]
        with patch("app.query_one", return_value={"nb": 2}), \
             patch("app.query", return_value=fake_leads):
            response = client.get("/api/leads", headers=auth_headers)
        assert response.status_code == 200
        data = response.get_json()
        assert data["success"] is True
        assert len(data["data"]) == 2

    def test_leads_pagination_meta(self, client, auth_headers):
        with patch("app.query_one", return_value={"nb": 100}), \
             patch("app.query", return_value=[]):
            response = client.get("/api/leads?page=2&per_page=10", headers=auth_headers)
        meta = response.get_json()["meta"]
        assert meta["page"] == 2
        assert meta["per_page"] == 10
        assert meta["total"] == 100

    def test_leads_filtre_priorite(self, client, auth_headers):
        with patch("app.query_one", return_value={"nb": 5}), \
             patch("app.query", return_value=[]):
            response = client.get("/api/leads?priorite=Haute", headers=auth_headers)
        assert response.status_code == 200

    def test_lead_detail_404(self, client, auth_headers):
        with patch("app.query_one", return_value=None):
            response = client.get("/api/leads/99999", headers=auth_headers)
        assert response.status_code == 404

    def test_lead_detail_200(self, client, auth_headers):
        fake_lead = {"id": 1, "nom": "Test", "score": 80.0}
        with patch("app.query_one", return_value=fake_lead), \
             patch("app.query", return_value=[]):
            response = client.get("/api/leads/1", headers=auth_headers)
        assert response.status_code == 200
        assert response.get_json()["data"]["nom"] == "Test"

    def test_leads_top_200(self, client, auth_headers):
        with patch("app.query", return_value=[{"id": 1, "score": 90.0}]):
            response = client.get("/api/leads/top?n=5", headers=auth_headers)
        assert response.status_code == 200

    def test_leads_alertes_200(self, client, auth_headers):
        with patch("app.query", return_value=[]):
            response = client.get("/api/leads/alertes", headers=auth_headers)
        assert response.status_code == 200


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — Statistiques
# ═══════════════════════════════════════════════════════════════════════════

class TestStats:

    def test_stats_200(self, client, auth_headers):
        fake_stats = {"total_leads": 1000, "score_moyen": 52.3}
        with patch("app.query_one", return_value=fake_stats), \
             patch("app.query", return_value=[]):
            response = client.get("/api/leads/stats", headers=auth_headers)
        assert response.status_code == 200
        assert response.get_json()["success"] is True

    def test_secteurs_200(self, client, auth_headers):
        with patch("app.query", return_value=[{"secteur": "restaurant", "nb_leads": 500}]):
            response = client.get("/api/leads/secteurs", headers=auth_headers)
        assert response.status_code == 200

    def test_clusters_200(self, client, auth_headers):
        with patch("app.query", return_value=[]):
            response = client.get("/api/leads/clusters", headers=auth_headers)
        assert response.status_code == 200


# ═══════════════════════════════════════════════════════════════════════════
# TESTS — Format des réponses
# ═══════════════════════════════════════════════════════════════════════════

class TestFormatReponses:

    def test_toutes_reponses_ont_success(self, client, auth_headers):
        """Toutes les réponses doivent avoir le champ 'success'."""
        endpoints = [
            "/api/health",
            "/api/leads/stats",
            "/api/leads/secteurs",
            "/api/leads/clusters",
            "/api/leads/alertes",
        ]
        with patch("app.query_one", return_value={"total_leads": 0, "nb": 0}), \
             patch("app.query", return_value=[]):
            for endpoint in endpoints:
                response = client.get(endpoint, headers=auth_headers)
                data = response.get_json()
                assert "success" in data, f"'success' manquant dans {endpoint}"

    def test_erreur_401_format(self, client):
        response = client.get("/api/leads")
        assert response.status_code == 401
        # JWT retourne son propre format — on vérifie juste le status code

    def test_content_type_json(self, client, auth_headers):
        with patch("app.query_one", return_value={"nb": 0}):
            response = client.get("/api/health")
        assert "application/json" in response.content_type