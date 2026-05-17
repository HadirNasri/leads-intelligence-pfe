# ============================================================
# CLUSTERING COMPLET : Hiérarchique + K-Means + GMM
# Fichier : ml/clustering.py
# ============================================================

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')

from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans, AgglomerativeClustering
from sklearn.mixture import GaussianMixture
from sklearn.metrics import silhouette_score
from sklearn.decomposition import PCA
from scipy.cluster.hierarchy import dendrogram, linkage, fcluster

# ── Couleurs cohérentes avec le rapport ─────────────────────
COLORS = ['#028090', '#0A2342', '#F59E0B', '#10B981']

CLUSTER_LABELS = {
    0: "Cibles Premium",
    1: "Potentiel Élevé",
    2: "Potentiel Moyen",
    3: "Faible Priorité",
}


# ════════════════════════════════════════════════════════════
# 1. PRÉPARATION DES DONNÉES
# ════════════════════════════════════════════════════════════

def prepare_features(df: pd.DataFrame):
    features = [
        'score',
        'score_besoin_digital',
        'score_capacite_payer',
        'score_reputation',
        'score_joignabilite',
        'score_secteur',
        'score_ville',
    ]
    available = [f for f in features if f in df.columns]
    X = df[available].fillna(0).values
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)
    print(f"  Features utilisées : {available}")
    return X_scaled, scaler


# ════════════════════════════════════════════════════════════
# 2. CLUSTERING HIÉRARCHIQUE
# ════════════════════════════════════════════════════════════

def clustering_hierarchique(X_scaled: np.ndarray,
                             save_path: str = "data/clustering/dendrogramme.png"):
    print("\n══ Clustering Hiérarchique (Ward) ══")

    Z = linkage(X_scaled, method='ward', metric='euclidean')

    fig, ax = plt.subplots(figsize=(14, 6))
    threshold = 0.7 * max(Z[:, 2])

    dendrogram(
        Z,
        truncate_mode='lastp',
        p=50,
        leaf_rotation=45,
        leaf_font_size=9,
        show_contracted=True,
        color_threshold=threshold,
        ax=ax,
        above_threshold_color='#CBD5E1',
    )

    ax.axhline(y=threshold, color='#EF4444', linestyle='--',
               linewidth=1.5, label='Seuil de coupure → K=4')
    ax.set_title("Dendrogramme — Clustering Hiérarchique (Méthode de Ward)",
                 fontsize=13, fontweight='bold', pad=15)
    ax.set_xlabel("Établissements (groupes fusionnés)", fontsize=11)
    ax.set_ylabel("Distance de Ward", fontsize=11)
    ax.legend(fontsize=10)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)

    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"  ✅ Dendrogramme sauvegardé : {save_path}")

    return Z


def determiner_k_hierarchique(Z: np.ndarray, k_max: int = 8) -> int:
    last_merges = Z[-k_max:, 2]
    accelerations = np.diff(last_merges, 2)
    k_optimal = int(accelerations.argmax() + 2)
    print(f"  📊 K optimal (dendrogramme) : {k_optimal}")
    return k_optimal


# ════════════════════════════════════════════════════════════
# 3. MÉTHODE DU COUDE + SILHOUETTE
# ════════════════════════════════════════════════════════════

def elbow_silhouette(X_scaled: np.ndarray,
                     k_range: range = range(2, 9),
                     save_path: str = "data/clustering/elbow_silhouette.png") -> int:
    print("\n══ Méthode du coude + Silhouette ══")

    inertias, silhouettes = [], []

    for k in k_range:
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(X_scaled)
        inertias.append(km.inertia_)
        sil = silhouette_score(X_scaled, labels)
        silhouettes.append(sil)
        print(f"  K={k} | Inertie={km.inertia_:.1f} | Silhouette={sil:.4f}")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))

    ax1.plot(list(k_range), inertias, 'o-', color='#028090',
             linewidth=2, markersize=7)
    ax1.axvline(x=4, color='#EF4444', linestyle='--',
                linewidth=1.5, label='K=4 retenu')
    ax1.set_title("Méthode du coude", fontsize=12, fontweight='bold')
    ax1.set_xlabel("Nombre de clusters K", fontsize=11)
    ax1.set_ylabel("Inertie intra-cluster", fontsize=11)
    ax1.legend(fontsize=10)
    ax1.spines['top'].set_visible(False)
    ax1.spines['right'].set_visible(False)

    ax2.bar(list(k_range), silhouettes, color='#0A2342', alpha=0.8)
    best_k = list(k_range)[silhouettes.index(max(silhouettes))]
    ax2.axvline(x=best_k, color='#EF4444', linestyle='--',
                linewidth=1.5, label=f'K={best_k} optimal')
    ax2.set_title("Score de silhouette", fontsize=12, fontweight='bold')
    ax2.set_xlabel("Nombre de clusters K", fontsize=11)
    ax2.set_ylabel("Score de silhouette", fontsize=11)
    ax2.legend(fontsize=10)
    ax2.spines['top'].set_visible(False)
    ax2.spines['right'].set_visible(False)

    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"  ✅ Coude/Silhouette sauvegardé : {save_path}")

    return best_k


