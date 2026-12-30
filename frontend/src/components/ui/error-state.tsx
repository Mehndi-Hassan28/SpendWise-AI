import { CircleAlert, RotateCcw } from "lucide-react";

export function ErrorState({ title = "Something went wrong", message = "We couldn’t load this content. Please try again.", onRetry }: { title?: string; message?: string; onRetry?: () => void }) {
  return (
    <div className="error-state" role="alert">
      <div className="error-state-icon"><CircleAlert size={19} aria-hidden="true" /></div>
      <div><h3>{title}</h3><p>{message}</p>{onRetry && <button type="button" className="error-retry" onClick={onRetry}><RotateCcw size={13} aria-hidden="true" />Try again</button>}</div>
    </div>
  );
}
