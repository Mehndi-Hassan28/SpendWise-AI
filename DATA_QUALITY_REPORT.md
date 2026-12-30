# Data Quality Report

**Reviewed:** 30 December 2026

## What was inspected

No dataset files were downloaded or added to the repository. This report reviews source-owner pages, data dictionaries/cards, and limited sample rows displayed by dataset viewers. It does **not** claim full-file profiling, deduplication, missing-value counts, or independent validation of the publishers’ row totals.

## Findings by source

### GCDIR data resource (access-controlled lead)

- **Verified from GCDIR’s description:** about 230,000 campaigns, 800+ brands, 10 million creator profiles, about 160 standardized signals, and more than ten years of history. Campaign outcomes include conversions, revenue, and transaction records.
- **Quality assessment limit:** no row-level schema, data dictionary, sample rows, or access to raw records was available on the public page. No missingness, duplicate, range, linkage, or label-quality claims can be made.
- **Access/licence:** project-based approval and governance/ethics review are required; no public reuse licence is stated. Request data dictionary, coverage/selection documentation, licence, and commercial rights before considering it.

### Instagram Influencer Dataset

- **Verified from the source description:** 33,935 influencer profiles, 10,180,500 posts, JSON metadata and JPEG images. The source says there can be multiple image files for a post and provides a JSON-to-image mapping.
- **Implications for quality checks:** use separate creator and post entities; expect one creator to have many posts and one post to map to multiple images. A creator ID alone cannot identify a post. Validate mapping references, timestamps, category values, likes/comments types, and whether sponsor labels are present or missing.
- **Not verified:** duplicate creator/post counts, null rates, invalid metrics, profile ID coverage, and field consistency across all files. No raw files were inspected.
- **Coverage caveat:** these are collected platform profiles/posts, not a representative census of creators or proof of campaign outcomes. Category labels are produced by the research work and should not be treated as ground truth without checking the paper’s labeling method.
- **Rights caveat:** the original request form restricts use to research or education. Do not ingest for a commercial product under those terms.

### Instagram Influencer and Brand Dataset

- **Verified from the source description:** 1,601,074 posts by 38,113 influencers mentioning 26,910 brands; sponsorship labels are based on branded-content labels and/or sponsorship hashtags.
- **Quality risks to check if access is approved:** labels can miss sponsorships without those signals and can include noisy hashtag matches; the source describes a binary classification rule rather than an audited financial contract. Measure label prevalence and disagreement between signal types. Validate repeated post/account references and missing metadata.
- **Not verified:** actual duplicates, missing-value rates, and label error rates; files were not downloaded.
- **Rights caveat:** download is request-gated and the original request form restricts use to research or education.

### WhoSponsors YouTube Sponsorships

- **Verified in the card/viewer:** one row represents a marked ad segment; the same video can contain multiple marked ads. Optional values such as description links, promo codes, and matched spoken text can be null. The source says viewer reports feed the data and doubtful rows are excluded.
- **Counts:** the page reports 453,087 rows in its `sponsorships` subset and 464,274 rows across the displayed dataset (which has a separate own-product subset). The source says 404,607 sponsorships are represented. Treat counts as versioned and record the downloaded snapshot/version if used.
- **Fields needing care:** `start`/`end` are seconds, with zero/zero used for a whole-video marker; `sb_votes` can be negative in the displayed range; confidence-like scores are model outputs, not verified campaign results. `published_at` covers many years. Do not assume row uniqueness on `video_id`; multiple ad segments can be valid.
- **Not verified:** exact duplicate segment rows, missingness percentages, or score calibration; no full file was downloaded. Repeated video IDs alone must not be deleted as duplicates.
- **Licence caveat:** CC BY-NC-SA 4.0 is non-commercial. It is not suitable for product use without separate permission.

### Marketing Campaign Performance Dataset (200k)

- **Verified from the mirror’s card and displayed sample:** 200,000 rows and 16 columns; the mirror calls it synthetic and says companies are fictitious. It documents that spending/ROI/click/impression/engagement values were independently sampled and reports an approximately zero R² baseline.
- **Observed inconsistency in the displayed sample:** at least one row has `Campaign_Type = Influencer` and `Channel_Used = Email`. That may be a possible data combination, but it is ambiguous for an influencer-channel interpretation and needs a documented rule before using it for creator performance.
- **Type/meaning risks:** `Duration` mixes a number and unit in a string; `Acquisition_Cost` is currency-formatted text; ROI lacks a clearly specified formula/scale in the card; `Engagement_Score` is a score, not a documented platform engagement rate. Parse/validate only if the data is used for a non-production import exercise.
- **Not verified:** full-file duplicate IDs, missing values, category frequencies, and bounds. The preview is not enough for these claims.
- **Licence caveat:** the mirror reports the original Kaggle licence as Unknown/Other. Do not use or redistribute without permission.
- **Recommendation:** even if licensed, use only for mock UI or pipeline smoke tests, label every row as synthetic, and do not use it to claim prediction quality.