# ════════════════════════════════════════════════════════════
# 4. K-MEANS FINAL
# ════════════════════════════════════════════════════════════

def kmeans_final(X_scaled: np.ndarray,
                 df: pd.DataFrame,
                 k: int = 4,
                 save_path: str = "data/clustering/cluster_profiles.png") -> pd.DataFrame:
    print(f"\n══ K-Means Final (K={k}) ══")

    km = KMeans(n_clusters=k, random_state=42, n_init=10)
    df = df.copy()
    df['cluster_id_kmeans'] = km.fit_predict(X_scaled)

    sil = silhouette_score(X_scaled, df['cluster_id_kmeans'])
    print(f"  Silhouette K-Means : {sil:.4f}")

    # Labels métier selon score moyen
    cluster_scores = df.groupby('cluster_id_kmeans')['score'].mean().sort_values(ascending=False)
    label_map = {cid: list(CLUSTER_LABELS.values())[i]
                 for i, cid in enumerate(cluster_scores.index)}
    df['cluster_label'] = df['cluster_id_kmeans'].map(label_map)

    # Résumé
    summary = df.groupby('cluster_label').agg(
        nb_leads=('score', 'count'),
        score_moyen=('score', 'mean'),
        score_min=('score', 'min'),
        score_max=('score', 'max'),
    ).round(1)
    print("\n  Profils des clusters :")
    print(summary.to_string())

    return df, km, sil


# ════════════════════════════════════════════════════════════
# 5. GAUSSIAN MIXTURE MODELS (GMM)
# ════════════════════════════════════════════════════════════

def gmm_clustering(X_scaled: np.ndarray,
                   df: pd.DataFrame,
                   k: int = 4,
                   save_path_bic: str = "data/clustering/gmm_bic_aic.png",
                   save_path_proba: str = "data/clustering/gmm_probabilites.png"):
    """
    Applique GMM avec sélection de K par BIC/AIC.
    Retourne le DataFrame enrichi avec probabilités d'appartenance.
    """
    print(f"\n══ Gaussian Mixture Models (K={k}) ══")

    df = df.copy()

    # ── Sélection de K par BIC et AIC ───────────────────────
    k_range = range(2, 9)
    bic_scores, aic_scores = [], []

    for k_test in k_range:
        gmm_test = GaussianMixture(n_components=k_test,
                                   covariance_type='full',
                                   random_state=42,
                                   n_init=5)
        gmm_test.fit(X_scaled)
        bic_scores.append(gmm_test.bic(X_scaled))
        aic_scores.append(gmm_test.aic(X_scaled))
        print(f"  K={k_test} | BIC={gmm_test.bic(X_scaled):.1f} | AIC={gmm_test.aic(X_scaled):.1f}")

    best_k_bic = list(k_range)[bic_scores.index(min(bic_scores))]
    best_k_aic = list(k_range)[aic_scores.index(min(aic_scores))]
    print(f"\n  K optimal BIC : {best_k_bic}")
    print(f"  K optimal AIC : {best_k_aic}")

    # ── Visualisation BIC / AIC ──────────────────────────────
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(list(k_range), bic_scores, 'o-', color='#028090',
            linewidth=2, markersize=7, label='BIC')
    ax.plot(list(k_range), aic_scores, 's--', color='#F59E0B',
            linewidth=2, markersize=7, label='AIC')
    ax.axvline(x=k, color='#EF4444', linestyle='--',
               linewidth=1.5, label=f'K={k} retenu')
    ax.set_title("GMM — Sélection de K par BIC et AIC",
                 fontsize=12, fontweight='bold')
    ax.set_xlabel("Nombre de composantes K", fontsize=11)
    ax.set_ylabel("Score (plus bas = meilleur)", fontsize=11)
    ax.legend(fontsize=10)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    plt.tight_layout()
    plt.savefig(save_path_bic, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"  ✅ BIC/AIC sauvegardé : {save_path_bic}")

    # ── GMM final avec K retenu ──────────────────────────────
    gmm = GaussianMixture(n_components=k,
                          covariance_type='full',
                          random_state=42,
                          n_init=5)
    gmm.fit(X_scaled)

    # Labels et probabilités
    df['cluster_id_gmm'] = gmm.predict(X_scaled)
    proba_matrix = gmm.predict_proba(X_scaled)

    # Ajouter probabilités par cluster
    for i in range(k):
        df[f'proba_cluster_{i}'] = proba_matrix[:, i].round(3)

    # Probabilité maximale (confiance)
    df['gmm_confiance'] = proba_matrix.max(axis=1).round(3)

    # Silhouette GMM
    sil_gmm = silhouette_score(X_scaled, df['cluster_id_gmm'])
    print(f"  Silhouette GMM : {sil_gmm:.4f}")
    print(f"  Confiance moyenne : {df['gmm_confiance'].mean():.3f}")

    # ── Visualisation des probabilités ──────────────────────
    _plot_gmm_probabilites(df, k, save_path_proba)

    return df, gmm, sil_gmm


