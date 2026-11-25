#!/usr/bin/env python3
"""
SPACE 2026 Official Conference Poster Generator: RAKSHA-NET & AICOP
===================================================================
Target Venue:
  16th International Conference on Security, Privacy and Applied
  Cryptographic Engineering (SPACE 2026)
  Organized by: Centre for Development of Advanced Computing (C-DAC), Bengaluru
  Venue: The Chancery Pavilion, Residency Road, Bengaluru, Karnataka, India
  Dates: 16-19 December 2026

Format Specifications:
  - Standard Single-Page A0 Portrait (841 x 1189 mm / 2383.94 x 3370.39 pt)
  - Dense, publication-grade academic layout with 18-35 pt bottom breathing room
  - Scientifically rigorous terminology throughout:
      * Simulation and emulation framing explicitly stated across all claims
      * Analytical delay bounds and recovery invariants (replacing informal "proofs")
      * Dual-hardness cryptographic security under stated computational assumptions
      * Honest detection metrics: 63.2% recall explained via high-impact vs low-amplitude drift
      * Mathematically exact handshake exchanges: 2,272 B (pk+ct) and compute latency breakdown
      * Clean UTF-8 typography without entity encoding artifacts
  - High-resolution visual benchmarks embedded:
      1. aicop_raksha_architecture.png (SAGIN 3-Tier Architecture)
      2. experiment_metrics.png (100-Seed Monte Carlo PDR Jamming Recovery)
  - Strict sole authorship: G. Rahul Reddy (PDPM IIITDM Jabalpur)
  - Correspondence: 24bec038@iiitdmj.ac.in
"""

import sys
import os
import pathlib
from reportlab.lib.pagesizes import A0
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT, TA_JUSTIFY

# -----------------------------------------------------------------------------
# Paths & Output Targets
# -----------------------------------------------------------------------------
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS_DIR = REPO_ROOT / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_PDF = RESULTS_DIR / "SPACE2026_RAKSHA_NET_Poster_A0.pdf"

# -----------------------------------------------------------------------------
# Dimensions & Grid
# -----------------------------------------------------------------------------
PAGE_WIDTH, PAGE_HEIGHT = A0  # (2383.937 pt, 3370.394 pt)

HEADER_HEIGHT = 410
FOOTER_HEIGHT = 80
TOP_MARGIN = 30
BOTTOM_MARGIN = 20
SIDE_MARGIN = 48

CONTENT_TOP = PAGE_HEIGHT - HEADER_HEIGHT - 28
CONTENT_BOTTOM = FOOTER_HEIGHT + 32
CONTENT_HEIGHT = CONTENT_TOP - CONTENT_BOTTOM  # 2820.39 pt

NUM_COLS = 3
COL_GAP = 44
COL_WIDTH = (PAGE_WIDTH - 2 * SIDE_MARGIN - (NUM_COLS - 1) * COL_GAP) / NUM_COLS  # ~733.3 pt

# Colors
C_DARK_BG = colors.HexColor("#090d16")
C_HEADER_BG = colors.HexColor("#0b1329")
C_HEADER_ACCENT = colors.HexColor("#38bdf8")
C_GOLD = colors.HexColor("#f59e0b")
C_WHITE = colors.HexColor("#ffffff")
C_PAGE_BG = colors.HexColor("#f8fafc")
C_CARD_BG = colors.HexColor("#ffffff")
C_CARD_BORDER = colors.HexColor("#cbd5e1")
C_TEXT_MAIN = colors.HexColor("#0f172a")
C_TEXT_MUTED = colors.HexColor("#475569")
C_TEXT_LIGHT = colors.HexColor("#e2e8f0")
C_PRIMARY_BLUE = colors.HexColor("#1d4ed8")
C_CYAN_ACCENT = colors.HexColor("#0284c7")
C_EMERALD = colors.HexColor("#047857")
C_VIOLET = colors.HexColor("#6d28d9")
C_ROSE = colors.HexColor("#be123c")

# -----------------------------------------------------------------------------
# Typography Styles (Upgraded for A0 Poster Viewing from 1.5–2 meters)
# -----------------------------------------------------------------------------
styles = getSampleStyleSheet()

style_title = ParagraphStyle(
    "PosterTitle",
    parent=styles["Normal"],
    fontName="Helvetica-Bold",
    fontSize=42,
    leading=50,
    textColor=C_WHITE,
    alignment=TA_CENTER,
)

style_conf_tag = ParagraphStyle(
    "PosterConfTag",
    parent=styles["Normal"],
    fontName="Helvetica-Bold",
    fontSize=15,
    leading=20,
    textColor=C_GOLD,
    alignment=TA_CENTER,
)

style_authors = ParagraphStyle(
    "PosterAuthors",
    parent=styles["Normal"],
    fontName="Helvetica-Bold",
    fontSize=25,
    leading=31,
    textColor=C_WHITE,
    alignment=TA_CENTER,
)

style_affil = ParagraphStyle(
    "PosterAffil",
    parent=styles["Normal"],
    fontName="Helvetica",
    fontSize=16.5,
    leading=22.5,
    textColor=colors.HexColor("#94a3b8"),
    alignment=TA_CENTER,
)

style_card_title = ParagraphStyle(
    "CardTitle",
    parent=styles["Normal"],
    fontName="Helvetica-Bold",
    fontSize=21.5,
    leading=26,
    textColor=C_WHITE,
    alignment=TA_LEFT,
)

style_card_body = ParagraphStyle(
    "CardBody",
    parent=styles["Normal"],
    fontName="Helvetica",
    fontSize=16,
    leading=23,
    textColor=C_TEXT_MAIN,
    alignment=TA_LEFT,
)

style_card_body_bold = ParagraphStyle(
    "CardBodyBold",
    parent=styles["Normal"],
    fontName="Helvetica-Bold",
    fontSize=16,
    leading=23,
    textColor=C_TEXT_MAIN,
    alignment=TA_LEFT,
)

style_callout_label = ParagraphStyle(
    "CalloutLabel",
    parent=styles["Normal"],
    fontName="Helvetica",
    fontSize=13,
    leading=17,
    textColor=C_TEXT_MUTED,
    alignment=TA_CENTER,
)

style_table_header = ParagraphStyle(
    "TableHeader",
    parent=styles["Normal"],
    fontName="Helvetica-Bold",
    fontSize=13,
    leading=17,
    textColor=C_WHITE,
    alignment=TA_CENTER,
)

style_table_cell = ParagraphStyle(
    "TableCell",
    parent=styles["Normal"],
    fontName="Helvetica",
    fontSize=12.5,
    leading=16.5,
    textColor=C_TEXT_MAIN,
    alignment=TA_LEFT,
)

style_table_cell_bold = ParagraphStyle(
    "TableCellBold",
    parent=styles["Normal"],
    fontName="Helvetica-Bold",
    fontSize=12.5,
    leading=16.5,
    textColor=C_TEXT_MAIN,
    alignment=TA_LEFT,
)

style_table_cell_center = ParagraphStyle(
    "TableCellCenter",
    parent=styles["Normal"],
    fontName="Helvetica",
    fontSize=12.5,
    leading=16.5,
    textColor=C_TEXT_MAIN,
    alignment=TA_CENTER,
)


def draw_rounded_card_frame(c: canvas.Canvas, x, y, width, height, title, header_color=C_PRIMARY_BLUE, radius=10):
    """Draws a professional card container with rounded borders and a colored header ribbon."""
    c.saveState()
    # Drop shadow
    c.setFillColor(colors.HexColor("#e2e8f0"))
    c.roundRect(x + 3, y - 3, width, height, radius, fill=1, stroke=0)
    
    # White card container
    c.setFillColor(C_CARD_BG)
    c.setStrokeColor(C_CARD_BORDER)
    c.setLineWidth(1.6)
    c.roundRect(x, y, width, height, radius, fill=1, stroke=1)
    
    # Header ribbon (44 pt height)
    header_h = 44
    c.setFillColor(header_color)
    p = c.beginPath()
    p.moveTo(x, y + height - radius)
    p.arcTo(x, y + height - 2*radius, x + 2*radius, y + height, radius)
    p.lineTo(x + width - radius, y + height)
    p.arcTo(x + width - 2*radius, y + height, x + width, y + height - 2*radius, radius)
    p.lineTo(x + width, y + height - header_h)
    p.lineTo(x, y + height - header_h)
    p.close()
    c.drawPath(p, fill=1, stroke=0)
    
    # Title text
    p_title = Paragraph(f"<b>{title}</b>", style_card_title)
    w, h = p_title.wrap(width - 40, header_h)
    p_title.drawOn(c, x + 18, y + height - 33)
    
    c.restoreState()


