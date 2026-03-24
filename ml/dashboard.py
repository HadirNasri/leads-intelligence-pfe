import os
import sys
from pathlib import Path
import pandas as pd
import numpy as np
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

load_dotenv()

# ── Config page ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Leads Intelligence",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# ── Couleurs ─────────────────────────────────────────────────────────────────
COLORS = {
    "primary":   "#6C63FF",
    "success":   "#2ECC71",
    "warning":   "#F39C12",
    "danger":    "#E74C3C",
    "info":      "#3498DB",
    "dark":      "#1A1A2E",
    "card":      "#16213E",
    "text":      "#E0E0E0",
}

PRIORITY_COLORS = {
    "Haute":   "#E74C3C",
    "Moyenne": "#F39C12",
    "Faible":  "#2ECC71",
}

SITE_COLORS = {
    "none":   "#E74C3C",
    "social": "#F39C12",
    "basic":  "#3498DB",
    "real":   "#2ECC71",
}

CLUSTER_COLORS = ["#E74C3C", "#F39C12", "#2ECC71", "#3498DB",
                  "#9B59B6", "#1ABC9C"]

# ── CSS personnalisé ──────────────────────────────────────────────────────────
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap');

    html, body, [class*="css"] {
        font-family: 'Space Grotesk', sans-serif;
    }
    .stApp {
        background: linear-gradient(135deg, #0F0C29 0%, #302B63 50%, #24243E 100%);
        color: #E0E0E0;
    }
    .main .block-container {
        padding: 1.5rem 2rem;
        max-width: 1400px;
    }

    /* ── KPI Cards ── */
    .kpi-card {
        background: rgba(255,255,255,0.05);
        border: 1px solid rgba(255,255,255,0.1);
        border-radius: 16px;
        padding: 1.5rem;
        text-align: center;
        backdrop-filter: blur(10px);
        transition: transform 0.2s, border-color 0.2s;
    }
    .kpi-card:hover {
        transform: translateY(-3px);
        border-color: rgba(108,99,255,0.5);
    }
    .kpi-value {
        font-size: 2.4rem;
        font-weight: 700;
        background: linear-gradient(135deg, #6C63FF, #a78bfa);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        line-height: 1;
        margin-bottom: 0.3rem;
    }
    .kpi-label {
        font-size: 0.85rem;
        color: rgba(255,255,255,0.5);
        text-transform: uppercase;
        letter-spacing: 0.1em;
        font-weight: 500;
    }
    .kpi-sub {
        font-size: 0.8rem;
        color: rgba(255,255,255,0.35);
        margin-top: 0.2rem;
    }

    /* ── Section headers ── */
    .section-header {
        font-size: 1.4rem;
        font-weight: 700;
        color: #E0E0E0;
        margin: 1.5rem 0 1rem 0;
        padding-bottom: 0.5rem;
        border-bottom: 2px solid rgba(108,99,255,0.3);
        display: flex;
        align-items: center;
        gap: 0.5rem;
    }

    /* ── Lead cards ── */
    .lead-card {
        background: rgba(255,255,255,0.04);
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 12px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.6rem;
        transition: all 0.2s;
    }
    .lead-card:hover {
        background: rgba(108,99,255,0.1);
        border-color: rgba(108,99,255,0.3);
    }
    .lead-name {
        font-weight: 600;
        font-size: 1rem;
        color: #E0E0E0;
        margin-bottom: 0.2rem;
    }
    .lead-meta {
        font-size: 0.8rem;
        color: rgba(255,255,255,0.45);
    }
    .score-badge {
        font-family: 'JetBrains Mono', monospace;
        font-weight: 600;
        font-size: 1.1rem;
        padding: 0.2rem 0.6rem;
        border-radius: 8px;
        display: inline-block;
    }

    /* ── Priority badges ── */
    .badge-haute   { background: rgba(231,76,60,0.2);   color: #E74C3C; border: 1px solid #E74C3C; border-radius: 6px; padding: 2px 8px; font-size: 0.75rem; font-weight: 600; }
    .badge-moyenne { background: rgba(243,156,18,0.2);  color: #F39C12; border: 1px solid #F39C12; border-radius: 6px; padding: 2px 8px; font-size: 0.75rem; font-weight: 600; }
    .badge-faible  { background: rgba(46,204,113,0.2);  color: #2ECC71; border: 1px solid #2ECC71; border-radius: 6px; padding: 2px 8px; font-size: 0.75rem; font-weight: 600; }

    /* ── Sidebar ── */
    [data-testid="stSidebar"] {
        background: rgba(15,12,41,0.95) !important;
        border-right: 1px solid rgba(255,255,255,0.08);
    }
    [data-testid="stSidebar"] .stSelectbox label,
    [data-testid="stSidebar"] .stSlider label {
        color: rgba(255,255,255,0.6) !important;
        font-size: 0.85rem;
    }

    /* ── Metric overrides ── */
    [data-testid="stMetric"] {
        background: rgba(255,255,255,0.04);
        border-radius: 12px;
        padding: 1rem;
        border: 1px solid rgba(255,255,255,0.08);
    }

    /* ── Tabs ── */
    .stTabs [data-baseweb="tab-list"] {
        background: rgba(255,255,255,0.03);
        border-radius: 10px;
        padding: 4px;
        gap: 4px;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px;
        color: rgba(255,255,255,0.5);
        font-weight: 500;
    }
    .stTabs [aria-selected="true"] {
        background: rgba(108,99,255,0.3) !important;
        color: #a78bfa !important;
    }

    /* ── Dataframe ── */
    [data-testid="stDataFrame"] {
        border-radius: 12px;
        overflow: hidden;
    }

    /* ── Alerts ── */
    .alert-nlp {
        background: rgba(231,76,60,0.1);
        border: 1px solid rgba(231,76,60,0.3);
        border-radius: 10px;
        padding: 0.8rem 1rem;
        margin-bottom: 0.5rem;
        font-size: 0.9rem;
    }

    h1, h2, h3 { color: #E0E0E0 !important; }
    p { color: rgba(255,255,255,0.7); }
    .stMarkdown p { color: rgba(255,255,255,0.7); }
</style>
""", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# DATA LOADING (avec cache)
# ═══════════════════════════════════════════════════════════════════════════

@st.cache_data(ttl=60)
def load_leads() -> pd.DataFrame:
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM leads WHERE score IS NOT NULL ORDER BY score DESC;")
            df = pd.DataFrame([dict(r) for r in cur.fetchall()])
    # Normaliser les colonnes optionnelles
    for col in ["email", "site_type", "secteur_detected", "cluster_id",
                "cluster_label", "pct_avis_positif", "pct_avis_negatif",
                "score_besoin_digital", "score_capacite_payer",
                "score_reputation", "score_joignabilite",
                "score_secteur", "score_ville",
                "bonus_strat", "bonus_nlp_pos", "malus_nlp_neg", "malus_social"]:
        if col not in df.columns:
            df[col] = None
    return df


@st.cache_data(ttl=60)
def load_avis() -> pd.DataFrame:
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT a.*, l.nom as lead_nom, l.secteur_detected
                    FROM avis a
                    JOIN leads l ON l.id = a.lead_id
                    WHERE a.sentiment IS NOT NULL;
                """)
                return pd.DataFrame([dict(r) for r in cur.fetchall()])
    except Exception:
        return pd.DataFrame()


# ═══════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════════════════════

def render_sidebar(df: pd.DataFrame):
    with st.sidebar:
        st.markdown("""
        <div style='text-align:center; padding: 1rem 0 1.5rem 0;'>
            <div style='font-size:2.5rem;'>🎯</div>
            <div style='font-size:1.3rem; font-weight:700; color:#a78bfa;'>Leads Intelligence</div>
            <div style='font-size:0.75rem; color:rgba(255,255,255,0.35); margin-top:0.2rem;'>
                Scoring · NLP · Clustering
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("### 🗺️ Navigation")
        page = st.radio("", [
            "🏠 Accueil",
            "🔍 Explorer les leads",
            "📊 Analyse du scoring",
            "🤖 Clusters K-Means",
            "🎯 Recommandations",
            "🧠 Analyse NLP",
        ], label_visibility="collapsed")

        st.markdown("---")
        st.markdown("### 🔧 Filtres globaux")

        secteurs = ["Tous"] + sorted(df["secteur_detected"].dropna().unique().tolist())
        secteur_sel = st.selectbox("Secteur", secteurs)

        priorites = ["Toutes", "Haute", "Moyenne", "Faible"]
        priorite_sel = st.selectbox("Priorité", priorites)

        score_range = st.slider("Score min/max", 0, 100, (0, 100))

        st.markdown("---")
        nb = len(df)
        st.markdown(f"""
        <div style='text-align:center; color:rgba(255,255,255,0.4); font-size:0.8rem;'>
            {nb} leads en base<br>
            <span style='color:#6C63FF;'>●</span> API Flask active
        </div>
        """, unsafe_allow_html=True)

    # Appliquer les filtres
    df_f = df.copy()
    if secteur_sel != "Tous":
        df_f = df_f[df_f["secteur_detected"] == secteur_sel]
    if priorite_sel != "Toutes":
        df_f = df_f[df_f["priorite"] == priorite_sel]
    df_f = df_f[(df_f["score"] >= score_range[0]) & (df_f["score"] <= score_range[1])]

    return page, df_f


# ═══════════════════════════════════════════════════════════════════════════
# PAGE : ACCUEIL
# ═══════════════════════════════════════════════════════════════════════════

def page_accueil(df: pd.DataFrame, df_full: pd.DataFrame):
    st.markdown("""
    <h1 style='font-size:2rem; font-weight:700; margin-bottom:0.2rem;'>
        🎯 Tableau de bord — Leads Intelligence
    </h1>
    <p style='color:rgba(255,255,255,0.4); margin-bottom:1.5rem;'>
        Optimisation et enrichissement des leads via IA & ML — PFE Master 2 Data Science
    </p>
    """, unsafe_allow_html=True)

    # ── KPIs ────────────────────────────────────────────────────────────────
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    kpis = [
        (c1, len(df_full), "Leads total", "scorés"),
        (c2, f"{df_full['score'].mean():.1f}", "Score moyen", "/100"),
        (c3, (df_full["priorite"] == "Haute").sum(), "Priorité haute", "🔴"),
        (c4, (df_full["site_type"] == "none").sum(), "Sans site web", "❌"),
        (c5, (df_full["bonus_strat"] > 0).sum() if "bonus_strat" in df_full else 0, "Bonus strat.", "💎"),
        (c6, df_full["pct_avis_positif"].notna().sum(), "Leads avec NLP", "🧠"),
    ]
    for col, val, label, sub in kpis:
        with col:
            st.markdown(f"""
            <div class='kpi-card'>
                <div class='kpi-value'>{val}</div>
                <div class='kpi-label'>{label}</div>
                <div class='kpi-sub'>{sub}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Graphiques ligne 1 ──────────────────────────────────────────────────
    col1, col2 = st.columns([1.2, 0.8])

    with col1:
        st.markdown("<div class='section-header'>📊 Score moyen par secteur</div>",
                    unsafe_allow_html=True)
        sect_scores = (df_full.groupby("secteur_detected")["score"]
                       .mean().sort_values(ascending=True).reset_index())
        sect_scores.columns = ["secteur", "score_moyen"]
        fig = px.bar(sect_scores, x="score_moyen", y="secteur",
                     orientation="h",
                     color="score_moyen",
                     color_continuous_scale=["#E74C3C", "#F39C12", "#6C63FF"],
                     labels={"score_moyen": "Score moyen", "secteur": ""},
                     text=sect_scores["score_moyen"].round(1))
        fig.update_traces(textposition="outside", textfont_size=11)
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            showlegend=False,
            coloraxis_showscale=False,
            height=380,
            margin=dict(l=0, r=40, t=10, b=0),
            xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)",
                       range=[0, 100]),
            yaxis=dict(showgrid=False),
        )
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.markdown("<div class='section-header'>🚦 Répartition des priorités</div>",
                    unsafe_allow_html=True)
        prio_counts = df_full["priorite"].value_counts().reset_index()
        prio_counts.columns = ["priorite", "nb"]
        fig2 = go.Figure(go.Pie(
            labels=prio_counts["priorite"],
            values=prio_counts["nb"],
            hole=0.6,
            marker_colors=[PRIORITY_COLORS.get(p, "#888")
                           for p in prio_counts["priorite"]],
            textinfo="percent+label",
            textfont_size=12,
        ))
        fig2.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=380,
            margin=dict(l=0, r=0, t=10, b=0),
            showlegend=False,
            annotations=[dict(text=f"<b>{len(df_full)}</b><br>leads",
                              x=0.5, y=0.5, font_size=16,
                              font_color="#E0E0E0", showarrow=False)],
        )
        st.plotly_chart(fig2, use_container_width=True)

    # ── Graphiques ligne 2 ──────────────────────────────────────────────────
    col3, col4 = st.columns(2)

    with col3:
        st.markdown("<div class='section-header'>🌐 Statut site web</div>",
                    unsafe_allow_html=True)
        site_counts = df_full["site_type"].value_counts().reset_index()
        site_counts.columns = ["site_type", "nb"]
        labels_map = {
            "none": "❌ Aucun site",
            "social": "📱 Réseau social",
            "basic": "⚠️ Site basique",
            "real": "✅ Vrai site",
        }
        site_counts["label"] = site_counts["site_type"].map(labels_map)
        fig3 = px.bar(site_counts, x="label", y="nb",
                      color="site_type",
                      color_discrete_map=SITE_COLORS,
                      text="nb",
                      labels={"nb": "Nombre de leads", "label": ""})
        fig3.update_traces(textposition="outside")
        fig3.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            showlegend=False,
            height=280,
            margin=dict(l=0, r=0, t=10, b=0),
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
            xaxis=dict(showgrid=False),
        )
        st.plotly_chart(fig3, use_container_width=True)

    with col4:
        st.markdown("<div class='section-header'>📈 Distribution des scores</div>",
                    unsafe_allow_html=True)
        fig4 = go.Figure()
        fig4.add_trace(go.Histogram(
            x=df_full["score"], nbinsx=20,
            marker_color="#6C63FF", opacity=0.8,
            marker_line_color="rgba(255,255,255,0.1)",
            marker_line_width=1,
        ))
        fig4.add_vline(x=df_full["score"].mean(), line_dash="dash",
                       line_color="#F39C12",
                       annotation_text=f"Moy: {df_full['score'].mean():.1f}",
                       annotation_font_color="#F39C12")
        fig4.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=280,
            margin=dict(l=0, r=0, t=10, b=0),
            xaxis_title="Score",
            yaxis_title="Nombre de leads",
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
            xaxis=dict(showgrid=False),
        )
        st.plotly_chart(fig4, use_container_width=True)

