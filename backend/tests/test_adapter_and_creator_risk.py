"""Focused M5-C + M5-D tests: adapter registry, retries, grounding, and creator risk."""

from __future__ import annotations

import json
import logging
import threading
import time
from fastapi.testclient import TestClient
import pytest

from app.agents import (
    AdapterCapacityExhaustedError,
    AdapterConcurrencyLimiter,
    AdapterExecutionPolicy,
    AdapterPermanentError,
    AdapterTransientError,
    CampaignExplanationOutput,
    CreatorRiskAssessment,
    CreatorRiskItem,
    DEFAULT_ADAPTER_NAME,
    ExplanationAdapterRegistry,
    HistoricalCreatorRiskProvider,
    MockCampaignExplanationAdapter,
    build_campaign_analysis_graph,
    build_evidence_ledger,
    execute_adapter_with_policy,
    explain_campaign_results,
    resolve_optional_creator_risk,
    verify_grounded_adapter_output,
)
from app.agents import workflow as workflow_module
from app.agents.creator_risk import (
    CREATOR_RISK_DISTINCTION_CAVEAT,
    CREATOR_RISK_PRELIMINARY_CAVEAT,
    CREATOR_RISK_PROVENANCE_CAVEAT,
    CREATOR_RISK_UNAVAILABLE_CAVEAT,
)
from app.agents.evidence_ledger import PRELIMINARY_CAVEAT_TEXT, SYNTHETIC_CAVEAT_TEXT
from app.agents.workflow import generate_recommendation_node
from tests.test_workflow import _allocation_plan, _ready_for_allocation


def _state_with_plan():
    return _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})


def _sample_explain_payload():
    ready = _ready_for_allocation()
    plan = _allocation_plan()
    return {
        "allocation_plan": plan.model_dump(mode="json"),
        "campaign_prediction": ready.campaign_prediction.model_dump(mode="json"),  # type: ignore[union-attr]
        "risk_assessment": ready.risk_assessment.model_dump(mode="json"),  # type: ignore[union-attr]
        "total_budget_usd": 1000.0,
    }


def test_adapter_registry_selection_and_safe_fallback() -> None:
    registry = ExplanationAdapterRegistry()
    assert DEFAULT_ADAPTER_NAME in registry.available()

    default_adapter, warning = registry.resolve(None)
    assert isinstance(default_adapter, MockCampaignExplanationAdapter)
    assert warning is None

    # Unknown adapter falls back safely without echoing untrusted name.
    untrusted_name = "evil-provider-secret-123"
    fallback_adapter, fb_warning = registry.resolve(untrusted_name)
    assert isinstance(fallback_adapter, MockCampaignExplanationAdapter)
    assert fb_warning is not None
    assert untrusted_name not in fb_warning

    # Broken factory falls back safely.
    def _broken_factory():
        raise RuntimeError("missing credentials /secret/key")

    registry.register("broken", _broken_factory)
    broken_fb, broken_warning = registry.resolve("broken")
    assert isinstance(broken_fb, MockCampaignExplanationAdapter)
    assert broken_warning is not None
    assert "/secret/key" not in broken_warning

    # Valid custom adapter resolves cleanly.
    class CustomAdapter:
        name = "custom_local"

        def generate(self, request):
            return CampaignExplanationOutput(selected_fact_ids=[request.facts[0].fact_id])

    registry.register("custom_local", CustomAdapter)
    resolved, resolved_warning = registry.resolve("custom_local")
    assert resolved.name == "custom_local"
    assert resolved_warning is None


