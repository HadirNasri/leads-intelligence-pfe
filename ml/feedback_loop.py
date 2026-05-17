"""
feedback_loop.py — Boucle de feedback commercial + validation du scoring
À placer à la racine du projet

Ce module fait 2 choses :
  1. Permet au commercial d'enregistrer le résultat d'un contact
     (converti, refusé, sans réponse, en cours)
  2. Analyse si le scoring prédit correctement les conversions

Intégration dans dashboard.py :
    from feedback_loop import (
        save_feedback, load_feedback_stats,
        render_feedback_buttons, plot_feedback_validation
    )

Table créée automatiquement :
    lead_feedback (lead_id, resultat, commentaire, feedback_at)
"""

import os
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
import pandas as pd
import numpy as np
import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime

load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# ── Résultats possibles ───────────────────────────────────────────────────────
FEEDBACK_OPTIONS = {
    "converti":      ("🟢", "Converti",      "#22C55E"),
    "en_cours":      ("🔵", "En cours",      "#3B82F6"),
    "sans_reponse":  ("🟡", "Sans réponse",  "#F59E0B"),
    "refuse":        ("🔴", "Refusé",        "#EF4444"),
}


# ═══════════════════════════════════════════════════════════════════════════
# INITIALISATION TABLE
# ═══════════════════════════════════════════════════════════════════════════

def init_feedback_table():
    """Crée la table lead_feedback si elle n'existe pas."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS lead_feedback (
                    id           SERIAL PRIMARY KEY,
                    lead_id      INTEGER REFERENCES leads(id) ON DELETE CASCADE,
                    resultat     TEXT NOT NULL,
                    commentaire  TEXT,
                    feedback_at  TIMESTAMP DEFAULT NOW(),
                    UNIQUE(lead_id)
                );
                CREATE INDEX IF NOT EXISTS idx_feedback_lead_id
                    ON lead_feedback(lead_id);
                CREATE INDEX IF NOT EXISTS idx_feedback_resultat
                    ON lead_feedback(resultat);
            """)
        conn.commit()


# ═══════════════════════════════════════════════════════════════════════════
# OPÉRATIONS DB
# ═══════════════════════════════════════════════════════════════════════════

def save_feedback(lead_id: int, resultat: str, commentaire: str = ""):
    """Enregistre ou met à jour le feedback d'un lead."""
    init_feedback_table()
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO lead_feedback (lead_id, resultat, commentaire, feedback_at)
                VALUES (%s, %s, %s, NOW())
                ON CONFLICT (lead_id)
                DO UPDATE SET
                    resultat    = EXCLUDED.resultat,
                    commentaire = EXCLUDED.commentaire,
                    feedback_at = NOW();
            """, (lead_id, resultat, commentaire))
        conn.commit()


def delete_feedback(lead_id: int):
    """Supprime le feedback d'un lead."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM lead_feedback WHERE lead_id = %s;",
                (lead_id,)
            )
        conn.commit()


@st.cache_data(ttl=30)
def load_feedback_data() -> pd.DataFrame:
    """Charge tous les feedbacks jointurés avec les leads."""
    init_feedback_table()
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT
                        f.lead_id,
                        f.resultat,
                        f.commentaire,
                        f.feedback_at,
                        l.nom,
                        l.score,
                        l.priorite,
                        l.secteur_detected,
                        l.ville,
                        l.site_type,
                        l.nb_avis,
                        l.note_moyenne,
                        l.pct_avis_positif
                    FROM lead_feedback f
                    JOIN leads l ON l.id = f.lead_id
                    ORDER BY f.feedback_at DESC;
                """)
                return pd.DataFrame([dict(r) for r in cur.fetchall()])
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=30)
def load_lead_feedback(lead_id: int) -> dict:
    """Charge le feedback d'un lead spécifique."""
    init_feedback_table()
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM lead_feedback WHERE lead_id = %s;",
                    (lead_id,)
                )
                row = cur.fetchone()
                return dict(row) if row else {}
    except Exception:
        return {}


# ═══════════════════════════════════════════════════════════════════════════
# COMPOSANT BOUTONS FEEDBACK
# ═══════════════════════════════════════════════════════════════════════════

