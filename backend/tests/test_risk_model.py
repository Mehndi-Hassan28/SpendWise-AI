"""Unit tests for M3.5 heuristic campaign risk assessment."""

from __future__ import annotations

import copy
import unittest

from app.ml.creator_model import load_creator_model
from app.ml.feature_engineering import load_dataset
from app.ml.risk_model import (
    FACTOR_WEIGHTS,
    RISK_MODEL_VERSION,
    THRESHOLDS_VERSION,
    assess_campaign_risk,
    assess_campaigns_from_dataset,
)


def _balanced_prediction() -> dict:
    return {
        "campaign_id": "balanced-camp",
        "is_synthetic": True,
        "creator_count": 4,
        "predicted_creator_count": 4,
        "impressions_creator_count": 4,
        "expected_impressions": 400000.0,
        "expected_engagements": 24000.0,
        "expected_engagement_rate": 0.06,
        "campaign_context": {
            "budget_usd": 10000.0,
            "total_estimated_creator_fees_usd": 4000.0,
            "fee_to_budget_ratio": 0.40,
            "mean_trust_score": 0.90,
            "audience_relevance_score": 0.75,
        },
        "creator_predictions": [
            {"creator_id": f"c{i}", "expected_impressions": 100000.0, "fee_usd": 1000.0, "was_clipped": False}
            for i in range(4)
        ],
    }