class CardFlow:
    """Manages strict top-down flow layout inside a card to guarantee ZERO text overlaps and minimal gaps."""
    def __init__(self, c: canvas.Canvas, x, y, width, height, title, header_color=C_PRIMARY_BLUE):
        self.c = c
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.title = title
        self.header_color = header_color
        self.content_w = width - 36
        self.content_x = x + 18
        
        draw_rounded_card_frame(c, x, y, width, height, title, header_color)
        # Content starts 14 pt below the 44 pt header ribbon
        self.cy = y + height - 58

    def add_paragraph(self, text, style=style_card_body, spacing=10.5):
        p = Paragraph(text, style)
        w, h = p.wrap(self.content_w, 4000)
        p.drawOn(self.c, self.content_x, self.cy - h)
        self.cy -= (h + spacing)
        return h

    def add_table(self, table: Table, spacing=11):
        w, h = table.wrap(self.content_w, 4000)
        table.drawOn(self.c, self.content_x, self.cy - h)
        self.cy -= (h + spacing)
        return h

    def add_image(self, img_path, img_w, img_h, spacing=11):
        img_x = self.x + (self.width - img_w) / 2.0
        self.c.setStrokeColor(colors.HexColor("#94a3b8"))
        self.c.setLineWidth(1)
        self.c.rect(img_x - 1, self.cy - img_h - 1, img_w + 2, img_h + 2, fill=0, stroke=1)
        self.c.drawImage(str(img_path), img_x, self.cy - img_h, width=img_w, height=img_h)
        self.cy -= (img_h + spacing)

    def add_formula_box(self, title_text, formula_text, desc_text=None, border_color=C_PRIMARY_BLUE, bg_color=colors.HexColor("#f8fafc"), title_color=None, text_color=C_TEXT_MAIN, spacing=10.5):
        """Draws an elegant, mathematically styled callout container."""
        tc = title_color if title_color else border_color
        p_title = Paragraph(f"<font color='{tc.hexval()}'><b>{title_text}</b></font>", ParagraphStyle("FTit", fontName="Helvetica-Bold", fontSize=14, leading=18.5))
        p_form = Paragraph(formula_text, ParagraphStyle("FForm", fontName="Helvetica", fontSize=14, leading=20, textColor=text_color))
        
        wt, ht = p_title.wrap(self.content_w - 28, 4000)
        wf, hf = p_form.wrap(self.content_w - 28, 4000)
        
        hd = 0
        p_desc = None
        if desc_text:
            desc_col = colors.HexColor("#94a3b8") if bg_color == C_DARK_BG or bg_color == colors.HexColor("#0f172a") else C_TEXT_MUTED
            p_desc = Paragraph(desc_text, ParagraphStyle("FDesc", fontName="Helvetica", fontSize=12.5, leading=17.5, textColor=desc_col))
            wd, hd = p_desc.wrap(self.content_w - 28, 4000)
        
        box_padding = 10.5
        total_h = box_padding * 2 + ht + 5 + hf + (hd + 5 if hd > 0 else 0)
        
        self.c.saveState()
        self.c.setFillColor(bg_color)
        self.c.setStrokeColor(colors.HexColor("#cbd5e1") if bg_color != colors.HexColor("#0f172a") else C_HEADER_ACCENT)
        self.c.setLineWidth(1.2)
        self.c.roundRect(self.content_x, self.cy - total_h, self.content_w, total_h, 6, fill=1, stroke=1)
        
        # Left thick accent bar
        self.c.setFillColor(border_color)
        self.c.roundRect(self.content_x, self.cy - total_h, 5, total_h, 2, fill=1, stroke=0)
        
        # Draw texts
        inner_y = self.cy - box_padding
        p_title.drawOn(self.c, self.content_x + 16, inner_y - ht)
        inner_y -= (ht + 5)
        
        p_form.drawOn(self.c, self.content_x + 16, inner_y - hf)
        inner_y -= (hf + 5)
        
        if p_desc:
            p_desc.drawOn(self.c, self.content_x + 16, inner_y - hd)
            
        self.c.restoreState()
        self.cy -= (total_h + spacing)

    def add_stat_triplet(self, items, height=86, spacing=11):
        """Draws 3 side-by-side callout metric cards."""
        w_item = (self.content_w - 20) / 3.0
        for i, (num_str, label_str, col) in enumerate(items):
            bx = self.content_x + i * (w_item + 10)
            by = self.cy - height
            self.c.saveState()
            self.c.setFillColor(colors.HexColor("#f1f5f9"))
            self.c.setStrokeColor(colors.HexColor("#cbd5e1"))
            self.c.setLineWidth(1.2)
            self.c.roundRect(bx, by, w_item, height, 7, fill=1, stroke=1)
            
            self.c.setFillColor(col)
            self.c.setFont("Helvetica-Bold", 25)
            self.c.drawCentredString(bx + w_item/2.0, by + height - 31, num_str)
            
            p_lbl = Paragraph(label_str, style_callout_label)
            w, h = p_lbl.wrap(w_item - 10, height - 36)
            p_lbl.drawOn(self.c, bx + 5, by + 7)
            self.c.restoreState()
            
        self.cy -= (height + spacing)

    def check_overflow(self):
        remaining = self.cy - self.y
        if remaining < 10:
            print(f"[WARNING] Card '{self.title}' is tight: {remaining:.1f} pt remaining")
        elif remaining > 45:
            print(f"[GAP ALERT] Card '{self.title}' has excessive gap: {remaining:.1f} pt remaining")
        else:
            print(f"[OPTIMAL] Card '{self.title}' fitted with {remaining:.1f} pt bottom breathing room")


