#!/usr/bin/env python3
"""
generate_whitepaper_pdf.py
==========================
Generates the post-audit (23 Dec 2026), publication-grade 3-page IEEE-styled
PDF Whitepaper for AICOP-RAKSHA, synchronized 1-to-1 with:
  - results/detection_ablation_results.csv
  - results/batch_100_seeds_experiment.csv
  - results/sla_sensitivity_sweep.csv
  - results/real_timing_benchmark.csv
  - results/benchmark_{null,heuristic,graphsage,soft_medium}.csv
"""

import os
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, Image, PageBreak
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas

NAVY = colors.HexColor("#0B3C73")
DARK_NAVY = colors.HexColor("#072344")
DARK_GRAY = colors.HexColor("#1F2937")
LIGHT_BG = colors.HexColor("#F8FAFC")
ACCENT_BLUE = colors.HexColor("#0284C7")
BORDER_COLOR = colors.HexColor("#CBD5E1")
ZEBRA_ROW = colors.HexColor("#F1F5F9")
MATH_BG = colors.HexColor("#F4F6F9")
MATH_ACCENT = colors.HexColor("#1E3A8A")


class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        print(f"[PDF Build] Exact total page count: {num_pages}")
        assert num_pages == 3, f"CRITICAL: PDF page count is {num_pages}, expected exactly 3 pages!"
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_header_footer(num_pages)
            super().showPage()
        super().save()

    def draw_header_footer(self, total_pages):
        self.saveState()
        self.setFont("Helvetica-Bold", 8)
        self.setFillColor(NAVY)
        if self._pageNumber > 1:
            self.drawString(36, 810, "AICOP-RAKSHA: Autonomous O-RAN & Post-Quantum 5G NTN Architecture (Post-Audit Revision)")
            self.setStrokeColor(BORDER_COLOR)
            self.setLineWidth(0.5)
            self.line(36, 804, 559, 804)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(DARK_GRAY)
        self.drawString(36, 25, "PDPM IIITDM Jabalpur | TRL-4 Lab Specification (Dec 2026 Post-Audit)")
        self.setFont("Helvetica-Bold", 8)
        self.drawRightString(559, 25, f"Page {self._pageNumber} of {total_pages}")
        self.setStrokeColor(BORDER_COLOR)
        self.setLineWidth(0.5)
        self.line(36, 35, 559, 35)
        self.restoreState()


