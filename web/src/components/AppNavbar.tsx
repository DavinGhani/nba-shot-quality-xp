"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "framer-motion";
import { RefreshCw } from "lucide-react";
import { formatShortTimestamp } from "@/lib/format";
import { GlossaryDrawer } from "./GlossaryDrawer";
import { useMeta } from "./MetaContext";

const NAV_ITEMS = [
  { href: "/", label: "Explorer" },
  { href: "/head-to-head", label: "Compare" },
  { href: "/teams", label: "Teams" },
  { href: "/leaderboards", label: "Leaders" },
];

export function AppNavbar() {
  const pathname = usePathname();
  const { meta, loading, error, refresh } = useMeta();
  const [glossaryOpen, setGlossaryOpen] = useState(false);

  // Global '?' keyboard shortcut to toggle Glossary drawer
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isTyping =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);
      if (isTyping) return;
      if (e.key === "?" && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        setGlossaryOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <>
      <header className="sticky top-0 z-40 border-b border-[#E5E2DC] bg-white/88 backdrop-blur-md">
        <div className="h-[3px] w-full bg-gradient-to-r from-[#1D4ED8] via-[#EA580C] to-[#059669]" />

        <div className="mx-auto max-w-[1380px] px-4 sm:px-6">
          <div className="flex h-15 items-center justify-between gap-4">
            {/* Editorial Basketball Wordmark */}
            <Link
              href="/"
              className="group flex shrink-0 items-center gap-2.5 rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-[#EA580C]"
            >
              <motion.svg
                whileHover={{ rotate: 24 }}
                transition={{ type: "spring", stiffness: 320, damping: 18 }}
                viewBox="0 0 32 32"
                className="h-7 w-7 shrink-0"
                aria-hidden="true"
              >
                <circle cx="16" cy="16" r="14" fill="#EA580C" />
                <path
                  d="M16 2v28M2 16h28M6.5 6.2c4.2 3.2 4.2 16.4 0 19.6M25.5 6.2c-4.2 3.2-4.2 16.4 0 19.6"
                  fill="none"
                  stroke="#FFF7ED"
                  strokeWidth="1.65"
                  strokeLinecap="round"
                />
              </motion.svg>
              <div className="flex items-baseline gap-1.5">
                <span className="text-base font-extrabold tracking-tight text-[#0F172A]">
                  COURT<span className="text-[#EA580C]">·</span>XP
                </span>
                <span className="hidden rounded-full bg-[#F2F0EA] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#475569] sm:inline">
                  NBA
                </span>
              </div>
            </Link>

            {/* Clean Pill Tab Navigation */}
            <nav
              aria-label="Primary navigation"
              className="hidden items-center gap-1 rounded-full border border-[#E5E2DC] bg-[#F2F0EA]/90 p-1 md:flex"
            >
              {NAV_ITEMS.map((item) => {
                const isActive =
                  item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`relative rounded-full px-4 py-1.5 text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[#1D4ED8] ${
                      isActive
                        ? "text-[#0F172A]"
                        : "text-[#64748B] hover:text-[#0F172A]"
                    }`}
                  >
                    {isActive && (
                      <motion.span
                        layoutId="active-nav-pill"
                        transition={{ type: "spring", stiffness: 420, damping: 32 }}
                        className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-[#E5E2DC]"
                      />
                    )}
                    <span className="relative z-10">{item.label}</span>
                  </Link>
                );
              })}
            </nav>

            {/* Right: Live Sync Status + Slide-Over Glossary Trigger */}
            <div className="flex items-center gap-2">
              <div
                title={meta?.last_updated_wib ?? "Last Live CDN update"}
                className="hidden items-center gap-2 rounded-full border border-[#E5E2DC] bg-[#F8F7F4] px-3 py-1 text-xs lg:flex"
              >
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#059669] opacity-60" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-[#059669]" />
                </span>
                <span className="font-mono text-[11px] font-medium text-[#475569] tabular-nums">
                  {loading ? "Syncing..." : formatShortTimestamp(meta?.last_updated_wib ?? null)}
                </span>
              </div>

              <button
                type="button"
                onClick={() => setGlossaryOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-full border border-[#E5E2DC] bg-white px-3 py-1 text-xs font-semibold text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.03)] transition-colors hover:border-[#EA580C] hover:text-[#EA580C] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#EA580C]"
              >
                <span>Glossary</span>
                <kbd className="hidden rounded bg-[#F2F0EA] px-1.5 py-0.5 font-mono text-[10px] font-bold text-[#64748B] sm:inline">
                  ?
                </kbd>
              </button>

              {error && (
                <button
                  type="button"
                  onClick={refresh}
                  className="flex items-center gap-1 rounded-full border border-[#DC2626]/30 bg-[#FEF2F2] px-2.5 py-1 text-xs font-semibold text-[#DC2626] hover:bg-[#FEE2E2]"
                >
                  <RefreshCw className="h-3 w-3" />
                  <span>Retry</span>
                </button>
              )}
            </div>
          </div>

          {/* Mobile Pill Nav */}
          <nav
            aria-label="Mobile navigation"
            className="flex items-center gap-1 overflow-x-auto pb-2.5 md:hidden"
          >
            {NAV_ITEMS.map((item) => {
              const isActive =
                item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                    isActive
                      ? "bg-[#0F172A] text-white"
                      : "bg-[#F2F0EA] text-[#475569] hover:text-[#0F172A]"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        {error && (
          <div className="border-t border-[#FECACA] bg-[#FEF2F2] px-4 py-1.5 text-center text-xs text-[#991B1B]">
            API unreachable ({error}) — start FastAPI on port 8000.
          </div>
        )}
      </header>

      <GlossaryDrawer open={glossaryOpen} onClose={() => setGlossaryOpen(false)} />
    </>
  );
}

export function AppFooter() {
  const { meta } = useMeta();
  return (
    <footer className="mt-14 border-t border-[#E5E2DC] bg-white">
      <div className="mx-auto flex max-w-[1380px] flex-col items-start justify-between gap-4 px-4 py-6 sm:flex-row sm:items-center sm:px-6">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="text-sm font-extrabold tracking-tight text-[#0F172A]">
            COURT<span className="text-[#EA580C]">·</span>XP
          </span>
          <span className="text-[#CBD5E1]">|</span>
          <span className="font-mono text-[11px] text-[#64748B] tabular-nums">
            {meta
              ? `${meta.seasons.length} Seasons (${meta.seasons[meta.seasons.length - 1]}–${meta.seasons[0]}) · Updated ${formatShortTimestamp(meta.last_updated_wib)}`
              : "NBA Expected Points · CatBoost + LightGBM"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-5 text-xs font-medium text-[#475569]">
          <Link href="/" className="hover:text-[#EA580C]">
            Explorer
          </Link>
          <Link href="/head-to-head" className="hover:text-[#EA580C]">
            Compare
          </Link>
          <Link href="/teams" className="hover:text-[#EA580C]">
            Teams
          </Link>
          <Link href="/leaderboards" className="hover:text-[#EA580C]">
            Leaders
          </Link>
          <Link href="/brand" className="text-[#64748B] hover:text-[#0F172A]">
            Brand
          </Link>
        </div>
      </div>
    </footer>
  );
}
