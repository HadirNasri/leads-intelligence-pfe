"""
page_carte.py — Page carte interactive des leads pour le dashboard Streamlit
À intégrer dans dashboard.py

Installation :
    pip install folium streamlit-folium

Intégration dans dashboard.py :
    from page_carte import page_carte
    # Dans le menu de navigation, ajouter :
    elif page == "🗺️ Carte des leads":
        page_carte()
"""

import os
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
import pandas as pd
import streamlit as st
import folium
from folium.plugins import MarkerCluster, HeatMap, MiniMap
from streamlit_folium import st_folium

load_dotenv()

DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "port":     int(os.getenv("DB_PORT", 5432)),
    "dbname":   os.getenv("DB_NAME", "leads_db"),
    "user":     os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

# ── Couleurs par priorité ─────────────────────────────────────────────────────
PRIORITY_COLORS = {
    "Haute":   "#E74C3C",   # rouge
    "Moyenne": "#F39C12",   # orange
    "Faible":  "#2ECC71",   # vert
}

PRIORITY_ICONS = {
    "Haute":   "fire",
    "Moyenne": "star",
    "Faible":  "info-sign",
}

SECTEUR_EMOJIS = {
    "restaurant":        "🍽️",
    "hotel":             "🏨",
    "clinique":          "🏥",
    "dentiste":          "🦷",
    "salle_sport":       "💪",
    "spa_beaute":        "💆",
    "cafe":              "☕",
    "agence_immobiliere":"🏠",
    "avocat":            "⚖️",
    "boutique_mode":     "👗",
    "location_voitures": "🚗",
    "pharmacie":         "💊",
    "agence_voyage":     "✈️",
    "ecole_formation":   "🎓",
    "construction":      "🏗️",
    "event":             "🎉",
    "other":             "📍",
}


# ═══════════════════════════════════════════════════════════════════════════
# CHARGEMENT DES DONNÉES
# ═══════════════════════════════════════════════════════════════════════════

@st.cache_data(ttl=300)
def load_leads_for_map() -> pd.DataFrame:
    """Charge les leads avec coordonnées GPS depuis PostgreSQL."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT
                    id, nom, ville, adresse,
                    latitude, longitude,
                    score, priorite, secteur_detected,
                    site_type, nb_avis, note_moyenne,
                    pct_avis_positif, pct_avis_negatif,
                    recommandation, type_offre,
                    is_contacted, telephone
                FROM leads
                WHERE latitude IS NOT NULL
                  AND longitude IS NOT NULL
                  AND score IS NOT NULL
                ORDER BY score DESC;
            """)
            df = pd.DataFrame([dict(r) for r in cur.fetchall()])

    # Nettoyer les coordonnées invalides (hors Tunisie)
    df = df[
        (df['latitude'].between(30.0, 38.0)) &
        (df['longitude'].between(7.0, 12.0))
    ].copy()

    return df


# ═══════════════════════════════════════════════════════════════════════════
# CONSTRUCTION DE LA CARTE
# ═══════════════════════════════════════════════════════════════════════════

def build_map(df: pd.DataFrame, mode: str = "markers",
              show_heatmap: bool = False,
              filter_priorite: list = None,
              filter_secteur: list = None) -> folium.Map:
    """
    Construit la carte Folium selon les filtres et le mode choisi.
    Modes : 'markers' | 'clusters' | 'heatmap'
    """

    # Appliquer les filtres
    df_filtered = df.copy()
    if filter_priorite:
        df_filtered = df_filtered[df_filtered['priorite'].isin(filter_priorite)]
    if filter_secteur:
        df_filtered = df_filtered[
            df_filtered['secteur_detected'].isin(filter_secteur)
        ]

    # Centre de la carte sur Tunis
    center_lat = df_filtered['latitude'].mean() if not df_filtered.empty else 36.85
    center_lng = df_filtered['longitude'].mean() if not df_filtered.empty else 10.15

    # Créer la carte
    m = folium.Map(
        location=[center_lat, center_lng],
        zoom_start=12,
        tiles="CartoDB dark_matter",
    )

    # Mini carte de localisation
    MiniMap(toggle_display=True, tile_layer="CartoDB dark_matter").add_to(m)

    if df_filtered.empty:
        return m

    # ── Mode Heatmap ─────────────────────────────────────────────────────────
    if mode == "heatmap":
        heat_data = [
            [row['latitude'], row['longitude'], row['score'] / 100]
            for _, row in df_filtered.iterrows()
        ]
        HeatMap(
            heat_data,
            min_opacity=0.3,
            radius=18,
            blur=15,
            gradient={0.2: '#2ECC71', 0.5: '#F39C12', 0.8: '#E74C3C'},
        ).add_to(m)
        return m

    # ── Mode Clusters ────────────────────────────────────────────────────────
    if mode == "clusters":
        marker_cluster = MarkerCluster(
            name="Leads",
            overlay=True,
            control=False,
            icon_create_function="""
            function(cluster) {
                var count = cluster.getChildCount();
                var color = count > 20 ? '#E74C3C' :
                            count > 10 ? '#F39C12' : '#2ECC71';
                return L.divIcon({
                    html: '<div style="background:' + color + ';color:white;'
                        + 'border-radius:50%;width:36px;height:36px;'
                        + 'display:flex;align-items:center;justify-content:center;'
                        + 'font-weight:bold;font-size:13px;border:2px solid white;">'
                        + count + '</div>',
                    className: '', iconSize: [36, 36]
                });
            }
            """
        ).add_to(m)
        _add_markers(df_filtered, marker_cluster)
        return m

    # ── Mode Markers individuels ─────────────────────────────────────────────
    _add_markers(df_filtered, m)
    return m


