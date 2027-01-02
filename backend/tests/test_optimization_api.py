"""M4.6 FastAPI optimization endpoint integration tests."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient


def _request(*, objective="maximize_expected_engagements", constraints=None, candidates=None):
    request_constraints = dict(constraints) if constraints is not None else {
        "total_budget_usd": 4000,
        "min_creators": 1,
        "max_creators": 3,
        "max_risk_score": 1.0,
    }
    request_constraints.setdefault("start_date", "2026-03-01")
    request_constraints.setdefault("end_date", "2026-03-30")
    return {
        "problem": {
            "campaign_id": "api-opt-001",
            "optimization_objective": objective,
            "constraints": request_constraints,
            "candidates": candidates or [
                {
                    "creator_id": "c1", "platform": "instagram",
                    "primary_category": "beauty", "niche": "beauty", "tier": "micro",
                    "estimated_fee_usd": 700, "min_fee_usd": 500,
                    "max_fee_usd": 1500, "avg_views": 12000,
                    "snapshot_captured_at": "2026-02-28T12:00:00Z",
                    "engagement_rate": .06, "trust_score": .9,
                    "brand_safety_score": .9, "audience_authenticity_score": .9,
                },
                {
                    "creator_id": "c2", "platform": "youtube",
                    "primary_category": "beauty", "niche": "beauty", "tier": "mid",
                    "estimated_fee_usd": 900, "min_fee_usd": 600,
                    "max_fee_usd": 1800, "avg_views": 20000,
                    "snapshot_captured_at": "2026-02-28T12:00:00Z",
                    "engagement_rate": .04, "trust_score": .85,
                    "brand_safety_score": .9, "audience_authenticity_score": .85,
                },
                {
                    "creator_id": "c3", "platform": "tiktok",
                    "primary_category": "beauty", "niche": "beauty", "tier": "nano",
                    "estimated_fee_usd": 500, "min_fee_usd": 400,
                    "max_fee_usd": 1000, "avg_views": 8000,
                    "snapshot_captured_at": "2026-02-28T12:00:00Z",
                    "engagement_rate": .08, "trust_score": .9,
                    "brand_safety_score": .95, "audience_authenticity_score": .9,
                },
            ],
            "is_synthetic": True,
            "data_source": "synthetic",
        }
    }


def test_allocate_endpoint_returns_structured_synthetic_result(client: TestClient):
    response = client.post("/api/v1/optimization/allocate", json=_request())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["is_preliminary"] is True
    assert body["prediction_label"] == "predicted_pre_campaign_estimates"
    assert body["result"]["is_synthetic"] is True
    assert body["result"]["data_source"] == "synthetic"
    assert body["result"]["solver_status"] == "OPTIMAL"
    assert body["result"]["allocation_breakdown"]
    assert all(
        item["predicted_engagement_rate"] is not None
        for item in body["result"]["allocation_breakdown"]
    )
    assert body["result"]["summary"]["total_spending_usd"] <= 4000
    assert body["result"]["campaign_risk_assessment"]["is_preliminary"] is True


def test_allocation_route_uses_canonical_m8_predictions_directly() -> None:
    from app.api.v1.optimization import optimize_allocation
    from app.schemas.optimization_api import BudgetOptimizationRequest

    payload = BudgetOptimizationRequest.model_validate(_request())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    response = optimize_allocation(payload, request=request, db=None)

    assert response.result.feasible is True
    assert response.result.allocation_breakdown
    assert all(
        item.predicted_engagement_rate is not None
        for item in response.result.allocation_breakdown
    )


def test_scenario_and_comparison_endpoints_return_expected_shapes(client: TestClient):
    generated = client.post("/api/v1/optimization/scenarios", json=_request())
    assert generated.status_code == 200, generated.text
    scenario_body = generated.json()
    scenarios = scenario_body["result"]
    assert scenario_body["is_preliminary"] is True
    assert scenarios["is_synthetic"] is True
    assert len(scenarios["scenarios"]) == 4
    assert {item["objective"] for item in scenarios["scenarios"][:3]} == {
        "maximize_expected_engagements",
        "maximize_expected_impressions",
        "maximize_engagement_rate",
    }

    compared = client.post(
        "/api/v1/optimization/compare",
        json={"scenarios": scenarios},
    )
    assert compared.status_code == 200, compared.text
    result = compared.json()["result"]
    assert result["is_synthetic"] is True
    assert result["prediction_label"] == "predicted_pre_campaign_estimates"
    assert len(result["objective_rankings"]) == 3
    for ranking in result["objective_rankings"]:
        for ranked_scenario in ranking["ranked_scenarios"]:
            assert set(ranked_scenario) == {"rank", "scenario_name", "value"}
            assert isinstance(ranked_scenario["value"], (int, float))
    assert len(result["metric_comparisons"]) == 4


def test_invalid_constraints_and_infeasible_problem_return_422(client: TestClient):
    invalid = _request(constraints={
        "total_budget_usd": 1000, "min_creators": 3, "max_creators": 2,
    })
    response = client.post("/api/v1/optimization/allocate", json=invalid)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    infeasible = _request(constraints={
        "total_budget_usd": 500, "min_creators": 3, "max_creators": 3,
        "max_risk_score": 1.0,
    })
    response = client.post("/api/v1/optimization/allocate", json=infeasible)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "OPTIMIZATION_INFEASIBLE"
    assert response.json()["error"]["details"]
    assert response.json()["error"]["details"][0]["is_synthetic"] is True
    assert response.json()["error"]["details"][0]["solver_status"] == "INFEASIBLE"


def test_scenarios_preserve_infeasible_diversification_status(client: TestClient):
    response = client.post("/api/v1/optimization/scenarios", json=_request(constraints={
        "total_budget_usd": 1200,
        "min_creators": 2,
        "max_creators": 3,
        "max_risk_score": 1.0,
    }))
    assert response.status_code == 200, response.text
    scenarios = response.json()["result"]["scenarios"]
    diversity = next(item for item in scenarios if item["scenario_name"] == "More diversified creator mix")
    assert diversity["status"] == "INFEASIBLE"
    assert diversity["constraint_validation"]["valid"] is False
    assert diversity["explanation"]


def test_missing_model_artifact_returns_safe_503(app: FastAPI, tmp_path: Path):
    app.state.ml_model_path = tmp_path / "missing-model.joblib"
    with TestClient(app) as local_client:
        response = local_client.post("/api/v1/optimization/allocate", json=_request())
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "MODEL_ARTIFACT_MISSING"
        assert str(tmp_path) not in response.text
        scenarios = local_client.post("/api/v1/optimization/scenarios", json=_request())
        assert scenarios.status_code == 503
        assert scenarios.json()["error"]["code"] == "MODEL_ARTIFACT_MISSING"


def test_solver_error_returns_503(monkeypatch, client: TestClient):
    from app.api.v1 import optimization as optimization_api
    from app.optimization.allocation_service import AllocationSummary, CreatorAllocationPlan

    monkeypatch.setattr(optimization_api, "allocate_campaign", lambda *args, **kwargs: CreatorAllocationPlan(
        campaign_id="api-opt-001", optimization_objective="maximize_expected_engagements",
        feasible=False, allocation_breakdown=[],
        summary=AllocationSummary(selected_creator_count=0, total_spending_usd=0, remaining_budget_usd=4000),
        solver_status="SOLVER_ERROR", warnings=[], is_synthetic=True, data_source="synthetic",
    ))
    response = client.post("/api/v1/optimization/allocate", json=_request())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "OPTIMIZATION_SOLVER_UNAVAILABLE"


def test_openapi_contains_optimization_endpoints(client: TestClient):
    paths = set(client.get("/api/v1/openapi.json").json()["paths"])
    assert "/api/v1/optimization/allocate" in paths
    assert "/api/v1/optimization/scenarios" in paths
    assert "/api/v1/optimization/compare" in paths
