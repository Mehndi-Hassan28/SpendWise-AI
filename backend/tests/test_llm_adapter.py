"""Provider-independent grounded explanation adapter contract and HTTP tests."""

from __future__ import annotations

import io
import json
import socket
from urllib import error as urllib_error

import pytest
from pydantic import ValidationError

from app.agents.llm_adapter import (
    AdapterConfigurationError,
    AdapterExecutionPolicy,
    AdapterPermanentError,
    AdapterTransientError,
    CampaignExplanationInput,
    CampaignExplanationOutput,
    DEFAULT_ADAPTER_NAME,
    ExplanationAdapterRegistry,
    GroundedExplanationFact,
    MockCampaignExplanationAdapter,
    OPENAI_COMPATIBLE_ADAPTER_NAME,
    OpenAICompatibleExplanationAdapter,
    is_local_base_url,
)
from app.agents.workflow import generate_recommendation_node
from app.core.config import Settings
from tests.test_workflow import _allocation_plan, _ready_for_allocation


def _request() -> CampaignExplanationInput:
    return CampaignExplanationInput(
        facts=[
            GroundedExplanationFact(
                fact_id="budget",
                category="budget",
                text="$250.00 remains unallocated.",
            ),
            GroundedExplanationFact(
                fact_id="risk_1",
                category="risk",
                text="The reported campaign risk level is LOW.",
            ),
        ],
        provenance_label="synthetic data; preliminary predictions; source: fixture",
    )


class _FakeHTTPResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def _state_with_plan():
    return _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})


def test_mock_adapter_is_deterministic_and_returns_only_supplied_fact_ids():
    request = _request()
    adapter = MockCampaignExplanationAdapter()

    first = adapter.generate(request)
    second = adapter.generate(request)

    assert adapter.name == "deterministic_mock"
    assert first == second
    assert first.selected_fact_ids == ["budget", "risk_1"]
    assert set(first.selected_fact_ids) <= {fact.fact_id for fact in request.facts}


def test_structured_contract_rejects_duplicate_facts_and_unstructured_claims():
    with pytest.raises(ValidationError):
        CampaignExplanationOutput(selected_fact_ids=["budget", "budget"])

    with pytest.raises(ValidationError):
        CampaignExplanationOutput.model_validate({
            "selected_fact_ids": ["budget"],
            "generated_metrics": {"impressions": 999999},
        })

    with pytest.raises(ValidationError):
        CampaignExplanationInput(
            facts=[
                GroundedExplanationFact(fact_id="same", category="budget", text="First fact."),
                GroundedExplanationFact(fact_id="same", category="budget", text="Second fact."),
            ],
            provenance_label="fixture",
        )


def test_is_local_base_url_and_registry_registration():
    assert is_local_base_url("http://localhost:11434/v1") is True
    assert is_local_base_url("http://127.0.0.1:11434/v1") is True
    assert is_local_base_url("http://host.docker.internal:11434/v1") is True
    assert is_local_base_url("https://api.groq.com/openai/v1") is False
    assert is_local_base_url("https://openrouter.ai/api/v1") is False
    assert is_local_base_url("") is False

    registry = ExplanationAdapterRegistry()
    available = registry.available()
    assert DEFAULT_ADAPTER_NAME in available
    assert OPENAI_COMPATIBLE_ADAPTER_NAME in available
    assert "ollama" in available
    assert "groq" in available
    assert "gemini" in available
    assert "openrouter" in available

    # Blank key on remote provider falls back to deterministic_mock.
    remote_settings = Settings(
        _env_file=None,
        app_env="test",
        llm_provider="groq",
        llm_api_key="",
    )
    adapter, warning = registry.resolve(None, settings=remote_settings)
    assert isinstance(adapter, MockCampaignExplanationAdapter)
    assert warning is not None
    assert "API key" in warning

    # Blank key on local Ollama resolves OpenAICompatibleExplanationAdapter cleanly.
    local_settings = Settings(
        _env_file=None,
        app_env="test",
        llm_provider="ollama",
        llm_base_url="http://localhost:11434/v1",
        llm_model="llama3.2",
        llm_api_key="",
    )
    ollama_adapter, ollama_warning = registry.resolve(None, settings=local_settings)
    assert isinstance(ollama_adapter, OpenAICompatibleExplanationAdapter)
    assert ollama_adapter.name == "ollama"
    assert ollama_warning is None
    assert "api_key_configured=False" in repr(ollama_adapter)

    # Non-local URL without key cannot be constructed directly.
    with pytest.raises(AdapterConfigurationError):
        OpenAICompatibleExplanationAdapter(
            base_url="https://api.groq.com/openai/v1",
            model="llama-3.1-8b-instant",
            api_key="",
        )


