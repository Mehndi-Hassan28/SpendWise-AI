"use client";

import { useMemo, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { CreatorCard } from "@/components/creator-card";
import { PageHeader } from "@/components/ui/page-header";
import { SearchBar } from "@/components/ui/search-bar";
import { EmptyState } from "@/components/ui/empty-state";
import { mockCreators } from "@/data/mock/workbench-data";
import { formatIndianNumber, formatInr } from "@/lib/format";


export function CreatorDiscovery() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("All categories");
  const [platform, setPlatform] = useState("All platforms");
  const [comparison, setComparison] = useState<string[]>([]);
  const reduceMotion = useReducedMotion();
  const filtered = useMemo(() => mockCreators.filter((creator) => `${creator.name} ${creator.handle} ${creator.category}`.toLowerCase().includes(query.toLowerCase()) && (category === "All categories" || creator.category === category) && (platform === "All platforms" || creator.platform === platform)), [query, category, platform]);
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="CREATOR DISCOVERY · SAMPLE PROFILES" title="Find creators for your next campaign" description="Search and compare illustrative creator profiles. These are mock records, not verified people or metrics." />
    <section className="filter-panel"><SearchBar value={query} onChange={setQuery} placeholder="Search creators or categories" label="Search creators" /><label className="filter-control">Category<select value={category} onChange={(event) => setCategory(event.target.value)}><option>All categories</option><option>Lifestyle</option><option>Food</option><option>Travel</option></select></label><label className="filter-control">Platform<select value={platform} onChange={(event) => setPlatform(event.target.value)}><option>All platforms</option><option>Instagram</option><option>TikTok</option><option>YouTube</option></select></label></section>
    <div className="section-intro"><h2>{filtered.length} sample creators</h2><span className="mock-pill">MOCK DATA</span></div>
    {filtered.length ? <div className="discovery-grid">{filtered.map((creator, index) => <motion.article className="discovery-card" key={creator.id} initial={reduceMotion ? false : { opacity: 0, y: 8 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.1 }} transition={{ duration: reduceMotion ? 0 : 0.35, delay: reduceMotion ? 0 : index * 0.04 }} whileHover={reduceMotion ? undefined : { y: -3, rotateX: 1.2, rotateY: -1.2, transition: { duration: 0.2 } }} style={{ transformStyle: "preserve-3d" }}><div className="discovery-card-top"><CreatorCard creator={creator} /><label className="compare-check"><input type="checkbox" checked={comparison.includes(creator.id)} onChange={(event) => setComparison(event.target.checked ? [...comparison, creator.id] : comparison.filter((id) => id !== creator.id))} /> Compare</label></div><div className="creator-facts"><span>{creator.platform}</span><span>{formatIndianNumber(creator.followers)} followers</span><span>{formatInr(creator.rate)} sample/post</span></div><p className="mock-caption">All figures shown are illustrative mock values.</p></motion.article>)}</div> : <EmptyState title="No sample creators match" description="Try a different search term or clear one of the filters." />}
    <AnimatePresence initial={false}><motion.div key={comparison.length ? "comparison-open" : "comparison-closed"} initial={reduceMotion ? false : { opacity: 0, height: 0, y: 5 }} animate={{ opacity: comparison.length ? 1 : 0, height: comparison.length ? "auto" : 0, y: 0 }} exit={reduceMotion ? undefined : { opacity: 0, height: 0 }} transition={{ duration: reduceMotion ? 0 : 0.24 }} style={{ overflow: "hidden" }}>{comparison.length > 0 && <section className="comparison-panel"><div className="card-heading"><div><h2>Creator comparison</h2><p>{comparison.length} selected · sample metrics</p></div><button className="text-link" onClick={() => setComparison([])}>Clear selection</button></div><div className="comparison-list">{mockCreators.filter((creator) => comparison.includes(creator.id)).map((creator) => <div key={creator.id}><strong>{creator.name}</strong><span>{creator.category} · {creator.platform}</span><strong>{creator.engagement} engagement</strong></div>)}</div></section>}</motion.div></AnimatePresence>
  </main>;
}