def _add_markers(df: pd.DataFrame, layer):
    """Ajoute les markers sur la carte ou le cluster."""
    for _, lead in df.iterrows():
        priorite  = lead.get('priorite', 'Faible')
        color     = PRIORITY_COLORS.get(priorite, "#3498DB")
        secteur   = lead.get('secteur_detected', 'other') or 'other'
        emoji     = SECTEUR_EMOJIS.get(secteur, "📍")
        score     = lead.get('score', 0) or 0
        nb_avis   = int(lead['nb_avis']) if pd.notna(lead.get('nb_avis')) else 0
        note      = float(lead['note_moyenne']) if pd.notna(lead.get('note_moyenne')) else 0.0
        pct_pos   = float(lead['pct_avis_positif']) if pd.notna(lead.get('pct_avis_positif')) else 0.0
        pct_neg   = float(lead['pct_avis_negatif']) if pd.notna(lead.get('pct_avis_negatif')) else 0.0
        contacted = bool(lead.get('is_contacted', False))

        # Taille du cercle selon score
        radius = max(6, min(20, score / 6))

        # Popup HTML riche
        contact_badge = (
            '<span style="background:#2ECC71;color:white;'
            'padding:2px 6px;border-radius:3px;font-size:11px;">✓ Contacté</span>'
            if contacted else
            '<span style="background:#E74C3C;color:white;'
            'padding:2px 6px;border-radius:3px;font-size:11px;">Non contacté</span>'
        )

        nlp_bar = ""
        if pct_pos or pct_neg:
            nlp_bar = f"""
            <div style="margin-top:6px;">
                <div style="font-size:11px;color:#666;">Sentiment NLP</div>
                <div style="background:rgba(255,255,255,0.1);border-radius:3px;height:8px;margin-top:3px;">
                    <div style="background:#2ECC71;width:{pct_pos:.0f}%;height:8px;
                                border-radius:3px;display:inline-block;"></div>
                </div>
                <div style="font-size:10px;color:#666;">
                    😊 {pct_pos:.0f}%  😞 {pct_neg:.0f}%
                </div>
            </div>"""

        popup_html = f"""
        <div style="font-family:Arial,sans-serif;min-width:220px;max-width:280px;">
            <div style="background:{color};color:white;padding:8px 10px;
                        border-radius:6px 6px 0 0;margin:-1px -1px 0 -1px;">
                <b style="font-size:13px;">{emoji} {lead.get('nom','N/A')[:35]}</b>
            </div>
            <div style="padding:10px;border:1px solid #eee;border-radius:0 0 6px 6px;">
                <div style="font-size:12px;color:#555;margin-bottom:6px;">
                    📍 {lead.get('ville','N/A')}
                </div>
                <div style="display:flex;justify-content:space-between;margin-bottom:8px;">
                    <div style="text-align:center;">
                        <div style="font-size:20px;font-weight:bold;color:{color};">
                            {score:.0f}
                        </div>
                        <div style="font-size:10px;color:#888;">Score</div>
                    </div>
                    <div style="text-align:center;">
                        <div style="font-size:20px;font-weight:bold;color:#3498DB;">
                            {note:.1f}⭐
                        </div>
                        <div style="font-size:10px;color:#888;">Note Google</div>
                    </div>
                    <div style="text-align:center;">
                        <div style="font-size:20px;font-weight:bold;color:#9B59B6;">
                            {nb_avis}
                        </div>
                        <div style="font-size:10px;color:#888;">Avis</div>
                    </div>
                </div>
                <div style="font-size:11px;color:#444;margin-bottom:6px;">
                    🏷️ {secteur.replace('_',' ').title()}
                    &nbsp;|&nbsp;
                    🌐 {lead.get('site_type','N/A')}
                </div>
                {nlp_bar}
                <div style="margin-top:8px;">{contact_badge}</div>
            </div>
        </div>
        """

        # Tooltip simple au survol
        tooltip = f"{emoji} {lead.get('nom','')[:30]} — Score: {score:.0f}/100"

        folium.CircleMarker(
            location=[lead['latitude'], lead['longitude']],
            radius=radius,
            color=color,
            fill=True,
            fill_color=color,
            fill_opacity=0.75,
            weight=2,
            popup=folium.Popup(popup_html, max_width=300),
            tooltip=tooltip,
        ).add_to(layer)


