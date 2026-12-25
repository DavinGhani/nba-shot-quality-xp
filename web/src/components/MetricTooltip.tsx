"use client";

import React, { useState } from "react";
import { GLOSSARY_BY_KEY } from "@/lib/glossary";

interface MetricTooltipProps {
  termKey: string;
  label: string;
  align?: "left" | "right" | "center";
  className?: string;
}

/**
 * Layer 2 Glossary: Zero static text clutter — subtle dotted underline reveals
 * a 1-line explanation on hover or keyboard focus.
 */
export function MetricTooltip({
  termKey,
  label,
  align = "left",
  className = "",
}: MetricTooltipProps) {
  const [open, setOpen] = useState(false);
  const entry = GLOSSARY_BY_KEY[termKey];

  if (!entry) {
    return <span className={className}>{label}</span>;
  }

  const posClass =
    align === "right"
      ? "right-0"
      : align === "center"
        ? "left-1/2 -translate-x-1/2"
        : "left-0";

  return (
    <span
      className={`relative inline-flex items-center ${className}`}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
    >
      <span
        tabIndex={0}
        aria-label={`${label}: ${entry.shortTip}`}
        className="cursor-help border-b border-dotted border-[#94A3B8]/80 pb-[1px] focus:outline-none focus-visible:ring-1 focus-visible:ring-[#1D4ED8]"
      >
        {label}
      </span>

      {open && (
        <span
          role="tooltip"
          className={`pointer-events-none absolute bottom-full z-50 mb-2 w-60 rounded-lg border border-[#E5E2DC] bg-[#0F172A] px-2.5 py-2 text-left font-sans text-[11px] font-normal normal-case tracking-normal text-[#F8FAFC] shadow-lg ${posClass}`}
        >
          <span className="block font-semibold text-white">{entry.term}</span>
          {entry.formula && (
            <span className="mt-0.5 block font-mono text-[10px] text-[#FDBA74]">
              {entry.formula}
            </span>
          )}
          <span className="mt-1 block leading-snug text-[#CBD5E1]">
            {entry.shortTip}
          </span>
        </span>
      )}
    </span>
  );
}
