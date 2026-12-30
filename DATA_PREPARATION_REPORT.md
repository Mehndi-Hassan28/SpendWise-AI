# Data Preparation Report — M3.1

## Source review

The backend contains SQLAlchemy models for `Creator`, `CreatorPlatformProfile`, `CreatorMetricSnapshot`, `Brand`, `Campaign`, `CampaignParticipation`, and `CampaignResult`. No prepared creator/campaign data files were present in `backend/`. Existing dataset research documents did not include locally inspectable downloaded data. No public dataset was downloaded for this task.

## Prepared fixture

Created `backend/data/synthetic/creator_campaign_seed_v1.json` with deterministic, fictional records. The matching generator is `backend/scripts/prepare_synthetic_dataset.py`.

| Entity | Records | Prediction-relevant fields represented |
| --- | ---: | --- |
| Brands | 2 | Industry, region, safety tier, typical budget |
| Creators | 8 | Category, country, language, brand-safety score |
| Platform profiles | 8 | Platform, niche, tier, estimated/min/max fee, account status |
| Creator metric snapshots | 8 | Followers, 30-day growth, average views and interactions, engagement rate, posting frequency, volatility, authenticity score, spike flag |
| Campaigns | 2 | Objective, category, target region/platform, budget, risk ceiling, dates, status |
| Campaign participations | 8 | Creator/profile/campaign IDs, baseline snapshot, fee, deliverable count and format, completion status |
| Campaign results | 8 | Measurement window, impressions, reach, engagements, clicks, conversions by attribution type, revenue and EMV |

All rows carry `is_synthetic: true`, `data_source: "synthetic"`, and `seed_version: "m3.1-synthetic-v1"`. IDs are stable UUIDv5 values derived from fixed names. Creator names and handles are explicitly synthetic; profile URLs are null to avoid suggesting real platform accounts. The file is aligned with current backend model field names and relationships, but is a data fixture, not an ORM/database seed operation.

Snapshots are dated before the campaign start dates and are linked as each participation’s baseline snapshot. Final campaign results are stored separately as outcome fields. The generator uses a documented engagement-rate definition of `(average likes + comments + shares) / followers_count`; results are deterministic illustrative calculations, not observed campaign performance.

## Validation results

Five focused tests passed. They check deterministic regeneration, required non-null fields and provenance, duplicate IDs and natural keys, foreign-key relationships, profile/baseline consistency, pre-campaign feature timing, allowed model values, fee/budget bounds, engagement-rate consistency, and campaign-result count/conversion constraints.

- Missing required values: **0**.
- Duplicate IDs and checked natural keys: **0**.
- Broken references: **0**.
- Invalid numeric ranges or result relationships: **0**.
- Intentional nulls: all 8 synthetic profile URLs and all 8 optional audience summaries are null. They are not treated as missing required data.

## Limitations

This is a small pipeline-validation fixture, not a training dataset. It has only eight creator/campaign-result pairs, two campaigns, one baseline snapshot per creator, and generated outcomes. It must not be used to train or evaluate an ML model or to make claims about real creators, audiences, or campaign performance. No ML model was trained, and no database schema or frontend files were changed.

## Reproduction and tests

From `backend/`:

```bash
python scripts/prepare_synthetic_dataset.py
python -m unittest tests.test_synthetic_dataset -v
```

The local Python environment does not have `pytest` installed, so the five dataset checks were run with Python’s standard-library `unittest` runner. Existing backend tests were not run as part of this focused dataset check.
