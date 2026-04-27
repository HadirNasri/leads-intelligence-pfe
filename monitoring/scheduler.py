import sys
import time
from pathlib import Path
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

# Ajouter la racine du projet au path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def run_pipeline_job():
    """
    Job exécuté par le scheduler.
    Lance le pipeline complet et journalise l'heure.
    """
    print("\n" + "═" * 70)
    print(f"⏰ Scheduler déclenché à {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("🚀 Lancement automatique du pipeline complet...")
    print("═" * 70)

    try:
        from main_pipeline import run_full_pipeline
        run_full_pipeline()
        print("✅ Job scheduler terminé avec succès.")
    except Exception as e:
        print(f"❌ Erreur dans le job scheduler : {type(e).__name__}: {e}")


def start_daily_scheduler(hour: int = 8, minute: int = 0):
    """
    Lance le pipeline tous les jours à l'heure donnée.
    Exemple : 08:00 chaque jour.
    """
    scheduler = BlockingScheduler(timezone="Africa/Tunis")

    scheduler.add_job(
        run_pipeline_job,
        trigger=CronTrigger(hour=hour, minute=minute),
        id="daily_full_pipeline",
        name="Daily Full Pipeline",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    print("📅 Scheduler quotidien démarré.")
    print(f"   Exécution prévue chaque jour à {hour:02d}:{minute:02d} (Africa/Tunis)")
    print("   Arrêt : Ctrl+C\n")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("\n🛑 Scheduler arrêté proprement.")


def start_weekly_scheduler(day_of_week: str = "mon", hour: int = 9, minute: int = 0):
    """
    Lance le pipeline chaque semaine.
    day_of_week : mon, tue, wed, thu, fri, sat, sun
    """
    scheduler = BlockingScheduler(timezone="Africa/Tunis")

    scheduler.add_job(
        run_pipeline_job,
        trigger=CronTrigger(day_of_week=day_of_week, hour=hour, minute=minute),
        id="weekly_full_pipeline",
        name="Weekly Full Pipeline",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    print("📅 Scheduler hebdomadaire démarré.")
    print(f"   Exécution prévue chaque {day_of_week} à {hour:02d}:{minute:02d} (Africa/Tunis)")
    print("   Arrêt : Ctrl+C\n")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("\n🛑 Scheduler arrêté proprement.")


def run_once_now():
    """
    najmou nhotouha ttbadel kol youm automatiquement m3a 8h
    start_daily_scheduler(hour=8, minute=0)
    or par semaine
    start_weekly_scheduler(day_of_week="mon", hour=9, minute=0)
    """
    print("▶️ Exécution immédiate du pipeline via scheduler...")
    run_pipeline_job()


if __name__ == "__main__":
    # Choisis UN mode de lancement :

    # 1) Test immédiat
    run_once_now()

    # 2) Tous les jours à 08:00
    # start_daily_scheduler(hour=8, minute=0)

    # 3) Chaque lundi à 09:00
    # start_weekly_scheduler(day_of_week="mon", hour=9, minute=0)