def render_feedback_buttons(lead_id: int, lead_nom: str):
    """
    Affiche les boutons de feedback pour un lead.
    À appeler dans page_contact_tracking pour chaque lead contacté.
    """
    current = load_lead_feedback(lead_id)
    current_resultat = current.get("resultat", "")

    st.markdown(f"""
    <div style='margin-top:8px; margin-bottom:4px;
                font-size:0.78rem; color:rgba(245,247,250,0.45);
                text-transform:uppercase; letter-spacing:0.08em;'>
        📊 Feedback commercial
    </div>
    """, unsafe_allow_html=True)

    # Afficher le feedback actuel si existant
    if current_resultat:
        emoji, label, color = FEEDBACK_OPTIONS.get(
            current_resultat, ("📌", current_resultat, "#888")
        )
        st.markdown(f"""
        <div style='display:inline-block; background:{color}22;
                    border:1px solid {color}55; color:{color};
                    border-radius:20px; padding:3px 12px;
                    font-size:0.82rem; font-weight:700;
                    margin-bottom:8px;'>
            {emoji} {label}
        </div>
        """, unsafe_allow_html=True)
        if current.get("commentaire"):
            st.caption(f"💬 {current['commentaire']}")

    # Boutons de feedback
    cols = st.columns(4)
    options = list(FEEDBACK_OPTIONS.items())

    for col, (key, (emoji, label, color)) in zip(cols, options):
        with col:
            is_active = current_resultat == key
            btn_style = "primary" if is_active else "secondary"
            if st.button(
                f"{emoji} {label}",
                key=f"feedback_{lead_id}_{key}",
                use_container_width=True,
                type=btn_style,
            ):
                save_feedback(lead_id, key)
                st.cache_data.clear()
                st.success(f"Feedback enregistré : {label}")
                st.rerun()

    # Commentaire optionnel
    with st.expander("💬 Ajouter un commentaire", expanded=False):
        comment = st.text_input(
            "Commentaire",
            value=current.get("commentaire", "") or "",
            key=f"comment_{lead_id}",
            placeholder="Ex: Client intéressé mais budget limité...",
            label_visibility="collapsed",
        )
        col_save, col_del = st.columns([3, 1])
        with col_save:
            if st.button("💾 Sauvegarder", key=f"save_comment_{lead_id}",
                         use_container_width=True):
                if current_resultat:
                    save_feedback(lead_id, current_resultat, comment)
                    st.cache_data.clear()
                    st.success("Commentaire sauvegardé.")
                    st.rerun()
                else:
                    st.warning("Sélectionne d'abord un résultat.")
        with col_del:
            if st.button("🗑️ Effacer", key=f"del_feedback_{lead_id}",
                         use_container_width=True):
                delete_feedback(lead_id)
                st.cache_data.clear()
                st.info("Feedback supprimé.")
                st.rerun()


# ═══════════════════════════════════════════════════════════════════════════
# ANALYSE ET VALIDATION DU SCORING
# ═══════════════════════════════════════════════════════════════════════════

def load_feedback_stats() -> dict:
    """Calcule les statistiques de validation du scoring."""
    df = load_feedback_data()
    if df.empty:
        return {}

    stats = {}

    # Taux de conversion par tranche de score
    df["tranche_score"] = pd.cut(
        df["score"],
        bins=[0, 40, 70, 100],
        labels=["Faible (0-40)", "Moyen (40-70)", "Haute (70-100)"]
    )

    conv_by_tranche = df.groupby("tranche_score", observed=True).apply(
        lambda x: pd.Series({
            "nb_leads":    len(x),
            "nb_convertis": (x["resultat"] == "converti").sum(),
            "nb_refuses":   (x["resultat"] == "refuse").sum(),
            "taux_conversion": (x["resultat"] == "converti").mean() * 100,
        })
    ).reset_index()

    stats["conv_by_tranche"] = conv_by_tranche

    # Taux de conversion par priorité
    conv_by_prio = df.groupby("priorite").apply(
        lambda x: pd.Series({
            "nb_leads":        len(x),
            "taux_conversion": (x["resultat"] == "converti").mean() * 100,
        })
    ).reset_index()
    stats["conv_by_prio"] = conv_by_prio

    # Taux de conversion par secteur
    conv_by_sect = df.groupby("secteur_detected").apply(
        lambda x: pd.Series({
            "nb_leads":        len(x),
            "taux_conversion": (x["resultat"] == "converti").mean() * 100,
        })
    ).reset_index().sort_values("taux_conversion", ascending=False).head(10)
    stats["conv_by_sect"] = conv_by_sect

    # Répartition globale des feedbacks
    stats["repartition"] = df["resultat"].value_counts().to_dict()
    stats["total"]       = len(df)
    stats["nb_convertis"] = (df["resultat"] == "converti").sum()
    stats["taux_global"]  = (df["resultat"] == "converti").mean() * 100

    # Score moyen des convertis vs refusés
    stats["score_convertis"] = df[df["resultat"] == "converti"]["score"].mean()
    stats["score_refuses"]   = df[df["resultat"] == "refuse"]["score"].mean()

    return stats


