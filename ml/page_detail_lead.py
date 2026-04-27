"""
page_detail_lead.py — Fiche complète d'un lead avec radar chart
À intégrer dans dashboard.py

Contenu :
  - Header avec score + priorité + badges
  - Radar chart scoring (6 dimensions)
  - Infos générales + sentiment NLP
  - Recommandation + type d'offre
  - Messages LLM générés (email / LinkedIn / appel)
  - Avis Google récents

Intégration dans dashboard.py :
    from page_detail_lead import page_detail_lead

    # Dans render_sidebar(), section ANALYSE :
    nav_button("🔎 Détail lead")

    # Dans main() :
    elif page == "🔎 Détail lead":
        page_detail_lead(df_full)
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
from export_pdf import generate_lead_pdf
load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# ── Couleurs dashboard ────────────────────────────────────────────────────────
COLORS = {
    "primary":  "#7C5CFF",
    "success":  "#22C55E",
    "warning":  "#F59E0B",
    "danger":   "#EF4444",
    "info":     "#3B82F6",
    "dark":     "#0B0B0F",
    "card":     "#171A21",
    "text":     "#F5F7FA",
    "teal":     "#14B8A6",
}

PRIORITY_COLORS = {
    "Haute":   "#EF4444",
    "Moyenne": "#F59E0B",
    "Faible":  "#22C55E",
}

PRIORITY_ICONS = {
    "Haute":   "🔥",
    "Moyenne": "⚡",
    "Faible":  "📋",
}

SITE_LABELS = {
    "none":   ("❌", "Aucun site web",    "#EF4444"),
    "social": ("📱", "Réseaux sociaux",  "#F59E0B"),
    "basic":  ("⚠️", "Site basique",     "#3B82F6"),
    "real":   ("✅", "Vrai site web",    "#22C55E"),
}

CHANNEL_LABELS = {
    "email":    ("📧", "Email"),
    "linkedin": ("💼", "LinkedIn"),
    "call":     ("📞", "Script d'appel"),
}

CHANNEL_COLORS = {
    "email":    "#7C5CFF",
    "linkedin": "#3B82F6",
    "call":     "#14B8A6",
}


# ═══════════════════════════════════════════════════════════════════════════
# DATA LOADING
# ═══════════════════════════════════════════════════════════════════════════

@st.cache_data(ttl=60)
def load_lead_detail(lead_id: int) -> dict:
    """Charge toutes les infos d'un lead depuis PostgreSQL."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM leads WHERE id = %s;", (lead_id,))
            row = cur.fetchone()
    return dict(row) if row else {}


@st.cache_data(ttl=60)
def load_lead_avis(lead_id: int) -> pd.DataFrame:
    """Charge les avis Google d'un lead."""
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT auteur, note_avis, date_avis, texte, sentiment, sentiment_score
                    FROM avis
                    WHERE lead_id = %s
                    ORDER BY id DESC
                    LIMIT 10;
                """, (lead_id,))
                return pd.DataFrame([dict(r) for r in cur.fetchall()])
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=30)
def load_lead_messages(lead_id: int) -> pd.DataFrame:
    """Charge les messages LLM générés pour un lead."""
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT channel, subject, message, edited_message,
                           is_validated, is_sent, generated_at, langue
                    FROM lead_generated_messages
                    WHERE lead_id = %s
                    ORDER BY channel;
                """, (lead_id,))
                return pd.DataFrame([dict(r) for r in cur.fetchall()])
    except Exception:
        return pd.DataFrame()


# ═══════════════════════════════════════════════════════════════════════════
# COMPOSANTS VISUELS
# ═══════════════════════════════════════════════════════════════════════════

