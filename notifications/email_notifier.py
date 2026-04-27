"""
email_notifier.py — Système de notifications email via Gmail
À placer à la racine du projet

Envoie des emails automatiques quand :
  1. L'agent crée une alerte (NLP négatif, score upgradé, nouveau lead haute priorité)
  2. Un lead passe en priorité Haute

Configuration dans .env :
    GMAIL_USER=ton.email@gmail.com
    GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx   ← mot de passe d'application Google
    NOTIFY_EMAIL=email.destinataire@gmail.com  ← qui reçoit les alertes

⚠️  IMPORTANT — Mot de passe d'application Gmail (pas ton vrai mot de passe) :
    1. Va sur https://myaccount.google.com
    2. Sécurité → Validation en 2 étapes (activer si pas fait)
    3. Sécurité → Mots de passe des applications
    4. Sélectionner "Autre" → nom "Leads Intelligence"
    5. Copier le mot de passe généré (16 caractères) → GMAIL_APP_PASSWORD

Intégration dans agent.py :
    from email_notifier import send_alert_email, send_high_priority_email

    # Dans _create_alert() :
    send_alert_email(alert_type, message, lead_nom)

    # Dans _act_run_scoring() quand priorité = Haute :
    send_high_priority_email(lead)
"""

import os
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

# ── Config Gmail depuis .env ──────────────────────────────────────────────────
GMAIL_USER = os.getenv("GMAIL_USER", "")
GMAIL_APP_PASS = os.getenv("GMAIL_APP_PASSWORD", "")
NOTIFY_EMAIL = os.getenv("NOTIFY_EMAIL", GMAIL_USER)
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465

# ── Templates HTML ────────────────────────────────────────────────────────────
HTML_BASE = """
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
  body {{
    font-family: 'Segoe UI', Arial, sans-serif;
    background: #f4f4f8;
    margin: 0;
    padding: 20px;
    color: #1a1a2e;
  }}
  .container {{
    max-width: 600px;
    margin: 0 auto;
    background: white;
    border-radius: 12px;
    overflow: hidden;
    box-shadow: 0 4px 20px rgba(0,0,0,0.1);
  }}
  .header {{
    background: linear-gradient(135deg, #7C5CFF, #5a3fd4);
    padding: 24px 28px;
    color: white;
  }}
  .header h1 {{
    margin: 0;
    font-size: 20px;
    font-weight: 700;
  }}
  .header p {{
    margin: 6px 0 0 0;
    opacity: 0.8;
    font-size: 13px;
  }}
  .body {{
    padding: 24px 28px;
  }}
  .alert-box {{
    background: {alert_bg};
    border-left: 4px solid {alert_color};
    border-radius: 8px;
    padding: 14px 16px;
    margin: 16px 0;
  }}
  .alert-box h2 {{
    margin: 0 0 6px 0;
    font-size: 15px;
    color: {alert_color};
  }}
  .alert-box p {{
    margin: 0;
    font-size: 13px;
    color: #4a4a6a;
    line-height: 1.5;
  }}
  .lead-card {{
    background: #f8f8ff;
    border: 1px solid #e0e0f0;
    border-radius: 8px;
    padding: 16px;
    margin: 16px 0;
  }}
  .lead-card h3 {{
    margin: 0 0 8px 0;
    font-size: 16px;
    color: #1a1a2e;
  }}
  .lead-card .meta {{
    font-size: 12px;
    color: #6a6a8a;
    margin: 4px 0;
  }}
  .score-badge {{
    display: inline-block;
    background: {score_bg};
    color: {score_color};
    border-radius: 20px;
    padding: 4px 14px;
    font-weight: 700;
    font-size: 14px;
    margin: 8px 0;
  }}
  .info-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin: 12px 0;
  }}
  .info-item {{
    background: white;
    border: 1px solid #e0e0f0;
    border-radius: 6px;
    padding: 8px 12px;
  }}
  .info-item .label {{
    font-size: 11px;
    color: #8888aa;
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }}
  .info-item .value {{
    font-size: 13px;
    font-weight: 600;
    color: #1a1a2e;
    margin-top: 2px;
  }}
  .cta-button {{
    display: inline-block;
    background: #7C5CFF;
    color: white;
    text-decoration: none;
    border-radius: 8px;
    padding: 12px 24px;
    font-weight: 700;
    font-size: 14px;
    margin: 16px 0;
  }}
  .footer {{
    background: #f4f4f8;
    padding: 16px 28px;
    text-align: center;
    font-size: 11px;
    color: #8888aa;
    border-top: 1px solid #e0e0f0;
  }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>🎯 Leads Intelligence</h1>
    <p>Notification automatique — {timestamp}</p>
  </div>
  <div class="body">
    {content}
  </div>
  <div class="footer">
    Leads Intelligence Platform — Agent Autonome<br>
    Ce message a été généré automatiquement. Ne pas répondre à cet email.
  </div>
</div>
</body>
</html>
"""