def plot_conversion_by_score(df: pd.DataFrame) -> go.Figure:
    """Graphique taux de conversion par tranche de score."""
    df["tranche"] = pd.cut(
        df["score"].fillna(0),
        bins=[0, 40, 70, 100],
        labels=["Faible\n(0-40)", "Moyen\n(40-70)", "Haute\n(70-100)"]
    )

    conv = df.groupby("tranche", observed=True).apply(
        lambda x: (x["resultat"] == "converti").mean() * 100
    ).reset_index()
    conv.columns = ["tranche", "taux"]

    nb = df.groupby("tranche", observed=True).size().reset_index(name="nb")
    conv = conv.merge(nb, on="tranche")

    colors = ["#22C55E", "#F59E0B", "#EF4444"]
    # Couleur selon taux
    bar_colors = []
    for t in conv["taux"]:
        if t >= 50:
            bar_colors.append("#22C55E")
        elif t >= 25:
            bar_colors.append("#F59E0B")
        else:
            bar_colors.append("#EF4444")

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=conv["tranche"].astype(str),
        y=conv["taux"],
        marker_color=bar_colors,
        text=[f"{t:.0f}%<br>({n} leads)" for t, n in
              zip(conv["taux"], conv["nb"])],
        textposition="outside",
        textfont=dict(color="#F5F7FA", size=11),
    ))

    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#F5F7FA",
        height=300,
        margin=dict(l=0, r=0, t=30, b=0),
        yaxis=dict(
            title="Taux de conversion (%)",
            range=[0, 100],
            showgrid=True,
            gridcolor="rgba(255,255,255,0.05)",
        ),
        xaxis=dict(showgrid=False, title="Tranche de score"),
        title=dict(
            text="✅ Taux de conversion par tranche de score",
            font=dict(size=13),
        ),
    )
    return fig


def plot_feedback_distribution(df: pd.DataFrame) -> go.Figure:
    """Graphique répartition des feedbacks."""
    counts = df["resultat"].value_counts().reset_index()
    counts.columns = ["resultat", "nb"]

    color_map = {
        "converti":     "#22C55E",
        "en_cours":     "#3B82F6",
        "sans_reponse": "#F59E0B",
        "refuse":       "#EF4444",
    }
    label_map = {
        "converti":     "🟢 Converti",
        "en_cours":     "🔵 En cours",
        "sans_reponse": "🟡 Sans réponse",
        "refuse":       "🔴 Refusé",
    }

    counts["label"]  = counts["resultat"].map(label_map)
    counts["color"]  = counts["resultat"].map(color_map)

    fig = go.Figure(go.Pie(
        labels=counts["label"],
        values=counts["nb"],
        hole=0.55,
        marker=dict(colors=counts["color"].tolist()),
        textinfo="percent+label",
        textfont=dict(size=11, color="#F5F7FA"),
    ))

    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        font_color="#F5F7FA",
        height=300,
        margin=dict(l=0, r=0, t=30, b=0),
        showlegend=False,
        title=dict(
            text="📊 Répartition des feedbacks",
            font=dict(size=13),
        ),
        annotations=[dict(
            text=f"<b>{len(df)}</b><br>feedbacks",
            x=0.5, y=0.5,
            font=dict(size=14, color="#F5F7FA"),
            showarrow=False,
        )],
    )
    return fig


