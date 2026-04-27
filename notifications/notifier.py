import os
from typing import Any, Dict, List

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


# =========================================================
# DB HELPERS
# =========================================================

def get_connection():
    return psycopg2.connect(**DB_CONFIG)


def fetch_lead_by_id(lead_id: int) -> Dict[str, Any] | None:
    sql = """
        SELECT
            id, nom, secteur, secteur_detected, ville,
            score, priorite, site_web, site_type,
            note_moyenne, nb_avis,
            pct_avis_positif, pct_avis_negatif
        FROM leads
        WHERE id = %s;
    """
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, (lead_id,))
            row = cur.fetchone()
            return dict(row) if row else None


def insert_notification(lead_id: int, title: str, message: str, level: str = "info"):
    sql = """
        INSERT INTO notifications (lead_id, title, message, level, created_at)
        VALUES (%s, %s, %s, %s, NOW());
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (lead_id, title, message, level))
        conn.commit()


def fetch_recent_unread_notifications(limit: int = 20) -> List[Dict[str, Any]]:
    sql = """
        SELECT n.id, n.lead_id, n.title, n.message, n.level, n.is_read, n.created_at,
               l.nom
        FROM notifications n
        LEFT JOIN leads l ON l.id = n.lead_id
        WHERE n.is_read = FALSE
        ORDER BY n.created_at DESC
        LIMIT %s;
    """
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, (limit,))
            return [dict(row) for row in cur.fetchall()]


# =========================================================
# RULES
# =========================================================

def build_notification_from_change(change: Dict[str, Any]) -> Dict[str, str] | None:
    """
    Transforme un changement détecté en notification.
    Retourne None si aucun message ne doit être généré.
    """
    lead_id = change["lead_id"]
    change_type = change["change_type"]
    field_name = change["field_name"]
    old_value = change.get("old_value")
    new_value = change.get("new_value")

    # changements à ignorer pour éviter le bruit
    if change_type in {"cluster_changed", "recommendation_changed", "score_change"}:
        return None

    lead = fetch_lead_by_id(lead_id)
    if not lead:
        return None

    lead_name = lead.get("nom", f"Lead #{lead_id}")

    # 1. Nouveau lead
    if change_type == "new_lead_detected":
        return {
            "title": "🆕 Nouveau lead détecté",
            "message": f"{lead_name} a été ajouté au système et doit être analysé par les commerciaux.",
            "level": "success",
        }

    # 2. Priorité changée
    if change_type == "priority_changed":
        if new_value == "Haute":
            return {
                "title": "🚨 Lead devenu haute priorité",
                "message": f"{lead_name} est maintenant classé en priorité Haute.",
                "level": "danger",
            }
        return {
            "title": "🔄 Changement de priorité",
            "message": f"{lead_name} a changé de priorité : {old_value} → {new_value}.",
            "level": "warning",
        }

    # 3. Hausse du score
    if change_type == "score_increase":
        return {
            "title": "📈 Score en hausse",
            "message": f"{lead_name} a vu son score augmenter : {old_value} → {new_value}.",
            "level": "success",
        }

    # 4. Chute du score
    if change_type == "score_drop":
        return {
            "title": "📉 Score en baisse",
            "message": f"{lead_name} a vu son score diminuer : {old_value} → {new_value}.",
            "level": "warning",
        }

    # 5. Site web ajouté
    if change_type == "website_added":
        return {
            "title": "🌐 Site web ajouté",
            "message": f"{lead_name} dispose maintenant d’un site web. Revoir son besoin digital.",
            "level": "info",
        }

    # 6. Site web supprimé
    if change_type == "website_removed":
        return {
            "title": "❌ Site web supprimé",
            "message": f"{lead_name} n’a plus de site web détecté. Opportunité commerciale potentielle.",
            "level": "danger",
        }

    # 7. Avis en hausse
    if change_type == "reviews_increase":
        return {
            "title": "💬 Nouveaux avis détectés",
            "message": f"{lead_name} a reçu de nouveaux avis. Vérifier l’évolution de sa réputation.",
            "level": "info",
        }

    # 8. Note améliorée
    if change_type == "rating_improved":
        return {
            "title": "⭐ Réputation améliorée",
            "message": f"{lead_name} a amélioré sa note Google : {old_value} → {new_value}.",
            "level": "success",
        }

    # 9. Note en baisse
    if change_type == "rating_dropped":
        return {
            "title": "⚠️ Réputation dégradée",
            "message": f"{lead_name} a vu sa note baisser : {old_value} → {new_value}.",
            "level": "danger",
        }

    # 10. Cluster changé
    if change_type == "cluster_changed":
        return {
            "title": "🧩 Changement de segment",
            "message": f"{lead_name} a changé de cluster. Son profil commercial a évolué.",
            "level": "info",
        }

    # 11. Recommandation changée
    if change_type == "recommendation_changed":
        return {
            "title": "🎯 Recommandation mise à jour",
            "message": f"La recommandation commerciale de {lead_name} a changé.",
            "level": "info",
        }

    return None


# =========================================================
# MAIN PIPELINE
# =========================================================

def generate_notifications(changes: List[Dict[str, Any]]) -> int:
    """
    Génère et enregistre des notifications à partir des changements détectés.
    Retourne le nombre de notifications créées.
    """
    count = 0

    for change in changes:
        notif = build_notification_from_change(change)
        if notif:
            insert_notification(
                lead_id=change["lead_id"],
                title=notif["title"],
                message=notif["message"],
                level=notif["level"],
            )
            count += 1

    return count


def run_notifier_with_changes(changes: List[Dict[str, Any]]) -> int:
    print("\n" + "═" * 65)
    print("  🔔  NOTIFIER — GÉNÉRATION DES ALERTES")
    print("═" * 65)

    nb = generate_notifications(changes)

    print(f"✅ Notifications créées : {nb}")

    recent = fetch_recent_unread_notifications(limit=10)
    if recent:
        print("\n── Aperçu des notifications récentes ─────────────────────")
        for n in recent[:10]:
            print(f"[{n['level'].upper():7s}] {n['title']} — {n['nom'] or 'Lead'}")

    print()
    return nb


if __name__ == "__main__":
    print("Ce module doit être utilisé depuis le pipeline principal.")
    print("Exemple : run_notifier_with_changes(changes)")