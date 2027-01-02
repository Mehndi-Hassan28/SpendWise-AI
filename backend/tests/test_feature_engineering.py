"""Unit tests for the M3.2 leakage-aware feature engineering pipeline."""

from __future__ import annotations

import copy
import json
import math
import unittest

from app.ml.feature_engineering import (
    CAMPAIGN_CATEGORICAL_FEATURES,
    CAMPAIGN_NUMERIC_FEATURES,
    CREATOR_CATEGORICAL_FEATURES,
    CREATOR_NUMERIC_FEATURES,
    TabularPreprocessor,
    build_campaign_prediction_features,
    build_creator_prediction_features,
    campaign_preprocessor,
    creator_preprocessor,
    load_dataset,
)

OUTCOME_COLUMNS = {
    "impressions",
    "reach",
    "engagements",
    "clicks",
    "click_through_conversions",
    "view_through_conversions",
    "conversions",
    "attributed_revenue_usd",
    "estimated_emv_usd",
}


class FeatureEngineeringTests(unittest.TestCase):
    def test_creator_and_campaign_feature_sets_are_separate_and_match_schemas(self) -> None:
        dataset = load_dataset()
        creator_rows = build_creator_prediction_features(dataset)
        campaign_rows = build_campaign_prediction_features(dataset)

        self.assertEqual(len(creator_rows), 8)
        self.assertEqual(len(campaign_rows), 2)

        expected_creator_keys = set(CREATOR_NUMERIC_FEATURES) | set(CREATOR_CATEGORICAL_FEATURES)
        expected_campaign_keys = set(CAMPAIGN_NUMERIC_FEATURES) | set(CAMPAIGN_CATEGORICAL_FEATURES)
        self.assertNotEqual(expected_creator_keys, expected_campaign_keys)

        for row in creator_rows:
            self.assertEqual(set(row["features"].keys()), expected_creator_keys)
            self.assertTrue(OUTCOME_COLUMNS.isdisjoint(row["features"].keys()))
            for column in CREATOR_NUMERIC_FEATURES:
                value = row["features"][column]
                self.assertIsInstance(value, (int, float, type(None)))

        for row in campaign_rows:
            self.assertEqual(set(row["features"].keys()), expected_campaign_keys)
            self.assertTrue(OUTCOME_COLUMNS.isdisjoint(row["features"].keys()))
            for column in CAMPAIGN_NUMERIC_FEATURES:
                value = row["features"][column]
                self.assertIsInstance(value, (int, float, type(None)))

    def test_m31_extracted_values_and_missing_history_are_preserved(self) -> None:
        dataset = load_dataset()
        creator_rows = build_creator_prediction_features(dataset)
        campaign_rows = build_campaign_prediction_features(dataset)

        first_creator = creator_rows[0]["features"]
        self.assertEqual(first_creator["followers"], 42000.0)
        self.assertAlmostEqual(first_creator["engagement_rate"], 0.064, places=4)
        self.assertAlmostEqual(first_creator["trust_score"], 0.93, places=4)
        self.assertEqual(first_creator["audience_relevance_score"], 1.0)
        self.assertEqual(first_creator["historical_campaign_count"], 0)
        for column in (
            "historical_avg_engagement_rate",
            "historical_avg_ctr",
            "historical_avg_conversion_rate",
            "historical_avg_roas",
        ):
            self.assertIsNone(first_creator[column])

        non_matching_creator = creator_rows[2]["features"]
        self.assertEqual(non_matching_creator["niche"], "lifestyle")
        self.assertEqual(non_matching_creator["campaign_target_category"], "beauty")
        self.assertEqual(non_matching_creator["audience_relevance_score"], 0.0)

        first_campaign = campaign_rows[0]["features"]
        self.assertEqual(first_campaign["budget_usd"], 12000.0)
        self.assertEqual(first_campaign["duration_days"], 31.0)
        self.assertEqual(first_campaign["creator_count"], 4)
        self.assertEqual(first_campaign["total_followers"], 916500.0)
        self.assertAlmostEqual(first_campaign["mean_followers"], 229125.0, places=4)
        self.assertAlmostEqual(first_campaign["audience_relevance_score"], 0.5, places=4)
        self.assertAlmostEqual(first_campaign["total_estimated_creator_fees_usd"], 1870.0, places=4)
        self.assertAlmostEqual(first_campaign["fee_to_budget_ratio"], 1870.0 / 12000.0, places=6)
        self.assertEqual(first_campaign["historical_campaign_count"], 0)
        self.assertIsNone(first_campaign["historical_avg_roas"])

    def test_current_campaign_outcomes_do_not_leak_into_features(self) -> None:
        baseline = load_dataset()
        mutated = copy.deepcopy(baseline)
        for result in mutated["campaign_results"]:
            result["impressions"] = 999999999
            result["engagements"] = 99999999
            result["clicks"] = 9999999
            result["conversions"] = 999999
            result["attributed_revenue_usd"] = "9999999.00"

        self.assertEqual(
            build_creator_prediction_features(baseline),
            build_creator_prediction_features(mutated),
        )
        self.assertEqual(
            build_campaign_prediction_features(baseline),
            build_campaign_prediction_features(mutated),
        )

    def test_historical_features_use_only_prior_final_results(self) -> None:
        dataset = {
            "creators": [
                {
                    "id": "c1",
                    "primary_category": "beauty",
                    "country_code": "US",
                    "primary_language": "en",
                    "brand_safety_score": "0.90",
                }
            ],
            "creator_platform_profiles": [
                {
                    "id": "p1",
                    "creator_id": "c1",
                    "platform": "instagram",
                    "niche": "beauty",
                    "tier": "micro",
                    "estimated_fee_usd": "500.00",
                }
            ],
            "creator_metric_snapshots": [
                {
                    "id": "s1",
                    "profile_id": "p1",
                    "captured_at": "2026-02-28T00:00:00+00:00",
                    "followers_count": 50000,
                    "engagement_rate": "0.05",
                    "audience_authenticity_score": "0.80",
                }
            ],
            "campaigns": [
                {
                    "id": "camp_past",
                    "brand_id": "b1",
                    "objective": "awareness",
                    "status": "completed",
                    "target_category": "beauty",
                    "target_region": "US",
                    "target_platform": "instagram",
                    "budget_usd": "5000.00",
                    "risk_ceiling": "0.30",
                    "currency": "USD",
                    "start_date": "2026-01-01",
                    "end_date": "2026-01-31",
                },
                {
                    "id": "camp_no_end",
                    "brand_id": "b1",
                    "objective": "awareness",
                    "status": "active",
                    "target_category": "beauty",
                    "target_region": "US",
                    "target_platform": "instagram",
                    "budget_usd": "5000.00",
                    "risk_ceiling": "0.30",
                    "currency": "USD",
                    "start_date": "2026-02-01",
                    "end_date": None,
                },
                {
                    "id": "camp_boundary",
                    "brand_id": "b1",
                    "objective": "awareness",
                    "status": "completed",
                    "target_category": "beauty",
                    "target_region": "US",
                    "target_platform": "instagram",
                    "budget_usd": "5000.00",
                    "risk_ceiling": "0.30",
                    "currency": "USD",
                    "start_date": "2026-02-01",
                    "end_date": "2026-03-01",
                },
                {
                    "id": "camp_target",
                    "brand_id": "b1",
                    "objective": "conversions",
                    "status": "planned",
                    "target_category": "Beauty",
                    "target_region": "US",
                    "target_platform": "instagram",
                    "budget_usd": "8000.00",
                    "risk_ceiling": "0.25",
                    "currency": "USD",
                    "start_date": "2026-03-01",
                    "end_date": "2026-03-15",
                },
            ],
            "campaign_participations": [
                {
                    "id": "part_past",
                    "campaign_id": "camp_past",
                    "creator_id": "c1",
                    "profile_id": "p1",
                    "baseline_snapshot_id": "s1",
                    "agreed_fee_usd": "400.00",
                    "deliverables_count": 1,
                },
                {
                    "id": "part_no_end",
                    "campaign_id": "camp_no_end",
                    "creator_id": "c1",
                    "profile_id": "p1",
                    "baseline_snapshot_id": "s1",
                    "agreed_fee_usd": "400.00",
                    "deliverables_count": 1,
                },
                {
                    "id": "part_boundary",
                    "campaign_id": "camp_boundary",
                    "creator_id": "c1",
                    "profile_id": "p1",
                    "baseline_snapshot_id": "s1",
                    "agreed_fee_usd": "400.00",
                    "deliverables_count": 1,
                },
                {
                    "id": "part_target",
                    "campaign_id": "camp_target",
                    "creator_id": "c1",
                    "profile_id": "p1",
                    "baseline_snapshot_id": "s1",
                    "agreed_fee_usd": "500.00",
                    "deliverables_count": 2,
                },
            ],
            "campaign_results": [
                {
                    "id": "res_past_final",
                    "participation_id": "part_past",
                    "is_final": True,
                    "measured_at": "2026-01-31T18:00:00+00:00",
                    "created_at": "2026-01-31T18:01:00+00:00",
                    "impressions": 1000,
                    "engagements": 100,
                    "clicks": 50,
                    "conversions": 5,
                    "attributed_revenue_usd": "1200.00",
                },
                {
                    "id": "res_past_interim",
                    "participation_id": "part_past",
                    "is_final": False,
                    "measured_at": "2026-01-20T18:00:00+00:00",
                    "created_at": "2026-01-20T18:01:00+00:00",
                    "impressions": 100,
                    "engagements": 99,
                    "clicks": 99,
                    "conversions": 99,
                    "attributed_revenue_usd": "99999.00",
                },
                {
                    "id": "res_no_end",
                    "participation_id": "part_no_end",
                    "is_final": True,
                    "measured_at": "2026-02-28T18:00:00+00:00",
                    "created_at": "2026-02-28T18:01:00+00:00",
                    "impressions": 100,
                    "engagements": 99,
                    "clicks": 99,
                    "conversions": 99,
                    "attributed_revenue_usd": "99999.00",
                },
                {
                    "id": "res_boundary",
                    "participation_id": "part_boundary",
                    "is_final": True,
                    "measured_at": "2026-02-28T18:00:00+00:00",
                    "created_at": "2026-02-28T18:01:00+00:00",
                    "impressions": 100,
                    "engagements": 99,
                    "clicks": 99,
                    "conversions": 99,
                    "attributed_revenue_usd": "99999.00",
                },
            ],
        }

        creator_by_campaign = {
            row["campaign_id"]: row["features"]
            for row in build_creator_prediction_features(dataset)
        }
        target_creator = creator_by_campaign["camp_target"]
        self.assertEqual(target_creator["historical_campaign_count"], 1)
        self.assertAlmostEqual(target_creator["historical_avg_engagement_rate"], 0.1, places=6)
        self.assertAlmostEqual(target_creator["historical_avg_ctr"], 0.05, places=6)
        self.assertAlmostEqual(target_creator["historical_avg_conversion_rate"], 0.1, places=6)
        self.assertAlmostEqual(target_creator["historical_avg_roas"], 3.0, places=6)
        self.assertEqual(target_creator["audience_relevance_score"], 1.0)
        self.assertAlmostEqual(target_creator["trust_score"], 0.85, places=6)

        campaign_by_id = {
            row["campaign_id"]: row["features"]
            for row in build_campaign_prediction_features(dataset)
        }
        target_campaign = campaign_by_id["camp_target"]
        self.assertEqual(target_campaign["historical_campaign_count"], 1)
        self.assertAlmostEqual(target_campaign["historical_avg_roas"], 3.0, places=6)
        self.assertEqual(target_campaign["duration_days"], 15.0)
        self.assertIsNone(campaign_by_id["camp_no_end"]["duration_days"])

    def test_preprocessor_handles_missing_values_categories_and_state_roundtrip(self) -> None:
        preprocessor = TabularPreprocessor(["followers", "engagement_rate"], ["platform"])

        with self.assertRaises(RuntimeError):
            preprocessor.transform([{"followers": 1000, "engagement_rate": 0.05, "platform": "instagram"}])
        with self.assertRaises(RuntimeError):
            preprocessor.state_dict()

        train_rows = [
            {"followers": 10000, "engagement_rate": "0.04", "platform": "Instagram"},
            {"followers": 30000, "engagement_rate": 0.06, "platform": "youtube"},
            {"followers": None, "engagement_rate": math.nan, "platform": None},
        ]
        transformed_train = preprocessor.fit_transform(train_rows)

        self.assertEqual(transformed_train[2]["followers"], 20000.0)
        self.assertEqual(transformed_train[2]["followers__missing"], 1.0)
        self.assertAlmostEqual(transformed_train[2]["engagement_rate"], 0.05, places=6)
        self.assertEqual(transformed_train[2]["engagement_rate__missing"], 1.0)
        self.assertEqual(transformed_train[0]["platform=instagram"], 1.0)
        self.assertEqual(transformed_train[2]["platform__missing"], 1.0)
        self.assertEqual(transformed_train[2]["platform__unknown"], 0.0)

        serialized = json.loads(json.dumps(preprocessor.state_dict()))
        restored = TabularPreprocessor.from_state_dict(serialized)

        prediction_rows = [
            {"followers": True, "engagement_rate": math.inf, "platform": "TikTok"},
            {"followers": 500000, "engagement_rate": 0.02, "platform": "  YOUTUBE "},
        ]
        expected = preprocessor.transform(prediction_rows)
        actual = restored.transform(prediction_rows)
        self.assertEqual(actual, expected)
        self.assertEqual(actual[0]["followers"], 20000.0)
        self.assertEqual(actual[0]["followers__missing"], 1.0)
        self.assertEqual(actual[0]["engagement_rate__missing"], 1.0)
        self.assertEqual(actual[0]["platform__missing"], 0.0)
        self.assertEqual(actual[0]["platform__unknown"], 1.0)
        self.assertEqual(actual[1]["platform=youtube"], 1.0)
        self.assertEqual(actual[1]["platform__unknown"], 0.0)

    def test_m31_preprocessors_produce_finite_consistent_vectors(self) -> None:
        dataset = load_dataset()
        creator_features = [row["features"] for row in build_creator_prediction_features(dataset)]
        campaign_features = [row["features"] for row in build_campaign_prediction_features(dataset)]

        c_prep = creator_preprocessor()
        c_matrix = c_prep.fit_transform(creator_features)
        self.assertEqual(len(c_matrix), 8)
        creator_keys = list(c_matrix[0].keys())
        for row in c_matrix:
            self.assertEqual(list(row.keys()), creator_keys)
            self.assertEqual(row["historical_avg_roas"], 0.0)
            self.assertEqual(row["historical_avg_roas__missing"], 1.0)
            for value in row.values():
                self.assertTrue(math.isfinite(value))

        camp_prep = campaign_preprocessor()
        camp_matrix = camp_prep.fit_transform(campaign_features)
        self.assertEqual(len(camp_matrix), 2)
        campaign_keys = list(camp_matrix[0].keys())
        for row in camp_matrix:
            self.assertEqual(list(row.keys()), campaign_keys)
            self.assertEqual(row["historical_avg_roas"], 0.0)
            self.assertEqual(row["historical_avg_roas__missing"], 1.0)
            for value in row.values():
                self.assertTrue(math.isfinite(value))

    def test_history_preprocessing_distinguishes_real_zero_from_missing(self) -> None:
        preprocessor = TabularPreprocessor(["historical_avg_roas"], [])
        transformed = preprocessor.fit_transform([
            {"historical_avg_roas": 0.0},
            {"historical_avg_roas": None},
            {"historical_avg_roas": 2.0},
        ])

        self.assertEqual(transformed[0]["historical_avg_roas"], 0.0)
        self.assertEqual(transformed[0]["historical_avg_roas__missing"], 0.0)
        self.assertEqual(transformed[1]["historical_avg_roas__missing"], 1.0)
        self.assertEqual(transformed[2]["historical_avg_roas__missing"], 0.0)
