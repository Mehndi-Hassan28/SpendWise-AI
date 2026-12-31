"use client";

import { motion, useReducedMotion } from "framer-motion";

export function AnimatedFill({ percent, delay = 0 }: { percent: number; delay?: number }) {
  const reduceMotion = useReducedMotion();
  const width = `${Math.max(0, Math.min(percent, 100))}%`;
  return <motion.i initial={reduceMotion ? false : { width: 0 }} whileInView={{ width }} viewport={{ once: true }} transition={{ duration: reduceMotion ? 0 : 0.7, delay: reduceMotion ? 0 : delay, ease: [0.22, 1, 0.36, 1] }} />;
}
