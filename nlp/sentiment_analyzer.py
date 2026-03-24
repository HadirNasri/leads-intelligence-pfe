"""
sentiment_analyzer.py — Analyse de sentiment des avis Google Maps
via Hugging Face Transformers (modèle multilingue FR/AR/EN)

Modèle utilisé : lxyuan/distilbert-base-multilingual-cased-sentiments-student
→ Supporte : français, arabe, anglais
→ Labels   : positive, negative, neutral

Pipeline :
    1. Charger les avis depuis PostgreSQL
    2. Analyser le sentiment de chaque avis
    3. Mettre à jour la table `avis` avec sentiment + score
    4. Calculer le sentiment agrégé par lead
    5. Mettre à jour le score des leads

Usage :
    python nlp/sentiment_analyzer.py
"""

import os
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
import pandas as pd
from transformers import pipeline

load_dotenv()

# ── Config DB ────────────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# ── Modèle Hugging Face ──────────────────────────────────────────────────────
MODEL_NAME = "lxyuan/distilbert-base-multilingual-cased-sentiments-student"


def load_sentiment_pipeline():
    """Charge le modèle de sentiment (téléchargé automatiquement ~250MB)."""
    print("🤖 Chargement du modèle Hugging Face…")
    print(f"   Modèle : {MODEL_NAME}")
    print("   (Premier lancement : téléchargement ~250MB)\n")
    sentiment_pipe = pipeline(
        "text-classification",
        model=MODEL_NAME,
        top_k=None,        # Retourner tous les scores
        truncation=True,
        max_length=512,
    )
    print("✅ Modèle chargé !\n")
    return sentiment_pipe


def load_avis_from_db() -> pd.DataFrame:
    """Charge les avis sans sentiment depuis PostgreSQL."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT a.id, a.lead_id, a.texte, a.note_avis,
                       l.nom as lead_nom
                FROM avis a
                JOIN leads l ON l.id = a.lead_id
                WHERE a.texte IS NOT NULL
                  AND a.texte != ''
                  AND a.sentiment IS NULL
                ORDER BY a.lead_id, a.id;
            """)
            return pd.DataFrame([dict(r) for r in cur.fetchall()])


def analyze_sentiment(text: str, pipe) -> dict:
    """
    Analyse le sentiment d'un texte.
    Retourne : {"sentiment": "positive/negative/neutral", "score": 0.95}
    """
    try:
        # Tronquer si trop long
        text = text[:512].strip()
        if not text:
            return {"sentiment": "neutral", "score": 0.5}

        results = pipe(text)[0]  # Liste de {label, score}

        # Trier par score décroissant
        results_sorted = sorted(results, key=lambda x: x["score"], reverse=True)
        best = results_sorted[0]

        # Normaliser le label
        label = best["label"].lower()
        if "pos" in label:
            sentiment = "positive"
        elif "neg" in label:
            sentiment = "negative"
        else:
            sentiment = "neutral"

        return {
            "sentiment": sentiment,
            "score":     round(best["score"], 4),
        }
    except Exception as e:
        return {"sentiment": "neutral", "score": 0.5}


def update_avis_sentiment(avis_id: int, sentiment: str, score: float):
    """Met à jour le sentiment d'un avis dans PostgreSQL."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE avis
                SET sentiment = %s, sentiment_score = %s
                WHERE id = %s;
            """, (sentiment, score, avis_id))
        conn.commit()


def compute_lead_sentiment_score(lead_id: int) -> dict:
    """
    Calcule le score de sentiment agrégé pour un lead.
    Retourne le % d'avis positifs, négatifs, neutres.
    """
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN sentiment = 'positive' THEN 1 ELSE 0 END) as positifs,
                    SUM(CASE WHEN sentiment = 'negative' THEN 1 ELSE 0 END) as negatifs,
                    SUM(CASE WHEN sentiment = 'neutral'  THEN 1 ELSE 0 END) as neutres,
                    AVG(sentiment_score) as score_moyen
                FROM avis
                WHERE lead_id = %s
                  AND sentiment IS NOT NULL;
            """, (lead_id,))
            row = dict(cur.fetchone())

    total = row["total"] or 1
    return {
        "lead_id":        lead_id,
        "total_avis":     total,
        "pct_positif":    round((row["positifs"] or 0) / total * 100, 1),
        "pct_negatif":    round((row["negatifs"] or 0) / total * 100, 1),
        "pct_neutre":     round((row["neutres"]  or 0) / total * 100, 1),
        "score_sentiment": round((row["score_moyen"] or 0.5) * 100, 1),
    }


def update_lead_sentiment(lead_id: int, stats: dict):
    """Met à jour les colonnes sentiment dans la table leads."""
    # Ajouter colonnes si absentes
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                ALTER TABLE leads
                ADD COLUMN IF NOT EXISTS pct_avis_positif  FLOAT,
                ADD COLUMN IF NOT EXISTS pct_avis_negatif  FLOAT,
                ADD COLUMN IF NOT EXISTS pct_avis_neutre   FLOAT,
                ADD COLUMN IF NOT EXISTS score_sentiment   FLOAT;
            """)
            cur.execute("""
                UPDATE leads SET
                    pct_avis_positif = %(pct_positif)s,
                    pct_avis_negatif = %(pct_negatif)s,
                    pct_avis_neutre  = %(pct_neutre)s,
                    score_sentiment  = %(score_sentiment)s
                WHERE id = %(lead_id)s;
            """, stats)
        conn.commit()


