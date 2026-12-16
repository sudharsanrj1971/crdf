"""Deterministic confidence scoring and final decision rules for CRDF.

Replaces fragile LLM arithmetic with exact Python computation and ensures
sub-claim scores, breakdown tables, final verdicts, and report headers agree.
"""

from __future__ import annotations

import re
from typing import Any


_MEDIA_KEYWORDS = (
    "photo",
    "photograph",
    "image",
    "picture",
    "video",
    "clip",
    "footage",
    "screenshot",
    "attached",
    "shown",
    "depict",
    "this is an authentic",
)

_AUTHENTIC_KEYWORDS = ("authentic", "unedited", "unaltered", "genuine", "real photo", "original photo")


def _norm(text: str) -> str:
    return " ".join((text or "").lower().strip().split())


def _find_matching_item(items: list[dict[str, Any]], sub_claim_text: str, key: str = "sub_claim_text") -> dict[str, Any] | None:
    target = _norm(sub_claim_text)
    for item in items:
        if _norm(item.get(key, "")) == target:
            return item
    # Fallback substring / token overlap match for slight LLM rephrasing
    t_words = set(target.split())
    best_item = None
    best_overlap = 0.0
    for item in items:
        cand = _norm(item.get(key, ""))
        c_words = set(cand.split())
        if not t_words or not c_words:
            continue
        overlap = len(t_words & c_words) / len(t_words | c_words)
        if overlap > best_overlap and overlap >= 0.55:
            best_overlap = overlap
            best_item = item
    return best_item


def _extract_media_flags(
    multimodal_results: dict[str, Any] | None = None,
    multimodal_summary_text: str = "",
) -> dict[str, Any]:
    """Return normalized manipulation/content-match flags across attached image/video."""
    flags = {
        "has_media": False,
        "appears_manipulated": False,
        "matches_claim": "undetermined",
        "reasons": [],
    }
    if isinstance(multimodal_results, dict):
        for key, has_key in (("image_analysis", "has_image"), ("video_analysis", "has_video")):
            block = multimodal_results.get(key) or {}
            if block.get(has_key):
                flags["has_media"] = True
                mc = block.get("manipulation_check") or {}
                cc = block.get("content_match_check") or {}
                if mc.get("appears_manipulated") is True:
                    flags["appears_manipulated"] = True
                    if mc.get("reasoning"):
                        flags["reasons"].append(f"{key} manipulated: {mc['reasoning']}")
                if cc.get("matches_claim") is False:
                    flags["matches_claim"] = False
                    if cc.get("reasoning"):
                        flags["reasons"].append(f"{key} mismatch: {cc['reasoning']}")
                elif cc.get("matches_claim") is True and flags["matches_claim"] != False:
                    flags["matches_claim"] = True
        return flags

    if multimodal_summary_text:
        if "appears_manipulated=" in multimodal_summary_text or "matches_claim=" in multimodal_summary_text:
            flags["has_media"] = True
            if re.search(r"appears_manipulated\s*=\s*True", multimodal_summary_text, re.I):
                flags["appears_manipulated"] = True
                flags["reasons"].append("Attached media reported appears_manipulated=True.")
            if re.search(r"matches_claim\s*=\s*False", multimodal_summary_text, re.I):
                flags["matches_claim"] = False
                flags["reasons"].append("Attached media reported matches_claim=False.")
            elif re.search(r"matches_claim\s*=\s*True", multimodal_summary_text, re.I) and flags["matches_claim"] != False:
                flags["matches_claim"] = True
    return flags


def _is_media_subclaim(sub_claim_text: str, total_factual_subclaims: int) -> bool:
    low = sub_claim_text.lower()
    if any(kw in low for kw in _MEDIA_KEYWORDS):
        return True
    return total_factual_subclaims == 1


