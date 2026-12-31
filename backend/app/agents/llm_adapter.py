"""Provider-neutral, grounded explanation adapter contracts, registry, and runner.

Adapters select references to supplied facts. They do not create facts or
return free-form claims, so workflow metrics and risk results remain sourced
from the existing M3/M4 outputs.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import re
import threading
import time
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

_CONTROL_CHARS_RE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]"
)

DEFAULT_ADAPTER_NAME = "deterministic_mock"
DEFAULT_MAX_CONCURRENT_ADAPTER_EXECUTIONS = 4
MAX_CONFIGURABLE_CONCURRENT_ADAPTER_EXECUTIONS = 32

ExplanationFactCategory = Literal[
    "creator_performance",
    "budget",
    "risk",
    "prediction",
    "suggestion",
    "caveat",
    "provenance",
]


class AdapterTransientError(RuntimeError):
    """Retryable transient error raised by an explanation adapter."""


class AdapterPermanentError(ValueError):
    """Non-retryable validation, authentication, or grounding error."""


class AdapterConfigurationError(AdapterPermanentError):
    """Non-retryable error raised when a provider is missing credentials or config."""


class AdapterCapacityExhaustedError(RuntimeError):
    """Non-retryable error raised when global adapter execution capacity is full."""


class AdapterConcurrencyLimiter:
    """Process-wide bounded execution bulkhead using non-blocking slot acquisition.

    Python cannot forcibly terminate a running synchronous adapter thread. The
    per-call timeout limits caller waiting time, while this cap bounds the
    maximum number of live daemon adapter worker threads consuming resources.
    """

    def __init__(
        self,
        max_concurrent: int = DEFAULT_MAX_CONCURRENT_ADAPTER_EXECUTIONS,
    ) -> None:
        if (
            isinstance(max_concurrent, bool)
            or not isinstance(max_concurrent, int)
            or max_concurrent < 1
            or max_concurrent > MAX_CONFIGURABLE_CONCURRENT_ADAPTER_EXECUTIONS
        ):
            raise ValueError(
                f"max_concurrent must be an integer between 1 and "
                f"{MAX_CONFIGURABLE_CONCURRENT_ADAPTER_EXECUTIONS}."
            )
        self._max_concurrent = max_concurrent
        self._lock = threading.Lock()
        self._active = 0

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active

    def try_acquire(self) -> bool:
        """Acquire one execution slot immediately, or return False if saturated."""
        with self._lock:
            if self._active >= self._max_concurrent:
                return False
            self._active += 1
            return True

    def release(self) -> None:
        """Release one execution slot after the worker has actually exited."""
        with self._lock:
            if self._active > 0:
                self._active -= 1


default_adapter_limiter = AdapterConcurrencyLimiter()


class AdapterExecutionPolicy(BaseModel):
    """Strictly bounded retry and timeout limits for explanation adapters."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    max_retries: int = Field(default=1, ge=0, le=3)
    timeout_seconds: float = Field(default=2.0, gt=0.0, le=10.0)
    backoff_seconds: float = Field(default=0.05, ge=0.0, le=0.5)


def resolve_adapter_policy(settings: Any | None = None) -> AdapterExecutionPolicy:
    """Build a bounded ``AdapterExecutionPolicy`` from runtime settings when available."""
    if settings is None:
        try:
            from app.core.config import get_settings

            settings = get_settings()
        except Exception:
            return AdapterExecutionPolicy()

    raw_timeout = getattr(settings, "llm_timeout_seconds", 2.0)
    raw_retries = getattr(settings, "llm_max_retries", 1)
    try:
        timeout = min(max(float(raw_timeout), 0.01), 10.0)
        retries = min(max(int(raw_retries), 0), 3)
        return AdapterExecutionPolicy(timeout_seconds=timeout, max_retries=retries)
    except (TypeError, ValueError):
        return AdapterExecutionPolicy()


class GroundedExplanationFact(BaseModel):
    """One canonical claim already supported by workflow output data."""

    model_config = ConfigDict(extra="forbid")

    fact_id: str = Field(min_length=1, max_length=128)
    category: ExplanationFactCategory
    text: str = Field(min_length=1, max_length=2000)
    source: str | None = Field(default=None, min_length=1, max_length=64)


class CampaignExplanationInput(BaseModel):
    """Complete approved evidence set available to an explanation adapter."""

    model_config = ConfigDict(extra="forbid")

    facts: list[GroundedExplanationFact] = Field(min_length=1, max_length=500)
    provenance_label: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def _require_unique_fact_ids(self) -> "CampaignExplanationInput":
        ids = [fact.fact_id for fact in self.facts]
        if len(ids) != len(set(ids)):
            raise ValueError("Explanation fact_id values must be unique.")
        return self


