import type {
  Campaign,
  CampaignCreatorInput,
  CampaignStatus,
  CandidateCreatorInput,
  CreatorDetail,
  CreatorPlatformProfile,
  MetricSnapshot,
} from "@/lib/api/types";
import type { StatusTone } from "@/components/ui/status-badge";

const usdWhole = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

const usdExact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const compactFmt = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

const countFmt = new Intl.NumberFormat("en-US");

export function toNumber(value: string | number | null | undefined): number {
  if (typeof value === "number") return Number.isFinite(value) ? value : 0;
  if (typeof value === "string") {
    const parsed = Number.parseFloat(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
}

export function formatUsd(value: string | number | null | undefined, exact = false): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = toNumber(value);
  return exact ? usdExact.format(num) : usdWhole.format(num);
}

export function formatCompact(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  return compactFmt.format(toNumber(value));
}

export function formatCount(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  return countFmt.format(toNumber(value));
}

export function formatPercent(value: number | string | null | undefined, digits = 2): string {
  if (value === null || value === undefined || value === "") return "—";
  return `${(toNumber(value) * 100).toFixed(digits)}%`;
}

export function formatDateShort(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value.length === 10 ? `${value}T00:00:00Z` : value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function campaignStatusTone(status: CampaignStatus): StatusTone {
  if (status === "active") return "active";
  if (status === "completed") return "completed";
  if (status === "planned") return "paused";
  if (status === "cancelled") return "at-risk";
  return "draft";
}

export function campaignDurationDays(campaign: Pick<Campaign, "start_date" | "end_date">): number {
  const start = Date.parse(`${campaign.start_date}T00:00:00Z`);
  const end = Date.parse(`${campaign.end_date}T00:00:00Z`);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return 1;
  return Math.floor((end - start) / 86_400_000) + 1;
}

export function slugify(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 100);
}

export function buildCreatorPredictionInput(
  creator: CreatorDetail,
  profile: CreatorPlatformProfile,
  snapshot: MetricSnapshot | null,
  campaign?: Campaign | null,
  deliverablesCount = 1,
  agreedFeeUsd?: number,
): CampaignCreatorInput {
  const fee = agreedFeeUsd ?? toNumber(profile.estimated_fee_usd);
  const authenticity =
    snapshot?.audience_authenticity_score != null
      ? toNumber(snapshot.audience_authenticity_score)
      : null;
  const safety = creator.brand_safety_score != null ? toNumber(creator.brand_safety_score) : null;
  const trustScore =
    authenticity !== null && safety !== null
      ? Number((0.5 * authenticity + 0.5 * safety).toFixed(4))
      : authenticity ?? safety;

  return {
    creator_id: creator.external_key || creator.id,
    campaign_id: campaign?.external_key ?? null,
    as_of_date: campaign?.start_date ?? null,
    snapshot_captured_at: snapshot?.captured_at ?? null,
    agreed_fee_usd: fee,
    estimated_fee_usd: toNumber(profile.estimated_fee_usd),
    deliverables_count: deliverablesCount,
    platform: profile.platform,
    tier: profile.tier,
    primary_category: creator.primary_category,
    niche: profile.niche,
    country_code: creator.country_code,
    primary_language: creator.primary_language,
    brand_safety_score: safety,
    trust_score: trustScore,
    followers: snapshot?.followers_count ?? null,
    follower_growth_rate_30d:
      snapshot?.follower_growth_rate_30d != null
        ? toNumber(snapshot.follower_growth_rate_30d)
        : null,
    avg_views: snapshot?.avg_views ?? null,
    avg_likes: snapshot?.avg_likes ?? null,
    avg_comments: snapshot?.avg_comments ?? null,
    avg_shares: snapshot?.avg_shares ?? null,
    engagement_rate: snapshot?.engagement_rate != null ? toNumber(snapshot.engagement_rate) : null,
    posts_last_30d: snapshot?.posts_last_30d ?? null,
    engagement_volatility:
      snapshot?.engagement_volatility != null ? toNumber(snapshot.engagement_volatility) : null,
    audience_authenticity_score: authenticity,
    campaign_objective: campaign?.objective ?? null,
    campaign_target_category: campaign?.target_category ?? null,
    campaign_target_region: campaign?.target_region ?? null,
  };
}

export function buildOptimizationCandidate(
  creator: CreatorDetail,
  profile: CreatorPlatformProfile,
  snapshot: MetricSnapshot | null,
  deliverablesCount = 1,
): CandidateCreatorInput {
  const authenticity =
    snapshot?.audience_authenticity_score != null
      ? toNumber(snapshot.audience_authenticity_score)
      : null;
  const safety = creator.brand_safety_score != null ? toNumber(creator.brand_safety_score) : null;
  const trustScore =
    authenticity !== null && safety !== null
      ? Number((0.5 * authenticity + 0.5 * safety).toFixed(4))
      : authenticity ?? safety;

  return {
    creator_id: creator.external_key || creator.id,
    snapshot_captured_at: snapshot?.captured_at ?? null,
    platform: profile.platform,
    primary_category: creator.primary_category,
    niche: profile.niche,
    tier: profile.tier,
    country_code: creator.country_code,
    primary_language: creator.primary_language,
    is_active: creator.is_active && profile.is_active,
    suspicious_spike_flag: snapshot?.suspicious_spike_flag ?? null,
    estimated_fee_usd: toNumber(profile.estimated_fee_usd),
    min_fee_usd: profile.min_fee_usd != null ? toNumber(profile.min_fee_usd) : null,
    max_fee_usd: profile.max_fee_usd != null ? toNumber(profile.max_fee_usd) : null,
    deliverables_count: deliverablesCount,
    followers: snapshot?.followers_count ?? null,
    follower_growth_rate_30d:
      snapshot?.follower_growth_rate_30d != null
        ? toNumber(snapshot.follower_growth_rate_30d)
        : null,
    avg_views: snapshot?.avg_views ?? null,
    avg_likes: snapshot?.avg_likes ?? null,
    avg_comments: snapshot?.avg_comments ?? null,
    avg_shares: snapshot?.avg_shares ?? null,
    engagement_rate: snapshot?.engagement_rate != null ? toNumber(snapshot.engagement_rate) : null,
    posts_last_30d: snapshot?.posts_last_30d ?? null,
    engagement_volatility:
      snapshot?.engagement_volatility != null ? toNumber(snapshot.engagement_volatility) : null,
    audience_authenticity_score: authenticity,
    brand_safety_score: safety,
    trust_score: trustScore,
    is_synthetic: creator.is_synthetic || profile.is_synthetic || (snapshot?.is_synthetic ?? false),
  };
}

export function provenanceTone(isSynthetic: boolean): "synthetic" | "manual" {
  return isSynthetic ? "synthetic" : "manual";
}
