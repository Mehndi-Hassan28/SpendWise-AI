"""Executable LangGraph campaign analysis workflow and typed node contracts.

Nodes delegate prediction, risk, validation, and allocation logic to existing
M3 and M4 services. Recommendation text is generated deterministically from
those returned results.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar
from functools import lru_cache
import json
import logging
import math
import time
from typing import Any, Literal, Protocol, TypedDict

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError
from langgraph.graph import END, START, StateGraph

from app.agents.creator_risk import (
    CreatorRiskAssessment,
    CreatorRiskProvider,
    HistoricalCreatorRiskProvider,
    resolve_optional_creator_risk,
)
from app.agents.evidence_ledger import (
    EvidenceLedger,
    PRELIMINARY_CAVEAT_TEXT,
    SYNTHETIC_CAVEAT_TEXT,
    build_evidence_ledger,
    extract_risk_evidence_items,
    format_allocation_metrics_text,
    format_allocation_roster_text,
    format_campaign_prediction_text,
    format_provenance_label,
    sanitize_text,
    strip_control_chars,
)
from app.agents.llm_adapter import (
    AdapterCapacityExhaustedError,
    AdapterConfigurationError,
    AdapterExecutionPolicy,
    AdapterPermanentError,
    CampaignExplanationAdapter,
    CampaignExplanationInput,
    MockCampaignExplanationAdapter,
    default_adapter_registry,
    execute_adapter_with_policy,
    resolve_adapter_policy,
    verify_grounded_adapter_output,
)
from app.ml.campaign_model import predict_campaign_performance
from app.ml.risk_model import assess_campaign_risk
from app.optimization.allocation_service import CreatorAllocationPlan, allocate_campaign
from app.optimization.constraints import validate_optimization_problem
from app.schemas.ml import (
    CampaignPredictionRequest,
    CampaignPredictionResponse,
    CampaignRiskResponse,
)
from app.schemas.optimization import OptimizationProblemInput

logger = logging.getLogger(__name__)

# Explicit tolerance (USD) for cent-level floating-point rounding when checking
# total_budget_usd == total_spending_usd + remaining_budget_usd.
BUDGET_CONSISTENCY_TOLERANCE_USD = 0.01

_WORKFLOW_REQUEST_ID: ContextVar[str | None] = ContextVar(
    "workflow_request_id",
    default=None,
)


def _validate_finite_non_negative(value: float | None, *, label: str) -> None:
    """Reject NaN, infinity, and negative numeric values with a static error."""
    if value is None:
        return
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"Invalid numeric value for {label}.")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{label} must be finite and non-negative.")


def _validate_finite_unit_range(
    value: float | None,
    *,
    label: str,
    upper: float,
) -> None:
    """Reject NaN, infinity, negative, or out-of-range ratios/percentages."""
    if value is None:
        return
    _validate_finite_non_negative(value, label=label)
    if value > upper:
        raise ValueError(f"{label} is outside the valid range.")


def _validate_allocation_plan_numbers(plan: CreatorAllocationPlan) -> float:
    """Validate nested allocation numeric fields and return spending + remaining budget."""
    summary = plan.summary
    if isinstance(summary.selected_creator_count, bool) or summary.selected_creator_count < 0:
        raise ValueError("Allocation summary creator count must be non-negative.")
    _validate_finite_non_negative(
        summary.total_spending_usd,
        label="allocation summary total spending",
    )
    _validate_finite_non_negative(
        summary.remaining_budget_usd,
        label="allocation summary remaining budget",
    )
    _validate_finite_non_negative(
        summary.expected_impressions,
        label="allocation summary expected impressions",
    )
    _validate_finite_non_negative(
        summary.expected_engagements,
        label="allocation summary expected engagements",
    )
    _validate_finite_unit_range(
        summary.expected_engagement_rate,
        label="allocation summary expected engagement rate",
        upper=1.0,
    )
    if plan.objective_value is not None:
        if (
            not isinstance(plan.objective_value, (int, float))
            or isinstance(plan.objective_value, bool)
            or not math.isfinite(plan.objective_value)
        ):
            raise ValueError("Allocation objective value must be finite.")

    for creator in plan.allocation_breakdown:
        _validate_finite_non_negative(
            creator.allocated_budget_usd,
            label="creator allocated budget",
        )
        _validate_finite_unit_range(
            creator.budget_allocation_percentage,
            label="creator budget allocation percentage",
            upper=100.0,
        )
        _validate_finite_non_negative(
            creator.predicted_impressions,
            label="creator predicted impressions",
        )
        _validate_finite_non_negative(
            creator.predicted_engagements,
            label="creator predicted engagements",
        )
        _validate_finite_unit_range(
            creator.predicted_engagement_rate,
            label="creator predicted engagement rate",
            upper=1.0,
        )

    summary_total = summary.total_spending_usd + summary.remaining_budget_usd
    if not math.isfinite(summary_total):
        raise ValueError("Allocation budget totals must be finite.")
    return summary_total


def _log_workflow_event(level: int, event: str, **fields: Any) -> None:
    """Emit a safe, allow-listed structured JSON log line without secrets or payloads."""
    payload: dict[str, Any] = {"event": event}
    for key, value in fields.items():
        if value is None:
            continue
        if isinstance(value, (bool, int, float)):
            payload[key] = value
        else:
            payload[key] = sanitize_text(str(value), max_length=128, fallback="unknown")
    logger.log(level, json.dumps(payload, sort_keys=True, separators=(",", ":")))


def _classify_error_category(errors: list[str], node_name: WorkflowNodeName) -> str:
    """Map node failures to coarse, non-sensitive error categories for structured logs."""
    joined = " ".join(errors).lower()
    if "model artifact" in joined:
        return "model_artifact_missing"
    if "provenance" in joined:
        return "provenance_mismatch"
    if "no feasible" in joined or "infeasible" in joined:
        return "infeasible"
    if "validation" in joined or "invalid" in joined:
        return "validation"
    if "risk" in joined:
        return "risk_assessment"
    if "optimization" in joined or "allocation" in joined:
        return "optimization"
    if node_name == "generate_recommendation":
        return "recommendation"
    return "node_failed"


class NodeTiming(BaseModel):
    """Lightweight execution timing recorded for a single workflow node."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node: WorkflowNodeName
    status: Literal["ok", "failed"]
    duration_ms: float = Field(ge=0)
    error_category: str | None = None


WorkflowStatus = Literal[
    "pending",
    "validated",
    "predicted",
    "risk_assessed",
    "optimized",
    "completed",
    "failed",
]
WorkflowNodeName = Literal[
    "validate_campaign_input",
    "predict_campaign",
    "assess_campaign_risk",
    "optimize_budget",
    "generate_recommendation",
]
WorkflowRoute = Literal["continue", "end"]


