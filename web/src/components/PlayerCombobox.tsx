"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown, Search, X } from "lucide-react";
import { TeamLogo } from "./TeamLogo";
import type { PlayerMetaItem } from "@/lib/types";

interface PlayerComboboxProps {
  players: PlayerMetaItem[];
  selectedPlayerId: number | null;
  onSelect: (playerId: number) => void;
  label?: string;
  placeholder?: string;
}

export function PlayerCombobox({
  players,
  selectedPlayerId,
  onSelect,
  label = "Player",
  placeholder = "Search player...",
}: PlayerComboboxProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const selected = useMemo(
    () => players.find((p) => p.player_id === selectedPlayerId) ?? null,
    [players, selectedPlayerId],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return players.slice(0, 80);
    return players
      .filter(
        (p) =>
          p.player_name.toLowerCase().includes(q) ||
          p.team_tricode.toLowerCase().includes(q),
      )
      .slice(0, 80);
  }, [players, query]);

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
              <TeamLogo
                teamId={selected.team_id}
                tricode={selected.team_tricode}
                size="sm"
              />
              <span className="truncate font-semibold">{selected.player_name}</span>
              <span className="hidden shrink-0 font-mono text-[11px] text-[#64748B] tabular-nums sm:inline">
                {selected.fga} FGA
              </span>
            </>
          ) : (
            <span className="truncate py-0.5 text-[#64748B]">{placeholder}</span>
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
                placeholder={placeholder}
                className="w-full bg-transparent text-sm text-[#0F172A] placeholder-[#94A3B8] focus:outline-none"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery("")}
                  aria-label="Clear search"
                  className="text-[#64748B] hover:text-[#0F172A]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <ul role="listbox" className="max-h-72 overflow-y-auto py-1">
              {filtered.length === 0 ? (
                <li className="px-3 py-4 text-center text-xs text-[#64748B]">
                  No players match &ldquo;{query}&rdquo;.
                </li>
              ) : (
                filtered.map((p) => {
                  const isSelected = p.player_id === selectedPlayerId;
                  return (
                    <li key={p.player_id}>
                      <button
                        type="button"
                        onClick={() => {
                          onSelect(p.player_id);
                          setOpen(false);
                          setQuery("");
                        }}
                        className={`flex w-full items-center justify-between px-3 py-2 text-left text-sm transition-colors ${
                          isSelected
                            ? "bg-[#F2F0EA] text-[#0F172A]"
                            : "text-[#334155] hover:bg-[#F8F7F4] hover:text-[#0F172A]"
                        }`}
                      >
                        <div className="flex min-w-0 items-center gap-2">
                          <TeamLogo
                            teamId={p.team_id}
                            tricode={p.team_tricode}
                            size="xs"
                          />
                          <span className="truncate font-medium">{p.player_name}</span>
                          <span className="font-mono text-[11px] font-semibold text-[#94A3B8]">
                            {p.team_tricode}
                          </span>
                        </div>
                        <span className="shrink-0 font-mono text-xs text-[#64748B] tabular-nums">
                          {p.fga}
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
