"""Focused M5-B tests for safe structured logging, node timings, and /agents/explain."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401
from app.agents import workflow as workflow_module
from app.agents.evidence_ledger import PRELIMINARY_CAVEAT_TEXT, SYNTHETIC_CAVEAT_TEXT
from app.api.v1 import agents as agents_api
from app.core.config import Settings
from app.core.rate_limit import rate_limiter
from app.db.base import Base
from app.db.dependencies import get_db
from app.main import create_app
from app.schemas.optimization import ConstraintIssue
from tests.test_workflow import (
    _allocation_plan,
    _prediction_payload,
    _ready_for_allocation,
    _state,
)


@pytest.fixture(autouse=True)
def _reset_limits():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def _explain_payload(
    *,
    feasible: bool = True,
    include_prediction: bool = True,
    include_risk: bool = True,
    include_budget: bool = True,
    is_synthetic: bool = True,
    data_source: str = "synthetic",
) -> dict:
    plan = _allocation_plan(feasible=feasible).model_copy(
        update={"is_synthetic": is_synthetic, "data_source": data_source}
    )
    if not feasible:
        plan = plan.model_copy(
            update={
                "warnings": [
                    ConstraintIssue(
                        code="INFEASIBLE",
                        severity="error",
                        field="constraints.total_budget_usd",
                        message="Budget cannot satisfy minimum creator fee.",
                    )
                ]
            }
        )
    ready = _ready_for_allocation()
    payload: dict = {"allocation_plan": plan.model_dump(mode="json")}
    if include_prediction:
        assert ready.campaign_prediction is not None
        payload["campaign_prediction"] = ready.campaign_prediction.model_copy(
            update={"is_synthetic": is_synthetic}
        ).model_dump(mode="json")
    if include_risk:
        assert ready.risk_assessment is not None
        payload["risk_assessment"] = ready.risk_assessment.model_copy(
            update={"is_synthetic": is_synthetic}
        ).model_dump(mode="json")
    if include_budget:
        payload["total_budget_usd"] = 1000.0
    return payload


def test_explain_endpoint_success_and_does_not_rerun_m3_or_m4(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _explain_payload()

    def _forbidden(*args, **kwargs):
        raise AssertionError("M3/M4 must never be invoked by /api/v1/agents/explain.")

    monkeypatch.setattr(workflow_module, "predict_campaign_performance", _forbidden)
    monkeypatch.setattr(workflow_module, "assess_campaign_risk", _forbidden)
    monkeypatch.setattr(workflow_module, "allocate_campaign", _forbidden)

    resp = client.post("/api/v1/agents/explain", json=payload)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "completed"
    assert body["errors"] == []
    assert body["is_synthetic"] is True
    assert body["is_preliminary"] is True
    assert body["data_source"] == "synthetic"
    assert "synthetic data" in body["provenance_label"]
    assert "preliminary predictions" in body["provenance_label"]

    rec = body["recommendation"]
    assert rec is not None
    assert rec["evidence_ledger"] is not None
    assert rec["evidence_ledger"]["is_synthetic"] is True
    assert rec["evidence_ledger"]["is_preliminary"] is True
    assert SYNTHETIC_CAVEAT_TEXT in rec["caveats"]
    assert PRELIMINARY_CAVEAT_TEXT in rec["caveats"]
    fact_ids = {entry["fact_id"] for entry in rec["evidence_ledger"]["entries"]}
    assert "provenance:summary" in fact_ids
    assert "caveat:synthetic_data" in fact_ids
    assert "caveat:preliminary_predictions" in fact_ids
    assert "budget:summary" in fact_ids

    timings = body["node_timings"]
    assert len(timings) == 1
    assert timings[0]["node"] == "generate_recommendation"
    assert timings[0]["status"] == "ok"
    assert timings[0]["duration_ms"] >= 0


def test_explain_endpoint_handles_missing_optional_fields(client: TestClient) -> None:
    payload = _explain_payload(
        include_prediction=False,
        include_risk=False,
        include_budget=False,
    )
    payload["allocation_plan"]["campaign_risk_assessment"] = None
    payload["allocation_plan"]["allocation_breakdown"][0]["predicted_impressions"] = None
    payload["allocation_plan"]["allocation_breakdown"][0]["predicted_engagements"] = None
    payload["allocation_plan"]["allocation_breakdown"][0]["predicted_engagement_rate"] = None
    payload["allocation_plan"]["summary"]["expected_impressions"] = None
    payload["allocation_plan"]["summary"]["expected_engagements"] = None
    payload["allocation_plan"]["summary"]["expected_engagement_rate"] = None

    resp = client.post("/api/v1/agents/explain", json=payload)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "completed"
    caveats = " ".join(body["recommendation"]["caveats"])
    assert "M3.4 campaign prediction is unavailable" in caveats
    assert "No risk score or risk-factor explanation is available" in caveats
    assert "No per-creator predicted performance values were returned." in body["recommendation"]["creator_explanations"][0]["explanation"]


def test_explain_endpoint_invalid_incomplete_and_provenance_mismatch(client: TestClient) -> None:
    # Missing required allocation_plan -> 422.
    assert client.post("/api/v1/agents/explain", json={}).status_code == 422
    # Unknown extra field -> 422.
    bad = _explain_payload()
    bad["unexpected_field"] = "nope"
    assert client.post("/api/v1/agents/explain", json=bad).status_code == 422

    # Contradictory is_synthetic flag -> 400.
    mismatch_flag = _explain_payload(is_synthetic=True)
    mismatch_flag["is_synthetic"] = False
    r1 = client.post("/api/v1/agents/explain", json=mismatch_flag)
    assert r1.status_code == 400
    assert r1.json()["error"]["code"] == "BAD_REQUEST"

    # Contradictory prediction provenance -> 400.
    mismatch_pred = _explain_payload(is_synthetic=True)
    mismatch_pred["campaign_prediction"]["is_synthetic"] = False
    r2 = client.post("/api/v1/agents/explain", json=mismatch_pred)
    assert r2.status_code == 400

    # Contradictory data_source -> 400.
    mismatch_src = _explain_payload(data_source="synthetic")
    mismatch_src["data_source"] = "live_api"
    r3 = client.post("/api/v1/agents/explain", json=mismatch_src)
    assert r3.status_code == 400


def test_explain_endpoint_infeasible_plan_returns_safe_failed_response(client: TestClient) -> None:
    resp = client.post("/api/v1/agents/explain", json=_explain_payload(feasible=False))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "failed"
    assert body["recommendation"] is None
    assert len(body["errors"]) >= 1
    assert SYNTHETIC_CAVEAT_TEXT in body["warnings"]
    assert body["node_timings"][0]["status"] == "failed"
    assert body["node_timings"][0]["error_category"] == "infeasible"


def test_explain_endpoint_auth_and_rate_limit(tmp_path: Path) -> None:
    db_path = tmp_path / f"explain_auth_{uuid4().hex[:6]}.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, class_=Session, autoflush=False, autocommit=False, expire_on_commit=False)
    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            log_level="WARNING",
            app_secret_key="x" * 40,
            api_auth_enabled=True,
            compute_rate_limit_per_minute=1,
        )
    )

    def _override_db():
        s = sf()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            # Unauthenticated -> 401.
            assert client.post("/api/v1/agents/explain", json=_explain_payload()).status_code == 401

            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "explain@brand.test",
                    "full_name": "Explain User",
                    "password": "StrongPassword123!",
                    "brand_name": "Explain Brand",
                },
            ).json()
            hdr = {"Authorization": f"Bearer {reg['access_token']}"}
            assert client.post("/api/v1/agents/explain", json=_explain_payload(), headers=hdr).status_code == 200
            limited = client.post("/api/v1/agents/explain", json=_explain_payload(), headers=hdr)
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "RATE_LIMITED"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_workflow_node_timings_and_safe_structured_logs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ready = _ready_for_allocation()
    req = _state().request
    secret_token = "sk-SUPERSECRET-TOKEN-999"
    secret_path = "/var/private/models/secret_v1.joblib"

    def _fake_predict(*args, **kwargs):
        return _prediction_payload()

    def _fake_risk(*args, **kwargs):
        assert ready.risk_assessment is not None
        return ready.risk_assessment.model_dump(mode="json")

    def _fake_allocate(*args, **kwargs):
        return _allocation_plan()

    monkeypatch.setattr(workflow_module, "predict_campaign_performance", _fake_predict)
    monkeypatch.setattr(workflow_module, "assess_campaign_risk", _fake_risk)
    monkeypatch.setattr(workflow_module, "allocate_campaign", _fake_allocate)

    with caplog.at_level(logging.INFO, logger=workflow_module.__name__):
        state = workflow_module.execute_campaign_analysis_workflow(req, request_id="req-m5b-1")

    assert state.status == "completed"
    assert [t.node for t in state.node_timings] == [
        "validate_campaign_input",
        "predict_campaign",
        "assess_campaign_risk",
        "optimize_budget",
        "generate_recommendation",
    ]
    assert all(t.status == "ok" and t.duration_ms >= 0 for t in state.node_timings)

    parsed = [json.loads(r.getMessage()) for r in caplog.records if r.name == workflow_module.__name__]
    events = {p["event"] for p in parsed}
    assert "workflow_started" in events
    assert "workflow_node_completed" in events
    assert "workflow_completed" in events
    node_logs = [p for p in parsed if p["event"] == "workflow_node_completed"]
    assert len(node_logs) == 5
    assert all(p.get("request_id") == "req-m5b-1" for p in node_logs)

    # Failure logs must never leak exception messages containing secrets or filesystem paths.
    caplog.clear()

    def _boom_predict(*args, **kwargs):
        raise RuntimeError(f"failed loading {secret_path} with key {secret_token}")

    monkeypatch.setattr(workflow_module, "predict_campaign_performance", _boom_predict)
    with caplog.at_level(logging.INFO, logger=workflow_module.__name__):
        failed = workflow_module.execute_campaign_analysis_workflow(req, request_id="req-m5b-2")

    assert failed.status == "failed"
    assert failed.node_timings[-1].node == "predict_campaign"
    assert failed.node_timings[-1].status == "failed"
    assert failed.node_timings[-1].duration_ms >= 0
    failed_parsed = [json.loads(r.getMessage()) for r in caplog.records if r.name == workflow_module.__name__]
    failed_node_logs = [p for p in failed_parsed if p["event"] == "workflow_node_failed"]
    assert len(failed_node_logs) == 1
    assert failed_node_logs[0].get("request_id") == "req-m5b-2"

    all_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert secret_token not in all_logs
    assert secret_path not in all_logs
    assert "Bearer" not in all_logs


def test_explain_endpoint_unexpected_error_logs_safely(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_path = "/srv/secrets/internal_key.pem"
    secret_token = "tok-PRIVATE-VALUE-123"

    def _explode(*args, **kwargs):
        raise RuntimeError(f"Cannot read {secret_path} token={secret_token}")

    monkeypatch.setattr(agents_api, "explain_campaign_results", _explode)
    with caplog.at_level(logging.ERROR, logger=agents_api.__name__):
        resp = client.post("/api/v1/agents/explain", json=_explain_payload())

    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "AGENT_EXPLAIN_UNAVAILABLE"
    all_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert secret_path not in all_logs
    assert secret_token not in all_logs
    payload = json.loads(caplog.records[-1].getMessage())
    assert payload["event"] == "agent_endpoint_failed"
    assert payload["error_type"] == "RuntimeError"
    assert payload["endpoint"] == "/agents/explain"


def test_explain_rejects_negative_allocation_values_and_logs_safely(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    bad_spend = _explain_payload()
    bad_spend["allocation_plan"]["summary"]["total_spending_usd"] = -100.0
    bad_spend["allocation_plan"]["summary"]["remaining_budget_usd"] = 1100.0
    with caplog.at_level(logging.WARNING, logger=workflow_module.__name__):
        r1 = client.post("/api/v1/agents/explain", json=bad_spend)
    assert r1.status_code == 400
    assert r1.json()["error"]["code"] == "BAD_REQUEST"
    assert "input_value" not in r1.text.lower()
    assert "-100" not in r1.text
    rejected = [json.loads(r.getMessage()) for r in caplog.records if r.name == workflow_module.__name__]
    assert any(
        item["event"] == "explain_rejected" and item["error_category"] == "invalid_numeric_value"
        for item in rejected
    )

    bad_creator = _explain_payload()
    bad_creator["allocation_plan"]["allocation_breakdown"][0]["allocated_budget_usd"] = -25.0
    r2 = client.post("/api/v1/agents/explain", json=bad_creator)
    assert r2.status_code == 400
    assert "-25" not in r2.text

    bad_pct = _explain_payload()
    bad_pct["allocation_plan"]["allocation_breakdown"][0]["budget_allocation_percentage"] = 150.0
    r3 = client.post("/api/v1/agents/explain", json=bad_pct)
    assert r3.status_code == 400
    assert "150" not in r3.text

    bad_impr = _explain_payload()
    bad_impr["allocation_plan"]["allocation_breakdown"][0]["predicted_impressions"] = -1.0
    r4 = client.post("/api/v1/agents/explain", json=bad_impr)
    assert r4.status_code == 400


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_explain_rejects_nan_and_infinity_in_nested_allocation_fields(
    bad_value: float,
) -> None:
    plan = _allocation_plan()
    bad_summary = plan.summary.model_copy(update={"total_spending_usd": bad_value})
    bad_plan = plan.model_copy(update={"summary": bad_summary})
    with pytest.raises(ValueError, match="finite"):
        workflow_module.explain_campaign_results(
            {"allocation_plan": bad_plan, "total_budget_usd": 1000.0},
            request_id="req-nonfinite",
        )

    bad_creator = plan.allocation_breakdown[0].model_copy(
        update={"predicted_impressions": bad_value}
    )
    bad_plan_2 = plan.model_copy(update={"allocation_breakdown": [bad_creator]})
    with pytest.raises(ValueError, match="finite"):
        workflow_module.explain_campaign_results(
            {"allocation_plan": bad_plan_2, "total_budget_usd": 1000.0},
            request_id="req-nonfinite-creator",
        )

    bad_obj_plan = plan.model_copy(update={"objective_value": bad_value})
    with pytest.raises(ValueError, match="finite"):
        workflow_module.explain_campaign_results(
            {"allocation_plan": bad_obj_plan, "total_budget_usd": 1000.0},
            request_id="req-nonfinite-obj",
        )


def test_explain_budget_validation_and_consistency(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Mismatched total_budget_usd vs total_spending_usd + remaining_budget_usd (1000.0) -> 400.
    mismatch = _explain_payload()
    mismatch["total_budget_usd"] = 10000.0
    with caplog.at_level(logging.WARNING, logger=workflow_module.__name__):
        r1 = client.post("/api/v1/agents/explain", json=mismatch)
    assert r1.status_code == 400
    assert r1.json()["error"]["code"] == "BAD_REQUEST"
    assert "does not match" in r1.json()["error"]["message"]
    assert "10000" not in r1.text
    events = [json.loads(r.getMessage()) for r in caplog.records if r.name == workflow_module.__name__]
    assert any(
        item["event"] == "explain_rejected" and item["error_category"] == "budget_mismatch"
        for item in events
    )

    # Cent-level rounding within explicit tolerance ($0.01) is accepted.
    within_tolerance = _explain_payload()
    within_tolerance["total_budget_usd"] = 1000.005
    r2 = client.post("/api/v1/agents/explain", json=within_tolerance)
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "completed"

    # Zero derived budget with total_budget_usd omitted -> 400.
    zero_budget = _explain_payload(include_budget=False)
    zero_budget["allocation_plan"]["summary"]["total_spending_usd"] = 0.0
    zero_budget["allocation_plan"]["summary"]["remaining_budget_usd"] = 0.0
    r3 = client.post("/api/v1/agents/explain", json=zero_budget)
    assert r3.status_code == 400
    assert r3.json()["error"]["code"] == "BAD_REQUEST"

    # Zero / negative explicit total_budget_usd -> 422 via request schema.
    neg_budget = _explain_payload()
    neg_budget["total_budget_usd"] = -10.0
    assert client.post("/api/v1/agents/explain", json=neg_budget).status_code == 422


def test_endpoints_do_not_leak_raw_pydantic_validation_errors(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic import ValidationError

    from app.agents.workflow import RecommendationSummary

    secret_val = "SECRET-INPUT-VALUE-XYZ"

    def _raise_validation_error(*args, **kwargs):
        RecommendationSummary.model_validate({"selected_creator_ids": secret_val})

    monkeypatch.setattr(agents_api, "explain_campaign_results", _raise_validation_error)
    r_explain = client.post("/api/v1/agents/explain", json=_explain_payload())
    assert r_explain.status_code == 400
    assert r_explain.json()["error"]["code"] == "BAD_REQUEST"
    assert r_explain.json()["error"]["message"] == "Campaign explanation request is invalid."
    assert secret_val not in r_explain.text
    assert "input_value" not in r_explain.text.lower()
    assert "validation error for" not in r_explain.text.lower()

    def _raise_analyze_validation_error(*args, **kwargs):
        RecommendationSummary.model_validate({"selected_creator_ids": secret_val})

    monkeypatch.setattr(agents_api, "execute_campaign_analysis_workflow", _raise_analyze_validation_error)
    from tests.test_agents_api import _sample_request

    r_analyze = client.post("/api/v1/agents/analyze", json=_sample_request())
    assert r_analyze.status_code == 400
    assert r_analyze.json()["error"]["code"] == "BAD_REQUEST"
    assert r_analyze.json()["error"]["message"] == "Campaign analysis request is invalid."
    assert secret_val not in r_analyze.text
    assert "input_value" not in r_analyze.text.lower()
    assert "validation error for" not in r_analyze.text.lower()
    # Ensure ValidationError was not confused with generic ValueError leakage.
    assert issubclass(ValidationError, ValueError)
