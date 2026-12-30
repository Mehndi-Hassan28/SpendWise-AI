import { CircleHelp } from "lucide-react";
import { formatInr } from "@/lib/format";

export function BudgetUtilization({ budget, allocated, remaining, percent }: { budget: number; allocated: number; remaining: number; percent: number }) {
  return <section className="budget-utilization"><div className="budget-utilization-top"><div><h3>Budget utilization</h3><p>Mock planned spend against campaign budget</p></div><span className="utilization-help"><CircleHelp size={15} /> Mock</span></div><div className="utilization-values"><strong>{formatInr(allocated)}</strong><span>{percent}%</span></div><div className="utilization-track" role="progressbar" aria-label="Mock budget utilization" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}><i style={{ width: `${Math.max(0, Math.min(percent, 100))}%` }} /></div><div className="utilization-legend"><span><i />Allocated</span><span>Remaining <strong>{formatInr(remaining)}</strong></span><span>Total <strong>{formatInr(budget)}</strong></span></div></section>;
}
