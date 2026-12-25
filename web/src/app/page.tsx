"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { motion } from "framer-motion";
import { RotateCcw } from "lucide-react";
import { HalfCourtShotMap, type ShotMapMode } from "@/components/HalfCourtShotMap";
import { KpiCard } from "@/components/KpiCard";
import { useMeta } from "@/components/MetaContext";
import { MetricTooltip } from "@/components/MetricTooltip";
import { PlayerAvatar } from "@/components/PlayerAvatar";
import { PlayerCombobox } from "@/components/PlayerCombobox";
import { ShapExplainerPanel } from "@/components/ShapExplainerPanel";
import { TeamCombobox } from "@/components/TeamCombobox";
import { TeamLogo } from "@/components/TeamLogo";
import { getLeaderboards, getPlayerShots } from "@/lib/api";
import type { HexBinCell } from "@/lib/court";
import {
  deltaColorClass,
  formatActionLabel,
  formatPct,
  formatSignedNum,
  formatSignedPp,
  formatXp,
} from "@/lib/format";
import { getTeamBrand } from "@/lib/nbaTeams";
import type { CourtShotInput, PlayerShotsResponse } from "@/lib/types";

function PlayerExplorerContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlPlayerId = searchParams.get("playerId");
  const urlSeason = searchParams.get("season");

  const { meta, season, setSeason } = useMeta();

  const [selectedTeamId, setSelectedTeamId] = useState<number | null>(null);
  const [selectedPlayerId, setSelectedPlayerId] = useState<number | null>(
    urlPlayerId && /^\d+$/.test(urlPlayerId) ? Number(urlPlayerId) : null,
  );
  const [dateFrom, setDateFrom] = useState<string>("");
  const [dateTo, setDateTo] = useState<string>("");
  const [period, setPeriod] = useState<string>("");
  const [shotZone, setShotZone] = useState<string>("");
  const [shotFamily, setShotFamily] = useState<string>("");
  const [includeHeaves, setIncludeHeaves] = useState<boolean>(false);
  const [clutchOnly, setClutchOnly] = useState<boolean>(false);

  const [mapMode, setMapMode] = useState<ShotMapMode>("scatter");
  const [data, setData] = useState<PlayerShotsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedShotId, setSelectedShotId] = useState<string | null>(null);
  const [activeHex, setActiveHex] = useState<HexBinCell | null>(null);
  const [hexShotIndex, setHexShotIndex] = useState<number>(0);

  // Sync ?season= & ?playerId= from Leaderboards or Team Drill-Down links
  useEffect(() => {
    if (urlSeason && urlSeason !== season) {
      setSeason(urlSeason);
    }
    if (urlPlayerId && /^\d+$/.test(urlPlayerId)) {
      setSelectedPlayerId(Number(urlPlayerId));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlPlayerId, urlSeason]);

  // Filter roster list by selected team when a team is chosen
  const availablePlayers = useMemo(() => {
    const all = meta?.players ?? [];
    if (selectedTeamId === null) return all;
    return all.filter((p) => p.team_id === selectedTeamId);
  }, [meta, selectedTeamId]);

  // Keep player valid when switching seasons (e.g. a 2026-27 rookie -> switch to 2023-24)
  useEffect(() => {
    if (!meta || meta.active_season !== season) return;

    const inSeason =
      selectedPlayerId !== null &&
      meta.players.some((p) => p.player_id === selectedPlayerId);

    if (inSeason) {
      const matched = meta.players.find((p) => p.player_id === selectedPlayerId);
      if (matched && selectedTeamId === null) {
        setSelectedTeamId(matched.team_id);
      }
      return;
    }

    // If user picked a specific team, select that team's #1 FGA player in the new season
    if (selectedTeamId !== null) {
      const teamPlayers = meta.players.filter((p) => p.team_id === selectedTeamId);
      if (teamPlayers.length > 0) {
        setSelectedPlayerId(teamPlayers[0].player_id);
        return;
      }
    }

    // Default to #1 Points Added leader in the active season
    const controller = new AbortController();
    getLeaderboards({ season, min_fga: 100, sort_by: "points_added", limit: 1 }, controller.signal)
      .then((res) => {
        if (res.items.length > 0) {
          setSelectedPlayerId(res.items[0].player_id);
          setSelectedTeamId(res.items[0].team_id);
        } else if (meta.players.length > 0) {
          setSelectedPlayerId(meta.players[0].player_id);
          setSelectedTeamId(meta.players[0].team_id);
        }
      })
      .catch(() => {
        if (meta.players.length > 0) {
          setSelectedPlayerId(meta.players[0].player_id);
          setSelectedTeamId(meta.players[0].team_id);
        }
      });
    return () => controller.abort();
  }, [meta, season, selectedPlayerId, selectedTeamId]);

  // Clear date filters when season changes so dates never collide across seasons
  useEffect(() => {
    setDateFrom("");
    setDateTo("");
  }, [season]);

  // Keep URL synced with active player & season for shareable links & browser Back
  useEffect(() => {
    if (selectedPlayerId === null || !season) return;
    const desired = `playerId=${selectedPlayerId}&season=${encodeURIComponent(season)}`;
    const current = `playerId=${urlPlayerId ?? ""}&season=${encodeURIComponent(urlSeason ?? "")}`;
    if (desired !== current) {
      router.replace(`/?${desired}`, { scroll: false });
    }
  }, [selectedPlayerId, season, urlPlayerId, urlSeason, router]);

  // Fetch live shot chart from FastAPI
  useEffect(() => {
    if (selectedPlayerId === null) return;
    if (meta && meta.active_season === season && !meta.players.some((p) => p.player_id === selectedPlayerId)) {
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    getPlayerShots(
      selectedPlayerId,
      {
        season,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        period: period ? Number(period) : undefined,
        shot_zone: shotZone || undefined,
        shot_family: shotFamily || undefined,
        include_heaves: includeHeaves,
        clutch_only: clutchOnly,
      },
      controller.signal,
    )
      .then((res) => {
        setData(res);
        setActiveHex(null);
        setHexShotIndex(0);
        setSelectedShotId(res.shots.length > 0 ? res.shots[0].shot_id : null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Failed to load player data");
        setLoading(false);
      });

    return () => controller.abort();
  }, [selectedPlayerId, season, meta, dateFrom, dateTo, period, shotZone, shotFamily, includeHeaves, clutchOnly]);

  const handleTeamSelect = (teamId: number | null) => {
    setSelectedTeamId(teamId);
    if (teamId !== null && meta) {
      const roster = meta.players.filter((p) => p.team_id === teamId);
      if (roster.length > 0 && !roster.some((p) => p.player_id === selectedPlayerId)) {
        setSelectedPlayerId(roster[0].player_id);
      }
    }
  };

  const handlePlayerSelect = (playerId: number) => {
    setSelectedPlayerId(playerId);
    const p = meta?.players.find((item) => item.player_id === playerId);
    if (p) setSelectedTeamId(p.team_id);
  };

  const handleSelectShot = useCallback((shot: CourtShotInput) => {
    setActiveHex(null);
    setHexShotIndex(0);
    setSelectedShotId(shot.shot_id);
  }, []);

  const handleSelectHex = useCallback((cell: HexBinCell) => {
    setActiveHex(cell);
    setHexShotIndex(0);
    if (cell.shots.length > 0) {
      setSelectedShotId(cell.shots[0].shot_id);
    }
  }, []);

  const handleHexIndexChange = useCallback(
    (nextIdx: number) => {
      setHexShotIndex(nextIdx);
      if (activeHex && activeHex.shots[nextIdx]) {
        setSelectedShotId(activeHex.shots[nextIdx].shot_id);
      }
    },
    [activeHex],
  );

  const hasActiveFilters = Boolean(
    dateFrom || dateTo || period || shotZone || shotFamily || includeHeaves || clutchOnly,
  );

  const resetFilters = () => {
    setDateFrom("");
    setDateTo("");
    setPeriod("");
    setShotZone("");
    setShotFamily("");
    setIncludeHeaves(false);
    setClutchOnly(false);
  };

  const brand = getTeamBrand(data?.team_tricode);

  return (
    <div className="space-y-5">
      {/* Structured 3-Step Selector: Season -> Team -> Player */}
      <section
        aria-label="Season, team, and player selection"
        className="rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]"
      >
        <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
          <div className="md:col-span-2">
            <label className="block">
              <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                1. Season
              </span>
              <select
                value={season}
                onChange={(e) => setSeason(e.target.value)}
                className="w-full rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-3 py-2 font-mono text-sm font-bold text-[#0F172A] transition-colors hover:border-[#CBD5E1] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
              >
                {(meta?.seasons ?? [season]).map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="md:col-span-5">
            <TeamCombobox
              teams={meta?.teams ?? []}
              selectedTeamId={selectedTeamId}
              onSelect={handleTeamSelect}
              label="2. Team"
              allowAll
              allLabel="All 30 NBA Teams"
            />
          </div>

          <div className="md:col-span-5">
            <PlayerCombobox
              players={availablePlayers}
              selectedPlayerId={selectedPlayerId}
              onSelect={handlePlayerSelect}
              label={`3. Player${selectedTeamId ? ` (${availablePlayers.length})` : ""}`}
              placeholder="Select player..."
            />
          </div>
        </div>
      </section>

      {/* NBA Broadcast Player Hero Banner */}
      <motion.section
        key={`${data?.player_id ?? "loading"}-${season}`}
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.24 }}
        className="relative overflow-hidden rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)] sm:p-5"
      >
        <div
          className="absolute inset-y-0 left-0 w-1.5"
          style={{
            background: `linear-gradient(180deg, ${brand.primary}, ${brand.secondary})`,
          }}
        />

        <div className="relative flex flex-wrap items-center justify-between gap-4 pl-2">
          <div className="flex items-center gap-4">
            {data ? (
              <PlayerAvatar
                playerId={data.player_id}
                playerName={data.player_name}
                teamTricode={data.team_tricode}
                size="lg"
              />
            ) : (
              <div className="h-16 w-16 animate-pulse rounded-full bg-[#F2F0EA]" />
            )}

            <div>
              <div className="flex flex-wrap items-center gap-2">
                {data && (
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-0.5 font-mono text-[11px] font-bold text-[#0F172A]">
                    <TeamLogo
                      teamId={data.team_id}
                      tricode={data.team_tricode}
                      size="xs"
                    />
                    <span>{data.team_tricode}</span>
                  </span>
                )}
                <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                  {season} Season
                </span>
                {data && !data.include_heaves && data.heaves_excluded_count > 0 && (
                  <span className="rounded-full bg-[#FFFBEB] px-2 py-0.5 font-mono text-[11px] font-medium text-[#B45309] ring-1 ring-[#FDE68A]">
                    {data.heaves_excluded_count} heave excl.
                  </span>
                )}
              </div>
              <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl">
                {data ? data.player_name : "Loading..."}
              </h1>
            </div>
          </div>

          {data && (
            <div className="hidden opacity-90 sm:block">
              <TeamLogo
                teamId={data.team_id}
                tricode={data.team_tricode}
                size="lg"
                className="h-14 w-14"
              />
            </div>
          )}
        </div>
      </motion.section>

      {/* Secondary Shot Filters */}
      <section
        aria-label="Shot filters"
        className="rounded-2xl border border-[#E5E2DC] bg-white px-4 py-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
      >
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
          <label className="block">
            <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              From
            </span>
            <input
              type="date"
              value={dateFrom}
              min={meta?.min_game_date ?? undefined}
              max={meta?.max_game_date ?? undefined}
              onChange={(e) => setDateFrom(e.target.value)}
              className="w-full rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-1.5 font-mono text-xs text-[#0F172A] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
            />
          </label>

          <label className="block">
            <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              To
            </span>
            <input
              type="date"
              value={dateTo}
              min={meta?.min_game_date ?? undefined}
              max={meta?.max_game_date ?? undefined}
              onChange={(e) => setDateTo(e.target.value)}
              className="w-full rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-1.5 font-mono text-xs text-[#0F172A] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
            />
          </label>

          <label className="block">
            <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Quarter
            </span>
            <select
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
              className="w-full rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
            >
              <option value="">All</option>
              <option value="1">Q1</option>
              <option value="2">Q2</option>
              <option value="3">Q3</option>
              <option value="4">Q4</option>
              <option value="5">OT1</option>
              <option value="6">OT2</option>
            </select>
          </label>

          <label className="block">
            <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Zone
            </span>
            <select
              value={shotZone}
              onChange={(e) => setShotZone(e.target.value)}
              className="w-full rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
            >
              <option value="">All Zones</option>
              {(meta?.shot_zones ?? []).map((z) => (
                <option key={z} value={z}>
                  {z}
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Shot Type
            </span>
            <select
              value={shotFamily}
              onChange={(e) => setShotFamily(e.target.value)}
              className="w-full rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
            >
              <option value="">All Types</option>
              {(meta?.shot_families ?? []).map((f) => (
                <option key={f} value={f}>
                  {formatActionLabel(f.replace(/_/g, " "))}
                </option>
              ))}
            </select>
          </label>

          <div className="col-span-2 flex flex-wrap items-end justify-between gap-2 sm:col-span-3 lg:col-span-5 lg:border-t lg:border-[#F2F0EA] lg:pt-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <label
                title="Final 2 minutes of Q4 or Overtime"
                className={`flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
                  clutchOnly
                    ? "border-[#EA580C] bg-[#FFF7ED] text-[#C2410C]"
                    : "border-[#E5E2DC] bg-[#F8F7F4] text-[#334155] hover:border-[#CBD5E1]"
                }`}
              >
                <input
                  type="checkbox"
                  checked={clutchOnly}
                  onChange={(e) => setClutchOnly(e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#EA580C]"
                />
                <span>Clutch ≤2m (Q4/OT)</span>
              </label>

              <label
                title="Include quarter-end Backcourt or ≥36ft ≤3s heaves"
                className={`flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
                  includeHeaves
                    ? "border-[#D97706] bg-[#FFFBEB] text-[#B45309]"
                    : "border-[#E5E2DC] bg-[#F8F7F4] text-[#334155] hover:border-[#CBD5E1]"
                }`}
              >
                <input
                  type="checkbox"
                  checked={includeHeaves}
                  onChange={(e) => setIncludeHeaves(e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#EA580C]"
                />
                <span>Include Heaves</span>
              </label>
            </div>

            {hasActiveFilters && (
              <button
                type="button"
                onClick={resetFilters}
                aria-label="Reset filters"
                className="flex items-center gap-1 rounded-full bg-[#0F172A] px-3 py-1 text-xs font-semibold text-white hover:bg-[#1E293B]"
              >
                <RotateCcw className="h-3 w-3" />
                <span>Reset Filters</span>
              </button>
            )}
          </div>
        </div>
      </section>

      {error && (
        <div className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] p-3 text-sm text-[#991B1B]">
          {error}
        </div>
      )}

      {/* 5 Animated KPI Stat Tiles */}
      {data && (
        <section
          aria-label="Player KPIs"
          className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5"
        >
          <KpiCard
            label="FGA"
            tooltipKey="fga"
            value={data.summary.fga.toLocaleString()}
            sublabel={`Volume · ${data.summary.fgm} FGM · ${data.summary.three_pt_fgm}/${data.summary.three_pt_fga} 3PT`}
            accent="slate"
            delay={0}
          />
          <KpiCard
            label="Actual FG%"
            tooltipKey="actual_fg"
            value={formatPct(data.summary.actual_fg_pct, 1)}
            sublabel="Observed Makes"
            accent="slate"
            delay={0.04}
          />
          <KpiCard
            label="Expected xFG%"
            tooltipKey="xfg"
            value={formatPct(data.summary.xfg_pct, 1)}
            sublabel="Shot Selection"
            valueClassName="text-[#1D4ED8]"
            accent="navy"
            delay={0.08}
          />
          <KpiCard
            label="Shot Making Δ"
            tooltipKey="delta_pp"
            value={formatSignedPp(data.summary.delta_fg_pp, 1)}
            sublabel="Shot Making (FG% − xFG%)"
            valueClassName={deltaColorClass(data.summary.delta_fg_pp)}
            accent={data.summary.delta_fg_pp >= 0 ? "emerald" : "crimson"}
            delay={0.12}
          />
          <KpiCard
            label="Points Added"
            tooltipKey="points_added"
            value={formatSignedNum(data.summary.points_added, 1)}
            sublabel={`Total Value · Avg xP ${formatXp(data.summary.avg_xp)}`}
            valueClassName={deltaColorClass(data.summary.points_added)}
            accent="orange"
            delay={0.16}
          />
        </section>
      )}

      {/* Primary Visual Stage: Hardwood Shot Map + SHAP Attribution */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <HalfCourtShotMap
            shots={data?.shots ?? []}
            mode={mapMode}
            onModeChange={(next) => {
              setMapMode(next);
              if (next === "scatter") setActiveHex(null);
            }}
            selectedShotId={selectedShotId}
            selectedHexKey={activeHex?.key ?? null}
            onSelectShot={handleSelectShot}
            onSelectHex={handleSelectHex}
            teamId={data?.team_id ?? null}
            teamTricode={data?.team_tricode ?? null}
            title={
              data
                ? `${data.player_name} · ${season} Shot Chart`
                : "Hardwood Shot Chart"
            }
            subtitle={loading ? "Updating..." : undefined}
          />
        </div>

        <div className="lg:col-span-5">
          <div className="lg:sticky lg:top-20">
            <ShapExplainerPanel
              shotId={selectedShotId}
              activeHex={activeHex}
              hexShotIndex={hexShotIndex}
              onHexShotIndexChange={handleHexIndexChange}
            />
          </div>
        </div>
      </div>

      {/* Zone Splits Table */}
      {data && data.zone_breakdown.length > 0 && (
        <section className="rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="text-sm font-bold tracking-tight text-[#0F172A]">
              Zone Splits
            </h2>
            <span className="font-mono text-[11px] text-[#94A3B8]">
              Click row to filter court
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#E5E2DC] text-[11px] uppercase tracking-wider text-[#64748B]">
                  <th className="py-2.5 pr-4 font-semibold">Zone</th>
                  <th className="px-3 py-2.5 text-right font-semibold">FGA</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Share</th>
                  <th className="px-3 py-2.5 text-right font-semibold">FG%</th>
                  <th className="px-3 py-2.5 text-right font-semibold">
                    <MetricTooltip termKey="xfg" label="xFG%" align="right" />
                  </th>
                  <th className="px-3 py-2.5 text-right font-semibold">
                    <MetricTooltip termKey="delta_pp" label="Delta" align="right" />
                  </th>
                  <th className="px-3 py-2.5 text-right font-semibold">
                    <MetricTooltip termKey="avg_xp" label="Avg xP" align="right" />
                  </th>
                  <th className="py-2.5 pl-3 text-right font-semibold">
                    <MetricTooltip termKey="points_added" label="Pts Added" align="right" />
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F2F0EA] font-mono tabular-nums">
                {data.zone_breakdown.map((z) => {
                  const isFiltered = shotZone === z.shot_zone;
                  return (
                    <tr
                      key={z.shot_zone}
                      onClick={() =>
                        setShotZone((prev) => (prev === z.shot_zone ? "" : z.shot_zone))
                      }
                      className={`cursor-pointer transition-colors ${
                        isFiltered ? "bg-[#EFF6FF]" : "hover:bg-[#F8F7F4]"
                      }`}
                    >
                      <td className="py-2.5 pr-4 font-sans font-semibold text-[#0F172A]">
                        {z.shot_zone}
                      </td>
                      <td className="px-3 py-2.5 text-right text-[#334155]">
                        {z.fga.toLocaleString()}
                      </td>
                      <td className="px-3 py-2.5 text-right text-[#64748B]">
                        {formatPct(z.fga_share_pct)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-semibold text-[#0F172A]">
                        {formatPct(z.actual_fg_pct)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-semibold text-[#1D4ED8]">
                        {formatPct(z.xfg_pct)}
                      </td>
                      <td
                        className={`px-3 py-2.5 text-right font-bold ${deltaColorClass(
                          z.delta_fg_pp,
                        )}`}
                      >
                        {formatSignedPp(z.delta_fg_pp)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-semibold text-[#D97706]">
                        {formatXp(z.avg_xp)}
                      </td>
                      <td
                        className={`py-2.5 pl-3 text-right font-bold ${deltaColorClass(
                          z.points_added,
                        )}`}
                      >
                        {formatSignedNum(z.points_added, 1)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

export default function PlayerExplorerPage() {
  return (
    <Suspense
      fallback={
        <div className="py-20 text-center font-mono text-xs text-[#64748B]">
          Loading Explorer...
        </div>
      }
    >
      <PlayerExplorerContent />
    </Suspense>
  );
}