class CampaignExplanationOutput(BaseModel):
    """Structured adapter response restricted to references to supplied facts."""

    model_config = ConfigDict(extra="forbid")

    selected_fact_ids: list[str] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _require_unique_selected_ids(self) -> "CampaignExplanationOutput":
        if len(self.selected_fact_ids) != len(set(self.selected_fact_ids)):
            raise ValueError("selected_fact_ids must not contain duplicates.")
        return self


class CampaignExplanationAdapter(Protocol):
    """Replaceable synchronous adapter for selecting grounded explanations."""

    name: str

    def generate(self, request: CampaignExplanationInput) -> CampaignExplanationOutput:
        """Return references to facts in ``request``; never add new claims."""
        ...


class MockCampaignExplanationAdapter:
    """Stable local adapter that returns all supplied fact IDs in source order."""

    name = DEFAULT_ADAPTER_NAME

    def generate(self, request: CampaignExplanationInput) -> CampaignExplanationOutput:
        return CampaignExplanationOutput(
            selected_fact_ids=[fact.fact_id for fact in request.facts]
        )


AdapterFactory = Callable[[], CampaignExplanationAdapter]


class ExplanationAdapterRegistry:
    """Offline-first registry resolving named explanation adapters safely."""

    def __init__(self) -> None:
        self._factories: dict[str, AdapterFactory] = {}
        self.register(DEFAULT_ADAPTER_NAME, MockCampaignExplanationAdapter)

    def register(
        self,
        name: str,
        factory: AdapterFactory,
        *,
        overwrite: bool = False,
    ) -> None:
        if not isinstance(name, str):
            raise ValueError("Adapter name must be a non-empty string.")
        normalized = name.strip()
        if not normalized:
            raise ValueError("Adapter name must not be blank.")
        if normalized in self._factories and not overwrite:
            raise ValueError("An adapter with this name is already registered.")
        self._factories[normalized] = factory

    def available(self) -> tuple[str, ...]:
        """Return registered adapter names in deterministic sorted order."""
        return tuple(sorted(self._factories))

    def resolve(
        self,
        name: str | None = None,
        *,
        settings: Any | None = None,
    ) -> tuple[CampaignExplanationAdapter, str | None]:
        """Resolve a registered adapter, falling back safely to ``deterministic_mock``."""
        if name is None or (isinstance(name, str) and not name.strip()):
            if settings is not None:
                provider = str(getattr(settings, "llm_provider", "mock") or "mock").strip().lower()
                api_key_obj = getattr(settings, "llm_api_key", None)
                api_key = (
                    api_key_obj.get_secret_value().strip()
                    if hasattr(api_key_obj, "get_secret_value")
                    else str(api_key_obj or "").strip()
                )
                if provider not in {"", "mock", DEFAULT_ADAPTER_NAME}:
                    if not api_key:
                        return (
                            MockCampaignExplanationAdapter(),
                            "LLM provider API key is not configured; using deterministic_mock fallback.",
                        )
                    if provider not in self._factories:
                        return (
                            MockCampaignExplanationAdapter(),
                            "Requested LLM provider adapter is unavailable; using deterministic_mock fallback.",
                        )
                    name = provider
            if name is None or (isinstance(name, str) and not name.strip()):
                return MockCampaignExplanationAdapter(), None
        if not isinstance(name, str):
            return (
                MockCampaignExplanationAdapter(),
                "Requested explanation adapter is unavailable; using deterministic_mock.",
            )
        normalized = name.strip()
        factory = self._factories.get(normalized)
        if factory is None:
            return (
                MockCampaignExplanationAdapter(),
                "Requested explanation adapter is unavailable; using deterministic_mock.",
            )
        try:
            adapter = factory()
            adapter_name = getattr(adapter, "name", None)
            generate_fn = getattr(adapter, "generate", None)
            if not isinstance(adapter_name, str) or not adapter_name.strip() or not callable(generate_fn):
                raise AdapterPermanentError("Invalid adapter instance.")
            return adapter, None
        except Exception:
            return (
                MockCampaignExplanationAdapter(),
                "Requested explanation adapter failed to initialize; using deterministic_mock.",
            )


default_adapter_registry = ExplanationAdapterRegistry()


