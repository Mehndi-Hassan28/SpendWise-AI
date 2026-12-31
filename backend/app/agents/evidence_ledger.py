"""Immutable Evidence Ledger and stable semantic fact IDs for M5-A explanations.

Builds a tamper-resistant, offline-first evidence ledger exclusively from
already-computed M3/M4 outputs and workflow provenance. Never calls external
services or invents missing metrics.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agents.llm_adapter import (
    CampaignExplanationInput,
    ExplanationFactCategory,
    GroundedExplanationFact,
)

if TYPE_CHECKING:
    from app.agents.creator_risk import CreatorRiskAssessment
    from app.agents.workflow import CampaignAnalysisState, RecommendationSummary
    from app.optimization.allocation_service import CreatorAllocationPlan
    from app.schemas.ml import CampaignPredictionResponse, CampaignRiskResponse

MAX_LEDGER_ENTRIES = 500
MAX_FACT_ID_LENGTH = 128

EvidenceSource = Literal[
    "m3_4_prediction",
    "m3_5_campaign_risk",
    "m3_creator_risk",
    "m4_3_allocation",
    "m4_3_risk",
    "request_provenance",
    "workflow_recommendation",
]

# Strips ASCII control chars, C1 controls, zero-width chars, BOM, and bidi overrides.
_CONTROL_CHAR_PATTERN = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]+"
)
_WHITESPACE_PATTERN = re.compile(r"\s+")
_SAFE_ID_CHARS_PATTERN = re.compile(r"[^a-z0-9._:-]+")
_REPEATED_SEP_PATTERN = re.compile(r"[:._-]{2,}")

SYNTHETIC_CAVEAT_TEXT = "This workflow result uses synthetic data."
PRELIMINARY_CAVEAT_TEXT = (
    "Model-based performance outputs are preliminary predictions, not actual results."
)

_SINGLETON_MANDATORY_IDS = frozenset(
    {
        "caveat:synthetic_data",
        "caveat:preliminary_predictions",
        "caveat:creator_risk_preliminary",
        "caveat:creator_risk_distinction",
        "caveat:evidence_truncated",
        "provenance:summary",
    }
)

_OPTIONAL_CATEGORY_PRIORITY: dict[ExplanationFactCategory, int] = {
    "budget": 0,
    "prediction": 1,
    "risk": 2,
    "creator_performance": 3,
    "suggestion": 4,
    "caveat": 5,
    "provenance": 6,
}

_HASH_WIDTHS: tuple[int, ...] = (6, 8, 12, 16, 24, 32)


def strip_control_chars(value: str | None) -> str:
    """Remove control, C1, zero-width, BOM, and bidi chars without altering valid text."""
    if not isinstance(value, str):
        return ""
    return _CONTROL_CHAR_PATTERN.sub("", value)


def preserve_entity_id(value: str | None) -> str | None:
    """Preserve an identifier's casing, punctuation, and length while stripping unsafe controls."""
    cleaned = strip_control_chars(value).strip()
    return cleaned or None


def sanitize_text(
    value: str | None,
    *,
    max_length: int = 2000,
    fallback: str = "unknown",
) -> str:
    """Remove control/bidi/zero-width chars, collapse whitespace, and cap length."""
    if not isinstance(value, str):
        return fallback
    cleaned = _CONTROL_CHAR_PATTERN.sub(" ", value)
    cleaned = _WHITESPACE_PATTERN.sub(" ", cleaned).strip()
    if not cleaned:
        return fallback
    if len(cleaned) > max_length:
        return cleaned[:max_length].rstrip()
    return cleaned


def sanitize_identifier(
    value: str | None,
    *,
    max_length: int = 64,
    fallback: str = "unknown",
) -> str:
    """Normalize an untrusted identifier into a safe slug for use inside a semantic fact ID."""
    if not isinstance(value, str):
        return fallback
    cleaned = _CONTROL_CHAR_PATTERN.sub("", value).strip().lower()
    cleaned = _SAFE_ID_CHARS_PATTERN.sub("-", cleaned)
    cleaned = _REPEATED_SEP_PATTERN.sub("-", cleaned).strip(":._-")
    if not cleaned:
        return fallback
    if len(cleaned) > max_length:
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:6]
        keep = max(1, max_length - 7)
        cleaned = f"{cleaned[:keep].rstrip(':._-')}-{digest}"
    return cleaned


