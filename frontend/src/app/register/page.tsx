"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { UserPlus } from "lucide-react";
import { getErrorMessage, type BrandSafetyTier } from "@/lib/api";
import { useAuth } from "@/components/auth/auth-context";
import { ErrorState } from "@/components/ui/error-state";
import { PageHeader } from "@/components/ui/page-header";

const SAFETY_TIERS: BrandSafetyTier[] = ["standard", "strict", "flexible"];

export default function RegisterPage() {
  const router = useRouter();
  const { register } = useAuth();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [brandName, setBrandName] = useState("");
  const [brandIndustry, setBrandIndustry] = useState("general");
  const [brandPrimaryRegion, setBrandPrimaryRegion] = useState("US");
  const [brandSafetyTier, setBrandSafetyTier] = useState<BrandSafetyTier>("standard");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!fullName.trim() || !email.trim() || !brandName.trim()) {
      setError("Full name, email, and brand name are required.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    setSubmitting(true);
    try {
      await register({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        brand_name: brandName.trim(),
        brand_industry: brandIndustry.trim() || "general",
        brand_primary_region: brandPrimaryRegion.trim() || "US",
        brand_safety_tier: brandSafetyTier,
      });
      router.push("/dashboard");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="dashboard-content" style={{ maxWidth: 560, margin: "40px auto" }}>
      <PageHeader
        eyebrow="SPENDWISE-AI ONBOARDING"
        title="Create brand account"
        description="Provision an isolated brand workspace with JWT session authentication."
      />
      <form className="panel section-stack" onSubmit={(e) => void handleSubmit(e)}>
        {error && <ErrorState title="Registration failed" message={error} />}
        <div className="form-grid">
          <label className="form-field">
            Full name
            <input
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Avery Chen"
              required
            />
          </label>
          <label className="form-field">
            Email address
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="avery@brand.com"
              required
            />
          </label>
          <label className="form-field form-wide">
            Password
            <input
              type="password"
              autoComplete="new-password"
              minLength={8}
              maxLength={128}
              aria-describedby="register-password-requirements"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="8–128 characters"
              required
            />
            <span id="register-password-requirements" className="table-muted">
              Use 8–128 characters with at least one uppercase letter, one lowercase letter, one digit, and one special character. Common passwords are rejected.
            </span>
          </label>
          <label className="form-field form-wide">
            Brand name
            <input
              value={brandName}
              onChange={(e) => setBrandName(e.target.value)}
              placeholder="Solstice Skincare"
              required
            />
          </label>
          <label className="form-field">
            Industry
            <input
              value={brandIndustry}
              onChange={(e) => setBrandIndustry(e.target.value)}
              required
            />
          </label>
          <label className="form-field">
            Primary region
            <input
              value={brandPrimaryRegion}
              onChange={(e) => setBrandPrimaryRegion(e.target.value)}
              required
            />
          </label>
          <label className="form-field">
            Brand safety tier
            <select
              value={brandSafetyTier}
              onChange={(e) => setBrandSafetyTier(e.target.value as BrandSafetyTier)}
            >
              {SAFETY_TIERS.map((tier) => (
                <option key={tier} value={tier}>
                  {tier}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="form-actions">
          <Link className="text-link" href="/login">
            Already have an account?
          </Link>
          <button type="submit" className="primary-button" disabled={submitting}>
            <UserPlus size={15} /> {submitting ? "Creating account…" : "Create account"}
          </button>
        </div>
      </form>
    </main>
  );
}