def _plot_gmm_probabilites(df: pd.DataFrame,
                            k: int,
                            save_path: str):
    """Histogramme des probabilités d'appartenance GMM."""
    fig, axes = plt.subplots(1, k, figsize=(4 * k, 4))

    if k == 1:
        axes = [axes]

    for i, ax in enumerate(axes):
        col = f'proba_cluster_{i}'
        if col in df.columns:
            ax.hist(df[col], bins=20,
                    color=COLORS[i % len(COLORS)],
                    alpha=0.8, edgecolor='white')
            ax.set_title(f"Cluster {i+1}\n(p̄={df[col].mean():.2f})",
                         fontsize=10, fontweight='bold',
                         color=COLORS[i % len(COLORS)])
            ax.set_xlabel("Probabilité d'appartenance", fontsize=9)
            ax.set_ylabel("Nombre de leads", fontsize=9)
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)

    plt.suptitle("GMM — Distribution des probabilités d'appartenance par cluster",
                 fontsize=12, fontweight='bold')
    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"  ✅ Probabilités GMM sauvegardées : {save_path}")


# ════════════════════════════════════════════════════════════
# 6. COMPARAISON DES 3 ALGORITHMES
# ════════════════════════════════════════════════════════════

def comparer_3_algorithmes(X_scaled: np.ndarray,
                            df: pd.DataFrame,
                            k: int = 4,
                            save_path: str = "data/clustering/comparaison_3_algos.png"):
    """
    Compare visuellement les 3 algorithmes sur projection PCA.
    """
    print("\n══ Comparaison des 3 algorithmes ══")

    # PCA
    pca = PCA(n_components=2, random_state=42)
    X_pca = pca.fit_transform(X_scaled)
    var_exp = pca.explained_variance_ratio_

    # Labels hiérarchique
    Z = linkage(X_scaled, method='ward')
    labels_hier = fcluster(Z, k, criterion='maxclust') - 1

    # Labels K-Means
    km = KMeans(n_clusters=k, random_state=42, n_init=10)
    labels_km = km.fit_predict(X_scaled)

    # Labels GMM
    gmm = GaussianMixture(n_components=k, random_state=42, n_init=5)
    labels_gmm = gmm.fit_predict(X_scaled)

    # Silhouettes
    sil_hier = silhouette_score(X_scaled, labels_hier)
    sil_km   = silhouette_score(X_scaled, labels_km)
    sil_gmm  = silhouette_score(X_scaled, labels_gmm)

    print(f"  Silhouette Hiérarchique : {sil_hier:.4f}")
    print(f"  Silhouette K-Means      : {sil_km:.4f}")
    print(f"  Silhouette GMM          : {sil_gmm:.4f}")

    # ── Visualisation ────────────────────────────────────────
    fig, axes = plt.subplots(1, 3, figsize=(18, 5))

    configs = [
        (axes[0], labels_hier, f"Clustering Hiérarchique\nSilhouette = {sil_hier:.4f}"),
        (axes[1], labels_km,   f"K-Means (K={k})\nSilhouette = {sil_km:.4f}"),
        (axes[2], labels_gmm,  f"GMM (K={k})\nSilhouette = {sil_gmm:.4f}"),
    ]

    for ax, labels, title in configs:
        for c_id in range(k):
            mask = labels == c_id
            ax.scatter(
                X_pca[mask, 0], X_pca[mask, 1],
                c=COLORS[c_id % len(COLORS)],
                s=40, alpha=0.7,
                label=f"Cluster {c_id + 1}"
            )
        ax.set_title(title, fontsize=11, fontweight='bold')
        ax.set_xlabel(f"PC1 ({var_exp[0]*100:.1f}%)", fontsize=10)
        ax.set_ylabel(f"PC2 ({var_exp[1]*100:.1f}%)", fontsize=10)
        ax.legend(fontsize=8)
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)

    plt.suptitle(
        "Comparaison des 3 algorithmes de clustering (projection PCA 2D)",
        fontsize=13, fontweight='bold'
    )
    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"  ✅ Comparaison sauvegardée : {save_path}")

    # Tableau récapitulatif
    print("\n  ┌─────────────────────┬────────────┬──────────────┬─────────────┐")
    print("  │ Algorithme          │ Silhouette │ Probabilités │ Scalabilité │")
    print("  ├─────────────────────┼────────────┼──────────────┼─────────────┤")
    print(f"  │ Hiérarchique (Ward) │   {sil_hier:.4f}  │      ❌      │   Faible    │")
    print(f"  │ K-Means ✅          │   {sil_km:.4f}  │      ❌      │   Élevée    │")
    print(f"  │ GMM                 │   {sil_gmm:.4f}  │      ✅      │   Moyenne   │")
    print("  └─────────────────────┴────────────┴──────────────┴─────────────┘")

    return sil_hier, sil_km, sil_gmm


