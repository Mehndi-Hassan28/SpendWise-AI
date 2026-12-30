import { AlertTriangle, CircleCheck } from "lucide-react";
import type { OptimizationConstraint } from "@/components/optimization/types";

export function ConstraintWarnings({ constraints, title = "Constraint check" }: { constraints: OptimizationConstraint[]; title?: string }) {
  const hasViolations = constraints.some((constraint) => constraint.status === "violated");
  if (constraints.length === 0) return <section className="constraint-panel constraint-panel-ok" aria-label={title}><div className="constraint-heading"><CircleCheck size={16} /><strong>{title}</strong></div><p className="constraint-empty">No constraint violations reported in this mock fixture.</p></section>;
  return (
    <section className={`constraint-panel ${hasViolations ? "constraint-panel-warning" : "constraint-panel-ok"}`} aria-label={title}>
      <div className="constraint-heading">{hasViolations ? <AlertTriangle size={16} /> : <CircleCheck size={16} />}<strong>{title}</strong></div>
      {constraints.length === 0 ? <p className="constraint-empty">No constraint details were provided.</p> : <ul>{constraints.map((constraint) => <li key={constraint.id} className={constraint.status === "violated" ? "constraint-violated" : "constraint-met"}><span className="constraint-dot" /> <span>{constraint.label}</span><strong>{constraint.actual}</strong><small>limit {constraint.limit}</small></li>)}</ul>}
    </section>
  );
}
