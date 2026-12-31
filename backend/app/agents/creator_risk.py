"""Optional M3 creator-risk integration contract and safe resolver (M5-D).

No standalone M3 creator-risk scoring function currently exists under
``backend/app/ml/`` (only campaign-level ``assess_campaign_risk``). This module
defines a strict, offline-safe optional contract so precomputed or
provider-supplied M3 creator-risk outputs can be validated and added to the
immutable Evidence Ledger without modifying M3 files or inventing risk values.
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
    source: str = Field(default="m3_creator_risk", min_length=1, max_length=64)
    is_preliminary: bool = True
    is_synthetic: bool | None = None

    @model_validator(mode="after")
    def _validate_non_empty_content(self) -> "CreatorRiskItem":
        if not self.creator_id.strip():
            raise ValueError("creator_id must not be blank.")
        if self.risk_score is not None and not math.isfinite(self.risk_score):
            raise ValueError("risk_score must be finite.")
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
