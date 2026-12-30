"""HTTP request and response wrappers for M4.6 optimization endpoints."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.optimization.allocation_service import CreatorAllocationPlan
from app.optimization.comparison_service import ScenarioComparisonResult
from app.optimization.scenario_service import AlternativeScenarioSet
from app.schemas.optimization import OptimizationProblemInput


class BudgetOptimizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    problem: OptimizationProblemInput

    @field_validator("problem")
    @classmethod
    def _limit_candidates(cls, value: OptimizationProblemInput) -> OptimizationProblemInput:
        if len(value.candidates) > 200:
            raise ValueError("At most 200 candidate creators are supported per optimization request.")
        return value


class ScenarioComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenarios: AlternativeScenarioSet

    @field_validator("scenarios")
    @classmethod
    def _limit_scenarios(cls, value: AlternativeScenarioSet) -> AlternativeScenarioSet:
        if value.total_campaign_budget_usd <= 0:
            raise ValueError("total_campaign_budget_usd must be greater than zero.")
        if len(value.scenarios) > 50:
            raise ValueError("At most 50 scenarios are supported per comparison request.")
        if any(item.total_spending_usd > value.total_campaign_budget_usd + 1e-6
               for item in (scenario.summary for scenario in value.scenarios)):
            raise ValueError("Scenario allocation exceeds total_campaign_budget_usd.")
        return value


class BudgetOptimizationApiResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: CreatorAllocationPlan
    is_preliminary: bool = True
    prediction_label: str = "predicted_pre_campaign_estimates"


class AlternativeScenarioApiResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: AlternativeScenarioSet
    is_preliminary: bool = True
    prediction_label: str = "predicted_pre_campaign_estimates"


class ScenarioComparisonApiResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: ScenarioComparisonResult
    is_preliminary: bool = True
