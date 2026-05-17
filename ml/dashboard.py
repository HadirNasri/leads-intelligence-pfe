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
from page_carte import page_carte
from page_detail_lead import page_detail_lead
from feedback_loop import render_feedback_buttons, render_feedback_analysis
from feedback_loop import run_feedback_loop, charger_poids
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
    "primary":   "#7C5CFF",
    "success":   "#22C55E",
    "warning":   "#F59E0B",
    "danger":    "#EF4444",
    "info":      "#3B82F6",
    "dark":      "#0B0B0F",
    "card":      "#171A21",
    "text":      "#F5F7FA",
}

PRIORITY_COLORS = {
    "Haute":   "#EF4444",
    "Moyenne": "#F59E0B",
    "Faible":  "#22C55E",
}

SITE_COLORS = {
    "none":   "#EF4444",
    "social": "#F59E0B",
    "basic":  "#3B82F6",
    "real":   "#22C55E",
}

CLUSTER_COLORS = ["#7C5CFF", "#3B82F6", "#22C55E", "#F59E0B", "#EF4444", "#14B8A6"]

# ── CSS personnalisé ──────────────────────────────────────────────────────────
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap');

    html, body, [class*="css"] {
        font-family: 'Space Grotesk', sans-serif;
    }

    .stApp {
        background: linear-gradient(180deg, #0B0B0F 0%, #11131A 100%);
        color: #F5F7FA;
    }

    .main .block-container {
        padding: 1.5rem 2rem;
        max-width: 1400px;
    }

    .kpi-card {
        background: #171A21;
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 16px;
        padding: 1.4rem;
        text-align: center;
        transition: all 0.2s ease;
        box-shadow: 0 6px 24px rgba(0,0,0,0.22);
    }

    /* ── Sidebar background ── */
    [data-testid="stSidebar"] {
        background: #0B0B0F !important;
        border-right: 1px solid rgba(255,255,255,0.06);
    }

    [data-testid="stSidebar"] > div:first-child {
        background: #0B0B0F !important;
    }

    /* ── Sidebar navigation buttons ── */
    [data-testid="stSidebar"] .stButton > button {
        width: 100%;
        border-radius: 10px;
        padding: 0.55rem 0.8rem;
        margin: 0.12rem 0 0.22rem 0;
        text-align: left;
        font-weight: 500;
        font-size: 0.95rem;
        border: 1px solid rgba(255,255,255,0.08) !important;
        background: #171A21 !important;
        color: rgba(245,247,250,0.88) !important;
        box-shadow: none !important;
        transition: all 0.18s ease;
    }
    
        /* ── Text areas dark mode ── */
    textarea {
        background: #11131A !important;
        color: #F5F7FA !important;
        border: 1px solid rgba(255,255,255,0.08) !important;
        border-radius: 12px !important;
    }

    textarea:focus {
        border: 1px solid rgba(124,92,255,0.35) !important;
        box-shadow: none !important;
    }

    ...
</style>
""", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# DATA LOADING (avec cache)
# ═══════════════════════════════════════════════════════════════════════════

@st.cache_data(ttl=60)
def load_leads():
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
                "bonus_strat", "bonus_nlp_pos", "malus_nlp_neg", "malus_social",
                "is_contacted", "contacted_at"]:
        if col not in df.columns:
            df[col] = None
    return df

@st.cache_data(ttl=30)
def load_notifications():
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT
                        n.id,
                        n.lead_id,
                        n.title,
                        n.message,
                        n.level,
                        n.is_read,
                        n.created_at,
                        l.nom as lead_nom
                    FROM notifications n
                    LEFT JOIN leads l ON l.id = n.lead_id
                    ORDER BY n.created_at DESC;
                """)
                return pd.DataFrame([dict(r) for r in cur.fetchall()])
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=30)
def load_history_and_runs():
    history_df = pd.DataFrame()
    runs_df = pd.DataFrame()

    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT
                        h.id,
                        h.lead_id,
                        l.nom as lead_nom,
                        h.field_name,
                        h.old_value,
                        h.new_value,
                        h.change_type,
                        h.severity,
                        h.detected_at
                    FROM lead_history h
                    LEFT JOIN leads l ON l.id = h.lead_id
                    ORDER BY h.detected_at DESC;
                """)
                history_df = pd.DataFrame([dict(r) for r in cur.fetchall()])

            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT
                        id,
                        run_type,
                        status,
                        started_at,
                        finished_at,
                        nb_leads_processed,
                        nb_changes_detected,
                        nb_notifications_generated,
                        notes
                    FROM pipeline_runs
                    ORDER BY started_at DESC;
                """)
                runs_df = pd.DataFrame([dict(r) for r in cur.fetchall()])
    except Exception:
        pass

    return history_df, runs_df