def test_openai_compatible_adapter_success_and_markdown_fence(monkeypatch: pytest.MonkeyPatch):
    captured: dict[str, object] = {}

    def _fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["timeout"] = timeout
        captured["body"] = json.loads(req.data.decode("utf-8"))
        envelope = {
            "choices": [
                {
                    "message": {
                        "content": '```json\n{"selected_fact_ids": ["budget", "risk_1"]}\n```'
                    }
                }
            ]
        }
        return _FakeHTTPResponse(json.dumps(envelope).encode("utf-8"))

    monkeypatch.setattr("app.agents.llm_adapter.urllib_request.urlopen", _fake_urlopen)

    adapter = OpenAICompatibleExplanationAdapter(
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.1-8b-instant",
        api_key="test-free-key",
        timeout_seconds=3.0,
        provider_name="groq",
    )
    output = adapter.generate(_request())
    assert output.selected_fact_ids == ["budget", "risk_1"]
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["auth"] == "Bearer test-free-key"
    assert captured["timeout"] == 3.0
    assert captured["body"]["model"] == "llama-3.1-8b-instant"


def test_openai_compatible_adapter_omits_auth_header_for_ollama(monkeypatch: pytest.MonkeyPatch):
    seen_auth: list[str | None] = []

    def _fake_urlopen(req, timeout=None):
        seen_auth.append(req.get_header("Authorization"))
        envelope = {"choices": [{"message": {"content": '{"selected_fact_ids": ["budget"]}'}}]}
        return _FakeHTTPResponse(json.dumps(envelope).encode("utf-8"))

    monkeypatch.setattr("app.agents.llm_adapter.urllib_request.urlopen", _fake_urlopen)

    adapter = OpenAICompatibleExplanationAdapter(
        base_url="http://localhost:11434/v1",
        model="llama3.2",
        provider_name="ollama",
    )
    output = adapter.generate(_request())
    assert output.selected_fact_ids == ["budget"]
    assert seen_auth == [None]


