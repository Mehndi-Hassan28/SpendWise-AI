import type { Platform } from "@/lib/api/types";

export type CampaignOptimizationRestrictionResult =
  | {
      ok: true;
      allowedPlatforms: Platform[] | null;
      requiredCategories: string[] | null;
    }
  | { ok: false; error: string };

export function resolveCampaignOptimizationRestrictions(
  targetPlatform: Platform | null | undefined,
  targetCategory: string | null | undefined,
  manuallyAllowedPlatforms: Platform[] = [],
): CampaignOptimizationRestrictionResult {
  if (
    targetPlatform &&
    manuallyAllowedPlatforms.length > 0 &&
    !manuallyAllowedPlatforms.includes(targetPlatform)
  ) {
    return {
      ok: false,
      error: `Campaign requires ${targetPlatform}; the selected platform filters exclude it. Update the allowed platform selection to continue.`,
    };
  }

  const category = targetCategory?.trim();
  return {
    ok: true,
    allowedPlatforms: targetPlatform
      ? [targetPlatform]
      : manuallyAllowedPlatforms.length > 0
        ? Array.from(new Set(manuallyAllowedPlatforms))
        : null,
    requiredCategories: category ? [category] : null,
  };
}
