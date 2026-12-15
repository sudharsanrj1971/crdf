from scoring_and_decision import (
    compute_deterministic_scores_and_verdicts,
    reconcile_pipeline_results,
)


def _make_raw(sub_claims, evidence, scores, contradictions, verdicts):
    return {
        "decompose_claim_into_subclaims": {"sub_claims": sub_claims},
        "collect_evidence_for_subclaims": {"evidence": evidence},
        "score_source_credibility": {"scores": scores},
        "detect_contradictions": {"contradictions": contradictions},
        "cross_verify_independently": {"verdicts": verdicts},
    }


def test_recorded_case_97_33_rounds_to_97_not_100():
    sc = [{"text": "The Eiffel Tower is located in Paris.", "type": "factual"}]
    ev = [
        {
            "sub_claim_text": "The Eiffel Tower is located in Paris.",
            "sources": [
                {"url": "https://a", "publisher": "A", "supports": True},
                {"url": "https://b", "publisher": "B", "supports": True},
                {"url": "https://c", "publisher": "C", "supports": True},
            ],
        }
    ]
    scores = [
        {"url": "https://a", "publisher": "A", "credibility_score": 1.0},
        {"url": "https://b", "publisher": "B", "credibility_score": 0.95},
        {"url": "https://c", "publisher": "C", "credibility_score": 0.85},
    ]
    ct = [{"sub_claim_text": "The Eiffel Tower is located in Paris.", "contradiction_type": "none"}]
    cv = [{"sub_claim_text": "The Eiffel Tower is located in Paris.", "independent_verdict": "supported"}]

    cs, fv, comps = compute_deterministic_scores_and_verdicts(_make_raw(sc, ev, scores, ct, cv))
    assert cs[0]["confidence_score"] == 97
    assert comps[0]["credibility_pts"] + comps[0]["contradiction_pts"] + comps[0]["cross_verification_pts"] == 97
    assert fv[0]["classification"] == "True"
    assert fv[0]["confidence_score"] == 97


def test_recorded_case_5b_5g_and_2007_scores_96_and_95_and_false_classification():
    sc = [
        {"text": "The first iPhone was released with 5G connectivity.", "type": "factual"},
        {"text": "The first iPhone was released in 2007.", "type": "factual"},
    ]
    ev = [
        {
            "sub_claim_text": "The first iPhone was released with 5G connectivity.",
            "sources": [
                {"url": "https://apple/2020", "publisher": "Apple", "supports": False},
                {"url": "https://fortune/2020", "publisher": "Fortune", "supports": False},
                {"url": "https://verizon/2020", "publisher": "Verizon", "supports": False},
            ],
        },
        {
            "sub_claim_text": "The first iPhone was released in 2007.",
            "sources": [
                {"url": "https://wiki/iphone", "publisher": "Wikipedia", "supports": True},
                {"url": "https://apple/2007", "publisher": "Apple", "supports": True},
                {"url": "https://tmobile/iphone", "publisher": "T-Mobile", "supports": True},
            ],
        },
    ]
    scores = [
        {"url": "https://apple/2020", "publisher": "Apple", "credibility_score": 0.95},
        {"url": "https://fortune/2020", "publisher": "Fortune", "credibility_score": 0.9},
        {"url": "https://verizon/2020", "publisher": "Verizon", "credibility_score": 0.85},
        {"url": "https://wiki/iphone", "publisher": "Wikipedia", "credibility_score": 0.8},
        {"url": "https://apple/2007", "publisher": "Apple", "credibility_score": 0.95},
        {"url": "https://tmobile/iphone", "publisher": "T-Mobile", "credibility_score": 0.85},
    ]
    ct = [
        {"sub_claim_text": "The first iPhone was released with 5G connectivity.", "contradiction_type": "none"},
        {"sub_claim_text": "The first iPhone was released in 2007.", "contradiction_type": "none"},
    ]
    cv = [
        {"sub_claim_text": "The first iPhone was released with 5G connectivity.", "independent_verdict": "contradicted"},
        {"sub_claim_text": "The first iPhone was released in 2007.", "independent_verdict": "supported"},
    ]

    cs, fv, comps = compute_deterministic_scores_and_verdicts(_make_raw(sc, ev, scores, ct, cv))
    assert len(cs) == 2
    assert cs[0]["confidence_score"] == 96
    assert cs[1]["confidence_score"] == 95
    assert fv[0]["classification"] == "False"
    assert fv[0]["confidence_score"] == 96
    assert fv[1]["classification"] == "True"
    assert fv[1]["confidence_score"] == 95
    for c in comps:
        assert c["credibility_pts"] + c["contradiction_pts"] + c["cross_verification_pts"] == c["total_score"]


