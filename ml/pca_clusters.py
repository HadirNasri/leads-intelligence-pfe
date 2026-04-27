"""
pca_clusters.py — Visualisation PCA 2D des clusters K-Means
À placer dans le dossier ml/ à côté de clustering.py

Génère 3 graphiques :
  1. PCA 2D — scatter des clusters
  2. Variance expliquée par composante (scree plot)
  3. Contribution des features aux axes PCA (biplot)

Usage :
    python ml/pca_clusters.py
    python ml/pca_clusters.py --save_only   # sans affichage, juste sauvegarder
"""

import os
import sys
import argparse
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.colors import to_rgba
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from pathlib import Path
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

OUTPUT_DIR = Path(__file__).parent.parent / "data" / "pca"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Palette de couleurs pour les clusters
CLUSTER_COLORS = [
    "#E74C3C",  # rouge
    "#3498DB",  # bleu
    "#2ECC71",  # vert
    "#F39C12",  # orange
    "#9B59B6",  # violet
    "#1ABC9C",  # turquoise
    "#E67E22",  # orange foncé
    "#34495E",  # gris foncé
]

# Features utilisées pour le clustering (même que dans clustering.py)
FEATURES_BASE = [
    "score_besoin_digital",
    "score_capacite_payer",
    "score_reputation",
    "score_joignabilite",
    "score_secteur",
    "score_ville",
]

FEATURES_LABELS = {
    "score_besoin_digital":  "Besoin digital",
    "score_capacite_payer":  "Capacité payer",
    "score_reputation":      "Réputation",
    "score_joignabilite":    "Joignabilité",
    "score_secteur":         "Secteur",
    "score_ville":           "Ville",
    "nb_avis_norm":          "Nb avis",
    "note_norm":             "Note Google",
    "nlp_pos_norm":          "Avis positifs",
}


# ═══════════════════════════════════════════════════════════════════════════
# CHARGEMENT DES DONNÉES
# ═══════════════════════════════════════════════════════════════════════════

def load_clustered_leads() -> pd.DataFrame:
    """Charge les leads avec leurs clusters depuis PostgreSQL."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT
                    id, nom, secteur_detected, ville, score, priorite,
                    cluster_id, cluster_label,
                    score_besoin_digital, score_capacite_payer,
                    score_reputation, score_joignabilite,
                    score_secteur, score_ville,
                    nb_avis, note_moyenne, pct_avis_positif
                FROM leads
                WHERE cluster_id IS NOT NULL
                  AND score IS NOT NULL
                ORDER BY cluster_id, score DESC;
            """)
            df = pd.DataFrame([dict(r) for r in cur.fetchall()])

    print(f"✅ {len(df)} leads avec clusters chargés")
    print(f"   Clusters trouvés : {sorted(df['cluster_id'].unique())}")
    return df


def prepare_features(df: pd.DataFrame) -> tuple:
    """Prépare la matrice de features pour la PCA."""
    features = list(FEATURES_BASE)

    # Features optionnelles si disponibles
    if "nb_avis" in df.columns and df["nb_avis"].notna().any():
        df["nb_avis_norm"] = df["nb_avis"].fillna(0).clip(upper=500) / 500
        features.append("nb_avis_norm")

    if "note_moyenne" in df.columns and df["note_moyenne"].notna().any():
        df["note_norm"] = df["note_moyenne"].fillna(0) / 5.0
        features.append("note_norm")

    if "pct_avis_positif" in df.columns and df["pct_avis_positif"].notna().any():
        df["nlp_pos_norm"] = df["pct_avis_positif"].fillna(0) / 100.0
        features.append("nlp_pos_norm")

    # Garder seulement les features disponibles
    features = [f for f in features if f in df.columns]
    X = df[features].fillna(0).values

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    print(f"   Features utilisées ({len(features)}) : {', '.join(features)}")
    return X_scaled, features, df


# ═══════════════════════════════════════════════════════════════════════════
# PCA
# ═══════════════════════════════════════════════════════════════════════════

