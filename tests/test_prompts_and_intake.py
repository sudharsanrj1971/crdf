import json
from pathlib import Path
from unittest.mock import patch

import run_full_crdf


def test_prompts_require_clarification_question_and_factual_science_claims():
    crew_text = Path("crew.jsonc").read_text(encoding="utf-8")
    decomp_text = Path("agents/claim_decomposer.jsonc").read_text(encoding="utf-8")
    assert "clarification_question" in crew_text
    assert "factual" in crew_text and "medical" in crew_text.lower()
    assert "factual" in decomp_text and "scientific" in decomp_text.lower()


def test_intake_surfaces_real_clarification_question():
    mock_intake = {
        "cleaned_claim": "It happened yesterday.",
        "ready_for_processing": False,
        "status": "needs_clarification",
        "clarification_question": "What specific event, person, and location are you referring to?",
    }
    with patch("run_full_crdf.run_intake_only", return_value=(mock_intake, None)):
        rep, raw, err = run_full_crdf.run_text_pipeline_direct("It happened yesterday.", "none")
    assert err is None
    assert "What specific event, person, and location are you referring to?" in rep
    assert raw["take_the_raw_user_task"]["clarification_question"] == mock_intake["clarification_question"]
