import type { ReactNode } from "react";

export function PageHeader({ eyebrow, title, description, action, className = "" }: { eyebrow?: string; title: ReactNode; description?: string; action?: ReactNode; className?: string }) {
  return (
    <header className={`welcome-row ${className}`}>
      <div>
        {eyebrow && <div className="eyebrow"><span className="eyebrow-line" />{eyebrow}</div>}
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {action && <div className="page-header-action">{action}</div>}
    </header>
  );
}