def fact_slug_hash(text: str) -> str:
    """Return a deterministic 8-char SHA-256 hex digest for stable dynamic fact IDs."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def format_provenance_label(
    *,
    is_synthetic: bool,
    is_preliminary: bool,
    data_source: str,
) -> str:
    """Build the canonical provenance label from verified provenance flags."""
    safe_data_source = sanitize_text(data_source, max_length=128, fallback="unknown")
    parts = [
        "synthetic data" if is_synthetic else "non-synthetic data",
        "preliminary predictions" if is_preliminary else "prediction status unavailable",
        f"source: {safe_data_source}",
    ]
    return "; ".join(parts)


class StructuredEvidenceItem(BaseModel):
    """Explicitly tagged evidence record avoiding wording-dependent classification."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_id: str = Field(min_length=1, max_length=MAX_FACT_ID_LENGTH)
    category: ExplanationFactCategory
    source: EvidenceSource
    text: str = Field(min_length=1, max_length=2000)
    entity_id: str | None = Field(default=None, min_length=1)
    mandatory: bool = False
    raw_key: str | None = None


class EvidenceEntry(BaseModel):
    """Single immutable, provenance-tagged fact derived from verified workflow outputs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fact_id: str = Field(min_length=1, max_length=MAX_FACT_ID_LENGTH)
    category: ExplanationFactCategory
    source: EvidenceSource
    text: str = Field(min_length=1, max_length=2000)
    is_synthetic: bool
    is_preliminary: bool
    mandatory: bool = False
    entity_id: str | None = Field(default=None, min_length=1)
    data_origin: str = Field(min_length=1, max_length=128)


class EvidenceLedger(BaseModel):
    """Immutable collection of grounded evidence entries backing an explanation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entries: tuple[EvidenceEntry, ...] = Field(min_length=1, max_length=MAX_LEDGER_ENTRIES)
    is_synthetic: bool
    is_preliminary: bool
    data_source: str = Field(min_length=1, max_length=128)
    provenance_label: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def _validate_unique_fact_ids(self) -> "EvidenceLedger":
        ids = [entry.fact_id for entry in self.entries]
        if len(ids) != len(set(ids)):
            raise ValueError("Evidence ledger fact_id values must be unique.")
        return self

    def get(self, fact_id: str) -> EvidenceEntry | None:
        """Look up an entry by semantic fact ID."""
        for entry in self.entries:
            if entry.fact_id == fact_id:
                return entry
        return None

    def facts_by_id(self) -> dict[str, str]:
        """Return a fresh allow-list snapshot mapping fact_id to canonical text."""
        return {entry.fact_id: entry.text for entry in self.entries}

    def mandatory_fact_ids(self) -> tuple[str, ...]:
        """Return IDs of provenance, synthetic, and preliminary facts that must stay visible."""
        return tuple(entry.fact_id for entry in self.entries if entry.mandatory)

    def to_adapter_input(self) -> CampaignExplanationInput:
        """Export an adapter-safe input payload preserving semantic IDs and sources."""
        return CampaignExplanationInput(
            facts=[
                GroundedExplanationFact(
                    fact_id=entry.fact_id,
                    category=entry.category,
                    text=entry.text,
                    source=entry.source,
                )
                for entry in self.entries
            ],
            provenance_label=self.provenance_label,
        )


@dataclass(frozen=True)
class _CandidateEntry:
    base_id: str
    raw_key: str
    category: ExplanationFactCategory
    source: EvidenceSource
    text: str
    mandatory: bool
    entity_id: str | None
    order: int


def _suffixed_fact_id(base_id: str, digest: str) -> str:
    keep = max(1, MAX_FACT_ID_LENGTH - len(digest) - 1)
    return f"{base_id[:keep].rstrip(':._-')}-{digest}"


