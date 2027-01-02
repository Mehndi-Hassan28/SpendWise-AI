"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowRight, Building2, CheckCircle2, ChevronDown, Plus } from "lucide-react";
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
import { useWorkflow } from "@/components/workflow/workflow-context";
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

function makeUniqueSlug(base: string, existingSlugs: Set<string>): string {
  const cleaned = slugify(base);
  if (!cleaned) return "";
  if (!existingSlugs.has(cleaned)) return cleaned;
  let suffix = 2;
  while (existingSlugs.has(`${cleaned}-${suffix}`)) {
    suffix += 1;
  }
  return `${cleaned}-${suffix}`;
}

export function CampaignCreation() {
  const { setActiveCampaignId, refreshSharedData } = useWorkflow();
  const [brands, setBrands] = useState<Brand[]>([]);
  const [loadingBrands, setLoadingBrands] = useState(true);
  const [brandLoadError, setBrandLoadError] = useState<string | null>(null);

  const [showBrandForm, setShowBrandForm] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [brandName, setBrandName] = useState("");
  const [brandSlug, setBrandSlug] = useState("");
  const [slugManuallyEdited, setSlugManuallyEdited] = useState(false);
  const [brandIndustry, setBrandIndustry] = useState("beauty");
  const [brandRegion, setBrandRegion] = useState("US");
  const [brandSafety, setBrandSafety] = useState<BrandSafetyTier>("standard");
  const [brandBudget, setBrandBudget] = useState("25000.00");
  const [creatingBrand, setCreatingBrand] = useState(false);
  const [brandFormError, setBrandFormError] = useState<string | null>(null);
  const [suggestedSlug, setSuggestedSlug] = useState<string | null>(null);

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
  const [successSeq, setSuccessSeq] = useState(0);
  const successRef = useRef<HTMLDivElement | null>(null);

  const existingSlugs = useMemo(
    () => new Set(brands.map((b) => b.slug.toLowerCase())),
    [brands],
  );

  const normalizedSlug = useMemo(() => slugify(brandSlug), [brandSlug]);
  const isSlugDuplicate = Boolean(normalizedSlug) && existingSlugs.has(normalizedSlug);
  const autoUniqueSlug = useMemo(
    () => (normalizedSlug && isSlugDuplicate ? makeUniqueSlug(normalizedSlug, existingSlugs) : null),
    [normalizedSlug, isSlugDuplicate, existingSlugs],
  );

  useEffect(() => {
    if (successSeq === 0 || !successRef.current) return;
    successRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [successSeq]);

  const loadBrands = useCallback(async () => {
    setLoadingBrands(true);
    setBrandLoadError(null);
    try {
      const page = await listBrands({ limit: 100, sort_by: "name", sort_order: "asc" });
      setBrands(page.items);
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
    setSuggestedSlug(null);
    if (!brandName.trim()) {
      setBrandFormError("Brand name is required.");
      return;
    }
    const baseSlug = slugify(brandSlug || brandName);
    if (!baseSlug) {
      setBrandFormError("Provide a valid lowercase slug using letters, numbers, and hyphens.");
      return;
    }
    if (existingSlugs.has(baseSlug)) {
      const nextUnique = makeUniqueSlug(baseSlug, existingSlugs);
      setSuggestedSlug(nextUnique);
      setBrandFormError(
        `The slug "${baseSlug}" is already in use by another brand. Choose a different slug (for example "${nextUnique}").`,
      );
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
        slug: baseSlug,
        industry: brandIndustry.trim(),
        primary_region: brandRegion.trim(),
        brand_safety_tier: brandSafety,
        typical_monthly_budget_usd: parsedBrandBudget,
      });
      setBrands((prev) => [...prev, created].sort((a, b) => a.name.localeCompare(b.name)));
      setBrandId(created.id);
      setBrandName("");
      setBrandSlug("");
      setSlugManuallyEdited(false);
      setSuggestedSlug(null);
      setShowBrandForm(false);
    } catch (err) {
      const message = getErrorMessage(err);
      if (message.toLowerCase().includes("slug")) {
        const nextUnique = makeUniqueSlug(baseSlug, new Set([...existingSlugs, baseSlug]));
        setSuggestedSlug(nextUnique);
        setBrandFormError(
          `The slug "${baseSlug}" is already in use. Your entered details are preserved — try "${nextUnique}" or edit the slug below.`,
        );
      } else {
        setBrandFormError(message);
      }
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
      setFormError("Campaign name and key are required.");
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
      setActiveCampaignId(created.id);
      await refreshSharedData();
      setName("");
      setExternalKey(`cmp-${Date.now().toString(36)}`);
      setNotes("");
      setSuccessSeq((seq) => seq + 1);
    } catch (err) {
      setFormError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="dashboard-content">
      <div className="sw-page-centered">
        <div className="sw-back-row">
          <Link className="text-link campaign-action-link" href="/campaigns/performance">
            <ArrowLeft size={14} /> Back to campaigns
          </Link>
        </div>

        <PageHeader
          eyebrow="CAMPAIGNS"
          title="New campaign"
          description="Set the essentials now. You can assign creators and record results after creating."
        />

        <div ref={successRef} className="notification-anchor">
          {createdCampaign && (
            <div className="banner-success" role="status">
              <CheckCircle2 size={18} />
              <div style={{ flex: 1 }}>
                <strong>&ldquo;{createdCampaign.name}&rdquo; created ({formatUsd(createdCampaign.budget_usd)}).</strong>
                <div className="sw-inline-links">
                  <Link className="text-link" href={`/campaigns/performance?campaign_id=${createdCampaign.id}`}>
                    Open campaign <ArrowRight size={13} />
                  </Link>
                  <Link className="text-link" href={`/ai-studio/budget-optimization?campaign_id=${createdCampaign.id}`}>
                    Optimize budget <ArrowRight size={13} />
                  </Link>
                </div>
              </div>
            </div>
          )}
        </div>

        {brandLoadError && (
          <div className="sw-mb-4">
            <ErrorState title="Could not load brands" message={brandLoadError} onRetry={() => void loadBrands()} />
          </div>
        )}

        <div className="section-stack">
        {showBrandForm && (
          <form className="panel" onSubmit={(e) => void handleCreateBrand(e)}>
            <div className="card-heading">
              <div>
                <h2><Building2 size={15} className="sw-inline-icon" /> Create brand</h2>
                <p>Add a brand to link this campaign to.</p>
              </div>
              {brands.length > 0 && (
                <button type="button" className="ghost-button btn-sm" onClick={() => setShowBrandForm(false)}>
                  Cancel
                </button>
              )}
            </div>
            {brandFormError && (
              <div className="sw-mt-3">
                <ErrorState title="Brand creation failed" message={brandFormError} />
              </div>
            )}
            <div className="form-grid-3 sw-mt-4">
              <label className="form-field">
                Brand name
                <input
                  value={brandName}
                  onChange={(e) => {
                    const nextName = e.target.value;
                    setBrandName(nextName);
                    setBrandFormError(null);
                    setSuggestedSlug(null);
                    if (!slugManuallyEdited) {
                      setBrandSlug(makeUniqueSlug(nextName, existingSlugs));
                    }
                  }}
                  placeholder="Solstice Skincare"
                  required
                />
              </label>
              <label className="form-field">
                Industry
                <input value={brandIndustry} onChange={(e) => setBrandIndustry(e.target.value)} required />
              </label>
              <label className="form-field">
                Region
                <input value={brandRegion} onChange={(e) => setBrandRegion(e.target.value)} required />
              </label>
              <label className="form-field">
                Slug
                <input
                  value={brandSlug}
                  onChange={(e) => {
                    const val = e.target.value;
                    setBrandSlug(val);
                    setBrandFormError(null);
                    setSuggestedSlug(null);
                    setSlugManuallyEdited(val.trim().length > 0);
                  }}
                  onBlur={() => {
                    if (brandSlug.trim()) setBrandSlug(slugify(brandSlug));
                  }}
                  placeholder="solstice-skincare"
                  aria-invalid={isSlugDuplicate}
                  required
                />
                {(isSlugDuplicate || suggestedSlug) && (
                  <span className="sw-slug-hint">
                    Slug already exists.{" "}
                    {(suggestedSlug ?? autoUniqueSlug) && (
                      <button
                        type="button"
                        className="text-link sw-slug-apply"
                        onClick={() => {
                          const candidate = suggestedSlug ?? autoUniqueSlug;
                          if (!candidate) return;
                          setBrandSlug(candidate);
                          setSlugManuallyEdited(true);
                          setBrandFormError(null);
                          setSuggestedSlug(null);
                        }}
                      >
                        Use &ldquo;{suggestedSlug ?? autoUniqueSlug}&rdquo;
                      </button>
                    )}
                  </span>
                )}
              </label>
              <label className="form-field">
                Safety tier
                <select value={brandSafety} onChange={(e) => setBrandSafety(e.target.value as BrandSafetyTier)}>
                  {SAFETY_TIERS.map((tier) => (
                    <option key={tier} value={tier}>{tier}</option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Monthly budget (USD)
                <input type="number" step="0.01" min="1" value={brandBudget} onChange={(e) => setBrandBudget(e.target.value)} />
              </label>
            </div>
            <div className="form-actions">
              <span />
              <button type="submit" className="primary-button btn-sm" disabled={creatingBrand}>
                <Plus size={14} /> {creatingBrand ? "Saving…" : "Save brand"}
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
                <h2>Campaign essentials</h2>
              </div>
            </div>

            {formError && (
              <div className="sw-mt-3">
                <ErrorState title="Could not create campaign" message={formError} />
              </div>
            )}

            <div className="form-grid sw-mt-4">
              <label className="form-field form-wide">
                Campaign name
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Q1 Product Launch"
                  required
                />
              </label>
              <div className="form-field">
                <div className="sw-label-row">
                  <label htmlFor="sw-campaign-brand-select">Brand</label>
                  <button
                    type="button"
                    className="sw-inline-predict-btn"
                    onClick={() => setShowBrandForm((v) => !v)}
                    aria-expanded={showBrandForm}
                  >
                    {showBrandForm ? "Hide brand form" : "+ Create a new brand"}
                  </button>
                </div>
                <select
                  id="sw-campaign-brand-select"
                  value={brandId}
                  onChange={(e) => setBrandId(e.target.value)}
                  required
                >
                  <option value="">Select a brand…</option>
                  {brands.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.industry})
                    </option>
                  ))}
                </select>
              </div>
              <label className="form-field">
                Objective
                <select value={objective} onChange={(e) => setObjective(e.target.value as CampaignObjective)}>
                  {OBJECTIVES.map((obj) => (
                    <option key={obj} value={obj}>{obj}</option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Total budget (USD)
                <input type="number" step="0.01" min="1" value={budgetUsd} onChange={(e) => setBudgetUsd(e.target.value)} required />
              </label>
              <label className="form-field">
                Target category
                <input value={targetCategory} onChange={(e) => setTargetCategory(e.target.value)} required />
              </label>
              <label className="form-field">
                Start date
                <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} required />
              </label>
              <label className="form-field">
                End date
                <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} required />
              </label>
              <label className="form-field">
                Target region
                <input value={targetRegion} onChange={(e) => setTargetRegion(e.target.value)} required />
              </label>
            </div>

            <div className="sw-mt-4">
              <button
                type="button"
                className="sw-disclosure-btn"
                onClick={() => setShowAdvanced((v) => !v)}
                aria-expanded={showAdvanced}
              >
                <ChevronDown size={14} className={showAdvanced ? "sw-rotated" : ""} />
                More options (platform, risk ceiling, notes)
              </button>

              {showAdvanced && (
                <div className="form-grid sw-mt-3 sw-inline-panel">
                  <label className="form-field">
                    Preferred platform
                    <select value={targetPlatform} onChange={(e) => setTargetPlatform(e.target.value as Platform | "")}>
                      <option value="">Any platform</option>
                      {PLATFORMS.map((p) => (
                        <option key={p} value={p}>{p}</option>
                      ))}
                    </select>
                  </label>
                  <label className="form-field">
                    Initial status
                    <select value={status} onChange={(e) => setStatus(e.target.value as CampaignStatus)}>
                      {STATUSES.map((st) => (
                        <option key={st} value={st}>{st}</option>
                      ))}
                    </select>
                  </label>
                  <label className="form-field">
                    Risk ceiling (0–1)
                    <input type="number" step="0.01" min="0" max="1" value={riskCeiling} onChange={(e) => setRiskCeiling(e.target.value)} required />
                  </label>
                  <label className="form-field">
                    External key
                    <input value={externalKey} onChange={(e) => setExternalKey(e.target.value)} required />
                  </label>
                  <label className="form-field form-wide">
                    Notes
                    <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Campaign brief or deliverables…" />
                  </label>
                </div>
              )}
            </div>

            <div className="form-actions">
              <span className="table-muted">Budgets are stored in USD.</span>
              <button type="submit" className="primary-button" disabled={submitting || !brandId}>
                <Plus size={14} /> {submitting ? "Creating…" : "Create campaign"}
              </button>
            </div>
          </form>
        )}
        </div>
      </div>
    </main>
  );
}
