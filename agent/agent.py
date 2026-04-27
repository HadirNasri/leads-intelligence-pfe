"""
agent.py — Agent autonome de prospection commerciale
Le cerveau du système agentique.

Cycle : Percevoir → Raisonner → Agir → Mémoriser

L'agent détecte automatiquement :
  - Nouveaux leads sans score
  - Nouveaux avis sans analyse NLP
  - Leads dont le score a changé significativement
  - Leads prioritaires sans message généré

Et agit en conséquence sans intervention humaine.

Usage :
    from agent.agent import LeadAgent
    agent = LeadAgent()
    agent.run_cycle()   # Un seul cycle
"""

import os
import sys
import json
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from datetime import datetime
from pathlib import Path
from email_notifier import send_alert_email, send_high_priority_email

load_dotenv()

# Ajouter la racine du projet au path
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}


# ═══════════════════════════════════════════════════════════════════════════
# MÉMOIRE DE L'AGENT — Table en base
# ═══════════════════════════════════════════════════════════════════════════

INIT_SQL = """
CREATE TABLE IF NOT EXISTS agent_actions_log (
    id          SERIAL PRIMARY KEY,
    cycle_id    TEXT,
    action      TEXT,       -- 'score', 'nlp', 'message', 'alert', 'scrape'
    lead_id     INTEGER,
    reason      TEXT,       -- Pourquoi l'agent a pris cette décision
    result      TEXT,       -- 'success', 'error', 'skipped'
    detail      TEXT,       -- Détail de ce qui s'est passé
    executed_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_alerts (
    id          SERIAL PRIMARY KEY,
    lead_id     INTEGER,
    alert_type  TEXT,       -- 'new_high_priority', 'score_upgraded', 'negative_nlp'
    message     TEXT,
    seen        BOOLEAN DEFAULT FALSE,
    created_at  TIMESTAMP DEFAULT NOW()
);
"""


def get_conn():
    return psycopg2.connect(**DB_CONFIG)


def query(sql, params=None):
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params or ())
            return [dict(r) for r in cur.fetchall()]


