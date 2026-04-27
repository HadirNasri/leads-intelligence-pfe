"""
validate_scoring.py — Validation et visualisation du scoring engine
À coller à la fin de scoring_engine.py, et appeler depuis run_scoring_pipeline()
"""

import scipy.stats as stats
import matplotlib
matplotlib.use("Agg")  # Pas besoin d'affichage graphique (mode serveur)
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent.parent / "data" / "validation"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ═══════════════════════════════════════════════════════════════════════════
# 1. SCORE DE CONFIANCE
# ═══════════════════════════════════════════════════════════════════════════

def compute_confidence(row) -> float:
    """
    Score de confiance (0-100%) : mesure combien de dimensions
    ont pu être calculées avec des données réelles.
    Un lead avec confidence=40% a beaucoup de données manquantes.
    """
    checks = [
        row.get("site_web") is not None and str(row.get("site_web", "")).strip() != "",
        row.get("nb_avis") is not None,
        row.get("note_moyenne") is not None,
        row.get("telephone") is not None and str(row.get("telephone", "")).strip() != "",
        row.get("pct_avis_positif") is not None,
    ]
    return round(sum(checks) / len(checks) * 100, 0)


# ═══════════════════════════════════════════════════════════════════════════
# 2. VALIDATION STATISTIQUE
# ═══════════════════════════════════════════════════════════════════════════

