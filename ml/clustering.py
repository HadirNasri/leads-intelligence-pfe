"""
clustering.py — Segmentation des leads par K-Means

Objectif :
    Regrouper les 448 leads en segments homogènes pour cibler
    les actions commerciales par profil de prospect.

Features utilisées :
    - score_besoin_digital   (0-30)
    - score_capacite_payer   (0-25)
    - score_reputation       (0-15)
    - score_joignabilite     (0-10)
    - score_secteur          (0-10)
    - score_ville            (0-10)
    - nb_avis                (normalisé)
    - note_moyenne           (normalisé)
    - pct_avis_positif       (si disponible)

Méthode :
    1. Méthode du coude (Elbow) → choisir K optimal
    2. K-Means avec K optimal
    3. Analyse et labellisation des clusters
    4. Sauvegarde en base + CSV + visualisations

Usage :
    python ml/clustering.py
    python ml/clustering.py --k 4          # forcer K=4
    python ml/clustering.py --elbow_only   # afficher uniquement le coude
"""

import os
import sys
import argparse
import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")   # pas d'affichage GUI
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from pathlib import Path
from datetime import datetime
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.decomposition import PCA

warnings.filterwarnings("ignore")
load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

OUTPUT_DIR = Path(__file__).parent.parent / "data" / "clustering"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ── Palette de couleurs par cluster ─────────────────────────────────────────
CLUSTER_COLORS = ["#E74C3C", "#F39C12", "#2ECC71", "#3498DB",
                  "#9B59B6", "#1ABC9C", "#E67E22", "#34495E"]

# ── Labels automatiques selon profil du cluster ──────────────────────────────
def _auto_label(row: pd.Series, all_rows: pd.DataFrame) -> str:
    """
    Attribue un label métier plus discriminant au cluster
    selon ses caractéristiques moyennes.
    """
    dig = row["score_besoin_digital"]
    pay = row["score_capacite_payer"]
    rep = row["score_reputation"]
    joi = row.get("score_joignabilite", 0)
    score = row["score_moyen"]
    nb = row.get("nb_avis_moyen", 0)

    # 1. Très fort potentiel business + gros besoin digital
    if dig >= 25 and pay >= 18 and rep >= 12:
        return "🔥 Opportunité en or"

    # 2. Très bon besoin digital + potentiel commercial élevé
    elif dig >= 25 and pay >= 12:
        return "⭐ Lead chaud sans site"

    # 3. Très forte réputation / popularité
    elif pay >= 20 and rep >= 12 and nb >= 80:
        return "💰 Business populaire"

    # 4. Très bon score global
    elif dig >= 20 and score >= 65:
        return "💡 Fort potentiel"

    # 5. Présence digitale déjà bonne
    elif dig <= 5 and score >= 55:
        return "🌐 Digital établi"

    # 6. Moyen-haut mais plus mûr commercialement
    elif score >= 55 and pay >= 14:
        return "📈 Potentiel commercial"

    # 7. Moyen-haut mais plus besoin d’accompagnement digital
    elif score >= 55:
        return "🛠️ Potentiel à convertir"

    # 8. Niveau intermédiaire
    elif score >= 40:
        return "📋 À développer"

    # 9. Faible priorité
    else:
        return "🔍 À qualifier"


# ═══════════════════════════════════════════════════════════════════════════
# CHARGEMENT DES DONNÉES
# ═══════════════════════════════════════════════════════════════════════════