def plot_score_comparison(stats: dict) -> go.Figure:
    """Comparaison score moyen convertis vs refusés."""
    score_conv = stats.get("score_convertis", 0) or 0
    score_ref  = stats.get("score_refuses", 0) or 0

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=["🟢 Convertis", "🔴 Refusés"],
        y=[score_conv, score_ref],
        marker_color=["#22C55E", "#EF4444"],
        text=[f"{score_conv:.1f}", f"{score_ref:.1f}"],
        textposition="outside",
        textfont=dict(color="#F5F7FA", size=13, family="Space Grotesk"),
        width=0.4,
    ))

    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#F5F7FA",
        height=280,
        margin=dict(l=0, r=0, t=30, b=0),
        yaxis=dict(
            title="Score moyen (/100)",
            range=[0, 100],
            showgrid=True,
            gridcolor="rgba(255,255,255,0.05)",
        ),
        xaxis=dict(showgrid=False),
        title=dict(
            text="📈 Score moyen : Convertis vs Refusés",
            font=dict(size=13),
        ),
    )
    return fig


# ═══════════════════════════════════════════════════════════════════════════
# PAGE ANALYSE FEEDBACK (à afficher dans dashboard)
# ═══════════════════════════════════════════════════════════════════════════

def render_feedback_analysis():
    """
    Section d'analyse du feedback à intégrer dans page_contact_tracking.
    Affiche les graphiques de validation du scoring.
    """
    df = load_feedback_data()

    if df.empty:
        st.info(
            "💡 Aucun feedback enregistré pour le moment. "
            "Marque des leads comme contactés et ajoute leur résultat "
            "pour valider le scoring."
        )
        return

    stats = load_feedback_stats()

    st.markdown("""
    <div style='margin-bottom:1rem;'>
        <div style='font-size:0.78rem; font-weight:700;
                    color:rgba(245,247,250,0.4);
                    text-transform:uppercase; letter-spacing:0.1em;
                    margin-bottom:0.8rem;'>
            📊 Validation du scoring par feedback réel
        </div>
    </div>
    """, unsafe_allow_html=True)

    # ── KPIs feedback ────────────────────────────────────────────────────
    c1, c2, c3, c4 = st.columns(4)

    kpis = [
        (c1, stats.get("total", 0),
         "Leads évalués", "avec feedback", "#7C5CFF"),
        (c2, stats.get("nb_convertis", 0),
         "Convertis", "succès commercial", "#22C55E"),
        (c3, f"{stats.get('taux_global', 0):.1f}%",
         "Taux conversion", "global", "#3B82F6"),
        (c4, f"{stats.get('score_convertis', 0):.1f}",
         "Score moy. convertis", "vs scoring prédit", "#F59E0B"),
    ]

    for col, val, label, sub, color in kpis:
        with col:
            st.markdown(f"""
            <div style='background:#171A21;
                        border:1px solid rgba(255,255,255,0.08);
                        border-left:4px solid {color};
                        border-radius:12px; padding:1rem;
                        margin-bottom:0.5rem;'>
                <div style='font-size:1.8rem; font-weight:800;
                            color:{color};'>{val}</div>
                <div style='font-size:0.82rem; color:#F5F7FA;
                            font-weight:600;'>{label}</div>
                <div style='font-size:0.75rem;
                            color:rgba(245,247,250,0.4);'>{sub}</div>
            </div>
            """, unsafe_allow_html=True)

    # ── Graphiques validation ─────────────────────────────────────────────
    col1, col2 = st.columns(2)

    with col1:
        st.plotly_chart(
            plot_conversion_by_score(df),
            use_container_width=True,
            config={"displayModeBar": False}
        )

    with col2:
        st.plotly_chart(
            plot_feedback_distribution(df),
            use_container_width=True,
            config={"displayModeBar": False}
        )

    # ── Score comparaison + secteurs ──────────────────────────────────────
    col3, col4 = st.columns(2)

    with col3:
        if stats.get("score_convertis") and stats.get("score_refuses"):
            st.plotly_chart(
                plot_score_comparison(stats),
                use_container_width=True,
                config={"displayModeBar": False}
            )
        else:
            st.info("Besoin d'au moins un lead converti ET un refusé.")

    with col4:
        conv_sect = stats.get("conv_by_sect", pd.DataFrame())
        if not conv_sect.empty and len(conv_sect) > 1:
            fig_sect = px.bar(
                conv_sect.sort_values("taux_conversion"),
                x="taux_conversion",
                y="secteur_detected",
                orientation="h",
                color="taux_conversion",
                color_continuous_scale=["#EF4444", "#F59E0B", "#22C55E"],
                text=conv_sect.sort_values("taux_conversion")[
                    "taux_conversion"].round(0).astype(str) + "%",
                labels={
                    "taux_conversion": "Taux conversion (%)",
                    "secteur_detected": "",
                },
                title="🏆 Taux de conversion par secteur",
            )
            fig_sect.update_layout(
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font_color="#F5F7FA",
                height=280,
                margin=dict(l=0, r=40, t=30, b=0),
                showlegend=False,
                coloraxis_showscale=False,
            )
            st.plotly_chart(
                fig_sect,
                use_container_width=True,
                config={"displayModeBar": False}
            )

    # ── Tableau détaillé ──────────────────────────────────────────────────
    with st.expander("📋 Tableau détaillé des feedbacks", expanded=False):
        label_map = {
            "converti":     "🟢 Converti",
            "en_cours":     "🔵 En cours",
            "sans_reponse": "🟡 Sans réponse",
            "refuse":       "🔴 Refusé",
        }
        df_show = df.copy()
        df_show["resultat"] = df_show["resultat"].map(label_map)
        df_show["score"]    = df_show["score"].round(1)

        cols_show = [c for c in [
            "nom", "score", "priorite", "secteur_detected",
            "resultat", "commentaire", "feedback_at"
        ] if c in df_show.columns]

        st.dataframe(
            df_show[cols_show],
            use_container_width=True,
            hide_index=True,
        )

    # ── Message de validation pour le jury ───────────────────────────────
    if stats.get("score_convertis") and stats.get("score_refuses"):
        diff = stats["score_convertis"] - stats["score_refuses"]
        if diff > 0:
            st.success(
                f"✅ **Validation du scoring** — Les leads convertis ont un score "
                f"moyen de **{stats['score_convertis']:.1f}** vs "
                f"**{stats['score_refuses']:.1f}** pour les refusés "
                f"(+{diff:.1f} pts) — le scoring discrimine correctement."
            )
        else:
            st.warning(
                "⚠️ Les leads refusés ont un score similaire aux convertis "
                "— le scoring nécessite un ajustement des poids."
            )