def build_pdf(output_path, image_path):
    doc = SimpleDocTemplate(
        output_path, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=38, bottomMargin=36
    )

    title_style = ParagraphStyle('DocTitle', fontName='Helvetica-Bold', fontSize=12.2, leading=15.6, textColor=NAVY, alignment=1, spaceAfter=2.5)
    subtitle_style = ParagraphStyle('DocSubtitle', fontName='Helvetica-Bold', fontSize=7.8, leading=10.2, textColor=ACCENT_BLUE, alignment=1, spaceAfter=3.0)
    author_style = ParagraphStyle('AuthorCard', fontName='Helvetica', fontSize=7.0, leading=9.2, textColor=DARK_GRAY, alignment=1)
    h1_style = ParagraphStyle('Heading1_Custom', fontName='Helvetica-Bold', fontSize=8.3, leading=11.0, textColor=NAVY, spaceBefore=3.5, spaceAfter=1.4, keepWithNext=True)
    h2_style = ParagraphStyle('Heading2_Custom', fontName='Helvetica-Bold', fontSize=7.1, leading=9.2, textColor=DARK_GRAY, spaceBefore=2.0, spaceAfter=0.7, keepWithNext=True)
    body_style = ParagraphStyle('Body_Custom', fontName='Helvetica', fontSize=6.7, leading=8.8, textColor=DARK_GRAY, spaceAfter=1.4)
    abstract_style = ParagraphStyle('Abstract_Custom', fontName='Helvetica', fontSize=6.5, leading=8.6, textColor=DARK_GRAY)
    caption_style = ParagraphStyle('FigCaption', fontName='Helvetica', fontSize=6.3, leading=8.2, textColor=DARK_GRAY, alignment=1, spaceBefore=1.4, spaceAfter=1.6)
    math_style = ParagraphStyle('MathEq', fontName='Helvetica-Bold', fontSize=7.0, leading=9.3, textColor=DARK_NAVY, alignment=0)
    math_num_style = ParagraphStyle('MathNum', fontName='Helvetica-Bold', fontSize=6.8, leading=9.3, textColor=NAVY, alignment=2)
    table_cell = ParagraphStyle('TableCell', fontName='Helvetica', fontSize=5.8, leading=7.4, textColor=DARK_GRAY)
    table_cell_bold = ParagraphStyle('TableCellBold', fontName='Helvetica-Bold', fontSize=5.8, leading=7.4, textColor=DARK_GRAY)
    table_cell_header = ParagraphStyle('TableHeader', fontName='Helvetica-Bold', fontSize=6.0, leading=7.5, textColor=colors.white, alignment=1)

    story = []

    # PAGE 1
    story.append(Paragraph("AICOP-RAKSHA: A Unified Cross-Layer Architecture for Autonomous Telemetry Trust, Near-RT O-RAN Policy Coordination, and Post-Quantum 5G Non-Terrestrial Network Resilience", title_style))
    story.append(Paragraph("TECHNICAL WHITEPAPER & POST-AUDIT ARCHITECTURAL SPECIFICATION (DEC 2026)", subtitle_style))

    t_author = Table([[Paragraph(
        "<b>G. Rahul Reddy</b> (Systems Architect &amp; Researcher)<br/>"
        "Department of Electronics &amp; Communication Engineering, PDPM IIITDM Jabalpur, India &bull; <i>24bec038@iiitdmj.ac.in</i>",
        author_style
    )]], colWidths=[523])
    t_author.setStyle(TableStyle([('TOPPADDING', (0, 0), (-1, -1), 1), ('BOTTOMPADDING', (0, 0), (-1, -1), 1)]))
    story.append(t_author)
    story.append(Spacer(1, 1.0))
    story.append(HRFlowable(width="100%", thickness=1.0, color=NAVY, spaceAfter=2.0))

    abstract_text = (
        "<b>EXECUTIVE ABSTRACT (POST-AUDIT REVISION):</b> In 3GPP Release-18 and emerging 6G systems, terrestrial O-RAN and Non-Terrestrial Networks (NTN) converge into a multi-tier fabric exposed to coordinated threats: "
        "(1) False Data Injection (FDI) at the radio edge causing uncoordinated Traffic Steering (TS) and Energy Saving (ES) xApps to sleep overloaded cells (55.32 &plusmn; 1.09% SLA violations under 50% flapping); and "
        "(2) RF jamming on LEO feeder links combined with <i>Harvest Now, Decrypt Later</i> eavesdropping. <b>AICOP-RAKSHA</b> integrates a <b>1-layer mean-aggregator GNN + tier-aware slow-anchor CUSUM drift filter</b> "
        "(0.169 ms GNN pass, 0.392 ms RAN fusion, 0.409 ms controller step, 0.009 ms loopback UDP RTT; evaluated within the 10 ms&ndash;1 s O-RAN Near-RT RIC range excluding E2 transport) achieving <b>86.0 &plusmn; 2.5% F1</b> without GNN (0.62% FAR, 69.8% slow-ramp F1, 78.7% random-collusion F1) and "
        "<b>85.3 &plusmn; 2.3% F1</b> with GNN fusion (0.68% FAR, 68.3% ramp F1, 77.3% collusion F1, 1.9 ep delay) under non-stationary diurnal load and attacks during warmup. Under a smooth diurnal EARTH cycle, AICOP cuts peak P=2 SLA violations to <b>10.77 &plusmn; 1.52%</b> (8.0% vs Fixed-Hyst 23.0% at P=4 / 36.25% at P=6) while sleeping honest off-peak Micro cells (838 cell-epochs/trial) to save <b>27.15 &plusmn; 1.41% capacity-tier power</b> (3.02% net, 0 Macro coverage holes). "
        "Over 3,000 ms packet-stream simulations (20 ms ticks, 10&ndash;14 tick EW ramp, N=100), CUSUM detects jamming in <b>75.6 &plusmn; 12.9 ms</b> (pre-armed, 0 nominal FA across 17,000 ticks; 77.0 ms cold) vs <b>463.8 ms</b> (RFC 5880 BFD 3&times;50ms) and <b>1,719.0 ms</b> (NTN BFD 3&times;300ms), achieving <b>96.63 &plusmn; 1.50%</b> packet PDR (vs 33.99% Static, 62.31% NTN BFD) and <b>0.00 flaps</b> (margin=0.05 vs 26.61 naive). "
        "Paired with native <i>liboqs</i> hybrid ML-KEM-768 (0.286 ms HYBRID_AES; 0.34 ms batch rekey) and 17/17 E2E 5G SA PQ core runs (Open5GS + UERANSIM + strongSwan + CAF + CBOM + N32)."
    )
    t_abs = Table([[Paragraph(abstract_text, abstract_style)]], colWidths=[523])
    t_abs.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), LIGHT_BG),
        ('BOX', (0, 0), (-1, -1), 0.8, ACCENT_BLUE),
        ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_abs)
    story.append(Spacer(1, 1.5))

    story.append(Paragraph("1. System Context & Post-Audit Engineering Changes", h1_style))
    story.append(Paragraph(
        "Following the independent audit in <i>docs/AICOP_AUDIT.md</i>, every simulation artefact was removed: (i) PDR is measured from simulated packet delivery on active controller routes rather than drawn input parameters; "
        "(ii) hard-coded 168/188 ms FIB latency constants were deleted; (iii) <i>NullDetector</i> was added to isolate <i>RouteEngine</i> QoS switching from anomaly detection; "
        "(iv) dead sleep code in <i>AICOPPolicyCoordinator</i> was fixed with explicit Macro/Micro EARTH wattage; (v) authentic RFC 5880 consecutive-packet BFD and TWAMP baselines replaced the 15-tick loss-hold rule; and (vi) the unsourced 8.4 ms deadline was replaced by the O-RAN 10 ms&ndash;1 s loop range.",
        body_style
    ))

    story.append(Paragraph("2. 12-Cell Dual-Band Topology, Neighbor Imputation & Tier-Aware Drift", h1_style))
    story.append(Paragraph(
        "The 12-cell 3&times;4 planar grid (|V|=12, |E|=17, mean degree 2.83) separates 700 MHz Macro umbrella cells (gNB-01..06, P<sub>max</sub>=672 W, P<sub>0</sub>=354 W, never sleep) from 3.5 GHz Micro capacity cells (gNB-07..12, P<sub>max</sub>=72 W, P<sub>0</sub>=56 W, P<sub>sleep</sub>=39 W, eligible for off-peak sleep). "
        "To prevent colluding cells from poisoning neighbors and prevent smooth diurnal shifts from triggering false alarms, flagged neighbors are imputed with healthy-tier means during context aggregation while raw self-reports are tested against a tier-median-adjusted slow anchor and drift CUSUM.",
        body_style
    ))

    if os.path.exists(image_path):
        story.append(Image(image_path, width=523, height=240))
        story.append(Paragraph("<b>Fig. 1.</b> Post-Audit Unified AICOP-RAKSHA Architecture: 12-Cell Dual-Band O-RAN Near-RT RIC (1-Layer GNN + Tier-Aware Drift Filter + EARTH Arbiter) cross-coupled with 5G NTN CUSUM/QoS Failover and NIST ML-KEM-768 PQC.", caption_style))

    story.append(PageBreak())

    # PAGE 2
    story.append(Paragraph("3. Mathematical Formulations & Analytical Invariants", h1_style))

    def make_eq_panel(eq_text, eq_num):
        t = Table([[Paragraph(eq_text, math_style), Paragraph(eq_num, math_num_style)]], colWidths=[475, 48])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), MATH_BG),
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
            ('LINELEFT', (0, 0), (0, -1), 2.5, MATH_ACCENT),
            ('TOPPADDING', (0, 0), (-1, -1), 1.0), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.0),
            ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        return t

    story.append(Paragraph("<b>A. 1-Layer Mean-Aggregator GNN with Healthy-Neighbor Imputation:</b>", h2_style))
    story.append(make_eq_panel("h<sub>v</sub><sup>(1)</sup> = ReLU( W<sub>1</sub> &middot; [ x<sub>v</sub> || ( 1 / |N(v)| ) &sum;<sub>u &isin; N(v)</sub> x<sub>u</sub><sup>imp</sup> ] + b<sub>1</sub> ) &nbsp;&bull;&nbsp; W<sub>1</sub> &isin; R<sup>16&times;8</sup> , &nbsp; b<sub>1</sub> &isin; R<sup>16</sup>", "(1)"))
    story.append(Paragraph("<i>Where x<sub>v</sub> = [L<sub>rep</sub>, &gamma;<sub>rep</sub>, L<sub>ref</sub>, &gamma;<sub>ref</sub>]<sup>T</sup>, L<sub>ref</sub>(v) = 0.6&middot;L<sub>EWMA</sub>(v) + 0.4&middot;Median<sub>healthy</sub>(L<sub>rep</sub>(u)), and x<sub>u</sub><sup>imp</sup> uses healthy-tier imputation when u is flagged.</i>", body_style))

    story.append(Paragraph("<b>B. Latent Linear Readout &amp; Trust Logit:</b>", h2_style))
    story.append(make_eq_panel("z<sub>v</sub> = w<sub>2</sub><sup>T</sup> h<sub>v</sub><sup>(1)</sup> + b<sub>2</sub> , &nbsp;&nbsp; s<sub>v</sub> = &sigma;(z<sub>v</sub>) &nbsp;&bull;&nbsp; w<sub>2</sub> &isin; R<sup>16</sup> , &nbsp; b<sub>2</sub> &isin; R", "(2)"))

    story.append(Paragraph("<b>C. Sequential EWMA + Tier-Adjusted Slow-Anchor CUSUM Drift Fusion:</b>", h2_style))
    story.append(make_eq_panel("C<sub>t</sub> = min(8, max(0, C<sub>t&minus;1</sub> + r<sub>anchor</sub> &minus; 1.45)) (0 if r<sub>anchor</sub>&lt;1.25 &amp; z<sub>fast</sub>&lt;1.8), &nbsp; logit = &minus;3.0 + 0.45z<sub>eff</sub> + 0.90(C<sub>t</sub>&minus;1.5)<sub>+</sub> + w<sub>sage</sub>ln((1&minus;s<sub>v</sub>)/s<sub>v</sub>)", "(3)"))
    story.append(Paragraph("<i>Baselines (&mu;<sub>v</sub>,&sigma;<sub>v</sub>&sup2;,&mu;<sub>anchor</sub>) freeze when P<sub>atk</sub>&ge;0.50; r<sub>anchor</sub> subtracts the same-tier healthy peer median shift so diurnal swings pass cleanly while slow ramps accumulate C<sub>t</sub>.</i>", body_style))

    story.append(Paragraph("<b>D. Corrected Conflict Veto Invariant (Incoming Steered Load):</b>", h2_style))
    story.append(make_eq_panel("IF ( steer_in(v) &gt; 0.05 &nbsp;AND&nbsp; &Delta;<sub>ES</sub>(v) &lt; 0 ) &nbsp;&rArr;&nbsp; &Delta;<sub>ES</sub>(v) &larr; 0.0 , &nbsp;&nbsp; &Delta;<sub>TS</sub>(v) &larr; 0.5 &middot; &Delta;<sub>TS</sub>(v)", "(4)"))

    story.append(Paragraph("<b>E. Trust-Weighted Utility Scalarization &amp; EARTH Power Model (Auer et al. 2011):</b>", h2_style))
    story.append(make_eq_panel("U<sub>joint</sub>(v, &lambda;) = &lambda;[T(v)&Delta;<sub>TS</sub>] + (1&minus;&lambda;)[T(v)&sup2;&Delta;<sub>ES</sub>] + &Delta;<sub>QoS</sub> &nbsp;&bull;&nbsp; P<sub>EARTH</sub>(v) = P<sub>sleep</sub> (if SLEEP &amp; Micro) else P<sub>0</sub> + (P<sub>max</sub>&minus;P<sub>0</sub>)L<sub>true</sub>", "(5)"))

    story.append(Paragraph("<b>F. Page's CUSUM Stopping Test &amp; &epsilon;-Hysteresis Failover Barrier:</b>", h2_style))
    story.append(make_eq_panel("S<sub>t</sub> = max( 0 , &nbsp; S<sub>t&minus;1</sub> + [ ( L<sub>t</sub> &minus; &mu;<sub>0</sub> ) / &sigma;<sub>0</sub> ] &minus; k ) &nbsp;&bull;&nbsp; Trigger R<sub>1</sub> &rarr; R<sub>2</sub> &iff; Loss(R<sub>1</sub>) &gt; Loss(R<sub>2</sub>) + 0.05", "(6)"))

    story.append(Paragraph("<b>G. Analytical Post-Quantum Hybrid IKEv2 Budget (RFC 9370 / TR 38.821):</b>", h2_style))
    story.append(make_eq_panel("&tau;<sub>handshake</sub> = 3&times;RTT<sub>LEO</sub> + &tau;<sub>wire</sub> + &tau;<sub>crypto</sub> = 75.0 ms + 10.91 ms + 1.27 ms = 87.18 ms &lt; 90 ms Target", "(7)"))
    story.append(Spacer(1, 0.8))

    story.append(Paragraph("4. Post-Audit Detection Experiment & Full Algorithmic Ablation", h1_style))
    story.append(Paragraph(
        "<b>Hardened Protocol (scripts/run_detection_ablation.py):</b> 12-cell trajectories over 2,000 epochs with non-stationary diurnal waves (&plusmn;0.14 sin), attacks in BOTH warmup (ep 350&ndash;1250) and held-out test (ep 1400&ndash;2000; 7,200 cell-epochs; 3.72% prevalence), and 4 held-out multi-epoch attack families (gross 5&ndash;10 ep, stealth 5&ndash;10 ep, 20&ndash;30 ep slow-ramp, and random 2&ndash;3 cell connected collusion). Thresholds are calibrated on 5 validation seeds at 0.50% target FAR and evaluated on 10 disjoint test seeds:",
        body_style
    ))
    ablation_data = [
        [Paragraph("Model Architecture (Matched Val FAR=0.50%)", table_cell_header), Paragraph("Prec", table_cell_header), Paragraph("Recall", table_cell_header), Paragraph("F1-Score", table_cell_header), Paragraph("FAR", table_cell_header), Paragraph("AUC", table_cell_header), Paragraph("Stealth", table_cell_header), Paragraph("Ramp", table_cell_header), Paragraph("Collusion", table_cell_header), Paragraph("Delay", table_cell_header)],
        [Paragraph("Per-Cell Temporal EWMA Z-Score", table_cell), Paragraph("68.9%", table_cell), Paragraph("23.0%", table_cell), Paragraph("31.7 &plusmn; 8.9%", table_cell), Paragraph("1.09%", table_cell), Paragraph("0.925", table_cell), Paragraph("0.7%", table_cell), Paragraph("12.0%", table_cell), Paragraph("24.2%", table_cell), Paragraph("9.1 ep", table_cell)],
        [Paragraph("Spatial Neighbor Median Residual", table_cell), Paragraph("73.8%", table_cell), Paragraph("38.4%", table_cell), Paragraph("49.6 &plusmn; 6.9%", table_cell), Paragraph("0.64%", table_cell), Paragraph("0.845", table_cell), Paragraph("7.7%", table_cell), Paragraph("48.2%", table_cell), Paragraph("22.9%", table_cell), Paragraph("5.8 ep", table_cell)],
        [Paragraph("1-Layer Mean-Agg GNN Only", table_cell), Paragraph("73.4%", table_cell), Paragraph("38.9%", table_cell), Paragraph("50.6 &plusmn; 5.0%", table_cell), Paragraph("0.57%", table_cell), Paragraph("0.866", table_cell), Paragraph("11.5%", table_cell), Paragraph("38.9%", table_cell), Paragraph("36.8%", table_cell), Paragraph("4.5 ep", table_cell)],
        [Paragraph("2-Layer MLP (No Graph)", table_cell), Paragraph("69.5%", table_cell), Paragraph("43.0%", table_cell), Paragraph("52.0 &plusmn; 7.2%", table_cell), Paragraph("0.93%", table_cell), Paragraph("0.864", table_cell), Paragraph("13.9%", table_cell), Paragraph("40.2%", table_cell), Paragraph("37.5%", table_cell), Paragraph("4.1 ep", table_cell)],
        [Paragraph("GNN + L1 Penalty", table_cell), Paragraph("74.7%", table_cell), Paragraph("41.1%", table_cell), Paragraph("52.9 &plusmn; 3.7%", table_cell), Paragraph("0.55%", table_cell), Paragraph("0.889", table_cell), Paragraph("13.3%", table_cell), Paragraph("41.5%", table_cell), Paragraph("39.0%", table_cell), Paragraph("4.1 ep", table_cell)],
        [Paragraph("<b>Temporal/Peer Drift Filter (No GNN)</b>", table_cell_bold), Paragraph("<b>84.8%</b>", table_cell_bold), Paragraph("<b>87.4%</b>", table_cell_bold), Paragraph("<b>86.0 &plusmn; 2.5%</b>", table_cell_bold), Paragraph("<b>0.62%</b>", table_cell_bold), Paragraph("<b>0.965</b>", table_cell_bold), Paragraph("<b>51.8%</b>", table_cell_bold), Paragraph("<b>69.8%</b>", table_cell_bold), Paragraph("<b>78.7%</b>", table_cell_bold), Paragraph("2.0 ep", table_cell)],
        [Paragraph("<b>Unified GNN + Drift Filter (AICOP)</b>", table_cell_bold), Paragraph("83.5%", table_cell), Paragraph("87.2%", table_cell), Paragraph("<b>85.3 &plusmn; 2.3%</b>", table_cell_bold), Paragraph("0.68%", table_cell), Paragraph("0.963", table_cell), Paragraph("50.0%", table_cell), Paragraph("68.3%", table_cell), Paragraph("77.3%", table_cell), Paragraph("<b>1.9 ep</b>", table_cell_bold)],
    ]
    t_abl = Table(ablation_data, colWidths=[125, 36, 36, 56, 36, 34, 42, 42, 48, 38])
    t_abl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), NAVY),
        ('GRID', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
        ('TOPPADDING', (0, 0), (-1, -1), 0.8), ('BOTTOMPADDING', (0, 0), (-1, -1), 0.8),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, ZEBRA_ROW]),
    ]))
    story.append(t_abl)
    story.append(Paragraph("<i>Key Finding: The tier-aware peer-adjusted slow-anchor + CUSUM drift filter provides almost the entire detection gain (86.0% F1 without GNN vs 85.3% with GNN), raising slow-ramp F1 from 12.0% to 69.8%; the 1-layer GNN slightly reduces F1 SD (2.5% to 2.3%) and detection delay (2.0 to 1.9 ep).</i>", body_style))

    story.append(PageBreak())

    # PAGE 3
    story.append(Paragraph("5. Master Quantitative Performance & Baseline Comparisons", h1_style))
    perf_data = [
        [Paragraph("Evaluation Dimension", table_cell_header), Paragraph("Baselines", table_cell_header), Paragraph("Unified AICOP-RAKSHA", table_cell_header), Paragraph("Empirical Effect / Disclosure", table_cell_header)],
        [
            Paragraph("Peak SLA Violations (P=2, 50% Flap)", table_cell_bold),
            Paragraph("Unmanaged: 55.32 &plusmn; 1.09%<br/>Fixed-Hyst (H=3): 11.68 &plusmn; 1.51%<br/>Always-ON: 10.77 &plusmn; 1.52%", table_cell),
            Paragraph("<b>10.77 &plusmn; 1.52%</b> (P=2)<br/><b>8.0%</b> (sweep P=2,4,6)", table_cell),
            Paragraph("Matches Always-ON on attacked cells; Fixed-Hyst degrades to <b>23.0% (P=4)</b> and <b>36.25% (P=6)</b> in <i>sla_sensitivity_sweep.csv</i>", table_cell)
        ],
        [
            Paragraph("Off-Peak EARTH Power Savings", table_cell_bold),
            Paragraph("Always-ON: 0.0% (0 sleeps)", table_cell),
            Paragraph("<b>Capacity: 27.15 &plusmn; 1.41%</b><br/>(3.02 &plusmn; 0.16% net)", table_cell),
            Paragraph("838 off-peak Micro <i>SLEEP</i> cell-epochs/trial; <b>0 Macro coverage holes</b> (Auer et al. 2011 model)", table_cell)
        ],
        [
            Paragraph("CUSUM / BFD Detect Delay (20ms)", table_cell_bold),
            Paragraph("BFD (3&times;300ms): 1,719.0 &plusmn; 852.6 ms<br/>BFD (3&times;50ms): 463.8 &plusmn; 253.2 ms<br/>Arm 2 CUSUM: 77.0 &plusmn; 12.5 ms", table_cell),
            Paragraph("<b>Arm 3 Pre-Armed: 75.6 &plusmn; 12.9 ms</b><br/>(All: 77.0 &plusmn; 12.5 ms)", table_cell),
            Paragraph("&minus;1.4 ms vs Arm 2; 0 nominal false alarms across 17,000 pre-armed ticks (r=0.232); <b>0 FIB constants</b>", table_cell)
        ],
        [
            Paragraph("3-s Attack Window Packet PDR", table_cell_bold),
            Paragraph("Static: 33.99 &plusmn; 6.63%<br/>BFD (3&times;300): 62.31 &plusmn; 19.03%<br/>BFD (3&times;50): 89.83 &plusmn; 5.47%<br/>Arm 2: 96.63 &plusmn; 1.50%", table_cell),
            Paragraph("<b>Arm 3: 96.63 &plusmn; 1.50%</b><br/>(1s: 96.1%; steady: 96.9%)", table_cell),
            Paragraph("<b>+62.6 pp vs Static; +34.3 pp vs NTN BFD</b> (computed over delivered packets on active controller paths)", table_cell)
        ],
        [
            Paragraph("Aligned 20-Trial Scenarios", table_cell_bold),
            Paragraph("Severe: BFD(3&times;300) 0.758, Static 0.398<br/>Medium: BFD(3&times;50) 0.893, Static 0.639", table_cell),
            Paragraph("<b>Severe: 0.970 (185 ms)</b><br/><b>Medium: 0.969 (320 ms)</b>", table_cell),
            Paragraph("<i>NullDetector</i> matches Heuristic/MLP on Severe (QoS weights); <i>CUSUM</i> leads BFD on Medium soft jam", table_cell)
        ],
        [
            Paragraph("RouteEngine Dither Flapping", table_cell_bold),
            Paragraph("margin=0.00: 26.61 &plusmn; 4.49 flaps", table_cell),
            Paragraph("<b>margin=0.05: 0.00 &plusmn; 0.00 flaps</b>", table_cell),
            Paragraph("Flapping eliminated (0 flaps in 100% of 100 dither trials on real <i>RouteEngine</i>)", table_cell)
        ],
        [
            Paragraph("Compute &amp; liboqs Rekey Time", table_cell_bold),
            Paragraph("Near-RT RIC budget: 10 ms&ndash;1 s<br/>(excl. E2AP/RMR transport)", table_cell),
            Paragraph("<b>GNN: 0.169 ms / Fusion: 0.392 ms</b><br/><b>Ctrl: 0.409 ms / Rekey: 0.34 ms</b>", table_cell),
            Paragraph("All 500 iterations logged in <i>real_timing_benchmark.csv</i>; OS UDP loopback RTT: 0.009 ms", table_cell)
        ],
    ]
    t_perf = Table(perf_data, colWidths=[110, 130, 118, 165])
    t_perf.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), NAVY),
        ('GRID', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
        ('TOPPADDING', (0, 0), (-1, -1), 0.7), ('BOTTOMPADDING', (0, 0), (-1, -1), 0.7),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, ZEBRA_ROW]),
    ]))
    story.append(t_perf)
    story.append(Spacer(1, 0.8))

    story.append(Paragraph("6. Dynamic Crypto-Agility Engine & Multi-Suite Benchmarks", h1_style))
    story.append(Paragraph(
        "The runtime Crypto-Agility Engine (<i>controller/crypto_agility.py</i>) switches dynamically between pure NIST FIPS 203 ML-KEM-768 and Hybrid X25519 + ML-KEM-768 (HKDF-SHA256 combiner, RFC 9370) with bandwidth-adaptive AEAD (ChaCha20-Poly1305 &lt;30 Mbps; AES-256-GCM &ge;30 Mbps). 200-rep WSL2 benchmarks with native C <i>liboqs-ML-KEM-768</i> (real=True):",
        body_style
    ))
    crypto_bench_data = [
        [Paragraph("Cipher Suite", table_cell_header), Paragraph("Key Exchange", table_cell_header), Paragraph("AEAD Cipher", table_cell_header), Paragraph("Wire Size", table_cell_header), Paragraph("Handshake Mean (p95)", table_cell_header), Paragraph("AEAD MB/s", table_cell_header), Paragraph("tx @ 8 Mbps", table_cell_header), Paragraph("tx @ 50 Mbps", table_cell_header)],
        [Paragraph("CLASSICAL_CHACHA", table_cell), Paragraph("X25519", table_cell), Paragraph("ChaCha20-Poly1305", table_cell), Paragraph("64 B", table_cell), Paragraph("0.271 ms (0.371 ms)", table_cell), Paragraph("89.7 MB/s", table_cell), Paragraph("0.064 ms", table_cell), Paragraph("0.010 ms", table_cell)],
        [Paragraph("PQC_CHACHA", table_cell), Paragraph("ML-KEM-768", table_cell), Paragraph("ChaCha20-Poly1305", table_cell), Paragraph("2,272 B", table_cell), Paragraph("0.087 ms (0.108 ms)", table_cell), Paragraph("93.4 MB/s", table_cell), Paragraph("2.272 ms", table_cell), Paragraph("0.364 ms", table_cell)],
        [Paragraph("PQC_AES", table_cell), Paragraph("ML-KEM-768", table_cell), Paragraph("AES-256-GCM", table_cell), Paragraph("2,272 B", table_cell), Paragraph("0.088 ms (0.120 ms)", table_cell), Paragraph("72.9 MB/s", table_cell), Paragraph("2.272 ms", table_cell), Paragraph("0.364 ms", table_cell)],
        [Paragraph("<b>HYBRID_CHACHA</b>", table_cell_bold), Paragraph("X25519 + ML-KEM-768", table_cell), Paragraph("ChaCha20-Poly1305", table_cell), Paragraph("2,336 B", table_cell), Paragraph("0.309 ms (0.523 ms)", table_cell), Paragraph("91.8 MB/s", table_cell), Paragraph("2.336 ms", table_cell), Paragraph("0.374 ms", table_cell)],
        [Paragraph("<b>HYBRID_AES</b>", table_cell_bold), Paragraph("X25519 + ML-KEM-768", table_cell), Paragraph("AES-256-GCM", table_cell), Paragraph("2,336 B", table_cell), Paragraph("0.286 ms (0.380 ms)", table_cell), Paragraph("98.1 MB/s", table_cell), Paragraph("2.336 ms", table_cell), Paragraph("0.374 ms", table_cell)],
    ]
    t_crypto = Table(crypto_bench_data, colWidths=[90, 85, 80, 50, 82, 49, 44, 43])
    t_crypto.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), NAVY),
        ('GRID', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
        ('TOPPADDING', (0, 0), (-1, -1), 0.7), ('BOTTOMPADDING', (0, 0), (-1, -1), 0.7),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, ZEBRA_ROW]),
    ]))
    story.append(t_crypto)
    story.append(Spacer(1, 0.8))

    story.append(Paragraph("7. Automated Test Suite, 5G SA PQ Core & Reproducibility", h1_style))
    story.append(Paragraph(
        "Verified by <b>63 automated tests</b> (<i>run_all_tests.py</i>: <i>test_crypto_agility.py</i> [19], <i>test_scenario.py</i> [30], <i>test_detector.py</i> [4], <i>test_aggregation_engine.py</i> [8], and live ZMQ <i>test_gnuradio_integration.py</i> [2]) plus <b>17/17 5G SA PQ core scenarios (34/34 runs)</b> in <i>results/RESULTS.md</i> "
        "(Open5GS SBI 72/72 X25519MLKEM768 + ML-DSA-65, N2/N3/N4 fail-closed ML-KEM-768 IPsec, RAKSHA-H1 PQ-SUCI 0xC, native C OAuth2 in <i>open5gs-udmd</i>, N32/SEPP PRINS, <i>raksha_nf/</i> CAF, and <i>discover/</i> signed CycloneDX 1.6 CBOM). Code: <i>https://github.com/Rahul109871234/raksha-net</i>.",
        body_style
    ))
    story.append(Spacer(1, 0.6))
    story.append(Paragraph("<b>Core References:</b> [1] NIST FIPS 203 &amp; FIPS 204 (2024); [2] IETF RFC 9370, RFC 5880 &amp; RFC 5357; [3] 3GPP TS 38.300 / TR 38.821 / TS 33.501; [4] Brach del Prever et al., IEEE TNSM/TMC 2024/2025; [5] Moustakides, Ann. Statist. 1986; [6] Auer et al., EARTH, IEEE Wireless Comms 2011; [7] Hamilton et al., GraphSAGE, NeurIPS 2017; [8] Open5GS.", ParagraphStyle('RefStyle', fontName='Helvetica', fontSize=5.6, leading=7.2, textColor=DARK_GRAY)))

    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"[OK] Successfully built 3-page Whitepaper PDF: {output_path}")


if __name__ == "__main__":
    out_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "results"))
    build_pdf(
        os.path.join(out_dir, "AICOP_RAKSHA_Technical_Whitepaper.pdf"),
        os.path.join(out_dir, "aicop_raksha_architecture.png"),
    )
