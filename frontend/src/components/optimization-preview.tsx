"use client";

import { useState } from "react";
import { OptimizationResults } from "@/components/optimization/optimization-results";
import { mockBudget, mockFeasibleCombination, mockInfeasibleCombination, mockNoFeasibleConstraints } from "@/data/mock/optimization-data";

export function OptimizationPreview() {
  const [showNoFeasible, setShowNoFeasible] = useState(false);
  return <section className="optimization-preview"><div className="optimization-preview-header"><div><span className="mock-overline">SPENDING PLAN · MOCK DATA</span><h2>Budget allocation preview</h2><p>Compare sample creator mixes against the campaign constraints.</p></div><div className="optimization-view-switch" role="group" aria-label="Choose mock optimization result state"><button aria-pressed={!showNoFeasible} className={!showNoFeasible ? "selected" : ""} onClick={() => setShowNoFeasible(false)} type="button">Sample options</button><button aria-pressed={showNoFeasible} className={showNoFeasible ? "selected" : ""} onClick={() => setShowNoFeasible(true)} type="button">No feasible result</button></div></div>{showNoFeasible ? <OptimizationResults state="no-feasible-allocation" budget={mockBudget} combinations={[]} noFeasibleConstraints={mockNoFeasibleConstraints} /> : <OptimizationResults state="results" budget={mockBudget} combinations={[mockFeasibleCombination, mockInfeasibleCombination]} selectedId={mockFeasibleCombination.id} />}</section>;
}
