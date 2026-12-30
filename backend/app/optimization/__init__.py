"""Campaign budget optimization definitions, validation, and OR-Tools engine."""

from app.optimization.engine import CreatorAllocation, OptimizationResult, optimize_campaign
from app.optimization.allocation_service import (
    AllocationSummary,
    CreatorAllocationBreakdown,
    CreatorAllocationPlan,
    allocate_campaign,
)
from app.optimization.scenario_service import (
    AllocationScenario,
    AlternativeScenarioSet,
    generate_alternative_scenarios,
)
from app.optimization.comparison_service import (
    ObjectiveScenarioRanking,
    ScenarioComparisonResult,
    ScenarioMetricComparison,
    compare_alternative_scenarios,
)

__all__ = [
    "AllocationSummary",
    "AllocationScenario",
    "AlternativeScenarioSet",
    "CreatorAllocation",
    "CreatorAllocationBreakdown",
    "CreatorAllocationPlan",
    "ObjectiveScenarioRanking",
    "OptimizationResult",
    "ScenarioComparisonResult",
    "ScenarioMetricComparison",
    "allocate_campaign",
    "compare_alternative_scenarios",
    "generate_alternative_scenarios",
    "optimize_campaign",
]
