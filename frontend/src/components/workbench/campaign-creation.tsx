"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { Check, Plus } from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";

export function CampaignCreation() {
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const name = String(form.get("name") ?? "").trim();
    const brand = String(form.get("brand") ?? "").trim();
    const objective = String(form.get("objective") ?? "").trim();
    const budget = Number(form.get("budget"));
    if (name.length < 3) { setError("Enter a campaign name with at least 3 characters."); setSubmitted(false); return; }
    if (!brand) { setError("Enter a brand or workspace name."); setSubmitted(false); return; }
    if (!objective) { setError("Choose a primary campaign objective."); setSubmitted(false); return; }
    if (!Number.isFinite(budget) || budget < 1000) { setError("Enter a sample budget of at least ₹1,000."); setSubmitted(false); return; }
    setError(""); setSubmitted(true);
  }
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="CAMPAIGN SETUP · LOCAL DEMO" title="Create a campaign" description="Enter campaign details and objectives. Submitting creates a local demo confirmation only; nothing is saved or sent." />
    {submitted && <div className="form-success" role="status"><Check size={18} /><div><strong>Sample campaign details are ready</strong><p>This demo did not save or send your information. Backend campaign creation is not connected.</p></div></div>}
    <form className="campaign-form" onSubmit={submit} noValidate><div className="form-section-heading"><span>01</span><div><h2>Campaign details</h2><p>Give your campaign a clear name and audience.</p></div></div><div className="form-grid"><label className="form-field form-wide">Campaign name<input name="name" required minLength={3} placeholder="e.g. Summer launch" /></label><label className="form-field">Brand or workspace<input name="brand" required placeholder="Brand name" /></label><label className="form-field">Campaign period<input name="period" type="text" placeholder="e.g. July – August 2026" /></label><label className="form-field form-wide">Campaign brief<textarea name="brief" rows={4} placeholder="Describe the product, audience, and key message" /></label></div><div className="form-section-heading"><span>02</span><div><h2>Budget and objective</h2><p>Set a budget and the outcome you want to focus on.</p></div></div><div className="form-grid"><label className="form-field">Total budget (₹)<input name="budget" type="number" min="1000" step="1000" required placeholder="1000000" /></label><label className="form-field">Primary objective<select name="objective" defaultValue=""><option value="" disabled>Select an objective</option><option>Awareness and reach</option><option>Engagement</option><option>Traffic</option><option>Conversions</option></select></label></div><fieldset className="platform-options"><legend>Preferred channels</legend><label><input type="checkbox" name="channels" value="Instagram" /> Instagram</label><label><input type="checkbox" name="channels" value="TikTok" /> TikTok</label><label><input type="checkbox" name="channels" value="YouTube" /> YouTube</label></fieldset>{error && <p className="form-error" role="alert">{error}</p>}<div className="form-actions"><span>Required fields are validated in your browser.</span><button className="primary-button" type="submit"><Plus size={16} /> Prepare demo campaign</button></div></form>
    <Link className="text-link back-link" href="/campaigns/performance">View sample campaign performance →</Link>
  </main>;
}
