"""
export_pdf.py — Export PDF de fiches commerciales de leads
À placer à la racine du projet (même dossier que dashboard.py)

Génère un PDF professionnel pour un lead contenant :
  - Header avec nom, score, priorité
  - Tableau dimensions de scoring
  - Analyse NLP
  - Recommandation commerciale
  - Messages LLM (email, LinkedIn, script appel)
  - Avis Google récents

Intégration dans dashboard.py (page_detail_lead ou page_contact_tracking) :
    from export_pdf import generate_lead_pdf
    pdf_bytes = generate_lead_pdf(lead, messages_df, avis_df)
    st.download_button("📄 Exporter PDF", pdf_bytes,
                       file_name=f"fiche_{lead['nom']}.pdf",
                       mime="application/pdf")

Installation :
    pip install reportlab
"""

import io
import os
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, KeepTogether,
)
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
import pandas as pd

# ── Palette couleurs ──────────────────────────────────────────────────────────
C_BG        = colors.HexColor("#0B0B0F")
C_CARD      = colors.HexColor("#171A21")
C_PRIMARY   = colors.HexColor("#7C5CFF")
C_SUCCESS   = colors.HexColor("#22C55E")
C_WARNING   = colors.HexColor("#F59E0B")
C_DANGER    = colors.HexColor("#EF4444")
C_INFO      = colors.HexColor("#3B82F6")
C_TEAL      = colors.HexColor("#14B8A6")
C_TEXT      = colors.HexColor("#1a1a2e")
C_SUBTEXT   = colors.HexColor("#4a4a6a")
C_WHITE     = colors.white
C_LIGHT     = colors.HexColor("#f0f0f8")
C_BORDER    = colors.HexColor("#e0e0f0")

PRIORITY_COLORS = {
    "Haute":   C_DANGER,
    "Moyenne": C_WARNING,
    "Faible":  C_SUCCESS,
}

PRIORITY_ICONS = {
    "Haute":   "🔥 Haute",
    "Moyenne": "⚡ Moyenne",
    "Faible":  "📋 Faible",
}


# ═══════════════════════════════════════════════════════════════════════════
# STYLES
# ═══════════════════════════════════════════════════════════════════════════

def get_styles():
    styles = getSampleStyleSheet()

    custom = {
        "title": ParagraphStyle(
            "title",
            fontName="Helvetica-Bold",
            fontSize=22,
            textColor=C_TEXT,
            spaceAfter=4,
            alignment=TA_LEFT,
        ),
        "subtitle": ParagraphStyle(
            "subtitle",
            fontName="Helvetica",
            fontSize=11,
            textColor=C_SUBTEXT,
            spaceAfter=12,
        ),
        "section": ParagraphStyle(
            "section",
            fontName="Helvetica-Bold",
            fontSize=12,
            textColor=C_PRIMARY,
            spaceBefore=14,
            spaceAfter=6,
            borderPad=4,
        ),
        "body": ParagraphStyle(
            "body",
            fontName="Helvetica",
            fontSize=9,
            textColor=C_TEXT,
            spaceAfter=4,
            leading=13,
        ),
        "body_small": ParagraphStyle(
            "body_small",
            fontName="Helvetica",
            fontSize=8,
            textColor=C_SUBTEXT,
            spaceAfter=3,
            leading=11,
        ),
        "bold": ParagraphStyle(
            "bold",
            fontName="Helvetica-Bold",
            fontSize=9,
            textColor=C_TEXT,
            spaceAfter=3,
        ),
        "score": ParagraphStyle(
            "score",
            fontName="Helvetica-Bold",
            fontSize=36,
            textColor=C_PRIMARY,
            alignment=TA_CENTER,
            spaceAfter=0,
        ),
        "center": ParagraphStyle(
            "center",
            fontName="Helvetica",
            fontSize=9,
            textColor=C_TEXT,
            alignment=TA_CENTER,
        ),
        "message": ParagraphStyle(
            "message",
            fontName="Helvetica",
            fontSize=8.5,
            textColor=C_TEXT,
            spaceAfter=4,
            leading=13,
            leftIndent=6,
        ),
        "tag": ParagraphStyle(
            "tag",
            fontName="Helvetica-Bold",
            fontSize=8,
            textColor=C_WHITE,
            alignment=TA_CENTER,
        ),
        "footer": ParagraphStyle(
            "footer",
            fontName="Helvetica",
            fontSize=7.5,
            textColor=C_SUBTEXT,
            alignment=TA_CENTER,
        ),
    }

    return custom