class CampaignAnalysisRequest(BaseModel):
    """Validated inputs needed by the M3 prediction and M4 allocation services."""

    model_config = ConfigDict(extra="forbid")

    prediction_request: CampaignPredictionRequest
    optimization_problem: OptimizationProblemInput
    is_synthetic: bool
    data_source: str = Field(min_length=1, max_length=128)


class CreatorPerformanceExplanation(BaseModel):
    """A selected creator's exact M4.3 allocation and available predictions."""

    model_config = ConfigDict(extra="forbid")

    creator_id: str
    allocated_budget_usd: float = Field(ge=0)
    budget_allocation_percentage: float = Field(ge=0)
    predicted_impressions: float | None = Field(default=None, ge=0)
    predicted_engagements: float | None = Field(default=None, ge=0)
    predicted_engagement_rate: float | None = Field(default=None, ge=0, le=1)
    explanation: str


class GroundedRecommendationExplanation(BaseModel):
    """Resolved canonical text paired with its adapter-visible evidence ID."""

    model_config = ConfigDict(extra="forbid")

    fact_id: str
    text: str


class RecommendationSummary(BaseModel):
    """Deterministic summary sourced only from upstream service outputs."""

    model_config = ConfigDict(extra="forbid")

    selected_creator_ids: list[str]
    total_allocated_budget_usd: float = Field(ge=0)
    remaining_budget_usd: float = Field(ge=0)
    key_points: list[str]
    caveats: list[str]
    creator_explanations: list[CreatorPerformanceExplanation] = Field(default_factory=list)
    budget_explanation: str | None = None
    risk_explanations: list[str] = Field(default_factory=list)
    actionable_suggestions: list[str] = Field(default_factory=list)
    is_preliminary: bool = False
    is_synthetic: bool = False
    data_source: str = "unknown"
    provenance_label: str = "Provenance unavailable."
    adapter_name: str = "deterministic_fallback"
    adapter_explanations: list[GroundedRecommendationExplanation] = Field(default_factory=list)
    adapter_warning: str | None = None
    evidence_ledger: EvidenceLedger | None = None
    creator_risk_assessment: CreatorRiskAssessment | None = None


class CampaignExplanationRequest(BaseModel):
    """Pre-computed M3/M4 results submitted to the decoupled explanation endpoint."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    allocation_plan: CreatorAllocationPlan
    campaign_prediction: CampaignPredictionResponse | None = None
    risk_assessment: CampaignRiskResponse | None = None
    creator_risk_assessment: Any | None = None
    total_budget_usd: float | None = Field(default=None, gt=0)
    is_synthetic: bool | None = None
    data_source: str | None = Field(default=None, min_length=1, max_length=128)
    adapter_name: str | None = Field(default=None, min_length=1, max_length=64)


class CampaignExplanationResponse(BaseModel):
    """Structured response returned by the decoupled M5-B explanation endpoint."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["completed", "failed"]
    campaign_id: str | None = None
    is_synthetic: bool
    is_preliminary: bool
    data_source: str
    provenance_label: str
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    recommendation: RecommendationSummary | None = None
    node_timings: list[NodeTiming] = Field(default_factory=list)


class CampaignAnalysisState(BaseModel):
    """Shared, runtime-validated state accepted by all workflow nodes."""

    model_config = ConfigDict(extra="forbid")

    request: CampaignAnalysisRequest
    status: WorkflowStatus = "pending"
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    campaign_prediction: CampaignPredictionResponse | None = None
    risk_assessment: CampaignRiskResponse | None = None
    allocation_plan: CreatorAllocationPlan | None = None
    recommendation: RecommendationSummary | None = None
    node_timings: list[NodeTiming] = Field(default_factory=list)


class WorkflowUpdate(TypedDict, total=False):
    """Partial state update returned by a node to a LangGraph StateGraph."""

    status: WorkflowStatus
    warnings: list[str]
    errors: list[str]
    campaign_prediction: CampaignPredictionResponse
    risk_assessment: CampaignRiskResponse
    allocation_plan: CreatorAllocationPlan
    recommendation: RecommendationSummary
    node_timings: list[NodeTiming]


class WorkflowNode(Protocol):
    """Contract implemented by a synchronous workflow node."""

    def __call__(self, state: CampaignAnalysisState, /) -> WorkflowUpdate:
        """Return only the fields changed by this node."""
        ...


# Named aliases make each integration point explicit to future implementations
# while keeping every node on the same small state/update contract.
CampaignValidationNode = WorkflowNode
CampaignPredictionNode = WorkflowNode
CampaignRiskAssessmentNode = WorkflowNode
BudgetOptimizationNode = WorkflowNode
RecommendationGenerationNode = WorkflowNode


NODE_NAMES: tuple[WorkflowNodeName, ...] = (
    "validate_campaign_input",
    "predict_campaign",
    "assess_campaign_risk",
    "optimize_budget",
    "generate_recommendation",
)

SUCCESS_EDGES: tuple[tuple[WorkflowNodeName, WorkflowNodeName | Literal["END"]], ...] = (
    ("validate_campaign_input", "predict_campaign"),
    ("predict_campaign", "assess_campaign_risk"),
    ("assess_campaign_risk", "optimize_budget"),
    ("optimize_budget", "generate_recommendation"),
    ("generate_recommendation", "END"),
)

EXECUTABLE_NODE_NAMES: tuple[WorkflowNodeName, ...] = NODE_NAMES

# Every non-terminal node branches on state.status. A node reports "failed"
# when it cannot safely produce its output; success advances to the next node.
CONDITIONAL_TRANSITIONS: Mapping[
    WorkflowNodeName, Mapping[WorkflowRoute, WorkflowNodeName | Literal["END"]]
] = {
    "validate_campaign_input": {"continue": "predict_campaign", "end": "END"},
    "predict_campaign": {"continue": "assess_campaign_risk", "end": "END"},
    "assess_campaign_risk": {"continue": "optimize_budget", "end": "END"},
    "optimize_budget": {"continue": "generate_recommendation", "end": "END"},
    "generate_recommendation": {"continue": "END", "end": "END"},
}

FAILURE_TRANSITIONS: Mapping[WorkflowNodeName, Literal["END"]] = {
    node: "END" for node in NODE_NAMES
}

EXPECTED_SUCCESS_STATUS: Mapping[WorkflowNodeName, WorkflowStatus] = {
    "validate_campaign_input": "validated",
    "predict_campaign": "predicted",
    "assess_campaign_risk": "risk_assessed",
    "optimize_budget": "optimized",
    "generate_recommendation": "completed",
}


def route_after_node(state: CampaignAnalysisState) -> WorkflowRoute:
    """Choose the conditional edge after a node has updated shared state."""

    return "end" if state.status == "failed" else "continue"