def _resolve_order_independent_ids(candidates: Sequence[_CandidateEntry]) -> list[str]:
    """Assign unique, order-independent semantic fact IDs to all candidates.

    Unique ``base_id`` values stay clean and readable. Any colliding group receives
    deterministic SHA-256 suffixes for *every* member in the group, independent of
    input ordering.
    """
    assigned = [c.base_id[:MAX_FACT_ID_LENGTH] for c in candidates]
    attempt = 0

    while True:
        counts = Counter(assigned)
        colliding_indices = [idx for idx, fid in enumerate(assigned) if counts[fid] > 1]
        if not colliding_indices:
            return assigned

        # Group colliding entries by their current assigned ID.
        groups: dict[str, list[int]] = {}
        for idx in colliding_indices:
            groups.setdefault(assigned[idx], []).append(idx)

        for group_indices in groups.values():
            if attempt == 0:
                for idx in group_indices:
                    c = candidates[idx]
                    digest = hashlib.sha256(c.raw_key.encode("utf-8")).hexdigest()[:6]
                    assigned[idx] = _suffixed_fact_id(c.base_id, digest)
            elif attempt <= len(_HASH_WIDTHS):
                width = _HASH_WIDTHS[attempt - 1]
                for idx in group_indices:
                    c = candidates[idx]
                    payload = f"{c.raw_key}\x00{c.text}\x00{c.category}\x00{c.source}"
                    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:width]
                    assigned[idx] = _suffixed_fact_id(c.base_id, digest)
            else:
                ordered = sorted(
                    group_indices,
                    key=lambda idx: (
                        candidates[idx].raw_key,
                        candidates[idx].text,
                        candidates[idx].category,
                        candidates[idx].source,
                    ),
                )
                for pos, idx in enumerate(ordered, start=1):
                    c = candidates[idx]
                    assigned[idx] = _suffixed_fact_id(c.base_id, f"d{pos}")
        attempt += 1


def extract_risk_evidence_items(
    label: str,
    risk_data: Mapping[str, Any] | None,
    *,
    prefix: str,
    source: EvidenceSource,
) -> list[StructuredEvidenceItem]:
    """Build explicitly classified risk evidence items directly from risk assessment data."""
    if not risk_data:
        return []
    items: list[StructuredEvidenceItem] = []

    score = risk_data.get("overall_risk_score")
    level = risk_data.get("overall_risk_level")
    if isinstance(score, (int, float)) and isinstance(level, str):
        text = sanitize_text(f"{label}: risk level {level}, score {score:.3f}.", max_length=2000, fallback="")
        if text:
            items.append(
                StructuredEvidenceItem(
                    base_id=f"{prefix}:overall",
                    category="risk",
                    source=source,
                    text=text,
                )
            )

    summary = risk_data.get("summary")
    if isinstance(summary, str) and summary:
        text = sanitize_text(f"{label}: {summary}", max_length=2000, fallback="")
        if text:
            items.append(
                StructuredEvidenceItem(
                    base_id=f"{prefix}:summary",
                    category="risk",
                    source=source,
                    text=text,
                )
            )

    factors = risk_data.get("risk_factors")
    if isinstance(factors, Mapping):
        for name, factor in sorted(factors.items()):
            if isinstance(factor, Mapping):
                explanation = factor.get("explanation")
                if isinstance(explanation, str) and explanation:
                    text = sanitize_text(
                        f"{label} factor {name}: {explanation}",
                        max_length=2000,
                        fallback="",
                    )
                    if text:
                        slug = sanitize_identifier(name, max_length=48, fallback="unknown")
                        items.append(
                            StructuredEvidenceItem(
                                base_id=f"{prefix}:factor:{slug}",
                                category="risk",
                                source=source,
                                text=text,
                                entity_id=preserve_entity_id(name),
                                raw_key=f"{prefix}:factor|{name}",
                            )
                        )
    return items


def format_allocation_roster_text(selected_creator_count: int) -> str:
    """Format the canonical roster count statement for M4.3 allocation."""
    return f"M4.3 selected {selected_creator_count} creator(s) for the recommended allocation."


def format_allocation_metrics_text(
    *,
    expected_impressions: float | None,
    expected_engagements: float | None,
    expected_engagement_rate: float | None,
) -> str | None:
    """Format the canonical M4.3 aggregate predicted metrics statement, if present."""
    parts: list[str] = []
    if expected_impressions is not None:
        parts.append(f"{expected_impressions:,.0f} expected impressions")
    if expected_engagements is not None:
        parts.append(f"{expected_engagements:,.0f} expected engagements")
    if expected_engagement_rate is not None:
        parts.append(f"{expected_engagement_rate:.2%} expected engagement rate")
    if not parts:
        return None
    return (
        "M4.3 expected outcomes for the selected allocation: "
        + ", ".join(parts)
        + ". These are predicted outcomes, not actual campaign results."
    )


