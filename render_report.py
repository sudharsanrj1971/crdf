"""
Render CRDF markdown report into a spacious, executive-grade PDF document
with large, clear typography, generous spacing, and embedded visual charts.

Usage:
    python render_report.py [--json path/to/combined_result.json] [--output path/to/output.pdf]
"""

import argparse
import datetime
import html
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend for headless/test environments
import matplotlib.pyplot as plt
import numpy as np
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, Image
)

plt.rcParams['font.sans-serif'] = ['DejaVu Sans', 'Helvetica', 'Arial']
plt.rcParams['font.family'] = 'sans-serif'


def _register_unicode_fonts() -> tuple[str, str, str, str]:
    """Register Matplotlib-bundled DejaVuSans TTF fonts for Unicode glyph support."""
    ttf_dir = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    reg = ttf_dir / "DejaVuSans.ttf"
    bold = ttf_dir / "DejaVuSans-Bold.ttf"
    ital = ttf_dir / "DejaVuSans-Oblique.ttf"
    mono = ttf_dir / "DejaVuSansMono.ttf"
    if reg.is_file() and bold.is_file():
        try:
            pdfmetrics.registerFont(TTFont("DejaVuSans", str(reg)))
            pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", str(bold)))
            if ital.is_file():
                pdfmetrics.registerFont(TTFont("DejaVuSans-Oblique", str(ital)))
            if mono.is_file():
                pdfmetrics.registerFont(TTFont("DejaVuSansMono", str(mono)))
            return (
                "DejaVuSans",
                "DejaVuSans-Bold",
                "DejaVuSans-Oblique" if ital.is_file() else "DejaVuSans",
                "DejaVuSansMono" if mono.is_file() else "DejaVuSans",
            )
        except Exception:
            pass
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Courier"


FONT_REG, FONT_BOLD, FONT_ITAL, FONT_MONO = _register_unicode_fonts()


def _shorten_label(label: str, max_len: int = 40) -> str:
    txt = label.strip()
    if len(txt) <= max_len:
        return txt
    return txt[: max_len - 3] + "..."


def _verdict_bar_color(verdict: str) -> str:
    u = verdict.upper()
    if "FALSE" in u or "CONTRADICTED" in u:
        return "#EF4444"
    if "PARTIAL" in u or "MISLEADING" in u or "MIXED" in u:
        return "#F59E0B"
    if "REQUIRES" in u or "UNVERIFIABLE" in u:
        return "#64748B"
    return "#22C55E"