def test_retries_timeout_and_permanent_vs_transient_errors() -> None:
    state = _state_with_plan()
    policy = AdapterExecutionPolicy(max_retries=2, timeout_seconds=0.15, backoff_seconds=0.0)

    # Transient failure succeeds on retry within bounds.
    class FlakyAdapter:
        name = "flaky_local"

        def __init__(self) -> None:
            self.calls = 0

        def generate(self, request):
            self.calls += 1
            if self.calls == 1:
                raise AdapterTransientError("temporary blip")
            return CampaignExplanationOutput(selected_fact_ids=[request.facts[0].fact_id])

    flaky = FlakyAdapter()
    update = generate_recommendation_node(state, adapter=flaky, adapter_policy=policy)
    assert flaky.calls == 2
    assert update["recommendation"].adapter_name == "flaky_local"
    assert update["status"] == "completed"

    # Exhausted transient retries fall back deterministically without failing workflow.
    class AlwaysTransient:
        name = "always_transient"

        def __init__(self) -> None:
            self.calls = 0

        def generate(self, request):
            self.calls += 1
            raise AdapterTransientError("still unavailable")

    exhausted = AlwaysTransient()
    update_fb = generate_recommendation_node(state, adapter=exhausted, adapter_policy=policy)
    assert exhausted.calls == 3  # 1 initial + 2 retries
    assert update_fb["status"] == "completed"
    assert update_fb["recommendation"].adapter_name == "deterministic_fallback"
    assert update_fb["recommendation"].adapter_explanations == []

    # Timeout triggers deterministic fallback without hanging.
    class SlowAdapter:
        name = "slow_local"

        def generate(self, request):
            time.sleep(1.0)
            return CampaignExplanationOutput(selected_fact_ids=[request.facts[0].fact_id])

    started = time.monotonic()
    update_timeout = generate_recommendation_node(
        state,
        adapter=SlowAdapter(),
        adapter_policy=AdapterExecutionPolicy(max_retries=0, timeout_seconds=0.1, backoff_seconds=0.0),
    )
    elapsed = time.monotonic() - started
    assert elapsed < 0.8
    assert update_timeout["status"] == "completed"
    assert update_timeout["recommendation"].adapter_name == "deterministic_fallback"

    # Permanent error is never retried.
    class PermanentFail:
        name = "permanent_fail"

        def __init__(self) -> None:
            self.calls = 0

        def generate(self, request):
            self.calls += 1
            raise AdapterPermanentError("invalid auth")

    perm = PermanentFail()
    update_perm = generate_recommendation_node(state, adapter=perm, adapter_policy=policy)
    assert perm.calls == 1
    assert update_perm["recommendation"].adapter_name == "deterministic_fallback"


def test_grounding_verification_rejects_bad_fact_ids_and_preserves_mandatory_caveats() -> None:
    facts_by_id = {
        "budget:summary": "Budget allocated.",
        "caveat:synthetic_data": SYNTHETIC_CAVEAT_TEXT,
        "caveat:preliminary_predictions": PRELIMINARY_CAVEAT_TEXT,
        "provenance:summary": "synthetic data; preliminary predictions; source: synthetic",
    }

    # Valid subset preserves omitted mandatory IDs.
    verified = verify_grounded_adapter_output(
        {"selected_fact_ids": ["budget:summary"]},
        facts_by_id,
        mandatory_fact_ids=("caveat:synthetic_data", "caveat:preliminary_predictions", "provenance:summary"),
    )
    assert set(verified) == set(facts_by_id)

    # Unknown, duplicate, malformed/whitespace, and control-char IDs are rejected.
    with pytest.raises(AdapterPermanentError):
        verify_grounded_adapter_output({"selected_fact_ids": ["invented:fact"]}, facts_by_id)
    with pytest.raises(AdapterPermanentError):
        verify_grounded_adapter_output({"selected_fact_ids": ["budget:summary", "budget:summary"]}, facts_by_id)
    with pytest.raises(AdapterPermanentError):
        verify_grounded_adapter_output({"selected_fact_ids": [" budget:summary "]}, facts_by_id)
    with pytest.raises(AdapterPermanentError):
        verify_grounded_adapter_output({"selected_fact_ids": ["budget:summary\x00"]}, facts_by_id)

    # Inside generate_recommendation_node, grounding failure is NOT retried and falls back safely.
    class BadGroundingAdapter:
        name = "hallucinating_adapter"

        def __init__(self) -> None:
            self.calls = 0

        def generate(self, request):
            self.calls += 1
            return CampaignExplanationOutput(selected_fact_ids=["invented:claim"])

    bad = BadGroundingAdapter()
    update = generate_recommendation_node(
        _state_with_plan(),
        adapter=bad,
        adapter_policy=AdapterExecutionPolicy(max_retries=2, timeout_seconds=1.0, backoff_seconds=0.0),
    )
    rec = update["recommendation"]
    assert bad.calls == 1
    assert update["status"] == "completed"
    assert rec.adapter_name == "deterministic_fallback"
    assert rec.adapter_explanations == []
    assert SYNTHETIC_CAVEAT_TEXT in rec.caveats
    assert PRELIMINARY_CAVEAT_TEXT in rec.caveats
    assert rec.evidence_ledger.get("provenance:summary") is not None


