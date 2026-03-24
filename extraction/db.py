import os
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS leads (
    id                     SERIAL PRIMARY KEY,
    nom                    TEXT,
    telephone              TEXT,
    adresse                TEXT,
    ville                  TEXT,
    latitude               FLOAT,
    longitude              FLOAT,
    note_moyenne           FLOAT,
    nb_avis                INTEGER,
    site_web               TEXT,
    has_website            BOOLEAN,
    secteur                TEXT,
    horaires               TEXT,
    source                 TEXT DEFAULT 'google_maps',
    date_extraction        TIMESTAMP DEFAULT NOW(),
    score                  FLOAT DEFAULT NULL,
    priorite               TEXT DEFAULT NULL,
    completeness_score     FLOAT,
    digital_presence_score FLOAT,
    popularity_score       FLOAT,
    review_quality_score   FLOAT,
    secteur_clean          TEXT
);
"""

INSERT_LEAD_SQL = """
INSERT INTO leads
    (nom, telephone, adresse, ville, latitude, longitude,
     note_moyenne, nb_avis, site_web, has_website, secteur, horaires, source,
     completeness_score, digital_presence_score, popularity_score,
     review_quality_score, secteur_clean)
VALUES
    (%(nom)s, %(telephone)s, %(adresse)s, %(ville)s, %(latitude)s, %(longitude)s,
     %(note_moyenne)s, %(nb_avis)s, %(site_web)s, %(has_website)s, %(secteur)s,
     %(horaires)s, %(source)s, %(completeness_score)s, %(digital_presence_score)s,
     %(popularity_score)s, %(review_quality_score)s, %(secteur_clean)s)
ON CONFLICT DO NOTHING;
"""


def get_connection():
    return psycopg2.connect(**DB_CONFIG)


def init_db():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(CREATE_TABLE_SQL)
        conn.commit()
    print("✅ Table 'leads' prête dans PostgreSQL.")


def insert_lead(lead):
    try:
        # Nettoyer les valeurs NaN avant insertion
        import math
        clean = {}
        for k, v in lead.items():
            if isinstance(v, float) and math.isnan(v):
                clean[k] = None
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                try:
                    if k == "nb_avis":
                        clean[k] = int(v) if v is not None else None
                    else:
                        clean[k] = v
                except (ValueError, OverflowError):
                    clean[k] = None
            else:
                clean[k] = v

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(INSERT_LEAD_SQL, clean)
            conn.commit()
        return True
    except Exception as e:
        print(f"❌ Erreur insertion : {e}")
        return False


def insert_leads_bulk(leads):
    inserted = 0
    for lead in leads:
        if insert_lead(lead):
            inserted += 1
    print(f"✅ {inserted}/{len(leads)} leads insérés en base.")
    return inserted


def fetch_all_leads():
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM leads ORDER BY date_extraction DESC;")
            return [dict(row) for row in cur.fetchall()]


