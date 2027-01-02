import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { resolveCampaignOptimizationRestrictions } from "../src/lib/workflow-optimization-restrictions.ts";

test("direct optimization restriction payload includes campaign platform and category", () => {
  const result = resolveCampaignOptimizationRestrictions("instagram", " beauty ");

  assert.deepEqual(result, {
    ok: true,
    allowedPlatforms: ["instagram"],
    requiredCategories: ["beauty"],
  });
});

test("manual platform selection including campaign target stays restricted to target", () => {
  const result = resolveCampaignOptimizationRestrictions(
    "instagram",
    "beauty",
    ["youtube", "instagram", "tiktok"],
  );

  assert.deepEqual(result, {
    ok: true,
    allowedPlatforms: ["instagram"],
    requiredCategories: ["beauty"],
  });
});

test("manual platform selection excluding campaign target returns a conflict", () => {
  const result = resolveCampaignOptimizationRestrictions("instagram", "beauty", ["youtube"]);

  assert.deepEqual(result, {
    ok: false,
    error: "Campaign requires instagram; the selected platform filters exclude it. Update the allowed platform selection to continue.",
  });
});

test("missing campaign restrictions preserve ad hoc manual platform behavior", () => {
  assert.deepEqual(resolveCampaignOptimizationRestrictions(null, "  ", ["youtube", "tiktok"]), {
    ok: true,
    allowedPlatforms: ["youtube", "tiktok"],
    requiredCategories: null,
  });
  assert.deepEqual(resolveCampaignOptimizationRestrictions(undefined, null), {
    ok: true,
    allowedPlatforms: null,
    requiredCategories: null,
  });
});

test("Trend Scout agent restrictions match the campaign optimizer restrictions", () => {
  const direct = resolveCampaignOptimizationRestrictions("tiktok", "gaming", ["tiktok", "x"]);
  const agent = resolveCampaignOptimizationRestrictions("tiktok", "gaming");

  assert.equal(direct.ok, true);
  assert.equal(agent.ok, true);
  assert.deepEqual(direct, agent);
});

test("both request paths attach resolved restrictions and return before submission on conflict", async () => {
  const directSource = await readFile(
    new URL("../src/components/optimization-preview.tsx", import.meta.url),
    "utf8",
  );
  const trendSource = await readFile(
    new URL("../src/components/ai-studio/trend-scout-view.tsx", import.meta.url),
    "utf8",
  );

  for (const source of [directSource, trendSource]) {
    assert.match(source, /resolveCampaignOptimizationRestrictions\(/);
    assert.match(source, /if \(!restrictions\.ok\)\s*\{/);
    assert.match(source, /allowed_platforms: restrictions\.allowedPlatforms/);
    assert.match(source, /required_categories: restrictions\.requiredCategories/);
  }

  assert.ok(directSource.indexOf("if (!restrictions.ok)") < directSource.indexOf("allocateBudget(problem)"));
  assert.ok(trendSource.indexOf("if (!restrictions.ok)") < trendSource.indexOf("analyzeCampaignWithAgent({"));
});