def validate_scoring(df) -> dict:
    """
    Validation complète du scoring :
    - Distribution des scores
    - Corrélations avec des signaux externes
    - Part de chaque dimension dans le score total
    - Détection d'anomalies (scores à 0 ou 100)
    """
    import pandas as pd

    print("\n" + "═" * 65)
    print("  🔬  VALIDATION DU SCORING")
    print("═" * 65)

    results = {}

    # ── 1. Distribution générale ────────────────────────────────────────────
    q1   = df['score'].quantile(0.25)
    med  = df['score'].median()
    q3   = df['score'].quantile(0.75)
    iqr  = q3 - q1
    std  = df['score'].std()

    print(f"\n  📊 Distribution des scores")
    print(f"     Min      : {df['score'].min():.1f}")
    print(f"     Q1       : {q1:.1f}")
    print(f"     Médiane  : {med:.1f}")
    print(f"     Moyenne  : {df['score'].mean():.1f}")
    print(f"     Q3       : {q3:.1f}")
    print(f"     Max      : {df['score'].max():.1f}")
    print(f"     Écart-type: {std:.1f}  (> 15 = bonne dispersion)")

    # Alerte si distribution trop concentrée
    if std < 10:
        print(f"  ⚠️  Écart-type faible ({std:.1f}) → scores trop groupés, peu discriminants")
    else:
        print(f"  ✅ Bonne dispersion des scores (std={std:.1f})")

    results['q1'], results['median'], results['q3'], results['std'] = q1, med, q3, std

    # ── 2. Anomalies extrêmes ───────────────────────────────────────────────
    zeros    = (df['score'] == 0).sum()
    perfects = (df['score'] == 100).sum()
    print(f"\n  🔍 Anomalies")
    print(f"     Leads avec score = 0   : {zeros}")
    print(f"     Leads avec score = 100 : {perfects}")
    if zeros > 0:
        print(f"  ⚠️  {zeros} leads ont un score nul → données manquantes ou erreur")
    if perfects > 0:
        print(f"  ⚠️  {perfects} leads ont un score parfait → vérifier le barème")

    # ── 3. Corrélations avec signaux externes ───────────────────────────────
    print(f"\n  📈 Corrélations (validation externe)")

    corr_results = {}

    # Score vs Note Google
    mask = df['note_moyenne'].notna() & df['score'].notna()
    if mask.sum() > 5:
        corr, pval = stats.spearmanr(df.loc[mask, 'score'],
                                      df.loc[mask, 'note_moyenne'])
        sig = "✅ significatif" if pval < 0.05 else "⚠️  non significatif"
        print(f"     Score ↔ Note Google    : r={corr:+.3f}  p={pval:.4f}  {sig}")
        corr_results['note'] = (corr, pval)
    else:
        print(f"     Score ↔ Note Google    : ⚠️  pas assez de données ({mask.sum()} leads)")

    # Score vs Nb avis
    mask2 = df['nb_avis'].notna() & df['score'].notna()
    if mask2.sum() > 5:
        corr2, pval2 = stats.spearmanr(df.loc[mask2, 'score'],
                                        df.loc[mask2, 'nb_avis'])
        sig2 = "✅ significatif" if pval2 < 0.05 else "⚠️  non significatif"
        print(f"     Score ↔ Nb avis        : r={corr2:+.3f}  p={pval2:.4f}  {sig2}")
        corr_results['nb_avis'] = (corr2, pval2)

    # Score vs % avis positifs (NLP)
    if 'pct_avis_positif' in df.columns:
        mask3 = df['pct_avis_positif'].notna() & df['score'].notna()
        if mask3.sum() > 5:
            corr3, pval3 = stats.spearmanr(df.loc[mask3, 'score'],
                                            df.loc[mask3, 'pct_avis_positif'])
            sig3 = "✅ significatif" if pval3 < 0.05 else "⚠️  non significatif"
            print(f"     Score ↔ % avis positif : r={corr3:+.3f}  p={pval3:.4f}  {sig3}")
            corr_results['nlp_pos'] = (corr3, pval3)

    results['correlations'] = corr_results

    # ── 4. Part de chaque dimension dans le score total ─────────────────────
    print(f"\n  ⚖️  Contribution de chaque dimension au score total")
    dims = [
        ("score_besoin_digital",  "Besoin digital",   30),
        ("score_capacite_payer",  "Capacité à payer", 25),
        ("score_reputation",      "Réputation",        15),
        ("score_joignabilite",    "Joignabilité",      10),
        ("score_secteur",         "Secteur",           10),
        ("score_ville",           "Ville",             10),
        ("bonus_strat",           "Bonus strat.",       5),
        ("bonus_nlp_pos",         "Bonus NLP +",        3),
        ("malus_nlp_neg",         "Malus NLP -",       -5),
        ("malus_social",          "Malus social",      -2),
    ]

    total_raw_sum = df['score_raw'].sum()
    dim_contributions = {}

    for col, label, max_pts in dims:
        if col in df.columns:
            col_sum  = df[col].abs().sum()
            pct      = col_sum / total_raw_sum * 100 if total_raw_sum > 0 else 0
            moy      = df[col].mean()
            print(f"     {label:22s}: moy={moy:+5.1f} pts  | contribution={pct:4.1f}%  (max={max_pts:+d})")
            dim_contributions[label] = pct

    results['dim_contributions'] = dim_contributions

    # ── 5. Confiance des scores ──────────────────────────────────────────────
    df['confidence'] = df.apply(compute_confidence, axis=1)
    conf_mean = df['confidence'].mean()
    low_conf  = (df['confidence'] < 60).sum()
    print(f"\n  🎯 Score de confiance moyen : {conf_mean:.0f}%")
    if low_conf > 0:
        print(f"  ⚠️  {low_conf} leads avec confiance < 60% (données insuffisantes)")
    else:
        print(f"  ✅ Tous les leads ont suffisamment de données")

    results['confidence_mean'] = conf_mean
    results['low_confidence_count'] = low_conf

    return results, df


# ═══════════════════════════════════════════════════════════════════════════
# 3. VISUALISATIONS
# ═══════════════════════════════════════════════════════════════════════════