def format_campaign_prediction_text(
    *,
    expected_impressions: float | None,
    expected_engagements: float | None,
    expected_engagement_rate: float | None,
) -> str | None:
    """Format the canonical M3.4 campaign-level prediction statement, if present."""
    parts: list[str] = []
    if expected_impressions is not None:
        parts.append(f"{expected_impressions:,.0f} expected impressions")
    if expected_engagements is not None:
        parts.append(f"{expected_engagements:,.0f} expected engagements")
    if expected_engagement_rate is not None:
        parts.append(f"{expected_engagement_rate:.2%} expected engagement rate")
    if not parts:
        return None
    return (
        "M3.4 campaign-level prediction for the original input creator set: "
        + ", ".join(parts)
        + ". This is a prediction, not an actual campaign outcome."
    )


def _index_outputs_evidence(
    *,
    plan: CreatorAllocationPlan | None,
    campaign_prediction: CampaignPredictionResponse | None,
    risk_assessment: CampaignRiskResponse | None,
) -> tuple[dict[str, StructuredEvidenceItem], dict[str, StructuredEvidenceItem]]:
    """Index structured risk and prediction metadata directly from M3/M4 outputs."""
    risk_index: dict[str, StructuredEvidenceItem] = {}
    key_point_index: dict[str, StructuredEvidenceItem] = {}

    if plan is not None:
        for item in extract_risk_evidence_items(
            "Selected allocation risk",
            plan.campaign_risk_assessment,
            prefix="risk:allocation",
            source="m4_3_risk",
        ):
            risk_index[item.text] = item

        roster_text = sanitize_text(
            format_allocation_roster_text(plan.summary.selected_creator_count),
            max_length=2000,
            fallback="",
        )
        if roster_text:
            key_point_index[roster_text] = StructuredEvidenceItem(
                base_id="allocation:roster_count",
                category="prediction",
                source="m4_3_allocation",
                text=roster_text,
            )

        alloc_metrics_raw = format_allocation_metrics_text(
            expected_impressions=plan.summary.expected_impressions,
            expected_engagements=plan.summary.expected_engagements,
            expected_engagement_rate=plan.summary.expected_engagement_rate,
        )
        if alloc_metrics_raw:
            alloc_metrics_text = sanitize_text(alloc_metrics_raw, max_length=2000, fallback="")
            if alloc_metrics_text:
                key_point_index[alloc_metrics_text] = StructuredEvidenceItem(
                    base_id="prediction:m4_3_allocation",
                    category="prediction",
                    source="m4_3_allocation",
                    text=alloc_metrics_text,
                )

    if risk_assessment is not None:
        for item in extract_risk_evidence_items(
            "Pre-allocation campaign risk",
            risk_assessment.model_dump(mode="json"),
            prefix="risk:campaign",
            source="m3_5_campaign_risk",
        ):
            risk_index[item.text] = item

    if campaign_prediction is not None:
        pred_raw = format_campaign_prediction_text(
            expected_impressions=campaign_prediction.expected_impressions,
            expected_engagements=campaign_prediction.expected_engagements,
            expected_engagement_rate=campaign_prediction.expected_engagement_rate,
        )
        if pred_raw:
            pred_text = sanitize_text(pred_raw, max_length=2000, fallback="")
            if pred_text:
                key_point_index[pred_text] = StructuredEvidenceItem(
                    base_id="prediction:m3_4_campaign",
                    category="prediction",
                    source="m3_4_prediction",
                    text=pred_text,
                )

    return risk_index, key_point_index


def _index_state_evidence(
    state: CampaignAnalysisState | None,
) -> tuple[dict[str, StructuredEvidenceItem], dict[str, StructuredEvidenceItem]]:
    """Index structured risk and prediction metadata directly from workflow state."""
    if state is None:
        return {}, {}
    return _index_outputs_evidence(
        plan=state.allocation_plan,
        campaign_prediction=state.campaign_prediction,
        risk_assessment=state.risk_assessment,
    )


