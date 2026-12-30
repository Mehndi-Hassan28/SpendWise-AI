"""Quality checks for the deterministic M3.1 synthetic dataset fixture."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from scripts.prepare_synthetic_dataset import build_dataset

DATASET_PATH = Path(__file__).resolve().parents[1] / "data" / "synthetic" / "creator_campaign_seed_v1.json"
PROVENANCE_FIELDS = {"is_synthetic", "data_source", "seed_version"}
TIMESTAMP_FIELDS = {"created_at", "updated_at"}
REQUIRED_FIELDS = {
    "brands": {"id", "name", "slug", "industry", "primary_region", "brand_safety_tier", "currency"},
    "creators": {"id", "external_key", "display_name", "primary_category", "country_code", "primary_language", "is_active"},
    "creator_platform_profiles": {"id", "creator_id", "platform", "handle", "niche", "tier", "estimated_fee_usd", "currency", "is_verified_account", "is_active"},
    "creator_metric_snapshots": {"id", "profile_id", "captured_at", "followers_count", "avg_views", "avg_likes", "avg_comments", "avg_shares", "engagement_rate", "posts_last_30d", "suspicious_spike_flag"},
    "campaigns": {"id", "brand_id", "external_key", "name", "objective", "status", "target_category", "target_region", "budget_usd", "currency", "start_date", "end_date"},
    "campaign_participations": {"id", "campaign_id", "creator_id", "profile_id", "baseline_snapshot_id", "status", "agreed_fee_usd", "deliverables_count", "content_format", "currency"},
    "campaign_results": {"id", "participation_id", "measurement_window", "is_final", "measured_at", "attribution_model", "impressions", "reach", "engagements", "clicks", "click_through_conversions", "view_through_conversions", "conversions", "attributed_revenue_usd", "currency"},
}


def load_dataset() -> dict:
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


class SyntheticDatasetTests(unittest.TestCase):
    def test_fixture_is_deterministic_and_matches_generator(self) -> None:
        self.assertEqual(load_dataset(), build_dataset())


    def test_fixture_has_synthetic_provenance_and_required_values(self) -> None:
        dataset = load_dataset()
        self.assertEqual(dataset["metadata"]["data_mode"], "synthetic")
        self.assertTrue(dataset["metadata"]["is_synthetic"])
        self.assertEqual(dataset["metadata"]["dataset_version"], "m3.1-synthetic-v1")

        for table, required in REQUIRED_FIELDS.items():
            self.assertTrue(dataset[table], f"{table} should not be empty")
            for row in dataset[table]:
                self.assertTrue(required <= row.keys(), f"Missing fields in {table}: {required - row.keys()}")
                self.assertTrue(row["is_synthetic"])
                self.assertEqual(row["data_source"], "synthetic")
                self.assertEqual(row["seed_version"], dataset["metadata"]["dataset_version"])
                self.assertFalse(any(row[field] is None for field in required))
                self.assertTrue(row["created_at"])
                if table != "creator_metric_snapshots":
                    self.assertTrue(row["updated_at"])


    def test_ids_and_natural_keys_have_no_duplicates(self) -> None:
        dataset = load_dataset()
        all_ids = [row["id"] for table in REQUIRED_FIELDS for row in dataset[table]]
        self.assertEqual(len(all_ids), len(set(all_ids)))
        self.assertEqual(len({row["external_key"] for row in dataset["creators"]}), len(dataset["creators"]))
        self.assertEqual(len({row["slug"] for row in dataset["brands"]}), len(dataset["brands"]))
        self.assertEqual(len({row["external_key"] for row in dataset["campaigns"]}), len(dataset["campaigns"]))
        self.assertEqual(len({(row["platform"], row["handle"]) for row in dataset["creator_platform_profiles"]}), len(dataset["creator_platform_profiles"]))
        self.assertEqual(len({(row["profile_id"], row["captured_at"]) for row in dataset["creator_metric_snapshots"]}), len(dataset["creator_metric_snapshots"]))
        self.assertEqual(len({(row["campaign_id"], row["creator_id"]) for row in dataset["campaign_participations"]}), len(dataset["campaign_participations"]))
        self.assertEqual(len({(row["participation_id"], row["measurement_window"]) for row in dataset["campaign_results"]}), len(dataset["campaign_results"]))


    def test_relationships_and_pre_campaign_feature_timing_are_valid(self) -> None:
        dataset = load_dataset()
        creators = {row["id"] for row in dataset["creators"]}
        profiles = {row["id"]: row for row in dataset["creator_platform_profiles"]}
        snapshots = {row["id"]: row for row in dataset["creator_metric_snapshots"]}
        brands = {row["id"] for row in dataset["brands"]}
        campaigns = {row["id"]: row for row in dataset["campaigns"]}
        participations = {row["id"]: row for row in dataset["campaign_participations"]}

        for profile in profiles.values():
            self.assertIn(profile["creator_id"], creators)
            self.assertIn(profile["platform"], {"instagram", "youtube", "tiktok", "x", "twitch"})
            self.assertIn(profile["tier"], {"nano", "micro", "mid", "macro", "mega"})
            self.assertEqual(profile["currency"], "USD")
            self.assertEqual(profile["handle"], profile["handle"].lower())
            self.assertNotIn("@", profile["handle"])
            self.assertGreater(float(profile["estimated_fee_usd"]), 0)
            self.assertLessEqual(float(profile["min_fee_usd"]), float(profile["max_fee_usd"]))
        for creator in dataset["creators"]:
            self.assertEqual(len(creator["country_code"]), 2)
            self.assertTrue(creator["country_code"].isupper())
            self.assertGreaterEqual(float(creator["brand_safety_score"]), 0)
            self.assertLessEqual(float(creator["brand_safety_score"]), 1)
        for brand in dataset["brands"]:
            self.assertIn(brand["brand_safety_tier"], {"standard", "strict", "flexible"})
            self.assertEqual(brand["currency"], "USD")
            if brand["typical_monthly_budget_usd"] is not None:
                self.assertGreater(float(brand["typical_monthly_budget_usd"]), 0)
        for campaign in campaigns.values():
            self.assertIn(campaign["brand_id"], brands)
            self.assertGreaterEqual(campaign["end_date"], campaign["start_date"])
            self.assertGreater(float(campaign["budget_usd"]), 0)
            self.assertIn(campaign["objective"], {"awareness", "traffic", "conversions", "launch"})
            self.assertIn(campaign["status"], {"draft", "planned", "active", "completed", "cancelled"})
            self.assertIn(campaign["target_platform"], {"instagram", "youtube", "tiktok", "x", "twitch"})
            self.assertEqual(campaign["currency"], "USD")
            self.assertGreaterEqual(float(campaign["risk_ceiling"]), 0)
            self.assertLessEqual(float(campaign["risk_ceiling"]), 1)
        for participation in participations.values():
            self.assertIn(participation["campaign_id"], campaigns)
            self.assertIn(participation["creator_id"], creators)
            self.assertIn(participation["profile_id"], profiles)
            self.assertEqual(profiles[participation["profile_id"]]["creator_id"], participation["creator_id"])
            snapshot = snapshots[participation["baseline_snapshot_id"]]
            campaign = campaigns[participation["campaign_id"]]
            self.assertEqual(snapshot["profile_id"], participation["profile_id"])
            self.assertLess(snapshot["captured_at"][:10], campaign["start_date"])
            self.assertEqual(profiles[participation["profile_id"]]["platform"], campaign["target_platform"])
            self.assertGreater(float(participation["agreed_fee_usd"]), 0)
            self.assertGreaterEqual(participation["deliverables_count"], 1)
            self.assertIn(participation["status"], {"shortlisted", "contracted", "completed", "cancelled", "rejected"})
            self.assertIn(participation["content_format"], {"reel", "short", "video", "story", "post", "stream"})
        for result in dataset["campaign_results"]:
            self.assertIn(result["participation_id"], participations)
            self.assertEqual(result["measurement_window"], "final")
            self.assertTrue(result["is_final"])
            self.assertIn(result["attribution_model"], {"click_through", "view_through", "click_and_view"})
            self.assertEqual(result["currency"], "USD")
            for field in ("impressions", "reach", "engagements", "clicks", "click_through_conversions", "view_through_conversions", "conversions"):
                self.assertGreaterEqual(result[field], 0)
            if result["attribution_model"] == "click_through":
                self.assertEqual(result["view_through_conversions"], 0)
            if result["attribution_model"] == "view_through":
                self.assertEqual(result["click_through_conversions"], 0)
            self.assertGreaterEqual(float(result["attributed_revenue_usd"]), 0)
            if result["estimated_emv_usd"] is not None:
                self.assertGreaterEqual(float(result["estimated_emv_usd"]), 0)


    def test_numeric_ranges_and_outcome_consistency_are_valid(self) -> None:
        dataset = load_dataset()
        for snapshot in dataset["creator_metric_snapshots"]:
            for field in ("followers_count", "avg_views", "avg_likes", "avg_comments", "avg_shares", "posts_last_30d"):
                self.assertGreaterEqual(snapshot[field], 0)
            self.assertGreaterEqual(float(snapshot["engagement_rate"]), 0)
            self.assertLessEqual(float(snapshot["engagement_rate"]), 1)
            self.assertGreaterEqual(float(snapshot["engagement_volatility"]), 0)
            self.assertLessEqual(float(snapshot["engagement_volatility"]), 1)
            self.assertGreaterEqual(float(snapshot["audience_authenticity_score"]), 0)
            self.assertLessEqual(float(snapshot["audience_authenticity_score"]), 1)
            expected_rate = (snapshot["avg_likes"] + snapshot["avg_comments"] + snapshot["avg_shares"]) / snapshot["followers_count"]
            self.assertLess(abs(expected_rate - float(snapshot["engagement_rate"])), 0.00006)

        for result in dataset["campaign_results"]:
            self.assertGreaterEqual(result["reach"], 0)
            self.assertLessEqual(result["reach"], result["impressions"])
            self.assertLessEqual(result["clicks"], result["impressions"])
            self.assertEqual(result["conversions"], result["click_through_conversions"] + result["view_through_conversions"])
            self.assertIsNotNone(result["attributed_revenue_usd"])

