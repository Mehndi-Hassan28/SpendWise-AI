"""Provider-independent grounded explanation adapter contract tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.agents.llm_adapter import (
    CampaignExplanationInput,
    CampaignExplanationOutput,
    GroundedExplanationFact,
    MockCampaignExplanationAdapter,
)


def _request() -> CampaignExplanationInput:
    return CampaignExplanationInput(
        facts=[
            GroundedExplanationFact(
                fact_id="budget",
                category="budget",
                text="$250.00 remains unallocated.",
            ),
            GroundedExplanationFact(
                fact_id="risk_1",
                category="risk",
                text="The reported campaign risk level is LOW.",
            ),
        ],
        provenance_label="synthetic data; preliminary predictions; source: fixture",
    )


def test_mock_adapter_is_deterministic_and_returns_only_supplied_fact_ids():
    request = _request()
    adapter = MockCampaignExplanationAdapter()

    first = adapter.generate(request)
    second = adapter.generate(request)

    assert adapter.name == "deterministic_mock"
    assert first == second
    assert first.selected_fact_ids == ["budget", "risk_1"]
    assert set(first.selected_fact_ids) <= {fact.fact_id for fact in request.facts}


def test_structured_contract_rejects_duplicate_facts_and_unstructured_claims():
    with pytest.raises(ValidationError):
        CampaignExplanationOutput(selected_fact_ids=["budget", "budget"])

    with pytest.raises(ValidationError):
        CampaignExplanationOutput.model_validate({
            "selected_fact_ids": ["budget"],
            "generated_metrics": {"impressions": 999999},
        })

    with pytest.raises(ValidationError):
        CampaignExplanationInput(
            facts=[
                GroundedExplanationFact(fact_id="same", category="budget", text="First fact."),
                GroundedExplanationFact(fact_id="same", category="budget", text="Second fact."),
            ],
            provenance_label="fixture",
        )
