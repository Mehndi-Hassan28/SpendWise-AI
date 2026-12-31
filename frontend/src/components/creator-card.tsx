"use client";

import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";

export type CreatorCardData = {
  name: string;
  handle: string;
  category: string;
  initials: string;
  engagement: string;
  trend: "up" | "down";
  avatarTone: "one" | "two" | "three";
};

export function CreatorCard({ creator }: { creator: CreatorCardData }) {
  const TrendIcon = creator.trend === "up" ? ArrowUpRight : ArrowDownRight;
  const reduceMotion = useReducedMotion();
  const scoreWidth = Math.max(0, Math.min(Number.parseFloat(creator.engagement) * 10, 100));
  return (
    <motion.article className="creator-row" initial={reduceMotion ? false : { opacity: 0, y: 5 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.45 }} transition={{ duration: reduceMotion ? 0 : 0.35 }}>
      <div className={`creator-photo creator-${creator.avatarTone}`} aria-hidden="true">{creator.initials}</div>
      <div className="creator-info"><strong>{creator.name}</strong><span>{creator.handle} · {creator.category}</span></div>
      <div className="creator-metric"><strong>{creator.engagement}</strong><small>engagement</small><span className="creator-metric-track" aria-hidden="true"><motion.i initial={reduceMotion ? false : { scaleX: 0 }} whileInView={{ scaleX: scoreWidth / 100 }} viewport={{ once: true, amount: 0.45 }} transition={{ duration: reduceMotion ? 0 : 0.65, delay: 0.1, ease: [0.22, 1, 0.36, 1] }} /></span></div>
      <span className={creator.trend === "up" ? "trend-up" : "trend-down"} aria-label={`Engagement trend ${creator.trend}`}><TrendIcon size={15} /></span>
    </motion.article>
  );
}
