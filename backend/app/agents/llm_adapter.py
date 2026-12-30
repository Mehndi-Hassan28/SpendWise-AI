"""Provider-neutral, grounded explanation adapter contracts and mock adapter.

Adapters select references to supplied facts. They do not create facts or
return free-form claims, so workflow metrics and risk results remain sourced
from the existing M3/M4 outputs.
"""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


ExplanationFactCategory = Literal[
    "creator_performance",
    "budget",
    "risk",
    "prediction",
    "suggestion",
    "caveat",
    "provenance",
]


class GroundedExplanationFact(BaseModel):
    """One canonical claim already supported by workflow output data."""

    model_config = ConfigDict(extra="forbid")

    fact_id: str = Field(min_length=1, max_length=128)
    category: ExplanationFactCategory
    text: str = Field(min_length=1, max_length=2000)


class CampaignExplanationInput(BaseModel):
    """Complete approved evidence set available to an explanation adapter."""

    model_config = ConfigDict(extra="forbid")

    facts: list[GroundedExplanationFact] = Field(min_length=1, max_length=500)
    provenance_label: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def _require_unique_fact_ids(self) -> "CampaignExplanationInput":
        ids = [fact.fact_id for fact in self.facts]
        if len(ids) != len(set(ids)):
            raise ValueError("Explanation fact_id values must be unique.")
        return self


class CampaignExplanationOutput(BaseModel):
    """Structured adapter response restricted to references to supplied facts."""

    model_config = ConfigDict(extra="forbid")

    selected_fact_ids: list[str] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _require_unique_selected_ids(self) -> "CampaignExplanationOutput":
        if len(self.selected_fact_ids) != len(set(self.selected_fact_ids)):
            raise ValueError("selected_fact_ids must not contain duplicates.")
        return self


class CampaignExplanationAdapter(Protocol):
    """Replaceable synchronous adapter for selecting grounded explanations."""

    name: str

    def generate(self, request: CampaignExplanationInput) -> CampaignExplanationOutput:
        """Return references to facts in ``request``; never add new claims."""
        ...


class MockCampaignExplanationAdapter:
    """Stable local adapter that returns all supplied fact IDs in source order."""

    name = "deterministic_mock"

    def generate(self, request: CampaignExplanationInput) -> CampaignExplanationOutput:
        return CampaignExplanationOutput(
            selected_fact_ids=[fact.fact_id for fact in request.facts]
        )
