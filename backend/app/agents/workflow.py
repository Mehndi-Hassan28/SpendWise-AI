"""Executable LangGraph campaign analysis workflow and typed node contracts.

Nodes delegate prediction, risk, validation, and allocation logic to existing
M3 and M4 services. Recommendation text is generated deterministically from
those returned results.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from typing import Any, Literal, Protocol, TypedDict

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError
from langgraph.graph import END, START, StateGraph

from app.agents.llm_adapter import (
    CampaignExplanationAdapter,
    CampaignExplanationInput,
    CampaignExplanationOutput,
    GroundedExplanationFact,
    MockCampaignExplanationAdapter,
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


class WorkflowUpdate(TypedDict, total=False):
    """Partial state update returned by a node to a LangGraph StateGraph."""

    status: WorkflowStatus
    warnings: list[str]
    errors: list[str]
    campaign_prediction: CampaignPredictionResponse
    risk_assessment: CampaignRiskResponse
    allocation_plan: CreatorAllocationPlan
    recommendation: RecommendationSummary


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
        "Summarize verified outputs and their caveats deterministically; no LLM call."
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

    warnings = [*state.warnings, *(issue.message for issue in plan.warnings)]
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

    if not risk_data:
        return []
    explanations: list[str] = []
    score = risk_data.get("overall_risk_score")
    level = risk_data.get("overall_risk_level")
    if isinstance(score, (int, float)) and isinstance(level, str):
        explanations.append(f"{label}: risk level {level}, score {score:.3f}.")
    summary = risk_data.get("summary")
    if isinstance(summary, str) and summary:
        explanations.append(f"{label}: {summary}")

    factors = risk_data.get("risk_factors")
    if isinstance(factors, Mapping):
        for name, factor in sorted(factors.items()):
            if isinstance(factor, Mapping):
                explanation = factor.get("explanation")
                if isinstance(explanation, str) and explanation:
                    explanations.append(f"{label} factor {name}: {explanation}")
    return explanations


def build_grounded_recommendation(
    state: CampaignAnalysisState,
) -> RecommendationSummary:
    """Build deterministic explanations from prediction, risk, and M4.3 outputs."""

    plan = state.allocation_plan
    if plan is None or not plan.feasible:
        raise ValueError("A feasible allocation plan is required for recommendations.")

    selected_ids = [item.creator_id for item in plan.allocation_breakdown]
    creator_explanations: list[CreatorPerformanceExplanation] = []
    key_points = [
        f"M4.3 selected {plan.summary.selected_creator_count} creator(s) for the recommended allocation."
    ]
    caveats: list[str] = []
    suggestions: list[str] = []

    for creator in plan.allocation_breakdown:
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
                f"Per-creator performance predictions are unavailable for {creator.creator_id}."
            )
        explanation = f"Creator {creator.creator_id}: " + " ".join(evidence)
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
    campaign_budget = state.request.optimization_problem.constraints.total_budget_usd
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
    allocation_metrics: list[str] = []
    if summary.expected_impressions is not None:
        allocation_metrics.append(f"{summary.expected_impressions:,.0f} expected impressions")
    if summary.expected_engagements is not None:
        allocation_metrics.append(f"{summary.expected_engagements:,.0f} expected engagements")
    if summary.expected_engagement_rate is not None:
        allocation_metrics.append(f"{summary.expected_engagement_rate:.2%} expected engagement rate")
    if allocation_metrics:
        key_points.append(
            "M4.3 expected outcomes for the selected allocation: "
            + ", ".join(allocation_metrics)
            + ". These are predicted outcomes, not actual campaign results."
        )
    else:
        caveats.append("M4.3 returned no aggregate predicted performance metrics for the selected allocation.")

    prediction = state.campaign_prediction
    if prediction is not None:
        values: list[str] = []
        if prediction.expected_impressions is not None:
            values.append(f"{prediction.expected_impressions:,.0f} expected impressions")
        if prediction.expected_engagements is not None:
            values.append(f"{prediction.expected_engagements:,.0f} expected engagements")
        if prediction.expected_engagement_rate is not None:
            values.append(f"{prediction.expected_engagement_rate:.2%} expected engagement rate")
        if values:
            key_points.append(
                "M3.4 campaign-level prediction for the original input creator set: "
                + ", ".join(values)
                + ". This is a prediction, not an actual campaign outcome."
            )
        else:
            caveats.append("M3.4 returned no campaign-level performance metrics.")
        caveats.extend(prediction.warnings)
    else:
        caveats.append("M3.4 campaign prediction is unavailable; no campaign-level estimate is stated.")

    plan_risk = plan.campaign_risk_assessment
    risk_explanations = _risk_explanations("Selected allocation risk", plan_risk)
    state_risk_data = (
        state.risk_assessment.model_dump(mode="json")
        if state.risk_assessment is not None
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

    if prediction is not None and prediction.is_preliminary:
        caveats.append("Model-based performance outputs are preliminary predictions, not actual results.")
    if plan.is_synthetic:
        caveats.append("This workflow result uses synthetic data.")
    caveats.extend(issue.message for issue in plan.warnings)
    caveats = list(dict.fromkeys(caveats))
    suggestions = list(dict.fromkeys(suggestions))
    if not suggestions:
        suggestions.append("No additional change is suggested by the available prediction, risk, and allocation results.")

    is_preliminary = bool(
        (prediction is not None and prediction.is_preliminary)
        or (state.risk_assessment is not None and state.risk_assessment.is_preliminary)
    )
    provenance_parts = ["synthetic data" if plan.is_synthetic else "non-synthetic data"]
    provenance_parts.append("preliminary predictions" if is_preliminary else "prediction status unavailable")
    provenance_parts.append(f"source: {plan.data_source}")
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
        data_source=plan.data_source,
        provenance_label="; ".join(provenance_parts),
    )


def _recommendation_adapter_input(
    recommendation: RecommendationSummary,
) -> CampaignExplanationInput:
    facts: list[GroundedExplanationFact] = []

    def add(category: str, fact_id: str, text: str | None) -> None:
        if text:
            facts.append(
                GroundedExplanationFact(
                    fact_id=fact_id,
                    category=category,  # validated by the adapter input schema
                    text=text,
                )
            )

    for index, explanation in enumerate(recommendation.creator_explanations):
        add("creator_performance", f"creator_{index + 1}", explanation.explanation)
    add("budget", "budget", recommendation.budget_explanation)
    for index, explanation in enumerate(recommendation.risk_explanations):
        add("risk", f"risk_{index + 1}", explanation)
    for index, point in enumerate(recommendation.key_points):
        if point not in {item.explanation for item in recommendation.creator_explanations}:
            if point != recommendation.budget_explanation:
                add("prediction", f"result_{index + 1}", point)
    for index, suggestion in enumerate(recommendation.actionable_suggestions):
        add("suggestion", f"suggestion_{index + 1}", suggestion)
    for index, caveat in enumerate(recommendation.caveats):
        add("caveat", f"caveat_{index + 1}", caveat)
    add("provenance", "provenance", recommendation.provenance_label)
    return CampaignExplanationInput(
        facts=facts,
        provenance_label=recommendation.provenance_label,
    )


def generate_recommendation_node(
    state: CampaignAnalysisState,
    *,
    adapter: CampaignExplanationAdapter | None = None,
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

    active_adapter = adapter or MockCampaignExplanationAdapter()
    try:
        adapter_input = _recommendation_adapter_input(recommendation)
        # Snapshot the allow-list before adapter code runs; an implementation
        # must not be able to mutate the request and smuggle in new text.
        facts_by_id = {fact.fact_id: fact.text for fact in adapter_input.facts}
        adapter_output = CampaignExplanationOutput.model_validate(
            active_adapter.generate(adapter_input)
        )
        unknown_fact_ids = set(adapter_output.selected_fact_ids) - set(facts_by_id)
        if unknown_fact_ids:
            raise ValueError("Adapter referenced facts outside the allowed evidence set.")
        adapter_name = active_adapter.name.strip()
        if not adapter_name:
            raise ValueError("Adapter name is empty.")
        recommendation = recommendation.model_copy(update={
            "adapter_name": adapter_name,
            "adapter_explanations": [
                GroundedRecommendationExplanation(
                    fact_id=fact_id,
                    text=facts_by_id[fact_id],
                )
                for fact_id in adapter_output.selected_fact_ids
            ],
        })
        adapter_warning = None
    except Exception as exc:
        adapter_warning = (
            "Explanation adapter failed validation or execution; deterministic grounded "
            f"recommendations were retained ({type(exc).__name__})."
        )
        recommendation = recommendation.model_copy(update={
            "adapter_name": "deterministic_fallback",
            "adapter_explanations": [],
            "adapter_warning": adapter_warning,
            "caveats": [*recommendation.caveats, adapter_warning],
        })

    warnings = [*state.warnings, *recommendation.caveats]
    if adapter_warning is not None:
        warnings.append(adapter_warning)
    return {
        "status": "completed",
        "recommendation": recommendation,
        "warnings": list(dict.fromkeys(warnings)),
    }


def _graph_node(node: WorkflowNode):
    """Adapt typed Pydantic-state node contracts to LangGraph's state mapping."""

    def invoke(raw_state: CampaignAnalysisState | Mapping[str, Any]) -> WorkflowUpdate:
        state = (
            raw_state
            if isinstance(raw_state, CampaignAnalysisState)
            else CampaignAnalysisState.model_validate(raw_state)
        )
        return node(state)

    return invoke