def plot_all(df, results: dict):
    """Génère 4 graphiques de validation en une seule figure."""

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle("Validation du Scoring Engine — Leads Pipeline",
                 fontsize=14, fontweight='bold', y=1.01)

    COLORS = {
        "Haute":   "#E74C3C",
        "Moyenne": "#F39C12",
        "Faible":  "#2ECC71",
        "bar":     "#4A90D9",
        "accent":  "#8E44AD",
    }

    # ── Graphique 1 : Distribution des scores (histogramme) ─────────────────
    ax1 = axes[0, 0]
    n, bins, patches = ax1.hist(df['score'], bins=20, color=COLORS["bar"],
                                 edgecolor='white', linewidth=0.8)

    # Colorier les barres selon la priorité
    for patch, left in zip(patches, bins):
        if left >= 70:
            patch.set_facecolor(COLORS["Haute"])
        elif left >= 40:
            patch.set_facecolor(COLORS["Moyenne"])
        else:
            patch.set_facecolor(COLORS["Faible"])

    ax1.axvline(df['score'].mean(), color='black', linestyle='--',
                linewidth=1.5, label=f"Moyenne = {df['score'].mean():.1f}")
    ax1.axvline(df['score'].median(), color='gray', linestyle=':',
                linewidth=1.5, label=f"Médiane = {df['score'].median():.1f}")

    # Zones de priorité
    ax1.axvspan(0,  40, alpha=0.05, color=COLORS["Faible"])
    ax1.axvspan(40, 70, alpha=0.05, color=COLORS["Moyenne"])
    ax1.axvspan(70, 100, alpha=0.05, color=COLORS["Haute"])

    legend_patches = [
        mpatches.Patch(color=COLORS["Haute"],   label=f"Haute (≥70)"),
        mpatches.Patch(color=COLORS["Moyenne"], label=f"Moyenne (40-70)"),
        mpatches.Patch(color=COLORS["Faible"],  label=f"Faible (<40)"),
    ]
    ax1.legend(handles=legend_patches + [
        plt.Line2D([0], [0], color='black', linestyle='--',
                   label=f"Moyenne={df['score'].mean():.1f}"),
    ], fontsize=8)
    ax1.set_xlabel("Score (/100)")
    ax1.set_ylabel("Nombre de leads")
    ax1.set_title("Distribution des scores", fontweight='bold')
    ax1.set_xlim(0, 100)

    # ── Graphique 2 : Poids des dimensions ──────────────────────────────────
    ax2 = axes[0, 1]
    dims_labels = [
        "Besoin digital\n(max 30)",
        "Capacité payer\n(max 25)",
        "Réputation\n(max 15)",
        "Joignabilité\n(max 10)",
        "Secteur\n(max 10)",
        "Ville\n(max 10)",
        "Bonus NLP\n(max 8)",
    ]
    dims_cols = [
        "score_besoin_digital", "score_capacite_payer", "score_reputation",
        "score_joignabilite", "score_secteur", "score_ville", "bonus_nlp_pos",
    ]
    dims_max = [30, 25, 15, 10, 10, 10, 8]

    moyennes  = [df[c].mean() if c in df.columns else 0 for c in dims_cols]
    bar_colors = [COLORS["bar"]] * len(dims_labels)

    bars = ax2.barh(dims_labels, dims_max, color='#DDEEFF',
                    edgecolor='#AACCEE', linewidth=0.8, label="Max possible")
    bars2 = ax2.barh(dims_labels, moyennes, color=bar_colors,
                     edgecolor='white', linewidth=0.8, label="Moyenne réelle")

    for bar, val in zip(bars2, moyennes):
        ax2.text(bar.get_width() + 0.3, bar.get_y() + bar.get_height() / 2,
                 f"{val:.1f}", va='center', fontsize=8, color='#333')

    ax2.set_xlabel("Points")
    ax2.set_title("Poids des dimensions\n(bleu clair = max, bleu foncé = moyenne réelle)",
                  fontweight='bold')
    ax2.legend(fontsize=8)

    # ── Graphique 3 : Score vs Note Google (scatter) ─────────────────────────
    ax3 = axes[1, 0]
    mask = df['note_moyenne'].notna() & df['score'].notna()

    if mask.sum() > 3:
        colors_scatter = df.loc[mask, 'priorite'].map(COLORS).fillna('#999')
        ax3.scatter(df.loc[mask, 'note_moyenne'], df.loc[mask, 'score'],
                    c=colors_scatter, alpha=0.6, edgecolors='white',
                    linewidth=0.5, s=50)

        # Droite de tendance
        x = df.loc[mask, 'note_moyenne'].values
        y = df.loc[mask, 'score'].values
        z = np.polyfit(x, y, 1)
        p = np.poly1d(z)
        x_line = np.linspace(x.min(), x.max(), 100)
        ax3.plot(x_line, p(x_line), "k--", linewidth=1.5, alpha=0.7)

        corr, pval = stats.spearmanr(x, y)
        ax3.set_title(f"Score vs Note Google\n(Spearman r={corr:.2f}, p={pval:.3f})",
                      fontweight='bold')
    else:
        ax3.text(0.5, 0.5, "Pas assez de données\npour ce graphique",
                 ha='center', va='center', transform=ax3.transAxes, fontsize=11)
        ax3.set_title("Score vs Note Google", fontweight='bold')

    ax3.set_xlabel("Note Google (/5)")
    ax3.set_ylabel("Score (/100)")
    ax3.set_xlim(1, 5)
    ax3.set_ylim(0, 100)

    legend_sc = [
        mpatches.Patch(color=COLORS["Haute"],   label="Haute"),
        mpatches.Patch(color=COLORS["Moyenne"], label="Moyenne"),
        mpatches.Patch(color=COLORS["Faible"],  label="Faible"),
    ]
    ax3.legend(handles=legend_sc, fontsize=8, title="Priorité")

    # ── Graphique 4 : Score moyen par secteur ────────────────────────────────
    ax4 = axes[1, 1]

    if 'secteur_detected' in df.columns:
        sect_stats = (
            df.groupby('secteur_detected')['score']
            .agg(['mean', 'count'])
            .query('count >= 2')         # Garder seulement secteurs avec ≥2 leads
            .sort_values('mean', ascending=True)
            .tail(12)                    # Top 12 secteurs
        )

        bar_cols = [
            COLORS["Haute"] if m >= 70
            else COLORS["Moyenne"] if m >= 40
            else COLORS["Faible"]
            for m in sect_stats['mean']
        ]

        bars_s = ax4.barh(sect_stats.index, sect_stats['mean'],
                           color=bar_cols, edgecolor='white', linewidth=0.8)

        for bar, (_, row_s) in zip(bars_s, sect_stats.iterrows()):
            ax4.text(bar.get_width() + 0.5,
                     bar.get_y() + bar.get_height() / 2,
                     f"{row_s['mean']:.0f}  (n={int(row_s['count'])})",
                     va='center', fontsize=7.5)

        ax4.axvline(df['score'].mean(), color='black', linestyle='--',
                    linewidth=1, alpha=0.6, label=f"Moyenne globale={df['score'].mean():.1f}")
        ax4.set_xlabel("Score moyen (/100)")
        ax4.set_title("Score moyen par secteur", fontweight='bold')
        ax4.set_xlim(0, 110)
        ax4.legend(fontsize=8)
    else:
        ax4.text(0.5, 0.5, "Colonne secteur_detected\nnon disponible",
                 ha='center', va='center', transform=ax4.transAxes, fontsize=11)
        ax4.set_title("Score moyen par secteur", fontweight='bold')

    plt.tight_layout()
    path = OUTPUT_DIR / "scoring_validation.png"
    plt.savefig(path, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"\n  📊 Graphiques sauvegardés : {path}")
    return path


