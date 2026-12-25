"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { motion } from "framer-motion";
import { ArrowDown, ArrowUp, ArrowUpRight, Search } from "lucide-react";
import { useMeta } from "@/components/MetaContext";
import { MetricTooltip } from "@/components/MetricTooltip";
import { TeamCombobox } from "@/components/TeamCombobox";
import { TeamLogo } from "@/components/TeamLogo";
import { getLeaderboards, type LeaderboardQuery } from "@/lib/api";
import {
  deltaColorClass,
  formatPct,
  formatSignedNum,
  formatSignedPp,
  formatXp,
} from "@/lib/format";
import type { LeaderboardResponse } from "@/lib/types";

type SortKey = NonNullable<LeaderboardQuery["sort_by"]>;

const COLUMNS: { key: SortKey; label: string; tip?: string }[] = [
  { key: "fga", label: "FGA", tip: "fga" },
  { key: "actual_fg_pct", label: "FG%", tip: "actual_fg" },
  { key: "xfg_pct", label: "xFG%", tip: "xfg" },
  { key: "delta_fg_pp", label: "Delta", tip: "delta_pp" },
  { key: "avg_xp", label: "Avg xP", tip: "avg_xp" },
  { key: "points_added", label: "Pts Added", tip: "points_added" },
];

