"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Search, X } from "lucide-react";
import { GLOSSARY_ENTRIES, type GlossaryCategory } from "@/lib/glossary";

interface GlossaryDrawerProps {
  open: boolean;
  onClose: () => void;
}

const TABS: { id: "all" | GlossaryCategory; label: string }[] = [
  { id: "all", label: "All" },
  { id: "metrics", label: "Metrics" },
  { id: "model", label: "Model & SHAP" },
  { id: "zones", label: "Court Zones" },
];

export function GlossaryDrawer({ open, onClose }: GlossaryDrawerProps) {
  const [category, setCategory] = useState<"all" | GlossaryCategory>("all");
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    const timer = setTimeout(() => inputRef.current?.focus(), 80);
    return () => {
      window.removeEventListener("keydown", onKey);
      clearTimeout(timer);
    };
  }, [open, onClose]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return GLOSSARY_ENTRIES.filter((entry) => {
      if (category !== "all" && entry.category !== category) return false;
      if (!q) return true;
      return (
        entry.term.toLowerCase().includes(q) ||
        entry.shortTip.toLowerCase().includes(q) ||
        entry.detail.toLowerCase().includes(q) ||
        (entry.formula && entry.formula.toLowerCase().includes(q))
      );
    });
  }, [category, query]);

  return (
    <AnimatePresence>
      {open && (
        <div
          className="fixed inset-0 z-50 flex justify-end"
          role="dialog"
          aria-modal="true"
          aria-label="Analytics Glossary"
        >
          {/* Backdrop */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.18 }}
            onClick={onClose}
            className="fixed inset-0 bg-[#0F172A]/35 backdrop-blur-[2px]"
          />

          {/* Slide-Over Panel */}
          <motion.aside
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", stiffness: 360, damping: 34 }}
            className="relative z-10 flex h-full w-full max-w-md flex-col border-l border-[#E5E2DC] bg-[#F8F7F4] shadow-2xl"
          >
            {/* Header */}
            <div className="flex items-center justify-between border-b border-[#E5E2DC] bg-white px-5 py-4">
              <div>
                <p className="font-mono text-[11px] font-bold uppercase tracking-widest text-[#EA580C]">
                  Metric Reference
                </p>
                <h2 className="text-base font-extrabold tracking-tight text-[#0F172A]">
                  NBA Shot Quality Glossary
                </h2>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close glossary"
                className="rounded-full border border-[#E5E2DC] bg-[#F8F7F4] p-1.5 text-[#475569] transition-colors hover:bg-[#F2F0EA] hover:text-[#0F172A]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Search + Category Pills */}
            <div className="space-y-3 border-b border-[#E5E2DC] bg-white px-5 py-3">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#94A3B8]" />
                <input
                  ref={inputRef}
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search terms (e.g. xP, SHAP, heave, corner)..."
                  className="w-full rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] py-2 pl-9 pr-8 text-xs text-[#0F172A] placeholder-[#94A3B8] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
                />
                {query && (
                  <button
                    type="button"
                    onClick={() => setQuery("")}
                    aria-label="Clear glossary search"
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#94A3B8] hover:text-[#0F172A]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {TABS.map((t) => {
                  const active = category === t.id;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setCategory(t.id)}
                      className={`rounded-full px-3 py-1 text-xs font-semibold transition-colors ${
                        active
                          ? "bg-[#0F172A] text-white"
                          : "bg-[#F2F0EA] text-[#475569] hover:text-[#0F172A]"
                      }`}
                    >
                      {t.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Term Cards */}
            <div className="flex-1 space-y-2.5 overflow-y-auto px-5 py-4">
              {filtered.length === 0 ? (
                <div className="py-12 text-center text-xs text-[#64748B]">
                  No terms match &ldquo;{query}&rdquo;.
                </div>
              ) : (
                filtered.map((entry) => (
                  <div
                    key={entry.key}
                    className="rounded-xl border border-[#E5E2DC] bg-white p-3.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <h3 className="text-xs font-bold text-[#0F172A]">{entry.term}</h3>
                      {entry.formula && (
                        <code className="rounded bg-[#FFF7ED] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#C2410C]">
                          {entry.formula}
                        </code>
                      )}
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-[#475569]">
                      {entry.detail}
                    </p>
                    {entry.example && (
                      <p className="mt-1.5 rounded-md bg-[#F8F7F4] px-2 py-1 font-mono text-[11px] text-[#334155]">
                        e.g. {entry.example}
                      </p>
                    )}
                  </div>
                ))
              )}
            </div>

            {/* Drawer Footer Hint */}
            <div className="flex items-center justify-between border-t border-[#E5E2DC] bg-white px-5 py-2.5 font-mono text-[11px] text-[#64748B]">
              <span>Press ? anytime to toggle</span>
              <span>ESC to close</span>
            </div>
          </motion.aside>
        </div>
      )}
    </AnimatePresence>
  );
}