### UCI Bank Marketing

- **Verified on UCI’s page:** 45,211 instances for `bank-full.csv`, and UCI states the dataset has no missing values. Other released versions have different row/feature counts. Categorical `unknown` values and sentinel `pdays = -1` have defined meanings and must not automatically be treated as ordinary numeric values or deleted.
- **Modeling caveat:** `duration` is known after the phone call and would leak information into a pre-call prediction. The target is a bank term-deposit subscription, not creator/campaign ROI.
- **Not verified:** duplicate customer records or all version-specific quality statistics. UCI’s stated missing-value summary is reported as publisher documentation, not an independent audit.
- **Licence:** CC BY 4.0 per UCI. Keep it separate from the creator domain if used as an educational benchmark.

## Cross-dataset gaps for SpendWise-AI

The reviewed public sources do not jointly provide reliable creator-level audience quality, creator rates, campaign budgets, spend, attributed conversions/revenue, and repeat campaign history under one documented licence. Public counts/likes are not equivalent to audience authenticity or business outcomes. Combining unrelated datasets would create misleading labels and join assumptions.

## Proposed synthetic dataset structure

Use a small synthetic dataset with linked records and explicit provenance. Every dataset export and UI/API response should carry `data_mode: "synthetic"`; do not use real people’s names, handles, profile URLs, or images. Use generated IDs such as `creator_0001` and visibly fictional labels such as “Creator 0001.”

| Table/file | Suggested contents (proposed, not existing schema) |
| --- | --- |
| `creators` | Generated creator ID, platform, fictional display label, categories, follower-count band, generated rate/currency, and profile creation date. Avoid a realistic handle or direct personal information. |
| `creator_metric_snapshots` | Creator ID, snapshot date, followers, reach/views, likes/comments/shares, engagement definition, and generated audience-quality signals. Include metric units and generator version. |
| `campaigns` | Generated campaign ID, objective/category, dates, budget/currency, platform, and lifecycle state. |
| `campaign_creator_results` | Campaign and creator IDs, deliverable type, planned fee, actual spend, impressions/reach, clicks, conversions, revenue, and observation window. Keep planned/predicted/actual values in separate fields. |
| `prediction_runs` | Run ID, campaign/creator references, model version, predicted metric, estimate and interval, risk scores/flags, and run timestamp. |
| `optimization_runs` and `campaign_allocations` | Run/scenario ID, constraints and solver status; per-creator recommended spend, currency, predicted outcomes, and binding-constraint details. Distinguish recommended spend from actual spend. |
| `agent_reports` | Report ID, run references cited, structured recommendations, caveats, provider mode, and timestamp. The text must cite stored outputs rather than invent numeric results. |
| `dataset_manifest` | `data_mode: "synthetic"`, dataset version, generator version, random seed, creation time, metric definitions, assumptions, and licence/ownership note. |

### Synthetic generation and validation rules

1. Generate fictional IDs; never derive records from the public creator datasets or copy real profiles.
2. Use documented categorical vocabularies, units, currency, UTC/date conventions, allowed status values, and null rules.
3. Generate creator metrics with plausible relationships (for example, reach does not exceed an explicitly defined audience bound without a reason; engagement counts are consistent with reach/views). Do not sample every column independently.
4. Create outcomes from disclosed generator assumptions with noise, diminishing returns, and a few explicitly flagged edge/anomaly cases. Synthetic results demonstrate software behavior only, not real-world model validity.
5. Validate unique IDs, foreign-key references, date order, nonnegative spend/counts, currency consistency, and metric-specific bounds. Document any intentionally unusual values.
6. Split model evaluation by campaign/time or creator group to avoid leakage across repeated records. Keep prediction inputs separate from generated outcomes and labels.
7. Report row counts, missingness, duplicate keys, category counts, numeric ranges, and relationship checks after the generated files actually exist. Save the audit with the dataset version and seed.

## Data acquisition decision

For M2, proceed with synthetic-only records unless a data owner grants documented rights for the intended use. The Instagram request forms restrict use to research or education; WhoSponsors is non-commercial; the 200k campaign mirror has unknown upstream rights and reports no predictive signal. UCI Bank Marketing is licensed but is a different domain. No dataset was downloaded or added during this review.
