"use client";

import { useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { OptimizationResults } from "@/components/optimization/optimization-results";
import { mockBudget, mockFeasibleCombination, mockInfeasibleCombination, mockNoFeasibleConstraints } from "@/data/mock/optimization-data";

export function OptimizationPreview() {
  const [showNoFeasible, setShowNoFeasible] = useState(false);
  const reduceMotion = useReducedMotion();
  return <section className="optimization-preview"><div className="optimization-preview-header"><div><span className="mock-overline">SPENDING PLAN · MOCK DATA</span><h2>Budget allocation preview</h2><p>Compare sample creator mixes against the campaign constraints.</p></div><div className="optimization-view-switch" role="group" aria-label="Choose mock optimization result state"><button aria-pressed={!showNoFeasible} className={!showNoFeasible ? "selected" : ""} onClick={() => setShowNoFeasible(false)} type="button">Sample options</button><button aria-pressed={showNoFeasible} className={showNoFeasible ? "selected" : ""} onClick={() => setShowNoFeasible(true)} type="button">No feasible result</button></div></div><AnimatePresence mode="wait" initial={false}><motion.div className="optimization-state-transition" key={showNoFeasible ? "no-feasible" : "sample-options"} initial={reduceMotion ? false : { opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={reduceMotion ? undefined : { opacity: 0, y: -4 }} transition={{ duration: reduceMotion ? 0 : 0.22 }}>{showNoFeasible ? <OptimizationResults state="no-feasible-allocation" budget={mockBudget} combinations={[]} noFeasibleConstraints={mockNoFeasibleConstraints} /> : <OptimizationResults state="results" budget={mockBudget} combinations={[mockFeasibleCombination, mockInfeasibleCombination]} selectedId={mockFeasibleCombination.id} />}</motion.div></AnimatePresence></section>;
}