def load_leads() -> pd.DataFrame:
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT
                    id, nom, secteur, secteur_detected, ville,
                    score, priorite, site_type,
                    nb_avis, note_moyenne,
                    pct_avis_positif, pct_avis_negatif,
                    score_besoin_digital,
                    score_capacite_payer,
                    score_reputation,
                    score_joignabilite,
                    score_secteur,
                    score_ville,
                    bonus_strat,
                    malus_social
                FROM leads
                WHERE score IS NOT NULL
                ORDER BY score DESC;
            """)
            return pd.DataFrame([dict(r) for r in cur.fetchall()])


def prepare_features(df: pd.DataFrame) -> tuple:
    """
    Prépare la matrice de features pour le clustering.
    Retourne (X_scaled, feature_names, df_clean).
    """
    FEATURES = [
        "score_besoin_digital",
        "score_capacite_payer",
        "score_reputation",
        "score_joignabilite",
        "score_secteur",
        "score_ville",
    ]

    # Features optionnelles si disponibles
    if "nb_avis" in df.columns:
        df["nb_avis_norm"] = np.log1p(df["nb_avis"].fillna(0))
        FEATURES.append("nb_avis_norm")

    if "note_moyenne" in df.columns:
        df["note_norm"] = df["note_moyenne"].fillna(0)
        FEATURES.append("note_norm")

    if "pct_avis_positif" in df.columns:
        df["nlp_pos_norm"] = df["pct_avis_positif"].fillna(50) / 100
        FEATURES.append("nlp_pos_norm")

    # Remplir les valeurs manquantes
    df_feat = df[FEATURES].fillna(0)

    # Normalisation
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(df_feat)

    return X_scaled, FEATURES, df.reset_index(drop=True)


# ═══════════════════════════════════════════════════════════════════════════
# MÉTHODE DU COUDE + SILHOUETTE
# ═══════════════════════════════════════════════════════════════════════════

def find_optimal_k(X: np.ndarray, k_range: range = range(2, 9)) -> int:
    """
    Calcule inertie + silhouette pour différents K.
    Retourne le K optimal.
    """
    print("\n  ── Recherche du K optimal ────────────────────────────────")
    print(f"  {'K':>3}  {'Inertie':>10}  {'Silhouette':>12}  {'Δ Inertie':>10}")
    print(f"  {'─'*3}  {'─'*10}  {'─'*12}  {'─'*10}")

    inerties    = []
    silhouettes = []
    prev_inertie = None

    for k in k_range:
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(X)
        inertie = km.inertia_
        sil     = silhouette_score(X, labels)

        inerties.append(inertie)
        silhouettes.append(sil)

        delta = f"{prev_inertie - inertie:8.0f}" if prev_inertie else "       —"
        star  = " ◄ MAX" if sil == max(silhouettes) else ""
        print(f"  {k:>3}  {inertie:>10.0f}  {sil:>12.4f}  {delta}{star}")
        prev_inertie = inertie

    # K optimal = meilleur silhouette
    k_optimal = list(k_range)[np.argmax(silhouettes)]
    print(f"\n  ✅ K optimal (silhouette max) : K = {k_optimal}")

    return k_optimal, inerties, silhouettes, list(k_range)


def plot_elbow(k_range, inerties, silhouettes, k_optimal: int):
    """Génère le graphique méthode du coude + silhouette."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
    fig.suptitle("Détermination du K optimal — K-Means", fontsize=14, fontweight="bold")

    # Inertie
    ax1.plot(k_range, inerties, "o-", color="#3498DB", linewidth=2.5, markersize=8)
    ax1.axvline(x=k_optimal, color="#E74C3C", linestyle="--", linewidth=2,
                label=f"K optimal = {k_optimal}")
    ax1.set_xlabel("Nombre de clusters K", fontsize=11)
    ax1.set_ylabel("Inertie (Within-cluster SSE)", fontsize=11)
    ax1.set_title("Méthode du Coude (Elbow Method)", fontsize=12)
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    # Silhouette
    colors = ["#E74C3C" if k == k_optimal else "#95A5A6" for k in k_range]
    ax2.bar(k_range, silhouettes, color=colors, edgecolor="white", linewidth=1.5)
    ax2.set_xlabel("Nombre de clusters K", fontsize=11)
    ax2.set_ylabel("Score de Silhouette", fontsize=11)
    ax2.set_title("Score de Silhouette par K", fontsize=12)
    ax2.grid(True, alpha=0.3, axis="y")
    ax2.set_ylim(0, max(silhouettes) * 1.2)
    for i, (k, s) in enumerate(zip(k_range, silhouettes)):
        ax2.text(k, s + 0.005, f"{s:.3f}", ha="center", va="bottom", fontsize=9)

    plt.tight_layout()
    path = OUTPUT_DIR / "elbow_silhouette.png"
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  💾 Graphique sauvegardé : {path}")
    return path


# ═══════════════════════════════════════════════════════════════════════════
# K-MEANS
# ═══════════════════════════════════════════════════════════════════════════

def run_kmeans(X: np.ndarray, k: int) -> tuple:
    km = KMeans(n_clusters=k, random_state=42, n_init=10)
    labels = km.fit_predict(X)
    sil = silhouette_score(X, labels)
    return labels, km, sil


# ═══════════════════════════════════════════════════════════════════════════
# VISUALISATIONS
# ═══════════════════════════════════════════════════════════════════════════

