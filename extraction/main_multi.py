"""
main_multi.py — Pipeline de scraping multi-secteurs

Usage :
    # Rapide : 10 secteurs × 3 villes (recommandé pour commencer)
    python main_multi.py --mode quick --max_leads 15

    # Secteur spécifique
    python main_multi.py --mode secteur --secteur dentiste --ville Tunis --max_leads 20

    # Complet : tous les secteurs (long)
    python main_multi.py --mode full --max_leads 10

Options :
    --mode       : quick | secteur | full
    --secteur    : clé du secteur (ex: dentiste, hotel, restaurant)
    --ville      : ville spécifique (ex: "Tunis", "Sfax")
    --max_leads  : nombre de leads par requête (défaut: 15)
    --visible    : afficher le navigateur Chrome
    --no_avis    : ne pas collecter les avis (plus rapide)
"""

import os
import sys
import time
import argparse
import pandas as pd
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from datetime import datetime
from pathlib import Path

# Ajouter le dossier parent au path
sys.path.insert(0, str(Path(__file__).parent))

from extraction.sectors_config import get_all_queries, get_quick_queries, SECTEURS
from extraction.scraper         import run_scraper
from extraction.cleaner         import clean_leads
from extraction.db              import insert_leads_bulk, get_connection

load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}


def get_existing_names() -> set:
    """Récupère les noms déjà en base pour éviter les doublons inter-secteurs."""
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT LOWER(nom) FROM leads;")
                return {r[0] for r in cur.fetchall() if r[0]}
    except Exception:
        return set()


def update_secteur_in_db(lead_ids: list, secteur: str):
    """Met à jour le secteur des leads nouvellement insérés."""
    if not lead_ids:
        return
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE leads SET secteur = %s, secteur_clean = %s WHERE id = ANY(%s);",
                    (secteur, secteur, lead_ids)
                )
            conn.commit()
    except Exception as e:
        print(f"   ⚠️  Impossible de mettre à jour le secteur : {e}")


def get_last_inserted_ids(n: int) -> list:
    """Récupère les n derniers IDs insérés."""
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM leads ORDER BY id DESC LIMIT %s;", (n,)
                )
                return [r[0] for r in cur.fetchall()]
    except Exception:
        return []


def run_single_query(query_info: dict, max_leads: int,
                     headless: bool, existing_names: set) -> int:
    """
    Lance le scraping pour une seule requête.
    Retourne le nombre de leads insérés.
    """
    query   = query_info["query"]
    secteur = query_info["secteur"]
    ville   = query_info["ville"]

    print(f"\n   🔍 {query}")

    try:
        # 1. Scraping
        raw_leads = run_scraper(
            query=query,
            city=ville,
            max_leads=max_leads,
            headless=headless,
        )

        if not raw_leads:
            print(f"      ⚠️  Aucun lead trouvé")
            return 0

        # 2. Filtrer les doublons avec la base existante
        nouveaux = [
            lead for lead in raw_leads
            if lead.get("nom") and lead["nom"].lower() not in existing_names
        ]
        doublons = len(raw_leads) - len(nouveaux)

        if not nouveaux:
            print(f"      ⚠️  Tous déjà en base ({doublons} doublons)")
            return 0

        # 3. Nettoyage
        df_raw   = pd.DataFrame(nouveaux)
        df_clean = clean_leads(df_raw)
        df_clean["secteur"]       = secteur
        df_clean["secteur_clean"] = secteur
        df_clean["ville"]         = df_clean["ville"].fillna(ville)

        if df_clean.empty:
            print(f"      ⚠️  Aucun lead valide après nettoyage")
            return 0

        # 4. Insertion
        leads_list = df_clean.to_dict("records")
        avant      = get_last_inserted_ids(1)
        nb_inseres = insert_leads_bulk(leads_list)

        # Mettre à jour le secteur des nouveaux leads
        apres = get_last_inserted_ids(nb_inseres + 5)
        new_ids = [i for i in apres if not avant or i > avant[0]]
        if new_ids:
            update_secteur_in_db(new_ids, secteur)

        # Mettre à jour le cache des noms
        for lead in nouveaux:
            if lead.get("nom"):
                existing_names.add(lead["nom"].lower())

        print(f"      ✅ {nb_inseres} leads insérés  "
              f"(ignorés: {doublons} doublons, {len(nouveaux)-nb_inseres} echecs)")
        return nb_inseres

    except Exception as e:
        print(f"      ❌ Erreur : {e}")
        return 0