def _graph_route(raw_state: CampaignAnalysisState | Mapping[str, Any]) -> WorkflowRoute:
    state = (
        raw_state
        if isinstance(raw_state, CampaignAnalysisState)
        else CampaignAnalysisState.model_validate(raw_state)
    )
    return route_after_node(state)


@lru_cache(maxsize=1)
def build_campaign_analysis_graph():
    """Build and cache the executable M5.4 LangGraph campaign workflow."""

    builder = StateGraph(CampaignAnalysisState)
    node_functions: dict[WorkflowNodeName, WorkflowNode] = {
        "validate_campaign_input": validate_campaign_input_node,
        "predict_campaign": predict_campaign_node,
        "assess_campaign_risk": assess_campaign_risk_node,
        "optimize_budget": optimize_budget_node,
        "generate_recommendation": generate_recommendation_node,
    }
    for node_name in EXECUTABLE_NODE_NAMES:
        builder.add_node(node_name, _graph_node(node_functions[node_name]))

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


def execute_campaign_analysis_workflow(
    request: CampaignAnalysisRequest | Mapping[str, Any],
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

    initial_state = CampaignAnalysisState(request=validated_request)
    final_state = build_campaign_analysis_graph().invoke(
        initial_state.model_dump(mode="python")
    )
    return CampaignAnalysisState.model_validate(final_state)
