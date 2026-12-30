import type { LucideIcon } from "lucide-react";
import { ArrowUpRight } from "lucide-react";

export type StatCardProps = {
  title: string;
  value: string;
  change: string;
  note: string;
  icon: LucideIcon;
  tone?: "indigo" | "blue" | "purple" | "mint";
};

export function StatCard({ title, value, change, note, icon: Icon, tone = "indigo" }: StatCardProps) {
  return (
    <article className="stat-card">
      <div className="stat-top">
        <span>{title}</span>
        <span className={`stat-icon ${tone}`}><Icon size={17} aria-hidden="true" /></span>
      </div>
      <div className="stat-value">{value}</div>
      <div className="stat-foot">
        <span className="change-pill"><ArrowUpRight size={13} aria-hidden="true" />{change}</span>
        <span>{note}</span>
      </div>
    </article>
  );
}