def generate_charts(md_text: str, temp_dir: Path, raw_data: dict | None = None) -> dict:
    """Build up to 3 executive charts:
    - chart_1: Sub-claim Confidence Scores
    - chart_2: Source Credibility Analysis
    - chart_3: Confidence Score Components (Credibility / Contradictions / Cross-Verification)
    """
    lines = md_text.splitlines()
    raw_data = raw_data or {}
    chart_paths: dict[str, str] = {}

    # --- CHART 1: Sub-claim Confidence ---
    sub_items = []
    fv_list = (raw_data.get("make_final_decision") or {}).get("final_verdicts") or []
    cs_list = (raw_data.get("score_confidence") or {}).get("confidence_scores") or []
    if fv_list:
        for item in fv_list:
            sc_txt = str(item.get("sub_claim_text", "")).strip()
            sc_val = item.get("confidence_score")
            if sc_txt and isinstance(sc_val, (int, float)):
                sub_items.append({
                    "label": _shorten_label(sc_txt, 42),
                    "score": float(sc_val),
                    "verdict": str(item.get("classification", "")),
                })
    elif cs_list:
        for item in cs_list:
            sc_txt = str(item.get("sub_claim_text", "")).strip()
            sc_val = item.get("confidence_score")
            if sc_txt and isinstance(sc_val, (int, float)):
                sub_items.append({"label": _shorten_label(sc_txt, 42), "score": float(sc_val), "verdict": ""})
    else:
        # Fallback: extract sub-claims from Section 4 and overall score
        in_decomp = False
        parsed_scs = []
        for ln in lines:
            if ln.startswith("##") and "Claim Decomposition" in ln:
                in_decomp = True
                continue
            if in_decomp and ln.startswith("##"):
                in_decomp = False
            if in_decomp and "|" in ln and not re.match(r'^\s*\|?\s*:?-+:?\s*\|', ln) and "sub-claim" not in ln.lower():
                cols = [c.strip() for c in ln.strip("|").split("|")]
                if len(cols) >= 2 and cols[1]:
                    parsed_scs.append(cols[1])
        m_v = VERDICT_RE.search(md_text)
        if parsed_scs and m_v:
            sc_val = float(m_v.group(2))
            for t in parsed_scs:
                sub_items.append({"label": _shorten_label(t, 42), "score": sc_val, "verdict": m_v.group(1)})

    if sub_items:
        fig_h = max(1.5, 0.45 * len(sub_items) + 0.7)
        fig, ax = plt.subplots(figsize=(7.5, fig_h), dpi=200)
        try:
            labels = [x["label"] for x in sub_items]
            vals = [x["score"] for x in sub_items]
            bar_colors = [_verdict_bar_color(x["verdict"]) for x in sub_items]
            y_pos = np.arange(len(labels))
            bars = ax.barh(y_pos, vals, height=0.5, color=bar_colors, edgecolor="none")
            ax.set_yticks(y_pos)
            ax.set_yticklabels(labels, fontsize=7.5, fontweight="bold", color="#1E293B")
            ax.invert_yaxis()
            ax.set_xlim(0, 118)
            ax.set_xlabel("Confidence Score (%)", fontsize=8, fontweight="bold", color="#1E293B")
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.spines["left"].set_color("#CBD5E1")
            ax.spines["bottom"].set_color("#CBD5E1")
            ax.tick_params(axis="x", labelsize=7.5)
            for bar, val in zip(bars, vals):
                ax.text(val + 2, bar.get_y() + bar.get_height() / 2, f"{int(round(val))}%", va="center", ha="left", fontsize=8, fontweight="bold", color="#0F172A")
            plt.title("Sub-Claim Confidence Scores", fontsize=9.5, fontweight="bold", color="#0F172A", pad=4)
            plt.tight_layout()
            c1_path = str(temp_dir / "chart_1.png")
            plt.savefig(c1_path)
            chart_paths["chart_1"] = c1_path
        finally:
            plt.close(fig)

    # --- CHART 2: Source Credibility Chart ---
    sources = []
    in_cred = False
    for line in lines:
        if line.startswith('##') and 'Source Credibility' in line:
            in_cred = True
            continue
        if in_cred and line.startswith('##'):
            in_cred = False
        if in_cred and '|' in line and not re.match(r'^\s*\|?\s*:?-+:?\s*\|', line) and not line.strip().lower().startswith('| source'):
            cols = [c.strip() for c in line.strip('|').split('|')]
            if len(cols) >= 2:
                s_name = _shorten_label(cols[0], 42)
                score_match = re.search(r'\d+(?:\.\d+)?', cols[1])
                if score_match:
                    s_score = float(score_match.group(0))
                    if s_score <= 1.0:
                        s_score = s_score * 100.0
                    sources.append({'name': s_name, 'score': s_score})
    if not sources:
        for row in (raw_data.get("score_source_credibility") or {}).get("scores") or []:
            val = row.get("credibility_score")
            if isinstance(val, (int, float)):
                sources.append({
                    "name": _shorten_label(str(row.get("publisher") or row.get("url") or "Source"), 42),
                    "score": float(val) * 100.0 if val <= 1.0 else float(val),
                })

    sources.sort(key=lambda x: x['score'], reverse=True)
    if sources:
        fig_h = max(1.5, 0.36 * len(sources) + 0.7)
        fig, ax = plt.subplots(figsize=(7.5, fig_h), dpi=200)
        try:
            s_names = [s['name'] for s in sources]
            s_scores = [s['score'] for s in sources]
            y_pos = np.arange(len(s_names))
            bars = ax.barh(y_pos, s_scores, height=0.45, color='#2563EB', edgecolor='none')
            ax.set_yticks(y_pos)
            ax.set_yticklabels(s_names, fontsize=7.5, fontweight='bold', color='#1E293B')
            ax.invert_yaxis()
            ax.set_xlim(0, 118)
            ax.set_xlabel('Credibility Score (%)', fontsize=8, fontweight='bold', color='#1E293B')
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.spines['left'].set_color('#CBD5E1')
            ax.spines['bottom'].set_color('#CBD5E1')
            ax.tick_params(axis='x', labelsize=7.5)
            for bar, val in zip(bars, s_scores):
                ax.text(val + 2, bar.get_y() + bar.get_height()/2, f"{int(round(val))}%", va='center', ha='left', fontsize=8, fontweight='bold', color='#0F172A')
            plt.title('Source Credibility Analysis (Highest to Lowest)', fontsize=9.5, fontweight='bold', color='#0F172A', pad=4)
            plt.tight_layout()
            c2_path = str(temp_dir / 'chart_2.png')
            plt.savefig(c2_path)
            chart_paths['chart_2'] = c2_path
        finally:
            plt.close(fig)

    # --- CHART 3: Confidence Score Components (40 / 35 / 25) ---
    comp_items = []
    in_comp = False
    for line in lines:
        if line.startswith('##') and 'Confidence Score Breakdown' in line:
            in_comp = True
            continue
        if in_comp and line.startswith('##'):
            in_comp = False
        if in_comp and '|' in line and not re.match(r'^\s*\|?\s*:?-+:?\s*\|', line) and not line.strip().lower().startswith('| factor'):
            cols = [c.strip() for c in line.strip('|').split('|')]
            if len(cols) >= 3:
                p_m = re.search(r'\d+(?:\.\d+)?', cols[1])
                m_m = re.search(r'\d+(?:\.\d+)?', cols[2])
                if p_m and m_m:
                    comp_items.append({
                        "factor": _shorten_label(cols[0], 32),
                        "points": float(p_m.group(0)),
                        "max_pts": float(m_m.group(0)),
                    })

    if not comp_items and (raw_data.get("_deterministic_components") or []):
        rows = raw_data["_deterministic_components"]
        comp_items = [
            {"factor": "Source credibility", "points": round(sum(r["credibility_pts"] for r in rows) / len(rows)), "max_pts": 40.0},
            {"factor": "Absence of contradictions", "points": round(sum(r["contradiction_pts"] for r in rows) / len(rows)), "max_pts": 35.0},
            {"factor": "Cross-verification agreement", "points": round(sum(r["cross_verification_pts"] for r in rows) / len(rows)), "max_pts": 25.0},
        ]

    if comp_items:
        fig_h = max(1.6, 0.45 * len(comp_items) + 0.7)
        fig, ax = plt.subplots(figsize=(7.5, fig_h), dpi=200)
        try:
            f_names = [c["factor"] for c in comp_items]
            f_pts = [c["points"] for c in comp_items]
            f_max = [c["max_pts"] for c in comp_items]
            y_pos = np.arange(len(f_names))
            ax.barh(y_pos, f_max, height=0.48, color="#E2E8F0", edgecolor="none", label="Max")
            bars = ax.barh(y_pos, f_pts, height=0.48, color="#0EA5E9", edgecolor="none", label="Earned")
            ax.set_yticks(y_pos)
            ax.set_yticklabels(f_names, fontsize=7.5, fontweight="bold", color="#1E293B")
            ax.invert_yaxis()
            max_x = max(f_max + f_pts + [40.0]) * 1.25
            ax.set_xlim(0, max_x)
            ax.set_xlabel("Points", fontsize=8, fontweight="bold", color="#1E293B")
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.spines["left"].set_color("#CBD5E1")
            ax.spines["bottom"].set_color("#CBD5E1")
            ax.tick_params(axis="x", labelsize=7.5)
            for idx, (pt, mx) in enumerate(zip(f_pts, f_max)):
                ax.text(max(pt, mx) + max_x * 0.02, idx, f"{int(round(pt))} / {int(round(mx))}", va="center", ha="left", fontsize=8, fontweight="bold", color="#0F172A")
            ax.legend(loc="lower right", frameon=False, fontsize=7)
            plt.title("Confidence Score Components", fontsize=9.5, fontweight="bold", color="#0F172A", pad=4)
            plt.tight_layout()
            c3_path = str(temp_dir / "chart_3.png")
            plt.savefig(c3_path)
            chart_paths["chart_3"] = c3_path
        finally:
            plt.close(fig)

    return chart_paths