export default function LeaderboardsPage() {
  const router = useRouter();
  const { meta, season, setSeason } = useMeta();

  const [scope, setScope] = useState<"season" | "latest_day">("season");
  const [minFga, setMinFga] = useState<number>(100);
  const [sortBy, setSortBy] = useState<SortKey>("points_added");
  const [order, setOrder] = useState<"desc" | "asc">("desc");
  const [search, setSearch] = useState<string>("");
  const [teamId, setTeamId] = useState<number | null>(null);
  const [includeHeaves, setIncludeHeaves] = useState<boolean>(false);

  const [data, setData] = useState<LeaderboardResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const handleScopeChange = (next: "season" | "latest_day") => {
    setScope(next);
    setMinFga(next === "latest_day" ? 5 : 100);
  };

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setLoading(true);
      setError(null);
      getLeaderboards(
        {
          season,
          scope,
          min_fga: minFga,
          sort_by: sortBy,
          order,
          limit: 75,
          search: search.trim() || undefined,
          team_id: teamId ?? undefined,
          include_heaves: includeHeaves,
        },
        controller.signal,
      )
        .then((res) => {
          setData(res);
          setLoading(false);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          setError(err instanceof Error ? err.message : "Failed to load leaderboards");
          setLoading(false);
        });
    }, 100);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [season, scope, minFga, sortBy, order, search, teamId, includeHeaves]);

  const toggleSort = (col: SortKey) => {
    if (sortBy === col) {
      setOrder((prev) => (prev === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(col);
      setOrder("desc");
    }
  };

  const presets = scope === "season" ? [25, 50, 100, 200, 500] : [1, 5, 10, 15];

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div>
          <p className="font-mono text-[11px] font-bold uppercase tracking-widest text-[#EA580C]">
            Shot Making Leaders · {season}
          </p>
          <h1 className="mt-0.5 text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl">
            NBA Leaderboards
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-auto">
          <select
            aria-label="Leaderboard season"
            value={season}
            onChange={(e) => setSeason(e.target.value)}
            className="rounded-full border border-[#E5E2DC] bg-white px-3.5 py-1.5 font-mono text-xs font-bold text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.03)] focus:border-[#1D4ED8] focus:outline-none"
          >
            {(meta?.seasons ?? [season]).map((s) => (
              <option key={s} value={s}>
                Season {s}
              </option>
            ))}
          </select>

          <div
            role="group"
            aria-label="Leaderboard timeframe"
            className="inline-flex rounded-full border border-[#E5E2DC] bg-[#F2F0EA] p-0.5"
          >
            {(
              [
                { id: "season", label: "Full Season" },
                {
                  id: "latest_day",
                  label: data?.latest_game_date ? `Latest (${data.latest_game_date})` : "Latest Day",
                },
              ] as const
            ).map((tab) => {
              const active = scope === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => handleScopeChange(tab.id)}
                  className={`relative rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                    active ? "text-[#0F172A]" : "text-[#64748B] hover:text-[#0F172A]"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="lb-scope-pill"
                      transition={{ type: "spring", stiffness: 420, damping: 32 }}
                      className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-[#E5E2DC]"
                    />
                  )}
                  <span className="relative z-10">{tab.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Controls Bar */}
      <section className="rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
        <div className="grid grid-cols-1 items-end gap-4 md:grid-cols-12">
          <div className="md:col-span-3">
            <TeamCombobox
              teams={meta?.teams ?? []}
              selectedTeamId={teamId}
              onSelect={setTeamId}
              label="Team"
              allowAll
              allLabel="All 30 Teams"
            />
          </div>

          <div className="md:col-span-3">
            <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Search
            </span>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#94A3B8]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Player or team..."
                className="w-full rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] py-2 pl-9 pr-3 text-sm text-[#0F172A] placeholder-[#94A3B8] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
              />
            </div>
          </div>

          <div className="space-y-1.5 md:col-span-4">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-[#64748B]">
                Min FGA:{" "}
                <strong className="font-mono text-[#0F172A] tabular-nums">{minFga}</strong>
              </span>
              <div className="flex items-center gap-1">
                {presets.map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setMinFga(p)}
                    className={`rounded-full px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums transition-colors ${
                      minFga === p
                        ? "bg-[#0F172A] text-white"
                        : "bg-[#F2F0EA] text-[#64748B] hover:text-[#0F172A]"
                    }`}
                  >
                    ≥{p}
                  </button>
                ))}
              </div>
            </div>
            <input
              type="range"
              aria-label="Minimum FGA"
              min={1}
              max={scope === "season" ? 800 : 25}
              value={minFga}
              onChange={(e) => setMinFga(Number(e.target.value))}
              className="w-full accent-[#EA580C]"
            />
          </div>

          <div className="flex items-center justify-between gap-3 pb-1.5 md:col-span-2 md:justify-end">
            <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-[#334155]">
              <input
                type="checkbox"
                checked={includeHeaves}
                onChange={(e) => setIncludeHeaves(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#EA580C]"
              />
              <span>Heaves</span>
            </label>
            {loading && (
              <span className="font-mono text-[11px] text-[#64748B]">Sync...</span>
            )}
          </div>
        </div>
      </section>

      {error && (
        <div className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] p-4 text-sm text-[#991B1B]">
          {error}
        </div>
      )}

      {/* Table */}
      <section className="overflow-hidden rounded-2xl border border-[#E5E2DC] bg-white shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
        <div className="flex items-center justify-between border-b border-[#E5E2DC] bg-[#F8F7F4] px-4 py-2 text-xs text-[#64748B]">
          <span className="font-mono text-[11px] tabular-nums">
            {data?.items.length ?? 0} of {data?.total_players ?? 0} qualified (≥{minFga} FGA)
          </span>
          <span className="hidden font-mono text-[11px] text-[#94A3B8] sm:inline">
            Click any row to open shot chart
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#E5E2DC] text-[11px] uppercase tracking-wider text-[#64748B]">
                <th className="px-4 py-3 font-semibold">#</th>
                <th className="px-3 py-3 font-semibold">Player</th>
                <th className="px-2 py-3 text-center font-semibold">Team</th>
                <th className="px-2 py-3 text-right font-semibold">GP</th>
                {COLUMNS.map((col) => {
                  const active = sortBy === col.key;
                  return (
                    <th key={col.key} className="px-3 py-3 text-right font-semibold">
                      <button
                        type="button"
                        onClick={() => toggleSort(col.key)}
                        className={`inline-flex items-center gap-1 uppercase transition-colors hover:text-[#0F172A] ${
                          active ? "text-[#EA580C]" : "text-[#64748B]"
                        }`}
                      >
                        {col.tip ? (
                          <MetricTooltip termKey={col.tip} label={col.label} align="right" />
                        ) : (
                          <span>{col.label}</span>
                        )}
                        {active &&
                          (order === "desc" ? (
                            <ArrowDown className="h-3 w-3" />
                          ) : (
                            <ArrowUp className="h-3 w-3" />
                          ))}
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F2F0EA] font-mono tabular-nums">
              {data && data.items.length === 0 ? (
                <tr>
                  <td
                    colSpan={10}
                    className="px-4 py-10 text-center font-sans text-sm text-[#64748B]"
                  >
                    No qualified players match this filter.
                  </td>
                </tr>
              ) : (
                (data?.items ?? []).map((row) => (
                  <tr
                    key={row.player_id}
                    onClick={() =>
                      router.push(
                        `/?playerId=${row.player_id}&season=${encodeURIComponent(season)}`,
                      )
                    }
                    className="cursor-pointer transition-colors hover:bg-[#F8F7F4]"
                  >
                    <td className="px-4 py-2.5 text-[#94A3B8]">{row.rank}</td>
                    <td className="px-3 py-2.5 font-sans font-semibold text-[#0F172A]">
                      <span className="inline-flex items-center gap-1">
                        <span>{row.player_name}</span>
                        <ArrowUpRight className="h-3 w-3 text-[#94A3B8]" />
                      </span>
                    </td>
                    <td className="px-2 py-2.5">
                      <div className="flex items-center justify-center gap-1.5">
                        <TeamLogo
                          teamId={row.team_id}
                          tricode={row.team_tricode}
                          size="xs"
                        />
                        <span className="text-[11px] font-semibold text-[#475569]">
                          {row.team_tricode}
                        </span>
                      </div>
                    </td>
                    <td className="px-2 py-2.5 text-right text-[#64748B]">{row.games}</td>
                    <td className="px-3 py-2.5 text-right text-[#334155]">
                      {row.fga.toLocaleString()}
                    </td>
                    <td className="px-3 py-2.5 text-right font-semibold text-[#0F172A]">
                      {formatPct(row.actual_fg_pct, 1)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-semibold text-[#1D4ED8]">
                      {formatPct(row.xfg_pct, 1)}
                    </td>
                    <td
                      className={`px-3 py-2.5 text-right font-bold ${deltaColorClass(
                        row.delta_fg_pp,
                      )}`}
                    >
                      {formatSignedPp(row.delta_fg_pp, 1)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-semibold text-[#D97706]">
                      {formatXp(row.avg_xp)}
                    </td>
                    <td
                      className={`px-3 py-2.5 text-right font-bold ${deltaColorClass(
                        row.points_added,
                      )}`}
                    >
                      {formatSignedNum(row.points_added, 1)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
