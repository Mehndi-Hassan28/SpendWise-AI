"use client";

import { AlertTriangle, CircleCheck, Info } from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";
import type { AgentRiskLevel } from "@/components/agents/types";

const riskCopy: Record<AgentRiskLevel, string> = { low: "Low risk", medium: "Medium risk", high: "High risk" };
const icons = { low: CircleCheck, medium: Info, high: AlertTriangle };

export function RiskIndicator({ level, label }: { level: AgentRiskLevel; label?: string }) {
  const Icon = icons[level];
  const reduceMotion = useReducedMotion();
  return <motion.span className={`agent-risk agent-risk-${level}`} initial={reduceMotion ? false : { opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: reduceMotion ? 0 : 0.22 }}><Icon size={13} aria-hidden="true" />{label ?? riskCopy[level]}</motion.span>;
}
