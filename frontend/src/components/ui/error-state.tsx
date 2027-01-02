import Link from "next/link";
import { CircleAlert, LogIn, RotateCcw, ShieldX } from "lucide-react";

export function ErrorState({
  title = "Something went wrong",
  message = "We couldn’t load this content. Please try again.",
  onRetry,
}: {
  title?: string;
  message?: string;
  onRetry?: () => void;
}) {
  const isSignInRequired = /sign in|session expired|authentication required/i.test(message);
  const isForbidden = /do not have permission|access denied|forbidden/i.test(message);
  return (
    <div className="error-state" role="alert">
      <div className="error-state-icon">
        {isForbidden ? <ShieldX size={19} aria-hidden="true" /> : <CircleAlert size={19} aria-hidden="true" />}
      </div>
      <div>
        <h3>{isForbidden ? "Access denied" : isSignInRequired ? "Sign in required" : title}</h3>
        <p>{message}</p>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
          {isSignInRequired && (
            <Link className="primary-button btn-sm" href="/login">
              <LogIn size={13} aria-hidden="true" /> Sign in
            </Link>
          )}
          {onRetry && (
            <button type="button" className="error-retry" onClick={onRetry}>
              <RotateCcw size={13} aria-hidden="true" /> Try again
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
