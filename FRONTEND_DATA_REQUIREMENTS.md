# Frontend Data Requirements

## Scope and evidence

This review covers the repository as it currently exists. There is no `backend/` directory, ORM model code, SQL schema, or database migration in the repository. As a result, no database field names, data types, constraints, or relationships can be verified.

The README and architecture/roadmap documents describe planned entities and product behavior. Those plans are recorded below as plans, not as implemented models. The current dashboard data in `frontend/src/components/dashboard.tsx` and `frontend/src/components/creator-card.tsx` is illustrative UI mock data, not a backend contract.

## Existing models and fields

### Implemented backend models

None are available to inspect in this repository. Creator and Campaign model fields, types, keys, and relationships are therefore **unknown**.

### Entities named in project documentation

The roadmap names these as planned relational tables: `creators`, `creator_metrics`, `campaigns`, `prediction_runs`, `optimization_runs`, `campaign_allocations`, and `agent_reports`. The architecture also refers to campaign requirements, model metadata/version references, candidate allocations, constraint configurations, and solver status.

No field definitions or implemented relationships are provided for these entities. The documented workflow implies that campaign allocations connect campaigns, creators, and optimization runs, and that prediction/optimization/agent records cite run or artifact IDs. These are workflow implications only; actual foreign keys and cardinalities are not specified.

### Existing frontend mock shapes (not backend models)

- Creator card mock: `name`, `handle`, `category`, `initials`, `engagement`, `trend`, `avatarTone`.
- Campaign list mock: `name`, `brand`, `initials`, `color`, `creators`, `spent`, `progress`, `status`.

Several fields above are display-only (for example `initials`, `avatarTone`, and `color`). Their presence does not mean the backend stores them.

## Missing or unclear information

These items need a backend model or API contract before the frontend can bind to persisted data:

- Stable IDs, primary keys, uniqueness rules, and whether records are scoped to a workspace or brand.
- Creator identity/platform rules: one creator per platform account, or one creator with multiple platform profiles.
- Campaign lifecycle statuses, allowed transitions, required create fields, and date/time-zone rules.
- Currency representation and precision for creator rates, campaign budgets, actual spend, and allocations.
- Whether creator metrics are current values or timestamped snapshots; the roadmap names `creator_metrics` but defines no snapshot grain or dimensions.
- Which campaign/creator performance values are observed versus predicted, their units, attribution window, and source.
- Risk score scale, risk flag structure, and how uncertainty intervals are represented.
- Optimization scenario inputs, output status values, allocation constraints, and infeasibility diagnostics.
- Recommendation structure, cited evidence/run IDs, provenance (`synthetic`/`real`, `mock`/provider), and model version metadata.
- Pagination, filtering, sorting, validation errors, and authorization behavior for API responses.

## Suggested frontend data structures

The following are frontend requirements to discuss with the backend team. They are **suggested API/DTO shapes**, not existing database fields. Prefer generated TypeScript types from the eventual OpenAPI contract.

### Creator discovery

- Stable creator ID, display name, handle, platform, profile URL, optional image URL, and bio.
- Categories/tags and location when available.
- Audience size, engagement rate, average views, and other discovery metrics with units and an `as_of` timestamp.
- Creator rate/price with currency and pricing basis (for example, per deliverable); do not treat a bare amount as unambiguous.
- Audience demographics and risk indicators only when the backend can define their source, scale, and freshness.
- Search/filter/sort inputs and paginated result metadata.

### Campaign creation

- Stable ID on persisted records; name, objective, brief, platform/category targets, and lifecycle status.
- Planned start/end dates, budget amount and currency, and optional creator eligibility/selection requirements.
- Separate create/update request types from response records so server-owned fields are not submitted by the client.
- Explicit validation rules and allowed status values from the API.

### Performance tracking

- Time-series points with timestamp, metric name, numeric value, unit, and provenance.
- Observed results separate from predictions. Prediction records should include the target metric, estimate, uncertainty bounds, run ID, model version, and creation time where available.
- Campaign and creator attribution context so totals and rates can be compared correctly.

### Budget optimization

- Optimization request linked to a campaign, available budget/currency, eligible creators, and explicitly typed constraints.
- Run response with stable run ID, scenario name, solver status, objective/summary metrics, timestamps, and any diagnostics.
- Allocation records linking creator ID and run ID to recommended spend, currency, and predicted outcomes. Distinguish recommended allocation from actual spend.

### AI recommendations

- Structured recommendation text/type, related campaign/creator IDs, and cited prediction/optimization run IDs.
- Supporting metric references, caveats, generated timestamp, provider mode, and model/provider version when available.
- Keep numeric predictions and allocations sourced from backend tools; narrative should reference those values rather than define them independently.

### Shared API behavior

- Consistent ID and timestamp formats, documented nullability, enum values, and money/percentage units.
- List response pagination and filter/sort contract.
- Standard validation/error response shape and explicit provenance metadata for synthetic/mock records.

## Sample JSON records (suggested frontend examples only)

These records demonstrate one possible UI-facing shape. They are mock data and must not be interpreted as implemented model fields or a finalized API contract. Monetary amounts are represented as decimal strings to avoid binary floating-point ambiguity; confirm the convention with the backend.

### Creator

```json
{
  "id": "creator_01J2M8K4",
  "display_name": "Amara Mitchell",
  "handle": "@amarainbloom",
  "platform": "instagram",
  "profile_url": "https://example.com/amarainbloom",
  "avatar_url": null,
  "categories": ["Lifestyle", "Beauty"],
  "audience_size": 84200,
  "engagement_rate": 0.0842,
  "average_views": 31600,
  "rate": {
    "amount": "1250.00",
    "currency": "USD",
    "basis": "one_deliverable"
  },
  "metrics_as_of": "2025-06-30T00:00:00Z",
  "provenance": "synthetic"
}
```

### Campaign

```json
{
  "id": "campaign_01J2M9P7",
  "name": "Summer essentials",
  "objective": "Awareness and product discovery",
  "status": "active",
  "platforms": ["instagram", "tiktok"],
  "category_targets": ["Beauty", "Lifestyle"],
  "start_date": "2025-06-01",
  "end_date": "2025-07-15",
  "budget": {
    "amount": "25000.00",
    "currency": "USD"
  },
  "provenance": "synthetic"
}
```

## Backend integration questions and dependencies

1. When will SQLAlchemy models, Alembic migrations, Pydantic schemas, and `/api/v1` endpoints be available for review?
2. What are the authoritative creator and campaign fields, required fields, types, enums, relationships, and nullability rules?
3. Are creators platform-specific accounts, and how are multiple profiles for one person represented?
4. What is the metric snapshot cadence, attribution window, and unit for engagement, reach, views, conversions, EMV, and ROI?
5. What money precision/currency rules apply, and are creator rates tied to deliverable types?
6. What exact request/response shapes and state values will campaign creation and updates use?
7. How are prediction and optimization runs linked to campaigns and creators, and what are their output schemas/status enums?
8. How will recommendations cite evidence, expose provenance/model/provider versions, and represent unavailable or failed runs?
9. What pagination, filtering, sorting, authentication, and error contracts should the frontend client implement?

Until these contracts exist, the frontend should keep mock structures isolated and avoid treating presentation-only values as persisted data.
