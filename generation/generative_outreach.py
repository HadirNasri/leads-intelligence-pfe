import os
from pathlib import Path
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv()

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", 5432)),
    "dbname": os.getenv("DB_NAME", "leads_db"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}


def get_connection():
    return psycopg2.connect(**DB_CONFIG)


def load_target_leads(limit: int | None = None) -> list[dict]:
    sql = """
        SELECT
            id,
            nom,
            secteur_detected,
            ville,
            score,
            priorite,
            site_type,
            type_offre,
            recommandation,
            raison_reco,
            urgence_reco,
            pct_avis_positif,
            pct_avis_negatif
        FROM leads
        WHERE score IS NOT NULL
        ORDER BY score DESC
    """
    if limit:
        sql += f" LIMIT {int(limit)}"

    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql)
            return [dict(r) for r in cur.fetchall()]


def delete_existing_messages_for_lead(lead_id: int):
    sql = "DELETE FROM lead_generated_messages WHERE lead_id = %s;"
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (lead_id,))
        conn.commit()


def save_generated_message(lead_id: int, channel: str, message: str, subject: str | None = None):
    sql = """
        INSERT INTO lead_generated_messages (lead_id, channel, subject, message)
        VALUES (%s, %s, %s, %s);
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (lead_id, channel, subject, message))
        conn.commit()


def sector_pitch(secteur: str | None) -> str:
    mapping = {
        "restaurant": "augmenter la visibilité locale et encourager les réservations",
        "dentiste": "renforcer la crédibilité en ligne et faciliter la prise de rendez-vous",
        "spa_beaute": "valoriser les prestations et attirer une clientèle locale qualifiée",
        "salle_sport": "améliorer la visibilité digitale et augmenter les inscriptions",
        "hotel": "développer la présence en ligne et générer plus de réservations directes",
        "clinique": "améliorer la visibilité et rassurer les patients grâce à une présence digitale professionnelle",
        "avocat": "renforcer l’image professionnelle et améliorer l’acquisition de nouveaux clients",
        "expert_comptable": "améliorer la crédibilité digitale et capter plus de prospects qualifiés",
        "agence_immobiliere": "générer plus de contacts et mieux valoriser les biens et services",
        "location_voitures": "augmenter les demandes de réservation et la visibilité locale",
    }
    return mapping.get(secteur, "développer la visibilité digitale et attirer davantage de prospects")


def site_observation(site_type: str | None) -> str:
    if site_type == "none":
        return "Nous avons remarqué l'absence de site web professionnel"
    if site_type == "social":
        return "Nous avons constaté que votre présence digitale repose surtout sur les réseaux sociaux"
    if site_type == "basic":
        return "Nous avons identifié un site web existant mais avec un potentiel d’optimisation important"
    if site_type == "real":
        return "Votre présence web existe déjà, mais elle peut encore être renforcée"
    return "Nous avons analysé votre présence digitale actuelle"


def urgency_cta(urgence: str | None) -> str:
    if urgence == "Immédiate":
        return "Seriez-vous disponible pour un échange rapide cette semaine ?"
    if urgence == "Planifiée":
        return "Seriez-vous ouvert à un échange dans les prochains jours ?"
    return "Nous pouvons échanger quand cela vous conviendra."


def reputation_hook(pos: float | None, neg: float | None) -> str:
    if neg is not None and neg > 30:
        return "Nous pensons également qu’un travail sur la réputation en ligne et les avis clients pourrait avoir un impact rapide."
    if pos is not None and pos >= 80:
        return "Vos signaux de réputation sont encourageants, ce qui constitue une excellente base pour accélérer votre visibilité digitale."
    return ""


def build_email_subject(lead: dict) -> str:
    secteur = lead.get("secteur_detected") or "votre activité"
    priorite = lead.get("priorite") or ""
    if priorite == "Haute":
        return f"Une opportunité digitale concrète pour {secteur}"
    return f"Idées pour renforcer la visibilité digitale de votre activité"


def build_email_body(lead: dict) -> str:
    nom = lead.get("nom", "votre entreprise")
    secteur = lead.get("secteur_detected", "activité")
    offre = lead.get("type_offre", "solution digitale personnalisée")
    reco = lead.get("recommandation", "améliorer votre visibilité digitale")
    raison = lead.get("raison_reco", "")
    observation = site_observation(lead.get("site_type"))
    pitch = sector_pitch(secteur)
    hook = reputation_hook(lead.get("pct_avis_positif"), lead.get("pct_avis_negatif"))
    cta = urgency_cta(lead.get("urgence_reco"))

    body = f"""Bonjour,

