"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { ArrowRight, Building2, CheckCircle2, Plus } from "lucide-react";
import {
  createBrand,
  createCampaign,
  getErrorMessage,
  listBrands,
  type Brand,
  type BrandSafetyTier,
  type Campaign,
  type CampaignObjective,
  type CampaignStatus,
  type Platform,
} from "@/lib/api";
import { formatUsd, slugify } from "@/lib/workbench-utils";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";

const OBJECTIVES: CampaignObjective[] = ["awareness", "traffic", "conversions", "launch"];
const STATUSES: CampaignStatus[] = ["draft", "planned", "active"];
const PLATFORMS: Platform[] = ["instagram", "youtube", "tiktok", "x", "twitch"];
const SAFETY_TIERS: BrandSafetyTier[] = ["standard", "strict", "flexible"];

function todayIso(offsetDays = 0): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

export function CampaignCreation() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [totalBrands, setTotalBrands] = useState(0);
  const [loadingBrands, setLoadingBrands] = useState(true);
  const [brandLoadError, setBrandLoadError] = useState<string | null>(null);

  const [showBrandForm, setShowBrandForm] = useState(false);
  const [brandName, setBrandName] = useState("");
  const [brandSlug, setBrandSlug] = useState("");
  const [brandIndustry, setBrandIndustry] = useState("beauty");
  const [brandRegion, setBrandRegion] = useState("US");
  const [brandSafety, setBrandSafety] = useState<BrandSafetyTier>("standard");
  const [brandBudget, setBrandBudget] = useState("25000.00");
  const [creatingBrand, setCreatingBrand] = useState(false);
  const [brandFormError, setBrandFormError] = useState<string | null>(null);

  const [brandId, setBrandId] = useState("");
  const [externalKey, setExternalKey] = useState(() => `cmp-${Date.now().toString(36)}`);
  const [name, setName] = useState("");
  const [objective, setObjective] = useState<CampaignObjective>("conversions");
  const [status, setStatus] = useState<CampaignStatus>("planned");
  const [targetCategory, setTargetCategory] = useState("beauty");
  const [targetRegion, setTargetRegion] = useState("US");
  const [targetPlatform, setTargetPlatform] = useState<Platform | "">("instagram");
  const [budgetUsd, setBudgetUsd] = useState("15000.00");
  const [riskCeiling, setRiskCeiling] = useState("0.35");
  const [startDate, setStartDate] = useState(() => todayIso(1));
  const [endDate, setEndDate] = useState(() => todayIso(30));
  const [notes, setNotes] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [createdCampaign, setCreatedCampaign] = useState<Campaign | null>(null);

  const loadBrands = useCallback(async () => {
    setLoadingBrands(true);
    setBrandLoadError(null);
    try {
      const page = await listBrands({ limit: 100, sort_by: "name", sort_order: "asc" });
      setBrands(page.items);
      setTotalBrands(page.total);
      if (page.items.length > 0) {
        setBrandId((prev) => prev || page.items[0].id);
      } else {
        setShowBrandForm(true);
      }
    } catch (err) {
      setBrandLoadError(getErrorMessage(err));
    } finally {
      setLoadingBrands(false);
    }
  }, []);

  useEffect(() => {
    void loadBrands();
  }, [loadBrands]);

  async function handleCreateBrand(e: FormEvent) {
    e.preventDefault();
    setBrandFormError(null);
    if (!brandName.trim()) {
      setBrandFormError("Brand name is required.");
      return;
    }
    const slug = slugify(brandSlug || brandName);
    if (!slug) {
      setBrandFormError("Provide a valid lowercase slug.");
      return;
    }
    let parsedBrandBudget: string | null = null;
    if (brandBudget.trim()) {
      const num = Number.parseFloat(brandBudget.trim());
      if (!Number.isFinite(num) || num <= 0) {
        setBrandFormError("Typical monthly budget must be a positive USD amount.");
        return;
      }
      parsedBrandBudget = num.toFixed(2);
    }
    setCreatingBrand(true);
    try {
      const created = await createBrand({
        name: brandName.trim(),
        slug,
        industry: brandIndustry.trim(),
        primary_region: brandRegion.trim(),
        brand_safety_tier: brandSafety,
        typical_monthly_budget_usd: parsedBrandBudget,
      });
      setBrands((prev) => [...prev, created].sort((a, b) => a.name.localeCompare(b.name)));
      setTotalBrands((prev) => prev + 1);
      setBrandId(created.id);
      setBrandName("");
      setBrandSlug("");
      setShowBrandForm(false);
    } catch (err) {
      setBrandFormError(getErrorMessage(err));
    } finally {
      setCreatingBrand(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    setCreatedCampaign(null);

    if (!brandId) {
      setFormError("Select or create a brand first.");
      return;
    }
    if (!name.trim() || !externalKey.trim()) {
      setFormError("Campaign name and external key are required.");
      return;
    }
    const budgetNum = Number.parseFloat(budgetUsd);
    if (!Number.isFinite(budgetNum) || budgetNum <= 0) {
      setFormError("Budget must be a positive USD amount.");
      return;
    }
    const riskNum = Number.parseFloat(riskCeiling);
    if (!Number.isFinite(riskNum) || riskNum < 0 || riskNum > 1) {
      setFormError("Risk ceiling must be between 0 and 1.");
      return;
    }
    if (endDate < startDate) {
      setFormError("End date cannot be earlier than start date.");
      return;
    }

    setSubmitting(true);
    try {
      const created = await createCampaign({
        brand_id: brandId,
        external_key: externalKey.trim(),
        name: name.trim(),
        objective,
        status,
        target_category: targetCategory.trim(),
        target_region: targetRegion.trim(),
        target_platform: targetPlatform || null,
        budget_usd: budgetNum.toFixed(2),
        risk_ceiling: riskNum.toFixed(4),
        currency: "USD",
        start_date: startDate,
        end_date: endDate,
        notes: notes.trim() || null,
      });
      setCreatedCampaign(created);
      setName("");
      setExternalKey(`cmp-${Date.now().toString(36)}`);
      setNotes("");
    } catch (err) {
      setFormError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="dashboard-content">
      <PageHeader
        eyebrow="POST /API/V1/CAMPAIGNS"
        title="Create Campaign"
        description="Persist a new campaign directly into PostgreSQL. Create a brand inline if none exists yet."
        action={
          <Link className="secondary-button" href="/campaigns/performance">
            View Campaigns
          </Link>
        }
      />

      {createdCampaign && (
        <div className="banner-success" role="status">
          <CheckCircle2 size={18} />
          <div style={{ flex: 1 }}>
            <strong>Campaign &ldquo;{createdCampaign.name}&rdquo; created ({formatUsd(createdCampaign.budget_usd)}).</strong>
            <div style={{ display: "flex", gap: 14, marginTop: 6, flexWrap: "wrap" }}>
              <Link className="text-link" href={`/campaigns/performance?campaign_id=${createdCampaign.id}`}>
                Manage &amp; assign creators <ArrowRight size={13} />
              </Link>
              <Link className="text-link" href={`/budget-optimization?campaign_id=${createdCampaign.id}`}>
                Optimize budget <ArrowRight size={13} />
              </Link>
              <Link className="text-link" href={`/risk-analysis?campaign_id=${createdCampaign.id}`}>
                Predict &amp; assess risk <ArrowRight size={13} />
              </Link>
            </div>
          </div>
        </div>
      )}

      {brandLoadError && (
        <div style={{ marginBottom: 14 }}>
          <ErrorState title="Could not load brands" message={brandLoadError} onRetry={() => void loadBrands()} />
        </div>
      )}

      <div className="section-stack">
        {showBrandForm && (
          <form className="panel" onSubmit={(e) => void handleCreateBrand(e)}>
            <div className="card-heading">
              <div>
                <h2>
                  <Building2 size={15} style={{ display: "inline", marginRight: 6 }} />
                  Quick Create Brand
                </h2>
                <p>POST /api/v1/brands (manual record, USD currency)</p>
              </div>
              {brands.length > 0 && (
                <button type="button" className="ghost-button" onClick={() => setShowBrandForm(false)}>
                  Cancel
                </button>
              )}
            </div>
            {brandFormError && (
              <div style={{ marginTop: 12 }}>
                <ErrorState title="Brand creation failed" message={brandFormError} />
              </div>
            )}
            <div className="form-grid-3" style={{ marginTop: 14 }}>
              <label className="form-field">
                Brand Name
                <input
                  value={brandName}
                  onChange={(e) => {
                    setBrandName(e.target.value);
                    if (!brandSlug) setBrandSlug(slugify(e.target.value));
                  }}
                  placeholder="Solstice Skincare"
                  required
                />
              </label>
              <label className="form-field">
                Slug
                <input
                  value={brandSlug}
                  onChange={(e) => setBrandSlug(e.target.value)}
                  placeholder="solstice-skincare"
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
                Primary Region
                <input
                  value={brandRegion}
                  onChange={(e) => setBrandRegion(e.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                Brand Safety Tier
                <select
                  value={brandSafety}
                  onChange={(e) => setBrandSafety(e.target.value as BrandSafetyTier)}
                >
                  {SAFETY_TIERS.map((tier) => (
                    <option key={tier} value={tier}>
                      {tier}
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Typical Monthly Budget (USD)
                <input
                  type="number"
                  step="0.01"
                  min="1"
                  value={brandBudget}
                  onChange={(e) => setBrandBudget(e.target.value)}
                />
              </label>
            </div>
            <div className="form-actions">
              <span className="table-muted">Stored with is_synthetic=false, data_source=manual.</span>
              <button type="submit" className="primary-button" disabled={creatingBrand}>
                <Plus size={14} /> {creatingBrand ? "Saving…" : "Save Brand"}
              </button>
            </div>
          </form>
        )}

        {loadingBrands ? (
          <LoadingState label="Loading brands" rows={3} />
        ) : (
          <form className="panel" onSubmit={(e) => void handleSubmit(e)}>
            <div className="card-heading">
              <div>
                <h2>Campaign Details</h2>
                <p>Server assigns UUID, audit timestamps, and manual provenance.</p>
              </div>
              {!showBrandForm && (
                <button
                  type="button"
                  className="secondary-button btn-sm"
                  onClick={() => setShowBrandForm(true)}
                >
                  <Plus size={13} /> New Brand
                </button>
              )}
            </div>

            {formError && (
              <div style={{ marginTop: 12 }}>
                <ErrorState title="Could not create campaign" message={formError} />
              </div>
            )}

            {totalBrands > brands.length && (
              <div className="banner-info" style={{ marginTop: 12, marginBottom: 0 }}>
                <span>
                  Showing the first {brands.length} of {totalBrands} brands in the dropdown.
                </span>
              </div>
            )}

            <div className="form-grid" style={{ marginTop: 14 }}>
              <label className="form-field">
                Brand
                <select value={brandId} onChange={(e) => setBrandId(e.target.value)} required>
                  <option value="">Select a brand…</option>
                  {brands.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.industry}) {b.is_synthetic ? "· synthetic" : ""}
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                External Key (unique)
                <input
                  value={externalKey}
                  onChange={(e) => setExternalKey(e.target.value)}
                  placeholder="cmp-summer-2026"
                  required
                />
              </label>
              <label className="form-field form-wide">
                Campaign Name
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Q1 Creator Product Launch"
                  required
                />
              </label>
              <label className="form-field">
                Objective
                <select
                  value={objective}
                  onChange={(e) => setObjective(e.target.value as CampaignObjective)}
                >
                  {OBJECTIVES.map((obj) => (
                    <option key={obj} value={obj}>
                      {obj}
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Initial Status
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value as CampaignStatus)}
                >
                  {STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Target Category
                <input
                  value={targetCategory}
                  onChange={(e) => setTargetCategory(e.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                Target Region
                <input
                  value={targetRegion}
                  onChange={(e) => setTargetRegion(e.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                Preferred Platform (optional)
                <select
                  value={targetPlatform}
                  onChange={(e) => setTargetPlatform(e.target.value as Platform | "")}
                >
                  <option value="">Any platform</option>
                  {PLATFORMS.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Total Budget (USD)
                <input
                  type="number"
                  step="0.01"
                  min="1"
                  value={budgetUsd}
                  onChange={(e) => setBudgetUsd(e.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                Risk Ceiling (0 – 1)
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max="1"
                  value={riskCeiling}
                  onChange={(e) => setRiskCeiling(e.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                Start Date
                <input
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                End Date
                <input
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  required
                />
              </label>
              <label className="form-field form-wide">
                Notes (optional)
                <textarea
                  rows={3}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Campaign brief, deliverables, or target audience notes…"
                />
              </label>
            </div>

            <div className="form-actions">
              <span className="table-muted">All budgets are stored in USD (MVP constraint).</span>
              <button type="submit" className="primary-button" disabled={submitting || !brandId}>
                <Plus size={14} /> {submitting ? "Creating…" : "Create Campaign"}
              </button>
            </div>
          </form>
        )}
      </div>
    </main>
  );
}