def test_openai_compatible_adapter_timeout_http_and_malformed_fall_back_safely(
    monkeypatch: pytest.MonkeyPatch,
):
    state = _state_with_plan()
    policy = AdapterExecutionPolicy(max_retries=0, timeout_seconds=1.0, backoff_seconds=0.0)
    adapter = OpenAICompatibleExplanationAdapter(
        base_url="https://openrouter.ai/api/v1",
        model="meta-llama/llama-3.2-3b-instruct:free",
        api_key="secret-token-should-not-leak",
        timeout_seconds=1.0,
        provider_name="openrouter",
    )

    # 1. Timeout -> TimeoutError -> deterministic_fallback in workflow node.
    def _raise_timeout(req, timeout=None):
        raise urllib_error.URLError(socket.timeout("timed out"))

    monkeypatch.setattr("app.agents.llm_adapter.urllib_request.urlopen", _raise_timeout)
    with pytest.raises(TimeoutError):
        adapter.generate(_request())
    update_timeout = generate_recommendation_node(state, adapter=adapter, adapter_policy=policy)
    assert update_timeout["status"] == "completed"
    assert update_timeout["recommendation"].adapter_name == "deterministic_fallback"
    assert "secret-token-should-not-leak" not in (update_timeout["recommendation"].adapter_warning or "")

    # 2. HTTP 429 -> AdapterTransientError.
    def _raise_429(req, timeout=None):
        raise urllib_error.HTTPError(
            req.full_url,
            429,
            "Too Many Requests",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b"rate limit secret-token-should-not-leak"),
        )

    monkeypatch.setattr("app.agents.llm_adapter.urllib_request.urlopen", _raise_429)
    with pytest.raises(AdapterTransientError) as exc_info:
        adapter.generate(_request())
    assert "secret-token-should-not-leak" not in str(exc_info.value)

    # 3. HTTP 401 -> AdapterPermanentError.
    def _raise_401(req, timeout=None):
        raise urllib_error.HTTPError(
            req.full_url,
            401,
            "Unauthorized",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b"invalid key"),
        )

    monkeypatch.setattr("app.agents.llm_adapter.urllib_request.urlopen", _raise_401)
    with pytest.raises(AdapterPermanentError):
        adapter.generate(_request())

    # 4. Malformed JSON output -> AdapterPermanentError -> deterministic_fallback in workflow node.
    def _malformed_response(req, timeout=None):
        envelope = {"choices": [{"message": {"content": "not valid json {{"}}]}
        return _FakeHTTPResponse(json.dumps(envelope).encode("utf-8"))

    monkeypatch.setattr("app.agents.llm_adapter.urllib_request.urlopen", _malformed_response)
    with pytest.raises(AdapterPermanentError):
        adapter.generate(_request())
    update_bad = generate_recommendation_node(state, adapter=adapter, adapter_policy=policy)
    assert update_bad["status"] == "completed"
    assert update_bad["recommendation"].adapter_name == "deterministic_fallback"

    # 5. Syntactically valid JSON with hallucinated fact_id -> grounding fallback.
    def _hallucinated_response(req, timeout=None):
        envelope = {"choices": [{"message": {"content": '{"selected_fact_ids": ["fake:id"]}'}}]}
        return _FakeHTTPResponse(json.dumps(envelope).encode("utf-8"))

    monkeypatch.setattr("app.agents.llm_adapter.urllib_request.urlopen", _hallucinated_response)
    update_halluc = generate_recommendation_node(state, adapter=adapter, adapter_policy=policy)
    assert update_halluc["status"] == "completed"
    assert update_halluc["recommendation"].adapter_name == "deterministic_fallback"
    assert update_halluc["recommendation"].adapter_explanations == []
    assert "grounding verification" in (update_halluc["recommendation"].adapter_warning or "")


def test_llm_enable_fallback_false_fails_closed(monkeypatch) -> None:
    from types import SimpleNamespace
    from app.agents.llm_adapter import AdapterConfigurationError, default_adapter_registry

    settings_no_fallback = SimpleNamespace(
        llm_provider="groq",
        llm_model="llama-3.1-8b-instant",
        llm_base_url="",
        llm_api_key="",
        llm_timeout_seconds=1.0,
        llm_temperature=0.1,
        llm_enable_fallback=False,
    )
    with pytest.raises(AdapterConfigurationError):
        default_adapter_registry.resolve(settings=settings_no_fallback)

    with pytest.raises(AdapterConfigurationError):
        default_adapter_registry.resolve("nonexistent_provider", settings=settings_no_fallback)

    state = _ready_for_allocation().model_copy(update={"allocation_plan": _allocation_plan()})
    adapter = OpenAICompatibleExplanationAdapter(
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.1-8b-instant",
        api_key="secret-token-should-not-leak",
        timeout_seconds=1.0,
        provider_name="groq",
    )
    policy = AdapterExecutionPolicy(max_retries=0, timeout_seconds=1.0, backoff_seconds=0.0)

    def _hallucinated(req, timeout=None):
        return _FakeHTTPResponse(
            json.dumps({"choices": [{"message": {"content": '{"selected_fact_ids": ["fake:id"]}'}}]}).encode("utf-8")
        )

    monkeypatch.setattr("app.agents.llm_adapter.urllib_request.urlopen", _hallucinated)
    with pytest.raises(AdapterPermanentError):
        generate_recommendation_node(
            state,
            adapter=adapter,
            adapter_policy=policy,
            enable_fallback=False,
        )