IST_TZ = os.getenv("CRDF_TZ", "Asia/Kolkata")


def now_stamp() -> str:
    """e.g. '17 July 2026, 14:32 IST' (timezone configurable via CRDF_TZ)."""
    try:
        from zoneinfo import ZoneInfo
        n = datetime.datetime.now(ZoneInfo(IST_TZ))
        label = "IST" if IST_TZ == "Asia/Kolkata" else n.tzname()
    except Exception:
        n = datetime.datetime.now()
        label = ""
    return f"{n.day} {n.strftime('%B %Y, %H:%M')} {label}".strip()


def fmt(text: str) -> str:
    """Escape XML then apply the small markdown subset ReportLab Paragraph understands."""
    t = html.escape(text, quote=False)
    t = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', t)
    t = re.sub(r'\*(.*?)\*', r'<i>\1</i>', t)
    t = re.sub(r'\[(.*?)\]\((.*?)\)', r'<a href="\2">\1</a>', t)
    return t


def clean_heading(h: str) -> str:
    """'(3) EXECUTIVE SUMMARY' -> 'Executive Summary' (sample-report style)."""
    h = re.sub(r'^\(?\d+[\).]?\)?\s*', '', h).strip()
    if h.isupper():
        h = h.title().replace(' And ', ' & ').replace('-Of-', '-of-')
    return h