# ═══════════════════════════════════════════════════════════════════════════
# FONCTION D'ENVOI SMTP
# ═══════════════════════════════════════════════════════════════════════════

def send_email(subject: str, html_body: str,
               to_email: str = None) -> bool:
    """
    Envoie un email via Gmail SMTP SSL.

    Returns:
        True si envoi réussi, False sinon
    """
    if not GMAIL_USER or not GMAIL_APP_PASS:
        print("⚠️  Email non configuré — GMAIL_USER ou GMAIL_APP_PASSWORD manquant dans .env")
        return False

    to = to_email or NOTIFY_EMAIL
    if not to:
        print("⚠️  Destinataire email non configuré — NOTIFY_EMAIL manquant dans .env")
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"Leads Intelligence <{GMAIL_USER}>"
        msg["To"] = to

        # Version texte fallback
        text_body = html_body.replace("<br>", "\n").replace("</p>", "\n")
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context) as server:
            server.login(GMAIL_USER, GMAIL_APP_PASS)
            server.sendmail(GMAIL_USER, to, msg.as_string())

        print(f"  ✅ Email envoyé à {to} : {subject}")
        return True

    except smtplib.SMTPAuthenticationError:
        print("  ❌ Erreur auth Gmail — vérifie GMAIL_APP_PASSWORD dans .env")
        print("     → https://myaccount.google.com → Sécurité → Mots de passe d'app")
        return False
    except Exception as e:
        print(f"  ❌ Erreur envoi email : {e}")
        return False


# ═══════════════════════════════════════════════════════════════════════════
# TEMPLATES D'EMAILS
# ═══════════════════════════════════════════════════════════════════════════

def send_alert_email(alert_type: str, message: str,
                     lead_nom: str = "") -> bool:
    """
    Envoie une notification pour une alerte de l'agent.
    Types : 'new_high_priority', 'score_upgraded', 'negative_nlp'
    """
    config = {
        "new_high_priority": {
            "subject": f"🔥 Nouveau lead prioritaire — {lead_nom}",
            "emoji": "🔥",
            "title": "Nouveau lead en priorité Haute",
            "color": "#EF4444",
            "bg": "#fef2f2",
            "score_color": "#EF4444",
            "score_bg": "#fef2f2",
        },
        "score_upgraded": {
            "subject": f"📈 Score amélioré — {lead_nom}",
            "emoji": "📈",
            "title": "Score d'un lead mis à jour",
            "color": "#F59E0B",
            "bg": "#fffbeb",
            "score_color": "#F59E0B",
            "score_bg": "#fffbeb",
        },
        "negative_nlp": {
            "subject": f"🚨 Alerte réputation — {lead_nom}",
            "emoji": "🚨",
            "title": "Réputation dégradée détectée",
            "color": "#EF4444",
            "bg": "#fef2f2",
            "score_color": "#EF4444",
            "score_bg": "#fef2f2",
        },
    }

    cfg = config.get(alert_type, {
        "subject": f"📌 Alerte agent — {lead_nom}",
        "emoji": "📌",
        "title": "Notification de l'agent",
        "color": "#7C5CFF",
        "bg": "#f5f3ff",
        "score_color": "#7C5CFF",
        "score_bg": "#f5f3ff",
    })

    content = f"""
    <div class="alert-box"
         style="background:{cfg['bg']};border-color:{cfg['color']};">
        <h2>{cfg['emoji']} {cfg['title']}</h2>
        <p>{message}</p>
    </div>
    <p style="color:#4a4a6a; font-size:13px; line-height:1.6;">
        L'agent autonome Leads Intelligence a détecté cette situation
        et vous en informe automatiquement.
        Connectez-vous au dashboard pour prendre les actions nécessaires.
    </p>
    <p style="margin-top:8px; font-size:12px; color:#8888aa;">
        ⏰ Détecté le : {datetime.now().strftime('%d/%m/%Y à %H:%M:%S')}
    </p>
    """

    html = HTML_BASE.format(
        timestamp=datetime.now().strftime("%d/%m/%Y %H:%M"),
        content=content,
        alert_bg=cfg["bg"],
        alert_color=cfg["color"],
        score_bg=cfg["score_bg"],
        score_color=cfg["score_color"],
    )

    return send_email(cfg["subject"], html)


