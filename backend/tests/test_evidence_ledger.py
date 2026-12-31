"""Focused M5-A tests for the immutable Evidence Ledger and semantic fact IDs."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.agents import (
    CampaignExplanationOutput,
    EvidenceEntry,
    EvidenceLedger,
    MAX_LEDGER_ENTRIES,
    StructuredEvidenceItem,
    build_evidence_ledger,
    preserve_entity_id,
    sanitize_identifier,
    sanitize_text,
)
from app.agents.evidence_ledger import (
    PRELIMINARY_CAVEAT_TEXT,
    SYNTHETIC_CAVEAT_TEXT,
)
from app.agents import workflow as workflow_module
from app.agents.workflow import (
    CreatorPerformanceExplanation,
    RecommendationSummary,
    build_grounded_recommendation,
    generate_recommendation_node,
)
from tests.test_workflow import _allocation_plan, _ready_for_allocation


def _sample_recommendation(
    *,
    creator_ids: tuple[str, ...] = ("crt-alpha", "crt-beta"),
    caveats: list[str] | None = None,
    suggestions: list[str] | None = None,
    data_source: str = "synthetic",
    is_synthetic: bool = True,
    is_preliminary: bool = True,
) -> RecommendationSummary:
    creators = [
        CreatorPerformanceExplanation(
            creator_id=cid,
            allocated_budget_usd=500.0,
            budget_allocation_percentage=50.0,
            predicted_impressions=None,
            predicted_engagements=None,
            predicted_engagement_rate=None,
            explanation=(
                f"Creator {cid}: $500.00 allocated (50.00% of campaign budget). "
                "No per-creator predicted performance values were returned."
            ),
        )
        for cid in creator_ids
    ]
    return RecommendationSummary(
        selected_creator_ids=list(creator_ids),
        total_allocated_budget_usd=1000.0,
        remaining_budget_usd=0.0,
        key_points=[
            f"M4.3 selected {len(creator_ids)} creator(s) for the recommended allocation.",
            *[item.explanation for item in creators],
            "M4.3 allocated $1,000.00 of the $1,000.00 campaign budget; $0.00 remains unallocated.",
            "M3.4 campaign-level prediction for the original input creator set: 20,000 expected impressions.",
        ],
        caveats=(
            caveats
            if caveats is not None
            else [
                "Per-creator performance predictions are unavailable for crt-alpha.",
                PRELIMINARY_CAVEAT_TEXT,
                SYNTHETIC_CAVEAT_TEXT,
            ]
        ),
        creator_explanations=creators,
        budget_explanation="M4.3 allocated $1,000.00 of the $1,000.00 campaign budget; $0.00 remains unallocated.",
        risk_explanations=[
            "Selected allocation risk: risk level LOW, score 0.210.",
            "Selected allocation risk factor budget_overrun_risk: Within budget.",
            "Pre-allocation campaign risk: risk level MEDIUM, score 0.450.",
        ],
        actionable_suggestions=(
            suggestions
            if suggestions is not None
            else ["Keep unallocated budget as contingency.", "Review risk factors."]
        ),
        is_preliminary=is_preliminary,
        is_synthetic=is_synthetic,
        data_source=data_source,
        provenance_label=f"synthetic data; preliminary predictions; source: {data_source}",
    )


def test_ledger_and_entries_are_immutable_and_reject_duplicates() -> None:
    ledger = build_evidence_ledger(_sample_recommendation())
    assert isinstance(ledger.entries, tuple)

    with pytest.raises(ValidationError):
        ledger.data_source = "tampered"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        ledger.entries[0].text = "tampered"  # type: ignore[misc]

    # Mutating facts_by_id() snapshot does not affect the ledger.
    snapshot = ledger.facts_by_id()
    first_id = ledger.entries[0].fact_id
    snapshot[first_id] = "mutated"
    assert ledger.get(first_id).text != "mutated"  # type: ignore[union-attr]

    # Duplicate fact_id rejected by validator.
    entry = ledger.entries[0]
    with pytest.raises(ValidationError):
        EvidenceLedger(
            entries=(entry, entry),
            is_synthetic=True,
            is_preliminary=True,
            data_source="synthetic",
            provenance_label="synthetic data",
        )


def test_semantic_fact_ids_are_stable_and_source_tagged() -> None:
    rec_a = _sample_recommendation(
        creator_ids=("crt-alpha", "crt-beta"),
        suggestions=["Suggestion A", "Suggestion B"],
    )
    rec_b = _sample_recommendation(
        creator_ids=("crt-beta", "crt-alpha"),
        suggestions=["Suggestion B", "Suggestion A"],
    )
    ledger_a = build_evidence_ledger(rec_a)
    ledger_b = build_evidence_ledger(rec_b)

    assert ledger_a.get("creator:crt-alpha").text == ledger_b.get("creator:crt-alpha").text  # type: ignore[union-attr]
    assert ledger_a.get("creator:crt-beta").source == "m4_3_allocation"  # type: ignore[union-attr]
    assert ledger_a.get("budget:summary").source == "m4_3_allocation"  # type: ignore[union-attr]
    assert ledger_a.get("allocation:roster_count").source == "m4_3_allocation"  # type: ignore[union-attr]
    assert ledger_a.get("prediction:m3_4_campaign").source == "m3_4_prediction"  # type: ignore[union-attr]
    assert ledger_a.get("risk:allocation:overall").source == "m4_3_risk"  # type: ignore[union-attr]
    assert ledger_a.get("risk:allocation:factor:budget_overrun_risk").entity_id == "budget_overrun_risk"  # type: ignore[union-attr]
    assert ledger_a.get("risk:campaign:overall").source == "m3_5_campaign_risk"  # type: ignore[union-attr]
    assert ledger_a.get("provenance:summary").mandatory is True  # type: ignore[union-attr]
    assert ledger_a.get("caveat:synthetic_data").mandatory is True  # type: ignore[union-attr]
    assert ledger_a.get("caveat:preliminary_predictions").mandatory is True  # type: ignore[union-attr]

    # Suggestions keep identical hash-based IDs regardless of input order.
    sug_a = {e.text: e.fact_id for e in ledger_a.entries if e.category == "suggestion"}
    sug_b = {e.text: e.fact_id for e in ledger_b.entries if e.category == "suggestion"}
    assert sug_a == sug_b


def test_sanitizer_strips_control_zero_width_and_bidi_chars_and_resolves_collisions() -> None:
    dirty = "crt\x00-\nalpha\r\t\u200b\u202e   beta"
    assert "\x00" not in sanitize_text(dirty)
    assert "\n" not in sanitize_text(dirty)
    assert "\u202e" not in sanitize_text(dirty)
    assert sanitize_text("   \x00\u200b  ", fallback="none") == "none"
    assert len(sanitize_text("a" * 3000, max_length=120)) == 120
    assert sanitize_identifier("Creator/One!! \n\x00") == "creator-one"

    # Distinct raw creator IDs that normalize identically must receive distinct unique IDs.
    rec = _sample_recommendation(creator_ids=("Alpha/Beta", "Alpha!Beta"))
    ledger = build_evidence_ledger(rec)
    creator_ids = [e.fact_id for e in ledger.entries if e.category == "creator_performance"]
    assert len(creator_ids) == 2
    assert len(set(creator_ids)) == 2


def test_mandatory_warnings_preserved_even_if_missing_or_omitted_by_adapter() -> None:
    rec = _sample_recommendation(caveats=[], is_synthetic=True, is_preliminary=True)
    ledger = build_evidence_ledger(rec)
    assert ledger.get("caveat:synthetic_data") is not None
    assert ledger.get("caveat:preliminary_predictions") is not None
    assert ledger.get("provenance:summary") is not None

    # Adapter selects only budget:summary — mandatory caveats & provenance must still remain attached.
    class MinimalAdapter:
        name = "minimal_selector"

        def generate(self, request):
            assert any(f.source == "m4_3_allocation" for f in request.facts)
            return CampaignExplanationOutput(selected_fact_ids=["budget:summary"])

    state = _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})
    update = generate_recommendation_node(state, adapter=MinimalAdapter())
    result = update["recommendation"]
    returned_ids = {item.fact_id for item in result.adapter_explanations}
    assert "budget:summary" in returned_ids
    assert "caveat:synthetic_data" in returned_ids
    assert "caveat:preliminary_predictions" in returned_ids
    assert "provenance:summary" in returned_ids
    assert result.evidence_ledger is not None
    assert result.evidence_ledger.is_synthetic is True
    assert result.evidence_ledger.is_preliminary is True
    assert result.evidence_ledger.data_source == "synthetic"
    assert isinstance(result.evidence_ledger.entries[0], EvidenceEntry)


def test_missing_optional_metrics_do_not_invent_values() -> None:
    rec = _sample_recommendation(creator_ids=("crt-sparse",))
    ledger = build_evidence_ledger(rec)
    entry = ledger.get("creator:crt-sparse")
    assert entry is not None
    assert "No per-creator predicted performance values were returned." in entry.text
    assert "impressions:" not in entry.text.lower()
    assert "engagement rate:" not in entry.text.lower()


def test_order_independent_semantic_id_collisions() -> None:
    rec_forward = _sample_recommendation(creator_ids=("Alpha/Beta", "Alpha!Beta"))
    rec_reverse = _sample_recommendation(creator_ids=("Alpha!Beta", "Alpha/Beta"))

    ledger_forward = build_evidence_ledger(rec_forward)
    ledger_reverse = build_evidence_ledger(rec_reverse)

    map_forward = {
        e.entity_id: e.fact_id
        for e in ledger_forward.entries
        if e.category == "creator_performance"
    }
    map_reverse = {
        e.entity_id: e.fact_id
        for e in ledger_reverse.entries
        if e.category == "creator_performance"
    }

    assert len(map_forward) == 2
    assert len(set(map_forward.values())) == 2
    assert map_forward == map_reverse
    # Every colliding member receives a deterministic suffix rather than plain base_id.
    assert all(fid != "creator:alpha-beta" for fid in map_forward.values())


def test_entity_id_preservation_and_no_silent_truncation() -> None:
    raw_id = "Org::Creator__Alpha-1"
    long_id = "Creator_Long_" + ("X" * 160)
    assert preserve_entity_id(raw_id) == raw_id
    assert preserve_entity_id(long_id) == long_id
    assert preserve_entity_id("crt\x00-\n\u202eOK") == "crt-OK"

    rec = _sample_recommendation(creator_ids=(raw_id, long_id))
    ledger = build_evidence_ledger(rec)
    creator_entries = [e for e in ledger.entries if e.category == "creator_performance"]
    entity_ids = {e.entity_id for e in creator_entries}
    assert raw_id in entity_ids
    assert long_id in entity_ids
    # Normalized fact_ids remain safe and bounded while entity_ids remain exact.
    assert all(len(e.fact_id) <= 128 for e in creator_entries)


def test_creator_id_consistency_in_recommendation() -> None:
    dirty_id = "Org::Creator__1\x00\u202e"
    base_state = _ready_for_allocation()
    plan = _allocation_plan()
    updated_breakdown = [
        plan.allocation_breakdown[0].model_copy(update={"creator_id": dirty_id})
    ]
    plan = plan.model_copy(update={"allocation_breakdown": updated_breakdown})
    state = base_state.model_copy(update={"allocation_plan": plan})

    rec = build_grounded_recommendation(state)
    assert rec.selected_creator_ids == [dirty_id]
    assert [item.creator_id for item in rec.creator_explanations] == [dirty_id]
    # Human-readable display text strips unsafe control/bidi chars.
    assert "\x00" not in rec.creator_explanations[0].explanation
    assert "\u202e" not in rec.creator_explanations[0].explanation
    assert "Org::Creator__1" in rec.creator_explanations[0].explanation


def test_evidence_overflow_prioritizes_mandatory_and_optional_entries() -> None:
    many_creators = tuple(f"crt-{i:03d}" for i in range(260))
    many_caveats = [f"Optional caveat #{i}." for i in range(260)]
    rec = _sample_recommendation(
        creator_ids=many_creators,
        caveats=[SYNTHETIC_CAVEAT_TEXT, PRELIMINARY_CAVEAT_TEXT, *many_caveats],
        suggestions=[f"Optional suggestion #{i}." for i in range(50)],
    )
    ledger = build_evidence_ledger(rec)
    assert len(ledger.entries) == MAX_LEDGER_ENTRIES
    # Mandatory provenance, warnings, and truncation notice are preserved.
    assert ledger.get("provenance:summary") is not None
    assert ledger.get("caveat:synthetic_data") is not None
    assert ledger.get("caveat:preliminary_predictions") is not None
    truncation = ledger.get("caveat:evidence_truncated")
    assert truncation is not None
    assert truncation.mandatory is True
    # Higher-priority optional categories survive ahead of optional caveats.
    assert ledger.get("budget:summary") is not None
    assert ledger.get("prediction:m3_4_campaign") is not None
    assert ledger.get("risk:allocation:overall") is not None


def test_mandatory_overflow_raises_and_workflow_falls_back_safely(monkeypatch) -> None:
    rec = _sample_recommendation(caveats=[])
    mandatory_items = [
        StructuredEvidenceItem(
            base_id=f"caveat:mandatory-{i:03d}",
            category="caveat",
            source="workflow_recommendation",
            text=f"Mandatory policy warning #{i}.",
            mandatory=True,
        )
        for i in range(MAX_LEDGER_ENTRIES + 5)
    ]
    with pytest.raises(ValueError, match="Mandatory evidence exceeds"):
        build_evidence_ledger(rec, structured_entries=mandatory_items)

    # Inside generate_recommendation_node, ledger overflow/failure must fall back safely.
    def _explode(*args, **kwargs):
        raise ValueError("Mandatory evidence exceeds the maximum ledger capacity of 500 entries.")

    monkeypatch.setattr(workflow_module, "build_evidence_ledger", _explode)
    state = _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})
    update = generate_recommendation_node(state)
    result = update["recommendation"]
    assert update["status"] == "completed"
    assert result.adapter_name == "deterministic_fallback"
    assert result.adapter_explanations == []
    assert result.evidence_ledger is None
    assert result.adapter_warning is not None
    assert "deterministic grounded recommendations were retained" in result.adapter_warning
    assert any(SYNTHETIC_CAVEAT_TEXT in c for c in result.caveats)
    assert any(PRELIMINARY_CAVEAT_TEXT in c for c in result.caveats)


def test_duplicate_mandatory_caveats_are_deduplicated() -> None:
    rec = _sample_recommendation(
        caveats=[
            SYNTHETIC_CAVEAT_TEXT,
            SYNTHETIC_CAVEAT_TEXT,
            PRELIMINARY_CAVEAT_TEXT,
            PRELIMINARY_CAVEAT_TEXT,
        ],
        is_synthetic=True,
        is_preliminary=True,
    )
    ledger = build_evidence_ledger(rec)
    syn_entries = [e for e in ledger.entries if e.text == SYNTHETIC_CAVEAT_TEXT]
    pre_entries = [e for e in ledger.entries if e.text == PRELIMINARY_CAVEAT_TEXT]
    assert len(syn_entries) == 1
    assert len(pre_entries) == 1
    assert syn_entries[0].fact_id == "caveat:synthetic_data"
    assert pre_entries[0].fact_id == "caveat:preliminary_predictions"


def test_provenance_and_preliminary_consistency_on_state_override() -> None:
    base_state = _ready_for_allocation()
    plan = _allocation_plan().model_copy(
        update={"is_synthetic": True, "data_source": "synthetic_override"}
    )
    pred = base_state.campaign_prediction.model_copy(update={"is_preliminary": True})  # type: ignore[union-attr]
    state = base_state.model_copy(
        update={"allocation_plan": plan, "campaign_prediction": pred}
    )

    stale_rec = _sample_recommendation(
        caveats=[],
        data_source="live_api",
        is_synthetic=False,
        is_preliminary=False,
    ).model_copy(
        update={"provenance_label": "non-synthetic data; prediction status unavailable; source: live_api"}
    )
    ledger = build_evidence_ledger(stale_rec, state)
    assert ledger.is_synthetic is True
    assert ledger.is_preliminary is True
    assert ledger.data_source == "synthetic_override"
    assert ledger.provenance_label == (
        "synthetic data; preliminary predictions; source: synthetic_override"
    )
    assert ledger.get("caveat:synthetic_data") is not None
    assert ledger.get("caveat:preliminary_predictions") is not None
    assert ledger.get("provenance:summary").text == ledger.provenance_label  # type: ignore[union-attr]


def test_structured_entries_bypass_prefix_classification() -> None:
    rec = _sample_recommendation(caveats=[])
    custom_items = [
        StructuredEvidenceItem(
            base_id="risk:custom:volatility",
            category="risk",
            source="m4_3_risk",
            text="Custom wording without standard prefix.",
            entity_id="Engagement_Volatility::v2",
        ),
        StructuredEvidenceItem(
            base_id="prediction:custom:outlook",
            category="prediction",
            source="m3_4_prediction",
            text="Alternative phrasing for projected lift.",
        ),
    ]
    ledger = build_evidence_ledger(rec, structured_entries=custom_items)
    risk_entry = ledger.get("risk:custom:volatility")
    pred_entry = ledger.get("prediction:custom:outlook")
    assert risk_entry is not None
    assert risk_entry.source == "m4_3_risk"
    assert risk_entry.entity_id == "Engagement_Volatility::v2"
    assert pred_entry is not None
    assert pred_entry.source == "m3_4_prediction"
