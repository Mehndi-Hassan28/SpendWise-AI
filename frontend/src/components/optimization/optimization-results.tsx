import { AlertTriangle, CircleHelp } from "lucide-react";
import type { AllocationCombination, OptimizationConstraint } from "@/components/optimization/types";
import { BudgetAllocationSummary } from "@/components/optimization/budget-allocation-summary";
import { BudgetUtilization } from "@/components/optimization/budget-utilization";
import { ConstraintWarnings } from "@/components/optimization/constraint-warnings";
import { CreatorComparison } from "@/components/optimization/creator-comparison";
import { CreatorSpendingBreakdown } from "@/components/optimization/creator-spending-breakdown";

type OptimizationResultsProps = {
  state: "results" | "no-feasible-allocation";
  budget: number;
  combinations: AllocationCombination[];
  selectedId?: string;
  noFeasibleConstraints?: OptimizationConstraint[];
};

export function OptimizationResults({ state, budget, combinations, selectedId, noFeasibleConstraints = [] }: OptimizationResultsProps) {
  if (state === "no-feasible-allocation") {
    return <section className="no-feasible-card" role="status"><div className="no-feasible-icon"><AlertTriangle size={20} /></div><div className="no-feasible-copy"><span className="mock-overline">MOCK RESULT STATE</span><h3>No feasible budget allocation found</h3><p>The supplied example constraints cannot all be satisfied. No recommended creator combination or spend plan is available.</p></div><ConstraintWarnings constraints={noFeasibleConstraints} title="Why this example is infeasible" /></section>;
  }

  const selected = combinations.find((combination) => combination.id === selectedId && combination.status === "feasible");
  if (!selected) return <section className="no-feasible-card" role="status"><div className="no-feasible-icon"><CircleHelp size={20} /></div><div className="no-feasible-copy"><span className="mock-overline">MOCK RESULT STATE</span><h3>No feasible budget allocation found</h3><p>No feasible combination was supplied for display. Review constraints and creator inputs before requesting a new run.</p></div></section>;

  return <div className="optimization-results"><CreatorComparison combinations={combinations} selectedId={selected.id} /><BudgetAllocationSummary combination={selected} budget={budget} /><BudgetUtilization budget={budget} allocated={selected.totalCost} remaining={selected.budgetRemaining} percent={selected.utilizationPercent} /><CreatorSpendingBreakdown allocations={selected.allocations} budget={budget} /><ConstraintWarnings constraints={selected.constraintChecks} title="Selected combination constraints" /></div>;
}
