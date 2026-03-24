"""
scraper_avis.py — Collecte des textes d'avis Google Maps pour chaque lead

Pour chaque lead en base :
    1. Ouvre la fiche Google Maps
    2. Clique sur "Avis"
    3. Fait défiler pour charger tous les avis
    4. Extrait : auteur, note, date, texte
    5. Sauvegarde dans la table `avis` de PostgreSQL

Usage :
    python extraction/scraper_avis.py --max_leads 10 --max_avis 5
"""

import os
import re
import time
import random
import argparse
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager

load_dotenv()

# ── Config DB ────────────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# ── Sélecteurs CSS Google Maps ───────────────────────────────────────────────
SEL_BTN_AVIS      = 'button[jsaction*="reviews"]'        # Bouton "Avis"
SEL_AVIS_ITEMS    = 'div[data-review-id]'                # Conteneur d'un avis
SEL_AVIS_AUTEUR   = '.d4r55'                             # Nom de l'auteur
SEL_AVIS_NOTE     = 'span[role="img"]'                   # Note de l'avis
SEL_AVIS_DATE     = '.rsqaWe'                            # Date de l'avis
SEL_AVIS_TEXTE    = '.wiI7pd'                            # Texte de l'avis
SEL_AVIS_PLUS     = 'button.w8nwRe'                      # Bouton "Plus" pour déplier
SEL_COOKIES_BTN   = '//button[contains(., "Tout accepter") or contains(., "Accept all")]'
SEL_FEED_AVIS     = 'div[jsaction*="mouseover:pane"]'    # Panel des avis


def _rand_sleep(mini=0.5, maxi=1.5):
    time.sleep(random.uniform(mini, maxi))


def create_driver(headless: bool = True) -> webdriver.Chrome:
    options = Options()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1280,900")
    options.add_argument("--lang=fr-FR")
    service = Service(ChromeDriverManager(driver_version="145").install())
    driver = webdriver.Chrome(service=service, options=options)
    return driver


def accept_cookies(driver):
    try:
        btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, SEL_COOKIES_BTN))
        )
        btn.click()
        _rand_sleep()
    except Exception:
        pass


def init_avis_table():
    """Crée la table avis si elle n'existe pas."""
    CREATE_SQL = """
    CREATE TABLE IF NOT EXISTS avis (
        id              SERIAL PRIMARY KEY,
        lead_id         INTEGER REFERENCES leads(id) ON DELETE CASCADE,
        auteur          TEXT,
        note_avis       FLOAT,
        date_avis       TEXT,
        texte           TEXT,
        sentiment       TEXT DEFAULT NULL,
        sentiment_score FLOAT DEFAULT NULL,
        date_collecte   TIMESTAMP DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_avis_lead_id ON avis(lead_id);
    """
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(CREATE_SQL)
        conn.commit()
    print("✅ Table 'avis' prête.")


def insert_avis(lead_id: int, avis_list: list):
    """Insère les avis d'un lead en base."""
    INSERT_SQL = """
    INSERT INTO avis (lead_id, auteur, note_avis, date_avis, texte)
    VALUES (%s, %s, %s, %s, %s)
    ON CONFLICT DO NOTHING;
    """
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            for avis in avis_list:
                cur.execute(INSERT_SQL, (
                    lead_id,
                    avis.get("auteur"),
                    avis.get("note_avis"),
                    avis.get("date_avis"),
                    avis.get("texte"),
                ))
        conn.commit()


def load_leads_from_db(max_leads: int) -> list:
    """Charge les leads depuis PostgreSQL."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT l.id, l.nom, l.adresse, l.ville
                FROM leads l
                WHERE NOT EXISTS (
                    SELECT 1 FROM avis a WHERE a.lead_id = l.id
                )
                ORDER BY l.score DESC NULLS LAST
                LIMIT %s;
            """, (max_leads,))
            return [dict(r) for r in cur.fetchall()]


def build_gmaps_url(nom: str, adresse: str, ville: str) -> str:
    """Construit l'URL de recherche Google Maps pour un lead."""
    query = f"{nom} {ville}".replace(" ", "+")
    return f"https://www.google.com/maps/search/{query}"


def click_avis_tab(driver) -> bool:
    """Clique sur l'onglet Avis de la fiche."""
    try:
        # Chercher le bouton avis par différents sélecteurs
        selectors = [
            'button[jsaction*="review"]',
            'button[aria-label*="vis"]',
            '//button[contains(., "Avis")]',
        ]
        for sel in selectors:
            try:
                by = By.XPATH if sel.startswith("//") else By.CSS_SELECTOR
                btn = WebDriverWait(driver, 4).until(
                    EC.element_to_be_clickable((by, sel))
                )
                btn.click()
                _rand_sleep(1, 2)
                return True
            except Exception:
                continue
        return False
    except Exception:
        return False


def expand_avis_texts(driver):
    """Clique sur tous les boutons 'Plus' pour déplier les avis longs."""
    try:
        btns = driver.find_elements(By.CSS_SELECTOR, SEL_AVIS_PLUS)
        for btn in btns:
            try:
                driver.execute_script("arguments[0].click();", btn)
                time.sleep(0.3)
            except Exception:
                pass
    except Exception:
        pass