def execute(sql, params=None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
        conn.commit()


# ═══════════════════════════════════════════════════════════════════════════
# AGENT PRINCIPAL
# ═══════════════════════════════════════════════════════════════════════════

class LeadAgent:
    """
    Agent autonome de prospection commerciale.

    Cycle complet :
      1. perceive()  → Collecte les signaux depuis la DB
      2. reason()    → Décide quelles actions lancer
      3. act()       → Exécute les actions
      4. memorize()  → Sauvegarde ce qu'il a fait + alertes
    """

    def __init__(self, verbose: bool = True):
        self.verbose        = verbose
        self.cycle_id       = datetime.now().strftime("CYCLE_%Y%m%d_%H%M%S")
        self.actions_taken  = []
        self.alerts_created = []
        self._init_tables()

    def _init_tables(self):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(INIT_SQL)
            conn.commit()

    def log(self, msg: str):
        if self.verbose:
            ts = datetime.now().strftime("%H:%M:%S")
            print(f"  [{ts}] {msg}")

    # ───────────────────────────────────────────────────────────────────────
    # 1. PERCEVOIR — Détecter les signaux
    # ───────────────────────────────────────────────────────────────────────

    def perceive(self) -> dict:
        """
        Collecte tous les signaux depuis la base de données.
        Retourne un dict de signaux détectés.
        """
        self.log("👁️  Perception de l'environnement…")
        signals = {}

        # Leads sans score
        signals["leads_sans_score"] = query("""
            SELECT id, nom, secteur, ville
            FROM leads
            WHERE score IS NULL
            ORDER BY id DESC
            LIMIT 50;
        """)

        # Avis sans analyse NLP
        signals["avis_sans_nlp"] = query("""
            SELECT DISTINCT a.lead_id, l.nom
            FROM avis a
            JOIN leads l ON l.id = a.lead_id
            WHERE a.texte IS NOT NULL
              AND a.texte != ''
              AND a.sentiment IS NULL
            LIMIT 30;
        """)

        # Leads avec nouveaux avis → besoin de rescorer
        signals["leads_a_rescorer"] = query("""
            SELECT DISTINCT l.id, l.nom, l.score as score_actuel
            FROM leads l
            JOIN avis a ON a.lead_id = l.id
            WHERE a.sentiment IS NOT NULL
              AND l.score IS NOT NULL
              AND (
                l.date_scoring IS NULL
                OR a.date_collecte > l.date_scoring
              )
            LIMIT 20;
        """)

        # Leads priorité Haute sans message LLM généré
        signals["leads_sans_message"] = query("""
            SELECT l.id, l.nom, l.score, l.priorite
            FROM leads l
            WHERE l.priorite = 'Haute'
              AND l.score IS NOT NULL
              AND NOT EXISTS (
                SELECT 1 FROM lead_generated_messages m
                WHERE m.lead_id = l.id
                  AND m.message NOT LIKE '%%Erreur%%'
              )
            ORDER BY l.score DESC
            LIMIT 10;
        """)

        # Leads avec >30% avis négatifs sans alerte créée
        signals["leads_nlp_negatif"] = query("""
            SELECT l.id, l.nom, l.pct_avis_negatif, l.score
            FROM leads l
            WHERE l.pct_avis_negatif > 30
              AND NOT EXISTS (
                SELECT 1 FROM agent_alerts a
                WHERE a.lead_id = l.id
                  AND a.alert_type = 'negative_nlp'
              )
            LIMIT 20;
        """)

        # Résumé des signaux
        self.log(f"   📋 Leads sans score        : {len(signals['leads_sans_score'])}")
        self.log(f"   💬 Avis sans NLP           : {len(signals['avis_sans_nlp'])}")
        self.log(f"   🔄 Leads à rescorer        : {len(signals['leads_a_rescorer'])}")
        self.log(f"   ✉️  Leads sans message LLM  : {len(signals['leads_sans_message'])}")
        self.log(f"   🚨 Alertes NLP à créer     : {len(signals['leads_nlp_negatif'])}")

        return signals

    # ───────────────────────────────────────────────────────────────────────
    # 2. RAISONNER — Décider quoi faire
    # ───────────────────────────────────────────────────────────────────────

    def reason(self, signals: dict) -> list:
        """
        Analyse les signaux et décide d'un plan d'action priorisé.
        Retourne une liste d'actions ordonnées par priorité.
        """
        self.log("\n🧠 Raisonnement — Décision du plan d'action…")
        plan = []

        # Règle 1 : NLP d'abord (nécessaire pour le scoring)
        if signals["avis_sans_nlp"]:
            plan.append({
                "action":   "run_nlp",
                "priority": 1,
                "reason":   f"{len(signals['avis_sans_nlp'])} leads ont des avis non analysés → NLP requis avant scoring",
                "data":     signals["avis_sans_nlp"],
            })

        # Règle 2 : Scorer les leads sans score
        if signals["leads_sans_score"]:
            plan.append({
                "action":   "run_scoring",
                "priority": 2,
                "reason":   f"{len(signals['leads_sans_score'])} leads sans score → scoring requis",
                "data":     signals["leads_sans_score"],
            })

        # Règle 3 : Rescorer les leads avec nouveaux avis
        if signals["leads_a_rescorer"]:
            plan.append({
                "action":   "rescore_updated",
                "priority": 3,
                "reason":   f"{len(signals['leads_a_rescorer'])} leads ont de nouveaux avis → mise à jour du score",
                "data":     signals["leads_a_rescorer"],
            })

        # Règle 4 : Générer messages pour leads prioritaires
        if signals["leads_sans_message"]:
            plan.append({
                "action":   "generate_messages",
                "priority": 4,
                "reason":   f"{len(signals['leads_sans_message'])} leads Haute priorité sans message → génération LLM",
                "data":     signals["leads_sans_message"],
            })

        # Règle 5 : Créer alertes pour leads NLP négatif
        if signals["leads_nlp_negatif"]:
            plan.append({
                "action":   "create_alerts",
                "priority": 5,
                "reason":   f"{len(signals['leads_nlp_negatif'])} leads avec >30% avis négatifs → alertes commerciales",
                "data":     signals["leads_nlp_negatif"],
            })

        # Règle 6 : Rien à faire
        if not plan:
            self.log("   ✅ Aucune action nécessaire — pipeline à jour.")
        else:
            self.log(f"   📌 {len(plan)} action(s) planifiée(s) :")
            for step in sorted(plan, key=lambda x: x["priority"]):
                self.log(f"      [{step['priority']}] {step['action']:20s} → {step['reason'][:60]}")

        return sorted(plan, key=lambda x: x["priority"])

    # ───────────────────────────────────────────────────────────────────────
    # 3. AGIR — Exécuter les actions
    # ───────────────────────────────────────────────────────────────────────

    def act(self, plan: list):
        """Exécute chaque action du plan dans l'ordre de priorité."""
        self.log(f"\n⚡ Exécution du plan ({len(plan)} action(s))…\n")

        for step in plan:
            action = step["action"]
            self.log(f"  🔧 Action : {action}")
            self.log(f"     Raison : {step['reason']}")

            try:
                if action == "run_nlp":
                    self._act_run_nlp(step["data"])

                elif action == "run_scoring":
                    self._act_run_scoring(step["data"])

                elif action == "rescore_updated":
                    self._act_rescore_updated(step["data"])

                elif action == "generate_messages":
                    self._act_generate_messages(step["data"])

                elif action == "create_alerts":
                    self._act_create_alerts(step["data"])

                self.actions_taken.append({
                    "action": action,
                    "result": "success",
                    "detail": step["reason"],
                    "leads":  len(step["data"]),
                })
                self.log(f"     ✅ Terminé\n")

            except Exception as e:
                self.log(f"     ❌ Erreur : {e}\n")
                self.actions_taken.append({
                    "action": action,
                    "result": "error",
                    "detail": str(e),
                    "leads":  0,
                })

    def _act_run_nlp(self, leads_data: list):
        """Lance l'analyse NLP sur les nouveaux avis."""
        self.log(f"     → Analyse NLP sur {len(leads_data)} leads…")
        try:
            from nlp.sentiment_analyzer import run_sentiment_pipeline
            run_sentiment_pipeline()
            self.log(f"     → NLP terminé ✅")
        except ImportError:
            self.log(f"     → ⚠️  Module NLP non trouvé — vérifier le path")
            raise

    def _act_run_scoring(self, leads_data: list):
        """Score les leads sans score."""
        self.log(f"     → Scoring de {len(leads_data)} leads…")
        try:
            from scoring.scoring_engine import compute_score

            with get_conn() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute("""
                        SELECT * FROM leads WHERE score IS NULL LIMIT 50;
                    """)
                    leads = [dict(r) for r in cur.fetchall()]

            nb_scored = 0
            for lead in leads:
                try:
                    result = compute_score(lead)
                    execute("""
                        UPDATE leads SET
                            score        = %s,
                            priorite     = %s,
                            recommandation = %s,
                            site_type    = %s,
                            secteur_detected = %s,
                            score_besoin_digital = %s,
                            score_capacite_payer = %s,
                            score_reputation     = %s,
                            score_joignabilite   = %s,
                            score_secteur        = %s,
                            score_ville          = %s,
                            date_scoring         = NOW()
                        WHERE id = %s;
                    """, (
                        result["score"], result["priorite"],
                        result["recommandation"], result["site_type"],
                        result["secteur_detected"],
                        result["score_besoin_digital"],
                        result["score_capacite_payer"],
                        result["score_reputation"],
                        result["score_joignabilite"],
                        result["score_secteur"],
                        result["score_ville"],
                        lead["id"],
                    ))
                    nb_scored += 1

                    # Alerte si nouveau lead en priorité Haute
                    if result["priorite"] == "Haute":
                        self._create_alert(
                            lead_id    = lead["id"],
                            alert_type = "new_high_priority",
                            message    = (
                                f"🔥 Nouveau lead priorité Haute : {lead.get('nom')} "
                                f"(score={result['score']:.0f}/100)"
                            )
                        )
                        # ✅ Email immédiat pour lead haute priorité
                        send_high_priority_email({**lead, **result})

                except Exception as e:
                    self.log(f"     ⚠️  Erreur scoring lead {lead['id']} : {e}")

            self.log(f"     → {nb_scored} leads scorés ✅")

        except ImportError:
            self.log("     → ⚠️  Module scoring non trouvé")
            raise

    def _act_rescore_updated(self, leads_data: list):
        """Rescores les leads dont les données NLP ont changé."""
        self.log(f"     → Rescoring de {len(leads_data)} leads mis à jour…")
        try:
            from scoring.scoring_engine import compute_score

            nb_updated = 0
            nb_upgraded = 0

            for lead_info in leads_data:
                lead_id = lead_info["lead_id"]
                with get_conn() as conn:
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        cur.execute("SELECT * FROM leads WHERE id = %s;", (lead_id,))
                        lead = dict(cur.fetchone())

                ancien_score    = lead.get("score", 0) or 0
                ancienne_prio   = lead.get("priorite", "Faible")
                result          = compute_score(lead)
                nouveau_score   = result["score"]
                nouvelle_prio   = result["priorite"]

                execute("""
                    UPDATE leads SET
                        score        = %s,
                        priorite     = %s,
                        recommandation = %s,
                        date_scoring = NOW()
                    WHERE id = %s;
                """, (nouveau_score, nouvelle_prio,
                      result["recommandation"], lead_id))

                nb_updated += 1

                # Alerte si le lead monte en priorité
                delta = nouveau_score - ancien_score
                if (ancienne_prio != "Haute" and nouvelle_prio == "Haute") or delta >= 10:
                    nb_upgraded += 1
                    self._create_alert(
                        lead_id    = lead_id,
                        alert_type = "score_upgraded",
                        message    = (
                            f"📈 Lead amélioré : {lead.get('nom')} "
                            f"({ancien_score:.0f} → {nouveau_score:.0f}) "
                            f"Priorité : {ancienne_prio} → {nouvelle_prio}"
                        )
                    )

            self.log(f"     → {nb_updated} leads rescorés, {nb_upgraded} upgrades ✅")

        except ImportError:
            raise

    def _act_generate_messages(self, leads_data: list):
        """Génère les messages LLM pour les leads prioritaires."""
        self.log(f"     → Génération LLM pour {len(leads_data)} leads…")
        try:
            from generation.generative_outreach_llm import (
                generate_messages_for_lead, init_messages_table
            )
            from groq import Groq

            api_key = os.getenv("GROQ_API_KEY")
            if not api_key:
                self.log("     ⚠️  GROQ_API_KEY manquante — génération ignorée")
                return

            client = Groq(api_key=api_key)
            init_messages_table()

            nb_generated = 0
            for lead_info in leads_data:
                with get_conn() as conn:
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        cur.execute("""
                            SELECT l.*, l.secteur_detected, l.type_offre,
                                   l.recommandation, l.raison_reco, l.urgence_reco
                            FROM leads l WHERE l.id = %s;
                        """, (lead_info["id"],))
                        row = cur.fetchone()
                        if not row:
                            continue
                        lead = dict(row)

                generate_messages_for_lead(lead, client)
                nb_generated += 1
                self.log(f"     → ✉️  Messages générés pour : {lead.get('nom', '')[:35]}")

                import time
                time.sleep(1.5)

            self.log(f"     → {nb_generated} leads avec messages LLM ✅")

        except ImportError as e:
            self.log(f"     ⚠️  Module génération non trouvé : {e}")
            raise

    def _act_create_alerts(self, leads_data: list):
        """Crée des alertes commerciales pour les leads NLP négatifs."""
        self.log(f"     → Création de {len(leads_data)} alertes NLP…")
        for lead in leads_data:
            self._create_alert(
                lead_id    = lead["id"],
                alert_type = "negative_nlp",
                message    = (
                    f"🚨 {lead.get('nom', 'Lead')} : "
                    f"{lead.get('pct_avis_negatif', 0):.0f}% avis négatifs — "
                    f"réputation dégradée, proposer gestion e-réputation"
                )
            )
        self.log(f"     → {len(leads_data)} alertes créées ✅")

    def _create_alert(self, lead_id: int, alert_type: str, message: str):
        """Insère une alerte dans la table agent_alerts."""
        self.alerts_created.append({
            "lead_id":    lead_id,
            "alert_type": alert_type,
            "message":    message,
        })

        execute("""
            INSERT INTO agent_alerts (lead_id, alert_type, message)
            VALUES (%s, %s, %s);
        """, (lead_id, alert_type, message))
        send_alert_email(alert_type, message, lead_id)

        # ✅ Envoyer email automatiquement
        send_alert_email(alert_type, message, str(lead_id))
    # ───────────────────────────────────────────────────────────────────────
    # 4. MÉMORISER — Logger ce qui s'est passé
    # ───────────────────────────────────────────────────────────────────────

    def memorize(self):
        """Sauvegarde le rapport du cycle dans la base."""
        self.log("\n💾 Mémorisation du cycle…")

        for action_log in self.actions_taken:
            execute("""
                INSERT INTO agent_actions_log
                    (cycle_id, action, reason, result, detail)
                VALUES (%s, %s, %s, %s, %s);
            """, (
                self.cycle_id,
                action_log["action"],
                action_log.get("detail", ""),
                action_log["result"],
                f"{action_log.get('leads', 0)} leads traités",
            ))

        self.log(f"   ✅ Cycle {self.cycle_id} sauvegardé")

    # ───────────────────────────────────────────────────────────────────────
    # CYCLE COMPLET
    # ───────────────────────────────────────────────────────────────────────

    def run_cycle(self):
        """
        Exécute un cycle complet : Percevoir → Raisonner → Agir → Mémoriser
        """
        print("\n" + "═" * 65)
        print(f"  🤖  AGENT LEADS — CYCLE AUTONOME")
        print(f"  Cycle ID : {self.cycle_id}")
        print(f"  Heure    : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("═" * 65)

        # 1. Percevoir
        signals = self.perceive()

        # 2. Raisonner
        plan = self.reason(signals)

        # 3. Agir
        if plan:
            self.act(plan)
        else:
            self.log("\n✅ Pipeline à jour — aucune action nécessaire.")

        # 4. Mémoriser
        self.memorize()

        # Rapport final
        self._print_report()

    def _print_report(self):
        """Affiche le rapport de fin de cycle."""
        print("\n" + "═" * 65)
        print("  📊  RAPPORT DU CYCLE")
        print("═" * 65)
        print(f"  Actions exécutées : {len(self.actions_taken)}")

        success = sum(1 for a in self.actions_taken if a["result"] == "success")
        errors  = sum(1 for a in self.actions_taken if a["result"] == "error")
        print(f"  ✅ Succès          : {success}")
        print(f"  ❌ Erreurs         : {errors}")
        print(f"  🔔 Alertes créées  : {len(self.alerts_created)}")

        if self.alerts_created:
            print(f"\n  ── Alertes commerciales ─────────────────────────────")
            for alert in self.alerts_created:
                print(f"  {alert['message']}")

        print(f"\n  Prochain cycle : voir agent_runner.py")
        print("═" * 65 + "\n")


# ── Test standalone ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    agent = LeadAgent(verbose=True)
    agent.run_cycle()