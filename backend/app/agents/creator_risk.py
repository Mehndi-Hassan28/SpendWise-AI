"""Creator-risk integration contract, concrete historical provider, and safe resolver.

Implements ``HistoricalCreatorRiskProvider``, a deterministic zero-cost provider
that computes preliminary creator-level risk scores strictly from supplied
creator quality metrics and engagement variance. When metrics are absent, no
risk score or risk level is fabricated.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

CREATOR_RISK_DISTINCTION_CAVEAT = (
    "Creator-level risk assessments are distinct from campaign-level risk scores."
)
CREATOR_RISK_UNAVAILABLE_CAVEAT = (
    "Optional M3 creator-risk output was invalid or unavailable; "
    "continuing without creator-level risk evidence."
)
CREATOR_RISK_PROVENANCE_CAVEAT = (
    "Optional M3 creator-risk output did not match campaign provenance; "
    "continuing without creator-level risk evidence."
)
CREATOR_RISK_PRELIMINARY_CAVEAT = (
    "Creator-level risk outputs are preliminary assessments, not actual outcomes."
)


class CreatorRiskItem(BaseModel):
    """Single creator-level risk record supplied by an M3 creator-risk output."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    creator_id: str = Field(min_length=1, max_length=128)
    risk_score: float | None = Field(default=None, ge=0.0, le=1.0)
    risk_level: Literal["LOW", "MEDIUM", "HIGH"] | None = None
    explanation: str | None = Field(default=None, max_length=1000)
    supporting_metrics: dict[str, float] = Field(default_factory=dict)
    source: str = Field(default="m3_creator_risk", min_length=1, max_length=64)
    is_preliminary: bool = True
    is_synthetic: bool | None = None

    @model_validator(mode="after")
    def _validate_non_empty_content(self) -> "CreatorRiskItem":
        if not self.creator_id.strip():
            raise ValueError("creator_id must not be blank.")
        if self.risk_score is not None and not math.isfinite(self.risk_score):
            raise ValueError("risk_score must be finite.")
        if any(not math.isfinite(value) for value in self.supporting_metrics.values()):
            raise ValueError("supporting_metrics values must be finite.")
        has_explanation = bool(self.explanation and self.explanation.strip())
        if self.risk_score is None and self.risk_level is None and not has_explanation:
            raise ValueError(
                "CreatorRiskItem must include at least one of risk_score, risk_level, or explanation."
            )
        return self