# ═══════════════════════════════════════════════════════════════════════════
# COMPOSANTS
# ═══════════════════════════════════════════════════════════════════════════

def colored_badge(text: str, bg_color, styles) -> Table:
    """Badge coloré (priorité, urgence, etc.)"""
    cell = Paragraph(f"<b>{text}</b>", styles["tag"])
    t = Table([[cell]], colWidths=[3.5*cm], rowHeights=[0.55*cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg_color),
        ("ROUNDEDCORNERS", [4]),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


def score_bar(value: float, max_val: float,
              color, width: float = 7.0) -> Table:
    """Barre de progression pour les dimensions."""
    pct    = min(1.0, value / max_val) if max_val > 0 else 0
    filled = width * pct
    empty  = width - filled

    filled_cell = ""
    empty_cell  = ""

    cols = []
    widths = []

    if filled > 0:
        cols.append("")
        widths.append(filled * cm)
    if empty > 0:
        cols.append("")
        widths.append(empty * cm)

    t = Table([cols], colWidths=widths, rowHeights=[0.3 * cm])
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]
    if filled > 0:
        style.append(("BACKGROUND", (0, 0), (0, 0), color))
        style.append(("ROUNDEDCORNERS", [3]))
    if empty > 0 and filled > 0:
        style.append(("BACKGROUND", (1, 0), (1, 0),
                       colors.HexColor("#e8e8f0")))
    elif empty > 0:
        style.append(("BACKGROUND", (0, 0), (0, 0),
                       colors.HexColor("#e8e8f0")))

    t.setStyle(TableStyle(style))
    return t


def section_header(title: str, styles) -> list:
    """En-tête de section avec ligne colorée."""
    return [
        Paragraph(title, styles["section"]),
        HRFlowable(
            width="100%", thickness=1.5,
            color=C_PRIMARY, spaceAfter=6
        ),
    ]


def info_table(rows: list, styles) -> Table:
    """Tableau d'informations clé-valeur."""
    data = []
    for label, value in rows:
        data.append([
            Paragraph(f"<b>{label}</b>", styles["body_small"]),
            Paragraph(str(value) if value else "—", styles["body"]),
        ])

    t = Table(data, colWidths=[4.5*cm, 10*cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), C_LIGHT),
        ("TEXTCOLOR", (0, 0), (-1, -1), C_TEXT),
        ("ALIGN", (0, 0), (0, -1), "RIGHT"),
        ("ALIGN", (1, 0), (1, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (0, -1), 8),
        ("RIGHTPADDING", (0, 0), (0, -1), 8),
        ("LEFTPADDING", (1, 0), (1, -1), 10),
        ("GRID", (0, 0), (-1, -1), 0.5, C_BORDER),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1),
         [colors.white, C_LIGHT]),
    ]))
    return t


# ═══════════════════════════════════════════════════════════════════════════
# GÉNÉRATEUR PDF PRINCIPAL
# ═══════════════════════════════════════════════════════════════════════════