NODE_RESPONSIBILITIES: Mapping[WorkflowNodeName, str] = {
    "validate_campaign_input": (
        "Validate request inputs and M4.1 problem constraints; do not alter or relax them."
    ),
    "predict_campaign": (
        "Call the existing M3.4 campaign prediction function using the M3.3 model bundle."
    ),
    "assess_campaign_risk": (
        "Call the existing M3.5 risk assessor with the M3.4 prediction and campaign risk ceiling."
    ),
    "optimize_budget": (
        "Call the M4.3 allocation service, which reuses M4.1 validation and M4.2 OR-Tools."
    ),
    "generate_recommendation": (
        "Compute deterministic creator-level risk via HistoricalCreatorRiskProvider and "
        "select grounded evidence via the explanation adapter (deterministic_mock fallback "
        "or configured OpenAI-compatible/Ollama endpoint)."
    ),
}


def validate_campaign_input_node(state: CampaignAnalysisState) -> WorkflowUpdate:
    """Validate the M4.1 optimization problem before any ML inference runs."""

    try:
        report = validate_optimization_problem(
            state.request.optimization_problem,
            attach_ml_predictions=False,
        )
    except ValueError:
        return _failure_update(
            state,
            "Campaign validation rejected invalid optimization inputs.",
        )
    except Exception as exc:
        return _failure_update(
            state,
            f"Campaign validation failed safely ({type(exc).__name__}).",
        )

    warnings = [
        *state.warnings,
        *(issue.message for issue in report.issues if issue.severity == "warning"),
    ]
    errors = [issue.message for issue in report.issues if issue.severity == "error"]
    if not report.is_valid or not report.is_potentially_feasible or errors:
        return {
            "status": "failed",
            "warnings": warnings,
            "errors": [
                *state.errors,
                *(errors or ["Campaign inputs do not satisfy M4.1 validation."]),
            ],
        }

    return {"status": "validated", "warnings": warnings}


def _failure_update(state: CampaignAnalysisState, message: str) -> WorkflowUpdate:
    """Mark a node failure without exposing model paths or internal exceptions."""

    return {
        "status": "failed",
        "errors": [*state.errors, message],
    }


def predict_campaign_node(state: CampaignAnalysisState) -> WorkflowUpdate:
    """Run the existing M3.4 campaign predictor and store its typed output."""

    request = state.request.prediction_request
    campaign = request.campaign.model_dump(mode="json", exclude_none=True)
    creators = [creator.model_dump(exclude_none=True) for creator in request.creators]
    try:
        raw_prediction = predict_campaign_performance(
            campaign,
            creators,
            is_synthetic=state.request.is_synthetic,
        )
        prediction = CampaignPredictionResponse.model_validate(raw_prediction)
    except FileNotFoundError:
        return _failure_update(
            state,
            "Campaign prediction model artifact is not available.",
        )
    except ValueError:
        return _failure_update(
            state,
            "Campaign prediction could not validate the supplied inputs or result.",
        )
    except Exception as exc:
        return _failure_update(
            state,
            f"Campaign prediction failed safely ({type(exc).__name__}).",
        )

    return {
        "status": "predicted",
        "campaign_prediction": prediction,
        "warnings": [*state.warnings, *prediction.warnings],
    }


def assess_campaign_risk_node(state: CampaignAnalysisState) -> WorkflowUpdate:
    """Run the existing M3.5 assessor using the stored M3.4 prediction."""

    prediction = state.campaign_prediction
    if prediction is None:
        return _failure_update(
            state,
            "Campaign risk assessment requires a successful campaign prediction.",
        )

    risk_ceiling = state.request.prediction_request.campaign.risk_ceiling
    try:
        raw_assessment = assess_campaign_risk(
            prediction.model_dump(mode="json"),
            risk_ceiling=risk_ceiling,
        )
        assessment = CampaignRiskResponse.model_validate(raw_assessment)
    except ValueError:
        return _failure_update(
            state,
            "Campaign risk assessment could not validate the prediction or result.",
        )
    except Exception as exc:
        return _failure_update(
            state,
            f"Campaign risk assessment failed safely ({type(exc).__name__}).",
        )

    return {
        "status": "risk_assessed",
        "risk_assessment": assessment,
        "warnings": [*state.warnings, *assessment.warnings],
    }


def optimize_budget_node(state: CampaignAnalysisState) -> WorkflowUpdate:
    """Delegate budget allocation to M4.3 and retain its complete result."""

    prediction = state.campaign_prediction
    risk_assessment = state.risk_assessment
    if prediction is None or risk_assessment is None:
        return _failure_update(
            state,
            "Budget optimization requires campaign prediction and risk assessment results.",
        )

    problem = state.request.optimization_problem
    if (
        prediction.is_synthetic != problem.is_synthetic
        or risk_assessment.is_synthetic != problem.is_synthetic
        or state.request.is_synthetic != problem.is_synthetic
        or state.request.data_source != problem.data_source
    ):
        return _failure_update(
            state,
            "Budget optimization stopped because prediction, risk, and campaign provenance do not match.",
        )

    try:
        # M4.3 owns creator-level predictions and risk assessment for the chosen
        # roster. The earlier M3 outputs remain in shared state for the complete
        # workflow result; they are not substituted for roster-specific data.
        plan = allocate_campaign(problem, attach_ml_predictions=True)
    except ValueError:
        return _failure_update(
            state,
            "Budget optimization rejected invalid campaign constraints or inputs.",
        )
    except FileNotFoundError:
        return _failure_update(
            state,
            "Budget optimization could not access the required prediction model artifact.",
        )
    except Exception as exc:
        return _failure_update(
            state,
            f"Budget optimization failed safely ({type(exc).__name__}).",
        )

    if plan.is_synthetic != problem.is_synthetic or plan.data_source != problem.data_source:
        return {
            "status": "failed",
            "allocation_plan": plan,
            "errors": [
                *state.errors,
                "Budget optimization returned provenance that does not match the campaign inputs.",
            ],
        }

    # Strip the stale pre-inference warning emitted by validate_campaign_input_node
    # once optimize_budget_node executes with ML predictions attached.
    prior_warnings = [
        w
        for w in state.warnings
        if not (
            w.startswith("Objective '")
            and w.endswith("requires M3.3 predictions before solving.")
        )
    ]
    warnings = [*prior_warnings, *(issue.message for issue in plan.warnings)]
    if not plan.feasible:
        if plan.solver_status == "INFEASIBLE":
            message = "No feasible creator allocation satisfies the campaign constraints."
        elif plan.solver_status == "VALIDATION_ERROR":
            message = "M4.1 optimization constraint validation failed."
        elif plan.solver_status == "MISSING_PREDICTIONS":
            message = "Budget optimization could not proceed because required creator predictions are unavailable."
        else:
            message = f"Budget optimization did not produce a feasible plan ({plan.solver_status})."
        return {
            "status": "failed",
            "allocation_plan": plan,
            "warnings": warnings,
            "errors": [*state.errors, message],
        }

    return {
        "status": "optimized",
        "allocation_plan": plan,
        "warnings": warnings,
    }