def test_creator_risk_integration_valid_partial_and_distinct_from_campaign_risk() -> None:
    state = _state_with_plan()
    creator_risk = CreatorRiskAssessment(
        risk_model_version="m3-creator-risk-test-v1",
        is_preliminary=True,
        is_synthetic=True,
        creator_risks=[
            CreatorRiskItem(
                creator_id="Org::Creator__1",
                risk_score=0.22,
                risk_level="LOW",
                explanation="Consistent engagement history.",
                is_preliminary=True,
                is_synthetic=True,
            ),
            CreatorRiskItem(
                creator_id="creator-partial",
                explanation="Insufficient volatility samples.",
                is_preliminary=True,
                is_synthetic=True,
            ),
        ],
    )
    update = generate_recommendation_node(state, creator_risk_assessment=creator_risk)
    rec = update["recommendation"]
    ledger = rec.evidence_ledger
    assert ledger is not None
    assert rec.creator_risk_assessment == creator_risk

    entry_full = ledger.get("risk:creator:org-creator-1")
    assert entry_full is not None
    assert entry_full.source == "m3_creator_risk"
    assert entry_full.entity_id == "Org::Creator__1"
    assert "score 0.220" in entry_full.text
    assert "LOW" in entry_full.text
    assert rec.creator_risk_assessment.creator_risks[0].supporting_metrics == {}

    # Partial item must NOT invent a risk score or level.
    entry_partial = ledger.get("risk:creator:creator-partial")
    assert entry_partial is not None
    assert "score" not in entry_partial.text.lower()
    assert "risk level" not in entry_partial.text.lower()
    assert "Insufficient volatility samples." in entry_partial.text

    # Campaign-level risk remains distinct from creator-level risk.
    assert ledger.get("risk:campaign:overall") is not None
    assert CREATOR_RISK_DISTINCTION_CAVEAT in rec.caveats
    assert CREATOR_RISK_PRELIMINARY_CAVEAT in rec.caveats


