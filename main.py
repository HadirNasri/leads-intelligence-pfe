import argparse
import os
import json
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from extraction.scraper import run_scraper
from extraction.cleaner import clean_leads, quality_report, save_clean_csv
from extraction.db import init_db, insert_leads_bulk
import pandas as pd

load_dotenv()

RAW_DIR = Path("data/raw")
RAW_DIR.mkdir(parents=True, exist_ok=True)


def run_pipeline(query, city, max_leads, headless, save_db, save_csv):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    print("\n" + "═" * 55)
    print("  🚀  PIPELINE EXTRACTION DES LEADS")
    print(f"  Query  : {query}")
    print(f"  Ville  : {city}")
    print(f"  Max    : {max_leads}")
    print("═" * 55 + "\n")

    print("── ÉTAPE 1 / 3 : Scraping Google Maps ──────────────────")
    raw_leads = run_scraper(query=query, city=city, max_leads=max_leads, headless=headless)

    if not raw_leads:
        print("⚠️  Aucun lead extrait.")
        return

    raw_json = RAW_DIR / f"raw_{timestamp}.json"
    with open(raw_json, "w", encoding="utf-8") as f:
        json.dump(raw_leads, f, ensure_ascii=False, indent=2, default=str)
    print(f"💾 Données brutes sauvegardées : {raw_json}")

    print("\n── ÉTAPE 2 / 3 : Nettoyage & Feature Engineering ───────")
    df_raw = pd.DataFrame(raw_leads)
    df_clean = clean_leads(df_raw)
    quality_report(df_clean)

    if save_csv:
        save_clean_csv(df_clean, filename=f"leads_clean_{timestamp}.csv")

    if save_db:
        print("── ÉTAPE 3 / 3 : Insertion PostgreSQL ───────────────────")
        try:
            init_db()
            leads_list = df_clean.to_dict(orient="records")
            insert_leads_bulk(leads_list)
        except Exception as e:
            print(f"❌ Erreur PostgreSQL : {e}")
            print("   → Les données sont sauvegardées en CSV et JSON.")
    else:
        print("── ÉTAPE 3 / 3 : (PostgreSQL ignoré)")

    print("\n✅ Pipeline terminé avec succès !\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--query",   default=os.getenv("SEARCH_QUERY", "agence digitale"))
    parser.add_argument("--city",    default=os.getenv("SEARCH_CITY", "Tunis"))
    parser.add_argument("--max",     type=int, default=int(os.getenv("MAX_LEADS", 10)))
    parser.add_argument("--visible", action="store_true")
    parser.add_argument("--no-db",   action="store_true")
    parser.add_argument("--no-csv",  action="store_true")
    args = parser.parse_args()

    run_pipeline(
        query=args.query,
        city=args.city,
        max_leads=args.max,
        headless=not args.visible,
        save_db=not args.no_db,
        save_csv=not args.no_csv,
    )