# ════════════════════════════════════════════════════════════
# 7. PIPELINE COMPLET
# ════════════════════════════════════════════════════════════

def run_clustering_pipeline(df: pd.DataFrame) -> pd.DataFrame:
    print("\n" + "="*60)
    print("  PIPELINE CLUSTERING — Hiérarchique + K-Means + GMM")
    print("="*60)

    # 1. Features
    X_scaled, _ = prepare_features(df)

    # 2. Hiérarchique → K optimal
    Z = clustering_hierarchique(X_scaled)
    k_hier = determiner_k_hierarchique(Z)

    # 3. Coude + Silhouette → confirmation K
    k_elbow = elbow_silhouette(X_scaled)

    # K final
    k_final = 4
    print(f"\n  ✅ K final retenu : {k_final}")
    print(f"     Hiérarchique → K={k_hier} | Silhouette → K={k_elbow}")

    # 4. K-Means final
    df, km, sil_km = kmeans_final(X_scaled, df, k=k_final)

    # 5. GMM
    df, gmm, sil_gmm = gmm_clustering(X_scaled, df, k=k_final)

    # 6. Comparaison 3 algorithmes
    sil_hier, sil_km, sil_gmm = comparer_3_algorithmes(X_scaled, df, k=k_final)

    # Résultat final : garder K-Means comme référence
    df['cluster_id']    = df['cluster_id_kmeans']

    print("\n" + "="*60)
    print("  RÉSULTATS FINAUX")
    print("="*60)
    print(f"  Silhouette Hiérarchique : {sil_hier:.4f}")
    print(f"  Silhouette K-Means      : {sil_km:.4f}")
    print(f"  Silhouette GMM          : {sil_gmm:.4f}")
    print(f"  Algorithme retenu       : K-Means (K={k_final})")
    print(f"  Confiance GMM moyenne   : {df['gmm_confiance'].mean():.3f}")
    print("="*60)

    return df


# ════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import psycopg2
    from psycopg2.extras import RealDictCursor
    from dotenv import load_dotenv
    import os

    load_dotenv()

    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        dbname=os.getenv("DB_NAME", "leads_db"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", ""),
    )

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM leads WHERE score IS NOT NULL;")
        df = pd.DataFrame(cur.fetchall())

    conn.close()
    print(f"  Dataset chargé : {len(df)} leads")

    df = run_clustering_pipeline(df)
    print(f"\n  ✅ Pipeline terminé — {len(df)} leads segmentés")