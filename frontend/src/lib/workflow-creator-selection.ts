export interface CreatorBundleLike {
  creator: { id: string };
}

export function creatorIdsToLoad(
  defaultCreatorIds: readonly string[],
  requiredCreatorIds: readonly string[],
): string[] {
  return Array.from(new Set([...defaultCreatorIds, ...requiredCreatorIds].filter(Boolean)));
}

export function mergeCreatorBundles<T extends CreatorBundleLike>(
  existing: readonly T[],
  additions: readonly T[],
): T[] {
  const byId = new Map(existing.map((bundle) => [bundle.creator.id, bundle]));
  for (const bundle of additions) byId.set(bundle.creator.id, bundle);
  return Array.from(byId.values());
}

export function resolveWorkflowCreatorSelection<T extends CreatorBundleLike>(
  creatorBundles: readonly T[],
  selectedCreatorIds: readonly string[],
  fallbackLimit: number,
  isUsable: (bundle: T) => boolean = () => true,
): { bundles: T[]; missingIds: string[] } {
  const requestedIds = Array.from(new Set(selectedCreatorIds.filter(Boolean)));
  if (requestedIds.length === 0) {
    return {
      bundles: creatorBundles.filter(isUsable).slice(0, fallbackLimit),
      missingIds: [],
    };
  }

  const byId = new Map(creatorBundles.map((bundle) => [bundle.creator.id, bundle]));
  const usableBundles = requestedIds.flatMap((id) => {
    const bundle = byId.get(id);
    return bundle && isUsable(bundle) ? [bundle] : [];
  });
  return {
    bundles: usableBundles,
    missingIds: requestedIds.filter((id) => {
      const bundle = byId.get(id);
      return !bundle || !isUsable(bundle);
    }),
  };
}

export function hasPlatformProfile<T extends CreatorBundleLike & {
  creator: CreatorBundleLike["creator"] & {
    profiles: readonly { is_active: boolean }[];
  };
}>(bundle: T): boolean {
  return bundle.creator.profiles.some((profile) => profile.is_active === true);
}

export function selectCampaignCategoryBundles<T extends CreatorBundleLike & {
  creator: CreatorBundleLike["creator"] & { primary_category: string };
}>(
  creatorBundles: readonly T[],
  targetCategory: string | null | undefined,
  fallbackLimit: number,
): T[] {
  const category = targetCategory?.trim().toLocaleLowerCase();
  if (!category) return creatorBundles.slice(0, fallbackLimit);

  return creatorBundles.filter(
    (bundle) => bundle.creator.primary_category.toLocaleLowerCase() === category,
  );
}
