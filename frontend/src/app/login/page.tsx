"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LogIn } from "lucide-react";
import { getErrorMessage } from "@/lib/api";
import { useAuth } from "@/components/auth/auth-context";
import { ErrorState } from "@/components/ui/error-state";
import { PageHeader } from "@/components/ui/page-header";

export default function LoginPage() {
  const router = useRouter();
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError("Enter both your email address and password.");
      return;
    }
    setSubmitting(true);
    try {
      await login({ email: email.trim(), password });
      router.push("/dashboard");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="dashboard-content" style={{ maxWidth: 480, margin: "48px auto" }}>
      <PageHeader
        eyebrow="SPENDWISE-AI AUTHENTICATION"
        title="Sign in"
        description="Authenticate with your brand or administrator account to access protected workspace APIs."
      />
      <form className="panel section-stack" onSubmit={(e) => void handleSubmit(e)}>
        {error && <ErrorState title="Sign in failed" message={error} />}
        <label className="form-field">
          Email address
          <input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@brand.com"
            required
          />
        </label>
        <label className="form-field">
          Password
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        <div className="form-actions">
          <Link className="text-link" href="/register">
            Create an account
          </Link>
          <button type="submit" className="primary-button" disabled={submitting}>
            <LogIn size={15} /> {submitting ? "Signing in…" : "Sign in"}
          </button>
        </div>
      </form>
      <p className="table-muted" style={{ marginTop: 14, textAlign: "center" }}>
        <Link className="text-link" href="/dashboard">
          Return to workspace
        </Link>
      </p>
    </main>
  );
}