Je me permets de vous contacter au sujet de {nom}.

{observation}, et nous pensons qu’il existe une belle opportunité pour {pitch}.

Nous pourrions vous accompagner à travers une offre adaptée, par exemple : {offre}.
Notre recommandation principale serait : {reco}.
"""
    if raison:
        body += f"\nCette recommandation s’appuie notamment sur le constat suivant : {raison}\n"
    if hook:
        body += f"\n{hook}\n"

    body += f"""
L’objectif serait de vous aider à mieux convertir votre visibilité en opportunités concrètes.

{cta}

Bien cordialement,
L’équipe Creative Comet
"""
    return body.strip()


def build_linkedin_message(lead: dict) -> str:
    nom = lead.get("nom", "votre entreprise")
    secteur = lead.get("secteur_detected", "activité")
    offre = lead.get("type_offre", "solution digitale adaptée")
    observation = site_observation(lead.get("site_type"))
    cta = urgency_cta(lead.get("urgence_reco"))

    return (
        f"Bonjour, nous avons analysé le profil digital de {nom}. "
        f"{observation}. "
        f"Nous pensons qu’une approche orientée {offre.lower()} pourrait aider votre {secteur} à gagner en visibilité et en acquisition. "
        f"{cta}"
    )


def build_call_script(lead: dict) -> str:
    nom = lead.get("nom", "l’entreprise")
    reco = lead.get("recommandation", "améliorer la présence digitale")
    secteur = lead.get("secteur_detected", "activité")

    return (
        f"Bonjour, je vous contacte concernant {nom}. "
        f"Nous avons identifié un potentiel d’amélioration digitale pour votre {secteur}, "
        f"notamment autour de : {reco}. "
        f"L’idée serait de voir rapidement comment améliorer votre visibilité et attirer plus de prospects."
    )


def generate_messages_for_lead(lead: dict):
    lead_id = lead["id"]
    delete_existing_messages_for_lead(lead_id)

    email_subject = build_email_subject(lead)
    email_body = build_email_body(lead)
    linkedin_message = build_linkedin_message(lead)
    call_script = build_call_script(lead)

    save_generated_message(lead_id, "email", email_body, email_subject)
    save_generated_message(lead_id, "linkedin", linkedin_message)
    save_generated_message(lead_id, "call", call_script)


def run_generative_outreach(limit: int | None = None):
    print("\n" + "═" * 65)
    print("  ✨  GÉNÉRATION DE MESSAGES COMMERCIAUX")
    print("═" * 65)

    leads = load_target_leads(limit=limit)
    print(f"📥 Leads chargés : {len(leads)}")

    done = 0
    for lead in leads:
        try:
            generate_messages_for_lead(lead)
            done += 1
            print(f"✅ Messages générés pour : {lead.get('nom', 'Lead')}")
        except Exception as e:
            print(f"❌ Erreur pour {lead.get('nom', 'Lead')} : {e}")

    print("\n" + "═" * 65)
    print("✅ GÉNÉRATION TERMINÉE")
    print("═" * 65)
    print(f"Messages générés pour {done} leads.")
    print()


if __name__ == "__main__":
    run_generative_outreach(limit=20)