def _is_retryable_adapter_error(exc: BaseException) -> bool:
    """Return True only for bounded, transient adapter failures."""
    if isinstance(
        exc,
        (
            AdapterPermanentError,
            AdapterCapacityExhaustedError,
            ValidationError,
            ValueError,
            PermissionError,
        ),
    ):
        return False
    return isinstance(exc, (AdapterTransientError, TimeoutError, ConnectionError))


def execute_adapter_with_policy(
    adapter: CampaignExplanationAdapter,
    request: CampaignExplanationInput,
    *,
    policy: AdapterExecutionPolicy | None = None,
    limiter: AdapterConcurrencyLimiter | None = None,
) -> tuple[Any, int]:
    """Execute ``adapter.generate`` using a globally bounded daemon-thread bulkhead.

    Python cannot forcibly terminate a running synchronous adapter thread. The
    timeout limits how long the caller waits; ``limiter`` caps total concurrent
    daemon workers so hung calls cannot accumulate threads or block shutdown.

    A timed-out attempt does **not** retry because its previous worker may still
    be running. Eligible transient failures are retried only after the previous
    worker has genuinely finished and released its execution slot.

    Returns ``(raw_output, attempts_used)``.
    """
    active_policy = policy or AdapterExecutionPolicy()
    active_limiter = limiter or default_adapter_limiter
    max_attempts = active_policy.max_retries + 1

    for attempt in range(max_attempts):
        if not active_limiter.try_acquire():
            raise AdapterCapacityExhaustedError(
                "Explanation adapter execution capacity is exhausted."
            )

        done = threading.Event()
        outcome: dict[str, Any] = {}

        def _run_worker() -> None:
            try:
                outcome["value"] = adapter.generate(request)
            except BaseException as worker_exc:  # noqa: BLE001 - transferred to caller
                outcome["error"] = worker_exc
            finally:
                # Release the slot before signalling completion so the caller
                # sees freed capacity immediately after ``done.wait()`` returns.
                active_limiter.release()
                done.set()

        worker = threading.Thread(
            target=_run_worker,
            daemon=True,
            name="spendwise-adapter-worker",
        )
        try:
            worker.start()
        except Exception:
            active_limiter.release()
            raise

        finished = done.wait(timeout=active_policy.timeout_seconds)
        if not finished:
            # Caller timed out while worker may still be running: do NOT release
            # the slot and do NOT retry to prevent overlapping hung workers.
            raise TimeoutError("Explanation adapter execution timed out.")

        if "error" in outcome:
            exc = outcome["error"]
            if not isinstance(exc, Exception):
                raise AdapterPermanentError("Explanation adapter execution aborted.") from exc
            if not _is_retryable_adapter_error(exc):
                raise exc
            if attempt + 1 >= max_attempts:
                raise exc
            delay = min(active_policy.backoff_seconds * (2**attempt), 0.5)
            if delay > 0:
                time.sleep(delay)
            continue

        return outcome["value"], attempt + 1

    raise AdapterTransientError("Explanation adapter exhausted all retry attempts.")


def verify_grounded_adapter_output(
    raw_output: Any,
    facts_by_id: Mapping[str, str],
    *,
    mandatory_fact_ids: Sequence[str] = (),
) -> tuple[str, ...]:
    """Strictly verify adapter-selected fact IDs against the immutable Evidence Ledger.

    Rejects unknown, duplicate, malformed, or control-character-altered fact IDs
    and preserves mandatory provenance/warning fact IDs.
    """
    try:
        output = CampaignExplanationOutput.model_validate(raw_output)
    except ValidationError as exc:
        raise AdapterPermanentError("Adapter output failed schema validation.") from exc

    verified: list[str] = []
    seen: set[str] = set()
    for fact_id in output.selected_fact_ids:
        if not isinstance(fact_id, str) or not fact_id:
            raise AdapterPermanentError("Adapter returned an invalid fact ID.")
        if fact_id != fact_id.strip() or _CONTROL_CHARS_RE.search(fact_id):
            raise AdapterPermanentError("Adapter returned a malformed fact ID.")
        if fact_id in seen:
            raise AdapterPermanentError("Adapter returned duplicate fact IDs.")
        if fact_id not in facts_by_id:
            raise AdapterPermanentError("Adapter referenced facts outside the allowed evidence set.")
        seen.add(fact_id)
        verified.append(fact_id)

    for mandatory_id in mandatory_fact_ids:
        if mandatory_id in facts_by_id and mandatory_id not in seen:
            seen.add(mandatory_id)
            verified.append(mandatory_id)

    return tuple(verified)
