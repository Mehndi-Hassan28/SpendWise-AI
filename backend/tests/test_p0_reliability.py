"""Regression tests for P0 backend safety and reliability fixes."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401
from app.agents import workflow
from app.api.v1 import brands, campaigns
from app.api.v1.auth_deps import get_current_principal
from app.core.config import Settings
from app.core.rate_limit import rate_limiter
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.models import Brand, User
from app.db.session import create_engine_from_settings
from app.main import create_app
from app.ml import creator_model
from app.ml.campaign_model import IMPRESSIONS_PER_VIEW_MULTIPLIER, predict_campaign_performance
from app.optimization import allocation_service, engine
from app.optimization.constraints import evaluate_creator_eligibility
from app.schemas.optimization import (
    CampaignConstraintConfig,
    CandidateCreatorInput,
    OptimizationProblemInput,
)


def _creator(cid: str, **overrides) -> CandidateCreatorInput:
    data = {
        "creator_id": cid,
        "platform": "instagram",
        "primary_category": "beauty",
        "niche": "beauty",
        "tier": "micro",
        "country_code": "US",
        "primary_language": "en",
        "estimated_fee_usd": 1000.0,
        "min_fee_usd": 800.0,
        "max_fee_usd": 2500.0,
        "avg_views": 10000.0,
        "engagement_rate": 0.05,
        "trust_score": 0.9,
        "brand_safety_score": 0.9,
        "audience_authenticity_score": 0.9,
        "suspicious_spike_flag": False,
    }
    data.update(overrides)
    return CandidateCreatorInput(**data)


class _ConstantStub:
    def __init__(self, value: float) -> None:
        self._value = value

    def predict(self, X):
        return [self._value for _ in range(len(X))]


def _stub_bundle(rate: float) -> dict:
    base = creator_model.train_creator_model()
    return {
        "model_version": "p0-stub-v1",
        "target_name": base["target_name"],
        "preprocessor_state": base["preprocessor_state"],
        "feature_names": base["feature_names"],
        "model": _ConstantStub(rate),
        "evaluation": {"is_synthetic": True},
    }


def _make_sqlite_app(tmp_path: Path, *, secret_key: str, auth_enabled: bool = True):
    db_path = tmp_path / f"p0_{uuid4().hex[:6]}.db"
    db_engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(db_engine)
    sf = sessionmaker(bind=db_engine, class_=Session, autoflush=False, autocommit=False, expire_on_commit=False)
    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            log_level="WARNING",
            app_secret_key=secret_key,
            api_auth_enabled=auth_enabled,
            api_access_key="configured-access-key" if auth_enabled else "",
        )
    )

    def _override_db():
        s = sf()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    return app, sf, db_engine


@pytest.fixture(autouse=True)
def _reset_state():
    rate_limiter.reset()
    creator_model.clear_creator_model_cache()
    yield
    rate_limiter.reset()
    creator_model.clear_creator_model_cache()


def test_brands_and_campaigns_use_router_level_auth_dependency_single_db_checkout(tmp_path: Path) -> None:
    # 1. Both routers enforce auth before route-level db dependency resolution.
    assert any(dep.dependency is get_current_principal for dep in brands.router.dependencies)
    assert any(dep.dependency is get_current_principal for dep in campaigns.router.dependencies)

    # 2. Prove at most 1 DB session is open at a time during authenticated requests.
    db_path = tmp_path / f"p0_pool_{uuid4().hex[:6]}.db"
    db_engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(db_engine)
    sf = sessionmaker(bind=db_engine, class_=Session, autoflush=False, autocommit=False, expire_on_commit=False)
    state = {"active": 0, "max_active": 0}

    def _tracked_get_db():
        state["active"] += 1
        state["max_active"] = max(state["max_active"], state["active"])
        s = sf()
        try:
            yield s
        finally:
            s.close()
            state["active"] -= 1

    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            log_level="WARNING",
            app_secret_key="k" * 40,
            api_auth_enabled=True,
            api_access_key="configured-access-key",
        )
    )
    app.dependency_overrides[get_db] = _tracked_get_db
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "pool@brand.test",
                    "full_name": "Pool Tester",
                    "password": "StrongPassword123!",
                    "brand_name": "Pool Brand",
                },
            )
            assert reg.status_code == 201
            hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
            assert client.get("/api/v1/brands", headers=hdr).status_code == 200
            assert client.get("/api/v1/campaigns", headers=hdr).status_code == 200
            assert state["max_active"] == 1
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()


def test_register_validates_signing_key_before_committing(tmp_path: Path) -> None:
    app, sf, db_engine = _make_sqlite_app(tmp_path, secret_key="too-short", auth_enabled=True)
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "orphan@brand.test",
                    "full_name": "Orphan User",
                    "password": "StrongPassword123!",
                    "brand_name": "Orphan Brand",
                },
            )
            assert resp.status_code == 503
            assert resp.json()["error"]["code"] == "AUTH_CONFIG_ERROR"
        with sf() as session:
            assert session.scalars(select(User)).all() == []
            assert session.scalars(select(Brand)).all() == []
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()


def test_optimization_candidates_capped_at_200_globally() -> None:
    with pytest.raises(ValidationError):
        OptimizationProblemInput(
            constraints=CampaignConstraintConfig(total_budget_usd=500000, min_creators=1),
            candidates=[_creator(f"c-{i}") for i in range(201)],
        )


def test_solve_budget_limits_cp_sat_and_risk_rejected_not_emitted_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    problem = OptimizationProblemInput(
        campaign_id="camp-p0",
        constraints=CampaignConstraintConfig(total_budget_usd=10000, min_creators=1, max_creators=2, max_risk_score=0.5),
        candidates=[_creator("c1"), _creator("c2")],
    )

    # First roster fails risk; second roster passes risk -> no false RISK_INFEASIBLE_ROSTERS_EXHAUSTED error.
    calls = {"n": 0}

    def _fake_optimize(prob, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return engine.OptimizationResult(
                selected_creators=[
                    engine.CreatorAllocation(
                        creator_id="c1", allocation_usd=9500, predicted_impressions=10000,
                        predicted_engagements=50, predicted_engagement_rate=0.005,
                    )
                ],
                total_allocated_budget_usd=9500, remaining_budget_usd=500,
                predicted_impressions=10000, predicted_engagements=50,
                predicted_engagement_rate=0.005, solver_status="OPTIMAL", objective_value=50,
                warnings=[], is_synthetic=True, data_source="synthetic",
            )
        return engine.OptimizationResult(
            selected_creators=[
                engine.CreatorAllocation(
                    creator_id="c1", allocation_usd=1000, predicted_impressions=20000,
                    predicted_engagements=1000, predicted_engagement_rate=0.05,
                ),
                engine.CreatorAllocation(
                    creator_id="c2", allocation_usd=1000, predicted_impressions=20000,
                    predicted_engagements=1000, predicted_engagement_rate=0.05,
                ),
            ],
            total_allocated_budget_usd=2000, remaining_budget_usd=8000,
            predicted_impressions=40000, predicted_engagements=2000,
            predicted_engagement_rate=0.05, solver_status="OPTIMAL", objective_value=2000,
            warnings=[], is_synthetic=True, data_source="synthetic",
        )

    monkeypatch.setattr(allocation_service, "optimize_campaign", _fake_optimize)
    plan = allocation_service.allocate_campaign(problem, attach_ml_predictions=False)
    assert plan.feasible is True
    assert any(w.code == "ROSTER_REJECTED_RISK" for w in plan.warnings)
    assert not any(w.code == "RISK_INFEASIBLE_ROSTERS_EXHAUSTED" for w in plan.warnings)

    # Exhausted budget returns SOLVE_BUDGET_EXHAUSTED immediately without calling CP-SAT.
    exhausted_budget = engine.SolveBudget(max_solves=0, total_time_seconds=5.0)
    exhausted = engine.optimize_campaign(
        OptimizationProblemInput(
            optimization_objective="maximize_expected_impressions",
            constraints=CampaignConstraintConfig(total_budget_usd=5000, min_creators=1),
            candidates=[_creator("c1")],
        ),
        attach_ml_predictions=False,
        solve_budget=exhausted_budget,
    )
    assert exhausted.solver_status == "SOLVE_BUDGET_EXHAUSTED"


def test_ml_clipping_x2_impressions_and_was_clipped_propagation(monkeypatch: pytest.MonkeyPatch) -> None:
    high_bundle = _stub_bundle(1.4)
    low_bundle = _stub_bundle(-0.2)

    # Creator prediction clipped to [0.0, 1.0].
    assert creator_model.predict_creator_performance({"followers": 1000}, bundle=high_bundle)["predicted_value"] == 1.0
    assert creator_model.predict_creator_performance({"followers": 1000}, bundle=low_bundle)["predicted_value"] == 0.0

    # Campaign model uses ×2 impressions baseline while still preserving raw rate & was_clipped.
    camp_pred = predict_campaign_performance(
        {"campaign_id": "c-x2", "budget_usd": 5000},
        [{"creator_id": "x1", "avg_views": 10000, "deliverables_count": 1, "estimated_fee_usd": 1000}],
        bundle=high_bundle,
    )
    assert camp_pred["expected_impressions"] == 10000 * IMPRESSIONS_PER_VIEW_MULTIPLIER
    assert camp_pred["creator_predictions"][0]["raw_predicted_engagement_rate"] == 1.4
    assert camp_pred["creator_predictions"][0]["was_clipped"] is True

    # Eligibility + allocation risk input propagate was_clipped=True accurately.
    ev = evaluate_creator_eligibility(
        _creator("x1"), CampaignConstraintConfig(total_budget_usd=5000, min_creators=1), bundle=high_bundle
    )
    assert ev.was_clipped is True
    assert ev.predicted_engagement_rate == 1.0
    assert ev.expected_impressions == 10000 * IMPRESSIONS_PER_VIEW_MULTIPLIER

    risk_input = allocation_service._campaign_risk_input(
        OptimizationProblemInput(
            constraints=CampaignConstraintConfig(total_budget_usd=5000, min_creators=1),
            candidates=[_creator("x1")],
        ),
        engine.OptimizationResult(
            selected_creators=[
                engine.CreatorAllocation(
                    creator_id="x1", allocation_usd=1000, predicted_impressions=20000,
                    predicted_engagements=20000, predicted_engagement_rate=1.0, was_clipped=True,
                )
            ],
            total_allocated_budget_usd=1000, remaining_budget_usd=4000,
            predicted_impressions=20000, predicted_engagements=20000,
            predicted_engagement_rate=1.0, solver_status="OPTIMAL", objective_value=20000,
            warnings=[], is_synthetic=True, data_source="synthetic",
        ),
        {"x1": _creator("x1")},
    )
    assert risk_input["creator_predictions"][0]["was_clipped"] is True


def test_creator_model_cached_loader_avoids_repeated_disk_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model_path = tmp_path / "cached_model.joblib"
    creator_model.save_creator_model(creator_model.train_creator_model(), model_path=model_path)

    loads = {"count": 0}
    real_load = creator_model.load_creator_model

    def _counting_load(path=creator_model.DEFAULT_MODEL_PATH):
        loads["count"] += 1
        return real_load(path)

    monkeypatch.setattr(creator_model, "load_creator_model", _counting_load)
    first = creator_model.load_creator_model_cached(model_path)
    second = creator_model.load_creator_model_cached(model_path)
    assert first is second
    assert loads["count"] == 1


def test_postgres_engine_configures_statement_and_lock_timeouts(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def _fake_create_engine(url, **kwargs):
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr("app.db.session.create_engine", _fake_create_engine)
    create_engine_from_settings(
        Settings(
            _env_file=None,
            app_env="test",
            database_url="postgresql+psycopg://u:p@localhost:5432/spendwise",
            db_statement_timeout_ms=12000,
            db_lock_timeout_ms=4000,
        )
    )
    options = captured["kwargs"]["connect_args"]["options"]
    assert "statement_timeout=12000" in options
    assert "lock_timeout=4000" in options


def test_ready_reports_missing_and_invalid_ml_artifact_without_leaking_paths(tmp_path: Path) -> None:
    missing_path = tmp_path / "secret-dir" / "does_not_exist.joblib"
    settings = Settings(_env_file=None, app_env="test", database_url="sqlite:///:memory:")
    app = create_app(settings)
    app.state.ml_model_path = missing_path
    with TestClient(app) as client:
        resp = client.get("/api/v1/ready")
        assert resp.status_code == 503
        assert resp.json()["checks"] == {"database": "ok", "ml_model": "missing"}
        assert "secret-dir" not in resp.text

    corrupt_path = tmp_path / "secret-dir" / "bad.joblib"
    corrupt_path.parent.mkdir(parents=True, exist_ok=True)
    corrupt_path.write_text("not a joblib archive", encoding="utf-8")
    app.state.ml_model_path = corrupt_path
    with TestClient(app) as client:
        resp = client.get("/api/v1/ready")
        assert resp.status_code == 503
        assert resp.json()["checks"] == {"database": "ok", "ml_model": "invalid"}
        assert "secret-dir" not in resp.text


def test_agents_analyze_uses_custom_ml_model_path_without_fallback(tmp_path: Path) -> None:
    # 1. Missing custom path must fail (never silently fall back to DEFAULT_MODEL_PATH).
    missing_custom = tmp_path / "custom_missing.joblib"
    app = create_app(Settings(_env_file=None, app_env="test", api_auth_enabled=False))
    app.state.ml_model_path = missing_custom
    creator_payload = {
        "creator_id": "crt-custom-1",
        "platform": "instagram",
        "primary_category": "beauty",
        "niche": "beauty",
        "tier": "micro",
        "country_code": "US",
        "primary_language": "en",
        "deliverables_count": 1,
        "followers": 45000,
        "avg_views": 12000,
        "snapshot_captured_at": "2026-06-30T12:00:00Z",
        "avg_likes": 1800,
        "avg_comments": 95,
        "avg_shares": 45,
        "engagement_rate": 0.043,
        "posts_last_30d": 12,
        "engagement_volatility": 0.12,
        "audience_authenticity_score": 0.92,
        "brand_safety_score": 0.9,
        "trust_score": 0.91,
        "estimated_fee_usd": 2000.0,
    }
    req_payload = {
        "prediction_request": {
            "campaign": {
                "campaign_id": "cmp-custom-test",
                "budget_usd": 10000.0,
                "risk_ceiling": 0.75,
                "duration_days": 30,
                "start_date": "2026-07-01",
                "objective": "conversions",
                "target_category": "beauty",
                "target_region": "US",
                "currency": "USD",
                "total_estimated_creator_fees_usd": 2000.0,
            },
            "creators": [{**creator_payload, "agreed_fee_usd": 2000.0}],
        },
        "optimization_problem": {
            "campaign_id": "cmp-custom-test",
            "campaign_objective": "conversions",
            "target_region": "US",
            "optimization_objective": "maximize_expected_engagements",
            "constraints": {
                "total_budget_usd": 10000.0,
                "currency": "USD",
                "min_creators": 1,
                "max_risk_score": 0.75,
                "require_active": True,
                "start_date": "2026-07-01",
                "end_date": "2026-07-30",
                "campaign_duration_days": 30,
            },
            "candidates": [{**creator_payload, "is_active": True, "is_synthetic": True}],
            "is_synthetic": True,
            "data_source": "synthetic",
        },
        "is_synthetic": True,
        "data_source": "synthetic",
    }
    with TestClient(app) as client:
        failed = client.post("/api/v1/agents/analyze", json=req_payload)
        assert failed.status_code == 200
        assert failed.json()["status"] == "failed"
        assert any("model artifact" in err.lower() for err in failed.json()["errors"])

        # 2. Custom valid model version is used by both prediction and allocation nodes.
        custom_path = tmp_path / "custom_valid.joblib"
        custom_bundle = creator_model.train_creator_model()
        custom_bundle["model_version"] = "custom-p0-model-v99"
        creator_model.save_creator_model(custom_bundle, model_path=custom_path)
        app.state.ml_model_path = custom_path

        ok = client.post("/api/v1/agents/analyze", json=req_payload)
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["status"] == "completed"
        assert body["campaign_prediction"]["creator_model_version"] == "custom-p0-model-v99"
        assert body["allocation_plan"]["feasible"] is True


def test_dinkelbach_preserves_last_feasible_roster_when_budget_exhausts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    problem = OptimizationProblemInput(
        optimization_objective="maximize_engagement_rate",
        constraints=CampaignConstraintConfig(total_budget_usd=3000, min_creators=1, max_creators=2),
        candidates=[
            _creator("a", avg_views=1000, engagement_rate=0.10),
            _creator("b", avg_views=500, engagement_rate=0.20),
        ],
    )
    report = engine.validate_optimization_problem(problem, attach_ml_predictions=False)
    metrics = {"a": (2000.0, 200.0, 0.10), "b": (1000.0, 200.0, 0.20)}
    report = report.model_copy(
        update={
            "creator_evaluations": [
                ev.model_copy(
                    update={
                        "expected_impressions": metrics[ev.creator_id][0],
                        "expected_engagements": metrics[ev.creator_id][1],
                        "predicted_engagement_rate": metrics[ev.creator_id][2],
                    }
                )
                for ev in report.creator_evaluations
            ]
        }
    )
    monkeypatch.setattr(engine, "validate_optimization_problem", lambda *a, **k: report)

    # First Dinkelbach solve succeeds (selects both); budget allows only 1 solve so iteration 2 exhausts.
    budget = engine.SolveBudget(max_solves=1, total_time_seconds=5.0)
    result = engine.optimize_campaign(problem, attach_ml_predictions=False, solve_budget=budget)
    assert result.solver_status == "FEASIBLE"
    assert len(result.selected_creators) >= 1
    assert any(w.code == "RATIO_SEARCH_TRUNCATED" for w in result.warnings)


def test_model_cache_prevents_stale_overwrite_and_checks_size_and_ino(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os
    import threading

    model_path = tmp_path / "race_model.joblib"
    base_bundle = creator_model.train_creator_model()
    creator_model.save_creator_model({**base_bundle, "model_version": "v1"}, model_path=model_path)

    stale_started = threading.Event()
    allow_stale_finish = threading.Event()
    old_bundle = {**base_bundle, "model_version": "v1-stale"}
    new_bundle = {**base_bundle, "model_version": "v2-fresh"}

    def _controlled_load(path=None):
        if threading.current_thread().name == "stale-loader":
            stale_started.set()
            allow_stale_finish.wait(timeout=5)
            return old_bundle
        return new_bundle

    monkeypatch.setattr(creator_model, "load_creator_model", _controlled_load)

    results: dict[str, str] = {}

    def _run_stale():
        results["stale"] = creator_model.load_creator_model_cached(model_path)["model_version"]

    t_stale = threading.Thread(target=_run_stale, name="stale-loader")
    t_stale.start()
    assert stale_started.wait(timeout=5)

    # Replace file with a strictly newer mtime_ns + different size/inode before stale thread finishes.
    orig_stat = model_path.stat()
    replacement = tmp_path / "race_model_new.joblib"
    replacement.write_bytes(model_path.read_bytes() + b"\x00" * 16)
    os.utime(replacement, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns + 1_000_000))
    os.replace(replacement, model_path)

    results["fresh"] = creator_model.load_creator_model_cached(model_path)["model_version"]
    allow_stale_finish.set()
    t_stale.join(timeout=5)

    assert results["fresh"] == "v2-fresh"
    # Stale loader must NOT overwrite newer cache entry; cache still serves v2-fresh.
    assert results["stale"] == "v2-fresh"
    assert creator_model.load_creator_model_cached(model_path)["model_version"] == "v2-fresh"

    # Same st_mtime_ns but different st_size/st_ino must still invalidate the cache.
    cur_stat = model_path.stat()
    same_ns = tmp_path / "race_model_same_ns.joblib"
    same_ns.write_bytes(model_path.read_bytes() + b"\x01" * 8)
    os.utime(same_ns, ns=(cur_stat.st_atime_ns, cur_stat.st_mtime_ns))
    os.replace(same_ns, model_path)
    v3_bundle = {**base_bundle, "model_version": "v3-same-ns"}
    monkeypatch.setattr(creator_model, "load_creator_model", lambda path=None: v3_bundle)
    assert creator_model.load_creator_model_cached(model_path)["model_version"] == "v3-same-ns"