def run_pca(X_scaled: np.ndarray, n_components: int = None) -> tuple:
    """
    Applique la PCA sur la matrice de features.
    Retourne les coordonnées 2D, le modèle PCA, et les stats.
    """
    n_comp = n_components or min(X_scaled.shape[1], 6)
    pca = PCA(n_components=n_comp, random_state=42)
    X_pca = pca.fit_transform(X_scaled)

    var_ratio   = pca.explained_variance_ratio_
    var_cum     = np.cumsum(var_ratio)
    var_2d      = var_ratio[:2].sum()

    print(f"\n  📊 Résultats PCA")
    print(f"     Variance expliquée par PC1 : {var_ratio[0]*100:.1f}%")
    print(f"     Variance expliquée par PC2 : {var_ratio[1]*100:.1f}%")
    print(f"     Variance totale (2 axes)   : {var_2d*100:.1f}%")

    if var_2d >= 0.60:
        print(f"     ✅ Bonne représentation 2D (≥ 60%)")
    elif var_2d >= 0.45:
        print(f"     ⚠️  Représentation 2D acceptable ({var_2d*100:.1f}%)")
    else:
        print(f"     ⚠️  Représentation 2D limitée ({var_2d*100:.1f}%) — données complexes")

    return X_pca, pca, var_ratio, var_cum


# ═══════════════════════════════════════════════════════════════════════════
# GRAPHIQUES
# ═══════════════════════════════════════════════════════════════════════════

