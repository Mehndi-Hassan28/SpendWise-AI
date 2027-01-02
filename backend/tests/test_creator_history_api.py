"""Route wiring tests for backend-authoritative creator-history enrichment."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.agents.workflow import CampaignAnalysisRequest
from app.api.v1 import agents, ml, optimization
from app.schemas.ml import (
    CampaignCreatorInput,
    CampaignInput,
    CampaignPredictionRequest,
    CreatorPredictionRequest,
)
from app.schemas.optimization import (
    CampaignConstraintConfig,
    CandidateCreatorInput,
    OptimizationProblemInput,
)
from app.schemas.optimization_api import BudgetOptimizationRequest
from app.ml.creator_model import TARGET_NAME


def _request() -> Request:
    app = SimpleNamespace(state=SimpleNamespace(ml_model_path=None))
    return Request({"type": "http", "app": app, "state": {}})


def _optimization_problem() -> OptimizationProblemInput:
    return OptimizationProblemInput(
        campaign_id="target",
        optimization_objective="maximize_expected_impressions",
        constraints=CampaignConstraintConfig(
            total_budget_usd=1000,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 31),
        ),
        candidates=[CandidateCreatorInput(
            creator_id="creator-history",
            platform="instagram",
            primary_category="beauty",
            niche="beauty",
            tier="micro",
            country_code="US",
            primary_language="en",
            is_active=True,
            estimated_fee_usd=100,
            deliverables_count=1,
        )],
    )


def test_database_unavailable_creator_endpoint_preserves_safe_snapshot_and_response_contract(
    app,
    monkeypatch,
) -> None:
    observed: dict[str, object] = {}

    monkeypatch.setattr(
        ml,
        "_load_model_bundle_safely",
        lambda _request: {"evaluation": {"is_synthetic": True}},
    )

    def predict(features, *, bundle):
        observed.update(features=features, bundle=bundle)
        return {
            "target": TARGET_NAME,
            "predicted_value": 0.12,
            "model_version": "m3.3-test",
            "algorithm": "ridge",
            "prediction_interval_low": 0.08,
            "prediction_interval_high": 0.16,
            "residual_std_error": 0.02,
            "uncertainty_method": "test-interval",
        }

    monkeypatch.setattr(ml, "predict_creator_performance", predict)
    payload = {
        "creator_id": "legacy-creator",
        "as_of_date": "2026-03-01",
        "snapshot_captured_at": "2026-03-01T00:00:00Z",
        "followers": 5000,
        "avg_views": 1000,
        "historical_campaign_count": 17,
    }

    with TestClient(app) as client:
        response = client.post("/api/v1/ml/predict/creator", json=payload)

    assert response.status_code == 200
    assert set(response.json()) == {
        "target",
        "predicted_value",
        "model_version",
        "algorithm",
        "is_preliminary",
        "is_synthetic",
        "prediction_interval_low",
        "prediction_interval_high",
        "residual_std_error",
        "uncertainty_method",
    }
    assert response.json()["target"] == TARGET_NAME
    assert observed["features"]["followers"] == 5000
    assert observed["features"]["avg_views"] == 1000
    assert observed["features"]["historical_campaign_count"] is None


def test_single_creator_route_passes_identity_and_as_of_context(monkeypatch) -> None:
    observed: dict[str, object] = {}

    def enrich(_db, rows, *, target_start, target_campaign_id):
        observed.update(rows=rows, start=target_start, campaign=target_campaign_id)
        return [{**rows[0], "historical_campaign_count": 2}]

    monkeypatch.setattr(ml, "_load_model_bundle_safely", lambda _request: {})
    monkeypatch.setattr(ml, "resolve_campaign_start", lambda *_args, **_kwargs: date(2026, 3, 1))
    monkeypatch.setattr(ml, "safe_enrich_creator_inputs", enrich)
    monkeypatch.setattr(
        ml,
        "predict_creator_performance",
        lambda features, bundle: {
            "target": "campaign_engagement_rate",
            "predicted_value": 0.1,
            "model_version": "test",
        },
    )
    payload = CreatorPredictionRequest(
        creator_id="creator-history",
        campaign_id="target",
        as_of_date=date(2026, 3, 1),
        historical_campaign_count=99,
    )

    ml.predict_creator(payload, _request(), db=object())

    assert observed["start"] == date(2026, 3, 1)
    assert observed["campaign"] == "target"
    assert observed["rows"][0]["creator_id"] == "creator-history"
    assert observed["rows"][0]["historical_campaign_count"] == 99


def test_campaign_prediction_route_enriches_creator_rows_as_of_campaign_start(monkeypatch) -> None:
    observed: dict[str, object] = {}

    def enrich(_db, rows, *, target_start, target_campaign_id):
        observed.update(rows=rows, start=target_start, campaign=target_campaign_id)
        return rows

    monkeypatch.setattr(ml, "_load_model_bundle_safely", lambda _request: {})
    monkeypatch.setattr(ml, "resolve_campaign_start", lambda *_args, **_kwargs: date(2026, 3, 1))
    monkeypatch.setattr(ml, "safe_enrich_creator_inputs", enrich)
    monkeypatch.setattr(ml, "predict_campaign_performance", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(ml, "CampaignPredictionResponse", lambda **values: values)
    payload = CampaignPredictionRequest(
        campaign=CampaignInput(campaign_id="target"),
        creators=[CampaignCreatorInput(creator_id="creator-history", platform="instagram")],
    )

    ml.predict_campaign(payload, _request(), db=object())

    assert observed["start"] == date(2026, 3, 1)
    assert observed["campaign"] == "target"
    assert observed["rows"][0]["creator_id"] == "creator-history"


@pytest.mark.parametrize("route", [optimization.optimize_allocation, optimization.generate_scenarios])
def test_optimizer_routes_enrich_candidates_before_service(monkeypatch, route) -> None:
    observed: list[OptimizationProblemInput] = []

    def enrich(_db, problem):
        observed.append(problem)
        return problem

    monkeypatch.setattr(optimization, "enrich_optimization_problem", enrich)
    monkeypatch.setattr(optimization, "_load_model_bundle_safely", lambda _request: {})
    monkeypatch.setattr(optimization, "allocate_campaign", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError()))
    monkeypatch.setattr(optimization, "generate_alternative_scenarios", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError()))
    payload = BudgetOptimizationRequest(problem=_optimization_problem())

    with pytest.raises(Exception):
        route(payload, _request(), db=object())

    assert observed[0].campaign_id == "target"
    assert observed[0].constraints.start_date == date(2026, 3, 1)
    assert observed[0].candidates[0].creator_id == "creator-history"


def test_agent_route_enriches_prediction_and_optimizer_inputs(monkeypatch) -> None:
    observed: dict[str, object] = {}

    def enrich_creators(_db, rows, *, target_start, target_campaign_id):
        observed.update(creator_rows=rows, start=target_start, campaign=target_campaign_id)
        return rows

    def enrich_problem(_db, problem):
        observed["problem"] = problem
        return problem

    monkeypatch.setattr(agents, "safe_enrich_creator_inputs", enrich_creators)
    monkeypatch.setattr(agents, "enrich_optimization_problem", enrich_problem)
    monkeypatch.setattr(agents, "resolve_campaign_start", lambda *_args, **_kwargs: date(2026, 3, 1))
    monkeypatch.setattr(agents, "execute_campaign_analysis_workflow", lambda *_args, **_kwargs: "workflow-result")
    payload = CampaignAnalysisRequest(
        prediction_request=CampaignPredictionRequest(
            campaign=CampaignInput(campaign_id="target"),
            creators=[CampaignCreatorInput(creator_id="creator-history", platform="instagram")],
        ),
        optimization_problem=_optimization_problem(),
        is_synthetic=True,
        data_source="test",
    )

    assert agents.analyze_campaign(payload, _request(), db=object()) == "workflow-result"
    assert observed["start"] == date(2026, 3, 1)
    assert observed["campaign"] == "target"
    assert observed["creator_rows"][0]["creator_id"] == "creator-history"
    assert observed["problem"].campaign_id == "target"
