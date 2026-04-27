"""
generative_outreach_llm.py — Génération de messages commerciaux via LLM (Groq)
Remplace l'ancien generative_outreach.py basé sur des templates f-strings.

Modèle utilisé : mixtral-8x7b-32768 (Groq — gratuit)
Langues        : Français ou Arabe selon le lead
Canaux         : Email, LinkedIn, Script d'appel

Installation :
    pip install groq

Configuration :
    Ajouter dans .env :
    GROQ_API_KEY=gsk_...  ← obtenir sur console.groq.com

Usage :
    python generative_outreach_llm.py
    python generative_outreach_llm.py --limit 10
    python generative_outreach_llm.py --lead_id 42
"""

import os
import time
import argparse
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

# ── Config DB ────────────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# ── Config Groq ───────────────────────────────────────────────────────────────
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
MODEL        = "llama-3.3-70b-versatile"   # Gratuit, rapide, multilingue
MAX_TOKENS   = 600
TEMPERATURE  = 0.75                    # Créativité modérée

# ── Délai entre appels API (éviter le rate limit Groq gratuit) ───────────────
DELAY_BETWEEN_CALLS = 1.5   # secondes


# ═══════════════════════════════════════════════════════════════════════════
# DÉTECTION DE LA LANGUE DU LEAD
# ═══════════════════════════════════════════════════════════════════════════

# Mots arabes fréquents dans les noms d'établissements tunisiens
ARABIC_INDICATORS = [
    "مطعم", "فندق", "مركز", "عيادة", "صالون", "شركة", "مؤسسة",
    "طبيب", "محامي", "كراء", "تونس", "سوسة", "صفاقس",
]

# Noms très arabophones (préfixes / mots courants)
ARABIC_NAME_PATTERNS = [
    "dar ", "riad", "maison", "chez ", "الـ", "بيت", "نجوم",
]

def detect_language(lead: dict) -> str:
    """
    Détecte si le message doit être en français ou en arabe.
    Règle : si le nom ou l'adresse contient des caractères arabes → arabe
            sinon → français (langue par défaut en Tunisie professionnelle)
    """
    text = " ".join([
        str(lead.get("nom", "") or ""),
        str(lead.get("adresse", "") or ""),
        str(lead.get("secteur", "") or ""),
    ])

    # Détecter les caractères arabes Unicode
    arabic_chars = sum(1 for c in text if '\u0600' <= c <= '\u06FF')
    if arabic_chars > 3:
        return "arabe"

    # Détecter les indicateurs arabes en translittération
    text_lower = text.lower()
    for indicator in ARABIC_INDICATORS + ARABIC_NAME_PATTERNS:
        if indicator in text_lower:
            return "arabe"

    return "francais"


# ═══════════════════════════════════════════════════════════════════════════
# CONSTRUCTION DES PROMPTS
# ═══════════════════════════════════════════════════════════════════════════

def build_context(lead: dict) -> str:
    """Construit le contexte structuré du lead pour le prompt."""

    site_labels = {
        "none":   "Aucun site web",
        "social": "Présence sur réseaux sociaux uniquement",
        "basic":  "Site web basique (Wix / Weebly)",
        "real":   "Site web professionnel existant",
    }
    site_desc = site_labels.get(lead.get("site_type", "none"), "Non renseigné")

    nlp_info = ""
    pct_pos = lead.get("pct_avis_positif")
    pct_neg = lead.get("pct_avis_negatif")
    if pct_pos is not None:
        nlp_info = f"Sentiment des avis clients : {pct_pos:.0f}% positifs, {pct_neg:.0f}% négatifs"

    return f"""
Informations sur le prospect :
- Nom de l'établissement : {lead.get('nom', 'N/A')}
- Secteur d'activité     : {lead.get('secteur_detected') or lead.get('secteur', 'N/A')}
- Ville                  : {lead.get('ville', 'N/A')}
- Score de prospection   : {lead.get('score', 0):.0f}/100
- Priorité               : {lead.get('priorite', 'N/A')}
- Présence digitale      : {site_desc}
- Nombre d'avis Google   : {lead.get('nb_avis', 'N/A')}
- Note moyenne Google    : {lead.get('note_moyenne', 'N/A')}/5
- {nlp_info}
- Recommandation interne : {lead.get('recommandation', 'N/A')}
- Type d'offre suggéré   : {lead.get('type_offre', 'solution digitale personnalisée')}
- Urgence                : {lead.get('urgence_reco', 'Planifiée')}
""".strip()