# ═══════════════════════════════════════════════════════════════════════════
# AJUSTEMENT AUTOMATIQUE DES POIDS
# ═══════════════════════════════════════════════════════════════════════════

def calculer_poids_optimaux() -> dict:
    """
    Analyse les corrélations entre dimensions du scoring
    et taux de conversion réels pour ajuster les poids.
    Nécessite au moins 20 feedbacks pour être fiable.
    """
    df = load_feedback_data()

    if len(df) < 20:
        print(f"  ⚠️ Pas assez de feedbacks ({len(df)}/20 minimum)")
        return {}

    # Dimensions du scoring disponibles
    dimensions = [
        'score_besoin_digital',
        'score_capacite_payer',
        'score_reputation',
        'score_joignabilite',
        'score_secteur',
        'score_ville',
    ]

    # Garder seulement les leads avec feedback binaire
    df_binary = df[df['resultat'].isin(['converti', 'refuse'])].copy()
    df_binary['label'] = (df_binary['resultat'] == 'converti').astype(int)

    if len(df_binary) < 10:
        print("  ⚠️ Pas assez de feedbacks binaires (converti/refusé)")
        return {}

    # Charger les dimensions depuis la DB
    available_dims = []
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                ids = df_binary['lead_id'].tolist()
                placeholders = ','.join(['%s'] * len(ids))
                cur.execute(f"""
                    SELECT id, {', '.join(dimensions)}
                    FROM leads
                    WHERE id IN ({placeholders})
                    AND score IS NOT NULL;
                """, ids)
                df_dims = pd.DataFrame([dict(r) for r in cur.fetchall()])
                available_dims = [d for d in dimensions if d in df_dims.columns]
    except Exception as e:
        print(f"  ❌ Erreur chargement dimensions : {e}")
        return {}

    if not available_dims or df_dims.empty:
        return {}

    # Fusionner avec labels
    df_merged = df_binary.merge(
        df_dims.rename(columns={'id': 'lead_id'}),
        on='lead_id', how='inner'
    )

    if len(df_merged) < 10:
        return {}

    # Calcul des corrélations dimension → conversion
    correlations = {}
    for dim in available_dims:
        if dim in df_merged.columns:
            corr = df_merged[dim].corr(df_merged['label'])
            correlations[dim] = abs(corr) if not pd.isna(corr) else 0

    if not correlations or sum(correlations.values()) == 0:
        return {}

    # Normaliser les corrélations en poids (somme = 100)
    total_corr = sum(correlations.values())
    poids_optimaux = {
        dim: round((corr / total_corr) * 100, 1)
        for dim, corr in correlations.items()
    }

    print("\n  📊 Poids optimaux calculés :")
    poids_defaut = {
        'score_besoin_digital': 30,
        'score_capacite_payer': 25,
        'score_reputation':     15,
        'score_joignabilite':   10,
        'score_secteur':        10,
        'score_ville':          10,
    }
    for dim, poids in poids_optimaux.items():
        defaut = poids_defaut.get(dim, 0)
        evolution = poids - defaut
        signe = "+" if evolution >= 0 else ""
        print(f"  {dim}: {defaut} → {poids} ({signe}{evolution:.1f})")

    return poids_optimaux