def scroll_avis_panel(driver, max_avis: int):
    """Fait défiler le panneau des avis."""
    try:
        for _ in range(max_avis // 3 + 10):
            # Scroll via la page entière
            driver.execute_script("window.scrollBy(0, 800);")
            _rand_sleep(0.8, 1.2)

            # Essayer aussi le panel principal
            try:
                panels = driver.find_elements(
                    By.CSS_SELECTOR, 'div[role="main"]')
                if panels:
                    driver.execute_script(
                        "arguments[0].scrollBy(0, 800);", panels[0])
            except Exception:
                pass

            current = driver.find_elements(
                By.CSS_SELECTOR, SEL_AVIS_ITEMS)
            if len(current) >= max_avis:
                break
    except Exception:
        pass


def extract_note_from_avis(el) -> float | None:
    """Extrait la note d'un élément d'avis."""
    try:
        note_el = el.find_element(By.CSS_SELECTOR, SEL_AVIS_NOTE)
        aria = note_el.get_attribute("aria-label") or ""
        m = re.search(r'(\d+)', aria)
        return float(m.group(1)) if m else None
    except Exception:
        return None


def scrape_avis_for_lead(driver, lead: dict, max_avis: int = 5) -> list:
    """Scrape les avis d'un lead et retourne une liste de dicts."""
    url = build_gmaps_url(lead["nom"], lead.get("adresse", ""), lead.get("ville", ""))
    driver.get(url)
    _rand_sleep(2, 3)
    accept_cookies(driver)

    # Cliquer sur la première fiche si liste de résultats
    try:
        first = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, 'a.hfpxzc'))
        )
        first.click()
        _rand_sleep(2, 3)
    except Exception:
        pass

    # Cliquer sur l'onglet Avis
    if not click_avis_tab(driver):
        return []

    # Scroll pour charger les avis
    scroll_avis_panel(driver, max_avis)
    expand_avis_texts(driver)
    _rand_sleep(1, 2)

    # Extraire les avis
    avis_elements = driver.find_elements(By.CSS_SELECTOR, SEL_AVIS_ITEMS)
    avis_list = []

    for el in avis_elements[:max_avis]:
        try:
            auteur = None
            try:
                auteur = el.find_element(By.CSS_SELECTOR, SEL_AVIS_AUTEUR).text.strip()
            except Exception:
                pass

            note_avis = extract_note_from_avis(el)

            date_avis = None
            try:
                date_avis = el.find_element(By.CSS_SELECTOR, SEL_AVIS_DATE).text.strip()
            except Exception:
                pass

            texte = None
            try:
                texte = el.find_element(By.CSS_SELECTOR, SEL_AVIS_TEXTE).text.strip()
                if not texte:
                    texte = None
            except Exception:
                pass

            # Ne garder que les avis avec du texte
            if texte:
                avis_list.append({
                    "auteur":    auteur,
                    "note_avis": note_avis,
                    "date_avis": date_avis,
                    "texte":     texte,
                })
        except Exception:
            continue

    return avis_list


def run_avis_scraper(max_leads: int = 10, max_avis: int = 5,
                     headless: bool = True):
    """Pipeline complet de collecte des avis — avec redémarrage automatique."""
    print("\n" + "═" * 60)
    print("  💬  COLLECTE DES AVIS GOOGLE MAPS")
    print("═" * 60)

    init_avis_table()

    leads = load_leads_from_db(max_leads)
    print(f"\n📋 {len(leads)} leads à traiter (sans avis collectés)\n")

    if not leads:
        print("✅ Tous les leads ont déjà des avis collectés !")
        return

    driver = create_driver(headless=headless)
    total_avis = 0
    RESTART_EVERY = 50   # redémarre Chrome tous les 50 leads

    try:
        for i, lead in enumerate(leads, 1):
            # ── Redémarrage préventif toutes les 50 leads ──────────────────
            if i > 1 and (i - 1) % RESTART_EVERY == 0:
                print(f"\n🔄 Redémarrage préventif du navigateur (lead {i})…")
                try:
                    driver.quit()
                except Exception:
                    pass
                import time
                time.sleep(3)
                driver = create_driver(headless=headless)
                print("✅ Navigateur redémarré.\n")

            print(f"   [{i:02d}/{len(leads)}] {lead['nom'][:45]}…", end=" ")
            try:
                avis = scrape_avis_for_lead(driver, lead, max_avis=max_avis)
                if avis:
                    insert_avis(lead["id"], avis)
                    total_avis += len(avis)
                    print(f"✔  {len(avis)} avis collectés")
                else:
                    print(f"⚠️  Aucun avis trouvé")
                _rand_sleep(1, 2)

            except Exception as e:
                err_msg = str(e)
                if "invalid session id" in err_msg or "no such session" in err_msg:
                    print(f"❌  Session perdue — redémarrage…")
                    try:
                        driver.quit()
                    except Exception:
                        pass
                    import time
                    time.sleep(3)
                    driver = create_driver(headless=headless)
                    # Réessayer ce lead une fois
                    try:
                        avis = scrape_avis_for_lead(driver, lead, max_avis=max_avis)
                        if avis:
                            insert_avis(lead["id"], avis)
                            total_avis += len(avis)
                            print(f"   ↩️  Retry OK : {len(avis)} avis collectés")
                        else:
                            print(f"   ↩️  Retry : aucun avis")
                    except Exception:
                        print(f"   ↩️  Retry échoué, on continue")
                else:
                    print(f"❌  Erreur : {e}")
    finally:
        try:
            driver.quit()
        except Exception:
            pass

    print(f"\n🎯 Collecte terminée : {total_avis} avis collectés pour {len(leads)} leads.")
    print("✅ Prochaine étape : python nlp/sentiment_analyzer.py\n")

# ── Point d'entrée CLI ───────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scraper d'avis Google Maps")
    parser.add_argument("--max_leads", type=int, default=10,
                        help="Nombre de leads à traiter")
    parser.add_argument("--max_avis",  type=int, default=5,
                        help="Nombre max d'avis par lead")
    parser.add_argument("--visible",   action="store_true",
                        help="Afficher le navigateur")
    args = parser.parse_args()

    run_avis_scraper(
        max_leads=args.max_leads,
        max_avis=args.max_avis,
        headless=not args.visible,
    )