def generate_lead_pdf(
    lead: dict,
    messages_df: pd.DataFrame = None,
    avis_df: pd.DataFrame = None,
) -> bytes:
    """
    Génère un PDF complet pour un lead.

    Args:
        lead        : dict avec toutes les infos du lead (depuis PostgreSQL)
        messages_df : DataFrame des messages LLM générés
        avis_df     : DataFrame des avis Google

    Returns:
        bytes du PDF généré
    """
    buffer = io.BytesIO()
    styles = get_styles()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=1.8*cm,
        leftMargin=1.8*cm,
        topMargin=1.8*cm,
        bottomMargin=1.8*cm,
        title=f"Fiche Lead — {lead.get('nom', 'N/A')}",
        author="Leads Intelligence Platform",
    )

    story = []
    W = A4[0] - 3.6*cm  # largeur utile

    # ── Données du lead ───────────────────────────────────────────────────
    nom       = str(lead.get("nom", "N/A") or "N/A")
    score     = float(lead.get("score", 0) or 0)
    priorite  = str(lead.get("priorite", "Faible") or "Faible")
    secteur   = str(lead.get("secteur_detected") or lead.get("secteur") or "N/A")
    ville     = str(lead.get("ville", "N/A") or "N/A")
    telephone = str(lead.get("telephone", "N/A") or "N/A")
    site_web  = str(lead.get("site_web", "N/A") or "N/A")[:50]
    site_type = str(lead.get("site_type", "none") or "none")
    nb_avis   = int(lead.get("nb_avis", 0) or 0)
    note      = float(lead.get("note_moyenne", 0) or 0)
    pct_pos   = float(lead.get("pct_avis_positif", 0) or 0)
    pct_neg   = float(lead.get("pct_avis_negatif", 0) or 0)
    reco      = str(lead.get("recommandation", "N/A") or "N/A")
    offre     = str(lead.get("type_offre", "N/A") or "N/A")
    urgence   = str(lead.get("urgence_reco", "N/A") or "N/A")
    raison    = str(lead.get("raison_reco", "") or "")
    cluster   = str(lead.get("cluster_label", "N/A") or "N/A")
    contacted = bool(lead.get("is_contacted", False))

    prio_color = PRIORITY_COLORS.get(priorite, C_PRIMARY)
    prio_label = PRIORITY_ICONS.get(priorite, priorite)

    site_labels = {
        "none":   "❌ Aucun site web",
        "social": "📱 Réseaux sociaux uniquement",
        "basic":  "⚠️ Site basique (Wix/Weebly)",
        "real":   "✅ Site web professionnel",
    }
    site_label = site_labels.get(site_type, "N/A")

    # ══════════════════════════════════════════════════════════════════════
    # SECTION 1 — HEADER
    # ══════════════════════════════════════════════════════════════════════

    # Bandeau supérieur coloré
    header_data = [[
        Paragraph(
            f"<b>FICHE COMMERCIALE — LEADS INTELLIGENCE</b>",
            ParagraphStyle("h", fontName="Helvetica-Bold",
                           fontSize=9, textColor=C_WHITE)
        ),
        Paragraph(
            datetime.now().strftime("%d/%m/%Y %H:%M"),
            ParagraphStyle("hr", fontName="Helvetica",
                           fontSize=9, textColor=C_WHITE,
                           alignment=TA_RIGHT)
        ),
    ]]
    header_t = Table(header_data, colWidths=[W*0.7, W*0.3])
    header_t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_PRIMARY),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (0, -1), 12),
        ("RIGHTPADDING", (-1, 0), (-1, -1), 12),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROUNDEDCORNERS", [6]),
    ]))
    story.append(header_t)
    story.append(Spacer(1, 0.4*cm))

    # Nom + score + badges
    score_cell = [
        Paragraph(f"{score:.0f}", styles["score"]),
        Paragraph("/100", styles["center"]),
        Spacer(1, 0.2*cm),
        colored_badge(prio_label, prio_color, styles),
    ]

    nom_cell = [
        Paragraph(f"<b>{nom}</b>",
                  ParagraphStyle("nom", fontName="Helvetica-Bold",
                                 fontSize=16, textColor=C_TEXT,
                                 spaceAfter=6)),
        Paragraph(
            f"{secteur.replace('_', ' ').title()} &nbsp;|&nbsp; "
            f"{ville} &nbsp;|&nbsp; {site_label}",
            styles["subtitle"]
        ),
        Spacer(1, 0.3*cm),
        Paragraph(
            f"<b>📞</b> {telephone} &nbsp;&nbsp; "
            f"<b>🌐</b> {site_web} &nbsp;&nbsp; "
            f"<b>🔵</b> {cluster}",
            styles["body_small"]
        ),
        Spacer(1, 0.2*cm),
        Paragraph(
            f"<b>⭐ Note Google :</b> {note:.1f}/5 &nbsp;&nbsp; "
            f"<b>💬 Avis :</b> {nb_avis} &nbsp;&nbsp; "
            f"<b>📞 Contact :</b> {'✅ Contacté' if contacted else '❌ Non contacté'}",
            styles["body"]
        ),
    ]

    title_t = Table(
        [[nom_cell, score_cell]],
        colWidths=[W * 0.72, W * 0.28],
    )
    title_t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "CENTER"),
        ("BACKGROUND", (0, 0), (-1, -1), C_LIGHT),
        ("BOX", (0, 0), (-1, -1), 1, C_BORDER),
        ("ROUNDEDCORNERS", [6]),
        ("TOPPADDING", (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
        ("LEFTPADDING", (0, 0), (0, -1), 14),
        ("RIGHTPADDING", (-1, 0), (-1, -1), 14),
    ]))
    story.append(title_t)
    story.append(Spacer(1, 0.5*cm))

    # ══════════════════════════════════════════════════════════════════════
    # SECTION 2 — SCORING DÉTAILLÉ
    # ══════════════════════════════════════════════════════════════════════
    story.extend(section_header("📊 Analyse du scoring", styles))

    dims = [
        ("score_besoin_digital",  "Besoin digital",   30, C_DANGER),
        ("score_capacite_payer",  "Capacité à payer", 25, C_WARNING),
        ("score_reputation",      "Réputation",       15, C_INFO),
        ("score_joignabilite",    "Joignabilité",     10, C_SUCCESS),
        ("score_secteur",         "Secteur",          10, C_PRIMARY),
        ("score_ville",           "Ville",            10, C_TEAL),
    ]

    dim_data = [["Dimension", "Score", "Barre de progression", "Max"]]
    for col, label, maxi, color in dims:
        val = float(lead.get(col, 0) or 0)
        bar = score_bar(val, maxi, color, width=6.5)
        dim_data.append([
            Paragraph(label, styles["body"]),
            Paragraph(f"<b>{val:.1f}</b>", styles["bold"]),
            bar,
            Paragraph(f"{maxi} pts", styles["body_small"]),
        ])

    # Bonus/Malus
    bonus_items = [
        ("bonus_strat",   "Bonus stratégique", C_SUCCESS),
        ("bonus_nlp_pos", "Bonus NLP +",       C_SUCCESS),
        ("malus_nlp_neg", "Malus NLP -",       C_DANGER),
        ("malus_social",  "Malus social",      C_WARNING),
    ]
    for col, label, color in bonus_items:
        val = float(lead.get(col, 0) or 0)
        if val != 0:
            sign = "+" if val > 0 else ""
            dim_data.append([
                Paragraph(f"<i>{label}</i>", styles["body_small"]),
                Paragraph(f"<b>{sign}{val:.0f}</b>",
                          ParagraphStyle("bv", fontName="Helvetica-Bold",
                                         fontSize=9, textColor=color)),
                "",
                "",
            ])

    dim_t = Table(
        dim_data,
        colWidths=[4.5*cm, 1.8*cm, 7.2*cm, 1.5*cm],
    )
    dim_t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), C_PRIMARY),
        ("TEXTCOLOR", (0, 0), (-1, 0), C_WHITE),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("ALIGN", (1, 1), (1, -1), "CENTER"),
        ("ALIGN", (3, 1), (3, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("GRID", (0, 0), (-1, -1), 0.5, C_BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, C_LIGHT]),
    ]))
    story.append(dim_t)
    story.append(Spacer(1, 0.4*cm))

    # ══════════════════════════════════════════════════════════════════════
    # SECTION 3 — NLP + RECOMMANDATION (côte à côte)
    # ══════════════════════════════════════════════════════════════════════
    story.extend(section_header("🧠 NLP & Recommandation commerciale", styles))

    # NLP
    if pct_pos > 0 or pct_neg > 0:
        pct_neu = max(0, 100 - pct_pos - pct_neg)
        if pct_neg > 30:
            nlp_verdict = "🚨 Réputation dégradée — proposer gestion e-réputation"
            nlp_color   = C_DANGER
        elif pct_pos >= 80:
            nlp_verdict = "💎 Excellente réputation — client sérieux"
            nlp_color   = C_SUCCESS
        elif pct_pos >= 60:
            nlp_verdict = "👍 Bonne réputation — potentiel confirmé"
            nlp_color   = C_WARNING
        else:
            nlp_verdict = "😐 Sentiment neutre — à surveiller"
            nlp_color   = C_SUBTEXT

        nlp_content = [
            Paragraph("<b>Analyse de sentiment (DistilBERT)</b>",
                      styles["bold"]),
            Spacer(1, 0.2*cm),
            Paragraph(f"😊 Positifs  : <b>{pct_pos:.0f}%</b>",
                      styles["body"]),
            Paragraph(f"😐 Neutres   : <b>{pct_neu:.0f}%</b>",
                      styles["body"]),
            Paragraph(f"😞 Négatifs  : <b>{pct_neg:.0f}%</b>",
                      styles["body"]),
            Spacer(1, 0.3*cm),
            Paragraph(nlp_verdict,
                      ParagraphStyle("nv", fontName="Helvetica-Bold",
                                     fontSize=8.5, textColor=nlp_color)),
        ]
    else:
        nlp_content = [
            Paragraph("Pas de données NLP disponibles.", styles["body_small"])
        ]

    # Recommandation
    urgence_colors = {
        "Immédiate":  C_DANGER,
        "Planifiée":  C_WARNING,
        "Long terme": C_SUCCESS,
    }
    urg_color = urgence_colors.get(urgence, C_SUBTEXT)

    reco_content = [
        Paragraph("<b>Recommandation commerciale</b>", styles["bold"]),
        Spacer(1, 0.2*cm),
        Paragraph(f"<b>Urgence :</b> {urgence}", styles["body"]),
        Paragraph(f"<b>Offre :</b> {offre}", styles["body"]),
        Spacer(1, 0.2*cm),
        Paragraph(reco[:200], styles["body"]),
    ]
    if raison:
        reco_content.append(Spacer(1, 0.15*cm))
        reco_content.append(
            Paragraph(f"<i>Raison : {raison[:150]}</i>",
                      styles["body_small"])
        )

    nlp_reco = Table(
        [[nlp_content, reco_content]],
        colWidths=[W * 0.45, W * 0.55],
    )
    nlp_reco.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#f8f8ff")),
        ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#fff8f0")),
        ("BOX", (0, 0), (0, 0), 1, C_BORDER),
        ("BOX", (1, 0), (1, 0), 1, C_BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("LINEAFTER", (0, 0), (0, 0), 1.5, urg_color),
        ("ROUNDEDCORNERS", [4]),
    ]))
    story.append(nlp_reco)
    story.append(Spacer(1, 0.4*cm))

    # ══════════════════════════════════════════════════════════════════════
    # SECTION 4 — MESSAGES LLM
    # ══════════════════════════════════════════════════════════════════════
    if messages_df is not None and not messages_df.empty:
        story.extend(section_header("✉️ Messages commerciaux (IA générative)", styles))

        channel_info = {
            "email":    ("📧 Email",          C_PRIMARY),
            "linkedin": ("💼 LinkedIn",       C_INFO),
            "call":     ("📞 Script d'appel", C_TEAL),
        }

        for _, msg in messages_df.iterrows():
            channel = str(msg.get("channel", "email"))
            ch_label, ch_color = channel_info.get(
                channel, (channel.title(), C_PRIMARY)
            )

            content = (
                str(msg.get("edited_message") or "")
                if pd.notna(msg.get("edited_message")) and
                   str(msg.get("edited_message", "")).strip()
                else str(msg.get("message", "") or "")
            )
            content = content[:600]

            validated = bool(msg.get("is_validated", False))
            sent      = bool(msg.get("is_sent", False))
            status    = "Envoyé ✓" if sent else ("Validé" if validated else "Non validé")
            langue    = "🇫🇷 Français" if str(msg.get("langue", "")).lower() == "francais" \
                        else "🇹🇳 Arabe"

            msg_content = [
                Table(
                    [[
                        Paragraph(f"<b>{ch_label}</b>",
                                  ParagraphStyle("cl", fontName="Helvetica-Bold",
                                                 fontSize=9, textColor=ch_color)),
                        Paragraph(f"{langue} — {status}",
                                  ParagraphStyle("ls", fontName="Helvetica",
                                                 fontSize=8, textColor=C_SUBTEXT,
                                                 alignment=TA_RIGHT)),
                    ]],
                    colWidths=[W * 0.5 - 0.6*cm, W * 0.5 - 0.6*cm],
                    style=[
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("TOPPADDING", (0, 0), (-1, -1), 0),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                    ]
                ),
                Spacer(1, 0.2*cm),
            ]

            if msg.get("subject") and pd.notna(msg.get("subject")):
                msg_content.append(
                    Paragraph(f"<b>Objet :</b> {msg['subject']}",
                               styles["body_small"])
                )
                msg_content.append(Spacer(1, 0.15*cm))

            msg_content.append(Paragraph(content, styles["message"]))

            msg_t = Table(
                [[msg_content]],
                colWidths=[W],
            )
            msg_t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1),
                 colors.HexColor("#f8f8ff")),
                ("BOX", (0, 0), (-1, -1), 0.5, C_BORDER),
                ("LINEBEFORE", (0, 0), (0, -1), 3, ch_color),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("ROUNDEDCORNERS", [4]),
            ]))
            story.append(msg_t)
            story.append(Spacer(1, 0.25*cm))

    # ══════════════════════════════════════════════════════════════════════
    # SECTION 5 — AVIS GOOGLE
    # ══════════════════════════════════════════════════════════════════════
    if avis_df is not None and not avis_df.empty:
        story.extend(section_header("💬 Avis Google récents", styles))

        sentiment_colors = {
            "positive": C_SUCCESS,
            "negative": C_DANGER,
            "neutral":  C_SUBTEXT,
        }
        sentiment_labels = {
            "positive": "😊 Positif",
            "negative": "😞 Négatif",
            "neutral":  "😐 Neutre",
        }

        avis_rows = [["Auteur", "Note", "Sentiment", "Extrait de l'avis"]]

        for _, avis in avis_df.head(6).iterrows():
            sentiment = str(avis.get("sentiment", "neutral") or "neutral")
            s_color   = sentiment_colors.get(sentiment, C_SUBTEXT)
            s_label   = sentiment_labels.get(sentiment, sentiment)
            note_avis = avis.get("note_avis")
            stars     = "★" * int(note_avis) if note_avis and pd.notna(note_avis) else "—"
            texte     = str(avis.get("texte", "") or "")[:120]

            avis_rows.append([
                Paragraph(str(avis.get("auteur", "—") or "—")[:20],
                          styles["body_small"]),
                Paragraph(stars, styles["body_small"]),
                Paragraph(s_label,
                          ParagraphStyle("sl", fontName="Helvetica-Bold",
                                         fontSize=8, textColor=s_color)),
                Paragraph(f"{texte}{'...' if len(texte) >= 120 else ''}",
                          styles["body_small"]),
            ])

        avis_t = Table(
            avis_rows,
            colWidths=[3*cm, 1.8*cm, 2.5*cm, W - 7.3*cm],
        )
        avis_t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), C_PRIMARY),
            ("TEXTCOLOR", (0, 0), (-1, 0), C_WHITE),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8.5),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("GRID", (0, 0), (-1, -1), 0.5, C_BORDER),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, C_LIGHT]),
        ]))
        story.append(avis_t)
        story.append(Spacer(1, 0.4*cm))

    # ══════════════════════════════════════════════════════════════════════
    # FOOTER
    # ══════════════════════════════════════════════════════════════════════
    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(
        width="100%", thickness=0.8, color=C_BORDER, spaceAfter=6
    ))
    story.append(Paragraph(
        f"Généré par Leads Intelligence Platform — "
        f"{datetime.now().strftime('%d/%m/%Y à %H:%M')} — "
        f"Score calculé par pipeline NLP + Scoring Engine v6",
        styles["footer"]
    ))

    # ── Génération ────────────────────────────────────────────────────────
    doc.build(story)
    buffer.seek(0)
    return buffer.read()