def compute_deterministic_scores_and_verdicts(
    raw_pipeline_data: dict[str, Any],
    multimodal_results: dict[str, Any] | None = None,
    multimodal_summary_text: str = "",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute deterministic confidence_scores and final_verdicts from upstream raw outputs.

    Returns (confidence_scores, final_verdicts, component_rows) where component_rows holds
    the exact numeric factor breakdown used for report Section 12 and PDF Chart 3.
    """
    sub_claims = (raw_pipeline_data.get("decompose_claim_into_subclaims") or {}).get("sub_claims") or []
    evidence_list = (raw_pipeline_data.get("collect_evidence_for_subclaims") or {}).get("evidence") or []
    cred_scores_list = (raw_pipeline_data.get("score_source_credibility") or {}).get("scores") or []
    contradictions_list = (raw_pipeline_data.get("detect_contradictions") or {}).get("contradictions") or []
    verdicts_list = (raw_pipeline_data.get("cross_verify_independently") or {}).get("verdicts") or []

    cred_by_url: dict[str, float] = {}
    cred_by_pub: dict[str, float] = {}
    for row in cred_scores_list:
        val = row.get("credibility_score")
        if isinstance(val, (int, float)):
            clamped = max(0.0, min(1.0, float(val)))
            if row.get("url"):
                cred_by_url[str(row["url"]).strip()] = clamped
            if row.get("publisher"):
                cred_by_pub[_norm(str(row["publisher"]))] = clamped

    media_flags = _extract_media_flags(multimodal_results, multimodal_summary_text)
    factual_count = sum(1 for sc in sub_claims if sc.get("type", "factual") != "opinion_prediction")

    confidence_scores: list[dict[str, Any]] = []
    final_verdicts: list[dict[str, Any]] = []
    component_rows: list[dict[str, Any]] = []

    for sc in sub_claims:
        sc_text = str(sc.get("text", "")).strip()
        sc_type = str(sc.get("type", "factual")).strip()

        if sc_type == "opinion_prediction":
            final_verdicts.append(
                {
                    "sub_claim_text": sc_text,
                    "classification": "Unverifiable",
                    "confidence_score": 0,
                    "reasoning": "Rule (1): Sub-claim is an opinion or prediction rather than an empirical factual claim.",
                }
            )
            continue

        ev_item = _find_matching_item(evidence_list, sc_text) or {}
        sources = ev_item.get("sources") or []
        ct_item = _find_matching_item(contradictions_list, sc_text) or {}
        contradiction_type = str(ct_item.get("contradiction_type", "none") or "none").strip()
        cv_item = _find_matching_item(verdicts_list, sc_text) or {}
        independent_verdict = str(cv_item.get("independent_verdict", "ambiguous") or "ambiguous").strip().lower()

        if not sources:
            cred_pts = 0.0
            contra_pts = 0.0
            cross_pts = 0.0
            raw_total = 0.0
            score = 0
            capped = False
            breakdown = (
                "Source credibility: 0/40 (no sources) + Contradiction absence: 0/35 + "
                "Cross-verification agreement: 0/25 = 0"
            )
        else:
            src_creds = []
            supporting = 0
            opposing = 0
            for s in sources:
                u = str(s.get("url", "")).strip()
                p = _norm(str(s.get("publisher", "")))
                c = cred_by_url.get(u, cred_by_pub.get(p, 0.4))
                src_creds.append(c)
                if s.get("supports") is True:
                    supporting += 1
                elif s.get("supports") is False:
                    opposing += 1

            avg_cred = sum(src_creds) / len(src_creds)
            cred_pts = round(avg_cred * 40.0, 2)

            if contradiction_type in ("none", "temporal_difference"):
                contra_pts = 35.0
            else:
                contra_pts = 0.0

            if supporting > opposing:
                ev_dir = "supported"
            elif opposing > supporting:
                ev_dir = "contradicted"
            else:
                ev_dir = "ambiguous"

            if independent_verdict in ("supported", "contradicted") and independent_verdict == ev_dir:
                cross_pts = 25.0
            else:
                cross_pts = 0.0

            raw_total = cred_pts + contra_pts + cross_pts
            un_capped = min(100, max(0, round(raw_total)))
            # Keep integer components exact so cred_int + contra_int + cross_int == un_capped
            cred_int = un_capped - int(contra_pts) - int(cross_pts)
            capped = False
            score = un_capped
            if independent_verdict == "ambiguous" and score > 65:
                score = 65
                capped = True

            cap_note = f" -> capped at 65 (ambiguous)" if capped else ""
            breakdown = (
                f"Source credibility: {cred_int}/40 (avg {avg_cred:.3f}*40={cred_pts:.2f}) + "
                f"Absence of contradictions: {int(contra_pts)}/35 ({contradiction_type}) + "
                f"Cross-verification agreement: {int(cross_pts)}/25 ({independent_verdict}) = "
                f"{raw_total:.2f} -> {un_capped}{cap_note}"
            )
            component_rows.append(
                {
                    "sub_claim_text": sc_text,
                    "credibility_pts": cred_int,
                    "contradiction_pts": int(contra_pts),
                    "cross_verification_pts": int(cross_pts),
                    "total_score": score,
                    "capped": capped,
                }
            )

        confidence_scores.append(
            {
                "sub_claim_text": sc_text,
                "confidence_score": score,
                "breakdown": breakdown,
                "capped_for_ambiguity": capped,
            }
        )

        # Ordered decision rules (strict priority):
        # 1. opinion_prediction handled above
        # 2. Media manipulation / mismatch downgrade on media-affected sub-claims
        if media_flags["has_media"] and _is_media_subclaim(sc_text, factual_count):
            if media_flags["appears_manipulated"]:
                low = sc_text.lower()
                is_auth_claim = any(k in low for k in _AUTHENTIC_KEYWORDS)
                cls = "False" if is_auth_claim else "Misleading"
                reason_detail = "; ".join(media_flags["reasons"]) or "attached media appears manipulated"
                final_verdicts.append(
                    {
                        "sub_claim_text": sc_text,
                        "classification": cls,
                        "confidence_score": score,
                        "reasoning": f"Rule (2 - Media): Downgraded to {cls} because {reason_detail}.",
                    }
                )
                continue
            if media_flags["matches_claim"] is False:
                low = sc_text.lower()
                cls = "False" if ("shows" in low or "depicts" in low) else "Misleading"
                reason_detail = "; ".join(media_flags["reasons"]) or "attached media does not match claim"
                final_verdicts.append(
                    {
                        "sub_claim_text": sc_text,
                        "classification": cls,
                        "confidence_score": score,
                        "reasoning": f"Rule (2 - Media): Downgraded to {cls} because {reason_detail}.",
                    }
                )
                continue

        # 3. Contradicted claims MUST be checked BEFORE the <20 low-confidence catch-all
        if independent_verdict == "contradicted":
            final_verdicts.append(
                {
                    "sub_claim_text": sc_text,
                    "classification": "False",
                    "confidence_score": score,
                    "reasoning": (
                        f"Rule (3): Independent cross-verification found the sub-claim is contradicted "
                        f"by collected evidence (contradiction_type={contradiction_type})."
                    ),
                }
            )
            continue

        # 4. Empty evidence or very low confidence catch-all
        if not sources or score < 20:
            final_verdicts.append(
                {
                    "sub_claim_text": sc_text,
                    "classification": "Requires More Evidence",
                    "confidence_score": score,
                    "reasoning": "Rule (4): Evidence was empty or confidence score is below 20.",
                }
            )
            continue

        # 5. Contradictory evidence (full without contradicted verdict, or partial)
        if contradiction_type in ("full_contradiction", "partial_contradiction"):
            final_verdicts.append(
                {
                    "sub_claim_text": sc_text,
                    "classification": "Partially True",
                    "confidence_score": score,
                    "reasoning": f"Rule (5): Evidence shows {contradiction_type} across sources.",
                }
            )
            continue

        # 6. Supported with high confidence
        if independent_verdict == "supported" and score >= 70:
            final_verdicts.append(
                {
                    "sub_claim_text": sc_text,
                    "classification": "True",
                    "confidence_score": score,
                    "reasoning": "Rule (6): Independent verdict is supported and confidence_score >= 70.",
                }
            )
            continue

        # 7. Fallback
        final_verdicts.append(
            {
                "sub_claim_text": sc_text,
                "classification": "Requires More Evidence",
                "confidence_score": score,
                "reasoning": f"Rule (7): Insufficient certainty (independent_verdict={independent_verdict}, score={score}).",
            }
        )

    return confidence_scores, final_verdicts, component_rows


def summarize_overall_verdict(final_verdicts: list[dict[str, Any]]) -> tuple[str, int]:
    """Compute a consistent overall verdict label and score across sub-claims."""
    if not final_verdicts:
        return "Requires More Evidence", 0
    if len(final_verdicts) == 1:
        v = final_verdicts[0]
        return str(v["classification"]), int(v["confidence_score"])

    classes = [str(v["classification"]) for v in final_verdicts]
    scores = [int(v["confidence_score"]) for v in final_verdicts]
    unique_classes = list(dict.fromkeys(classes))
    if len(unique_classes) == 1:
        return unique_classes[0], round(sum(scores) / len(scores))

    # If any factual sub-claim is False while others differ, label Mixed with counts
    counts = ", ".join(f"{classes.count(c)} {c}" for c in unique_classes)
    # Use minimum score for conservative aggregate or mean of scored sub-claims
    non_opinion_scores = [
        int(v["confidence_score"])
        for v in final_verdicts
        if v.get("classification") != "Unverifiable"
    ]
    agg_score = round(sum(non_opinion_scores) / len(non_opinion_scores)) if non_opinion_scores else 0
    if "False" in unique_classes:
        return f"False / Mixed ({counts})", agg_score
    return f"Mixed ({counts})", agg_score


def reconcile_pipeline_results(
    raw_pipeline_data: dict[str, Any],
    report_md: str | None,
    multimodal_results: dict[str, Any] | None = None,
    multimodal_summary_text: str = "",
) -> tuple[dict[str, Any], str | None]:
    """Overwrite LLM confidence/decision outputs with deterministic values and sync the report."""
    if not raw_pipeline_data or not (raw_pipeline_data.get("decompose_claim_into_subclaims") or {}).get("sub_claims"):
        return raw_pipeline_data, report_md

    conf_scores, final_verdicts, comp_rows = compute_deterministic_scores_and_verdicts(
        raw_pipeline_data,
        multimodal_results=multimodal_results,
        multimodal_summary_text=multimodal_summary_text,
    )
    raw_pipeline_data["score_confidence"] = {"confidence_scores": conf_scores}
    raw_pipeline_data["make_final_decision"] = {"final_verdicts": final_verdicts}
    raw_pipeline_data["_deterministic_components"] = comp_rows

    if not report_md:
        return raw_pipeline_data, report_md

    overall_verdict, overall_score = summarize_overall_verdict(final_verdicts)
    new_verdict_line = f"Final Verdict: {overall_verdict} | Confidence Score: {overall_score}"

    # Replace Section (2) body up to next ## heading (handles AND / & / missing heading)
    sec2_pattern = re.compile(
        r"(##\s*(?:\(?2\)?\.?\s*)?FINAL VERDICT\s*(?:(?:AND|&)\s*CONFIDENCE(?:\s*SCORE)?)?[^\n]*\n)(.*?)(?=\n##\s|\Z)",
        re.IGNORECASE | re.DOTALL,
    )
    if sec2_pattern.search(report_md):
        report_md = sec2_pattern.sub(rf"\g<1>{new_verdict_line}\n", report_md, count=1)
    else:
        inline_v_pat = re.compile(r"\*{0,2}FINAL VERDICT:?\*{0,2}[^\n]*\|\s*\*{0,2}CONFIDENCE SCORES?:?\*{0,2}[^\n]*", re.I)
        if inline_v_pat.search(report_md):
            report_md = inline_v_pat.sub(new_verdict_line, report_md, count=1)

    # Replace Section (12) Confidence Score Breakdown table with deterministic values
    if comp_rows:
        agg_contra = round(sum(r["contradiction_pts"] for r in comp_rows) / len(comp_rows))
        agg_cross = round(sum(r["cross_verification_pts"] for r in comp_rows) / len(comp_rows))
        if any(r["capped"] for r in comp_rows):
            agg_cred = round(sum(r["credibility_pts"] for r in comp_rows) / len(comp_rows))
        else:
            agg_cred = max(0, min(40, overall_score - agg_contra - agg_cross))
        table_md = (
            "| Factor | Points | out of a maximum |\n"
            "| :--- | :--- | :--- |\n"
            f"| Source credibility | {agg_cred} | 40 |\n"
            f"| Absence of contradictions | {agg_contra} | 35 |\n"
            f"| Cross-verification agreement | {agg_cross} | 25 |\n"
        )
        sec12_pattern = re.compile(
            r"(##\s*(?:\(?12\)?\.?\s*)?Confidence Score Breakdown[^\n]*\n)(.*?)(?=\n##\s|\Z)",
            re.IGNORECASE | re.DOTALL,
        )
        if sec12_pattern.search(report_md):
            report_md = sec12_pattern.sub(rf"\g<1>{table_md}", report_md, count=1)

    return raw_pipeline_data, report_md
