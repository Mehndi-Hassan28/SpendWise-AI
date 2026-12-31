"use client";

import { motion, useReducedMotion } from "framer-motion";

export function AnimatedBar({ height, delay = 0 }: { height: number; delay?: number }) {
  const reduceMotion = useReducedMotion();
  return <motion.i initial={reduceMotion ? false : { scaleY: 0 }} whileInView={{ scaleY: 1 }} viewport={{ once: true }} transition={reduceMotion ? { duration: 0 } : { duration: 0.65, delay, ease: [0.22, 1, 0.36, 1] }} style={{ height: `${height}%`, transformOrigin: "bottom" }} />;
}