def render_score_badge(score: float, priorite: str) -> str:
    """Badge score + priorité HTML."""
    color = PRIORITY_COLORS.get(priorite, "#888")
    icon  = PRIORITY_ICONS.get(priorite, "📋")
    return f"""
    <div style='display:flex; align-items:center; gap:1rem; flex-wrap:wrap;'>
        <div style='
            font-size:3.5rem; font-weight:800;
            color:{color};
            text-shadow: 0 0 30px {color}55;
            line-height:1;
        '>{score:.0f}</div>
        <div>
            <div style='font-size:0.75rem; color:rgba(245,247,250,0.4);
                        text-transform:uppercase; letter-spacing:0.1em;'>
                Score /100
            </div>
            <div style='
                margin-top:4px;
                background:{color}22;
                border:1px solid {color}55;
                color:{color};
                border-radius:20px;
                padding:3px 12px;
                font-size:0.85rem;
                font-weight:700;
                display:inline-block;
            '>{icon} {priorite}</div>
        </div>
    </div>
    """


def render_radar_chart(lead: dict) -> go.Figure:
    """
    Radar chart des 6 dimensions du scoring.
    Chaque dimension est normalisée en % de son maximum.
    """
    dims = [
        ("score_besoin_digital",  "Besoin\ndigital",   30),
        ("score_capacite_payer",  "Capacité\npayer",   25),
        ("score_reputation",      "Réputation",        15),
        ("score_joignabilite",    "Joignabilité",      10),
        ("score_secteur",         "Secteur",           10),
        ("score_ville",           "Ville",             10),
    ]

    categories = [label for _, label, _ in dims]
    values_raw = [
        float(lead.get(col, 0) or 0) / maxi * 100
        for col, _, maxi in dims
    ]
    values_abs = [
        float(lead.get(col, 0) or 0)
        for col, _, _ in dims
    ]
    maxes = [maxi for _, _, maxi in dims]

    # Fermer le radar
    categories_closed = categories + [categories[0]]
    values_closed     = values_raw + [values_raw[0]]

    color = PRIORITY_COLORS.get(lead.get('priorite', 'Faible'), '#7C5CFF')

    def hex_rgba(h, a):
        h = h.lstrip('#')
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return f'rgba({r},{g},{b},{a})'

    fill_color = hex_rgba(color, 0.18)

    fig = go.Figure()

    # Zone de fond (maximum possible = 100%)
    fig.add_trace(go.Scatterpolar(
        r=[100] * (len(categories) + 1),
        theta=categories_closed,
        fill="toself",
        fillcolor="rgba(255,255,255,0.03)",
        line=dict(color="rgba(255,255,255,0.08)", width=1),
        name="Maximum",
        showlegend=False,
        hoverinfo="skip",
    ))

    # Zone du lead
    fig.add_trace(go.Scatterpolar(
        r=values_closed,
        theta=categories_closed,
        fill="toself",
        fillcolor=fill_color,
        line=dict(color=color, width=2.5),
        name="Score lead",
        showlegend=False,
        hovertemplate=(
            "<b>%{theta}</b><br>"
            "Score : %{r:.0f}%<br>"
            "<extra></extra>"
        ),
    ))

    # Points sur chaque sommet
    fig.add_trace(go.Scatterpolar(
        r=values_raw,
        theta=categories,
        mode="markers",
        marker=dict(color=color, size=8, line=dict(color="white", width=1.5)),
        showlegend=False,
        hovertemplate=(
            "<b>%{theta}</b><br>"
            "%{customdata[0]:.1f} / %{customdata[1]} pts<br>"
            "<extra></extra>"
        ),
        customdata=list(zip(values_abs, maxes)),
    ))

    fig.update_layout(
        polar=dict(
            bgcolor="rgba(0,0,0,0)",
            radialaxis=dict(
                visible=True,
                range=[0, 100],
                ticksuffix="%",
                gridcolor="rgba(255,255,255,0.07)",
                tickcolor="rgba(255,255,255,0.2)",
                tickfont=dict(color="rgba(255,255,255,0.35)", size=9),
                tickvals=[25, 50, 75, 100],
            ),
            angularaxis=dict(
                gridcolor="rgba(255,255,255,0.07)",
                tickcolor="rgba(255,255,255,0.3)",
                tickfont=dict(color="#F5F7FA", size=11),
                rotation=90,
                direction="clockwise",
            ),
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#F5F7FA", family="Space Grotesk, sans-serif"),
        height=380,
        margin=dict(l=60, r=60, t=40, b=40),
        showlegend=False,
    )

    return fig


def render_dimension_bars(lead: dict):
    """Barres horizontales détaillées pour chaque dimension."""
    dims = [
        ("score_besoin_digital",  "Besoin digital",   30, "#EF4444"),
        ("score_capacite_payer",  "Capacité à payer", 25, "#F59E0B"),
        ("score_reputation",      "Réputation",       15, "#3B82F6"),
        ("score_joignabilite",    "Joignabilité",     10, "#22C55E"),
        ("score_secteur",         "Secteur",          10, "#7C5CFF"),
        ("score_ville",           "Ville",            10, "#14B8A6"),
    ]

    bonus_dims = [
        ("bonus_strat",    "Bonus stratégique", 5,  "#22C55E"),
        ("bonus_nlp_pos",  "Bonus NLP +",       3,  "#22C55E"),
        ("malus_nlp_neg",  "Malus NLP -",       -5, "#EF4444"),
        ("malus_social",   "Malus social",      -2, "#F59E0B"),
    ]

    html = ""
    for col, label, maxi, color in dims:
        val = float(lead.get(col, 0) or 0)
        pct = min(100, val / maxi * 100) if maxi > 0 else 0
        html += f"""
        <div style='margin-bottom:10px;'>
            <div style='display:flex; justify-content:space-between;
                        font-size:0.82rem; color:rgba(245,247,250,0.7);
                        margin-bottom:4px;'>
                <span>{label}</span>
                <span style='color:{color}; font-weight:600;'>
                    {val:.1f} / {maxi} pts
                </span>
            </div>
            <div style='background:rgba(255,255,255,0.06); border-radius:6px; height:8px;'>
                <div style='
                    background:{color};
                    width:{pct:.0f}%;
                    height:8px;
                    border-radius:6px;
                    transition:width 0.5s ease;
                '></div>
            </div>
        </div>
        """

    # Bonus/Malus
    html += "<div style='margin-top:14px; margin-bottom:6px; font-size:0.78rem; color:rgba(245,247,250,0.4); text-transform:uppercase; letter-spacing:0.08em;'>Bonus / Malus NLP</div>"
    for col, label, maxi, color in bonus_dims:
        val = float(lead.get(col, 0) or 0)
        if val == 0:
            continue
        sign = "+" if val > 0 else ""
        html += f"""
        <div style='display:flex; justify-content:space-between;
                    font-size:0.82rem; margin-bottom:6px;
                    color:rgba(245,247,250,0.7);'>
            <span>{label}</span>
            <span style='color:{color}; font-weight:700;'>{sign}{val:.0f} pts</span>
        </div>
        """

    return html


def render_nlp_gauge(pct_pos: float, pct_neg: float, pct_neu: float):
    """Jauge de sentiment NLP."""
    fig = go.Figure(go.Bar(
        x=[pct_pos, pct_neu, pct_neg],
        y=["Sentiment"],
        orientation="h",
        marker=dict(
            color=["#22C55E", "#6B7280", "#EF4444"],
        ),
        text=[f"😊 {pct_pos:.0f}%", f"😐 {pct_neu:.0f}%", f"😞 {pct_neg:.0f}%"],
        textposition="inside",
        textfont=dict(color="white", size=11, family="Space Grotesk"),
        hoverinfo="skip",
    ))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        barmode="stack",
        height=60,
        margin=dict(l=0, r=0, t=0, b=0),
        xaxis=dict(visible=False, range=[0, 100]),
        yaxis=dict(visible=False),
        showlegend=False,
    )
    return fig


