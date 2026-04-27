# 🎯 Leads Intelligence API

Pipeline complet de **Lead Scoring** pour agences digitales — de la collecte de données à l'API REST documentée.

---

## 📋 Description

Leads Intelligence est un système automatisé qui :

1. **Collecte** des établissements via scraping Google Maps
2. **Enrichit** les données avec analyse NLP des avis clients
3. **Score** chaque lead sur 6 dimensions métier (0-100)
4. **Segmente** les leads par clustering K-Means
5. **Expose** les données via une API REST sécurisée
6. **Génère** des emails et scripts de prospection en FR/AR via IA

---

## 🏗️ Architecture

```
leads_project/
├── api/
│   ├── app.py              # API Flask — JWT + bcrypt + pool DB
│   └── requirements.txt    # Dépendances production
├── scoring/
│   └── scoring_engine.py   # Moteur de scoring multi-dimensionnel
├── clustering/
│   └── clustering.py       # K-Means + validation silhouette
├── scraping/               # Collecte Google Maps
├── scripts/
│   └── create_admin.py     # Création sécurisée des utilisateurs
├── tests/
│   ├── test_scoring.py     # 18 tests unitaires scoring
│   └── test_api.py         # 31 tests API Flask
├── docker-compose.yml      # PostgreSQL + Redis + API
├── .env.example            # Template de configuration
└── README.md
```

---

## ⚡ Démarrage rapide

### Prérequis
- Python 3.10+
- PostgreSQL 16+
- Docker Desktop (optionnel, recommandé)

### 1. Cloner et configurer

```bash
git clone <url-du-repo>
cd leads_project

# Copier le template de configuration
cp .env.example .env
# Éditer .env avec vos vraies valeurs
```

### 2. Option A — Avec Docker (recommandé)

```bash
docker-compose up -d
```

Tous les services démarrent automatiquement : PostgreSQL, Redis, API Flask.

### 3. Option B — Sans Docker

```bash
# Installer les dépendances
pip install -r api/requirements.txt

# Créer les tables
psql -U postgres -d leads_db -f scripts/init_db.sql

# Créer le premier utilisateur admin
python scripts/create_admin.py

# Lancer l'API
python api/app.py
```

### 4. Accéder à la documentation

```
http://localhost:5000/docs
```

---

## 🔐 Authentification

L'API utilise **JWT (JSON Web Tokens)** avec mots de passe hashés par **bcrypt**.

### Obtenir un token

```bash
curl -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "votre_mdp"}'
```

### Utiliser le token

```bash
curl http://localhost:5000/api/leads \
  -H "Authorization: Bearer <votre_token>"
```

---

## 📡 Endpoints principaux

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/health` | Santé de l'API |
| POST | `/api/auth/login` | Connexion → token JWT |
| GET | `/api/auth/me` | Profil connecté |
| GET | `/api/leads` | Liste paginée avec filtres |
| GET | `/api/leads/top` | Top N leads par score |
| GET | `/api/leads/stats` | Statistiques globales |
| GET | `/api/leads/secteurs` | Secteurs disponibles |
| GET | `/api/leads/clusters` | Clusters K-Means |
| GET | `/api/leads/alertes` | Alertes NLP |
| GET | `/api/leads/{id}` | Détail lead + avis |
| POST | `/api/leads/{id}/score` | Rescorer un lead |

Documentation interactive complète : **`http://localhost:5000/docs`**

---

## 🎯 Modèle de scoring

Le score (0-100) est calculé sur 6 dimensions pondérées :

| Dimension | Poids | Description |
|---|---|---|
| Besoin digital | 30 pts | Absence/faiblesse de présence web |
| Capacité à payer | 25 pts | Secteur + volume d'activité |
| Réputation | 15 pts | Note Google + NLP avis |
| Joignabilité | 10 pts | Email, téléphone disponibles |
| Secteur | 10 pts | Secteurs prioritaires agence |
| Ville | 10 pts | Zones géographiques cibles |

**Priorités :** Haute (≥70) · Moyenne (40-69) · Faible (<40)

---

## 🧪 Tests

```bash
# Tous les tests
python -m pytest tests/ -v

# Tests scoring uniquement
python -m pytest tests/test_scoring.py -v

# Tests API uniquement
python -m pytest tests/test_api.py -v
```

**Résultats :** 49/49 tests passent ✅

---

## 🐳 Docker

```bash
# Démarrer tous les services
docker-compose up -d

# Voir les logs
docker-compose logs -f api

# Arrêter (données conservées)
docker-compose down

# Arrêter + supprimer les données
docker-compose down -v
```

**Services Docker :**
- `api` — Flask sur port 5000
- `db` — PostgreSQL 16 sur port 5432
- `redis` — Redis 7 sur port 6379

---

## 🔧 Variables d'environnement

Copier `.env.example` vers `.env` et remplir les valeurs.

| Variable | Description |
|---|---|
| `DB_PASSWORD` | Mot de passe PostgreSQL |
| `JWT_SECRET_KEY` | Clé secrète JWT (min 32 caractères) |
| `ALLOWED_ORIGINS` | Origines CORS autorisées |
| `REDIS_URL` | URL Redis (optionnel en dev) |
| `GROQ_API_KEY` | Clé API Groq pour génération IA |
| `GMAIL_APP_PASSWORD` | Mot de passe application Gmail |

---

## 📊 Données

- **Source :** Google Maps (scraping)
- **Volume :** 15 000+ établissements
- **Secteurs :** Restaurant, Hôtel, Café, Boulangerie, etc.
- **Zones :** Tunis, Sfax, Sousse, et autres villes tunisiennes

---

## 👥 Gestion des utilisateurs

```bash
# Créer un utilisateur
python scripts/create_admin.py

# Rôles disponibles : admin, manager, lecteur
```

---

## 📄 Licence

Projet académique — École X · Master Informatique · 2025-2026
