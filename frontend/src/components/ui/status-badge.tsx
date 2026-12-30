export type StatusTone = "active" | "paused" | "completed" | "draft" | "at-risk";

const statusLabels: Record<StatusTone, string> = {
  active: "Active",
  paused: "Paused",
  completed: "Completed",
  draft: "Draft",
  "at-risk": "At risk",
};

export function StatusBadge({ status, label }: { status: StatusTone; label?: string }) {
  return <span className={`status-badge status-${status}`}><i aria-hidden="true" />{label ?? statusLabels[status]}</span>;
}