def verdict_theme(text: str):
    u = text.upper()
    if "MIXED" in u or "REQUIRES" in u or "UNVERIFIABLE" in u or "UNDETERMINED" in u:
        return '#F8FAFC', '#94A3B8', '#334155'
    if "MISLEADING" in u or "PARTIAL" in u:
        return '#FFFBEB', '#F59E0B', '#B45309'
    if "FALSE" in u or "CONTRADICTED" in u:
        return '#FEF2F2', '#EF4444', '#B91C1C'
    if "TRUE" in u:
        return '#F0FDF4', '#22C55E', '#15803D'
    return '#F8FAFC', '#94A3B8', '#334155'


def confidence_band(v: float) -> str:
    return "High" if v >= 80 else "Moderate" if v >= 50 else "Low"


VERDICT_RE = re.compile(
    r'final verdicts?[^:\n]*:\s*(.+?)\s*\|\s*confidence scores?[^:\n]*:\s*([\d.]+)',
    re.I,
)


def parse_verdict_section(section_text: str, raw_data: dict | None = None) -> tuple[str, float | None]:
    """Parse single- or multi-sub-claim Section (2) text with fallback to raw_pipeline_data."""
    cleaned = section_text.replace("**", "").strip()
    m = VERDICT_RE.search(cleaned)
    if m:
        return m.group(1).strip(), float(m.group(2))

    # Multi-line "Sub-Claim N: Classification: X | Confidence Score: Y"
    sub_matches = re.findall(
        r'classification\s*:\s*([^|\n]+?)\s*\|\s*confidence scores?\s*:\s*([\d.]+)',
        cleaned,
        re.I,
    )
    if sub_matches:
        classes = [v.strip() for v, _ in sub_matches]
        scores = [float(s) for _, s in sub_matches]
        uniq = list(dict.fromkeys(classes))
        verdict_txt = uniq[0] if len(uniq) == 1 else f"Mixed ({', '.join(uniq)})"
        return verdict_txt, sum(scores) / len(scores)

    # Inline "Final Verdicts: A: Unverifiable (Confidence: 50); B: Partially True (Confidence: 40)"
    inline_matches = re.findall(
        r':\s*(True|False|Partially True|Misleading|Unverifiable|Requires More Evidence)\s*\(\s*Confidence(?:\s*Score)?\s*:\s*([\d.]+)\s*\)',
        cleaned,
        re.I,
    )
    if inline_matches:
        classes = [v.strip() for v, _ in inline_matches]
        scores = [float(s) for _, s in inline_matches]
        uniq = list(dict.fromkeys(classes))
        verdict_txt = uniq[0] if len(uniq) == 1 else f"Mixed ({', '.join(uniq)})"
        return verdict_txt, sum(scores) / len(scores)

    fv = ((raw_data or {}).get("make_final_decision") or {}).get("final_verdicts") or []
    if fv:
        classes = [str(x.get("classification", "")).strip() for x in fv if x.get("classification")]
        scores = [float(x["confidence_score"]) for x in fv if isinstance(x.get("confidence_score"), (int, float))]
        uniq = list(dict.fromkeys(classes))
        verdict_txt = uniq[0] if len(uniq) == 1 else f"Mixed ({', '.join(uniq)})"
        return verdict_txt, (sum(scores) / len(scores) if scores else None)

    return cleaned.splitlines()[0] if cleaned else "Undetermined", None


