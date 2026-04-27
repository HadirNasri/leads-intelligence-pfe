import os
import sys
import traceback
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv()

# Ajouter la racine du projet au path
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", 5432)),
    "dbname": os.getenv("DB_NAME", "leads_db"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}


# =========================================================
# DB HELPERS
# =========================================================

def get_connection():
    return psycopg2.connect(**DB_CONFIG)


def start_pipeline_run(run_type: str = "full_pipeline") -> int:
    sql = """
        INSERT INTO pipeline_runs (run_type, status, started_at)
        VALUES (%s, 'started', NOW())
        RETURNING id;
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (run_type,))
            run_id = cur.fetchone()[0]
        conn.commit()
    return run_id


def finish_pipeline_run(
    run_id: int,
    status: str,
    nb_leads_processed: int = 0,
    nb_changes_detected: int = 0,
    nb_notifications_generated: int = 0,
    notes: str | None = None,
):
    sql = """
        UPDATE pipeline_runs
        SET
            status = %s,
            finished_at = NOW(),
            nb_leads_processed = %s,
            nb_changes_detected = %s,
            nb_notifications_generated = %s,
            notes = %s
        WHERE id = %s;
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (
                status,
                nb_leads_processed,
                nb_changes_detected,
                nb_notifications_generated,
                notes,
                run_id,
            ))
        conn.commit()


def count_scored_leads() -> int:
    sql = "SELECT COUNT(*) FROM leads WHERE score IS NOT NULL;"
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchone()[0]


# =========================================================
# PIPELINE STEPS
# =========================================================

def step_scraping(scraping_mode="quick", scraping_max_leads=10, headless=True):
    print("\n" + "─" * 65)
    print("🚀 Étape 1 — Scraping des leads")
    print("─" * 65)

    from extraction.main_multi import run_multi_scraper
    from extraction.sectors_config import get_quick_queries, get_all_queries

    if scraping_mode == "quick":
        queries = get_quick_queries()
    elif scraping_mode == "full":
        queries = get_all_queries(max_per_secteur=1)
    else:
        queries = get_quick_queries()

    inserted = run_multi_scraper(
        queries=queries,
        max_leads=scraping_max_leads,
        headless=headless,
        pause_sec=3,
    )

    print(f"✅ Scraping leads terminé : {inserted} leads insérés.")


def step_reviews_scraping(reviews_max_leads=20, reviews_max_avis=5, headless=True):
    print("\n" + "─" * 65)
    print("💬 Étape 2 — Scraping des avis")
    print("─" * 65)

    from extraction.scraper_avis import run_avis_scraper

    run_avis_scraper(
        max_leads=reviews_max_leads,
        max_avis=reviews_max_avis,
        headless=headless,
    )

    print("✅ Scraping des avis terminé.")


def step_nlp():
    print("\n" + "─" * 65)
    print("🧠 Étape 3 — Analyse NLP")
    print("─" * 65)

    try:
        from nlp.sentiment_analyzer import run_sentiment_pipeline
        run_sentiment_pipeline()
    except ModuleNotFoundError as e:
        print(f"⏭️ Module NLP introuvable : {e}")
        print("   Étape ignorée pour l’instant.")
    except Exception as e:
        print(f"⚠️ Erreur NLP : {e}")
        raise


def step_scoring():
    print("\n" + "─" * 65)
    print("🎯 Étape 4 — Scoring")
    print("─" * 65)

    from scoring.scoring_engine import run_scoring_pipeline
    run_scoring_pipeline()


def step_clustering(clustering=None):
    print("\n" + "─" * 65)
    print("🤖 Étape 5 — Clustering")
    print("─" * 65)

    try:
        from ml.clustering import run_clustering
        run_clustering()
    except ModuleNotFoundError:
        try:
            from clustering.clustering import run_clustering
            run_clustering()
        except ModuleNotFoundError as e:
            print(f"⏭️ Module clustering introuvable : {e}")
            print("   Étape ignorée pour l’instant.")
    except Exception as e:
        print(f"⚠️ Erreur clustering : {e}")
        raise


