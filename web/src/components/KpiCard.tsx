"use client";

import React from "react";
import { motion } from "framer-motion";
import { MetricTooltip } from "./MetricTooltip";

interface KpiCardProps {
  label: string;
  value: string;
  sublabel?: string;
  tooltipKey?: string;
  valueClassName?: string;
  accent?: "slate" | "emerald" | "crimson" | "navy" | "orange";
  delay?: number;
}

const TOP_BAR_COLORS = {
  slate: "bg-[#CBD5E1]",
  emerald: "bg-[#059669]",
  crimson: "bg-[#DC2626]",
  navy: "bg-[#1D4ED8]",
  orange: "bg-[#EA580C]",
};

export function KpiCard({
  label,
  value,
  sublabel,
  tooltipKey,
  valueClassName = "text-[#0F172A]",
  accent = "slate",
  delay = 0,
}: KpiCardProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.28, delay, ease: [0.22, 1, 0.36, 1] }}
      whileHover={{ y: -2 }}
      className="relative rounded-xl border border-[#E5E2DC] bg-white px-4 py-3.5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition-shadow hover:shadow-[0_6px_18px_rgba(15,23,42,0.07)]"
    >
      <div
        className={`absolute inset-x-0 top-0 h-[3px] rounded-t-xl ${TOP_BAR_COLORS[accent]}`}
      />
      <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
        {tooltipKey ? <MetricTooltip termKey={tooltipKey} label={label} /> : label}
      </div>
      <div
        className={`mt-1.5 font-mono text-2xl font-bold tracking-tight tabular-nums ${valueClassName}`}
      >
        {value}
      </div>
      {sublabel && (
        <div className="mt-1 font-mono text-[11px] text-[#64748B] tabular-nums">
          {sublabel}
        </div>
      )}
    </motion.div>
  );
}