def col_widths(header, total):
    """Column widths tuned to the sample report (narrow label columns, wide text columns)."""
    narrow = {'#': 28, 'stance': 62, 'severity': 56, 'credibility score': 62, 'type': 95,
              'points': 70, 'weight': 55, 'field': 130, 'date': 90}
    ws = []
    for h in header:
        k = h.strip().lower()
        w = next((v for key, v in narrow.items() if k == key or k.startswith(key + ' ')), None)
        ws.append(w)
    free = [i for i, w in enumerate(ws) if w is None]
    rest = max(total - sum(w for w in ws if w), 80 * max(len(free), 1))
    for i in free:
        ws[i] = rest / len(free)
    scale = total / sum(ws)
    return [w * scale for w in ws]


PAGE_W = A4[0] - 72


def parse_markdown_to_flowables(md_text: str, styles: dict, chart_paths: dict, raw_data: dict | None = None) -> list:
    """Parse markdown report string into ReportLab flowables with compact executive layout."""
    flowables = []
    lines = md_text.splitlines()
    i = 0
    n = len(lines)

    table_lines = []

    def flush_table():
        nonlocal table_lines
        if not table_lines:
            return
        
        rows = []
        for line in table_lines:
            if re.match(r'^\s*\|?\s*:?-+:?\s*\|', line):
                continue
            cols = [c.strip() for c in line.strip('|').split('|')]
            if any(cols):
                rows.append(cols)

        table_lines = []
        if not rows:
            return

        table_data = []
        is_header = True
        for row in rows:
            row_data = []
            for cell in row:
                if re.search(r'generation time|reflects|placeholder|execution time|current time', cell, re.I):
                    cell = now_stamp()
                cell_clean = fmt(cell)
                style_to_use = styles['TableHeader'] if is_header else styles['TableCell']
                row_data.append(Paragraph(cell_clean, style_to_use))
            table_data.append(row_data)
            is_header = False

        if not table_data:
            return

        t = Table(table_data, repeatRows=1, colWidths=col_widths(rows[0], PAGE_W) if all(len(r) == len(rows[0]) for r in rows) else None)
        ts = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E293B')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ]
        for r_idx in range(1, len(table_data)):
            bg = colors.HexColor('#F8FAFC') if r_idx % 2 == 1 else colors.white
            ts.append(('BACKGROUND', (0, r_idx), (-1, r_idx), bg))

        t.setStyle(TableStyle(ts))
        flowables.append(Spacer(1, 2))
        flowables.append(t)
        flowables.append(Spacer(1, 2))

    in_references = False
    in_verdict_section = False
    verdict_lines: list[str] = []
    in_conf_section = False
    verdict_info = {}
    parsed_v, parsed_c = parse_verdict_section(md_text, raw_data=raw_data)
    if parsed_c is not None:
        verdict_info.update(verdict=parsed_v, conf=parsed_c)

    def emit_verdict_banner():
        nonlocal in_verdict_section, verdict_lines
        if not in_verdict_section:
            return
        in_verdict_section = False
        sec_txt = "\n".join(verdict_lines)
        verdict_lines = []
        verdict_txt, parsed_score = parse_verdict_section(sec_txt, raw_data=raw_data)
        conf_txt = f"{round(parsed_score)}%" if parsed_score is not None else "n/a"
        bg, box_c, txt_c = verdict_theme(verdict_txt)
        lab = ParagraphStyle('lab', parent=styles['Normal'], fontName=FONT_BOLD, fontSize=7.5,
                             textColor=colors.HexColor('#64748B'))
        big_l = ParagraphStyle('bigl', parent=styles['Normal'], fontName=FONT_BOLD, fontSize=15,
                               leading=18, textColor=colors.HexColor(txt_c))
        big_r = ParagraphStyle('bigr', parent=big_l, fontSize=17, leading=20, alignment=2)
        lab_r = ParagraphStyle('labr', parent=lab, alignment=2)
        bt = Table([[Paragraph("FINAL VERDICT", lab), Paragraph("CONFIDENCE SCORE", lab_r)],
                    [Paragraph(html.escape(verdict_txt.upper()), big_l), Paragraph(html.escape(conf_txt), big_r)]],
                   colWidths=[PAGE_W * 0.72, PAGE_W * 0.28])
        bt.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(bg)),
            ('BOX', (0, 0), (-1, -1), 1.0, colors.HexColor(box_c)),
            ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LEFTPADDING', (0, 0), (-1, -1), 10), ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ]))
        flowables.append(Spacer(1, 8))
        flowables.append(bt)
        flowables.append(Spacer(1, 4))
        verdict_info.update(verdict=verdict_txt, conf=parsed_score)

    def emit_conf_line():
        """After the Confidence Score Breakdown table, print the aggregated score line and Chart 3."""
        nonlocal in_conf_section
        if not in_conf_section:
            return
        in_conf_section = False
        flush_table()
        if 'chart_3' in chart_paths:
            flowables.append(Spacer(1, 4))
            flowables.append(Image(chart_paths['chart_3'], width=PAGE_W, height=PAGE_W * 0.22))
            flowables.append(Spacer(1, 3))
        c = verdict_info.get('conf')
        if c is not None:
            flowables.append(Spacer(1, 3))
            flowables.append(Paragraph(
                f"<b>Aggregated Confidence Score: {round(c)}%</b> &mdash; {confidence_band(c)} confidence in the "
                f"{html.escape(verdict_info.get('verdict', ''))} classification.", styles['Body']))

    while i < n:
        line = lines[i].strip()

        if in_verdict_section and not line.startswith('## '):
            if line:
                verdict_lines.append(line)
            i += 1
            continue

        if not line:
            flush_table()
            i += 1
            continue

        if line.startswith('|') and '|' in line[1:]:
            table_lines.append(line)
            i += 1
            continue
        else:
            flush_table()

        if line.startswith('# '):
            title_text = line[2:].strip()
            flowables.append(Paragraph(title_text, styles['DocTitle']))
            flowables.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#0F172A'), spaceBefore=2, spaceAfter=4))
            i += 1
            continue

        if line.startswith('## '):
            raw_h2 = line[3:].strip()
            h2_text = clean_heading(raw_h2)
            emit_verdict_banner()
            emit_conf_line()
            i += 1

            if re.search(r'REPORT HEADER', raw_h2, re.I):
                # Cover block: title + subtitle, then the Field/Value table that follows
                flowables.append(Paragraph("CRDF Claim Verification Report", styles['CoverTitle']))
                flowables.append(Paragraph("Claim vs Reality Determination Framework", styles['CoverSub']))
                flowables.append(Spacer(1, 6))
                in_references = False
                in_conf_section = False
                continue

            if re.search(r'FINAL VERDICT AND CONFIDENCE', raw_h2, re.I):
                in_verdict_section = True
                verdict_lines = []
                in_references = False
                in_conf_section = False
                continue

            flowables.append(Spacer(1, 6))
            flowables.append(Paragraph(h2_text, styles['SectionHeader']))
            flowables.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor('#2563EB'), spaceBefore=2, spaceAfter=4))
            in_references = "References" in h2_text
            in_conf_section = "Confidence Score Breakdown" in h2_text

            if "Claim Decomposition" in h2_text and 'chart_1' in chart_paths:
                while i < n and (lines[i].strip().startswith('|') or not lines[i].strip()):
                    if lines[i].strip().startswith('|'):
                        table_lines.append(lines[i].strip())
                    i += 1
                flush_table()
                flowables.append(Spacer(1, 4))
                flowables.append(Image(chart_paths['chart_1'], width=PAGE_W, height=PAGE_W * 0.22))
                flowables.append(Spacer(1, 3))

            if "Source Credibility" in h2_text and 'chart_2' in chart_paths:
                while i < n and (lines[i].strip().startswith('|') or not lines[i].strip()):
                    if lines[i].strip().startswith('|'):
                        table_lines.append(lines[i].strip())
                    i += 1
                flush_table()
                flowables.append(Spacer(1, 4))
                flowables.append(Image(chart_paths['chart_2'], width=PAGE_W, height=PAGE_W * 0.22))
                flowables.append(Spacer(1, 3))
            continue

        if line.startswith('### '):
            h3_text = line[4:].strip()
            flowables.append(Spacer(1, 3))
            flowables.append(Paragraph(h3_text, styles['SubSectionHeader']))
            i += 1
            continue

        if line.startswith('- ') or line.startswith('* '):
            flowables.append(Paragraph(f"&bull; {fmt(line[2:].strip())}", styles['BulletText']))
            i += 1
            continue

        p_text = fmt(line)

        if in_references:
            flowables.append(Paragraph(p_text, styles['RefText']))
        else:
            flowables.append(Paragraph(p_text, styles['Body']))
            flowables.append(Spacer(1, 2))

        i += 1

    flush_table()
    emit_verdict_banner()
    emit_conf_line()
    return flowables