def build_email_prompt(lead: dict, langue: str) -> str:
    context = build_context(lead)

    if langue == "arabe":
        return f"""أنت خبير في المبيعات والتسويق الرقمي في تونس. اكتب بريدًا إلكترونيًا احترافيًا للتواصل التجاري.

{context}

المتطلبات:
- اكتب بريدًا إلكترونيًا باللغة العربية، محترفًا وشخصيًا
- ابدأ بالسطر الأول: الموضوع: [عنوان جذاب]
- ثم اترك سطرًا فارغًا واكتب نص البريد
- أذكر اسم المؤسسة بشكل طبيعي في النص
- اشرح قيمة الخدمة المقترحة بوضوح
- نهاية بدعوة واضحة للتواصل (call to action)
- الطول: 150-200 كلمة فقط
- لا تضف أي تعليق، فقط البريد الإلكتروني"""

    else:
        urgence_phrases = {
            "Immédiate": "Dans l'attente de votre retour dans les prochains jours,",
            "Planifiée": "Je reste disponible pour en discuter à votre convenance,",
            "Long terme": "N'hésitez pas à revenir vers moi quand le moment vous semblera opportun,",
        }
        cta = urgence_phrases.get(lead.get("urgence_reco", ""), "Cordialement,")

        return f"""Tu es un commercial expert en solutions digitales B2B en Tunisie.
Rédige un email de prospection commerciale professionnel et personnalisé.

{context}

Consignes :
- Commence par : Objet : [un objet accrocheur et personnalisé]
- Laisse une ligne vide puis écris le corps de l'email
- Mentionne le nom de l'établissement naturellement dans le texte
- Explique concrètement la valeur ajoutée de la solution proposée
- Appuie-toi sur les données disponibles (avis, site, secteur) pour personnaliser
- Termine avec : "{cta}" puis une signature "L'équipe Creative Comet"
- Longueur : 150-200 mots maximum
- Ton : professionnel mais chaleureux, pas vendeur agressif
- Ne rajoute aucun commentaire, génère uniquement l'email"""


def build_linkedin_prompt(lead: dict, langue: str) -> str:
    context = build_context(lead)

    if langue == "arabe":
        return f"""اكتب رسالة LinkedIn قصيرة ومهنية للتواصل التجاري باللغة العربية.

{context}

المتطلبات:
- رسالة LinkedIn قصيرة: 60-80 كلمة فقط
- شخصية ومباشرة وغير رسمية
- تذكر اسم المؤسسة
- دعوة واحدة واضحة للتواصل
- لا تعليق، فقط الرسالة"""

    else:
        return f"""Tu es un commercial B2B expert en Tunisie.
Rédige un message LinkedIn court, personnalisé et professionnel.

{context}

Consignes :
- Message LinkedIn : 60-80 mots maximum
- Ton direct, professionnel mais pas formel
- Mentionne l'établissement
- Une seule call-to-action claire
- Pas de hashtags, pas d'emojis excessifs
- Ne rajoute aucun commentaire, génère uniquement le message"""