def step_recommendation():
    print("\n" + "─" * 65)
    print("🎯 Étape 6 — Recommandations")
    print("─" * 65)

    try:
        import recommandation_engine as reco

        if hasattr(reco, "run_recommandation_pipeline"):
            reco.run_recommandation_pipeline()
        elif hasattr(reco, "run_recommendation_pipeline"):
            reco.run_recommendation_pipeline()
        elif hasattr(reco, "run_recommandations"):
            reco.run_recommandations()
        elif hasattr(reco, "appliquer_recommandations"):
            reco.appliquer_recommandations(verbose=True)
            if hasattr(reco, "afficher_resume"):
                reco.afficher_resume()
        elif hasattr(reco, "main"):
            reco.main()
        else:
            print("⏭️ Aucune fonction pipeline trouvée dans recommandation_engine.py")
            print("   Étape ignorée pour l’instant.")
    except ModuleNotFoundError:
        print("⏭️ Module recommandation non trouvé : recommandation_engine.py")
        print("   Étape ignorée pour l’instant.")
    except Exception as e:
        print(f"⚠️ Erreur recommandation : {e}")
        raise


def step_change_detection_and_notifications():
    print("\n" + "─" * 65)
    print("🔄 Étape 7 — Détection de changements + notifications")
    print("─" * 65)

    from monitoring.change_detector import run_change_detection
    from notifications.notifier import run_notifier_with_changes

    changes = run_change_detection()
    nb_notifications = run_notifier_with_changes(changes)

    return len(changes), nb_notifications


# =========================================================
# MAIN ORCHESTRATOR
# =========================================================

def run_full_pipeline(
    enable_scraping=False,
    enable_reviews=False,
    enable_nlp=True,
    scraping_mode="quick",
    scraping_max_leads=10,
    reviews_max_leads=20,
    reviews_max_avis=5,
    headless=True,
):
    print("\n" + "═" * 70)
    print("  🚀  MAIN PIPELINE — PLATEFORME INTELLIGENTE DE LEADS")
    print("═" * 70)
    print(f"Scraping leads  : {'ON' if enable_scraping else 'OFF'}")
    print(f"Scraping avis   : {'ON' if enable_reviews else 'OFF'}")
    print(f"NLP             : {'ON' if enable_nlp else 'OFF'}")
    print("═" * 70)

    run_id = start_pipeline_run("full_pipeline")
    print(f"📝 Pipeline run enregistré : #{run_id}")

    nb_changes = 0
    nb_notifications = 0

    try:
        if enable_scraping:
            step_scraping(
                scraping_mode=scraping_mode,
                scraping_max_leads=scraping_max_leads,
                headless=headless,
            )
        else:
            print("\n⏭️ Étape 1 — Scraping des leads désactivé.")

        if enable_reviews:
            step_reviews_scraping(
                reviews_max_leads=reviews_max_leads,
                reviews_max_avis=reviews_max_avis,
                headless=headless,
            )
        else:
            print("\n⏭️ Étape 2 — Scraping des avis désactivé.")

        if enable_nlp:
            step_nlp()
        else:
            print("\n⏭️ Étape 3 — NLP désactivé.")

        step_scoring()
        step_clustering()
        step_recommendation()
        nb_changes, nb_notifications = step_change_detection_and_notifications()

        nb_leads = count_scored_leads()

        finish_pipeline_run(
            run_id=run_id,
            status="success",
            nb_leads_processed=nb_leads,
            nb_changes_detected=nb_changes,
            nb_notifications_generated=nb_notifications,
            notes="Pipeline exécuté avec succès."
        )

        print("\n" + "═" * 70)
        print("✅ PIPELINE TERMINÉ AVEC SUCCÈS")
        print("═" * 70)
        print(f"Leads scorés              : {nb_leads}")
        print(f"Changements détectés      : {nb_changes}")
        print(f"Notifications générées    : {nb_notifications}")
        print()

    except Exception as e:
        error_msg = f"{type(e).__name__}: {e}"
        traceback.print_exc()

        finish_pipeline_run(
            run_id=run_id,
            status="failed",
            nb_leads_processed=0,
            nb_changes_detected=nb_changes,
            nb_notifications_generated=nb_notifications,
            notes=error_msg
        )

        print("\n" + "═" * 70)
        print("❌ PIPELINE EN ÉCHEC")
        print("═" * 70)
        print(error_msg)
        print()


if __name__ == "__main__":
    run_full_pipeline(
        enable_scraping=False,
        enable_reviews=False,
        enable_nlp=True,
        headless=True,
    )