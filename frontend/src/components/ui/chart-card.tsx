import type { ReactNode } from "react";

export function ChartCard({ title, description, action, children, className = "" }: { title: string; description: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`chart-card ${className}`}>
      <div className="card-heading">
        <div><h2>{title}</h2><p>{description}</p></div>
        {action}
      </div>
      {children}
    </section>
  );
}