def plot_clusters_pca(X: np.ndarray, labels: np.ndarray,
                      cluster_labels: dict, k: int):
    """Projection PCA 2D des clusters."""
    pca = PCA(n_components=2, random_state=42)
    X_2d = pca.fit_transform(X)

    fig, ax = plt.subplots(figsize=(12, 8))
    fig.suptitle(f"Segmentation K-Means — {k} clusters (Projection PCA)",
                 fontsize=14, fontweight="bold")

    for c in range(k):
        mask = labels == c
        color = CLUSTER_COLORS[c % len(CLUSTER_COLORS)]
        label_text = cluster_labels.get(c, f"Cluster {c}")
        ax.scatter(X_2d[mask, 0], X_2d[mask, 1],
                   c=color, label=f"C{c} — {label_text}",
                   alpha=0.7, s=60, edgecolors="white", linewidth=0.5)

    var_exp = pca.explained_variance_ratio_
    ax.set_xlabel(f"Composante 1 ({var_exp[0]*100:.1f}% variance)", fontsize=11)
    ax.set_ylabel(f"Composante 2 ({var_exp[1]*100:.1f}% variance)", fontsize=11)
    ax.legend(loc="upper right", fontsize=9, framealpha=0.9)
    ax.grid(True, alpha=0.2)

    path = OUTPUT_DIR / "clusters_pca.png"
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  💾 PCA sauvegardé : {path}")
    return path


def plot_cluster_profiles(cluster_stats: pd.DataFrame, k: int):
    """Radar / bar chart des profils moyens par cluster."""
    dims = [
        ("score_besoin_digital", "Besoin\ndigital",   30),
        ("score_capacite_payer", "Capacité\nà payer", 25),
        ("score_reputation",     "Réputation",        15),
        ("score_joignabilite",   "Joigna-\nbilité",   10),
        ("score_secteur",        "Secteur",            10),
        ("score_ville",          "Ville",              10),
    ]

    cols_present = [d for d in dims if d[0] in cluster_stats.columns]
    n_dims = len(cols_present)
    n_clusters = len(cluster_stats)

    fig, axes = plt.subplots(1, n_clusters,
                             figsize=(4 * n_clusters, 5), sharey=False)
    if n_clusters == 1:
        axes = [axes]

    fig.suptitle("Profil moyen par cluster", fontsize=14, fontweight="bold")

    for i, (_, row) in enumerate(cluster_stats.iterrows()):
        ax = axes[i]
        color = CLUSTER_COLORS[i % len(CLUSTER_COLORS)]
        label = row.get("label", f"Cluster {i}")

        vals  = [row.get(col, 0) for col, _, maxi in cols_present]
        norms = [v / maxi * 100 for v, (_, _, maxi) in
                 zip(vals, cols_present)]
        names = [name for _, name, _ in cols_present]

        bars = ax.barh(names, norms, color=color, alpha=0.85,
                       edgecolor="white", linewidth=1)

        for bar, val, (col, _, maxi) in zip(bars, vals, cols_present):
            ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height()/2,
                    f"{val:.0f}/{maxi}", va="center", fontsize=8)

        ax.set_xlim(0, 115)
        ax.set_title(f"C{i} — {label}\n({int(row.get('nb_leads',0))} leads, "
                     f"score moy {row.get('score_moyen',0):.0f}/100)",
                     fontsize=9, fontweight="bold", color=color)
        ax.set_xlabel("% du max", fontsize=9)
        ax.grid(True, alpha=0.2, axis="x")
        ax.axvline(x=50, color="gray", linestyle="--", alpha=0.4)

    plt.tight_layout()
    path = OUTPUT_DIR / "cluster_profiles.png"
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  💾 Profils sauvegardés : {path}")
    return path