class RiskModelTests(unittest.TestCase):
    def test_assess_campaigns_from_m31_dataset_structure_and_weights(self) -> None:
        dataset = load_dataset()
        bundle = load_creator_model()
        results = assess_campaigns_from_dataset(dataset, bundle=bundle)

        self.assertEqual(len(results), 2)
        self.assertAlmostEqual(sum(FACTOR_WEIGHTS.values()), 1.0, places=9)

        for result in results:
            self.assertEqual(result["risk_model_version"], RISK_MODEL_VERSION)
            self.assertEqual(result["thresholds_version"], THRESHOLDS_VERSION)
            self.assertTrue(result["is_preliminary"])
            self.assertTrue(result["is_synthetic"])
            self.assertIn(result["overall_risk_level"], {"LOW", "MEDIUM", "HIGH"})
            self.assertGreaterEqual(result["overall_risk_score"], 0.0)
            self.assertLessEqual(result["overall_risk_score"], 1.0)
            self.assertEqual(set(result["risk_factors"].keys()), set(FACTOR_WEIGHTS.keys()))
            self.assertIsNotNone(result["risk_ceiling"])
            self.assertEqual(
                result["exceeds_risk_ceiling"],
                result["overall_risk_score"] > result["risk_ceiling"],
            )
            summed = round(sum(f["weighted_score"] for f in result["risk_factors"].values()), 6)
            self.assertAlmostEqual(result["overall_risk_score"], summed, places=6)
            for factor in result["risk_factors"].values():
                self.assertIn(factor["level"], {"LOW", "MEDIUM", "HIGH"})
                self.assertTrue(factor["explanation"])

    def test_risk_assessment_does_not_leak_campaign_results(self) -> None:
        baseline = load_dataset()
        mutated = copy.deepcopy(baseline)
        for row in mutated["campaign_results"]:
            row["impressions"] = 1
            row["engagements"] = 1
            row["clicks"] = 0
            row["conversions"] = 0
            row["attributed_revenue_usd"] = "0.00"

        bundle = load_creator_model()
        self.assertEqual(
            assess_campaigns_from_dataset(baseline, bundle=bundle),
            assess_campaigns_from_dataset(mutated, bundle=bundle),
        )

    def test_low_medium_and_high_overall_risk_levels(self) -> None:
        low_res = assess_campaign_risk(_balanced_prediction(), risk_ceiling=0.35)
        self.assertEqual(low_res["overall_risk_level"], "LOW")
        self.assertFalse(low_res["exceeds_risk_ceiling"])
        for factor in low_res["risk_factors"].values():
            self.assertEqual(factor["level"], "LOW")

        medium_pred = _balanced_prediction()
        medium_pred["expected_engagement_rate"] = 0.025
        medium_pred["campaign_context"]["fee_to_budget_ratio"] = 0.95
        medium_pred["creator_predictions"][0]["expected_impressions"] = 250000.0
        medium_pred["creator_predictions"][1]["expected_impressions"] = 100000.0
        medium_pred["creator_predictions"][2]["expected_impressions"] = 30000.0
        medium_pred["creator_predictions"][3]["expected_impressions"] = 20000.0
        medium_res = assess_campaign_risk(medium_pred, risk_ceiling=0.35)
        self.assertEqual(medium_res["overall_risk_level"], "MEDIUM")
        self.assertTrue(medium_res["exceeds_risk_ceiling"])
        self.assertEqual(medium_res["risk_factors"]["budget_overrun_risk"]["level"], "MEDIUM")
        self.assertEqual(medium_res["risk_factors"]["low_engagement_risk"]["level"], "MEDIUM")
        self.assertEqual(medium_res["risk_factors"]["creator_concentration_risk"]["level"], "HIGH")

        high_pred = _balanced_prediction()
        high_pred["creator_count"] = 1
        high_pred["predicted_creator_count"] = 0
        high_pred["impressions_creator_count"] = 0
        high_pred["expected_engagement_rate"] = 0.01
        high_pred["campaign_context"] = {
            "budget_usd": 1000.0,
            "total_estimated_creator_fees_usd": 1500.0,
            "fee_to_budget_ratio": 1.50,
            "mean_trust_score": None,
            "audience_relevance_score": None,
        }
        high_pred["creator_predictions"] = [
            {"creator_id": "only", "expected_impressions": None, "fee_usd": 1500.0, "was_clipped": True}
        ]
        high_res = assess_campaign_risk(high_pred)
        self.assertEqual(high_res["overall_risk_level"], "HIGH")
        self.assertEqual(high_res["risk_factors"]["budget_overrun_risk"]["level"], "HIGH")
        self.assertEqual(high_res["risk_factors"]["low_engagement_risk"]["level"], "HIGH")
        self.assertEqual(high_res["risk_factors"]["data_sufficiency_risk"]["level"], "HIGH")
        self.assertEqual(high_res["risk_factors"]["creator_concentration_risk"]["basis"], "fee_share")
        self.assertEqual(high_res["risk_factors"]["creator_concentration_risk"]["level"], "HIGH")

    def test_empty_and_missing_inputs_are_handled_safely(self) -> None:
        empty_res = assess_campaign_risk(
            {
                "campaign_id": "empty",
                "creator_count": 0,
                "predicted_creator_count": 0,
                "impressions_creator_count": 0,
                "expected_engagement_rate": None,
                "campaign_context": {},
                "creator_predictions": [],
            },
            risk_ceiling=1.5,
        )
        self.assertEqual(empty_res["overall_risk_level"], "HIGH")
        self.assertEqual(empty_res["risk_factors"]["budget_overrun_risk"]["status"], "insufficient_data")
        self.assertEqual(empty_res["risk_factors"]["low_engagement_risk"]["status"], "insufficient_data")
        self.assertEqual(empty_res["risk_factors"]["data_sufficiency_risk"]["status"], "insufficient_data")
        self.assertEqual(empty_res["risk_factors"]["creator_concentration_risk"]["basis"], "unavailable")
        self.assertIsNone(empty_res["risk_ceiling"])
        self.assertIsNone(empty_res["exceeds_risk_ceiling"])
        self.assertTrue(any("escalated to HIGH" in w for w in empty_res["warnings"]))

    def test_invalid_inputs_do_not_crash_except_non_mapping_root(self) -> None:
        with self.assertRaises(ValueError):
            assess_campaign_risk("not-a-mapping")  # type: ignore[arg-type]

        res = assess_campaign_risk(
            {
                "campaign_id": "bad-fields",
                "expected_engagement_rate": 2.5,
                "campaign_context": "invalid",
                "creator_predictions": ["bad-item"],
            }
        )
        self.assertEqual(res["risk_factors"]["low_engagement_risk"]["status"], "insufficient_data")
        self.assertEqual(res["overall_risk_level"], "HIGH")
        self.assertGreaterEqual(len(res["warnings"]), 3)
