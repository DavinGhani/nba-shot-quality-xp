"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown, Search, X } from "lucide-react";
import { TeamLogo } from "./TeamLogo";
import type { TeamMetaItem } from "@/lib/types";

interface TeamComboboxProps {
  teams: TeamMetaItem[];
  selectedTeamId: number | null;
  onSelect: (teamId: number | null) => void;
  label?: string;
  allowAll?: boolean;
  allLabel?: string;
}

export function TeamCombobox({
  teams,
  selectedTeamId,
  onSelect,
  label = "Team",
  allowAll = true,
  allLabel = "All 30 Teams",
}: TeamComboboxProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const selected = useMemo(
    () => teams.find((t) => t.team_id === selectedTeamId) ?? null,
    [teams, selectedTeamId],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return teams;
    return teams.filter(
      (t) =>
        t.name.toLowerCase().includes(q) || t.tricode.toLowerCase().includes(q),
    );
  }, [teams, query]);

  useEffect(() => {
    function handleOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  return (
    <div ref={containerRef} className="relative w-full">
      {label && (
        <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
          {label}
        </span>
      )}
      <button
        type="button"
        onClick={() => {
          setOpen((prev) => !prev);
          setTimeout(() => inputRef.current?.focus(), 20);
        }}
        className="flex w-full items-center justify-between gap-2 rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-3 py-1.5 text-left text-sm text-[#0F172A] transition-colors hover:border-[#CBD5E1] hover:bg-white focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
      >
        <div className="flex min-w-0 items-center gap-2">
          {selected ? (
            <>
              <TeamLogo teamId={selected.team_id} tricode={selected.tricode} size="sm" />
              <span className="truncate font-semibold">{selected.name}</span>
              <span className="hidden shrink-0 font-mono text-[11px] font-semibold text-[#64748B] sm:inline">
                {selected.tricode}
              </span>
            </>
          ) : (
            <span className="truncate py-0.5 font-medium text-[#475569]">{allLabel}</span>
          )}
        </div>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-[#64748B] transition-transform ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: -4, scale: 0.99 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -4, scale: 0.99 }}
            transition={{ duration: 0.14 }}
            className="absolute left-0 right-0 z-50 mt-1.5 overflow-hidden rounded-xl border border-[#E5E2DC] bg-white shadow-xl"
          >
            <div className="flex items-center gap-2 border-b border-[#E5E2DC] bg-[#F8F7F4] px-3 py-2">
              <Search className="h-4 w-4 shrink-0 text-[#64748B]" />
              <input
                ref={inputRef}
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search team (e.g. Lakers, DEN)..."
                className="w-full bg-transparent text-sm text-[#0F172A] placeholder-[#94A3B8] focus:outline-none"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery("")}
                  aria-label="Clear team search"
                  className="text-[#64748B] hover:text-[#0F172A]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <ul role="listbox" className="max-h-72 overflow-y-auto py-1">
              {allowAll && !query.trim() && (
                <li>
                  <button
                    type="button"
                    onClick={() => {
                      onSelect(null);
                      setOpen(false);
                      setQuery("");
                    }}
                    className={`flex w-full items-center justify-between px-3 py-2 text-left text-sm transition-colors ${
                      selectedTeamId === null
                        ? "bg-[#F2F0EA] font-semibold text-[#0F172A]"
                        : "text-[#475569] hover:bg-[#F8F7F4]"
                    }`}
                  >
                    <span>{allLabel}</span>
                    <span className="font-mono text-[11px] text-[#94A3B8]">NBA</span>
                  </button>
                </li>
              )}

              {filtered.length === 0 ? (
                <li className="px-3 py-4 text-center text-xs text-[#64748B]">
                  No teams match &ldquo;{query}&rdquo;.
                </li>
              ) : (
                filtered.map((t) => {
                  const active = t.team_id === selectedTeamId;
                  return (
                    <li key={t.team_id}>
                      <button
                        type="button"
                        onClick={() => {
                          onSelect(t.team_id);
                          setOpen(false);
                          setQuery("");
                        }}
                        className={`flex w-full items-center justify-between px-3 py-2 text-left text-sm transition-colors ${
                          active
                            ? "bg-[#F2F0EA] font-semibold text-[#0F172A]"
                            : "text-[#334155] hover:bg-[#F8F7F4] hover:text-[#0F172A]"
                        }`}
                      >
                        <div className="flex min-w-0 items-center gap-2.5">
                          <TeamLogo teamId={t.team_id} tricode={t.tricode} size="sm" />
                          <span className="truncate">{t.name}</span>
                        </div>
                        <span className="shrink-0 font-mono text-[11px] font-semibold text-[#64748B]">
                          {t.tricode}
                        </span>
                      </button>
                    </li>
                  );
                })
              )}
            </ul>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
