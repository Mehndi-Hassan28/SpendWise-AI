import assert from "node:assert/strict";
import test from "node:test";
import {
  creatorIdsToLoad,
  hasPlatformProfile,
  mergeCreatorBundles,
  resolveWorkflowCreatorSelection,
  selectCampaignCategoryBundles,
} from "../src/lib/workflow-creator-selection.ts";

const bundle = (id) => ({ creator: { id } });

test("required selected creator IDs are loaded even outside the default page", () => {
  assert.deepEqual(creatorIdsToLoad(["a", "b"], ["b", "z"]), ["a", "b", "z"]);
});

test("explicit selection never falls back to unrelated creator bundles", () => {
  const result = resolveWorkflowCreatorSelection([bundle("other")], ["selected"], 8);

  assert.deepEqual(result.bundles, []);
  assert.deepEqual(result.missingIds, ["selected"]);
});

test("partial explicit selection reports every missing ID", () => {
  const result = resolveWorkflowCreatorSelection(
    [bundle("selected-a")],
    ["selected-a", "selected-b"],
    8,
  );

  assert.deepEqual(result.bundles.map((item) => item.creator.id), ["selected-a"]);
  assert.deepEqual(result.missingIds, ["selected-b"]);
});

test("fallback roster is used only when the user has no explicit selection", () => {
  const result = resolveWorkflowCreatorSelection(
    [bundle("a"), bundle("b"), bundle("c")],
    [],
    2,
  );

  assert.deepEqual(result.bundles.map((item) => item.creator.id), ["a", "b"]);
  assert.deepEqual(result.missingIds, []);
});

test("merging loaded details replaces duplicates and preserves other bundles", () => {
  const result = mergeCreatorBundles(
    [{ creator: { id: "a", display_name: "old" } }, bundle("b")],
    [{ creator: { id: "a", display_name: "fresh" } }, bundle("c")],
  );

  assert.deepEqual(result.map((item) => item.creator.id), ["a", "b", "c"]);
  assert.equal(result[0].creator.display_name, "fresh");
});

test("campaign category with no matches never falls back to unrelated creators", () => {
  const result = selectCampaignCategoryBundles(
    [
      { creator: { id: "a", primary_category: "beauty" } },
      { creator: { id: "b", primary_category: "gaming" } },
    ],
    "fitness",
    8,
  );

  assert.deepEqual(result, []);
});

test("missing campaign category uses the bounded default roster", () => {
  const bundles = [
    { creator: { id: "a", primary_category: "beauty" } },
    { creator: { id: "b", primary_category: "gaming" } },
    { creator: { id: "c", primary_category: "fitness" } },
  ];

  assert.deepEqual(selectCampaignCategoryBundles(bundles, null, 2), bundles.slice(0, 2));
});

test("explicit selection reports loaded creators without a platform profile", () => {
  const result = resolveWorkflowCreatorSelection(
    [
      { creator: { id: "ready", profiles: [{ is_active: true }] } },
      { creator: { id: "incomplete", profiles: [] } },
    ],
    ["ready", "incomplete"],
    8,
    hasPlatformProfile,
  );

  assert.deepEqual(result.bundles.map((item) => item.creator.id), ["ready"]);
  assert.deepEqual(result.missingIds, ["incomplete"]);
});

test("a creator is usable only when at least one platform profile is active", () => {
  assert.equal(hasPlatformProfile({ creator: { id: "none", profiles: [] } }), false);
  assert.equal(
    hasPlatformProfile({ creator: { id: "active", profiles: [{ is_active: true }] } }),
    true,
  );
  assert.equal(
    hasPlatformProfile({ creator: { id: "inactive", profiles: [{ is_active: false }] } }),
    false,
  );
  assert.equal(
    hasPlatformProfile({
      creator: { id: "mixed", profiles: [{ is_active: false }, { is_active: true }] },
    }),
    true,
  );
});
