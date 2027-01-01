"use client";

import type { LucideIcon } from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";
import { ArrowUpRight } from "lucide-react";
import { CountUp } from "@/components/ui/count-up";

export type StatCardProps = {
  title: string;
  value: string;
  change: string;
  note: string;
  icon: LucideIcon;
  tone?: "indigo" | "blue" | "purple" | "mint";
  countTo?: number;
  countPrefix?: string;
  countSuffix?: string;
  countDecimals?: number;
};

export function StatCard({
  title,
  value,
  change,
  note,
  icon: Icon,
  tone = "indigo",
  countTo,
  countPrefix,
  countSuffix,
  countDecimals = 0,
}: StatCardProps) {
  const reduceMotion = useReducedMotion();

  return (
    <motion.article
      className="stat-card"
      initial={reduceMotion ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={reduceMotion ? { duration: 0 } : { duration: 0.34, ease: [0.22, 1, 0.36, 1] }}
      whileHover={reduceMotion ? undefined : { y: -3 }}
    >
      <div className="stat-top">
        <span>{title}</span>
        <span className={`stat-icon ${tone}`}><Icon size={17} aria-hidden="true" /></span>
      </div>
      <div className="stat-value">
        {countTo === undefined ? (
          value
        ) : (
          <CountUp value={countTo} prefix={countPrefix} suffix={countSuffix} decimals={countDecimals} label={value} />
        )}
      </div>
      <div className="stat-foot">
        <span className="change-pill"><ArrowUpRight size={13} aria-hidden="true" />{change}</span>
        <span>{note}</span>
      </div>
    </motion.article>
  );
}
