"""
agent_runner.py — Planificateur de l'agent autonome
Lance l'agent automatiquement selon un calendrier défini.

Planification par défaut :
  - Toutes les nuits à 02h00 : scraping + pipeline complet
  - Toutes les 30 minutes    : vérification des signaux (NLP, scoring, messages)
  - Immédiat au démarrage    : un cycle de vérification

Installation :
    pip install apscheduler

Usage :
    python agent/agent_runner.py              # Lance le planificateur en continu
    python agent/agent_runner.py --now        # Lance un cycle immédiatement
    python agent/agent_runner.py --status     # Affiche les dernières actions
    python agent/agent_runner.py --alerts     # Affiche les alertes non lues
"""

import os
import sys
import argparse
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from agent.agent import LeadAgent, get_conn, query, execute
from psycopg2.extras import RealDictCursor


# ═══════════════════════════════════════════════════════════════════════════
# PIPELINE COMPLET (cycle nocturne)
# ═══════════════════════════════════════════════════════════════════════════

def run_full_pipeline_cycle(
    scrape_query: str = None,
    scrape_city: str  = None,
    max_leads: int    = 50,
):
    """
    Cycle nocturne complet :
      1. Scraping de nouveaux leads
      2. Scraping des avis
      3. NLP
      4. Scoring
      5. Clustering
      6. Recommandations
      7. Génération de messages
      8. Rapport agent
    """
    print("\n" + "═" * 65)
    print("  🌙  CYCLE NOCTURNE COMPLET — PIPELINE AUTOMATIQUE")
    print(f"  Heure : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("═" * 65)

    # Paramètres de scraping depuis .env si non fournis
    query_str = scrape_query or os.getenv("SEARCH_QUERY", "restaurant")
    city      = scrape_city  or os.getenv("SEARCH_CITY",  "Tunis")

    steps_done = []

    # ── Étape 1 : Scraping leads ────────────────────────────────────────────
    print(f"\n  [1/7] 🔍 Scraping leads : {query_str} à {city}…")
    try:
        from extraction.scraper import run_scraper
        from db import insert_leads_to_db  # Adapter selon ton projet

        leads = run_scraper(query=query_str, city=city,
                            max_leads=max_leads, headless=True)
        if leads:
            # Insérer en base (adapter la fonction selon ton db.py)
            print(f"     ✅ {len(leads)} leads collectés")
            steps_done.append(f"Scraping : {len(leads)} leads")
        else:
            print("     ⚠️  Aucun lead collecté")
    except Exception as e:
        print(f"     ⚠️  Scraping ignoré : {e}")

    # ── Étape 2 : Scraping avis ─────────────────────────────────────────────
    print(f"\n  [2/7] 💬 Scraping des avis…")
    try:
        from extraction.scraper_avis import run_avis_scraper
        run_avis_scraper(max_leads=20, max_avis=5, headless=True)
        steps_done.append("Avis scrapés")
    except Exception as e:
        print(f"     ⚠️  Scraping avis ignoré : {e}")

    # ── Étape 3 : NLP ───────────────────────────────────────────────────────
    print(f"\n  [3/7] 🧠 Analyse NLP…")
    try:
        from nlp.sentiment_analyzer import run_sentiment_pipeline
        run_sentiment_pipeline()
        steps_done.append("NLP terminé")
    except Exception as e:
        print(f"     ⚠️  NLP ignoré : {e}")

    # ── Étape 4 : Scoring ───────────────────────────────────────────────────
    print(f"\n  [4/7] 🎯 Scoring…")
    try:
        from scoring.scoring_engine import run_scoring_pipeline
        run_scoring_pipeline()
        steps_done.append("Scoring terminé")
    except Exception as e:
        print(f"     ⚠️  Scoring ignoré : {e}")

    # ── Étape 5 : Clustering ────────────────────────────────────────────────
    print(f"\n  [5/7] 🔵 Clustering K-Means…")
    try:
        from ml.clustering import run_clustering
        run_clustering()
        steps_done.append("Clustering terminé")
    except Exception as e:
        print(f"     ⚠️  Clustering ignoré : {e}")

    # ── Étape 6 : Recommandations ───────────────────────────────────────────
    print(f"\n  [6/7] 📋 Recommandations…")
    try:
        import recommandation_engine as reco
        if hasattr(reco, "run_recommandation_pipeline"):
            reco.run_recommandation_pipeline()
            steps_done.append("Recommandations générées")
    except Exception as e:
        print(f"     ⚠️  Recommandations ignorées : {e}")

    # ── Étape 7 : Génération messages LLM ───────────────────────────────────
    print(f"\n  [7/7] ✨ Génération messages LLM…")
    try:
        from generation.generative_outreach_llm import run_llm_outreach
        run_llm_outreach(limit=20)
        steps_done.append("Messages LLM générés")
    except Exception as e:
        print(f"     ⚠️  Génération LLM ignorée : {e}")

    # ── Cycle agent (vérification finale) ───────────────────────────────────
    print(f"\n  [✓] 🤖 Cycle agent de vérification…")
    agent = LeadAgent(verbose=True)
    agent.run_cycle()

    print("\n" + "═" * 65)
    print("  ✅  CYCLE NOCTURNE TERMINÉ")
    print(f"  Étapes réussies : {len(steps_done)}")
    for s in steps_done:
        print(f"    ✔ {s}")
    print("═" * 65 + "\n")


# ═══════════════════════════════════════════════════════════════════════════
# PLANIFICATEUR
# ═══════════════════════════════════════════════════════════════════════════

def start_scheduler():
    """
    Lance le planificateur APScheduler.
    - Cycle léger toutes les 30 minutes (NLP + scoring + messages)
    - Cycle complet chaque nuit à 02h00 (scraping + tout le pipeline)
    """
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler
        from apscheduler.triggers.cron import CronTrigger
        from apscheduler.triggers.interval import IntervalTrigger
    except ImportError:
        print("❌ APScheduler non installé. Lance : pip install apscheduler")
        print("   En attendant, utilise : python agent/agent_runner.py --now")
        return

    scheduler = BlockingScheduler(timezone="Africa/Tunis")

    # ── Cycle léger : toutes les 30 minutes ─────────────────────────────────
    scheduler.add_job(
        func     = lambda: LeadAgent(verbose=True).run_cycle(),
        trigger  = IntervalTrigger(minutes=30),
        id       = "cycle_leger",
        name     = "Cycle léger — NLP + Scoring + Messages",
        replace_existing = True,
    )

    # ── Cycle complet : chaque nuit à 02h00 ─────────────────────────────────
    scheduler.add_job(
        func     = run_full_pipeline_cycle,
        trigger  = CronTrigger(hour=2, minute=0),
        id       = "cycle_nocturne",
        name     = "Cycle nocturne — Pipeline complet",
        replace_existing = True,
    )

    print("\n" + "═" * 65)
    print("  ⏰  PLANIFICATEUR AGENT DÉMARRÉ")
    print("═" * 65)
    print(f"  🔄 Cycle léger    : toutes les 30 minutes")
    print(f"  🌙 Cycle nocturne : chaque nuit à 02h00")
    print(f"  🕒 Heure actuelle : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"\n  Appuie sur Ctrl+C pour arrêter l'agent")
    print("═" * 65 + "\n")

    try:
        # Lancer un premier cycle immédiatement au démarrage
        print("  → Premier cycle de vérification au démarrage…\n")
        LeadAgent(verbose=True).run_cycle()

        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("\n\n⏹️  Agent arrêté proprement.")
        scheduler.shutdown()


# ═══════════════════════════════════════════════════════════════════════════
# UTILITAIRES — STATUS ET ALERTES
# ═══════════════════════════════════════════════════════════════════════════

def show_status(n: int = 20):
    """Affiche les dernières actions de l'agent."""
    rows = query(f"""
        SELECT cycle_id, action, result, detail, executed_at
        FROM agent_actions_log
        ORDER BY executed_at DESC
        LIMIT {n};
    """)

    print("\n" + "═" * 65)
    print("  📋  HISTORIQUE DES CYCLES AGENT")
    print("═" * 65)

    if not rows:
        print("  Aucune action enregistrée.")
        return

    current_cycle = None
    for row in rows:
        if row["cycle_id"] != current_cycle:
            current_cycle = row["cycle_id"]
            ts = row["executed_at"].strftime("%Y-%m-%d %H:%M")
            print(f"\n  🔄 {current_cycle}  ({ts})")
            print(f"  {'─' * 55}")

        icon = "✅" if row["result"] == "success" else "❌"
        print(f"  {icon} {row['action']:20s} | {row['detail'][:35]}")

    print("═" * 65 + "\n")


def show_alerts(unread_only: bool = True):
    """Affiche les alertes commerciales de l'agent."""
    where = "WHERE seen = FALSE" if unread_only else ""
    rows = query(f"""
        SELECT a.*, l.nom as lead_nom, l.score
        FROM agent_alerts a
        LEFT JOIN leads l ON l.id = a.lead_id
        {where}
        ORDER BY a.created_at DESC
        LIMIT 30;
    """)

    print("\n" + "═" * 65)
    title = "ALERTES NON LUES" if unread_only else "TOUTES LES ALERTES"
    print(f"  🔔  {title} — AGENT COMMERCIAL")
    print("═" * 65)

    if not rows:
        print("  ✅ Aucune alerte non lue.")
        return

    icons = {
        "new_high_priority": "🔥",
        "score_upgraded":    "📈",
        "negative_nlp":      "🚨",
    }

    for row in rows:
        icon = icons.get(row["alert_type"], "📌")
        ts   = row["created_at"].strftime("%d/%m %H:%M")
        print(f"\n  {icon} [{ts}] {row['alert_type']}")
        print(f"     {row['message']}")

    # Marquer comme lues
    if unread_only and rows:
        execute("UPDATE agent_alerts SET seen = TRUE WHERE seen = FALSE;")
        print(f"\n  ✅ {len(rows)} alertes marquées comme lues.")

    print("═" * 65 + "\n")


# ═══════════════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Agent autonome de prospection commerciale"
    )
    parser.add_argument("--now",     action="store_true",
                        help="Lancer un cycle immédiatement")
    parser.add_argument("--full",    action="store_true",
                        help="Lancer le pipeline complet (scraping inclus)")
    parser.add_argument("--status",  action="store_true",
                        help="Afficher l'historique des cycles")
    parser.add_argument("--alerts",  action="store_true",
                        help="Afficher les alertes commerciales")
    parser.add_argument("--all_alerts", action="store_true",
                        help="Afficher toutes les alertes (lues + non lues)")

    args = parser.parse_args()

    if args.status:
        show_status()
    elif args.alerts:
        show_alerts(unread_only=True)
    elif args.all_alerts:
        show_alerts(unread_only=False)
    elif args.now:
        agent = LeadAgent(verbose=True)
        agent.run_cycle()
    elif args.full:
        run_full_pipeline_cycle()
    else:
        # Mode planificateur continu
        start_scheduler()