# ═══════════════════════════════════════════════════════════════════════════
# 4. RAPPORT TEXTUEL EXPORTABLE
# ═══════════════════════════════════════════════════════════════════════════

def export_validation_report(df, results: dict):
    """Exporte un rapport texte de validation."""
    from datetime import datetime

    path = OUTPUT_DIR / f"rapport_validation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

    with open(path, "w", encoding="utf-8") as f:
        f.write("=" * 65 + "\n")
        f.write("  RAPPORT DE VALIDATION — SCORING ENGINE\n")
        f.write(f"  Généré le : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("=" * 65 + "\n\n")

        f.write(f"LEADS ANALYSÉS : {len(df)}\n\n")

        f.write("DISTRIBUTION DES SCORES\n")
        f.write(f"  Minimum    : {df['score'].min():.1f}\n")
        f.write(f"  Q1         : {results['q1']:.1f}\n")
        f.write(f"  Médiane    : {results['median']:.1f}\n")
        f.write(f"  Moyenne    : {df['score'].mean():.1f}\n")
        f.write(f"  Q3         : {results['q3']:.1f}\n")
        f.write(f"  Maximum    : {df['score'].max():.1f}\n")
        f.write(f"  Écart-type : {results['std']:.1f}\n\n")

        f.write("RÉPARTITION PAR PRIORITÉ\n")
        for p in ['Haute', 'Moyenne', 'Faible']:
            n = (df['priorite'] == p).sum()
            pct = n / len(df) * 100
            f.write(f"  {p:8s} : {n:4d} leads ({pct:.1f}%)\n")

        f.write("\nCORRÉLATIONS\n")
        for key, (r, p) in results.get('correlations', {}).items():
            sig = "significatif" if p < 0.05 else "non significatif"
            f.write(f"  {key:15s} : r={r:+.3f}  p={p:.4f}  ({sig})\n")

        f.write(f"\nCONFIANCE DES DONNÉES\n")
        f.write(f"  Confiance moyenne      : {results.get('confidence_mean', 0):.0f}%\n")
        f.write(f"  Leads < 60% confiance  : {results.get('low_confidence_count', 0)}\n")

    print(f"  📄 Rapport texte exporté : {path}")
    return path


# ═══════════════════════════════════════════════════════════════════════════
# 5. POINT D'ENTRÉE — À APPELER DEPUIS run_scoring_pipeline()
# ═══════════════════════════════════════════════════════════════════════════

def run_full_validation(df):
    """
    Appelle toutes les validations et génère les graphiques.
    À ajouter à la fin de run_scoring_pipeline() :

        from validate_scoring import run_full_validation
        df = run_full_validation(df)

    """
    results, df = validate_scoring(df)
    plot_all(df, results)
    export_validation_report(df, results)

    print("\n✅ Validation complète terminée !")
    print(f"   Graphiques + rapport → {OUTPUT_DIR}\n")
    return df


# ── Test standalone ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    # Test avec données synthétiques si pas de DB disponible
    import pandas as pd
    import numpy as np

    print("🧪 Test avec données synthétiques…")
    np.random.seed(42)
    n = 80

    df_test = pd.DataFrame({
        "id":                   range(n),
        "nom":                  [f"Lead {i}" for i in range(n)],
        "score":                np.random.beta(2, 3, n) * 100,
        "score_raw":            np.random.uniform(10, 90, n),
        "priorite":             np.random.choice(["Haute", "Moyenne", "Faible"],
                                                  n, p=[0.2, 0.4, 0.4]),
        "note_moyenne":         np.random.uniform(2.5, 5.0, n),
        "nb_avis":              np.random.randint(1, 300, n),
        "secteur_detected":     np.random.choice(
            ["restaurant", "hotel", "clinique", "salle_sport", "boutique_mode"],
            n),
        "site_web":             [None if i % 4 == 0 else f"http://site{i}.com"
                                 for i in range(n)],
        "telephone":            [f"+216{np.random.randint(10000000,99999999)}"
                                 for _ in range(n)],
        "pct_avis_positif":     np.random.uniform(40, 100, n),
        "pct_avis_negatif":     np.random.uniform(0, 40, n),
        "score_besoin_digital": np.random.choice([0, 15, 28, 30], n),
        "score_capacite_payer": np.random.choice([5, 12, 20, 25], n),
        "score_reputation":     np.random.choice([0, 5, 10, 15], n),
        "score_joignabilite":   np.random.choice([0, 6, 10], n),
        "score_secteur":        np.random.choice([3, 5, 7, 8, 10], n),
        "score_ville":          np.random.choice([0, 10], n),
        "bonus_strat":          np.random.choice([0, 5], n, p=[0.8, 0.2]),
        "bonus_nlp_pos":        np.random.choice([0, 3], n, p=[0.7, 0.3]),
        "malus_nlp_neg":        np.random.choice([0, -5], n, p=[0.85, 0.15]),
        "malus_social":         np.random.choice([0, -2], n, p=[0.7, 0.3]),
    })

    run_full_validation(df_test)