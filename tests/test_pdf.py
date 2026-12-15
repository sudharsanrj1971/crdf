import json
from pathlib import Path

import fitz

from render_report import generate_pdf, parse_verdict_section


def test_parse_verdict_section_formats():
    v1, c1 = parse_verdict_section("Final Verdict: True | Confidence Score: 97")
    assert v1 == "True" and c1 == 97.0

    v2, c2 = parse_verdict_section(
        "Sub-Claim 1: Classification: Requires More Evidence | Confidence Score: 0\n"
        "Sub-Claim 2: Classification: True | Confidence Score: 100"
    )
    assert "Mixed" in v2 and c2 == 50.0

    v3, c3 = parse_verdict_section(
        "Final Verdicts: Claim A: Unverifiable (Confidence: 50); Claim B: Partially True (Confidence: 40)."
    )
    assert "Mixed" in v3 and c3 == 45.0


def test_generate_pdf_has_3_charts_unicode_and_no_tmp_files(tmp_path: Path):
    payload = {
        "claim": "Unicode test ₹100 at 25°C in Café",
        "text_pipeline_report": (
            "## (1) REPORT HEADER\n"
            "| Field | Value |\n| --- | --- |\n"
            "| Report ID | CRDF-2026-123456 |\n"
            "| Submission Date | Generated at time of report generation (placeholder note) |\n\n"
            "## (2) FINAL VERDICT AND CONFIDENCE SCORE\n"
            "Final Verdict: True | Confidence Score: 95\n\n"
            "## (4) Claim Decomposition\n"
            "| # | Sub-Claim | Type |\n| --- | --- | --- |\n"
            "| 1 | Sample claim ₹100 at 25°C | factual |\n\n"
            "## (6) Source Credibility Analysis\n"
            "| Source | Credibility Score | Justification |\n| --- | --- | --- |\n"
            "| Official Site | 0.95 | Primary |\n\n"
            "## (12) Confidence Score Breakdown\n"
            "| Factor | Points | out of a maximum |\n| --- | --- | --- |\n"
            "| Source credibility | 35 | 40 |\n"
            "| Absence of contradictions | 35 | 35 |\n"
            "| Cross-verification agreement | 25 | 25 |\n"
        ),
        "raw_pipeline_data": {
            "make_final_decision": {
                "final_verdicts": [
                    {"sub_claim_text": "Sample claim ₹100 at 25°C", "classification": "True", "confidence_score": 95}
                ]
            }
        },
    }
    in_json = tmp_path / "payload.json"
    out_pdf = tmp_path / "out.pdf"
    in_json.write_text(json.dumps(payload), encoding="utf-8")

    result_path = generate_pdf(str(in_json), str(out_pdf))
    assert Path(result_path).is_file()
    assert not (tmp_path / "out.pdf.tmp").exists()

    doc = fitz.open(result_path)
    total_imgs = sum(len(page.get_images()) for page in doc)
    text_all = "\n".join(page.get_text() for page in doc)
    fonts = {
        span["font"]
        for page in doc
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line.get("spans", [])
    }
    doc.close()

    assert total_imgs == 3
    assert "placeholder note" not in text_all.lower()
    assert "n/a" not in text_all.lower()
    assert any("DejaVuSans" in f for f in fonts)