def test_creator_risk_missing_invalid_provenance_and_provider_error_are_safe(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Missing (default) returns None with zero fabricated values or errors.
    res_none, caveats_none, err_none = resolve_optional_creator_risk()
    assert res_none is None
    assert caveats_none == []
    assert err_none is None

    # Invalid payload degrades safely.
    res_bad, caveats_bad, err_bad = resolve_optional_creator_risk(
        precomputed={"creator_risks": [{"creator_id": "c1", "risk_score": 5.0}]}
    )
    assert res_bad is None
    assert caveats_bad == [CREATOR_RISK_UNAVAILABLE_CAVEAT]
    assert err_bad == "invalid_creator_risk"

    # Provenance mismatch degrades safely.
    res_mm, caveats_mm, err_mm = resolve_optional_creator_risk(
        precomputed={
            "is_synthetic": False,
            "creator_risks": [{"creator_id": "c1", "risk_level": "HIGH"}],
        },
        expected_is_synthetic=True,
    )
    assert res_mm is None
    assert caveats_mm == [CREATOR_RISK_PROVENANCE_CAVEAT]
    assert err_mm == "provenance_mismatch"

    # Failing provider never crashes and never leaks exception messages.
    class FailingProvider:
        def assess(self, creator_ids, *, context=None):
            raise RuntimeError("secret=/etc/shadow token=TOPSECRET")

    state = _state_with_plan()
    with caplog.at_level(logging.WARNING, logger=workflow_module.__name__):
        update = generate_recommendation_node(state, creator_risk_provider=FailingProvider())
    assert update["status"] == "completed"
    assert CREATOR_RISK_UNAVAILABLE_CAVEAT in update["recommendation"].caveats
    all_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "/etc/shadow" not in all_logs
    assert "TOPSECRET" not in all_logs


def test_explain_endpoint_with_precomputed_creator_risk_does_not_rerun_providers(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _sample_explain_payload()
    bad_cr_payload = _sample_explain_payload()
    bad_cr_payload["creator_risk_assessment"] = {"creator_risks": [{"creator_id": "x"}]}
    payload["creator_risk_assessment"] = {
        "is_synthetic": True,
        "is_preliminary": True,
        "creator_risks": [
            {
                "creator_id": "creator-1",
                "risk_score": 0.31,
                "risk_level": "LOW",
                "explanation": "Low historical volatility.",
                "is_synthetic": True,
                "is_preliminary": True,
            }
        ],
    }
    payload["adapter_name"] = "nonexistent_adapter"

    def _forbidden(*args, **kwargs):
        raise AssertionError("M3/M4 must never rerun on /agents/explain.")

    monkeypatch.setattr(workflow_module, "predict_campaign_performance", _forbidden)
    monkeypatch.setattr(workflow_module, "assess_campaign_risk", _forbidden)
    monkeypatch.setattr(workflow_module, "allocate_campaign", _forbidden)

    resp = client.post("/api/v1/agents/explain", json=payload)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "completed"
    rec = body["recommendation"]
    # Unknown adapter fell back cleanly to deterministic_mock while keeping creator-risk facts.
    assert rec["adapter_name"] == "deterministic_mock"
    assert rec["adapter_warning"] is not None
    assert "nonexistent_adapter" not in rec["adapter_warning"]
    fact_ids = {e["fact_id"] for e in rec["evidence_ledger"]["entries"]}
    assert "risk:creator:creator-1" in fact_ids
    assert "caveat:creator_risk_distinction" in fact_ids

    # Precomputed creator-risk never invokes creator_risk_provider.
    class ForbiddenCreatorRiskProvider:
        def assess(self, creator_ids, *, context=None):
            raise AssertionError("creator_risk_provider must not run when precomputed.")

    direct = explain_campaign_results(
        payload,
        creator_risk_provider=ForbiddenCreatorRiskProvider(),
    )
    assert direct.status == "completed"

    # Invalid optional creator_risk_assessment must NOT break /agents/explain.
    r_bad_cr = client.post("/api/v1/agents/explain", json=bad_cr_payload)
    assert r_bad_cr.status_code == 200
    assert r_bad_cr.json()["status"] == "completed"
    assert CREATOR_RISK_UNAVAILABLE_CAVEAT in r_bad_cr.json()["recommendation"]["caveats"]


def test_adapter_bulkhead_limits_workers_and_never_retries_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _state_with_plan()
    req = state.campaign_prediction  # unused; build minimal CampaignExplanationInput
    assert req is not None
    ledger = build_evidence_ledger(
        workflow_module.build_grounded_recommendation(state),
        state,
    )
    adapter_input = ledger.to_adapter_input()
    limiter = AdapterConcurrencyLimiter(max_concurrent=2)
    policy = AdapterExecutionPolicy(max_retries=3, timeout_seconds=0.05, backoff_seconds=0.0)

    started_1 = threading.Event()
    started_2 = threading.Event()
    release_all = threading.Event()
    started_count = 0
    count_lock = threading.Lock()
    events = [started_1, started_2]

    class BlockingAdapter:
        name = "blocking_local"

        def generate(self, request):
            with count_lock:
                nonlocal started_count
                idx = started_count
                started_count += 1
            if idx < len(events):
                events[idx].set()
            release_all.wait(timeout=5.0)
            return CampaignExplanationOutput(selected_fact_ids=[request.facts[0].fact_id])

    blocker = BlockingAdapter()
    try:
        # 1st timed-out call: must NOT retry while its worker is still running.
        with pytest.raises(TimeoutError):
            execute_adapter_with_policy(blocker, adapter_input, policy=policy, limiter=limiter)
        assert started_1.wait(timeout=1.0)
        assert limiter.active_count == 1
        assert started_count == 1

        # 2nd timed-out call consumes the 2nd and final slot without retrying.
        with pytest.raises(TimeoutError):
            execute_adapter_with_policy(blocker, adapter_input, policy=policy, limiter=limiter)
        assert started_2.wait(timeout=1.0)
        assert limiter.active_count == 2
        assert started_count == 2

        # 3rd call when saturated must fail immediately without spawning another worker.
        with pytest.raises(AdapterCapacityExhaustedError):
            execute_adapter_with_policy(blocker, adapter_input, policy=policy, limiter=limiter)
        assert limiter.active_count == 2
        assert started_count == 2

        # Inside workflow node, saturation triggers deterministic_fallback immediately.
        monkeypatch.setattr(
            workflow_module,
            "execute_adapter_with_policy",
            lambda a, r, *, policy=None: execute_adapter_with_policy(
                a, r, policy=policy, limiter=limiter
            ),
        )
        fb_update = generate_recommendation_node(state, adapter=blocker, adapter_policy=policy)
        assert fb_update["status"] == "completed"
        assert fb_update["recommendation"].adapter_name == "deterministic_fallback"
        assert fb_update["recommendation"].adapter_explanations == []
        assert started_count == 2
    finally:
        release_all.set()

    # Wait briefly for daemon workers to exit and verify slots are fully released.
    deadline = time.monotonic() + 2.0
    while limiter.active_count > 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert limiter.active_count == 0

    # Once freed, normal calls succeed and eligible transient retries still work.
    class OnceFlaky:
        name = "once_flaky"

        def __init__(self) -> None:
            self.calls = 0

        def generate(self, request):
            self.calls += 1
            if self.calls == 1:
                raise AdapterTransientError("transient")
            return CampaignExplanationOutput(selected_fact_ids=[request.facts[0].fact_id])

    flaky = OnceFlaky()
    out, attempts = execute_adapter_with_policy(
        flaky,
        adapter_input,
        policy=AdapterExecutionPolicy(max_retries=1, timeout_seconds=1.0, backoff_seconds=0.0),
        limiter=limiter,
    )
    assert attempts == 2
    assert flaky.calls == 2
    assert out.selected_fact_ids == [adapter_input.facts[0].fact_id]
    assert limiter.active_count == 0


def test_historical_creator_risk_provider_scores_missing_data_and_graph_wiring(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = HistoricalCreatorRiskProvider()
    assessment = provider.assess(
        ["low-risk", "high-risk", "partial", "missing"],
        context={
            "is_synthetic": True,
            "creators": [
                {
                    "creator_id": "low-risk",
                    "engagement_volatility": 0.08,
                    "trust_score": 0.94,
                    "audience_authenticity_score": 0.92,
                    "brand_safety_score": 0.96,
                    "historical_engagement_rates": [0.05, 0.052, 0.049],
                },
                {
                    "creator_id": "high-risk",
                    "engagement_volatility": 0.75,
                    "trust_score": 0.30,
                    "audience_authenticity_score": 0.35,
                    "brand_safety_score": 0.40,
                    "suspicious_spike_flag": True,
                },
                {
                    "creator_id": "partial",
                    "engagement_volatility": 0.40,
                },
            ],
        },
    )
    assert assessment is not None
    assert assessment.is_synthetic is True
    assert assessment.is_preliminary is True
    by_id = {item.creator_id: item for item in assessment.creator_risks}

    assert by_id["low-risk"].risk_level == "LOW"
    assert by_id["low-risk"].risk_score is not None and by_id["low-risk"].risk_score < 0.34
    assert by_id["high-risk"].risk_level == "HIGH"
    assert by_id["high-risk"].risk_score is not None and by_id["high-risk"].risk_score >= 0.67
    assert "suspicious_spike_penalty" in (by_id["high-risk"].explanation or "")
    assert by_id["high-risk"].supporting_metrics["engagement_volatility"] == pytest.approx(0.75)
    assert by_id["high-risk"].supporting_metrics["trust_deficit"] == pytest.approx(0.70)
    assert by_id["high-risk"].supporting_metrics["suspicious_spike_penalty"] > 0

    # Partial signals re-normalize cleanly without inventing missing metrics.
    assert by_id["partial"].risk_score == pytest.approx(0.40, abs=1e-6)
    assert by_id["partial"].risk_level == "MEDIUM"
    assert "1/5 signals" in (by_id["partial"].explanation or "")

    # Completely missing data must NOT fabricate a score or level.
    assert by_id["missing"].risk_score is None
    assert by_id["missing"].risk_level is None
    assert by_id["missing"].supporting_metrics == {}
    assert "Insufficient creator metrics" in (by_id["missing"].explanation or "")
    assert len(assessment.warnings) == 1

    # Verify default compiled graph wires HistoricalCreatorRiskProvider into the ledger.
    state = _state_with_plan()
    monkeypatch.setattr(
        workflow_module,
        "predict_campaign_performance",
        lambda *args, **kwargs: state.campaign_prediction.model_dump(mode="json"),  # type: ignore[union-attr]
    )
    monkeypatch.setattr(
        workflow_module,
        "allocate_campaign",
        lambda *args, **kwargs: state.allocation_plan,
    )
    req = state.request.model_copy(
        update={
            "prediction_request": state.request.prediction_request.model_copy(
                update={
                    "creators": [
                        state.request.prediction_request.creators[0].model_copy(
                            update={
                                "engagement_volatility": 0.12,
                                "trust_score": 0.90,
                                "audience_authenticity_score": 0.92,
                                "brand_safety_score": 0.95,
                            }
                        )
                    ]
                }
            )
        }
    )
    graph = build_campaign_analysis_graph()
    result = graph.invoke(workflow_module.CampaignAnalysisState(request=req).model_dump(mode="python"))
    validated = workflow_module.CampaignAnalysisState.model_validate(result)
    assert validated.status == "completed"
    assert validated.recommendation is not None
    ledger = validated.recommendation.evidence_ledger
    assert ledger is not None
    entry = ledger.get("risk:creator:creator-1")
    assert entry is not None
    assert entry.source == "m3_creator_risk"
    assert "score " in entry.text
    assert CREATOR_RISK_DISTINCTION_CAVEAT in validated.recommendation.caveats