def test_contradicted_below_20_still_classifies_false_before_catchall():
    sc = [{"text": "Fake claim.", "type": "factual"}]
    ev = [{"sub_claim_text": "Fake claim.", "sources": [{"url": "https://x", "publisher": "X", "supports": False}]}]
    scores = [{"url": "https://x", "publisher": "X", "credibility_score": 0.1}]
    ct = [{"sub_claim_text": "Fake claim.", "contradiction_type": "none"}]
    # Even if cross-verification disagreed or credibility was 0.1 -> score < 20, contradicted MUST give False
    cv = [{"sub_claim_text": "Fake claim.", "independent_verdict": "contradicted"}]
    # Force score < 20 by having 1 supporting + 1 opposing while independent_verdict is contradicted
    ev[0]["sources"].append({"url": "https://y", "publisher": "Y", "supports": True})
    scores.append({"url": "https://y", "publisher": "Y", "credibility_score": 0.1})
    ct[0]["contradiction_type"] = "full_contradiction"

    cs, fv, _ = compute_deterministic_scores_and_verdicts(_make_raw(sc, ev, scores, ct, cv))
    assert cs[0]["confidence_score"] < 20
    assert fv[0]["classification"] == "False"


def test_recorded_case_40_with_ambiguity_cap_and_67_capped_to_65():
    sc = [{"text": "Aspartame does not cause cancer.", "type": "factual"}]
    ev = [
        {
            "sub_claim_text": "Aspartame does not cause cancer.",
            "sources": [
                {"url": "https://fda", "publisher": "FDA", "supports": True},
                {"url": "https://acs", "publisher": "ACS", "supports": True},
                {"url": "https://who", "publisher": "WHO", "supports": False},
            ],
        }
    ]
    scores = [
        {"url": "https://fda", "publisher": "FDA", "credibility_score": 1.0},
        {"url": "https://acs", "publisher": "ACS", "credibility_score": 1.0},
        {"url": "https://who", "publisher": "WHO", "credibility_score": 1.0},
    ]
    ct = [{"sub_claim_text": "Aspartame does not cause cancer.", "contradiction_type": "partial_contradiction"}]
    cv = [{"sub_claim_text": "Aspartame does not cause cancer.", "independent_verdict": "ambiguous"}]

    cs, fv, comps = compute_deterministic_scores_and_verdicts(_make_raw(sc, ev, scores, ct, cv))
    assert cs[0]["confidence_score"] == 40
    assert cs[0]["capped_for_ambiguity"] is False
    assert fv[0]["classification"] == "Partially True"
    assert fv[0]["confidence_score"] == 40
    assert comps[0]["credibility_pts"] + comps[0]["contradiction_pts"] + comps[0]["cross_verification_pts"] == 40

    # Ambiguous with none contradiction -> 40 + 35 + 0 = 75 -> capped at 65
    ct[0]["contradiction_type"] = "none"
    cs2, fv2, _ = compute_deterministic_scores_and_verdicts(_make_raw(sc, ev, scores, ct, cv))
    assert cs2[0]["confidence_score"] == 65
    assert cs2[0]["capped_for_ambiguity"] is True
    assert fv2[0]["confidence_score"] == 65