# ── Top 10 leads ────────────────────────────────────────────────────────
    st.markdown("<div class='section-header'>🏆 Top 10 leads</div>",
                unsafe_allow_html=True)
    top10 = df_full.nlargest(10, "score")
    for _, row in top10.iterrows():
        site_icon = "❌" if row.get("site_type") == "none" else \
                    "📱" if row.get("site_type") == "social" else "✅"
        prio = row.get("priorite", "")
        badge_cls = f"badge-{prio.lower()}" if prio else ""
        score_color = "#E74C3C" if row["score"] >= 80 else \
                      "#F39C12" if row["score"] >= 60 else "#2ECC71"
        nlp = ""
        if pd.notna(row.get("pct_avis_positif")):
            nlp = f"&nbsp;·&nbsp; 😊 {row['pct_avis_positif']:.0f}% positifs"

        nom       = str(row['nom'])[:55]
        secteur   = str(row.get('secteur_detected', '—'))
        ville     = str(row.get('ville', '—'))
        note      = row.get('note_moyenne', '—')
        nb_avis   = int(row.get('nb_avis', 0) or 0)
        score_val = f"{row['score']:.1f}"

        st.markdown(f"""
        <div class="lead-card">
            <div style="display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <div class="lead-name">{site_icon} {nom}</div>
                    <div class="lead-meta">
                        {secteur} &nbsp;·&nbsp; {ville} &nbsp;·&nbsp;
                        ⭐ {note} &nbsp;·&nbsp; {nb_avis} avis {nlp}
                    </div>
                </div>
                <div style="display:flex; align-items:center; gap:0.8rem; flex-shrink:0;">
                    <span class="{badge_cls}">{prio}</span>
                    <span class="score-badge" style="color:{score_color}; background:rgba(108,99,255,0.1);">{score_val}</span>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# PAGE : EXPLORER
# ═══════════════════════════════════════════════════════════════════════════

def page_explorer(df: pd.DataFrame):
    st.markdown("## 🔍 Explorer les leads")

    col1, col2 = st.columns([3, 1])
    with col1:
        search = st.text_input("🔎 Rechercher par nom", placeholder="ex: dentiste, Cult Bistro…")
    with col2:
        per_page = st.selectbox("Leads par page", [20, 50, 100], index=0)

    df_s = df.copy()
    if search:
        df_s = df_s[df_s["nom"].str.contains(search, case=False, na=False)]

    st.markdown(f"**{len(df_s)} leads** correspondent aux critères")

    # Table
    cols_display = ["nom", "secteur_detected", "ville", "score", "priorite",
                    "site_type", "note_moyenne", "nb_avis",
                    "pct_avis_positif", "cluster_label"]
    cols_ok = [c for c in cols_display if c in df_s.columns]
    df_table = df_s[cols_ok].head(per_page).copy()

    rename = {
        "nom": "Nom", "secteur_detected": "Secteur", "ville": "Ville",
        "score": "Score", "priorite": "Priorité", "site_type": "Site web",
        "note_moyenne": "Note", "nb_avis": "Avis",
        "pct_avis_positif": "NLP +%", "cluster_label": "Cluster",
    }
    df_table.rename(columns=rename, inplace=True)
    if "Score" in df_table:
        df_table["Score"] = df_table["Score"].round(1)
    if "Note" in df_table:
        df_table["Note"] = df_table["Note"].round(1)

    st.dataframe(
        df_table,
        use_container_width=True,
        height=500,
        column_config={
            "Score": st.column_config.ProgressColumn(
                "Score", min_value=0, max_value=100, format="%.1f"),
            "Note": st.column_config.NumberColumn("Note ⭐", format="%.1f"),
            "NLP +%": st.column_config.NumberColumn("NLP 😊", format="%.0f%%"),
        },
    )

    # Export CSV
    csv = df_s.to_csv(index=False, encoding="utf-8-sig")
    st.download_button(
        "⬇️ Télécharger CSV",
        data=csv.encode("utf-8-sig"),
        file_name=f"leads_export_{len(df_s)}.csv",
        mime="text/csv",
    )


# ═══════════════════════════════════════════════════════════════════════════
# PAGE : SCORING
# ═══════════════════════════════════════════════════════════════════════════

def page_scoring(df: pd.DataFrame):
    st.markdown("## 📊 Analyse du scoring")

    score_dims = [
        ("score_besoin_digital",  "Besoin digital",   30, "#E74C3C"),
        ("score_capacite_payer",  "Capacité à payer", 25, "#F39C12"),
        ("score_reputation",      "Réputation",       15, "#3498DB"),
        ("score_joignabilite",    "Joignabilité",     10, "#2ECC71"),
        ("score_secteur",         "Secteur",          10, "#9B59B6"),
        ("score_ville",           "Ville",            10, "#1ABC9C"),
    ]
    dims_ok = [(col, label, maxi, color)
               for col, label, maxi, color in score_dims
               if col in df.columns]

    if not dims_ok:
        st.warning("Colonnes de scoring détaillé non disponibles.")
        return

    # ── Moyennes par dimension ───────────────────────────────────────────────
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### 🎯 Contribution moyenne par dimension")
        dim_data = pd.DataFrame([{
            "dimension": label,
            "moyenne":   df[col].mean(),
            "max":       maxi,
            "pct":       df[col].mean() / maxi * 100,
            "color":     color,
        } for col, label, maxi, color in dims_ok])

        fig = go.Figure()
        for _, row in dim_data.iterrows():
            fig.add_trace(go.Bar(
                x=[row["pct"]],
                y=[row["dimension"]],
                orientation="h",
                marker_color=row["color"],
                marker_opacity=0.85,
                text=f"{row['moyenne']:.1f}/{row['max']}",
                textposition="outside",
                name=row["dimension"],
                showlegend=False,
            ))
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=320,
            margin=dict(l=0, r=60, t=10, b=0),
            xaxis=dict(title="% du maximum", range=[0, 115],
                       showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
            yaxis=dict(showgrid=False),
            barmode="overlay",
        )
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.markdown("### 🕸️ Radar — Profil moyen")
        categories = [label for _, label, _, _ in dims_ok]
        values     = [df[col].mean() / maxi * 100
                      for col, _, maxi, _ in dims_ok]
        values_closed = values + [values[0]]
        cats_closed   = categories + [categories[0]]

        fig2 = go.Figure()
        fig2.add_trace(go.Scatterpolar(
            r=values_closed, theta=cats_closed,
            fill="toself",
            fillcolor="rgba(108,99,255,0.2)",
            line=dict(color="#6C63FF", width=2),
            name="Profil moyen",
        ))
        fig2.update_layout(
            polar=dict(
                bgcolor="rgba(0,0,0,0)",
                radialaxis=dict(visible=True, range=[0, 100],
                                gridcolor="rgba(255,255,255,0.1)",
                                tickcolor="rgba(255,255,255,0.3)",
                                tickfont_color="rgba(255,255,255,0.4)"),
                angularaxis=dict(gridcolor="rgba(255,255,255,0.1)",
                                 tickcolor="rgba(255,255,255,0.3)"),
            ),
            paper_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=320,
            margin=dict(l=40, r=40, t=30, b=30),
            showlegend=False,
        )
        st.plotly_chart(fig2, use_container_width=True)

    # ── Score par secteur + site type ────────────────────────────────────────
    col3, col4 = st.columns(2)

    with col3:
        st.markdown("### 🏢 Score par secteur")
        sect_box = df.groupby("secteur_detected")["score"].apply(list).reset_index()
        fig3 = go.Figure()
        for _, row in sect_box.iterrows():
            fig3.add_trace(go.Box(
                y=row["score"], name=row["secteur_detected"],
                marker_color="#6C63FF", line_color="#a78bfa",
                fillcolor="rgba(108,99,255,0.15)",
                showlegend=False,
            ))
        fig3.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=320,
            margin=dict(l=0, r=0, t=10, b=60),
            yaxis=dict(title="Score", showgrid=True,
                       gridcolor="rgba(255,255,255,0.05)"),
            xaxis=dict(tickangle=-30),
        )
        st.plotly_chart(fig3, use_container_width=True)

    with col4:
        st.markdown("### 🌐 Score selon statut site web")
        site_labels = {"none": "❌ Aucun", "social": "📱 Social",
                       "basic": "⚠️ Basique", "real": "✅ Vrai site"}
        df["site_label"] = df["site_type"].map(site_labels).fillna("Inconnu")
        fig4 = px.violin(df, x="site_label", y="score",
                         color="site_label",
                         color_discrete_map={
                             "❌ Aucun": "#E74C3C",
                             "📱 Social": "#F39C12",
                             "⚠️ Basique": "#3498DB",
                             "✅ Vrai site": "#2ECC71",
                         },
                         box=True, points=False,
                         labels={"site_label": "", "score": "Score"})
        fig4.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=320,
            margin=dict(l=0, r=0, t=10, b=0),
            showlegend=False,
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        )
        st.plotly_chart(fig4, use_container_width=True)


# ═══════════════════════════════════════════════════════════════════════════
# PAGE : CLUSTERS
# ═══════════════════════════════════════════════════════════════════════════

def page_clusters(df: pd.DataFrame):
    st.markdown("## 🤖 Segmentation K-Means")

    if "cluster_id" not in df.columns or df["cluster_id"].isna().all():
        st.warning("⚠️ Clustering non disponible. Lancez d'abord : `python ml/clustering.py`")
        return

    df_c = df.dropna(subset=["cluster_id"]).copy()
    df_c["cluster_id"] = df_c["cluster_id"].astype(int)

    # Stats par cluster
    cluster_stats = df_c.groupby(["cluster_id", "cluster_label"]).agg(
        nb_leads=("score", "count"),
        score_moyen=("score", "mean"),
        score_max=("score", "max"),
    ).reset_index().sort_values("score_moyen", ascending=False)

    # ── KPIs clusters ────────────────────────────────────────────────────────
    cols = st.columns(len(cluster_stats))
    for i, (_, row) in enumerate(cluster_stats.iterrows()):
        c = int(row["cluster_id"])
        color = CLUSTER_COLORS[c % len(CLUSTER_COLORS)]
        with cols[i]:
            st.markdown(f"""
            <div class='kpi-card' style='border-color:{color}33;'>
                <div style='font-size:1.8rem; font-weight:700; color:{color};'>
                    {int(row['nb_leads'])}
                </div>
                <div style='font-size:0.85rem; color:{color}; font-weight:600;
                     margin-bottom:0.3rem;'>{row['cluster_label']}</div>
                <div style='font-size:0.75rem; color:rgba(255,255,255,0.4);'>
                    Score moy: {row['score_moyen']:.1f}/100
                </div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### 📊 Distribution par cluster")
        fig = px.pie(cluster_stats,
                     values="nb_leads",
                     names="cluster_label",
                     color_discrete_sequence=CLUSTER_COLORS,
                     hole=0.5)
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=320,
            margin=dict(l=0, r=0, t=10, b=0),
        )
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.markdown("### 🎯 Score moyen par cluster")
        fig2 = px.bar(cluster_stats,
                      x="cluster_label", y="score_moyen",
                      color="cluster_label",
                      color_discrete_sequence=CLUSTER_COLORS,
                      text=cluster_stats["score_moyen"].round(1),
                      labels={"cluster_label": "", "score_moyen": "Score moyen"})
        fig2.update_traces(textposition="outside")
        fig2.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            showlegend=False,
            height=320,
            margin=dict(l=0, r=0, t=10, b=0),
            yaxis=dict(range=[0, 100], showgrid=True,
                       gridcolor="rgba(255,255,255,0.05)"),
        )
        st.plotly_chart(fig2, use_container_width=True)

    # ── PCA 2D ───────────────────────────────────────────────────────────────
    st.markdown("### 🔬 Projection PCA 2D des clusters")
    score_dims = [c for c in ["score_besoin_digital", "score_capacite_payer",
                               "score_reputation", "score_joignabilite",
                               "score_secteur", "score_ville"] if c in df_c.columns]
    if len(score_dims) >= 2:
        from sklearn.decomposition import PCA
        from sklearn.preprocessing import StandardScaler
        X = df_c[score_dims].fillna(0).values
        X_scaled = StandardScaler().fit_transform(X)
        pca = PCA(n_components=2, random_state=42)
        coords = pca.fit_transform(X_scaled)
        df_pca = df_c[["nom", "cluster_id", "cluster_label", "score",
                        "secteur_detected"]].copy()
        df_pca["PC1"] = coords[:, 0]
        df_pca["PC2"] = coords[:, 1]

        fig3 = px.scatter(df_pca,
                          x="PC1", y="PC2",
                          color="cluster_label",
                          color_discrete_sequence=CLUSTER_COLORS,
                          hover_data={"nom": True, "score": True,
                                      "secteur_detected": True,
                                      "PC1": False, "PC2": False},
                          labels={"PC1": f"PC1 ({pca.explained_variance_ratio_[0]*100:.1f}%)",
                                  "PC2": f"PC2 ({pca.explained_variance_ratio_[1]*100:.1f}%)",
                                  "cluster_label": "Cluster"},
                          opacity=0.75, size_max=8)
        fig3.update_traces(marker_size=7)
        fig3.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=420,
            margin=dict(l=0, r=0, t=10, b=0),
            xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        )
        st.plotly_chart(fig3, use_container_width=True)

    # ── Top leads par cluster ────────────────────────────────────────────────
    st.markdown("### 🏆 Top 5 leads par cluster")
    tabs = st.tabs([f"C{int(r['cluster_id'])} — {r['cluster_label']}"
                    for _, r in cluster_stats.iterrows()])
    for tab, (_, cs_row) in zip(tabs, cluster_stats.iterrows()):
        with tab:
            c = int(cs_row["cluster_id"])
            top5 = df_c[df_c["cluster_id"] == c].nlargest(5, "score")
            for _, r in top5.iterrows():
                site_icon = "❌" if r.get("site_type") == "none" else \
                            "📱" if r.get("site_type") == "social" else "✅"
                st.markdown(f"""
                <div class='lead-card'>
                    <div style='display:flex; justify-content:space-between;'>
                        <div>
                            <div class='lead-name'>{site_icon} {r['nom'][:50]}</div>
                            <div class='lead-meta'>
                                {r.get('secteur_detected','—')} · {r.get('ville','—')} ·
                                ⭐ {r.get('note_moyenne','—')} · {int(r.get('nb_avis',0) or 0)} avis
                            </div>
                        </div>
                        <div class='score-badge' style='color:#a78bfa;
                             background:rgba(108,99,255,0.15);'>
                            {r['score']:.1f}
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)



# ════════════════════════════════════════════════════════════════════════════
# À coller dans le elif de navigation : elif page == "🎯 Recommandations":
# ════════════════════════════════════════════════════════════════════════════

def page_recommandations(df):
    """Page Recommandations commerciales."""

    st.markdown("## 🎯 Recommandations Commerciales")
    st.markdown("Actions personnalisées par niveau de priorité pour chaque lead.")

    # ── Vérifier que les colonnes existent ───────────────────────────────────
    if "urgence_reco" not in df.columns or df["urgence_reco"].isna().all():
        st.warning("⚠️ Les recommandations n'ont pas encore été calculées.")
        st.code("python recommandation_engine.py", language="bash")
        st.info("Lancez cette commande pour générer les recommandations.")
        return

    df_reco = df[df["urgence_reco"].notna()].copy()

    # ── KPIs ─────────────────────────────────────────────────────────────────
    haute   = df_reco[df_reco["urgence_reco"] == "Immédiate"]
    moyenne = df_reco[df_reco["urgence_reco"] == "Planifiée"]
    faible  = df_reco[df_reco["urgence_reco"] == "Long terme"]

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(f"""
        <div style='background:#2D1515;border:2px solid #E74C3C;border-radius:10px;padding:20px;text-align:center'>
            <div style='font-size:2.2em;font-weight:bold;color:#E74C3C'>{len(haute)}</div>
            <div style='color:#aaa;font-size:0.85em'>🔴 Haute priorité</div>
            <div style='color:#E74C3C;font-size:0.75em'>Contacter immédiatement</div>
        </div>""", unsafe_allow_html=True)
    with col2:
        st.markdown(f"""
        <div style='background:#2D2515;border:2px solid #F39C12;border-radius:10px;padding:20px;text-align:center'>
            <div style='font-size:2.2em;font-weight:bold;color:#F39C12'>{len(moyenne)}</div>
            <div style='color:#aaa;font-size:0.85em'>🟡 Moyenne priorité</div>
            <div style='color:#F39C12;font-size:0.75em'>Planifier cette semaine</div>
        </div>""", unsafe_allow_html=True)
    with col3:
        st.markdown(f"""
        <div style='background:#152D15;border:2px solid #2ECC71;border-radius:10px;padding:20px;text-align:center'>
            <div style='font-size:2.2em;font-weight:bold;color:#2ECC71'>{len(faible)}</div>
            <div style='color:#aaa;font-size:0.85em'>🟢 Faible priorité</div>
            <div style='color:#2ECC71;font-size:0.75em'>Nurturing long terme</div>
        </div>""", unsafe_allow_html=True)
    with col4:
        if "type_offre" in df_reco.columns:
            top_offre = df_reco["type_offre"].value_counts().index[0] if not df_reco["type_offre"].isna().all() else "—"
        else:
            top_offre = "—"
        st.markdown(f"""
        <div style='background:#15152D;border:2px solid #6C63FF;border-radius:10px;padding:20px;text-align:center'>
            <div style='font-size:1.1em;font-weight:bold;color:#6C63FF'>{top_offre}</div>
            <div style='color:#aaa;font-size:0.85em'>🏆 Offre la + demandée</div>
            <div style='color:#6C63FF;font-size:0.75em'>Top recommandation</div>
        </div>""", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Graphiques ────────────────────────────────────────────────────────────
    col_g1, col_g2 = st.columns(2)

    with col_g1:
        if "type_offre" in df_reco.columns:
            df_offres = df_reco["type_offre"].value_counts().reset_index()
            df_offres.columns = ["Type d'offre", "Nombre"]
            fig = px.bar(
                df_offres, x="Nombre", y="Type d'offre",
                orientation="h",
                title="📦 Répartition par type d'offre",
                color="Nombre",
                color_continuous_scale=["#6C63FF", "#E74C3C"],
            )
            fig.update_layout(
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                font_color="white",
                showlegend=False,
            )
            st.plotly_chart(fig, use_container_width=True)

    with col_g2:
        urgence_counts = df_reco["urgence_reco"].value_counts()
        fig2 = px.pie(
            values=urgence_counts.values,
            names=urgence_counts.index,
            title="⏱️ Répartition par urgence",
            color=urgence_counts.index,
            color_discrete_map={
                "Immédiate":  "#E74C3C",
                "Planifiée":  "#F39C12",
                "Long terme": "#2ECC71",
            },
            hole=0.4,
        )
        fig2.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font_color="white",
        )
        st.plotly_chart(fig2, use_container_width=True)

    # ── Filtres ───────────────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### 📋 Liste des recommandations")

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        filtre_urgence = st.selectbox(
            "🔴 Priorité",
            ["Toutes", "Immédiate (Haute)", "Planifiée (Moyenne)", "Long terme (Faible)"]
        )
    with col_f2:
        if "type_offre" in df_reco.columns:
            offres_dispo = ["Tous"] + sorted(df_reco["type_offre"].dropna().unique().tolist())
            filtre_offre = st.selectbox("📦 Type d'offre", offres_dispo)
        else:
            filtre_offre = "Tous"
    with col_f3:
        secteurs_dispo = ["Tous"] + sorted(df_reco["secteur_detected"].dropna().unique().tolist()
                          if "secteur_detected" in df_reco.columns else [])
        filtre_secteur = st.selectbox("🏢 Secteur", secteurs_dispo)

    # Appliquer filtres
    df_filtered = df_reco.copy()
    if filtre_urgence != "Toutes":
        urgence_map = {
            "Immédiate (Haute)":    "Immédiate",
            "Planifiée (Moyenne)":  "Planifiée",
            "Long terme (Faible)":  "Long terme",
        }
        df_filtered = df_filtered[df_filtered["urgence_reco"] == urgence_map[filtre_urgence]]
    if filtre_offre != "Tous" and "type_offre" in df_filtered.columns:
        df_filtered = df_filtered[df_filtered["type_offre"] == filtre_offre]
    if filtre_secteur != "Tous" and "secteur_detected" in df_filtered.columns:
        df_filtered = df_filtered[df_filtered["secteur_detected"] == filtre_secteur]

    st.markdown(f"**{len(df_filtered)} leads** correspondant aux critères")

    # ── Cartes par priorité ───────────────────────────────────────────────────
    for urgence, emoji, color, bg in [
        ("Immédiate",  "🔴", "#E74C3C", "#2D1515"),
        ("Planifiée",  "🟡", "#F39C12", "#2D2515"),
        ("Long terme", "🟢", "#2ECC71", "#152D15"),
    ]:
        df_group = df_filtered[df_filtered["urgence_reco"] == urgence]
        if df_group.empty:
            continue

        label = {"Immédiate": "🔴 HAUTE PRIORITÉ — Contacter immédiatement",
                 "Planifiée": "🟡 MOYENNE PRIORITÉ — Planifier cette semaine",
                 "Long terme": "🟢 FAIBLE PRIORITÉ — Nurturing long terme"}[urgence]

        with st.expander(f"{label}  ({len(df_group)} leads)", expanded=(urgence == "Immédiate")):
            for _, row in df_group.iterrows():
                nom     = row.get("nom", "—")
                score   = row.get("score", 0)
                secteur = row.get("secteur_detected", row.get("secteur", "—"))
                action  = row.get("recommandation", "—")
                offre   = row.get("type_offre", "—")
                raison  = row.get("raison_reco", "—")
                nb_avis = row.get("nb_avis", 0)
                note    = row.get("note_moyenne", 0)

                st.markdown(f"""
                <div style='background:{bg};border-left:4px solid {color};
                            border-radius:8px;padding:14px 18px;margin:8px 0'>
                    <div style='display:flex;justify-content:space-between;align-items:center'>
                        <div>
                            <span style='font-weight:bold;font-size:1.05em;color:white'>{nom}</span>
                            <span style='color:#aaa;font-size:0.85em;margin-left:12px'>{secteur}</span>
                        </div>
                        <div style='text-align:right'>
                            <span style='background:{color};color:white;padding:3px 10px;
                                         border-radius:12px;font-weight:bold;font-size:0.9em'>
                                {score:.0f}/100
                            </span>
                        </div>
                    </div>
                    <div style='margin-top:10px;color:{color};font-weight:bold'>
                        🎯 {action}
                    </div>
                    <div style='margin-top:6px;color:#aaa;font-size:0.88em'>
                        💡 {raison}
                    </div>
                    <div style='margin-top:8px;display:flex;gap:16px;font-size:0.82em;color:#888'>
                        <span>📦 {offre}</span>
                        <span>⭐ {note}/5</span>
                        <span>💬 {nb_avis} avis</span>
                    </div>
                </div>""", unsafe_allow_html=True)

    # ── Export CSV ────────────────────────────────────────────────────────────
    st.markdown("---")
    cols_export = [c for c in [
        "nom", "secteur_detected", "ville", "score", "priorite",
        "urgence_reco", "type_offre", "recommandation", "raison_reco",
        "nb_avis", "note_moyenne", "site_type", "telephone"
    ] if c in df_filtered.columns]

    csv = df_filtered[cols_export].to_csv(index=False, encoding="utf-8-sig")
    st.download_button(
        label="📥 Exporter les recommandations (CSV)",
        data=csv,
        file_name=f"recommandations_{pd.Timestamp.now().strftime('%Y%m%d')}.csv",
        mime="text/csv",
    )
# ═══════════════════════════════════════════════════════════════════════════
# PAGE : NLP
# ═══════════════════════════════════════════════════════════════════════════

def page_nlp(df: pd.DataFrame):
    st.markdown("## 🧠 Analyse de sentiment NLP")

    df_nlp = df[df["pct_avis_positif"].notna()].copy()

    if df_nlp.empty:
        st.info("Aucune donnée NLP disponible. Lancez le scraper d'avis puis l'analyseur de sentiment.")
        return

    # KPIs NLP
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("Leads analysés", len(df_nlp))
    with c2:
        st.metric("% positifs moyen", f"{df_nlp['pct_avis_positif'].mean():.1f}%")
    with c3:
        alertes = (df_nlp["pct_avis_negatif"] > 30).sum()
        st.metric("🚨 Alertes NLP", alertes)
    with c4:
        bonus_nlp = (df_nlp.get("bonus_nlp_pos", pd.Series([0])) > 0).sum()
        st.metric("💎 Bonus NLP", bonus_nlp)

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### 😊 Distribution % avis positifs")
        fig = px.histogram(df_nlp, x="pct_avis_positif", nbins=20,
                           color_discrete_sequence=["#2ECC71"],
                           labels={"pct_avis_positif": "% avis positifs",
                                   "count": "Leads"})
        fig.add_vline(x=80, line_dash="dash", line_color="#F39C12",
                      annotation_text="Seuil bonus: 80%",
                      annotation_font_color="#F39C12")
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=280,
            margin=dict(l=0, r=0, t=10, b=0),
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        )
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.markdown("### 📊 Sentiment par secteur")
        if "secteur_detected" in df_nlp.columns:
            sent_sect = df_nlp.groupby("secteur_detected").agg(
                pos=("pct_avis_positif", "mean"),
                neg=("pct_avis_negatif", "mean"),
            ).reset_index().sort_values("pos", ascending=True)
            fig2 = go.Figure()
            fig2.add_trace(go.Bar(y=sent_sect["secteur_detected"],
                                   x=sent_sect["pos"],
                                   name="😊 Positifs",
                                   orientation="h",
                                   marker_color="#2ECC71", opacity=0.8))
            fig2.add_trace(go.Bar(y=sent_sect["secteur_detected"],
                                   x=-sent_sect["neg"],
                                   name="😞 Négatifs",
                                   orientation="h",
                                   marker_color="#E74C3C", opacity=0.8))
            fig2.update_layout(
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font_color="#E0E0E0",
                barmode="relative",
                height=280,
                margin=dict(l=0, r=0, t=10, b=0),
                xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                yaxis=dict(showgrid=False),
            )
            st.plotly_chart(fig2, use_container_width=True)

    # ── Alertes NLP ──────────────────────────────────────────────────────────
    alertes_df = df_nlp[df_nlp["pct_avis_negatif"] > 30].sort_values(
        "pct_avis_negatif", ascending=False)
    if not alertes_df.empty:
        st.markdown("### 🚨 Alertes — leads à réputation dégradée")
        for _, r in alertes_df.iterrows():
            st.markdown(f"""
            <div class='alert-nlp'>
                😞 <b>{r['nom'][:50]}</b> —
                {r.get('secteur_detected','—')} ·
                {r.get('pct_avis_negatif',0):.0f}% négatifs /
                {r.get('pct_avis_positif',0):.0f}% positifs ·
                Score: {r['score']:.1f}/100
            </div>
            """, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════

def main():
    try:
        df_full = load_leads()
    except Exception as e:
        st.error(f"❌ Impossible de se connecter à la base de données : {e}")
        st.info("Vérifiez que PostgreSQL est lancé et que le fichier .env est configuré.")
        return

    page, df_filtered = render_sidebar(df_full)

    if page == "🏠 Accueil":
        page_accueil(df_filtered, df_full)
    elif page == "🔍 Explorer les leads":
        page_explorer(df_filtered)
    elif page == "📊 Analyse du scoring":
        page_scoring(df_filtered)
    elif page == "🤖 Clusters K-Means":
        page_clusters(df_filtered)
    elif page == "🎯 Recommandations":
        page_recommandations(df_filtered)
    elif page == "🧠 Analyse NLP":
        page_nlp(df_filtered)


if __name__ == "__main__":
    main()