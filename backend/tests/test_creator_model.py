"""Unit tests for M3.3 creator performance model training, persistence, and prediction."""

from __future__ import annotations

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

from app.ml.creator_model import (
    RANDOM_STATE,
    TARGET_NAME,
    build_creator_training_examples,
    load_creator_model,
    predict_creator_performance,
    save_creator_model,
    train_creator_model,
)
from app.ml.feature_engineering import (
    GENERATOR_DATASET_VERSION,
    build_creator_prediction_features,
    load_dataset,
    load_generator_training_dataset,
)


class CreatorModelTests(unittest.TestCase):
    def test_training_examples_use_existing_final_results_only(self) -> None:
        dataset = load_dataset()
        examples = build_creator_training_examples(dataset)
        self.assertEqual(len(examples), 8)
        for example in examples:
            self.assertGreater(example["target"], 0.0)
            self.assertLessEqual(example["target"], 1.0)
            self.assertNotIn("impressions", example["features"])
            self.assertNotIn("engagements", example["features"])

        mutated = copy.deepcopy(dataset)
        mutated["campaign_results"][0]["is_final"] = False
        self.assertEqual(len(build_creator_training_examples(mutated)), 7)

    def test_train_creator_model_is_reproducible_and_leak_free(self) -> None:
        dataset = load_dataset()
        first = train_creator_model(dataset, test_size=0.25, random_state=RANDOM_STATE)
        second = train_creator_model(dataset, test_size=0.25, random_state=RANDOM_STATE)

        eval_first = first["evaluation"]
        eval_second = second["evaluation"]
        self.assertEqual(eval_first, eval_second)
        self.assertEqual(eval_first["n_total"], 8)
        self.assertEqual(eval_first["n_train"], 6)
        self.assertEqual(eval_first["n_test"], 2)

        holdout = eval_first["holdout"]
        self.assertTrue(set(holdout["train_creator_ids"]).isdisjoint(holdout["test_creator_ids"]))
        self.assertIn("mae", holdout["baseline_test"])
        self.assertIn("rmse", holdout["baseline_test"])
        self.assertIn("mae", holdout["ridge_test"])
        self.assertIn("rmse", holdout["ridge_test"])

        # Preprocessor state must come strictly from training rows (no test-only category leaked).
        group_cv = eval_first["campaign_group_cv"]
        self.assertIsNotNone(group_cv)
        self.assertEqual(group_cv["n_splits"], 2)

        # Verify changing test-set target values does not change fitted model parameters or predictions.
        test_creator_ids = set(holdout["test_creator_ids"])
        part_by_creator = {
            row["creator_id"]: row["id"] for row in dataset["campaign_participations"]
        }
        test_part_ids = {part_by_creator[cid] for cid in test_creator_ids}
        tampered = copy.deepcopy(dataset)
        for result in tampered["campaign_results"]:
            if result["participation_id"] in test_part_ids:
                result["engagements"] = 1
                result["impressions"] = 100000
        retrained = train_creator_model(tampered, test_size=0.25, random_state=RANDOM_STATE)
        sample_features = build_creator_prediction_features(dataset)[0]["features"]
        self.assertAlmostEqual(
            predict_creator_performance(sample_features, bundle=first)["predicted_value"],
            predict_creator_performance(sample_features, bundle=retrained)["predicted_value"],
            places=10,
        )

    def test_save_load_and_predict_roundtrip(self) -> None:
        dataset = load_dataset()
        bundle = train_creator_model(dataset, test_size=0.25, random_state=RANDOM_STATE)
        creator_features = build_creator_prediction_features(dataset)[0]["features"]

        with tempfile.TemporaryDirectory() as tmpdir:
            model_path = Path(tmpdir) / "creator_model.joblib"
            meta_path = Path(tmpdir) / "creator_model.meta.json"
            saved_model, saved_meta = save_creator_model(bundle, model_path=model_path, metadata_path=meta_path)

            self.assertTrue(saved_model.exists())
            self.assertTrue(saved_meta.exists())

            metadata = json.loads(saved_meta.read_text(encoding="utf-8"))
            self.assertEqual(metadata["target_name"], TARGET_NAME)
            self.assertIn("preprocessor_state", metadata)
            self.assertIn("feature_names", metadata)
            self.assertIn("evaluation", metadata)
            self.assertNotIn("model", metadata)

            loaded = load_creator_model(saved_model)
            pred_in_memory = predict_creator_performance(creator_features, bundle=bundle)
            pred_from_disk = predict_creator_performance(creator_features, bundle=loaded)
            pred_by_path = predict_creator_performance(creator_features, model_path=saved_model)

            self.assertEqual(pred_in_memory, pred_from_disk)
            self.assertEqual(pred_in_memory, pred_by_path)
            self.assertEqual(pred_in_memory["target"], TARGET_NAME)
            self.assertTrue(math.isfinite(pred_in_memory["predicted_value"]))

    def test_predict_handles_missing_and_unseen_features(self) -> None:
        bundle = train_creator_model(load_dataset(), test_size=0.25, random_state=RANDOM_STATE)
        sparse_features = {
            "followers": 25000,
            "engagement_rate": 0.05,
            "platform": "tiktok",  # unseen category in M3.1
            "trust_score": None,
        }
        result = predict_creator_performance(sparse_features, bundle=bundle)
        self.assertEqual(result["target"], TARGET_NAME)
        self.assertTrue(math.isfinite(result["predicted_value"]))

    def test_train_requires_minimum_examples(self) -> None:
        tiny = copy.deepcopy(load_dataset())
        tiny["campaign_results"] = tiny["campaign_results"][:2]
        with self.assertRaises(ValueError):
            train_creator_model(tiny)

    def test_model_comparison_and_honest_uncertainty_bounds(self) -> None:
        dataset = load_dataset()
        bundle = train_creator_model(dataset, test_size=0.25, random_state=RANDOM_STATE)
        evaluation = bundle["evaluation"]

        comparison = evaluation["model_comparison"]
        self.assertIn(comparison["winner"], {"ridge", "xgboost"})
        self.assertFalse(comparison["reliable_cv"])
        self.assertIsNotNone(comparison["sample_size_warning"])
        self.assertIn("baseline_mean", comparison["candidates"])
        self.assertIn("ridge", comparison["candidates"])
        if comparison["xgboost_available"]:
            self.assertIn("xgboost", comparison["candidates"])

        uncertainty = bundle["uncertainty"]
        self.assertEqual(uncertainty["method"], "out_of_fold_residual_std_error")
        self.assertIsNotNone(uncertainty["residual_std_error"])
        self.assertGreaterEqual(uncertainty["residual_std_error"], 0.0)
        self.assertEqual(uncertainty["n_residuals"], evaluation["n_train"])

        sample_features = build_creator_prediction_features(dataset)[0]["features"]
        pred = predict_creator_performance(sample_features, bundle=bundle)
        self.assertIsNotNone(pred["prediction_interval_low"])
        self.assertIsNotNone(pred["prediction_interval_high"])
        self.assertGreaterEqual(pred["prediction_interval_low"], 0.0)
        self.assertLessEqual(pred["prediction_interval_high"], 1.0)
        self.assertLessEqual(pred["prediction_interval_low"], pred["predicted_value"])
        self.assertGreaterEqual(pred["prediction_interval_high"], pred["predicted_value"])

    def test_default_generator_dataset_temporal_split_and_no_campaign_overlap(self) -> None:
        dataset = load_generator_training_dataset()
        bundle = train_creator_model(dataset=None)
        evaluation = bundle["evaluation"]

        self.assertEqual(evaluation["dataset_version"], GENERATOR_DATASET_VERSION)
        self.assertTrue(evaluation["is_synthetic"])
        self.assertGreater(evaluation["n_total"], 100)
        self.assertGreater(evaluation["n_train"], evaluation["n_features_encoded"])
        self.assertGreater(evaluation["n_test"], 0)

        split_meta = evaluation["split_strategy"]
        self.assertEqual(split_meta["strategy"], "temporal_campaign_holdout")
        self.assertTrue(split_meta["strictly_chronological"])
        self.assertEqual(split_meta["campaign_overlap_count"], 0)

        holdout = evaluation["holdout"]
        self.assertTrue(
            set(holdout["train_campaign_ids"]).isdisjoint(holdout["test_campaign_ids"])
        )

        cv = evaluation["campaign_group_cv"]
        self.assertIsNotNone(cv)
        self.assertEqual(cv["n_splits"], 5)
        self.assertEqual(cv["campaign_overlap_count"], 0)

        comparison = evaluation["model_comparison"]
        self.assertTrue(comparison["reliable_cv"])
        self.assertIn(comparison["winner"], {"ridge", "xgboost"})
        self.assertIn("oof_validation", evaluation["residual_diagnostics"])
        self.assertIn("temporal_holdout", evaluation["residual_diagnostics"])
        self.assertGreater(len(evaluation["feature_importance"]["top_features"]), 0)

        # Ensure changing holdout campaign targets cannot affect fitted model predictions.
        test_campaigns = set(holdout["test_campaign_ids"])
        test_part_ids = {
            p["id"]
            for p in dataset["campaign_participations"]
            if p["campaign_id"] in test_campaigns
        }
        tampered = copy.deepcopy(dataset)
        for result in tampered["campaign_results"]:
            if result["participation_id"] in test_part_ids:
                result["engagements"] = 1
                result["impressions"] = 100000
        retrained = train_creator_model(tampered)
        sample_features = build_creator_prediction_features(dataset)[0]["features"]
        self.assertAlmostEqual(
            predict_creator_performance(sample_features, bundle=bundle)["predicted_value"],
            predict_creator_performance(sample_features, bundle=retrained)["predicted_value"],
            places=10,
        )

    def test_predictions_change_with_creator_inputs(self) -> None:
        bundle = train_creator_model()
        low_er = {
            "platform": "instagram", "tier": "macro", "primary_category": "beauty",
            "followers": 600000, "avg_views": 120000, "engagement_rate": 0.015,
            "audience_authenticity_score": 0.72, "deliverables_count": 1, "estimated_fee_usd": 4500,
        }
        high_er = {
            "platform": "instagram", "tier": "nano", "primary_category": "beauty",
            "followers": 8000, "avg_views": 4000, "engagement_rate": 0.085,
            "audience_authenticity_score": 0.96, "deliverables_count": 1, "estimated_fee_usd": 400,
        }
        p_low = predict_creator_performance(low_er, bundle=bundle)["predicted_value"]
        p_high = predict_creator_performance(high_er, bundle=bundle)["predicted_value"]
        self.assertGreater(p_high, p_low)
