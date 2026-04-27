import os
from typing import Any, Dict, List, Optional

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


def fetch_current_leads() -> List[Dict[str, Any]]:
    """
    Charge l'état courant des leads depuis la table leads.
    On ne prend que les champs utiles au suivi des changements.
    """
    sql = """
        SELECT
            id,
            nom,
            site_web,
            note_moyenne,
            nb_avis,
            score,
            priorite,
            cluster_id,
            recommandation
        FROM leads
        ORDER BY id;
    """
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql)
            return [dict(row) for row in cur.fetchall()]


def ensure_snapshot_table():
    """
    Table snapshot qui contient le dernier état connu des leads.
    Elle sert de référence pour comparer avant/après.
    """
    sql = """
    CREATE TABLE IF NOT EXISTS lead_snapshots (
        lead_id INTEGER PRIMARY KEY REFERENCES leads(id) ON DELETE CASCADE,
        nom TEXT,
        site_web TEXT,
        note_moyenne FLOAT,
        nb_avis INTEGER,
        score FLOAT,
        priorite TEXT,
        cluster_id INTEGER,
        recommandation TEXT,
        snapshot_at TIMESTAMP NOT NULL DEFAULT NOW()
    );
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()


def fetch_previous_snapshots() -> Dict[int, Dict[str, Any]]:
    """
    Charge les snapshots précédents sous forme de dict indexé par lead_id.
    """
    sql = """
        SELECT
            lead_id,
            nom,
            site_web,
            note_moyenne,
            nb_avis,
            score,
            priorite,
            cluster_id,
            recommandation,
            snapshot_at
        FROM lead_snapshots;
    """
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql)
            rows = [dict(row) for row in cur.fetchall()]
    return {row["lead_id"]: row for row in rows}


def upsert_snapshots(current_leads: List[Dict[str, Any]]):
    """
    Remplace/insère le snapshot courant des leads.
    À appeler après la détection des changements.
    """
    sql = """
        INSERT INTO lead_snapshots (
            lead_id, nom, site_web, note_moyenne, nb_avis,
            score, priorite, cluster_id, recommandation, snapshot_at
        )
        VALUES (
            %(lead_id)s, %(nom)s, %(site_web)s, %(note_moyenne)s, %(nb_avis)s,
            %(score)s, %(priorite)s, %(cluster_id)s, %(recommandation)s, NOW()
        )
        ON CONFLICT (lead_id)
        DO UPDATE SET
            nom = EXCLUDED.nom,
            site_web = EXCLUDED.site_web,
            note_moyenne = EXCLUDED.note_moyenne,
            nb_avis = EXCLUDED.nb_avis,
            score = EXCLUDED.score,
            priorite = EXCLUDED.priorite,
            cluster_id = EXCLUDED.cluster_id,
            recommandation = EXCLUDED.recommandation,
            snapshot_at = NOW();
    """
    payload = []
    for lead in current_leads:
        payload.append({
            "lead_id": lead["id"],
            "nom": lead.get("nom"),
            "site_web": lead.get("site_web"),
            "note_moyenne": lead.get("note_moyenne"),
            "nb_avis": lead.get("nb_avis"),
            "score": lead.get("score"),
            "priorite": lead.get("priorite"),
            "cluster_id": lead.get("cluster_id"),
            "recommandation": lead.get("recommandation"),
        })

    with get_connection() as conn:
        with conn.cursor() as cur:
            for row in payload:
                cur.execute(sql, row)
        conn.commit()


def save_changes_to_history(changes: List[Dict[str, Any]]):
    """
    Enregistre les changements détectés dans lead_history.
    """
    if not changes:
        return

    sql = """
        INSERT INTO lead_history (
            lead_id, field_name, old_value, new_value,
            change_type, severity, detected_at
        )
        VALUES (
            %(lead_id)s, %(field_name)s, %(old_value)s, %(new_value)s,
            %(change_type)s, %(severity)s, NOW()
        );
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            for change in changes:
                cur.execute(sql, change)
        conn.commit()


# =========================================================
# HELPERS COMPARISON
# =========================================================

def normalize_value(value: Any) -> Optional[Any]:
    """
    Uniformise un peu les valeurs pour comparaison.
    """
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value if value != "" else None
    return value


def are_different(old: Any, new: Any) -> bool:
    old = normalize_value(old)
    new = normalize_value(new)
    return old != new


def to_text(value: Any) -> Optional[str]:
    value = normalize_value(value)
    if value is None:
        return None
    return str(value)


