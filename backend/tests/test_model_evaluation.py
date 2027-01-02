"""Unit tests for M3.6 unified model evaluation."""

from __future__ import annotations

import copy
import math
import unittest

from app.ml.creator_model import load_creator_model
from app.ml.feature_engineering import load_dataset
from app.ml.model_evaluation import (
    EVALUATION_VERSION,
    MODEL_STATUS_PRELIMINARY,
    compare_against_baseline,
    compute_regression_metrics,
    evaluate_campaign_predictions,
    evaluate_creator_model,
    generate_evaluation_report,
    summarize_risk_assessments,
)


class ModelEvaluationTests(unittest.TestCase):
    def test_compute_regression_metrics_exact_and_edge_cases(self) -> None:
        metrics = compute_regression_metrics([1.0, 2.0, 3.0], [1.5, 2.0, 2.0])
        self.assertEqual(metrics["n_samples"], 3)
        self.assertEqual(metrics["n_skipped"], 0)
        self.assertAlmostEqual(metrics["mae"], 0.5, places=9)
        self.assertAlmostEqual(metrics["rmse"], math.sqrt(1.25 / 3.0), places=9)
        self.assertAlmostEqual(metrics["r2"], 1.0 - (1.25 / 2.0), places=9)

        single = compute_regression_metrics([2.0], [1.5])
        self.assertEqual(single["n_samples"], 1)
        self.assertIsNone(single["r2"])

        constant = compute_regression_metrics([5.0, 5.0], [4.0, 6.0])
        self.assertIsNone(constant["r2"])
        self.assertAlmostEqual(constant["mae"], 1.0, places=9)

        with_missing = compute_regression_metrics([1.0, None, math.nan, True, 3.0], [1.0, 2.0, 3.0, 1.0, 5.0])
        self.assertEqual(with_missing["n_samples"], 2)
        self.assertEqual(with_missing["n_skipped"], 3)
        self.assertAlmostEqual(with_missing["mae"], 1.0, places=9)

        empty = compute_regression_metrics([None], [1.0])
        self.assertEqual(empty["n_samples"], 0)
        self.assertEqual(empty["n_skipped"], 1)
        self.assertIsNone(empty["mae"])
        self.assertIsNone(empty["rmse"])
        self.assertIsNone(empty["r2"])

        with self.assertRaises(ValueError):
            compute_regression_metrics([1.0, 2.0], [1.0])

    def test_compare_against_baseline(self) -> None:
        comp = compare_against_baseline(
            {"mae": 0.25, "rmse": 0.50, "r2": 0.80},
            {"mae": 0.50, "rmse": 1.00, "r2": 0.20},
        )
        self.assertAlmostEqual(comp["mae_delta"], -0.25, places=9)
        self.assertAlmostEqual(comp["rmse_delta"], -0.50, places=9)
        self.assertAlmostEqual(comp["r2_delta"], 0.60, places=9)
        self.assertAlmostEqual(comp["mae_improvement_pct"], 50.0, places=9)
        self.assertAlmostEqual(comp["rmse_improvement_pct"], 50.0, places=9)
        self.assertTrue(comp["beats_baseline_mae"])
        self.assertTrue(comp["beats_baseline_rmse"])
        self.assertTrue(comp["beats_baseline_r2"])

        missing_base = compare_against_baseline(
            {"mae": 0.25, "rmse": 0.50, "r2": None},
            {"mae": 0.0, "rmse": None, "r2": 0.1},
        )
        self.assertIsNone(missing_base["mae_improvement_pct"])
        self.assertIsNone(missing_base["rmse_delta"])
        self.assertIsNone(missing_base["beats_baseline_r2"])

    def test_evaluate_creator_model_matches_saved_bundle(self) -> None:
        bundle = load_creator_model()
        result = evaluate_creator_model(bundle)

        self.assertTrue(result["is_synthetic"])
        self.assertEqual(result["evaluation_data_type"], "synthetic")
        saved_eval = bundle["evaluation"]
        self.assertEqual(result["sample_sizes"]["total"], saved_eval["n_total"])
        self.assertEqual(result["sample_sizes"]["train"], saved_eval["n_train"])
        self.assertEqual(result["sample_sizes"]["test"], saved_eval["n_test"])
        self.assertGreater(result["sample_sizes"]["total"], 100)
        self.assertEqual(result["split_strategy"]["campaign_overlap_count"], 0)
        self.assertIsNotNone(result["residual_diagnostics"])
        self.assertIsNotNone(result["feature_importance"])

        saved_test = bundle["evaluation"]["holdout"]["ridge_test"]
        recomputed_test = result["holdout"]["test_metrics"]
        self.assertAlmostEqual(recomputed_test["mae"], saved_test["mae"], places=9)
        self.assertAlmostEqual(recomputed_test["rmse"], saved_test["rmse"], places=9)
        self.assertAlmostEqual(recomputed_test["r2"], saved_test["r2"], places=9)
        self.assertTrue(result["holdout"]["comparison_vs_baseline"]["beats_baseline_mae"])
        self.assertTrue(result["campaign_group_cv"]["comparison_vs_baseline"]["beats_baseline_mae"])

    def test_evaluate_campaign_predictions_handles_missing_results(self) -> None:
        dataset = load_dataset()
        bundle = load_creator_model()

        full_eval = evaluate_campaign_predictions(dataset, bundle=bundle)
        self.assertEqual(full_eval["campaign_count"], 2)
        self.assertEqual(full_eval["campaigns_with_final_targets"], 2)
        self.assertEqual(full_eval["metrics"]["engagement_rate"]["n_samples"], 2)
        for row in full_eval["per_campaign"]:
            self.assertTrue(row["has_final_targets"])
            self.assertGreaterEqual(row["in_sample_creator_overlap"], 0)

        no_outcomes = copy.deepcopy(dataset)
        no_outcomes["campaign_results"] = []
        missing_eval = evaluate_campaign_predictions(no_outcomes, bundle=bundle)
        self.assertEqual(missing_eval["campaigns_with_final_targets"], 0)
        self.assertEqual(missing_eval["metrics"]["impressions"]["n_samples"], 0)
        self.assertIsNone(missing_eval["metrics"]["engagement_rate"]["mae"])

    def test_summarize_risk_assessments_handles_empty_and_mixed(self) -> None:
        empty = summarize_risk_assessments([])
        self.assertEqual(empty["n_campaigns"], 0)
        self.assertEqual(empty["risk_level_distribution"], {"LOW": 0, "MEDIUM": 0, "HIGH": 0})
        self.assertIsNone(empty["overall_risk_score_stats"]["mean"])

        sample = [
            {
                "campaign_id": "c1",
                "overall_risk_score": 0.2,
                "overall_risk_level": "LOW",
                "exceeds_risk_ceiling": False,
                "risk_factors": {
                    "budget_overrun_risk": {"score": 0.1, "level": "LOW", "status": "assessed"},
                    "low_engagement_risk": {"score": 0.5, "level": "MEDIUM", "status": "insufficient_data"},
                },
            },
            {
                "campaign_id": "c2",
                "overall_risk_score": 0.8,
                "overall_risk_level": "HIGH",
                "exceeds_risk_ceiling": True,
                "risk_factors": {
                    "budget_overrun_risk": {"score": 0.9, "level": "HIGH", "status": "assessed"},
                    "low_engagement_risk": {"score": 0.7, "level": "HIGH", "status": "assessed"},
                },
            },
        ]
        summary = summarize_risk_assessments(sample)
        self.assertEqual(summary["n_campaigns"], 2)
        self.assertEqual(summary["risk_level_distribution"], {"LOW": 1, "MEDIUM": 0, "HIGH": 1})
        self.assertEqual(summary["exceeds_risk_ceiling_count"], 1)
        self.assertEqual(summary["within_risk_ceiling_count"], 1)
        self.assertAlmostEqual(summary["overall_risk_score_stats"]["mean"], 0.5, places=9)
        self.assertEqual(summary["factor_summaries"]["low_engagement_risk"]["n_insufficient_data"], 1)
        self.assertEqual(summary["factor_summaries"]["low_engagement_risk"]["n_assessed"], 1)

    def test_generate_evaluation_report_structure_and_no_prediction_leakage(self) -> None:
        dataset = load_dataset()
        bundle = load_creator_model()
        report = generate_evaluation_report(dataset, bundle=bundle)

        self.assertEqual(report["evaluation_version"], EVALUATION_VERSION)
        self.assertEqual(report["data_mode"], "synthetic")
        self.assertTrue(report["is_synthetic"])
        self.assertTrue(report["is_preliminary"])
        self.assertFalse(report["is_production_ready"])
        self.assertEqual(report["model_status"], MODEL_STATUS_PRELIMINARY)
        self.assertFalse(report["leakage_controls"]["campaign_predictions_use_outcomes"])
        self.assertFalse(report["leakage_controls"]["risk_assessment_uses_outcomes"])
        self.assertTrue(report["leakage_controls"]["targets_joined_only_for_scoring"])
        self.assertTrue(report["limitations"])

        # Mutating campaign_results must NOT alter predictions or risk summaries, only actuals/errors.
        tampered = copy.deepcopy(dataset)
        for row in tampered["campaign_results"]:
            row["impressions"] = 1000
            row["engagements"] = 10
        tampered_report = generate_evaluation_report(tampered, bundle=bundle)

        self.assertEqual(
            report["risk_assessment_summary"],
            tampered_report["risk_assessment_summary"],
        )
        for orig, mod in zip(
            report["campaign_prediction_evaluation"]["per_campaign"],
            tampered_report["campaign_prediction_evaluation"]["per_campaign"],
        ):
            self.assertEqual(orig["predicted_impressions"], mod["predicted_impressions"])
            self.assertEqual(orig["predicted_engagements"], mod["predicted_engagements"])
            self.assertEqual(orig["predicted_engagement_rate"], mod["predicted_engagement_rate"])
            self.assertNotEqual(orig["actual_impressions"], mod["actual_impressions"])