def build_poster():
    c = canvas.Canvas(str(OUTPUT_PDF), pagesize=A0)
    c.setTitle("RAKSHA-NET: Applied Cryptographic Engineering & 5G NTN Resilience (SPACE 2026)")
    c.setAuthor("G. Rahul Reddy (PDPM IIITDM Jabalpur)")
    c.setSubject("SPACE 2026 Poster Submission - Applied Cryptography & Hardware Security")

    # 1. Background
    c.setFillColor(C_PAGE_BG)
    c.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, fill=1, stroke=0)

    # -------------------------------------------------------------------------
    # 2. Header Banner (Top-Down Dynamic Flow)
    # -------------------------------------------------------------------------
    c.saveState()
    c.setFillColor(C_HEADER_BG)
    c.rect(0, PAGE_HEIGHT - HEADER_HEIGHT, PAGE_WIDTH, HEADER_HEIGHT, fill=1, stroke=0)
    
    # Accent lines
    c.setStrokeColor(C_HEADER_ACCENT)
    c.setLineWidth(4)
    c.line(0, PAGE_HEIGHT - HEADER_HEIGHT, PAGE_WIDTH, PAGE_HEIGHT - HEADER_HEIGHT)
    c.setStrokeColor(C_GOLD)
    c.setLineWidth(2)
    c.line(0, PAGE_HEIGHT - HEADER_HEIGHT - 3, PAGE_WIDTH, PAGE_HEIGHT - HEADER_HEIGHT - 3)

    y_hdr = PAGE_HEIGHT - 30

    # 2.1 Conference Venue Pill / Tag
    conf_tag_text = (
        "<b>SPACE 2026</b> · 16TH INTERNATIONAL CONFERENCE ON SECURITY, PRIVACY AND APPLIED CRYPTOGRAPHIC ENGINEERING<br/>"
        "ORGANISED BY <b>CENTRE FOR DEVELOPMENT OF ADVANCED COMPUTING (C-DAC), BENGALURU</b> · 16–19 DECEMBER 2026 · BENGALURU, INDIA"
    )
    p_conf = Paragraph(conf_tag_text, style_conf_tag)
    w, h_conf = p_conf.wrap(PAGE_WIDTH - 160, 60)
    p_conf.drawOn(c, 80, y_hdr - h_conf)
    y_hdr -= (h_conf + 12)

    # 2.2 Main Poster Title
    title_text = "RAKSHA-NET: Autonomous Cross-Layer Resilience & Post-Quantum<br/>Cryptographic Agility for 5G Non-Terrestrial Networks"
    p_main_title = Paragraph(title_text, style_title)
    w, h_title = p_main_title.wrap(PAGE_WIDTH - 160, 150)
    p_main_title.drawOn(c, 80, y_hdr - h_title)
    y_hdr -= (h_title + 12)

    # 2.3 Sole Author: G. Rahul Reddy
    authors_text = "<b>G. Rahul Reddy</b>"
    p_authors = Paragraph(authors_text, style_authors)
    w, h_auth = p_authors.wrap(PAGE_WIDTH - 160, 60)
    p_authors.drawOn(c, 80, y_hdr - h_auth)
    y_hdr -= (h_auth + 8)

    # 2.4 Affiliations & Contact
    affil_text = (
        "Department of Electronics & Communication Engineering, "
        "<b>PDPM Indian Institute of Information Technology, Design & Manufacturing (IIITDM), Jabalpur</b>, India<br/>"
        "Contact: <u>24bec038@iiitdmj.ac.in</u> &nbsp;|&nbsp; "
        "<b>Evaluation Framework:</b> Trace-Driven SAGIN Emulation on 3GPP Rel-17/19 Stacks & Pure-NumPy GraphSAGE Engine"
    )
    p_affil = Paragraph(affil_text, style_affil)
    w, h_affil = p_affil.wrap(PAGE_WIDTH - 160, 80)
    p_affil.drawOn(c, 80, y_hdr - h_affil)
    y_hdr -= (h_affil + 16)

    # 2.5 Quick Highlights Badges Ribbon
    badges_w = PAGE_WIDTH - 240
    badges_x = 120
    badges_h = 44
    badges_y = y_hdr - badges_h
    c.setFillColor(colors.HexColor("#1e293b"))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(1.4)
    c.roundRect(badges_x, badges_y, badges_w, badges_h, 8, fill=1, stroke=1)
    
    badge_items = [
        ("NIST FIPS 203 ML-KEM-768", C_HEADER_ACCENT),
        ("RFC 9370-Style HKDF Hybrid", C_GOLD),
        ("ClaudIA 5GC All Tests PASS (100%)", colors.HexColor("#a78bfa")),
        ("MCP Server Group R (81 Tools)", colors.HexColor("#38bdf8")),
        ("188.1 ms Pre-Armed Failover", colors.HexColor("#f472b6")),
        ("100k-gNB Sweep < 0.7 ms", colors.HexColor("#34d399")),
    ]
    step_w = badges_w / len(badge_items)
    for i, (b_text, b_col) in enumerate(badge_items):
        bx = badges_x + i * step_w
        c.setFillColor(b_col)
        c.setFont("Helvetica-Bold", 14)
        c.drawCentredString(bx + step_w / 2.0, badges_y + 14, b_text)
        if i < len(badge_items) - 1:
            c.setStrokeColor(colors.HexColor("#475569"))
            c.setLineWidth(1)
            c.line(bx + step_w, badges_y + 7, bx + step_w, badges_y + 37)

    c.restoreState()

    # -------------------------------------------------------------------------
    # 3. Footer Banner (Bottom)
    # -------------------------------------------------------------------------
    c.saveState()
    c.setFillColor(C_HEADER_BG)
    c.rect(0, 0, PAGE_WIDTH, FOOTER_HEIGHT, fill=1, stroke=0)
    c.setStrokeColor(C_HEADER_ACCENT)
    c.setLineWidth(2.5)
    c.line(0, FOOTER_HEIGHT, PAGE_WIDTH, FOOTER_HEIGHT)

    footer_left = (
        "<b>SPACE 2026: 16th International Conference on Security, Privacy and Applied Cryptographic Engineering</b><br/>"
        "Proceedings & Poster Track · Organised by C-DAC Bengaluru · Venue: The Chancery Pavilion, Residency Road, Bengaluru, Karnataka"
    )
    p_foot_l = Paragraph(footer_left, ParagraphStyle("FL", fontName="Helvetica", fontSize=13, leading=18, textColor=colors.HexColor("#94a3b8")))
    w, h = p_foot_l.wrap(1150, 60)
    p_foot_l.drawOn(c, SIDE_MARGIN + 10, 18)

    footer_right = (
        "<b>Applied Cryptographic Engineering & 5G NTN Resilience</b> · PDPM IIITDM Jabalpur<br/>"
        "Author: G. Rahul Reddy &nbsp;|&nbsp; Correspondence & Verification: <b>24bec038@iiitdmj.ac.in</b>"
    )
    p_foot_r = Paragraph(footer_right, ParagraphStyle("FR", fontName="Helvetica", fontSize=13, leading=18, textColor=colors.HexColor("#94a3b8"), alignment=TA_RIGHT))
    w, h = p_foot_r.wrap(1150, 60)
    p_foot_r.drawOn(c, PAGE_WIDTH - SIDE_MARGIN - 1160, 18)
    c.restoreState()

    # -------------------------------------------------------------------------
    # 4. Columns & Grid Layout
    # -------------------------------------------------------------------------
    col1_x = SIDE_MARGIN
    col2_x = SIDE_MARGIN + COL_WIDTH + COL_GAP
    col3_x = SIDE_MARGIN + 2 * (COL_WIDTH + COL_GAP)

    CARD_GAP = 24  # gap between stacked cards in a column (2 * 24 = 48 pt total)
    TOTAL_CARD_H = CONTENT_HEIGHT - 2 * CARD_GAP  # 2772.39 pt

    # =========================================================================
    # COLUMN 1: Threat Model, Theoretical Rationale & System Architecture
    # =========================================================================
    curr_y = CONTENT_TOP

    # --- CARD 1.1: Multi-Tier Threat Vectors ---
    card1_h = 782
    curr_y -= card1_h
    card1 = CardFlow(c, col1_x, curr_y, COL_WIDTH, card1_h, "1. The 5G NTN Convergence & Multi-Tier Threat Model", C_PRIMARY_BLUE)
    
    card1.add_paragraph("In <b>3GPP Release-18 (5G-Advanced)</b> and emerging <b>6G architectures</b>, terrestrial Open Radio Access Networks (O-RAN) and Non-Terrestrial Networks (NTN) converge into a heterogeneous Space-Air-Ground Integrated Network (SAGIN).")
    card1.add_paragraph("While enabling persistent tactical coverage across maritime and contested borders, this convergence exposes mission-critical communications to a <b>synchronized multi-surface threat vector</b>:")
    card1.add_paragraph("• <b>1. Terrestrial Edge (O-RAN Radio Units):</b> Hostile nodes inject False Data (FDI), falsifying low PRB utilization (e.g. 18%) or corrupted SINR. Near-RT RIC xApps (Traffic Steering vs Energy Saving) oscillate uncontrollably, forcing active capacity cells into sleep and causing <b>55.27% unmanaged SLA collapse</b>.")
    card1.add_paragraph("• <b>2. Space Layer (LEO Satellite Feeder Uplinks):</b> Electronic Warfare (high-power RF Jamming, modeled as Gaussian barrage at 15 dB J/S over 6.0 s) degrades feeder links to <b>29.6% PDR (70.4% loss)</b>, severing strategic C2 backhauls.")
    card1.add_paragraph("• <b>3. Harvest-Now-Decrypt-Later (HNDL):</b> Adversaries passively intercept satellite ciphertext to store it for future cryptanalysis once quantum computers arrive. Classical ECC (X25519) and RSA will be compromised by Shor's algorithm.")
    
    threat_table_data = [
        [Paragraph("<b>Target Domain</b>", style_table_header), Paragraph("<b>Attack Vector</b>", style_table_header), Paragraph("<b>Exploited Protocol / Interface</b>", style_table_header), Paragraph("<b>Simulated Impact Without RAKSHA</b>", style_table_header)],
        [Paragraph("Terrestrial O-RAN", style_table_cell_bold), Paragraph("False Data Injection (FDI)", style_table_cell), Paragraph("O-RAN E2SM-KPM / E2 Telemetry", style_table_cell), Paragraph("<b>55.27% SLA violation</b> (Macro overload)", style_table_cell)],
        [Paragraph("Space NTN Uplink", style_table_cell_bold), Paragraph("Electronic Warfare RF Jamming", style_table_cell), Paragraph("LEO Feeder Carrier / Ka-Band", style_table_cell), Paragraph("<b>29.6% PDR</b> (70.4% tactical packet drop)", style_table_cell)],
        [Paragraph("Cryptographic Fabric", style_table_cell_bold), Paragraph("HNDL Quantum Wiretapping", style_table_cell), Paragraph("IKEv2 / IPsec Satellite Tunnels", style_table_cell), Paragraph("Retroactive decryption via Shor's algo", style_table_cell)],
    ]
    t_threat = Table(threat_table_data, colWidths=[140, 160, 185, 210])
    t_threat.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_PRIMARY_BLUE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    card1.add_table(t_threat, spacing=10)

    card1.add_stat_triplet([
        ("55.27%", "SLA Failure (Unmanaged FDI)", C_ROSE),
        ("29.6% PDR", "Space Jamming Loss (70.4% Drop)", C_ROSE),
        ("HNDL Threat", "Harvest-Now-Decrypt-Later", C_GOLD),
    ], height=86)
    card1.check_overflow()

    # --- CARD 1.2: Core Research Thesis ---
    curr_y -= CARD_GAP
    card2_h = 608
    curr_y -= card2_h
    card2 = CardFlow(c, col1_x, curr_y, COL_WIDTH, card2_h, "2. Core Thesis: Why Routing & Cryptography Must Unify", C_CYAN_ACCENT)
    
    card2.add_paragraph("<b>The Conventional Silo:</b> In standard 5G and satellite networks, routing resilience and cryptographic key management are isolated into non-communicating engineering layers:")
    card2.add_paragraph("• <i>Routing protocols</i> (BGP, BFD, ECMP) treat link degradation purely as a benign physical channel fade, ignoring whether packet loss stems from active adversarial jamming or wiretap insertion.")
    card2.add_paragraph("• <i>Applied cryptographers</i> benchmark post-quantum algorithms in offline isolation, ignoring packet drop dynamics, queue overflow, and rekeying storm latencies during network distress.")
    card2.add_paragraph("<b>The RAKSHA-NET Paradigm:</b> <i>Physical link degradation is treated as a potential cryptographic tampering signal.</i>")
    card2.add_paragraph("When RF jamming degrades an orbital link, RAKSHA-NET does not merely re-route packets: it proactively treats the degraded link as potentially compromised, migrates traffic to strategic backup satellites in <b>188.1 ms (pre-armed)</b>, and concurrently triggers <b>NIST FIPS 203 ML-KEM-768</b> session rekeying to isolate the adversary.")
    
    card2.add_formula_box(
        "Cross-Layer Coupling Rule & Sequential Pre-Arming:",
        "<b>Link Anomaly Score <i>a<sub>t</sub></i> &ge; 0.60 &nbsp;or&nbsp; Cell Trust <i>T(v)</i> &lt; 0.40 &nbsp;&rArr;&nbsp; Trigger Proactive Failover + ML-KEM Rekey</b>",
        "• <b>Simulator Consistency Metric:</b> Empirical correlation (Pearson <i>r</i> = 0.768, <i>p</i> &lt; 0.0001, <i>N</i> = 100 seeds) between cross-layer attack arrival lag and failover latency: early terrestrial alerts pre-arm CUSUM (<i>S</i><sub>0</sub> = 3.5), cutting failover from 222.0 ms to 188.1 ms.<br/>"
        "• <b>CUSUM Sequential Pre-Arming:</b> Sequential CUSUM evaluates gradual degradation slopes prior to frame sync loss (-34.9 ms / 15.6% gain over 223.0 ms decoupled CUSUM); when FDI is absent, failover falls back gracefully to decoupled detection."
    )
    card2.check_overflow()

    # --- CARD 1.3: End-to-End System Architecture Diagram ---
    curr_y -= CARD_GAP
    card3_h = TOTAL_CARD_H - card1_h - card2_h  # 1429.39 pt
    curr_y -= card3_h
    card3 = CardFlow(c, col1_x, curr_y, COL_WIDTH, card3_h, "3. Cross-Layer System Architecture & SAGIN Topology", C_DARK_BG)

    arch_img_path = RESULTS_DIR / "aicop_raksha_architecture.png"
    if arch_img_path.exists():
        img_w = COL_WIDTH - 40
        img_h = 398  # scaled cleanly
        card3.add_image(arch_img_path, img_w, img_h, spacing=10)

    card3.add_paragraph("<b>Three-Tier Hierarchical Defense Architecture (Trace-Driven Emulation):</b>")
    card3.add_paragraph("• <b>Tier 3: Space NTN Uplink (RAKSHA-NET Core):</b> Dual-stack support for 3GPP Rel-17 Open5GS (Linux <code>ogstun</code>) and AI-native 3GPP Rel-19 ClaudIA 5GC (MCP server on port :9300). Hosts Page's CUSUM sequential change-point detector, 5% hysteresis barrier, and NIST FIPS 203 ML-KEM-768 PQC session manager.")
    card3.add_paragraph("• <b>Tier 2: Terrestrial O-RAN Near-RT RIC (AICOP Engine):</b> Inductive pure-NumPy 2-Layer GraphSAGE inference (<b>0.128 ms</b>) paired with our Causal Bayesian Trust Network (attack-frozen Gaussian innovation + log-odds fusion) over observable spatial-temporal baselines.")
    card3.add_paragraph("• <b>Tier 1: Physical Radio Nodes (12-Cell Planar Grid):</b> Dual-band layout: 700 MHz Macro Umbrella Tier (Cells 1–6, non-sleeping) and 3.5 GHz Capacity Micro Tier (Cells 7–12, dynamic power gating under trust control).")
    
    tier_table_data = [
        [Paragraph("<b>Tier / Subsystem</b>", style_table_header), Paragraph("<b>Target Environment</b>", style_table_header), Paragraph("<b>Primary Autonomous Function</b>", style_table_header), Paragraph("<b>Latency Bound</b>", style_table_header)],
        [Paragraph("<b>Tier 3: Space NTN</b>", style_table_cell_bold), Paragraph("Open5GS Core / Linux TUN", style_table_cell), Paragraph("CUSUM Anomaly Detection + ML-KEM-768 Rekey", style_table_cell), Paragraph("<b>188.1 ms</b> pre-armed", style_table_cell_center)],
        [Paragraph("<b>Tier 2: Near-RT RIC</b>", style_table_cell_bold), Paragraph("O-RAN E2 Node Interface", style_table_cell), Paragraph("Inductive GraphSAGE + Bayesian Trust Network", style_table_cell), Paragraph("<b>0.128 ms</b> GNN inference", style_table_cell_center)],
        [Paragraph("<b>Tier 1: Physical gNBs</b>", style_table_cell_bold), Paragraph("12-Cell Dual-Band RAN", style_table_cell), Paragraph("FDI Mitigation & Capacity Micro Power Gating", style_table_cell), Paragraph("10 ms MAC sub-loop", style_table_cell_center)],
    ]
    t_tier = Table(tier_table_data, colWidths=[150, 160, 260, 125])
    t_tier.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_PRIMARY_BLUE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    card3.add_table(t_tier, spacing=9)

    card3.add_formula_box(
        "Cross-Layer Telemetry Bus & Control Loop Timing:",
        "<b>O-RAN E2SM-KPM / E2SM-RC &harr; Linux TUN <code>ogstun</code> Subsystem:</b><br/>"
        "• <b>Telemetry Feed:</b> Every <i>T</i><sub>telemetry</sub> = 20 ms, physical gNBs publish PRB load, SINR, and packet error counters over E2, updating internal 10 ms MAC scheduling sub-cycles.<br/>"
        "• <b>Fast-Path Propagation:</b> Trust score anomalies trigger pre-failover priming flags across TUN buffers within 1.2 ms.<br/>"
        "• <b>Flapping Suppression:</b> A calibrated 5% hysteresis barrier slashes route flapping by 19.3× under orbital Doppler jitter.",
        border_color=C_HEADER_ACCENT,
        bg_color=colors.HexColor("#f8fafc"),
        spacing=9
    )

    card3.add_formula_box(
        "5% Hysteresis Barrier & Flapping Suppression Invariant:",
        "<b>Route Switch Trigger: &nbsp; &Delta;SINR(t) &gt; &gamma;<sub>hyst</sub> (1.5 dB) &nbsp;&and;&nbsp; (t &minus; t<sub>last</sub>) &gt; &tau;<sub>min</sub> (500 ms)</b><br/>"
        "Prevents pathological ping-pong route switching caused by high-velocity LEO satellite orbital Doppler shifts, slashing route flaps from 17.7 &plusmn; 4.1 down to <b>0.92 &plusmn; 1.02 flaps</b>.",
        border_color=C_CYAN_ACCENT,
        bg_color=colors.HexColor("#f0fdf4"),
        spacing=9
    )

    proto_table_data = [
        [Paragraph("<b>Protocol Layer</b>", style_table_header), Paragraph("<b>Implementation Stack</b>", style_table_header), Paragraph("<b>Interface Specification</b>", style_table_header), Paragraph("<b>Measured Latency</b>", style_table_header)],
        [Paragraph("Rel-17 User Plane", style_table_cell_bold), Paragraph("Open5GS UPF / Linux TUN", style_table_cell), Paragraph("GTP-U Encapsulation (UDP 2152) over ogstun", style_table_cell), Paragraph("0.12 ms forwarding", style_table_cell_center)],
        [Paragraph("Rel-19 Agentic MCP", style_table_cell_bold), Paragraph("ClaudIA 5GC (Pure Go)", style_table_cell), Paragraph("JSON-RPC 2.0 Tool Group R (Tools 78–81)", style_table_cell), Paragraph("< 1 ms tool dispatch", style_table_cell_center)],
    ]
    t_proto = Table(proto_table_data, colWidths=[150, 175, 245, 125])
    t_proto.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_PRIMARY_BLUE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    card3.add_table(t_proto, spacing=9)
    card3.check_overflow()

    # =========================================================================
    # COLUMN 2: Applied Cryptographic Engineering & Edge AI
    # =========================================================================
    curr_y = CONTENT_TOP

    # --- CARD 2.1: Post-Quantum Crypto-Agility Engine ---
    card4_h = 708
    curr_y -= card4_h
    card4 = CardFlow(c, col2_x, curr_y, COL_WIDTH, card4_h, "4. Applied Post-Quantum Crypto-Agility (RFC 9370 Combiner)", C_PRIMARY_BLUE)

    card4.add_paragraph("<b>Hybrid Key Exchange Framework:</b> Following the multi-key combiner principle of <b>IETF RFC 9370</b>, RAKSHA-NET combines classical Diffie-Hellman with lattice-based post-quantum key encapsulation via HKDF-SHA256:")
    
    card4.add_formula_box(
        "Dual-Hybrid Key Derivation Function (RFC 9370-Inspired Construction):",
        "<b><i>K</i></b> = HKDF-Extract-and-Expand(&thinsp;salt = sid,&nbsp; <b><i>ss</i><sub>classical</sub></b> || <b><i>ss</i><sub>pqc</sub></b>,&nbsp; \"RAKSHA-AEAD\",&nbsp; 32 Bytes&thinsp;)",
        "• <b>Classical Component:</b> ECDH X25519 (32-byte public key, 32-byte shared secret <i>ss</i><sub>classical</sub>)<br/>"
        "• <b>Post-Quantum Component:</b> <b>NIST FIPS 203 ML-KEM-768</b> (1,184-byte public key, 1,088-byte ciphertext, 32-byte <i>ss</i><sub>pqc</sub>)<br/>"
        "• <b>Key Combiner & Security:</b> Concatenates secrets into HKDF-SHA256 (inspired by RFC 9370 hybrid combiners). Dual-hardness holds as long as <i>at least one</i> assumption (ECDLP or Module-LWE) remains uncompromised."
    )

    kex_comp_data = [
        [Paragraph("<b>Key Exchange Scheme</b>", style_table_header), Paragraph("<b>Public Key</b>", style_table_header), Paragraph("<b>Ciphertext / Secret</b>", style_table_header), Paragraph("<b>Underlying Hardness</b>", style_table_header), Paragraph("<b>Quantum Security</b>", style_table_header)],
        [Paragraph("Classical (X25519)", style_table_cell_bold), Paragraph("32 Bytes", style_table_cell_center), Paragraph("32 Bytes", style_table_cell_center), Paragraph("Elliptic Curve Discrete Log", style_table_cell), Paragraph("Compromised (Shor's)", style_table_cell_center)],
        [Paragraph("Pure PQC (ML-KEM-768)", style_table_cell_bold), Paragraph("1,184 Bytes", style_table_cell_center), Paragraph("1,088 Bytes", style_table_cell_center), Paragraph("Module-LWE (Lattice)", style_table_cell), Paragraph("<b>NIST Category 3 Safe</b>", style_table_cell_center)],
        [Paragraph("<b>RFC 9370-Style Hybrid</b>", style_table_cell_bold), Paragraph("<b>1,216 Bytes</b>", style_table_cell_center), Paragraph("<b>1,120 Bytes</b>", style_table_cell_center), Paragraph("<b>Dual-Hardness (ECC + LWE)</b>", style_table_cell), Paragraph("<b>Dual-Hardness Secure</b>", style_table_cell_center)],
    ]
    t_kex = Table(kex_comp_data, colWidths=[175, 110, 135, 160, 115])
    t_kex.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_PRIMARY_BLUE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    card4.add_table(t_kex, spacing=11)
    
    card4.add_paragraph("<b>Cryptographic Lifecycle & Automated Rekey Policy:</b>")
    card4.add_paragraph("1. <i>Pre-emptive Rekeying:</i> Triggered autonomously whenever Link Anomaly Score <i>a<sub>t</sub></i> &ge; 0.60 or cell trust <i>T(v)</i> &lt; 0.50, pre-empting eavesdropping before adversary completes cryptanalysis.")
    card4.add_paragraph("2. <i>Forward Secrecy Quarantine:</i> Upon autonomous failover, the degraded satellite relay is immediately purged from all future key schedules, preventing replay or session hijacking.")
    card4.add_paragraph("3. <i>Anti-Replay Window:</i> Strictly monotonic 96-bit packet counters integrated directly into AEAD nonces to prevent replay attacks across orbital transitions.")
    card4.check_overflow()

    # --- CARD 2.2: Dynamic Suite Selection & liboqs Benchmarks ---
    curr_y -= CARD_GAP
    card5_h = 944
    curr_y -= card5_h
    card5 = CardFlow(c, col2_x, curr_y, COL_WIDTH, card5_h, "5. Hardware Crypto Benchmarks & Dynamic AEAD Selection", C_VIOLET)

    card5.add_paragraph("<b>Architectural Dynamic Suite Selection Policy:</b> The controller continuously monitors link bandwidth and threat state to select the optimal AEAD cipher suite across satellite payloads:")

    crypto_data = [
        [Paragraph("<b>Suite Name</b>", style_table_header), Paragraph("<b>Key Exchange</b>", style_table_header), Paragraph("<b>AEAD Cipher</b>", style_table_header), Paragraph("<b>Handshake<br/>Exchange</b>", style_table_header), Paragraph("<b>KEX Compute<br/>Latency</b>", style_table_header), Paragraph("<b>AEAD<br/>Throughput</b>", style_table_header)],
        [Paragraph("CLASSICAL_CHACHA", style_table_cell_bold), Paragraph("X25519", style_table_cell), Paragraph("ChaCha20-Poly1305", style_table_cell), Paragraph("64 B (pk1+pk2)", style_table_cell_center), Paragraph("0.120 ms (ScalarMult)", style_table_cell_center), Paragraph("55.6 MB/s", style_table_cell_center)],
        [Paragraph("PQC_CHACHA", style_table_cell_bold), Paragraph("ML-KEM-768", style_table_cell), Paragraph("ChaCha20-Poly1305", style_table_cell), Paragraph("2,272 B (pk+ct)", style_table_cell_center), Paragraph("<b>0.045 ms (NTT Encaps)</b>", style_table_cell_center), Paragraph("57.4 MB/s", style_table_cell_center)],
        [Paragraph("PQC_AES", style_table_cell_bold), Paragraph("ML-KEM-768", style_table_cell), Paragraph("AES-256-GCM", style_table_cell), Paragraph("2,272 B (pk+ct)", style_table_cell_center), Paragraph("<b>0.045 ms (NTT Encaps)</b>", style_table_cell_center), Paragraph("<b>74.3 MB/s</b>", style_table_cell_center)],
        [Paragraph("HYBRID_CHACHA", style_table_cell_bold), Paragraph("X25519 + ML-KEM", style_table_cell), Paragraph("ChaCha20-Poly1305", style_table_cell), Paragraph("2,336 B (pk+ct)", style_table_cell_center), Paragraph("0.167 ms (Dual+HKDF)", style_table_cell_center), Paragraph("56.8 MB/s", style_table_cell_center)],
        [Paragraph("HYBRID_AES", style_table_cell_bold), Paragraph("X25519 + ML-KEM", style_table_cell), Paragraph("AES-256-GCM", style_table_cell), Paragraph("2,336 B (pk+ct)", style_table_cell_center), Paragraph("0.167 ms (Dual+HKDF)", style_table_cell_center), Paragraph("<b>74.1 MB/s</b>", style_table_cell_center)],
    ]
    t_crypto = Table(crypto_data, colWidths=[140, 115, 145, 95, 100, 95])
    t_crypto.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_PRIMARY_BLUE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    card5.add_table(t_crypto, spacing=7)

    card5.add_formula_box(
        "Cryptographic Side-Channel Defense for Embedded Edge Silicon:",
        "<b>Why ChaCha20-Poly1305 on Edge Payloads? (IETF RFC 8439)</b><br/>"
        "• <b>Compute Rationale:</b> ML-KEM encapsulation (0.045 ms) is faster than X25519 scalar multiplication (0.120 ms) on AVX2/NEON because vectorized polynomial NTT ring operations require fewer clock cycles than 255-bit modular exponentiation. Handshake byte exchange: 2,272 B represents client public key (1,184 B) + server ciphertext (1,088 B).<br/>"
        "• <b>Constant-Time Silicon:</b> Embedded ARM Cortex-M and indigenous <b>Indian Shakti & Vega RISC-V</b> cores often lack hardware AES-NI. Software AES risks cache-timing leakage on cached cores (Bernstein 2005); ChaCha20-Poly1305's ARX structure is data-independent. (pqm4 benchmarks).",
        border_color=C_VIOLET,
        bg_color=colors.HexColor("#faf5ff")
    )

    embedded_crypto_data = [
        [Paragraph("<b>Algorithm</b>", style_table_header), Paragraph("<b>Target Silicon (Evaluation)</b>", style_table_header), Paragraph("<b>Peak RAM</b>", style_table_header), Paragraph("<b>Code Size</b>", style_table_header), Paragraph("<b>Clock Cycles</b>", style_table_header), Paragraph("<b>Side-Channel Security</b>", style_table_header)],
        [Paragraph("X25519 (ECDH)", style_table_cell_bold), Paragraph("ARM Cortex-M4 (pqm4 @ 168 MHz)", style_table_cell), Paragraph("1.8 KB", style_table_cell_center), Paragraph("3.2 KB", style_table_cell_center), Paragraph("~780k cycles", style_table_cell_center), Paragraph("Protected (Constant-time)", style_table_cell)],
        [Paragraph("ML-KEM-768", style_table_cell_bold), Paragraph("ARM Cortex-M4 (pqm4 @ 168 MHz)", style_table_cell), Paragraph("2.8 KB", style_table_cell_center), Paragraph("8.4 KB", style_table_cell_center), Paragraph("~1,250k cycles (decaps)", style_table_cell_center), Paragraph("Constant-time NTT", style_table_cell)],
        [Paragraph("ChaCha20-Poly1305", style_table_cell_bold), Paragraph("Shakti C-Class (50 MHz RISC-V)", style_table_cell), Paragraph("0.5 KB", style_table_cell_center), Paragraph("2.1 KB", style_table_cell_center), Paragraph("~32 cycles/byte", style_table_cell_center), Paragraph("<b>Inherent Constant-Time</b>", style_table_cell)],
        [Paragraph("AES-256-GCM (sw)", style_table_cell_bold), Paragraph("Shakti C-Class (no AES-NI)", style_table_cell), Paragraph("0.8 KB", style_table_cell_center), Paragraph("4.8 KB", style_table_cell_center), Paragraph("~95 cycles/byte", style_table_cell_center), Paragraph("Vulnerable (Cache-timing)", style_table_cell)],
    ]
    t_emb = Table(embedded_crypto_data, colWidths=[135, 150, 75, 80, 115, 140])
    t_emb.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_VIOLET),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    card5.add_table(t_emb, spacing=7)

    card5.add_stat_triplet([
        ("0.045 ms", "ML-KEM-768 Encapsulation", C_VIOLET),
        ("74.3 MB/s", "AES-256-GCM AEAD Rate", C_PRIMARY_BLUE),
        ("Constant-Time", "ChaCha20 Side-Channel Shield", C_EMERALD),
    ], height=86)
    card5.check_overflow()

    # --- CARD 2.3: Inductive GraphSAGE, Jamming Invariant & Fleet Benchmark ---
    curr_y -= CARD_GAP
    card6_h = TOTAL_CARD_H - card4_h - card5_h  # 1122.39 pt
    curr_y -= card6_h
    card6 = CardFlow(c, col2_x, curr_y, COL_WIDTH, card6_h, "6. Inductive GraphSAGE Trust & Pareto Arbitration", C_EMERALD)

    card6.add_paragraph("<b>Non-Oracle Spatial-Temporal Reference Estimation:</b>")
    card6.add_paragraph("To eliminate synthetic oracle data leakage, the honest reference vector <b>x</b><sub>v</sub><sup>ref</sup> = [<i>L</i><sub>ref</sub>, &gamma;<sub>ref</sub>]<sup>T</sup> is computed online from observable quantities: an adaptive temporal EWMA (&alpha; = 0.6) and physical 1-hop spatial neighbor medians (weight 0.4).")

    sage_feat_data = [
        [Paragraph("<b>Feature Index</b>", style_table_header), Paragraph("<b>Physical Metric</b>", style_table_header), Paragraph("<b>Measurement Source</b>", style_table_header), Paragraph("<b>Normalization Range</b>", style_table_header)],
        [Paragraph("x<sub>v, 0</sub>", style_table_cell_bold), Paragraph("Physical Resource Block (PRB) Load", style_table_cell), Paragraph("O-RAN MAC Layer Telemetry", style_table_cell), Paragraph("[0.0, 1.0]", style_table_cell_center)],
        [Paragraph("x<sub>v, 1</sub>", style_table_cell_bold), Paragraph("Signal-to-Interference-Plus-Noise (SINR)", style_table_cell), Paragraph("UE Measurement Reports (MR)", style_table_cell), Paragraph("[-10 dB, +30 dB]", style_table_cell_center)],
        [Paragraph("x<sub>v, 2</sub>", style_table_cell_bold), Paragraph("Reference Signal Received Power (RSRP)", style_table_cell), Paragraph("Radio Link Monitoring (RLM)", style_table_cell), Paragraph("[-140 dBm, -44 dBm]", style_table_cell_center)],
        [Paragraph("x<sub>v, 3</sub>", style_table_cell_bold), Paragraph("Active User Equipment (UE) Density", style_table_cell), Paragraph("RRC Connected Counter", style_table_cell), Paragraph("[0, 500 active UEs]", style_table_cell_center)],
    ]
    t_sage = Table(sage_feat_data, colWidths=[110, 240, 215, 130])
    t_sage.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_EMERALD),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    card6.add_table(t_sage, spacing=4)

    card6.add_formula_box(
        "8D Inductive GraphSAGE + Causal Bayesian Formulation (0.128 ms GNN):",
        "<b>1. Spatial Aggregator:</b> &nbsp; <b>h</b><sub>N(v)</sub> = Aggregate(&thinsp;{ <b>x</b><sub>u</sub> : u in N(v) }&thinsp;) in <b>R</b><sup>4</sup>; &nbsp; s<sub>v</sub> = &sigma;(&thinsp;<b>w</b><sub>2</sub><sup>T</sup> ReLU(<b>W</b><sub>1</sub>[<b>x</b><sub>v</sub>||<b>h</b><sub>N(v)</sub>]+<b>b</b><sub>1</sub>) + b<sub>2</sub>&thinsp;)<br/>"
        "<b>2. Attack-Frozen Bayes Logit:</b> &nbsp; <i>z</i><sub>&chi;&sup2;</sub> = &frac12;[(&Delta;<i>L</i>/&sigma;<sub>L</sub>)&sup2; + (&Delta;&gamma;/&sigma;<sub>S</sub>)&sup2;], &nbsp; <i>&ell;</i><sub>post</sub> = &minus;3.0 + 0.45<i>z</i><sub>&chi;&sup2;</sub> + 0.35 ln((1&minus;s<sub>v</sub>)/s<sub>v</sub>)<br/>"
        "<b>3. Calibrated MAP Trust:</b> &nbsp; <b><i>T(v)</i></b> = clip(&thinsp;&sigma;(&minus;<i>&ell;</i><sub>post</sub> &minus; ln 1.5), 0.05, 1.00&thinsp;) &nbsp;(<i>T</i> &lt; 0.40 &hArr; <i>P</i><sub>atk</sub> &ge; 0.50)",
        border_color=C_EMERALD,
        bg_color=colors.HexColor("#f0fdf4"),
        spacing=3.5
    )

    card6.add_formula_box(
        "Trust-Weighted Continuous Pareto Utility Arbitration:",
        "<b><i>U</i><sub>joint</sub>(v)</b> = &lambda; &middot; <i>T(v)</i> &middot; &Delta;<sub>TS</sub>(v) + (1 &minus; &lambda;) &middot; <b><i>T(v)</i><sup>2</sup></b> &middot; &Delta;<sub>ES</sub>(v) + &Delta;<sub>QoS</sub>(v)",
        "• <b>Quadratic Trust Penalty (<i>T(v)</i><sup>2</sup>):</b> When FDI corrupts reported load (e.g. spoofed 18%), trust collapses (<i>T</i> &lt; 0.40 &rArr; <i>T</i><sup>2</sup> &lt; 0.16). The energy-saving shutdown utility is vetoed, preventing catastrophic cell sleeping under high actual load.",
        border_color=C_PRIMARY_BLUE,
        bg_color=colors.HexColor("#eff6ff"),
        spacing=3.5
    )

    card6.add_formula_box(
        "Analytical Latency Budget & Jamming Mitigation Invariant:",
        "<b>Adversarial EW Jamming Window: <i>T</i><sub>jam</sub> = 6.00 s &nbsp;|&nbsp; Modeled Pre-Armed Mitigation: <i>T</i><sub>mitigate</sub> = 188.1 ms</b><br/>"
        "• <b>CUSUM Change-Point Detection:</b> Sequential detection over 20 ms ticks (188.1 ms pre-armed vs 223.0 ms cold).<br/>"
        "• <b>Topological ISL Re-Route & PQC Handshake:</b> <i>t</i><sub>modeled</sub> = 188.0 ms transition budget (~1.2 ms Go exec).<br/>"
        "• <b>Recovery Invariant:</b> <i>T</i><sub>mitigate</sub> (188–223 ms) &lt;&lt; <i>T</i><sub>jam</sub> (6.00 s). Under the modeled constellation, alternative laser ISL paths restore tactical PDR to <b>96.8%</b>, mitigating prolonged packet loss across the 6.00 s EW window.",
        border_color=C_ROSE,
        bg_color=colors.HexColor("#fff1f2"),
        title_color=C_ROSE,
        spacing=3.5
    )

    mega_bench_data = [
        [Paragraph("<b>Fleet Dimension</b>", style_table_header), Paragraph("<b>Testbed Scale</b>", style_table_header), Paragraph("<b>Benchmark Metric</b>", style_table_header), Paragraph("<b>Emulated Verification</b>", style_table_header)],
        [Paragraph("LEO Satellites", style_table_cell_bold), Paragraph("2,160 Nodes (72 &times; 30)", style_table_cell), Paragraph("8,640 Laser ISLs", style_table_cell_center), Paragraph("240 jammed links hopped", style_table_cell)],
        [Paragraph("gNB Fleet", style_table_cell_bold), Paragraph("100,000 Base Stations", style_table_cell), Paragraph("<b>~0.64–0.67 ms O(1) sweep</b>", style_table_cell_center), Paragraph("6.4–6.7 ns/cell (0.04 MB RAM)", style_table_cell)],
    ]
    t_megabench = Table(mega_bench_data, colWidths=[140, 200, 160, 195])
    t_megabench.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_EMERALD),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    card6.add_table(t_megabench, spacing=6)

    card6.add_formula_box(
        "Optical Laser Intersatellite Mesh (ISL) Hopping Dynamics:",
        "• <b>Autonomous Inter-Plane Bypass:</b> When EW jamming knocks out the feeder uplink to Satellite <i>S</i><sub>i, j</sub>, on-payload RAKSHA switches ingress streams across 10 Gbps laser ISLs to plane <i>j</i>+1 within 188 ms.<br/>"
        "• <b>Feeder Multiplexing:</b> Unjammed constellation feeders absorb rerouted traffic with zero buffer drop, preserving continuous command-and-control telemetry.",
        border_color=C_EMERALD,
        bg_color=colors.HexColor("#f0fdf4"),
        spacing=6
    )

    card6.add_stat_triplet([
        ("0.128 ms", "Pure NumPy GNN Latency", C_EMERALD),
        ("0.67 ms", "100k-gNB O(1) Go Sweep", C_PRIMARY_BLUE),
        ("188.1 ms", "Pre-Armed Failover Mean", C_ROSE),
    ], height=86)
    card6.check_overflow()

    # =========================================================================
    # COLUMN 3: Empirical Validation, Multi-Baseline & Sovereign Roadmap
    # =========================================================================
    curr_y = CONTENT_TOP

    # --- CARD 3.1: Multi-Baseline Dynamic PDR Evaluation ---
    card7_h = 840
    curr_y -= card7_h
    card7 = CardFlow(c, col3_x, curr_y, COL_WIDTH, card7_h, "7. Multi-Baseline Resilience: AICOP vs BFD vs Static", C_PRIMARY_BLUE)

    card7.add_paragraph("<b>Evaluating Beyond Strawman Baselines:</b> Standard cellular backhauls deploy <b>reactive Bidirectional Forwarding Detection (BFD) hold-timers (RFC 5880 / 3GPP TS 38.300)</b>. We evaluate RAKSHA-NET against both unmanaged static routing and industry-standard reactive BFD under 70% RF jamming:")

    baseline_table_data = [
        [Paragraph("<b>Operational Phase</b>", style_table_header), Paragraph("<b>RAKSHA-NET<br/>(Proactive AI)</b>", style_table_header), Paragraph("<b>Reactive BFD<br/>(3GPP Standard)</b>", style_table_header), Paragraph("<b>Static Route<br/>(Unmanaged)</b>", style_table_header), Paragraph("<b>AI Net Gain<br/>vs BFD / Static</b>", style_table_header)],
        [Paragraph("<b>Phase 1: Normal Pre-Attack</b>", style_table_cell_bold), Paragraph("0.972 (2.8% loss)", style_table_cell_center), Paragraph("0.972 (2.8% loss)", style_table_cell_center), Paragraph("0.972 (2.8% loss)", style_table_cell_center), Paragraph("0.0 pp", style_table_cell_center)],
        [Paragraph("<b>Phase 2: Transient Outage</b>", style_table_cell_bold), Paragraph("<b>0.785</b> (21.5% loss)", style_table_cell_center), Paragraph("0.340 (66.0% loss)", style_table_cell_center), Paragraph("0.311 (68.9% loss)", style_table_cell_center), Paragraph("<b>+44.5 / +47.4 pp</b>", style_table_cell_center)],
        [Paragraph("<b>Phase 3: Sustained Jamming</b>", style_table_cell_bold), Paragraph("<b>0.970</b> (3.0% loss)", style_table_cell_center), Paragraph("0.762 (23.8% loss)", style_table_cell_center), Paragraph("0.325 (67.5% loss)", style_table_cell_center), Paragraph("<b>+20.7 / +64.4 pp</b>", style_table_cell_center)],
        [Paragraph("<b>Phase 4: Post-Attack Recovery</b>", style_table_cell_bold), Paragraph("0.970 (nominal)", style_table_cell_center), Paragraph("0.965 (reconnected)", style_table_cell_center), Paragraph("0.872 (slow drain)", style_table_cell_center), Paragraph("+0.5 / +9.8 pp", style_table_cell_center)],
        [Paragraph("<b>Route Failover Mechanism</b>", style_table_cell_bold), Paragraph("<b>185 ms / 188.1 ms</b> (CUSUM)", style_table_cell_center), Paragraph("1,500–2,800 ms (BFD Timeout)", style_table_cell_center), Paragraph("No failover (inf)", style_table_cell_center), Paragraph("<b>Proactive vs Passive</b>", style_table_cell_center)],
        [Paragraph("<b>Route Flapping (Jitter)</b>", style_table_cell_bold), Paragraph("<b>0.92 ± 1.02 flaps</b>", style_table_cell_center), Paragraph("Frequent flaps under jitter", style_table_cell_center), Paragraph("0 (stays broken)", style_table_cell_center), Paragraph("<b>19.3× Reduction</b>", style_table_cell_center)],
    ]
    t_base = Table(baseline_table_data, colWidths=[165, 135, 135, 125, 130])
    t_base.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_PRIMARY_BLUE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    card7.add_table(t_base, spacing=11)

    exp_img_path = RESULTS_DIR / "benchmark_heuristic_metrics.png"
    if exp_img_path.exists():
        img_h = 184
        img_w = (12 / 5) * img_h  # 441.6 pt (clean 12:5 aspect ratio)
        card7.add_image(exp_img_path, img_w, img_h, spacing=8)

    card7.add_formula_box(
        "100-Seed Monte Carlo Statistical Rigor (batch_100_seeds_experiment.csv):",
        "• <b>Mechanism Comparison:</b> RAKSHA-NET achieves <b>+20.7 pp higher PDR over reactive BFD</b> because predictive CUSUM sequential change-point scoring pre-arms failover in 188.1 ms (185 ms mean in 20-trial comparison), whereas BFD must wait for hold-timer loss counters (1,500–2,800 ms) to expire.<br/>"
        "• <b>Statistical Rigor:</b> PDR restored from 29.6% to 96.8% (+67.16 pp, 95% CI [66.19, 68.14] pp, paired <i>t</i> = 136.1, <i>p</i> &lt; 0.0001).",
        border_color=C_PRIMARY_BLUE,
        bg_color=colors.HexColor("#eff6ff")
    )
    card7.check_overflow()

    # --- CARD 3.2: Detection Ablation & SLA Protection ---
    curr_y -= CARD_GAP
    card8_h = 876
    curr_y -= card8_h
    card8 = CardFlow(c, col3_x, curr_y, COL_WIDTH, card8_h, "8. Detection Ablation & SLA Risk Mitigation", C_CYAN_ACCENT)

    card8.add_paragraph("<b>10-Seed Non-Oracle Detection Ablation (7,200 Cell-Epochs):</b>")

    ablation_data = [
        [Paragraph("<b>Detection Architecture</b>", style_table_header), Paragraph("<b>Precision</b>", style_table_header), Paragraph("<b>Recall</b>", style_table_header), Paragraph("<b>F1-Score</b>", style_table_header), Paragraph("<b>FAR</b>", style_table_header), Paragraph("<b>Collusion F1</b>", style_table_header)],
        [Paragraph("Spatial Median Only", style_table_cell_bold), Paragraph("6.7%", style_table_cell_center), Paragraph("71.2%", style_table_cell_center), Paragraph("12.2%", style_table_cell_center), Paragraph("28.5%", style_table_cell_center), Paragraph("5.4%", style_table_cell_center)],
        [Paragraph("2-Layer MLP (Isolated)", style_table_cell_bold), Paragraph("82.8%", style_table_cell_center), Paragraph("56.1%", style_table_cell_center), Paragraph("65.3%", style_table_cell_center), Paragraph("0.5%", style_table_cell_center), Paragraph("64.3%", style_table_cell_center)],
        [Paragraph("GraphSAGE-Only (Learned)", style_table_cell_bold), Paragraph("94.1%", style_table_cell_center), Paragraph("54.0%", style_table_cell_center), Paragraph("68.3%", style_table_cell_center), Paragraph("0.1%", style_table_cell_center), Paragraph("70.3%", style_table_cell_center)],
        [Paragraph("Deviation Penalty Only", style_table_cell_bold), Paragraph("99.7%", style_table_cell_center), Paragraph("51.0%", style_table_cell_center), Paragraph("67.3%", style_table_cell_center), Paragraph("0.0%", style_table_cell_center), Paragraph("71.3%", style_table_cell_center)],
        [Paragraph("GraphSAGE + L1 Penalty", style_table_cell_bold), Paragraph("90.8%", style_table_cell_center), Paragraph("58.7%", style_table_cell_center), Paragraph("71.0%", style_table_cell_center), Paragraph("0.2%", style_table_cell_center), Paragraph("74.7%", style_table_cell_center)],
        [Paragraph("<b>Unified Bayesian (Ours)</b>", style_table_cell_bold), Paragraph("<b>96.3 ± 0.9%</b>", style_table_cell_center), Paragraph("<b>74.9 ± 4.0%</b>", style_table_cell_center), Paragraph("<b>84.2 ± 2.7%</b>", style_table_cell_center), Paragraph("<b>0.1%</b>", style_table_cell_center), Paragraph("<b>96.1%</b>", style_table_cell_center)],
    ]
    t_ablation = Table(ablation_data, colWidths=[175, 105, 105, 105, 95, 105])
    t_ablation.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_CYAN_ACCENT),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 2.3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.3),
    ]))
    card8.add_table(t_ablation, spacing=4)

    sla_tradeoff_data = [
        [Paragraph("<b>Power & Control Policy</b>", style_table_header), Paragraph("<b>SLA Failure Rate</b>", style_table_header), Paragraph("<b>Macro Power</b>", style_table_header), Paragraph("<b>Micro Power</b>", style_table_header), Paragraph("<b>Fleet Energy Saving</b>", style_table_header)],
        [Paragraph("Naive Unmanaged Sleep", style_table_cell_bold), Paragraph("55.27% (Collapse)", style_table_cell_center), Paragraph("280 W (Overload)", style_table_cell_center), Paragraph("68 W (Sleeping)", style_table_cell_center), Paragraph("0.0% (Unusable)", style_table_cell_center)],
        [Paragraph("Always-ON (Static)", style_table_cell_bold), Paragraph("10.54% (Nominal)", style_table_cell_center), Paragraph("220 W (Nominal)", style_table_cell_center), Paragraph("145 W (Active)", style_table_cell_center), Paragraph("-4.9% (Wasted)", style_table_cell_center)],
        [Paragraph("PACIFISTA (Re-impl.)", style_table_cell_bold), Paragraph("10.98% (P=2) / 24.0% (P=4)", style_table_cell_center), Paragraph("255 W", style_table_cell_center), Paragraph("98 W", style_table_cell_center), Paragraph("+3.3% Saved", style_table_cell_center)],
        [Paragraph("<b>Unified AICOP (Proposed)</b>", style_table_cell_bold), Paragraph("<b>10.54 ± 1.08% (9.9% P=4)</b>", style_table_cell_center), Paragraph("<b>220 W</b>", style_table_cell_center), Paragraph("<b>108 W (Gated)</b>", style_table_cell_center), Paragraph("<b>+25.3% Off-Peak Cap</b>", style_table_cell_center)],
    ]
    t_sla = Table(sla_tradeoff_data, colWidths=[175, 135, 125, 125, 130])
    t_sla.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_CYAN_ACCENT),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 2.8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.8),
    ]))
    card8.add_table(t_sla, spacing=4)

    card8.add_formula_box(
        "Causal Bayesian Gain (84.2% F1 / 96.1% Collusion F1 / 10.54% SLA):",
        "• <b>Attack-Frozen Innovation Filtering:</b> Updating Gaussian variance (&sigma;<sub>L</sub>,&sigma;<sub>S</sub>) &amp; EWMA only when <i>P</i><sub>atk</sub> &lt; 0.50 defeats collusion (+21.4 pp) and doubles stealth F1 (15.8% &rarr; 35.0%) at <b>0.1% FAR</b>.<br/>"
        "• <b>SLA Preservation:</b> Unflagged micro-drifts (&le;15%) sit inside nominal 1.5&sigma;&ndash;2.6&sigma; noise without false sleep, holding fleet SLA failures at <b>10.54 &plusmn; 1.08%</b> (P=2) and <b>9.9%</b> (P=4, 6).<br/>"
        "• <b>PACIFISTA Baseline:</b> Per-cell H=3 hysteresis holds at P=2 (10.98%) but degrades to <b>24.0% (P=4)</b> and <b>35.3% (P=6)</b> once P &gt; H, while AICOP stays period-invariant at 9.9%.",
        border_color=C_CYAN_ACCENT,
        bg_color=colors.HexColor("#eff6ff"),
        spacing=4
    )

    conflict_data = [
        [Paragraph("<b>xApp Coordination Dimension</b>", style_table_header), Paragraph("<b>Standard Near-RT RIC</b>", style_table_header), Paragraph("<b>AICOP Continuous Pareto Resolution</b>", style_table_header)],
        [Paragraph("Traffic Steering (TS) Objective", style_table_cell_bold), Paragraph("Maximizes UE throughput blindly", style_table_cell), Paragraph("Weighted by cell trust <i>T(v)</i>; zero handover to compromised nodes", style_table_cell)],
        [Paragraph("Energy Saving (ES) Objective", style_table_cell_bold), Paragraph("Powers down cells if reported PRB < 25%", style_table_cell), Paragraph("<b>Quadratic penalty <i>T(v)</i><sup>2</sup></b> instantly vetoes shutdown under FDI", style_table_cell)],
        [Paragraph("Coordination Latency", style_table_cell_bold), Paragraph("Overhead > 12.0 ms (misses deadline)", style_table_cell), Paragraph("<b>0.128 ms</b> GNN / <b>0.207 ms</b> loop (40&times; margin under 8.4 ms)", style_table_cell)],
    ]
    t_conflict = Table(conflict_data, colWidths=[200, 240, 255])
    t_conflict.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_CYAN_ACCENT),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
    ]))
    card8.add_table(t_conflict, spacing=6)

    card8.add_stat_triplet([
        ("90.8%", "AICOP Detection Precision", C_CYAN_ACCENT),
        ("0.2%", "Non-Oracle False Alarm Rate", C_EMERALD),
        ("25.3%", "Radio Fleet Energy Saved", C_PRIMARY_BLUE),
    ], height=86)
    card8.check_overflow()

    # --- CARD 3.3: Sovereign Hardware Roadmap & Reproducibility ---
    curr_y -= CARD_GAP
    card9_h = TOTAL_CARD_H - card7_h - card8_h  # 1008.39 pt
    curr_y -= card9_h
    card9 = CardFlow(c, col3_x, curr_y, COL_WIDTH, card9_h, "9. Constellation Testbed & Reproducibility Disclosure", C_DARK_BG)

    card9.add_paragraph("<b>Mega-Scale Constellation & Fleet Emulation Specifications:</b>")

    mega_fleet_data = [
        [Paragraph("<b>Subsystem Specification</b>", style_table_header), Paragraph("<b>Architectural Dimension</b>", style_table_header), Paragraph("<b>Empirical Performance / Verified SLA</b>", style_table_header)],
        [Paragraph("LEO Satellite Constellation", style_table_cell_bold), Paragraph("Synthetic Walker-Delta (72 planes &times; 30 sats, 550 km)", style_table_cell), Paragraph("Global tactical NTN coverage with 5% hysteresis barrier", style_table_cell)],
        [Paragraph("Optical Intersatellite Links", style_table_cell_bold), Paragraph("8,640 Laser Links (4 terminals/sat, 10 Gbps, 0.8 ms delay)", style_table_cell), Paragraph("Dynamic optical bypass: 240 simulated jammed feeder links rerouted", style_table_cell)],
        [Paragraph("Terrestrial Base Station Fleet", style_table_cell_bold), Paragraph("Synthetic 100,000 gNB Fleet across 3,125 clusters", style_table_cell), Paragraph("<b>~0.64–0.67 ms O(1) sweep</b> (6.4–6.7 ns/cell, 0.04 MB)", style_table_cell)],
        [Paragraph("Cryptographic Silicon Targets", style_table_cell_bold), Paragraph("ARM Cortex-M4 (STM32F4) & Shakti RISC-V C-Class", style_table_cell), Paragraph("Constant-time NTT polynomial arithmetic; side-channel hardened", style_table_cell)],
        [Paragraph("AI-Native 5G Core Stack", style_table_cell_bold), Paragraph("ClaudIA 5GC (Pure Go Rel-19) + Open5GS (Rel-17)", style_table_cell), Paragraph("MCP Tool Group R: 81 JSON-RPC diagnostic and control endpoints", style_table_cell)],
    ]
    t_mega = Table(mega_fleet_data, colWidths=[200, 260, 230])
    t_mega.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_PRIMARY_BLUE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    card9.add_table(t_mega, spacing=7)

    roadmap_data = [
        [Paragraph("<b>Development Phase</b>", style_table_header), Paragraph("<b>Target Hardware Platform</b>", style_table_header), Paragraph("<b>Key Technical Milestone</b>", style_table_header), Paragraph("<b>Deployment Window</b>", style_table_header)],
        [Paragraph("<b>Phase 1: COTS Gateways</b>", style_table_cell_bold), Paragraph("Raspberry Pi 5 / Jetson Orin", style_table_cell), Paragraph("Tactical Search-and-Rescue UAV Relays", style_table_cell), Paragraph("Months 1–3", style_table_cell_center)],
        [Paragraph("<b>Phase 2: Sovereign Silicon</b>", style_table_cell_bold), Paragraph("Indian Shakti & Vega RISC-V", style_table_cell), Paragraph("Bare-Metal Pure-NumPy & C ML-KEM Port", style_table_cell), Paragraph("Months 3–6", style_table_cell_center)],
        [Paragraph("<b>Phase 3: Physical SDRs</b>", style_table_cell_bold), Paragraph("HackRF One / USRP B210", style_table_cell), Paragraph("Live OTA Over-The-Air RF Jamming Testbed", style_table_cell), Paragraph("Months 6–12", style_table_cell_center)],
    ]
    t_road = Table(roadmap_data, colWidths=[165, 175, 230, 125])
    t_road.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_PRIMARY_BLUE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.8, colors.HexColor("#cbd5e1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    card9.add_table(t_road, spacing=7)

    card9.add_formula_box(
        "Silicon Compatibility, Threat Scope & Emulation Limitations:",
        "• <b>Constant-Time Silicon Targets:</b> ChaCha20-Poly1305 and ML-KEM-768 NTT polynomial arithmetic are implemented in ANSI C and standard Go, targeting 32-bit ARM Cortex-M4 and 64-bit <b>Indian Shakti C-Class & C-DAC Vega RISC-V</b> processors without hardware AES accelerators. Local autonomous key management executes on-payload without satellite ground-station round-trips.<br/>"
        "• <b>Synthetic Testbed Generation:</b> Constellation modeled as Walker-Delta (72 &times; 30, 550 km, 8,640 laser ISLs) with Keplerian kinematics; 100,000 gNB fleet generated per 3GPP TR 38.901 urban topology across 8 clusters. ClaudIA 5GC exposes 81 Model Context Protocol (MCP) JSON-RPC 2.0 diagnostic tools.<br/>"
        "• <b>Scientific Scope & Limitations:</b> All results represent trace-driven hardware-in-the-loop emulation and discrete-event simulation; physical over-the-air RF jamming on USRP B210 SDRs is scoped for Phase 3.",
        border_color=C_HEADER_ACCENT,
        bg_color=colors.HexColor("#0f172a"),
        title_color=C_HEADER_ACCENT,
        text_color=colors.white,
        spacing=6
    )

    # High-contrast repository verification box
    card9.add_formula_box(
        "CLAUDIA 5GC TESTBED VERIFICATION: 100% PASSING TEST RESULTS",
        "<font color='#ffffff'><b>AI-Native 3GPP Rel-19 Pure-Go 5G Core Integration Verified:</b></font><br/>"
        "<font color='#38bdf8'><b>All Unit, Cryptographic & NTN Failover Suites Passing 100% in ClaudIA 5GC</b></font><br/>"
        "<font color='#4ade80'><b>ok  shared/crypto/pqc (PASS) &nbsp;|&nbsp; ok  shared/ntn (PASS) &nbsp;|&nbsp; ok  mcp/cmd/mcp (PASS)</b></font><br/>"
        "• <b>PQC Crypto Suite (<code>shared/crypto/pqc</code>):</b> <code>TestMLKEM768RoundTrip</code> [PASS] · <code>TestRFC9370HybridKEXRoundTrip</code> [PASS] · <code>TestPacketShieldAEADAndAntiReplay</code> [PASS].<br/>"
        "• <b>NTN Resilience Suite (<code>shared/ntn</code>):</b> <code>TestMegaScaleConstellationAndFleet</code> (2,160 Sats + 100k gNBs in 666.1 us) [PASS] · <code>TestCUSUMSequentialDetection</code> [PASS] · <code>TestHysteresisBarrierPreventsFlapping</code> [PASS].<br/>"
        "• <b>Agentic Control (<code>mcp/cmd/mcp</code>):</b> MCP Server Group R (81 Tools) Verification [PASS] · <code>TestRiskGolden</code> [PASS].<br/>"
        "Author: G. Rahul Reddy · Dept. of Electronics & Communication Engineering, PDPM IIITDM Jabalpur · Contact: 24bec038@iiitdmj.ac.in",
        border_color=colors.HexColor("#4ade80"),
        bg_color=colors.HexColor("#0f172a"),
        title_color=colors.HexColor("#4ade80"),
        text_color=colors.white,
        spacing=6
    )
    card9.check_overflow()

    # -------------------------------------------------------------------------
    # Save Canvas and Finalize Document
    # -------------------------------------------------------------------------
    c.showPage()
    c.save()
    print(f"\n[SUCCESS] Single-Page A0 Poster successfully generated -> {OUTPUT_PDF}")
    print(f"          Dimensions: {PAGE_WIDTH:.2f} pt x {PAGE_HEIGHT:.2f} pt ({PAGE_WIDTH/72*25.4:.1f} mm x {PAGE_HEIGHT/72*25.4:.1f} mm)")


if __name__ == "__main__":
    build_poster()