def plot_pca_full(df: pd.DataFrame, X_pca: np.ndarray,
                  pca: PCA, features: list,
                  var_ratio: np.ndarray, var_cum: np.ndarray) -> str:
    """
    Génère une figure complète avec 3 graphiques :
      - PCA scatter (principal)
      - Scree plot (variance expliquée)
      - Contributions des features (loadings)
    """
    clusters    = sorted(df["cluster_id"].unique())
    n_clusters  = len(clusters)
    color_map   = {c: CLUSTER_COLORS[i % len(CLUSTER_COLORS)]
                   for i, c in enumerate(clusters)}

    fig = plt.figure(figsize=(18, 7))
    fig.patch.set_facecolor("#F8F9FA")

    # Layout : PCA grande à gauche, 2 petits graphiques à droite
    gs = fig.add_gridspec(2, 3, width_ratios=[2, 1, 1],
                          hspace=0.4, wspace=0.35)
    ax_pca    = fig.add_subplot(gs[:, 0])   # Grande PCA
    ax_scree  = fig.add_subplot(gs[0, 1])   # Scree plot
    ax_load   = fig.add_subplot(gs[0, 2])   # Loadings PC1
    ax_stats  = fig.add_subplot(gs[1, 1:])  # Stats par cluster

    var_2d = var_ratio[:2].sum()

    # ── 1. PCA Scatter ─────────────────────────────────────────────────────
    ax_pca.set_facecolor("#FAFAFA")

    for cluster_id in clusters:
        mask   = df["cluster_id"] == cluster_id
        label  = df.loc[mask, "cluster_label"].iloc[0] \
                 if "cluster_label" in df.columns \
                 and df.loc[mask, "cluster_label"].notna().any() \
                 else f"Cluster {cluster_id}"
        color  = color_map[cluster_id]
        n_pts  = mask.sum()

        # Points avec transparence
        ax_pca.scatter(
            X_pca[mask, 0], X_pca[mask, 1],
            c=color, alpha=0.65, s=55,
            edgecolors="white", linewidths=0.6,
            label=f"{label} (n={n_pts})",
            zorder=3,
        )

        # Centroïde du cluster
        cx = X_pca[mask, 0].mean()
        cy = X_pca[mask, 1].mean()
        ax_pca.scatter(cx, cy, c=color, s=200, marker="*",
                       edgecolors="white", linewidths=1.5, zorder=5)
        ax_pca.annotate(
            f"C{cluster_id}",
            (cx, cy), fontsize=9, fontweight="bold",
            ha="center", va="bottom",
            color=color,
            xytext=(0, 10), textcoords="offset points",
        )

    # Ellipses de confiance (±1 std) pour chaque cluster
    for cluster_id in clusters:
        mask  = df["cluster_id"] == cluster_id
        color = color_map[cluster_id]
        pts   = X_pca[mask]
        if len(pts) < 3:
            continue
        cx, cy = pts[:, 0].mean(), pts[:, 1].mean()
        sx, sy = pts[:, 0].std(),  pts[:, 1].std()
        ellipse = matplotlib.patches.Ellipse(
            (cx, cy), width=2*sx, height=2*sy,
            fill=True, facecolor=to_rgba(color, 0.08),
            edgecolor=color, linewidth=1.2, linestyle="--", zorder=2,
        )
        ax_pca.add_patch(ellipse)

    ax_pca.axhline(0, color="#CCCCCC", linewidth=0.8, linestyle=":")
    ax_pca.axvline(0, color="#CCCCCC", linewidth=0.8, linestyle=":")
    ax_pca.set_xlabel(f"PC1 — {var_ratio[0]*100:.1f}% de variance",
                      fontsize=11, labelpad=8)
    ax_pca.set_ylabel(f"PC2 — {var_ratio[1]*100:.1f}% de variance",
                      fontsize=11, labelpad=8)
    ax_pca.set_title(
        f"Segmentation K-Means — Projection PCA 2D\n"
        f"({n_clusters} clusters · {len(df)} leads · "
        f"variance expliquée = {var_2d*100:.1f}%)",
        fontsize=12, fontweight="bold", pad=12
    )
    ax_pca.legend(loc="upper right", fontsize=8.5, framealpha=0.9,
                  edgecolor="#DDDDDD")
    ax_pca.grid(True, alpha=0.2, linestyle="--")

    # ── 2. Scree Plot ───────────────────────────────────────────────────────
    ax_scree.set_facecolor("#FAFAFA")
    n_comp = len(var_ratio)
    x_comp = np.arange(1, n_comp + 1)

    bars = ax_scree.bar(x_comp, var_ratio * 100,
                         color="#4A90D9", edgecolor="white", linewidth=0.8,
                         alpha=0.85, label="Variance par PC")
    # Barres PC1 et PC2 en couleur distincte
    bars[0].set_color("#E74C3C")
    if n_comp > 1:
        bars[1].set_color("#E67E22")

    ax_scree2 = ax_scree.twinx()
    ax_scree2.plot(x_comp, var_cum * 100, "k--o",
                   markersize=4, linewidth=1.5, label="Cumulé")
    ax_scree2.axhline(80, color="gray", linestyle=":", linewidth=1, alpha=0.7)
    ax_scree2.set_ylabel("Variance cumulée (%)", fontsize=8)
    ax_scree2.set_ylim(0, 110)

    for bar, val in zip(bars, var_ratio * 100):
        ax_scree.text(bar.get_x() + bar.get_width() / 2,
                      bar.get_height() + 0.5,
                      f"{val:.0f}%", ha="center", va="bottom", fontsize=7.5)

    ax_scree.set_xlabel("Composante principale", fontsize=9)
    ax_scree.set_ylabel("Variance expliquée (%)", fontsize=9)
    ax_scree.set_title("Variance par composante\n(Scree Plot)", fontsize=9,
                        fontweight="bold")
    ax_scree.set_xticks(x_comp)
    ax_scree.set_xticklabels([f"PC{i}" for i in x_comp], fontsize=7.5)

    # ── 3. Contributions des features (Loadings PC1 + PC2) ──────────────────
    ax_load.set_facecolor("#FAFAFA")
    loadings   = pca.components_[:2].T   # shape (n_features, 2)
    feat_labels = [FEATURES_LABELS.get(f, f) for f in features]

    # Trier par contribution à PC1
    order = np.argsort(np.abs(loadings[:, 0]))[::-1]
    sorted_labels   = [feat_labels[i] for i in order]
    sorted_pc1      = loadings[order, 0]
    sorted_pc2      = loadings[order, 1]

    y_pos = np.arange(len(sorted_labels))
    ax_load.barh(y_pos - 0.2, sorted_pc1, 0.35,
                  color="#E74C3C", alpha=0.8, label="PC1")
    ax_load.barh(y_pos + 0.2, sorted_pc2, 0.35,
                  color="#E67E22", alpha=0.8, label="PC2")

    ax_load.set_yticks(y_pos)
    ax_load.set_yticklabels(sorted_labels, fontsize=7.5)
    ax_load.axvline(0, color="black", linewidth=0.8)
    ax_load.set_xlabel("Loading (contribution)", fontsize=9)
    ax_load.set_title("Contribution des features\naux axes PCA", fontsize=9,
                       fontweight="bold")
    ax_load.legend(fontsize=7.5)
    ax_load.grid(True, axis="x", alpha=0.2)

    # ── 4. Stats par cluster ─────────────────────────────────────────────────
    ax_stats.set_facecolor("#FAFAFA")

    stats_data = df.groupby("cluster_id").agg(
        nb       =("score", "count"),
        score_moy=("score", "mean"),
        score_max=("score", "max"),
    ).reset_index()

    if "cluster_label" in df.columns:
        labels_map = df.groupby("cluster_id")["cluster_label"].first()
        stats_data["label"] = stats_data["cluster_id"].map(labels_map)
        stats_data["label"] = stats_data.apply(
            lambda r: r["label"] if pd.notna(r["label"])
            else f"Cluster {int(r['cluster_id'])}", axis=1
        )
    else:
        stats_data["label"] = stats_data["cluster_id"].apply(
            lambda x: f"Cluster {int(x)}")

    bar_colors_s = [color_map[c] for c in stats_data["cluster_id"]]
    x_pos = np.arange(len(stats_data))

    bars_s = ax_stats.bar(x_pos, stats_data["score_moy"],
                           color=bar_colors_s, edgecolor="white",
                           linewidth=0.8, alpha=0.85, width=0.5)
    ax_stats.errorbar(x_pos, stats_data["score_moy"],
                       yerr=df.groupby("cluster_id")["score"].std().values,
                       fmt="none", color="black", capsize=4, linewidth=1.5)

    for bar, row in zip(bars_s, stats_data.itertuples()):
        ax_stats.text(bar.get_x() + bar.get_width() / 2,
                       bar.get_height() + 1,
                       f"{row.score_moy:.0f}\n(n={row.nb})",
                       ha="center", va="bottom", fontsize=7.5, fontweight="bold")

    ax_stats.set_xticks(x_pos)
    ax_stats.set_xticklabels(stats_data["label"], fontsize=7.5, rotation=10)
    ax_stats.set_ylabel("Score moyen (/100)", fontsize=9)
    ax_stats.set_title("Score moyen par cluster\n(± écart-type)",
                        fontsize=9, fontweight="bold")
    ax_stats.set_ylim(0, 110)
    ax_stats.grid(True, axis="y", alpha=0.2)
    ax_stats.axhline(df["score"].mean(), color="black", linestyle="--",
                      linewidth=1, alpha=0.5,
                      label=f"Moyenne globale = {df['score'].mean():.0f}")
    ax_stats.legend(fontsize=7.5)

    # ── Titre global ─────────────────────────────────────────────────────────
    fig.suptitle(
        "Analyse PCA des Clusters K-Means — Pipeline de Scoring Leads",
        fontsize=13, fontweight="bold", y=1.01
    )

    path = OUTPUT_DIR / "pca_clusters.png"
    plt.savefig(path, dpi=150, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    plt.close()
    print(f"\n  📊 Figure PCA sauvegardée : {path}")
    return str(path)


# ═══════════════════════════════════════════════════════════════════════════
# RAPPORT TEXTUEL
# ═══════════════════════════════════════════════════════════════════════════

def print_pca_report(df: pd.DataFrame, X_pca: np.ndarray,
                     pca: PCA, features: list,
                     var_ratio: np.ndarray):
    """Affiche un rapport textuel complet de la PCA."""
    print("\n" + "═" * 65)
    print("  📋  RAPPORT PCA — INTERPRÉTATION")
    print("═" * 65)

    var_2d = var_ratio[:2].sum()
    print(f"\n  Variance expliquée par les 2 axes : {var_2d*100:.1f}%")

    # Interprétation automatique des axes
    loadings = pca.components_
    feat_labels = [FEATURES_LABELS.get(f, f) for f in features]

    print(f"\n  ── Axe PC1 — {var_ratio[0]*100:.1f}% ────────────────────────")
    top_pc1 = sorted(zip(feat_labels, loadings[0]),
                     key=lambda x: abs(x[1]), reverse=True)[:3]
    for feat, val in top_pc1:
        direction = "↑ positivement" if val > 0 else "↓ négativement"
        print(f"     {feat:22s} : {val:+.3f}  ({direction})")

    print(f"\n  ── Axe PC2 — {var_ratio[1]*100:.1f}% ────────────────────────")
    top_pc2 = sorted(zip(feat_labels, loadings[1]),
                     key=lambda x: abs(x[1]), reverse=True)[:3]
    for feat, val in top_pc2:
        direction = "↑ positivement" if val > 0 else "↓ négativement"
        print(f"     {feat:22s} : {val:+.3f}  ({direction})")

    # Profil de chaque cluster
    print(f"\n  ── Profil de chaque cluster ─────────────────────────")
    clusters = sorted(df["cluster_id"].unique())
    for cid in clusters:
        mask  = df["cluster_id"] == cid
        label = df.loc[mask, "cluster_label"].iloc[0] \
                if "cluster_label" in df.columns \
                and df.loc[mask, "cluster_label"].notna().any() \
                else f"Cluster {cid}"
        n     = mask.sum()
        score = df.loc[mask, "score"].mean()
        cx    = X_pca[mask.values, 0].mean()
        cy    = X_pca[mask.values, 1].mean()

        # Caractéristiques dominantes
        dims = ["score_besoin_digital", "score_capacite_payer",
                "score_reputation", "score_joignabilite"]
        top_dim = max(
            [(d, df.loc[mask, d].mean()) for d in dims if d in df.columns],
            key=lambda x: x[1]
        )

        print(f"\n  🔵 {label} (Cluster {cid})")
        print(f"     Leads : {n} | Score moyen : {score:.1f}/100")
        print(f"     Position PCA : PC1={cx:+.2f}, PC2={cy:+.2f}")
        print(f"     Dimension dominante : {FEATURES_LABELS.get(top_dim[0], top_dim[0])} ({top_dim[1]:.1f} pts)")


# ═══════════════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ═══════════════════════════════════════════════════════════════════════════

def run_pca_analysis():
    print("\n" + "═" * 65)
    print("  🔬  ANALYSE PCA DES CLUSTERS K-MEANS")
    print("═" * 65 + "\n")

    # 1. Charger les données
    df = load_clustered_leads()
    if df.empty:
        print("❌ Aucun lead avec cluster_id trouvé.")
        print("   Lance d'abord : python ml/clustering.py")
        return

    # 2. Préparer les features
    print("\n⚙️  Préparation des features…")
    X_scaled, features, df = prepare_features(df)

    # 3. PCA
    print("\n⚙️  Calcul de la PCA…")
    X_pca, pca, var_ratio, var_cum = run_pca(X_scaled)

    # 4. Rapport textuel
    print_pca_report(df, X_pca, pca, features, var_ratio)

    # 5. Graphiques
    print("\n⚙️  Génération des graphiques…")
    path = plot_pca_full(df, X_pca, pca, features, var_ratio, var_cum)

    print("\n✅ Analyse PCA terminée !")
    print(f"   Figure → {path}\n")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PCA des clusters K-Means")
    parser.add_argument("--save_only", action="store_true",
                        help="Sauvegarder sans afficher")
    args = parser.parse_args()
    run_pca_analysis()