def _classify_risk_entry(text: str) -> tuple[str, EvidenceSource, str | None]:
    """Fallback classifier for risk strings when structured state metadata is absent."""
    if text.startswith("Selected allocation risk"):
        prefix = "risk:allocation"
        source: EvidenceSource = "m4_3_risk"
        remainder = text.removeprefix("Selected allocation risk").lstrip()
    elif text.startswith("Pre-allocation campaign risk"):
        prefix = "risk:campaign"
        source = "m3_5_campaign_risk"
        remainder = text.removeprefix("Pre-allocation campaign risk").lstrip()
    else:
        return f"risk:other:{fact_slug_hash(text)}", "workflow_recommendation", None

    if remainder.startswith("factor "):
        factor_part = remainder.removeprefix("factor ").split(":", 1)[0].strip()
        safe_factor = sanitize_identifier(factor_part, max_length=48, fallback="unknown")
        return f"{prefix}:factor:{safe_factor}", source, preserve_entity_id(factor_part)
    if remainder.startswith(": risk level "):
        return f"{prefix}:overall", source, None
    if remainder.startswith(": Overall risk is "):
        return f"{prefix}:summary", source, None
    return f"{prefix}:detail:{fact_slug_hash(text)}", source, None


def _classify_key_point(text: str) -> tuple[str, EvidenceSource]:
    """Fallback classifier for key-point strings when structured state metadata is absent."""
    if text.startswith("M4.3 selected "):
        return "allocation:roster_count", "m4_3_allocation"
    if text.startswith("M4.3 expected outcomes "):
        return "prediction:m4_3_allocation", "m4_3_allocation"
    if text.startswith("M3.4 campaign-level prediction "):
        return "prediction:m3_4_campaign", "m3_4_prediction"
    return f"prediction:detail:{fact_slug_hash(text)}", "workflow_recommendation"


def extract_creator_risk_evidence_items(
    assessment: CreatorRiskAssessment | None,
) -> list[StructuredEvidenceItem]:
    """Build explicitly tagged creator-level risk facts without inventing missing values."""
    if assessment is None or not assessment.creator_risks:
        return []
    items: list[StructuredEvidenceItem] = []
    for record in assessment.creator_risks:
        display_id = strip_control_chars(record.creator_id).strip() or "creator"
        parts: list[str] = []
        if record.risk_level is not None:
            parts.append(f"risk level {record.risk_level}")
        if record.risk_score is not None:
            parts.append(f"score {record.risk_score:.3f}")
        header = (
            f"Creator-level risk for {display_id}: {', '.join(parts)}."
            if parts
            else f"Creator-level risk for {display_id}."
        )
        if record.explanation and record.explanation.strip():
            raw_text = f"{header} {record.explanation.strip()}"
        else:
            raw_text = header
        safe_text = sanitize_text(raw_text, max_length=2000, fallback="")
        if not safe_text:
            continue
        slug = sanitize_identifier(record.creator_id, max_length=64, fallback="creator")
        items.append(
            StructuredEvidenceItem(
                base_id=f"risk:creator:{slug}",
                category="risk",
                source="m3_creator_risk",
                text=safe_text,
                entity_id=preserve_entity_id(record.creator_id),
                raw_key=f"risk:creator|{record.creator_id}",
            )
        )
    return items


def _classify_caveat(text: str) -> tuple[str, EvidenceSource, bool]:
    """Assign semantic caveat IDs and mark synthetic/preliminary warnings mandatory."""
    if text == SYNTHETIC_CAVEAT_TEXT:
        return "caveat:synthetic_data", "request_provenance", True
    if text == PRELIMINARY_CAVEAT_TEXT:
        return "caveat:preliminary_predictions", "m3_4_prediction", True
    if text == "Creator-level risk assessments are distinct from campaign-level risk scores.":
        return "caveat:creator_risk_distinction", "m3_creator_risk", True
    if text == "Creator-level risk outputs are preliminary assessments, not actual outcomes.":
        return "caveat:creator_risk_preliminary", "m3_creator_risk", True
    return f"caveat:{fact_slug_hash(text)}", "workflow_recommendation", False