class CreatorRiskAssessment(BaseModel):
    """Collection of optional M3 creator-level risk records."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    creator_risks: list[CreatorRiskItem] = Field(default_factory=list, max_length=200)
    risk_model_version: str | None = Field(default=None, max_length=64)
    is_preliminary: bool = True
    is_synthetic: bool | None = None
    warnings: list[str] = Field(default_factory=list, max_length=100)


class CreatorRiskProvider(Protocol):
    """Optional provider interface wrapping an M3 creator-risk service."""

    def assess(
        self,
        creator_ids: Sequence[str],
        *,
        context: Mapping[str, Any] | None = None,
    ) -> CreatorRiskAssessment | Mapping[str, Any] | None:
        """Return creator-level risk records, or ``None`` if unavailable."""
        ...


CREATOR_RISK_MODEL_VERSION = "m5-historical-creator-risk-v1"
CREATOR_RISK_LOW_MAX = 0.34
CREATOR_RISK_MEDIUM_MAX = 0.67
SUSPICIOUS_SPIKE_PENALTY = 0.20

_HISTORICAL_RISK_WEIGHTS: dict[str, float] = {
    "engagement_volatility": 0.30,
    "trust_deficit": 0.25,
    "authenticity_deficit": 0.20,
    "brand_safety_deficit": 0.15,
    "historical_rate_cv": 0.10,
}


def _finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _unit_float(value: Any) -> float | None:
    parsed = _finite_float(value)
    if parsed is None or parsed < 0.0 or parsed > 1.0:
        return None
    return parsed


def _score_to_risk_level(score: float) -> Literal["LOW", "MEDIUM", "HIGH"]:
    if score < CREATOR_RISK_LOW_MAX:
        return "LOW"
    if score < CREATOR_RISK_MEDIUM_MAX:
        return "MEDIUM"
    return "HIGH"


def _extract_creator_metrics_map(context: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    """Index per-creator metric mappings supplied via workflow context."""
    indexed: dict[str, Mapping[str, Any]] = {}
    if not isinstance(context, Mapping):
        return indexed

    by_id = context.get("creators_by_id")
    if isinstance(by_id, Mapping):
        for key, value in by_id.items():
            if isinstance(value, Mapping):
                indexed[str(key)] = value

    for list_key in ("creators", "candidates", "creator_metrics"):
        items = context.get(list_key)
        if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
            continue
        for item in items:
            if not isinstance(item, Mapping):
                continue
            cid = item.get("creator_id")
            if cid is None or not str(cid).strip():
                continue
            existing = indexed.get(str(cid))
            if existing is None:
                indexed[str(cid)] = item
            else:
                merged = dict(existing)
                for k, v in item.items():
                    if merged.get(k) is None and v is not None:
                        merged[k] = v
                indexed[str(cid)] = merged
    return indexed


def _historical_rate_cv(metrics: Mapping[str, Any]) -> float | None:
    """Compute bounded coefficient of variation from historical engagement rates or std."""
    raw_rates = metrics.get("historical_engagement_rates")
    if isinstance(raw_rates, Sequence) and not isinstance(raw_rates, (str, bytes)):
        rates = [val for item in raw_rates if (val := _unit_float(item)) is not None]
        if len(rates) >= 2:
            mean = sum(rates) / len(rates)
            if mean > 0.0:
                variance = sum((r - mean) ** 2 for r in rates) / len(rates)
                return min(1.0, math.sqrt(variance) / mean)
            return 0.0

    std_val = _finite_float(metrics.get("engagement_rate_std"))
    mean_val = _unit_float(metrics.get("historical_avg_engagement_rate"))
    if mean_val is None:
        mean_val = _unit_float(metrics.get("engagement_rate"))
    if std_val is not None and std_val >= 0.0 and mean_val is not None and mean_val > 0.0:
        return min(1.0, std_val / mean_val)
    return None


class HistoricalCreatorRiskProvider:
    """Deterministic creator-level risk scorer using available metrics and variance.

    Never calls external APIs and never fabricates scores when a creator has no
    usable risk signals. Weights are re-normalized across available signals only.
    """

    def __init__(self, *, model_version: str = CREATOR_RISK_MODEL_VERSION) -> None:
        self.model_version = model_version

    def _score_creator(
        self,
        creator_id: str,
        metrics: Mapping[str, Any] | None,
        *,
        is_synthetic: bool | None,
    ) -> CreatorRiskItem:
        if not isinstance(metrics, Mapping):
            return CreatorRiskItem(
                creator_id=creator_id,
                risk_score=None,
                risk_level=None,
                explanation=(
                    "Insufficient creator metrics or variance data to compute "
                    "creator-level risk."
                ),
                source="m3_creator_risk",
                is_preliminary=True,
                is_synthetic=is_synthetic,
            )

        signals: dict[str, float] = {}
        volatility = _unit_float(metrics.get("engagement_volatility"))
        if volatility is not None:
            signals["engagement_volatility"] = volatility

        trust = _unit_float(metrics.get("trust_score"))
        if trust is not None:
            signals["trust_deficit"] = 1.0 - trust

        authenticity = _unit_float(metrics.get("audience_authenticity_score"))
        if authenticity is not None:
            signals["authenticity_deficit"] = 1.0 - authenticity

        brand_safety = _unit_float(metrics.get("brand_safety_score"))
        if brand_safety is not None:
            signals["brand_safety_deficit"] = 1.0 - brand_safety

        rate_cv = _historical_rate_cv(metrics)
        if rate_cv is not None:
            signals["historical_rate_cv"] = rate_cv

        spike_flag = metrics.get("suspicious_spike_flag") is True

        if not signals and not spike_flag:
            return CreatorRiskItem(
                creator_id=creator_id,
                risk_score=None,
                risk_level=None,
                explanation=(
                    "Insufficient creator metrics or variance data to compute "
                    "creator-level risk."
                ),
                source="m3_creator_risk",
                is_preliminary=True,
                is_synthetic=is_synthetic,
            )

        if signals:
            total_weight = sum(_HISTORICAL_RISK_WEIGHTS[name] for name in signals)
            base_score = (
                sum(signals[name] * _HISTORICAL_RISK_WEIGHTS[name] for name in signals)
                / total_weight
            )
        else:
            base_score = 0.0

        final_score = round(
            min(1.0, max(0.0, base_score + (SUSPICIOUS_SPIKE_PENALTY if spike_flag else 0.0))),
            6,
        )
        level = _score_to_risk_level(final_score)
        signal_count = len(signals)
        details = [f"{name}={val:.3f}" for name, val in sorted(signals.items())]
        supporting_metrics = dict(signals)
        if spike_flag:
            details.append(f"suspicious_spike_penalty={SUSPICIOUS_SPIKE_PENALTY:.2f}")
            supporting_metrics["suspicious_spike_penalty"] = SUSPICIOUS_SPIKE_PENALTY
        total_possible = len(_HISTORICAL_RISK_WEIGHTS)
        explanation = (
            f"Deterministic historical creator risk from {signal_count}/{total_possible} "
            f"signals ({', '.join(details)})."
        )
        return CreatorRiskItem(
            creator_id=creator_id,
            risk_score=final_score,
            risk_level=level,
            explanation=explanation,
            supporting_metrics=supporting_metrics,
            source="m3_creator_risk",
            is_preliminary=True,
            is_synthetic=is_synthetic,
        )

    def assess(
        self,
        creator_ids: Sequence[str],
        *,
        context: Mapping[str, Any] | None = None,
    ) -> CreatorRiskAssessment | None:
        cleaned_ids = [cid.strip() for cid in creator_ids if isinstance(cid, str) and cid.strip()]
        if not cleaned_ids:
            return None

        raw_syn = context.get("is_synthetic") if isinstance(context, Mapping) else None
        is_synthetic = raw_syn if isinstance(raw_syn, bool) else None
        metrics_by_id = _extract_creator_metrics_map(context)

        items: list[CreatorRiskItem] = []
        warnings: list[str] = []
        missing_count = 0
        for cid in cleaned_ids:
            item = self._score_creator(cid, metrics_by_id.get(cid), is_synthetic=is_synthetic)
            if item.risk_score is None:
                missing_count += 1
            items.append(item)

        if missing_count:
            warnings.append(
                f"Creator-level risk metrics were unavailable for {missing_count} "
                f"of {len(cleaned_ids)} selected creator(s)."
            )

        return CreatorRiskAssessment(
            creator_risks=items,
            risk_model_version=self.model_version,
            is_preliminary=True,
            is_synthetic=is_synthetic,
            warnings=warnings,
        )


def _validate_creator_risk_payload(
    raw: Any,
    *,
    expected_is_synthetic: bool | None,
) -> tuple[CreatorRiskAssessment | None, str | None, str | None]:
    """Validate optional creator-risk data strictly without inventing values.

    Returns ``(assessment, caveat, error_category)``.
    """
    try:
        validated = (
            raw
            if isinstance(raw, CreatorRiskAssessment)
            else CreatorRiskAssessment.model_validate(raw)
        )
    except (ValidationError, ValueError, TypeError):
        return None, CREATOR_RISK_UNAVAILABLE_CAVEAT, "invalid_creator_risk"

    if not validated.creator_risks:
        return None, None, None

    if expected_is_synthetic is not None:
        if validated.is_synthetic is not None and validated.is_synthetic != expected_is_synthetic:
            return None, CREATOR_RISK_PROVENANCE_CAVEAT, "provenance_mismatch"
        for item in validated.creator_risks:
            if item.is_synthetic is not None and item.is_synthetic != expected_is_synthetic:
                return None, CREATOR_RISK_PROVENANCE_CAVEAT, "provenance_mismatch"

    return validated, None, None


def resolve_optional_creator_risk(
    *,
    precomputed: Any = None,
    provider: CreatorRiskProvider | None = None,
    creator_ids: Sequence[str] = (),
    context: Mapping[str, Any] | None = None,
    expected_is_synthetic: bool | None = None,
) -> tuple[CreatorRiskAssessment | None, list[str], str | None]:
    """Resolve optional creator-risk evidence without rerunning M3 when precomputed.

    Never raises for missing, invalid, or failing optional creator-risk inputs.
    Returns ``(assessment, caveats, error_category)``.
    """
    if precomputed is not None:
        assessment, caveat, error_category = _validate_creator_risk_payload(
            precomputed,
            expected_is_synthetic=expected_is_synthetic,
        )
        return assessment, ([caveat] if caveat else []), error_category

    if provider is None or not creator_ids:
        return None, [], None

    try:
        raw = provider.assess(tuple(creator_ids), context=context)
    except Exception:
        return None, [CREATOR_RISK_UNAVAILABLE_CAVEAT], "creator_risk_provider_error"

    if raw is None:
        return None, [], None

    assessment, caveat, error_category = _validate_creator_risk_payload(
        raw,
        expected_is_synthetic=expected_is_synthetic,
    )
    return assessment, ([caveat] if caveat else []), error_category