def generate_pdf(json_path: str, output_path: str = None, single_page: bool = False) -> str:
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if 'text_pipeline_report' not in data and isinstance(data.get('data'), dict):
        data = data['data']

    report_md = data.get('text_pipeline_report')
    if not report_md:
        raise ValueError(f"No text_pipeline_report found in {json_path}")

    raw_data = data.get('raw_pipeline_data') or {}
    claim = data.get('claim', 'Fact Check Verification Report')
    slug = re.sub(r'[^a-zA-Z0-9]+', '_', claim[:30]).strip('_').lower()
    timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    if not output_path:
        out_dir = Path("output")
        out_dir.mkdir(exist_ok=True)
        output_path = str(out_dir / f"CRDF_Report_{slug}_{timestamp_str}.pdf")
    else:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    temp_dir = Path(tempfile.mkdtemp(prefix="crdf_charts_"))
    if "CLAIM REQUIRES CLARIFICATION" in report_md:
        chart_paths = {}
    else:
        chart_paths = generate_charts(report_md, temp_dir, raw_data=raw_data)

    margin = 36  # 0.5 inch margins for clean professional layout

    temp_output_path = output_path + ".tmp"

    doc = SimpleDocTemplate(
        temp_output_path,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )

    base_styles = getSampleStyleSheet()

    styles = {
        'Normal': base_styles['Normal'],
        'CoverTitle': ParagraphStyle(
            'CoverTitle', parent=base_styles['Heading1'],
            fontName=FONT_BOLD, fontSize=20, leading=24, alignment=1,
            textColor=colors.HexColor('#0F172A'),
        ),
        'CoverSub': ParagraphStyle(
            'CoverSub', parent=base_styles['Normal'],
            fontName=FONT_REG, fontSize=11, leading=14, alignment=1,
            textColor=colors.HexColor('#475569'),
        ),
        'DocTitle': ParagraphStyle(
            'DocTitle', parent=base_styles['Heading1'],
            fontName=FONT_BOLD, fontSize=16, leading=19,
            textColor=colors.HexColor('#0F172A'), alignment=0,
        ),
        'SectionHeader': ParagraphStyle(
            'SectionHeader', parent=base_styles['Heading2'],
            fontName=FONT_BOLD, fontSize=13, leading=16,
            textColor=colors.HexColor('#1E293B'), keepWithNext=True,
        ),
        'SubSectionHeader': ParagraphStyle(
            'SubSectionHeader', parent=base_styles['Heading3'],
            fontName=FONT_BOLD, fontSize=9.5, leading=12,
            textColor=colors.HexColor('#334155'), keepWithNext=True,
        ),
        'Body': ParagraphStyle(
            'Body', parent=base_styles['Normal'],
            fontName=FONT_REG, fontSize=9.5, leading=13,
            textColor=colors.HexColor('#334155'),
        ),
        'BulletText': ParagraphStyle(
            'BulletText', parent=base_styles['Normal'],
            fontName=FONT_REG, fontSize=8, leading=10.5, leftIndent=8,
            textColor=colors.HexColor('#334155'),
        ),
        'TableHeader': ParagraphStyle(
            'TableHeader', parent=base_styles['Normal'],
            fontName=FONT_BOLD, fontSize=8.5, leading=11,
            textColor=colors.white,
        ),
        'TableCell': ParagraphStyle(
            'TableCell', parent=base_styles['Normal'],
            fontName=FONT_REG, fontSize=8.5, leading=11,
            textColor=colors.HexColor('#1E293B'),
        ),
        'RefText': ParagraphStyle(
            'RefText', parent=base_styles['Normal'],
            fontName=FONT_MONO, fontSize=7.5, leading=9.5,
            textColor=colors.HexColor('#2563EB'),
        ),
    }

    elements = parse_markdown_to_flowables(report_md, styles, chart_paths, raw_data=raw_data)

    def add_header_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT_REG, 8)
        canvas.setFillColor(colors.HexColor('#94A3B8'))
        canvas.drawString(margin, 18, "CRDF - Claim vs Reality Determination Framework")
        canvas.drawRightString(A4[0] - margin, 18, f"Page {doc.page}")
        canvas.setStrokeColor(colors.HexColor('#E2E8F0'))
        canvas.setLineWidth(0.5)
        canvas.line(margin, 28, A4[0] - margin, 28)
        canvas.restoreState()

    doc.build(elements, onFirstPage=add_header_footer, onLaterPages=add_header_footer)
    # Atomic rename: only make the final file visible once fully written
    shutil.move(temp_output_path, output_path)
    # Clean up temporary chart files
    shutil.rmtree(temp_dir, ignore_errors=True)
    print(f"Successfully generated executive PDF report with charts at: {output_path}")
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default="combined_result.json")
    parser.add_argument("--output", default=None)
    parser.add_argument("--single-page", action="store_true", help="Render report on a single page")
    args = parser.parse_args()

    generate_pdf(args.json, args.output, single_page=args.single_page)