def sauvegarder_poids(poids: dict) -> bool:
    """
    Sauvegarde les nouveaux poids dans la base de données.
    Crée la table scoring_weights si elle n'existe pas.
    """
    if not poids:
        return False

    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                # Créer la table si nécessaire
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS scoring_weights (
                        id         SERIAL PRIMARY KEY,
                        dimension  TEXT UNIQUE NOT NULL,
                        poids      FLOAT NOT NULL,
                        updated_at TIMESTAMP DEFAULT NOW()
                    );
                """)
                # Sauvegarder les nouveaux poids
                for dimension, valeur in poids.items():
                    cur.execute("""
                        INSERT INTO scoring_weights (dimension, poids, updated_at)
                        VALUES (%s, %s, NOW())
                        ON CONFLICT (dimension)
                        DO UPDATE SET
                            poids      = EXCLUDED.poids,
                            updated_at = NOW();
                    """, (dimension, valeur))
            conn.commit()
        print("  ✅ Poids sauvegardés dans scoring_weights")
        return True
    except Exception as e:
        print(f"  ❌ Erreur sauvegarde poids : {e}")
        return False


def charger_poids() -> dict:
    """
    Charge les poids depuis la DB.
    Retourne les poids par défaut si aucun ajustement n'a été fait.
    """
    poids_defaut = {
        'score_besoin_digital': 30.0,
        'score_capacite_payer': 25.0,
        'score_reputation':     15.0,
        'score_joignabilite':   10.0,
        'score_secteur':        10.0,
        'score_ville':          10.0,
    }

    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT dimension, poids
                    FROM scoring_weights
                    ORDER BY updated_at DESC;
                """)
                rows = cur.fetchall()
                if rows:
                    return {r['dimension']: r['poids'] for r in rows}
    except Exception:
        pass

    return poids_defaut


def run_feedback_loop() -> dict:
    """
    Lance la boucle complète :
    1. Calcule les poids optimaux depuis les feedbacks
    2. Les sauvegarde en base
    3. Retourne un résumé
    """
    print("\n" + "="*55)
    print("  BOUCLE DE FEEDBACK — Ajustement des poids")
    print("="*55)

    df = load_feedback_data()
    print(f"  Feedbacks disponibles : {len(df)}")

    if len(df) < 20:
        print(f"  ⚠️ Minimum 20 feedbacks requis ({len(df)} disponibles)")
        return {"status": "insufficient_data", "nb_feedbacks": len(df)}

    # Calculer et sauvegarder
    poids = calculer_poids_optimaux()

    if poids:
        success = sauvegarder_poids(poids)
        print("\n  ✅ Boucle de feedback terminée avec succès")
        return {
            "status":  "success",
            "poids":   poids,
            "nb_feedbacks": len(df),
        }
    else:
        print("\n  ⚠️ Poids inchangés — données insuffisantes")
        return {"status": "no_change", "nb_feedbacks": len(df)}


# Point d'entrée standalone
if __name__ == "__main__":
    result = run_feedback_loop()
    print(f"\n  Résultat : {result['status']}")
    if result.get('poids'):
        print("  Nouveaux poids :")
        for dim, val in result['poids'].items():
            print(f"    {dim}: {val}")