def _enforce_entry_budget(
    entries: list[EvidenceEntry],
    *,
    is_synthetic: bool,
    is_preliminary: bool,
    data_origin: str,
) -> tuple[EvidenceEntry, ...]:
    """Apply deterministic priority retention so ledgers never crash on optional overflow."""
    if len(entries) <= MAX_LEDGER_ENTRIES:
        return tuple(entries)

    mandatory = [entry for entry in entries if entry.mandatory]
    if len(mandatory) > MAX_LEDGER_ENTRIES:
        raise ValueError(
            f"Mandatory evidence exceeds the maximum ledger capacity of {MAX_LEDGER_ENTRIES} entries."
        )

    optional = [entry for entry in entries if not entry.mandatory]
    available = MAX_LEDGER_ENTRIES - len(mandatory)
    notice_entry: EvidenceEntry | None = None

    if len(optional) > available:
        keep_count = available - 1 if available >= 1 else 0
        ranked_optional = sorted(
            optional,
            key=lambda entry: (_OPTIONAL_CATEGORY_PRIORITY[entry.category], entry.fact_id),
        )
        kept_ids = {entry.fact_id for entry in ranked_optional[:keep_count]}
        omitted_count = len(optional) - len(kept_ids)

        if available >= 1:
            existing_ids = {entry.fact_id for entry in mandatory} | kept_ids
            notice_id = "caveat:evidence_truncated"
            if notice_id in existing_ids:
                notice_id = _suffixed_fact_id(notice_id, fact_slug_hash(f"omitted:{omitted_count}"))
            notice_entry = EvidenceEntry(
                fact_id=notice_id,
                category="caveat",
                source="workflow_recommendation",
                text=(
                    f"Evidence ledger omitted {omitted_count} lower-priority optional "
                    f"entries to stay within the {MAX_LEDGER_ENTRIES}-entry limit; "
                    "mandatory provenance and warning entries were retained."
                ),
                is_synthetic=is_synthetic,
                is_preliminary=is_preliminary,
                mandatory=True,
                data_origin=data_origin,
            )
    else:
        kept_ids = {entry.fact_id for entry in optional}

    final_entries: list[EvidenceEntry] = []
    inserted_notice = False
    for entry in entries:
        if entry.mandatory or entry.fact_id in kept_ids:
            if notice_entry is not None and not inserted_notice and entry.fact_id == "provenance:summary":
                final_entries.append(notice_entry)
                inserted_notice = True
            final_entries.append(entry)
    if notice_entry is not None and not inserted_notice:
        final_entries.append(notice_entry)
    return tuple(final_entries)


