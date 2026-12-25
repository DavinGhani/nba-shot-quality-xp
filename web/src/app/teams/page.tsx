"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import { ArrowUpRight } from "lucide-react";
import { HalfCourtShotMap, type ShotMapMode } from "@/components/HalfCourtShotMap";
import { KpiCard } from "@/components/KpiCard";
import { useMeta } from "@/components/MetaContext";
import { MetricTooltip } from "@/components/MetricTooltip";
import { ShapExplainerPanel } from "@/components/ShapExplainerPanel";
import { ShotDietChart } from "@/components/ShotDietChart";
import { TeamCombobox } from "@/components/TeamCombobox";
import { TeamLogo } from "@/components/TeamLogo";
import { TeamQuadrantChart } from "@/components/TeamQuadrantChart";
import { getTeamDetail, getTeamsSummary } from "@/lib/api";
import type { HexBinCell } from "@/lib/court";
import {
  deltaColorClass,
  formatPct,
  formatSignedNum,
  formatSignedPp,
  formatXp,
} from "@/lib/format";
import { getTeamBrand } from "@/lib/nbaTeams";
import type {
  CourtShotInput,
  TeamDetailResponse,
  TeamsSummaryResponse,
} from "@/lib/types";

export default function TeamAnalyticsPage() {
  const { meta, season, setSeason } = useMeta();

  const [includeHeaves, setIncludeHeaves] = useState<boolean>(false);
  const [summaryData, setSummaryData] = useState<TeamsSummaryResponse | null>(null);
  const [selectedTeamId, setSelectedTeamId] = useState<number | null>(null);
  const [mode, setMode] = useState<"offense" | "defense">("offense");

  const [detailData, setDetailData] = useState<TeamDetailResponse | null>(null);
  const [loadingSummary, setLoadingSummary] = useState<boolean>(false);
  const [loadingDetail, setLoadingDetail] = useState<boolean>(false);
  const [mapMode, setMapMode] = useState<ShotMapMode>("hexbin");

  const [selectedShotId, setSelectedShotId] = useState<string | null>(null);
  const [activeHex, setActiveHex] = useState<HexBinCell | null>(null);
  const [hexShotIndex, setHexShotIndex] = useState<number>(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoadingSummary(true);
    getTeamsSummary(season, includeHeaves, controller.signal)
      .then((res) => {
        setSummaryData(res);
        setSelectedTeamId((prev) =>
          prev && res.teams.some((t) => t.team_id === prev)
            ? prev
            : (res.teams[0]?.team_id ?? null),
        );
        setLoadingSummary(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setLoadingSummary(false);
      });
    return () => controller.abort();
  }, [season, includeHeaves]);

  useEffect(() => {
    if (selectedTeamId === null) return;
    const controller = new AbortController();
    setLoadingDetail(true);
    getTeamDetail(
      selectedTeamId,
      { season, mode, include_heaves: includeHeaves, shot_limit: 1200 },
      controller.signal,
    )
      .then((res) => {
        setDetailData(res);
        setActiveHex(null);
        setHexShotIndex(0);
        setSelectedShotId(res.shots[0]?.shot_id ?? null);
        setLoadingDetail(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setLoadingDetail(false);
      });
    return () => controller.abort();
  }, [selectedTeamId, season, mode, includeHeaves]);

  const teamOptions = useMemo(() => {
    if (!summaryData) return meta?.teams ?? [];
    return summaryData.teams.map((t) => ({
      team_id: t.team_id,
      tricode: t.team_tricode,
      name: t.team_name,
    }));
  }, [summaryData, meta]);

  const handleSelectShot = (shot: CourtShotInput) => {
    setActiveHex(null);
    setHexShotIndex(0);
    setSelectedShotId(shot.shot_id);
  };

  const handleSelectHex = (cell: HexBinCell) => {
    setActiveHex(cell);
    setHexShotIndex(0);
    if (cell.shots.length > 0) setSelectedShotId(cell.shots[0].shot_id);
  };

  const selectedBrand = getTeamBrand(detailData?.team_tricode);

  return (
    <div className="space-y-5">
      {/* Compact Header */}
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div>
          <p className="font-mono text-[11px] font-bold uppercase tracking-widest text-[#EA580C]">
            Team Analytics · {season}
          </p>
          <h1 className="mt-0.5 text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl">
            Offense, Defense &amp; Shot Diet
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Season"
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

          <span
            title="Public NBA Live CDN excludes closest-defender tracking distance. Defense xP Allowed measures forced shot diet quality (location, shot type, game flow)."
            className="rounded-full border border-[#FED7AA] bg-[#FFF7ED] px-3 py-1 text-[11px] font-medium text-[#9A3412]"
          >
            Defense = Shot Diet Forced (no defender tracking)
          </span>

          <label className="flex cursor-pointer items-center gap-2 rounded-full border border-[#E5E2DC] bg-white px-3 py-1.5 text-xs font-medium text-[#334155]">
            <input
              type="checkbox"
              checked={includeHeaves}
              onChange={(e) => setIncludeHeaves(e.target.checked)}
              className="h-3.5 w-3.5 accent-[#EA580C]"
            />
            <span>Heaves</span>
          </label>
        </div>
      </div>

      {/* 30-Team Logo Quadrant */}
      {loadingSummary && !summaryData ? (
        <div className="rounded-2xl border border-[#E5E2DC] bg-white py-16 text-center font-mono text-xs text-[#64748B]">
          Loading 30 NBA teams...
        </div>
      ) : (
        summaryData && (
          <TeamQuadrantChart
            teams={summaryData.teams}
            leagueAvgXp={summaryData.league_avg_xp}
            selectedTeamId={selectedTeamId}
            onSelectTeam={setSelectedTeamId}
          />
        )
      )}

      {/* Team Drill-Down Control Bar with Official Team Logo Dropdown */}
      {summaryData && (
        <section className="relative flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
          <div
            className="absolute inset-y-0 left-0 w-1.5 rounded-l-2xl"
            style={{ backgroundColor: selectedBrand.primary }}
          />
          <div className="flex w-full flex-wrap items-center gap-3 pl-2 sm:w-auto">
            <div className="w-full sm:w-72">
              <TeamCombobox
                teams={teamOptions}
                selectedTeamId={selectedTeamId}
                onSelect={(tid) => {
                  if (tid !== null) setSelectedTeamId(tid);
                }}
                label=""
                allowAll={false}
              />
            </div>
            {loadingDetail && (
              <span className="font-mono text-[11px] text-[#64748B]">Loading...</span>
            )}
          </div>

          <div
            role="group"
            aria-label="Team view mode"
            className="inline-flex rounded-full border border-[#E5E2DC] bg-[#F2F0EA] p-0.5"
          >
            {(
              [
                { id: "offense", label: "Offense" },
                { id: "defense", label: "Defense Allowed" },
              ] as const
            ).map((tab) => {
              const active = mode === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setMode(tab.id)}
                  className={`relative rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                    active ? "text-[#0F172A]" : "text-[#64748B] hover:text-[#0F172A]"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="team-mode-pill"
                      transition={{ type: "spring", stiffness: 420, damping: 32 }}
                      className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-[#E5E2DC]"
                    />
                  )}
                  <span className="relative z-10">{tab.label}</span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* Selected Team KPIs */}
      {detailData && (
        <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <KpiCard
            label="Offense Avg xP"
            tooltipKey="off_xp"
            value={formatXp(detailData.summary.off_xp)}
            sublabel={`FG ${formatPct(detailData.summary.off_actual_fg_pct)} vs xFG ${formatPct(detailData.summary.off_xfg_pct)}`}
            valueClassName="text-[#D97706]"
            accent="orange"
            delay={0}
          />
          <KpiCard
            label="Defense xP Allowed"
            tooltipKey="def_xp"
            value={formatXp(detailData.summary.def_xp_allowed)}
            sublabel={`Opp FG ${formatPct(detailData.summary.def_actual_fg_allowed)} vs xFG ${formatPct(detailData.summary.def_xfg_allowed)}`}
            valueClassName="text-[#1D4ED8]"
            accent="navy"
            delay={0.04}
          />
          <KpiCard
            label="Net xP Diff"
            tooltipKey="net_xp"
            value={formatSignedNum(detailData.summary.net_xp_diff, 4)}
            sublabel="Off xP − Def Allowed"
            valueClassName={deltaColorClass(detailData.summary.net_xp_diff)}
            accent={detailData.summary.net_xp_diff >= 0 ? "emerald" : "crimson"}
            delay={0.08}
          />
          <KpiCard
            label={mode === "offense" ? "Offense Pts Added" : "Defense Pts Saved"}
            tooltipKey={mode === "offense" ? "points_added" : "pts_saved"}
            value={formatSignedNum(
              mode === "offense"
                ? detailData.summary.off_pts_added
                : detailData.summary.def_pts_saved,
              1,
            )}
            sublabel={`${detailData.summary.games} GP · ${detailData.total_shots_in_mode.toLocaleString()} FGA`}
            valueClassName={deltaColorClass(
              mode === "offense"
                ? detailData.summary.off_pts_added
                : detailData.summary.def_pts_saved,
            )}
            accent="slate"
            delay={0.12}
          />
        </section>
      )}

      {/* Shot Diet + Team Shot Map + SHAP */}
      {detailData && (
        <>
          <ShotDietChart
            items={detailData.shot_diet}
            teamId={detailData.team_id}
            teamTricode={detailData.team_tricode}
            mode={detailData.mode}
          />

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <HalfCourtShotMap
                shots={detailData.shots}
                mode={mapMode}
                onModeChange={(next) => {
                  setMapMode(next);
                  if (next === "scatter") setActiveHex(null);
                }}
                teamId={detailData.team_id}
                teamTricode={detailData.team_tricode}
                selectedShotId={selectedShotId}
                selectedHexKey={activeHex?.key ?? null}
                onSelectShot={handleSelectShot}
                onSelectHex={handleSelectHex}
                title={`${detailData.team_name} · ${season}`}
                contextBadge={
                  detailData.mode === "defense"
                    ? { label: `Opponent Shots vs. ${detailData.team_tricode}`, tone: "defense" }
                    : { label: `${detailData.team_tricode} Offense`, tone: "offense" }
                }
                subtitle={`Latest ${detailData.shots.length.toLocaleString()} of ${detailData.total_shots_in_mode.toLocaleString()} FGA`}
              />
            </div>
            <div className="lg:col-span-5">
              <ShapExplainerPanel
                shotId={selectedShotId}
                activeHex={activeHex}
                hexShotIndex={hexShotIndex}
                onHexShotIndexChange={(idx) => {
                  setHexShotIndex(idx);
                  if (activeHex?.shots[idx]) setSelectedShotId(activeHex.shots[idx].shot_id);
                }}
              />
            </div>
          </div>

          {/* Player Drill-Down */}
          <section className="rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
            <div className="mb-3 flex items-center gap-2">
              <TeamLogo
                teamId={detailData.team_id}
                tricode={detailData.team_tricode}
                size="sm"
              />
              <h3 className="text-sm font-bold tracking-tight text-[#0F172A]">
                {detailData.mode === "offense"
                  ? `${detailData.team_name} Roster Splits (${season})`
                  : `Top Opposing Shooters vs. ${detailData.team_name} (${season})`}
              </h3>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#E5E2DC] text-[11px] uppercase tracking-wider text-[#64748B]">
                    <th className="py-2.5 pr-4 font-semibold">Player</th>
                    <th className="px-2 py-2.5 text-center font-semibold">Team</th>
                    <th className="px-2 py-2.5 text-right font-semibold">GP</th>
                    <th className="px-2 py-2.5 text-right font-semibold">FGA</th>
                    <th className="px-2 py-2.5 text-right font-semibold">FG%</th>
                    <th className="px-2 py-2.5 text-right font-semibold">
                      <MetricTooltip termKey="xfg" label="xFG%" align="right" />
                    </th>
                    <th className="px-2 py-2.5 text-right font-semibold">
                      <MetricTooltip termKey="delta_pp" label="Delta" align="right" />
                    </th>
                    <th className="px-2 py-2.5 text-right font-semibold">
                      <MetricTooltip termKey="avg_xp" label="Avg xP" align="right" />
                    </th>
                    <th className="py-2.5 pl-2 text-right font-semibold">
                      <MetricTooltip termKey="points_added" label="Pts Added" align="right" />
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F2F0EA] font-mono tabular-nums">
                  {detailData.players.slice(0, 20).map((p) => (
                    <tr
                      key={`${p.player_id}-${p.team_tricode}`}
                      className="transition-colors hover:bg-[#F8F7F4]"
                    >
                      <td className="py-2.5 pr-4 font-sans font-semibold text-[#0F172A]">
                        <Link
                          href={`/?playerId=${p.player_id}&season=${encodeURIComponent(season)}`}
                          className="inline-flex items-center gap-1 hover:text-[#EA580C]"
                        >
                          <span>{p.player_name}</span>
                          <ArrowUpRight className="h-3 w-3 text-[#94A3B8]" />
                        </Link>
                      </td>
                      <td className="px-2 py-2.5 text-center text-[#64748B]">
                        {p.team_tricode}
                      </td>
                      <td className="px-2 py-2.5 text-right text-[#64748B]">{p.games}</td>
                      <td className="px-2 py-2.5 text-right text-[#334155]">{p.fga}</td>
                      <td className="px-2 py-2.5 text-right font-semibold text-[#0F172A]">
                        {formatPct(p.actual_fg_pct)}
                      </td>
                      <td className="px-2 py-2.5 text-right font-semibold text-[#1D4ED8]">
                        {formatPct(p.xfg_pct)}
                      </td>
                      <td
                        className={`px-2 py-2.5 text-right font-bold ${deltaColorClass(
                          p.delta_fg_pp,
                        )}`}
                      >
                        {formatSignedPp(p.delta_fg_pp)}
                      </td>
                      <td className="px-2 py-2.5 text-right font-semibold text-[#D97706]">
                        {formatXp(p.avg_xp)}
                      </td>
                      <td
                        className={`py-2.5 pl-2 text-right font-bold ${deltaColorClass(
                          p.points_added,
                        )}`}
                      >
                        {formatSignedNum(p.points_added, 1)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