# ═══════════════════════════════════════════════════════════════════════════
# PAGE PRINCIPALE
# ═══════════════════════════════════════════════════════════════════════════

def page_detail_lead(df_full: pd.DataFrame):
    """Page fiche complète d'un lead — à appeler depuis dashboard.py"""

    # CSS additionnel pour cette page
    st.markdown("""
    <style>
    .detail-card {
        background: #171A21;
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 16px;
        padding: 1.4rem;
        margin-bottom: 1rem;
        box-shadow: 0 6px 24px rgba(0,0,0,0.22);
    }
    .detail-section-title {
        font-size: 0.78rem;
        font-weight: 700;
        color: rgba(245,247,250,0.4);
        text-transform: uppercase;
        letter-spacing: 0.1em;
        margin-bottom: 0.8rem;
    }
    .info-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 6px 0;
        border-bottom: 1px solid rgba(255,255,255,0.05);
        font-size: 0.88rem;
    }
    .info-label {
        color: rgba(245,247,250,0.5);
    }
    .info-value {
        color: #F5F7FA;
        font-weight: 500;
    }
    .avis-card {
        background: rgba(255,255,255,0.03);
        border: 1px solid rgba(255,255,255,0.06);
        border-radius: 10px;
        padding: 10px 14px;
        margin-bottom: 8px;
        font-size: 0.85rem;
    }
    .message-card {
        background: rgba(255,255,255,0.03);
        border: 1px solid rgba(255,255,255,0.07);
        border-radius: 12px;
        padding: 14px 16px;
        margin-bottom: 10px;
        font-size: 0.88rem;
        line-height: 1.6;
        color: rgba(245,247,250,0.85);
        white-space: pre-wrap;
    }
    </style>
    """, unsafe_allow_html=True)

    st.markdown("""
    <h1 style='font-size:1.8rem; font-weight:700; margin-bottom:0.2rem;'>
        🔎 Fiche détaillée d'un lead
    </h1>
    <p style='color:rgba(255,255,255,0.4); margin-bottom:1.5rem;'>
        Analyse complète · Scoring · NLP · Messages LLM
    </p>
    """, unsafe_allow_html=True)

    # ── Sélection du lead ────────────────────────────────────────────────────
    if df_full.empty:
        st.error("Aucun lead disponible.")
        return

    # Tri par score décroissant pour le selectbox
    df_sorted = df_full.sort_values("score", ascending=False).copy()
    lead_options = {
        f"{row['nom']} — Score: {row['score']:.0f} | {row.get('priorite','?')} | {row.get('secteur_detected','?')}": row['id']
        for _, row in df_sorted.iterrows()
        if pd.notna(row.get('score'))
    }

    selected_label = st.selectbox(
        "🔍 Choisir un lead",
        options=list(lead_options.keys()),
        index=0,
    )
    lead_id = lead_options[selected_label]

    # Charger le lead complet
    lead = load_lead_detail(lead_id)
    if not lead:
        st.error(f"Lead #{lead_id} introuvable.")
        return

    # Données
    score     = float(lead.get('score', 0) or 0)
    priorite  = lead.get('priorite', 'Faible') or 'Faible'
    nom       = lead.get('nom', 'N/A')
    secteur   = lead.get('secteur_detected') or lead.get('secteur', 'N/A')
    ville     = lead.get('ville', 'N/A')
    site_type = lead.get('site_type', 'none') or 'none'
    pct_pos   = float(lead.get('pct_avis_positif', 0) or 0)
    pct_neg   = float(lead.get('pct_avis_negatif', 0) or 0)
    pct_neu   = float(lead.get('pct_avis_neutre', 0) or 0)
    color     = PRIORITY_COLORS.get(priorite, '#7C5CFF')

    st.markdown("---")

    # ═══════════════════════════════════════════════════════════════════════
    # HEADER — Nom + Score + Badges
    # ═══════════════════════════════════════════════════════════════════════
    site_icon, site_label, site_color = SITE_LABELS.get(site_type, ("📍", "Inconnu", "#888"))

    st.markdown(f"""
    <div class='detail-card' style='border-left: 4px solid {color};'>
        <div style='font-size:1.6rem; font-weight:800; color:#F5F7FA;
                    margin-bottom:0.6rem;'>
            {nom}
        </div>
        <div style='display:flex; gap:0.8rem; flex-wrap:wrap; margin-bottom:1rem;'>
            <span style='background:{color}22; border:1px solid {color}55;
                         color:{color}; border-radius:20px; padding:3px 12px;
                         font-size:0.82rem; font-weight:700;'>
                {PRIORITY_ICONS.get(priorite,'📋')} {priorite}
            </span>
            <span style='background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.1);
                         color:#F5F7FA; border-radius:20px; padding:3px 12px;
                         font-size:0.82rem;'>
                🏷️ {secteur.replace('_',' ').title() if secteur else 'N/A'}
            </span>
            <span style='background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.1);
                         color:#F5F7FA; border-radius:20px; padding:3px 12px;
                         font-size:0.82rem;'>
                📍 {ville}
            </span>
            <span style='background:{site_color}22; border:1px solid {site_color}55;
                         color:{site_color}; border-radius:20px; padding:3px 12px;
                         font-size:0.82rem;'>
                {site_icon} {site_label}
            </span>
        </div>
        {render_score_badge(score, priorite)}
    </div>
    """, unsafe_allow_html=True)

    # ═══════════════════════════════════════════════════════════════════════
    # LIGNE 1 — Radar Chart + Infos générales
    # ═══════════════════════════════════════════════════════════════════════
    col1, col2 = st.columns([1.2, 0.8])

    with col1:
        st.markdown(f"""
        <div class='detail-card'>
            <div class='detail-section-title'>🕸️ Profil de scoring — Radar</div>
        """, unsafe_allow_html=True)
        fig_radar = render_radar_chart(lead)
        st.plotly_chart(fig_radar, use_container_width=True, config={"displayModeBar": False})
        st.markdown("</div>", unsafe_allow_html=True)

    with col2:
        st.markdown(f"""
        <div class='detail-card'>
            <div class='detail-section-title'>📊 Détail des dimensions</div>
            {render_dimension_bars(lead)}
        </div>
        """, unsafe_allow_html=True)

    # ═══════════════════════════════════════════════════════════════════════
    # LIGNE 2 — Infos générales + NLP + Recommandation
    # ═══════════════════════════════════════════════════════════════════════
    col3, col4, col5 = st.columns(3)

    with col3:
        tel   = lead.get('telephone', 'N/A') or 'N/A'
        email = lead.get('email', 'N/A') or 'N/A'
        site  = lead.get('site_web', 'N/A') or 'N/A'
        nb    = int(lead.get('nb_avis', 0) or 0)
        note  = float(lead.get('note_moyenne', 0) or 0)
        cluster = lead.get('cluster_label', 'N/A') or 'N/A'
        contacted = bool(lead.get('is_contacted', False))

        st.markdown(f"""
        <div class='detail-card'>
            <div class='detail-section-title'>📋 Informations générales</div>
            <div class='info-row'>
                <span class='info-label'>📞 Téléphone</span>
                <span class='info-value'>{tel}</span>
            </div>
            <div class='info-row'>
                <span class='info-label'>📧 Email</span>
                <span class='info-value'>{email}</span>
            </div>
            <div class='info-row'>
                <span class='info-label'>🌐 Site web</span>
                <span class='info-value' style='font-size:0.78rem;'>{str(site)[:30]}</span>
            </div>
            <div class='info-row'>
                <span class='info-label'>⭐ Note Google</span>
                <span class='info-value'>{note:.1f} / 5</span>
            </div>
            <div class='info-row'>
                <span class='info-label'>💬 Nb avis</span>
                <span class='info-value'>{nb}</span>
            </div>
            <div class='info-row'>
                <span class='info-label'>🔵 Cluster</span>
                <span class='info-value'>{cluster}</span>
            </div>
            <div class='info-row' style='border:none;'>
                <span class='info-label'>📞 Contact</span>
                <span style='color:{"#22C55E" if contacted else "#EF4444"}; font-weight:700;'>
                    {"✅ Contacté" if contacted else "❌ Non contacté"}
                </span>
            </div>
        </div>
        """, unsafe_allow_html=True)

    with col4:
        has_nlp = pct_pos > 0 or pct_neg > 0

        st.markdown(f"""
        <div class='detail-card'>
            <div class='detail-section-title'>🧠 Analyse NLP — Sentiment</div>
        """, unsafe_allow_html=True)

        if has_nlp:
            # Gauge NLP
            fig_nlp = render_nlp_gauge(pct_pos, pct_neg, pct_neu)
            st.plotly_chart(fig_nlp, use_container_width=True,
                           config={"displayModeBar": False})

            # Verdict NLP
            if pct_neg > 30:
                verdict_color = "#EF4444"
                verdict = "🚨 Réputation dégradée — proposer gestion e-réputation"
            elif pct_pos >= 80:
                verdict_color = "#22C55E"
                verdict = "💎 Excellente réputation — client sérieux"
            elif pct_pos >= 60:
                verdict_color = "#F59E0B"
                verdict = "👍 Bonne réputation — potentiel confirmé"
            else:
                verdict_color = "#6B7280"
                verdict = "😐 Sentiment neutre — à surveiller"

            st.markdown(f"""
            <div style='margin-top:10px; padding:10px 12px;
                        background:{verdict_color}15;
                        border:1px solid {verdict_color}44;
                        border-radius:8px; font-size:0.82rem;
                        color:{verdict_color};'>
                {verdict}
            </div>
            """, unsafe_allow_html=True)

            st.markdown(f"""
            <div style='margin-top:12px;'>
                <div class='info-row'>
                    <span class='info-label'>😊 Positifs</span>
                    <span style='color:#22C55E; font-weight:700;'>{pct_pos:.0f}%</span>
                </div>
                <div class='info-row'>
                    <span class='info-label'>😐 Neutres</span>
                    <span style='color:#6B7280; font-weight:700;'>{pct_neu:.0f}%</span>
                </div>
                <div class='info-row' style='border:none;'>
                    <span class='info-label'>😞 Négatifs</span>
                    <span style='color:#EF4444; font-weight:700;'>{pct_neg:.0f}%</span>
                </div>
            </div>
            """, unsafe_allow_html=True)
        else:
            st.markdown("""
            <div style='color:rgba(255,255,255,0.3); font-size:0.85rem;
                        text-align:center; padding:2rem 0;'>
                ⚠️ Pas de données NLP<br>
                <span style='font-size:0.75rem;'>Lancez le scraper d'avis</span>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("</div>", unsafe_allow_html=True)

    with col5:
        reco      = lead.get('recommandation', 'N/A') or 'N/A'
        offre     = lead.get('type_offre', 'N/A') or 'N/A'
        urgence   = lead.get('urgence_reco', 'N/A') or 'N/A'
        raison    = lead.get('raison_reco', '') or ''
        code_reco = lead.get('code_recommandation', '') or ''

        urgence_colors = {
            "Immédiate":  "#EF4444",
            "Planifiée":  "#F59E0B",
            "Long terme": "#22C55E",
        }
        urg_color = urgence_colors.get(urgence, "#6B7280")

        st.markdown(f"""
        <div class='detail-card'>
            <div class='detail-section-title'>🎯 Recommandation commerciale</div>
            <div style='margin-bottom:12px;'>
                <span style='background:{urg_color}22; border:1px solid {urg_color}55;
                             color:{urg_color}; border-radius:20px; padding:3px 12px;
                             font-size:0.8rem; font-weight:700;'>
                    ⏱️ {urgence}
                </span>
            </div>
            <div style='font-size:0.9rem; color:#F5F7FA; font-weight:600;
                        margin-bottom:10px; line-height:1.5;'>
                {reco[:120]}{'...' if len(str(reco)) > 120 else ''}
            </div>
            <div class='info-row'>
                <span class='info-label'>📦 Offre</span>
                <span class='info-value' style='font-size:0.8rem;'>{offre}</span>
            </div>
            <div class='info-row' style='border:none; margin-top:8px;'>
                <span class='info-label'>💡 Raison</span>
            </div>
            <div style='font-size:0.8rem; color:rgba(245,247,250,0.55);
                        margin-top:4px; line-height:1.5;'>
                {raison[:150] if raison else 'N/A'}
            </div>
        </div>
        """, unsafe_allow_html=True)

    # ═══════════════════════════════════════════════════════════════════════
    # LIGNE 3 — Messages LLM générés
    # ═══════════════════════════════════════════════════════════════════════
    st.markdown(f"""
    <div class='detail-section-title' style='margin-top:0.5rem;'>
        ✉️ Messages commerciaux générés par IA
    </div>
    """, unsafe_allow_html=True)

    messages_df = load_lead_messages(lead_id)

    if messages_df.empty:
        st.markdown(f"""
        <div class='detail-card' style='text-align:center; color:rgba(255,255,255,0.3);
                                        padding:2rem;'>
            ⚠️ Aucun message généré pour ce lead<br>
            <span style='font-size:0.8rem;'>
                Lance : python generation/generative_outreach_llm.py --lead_id {lead_id}
            </span>
        </div>
        """, unsafe_allow_html=True)
    else:
        msg_cols = st.columns(len(messages_df))
        for col, (_, msg) in zip(msg_cols, messages_df.iterrows()):
            channel = str(msg.get('channel', 'email'))
            emoji, label = CHANNEL_LABELS.get(channel, ("✉️", channel.title()))
            ch_color = CHANNEL_COLORS.get(channel, "#7C5CFF")
            validated = bool(msg.get('is_validated', False))
            sent = bool(msg.get('is_sent', False))
            langue_flag = "🇫🇷" if str(msg.get('langue', '')).lower() == 'francais' else "🇹🇳"

            content = (
                str(msg.get('edited_message') or '')
                if pd.notna(msg.get('edited_message')) and str(msg.get('edited_message', '')).strip()
                else str(msg.get('message', '') or '')
            )

            status_color = "#22C55E" if sent else ("#F59E0B" if validated else "#6B7280")
            status_text  = "Envoyé" if sent else ("Validé" if validated else "Non validé")

            with col:
                st.markdown(f"""
                <div class='detail-card' style='border-top:3px solid {ch_color};'>
                    <div style='display:flex; justify-content:space-between;
                                align-items:center; margin-bottom:10px;'>
                        <div style='font-size:1rem; font-weight:700; color:{ch_color};'>
                            {emoji} {label} {langue_flag}
                        </div>
                        <span style='background:{status_color}22;
                                     color:{status_color};
                                     border-radius:10px; padding:2px 8px;
                                     font-size:0.75rem; font-weight:600;'>
                            {status_text}
                        </span>
                    </div>
                """, unsafe_allow_html=True)

                if msg.get('subject') and pd.notna(msg.get('subject')):
                    st.markdown(f"""
                    <div style='font-size:0.78rem; color:rgba(245,247,250,0.5);
                                margin-bottom:6px;'>
                        Objet : <b style='color:rgba(245,247,250,0.8);'>
                        {msg['subject']}</b>
                    </div>
                    """, unsafe_allow_html=True)

                st.markdown(f"""
                <div class='message-card'>{content[:400]}{'...' if len(content) > 400 else ''}</div>
                </div>
                """, unsafe_allow_html=True)

    # ═══════════════════════════════════════════════════════════════════════
    # LIGNE 4 — Avis Google récents
    # ═══════════════════════════════════════════════════════════════════════
    avis_df = load_lead_avis(lead_id)

    if not avis_df.empty:
        st.markdown("""
        <div class='detail-section-title' style='margin-top:0.5rem;'>
            💬 Avis Google récents
        </div>
        """, unsafe_allow_html=True)

        sentiment_colors = {
            "positive": "#22C55E",
            "negative": "#EF4444",
            "neutral":  "#6B7280",
        }
        sentiment_emojis = {
            "positive": "😊",
            "negative": "😞",
            "neutral":  "😐",
        }

        avis_cols = st.columns(min(3, len(avis_df)))
        for i, (col, (_, avis)) in enumerate(zip(avis_cols * 10, avis_df.iterrows())):
            if i >= min(6, len(avis_df)):
                break
            sentiment = str(avis.get('sentiment', 'neutral') or 'neutral')
            s_color   = sentiment_colors.get(sentiment, "#6B7280")
            s_emoji   = sentiment_emojis.get(sentiment, "😐")
            note_avis = avis.get('note_avis')
            stars     = "⭐" * int(note_avis) if note_avis and pd.notna(note_avis) else ""
            texte     = str(avis.get('texte', '') or '')[:200]

            with col:
                st.markdown(f"""
                <div class='avis-card'>
                    <div style='display:flex; justify-content:space-between;
                                margin-bottom:6px;'>
                        <span style='font-weight:600; color:#F5F7FA; font-size:0.85rem;'>
                            {avis.get('auteur', 'Anonyme') or 'Anonyme'}
                        </span>
                        <span style='color:{s_color}; font-size:0.8rem;'>
                            {s_emoji} {sentiment.title()}
                        </span>
                    </div>
                    <div style='font-size:0.8rem; color:rgba(245,247,250,0.4);
                                margin-bottom:6px;'>
                        {stars} {avis.get('date_avis', '') or ''}
                    </div>
                    <div style='color:rgba(245,247,250,0.75); font-size:0.82rem;
                                line-height:1.5;'>
                        {texte}{'...' if len(texte) >= 200 else ''}
                    </div>
                </div>
                """, unsafe_allow_html=True)

        # ── Export PDF ───────────────────────────────────────────────────────
        st.markdown("---")
        col_pdf, col_empty = st.columns([1, 3])
        with col_pdf:
            if st.button("📄 Générer fiche PDF", type="primary",
                         use_container_width=True):
                with st.spinner("Génération du PDF..."):
                    try:
                        pdf_bytes = generate_lead_pdf(
                            lead, messages_df, avis_df
                        )
                        nom_safe = lead.get('nom', 'lead').replace(' ', '_')[:30]
                        st.download_button(
                            label="⬇️ Télécharger le PDF",
                            data=pdf_bytes,
                            file_name=f"fiche_{nom_safe}.pdf",
                            mime="application/pdf",
                            use_container_width=True,
                        )
                    except Exception as e:
                        st.error(f"Erreur génération PDF : {e}")

    # ── Bouton retour ────────────────────────────────────────────────────────
    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("← Retour à l'explorateur", type="secondary"):
        st.session_state.page = "🔍 Explorer les leads"
        st.rerun()


# ── Test standalone ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    import psycopg2
    from psycopg2.extras import RealDictCursor

    st.set_page_config(
        page_title="Détail Lead",
        page_icon="🔎",
        layout="wide",
    )

    # Charger tous les leads pour le test
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM leads WHERE score IS NOT NULL ORDER BY score DESC;")
            df_test = pd.DataFrame([dict(r) for r in cur.fetchall()])

    page_detail_lead(df_test)