def classify_change(
    field_name: str,
    old_value: Any,
    new_value: Any
) -> Dict[str, str]:
    """
    Détermine change_type et severity selon le champ modifié.
    """
    old_norm = normalize_value(old_value)
    new_norm = normalize_value(new_value)

    # score
    if field_name == "score":
        old_score = float(old_norm) if old_norm is not None else 0.0
        new_score = float(new_norm) if new_norm is not None else 0.0
        diff = new_score - old_score

        # ignorer les micro-variations
        if abs(diff) < 0.5:
            return None

        if diff >= 10:
            return {"change_type": "score_increase", "severity": "high"}
        if diff >= 3:
            return {"change_type": "score_increase", "severity": "medium"}
        if diff <= -10:
            return {"change_type": "score_drop", "severity": "high"}
        if diff <= -3:
            return {"change_type": "score_drop", "severity": "medium"}
        return {"change_type": "score_change", "severity": "low"}

    # priorité
    if field_name == "priorite":
        return {"change_type": "priority_changed", "severity": "high"}

    # site web
    if field_name == "site_web":
        if old_norm is None and new_norm is not None:
            return {"change_type": "website_added", "severity": "high"}
        if old_norm is not None and new_norm is None:
            return {"change_type": "website_removed", "severity": "high"}
        return {"change_type": "website_changed", "severity": "medium"}

    # nb_avis
    if field_name == "nb_avis":
        old_nb = int(old_norm) if old_norm is not None else 0
        new_nb = int(new_norm) if new_norm is not None else 0
        diff = new_nb - old_nb

        if diff >= 20:
            return {"change_type": "reviews_increase", "severity": "medium"}
        if diff > 0:
            return {"change_type": "reviews_increase", "severity": "low"}
        return {"change_type": "reviews_change", "severity": "low"}

    # note moyenne
    if field_name == "note_moyenne":
        old_note = float(old_norm) if old_norm is not None else 0.0
        new_note = float(new_norm) if new_norm is not None else 0.0
        diff = new_note - old_note

        if diff >= 0.3:
            return {"change_type": "rating_improved", "severity": "medium"}
        if diff <= -0.3:
            return {"change_type": "rating_dropped", "severity": "high"}
        return {"change_type": "rating_changed", "severity": "low"}

    # cluster
    if field_name == "cluster_id":
        return {"change_type": "cluster_changed", "severity": "medium"}

    # reco
    if field_name == "recommandation":
        return {"change_type": "recommendation_changed", "severity": "medium"}

    return {"change_type": "field_changed", "severity": "low"}


# =========================================================
# CORE DETECTION
# =========================================================

def detect_changes() -> List[Dict[str, Any]]:
    """
    Compare les leads courants avec les snapshots précédents.
    Retourne la liste des changements détectés.
    """
    ensure_snapshot_table()

    current_leads = fetch_current_leads()
    previous_by_id = fetch_previous_snapshots()

    tracked_fields = [
        "site_web",
        "note_moyenne",
        "nb_avis",
        "score",
        "priorite",
        "cluster_id",
        "recommandation",
    ]

    changes: List[Dict[str, Any]] = []

    for lead in current_leads:
        lead_id = lead["id"]
        previous = previous_by_id.get(lead_id)

        # Nouveau lead : pas d'ancien snapshot
        if previous is None:
            changes.append({
                "lead_id": lead_id,
                "field_name": "lead",
                "old_value": None,
                "new_value": lead.get("nom"),
                "change_type": "new_lead_detected",
                "severity": "high",
            })
            continue

        # Comparaison champ par champ
        for field in tracked_fields:
            old_value = previous.get(field)
            new_value = lead.get(field)

            if are_different(old_value, new_value):
                meta = classify_change(field, old_value, new_value)
                if meta is None:
                    continue

                changes.append({
                    "lead_id": lead_id,
                    "field_name": field,
                    "old_value": to_text(old_value),
                    "new_value": to_text(new_value),
                    "change_type": meta["change_type"],
                    "severity": meta["severity"],
                })

    return changes


def run_change_detection(save_history: bool = True, update_snapshot: bool = True) -> List[Dict[str, Any]]:
    """
    Pipeline complet :
    - détecte les changements
    - les sauvegarde dans lead_history
    - met à jour les snapshots
    """
    print("\n" + "═" * 65)
    print("  🔄  CHANGE DETECTOR — SURVEILLANCE DES LEADS")
    print("═" * 65)

    ensure_snapshot_table()

    current_leads = fetch_current_leads()
    print(f"📥 Leads actuels chargés : {len(current_leads)}")

    changes = detect_changes()
    print(f"🔍 Changements détectés : {len(changes)}")

    if changes:
        print("\n── Aperçu des changements ─────────────────────────────")
        for change in changes[:15]:
            print(
                f"[{change['severity'].upper():6s}] "
                f"Lead #{change['lead_id']} | "
                f"{change['field_name']} | "
                f"{change['old_value']} -> {change['new_value']} | "
                f"{change['change_type']}"
            )

    if save_history:
        save_changes_to_history(changes)
        print("💾 Historique enregistré dans lead_history.")

    if update_snapshot:
        upsert_snapshots(current_leads)
        print("📸 Snapshots mis à jour.")

    print("\n✅ Détection terminée.\n")
    return changes


if __name__ == "__main__":
    run_change_detection()