def _risk_explanations(
    label: str,
    risk_data: Mapping[str, Any] | None,
) -> list[str]:
    """Format only fields returned by an existing risk assessment."""

    items = extract_risk_evidence_items(
        label,
        risk_data,
        prefix="risk:temp",
        source="workflow_recommendation",
    )
    return [item.text for item in items]


def _build_recommendation_from_outputs(
    *,
    plan: CreatorAllocationPlan,
    campaign_budget: float,
    prediction: CampaignPredictionResponse | None,
    risk_assessment: CampaignRiskResponse | None,
) -> RecommendationSummary:
    """Build deterministic recommendation text from already-computed M3/M4 outputs."""
    if not plan.feasible:
        raise ValueError("A feasible allocation plan is required for recommendations.")

    selected_ids = [item.creator_id for item in plan.allocation_breakdown]
    creator_explanations: list[CreatorPerformanceExplanation] = []
    key_points = [
        format_allocation_roster_text(plan.summary.selected_creator_count)
    ]
    caveats: list[str] = []
    suggestions: list[str] = []

    for creator in plan.allocation_breakdown:
        display_creator_id = strip_control_chars(creator.creator_id).strip() or "creator"
        evidence: list[str] = [
            f"${creator.allocated_budget_usd:,.2f} allocated "
            f"({creator.budget_allocation_percentage:.2f}% of campaign budget)."
        ]
        available_metrics = False
        if creator.predicted_impressions is not None:
            evidence.append(f"Predicted impressions: {creator.predicted_impressions:,.0f}.")
            available_metrics = True
        if creator.predicted_engagements is not None:
            evidence.append(f"Predicted engagements: {creator.predicted_engagements:,.0f}.")
            available_metrics = True
        if creator.predicted_engagement_rate is not None:
            evidence.append(
                f"Predicted engagement rate: {creator.predicted_engagement_rate:.2%}."
            )
            available_metrics = True
        if not available_metrics:
            evidence.append("No per-creator predicted performance values were returned.")
            caveats.append(
                f"Per-creator performance predictions are unavailable for {display_creator_id}."
            )
        explanation = f"Creator {display_creator_id}: " + " ".join(evidence)
        creator_explanations.append(
            CreatorPerformanceExplanation(
                creator_id=creator.creator_id,
                allocated_budget_usd=creator.allocated_budget_usd,
                budget_allocation_percentage=creator.budget_allocation_percentage,
                predicted_impressions=creator.predicted_impressions,
                predicted_engagements=creator.predicted_engagements,
                predicted_engagement_rate=creator.predicted_engagement_rate,
                explanation=explanation,
            )
        )
        key_points.append(explanation)

    summary = plan.summary
    budget_explanation = (
        f"M4.3 allocated ${summary.total_spending_usd:,.2f} of the "
        f"${campaign_budget:,.2f} "
        f"campaign budget; ${summary.remaining_budget_usd:,.2f} remains unallocated."
    )
    key_points.append(budget_explanation)
    if summary.remaining_budget_usd > 0:
        suggestions.append(
            f"${summary.remaining_budget_usd:,.2f} remains unallocated under the current constraints; "
            "keep it as contingency or rerun allocation if campaign inputs or constraints change."
        )
    allocation_metrics_text = format_allocation_metrics_text(
        expected_impressions=summary.expected_impressions,
        expected_engagements=summary.expected_engagements,
        expected_engagement_rate=summary.expected_engagement_rate,
    )
    if allocation_metrics_text is not None:
        key_points.append(allocation_metrics_text)
    else:
        caveats.append("M4.3 returned no aggregate predicted performance metrics for the selected allocation.")

    if prediction is not None:
        prediction_text = format_campaign_prediction_text(
            expected_impressions=prediction.expected_impressions,
            expected_engagements=prediction.expected_engagements,
            expected_engagement_rate=prediction.expected_engagement_rate,
        )
        if prediction_text is not None:
            key_points.append(prediction_text)
        else:
            caveats.append("M3.4 returned no campaign-level performance metrics.")
        caveats.extend(prediction.warnings)
    else:
        caveats.append("M3.4 campaign prediction is unavailable; no campaign-level estimate is stated.")

    plan_risk = plan.campaign_risk_assessment
    risk_explanations = _risk_explanations("Selected allocation risk", plan_risk)
    state_risk_data = (
        risk_assessment.model_dump(mode="json")
        if risk_assessment is not None
        else None
    )
    risk_explanations.extend(
        _risk_explanations("Pre-allocation campaign risk", state_risk_data)
    )
    if not risk_explanations:
        caveats.append("No risk score or risk-factor explanation is available.")
    for risk_data in (plan_risk, state_risk_data):
        if not isinstance(risk_data, Mapping):
            continue
        factors = risk_data.get("risk_factors")
        if not isinstance(factors, Mapping):
            continue
        for name, factor in sorted(factors.items()):
            if not isinstance(factor, Mapping):
                continue
            if factor.get("status") == "insufficient_data":
                metric_name = factor.get("metric_name")
                if isinstance(metric_name, str) and metric_name:
                    suggestions.append(
                        f"Provide data for {metric_name} to improve the {name} risk assessment."
                    )

    is_preliminary = bool(
        (prediction is not None and prediction.is_preliminary)
        or (risk_assessment is not None and risk_assessment.is_preliminary)
        or (isinstance(plan_risk, Mapping) and plan_risk.get("is_preliminary") is True)
    )
    if is_preliminary:
        caveats.append(PRELIMINARY_CAVEAT_TEXT)
    if plan.is_synthetic:
        caveats.append(SYNTHETIC_CAVEAT_TEXT)
    caveats.extend(sanitize_text(issue.message, max_length=2000, fallback="") for issue in plan.warnings)
    caveats = [c for c in dict.fromkeys(sanitize_text(c, max_length=2000, fallback="") for c in caveats) if c]
    suggestions = [s for s in dict.fromkeys(sanitize_text(s, max_length=2000, fallback="") for s in suggestions) if s]
    if not suggestions:
        suggestions.append("No additional change is suggested by the available prediction, risk, and allocation results.")

    safe_data_source = sanitize_text(plan.data_source, max_length=128, fallback="unknown")
    provenance_label = format_provenance_label(
        is_synthetic=plan.is_synthetic,
        is_preliminary=is_preliminary,
        data_source=safe_data_source,
    )
    return RecommendationSummary(
        selected_creator_ids=selected_ids,
        total_allocated_budget_usd=summary.total_spending_usd,
        remaining_budget_usd=summary.remaining_budget_usd,
        key_points=key_points,
        caveats=caveats,
        creator_explanations=creator_explanations,
        budget_explanation=budget_explanation,
        risk_explanations=risk_explanations,
        actionable_suggestions=suggestions,
        is_preliminary=is_preliminary,
        is_synthetic=plan.is_synthetic,
        data_source=safe_data_source,
        provenance_label=provenance_label,
    )


