"""Unit tests for M3.4 campaign-level performance prediction and calculations."""

from __future__ import annotations

import copy
import math
import unittest

from app.ml.campaign_model import (
    CAMPAIGN_MODEL_VERSION,
    predict_campaign_performance,
    predict_campaigns_from_dataset,
)
from app.ml.creator_model import load_creator_model
from app.ml.feature_engineering import load_dataset


class _StubModel:
    def __init__(self, value: float) -> None:
        self._value = value

    def predict(self, X) -> list[float]:
        return [self._value for _ in range(len(X))]


def _stub_bundle(rate: float, base_bundle: dict) -> dict:
    return {
        "model_version": "stub-v1",
        "target_name": base_bundle["target_name"],
        "preprocessor_state": base_bundle["preprocessor_state"],
        "feature_names": base_bundle["feature_names"],
        "model": _StubModel(rate),
        "evaluation": {"is_synthetic": True},
    }


class CampaignModelTests(unittest.TestCase):
    def test_predict_campaigns_from_m31_dataset_matches_exact_formulas(self) -> None:
        dataset = load_dataset()
        bundle = load_creator_model()
        predictions = predict_campaigns_from_dataset(dataset, bundle=bundle)

        self.assertEqual(len(predictions), 2)
        for pred in predictions:
            self.assertEqual(pred["campaign_model_version"], CAMPAIGN_MODEL_VERSION)
            self.assertEqual(pred["creator_model_version"], bundle["model_version"])
            self.assertTrue(pred["is_preliminary"])
            self.assertTrue(pred["is_synthetic"])
            self.assertEqual(pred["creator_count"], 4)
            self.assertEqual(pred["predicted_creator_count"], 4)
            self.assertEqual(pred["impressions_creator_count"], 4)
            self.assertEqual(pred["rate_basis"], "impressions_weighted")
            self.assertEqual(pred["campaign_context"]["duration_days"], 31.0)

            sum_impr = sum(c["expected_impressions"] for c in pred["creator_predictions"])
            sum_eng = sum(c["expected_engagements"] for c in pred["creator_predictions"])
            total_fees = pred["campaign_context"]["total_estimated_creator_fees_usd"]

            self.assertAlmostEqual(pred["expected_impressions"], sum_impr, places=6)
            self.assertAlmostEqual(pred["expected_engagements"], sum_eng, places=6)
            self.assertAlmostEqual(pred["expected_engagement_rate"], sum_eng / sum_impr, places=9)
            self.assertAlmostEqual(pred["expected_cpm_usd"], (total_fees / sum_impr) * 1000.0, places=6)
            self.assertAlmostEqual(pred["expected_cost_per_engagement_usd"], total_fees / sum_eng, places=6)
            self.assertTrue(math.isfinite(pred["expected_engagement_rate"]))

    def test_campaign_predictions_do_not_leak_campaign_results(self) -> None:
        baseline = load_dataset()
        mutated = copy.deepcopy(baseline)
        for result in mutated["campaign_results"]:
            result["impressions"] = 999999999
            result["engagements"] = 99999999
            result["clicks"] = 9999999
            result["conversions"] = 999999
            result["attributed_revenue_usd"] = "9999999.00"

        bundle = load_creator_model()
        self.assertEqual(
            predict_campaigns_from_dataset(baseline, bundle=bundle),
            predict_campaigns_from_dataset(mutated, bundle=bundle),
        )

    def test_invalid_container_inputs_raise_value_error(self) -> None:
        bundle = load_creator_model()
        with self.assertRaises(ValueError):
            predict_campaign_performance("not-a-dict", [], bundle=bundle)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            predict_campaign_performance({}, "not-a-list", bundle=bundle)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            predict_campaign_performance({}, ["bad-entry"], bundle=bundle)  # type: ignore[list-item]

    def test_handles_empty_missing_and_invalid_campaign_inputs(self) -> None:
        bundle = load_creator_model()

        empty_pred = predict_campaign_performance(
            {"campaign_id": "empty-1", "budget_usd": -100, "start_date": "2026-08-10", "end_date": "2026-08-01"},
            [],
            bundle=bundle,
        )
        self.assertEqual(empty_pred["creator_count"], 0)
        self.assertIsNone(empty_pred["expected_impressions"])
        self.assertIsNone(empty_pred["expected_engagements"])
        self.assertIsNone(empty_pred["expected_engagement_rate"])
        self.assertEqual(empty_pred["rate_basis"], "unavailable")
        self.assertIsNone(empty_pred["campaign_context"]["budget_usd"])
        self.assertIsNone(empty_pred["campaign_context"]["duration_days"])
        self.assertGreaterEqual(len(empty_pred["warnings"]), 3)

        # Raw creator dict missing avg_views/deliverables falls back to unweighted mean without mutating input.
        raw_creator = {
            "creator_id": "raw-1",
            "followers": 20000,
            "niche": "beauty",
            "estimated_fee_usd": 1500,
        }
        snapshot = copy.deepcopy(raw_creator)
        pred = predict_campaign_performance(
            {"id": "camp-raw", "objective": "awareness", "target_category": "Beauty", "budget_usd": 1000},
            [raw_creator],
            bundle=bundle,
        )
        self.assertEqual(raw_creator, snapshot)
        self.assertEqual(pred["campaign_id"], "camp-raw")
        self.assertIsNone(pred["expected_impressions"])
        self.assertIsNone(pred["expected_engagements"])
        self.assertEqual(pred["rate_basis"], "unweighted_creator_mean")
        self.assertEqual(pred["campaign_context"]["audience_relevance_score"], 1.0)
        self.assertAlmostEqual(pred["campaign_context"]["fee_to_budget_ratio"], 1.5, places=6)
        self.assertTrue(any("exceed campaign budget_usd" in w for w in pred["warnings"]))

    def test_clips_out_of_bounds_creator_rates_and_records_warning(self) -> None:
        base_bundle = load_creator_model()
        stub_high = _stub_bundle(1.25, base_bundle)
        pred_high = predict_campaign_performance(
            {"campaign_id": "c-high", "budget_usd": 5000},
            [{"creator_id": "x1", "avg_views": 10000, "deliverables_count": 2, "estimated_fee_usd": 500}],
            bundle=stub_high,
        )
        creator = pred_high["creator_predictions"][0]
        self.assertTrue(creator["was_clipped"])
        self.assertEqual(creator["raw_predicted_engagement_rate"], 1.25)
        self.assertEqual(creator["predicted_engagement_rate"], 1.0)
        self.assertEqual(pred_high["expected_impressions"], 40000.0)
        self.assertEqual(pred_high["expected_engagements"], 40000.0)
        self.assertEqual(pred_high["expected_engagement_rate"], 1.0)
        self.assertTrue(any("clipped" in w for w in pred_high["warnings"]))

        stub_low = _stub_bundle(-0.05, base_bundle)
        pred_low = predict_campaign_performance(
            {"campaign_id": "c-low", "budget_usd": 5000},
            [{"creator_id": "x2", "avg_views": 10000, "deliverables_count": 1, "estimated_fee_usd": 500}],
            bundle=stub_low,
        )
        self.assertEqual(pred_low["expected_engagements"], 0.0)
        self.assertEqual(pred_low["expected_engagement_rate"], 0.0)
        self.assertIsNone(pred_low["expected_cost_per_engagement_usd"])

    def test_propagates_residual_std_error_bounds_honestly(self) -> None:
        bundle = load_creator_model()
        dataset = load_dataset()
        preds = predict_campaigns_from_dataset(dataset, bundle=bundle)
        for pred in preds:
            if bundle.get("uncertainty", {}).get("residual_std_error") is not None:
                self.assertIsNotNone(pred["residual_std_error"])
                self.assertIsNotNone(pred["expected_engagement_rate_low"])
                self.assertIsNotNone(pred["expected_engagement_rate_high"])
                self.assertLessEqual(pred["expected_engagement_rate_low"], pred["expected_engagement_rate"])
                self.assertGreaterEqual(pred["expected_engagement_rate_high"], pred["expected_engagement_rate"])
                self.assertLessEqual(pred["expected_engagements_low"], pred["expected_engagements"])
                self.assertGreaterEqual(pred["expected_engagements_high"], pred["expected_engagements"])
                self.assertIn("not predicted by ML", pred["uncertainty_note"])