def build_evidence_ledger(
    recommendation: RecommendationSummary,
    state: CampaignAnalysisState | None = None,
    *,
    structured_entries: Sequence[StructuredEvidenceItem] | None = None,
    allocation_plan: CreatorAllocationPlan | None = None,
    campaign_prediction: CampaignPredictionResponse | None = None,
    risk_assessment: CampaignRiskResponse | None = None,
    creator_risk_assessment: CreatorRiskAssessment | None = None,
) -> EvidenceLedger:
    """Build an immutable EvidenceLedger with stable semantic IDs from grounded outputs."""
    data_origin = sanitize_text(recommendation.data_source, max_length=128, fallback="unknown")
    is_synthetic = bool(recommendation.is_synthetic)
    is_preliminary = bool(recommendation.is_preliminary)
    provenance_overridden = False

    resolved_plan = allocation_plan if allocation_plan is not None else (
        state.allocation_plan if state is not None else None
    )
    resolved_prediction = campaign_prediction if campaign_prediction is not None else (
        state.campaign_prediction if state is not None else None
    )
    resolved_risk = risk_assessment if risk_assessment is not None else (
        state.risk_assessment if state is not None else None
    )

    if resolved_plan is not None:
        plan_is_synthetic = bool(resolved_plan.is_synthetic)
        if plan_is_synthetic != is_synthetic:
            is_synthetic = plan_is_synthetic
            provenance_overridden = True
        plan_origin = sanitize_text(
            resolved_plan.data_source,
            max_length=128,
            fallback=data_origin,
        )
        if plan_origin != data_origin:
            data_origin = plan_origin
            provenance_overridden = True

    if resolved_prediction is not None or resolved_risk is not None or resolved_plan is not None:
        state_preliminary = bool(
            (resolved_prediction is not None and resolved_prediction.is_preliminary)
            or (resolved_risk is not None and resolved_risk.is_preliminary)
        )
        if resolved_plan is not None and isinstance(
            resolved_plan.campaign_risk_assessment, Mapping
        ):
            if resolved_plan.campaign_risk_assessment.get("is_preliminary") is True:
                state_preliminary = True
        if state_preliminary and not is_preliminary:
            is_preliminary = True
            provenance_overridden = True

    if creator_risk_assessment is not None and creator_risk_assessment.creator_risks:
        cr_preliminary = bool(
            creator_risk_assessment.is_preliminary
            or any(item.is_preliminary for item in creator_risk_assessment.creator_risks)
        )
        if cr_preliminary and not is_preliminary:
            is_preliminary = True
            provenance_overridden = True

    fallback_provenance = format_provenance_label(
        is_synthetic=is_synthetic,
        is_preliminary=is_preliminary,
        data_source=data_origin,
    )
    if provenance_overridden:
        provenance_label = sanitize_text(fallback_provenance, max_length=256, fallback=fallback_provenance)
    else:
        provenance_label = sanitize_text(
            recommendation.provenance_label,
            max_length=256,
            fallback=fallback_provenance,
        )

    candidates: list[_CandidateEntry] = []
    seen_texts: set[tuple[str, str]] = set()
    seen_singleton_mandatory: set[str] = set()
    next_order = 0

    def add(
        *,
        base_id: str,
        raw_key: str,
        category: ExplanationFactCategory,
        source: EvidenceSource,
        text: str | None,
        mandatory: bool = False,
        entity_id: str | None = None,
    ) -> None:
        nonlocal next_order
        if not text:
            return
        safe_text = sanitize_text(text, max_length=2000, fallback="")
        if not safe_text:
            return
        if mandatory and base_id in _SINGLETON_MANDATORY_IDS:
            if base_id in seen_singleton_mandatory:
                return
            seen_singleton_mandatory.add(base_id)
        dedupe_key = (category, safe_text)
        if dedupe_key in seen_texts:
            return
        seen_texts.add(dedupe_key)
        candidates.append(
            _CandidateEntry(
                base_id=base_id,
                raw_key=raw_key,
                category=category,
                source=source,
                text=safe_text,
                mandatory=mandatory,
                entity_id=entity_id,
                order=next_order,
            )
        )
        next_order += 1

    if structured_entries is not None:
        for item in structured_entries:
            add(
                base_id=item.base_id,
                raw_key=item.raw_key if item.raw_key is not None else f"{item.base_id}|{item.text}",
                category=item.category,
                source=item.source,
                text=item.text,
                mandatory=item.mandatory,
                entity_id=preserve_entity_id(item.entity_id),
            )
    else:
        risk_index, key_point_index = _index_outputs_evidence(
            plan=resolved_plan,
            campaign_prediction=resolved_prediction,
            risk_assessment=resolved_risk,
        )

        creator_texts: set[str] = set()
        for item in recommendation.creator_explanations:
            creator_slug = sanitize_identifier(item.creator_id, max_length=64, fallback="creator")
            safe_expl = sanitize_text(item.explanation, max_length=2000, fallback="")
            if safe_expl:
                creator_texts.add(safe_expl)
            add(
                base_id=f"creator:{creator_slug}",
                raw_key=item.creator_id,
                category="creator_performance",
                source="m4_3_allocation",
                text=item.explanation,
                entity_id=preserve_entity_id(item.creator_id),
            )

        add(
            base_id="budget:summary",
            raw_key="budget:summary",
            category="budget",
            source="m4_3_allocation",
            text=recommendation.budget_explanation,
        )

        for risk_text in recommendation.risk_explanations:
            safe_risk = sanitize_text(risk_text, max_length=2000, fallback="")
            matched_risk = risk_index.get(safe_risk)
            if matched_risk is not None:
                add(
                    base_id=matched_risk.base_id,
                    raw_key=matched_risk.raw_key or f"{matched_risk.base_id}|{risk_text}",
                    category=matched_risk.category,
                    source=matched_risk.source,
                    text=risk_text,
                    entity_id=matched_risk.entity_id,
                )
            else:
                base_id, source, entity_id = _classify_risk_entry(safe_risk)
                add(
                    base_id=base_id,
                    raw_key=f"{base_id}|{risk_text}",
                    category="risk",
                    source=source,
                    text=risk_text,
                    entity_id=entity_id,
                )

        safe_budget = sanitize_text(recommendation.budget_explanation, max_length=2000, fallback="")
        for point in recommendation.key_points:
            safe_point = sanitize_text(point, max_length=2000, fallback="")
            if safe_point in creator_texts or (safe_budget and safe_point == safe_budget):
                continue
            matched_kp = key_point_index.get(safe_point)
            if matched_kp is not None:
                add(
                    base_id=matched_kp.base_id,
                    raw_key=matched_kp.raw_key or f"{matched_kp.base_id}|{point}",
                    category=matched_kp.category,
                    source=matched_kp.source,
                    text=point,
                )
            else:
                base_id, source = _classify_key_point(safe_point)
                add(
                    base_id=base_id,
                    raw_key=f"{base_id}|{point}",
                    category="prediction",
                    source=source,
                    text=point,
                )

        for suggestion in recommendation.actionable_suggestions:
            safe_suggestion = sanitize_text(suggestion, max_length=2000, fallback="")
            add(
                base_id=f"suggestion:{fact_slug_hash(safe_suggestion)}",
                raw_key=suggestion,
                category="suggestion",
                source="workflow_recommendation",
                text=suggestion,
            )

        for caveat in recommendation.caveats:
            safe_caveat = sanitize_text(caveat, max_length=2000, fallback="")
            base_id, source, mandatory = _classify_caveat(safe_caveat)
            add(
                base_id=base_id,
                raw_key=caveat,
                category="caveat",
                source=source,
                text=caveat,
                mandatory=mandatory,
            )

        if creator_risk_assessment is not None and creator_risk_assessment.creator_risks:
            for item in extract_creator_risk_evidence_items(creator_risk_assessment):
                add(
                    base_id=item.base_id,
                    raw_key=item.raw_key or f"{item.base_id}|{item.text}",
                    category=item.category,
                    source=item.source,
                    text=item.text,
                    entity_id=item.entity_id,
                )
            for cr_warning in creator_risk_assessment.warnings:
                safe_warn = sanitize_text(cr_warning, max_length=2000, fallback="")
                if safe_warn:
                    add(
                        base_id=f"caveat:{fact_slug_hash(safe_warn)}",
                        raw_key=safe_warn,
                        category="caveat",
                        source="m3_creator_risk",
                        text=safe_warn,
                    )
            add(
                base_id="caveat:creator_risk_distinction",
                raw_key="caveat:creator_risk_distinction",
                category="caveat",
                source="m3_creator_risk",
                text="Creator-level risk assessments are distinct from campaign-level risk scores.",
                mandatory=True,
            )
            if creator_risk_assessment.is_preliminary or any(
                item.is_preliminary for item in creator_risk_assessment.creator_risks
            ):
                add(
                    base_id="caveat:creator_risk_preliminary",
                    raw_key="caveat:creator_risk_preliminary",
                    category="caveat",
                    source="m3_creator_risk",
                    text="Creator-level risk outputs are preliminary assessments, not actual outcomes.",
                    mandatory=True,
                )

    # Guarantee mandatory synthetic/preliminary warnings remain present when applicable.
    if is_synthetic and "caveat:synthetic_data" not in seen_singleton_mandatory:
        add(
            base_id="caveat:synthetic_data",
            raw_key="caveat:synthetic_data",
            category="caveat",
            source="request_provenance",
            text=SYNTHETIC_CAVEAT_TEXT,
            mandatory=True,
        )
    if is_preliminary and "caveat:preliminary_predictions" not in seen_singleton_mandatory:
        add(
            base_id="caveat:preliminary_predictions",
            raw_key="caveat:preliminary_predictions",
            category="caveat",
            source="m3_4_prediction",
            text=PRELIMINARY_CAVEAT_TEXT,
            mandatory=True,
        )

    add(
        base_id="provenance:summary",
        raw_key="provenance:summary",
        category="provenance",
        source="request_provenance",
        text=provenance_label,
        mandatory=True,
    )

    resolved_ids = _resolve_order_independent_ids(candidates)
    entries = [
        EvidenceEntry(
            fact_id=fact_id,
            category=candidate.category,
            source=candidate.source,
            text=candidate.text,
            is_synthetic=is_synthetic,
            is_preliminary=is_preliminary,
            mandatory=candidate.mandatory,
            entity_id=candidate.entity_id,
            data_origin=data_origin,
        )
        for fact_id, candidate in zip(resolved_ids, candidates, strict=True)
    ]

    bounded_entries = _enforce_entry_budget(
        entries,
        is_synthetic=is_synthetic,
        is_preliminary=is_preliminary,
        data_origin=data_origin,
    )

    return EvidenceLedger(
        entries=bounded_entries,
        is_synthetic=is_synthetic,
        is_preliminary=is_preliminary,
        data_source=data_origin,
        provenance_label=provenance_label,
    )
