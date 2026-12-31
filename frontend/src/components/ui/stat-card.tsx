import type { LucideIcon } from "lucide-react";
import { ArrowUpRight } from "lucide-react";
import { CountUp } from "@/components/ui/count-up";

export type StatCardProps = {
  title: string;
  value: string;
  change: string;
  note: string;
  icon: LucideIcon;
  tone?: "indigo" | "blue" | "purple" | "mint";
  countTo?: number;
  countPrefix?: string;
  countSuffix?: string;
  countDecimals?: number;
};

export function StatCard({ title, value, change, note, icon: Icon, tone = "indigo", countTo, countPrefix, countSuffix, countDecimals = 0 }: StatCardProps) {
  return (
    <article className="stat-card">
      <div className="stat-top">
        <span>{title}</span>
        <span className={`stat-icon ${tone}`}><Icon size={17} aria-hidden="true" /></span>
      </div>
      <div className="stat-value">{countTo === undefined ? value : <CountUp value={countTo} prefix={countPrefix} suffix={countSuffix} decimals={countDecimals} label={value} />}</div>
      <div className="stat-foot">
        <span className="change-pill"><ArrowUpRight size={13} aria-hidden="true" />{change}</span>
        <span>{note}</span>
      </div>
    </article>
  );
}
