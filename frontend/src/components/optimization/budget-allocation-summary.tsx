import { UsersRound, Wallet } from "lucide-react";
import type { AllocationCombination } from "@/components/optimization/types";
import { formatInr } from "@/lib/format";

export function BudgetAllocationSummary({ combination, budget }: { combination: AllocationCombination; budget: number }) {
  return <section className="allocation-summary"><div className="allocation-summary-heading"><div><span className="mock-overline">MOCK ALLOCATION SUMMARY</span><h3>{combination.name}</h3></div><span className="allocation-status status-feasible">Illustrative</span></div><div className="allocation-summary-grid"><div><span><Wallet size={14} /> Allocated</span><strong>{formatInr(combination.totalCost)}</strong><small>of {formatInr(budget)}</small></div><div><span><Wallet size={14} /> Remaining</span><strong>{formatInr(combination.budgetRemaining)}</strong><small>{combination.utilizationPercent}% utilized</small></div><div><span><UsersRound size={14} /> Creator mix</span><strong>{combination.creatorCount} creators</strong><small>{combination.megaCreatorCount} mega creators</small></div></div><p className="mock-disclaimer">Sample figures only. This combination has not been produced or validated by an optimization model.</p></section>;
}
