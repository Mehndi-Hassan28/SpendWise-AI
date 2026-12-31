"use client";

import { motion, useReducedMotion } from "framer-motion";

export function AnimatedChartPaths({ linePath, areaPath, lastPoint }: { linePath: string; areaPath: string; lastPoint: { x: number; y: number } }) {
  const reduceMotion = useReducedMotion();

  return (
    <>
      <path className="spend-chart-grid" d="M0 16H600 M0 58H600 M0 100H600 M0 142H600" />
      <motion.path className="spend-chart-area" d={areaPath} initial={reduceMotion ? false : { opacity: 0 }} whileInView={{ opacity: 1 }} viewport={{ once: true }} transition={{ duration: reduceMotion ? 0 : 0.8, delay: reduceMotion ? 0 : 0.45 }} />
      <motion.path className="spend-chart-line" d={linePath} initial={reduceMotion ? false : { pathLength: 0 }} whileInView={{ pathLength: 1 }} viewport={{ once: true }} transition={{ duration: reduceMotion ? 0 : 1.15, ease: "easeOut" }} />
      <motion.circle className="spend-chart-point" cx={lastPoint.x} cy={lastPoint.y} r="4.5" initial={reduceMotion ? false : { scale: 0 }} whileInView={{ scale: 1 }} viewport={{ once: true }} transition={{ type: "spring", stiffness: 260, damping: 18, delay: reduceMotion ? 0 : 1.05 }} />
    </>
  );
}
