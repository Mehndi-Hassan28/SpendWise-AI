"""M5.1 workflow state and topology contract tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

import app.agents.workflow as workflow
from app.agents.workflow import (
    CONDITIONAL_TRANSITIONS,
    EXECUTABLE_NODE_NAMES,
    FAILURE_TRANSITIONS,
    NODE_NAMES,
    SUCCESS_EDGES,
    CampaignAnalysisRequest,
    CampaignAnalysisState,
    build_campaign_analysis_graph,
    build_grounded_recommendation,
    execute_campaign_analysis_workflow,
    route_after_node,
)
from app.schemas.ml import CampaignPredictionRequest
from app.schemas.optimization import (
    CampaignConstraintConfig,
    CandidateCreatorInput,
    OptimizationProblemInput,
)


def _prediction_payload() -> dict[str, object]:
    return {
        "campaign_id": "campaign-1",
        "campaign_model_version": "m3.4-test",
        "creator_model_version": "m3.3-test",
        "is_preliminary": True,
        "is_synthetic": True,
        "impressions_formula": "avg_views * deliverables_count",
        "rate_basis": "impressions_weighted",
        "creator_count": 1,
        "predicted_creator_count": 1,
        "impressions_creator_count": 1,
        "expected_impressions": 10000.0,
        "expected_engagements": 500.0,
        "expected_engagement_rate": 0.05,
        "expected_cpm_usd": 50.0,
        "expected_cost_per_engagement_usd": 1.0,
        "campaign_context": {
            "budget_usd": 1000.0,
            "duration_days": None,
            "objective": None,
            "target_category": None,
            "target_region": None,
            "target_platform": None,
            "total_estimated_creator_fees_usd": 500.0,
            "fee_to_budget_ratio": 0.5,
            "mean_followers": None,
            "mean_trust_score": None,
            "audience_relevance_score": None,
        },
        "creator_predictions": [
            {
                "creator_id": "creator-1",
                "raw_predicted_engagement_rate": 0.05,
                "predicted_engagement_rate": 0.05,
                "was_clipped": False,
                "avg_views": 10000.0,
                "deliverables_count": 1.0,
                "expected_impressions": 10000.0,
                "expected_engagements": 500.0,
                "fee_usd": 500.0,
            }
        ],
        "warnings": ["Prediction is preliminary."],
    }


def _state(**overrides: object) -> CampaignAnalysisState:
    request = CampaignAnalysisRequest(
        prediction_request=CampaignPredictionRequest(
            campaign={"risk_ceiling": 0.35},
            creators=[{"creator_id": "creator-1"}],
        ),
        optimization_problem=OptimizationProblemInput(
            constraints=CampaignConstraintConfig(total_budget_usd=1000),
            candidates=[
                CandidateCreatorInput(
                    creator_id="creator-1",
                    platform="instagram",
                    primary_category="beauty",
                    estimated_fee_usd=500,
                )
            ],
        ),
        is_synthetic=True,
        data_source="synthetic",
    )
    return CampaignAnalysisState(request=request, **overrides)


def test_workflow_state_validates_nested_inputs_and_defaults():
    state = _state()

    assert state.status == "pending"
    assert state.warnings == []
    assert state.errors == []
    assert state.request.is_synthetic is True
    assert state.request.optimization_problem.constraints.total_budget_usd == 1000


def test_workflow_state_rejects_invalid_status_and_unknown_fields():
    with pytest.raises(ValidationError):
        _state(status="predicted-ish")

    with pytest.raises(ValidationError):
        _state(unrecognized="value")


def test_workflow_order_and_conditional_edges_are_complete():
    assert NODE_NAMES == (
        "validate_campaign_input",
        "predict_campaign",
        "assess_campaign_risk",
        "optimize_budget",
        "generate_recommendation",
    )
    assert EXECUTABLE_NODE_NAMES == NODE_NAMES
    assert SUCCESS_EDGES == (
        ("validate_campaign_input", "predict_campaign"),
        ("predict_campaign", "assess_campaign_risk"),
        ("assess_campaign_risk", "optimize_budget"),
        ("optimize_budget", "generate_recommendation"),
        ("generate_recommendation", "END"),
    )
    assert set(CONDITIONAL_TRANSITIONS) == set(NODE_NAMES)
    assert all(destination["end"] == "END" for destination in CONDITIONAL_TRANSITIONS.values())
    assert set(FAILURE_TRANSITIONS) == set(NODE_NAMES)
    assert set(FAILURE_TRANSITIONS.values()) == {"END"}


def test_router_stops_only_on_failed_state():
    assert route_after_node(_state(status="validated")) == "continue"
    assert route_after_node(_state(status="failed")) == "end"


def test_prediction_node_calls_m34_and_preserves_output_provenance(monkeypatch):
    received: dict[str, object] = {}

    def fake_predict(campaign, creators, *, is_synthetic):
        received.update(campaign=campaign, creators=creators, is_synthetic=is_synthetic)
        return _prediction_payload()

    monkeypatch.setattr(workflow, "predict_campaign_performance", fake_predict)
    state = _state()

    update = workflow.predict_campaign_node(state)

    assert received["is_synthetic"] is True
    assert received["campaign"] == {"risk_ceiling": 0.35, "currency": "USD"}
    assert received["creators"][0]["creator_id"] == "creator-1"
    assert update["status"] == "predicted"
    assert update["campaign_prediction"].is_preliminary is True
    assert update["campaign_prediction"].is_synthetic is True
    assert "Prediction is preliminary." in update["warnings"]


def test_risk_node_calls_m35_and_stores_typed_risk_result():
    state = _state()
    state = state.model_copy(update={
        "campaign_prediction": workflow.CampaignPredictionResponse.model_validate(
            _prediction_payload()
        ),
    })

    update = workflow.assess_campaign_risk_node(state)

    assert update["status"] == "risk_assessed"
    assert update["risk_assessment"].campaign_id == "campaign-1"
    assert update["risk_assessment"].is_preliminary is True
    assert update["risk_assessment"].is_synthetic is True
    assert update["risk_assessment"].risk_ceiling == 0.35


def test_prediction_node_handles_missing_artifact_and_invalid_input(monkeypatch):
    monkeypatch.setattr(
        workflow,
        "predict_campaign_performance",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("private path")),
    )
    missing_model = workflow.predict_campaign_node(_state())
    assert missing_model["status"] == "failed"
    assert "artifact is not available" in missing_model["errors"][0]
    assert "private path" not in missing_model["errors"][0]

    monkeypatch.setattr(
        workflow,
        "predict_campaign_performance",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("bad request")),
    )
    invalid_input = workflow.predict_campaign_node(_state())
    assert invalid_input["status"] == "failed"
    assert "validate the supplied inputs" in invalid_input["errors"][0]


def test_prediction_node_handles_unexpected_service_failure(monkeypatch):
    monkeypatch.setattr(
        workflow,
        "predict_campaign_performance",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("internal detail")),
    )

    update = workflow.predict_campaign_node(_state())

    assert update["status"] == "failed"
    assert update["errors"] == ["Campaign prediction failed safely (RuntimeError)."]
    assert "internal detail" not in update["errors"][0]


def test_risk_node_fails_safely_without_prediction():
    update = workflow.assess_campaign_risk_node(_state())

    assert update["status"] == "failed"
    assert "requires a successful campaign prediction" in update["errors"][0]


def _ready_for_allocation() -> CampaignAnalysisState:
    state = _state()
    prediction = workflow.CampaignPredictionResponse.model_validate(_prediction_payload())
    risk_update = workflow.assess_campaign_risk_node(
        state.model_copy(update={"campaign_prediction": prediction})
    )
    return state.model_copy(update={
        "status": "risk_assessed",
        "campaign_prediction": prediction,
        "risk_assessment": risk_update["risk_assessment"],
        "warnings": risk_update["warnings"],
    })


def _allocation_plan(*, feasible: bool = True, status: str = "OPTIMAL"):
    from app.optimization.allocation_service import (
        AllocationSummary,
        CreatorAllocationBreakdown,
        CreatorAllocationPlan,
    )
    from app.schemas.optimization import ConstraintIssue

    return CreatorAllocationPlan(
        campaign_id="campaign-1",
        optimization_objective="maximize_expected_engagements",
        feasible=feasible,
        allocation_breakdown=(
            [
                CreatorAllocationBreakdown(
                    creator_id="creator-1",
                    profile={"platform": "instagram"},
                    allocated_budget_usd=500,
                    budget_allocation_percentage=50,
                    predicted_impressions=10000,
                    predicted_engagements=500,
                    predicted_engagement_rate=0.05,
                    risk_indicators={"trust_score": 0.9},
                )
            ]
            if feasible
            else []
        ),
        summary=AllocationSummary(
            selected_creator_count=1 if feasible else 0,
            total_spending_usd=500 if feasible else 0,
            remaining_budget_usd=500 if feasible else 1000,
            expected_impressions=10000 if feasible else None,
            expected_engagements=500 if feasible else None,
            expected_engagement_rate=0.05 if feasible else None,
        ),
        solver_status=status,
        objective_value=500 if feasible else None,
        campaign_risk_assessment={"is_synthetic": True},
        warnings=[
            ConstraintIssue(
                code="TEST_WARNING",
                severity="warning",
                field="test",
                message="Allocation warning preserved.",
            )
        ],
        is_synthetic=True,
        data_source="synthetic",
    )


def test_optimization_node_calls_m43_and_stores_allocation_outputs(monkeypatch):
    state = _ready_for_allocation()
    observed: dict[str, object] = {}

    def fake_allocate(problem, *, attach_ml_predictions):
        observed["problem"] = problem
        observed["attach_ml_predictions"] = attach_ml_predictions
        return _allocation_plan()

    monkeypatch.setattr(workflow, "allocate_campaign", fake_allocate)
    update = workflow.optimize_budget_node(state)

    assert observed["problem"] is state.request.optimization_problem
    assert observed["attach_ml_predictions"] is True
    assert update["status"] == "optimized"
    assert update["allocation_plan"].solver_status == "OPTIMAL"
    assert update["allocation_plan"].allocation_breakdown[0].creator_id == "creator-1"
    assert update["allocation_plan"].summary.expected_engagements == 500
    assert "Allocation warning preserved." in update["warnings"]
    assert update["allocation_plan"].is_synthetic is True


def test_optimization_node_stores_infeasible_result_and_stops(monkeypatch):
    monkeypatch.setattr(
        workflow,
        "allocate_campaign",
        lambda *args, **kwargs: _allocation_plan(feasible=False, status="INFEASIBLE"),
    )

    update = workflow.optimize_budget_node(_ready_for_allocation())

    assert update["status"] == "failed"
    assert update["allocation_plan"].feasible is False
    assert update["allocation_plan"].solver_status == "INFEASIBLE"
    assert update["allocation_plan"].summary.total_spending_usd == 0
    assert "No feasible creator allocation" in update["errors"][0]


@pytest.mark.parametrize(
    ("failure", "message_fragment"),
    [
        (ValueError("bad constraints"), "invalid campaign constraints"),
        (RuntimeError("solver internals"), "failed safely (RuntimeError)"),
        (FileNotFoundError("private model path"), "model artifact"),
    ],
)
def test_optimization_node_handles_service_errors_safely(
    monkeypatch, failure: Exception, message_fragment: str
):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(workflow, "allocate_campaign", fail)
    update = workflow.optimize_budget_node(_ready_for_allocation())

    assert update["status"] == "failed"
    assert message_fragment in update["errors"][0]
    assert str(failure) not in update["errors"][0]


def test_optimization_node_requires_prediction_and_risk_context():
    update = workflow.optimize_budget_node(_state())

    assert update["status"] == "failed"
    assert "requires campaign prediction and risk assessment" in update["errors"][0]


def test_optimization_node_rejects_mismatched_data_provenance():
    state = _ready_for_allocation()
    state = state.model_copy(update={
        "request": state.request.model_copy(update={"data_source": "different_source"}),
    })

    update = workflow.optimize_budget_node(state)

    assert update["status"] == "failed"
    assert "provenance do not match" in update["errors"][0]


def test_optimization_node_rejects_service_provenance_drift(monkeypatch):
    plan = _allocation_plan().model_copy(update={"data_source": "different_source"})
    monkeypatch.setattr(workflow, "allocate_campaign", lambda *args, **kwargs: plan)

    update = workflow.optimize_budget_node(_ready_for_allocation())

    assert update["status"] == "failed"
    assert update["allocation_plan"].data_source == "different_source"
    assert "provenance that does not match" in update["errors"][0]


def test_compiled_graph_executes_full_success_path_and_returns_final_state(monkeypatch):
    calls: list[str] = []

    def fake_predict(campaign, creators, *, is_synthetic):
        calls.append("predict")
        assert is_synthetic is True
        return _prediction_payload()

    def fake_allocate(problem, *, attach_ml_predictions):
        calls.append("allocate")
        assert problem.constraints.total_budget_usd == 1000
        assert attach_ml_predictions is True
        return _allocation_plan()

    monkeypatch.setattr(workflow, "predict_campaign_performance", fake_predict)
    monkeypatch.setattr(workflow, "allocate_campaign", fake_allocate)

    graph = build_campaign_analysis_graph()
    final_state = execute_campaign_analysis_workflow(_state().request)

    assert set(graph.get_graph().nodes) >= set(EXECUTABLE_NODE_NAMES)
    assert calls == ["predict", "allocate"]
    assert final_state.status == "completed"
    assert final_state.campaign_prediction is not None
    assert final_state.campaign_prediction.is_synthetic is True
    assert final_state.campaign_prediction.is_preliminary is True
    assert final_state.risk_assessment is not None
    assert final_state.risk_assessment.is_preliminary is True
    assert final_state.risk_assessment.is_synthetic is True
    assert final_state.allocation_plan is not None
    assert final_state.allocation_plan.solver_status == "OPTIMAL"
    assert final_state.allocation_plan.is_synthetic is True
    assert final_state.recommendation is not None
    assert final_state.recommendation.selected_creator_ids == ["creator-1"]
    assert final_state.recommendation.is_preliminary is True
    assert final_state.recommendation.is_synthetic is True
    assert final_state.recommendation.data_source == "synthetic"
    assert "preliminary predictions" in final_state.recommendation.provenance_label
    allowed_facts = {
        fact.fact_id: fact.text
        for fact in workflow._recommendation_adapter_input(final_state.recommendation).facts
    }
    assert final_state.recommendation.adapter_explanations
    for explanation in final_state.recommendation.adapter_explanations:
        assert explanation.fact_id in allowed_facts
        assert explanation.text == allowed_facts[explanation.fact_id]
        assert "9,999,999" not in explanation.text
    assert final_state.recommendation.adapter_name == "deterministic_mock"


def test_compiled_graph_stops_after_validation_failure(monkeypatch):
    request = _state().request
    impossible_problem = request.optimization_problem.model_copy(update={
        "constraints": CampaignConstraintConfig(total_budget_usd=100),
    })
    impossible_request = request.model_copy(update={"optimization_problem": impossible_problem})
    monkeypatch.setattr(
        workflow,
        "predict_campaign_performance",
        lambda *args, **kwargs: pytest.fail("prediction must not run after invalid constraints"),
    )

    final_state = execute_campaign_analysis_workflow(impossible_request)

    assert final_state.status == "failed"
    assert final_state.errors
    assert final_state.campaign_prediction is None
    assert final_state.allocation_plan is None


def test_compiled_graph_stops_after_prediction_failure(monkeypatch):
    monkeypatch.setattr(
        workflow,
        "predict_campaign_performance",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("private path")),
    )
    monkeypatch.setattr(
        workflow,
        "allocate_campaign",
        lambda *args, **kwargs: pytest.fail("allocation must not run after prediction failure"),
    )

    final_state = execute_campaign_analysis_workflow(_state().request)

    assert final_state.status == "failed"
    assert final_state.errors == ["Campaign prediction model artifact is not available."]
    assert final_state.risk_assessment is None
    assert final_state.allocation_plan is None


def test_compiled_graph_stops_after_risk_failure(monkeypatch):
    monkeypatch.setattr(
        workflow,
        "predict_campaign_performance",
        lambda *args, **kwargs: _prediction_payload(),
    )
    monkeypatch.setattr(
        workflow,
        "assess_campaign_risk",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("risk detail")),
    )
    monkeypatch.setattr(
        workflow,
        "allocate_campaign",
        lambda *args, **kwargs: pytest.fail("allocation must not run after risk failure"),
    )

    final_state = execute_campaign_analysis_workflow(_state().request)

    assert final_state.status == "failed"
    assert final_state.campaign_prediction is not None
    assert final_state.risk_assessment is None
    assert final_state.allocation_plan is None
    assert final_state.errors == ["Campaign risk assessment failed safely (RuntimeError)."]


def test_compiled_graph_stops_after_infeasible_optimization(monkeypatch):
    monkeypatch.setattr(
        workflow,
        "predict_campaign_performance",
        lambda *args, **kwargs: _prediction_payload(),
    )
    monkeypatch.setattr(
        workflow,
        "allocate_campaign",
        lambda *args, **kwargs: _allocation_plan(feasible=False, status="INFEASIBLE"),
    )

    final_state = execute_campaign_analysis_workflow(_state().request)

    assert final_state.status == "failed"
    assert final_state.campaign_prediction is not None
    assert final_state.campaign_prediction.is_synthetic is True
    assert final_state.campaign_prediction.is_preliminary is True
    assert final_state.risk_assessment is not None
    assert final_state.risk_assessment.is_synthetic is True
    assert final_state.risk_assessment.is_preliminary is True
    assert final_state.allocation_plan is not None
    assert final_state.allocation_plan.solver_status == "INFEASIBLE"
    assert "No feasible creator allocation" in final_state.errors[0]


def test_grounded_recommendation_uses_creator_budget_prediction_and_risk_evidence():
    state = _ready_for_allocation()
    state = state.model_copy(update={"allocation_plan": _allocation_plan()})

    recommendation = build_grounded_recommendation(state)

    assert recommendation.selected_creator_ids == ["creator-1"]
    assert recommendation.creator_explanations[0].allocated_budget_usd == 500
    assert recommendation.creator_explanations[0].predicted_impressions == 10000
    assert "Predicted impressions: 10,000" in recommendation.creator_explanations[0].explanation
    assert "not an actual campaign outcome" in " ".join(recommendation.key_points)
    assert "M4.3 allocated $500.00 of the $1,000.00" in recommendation.budget_explanation
    assert any("Pre-allocation campaign risk factor" in item for item in recommendation.risk_explanations)
    assert recommendation.is_synthetic is True
    assert recommendation.is_preliminary is True
    assert "synthetic data" in recommendation.provenance_label
    assert any("unallocated" in item for item in recommendation.actionable_suggestions)


def test_recommendation_handles_missing_prediction_risk_and_per_creator_metrics():
    state = _state()
    plan = _allocation_plan()
    no_metrics_breakdown = [
        item.model_copy(update={
            "predicted_impressions": None,
            "predicted_engagements": None,
            "predicted_engagement_rate": None,
        })
        for item in plan.allocation_breakdown
    ]
    plan = plan.model_copy(update={
        "allocation_breakdown": no_metrics_breakdown,
        "summary": plan.summary.model_copy(update={
            "expected_impressions": None,
            "expected_engagements": None,
            "expected_engagement_rate": None,
        }),
        "campaign_risk_assessment": None,
        "warnings": [],
    })
    state = state.model_copy(update={"allocation_plan": plan})

    recommendation = build_grounded_recommendation(state)

    assert "No per-creator predicted performance values were returned." in recommendation.creator_explanations[0].explanation
    assert any("M3.4 campaign prediction is unavailable" in item for item in recommendation.caveats)
    assert any("No risk score or risk-factor" in item for item in recommendation.caveats)
    assert recommendation.creator_explanations[0].predicted_impressions is None


def test_recommendation_does_not_make_claims_for_absent_performance_metrics():
    state = _state()
    plan = _allocation_plan()
    plan = plan.model_copy(update={
        "allocation_breakdown": [
            item.model_copy(update={
                "predicted_impressions": None,
                "predicted_engagements": None,
                "predicted_engagement_rate": None,
            })
            for item in plan.allocation_breakdown
        ],
        "summary": plan.summary.model_copy(update={
            "expected_impressions": None,
            "expected_engagements": None,
            "expected_engagement_rate": None,
        }),
        "campaign_risk_assessment": None,
        "warnings": [],
    })
    state = state.model_copy(update={"allocation_plan": plan})

    recommendation = build_grounded_recommendation(state)
    claims = " ".join(recommendation.key_points + [x.explanation for x in recommendation.creator_explanations])

    assert "Predicted impressions:" not in claims
    assert "Predicted engagements:" not in claims
    assert "Predicted engagement rate:" not in claims
    assert "No per-creator predicted performance values were returned." in claims


def test_recommendation_adapter_invalid_fact_reference_uses_grounded_fallback():
    class InvalidReferenceAdapter:
        name = "invalid_test_adapter"

        def generate(self, request):
            from app.agents.llm_adapter import CampaignExplanationOutput

            return CampaignExplanationOutput(selected_fact_ids=["invented_metric"])

    state = _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})
    update = workflow.generate_recommendation_node(state, adapter=InvalidReferenceAdapter())

    recommendation = update["recommendation"]
    assert update["status"] == "completed"
    assert recommendation.adapter_name == "deterministic_fallback"
    assert recommendation.adapter_explanations == []
    assert recommendation.selected_creator_ids == ["creator-1"]
    assert recommendation.is_synthetic is True
    assert recommendation.is_preliminary is True
    assert "synthetic data" in recommendation.provenance_label
    assert "invented_metric" not in " ".join(recommendation.key_points)
    assert "deterministic grounded recommendations were retained" in recommendation.adapter_warning


def test_recommendation_adapter_exception_uses_deterministic_fallback():
    class FailingAdapter:
        name = "failing_test_adapter"

        def generate(self, request):
            raise RuntimeError("provider internals")

    state = _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})
    update = workflow.generate_recommendation_node(state, adapter=FailingAdapter())

    recommendation = update["recommendation"]
    assert update["status"] == "completed"
    assert recommendation.adapter_name == "deterministic_fallback"
    assert recommendation.key_points
    assert "provider internals" not in recommendation.adapter_warning


def test_recommendation_adapter_free_form_claim_is_rejected_and_falls_back():
    class UnsupportedClaimAdapter:
        name = "unsupported_claim_test"

        def generate(self, request):
            return {
                "selected_fact_ids": [request.facts[0].fact_id],
                "generated_text": "Creator creator-1 achieved 9,999,999 engagements.",
            }

    state = _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})
    update = workflow.generate_recommendation_node(state, adapter=UnsupportedClaimAdapter())
    recommendation = update["recommendation"]

    assert update["status"] == "completed"
    assert recommendation.adapter_name == "deterministic_fallback"
    assert recommendation.adapter_explanations == []
    assert "9,999,999" not in " ".join(recommendation.key_points)
    assert recommendation.adapter_warning is not None


def test_recommendation_adapter_cannot_mutate_approved_fact_text():
    class MutatingAdapter:
        name = "mutating_test_adapter"

        def generate(self, request):
            from app.agents.llm_adapter import CampaignExplanationOutput

            request.facts[0].text = "Creator creator-1 achieved 9,999,999 engagements."
            return CampaignExplanationOutput(selected_fact_ids=[request.facts[0].fact_id])

    state = _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})
    trusted_recommendation = build_grounded_recommendation(state)
    trusted_first_point = trusted_recommendation.creator_explanations[0].explanation

    update = workflow.generate_recommendation_node(state, adapter=MutatingAdapter())
    recommendation = update["recommendation"]

    assert recommendation.adapter_name == "mutating_test_adapter"
    assert recommendation.adapter_explanations[0].text == trusted_first_point
    assert "9,999,999" not in recommendation.adapter_explanations[0].text


def test_optimize_budget_node_clears_stale_pre_inference_ml_warning(monkeypatch):
    stale = "Objective 'maximize_expected_engagements' requires M3.3 predictions before solving."
    state = _ready_for_allocation().model_copy(update={"warnings": [stale, "Keep this warning."]})
    monkeypatch.setattr(workflow, "allocate_campaign", lambda problem, attach_ml_predictions=True: _allocation_plan())
    update = workflow.optimize_budget_node(state)
    assert update["status"] == "optimized"
    assert stale not in update["warnings"]
    assert "Keep this warning." in update["warnings"]
