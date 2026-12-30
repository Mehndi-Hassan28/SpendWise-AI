import { ArrowDownRight, ArrowUpRight } from "lucide-react";

export type CreatorCardData = {
  name: string;
  handle: string;
  category: string;
  initials: string;
  engagement: string;
  trend: "up" | "down";
  avatarTone: "one" | "two" | "three";
};

export function CreatorCard({ creator }: { creator: CreatorCardData }) {
  const TrendIcon = creator.trend === "up" ? ArrowUpRight : ArrowDownRight;
  return (
    <article className="creator-row">
      <div className={`creator-photo creator-${creator.avatarTone}`} aria-hidden="true">{creator.initials}</div>
      <div className="creator-info"><strong>{creator.name}</strong><span>{creator.handle} · {creator.category}</span></div>
      <div className="creator-metric"><strong>{creator.engagement}</strong><small>engagement</small></div>
      <span className={creator.trend === "up" ? "trend-up" : "trend-down"} aria-label={`Engagement trend ${creator.trend}`}><TrendIcon size={15} /></span>
    </article>
  );
}