@st.cache_data(ttl=60)
def load_avis():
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
                Scoring · NLP · Clustering · Recommandations
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("### 🗺️ Navigation")

        if "page" not in st.session_state:
            st.session_state.page = "🏠 Accueil"

        def nav_button(label):
            active = st.session_state.page == label
            prefix = "▸ " if active else "  "

            if st.button(
                    f"{prefix}{label}",
                    key=f"nav_{label}",
                    use_container_width=True,
                    type="primary" if active else "secondary"
            ):
                st.session_state.page = label

        # ── ACCUEIL ─────────────────────────────────────
        st.markdown("""
        <div style='margin-top:0.4rem; margin-bottom:0.35rem;
                    padding:0.5rem 0.7rem;
                    border-left:4px solid #7C5CFF;
                    background:rgba(124,92,255,0.08);
                    border-radius:8px;
                    font-size:0.78rem;
                    font-weight:700;
                    color:#F5F7FA;
                    letter-spacing:0.08em;
                    text-transform:uppercase;'>
            🏠 Accueil
        </div>
        """, unsafe_allow_html=True)
        nav_button("🏠 Accueil")

        # ── ANALYSE ─────────────────────────────────────
        st.markdown("""
        <div style='margin-top:0.85rem; margin-bottom:0.35rem;
                    padding:0.5rem 0.7rem;
                    border-left:4px solid #A78BFA;
                    background:rgba(167,139,250,0.08);
                    border-radius:8px;
                    font-size:0.78rem;
                    font-weight:700;
                    color:#A78BFA;
                    letter-spacing:0.08em;
                    text-transform:uppercase;'>
            🧠 Analyse intelligente
        </div>
        """, unsafe_allow_html=True)
        nav_button("🔍 Explorer les leads")
        nav_button("📊 Analyse du scoring")
        nav_button("🤖 Clusters K-Means")
        nav_button("🧠 Analyse NLP")
        nav_button("🔎 Détail lead")

        # ── ACTION COMMERCIALE ──────────────────────────
        st.markdown("""
        <div style='margin-top:0.85rem; margin-bottom:0.35rem;
                    padding:0.5rem 0.7rem;
                    border-left:4px solid #22C55E;
                    background:rgba(34,197,94,0.08);
                    border-radius:8px;
                    font-size:0.78rem;
                    font-weight:700;
                    color:#22C55E;
                    letter-spacing:0.08em;
                    text-transform:uppercase;'>
            💼 Action commerciale
        </div>
        """, unsafe_allow_html=True)
        nav_button("🎯 Recommandations")
        nav_button("✉️ Messages générés")
        nav_button("📞 Suivi des contacts")

        # ── SUPERVISION ─────────────────────────────────
        st.markdown("""
        <div style='margin-top:0.85rem; margin-bottom:0.35rem;
                    padding:0.5rem 0.7rem;
                    border-left:4px solid #F59E0B;
                    background:rgba(245,158,11,0.08);
                    border-radius:8px;
                    font-size:0.78rem;
                    font-weight:700;
                    color:#F59E0B;
                    letter-spacing:0.08em;
                    text-transform:uppercase;'>
            ⚙️ Supervision
        </div>
        """, unsafe_allow_html=True)
        nav_button("🔄 Monitoring & Notifications")

        # ── CARTE ───────────────────────────────────────────
        st.markdown("""
                <div style='margin-top:0.85rem; margin-bottom:0.35rem;
                            padding:0.5rem 0.7rem;
                            border-left:4px solid #14B8A6;
                            background:rgba(20,184,166,0.08);
                            border-radius:8px;
                            font-size:0.78rem;
                            font-weight:700;
                            color:#14B8A6;
                            letter-spacing:0.08em;
                            text-transform:uppercase;'>
                    🗺️ Géographie
                </div>
                """, unsafe_allow_html=True)
        nav_button("🗺️ Carte des leads")

        page = st.session_state.page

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
            <span style='color:#7C5CFF;'>●</span> Plateforme active
        </div>
        """, unsafe_allow_html=True)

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
        Plateforme intelligente de prospection commerciale assistée par IA
    </p>
    """, unsafe_allow_html=True)

    # ── Sécurisation colonnes optionnelles ────────────────────────────────
    df_home = df_full.copy()

    optional_cols = [
        "is_contacted", "contacted_at",
        "is_validated", "is_sent",
        "secteur_detected", "site_type",
        "pct_avis_positif", "bonus_strat"
    ]
    for col in optional_cols:
        if col not in df_home.columns:
            df_home[col] = None

    df_home["is_contacted"] = df_home["is_contacted"].fillna(False)

    # Charger messages générés si possible
    try:
        gm_df = load_generated_messages()
    except Exception:
        gm_df = pd.DataFrame()

    validated_count = 0
    sent_count = 0
    if not gm_df.empty:
        if "is_validated" in gm_df.columns:
            validated_count = int(gm_df["is_validated"].fillna(False).sum())
        if "is_sent" in gm_df.columns:
            sent_count = int(gm_df["is_sent"].fillna(False).sum())

    # ── KPIs principaux ───────────────────────────────────────────────────
    total_leads = len(df_home)
    score_moyen = df_home["score"].mean() if not df_home.empty else 0
    haute_priorite = int((df_home["priorite"] == "Haute").sum())
    non_contactes = int((df_home["is_contacted"] != True).sum())
    contactes = int((df_home["is_contacted"] == True).sum())
    sans_site = int((df_home["site_type"] == "none").sum()) if "site_type" in df_home.columns else 0

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    kpis = [
        (c1, total_leads, "Leads total", "base active"),
        (c2, f"{score_moyen:.1f}", "Score moyen", "/100"),
        (c3, haute_priorite, "Priorité haute", "à traiter"),
        (c4, non_contactes, "Non contactés", "à suivre"),
        (c5, contactes, "Contactés", "suivi CRM"),
        (c6, sans_site, "Sans site web", "opportunités"),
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

    # ── Résumé commercial / actions du jour ───────────────────────────────
    st.markdown("<div class='section-header'>⚡ Actions du jour</div>", unsafe_allow_html=True)

    haute_non_contactes = df_home[(df_home["priorite"] == "Haute") & (df_home["is_contacted"] != True)]
    moyenne_non_contactes = df_home[(df_home["priorite"] == "Moyenne") & (df_home["is_contacted"] != True)]

    a1, a2, a3, a4 = st.columns(4)
    with a1:
        st.markdown(f"""
        <div class='kpi-card' style='border-color:#E74C3C55;'>
            <div class='kpi-value' style='font-size:2rem;'>{len(haute_non_contactes)}</div>
            <div class='kpi-label'>À contacter aujourd'hui</div>
            <div class='kpi-sub'>Haute priorité non contactés</div>
        </div>
        """, unsafe_allow_html=True)
    with a2:
        st.markdown(f"""
        <div class='kpi-card' style='border-color:#F39C1255;'>
            <div class='kpi-value' style='font-size:2rem;'>{len(moyenne_non_contactes)}</div>
            <div class='kpi-label'>À planifier</div>
            <div class='kpi-sub'>Priorité moyenne non contactés</div>
        </div>
        """, unsafe_allow_html=True)
    with a3:
        st.markdown(f"""
        <div class='kpi-card' style='border-color:#2ECC7155;'>
            <div class='kpi-value' style='font-size:2rem;'>{validated_count}</div>
            <div class='kpi-label'>Messages validés</div>
            <div class='kpi-sub'>prêts pour usage commercial</div>
        </div>
        """, unsafe_allow_html=True)
    with a4:
        st.markdown(f"""
        <div class='kpi-card' style='border-color:#3498DB55;'>
            <div class='kpi-value' style='font-size:2rem;'>{sent_count}</div>
            <div class='kpi-label'>Envois simulés</div>
            <div class='kpi-sub'>workflow commercial</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Graphiques ligne 1 ────────────────────────────────────────────────
    col1, col2 = st.columns([1.15, 0.85])

    with col1:
        st.markdown("<div class='section-header'>📊 Score moyen par secteur</div>",
                    unsafe_allow_html=True)
        sect_scores = (df_home.groupby("secteur_detected")["score"]
                       .mean().sort_values(ascending=True).reset_index())
        sect_scores.columns = ["secteur", "score_moyen"]

        fig = px.bar(
            sect_scores,
            x="score_moyen",
            y="secteur",
            orientation="h",
            color="score_moyen",
            color_continuous_scale=["#E74C3C", "#F39C12", "#6C63FF"],
            labels={"score_moyen": "Score moyen", "secteur": ""},
            text=sect_scores["score_moyen"].round(1)
        )
        fig.update_traces(textposition="outside", textfont_size=11)
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            showlegend=False,
            coloraxis_showscale=False,
            height=360,
            margin=dict(l=0, r=40, t=10, b=0),
            xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)", range=[0, 100]),
            yaxis=dict(showgrid=False),
        )
        st.plotly_chart(fig, width="stretch")

    with col2:
        st.markdown("<div class='section-header'>🚦 Répartition des priorités</div>",
                    unsafe_allow_html=True)
        prio_counts = df_home["priorite"].value_counts().reset_index()
        prio_counts.columns = ["priorite", "nb"]

        fig2 = go.Figure(go.Pie(
            labels=prio_counts["priorite"],
            values=prio_counts["nb"],
            hole=0.6,
            marker_colors=[PRIORITY_COLORS.get(p, "#888") for p in prio_counts["priorite"]],
            textinfo="percent+label",
            textfont_size=12,
        ))
        fig2.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=360,
            margin=dict(l=0, r=0, t=10, b=0),
            showlegend=False,
            annotations=[dict(
                text=f"<b>{len(df_home)}</b><br>leads",
                x=0.5, y=0.5,
                font_size=16,
                font_color="#E0E0E0",
                showarrow=False
            )],
        )
        st.plotly_chart(fig2, width="stretch")

    # ── Graphiques ligne 2 ────────────────────────────────────────────────
    col3, col4 = st.columns(2)

    with col3:
        st.markdown("<div class='section-header'>📞 Statut de contact</div>",
                    unsafe_allow_html=True)
        contact_df = pd.DataFrame({
            "Statut": ["Contactés", "Non contactés"],
            "Nombre": [contactes, non_contactes]
        })
        fig3 = px.bar(
            contact_df,
            x="Statut",
            y="Nombre",
            color="Statut",
            color_discrete_map={
                "Contactés": "#2ECC71",
                "Non contactés": "#E74C3C"
            },
            text="Nombre"
        )
        fig3.update_traces(textposition="outside")
        fig3.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            showlegend=False,
            height=280,
            margin=dict(l=0, r=0, t=10, b=0),
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
            xaxis=dict(showgrid=False, title=""),
        )
        st.plotly_chart(fig3, width="stretch")

    with col4:
        st.markdown("<div class='section-header'>📈 Distribution des scores</div>",
                    unsafe_allow_html=True)
        fig4 = go.Figure()
        fig4.add_trace(go.Histogram(
            x=df_home["score"],
            nbinsx=20,
            marker_color="#6C63FF",
            opacity=0.85,
            marker_line_color="rgba(255,255,255,0.1)",
            marker_line_width=1,
        ))
        fig4.add_vline(
            x=df_home["score"].mean(),
            line_dash="dash",
            line_color="#F39C12",
            annotation_text=f"Moy: {df_home['score'].mean():.1f}",
            annotation_font_color="#F39C12"
        )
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
        st.plotly_chart(fig4, width="stretch")

    # ── Top leads à contacter ─────────────────────────────────────────────
    st.markdown("<div class='section-header'>🔥 Top leads à contacter</div>",
                unsafe_allow_html=True)

    top_contact = df_home[
        (df_home["is_contacted"] != True) &
        (df_home["priorite"].isin(["Haute", "Moyenne"]))
    ].sort_values(["priorite", "score"], ascending=[True, False]).head(10)

    if top_contact.empty:
        st.info("Tous les leads prioritaires semblent déjà contactés.")
    else:
        for _, row in top_contact.iterrows():
            site_icon = "❌" if row.get("site_type") == "none" else \
                "📱" if row.get("site_type") == "social" else \
                    "⚠️" if row.get("site_type") == "basic" else "✅"

            prio = row.get("priorite", "")
            score_color = "#E74C3C" if row["score"] >= 80 else \
                "#F39C12" if row["score"] >= 60 else "#2ECC71"

            nlp = ""
            if pd.notna(row.get("pct_avis_positif")):
                nlp = f"&nbsp;·&nbsp; 😊 {row['pct_avis_positif']:.0f}% positifs"

            # Afficher le lead + bouton sur la même ligne
            col_lead, col_btn = st.columns([5, 1])

            with col_lead:
                st.markdown(f"""
                <div class="lead-card">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:1rem;">
                        <div>
                            <div class="lead-name">{site_icon} {str(row['nom'])[:60]}</div>
                            <div class="lead-meta">
                                {row.get('secteur_detected', '—')} &nbsp;·&nbsp; {row.get('ville', '—')} &nbsp;·&nbsp;
                                ⭐ {row.get('note_moyenne', '—')} &nbsp;·&nbsp;
                                {int(row.get('nb_avis', 0) or 0)} avis {nlp}
                            </div>
                        </div>
                        <div style="display:flex; align-items:center; gap:0.8rem; flex-shrink:0;">
                            <span style="color:{score_color}; font-weight:700;">
                                {row['score']:.1f}
                            </span>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

            with col_btn:
                if st.button("🔎 Voir", key=f"detail_accueil_{row['id']}",
                             use_container_width=True):
                    st.session_state.page = "🔎 Détail lead"
                    st.session_state.selected_lead_id = int(row['id'])
                    st.rerun()

    # ── Résumé commercial rapide ──────────────────────────────────────────
    st.markdown("<div class='section-header'>📌 Résumé commercial</div>",
                unsafe_allow_html=True)

    summary_col1, summary_col2 = st.columns(2)

    with summary_col1:
        st.markdown(f"""
        <div class='lead-card'>
            <div class='lead-name'>📞 Prospection</div>
            <div class='lead-meta'>
                • {len(haute_non_contactes)} leads haute priorité non contactés<br>
                • {len(moyenne_non_contactes)} leads moyenne priorité non contactés<br>
                • {contactes} leads déjà contactés
            </div>
        </div>
        """, unsafe_allow_html=True)

    with summary_col2:
        st.markdown(f"""
        <div class='lead-card'>
            <div class='lead-name'>✉️ Messages commerciaux</div>
            <div class='lead-meta'>
                • {validated_count} messages validés<br>
                • {sent_count} envois simulés<br>
                • {sans_site} leads sans site web à forte opportunité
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

        # Affichage avec bouton Voir pour chaque lead
        import html as html_lib

        for _, row in df_s.head(per_page).iterrows():
            site_icon = "❌" if row.get("site_type") == "none" else \
                "📱" if row.get("site_type") == "social" else \
                    "⚠️" if row.get("site_type") == "basic" else "✅"

            score = float(row.get("score", 0) or 0)
            score_color = "#EF4444" if score >= 70 else \
                "#F59E0B" if score >= 40 else "#22C55E"
            nom = str(row.get('nom', '') or '')[:55]
            secteur = str(row.get('secteur_detected', '—') or '—')
            ville = str(row.get('ville', '—') or '—')
            cluster = str(row.get('cluster_label', '—') or '—')
            note = row.get('note_moyenne', '—')
            nb_avis = int(row.get('nb_avis', 0) or 0)
            pct_pos = row.get('pct_avis_positif')
            nlp_txt = f"· 😊 {float(pct_pos):.0f}%" if pd.notna(pct_pos) else ""
            note_txt = f"{float(note):.1f}" if pd.notna(note) else "—"

            col_info, col_meta, col_btn = st.columns([3, 2, 1])

            with col_info:
                st.markdown(f"**{site_icon} {nom}**")
                st.caption(f"{secteur} · {ville}")

            with col_meta:
                st.markdown(
                    f"⭐ {note_txt} · {nb_avis} avis {nlp_txt}"
                )
                st.caption(f"🔵 {cluster}")

            with col_btn:
                st.markdown(
                    f"<span style='color:{score_color}; font-weight:700; "
                    f"font-size:1.1rem;'>{score:.1f}</span>",
                    unsafe_allow_html=True
                )
                if st.button("🔎", key=f"detail_explorer_{row['id']}",
                             use_container_width=True):
                    st.session_state.page = "🔎 Détail lead"
                    st.session_state.selected_lead_id = int(row['id'])
                    st.rerun()

            st.divider()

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
        st.plotly_chart(fig, width="stretch")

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
        st.plotly_chart(fig2, width="stretch")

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
        st.plotly_chart(fig3, width="stretch")

    with col4:
        st.markdown("### 🌐 Score selon statut site web")
        site_labels = {"none": "❌ Aucun", "social": "📱 Social",
                       "basic": "⚠️ Basique", "real": "✅ Vrai site"}
        df_local = df.copy()
        df_local["site_label"] = df_local["site_type"].map(site_labels).fillna("Inconnu")

        fig4 = px.violin(
            df_local,
            x="site_label",
            y="score",
            color="site_label",
            color_discrete_map={
                "❌ Aucun": "#E74C3C",
                "📱 Social": "#F39C12",
                "⚠️ Basique": "#3498DB",
                "✅ Vrai site": "#2ECC71",
            },
            box=True,
            points=False,
            labels={"site_label": "", "score": "Score"},
        )
        fig4.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E0E0E0",
            height=320,
            margin=dict(l=0, r=0, t=10, b=0),
            showlegend=False,
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        )
        st.plotly_chart(fig4, width="stretch")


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
        st.plotly_chart(fig, width="stretch")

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
        st.plotly_chart(fig2, width="stretch")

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
        st.plotly_chart(fig3, width="stretch")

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
    st.markdown("## 🎯 Recommandations commerciales")
    st.caption("Priorisation des actions commerciales et offres recommandées par lead.")

    if "urgence_reco" not in df.columns or df["urgence_reco"].isna().all():
        st.warning("⚠️ Les recommandations n'ont pas encore été calculées.")
        st.code("python recommandation_engine.py", language="bash")
        st.info("Lancez cette commande pour générer les recommandations.")
        return

    df_reco = df[df["urgence_reco"].notna()].copy()

    # sécurisation colonnes optionnelles
    optional_cols = [
        "type_offre", "raison_reco", "recommandation",
        "is_contacted", "secteur_detected", "note_moyenne", "nb_avis"
    ]
    for col in optional_cols:
        if col not in df_reco.columns:
            df_reco[col] = None

    df_reco["is_contacted"] = df_reco["is_contacted"].fillna(False)

    # sous-ensembles
    haute = df_reco[df_reco["urgence_reco"] == "Immédiate"]
    moyenne = df_reco[df_reco["urgence_reco"] == "Planifiée"]
    faible = df_reco[df_reco["urgence_reco"] == "Long terme"]

    haute_non_contactes = haute[haute["is_contacted"] != True]
    moyenne_non_contactes = moyenne[moyenne["is_contacted"] != True]

    if "type_offre" in df_reco.columns and not df_reco["type_offre"].isna().all():
        top_offre = df_reco["type_offre"].value_counts().index[0]
    else:
        top_offre = "—"

    # ── KPIs synthèse ────────────────────────────────────────────────
    c1, c2, c3, c4 = st.columns(4)
    cards = [
        (c1, len(haute_non_contactes), "À traiter maintenant", "haute priorité non contactés", "#EF4444"),
        (c2, len(moyenne_non_contactes), "À planifier", "priorité moyenne non contactés", "#F59E0B"),
        (c3, len(faible), "Nurturing", "suivi long terme", "#22C55E"),
        (c4, top_offre, "Offre dominante", "recommandation la plus fréquente", "#7C5CFF"),
    ]

    for col, val, label, sub, color in cards:
        with col:
            st.markdown(f"""
            <div class='kpi-card' style='border-color:{color}55;'>
                <div class='kpi-value' style='font-size:2rem; color:#F5F7FA;'>{val}</div>
                <div class='kpi-label'>{label}</div>
                <div class='kpi-sub'>{sub}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Graphiques recommandations ───────────────────────────────────
    col_g1, col_g2 = st.columns(2)

    with col_g1:
        if "type_offre" in df_reco.columns and not df_reco["type_offre"].isna().all():
            df_offres = df_reco["type_offre"].value_counts().reset_index()
            df_offres.columns = ["Type d'offre", "Nombre"]

            fig = px.bar(
                df_offres,
                x="Nombre",
                y="Type d'offre",
                orientation="h",
                title="📦 Répartition des offres recommandées",
                color="Nombre",
                color_continuous_scale=["#7C5CFF", "#EF4444"]
            )
            fig.update_layout(
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                font_color="#F5F7FA",
                showlegend=False,
                margin=dict(l=0, r=0, t=40, b=0),
                coloraxis_showscale=False
            )
            st.plotly_chart(fig, width="stretch")

    with col_g2:
        urgence_counts = df_reco["urgence_reco"].value_counts()
        fig2 = px.pie(
            values=urgence_counts.values,
            names=urgence_counts.index,
            title="⏱️ Répartition des urgences",
            color=urgence_counts.index,
            color_discrete_map={
                "Immédiate": "#EF4444",
                "Planifiée": "#F59E0B",
                "Long terme": "#22C55E",
            },
            hole=0.5,
        )
        fig2.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font_color="#F5F7FA",
            margin=dict(l=0, r=0, t=40, b=0),
            showlegend=True
        )
        st.plotly_chart(fig2, width="stretch")

    # ── Filtres ──────────────────────────────────────────────────────
    st.markdown("<div class='section-header'>📋 Filtrer les recommandations</div>", unsafe_allow_html=True)

    col_f1, col_f2, col_f3, col_f4 = st.columns(4)

    with col_f1:
        filtre_urgence = st.selectbox(
            "Urgence",
            ["Toutes", "Immédiate", "Planifiée", "Long terme"]
        )

    with col_f2:
        if "type_offre" in df_reco.columns:
            offres_dispo = ["Tous"] + sorted(df_reco["type_offre"].dropna().unique().tolist())
            filtre_offre = st.selectbox("Type d'offre", offres_dispo)
        else:
            filtre_offre = "Tous"

    with col_f3:
        secteurs_dispo = ["Tous"] + sorted(df_reco["secteur_detected"].dropna().unique().tolist())
        filtre_secteur = st.selectbox("Secteur", secteurs_dispo)

    with col_f4:
        filtre_contact = st.selectbox(
            "Statut contact",
            ["Tous", "Contactés", "Non contactés"]
        )

    df_filtered = df_reco.copy()

    if filtre_urgence != "Toutes":
        df_filtered = df_filtered[df_filtered["urgence_reco"] == filtre_urgence]

    if filtre_offre != "Tous" and "type_offre" in df_filtered.columns:
        df_filtered = df_filtered[df_filtered["type_offre"] == filtre_offre]

    if filtre_secteur != "Tous":
        df_filtered = df_filtered[df_filtered["secteur_detected"] == filtre_secteur]

    if filtre_contact == "Contactés":
        df_filtered = df_filtered[df_filtered["is_contacted"] == True]
    elif filtre_contact == "Non contactés":
        df_filtered = df_filtered[df_filtered["is_contacted"] != True]

    st.markdown(f"**{len(df_filtered)} leads** correspondent aux filtres sélectionnés.")

    # ── Cartes recommandations ───────────────────────────────────────
    st.markdown("<div class='section-header'>💼 Recommandations par priorité</div>", unsafe_allow_html=True)

    config = [
        ("Immédiate", "🔴 À traiter immédiatement", "#EF4444", True),
        ("Planifiée", "🟡 À planifier", "#F59E0B", False),
        ("Long terme", "🟢 Nurturing / suivi long terme", "#22C55E", False),
    ]

    for urgence, titre, color, expanded in config:
        df_group = df_filtered[df_filtered["urgence_reco"] == urgence]
        if df_group.empty:
            continue

        with st.expander(f"{titre} ({len(df_group)} leads)", expanded=expanded):
            for _, row in df_group.iterrows():
                nom = row.get("nom", "—")
                score = row.get("score", 0)
                secteur = row.get("secteur_detected", "—")
                ville = row.get("ville", "—")
                action = row.get("recommandation", "—")
                offre = row.get("type_offre", "—")
                raison = row.get("raison_reco", "—")

                nb_avis_val = row.get("nb_avis", 0)
                nb_avis = 0 if pd.isna(nb_avis_val) else int(nb_avis_val)

                note_val = row.get("note_moyenne", 0)
                note = 0 if pd.isna(note_val) else round(float(note_val), 1)

                contact_status = "✅ Contacté" if bool(row.get("is_contacted")) else "❌ Non contacté"

                st.markdown(f"""
                <div class='lead-card' style='border-left:4px solid {color};'>
                    <div style='display:flex; justify-content:space-between; align-items:flex-start; gap:1rem;'>
                        <div style='flex:1;'>
                            <div class='lead-name'>{nom}</div>
                            <div class='lead-meta'>
                                {secteur} · {ville} · ⭐ {note}/5 · 💬 {nb_avis} avis · {contact_status}
                            </div>
                            <div style='margin-top:0.8rem; font-weight:700; color:{color};'>
                                🎯 {action}
                            </div>
                            <div style='margin-top:0.4rem; color:rgba(245,247,250,0.7); font-size:0.9rem;'>
                                💡 {raison}
                            </div>
                            <div style='margin-top:0.7rem; display:flex; gap:0.9rem; flex-wrap:wrap; font-size:0.82rem; color:rgba(245,247,250,0.6);'>
                                <span>📦 {offre}</span>
                                <span>⏱️ {urgence}</span>
                            </div>
                        </div>
                        <div style='text-align:right; min-width:90px;'>
                            <div class='score-badge' style='color:{color}; background:rgba(255,255,255,0.04);'>
                                {score:.1f}
                            </div>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

    # ── Tableau résumé ───────────────────────────────────────────────
    st.markdown("<div class='section-header'>📄 Tableau résumé</div>", unsafe_allow_html=True)

    cols_preview = [
        "nom", "secteur_detected", "ville", "score", "priorite",
        "urgence_reco", "type_offre", "recommandation", "is_contacted"
    ]
    cols_preview = [c for c in cols_preview if c in df_filtered.columns]

    preview_df = df_filtered[cols_preview].copy()
    if "score" in preview_df.columns:
        preview_df["score"] = preview_df["score"].round(1)

    st.dataframe(preview_df, width="stretch", height=320)

    # ── Export ───────────────────────────────────────────────────────
    st.markdown("---")
    cols_export = [c for c in [
        "nom", "secteur_detected", "ville", "score", "priorite",
        "urgence_reco", "type_offre", "recommandation", "raison_reco",
        "nb_avis", "note_moyenne", "site_type", "telephone", "is_contacted"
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
        st.plotly_chart(fig, width="stretch")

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
            st.plotly_chart(fig2, width="stretch")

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

def page_monitoring():
    st.markdown("## 🔄 Monitoring & Notifications")
    st.markdown("Suivi des exécutions du pipeline, changements détectés et alertes générées.")

    notifications_df = load_notifications()
    history_df, runs_df = load_history_and_runs()

    # ── KPIs ─────────────────────────────────────────────────────────────
    nb_runs = len(runs_df)
    nb_success = 0
    if not runs_df.empty and "status" in runs_df.columns:
        nb_success = (runs_df["status"] == "success").sum()

    nb_changes = len(history_df)
    nb_notifs = len(notifications_df)
    nb_unread = 0
    if not notifications_df.empty and "is_read" in notifications_df.columns:
        nb_unread = (~notifications_df["is_read"].fillna(False)).sum()

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("Runs pipeline", nb_runs)
    with c2:
        st.metric("Runs réussis", nb_success)
    with c3:
        st.metric("Changements détectés", nb_changes)
    with c4:
        st.metric("Notifications non lues", nb_unread)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Derniers runs ────────────────────────────────────────────────────
    st.markdown("### 🚀 Historique des exécutions du pipeline")
    if runs_df.empty:
        st.info("Aucun run enregistré dans pipeline_runs.")
    else:
        runs_show = runs_df.copy()

        if "started_at" in runs_show.columns:
            runs_show["started_at"] = pd.to_datetime(runs_show["started_at"], errors="coerce")
        if "finished_at" in runs_show.columns:
            runs_show["finished_at"] = pd.to_datetime(runs_show["finished_at"], errors="coerce")

        if "started_at" in runs_show.columns and "finished_at" in runs_show.columns:
            runs_show["duration_sec"] = (
                runs_show["finished_at"] - runs_show["started_at"]
            ).dt.total_seconds().round(1)

        rename = {
            "id": "ID",
            "run_type": "Type",
            "status": "Statut",
            "started_at": "Début",
            "finished_at": "Fin",
            "duration_sec": "Durée (s)",
            "nb_leads_processed": "Leads traités",
            "nb_changes_detected": "Changements",
            "nb_notifications_generated": "Notifications",
            "notes": "Notes",
        }
        runs_show.rename(columns=rename, inplace=True)

        cols_runs = [c for c in [
            "ID", "Type", "Statut", "Début", "Fin", "Durée (s)",
            "Leads traités", "Changements", "Notifications", "Notes"
        ] if c in runs_show.columns]

        st.dataframe(
            runs_show[cols_runs],
            width="stretch",
            height=260,
        )

    # ── Répartition runs + notifications ─────────────────────────────────
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### 📊 Statut des runs")
        if not runs_df.empty and "status" in runs_df.columns:
            status_counts = runs_df["status"].value_counts().reset_index()
            status_counts.columns = ["status", "count"]

            fig = px.pie(
                status_counts,
                names="status",
                values="count",
                hole=0.45,
                color="status",
                color_discrete_map={
                    "success": "#2ECC71",
                    "failed": "#E74C3C",
                    "started": "#F39C12",
                },
            )
            fig.update_layout(
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font_color="#E0E0E0",
                height=320,
                margin=dict(l=0, r=0, t=10, b=0),
                showlegend=True,
            )
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("Aucune donnée de run disponible.")

    with col2:
        st.markdown("### 🔔 Répartition des notifications")
        if not notifications_df.empty and "level" in notifications_df.columns:
            notif_counts = notifications_df["level"].value_counts().reset_index()
            notif_counts.columns = ["level", "count"]

            fig2 = px.bar(
                notif_counts,
                x="level",
                y="count",
                color="level",
                color_discrete_map={
                    "success": "#2ECC71",
                    "info": "#3498DB",
                    "warning": "#F39C12",
                    "danger": "#E74C3C",
                },
                text="count",
            )
            fig2.update_traces(textposition="outside")
            fig2.update_layout(
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font_color="#E0E0E0",
                showlegend=False,
                height=320,
                margin=dict(l=0, r=0, t=10, b=0),
                yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                xaxis=dict(showgrid=False, title=""),
            )
            st.plotly_chart(fig2, width="stretch")
        else:
            st.info("Aucune notification disponible.")

    # ── Historique des changements ────────────────────────────────────────
    st.markdown("### 🧩 Derniers changements détectés")
    if history_df.empty:
        st.info("Aucun changement détecté pour le moment.")
    else:
        history_show = history_df.copy()
        if "detected_at" in history_show.columns:
            history_show["detected_at"] = pd.to_datetime(history_show["detected_at"], errors="coerce")

        severity_filter = st.selectbox(
            "Filtrer par sévérité",
            ["Toutes", "high", "medium", "low"],
            index=0,
            key="monitoring_severity_filter"
        )

        if severity_filter != "Toutes" and "severity" in history_show.columns:
            history_show = history_show[history_show["severity"] == severity_filter]

        rename_hist = {
            "lead_id": "Lead ID",
            "lead_nom": "Lead",
            "field_name": "Champ",
            "old_value": "Ancienne valeur",
            "new_value": "Nouvelle valeur",
            "change_type": "Type de changement",
            "severity": "Sévérité",
            "detected_at": "Détecté le",
        }
        history_show.rename(columns=rename_hist, inplace=True)

        cols_hist = [c for c in [
            "Lead ID", "Lead", "Champ", "Ancienne valeur", "Nouvelle valeur",
            "Type de changement", "Sévérité", "Détecté le"
        ] if c in history_show.columns]

        st.dataframe(
            history_show[cols_hist].head(200),
            width="stretch",
            height=320,
        )

    # ── Notifications récentes ────────────────────────────────────────────
    st.markdown("### 📨 Notifications récentes")
    if notifications_df.empty:
        st.info("Aucune notification enregistrée.")
    else:
        notif_filtered = notifications_df.copy()

        level_filter = st.selectbox(
            "Filtrer par niveau de notification",
            ["Toutes", "danger", "warning", "info", "success"],
            index=0,
            key="monitoring_level_filter"
        )

        if level_filter != "Toutes" and "level" in notif_filtered.columns:
            notif_filtered = notif_filtered[notif_filtered["level"] == level_filter]

        color_map = {
            "danger": "#E74C3C",
            "warning": "#F39C12",
            "info": "#3498DB",
            "success": "#2ECC71",
        }
        emoji_map = {
            "danger": "🚨",
            "warning": "⚠️",
            "info": "ℹ️",
            "success": "✅",
        }

        for _, row in notif_filtered.head(50).iterrows():
            level = row.get("level", "info")
            color = color_map.get(level, "#888")
            emoji = emoji_map.get(level, "ℹ️")
            title = row.get("title", "Notification")
            message = row.get("message", "")
            lead_nom = row.get("lead_nom", "Lead")
            created_at = row.get("created_at", "")

            st.markdown(f"""
            <div style='background:rgba(255,255,255,0.04);
                        border-left:4px solid {color};
                        border-radius:10px;
                        padding:12px 16px;
                        margin-bottom:10px;'>
                <div style='display:flex;justify-content:space-between;align-items:center;gap:10px;'>
                    <div style='font-weight:700;color:{color};'>
                        {emoji} {title}
                    </div>
                    <div style='font-size:0.75rem;color:rgba(255,255,255,0.4);'>
                        {created_at}
                    </div>
                </div>
                <div style='font-size:0.88rem;color:rgba(255,255,255,0.72);margin-top:6px;'>
                    <b>{lead_nom}</b> — {message}
                </div>
            </div>
            """, unsafe_allow_html=True)

@st.cache_data(ttl=30)
def load_generated_messages() -> pd.DataFrame:
    query = """
        SELECT
            gm.id,
            gm.lead_id,
            l.nom,
            l.secteur_detected,
            l.ville,
            l.score,
            l.priorite,
            gm.channel,
            gm.subject,
            gm.message,
            gm.edited_message,
            gm.is_validated,
            gm.is_sent,
            gm.sent_at,
            gm.generated_at
        FROM lead_generated_messages gm
        JOIN leads l ON l.id = gm.lead_id
        ORDER BY gm.generated_at DESC;
    """
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            return pd.read_sql(query, conn)
    except Exception:
        return pd.DataFrame(columns=[
            "id", "lead_id", "nom", "secteur_detected", "ville",
            "score", "priorite", "channel", "subject", "message",
            "edited_message", "is_validated", "is_sent", "sent_at", "generated_at"
        ])

def update_generated_message(message_id: int, edited_message: str):
    query = """
        UPDATE lead_generated_messages
        SET edited_message = %s
        WHERE id = %s;
    """
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (edited_message, message_id))
        conn.commit()


def validate_generated_message(message_id: int):
    query = """
        UPDATE lead_generated_messages
        SET is_validated = TRUE
        WHERE id = %s;
    """
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (message_id,))
        conn.commit()


def mark_message_as_sent(message_id: int):
    query = """
        UPDATE lead_generated_messages
        SET is_sent = TRUE,
            sent_at = NOW()
        WHERE id = %s;
    """
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (message_id,))
        conn.commit()

def page_generated_messages():
    st.markdown("## ✉️ Messages générés par IA")
    st.caption("Messages commerciaux personnalisés générés automatiquement pour les leads.")

    df = load_generated_messages()

    if df.empty:
        st.warning("Aucun message généré disponible.")
        return

    optional_cols = [
        "subject", "edited_message", "is_validated", "is_sent",
        "secteur_detected", "ville", "score", "priorite", "channel"
    ]
    for col in optional_cols:
        if col not in df.columns:
            df[col] = None

    df["is_validated"] = df["is_validated"].fillna(False)
    df["is_sent"] = df["is_sent"].fillna(False)

    # KPIs
    c1, c2, c3, c4 = st.columns(4)
    cards = [
        (c1, len(df), "Messages total", "générés par IA", "#7C5CFF"),
        (c2, df["lead_id"].nunique(), "Leads couverts", "avec messages générés", "#3B82F6"),
        (c3, int(df["is_validated"].sum()), "Messages validés", "prêts pour revue", "#22C55E"),
        (c4, int(df["is_sent"].sum()), "Envois simulés", "workflow commercial", "#F59E0B"),
    ]
    for col, val, label, sub, color in cards:
        with col:
            st.markdown(f"""
            <div class='kpi-card' style='border-color:{color}55;'>
                <div class='kpi-value' style='font-size:2rem; color:#F5F7FA;'>{val}</div>
                <div class='kpi-label'>{label}</div>
                <div class='kpi-sub'>{sub}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # Filtres
    st.markdown("<div class='section-header'>🔎 Filtrer les messages</div>", unsafe_allow_html=True)

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        channels = ["Tous"] + sorted(df["channel"].dropna().astype(str).unique().tolist())
        selected_channel = st.selectbox("Canal", channels)

    with col2:
        priorities = ["Toutes"] + sorted(df["priorite"].dropna().astype(str).unique().tolist())
        selected_priority = st.selectbox("Priorité", priorities)

    with col3:
        status_options = ["Tous", "Validé", "Non validé", "Envoi simulé", "Non envoyé"]
        selected_status = st.selectbox("Statut", status_options)

    with col4:
        lead_names = ["Tous"] + sorted(df["nom"].dropna().astype(str).unique().tolist())
        selected_lead = st.selectbox("Lead", lead_names)

    filtered = df.copy()

    if selected_channel != "Tous":
        filtered = filtered[filtered["channel"] == selected_channel]

    if selected_priority != "Toutes":
        filtered = filtered[filtered["priorite"] == selected_priority]

    if selected_status == "Validé":
        filtered = filtered[filtered["is_validated"] == True]
    elif selected_status == "Non validé":
        filtered = filtered[filtered["is_validated"] != True]
    elif selected_status == "Envoi simulé":
        filtered = filtered[filtered["is_sent"] == True]
    elif selected_status == "Non envoyé":
        filtered = filtered[filtered["is_sent"] != True]

    if selected_lead != "Tous":
        filtered = filtered[filtered["nom"] == selected_lead]

    st.markdown(f"**{len(filtered)} messages** correspondent aux filtres sélectionnés.")

    if filtered.empty:
        st.info("Aucun message ne correspond aux filtres choisis.")
        return

    # Graphique
    channel_counts = filtered["channel"].value_counts().reset_index()
    channel_counts.columns = ["channel", "count"]

    fig = px.bar(
        channel_counts,
        x="channel",
        y="count",
        title="📊 Répartition des messages par canal",
        color="count",
        color_continuous_scale=["#7C5CFF", "#22C55E"]
    )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#F5F7FA",
        showlegend=False,
        coloraxis_showscale=False,
        margin=dict(l=0, r=0, t=40, b=0),
    )
    st.plotly_chart(fig, width="stretch")

    st.markdown("<div class='section-header'>💼 Gestion des messages</div>", unsafe_allow_html=True)

    for _, row in filtered.head(12).iterrows():
        message_id = row["id"]
        original_message = row["message"]

        current_message = (
            row["edited_message"]
            if pd.notna(row["edited_message"]) and str(row["edited_message"]).strip()
            else original_message
        )

        channel = str(row.get("channel", "")).upper()
        score_val = row.get("score", 0)
        score_display = "—" if pd.isna(score_val) else f"{float(score_val):.1f}"

        lead_name = row.get("nom", "—")
        secteur = row.get("secteur_detected", "—")
        ville = row.get("ville", "—")
        priorite = row.get("priorite", "—")

        validated = bool(row.get("is_validated"))
        sent = bool(row.get("is_sent"))

        if sent:
            border_color = "#F59E0B"
            status_text = "✅ Validé · 🧪 Envoi simulé"
        elif validated:
            border_color = "#22C55E"
            status_text = "✅ Validé · ✉️ Non envoyé"
        else:
            border_color = "#7C5CFF"
            status_text = "🟡 Non validé · ✉️ Non envoyé"

        st.markdown(f"""
        <div style='background:#171A21;
                    border:1px solid rgba(255,255,255,0.06);
                    border-left:4px solid {border_color};
                    border-radius:14px;
                    padding:16px 18px;
                    margin-bottom:14px;'>
            <div style='display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;'>
                <div>
                    <div style='font-size:1.05rem;font-weight:700;color:#F5F7FA;'>
                        {lead_name} — {channel}
                    </div>
                    <div style='font-size:0.86rem;color:rgba(245,247,250,0.55);margin-top:4px;'>
                        Score: {score_display} · Priorité: {priorite} · Secteur: {secteur} · Ville: {ville}
                    </div>
                    <div style='font-size:0.88rem;color:#F5F7FA;margin-top:8px;'>
                        {status_text}
                    </div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        if pd.notna(row["subject"]) and str(row["subject"]).strip():
            st.markdown(f"**Sujet :** {row['subject']}")

        edited_text = st.text_area(
            label=f"message_{message_id}",
            value=current_message,
            height=120,
            key=f"generated_message_{message_id}"
        )

        b1, b2, b3 = st.columns(3)

        with b1:
            if st.button("💾 Modifier", key=f"save_{message_id}", use_container_width=True):
                update_generated_message(message_id, edited_text)
                st.cache_data.clear()
                st.success("Message modifié.")
                st.rerun()

        with b2:
            if st.button("✅ Valider", key=f"validate_{message_id}", use_container_width=True):
                update_generated_message(message_id, edited_text)
                validate_generated_message(message_id)
                st.cache_data.clear()
                st.success("Message validé.")
                st.rerun()

        with b3:
            disabled_send = not validated or sent
            if st.button(
                "📨 Marquer comme envoyé",
                key=f"send_{message_id}",
                disabled=disabled_send,
                use_container_width=True
            ):
                update_generated_message(message_id, edited_text)
                mark_message_as_sent(message_id)
                st.cache_data.clear()
                st.success("Message marqué comme envoyé (simulation).")
                st.rerun()

        st.markdown("<br>", unsafe_allow_html=True)


def mark_lead_as_contacted(lead_id: int):
    query = """
        UPDATE leads
        SET is_contacted = TRUE,
            contacted_at = NOW()
        WHERE id = %s;
    """
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (lead_id,))
        conn.commit()

def mark_lead_as_not_contacted(lead_id: int):
    query = """
        UPDATE leads
        SET is_contacted = FALSE,
            contacted_at = NULL
        WHERE id = %s;
    """
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (lead_id,))
        conn.commit()

def page_contact_tracking(df: pd.DataFrame):
    st.markdown("## 📞 Suivi des contacts")
    st.caption("Pilotage commercial des leads déjà contactés et de ceux restant à traiter.")

    if "is_contacted" not in df.columns:
        st.warning("La colonne is_contacted n'existe pas encore dans la base.")
        return

    df_local = df.copy()
    df_local["is_contacted"] = df_local["is_contacted"].fillna(False)

    if "contacted_at" not in df_local.columns:
        df_local["contacted_at"] = None

    # KPIs
    total_leads = len(df_local)
    contacted = int(df_local["is_contacted"].sum())
    not_contacted = total_leads - contacted
    contact_rate = (contacted / total_leads * 100) if total_leads > 0 else 0

    high_not_contacted = 0
    if "priorite" in df_local.columns:
        high_not_contacted = int(
            ((df_local["priorite"] == "Haute") & (df_local["is_contacted"] != True)).sum()
        )

    c1, c2, c3, c4 = st.columns(4)
    cards = [
        (c1, total_leads, "Leads total", "base suivie", "#7C5CFF"),
        (c2, contacted, "Déjà contactés", "suivi CRM", "#22C55E"),
        (c3, not_contacted, "Non contactés", "restent à traiter", "#EF4444"),
        (c4, f"{contact_rate:.1f}%", "Taux de contact", f"{high_not_contacted} haute priorité en attente", "#F59E0B"),
    ]
    for col, val, label, sub, color in cards:
        with col:
            st.markdown(f"""
            <div class='kpi-card' style='border-color:{color}55;'>
                <div class='kpi-value' style='font-size:2rem; color:#F5F7FA;'>{val}</div>
                <div class='kpi-label'>{label}</div>
                <div class='kpi-sub'>{sub}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # Filtres
    st.markdown("<div class='section-header'>🔎 Filtrer les leads</div>", unsafe_allow_html=True)

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        status_filter = st.selectbox(
            "Statut de contact",
            ["Tous", "Contactés", "Non contactés"]
        )

    with col2:
        priority_filter = st.selectbox(
            "Priorité",
            ["Toutes", "Haute", "Moyenne", "Faible"]
        )

    with col3:
        sector_options = ["Tous"] + sorted(
            df_local["secteur_detected"].dropna().astype(str).unique().tolist()
        )
        sector_filter = st.selectbox("Secteur", sector_options)

    with col4:
        lead_names = ["Tous"] + sorted(df_local["nom"].dropna().astype(str).unique().tolist())
        lead_filter = st.selectbox("Lead", lead_names)

    filtered = df_local.copy()

    if status_filter == "Contactés":
        filtered = filtered[filtered["is_contacted"] == True]
    elif status_filter == "Non contactés":
        filtered = filtered[filtered["is_contacted"] != True]

    if priority_filter != "Toutes":
        filtered = filtered[filtered["priorite"] == priority_filter]

    if sector_filter != "Tous":
        filtered = filtered[filtered["secteur_detected"] == sector_filter]

    if lead_filter != "Tous":
        filtered = filtered[filtered["nom"] == lead_filter]

    st.markdown(f"**{len(filtered)} leads** correspondent aux filtres sélectionnés.")

    if filtered.empty:
        st.info("Aucun lead ne correspond aux filtres choisis.")
        return

    # Vue d’ensemble pleine largeur
    st.markdown("<div class='section-header'>📊 Vue d’ensemble</div>", unsafe_allow_html=True)

    status_counts = pd.DataFrame({
        "status": ["Contactés", "Non contactés"],
        "count": [contacted, not_contacted]
    })

    fig = px.bar(
        status_counts,
        x="status",
        y="count",
        color="status",
        color_discrete_map={
            "Contactés": "#22C55E",
            "Non contactés": "#EF4444"
        },
        text="count",
        title="Répartition des leads par statut"
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#F5F7FA",
        showlegend=False,
        margin=dict(l=0, r=0, t=40, b=0),
        height=420,
        yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        xaxis=dict(showgrid=False, title="")
    )
    st.plotly_chart(fig, width="stretch")

    # Gestion des contacts
    st.markdown("<div class='section-header'>💼 Gestion des contacts</div>", unsafe_allow_html=True)

    for _, row in filtered.head(20).iterrows():
        lead_id = int(row["id"])
        lead_name = row.get("nom", "—")
        score_val = row.get("score", 0)
        score_display = "—" if pd.isna(score_val) else f"{float(score_val):.1f}"
        priorite = row.get("priorite", "—")
        secteur = row.get("secteur_detected", "—")
        ville = row.get("ville", "—")

        is_contacted = bool(row.get("is_contacted"))
        contacted_at = row.get("contacted_at", None)

        if is_contacted:
            border_color = "#22C55E"
            status_text = "✅ Contacté"
            date_text = f"Contacté le : {contacted_at}" if pd.notna(contacted_at) else "Contact déjà enregistré"
        else:
            border_color = "#EF4444"
            status_text = "❌ Non contacté"
            date_text = "À traiter dans le workflow commercial"

        st.markdown(f"""
            <div style='background:#171A21;
                        border:1px solid rgba(255,255,255,0.06);
                        border-left:4px solid {border_color};
                        border-radius:14px;
                        padding:16px 18px;
                        margin-bottom:14px;'>
                <div style='display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;'>
                    <div>
                        <div style='font-size:1.05rem;font-weight:700;color:#F5F7FA;'>
                            {lead_name}
                        </div>
                        <div style='font-size:0.86rem;color:rgba(245,247,250,0.55);margin-top:4px;'>
                            Score: {score_display} · Priorité: {priorite} · Secteur: {secteur} · Ville: {ville}
                        </div>
                        <div style='font-size:0.9rem;color:#F5F7FA;margin-top:8px;'>
                            {status_text}
                        </div>
                        <div style='font-size:0.84rem;color:rgba(245,247,250,0.6);margin-top:4px;'>
                            {date_text}
                        </div>
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)

        b1, b2 = st.columns(2)

        with b1:
            if st.button(
                    "☎️ Marquer comme contacté",
                    key=f"contacted_{lead_id}",
                    use_container_width=True,
                    disabled=is_contacted
            ):
                mark_lead_as_contacted(lead_id)
                st.cache_data.clear()
                st.success("Lead marqué comme contacté.")
                st.rerun()

        with b2:
            if st.button(
                    "↩️ Remettre non contacté",
                    key=f"not_contacted_{lead_id}",
                    use_container_width=True,
                    disabled=not is_contacted
            ):
                mark_lead_as_not_contacted(lead_id)
                st.cache_data.clear()
                st.success("Lead remis en non contacté.")
                st.rerun()

        # ── Feedback uniquement si contacté ──────────────────────────────
        if is_contacted:
            render_feedback_buttons(lead_id, lead_name)

        st.markdown("<br>", unsafe_allow_html=True)

        # ── Analyse feedback — EN DEHORS de la boucle ────────────────────────
    st.markdown("---")
    st.markdown("## 📊 Analyse du feedback — Validation du scoring")
    render_feedback_analysis()

    # ── Boucle de feedback automatique ──────────────────────────
    st.markdown("---")
    st.markdown("## 🔄 Ajustement automatique des poids")

    from feedback_loop import load_feedback_data
    nb_feedbacks = len(load_feedback_data())

    col_fb1, col_fb2 = st.columns([2, 1])

    with col_fb1:
        st.info(f"**{nb_feedbacks} feedbacks enregistrés** — minimum 20 requis pour l'ajustement automatique.")
        poids_actuels = charger_poids()
        st.markdown("**Poids actuels du scoring :**")
        poids_df = pd.DataFrame([
            {"Dimension": k.replace("score_", "").replace("_", " ").title(), "Poids (pts)": v}
            for k, v in poids_actuels.items()
        ])
        st.dataframe(poids_df, hide_index=True, use_container_width=True)

    with col_fb2:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button(
                "🔄 Ajuster les poids",
                use_container_width=True,
                disabled=nb_feedbacks < 20,
                help="Nécessite au minimum 20 feedbacks (converti/refusé)"
        ):
            with st.spinner("Calcul des poids optimaux..."):
                result = run_feedback_loop()

            if result['status'] == 'success':
                st.success("✅ Poids ajustés avec succès !")
                st.cache_data.clear()
                st.rerun()
            elif result['status'] == 'insufficient_data':
                st.warning(f"⚠️ {result['nb_feedbacks']}/20 feedbacks minimum requis")
            else:
                st.info("ℹ️ Pas assez de données pour ajuster les poids")

        if nb_feedbacks < 20:
            st.caption(f"Il manque {20 - nb_feedbacks} feedback(s) pour activer l'ajustement")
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
    elif page == "🔄 Monitoring & Notifications":
        page_monitoring()
    elif page == "✉️ Messages générés":
        page_generated_messages()
    elif page == "📞 Suivi des contacts":
        page_contact_tracking(df_filtered)
    elif page == "🗺️ Carte des leads":
        page_carte()
    elif page == "🔎 Détail lead":
        page_detail_lead(df_full)


if __name__ == "__main__":
    main()