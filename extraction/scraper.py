import re
import time
import random
import argparse
import os
from dotenv import load_dotenv

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager

load_dotenv()


# ── Sélecteurs CSS / XPath Google Maps ─────────────────────────────────────
SEL_RESULT_ITEMS  = 'a.hfpxzc'
SEL_NOM           = 'h1.DUwDvf'
SEL_ADRESSE       = 'button[data-item-id="address"] .Io6YTe'
SEL_TELEPHONE     = '[data-item-id^="phone"] .Io6YTe'
SEL_SITE_WEB      = 'a[data-item-id="authority"] .Io6YTe'
SEL_NOTE          = 'div.F7nice span[aria-hidden="true"]'
SEL_NB_AVIS       = 'div.F7nice'
SEL_HORAIRES      = '.t39EBf'
SEL_FEED          = 'div[role="feed"]'
SEL_COOKIES_BTN   = '//button[contains(., "Tout accepter") or contains(., "Accept all")]'


def _rand_sleep(mini=0.8, maxi=2.2):
    time.sleep(random.uniform(mini, maxi))


def _extract_coords(url: str) -> tuple:
    """Extraite latitude et longitude depuis l'URL Google Maps."""
    m = re.search(r'@(-?\d+\.\d+),(-?\d+\.\d+)', url)
    if m:
        return float(m.group(1)), float(m.group(2))
    return None, None


def _safe_text(driver, selector: str, by=By.CSS_SELECTOR, timeout=3) -> str | None:
    """Retourne le texte d'un élément ou None si absent."""
    try:
        el = WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((by, selector))
        )
        return el.text.strip() or None
    except Exception:
        return None


def _safe_float(value: str | None) -> float | None:
    if not value:
        return None
    value = value.replace(",", ".").strip()
    m = re.search(r'\d+(\.\d+)?', value)
    return float(m.group()) if m else None


def _safe_int(value: str | None) -> int | None:
    if not value:
        return None
    cleaned = re.sub(r'\D', '', value)
    return int(cleaned) if cleaned else None


def create_driver(headless: bool = True) -> webdriver.Chrome:
    """Crée et retourne un driver Chrome configuré."""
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
    """Accepte les cookies Google si le popup apparaît."""
    try:
        btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, SEL_COOKIES_BTN))
        )
        btn.click()
        _rand_sleep(1, 2)
    except Exception:
        pass  # Pas de popup cookies, on continue


def scroll_results(driver, max_leads: int) -> list:
    """Fait défiler le panneau de résultats pour charger les fiches."""
    prev_count = 0
    stall_count = 0

    while True:
        items = driver.find_elements(By.CSS_SELECTOR, SEL_RESULT_ITEMS)
        count = len(items)
        print(f"   {count} fiches chargées…", end="\r")

        if count >= max_leads:
            break

        if count == prev_count:
            stall_count += 1
            if stall_count >= 5:
                break  # Fin de la liste
        else:
            stall_count = 0

        prev_count = count

        # Scroll du panneau de résultats
        try:
            feed = driver.find_element(By.CSS_SELECTOR, SEL_FEED)
            driver.execute_script("arguments[0].scrollBy(0, 800);", feed)
        except NoSuchElementException:
            break

        _rand_sleep(0.8, 1.5)

    items = driver.find_elements(By.CSS_SELECTOR, SEL_RESULT_ITEMS)
    return [item.get_attribute("href") for item in items[:max_leads]]


def scrape_lead(driver, url: str, secteur: str, ville: str) -> dict:
    """Ouvre une fiche et extrait tous les champs."""
    driver.get(url)
    _rand_sleep(1.5, 3.0)

    nom       = _safe_text(driver, SEL_NOM)
    adresse   = _safe_text(driver, SEL_ADRESSE)
    telephone = _safe_text(driver, SEL_TELEPHONE)
    site_web  = _safe_text(driver, SEL_SITE_WEB)
    note_raw  = _safe_text(driver, SEL_NOTE)
    avis_el   = _safe_text(driver, SEL_NB_AVIS)
    # Debug temporaire
    print(f"DEBUG avis_el brut: {repr(avis_el)}")
    horaires  = _safe_text(driver, SEL_HORAIRES)

    # GPS depuis l'URL courante
    lat, lng = _extract_coords(driver.current_url)

    # Extraire uniquement les chiffres du nombre d'avis
    nb_avis_raw = None
    if avis_el:
        m = re.search(r'\((\d[\d\s]*)\)', avis_el)
        if m:
            nb_avis_raw = m.group(1)

    return {
        "nom":          nom,
        "telephone":    telephone,
        "adresse":      adresse,
        "ville":        ville,
        "latitude":     lat,
        "longitude":    lng,
        "note_moyenne": _safe_float(note_raw),
        "nb_avis":      _safe_int(nb_avis_raw),
        "site_web":     site_web,
        "secteur":      secteur,
        "horaires":     horaires,
        "source":       "google_maps",
    }


def run_scraper(query: str, city: str, max_leads: int = 100,
                headless: bool = True) -> list[dict] | None:
    """
    Lance le scraping Google Maps et retourne la liste des leads extraits.
    """
    search_term = f"{query} {city}"
    gmap_url    = f"https://www.google.com/maps/search/{search_term.replace(' ', '+')}"
    leads = []

    print(f"\n🔍 Recherche : « {search_term} »")
    print(f"   Mode : {'headless' if headless else 'visible (navigateur ouvert)'}\n")

    driver = create_driver(headless=headless)

    try:
        driver.get(gmap_url)
        _rand_sleep(2, 3)
        accept_cookies(driver)

        print(f"⏬ Chargement des fiches (max {max_leads})…")
        urls = scroll_results(driver, max_leads)
        print(f"\n✅ {len(urls)} fiches à scraper\n")

        for i, url in enumerate(urls, 1):
            try:
                print(f"   [{i:03d}/{len(urls)}] Extraction…", end=" ")
                lead = scrape_lead(driver, url, secteur=query, ville=city)
                leads.append(lead)
                print(f"✔  {lead.get('nom', 'N/A')}")
                _rand_sleep(0.5, 1.5)
            except TimeoutException:
                print(f"⚠️  Timeout sur la fiche {i}, on passe.")
            except Exception as e:
                print(f"❌  Erreur fiche {i} : {e}")

    finally:
        driver.quit()

    print(f"\n🎯 Extraction terminée : {len(leads)} leads collectés.")
    return leads


# ── Point d'entrée CLI ──────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scraper Google Maps → leads")
    parser.add_argument("--query",   default=os.getenv("SEARCH_QUERY", "restaurant"))
    parser.add_argument("--city",    default=os.getenv("SEARCH_CITY",  "Tunis"))
    parser.add_argument("--max",     type=int, default=int(os.getenv("MAX_LEADS", 50)))
    parser.add_argument("--visible", action="store_true",
                        help="Afficher le navigateur Chrome")
    args = parser.parse_args()

    leads = run_scraper(
        query=args.query,
        city=args.city,
        max_leads=args.max,
        headless=not args.visible,
    )