def test_media_manipulation_downgrades_photo_subclaim():
    sc = [
        {"text": "This is an authentic photo.", "type": "factual"},
        {"text": "The photo shows the Eiffel Tower.", "type": "factual"},
        {"text": "The Eiffel Tower is located in Paris.", "type": "factual"},
    ]
    ev = [
        {"sub_claim_text": "This is an authentic photo.", "sources": [{"url": "https://g", "publisher": "Getty", "supports": True}]},
        {"sub_claim_text": "The photo shows the Eiffel Tower.", "sources": [{"url": "https://te", "publisher": "TourEiffel", "supports": True}]},
        {
            "sub_claim_text": "The Eiffel Tower is located in Paris.",
            "sources": [
                {"url": "https://te", "publisher": "TourEiffel", "supports": True},
                {"url": "https://wk", "publisher": "Wikipedia", "supports": True},
                {"url": "https://eb", "publisher": "Britannica", "supports": True},
            ],
        },
    ]
    scores = [
        {"url": "https://g", "publisher": "Getty", "credibility_score": 0.8},
        {"url": "https://te", "publisher": "TourEiffel", "credibility_score": 0.95},
        {"url": "https://wk", "publisher": "Wikipedia", "credibility_score": 0.85},
        {"url": "https://eb", "publisher": "Britannica", "credibility_score": 0.9},
    ]
    ct = [{"sub_claim_text": item["text"], "contradiction_type": "none"} for item in sc]
    cv = [
        {"sub_claim_text": "This is an authentic photo.", "independent_verdict": "ambiguous"},
        {"sub_claim_text": "The photo shows the Eiffel Tower.", "independent_verdict": "supported"},
        {"sub_claim_text": "The Eiffel Tower is located in Paris.", "independent_verdict": "supported"},
    ]
    mm = {
        "image_analysis": {
            "has_image": True,
            "manipulation_check": {"appears_manipulated": True, "reasoning": "Spliced edit detected."},
            "content_match_check": {"matches_claim": False, "reasoning": "Does not show Eiffel Tower."},
        }
    }
    cs, fv, _ = compute_deterministic_scores_and_verdicts(_make_raw(sc, ev, scores, ct, cv), multimodal_results=mm)
    assert fv[0]["classification"] == "False"
    assert "manipulated" in fv[0]["reasoning"].lower()
    assert fv[1]["classification"] == "Misleading"
    assert fv[2]["classification"] == "True"
    assert fv[2]["confidence_score"] == 96


def test_reconcile_updates_markdown_sections_consistently():
    raw_in = _make_raw(
        [{"text": "The Eiffel Tower is located in Paris.", "type": "factual"}],
        [
            {
                "sub_claim_text": "The Eiffel Tower is located in Paris.",
                "sources": [
                    {"url": "https://a", "publisher": "A", "supports": True},
                    {"url": "https://b", "publisher": "B", "supports": True},
                    {"url": "https://c", "publisher": "C", "supports": True},
                ],
            }
        ],
        [
            {"url": "https://a", "publisher": "A", "credibility_score": 1.0},
            {"url": "https://b", "publisher": "B", "credibility_score": 0.95},
            {"url": "https://c", "publisher": "C", "credibility_score": 0.85},
        ],
        [{"sub_claim_text": "The Eiffel Tower is located in Paris.", "contradiction_type": "none"}],
        [{"sub_claim_text": "The Eiffel Tower is located in Paris.", "independent_verdict": "supported"}],
    )
    report_in = (
        "## (2) FINAL VERDICT AND CONFIDENCE SCORE\nFinal Verdict: True | Confidence Score: 100\n\n"
        "## (12) Confidence Score Breakdown\n| Factor | Points | out of a maximum |\n| --- | --- | --- |\n| Source credibility | 38 | 40 |\n"
    )
    raw, rep = reconcile_pipeline_results(raw_in, report_in)
    assert raw["score_confidence"]["confidence_scores"][0]["confidence_score"] == 97
    assert raw["make_final_decision"]["final_verdicts"][0]["confidence_score"] == 97
    assert "Final Verdict: True | Confidence Score: 97" in rep
    assert "| Source credibility | 37 | 40 |" in rep