def build_grounded_recommendation(
    state: CampaignAnalysisState,
) -> RecommendationSummary:
    """Build deterministic explanations from prediction, risk, and M4.3 outputs."""

    plan = state.allocation_plan
    if plan is None or not plan.feasible:
        raise ValueError("A feasible allocation plan is required for recommendations.")

    return _build_recommendation_from_outputs(
        plan=plan,
        campaign_budget=state.request.optimization_problem.constraints.total_budget_usd,
        prediction=state.campaign_prediction,
        risk_assessment=state.risk_assessment,
    )


def _recommendation_adapter_input(
    recommendation: RecommendationSummary,
    *,
    state: CampaignAnalysisState | None = None,
) -> CampaignExplanationInput:
    if state is None and recommendation.evidence_ledger is not None:
        return recommendation.evidence_ledger.to_adapter_input()
    return build_evidence_ledger(recommendation, state).to_adapter_input()


def _finalize_recommendation_with_adapter(
    recommendation: RecommendationSummary,
    *,
    state: CampaignAnalysisState | None = None,
    allocation_plan: CreatorAllocationPlan | None = None,
    campaign_prediction: CampaignPredictionResponse | None = None,
    risk_assessment: CampaignRiskResponse | None = None,
    creator_risk_assessment: CreatorRiskAssessment | None = None,
    adapter: CampaignExplanationAdapter | None = None,
    adapter_name: str | None = None,
    adapter_policy: AdapterExecutionPolicy | None = None,
    enable_fallback: bool | None = None,
) -> tuple[RecommendationSummary, str | None]:
    """Attach the Evidence Ledger and run the grounded explanation adapter with optional fallback."""
    registry_warning: str | None = None
    effective_policy = adapter_policy if adapter_policy is not None else resolve_adapter_policy()
    from app.core.config import get_settings

    try:
        active_settings = get_settings()
    except Exception:
        active_settings = None

    effective_fallback = (
        bool(enable_fallback)
        if enable_fallback is not None
        else bool(getattr(active_settings, "llm_enable_fallback", True))
    )
    if adapter is not None:
        active_adapter = adapter
    else:
        active_adapter, registry_warning = default_adapter_registry.resolve(
            adapter_name,
            settings=active_settings,
            allow_fallback=effective_fallback,
        )
        if registry_warning is not None:
            _log_workflow_event(
                logging.WARNING,
                "adapter_registry_fallback",
                request_id=_WORKFLOW_REQUEST_ID.get(),
                error_category="adapter_unavailable",
            )

    ledger_stage = "evidence_ledger"
    attempts_used = 0
    try:
        ledger = build_evidence_ledger(
            recommendation,
            state,
            allocation_plan=allocation_plan,
            campaign_prediction=campaign_prediction,
            risk_assessment=risk_assessment,
            creator_risk_assessment=creator_risk_assessment,
        )
        updated_caveats = list(recommendation.caveats)
        for mandatory_id in (
            "caveat:evidence_truncated",
            "caveat:creator_risk_distinction",
            "caveat:creator_risk_preliminary",
        ):
            entry = ledger.get(mandatory_id)
            if entry is not None and entry.text not in updated_caveats:
                updated_caveats.append(entry.text)
        if registry_warning is not None and registry_warning not in updated_caveats:
            updated_caveats.append(registry_warning)
        recommendation = recommendation.model_copy(
            update={
                "evidence_ledger": ledger,
                "creator_risk_assessment": creator_risk_assessment,
                "is_preliminary": ledger.is_preliminary,
                "provenance_label": ledger.provenance_label,
                "caveats": list(dict.fromkeys(updated_caveats)),
            }
        )
        ledger_stage = "adapter"
        adapter_input = ledger.to_adapter_input()
        # Snapshot the allow-list before adapter code runs; an implementation
        # must not be able to mutate the request and smuggle in new text.
        facts_by_id = ledger.facts_by_id()
        raw_output, attempts_used = execute_adapter_with_policy(
            active_adapter,
            adapter_input,
            policy=effective_policy,
        )
        ledger_stage = "grounding_verification"
        ordered_ids = verify_grounded_adapter_output(
            raw_output,
            facts_by_id,
            mandatory_fact_ids=ledger.mandatory_fact_ids(),
        )
        resolved_name = active_adapter.name.strip()
        if not resolved_name:
            raise AdapterPermanentError("Adapter name is empty.")
        recommendation = recommendation.model_copy(update={
            "adapter_name": resolved_name,
            "adapter_explanations": [
                GroundedRecommendationExplanation(
                    fact_id=fact_id,
                    text=facts_by_id[fact_id],
                )
                for fact_id in ordered_ids
            ],
            "adapter_warning": registry_warning,
        })
        return recommendation, registry_warning
    except Exception as exc:
        if not effective_fallback:
            _log_workflow_event(
                logging.ERROR,
                "adapter_fail_closed",
                request_id=_WORKFLOW_REQUEST_ID.get(),
                error_category=ledger_stage,
                error_type=type(exc).__name__,
                attempts=attempts_used,
            )
            raise
        if ledger_stage == "evidence_ledger":
            adapter_warning = (
                "Evidence ledger construction failed; deterministic grounded "
                f"recommendations were retained ({type(exc).__name__})."
            )
            _log_workflow_event(
                logging.WARNING,
                "evidence_ledger_fallback",
                request_id=_WORKFLOW_REQUEST_ID.get(),
                error_category="evidence_ledger",
                error_type=type(exc).__name__,
            )
        elif ledger_stage == "grounding_verification":
            adapter_warning = (
                "Explanation adapter output failed grounding verification; deterministic grounded "
                f"recommendations were retained ({type(exc).__name__})."
            )
            _log_workflow_event(
                logging.WARNING,
                "adapter_grounding_fallback",
                request_id=_WORKFLOW_REQUEST_ID.get(),
                error_category="grounding_verification",
                error_type=type(exc).__name__,
                attempts=attempts_used,
            )
        elif isinstance(exc, TimeoutError):
            adapter_warning = (
                "Explanation adapter timed out; deterministic grounded "
                f"recommendations were retained ({type(exc).__name__})."
            )
            _log_workflow_event(
                logging.WARNING,
                "adapter_timeout_fallback",
                request_id=_WORKFLOW_REQUEST_ID.get(),
                error_category="adapter_timeout",
                error_type=type(exc).__name__,
                attempts=attempts_used,
            )
        elif isinstance(exc, AdapterCapacityExhaustedError):
            adapter_warning = (
                "Explanation adapter capacity is exhausted; deterministic grounded "
                f"recommendations were retained ({type(exc).__name__})."
            )
            _log_workflow_event(
                logging.WARNING,
                "adapter_capacity_fallback",
                request_id=_WORKFLOW_REQUEST_ID.get(),
                error_category="adapter_capacity",
                error_type=type(exc).__name__,
                attempts=attempts_used,
            )
        elif isinstance(exc, AdapterConfigurationError):
            adapter_warning = (
                "Explanation adapter is not configured (missing credentials or provider settings); "
                f"deterministic grounded recommendations were retained ({type(exc).__name__})."
            )
            _log_workflow_event(
                logging.WARNING,
                "adapter_config_fallback",
                request_id=_WORKFLOW_REQUEST_ID.get(),
                error_category="adapter_config",
                error_type=type(exc).__name__,
                attempts=attempts_used,
            )
        else:
            adapter_warning = (
                "Explanation adapter failed validation or execution; deterministic grounded "
                f"recommendations were retained ({type(exc).__name__})."
            )
            _log_workflow_event(
                logging.WARNING,
                "adapter_fallback",
                request_id=_WORKFLOW_REQUEST_ID.get(),
                error_category="adapter",
                error_type=type(exc).__name__,
                attempts=attempts_used,
            )
        recommendation = recommendation.model_copy(update={
            "adapter_name": "deterministic_fallback",
            "adapter_explanations": [],
            "adapter_warning": adapter_warning,
            "caveats": list(dict.fromkeys([*recommendation.caveats, adapter_warning])),
        })
        return recommendation, adapter_warning