def plot_cluster_distribution(cluster_stats: pd.DataFrame):
    """Pie chart de la distribution des leads par cluster."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
    fig.suptitle("Distribution des leads par cluster", fontsize=14, fontweight="bold")

    labels  = [f"C{i}\n{row['label']}" for i, (_, row) in
               enumerate(cluster_stats.iterrows())]
    sizes   = cluster_stats["nb_leads"].values
    colors  = [CLUSTER_COLORS[i % len(CLUSTER_COLORS)]
                for i in range(len(cluster_stats))]

    # Pie
    wedges, texts, autotexts = ax1.pie(
        sizes, labels=labels, colors=colors,
        autopct="%1.1f%%", startangle=90,
        pctdistance=0.85, labeldistance=1.1,
    )
    for at in autotexts:
        at.set_fontsize(9)
    ax1.set_title("Répartition des leads", fontsize=12)

    # Bar score moyen
    scores = cluster_stats["score_moyen"].values
    bars = ax2.bar(range(len(cluster_stats)), scores,
                   color=colors, edgecolor="white", linewidth=1.5)
    ax2.set_xticks(range(len(cluster_stats)))
    ax2.set_xticklabels([f"C{i}" for i in range(len(cluster_stats))],
                        fontsize=10)
    ax2.set_ylabel("Score moyen (/100)", fontsize=11)
    ax2.set_title("Score moyen par cluster", fontsize=12)
    ax2.set_ylim(0, 100)
    ax2.grid(True, alpha=0.3, axis="y")
    for bar, score in zip(bars, scores):
        ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1,
                 f"{score:.1f}", ha="center", fontsize=10, fontweight="bold")

    plt.tight_layout()
    path = OUTPUT_DIR / "cluster_distribution.png"
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  💾 Distribution sauvegardée : {path}")
    return path


# ═══════════════════════════════════════════════════════════════════════════
# SAUVEGARDE
# ═══════════════════════════════════════════════════════════════════════════

def save_clusters_to_db(df: pd.DataFrame):
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                ALTER TABLE leads
                ADD COLUMN IF NOT EXISTS cluster_id    INTEGER,
                ADD COLUMN IF NOT EXISTS cluster_label TEXT;
            """)
            conn.commit()
        with conn.cursor() as cur:
            for _, row in df.iterrows():
                cur.execute("""
                    UPDATE leads SET
                        cluster_id    = %s,
                        cluster_label = %s
                    WHERE id = %s;
                """, (int(row["cluster_id"]), row["cluster_label"], int(row["id"])))
            conn.commit()
    print(f"  ✅ {len(df)} leads mis à jour (cluster_id + cluster_label)")


def save_clusters_to_csv(df: pd.DataFrame):
    cols = [
        "id", "nom", "secteur_detected", "ville", "site_type",
        "score", "priorite", "nb_avis", "note_moyenne",
        "cluster_id", "cluster_label",
        "score_besoin_digital", "score_capacite_payer",
        "score_reputation", "score_joignabilite",
        "score_secteur", "score_ville",
    ]
    path = OUTPUT_DIR / f"leads_clustered_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    df[[c for c in cols if c in df.columns]].to_csv(
        path, index=False, encoding="utf-8-sig")
    print(f"  💾 CSV : {path}")
    return path


# ═══════════════════════════════════════════════════════════════════════════
# PIPELINE PRINCIPAL
# ═══════════════════════════════════════════════════════════════════════════