# ═══════════════════════════════════════════════════════════════════════════
# PAGE STREAMLIT
# ═══════════════════════════════════════════════════════════════════════════

def page_carte():
    """Page principale de la carte interactive — à appeler depuis dashboard.py"""

    # ── Thème sombre ──────────────────────────────────────────────────────────
    st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@300;400;500;600;700&display=swap');
    /* Fond principal */
    .stApp {
        background: linear-gradient(180deg, #0B0B0F 0%, #11131A 100%);
        color: #F5F7FA;
    }

    /* Sidebar */
    [data-testid="stSidebar"] {
        background: #0B0B0F !important;
        border-right: 1px solid rgba(255,255,255,0.06);
    }
    [data-testid="stSidebar"] * {
        color: #F5F7FA !important;
    }

    /* Titre principal */
    h1, h2, h3 {
        color: #F5F7FA !important;
        font-family: "Segoe UI", sans-serif;
    }

    /* Sous-titre */
    p {
        color: #a0a0c0 !important;
    }

    /* Métriques */
    [data-testid="stMetric"] {
        background-color: #171A21;
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 10px;
        padding: 12px 16px;
    }
    [data-testid="stMetricLabel"] {
        color: rgba(245,247,250,0.45) !important;
        font-size: 12px !important;
    }
    [data-testid="stMetricValue"] {
        color: #F5F7FA !important;
        font-size: 28px !important;
        font-weight: bold !important;
    }

    /* Divider */
    hr {
        border-color: #2d2d4e !important;
    }

    /* Légende priorité */
    div[style*="display:flex"] span {
        color: #F5F7FA !important;
    }

    /* Dataframe */
    [data-testid="stDataFrame"] {
        background: #0B0B0F !important;
        border-radius: 8px;
        border: 1px solid rgba(255,255,255,0.08);
    }
    [data-testid="stDataFrame"] th {
        background-color: #171A21 !important;
        color: #F5F7FA !important;
    }
    [data-testid="stDataFrame"] td {
        color: #F5F7FA !important;
        background: #0B0B0F !important;
    }

    /* Radio buttons */
    [data-testid="stRadio"] label {
        color: #F5F7FA !important;
    }

    /* Multiselect */
    [data-testid="stMultiSelect"] {
        background-color: #171A21 !important;
    }
    .stMultiSelect > div {
        background-color: #171A21 !important;
        border: 1px solid rgba(255,255,255,0.08) !important;
        color: #F5F7FA !important;
    }

    /* Slider */
    [data-testid="stSlider"] {
        color: #F5F7FA !important;
    }

    /* Checkbox */
    [data-testid="stCheckbox"] label {
        color: #F5F7FA !important;
    }

    /* Caption */
    [data-testid="stCaptionContainer"] {
        color: rgba(245,247,250,0.45) !important;
    }

    /* Spinner */
    [data-testid="stSpinner"] {
        color: #7C5CFF !important;
    }

    /* Section headers dans sidebar */
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 {
        color: #7C5CFF !important;
        border-bottom: 1px solid #2d2d4e;
        padding-bottom: 6px;
    }

    /* Tags multiselect */
    .stMultiSelect span[data-baseweb="tag"] {
        background-color: #171A21 !important;
        color: #F5F7FA !important;
    }

    /* Scrollbar */
    ::-webkit-scrollbar { width: 6px; }
    ::-webkit-scrollbar-track { background: #11131A; }
    ::-webkit-scrollbar-thumb { background: #7C5CFF; border-radius: 3px; }

    /* Iframe de la carte */
    iframe {
        border-radius: 12px !important;
        border: 1px solid rgba(255,255,255,0.08) !important;
    }
    </style>
    """, unsafe_allow_html=True)

    st.title("🗺️ Carte interactive des leads")
    st.markdown("Visualisation géographique des leads scorés sur la région de Tunis.")

    # Charger les données
    with st.spinner("Chargement des leads…"):
        df = load_leads_for_map()

    if df.empty:
        st.error("Aucun lead avec coordonnées GPS trouvé.")
        return

    # ── KPIs en haut de page ─────────────────────────────────────────────────
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("📍 Total leads",     len(df))
    col2.metric("🔥 Priorité Haute",  (df['priorite'] == 'Haute').sum(),
                delta=None)
    col3.metric("⭐ Score moyen",      f"{df['score'].mean():.1f}")
    col4.metric("✅ Contactés",        df['is_contacted'].sum() if 'is_contacted' in df else 0)
    col5.metric("🚨 NLP négatif",
                (df['pct_avis_negatif'].fillna(0) > 30).sum())

    st.divider()

    # ── Filtres dans la sidebar ──────────────────────────────────────────────
    with st.sidebar:
        st.header("🔧 Filtres carte")

        # Mode d'affichage
        mode = st.radio(
            "Mode d'affichage",
            options=["markers", "clusters", "heatmap"],
            format_func=lambda x: {
                "markers":  "📍 Markers individuels",
                "clusters": "🔵 Clusters groupés",
                "heatmap":  "🌡️ Carte de chaleur",
            }[x],
            index=0,
        )

        st.divider()

        # Filtre priorité
        priorites_dispo = sorted(df['priorite'].dropna().unique())
        filter_priorite = st.multiselect(
            "Priorité",
            options=priorites_dispo,
            default=priorites_dispo,
        )

        # Filtre secteur
        secteurs_dispo = sorted(df['secteur_detected'].dropna().unique())
        filter_secteur = st.multiselect(
            "Secteur",
            options=secteurs_dispo,
            default=secteurs_dispo,
            format_func=lambda s: f"{SECTEUR_EMOJIS.get(s,'📍')} {s.replace('_',' ').title()}"
        )

        # Filtre score
        score_min, score_max = st.slider(
            "Score minimum/maximum",
            min_value=0, max_value=100,
            value=(0, 100), step=5,
        )

        # Filtre contacté
        show_contacted = st.checkbox("Afficher leads déjà contactés", value=True)

        st.divider()
        st.caption(f"📊 {len(df)} leads avec GPS")

    # Appliquer filtre score
    df_display = df[df['score'].between(score_min, score_max)].copy()

    # Appliquer filtre contacté
    if not show_contacted and 'is_contacted' in df_display.columns:
        df_display = df_display[~df_display['is_contacted'].fillna(False)]

    # Nombre de leads après filtres
    st.caption(f"🔍 **{len(df_display)} leads** affichés après filtres")

    # ── Construire et afficher la carte ─────────────────────────────────────
    with st.spinner("Génération de la carte…"):
        m = build_map(
            df_display,
            mode=mode,
            filter_priorite=filter_priorite if filter_priorite else None,
            filter_secteur=filter_secteur if filter_secteur else None,
        )

    # Légende sous la carte
    if mode != "heatmap":
        leg_cols = st.columns(3)
        for i, (prio, color) in enumerate(PRIORITY_COLORS.items()):
            n = (df_display['priorite'] == prio).sum()
            leg_cols[i].markdown(
                f'<div style="display:flex;align-items:center;gap:8px;">'
                f'<div style="width:14px;height:14px;border-radius:50%;'
                f'background:{color};"></div>'
                f'<span><b>{prio}</b> — {n} leads</span></div>',
                unsafe_allow_html=True
            )
        st.markdown("")

    # Afficher la carte
    st_folium(m, width=1100, height=580, returned_objects=[])

    st.divider()

    # ── Top 10 leads les plus proches du centre (tableau) ───────────────────
    st.subheader("🏆 Top 10 leads par score")
    top10 = df_display.nlargest(10, 'score')[[
        'nom', 'ville', 'secteur_detected', 'score',
        'priorite', 'nb_avis', 'note_moyenne', 'site_type'
    ]].copy()

    top10.columns = ['Nom', 'Ville', 'Secteur', 'Score',
                     'Priorité', 'Nb avis', 'Note Google', 'Site']

    # Colorier les lignes selon priorité
    def color_priorite(val):
        colors = {'Haute': 'background-color:#fde8e8',
                  'Moyenne': 'background-color:#fef3cd',
                  'Faible': 'background-color:#e8f8e8'}
        return colors.get(val, '')

    st.dataframe(
        top10.style.applymap(color_priorite, subset=['Priorité']),
        width='stretch',
        hide_index=True,
    )

    # ── Répartition par zone géographique ───────────────────────────────────
    st.subheader("📊 Répartition par ville")
    ville_stats = (
        df_display.groupby('ville')
        .agg(nb=('score', 'count'), score_moy=('score', 'mean'))
        .sort_values('nb', ascending=False)
        .head(10)
        .reset_index()
    )
    ville_stats.columns = ['Ville', 'Nb leads', 'Score moyen']
    ville_stats['Score moyen'] = ville_stats['Score moyen'].round(1)
    st.dataframe(ville_stats, width='stretch', hide_index=True)


# ── Point d'entrée standalone (test) ─────────────────────────────────────────
if __name__ == "__main__":
    st.set_page_config(
        page_title="Carte des leads",
        page_icon="🗺️",
        layout="wide",
    )
    page_carte()