def send_high_priority_email(lead: dict) -> bool:
    """
    Envoie une notification quand un lead passe en priorité Haute.
    """
    nom = lead.get("nom", "N/A")
    score = float(lead.get("score", 0) or 0)
    secteur = str(lead.get("secteur_detected") or lead.get("secteur") or "N/A")
    ville = str(lead.get("ville", "N/A") or "N/A")
    reco = str(lead.get("recommandation", "") or "")[:200]
    offre = str(lead.get("type_offre", "N/A") or "N/A")
    site = str(lead.get("site_type", "none") or "none")
    nb_avis = int(lead.get("nb_avis", 0) or 0)
    note = float(lead.get("note_moyenne", 0) or 0)

    site_labels = {
        "none": "❌ Aucun site web",
        "social": "📱 Réseaux sociaux",
        "basic": "⚠️ Site basique",
        "real": "✅ Site web",
    }

    content = f"""
    <div class="alert-box"
         style="background:#fef2f2; border-color:#EF4444;">
        <h2>🔥 Lead de haute priorité identifié</h2>
        <p>Un lead vient d'atteindre le niveau de priorité <b>Haute</b>
           et nécessite une action commerciale immédiate.</p>
    </div>

    <div class="lead-card">
        <h3>{nom}</h3>
        <div class="meta">🏷️ {secteur.replace('_', ' ').title()} &nbsp;|&nbsp; 📍 {ville}</div>
        <div class="score-badge"
             style="background:#fef2f2;color:#EF4444;">
            Score : {score:.0f}/100
        </div>

        <div class="info-grid">
            <div class="info-item">
                <div class="label">Note Google</div>
                <div class="value">⭐ {note:.1f}/5</div>
            </div>
            <div class="info-item">
                <div class="label">Nombre d'avis</div>
                <div class="value">💬 {nb_avis}</div>
            </div>
            <div class="info-item">
                <div class="label">Présence web</div>
                <div class="value">{site_labels.get(site, site)}</div>
            </div>
            <div class="info-item">
                <div class="label">Offre suggérée</div>
                <div class="value">📦 {offre}</div>
            </div>
        </div>

        {f'<p style="font-size:13px;color:#4a4a6a;margin-top:12px;"><b>💡 Recommandation :</b> {reco}</p>' if reco else ''}
    </div>

    <p style="color:#4a4a6a; font-size:13px;">
        ⏰ Scoré le : {datetime.now().strftime('%d/%m/%Y à %H:%M:%S')}
    </p>
    """

    html = HTML_BASE.format(
        timestamp=datetime.now().strftime("%d/%m/%Y %H:%M"),
        content=content,
        alert_bg="#fef2f2",
        alert_color="#EF4444",
        score_bg="#fef2f2",
        score_color="#EF4444",
    )

    return send_email(
        subject=f"🔥 Lead Haute priorité — {nom} (score {score:.0f}/100)",
        html_body=html,
    )