def run_clustering(k_force: int = None, elbow_only: bool = False):
    print("\n" + "═" * 65)
    print("  🤖  CLUSTERING K-MEANS — SEGMENTATION DES LEADS")
    print("═" * 65)

    # 1. Chargement
    print("\n📥 Chargement des leads…")
    df = load_leads()
    print(f"   {len(df)} leads chargés.")
    if df.empty:
        print("⚠️  Aucun lead scoré en base.")
        return

    # 2. Features
    print("\n⚙️  Préparation des features…")
    X, feature_names, df = prepare_features(df)
    print(f"   {len(feature_names)} features : {', '.join(feature_names)}")

    # 3. Méthode du coude
    print("\n📊 Méthode du coude + Silhouette…")
    k_optimal, inerties, silhouettes, k_range = find_optimal_k(X)
    path_elbow = plot_elbow(k_range, inerties, silhouettes, k_optimal)

    if elbow_only:
        print("\n✅ Mode --elbow_only : arrêt après analyse du K optimal.")
        return

    # 4. K final
    k = k_force if k_force else k_optimal
    print(f"\n🎯 K retenu : {k}")

    # 5. K-Means
    print(f"\n⚙️  K-Means avec K={k}…")
    labels, km, sil = run_kmeans(X, k)
    df["cluster_id"] = labels
    print(f"   Score de silhouette final : {sil:.4f}")

    # 6. Statistiques par cluster
    print("\n📊 Analyse des clusters…")

    agg = {
        "score": "mean",
        "score_besoin_digital": "mean",
        "score_capacite_payer": "mean",
        "score_reputation": "mean",
        "score_joignabilite": "mean",
        "score_secteur": "mean",
        "score_ville": "mean",
        "nb_avis": "mean",
        "id": "count",
    }
    agg_cols = {k: v for k, v in agg.items() if k in df.columns}

    cluster_stats = df.groupby("cluster_id").agg(agg_cols).reset_index()
    cluster_stats.rename(columns={
        "score": "score_moyen",
        "id": "nb_leads",
        "nb_avis": "nb_avis_moyen"
    }, inplace=True)

    # Trier par score moyen décroissant pour obtenir un ordre stable
    cluster_stats = cluster_stats.sort_values("score_moyen", ascending=False).reset_index(drop=True)

    # Créer un mapping stable : ancien cluster_id brut -> nouveau cluster_id stable
    old_to_new_cluster_id = {
        old_id: new_id
        for new_id, old_id in enumerate(cluster_stats["cluster_id"].tolist())
    }

    # Appliquer le remapping stable aux leads
    df["cluster_id"] = df["cluster_id"].map(old_to_new_cluster_id)

    # Mettre à jour cluster_stats avec les nouveaux IDs stables
    cluster_stats["cluster_id"] = cluster_stats["cluster_id"].map(old_to_new_cluster_id)
    cluster_stats = cluster_stats.sort_values("cluster_id").reset_index(drop=True)

    # Générer les labels métier après stabilisation
    cluster_stats["label"] = cluster_stats.apply(
        lambda r: _auto_label(r, cluster_stats), axis=1
    )

    # Rendre les labels uniques si nécessaire
    label_counts = {}
    unique_labels = []

    for label in cluster_stats["label"]:
        if label not in label_counts:
            label_counts[label] = 1
            unique_labels.append(label)
        else:
            label_counts[label] += 1
            unique_labels.append(f"{label} #{label_counts[label]}")

    cluster_stats["label"] = unique_labels

    # Map cluster_id stable -> label
    id_to_label = dict(zip(cluster_stats["cluster_id"], cluster_stats["label"]))
    df["cluster_label"] = df["cluster_id"].map(id_to_label)

    # 7. Rapport console
    print("\n" + "═" * 65)
    print("  📊  RAPPORT DE CLUSTERING")
    print("═" * 65)
    print(f"  Algorithme     : K-Means")
    print(f"  K clusters     : {k}")
    print(f"  Silhouette     : {sil:.4f}  {'✅ Bon' if sil > 0.3 else '⚠️ Acceptable'}")
    print(f"  Total leads    : {len(df)}")

    print(f"\n  {'C':>2}  {'Label':30}  {'Leads':>6}  {'Score moy':>10}  {'Besoin dig':>10}")
    print(f"  {'─'*2}  {'─'*30}  {'─'*6}  {'─'*10}  {'─'*10}")
    for _, row in cluster_stats.iterrows():
        c = int(row["cluster_id"])
        print(f"  {c:>2}  {row['label']:30}  "
              f"{int(row['nb_leads']):>6}  "
              f"{row['score_moyen']:>9.1f}/100  "
              f"{row.get('score_besoin_digital',0):>9.1f}/30")

    # Top 3 leads par cluster
    print(f"\n  ── Top 3 leads par cluster ───────────────────────────────")
    for _, cs_row in cluster_stats.iterrows():
        c = int(cs_row["cluster_id"])
        print(f"\n  {'█' * 3} C{c} — {cs_row['label']}")
        top3 = df[df["cluster_id"] == c].nlargest(3, "score")
        for _, r in top3.iterrows():
            site = "❌" if r.get("site_type") == "none" else \
                   "📱" if r.get("site_type") == "social" else "✅"
            print(f"       {site} [{r['score']:5.1f}]  {str(r['nom'])[:45]}")

    # Secteurs dominants par cluster
    print(f"\n  ── Secteurs dominants par cluster ────────────────────────")
    if "secteur_detected" in df.columns:
        for _, cs_row in cluster_stats.iterrows():
            c = int(cs_row["cluster_id"])
            top_sect = (df[df["cluster_id"] == c]["secteur_detected"]
                        .value_counts().head(3))
            sects = ", ".join([f"{s}({n})" for s, n in top_sect.items()])
            print(f"  C{c} : {sects}")

    # 8. Visualisations
    print(f"\n📊 Génération des visualisations…")
    cluster_labels_dict = dict(zip(cluster_stats["cluster_id"],
                                   cluster_stats["label"]))
    plot_clusters_pca(X, df["cluster_id"].to_numpy(), cluster_labels_dict, k)
    plot_cluster_profiles(cluster_stats, k)
    plot_cluster_distribution(cluster_stats)

    # 9. Sauvegarde
    print(f"\n💾 Sauvegarde…")
    save_clusters_to_db(df)
    save_clusters_to_csv(df)

    print(f"\n✅ Clustering terminé avec succès !")
    print(f"   Visualisations : {OUTPUT_DIR}")
    print(f"   Prochaine étape : python ml/dashboard.py\n")

    return df, cluster_stats


# ═══════════════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Clustering K-Means des leads")
    parser.add_argument("--k",          type=int,  default=None,
                        help="Forcer un K (sinon K optimal automatique)")
    parser.add_argument("--elbow_only", action="store_true",
                        help="Afficher uniquement le graphique du coude")
    args = parser.parse_args()

    run_clustering(k_force=args.k, elbow_only=args.elbow_only)