def build_call_prompt(lead: dict, langue: str) -> str:
    context = build_context(lead)

    if langue == "arabe":
        return f"""اكتب سكريبت مكالمة هاتفية مختصرة باللغة العربية للتواصل التجاري.

{context}

المتطلبات:
- سكريبت لمكالمة هاتفية: 60-80 كلمة
- طبيعي وسهل النطق بصوت عالٍ
- تعريف مختصر + سبب الاتصال + قيمة مضافة + سؤال للمتابعة
- لا تعليق، فقط السكريبت"""

    else:
        return f"""Tu es un commercial B2B expert en Tunisie.
Rédige un script d'appel téléphonique court et naturel.

{context}

Consignes :
- Script d'appel : 60-80 mots maximum
- Naturel, facile à lire à voix haute
- Structure : présentation courte + raison d'appel + valeur + question ouverte
- Pas de "euh", pas de clichés vendeurs
- Ne rajoute aucun commentaire, génère uniquement le script"""


# ═══════════════════════════════════════════════════════════════════════════
# APPEL À L'API GROQ
# ═══════════════════════════════════════════════════════════════════════════

def call_groq(prompt: str, client: Groq) -> str:
    """
    Appelle l'API Groq avec le prompt donné.
    Retourne le texte généré ou un message d'erreur.
    """
    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Tu es un expert en prospection commerciale B2B spécialisé "
                        "dans les solutions digitales pour PME en Tunisie. "
                        "Tu rédiges des messages percutants, personnalisés et professionnels. "
                        "Tu écris indifféremment en français ou en arabe selon la demande."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
        )
        return response.choices[0].message.content.strip()

    except Exception as e:
        error_msg = str(e)
        if "rate_limit" in error_msg.lower():
            print(f"   ⏳ Rate limit atteint — attente 10s…")
            time.sleep(10)
            # Retry une fois
            try:
                response = client.chat.completions.create(
                    model=MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=MAX_TOKENS,
                    temperature=TEMPERATURE,
                )
                return response.choices[0].message.content.strip()
            except Exception as e2:
                return f"[Erreur génération : {e2}]"
        return f"[Erreur génération : {e}]"


# ═══════════════════════════════════════════════════════════════════════════
# BASE DE DONNÉES
# ═══════════════════════════════════════════════════════════════════════════

def get_connection():
    return psycopg2.connect(**DB_CONFIG)


def load_leads(limit: int = None, lead_id: int = None) -> list[dict]:
    """Charge les leads depuis PostgreSQL, triés par score décroissant."""
    sql = """
        SELECT
            id, nom, secteur_detected, secteur, ville, adresse,
            score, priorite, site_type, type_offre,
            recommandation, raison_reco, urgence_reco,
            pct_avis_positif, pct_avis_negatif,
            nb_avis, note_moyenne
        FROM leads
        WHERE score IS NOT NULL
    """
    params = []

    if lead_id:
        sql += " AND id = %s"
        params.append(lead_id)

    sql += " ORDER BY score DESC"

    if limit and not lead_id:
        sql += " LIMIT %s"
        params.append(limit)

    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]


def init_messages_table():
    """
    Crée la table des messages si elle n'existe pas.
    Si elle existe déjà (ancienne version), ajoute les colonnes manquantes.
    """
    with get_connection() as conn:
        with conn.cursor() as cur:

            # Créer la table si elle n'existe pas
            cur.execute("""
                CREATE TABLE IF NOT EXISTS lead_generated_messages (
                    id           SERIAL PRIMARY KEY,
                    lead_id      INTEGER REFERENCES leads(id) ON DELETE CASCADE,
                    channel      TEXT,
                    subject      TEXT,
                    message      TEXT,
                    generated_at TIMESTAMP DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS idx_messages_lead_id
                    ON lead_generated_messages(lead_id);
            """)

            # Migration : ajouter les colonnes manquantes si la table existait déjà
            migrations = [
                "ALTER TABLE lead_generated_messages ADD COLUMN IF NOT EXISTS langue TEXT;",
                "ALTER TABLE lead_generated_messages ADD COLUMN IF NOT EXISTS model_used TEXT;",
                "ALTER TABLE lead_generated_messages ADD COLUMN IF NOT EXISTS validated BOOLEAN DEFAULT FALSE;",
                "ALTER TABLE lead_generated_messages ADD COLUMN IF NOT EXISTS sent BOOLEAN DEFAULT FALSE;",
            ]
            for migration in migrations:
                cur.execute(migration)

        conn.commit()
    print("✅ Table lead_generated_messages prête.")