def send_daily_summary(stats: dict) -> bool:
    """
    Envoie un résumé quotidien de l'activité de l'agent.
    À appeler dans le cycle nocturne de agent_runner.py
    """
    total = stats.get("total_leads", 0)
    haute = stats.get("haute", 0)
    score_moy = stats.get("score_moyen", 0)
    nb_messages = stats.get("nb_messages", 0)
    nb_alertes = stats.get("nb_alertes", 0)
    cycles = stats.get("cycles_today", 0)

    content = f"""
    <div class="alert-box"
         style="background:#f5f3ff; border-color:#7C5CFF;">
        <h2>📊 Résumé quotidien — Agent Leads Intelligence</h2>
        <p>Voici l'activité de la journée générée automatiquement.</p>
    </div>

    <div class="info-grid">
        <div class="info-item">
            <div class="label">Total leads</div>
            <div class="value">📋 {total}</div>
        </div>
        <div class="info-item">
            <div class="label">Priorité Haute</div>
            <div class="value">🔥 {haute}</div>
        </div>
        <div class="info-item">
            <div class="label">Score moyen</div>
            <div class="value">⭐ {score_moy:.1f}/100</div>
        </div>
        <div class="info-item">
            <div class="label">Messages LLM</div>
            <div class="value">✉️ {nb_messages}</div>
        </div>
        <div class="info-item">
            <div class="label">Alertes créées</div>
            <div class="value">🚨 {nb_alertes}</div>
        </div>
        <div class="info-item">
            <div class="label">Cycles agent</div>
            <div class="value">🤖 {cycles}</div>
        </div>
    </div>

    <p style="color:#4a4a6a; font-size:13px; margin-top:16px;">
        L'agent a fonctionné automatiquement toute la journée.<br>
        Connectez-vous au dashboard pour consulter les détails.
    </p>
    """

    html = HTML_BASE.format(
        timestamp=datetime.now().strftime("%d/%m/%Y %H:%M"),
        content=content,
        alert_bg="#f5f3ff",
        alert_color="#7C5CFF",
        score_bg="#f5f3ff",
        score_color="#7C5CFF",
    )

    return send_email(
        subject=f"📊 Résumé quotidien Leads Intelligence — {datetime.now().strftime('%d/%m/%Y')}",
        html_body=html,
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST
# ═══════════════════════════════════════════════════════════════════════════

def test_email_config() -> bool:
    """
    Teste la configuration email.
    À appeler depuis le terminal : python email_notifier.py
    """
    print("\n" + "═" * 55)
    print("  📧  TEST CONFIGURATION EMAIL GMAIL")
    print("═" * 55)
    print(f"  GMAIL_USER     : {GMAIL_USER or '❌ Non configuré'}")
    print(f"  GMAIL_APP_PASS : {'✅ Configuré' if GMAIL_APP_PASS else '❌ Non configuré'}")
    print(f"  NOTIFY_EMAIL   : {NOTIFY_EMAIL or '❌ Non configuré'}")
    print()

    if not GMAIL_USER or not GMAIL_APP_PASS:
        print("❌ Configuration incomplète. Ajoute dans .env :")
        print("   GMAIL_USER=ton.email@gmail.com")
        print("   GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx")
        print("   NOTIFY_EMAIL=destinataire@gmail.com")
        print()
        print("📖 Comment créer un mot de passe d'application Gmail :")
        print("   1. https://myaccount.google.com")
        print("   2. Sécurité → Validation en 2 étapes (activer)")
        print("   3. Sécurité → Mots de passe des applications")
        print("   4. Sélectionner 'Autre' → 'Leads Intelligence'")
        print("   5. Copier le code 16 caractères → GMAIL_APP_PASSWORD")
        return False

    print("📤 Envoi d'un email de test...")
    result = send_email(
        subject="✅ Test Leads Intelligence — Configuration OK",
        html_body=HTML_BASE.format(
            timestamp=datetime.now().strftime("%d/%m/%Y %H:%M"),
            content="""
            <div class="alert-box"
                 style="background:#f0fdf4;border-color:#22C55E;">
                <h2>✅ Configuration email réussie !</h2>
                <p>Le système de notifications Leads Intelligence est
                   correctement configuré et fonctionnel.</p>
            </div>
            <p style="color:#4a4a6a;font-size:13px;">
                L'agent autonome pourra désormais vous envoyer des
                notifications automatiques pour :<br>
                • 🔥 Nouveaux leads en priorité Haute<br>
                • 📈 Leads dont le score s'améliore<br>
                • 🚨 Alertes NLP (réputation dégradée)<br>
                • 📊 Résumés quotidiens d'activité
            </p>
            """,
            alert_bg="#f0fdf4",
            alert_color="#22C55E",
            score_bg="#f0fdf4",
            score_color="#22C55E",
        ),
    )

    if result:
        print(f"\n✅ Email de test envoyé à {NOTIFY_EMAIL}")
        print("   Vérifie ta boîte mail !")
    else:
        print("\n❌ Échec de l'envoi. Vérifie ta configuration.")

    print("═" * 55 + "\n")
    return result


if __name__ == "__main__":
    test_email_config()