def run_multi_scraper(
    queries:    list,
    max_leads:  int  = 15,
    headless:   bool = True,
    pause_sec:  int  = 3,
):
    """Pipeline principal multi-secteurs."""

    print("\n" + "═" * 65)
    print("  🚀  SCRAPING MULTI-SECTEURS")
    print("═" * 65)
    print(f"  Requêtes à traiter : {len(queries)}")
    print(f"  Max leads / requête : {max_leads}")
    print(f"  Mode navigateur    : {'visible' if not headless else 'headless'}")
    print("═" * 65)

    existing_names = get_existing_names()
    print(f"\n  📋 Déjà en base : {len(existing_names)} leads (doublons ignorés)")

    total_inseres  = 0
    total_queries  = len(queries)
    stats_secteur  = {}

    start_time = time.time()

    for i, query_info in enumerate(queries, 1):
        secteur = query_info["secteur"]
        print(f"\n[{i:03d}/{total_queries}] Secteur: {secteur:20s} | Ville: {query_info['ville']}")

        nb = run_single_query(query_info, max_leads, headless, existing_names)
        total_inseres += nb

        stats_secteur[secteur] = stats_secteur.get(secteur, 0) + nb

        # Pause anti-détection entre les requêtes
        if i < total_queries:
            time.sleep(pause_sec)

    # ── Rapport final ──────────────────────────────────────────────────────
    elapsed = time.time() - start_time
    print("\n" + "═" * 65)
    print("  📊  RAPPORT FINAL")
    print("═" * 65)
    print(f"  Durée totale          : {elapsed/60:.1f} minutes")
    print(f"  Requêtes traitées     : {total_queries}")
    print(f"  Leads insérés total   : {total_inseres}")

    print(f"\n  ── Par secteur ───────────────────────────────────────────")
    for sect, nb in sorted(stats_secteur.items(), key=lambda x: -x[1]):
        if nb > 0:
            print(f"  {sect:25s} : {nb:3d} leads")

    # Total en base
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM leads;")
                total_db = cur.fetchone()[0]
        print(f"\n  📦 Total leads en base  : {total_db}")
    except Exception:
        pass

    print("\n✅ Scraping multi-secteurs terminé !")
    print("   Relancez le scoring : python scoring\\scoring_engine.py\n")

    return total_inseres


# ═══════════════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scraper multi-secteurs")
    parser.add_argument("--mode",      choices=["quick", "secteur", "full"],
                        default="quick",
                        help="quick=10 secteurs×3 villes | secteur=1 secteur | full=tout")
    parser.add_argument("--secteur",   type=str,  default=None,
                        help=f"Secteur spécifique. Choix : {', '.join(SECTEURS.keys())}")
    parser.add_argument("--ville",     type=str,  default=None,
                        help="Ville spécifique (ex: Tunis)")
    parser.add_argument("--max_leads", type=int,  default=15,
                        help="Nombre max de leads par requête (défaut: 15)")
    parser.add_argument("--visible",   action="store_true",
                        help="Afficher le navigateur Chrome")
    parser.add_argument("--pause",     type=int,  default=3,
                        help="Pause en secondes entre requêtes (défaut: 3)")
    args = parser.parse_args()

    # ── Construction des requêtes selon le mode ────────────────────────────
    if args.mode == "quick":
        villes  = [args.ville] if args.ville else None
        queries = get_quick_queries(villes=villes)
        print(f"\n📋 Mode QUICK : {len(queries)} requêtes")

    elif args.mode == "secteur":
        if not args.secteur:
            print(f"❌ --secteur requis. Choix : {', '.join(SECTEURS.keys())}")
            sys.exit(1)
        villes  = [args.ville] if args.ville else ["Tunis", "La Marsa", "Ariana"]
        queries = get_all_queries(secteurs=[args.secteur], villes=villes)
        print(f"\n📋 Mode SECTEUR ({args.secteur}) : {len(queries)} requêtes")

    elif args.mode == "full":
        villes  = [args.ville] if args.ville else None
        queries = get_all_queries(villes=villes, max_per_secteur=1)
        print(f"\n📋 Mode FULL : {len(queries)} requêtes")

    # ── Lancement ─────────────────────────────────────────────────────────
    run_multi_scraper(
        queries   = queries,
        max_leads = args.max_leads,
        headless  = not args.visible,
        pause_sec = args.pause,
    )