def _build_creator_risk_context(state: CampaignAnalysisState) -> dict[str, Any]:
    """Assemble supplied creator metrics and provenance for creator-level risk scoring."""
    return {
        "is_synthetic": state.request.is_synthetic,
        "creators": [
            creator.model_dump(exclude_none=True)
            for creator in state.request.prediction_request.creators
        ],
        "candidates": [
            candidate.model_dump(exclude_none=True)
            for candidate in state.request.optimization_problem.candidates
        ],
    }


def generate_recommendation_node(
    state: CampaignAnalysisState,
    *,
    adapter: CampaignExplanationAdapter | None = None,
    adapter_name: str | None = None,
    adapter_policy: AdapterExecutionPolicy | None = None,
    enable_fallback: bool | None = None,
    creator_risk_assessment: Any = None,
    creator_risk_provider: CreatorRiskProvider | None = None,
) -> WorkflowUpdate:
    """Add adapter-selected, allow-listed explanations with deterministic fallback."""

    try:
        recommendation = build_grounded_recommendation(state)
    except ValueError:
        return _failure_update(
            state,
            "Recommendation generation requires a feasible allocation plan.",
        )
    except Exception as exc:
        return _failure_update(
            state,
            f"Recommendation generation failed safely ({type(exc).__name__}).",
        )

    effective_creator_risk_provider = (
        creator_risk_provider
        if creator_risk_provider is not None or creator_risk_assessment is not None
        else HistoricalCreatorRiskProvider()
    )
    resolved_creator_risk, cr_caveats, cr_error = resolve_optional_creator_risk(
        precomputed=creator_risk_assessment,
        provider=effective_creator_risk_provider,
        creator_ids=recommendation.selected_creator_ids,
        context=_build_creator_risk_context(state),
        expected_is_synthetic=recommendation.is_synthetic,
    )
    if cr_error is not None:
        _log_workflow_event(
            logging.WARNING,
            "creator_risk_skipped",
            request_id=_WORKFLOW_REQUEST_ID.get(),
            error_category=cr_error,
        )
    if cr_caveats:
        recommendation = recommendation.model_copy(
            update={"caveats": list(dict.fromkeys([*recommendation.caveats, *cr_caveats]))}
        )

    recommendation, adapter_warning = _finalize_recommendation_with_adapter(
        recommendation,
        state=state,
        creator_risk_assessment=resolved_creator_risk,
        adapter=adapter,
        adapter_name=adapter_name,
        adapter_policy=adapter_policy,
        enable_fallback=enable_fallback,
    )

    warnings = [*state.warnings, *recommendation.caveats]
    if adapter_warning is not None:
        warnings.append(adapter_warning)
    return {
        "status": "completed",
        "recommendation": recommendation,
        "warnings": list(dict.fromkeys(warnings)),
    }