def save_message(lead_id: int, channel: str, langue: str,
                 message: str, subject: str = None):
    """Sauvegarde un message généré en base."""

    # Extraire le sujet de l'email s'il est dans le message
    if channel == "email" and not subject:
        lines = message.split("\n")
        for line in lines[:3]:
            if line.lower().startswith("objet") or line.lower().startswith("موضوع"):
                subject = line.split(":", 1)[-1].strip()
                message = "\n".join(
                    l for l in lines
                    if not (l.lower().startswith("objet") or
                            l.lower().startswith("موضوع"))
                ).strip()
                break

    # Supprimer l'ancien message pour ce lead + canal
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                DELETE FROM lead_generated_messages
                WHERE lead_id = %s AND channel = %s;
            """, (lead_id, channel))
            cur.execute("""
                INSERT INTO lead_generated_messages
                    (lead_id, channel, langue, subject, message, model_used)
                VALUES (%s, %s, %s, %s, %s, %s);
            """, (lead_id, channel, langue, subject, message, MODEL))
        conn.commit()


# ═══════════════════════════════════════════════════════════════════════════
# PIPELINE PRINCIPAL
# ═══════════════════════════════════════════════════════════════════════════

def generate_messages_for_lead(lead: dict, client: Groq) -> dict:
    """
    Génère les 3 messages (email, LinkedIn, appel) pour un lead via Groq.
    Retourne un dict avec les messages générés.
    """
    langue = detect_language(lead)
    lang_label = "🇫🇷 Français" if langue == "francais" else "🇹🇳 Arabe"

    results = {"langue": langue, "messages": {}}

    # ── Email ────────────────────────────────────────────────────────────────
    prompt_email = build_email_prompt(lead, langue)
    email_msg    = call_groq(prompt_email, client)
    save_message(lead["id"], "email", langue, email_msg)
    results["messages"]["email"] = email_msg
    time.sleep(DELAY_BETWEEN_CALLS)

    # ── LinkedIn ─────────────────────────────────────────────────────────────
    prompt_li = build_linkedin_prompt(lead, langue)
    li_msg    = call_groq(prompt_li, client)
    save_message(lead["id"], "linkedin", langue, li_msg)
    results["messages"]["linkedin"] = li_msg
    time.sleep(DELAY_BETWEEN_CALLS)

    # ── Script d'appel ───────────────────────────────────────────────────────
    prompt_call = build_call_prompt(lead, langue)
    call_msg    = call_groq(prompt_call, client)
    save_message(lead["id"], "call", langue, call_msg)
    results["messages"]["call"] = call_msg
    time.sleep(DELAY_BETWEEN_CALLS)

    return results


def run_llm_outreach(limit: int = None, lead_id: int = None,
                     verbose: bool = True):
    """
    Pipeline complet de génération de messages via LLM.
    """
    print("\n" + "═" * 65)
    print("  ✨  GÉNÉRATION LLM — MESSAGES COMMERCIAUX PERSONNALISÉS")
    print(f"  Modèle : {MODEL} (Groq)")
    print("═" * 65)

    # Vérifier la clé API
    if not GROQ_API_KEY:
        print("\n❌ GROQ_API_KEY manquante dans le fichier .env")
        print("   → Créer un compte sur console.groq.com")
        print("   → Ajouter GROQ_API_KEY=gsk_... dans .env\n")
        return

    # Initialiser le client Groq
    client = Groq(api_key=GROQ_API_KEY)
    print(f"\n✅ Client Groq initialisé")

    # Initialiser la table
    init_messages_table()

    # Charger les leads
    leads = load_leads(limit=limit, lead_id=lead_id)
    if not leads:
        print("\n⚠️  Aucun lead trouvé.")
        return

    print(f"📥 {len(leads)} leads à traiter\n")

    # Stats
    done, errors = 0, 0
    lang_stats   = {"francais": 0, "arabe": 0}

    for i, lead in enumerate(leads, 1):
        nom = lead.get("nom", "Lead inconnu")
        score = lead.get("score", 0)

        print(f"  [{i:03d}/{len(leads)}] {nom[:40]:<40} score={score:.0f}", end=" ")

        try:
            result = generate_messages_for_lead(lead, client)
            langue = result["langue"]
            lang_label = "🇫🇷" if langue == "francais" else "🇹🇳"
            lang_stats[langue] += 1

            print(f"✅ {lang_label} 3 messages générés")

            if verbose and i <= 3:
                # Afficher le premier email généré comme exemple
                print(f"\n  ── Exemple email pour {nom} ──────────────────────")
                email_preview = result["messages"]["email"][:300]
                print(f"  {email_preview}…")
                print(f"  {'─' * 50}\n")

            done += 1

        except Exception as e:
            print(f"❌ Erreur : {e}")
            errors += 1

    # Rapport final
    print("\n" + "═" * 65)
    print("  📊  RAPPORT FINAL")
    print("═" * 65)
    print(f"  ✅ Messages générés pour : {done}/{len(leads)} leads")
    print(f"  🇫🇷 En français          : {lang_stats['francais']}")
    print(f"  🇹🇳 En arabe             : {lang_stats['arabe']}")
    print(f"  ❌ Erreurs               : {errors}")
    print(f"\n  💾 Tous les messages sont sauvegardés dans :")
    print(f"     Table PostgreSQL : lead_generated_messages")
    print("═" * 65 + "\n")


# ═══════════════════════════════════════════════════════════════════════════
# UTILITAIRE : AFFICHER LES MESSAGES D'UN LEAD
# ═══════════════════════════════════════════════════════════════════════════

def print_lead_messages(lead_id: int):
    """Affiche tous les messages générés pour un lead (pour debug/vérif)."""
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT lm.*, l.nom, l.score
                FROM lead_generated_messages lm
                JOIN leads l ON l.id = lm.lead_id
                WHERE lm.lead_id = %s
                ORDER BY lm.channel;
            """, (lead_id,))
            rows = cur.fetchall()

    if not rows:
        print(f"⚠️  Aucun message trouvé pour le lead #{lead_id}")
        return

    lead_nom = rows[0]["nom"]
    print(f"\n{'═' * 65}")
    print(f"  Messages pour : {lead_nom} (score={rows[0]['score']:.0f})")
    print(f"{'═' * 65}")

    for row in rows:
        channel_labels = {"email": "📧 EMAIL", "linkedin": "💼 LINKEDIN", "call": "📞 APPEL"}
        label = channel_labels.get(row["channel"], row["channel"].upper())
        langue = "🇫🇷" if row["langue"] == "francais" else "🇹🇳"

        print(f"\n  {label} {langue}")
        print(f"  {'─' * 50}")
        if row.get("subject"):
            print(f"  Objet : {row['subject']}")
            print()
        print(f"  {row['message']}")
        print()


# ═══════════════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE CLI
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Génération de messages commerciaux via LLM (Groq)"
    )
    parser.add_argument("--limit",   type=int, default=None,
                        help="Nombre de leads à traiter (défaut : tous)")
    parser.add_argument("--lead_id", type=int, default=None,
                        help="Traiter un seul lead par son ID")
    parser.add_argument("--show",    type=int, default=None,
                        help="Afficher les messages d'un lead (ID)")
    parser.add_argument("--quiet",   action="store_true",
                        help="Ne pas afficher les exemples de messages")

    args = parser.parse_args()

    if args.show:
        print_lead_messages(args.show)
    else:
        run_llm_outreach(
            limit=args.limit,
            lead_id=args.lead_id,
            verbose=not args.quiet,
        )