def print_rapport(df_avis: pd.DataFrame):
    """Affiche le rapport final de sentiment."""
    print("\n" + "═" * 60)
    print("  📊  RAPPORT D'ANALYSE DE SENTIMENT")
    print("═" * 60)

    total = len(df_avis)
    pos   = (df_avis["sentiment"] == "positive").sum()
    neg   = (df_avis["sentiment"] == "negative").sum()
    neu   = (df_avis["sentiment"] == "neutral").sum()

    print(f"  Total avis analysés  : {total}")
    print(f"  😊 Positifs          : {pos} ({pos/total*100:.1f}%)")
    print(f"  😞 Négatifs          : {neg} ({neg/total*100:.1f}%)")
    print(f"  😐 Neutres           : {neu} ({neu/total*100:.1f}%)")

    print("\n" + "─" * 60)
    print("  📋  SENTIMENT PAR LEAD")
    print("─" * 60)

    for lead_id, group in df_avis.groupby("lead_id"):
        nom      = group["lead_nom"].iloc[0]
        pos_pct  = (group["sentiment"] == "positive").mean() * 100
        neg_pct  = (group["sentiment"] == "negative").mean() * 100
        nb       = len(group)
        emoji    = "🟢" if pos_pct >= 70 else ("🔴" if neg_pct >= 30 else "🟡")
        print(f"  {emoji} {nom[:40]:<40} "
              f"😊{pos_pct:4.0f}% 😞{neg_pct:4.0f}% ({nb} avis)")

    print("═" * 60 + "\n")


def run_sentiment_pipeline():
    """Pipeline complet d'analyse de sentiment."""
    print("\n" + "═" * 60)
    print("  🧠  ANALYSE DE SENTIMENT — NLP")
    print("═" * 60 + "\n")

    # 1. Charger le modèle
    pipe = load_sentiment_pipeline()

    # 2. Charger les avis
    df = load_avis_from_db()
    if df.empty:
        print("⚠️  Aucun avis à analyser.")
        print("   Lancez d'abord : python extraction/scraper_avis.py")
        return

    print(f"📥 {len(df)} avis à analyser\n")

    # 3. Analyser chaque avis
    print("⚙️  Analyse en cours…\n")
    results = []

    for i, row in df.iterrows():
        result = analyze_sentiment(row["texte"], pipe)
        df.at[i, "sentiment"]       = result["sentiment"]
        df.at[i, "sentiment_score"] = result["score"]

        update_avis_sentiment(row["id"], result["sentiment"], result["score"])

        emoji = "😊" if result["sentiment"] == "positive" else \
                "😞" if result["sentiment"] == "negative" else "😐"
        print(f"   [{i+1:03d}] {emoji} {result['sentiment']:8s} "
              f"({result['score']:.2f}) │ {str(row['texte'])[:50]}…")

        results.append(result)

    # 4. Agréger par lead et mettre à jour
    print("\n💾 Mise à jour des scores de sentiment par lead…")
    lead_ids = df["lead_id"].unique()
    for lead_id in lead_ids:
        stats = compute_lead_sentiment_score(int(lead_id))  # convertir numpy.int64 → int
        update_lead_sentiment(int(lead_id), stats)

    # 5. Rapport final
    print_rapport(df)
    print("✅ Analyse de sentiment terminée !")
    print("   Prochaine étape : python scoring/scoring_engine.py\n")


if __name__ == "__main__":
    run_sentiment_pipeline()