def explain_campaign_results(
    request: CampaignExplanationRequest | Mapping[str, Any],
    *,
    adapter: CampaignExplanationAdapter | None = None,
    adapter_name: str | None = None,
    adapter_policy: AdapterExecutionPolicy | None = None,
    enable_fallback: bool | None = None,
    creator_risk_provider: CreatorRiskProvider | None = None,
    request_id: str | None = None,
) -> CampaignExplanationResponse:
    """Generate a grounded explanation directly from pre-computed M3/M4 outputs.

    Does not invoke M3 prediction, M3 risk assessment, or M4 optimization.
    """
    started = time.monotonic()

    def _reject(message: str, error_category: str) -> ValueError:
        _log_workflow_event(
            logging.WARNING,
            "explain_rejected",
            request_id=request_id,
            error_category=error_category,
            duration_ms=round((time.monotonic() - started) * 1000.0, 3),
        )
        return ValueError(message)

    try:
        validated = (
            request
            if isinstance(request, CampaignExplanationRequest)
            else CampaignExplanationRequest.model_validate(request)
        )
    except ValidationError as exc:
        raise _reject("Campaign explanation request is invalid.", "validation") from exc

    plan = validated.allocation_plan
    prediction = validated.campaign_prediction
    risk_assessment = validated.risk_assessment

    if validated.is_synthetic is not None and validated.is_synthetic != plan.is_synthetic:
        raise _reject(
            "Provided is_synthetic flag does not match the allocation plan provenance.",
            "provenance_mismatch",
        )
    if validated.data_source is not None and validated.data_source != plan.data_source:
        raise _reject(
            "Provided data_source does not match the allocation plan provenance.",
            "provenance_mismatch",
        )
    if prediction is not None and prediction.is_synthetic != plan.is_synthetic:
        raise _reject(
            "Campaign prediction provenance does not match the allocation plan.",
            "provenance_mismatch",
        )
    if risk_assessment is not None and risk_assessment.is_synthetic != plan.is_synthetic:
        raise _reject(
            "Campaign risk assessment provenance does not match the allocation plan.",
            "provenance_mismatch",
        )

    try:
        summary_total = _validate_allocation_plan_numbers(plan)
        if prediction is not None:
            _validate_finite_non_negative(
                prediction.expected_impressions,
                label="campaign prediction expected impressions",
            )
            _validate_finite_non_negative(
                prediction.expected_engagements,
                label="campaign prediction expected engagements",
            )
            _validate_finite_unit_range(
                prediction.expected_engagement_rate,
                label="campaign prediction expected engagement rate",
                upper=1.0,
            )
        if risk_assessment is not None:
            _validate_finite_unit_range(
                risk_assessment.overall_risk_score,
                label="campaign risk score",
                upper=1.0,
            )
    except ValueError as exc:
        raise _reject(str(exc), "invalid_numeric_value") from exc

    safe_data_source = sanitize_text(plan.data_source, max_length=128, fallback="unknown")
    is_preliminary = bool(
        (prediction is not None and prediction.is_preliminary)
        or (risk_assessment is not None and risk_assessment.is_preliminary)
        or (
            isinstance(plan.campaign_risk_assessment, Mapping)
            and plan.campaign_risk_assessment.get("is_preliminary") is True
        )
    )
    provenance_label = format_provenance_label(
        is_synthetic=plan.is_synthetic,
        is_preliminary=is_preliminary,
        data_source=safe_data_source,
    )

    if not plan.feasible:
        duration_ms = round((time.monotonic() - started) * 1000.0, 3)
        errors = [
            "No feasible allocation plan was supplied; cannot generate a grounded allocation recommendation."
        ]
        errors.extend(
            sanitize_text(issue.message, max_length=2000, fallback="")
            for issue in plan.warnings
            if issue.severity == "error"
        )
        errors = [e for e in dict.fromkeys(errors) if e]
        warnings = [
            sanitize_text(issue.message, max_length=2000, fallback="")
            for issue in plan.warnings
            if issue.severity == "warning"
        ]
        warnings = [w for w in dict.fromkeys(warnings) if w]
        if plan.is_synthetic:
            warnings.append(SYNTHETIC_CAVEAT_TEXT)
        if is_preliminary:
            warnings.append(PRELIMINARY_CAVEAT_TEXT)
        warnings = list(dict.fromkeys(warnings))
        timing = NodeTiming(
            node="generate_recommendation",
            status="failed",
            duration_ms=duration_ms,
            error_category="infeasible",
        )
        _log_workflow_event(
            logging.INFO,
            "explain_failed",
            request_id=request_id,
            workflow_status="failed",
            error_category="infeasible",
            duration_ms=duration_ms,
            is_synthetic=plan.is_synthetic,
            is_preliminary=is_preliminary,
            data_source=safe_data_source,
        )
        return CampaignExplanationResponse(
            status="failed",
            campaign_id=plan.campaign_id,
            is_synthetic=plan.is_synthetic,
            is_preliminary=is_preliminary,
            data_source=safe_data_source,
            provenance_label=provenance_label,
            warnings=warnings,
            errors=errors,
            recommendation=None,
            node_timings=[timing],
        )

    if validated.total_budget_usd is not None:
        if not math.isfinite(validated.total_budget_usd) or validated.total_budget_usd <= 0:
            raise _reject(
                "A positive finite campaign budget is required to explain an allocation plan.",
                "invalid_budget",
            )
        if abs(validated.total_budget_usd - summary_total) > BUDGET_CONSISTENCY_TOLERANCE_USD:
            raise _reject(
                "Provided total_budget_usd does not match the sum of spending and remaining budget.",
                "budget_mismatch",
            )
        campaign_budget = validated.total_budget_usd
    else:
        if not math.isfinite(summary_total) or summary_total <= 0:
            raise _reject(
                "A positive finite campaign budget is required to explain an allocation plan.",
                "invalid_budget",
            )
        campaign_budget = summary_total

    try:
        recommendation = _build_recommendation_from_outputs(
            plan=plan,
            campaign_budget=campaign_budget,
            prediction=prediction,
            risk_assessment=risk_assessment,
        )
    except ValidationError as exc:
        raise _reject(
            "Recommendation output failed validation for the supplied allocation data.",
            "validation",
        ) from exc

    resolved_creator_risk, cr_caveats, cr_error = resolve_optional_creator_risk(
        precomputed=validated.creator_risk_assessment,
        provider=creator_risk_provider,
        creator_ids=recommendation.selected_creator_ids,
        expected_is_synthetic=plan.is_synthetic,
    )
    if cr_error is not None:
        _log_workflow_event(
            logging.WARNING,
            "creator_risk_skipped",
            request_id=request_id,
            error_category=cr_error,
        )
    if cr_caveats:
        recommendation = recommendation.model_copy(
            update={"caveats": list(dict.fromkeys([*recommendation.caveats, *cr_caveats]))}
        )

    request_id_token = _WORKFLOW_REQUEST_ID.set(request_id)
    try:
        recommendation, adapter_warning = _finalize_recommendation_with_adapter(
            recommendation,
            allocation_plan=plan,
            campaign_prediction=prediction,
            risk_assessment=risk_assessment,
            creator_risk_assessment=resolved_creator_risk,
            adapter=adapter,
            adapter_name=adapter_name if adapter_name is not None else validated.adapter_name,
            adapter_policy=adapter_policy,
            enable_fallback=enable_fallback,
        )
    finally:
        _WORKFLOW_REQUEST_ID.reset(request_id_token)
    duration_ms = round((time.monotonic() - started) * 1000.0, 3)
    warnings = list(recommendation.caveats)
    if adapter_warning is not None and adapter_warning not in warnings:
        warnings.append(adapter_warning)
    timing = NodeTiming(
        node="generate_recommendation",
        status="ok",
        duration_ms=duration_ms,
    )
    _log_workflow_event(
        logging.INFO,
        "explain_completed",
        request_id=request_id,
        workflow_status="completed",
        duration_ms=duration_ms,
        is_synthetic=recommendation.is_synthetic,
        is_preliminary=recommendation.is_preliminary,
        data_source=recommendation.data_source,
        adapter_name=recommendation.adapter_name,
    )
    return CampaignExplanationResponse(
        status="completed",
        campaign_id=plan.campaign_id,
        is_synthetic=recommendation.is_synthetic,
        is_preliminary=recommendation.is_preliminary,
        data_source=recommendation.data_source,
        provenance_label=recommendation.provenance_label,
        warnings=list(dict.fromkeys(warnings)),
        errors=[],
        recommendation=recommendation,
        node_timings=[timing],
    )


def _graph_node(node_name: WorkflowNodeName, node: WorkflowNode):
    """Adapt typed Pydantic-state node contracts to LangGraph with safe timings and logging."""

    def invoke(raw_state: CampaignAnalysisState | Mapping[str, Any]) -> WorkflowUpdate:
        state = (
            raw_state
            if isinstance(raw_state, CampaignAnalysisState)
            else CampaignAnalysisState.model_validate(raw_state)
        )
        started = time.monotonic()
        active_request_id = _WORKFLOW_REQUEST_ID.get()
        try:
            update = dict(node(state))
        except Exception as exc:
            duration_ms = round((time.monotonic() - started) * 1000.0, 3)
            _log_workflow_event(
                logging.ERROR,
                "workflow_node_failed",
                request_id=active_request_id,
                node=node_name,
                outcome="failed",
                duration_ms=duration_ms,
                error_category="unexpected",
                error_type=type(exc).__name__,
            )
            raise

        duration_ms = round((time.monotonic() - started) * 1000.0, 3)
        node_status = update.get("status")
        if node_status == "failed":
            error_category = _classify_error_category(
                list(update.get("errors", [])),
                node_name,
            )
            timing = NodeTiming(
                node=node_name,
                status="failed",
                duration_ms=duration_ms,
                error_category=error_category,
            )
            _log_workflow_event(
                logging.INFO,
                "workflow_node_failed",
                request_id=active_request_id,
                node=node_name,
                outcome="failed",
                workflow_status="failed",
                duration_ms=duration_ms,
                error_category=error_category,
            )
        else:
            timing = NodeTiming(
                node=node_name,
                status="ok",
                duration_ms=duration_ms,
            )
            _log_workflow_event(
                logging.INFO,
                "workflow_node_completed",
                request_id=active_request_id,
                node=node_name,
                outcome="ok",
                workflow_status=node_status or state.status,
                duration_ms=duration_ms,
            )
        update["node_timings"] = [*state.node_timings, timing]
        return update  # type: ignore[return-value]

    return invoke


def _graph_route(raw_state: CampaignAnalysisState | Mapping[str, Any]) -> WorkflowRoute:
    state = (
        raw_state
        if isinstance(raw_state, CampaignAnalysisState)
        else CampaignAnalysisState.model_validate(raw_state)
    )
    return route_after_node(state)


def _build_campaign_analysis_graph_uncached(
    *,
    creator_risk_provider: CreatorRiskProvider | None = None,
):
    """Compile the M5.4 LangGraph campaign workflow with an explicit creator-risk provider."""

    active_creator_risk_provider = creator_risk_provider or HistoricalCreatorRiskProvider()

    def _recommend_node(state: CampaignAnalysisState) -> WorkflowUpdate:
        return generate_recommendation_node(
            state,
            creator_risk_provider=active_creator_risk_provider,
        )

    builder = StateGraph(CampaignAnalysisState)
    node_functions: dict[WorkflowNodeName, WorkflowNode] = {
        "validate_campaign_input": validate_campaign_input_node,
        "predict_campaign": predict_campaign_node,
        "assess_campaign_risk": assess_campaign_risk_node,
        "optimize_budget": optimize_budget_node,
        "generate_recommendation": _recommend_node,
    }
    for node_name in EXECUTABLE_NODE_NAMES:
        builder.add_node(node_name, _graph_node(node_name, node_functions[node_name]))

    builder.add_edge(START, "validate_campaign_input")
    for node_name in EXECUTABLE_NODE_NAMES:
        next_edges = CONDITIONAL_TRANSITIONS[node_name]
        builder.add_conditional_edges(
            node_name,
            _graph_route,
            {
                "continue": END if next_edges["continue"] == "END" else next_edges["continue"],
                "end": END,
            },
        )
    return builder.compile()


@lru_cache(maxsize=1)
def _build_default_campaign_analysis_graph():
    return _build_campaign_analysis_graph_uncached(
        creator_risk_provider=HistoricalCreatorRiskProvider()
    )


def build_campaign_analysis_graph(
    *,
    creator_risk_provider: CreatorRiskProvider | None = None,
):
    """Build and cache the executable M5.4 LangGraph campaign workflow.

    Defaults to ``HistoricalCreatorRiskProvider`` so creator-level risk evidence
    is computed deterministically without external paid APIs.
    """
    if creator_risk_provider is None:
        return _build_default_campaign_analysis_graph()
    return _build_campaign_analysis_graph_uncached(
        creator_risk_provider=creator_risk_provider
    )


def execute_campaign_analysis_workflow(
    request: CampaignAnalysisRequest | Mapping[str, Any],
    *,
    request_id: str | None = None,
) -> CampaignAnalysisState:
    """Execute campaign validation, prediction, risk, and budget allocation."""

    try:
        validated_request = (
            request
            if isinstance(request, CampaignAnalysisRequest)
            else CampaignAnalysisRequest.model_validate(request)
        )
    except ValidationError as exc:
        raise ValueError("Campaign analysis request is invalid.") from exc

    started = time.monotonic()
    _log_workflow_event(
        logging.INFO,
        "workflow_started",
        request_id=request_id,
        is_synthetic=validated_request.is_synthetic,
        data_source=validated_request.data_source,
    )
    initial_state = CampaignAnalysisState(request=validated_request)
    request_id_token = _WORKFLOW_REQUEST_ID.set(request_id)
    try:
        final_state = build_campaign_analysis_graph().invoke(
            initial_state.model_dump(mode="python")
        )
        validated_state = CampaignAnalysisState.model_validate(final_state)
    except Exception as exc:
        duration_ms = round((time.monotonic() - started) * 1000.0, 3)
        _log_workflow_event(
            logging.ERROR,
            "workflow_failed",
            request_id=request_id,
            workflow_status="failed",
            duration_ms=duration_ms,
            error_category="unexpected",
            error_type=type(exc).__name__,
        )
        raise
    finally:
        _WORKFLOW_REQUEST_ID.reset(request_id_token)

    duration_ms = round((time.monotonic() - started) * 1000.0, 3)
    if validated_state.status == "failed":
        _log_workflow_event(
            logging.INFO,
            "workflow_failed",
            request_id=request_id,
            workflow_status=validated_state.status,
            duration_ms=duration_ms,
            error_category=(
                validated_state.node_timings[-1].error_category
                if validated_state.node_timings
                else "node_failed"
            ),
            is_synthetic=validated_request.is_synthetic,
            data_source=validated_request.data_source,
        )
    else:
        _log_workflow_event(
            logging.INFO,
            "workflow_completed",
            request_id=request_id,
            workflow_status=validated_state.status,
            duration_ms=duration_ms,
            node_count=len(validated_state.node_timings),
            is_synthetic=validated_request.is_synthetic,
            data_source=validated_request.data_source,
        )
    return validated_state
