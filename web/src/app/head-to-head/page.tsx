"use client";

import React, { useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import { HalfCourtShotMap, type ShotMapMode } from "@/components/HalfCourtShotMap";
import { useMeta } from "@/components/MetaContext";
import { MetricTooltip } from "@/components/MetricTooltip";
import { PlayerAvatar } from "@/components/PlayerAvatar";
import { PlayerCombobox } from "@/components/PlayerCombobox";
import { ShapExplainerPanel } from "@/components/ShapExplainerPanel";
import { TeamCombobox } from "@/components/TeamCombobox";
import { TeamLogo } from "@/components/TeamLogo";
import { getLeaderboards, getMeta, getPlayerShots } from "@/lib/api";
import type { HexBinCell } from "@/lib/court";
import {
  deltaColorClass,
  formatPct,
  formatSignedNum,
  formatSignedPp,
  formatXp,
} from "@/lib/format";
import type {
  CourtShotInput,
  MetaResponse,
  PlayerShotsResponse,
  ZoneSummaryItem,
} from "@/lib/types";

export default function HeadToHeadPage() {
  const { meta: globalMeta, season: globalSeason } = useMeta();

  // Independent Season -> Team -> Player controls for Side A & Side B
  const [seasonA, setSeasonA] = useState<string>(globalSeason || "2026-27");
  const [seasonB, setSeasonB] = useState<string>(globalSeason || "2026-27");
  const [metaA, setMetaA] = useState<MetaResponse | null>(null);
  const [metaB, setMetaB] = useState<MetaResponse | null>(null);

  const [teamAId, setTeamAId] = useState<number | null>(null);
  const [teamBId, setTeamBId] = useState<number | null>(null);
  const [playerAId, setPlayerAId] = useState<number | null>(null);
  const [playerBId, setPlayerBId] = useState<number | null>(null);

  const [mapMode, setMapMode] = useState<ShotMapMode>("scatter");
  const [includeHeaves, setIncludeHeaves] = useState<boolean>(false);

  const [dataA, setDataA] = useState<PlayerShotsResponse | null>(null);
  const [dataB, setDataB] = useState<PlayerShotsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  const [selectedShotId, setSelectedShotId] = useState<string | null>(null);
  const [activeHex, setActiveHex] = useState<HexBinCell | null>(null);
  const [hexShotIndex, setHexShotIndex] = useState<number>(0);

  // Load metadata for Side A season
  useEffect(() => {
    const controller = new AbortController();
    getMeta(seasonA, controller.signal)
      .then((res) => setMetaA(res))
      .catch(() => {});
    return () => controller.abort();
  }, [seasonA]);

  // Load metadata for Side B season
  useEffect(() => {
    const controller = new AbortController();
    getMeta(seasonB, controller.signal)
      .then((res) => setMetaB(res))
      .catch(() => {});
    return () => controller.abort();
  }, [seasonB]);

  const playersA = useMemo(() => {
    const all = metaA?.players ?? [];
    return teamAId === null ? all : all.filter((p) => p.team_id === teamAId);
  }, [metaA, teamAId]);

  const playersB = useMemo(() => {
    const all = metaB?.players ?? [];
    return teamBId === null ? all : all.filter((p) => p.team_id === teamBId);
  }, [metaB, teamBId]);

  // Resolve valid Side A player when seasonA loads or changes
  useEffect(() => {
    if (!metaA || metaA.active_season !== seasonA) return;
    if (playerAId !== null && metaA.players.some((p) => p.player_id === playerAId)) {
      const found = metaA.players.find((p) => p.player_id === playerAId);
      if (found && teamAId === null) setTeamAId(found.team_id);
      return;
    }
    if (teamAId !== null) {
      const roster = metaA.players.filter((p) => p.team_id === teamAId);
      if (roster.length > 0) {
        setPlayerAId(roster[0].player_id);
        return;
      }
    }
    const controller = new AbortController();
    getLeaderboards({ season: seasonA, min_fga: 100, sort_by: "points_added", limit: 1 }, controller.signal)
      .then((res) => {
        if (res.items.length > 0) {
          setPlayerAId(res.items[0].player_id);
          setTeamAId(res.items[0].team_id);
        } else if (metaA.players.length > 0) {
          setPlayerAId(metaA.players[0].player_id);
          setTeamAId(metaA.players[0].team_id);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [metaA, seasonA, playerAId, teamAId]);

  // Resolve valid Side B player when seasonB loads or changes
  useEffect(() => {
    if (!metaB || metaB.active_season !== seasonB) return;
    if (playerBId !== null && metaB.players.some((p) => p.player_id === playerBId)) {
      const found = metaB.players.find((p) => p.player_id === playerBId);
      if (found && teamBId === null) setTeamBId(found.team_id);
      return;
    }
    if (teamBId !== null) {
      const roster = metaB.players.filter((p) => p.team_id === teamBId);
      if (roster.length > 0) {
        setPlayerBId(roster[0].player_id);
        return;
      }
    }
    const controller = new AbortController();
    getLeaderboards({ season: seasonB, min_fga: 100, sort_by: "points_added", limit: 2 }, controller.signal)
      .then((res) => {
        const pick = res.items[1] ?? res.items[0];
        if (pick) {
          setPlayerBId(pick.player_id);
          setTeamBId(pick.team_id);
        } else if (metaB.players.length > 1) {
          setPlayerBId(metaB.players[1].player_id);
          setTeamBId(metaB.players[1].team_id);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [metaB, seasonB, playerBId, teamBId]);

  // Fetch both players' shots in parallel (supporting cross-season comparisons!)
  useEffect(() => {
    if (playerAId === null || playerBId === null) return;
    if (metaA && !metaA.players.some((p) => p.player_id === playerAId)) return;
    if (metaB && !metaB.players.some((p) => p.player_id === playerBId)) return;

    const controller = new AbortController();
    setLoading(true);
    Promise.all([
      getPlayerShots(playerAId, { season: seasonA, include_heaves: includeHeaves }, controller.signal),
      getPlayerShots(playerBId, { season: seasonB, include_heaves: includeHeaves }, controller.signal),
    ])
      .then(([resA, resB]) => {
        setDataA(resA);
        setDataB(resB);
        setActiveHex(null);
        setHexShotIndex(0);
        setSelectedShotId(resA.shots[0]?.shot_id ?? resB.shots[0]?.shot_id ?? null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setLoading(false);
      });
    return () => controller.abort();
  }, [playerAId, playerBId, seasonA, seasonB, metaA, metaB, includeHeaves]);

  const allSeasons = globalMeta?.seasons ?? metaA?.seasons ?? ["2026-27"];

  const metricRows = useMemo(() => {
    if (!dataA || !dataB) return [];
    const a = dataA.summary;
    const b = dataB.summary;
    return [
      { label: "FGA", tip: "fga", valA: a.fga.toLocaleString(), valB: b.fga.toLocaleString(), numA: a.fga, numB: b.fga },
      { label: "Actual FG%", tip: "actual_fg", valA: formatPct(a.actual_fg_pct, 1), valB: formatPct(b.actual_fg_pct, 1), numA: a.actual_fg_pct, numB: b.actual_fg_pct },
      { label: "Expected xFG%", tip: "xfg", valA: formatPct(a.xfg_pct, 1), valB: formatPct(b.xfg_pct, 1), numA: a.xfg_pct, numB: b.xfg_pct },
      { label: "Shot Making Δ", tip: "delta_pp", valA: formatSignedPp(a.delta_fg_pp, 1), valB: formatSignedPp(b.delta_fg_pp, 1), numA: a.delta_fg_pp, numB: b.delta_fg_pp },
      { label: "Avg xP", tip: "avg_xp", valA: formatXp(a.avg_xp), valB: formatXp(b.avg_xp), numA: a.avg_xp, numB: b.avg_xp },
      { label: "Points Added", tip: "points_added", valA: formatSignedNum(a.points_added, 1), valB: formatSignedNum(b.points_added, 1), numA: a.points_added, numB: b.points_added },
    ];
  }, [dataA, dataB]);

  const zoneComparison = useMemo(() => {
    if (!dataA || !dataB) return [];
    const mapA = new Map<string, ZoneSummaryItem>(
      dataA.zone_breakdown.map((z) => [z.shot_zone, z]),
    );
    const mapB = new Map<string, ZoneSummaryItem>(
      dataB.zone_breakdown.map((z) => [z.shot_zone, z]),
    );
    const order = [
      "Restricted Area",
      "In The Paint (Non-RA)",
      "Mid-Range",
      "Left Corner 3",
      "Right Corner 3",
      "Above the Break 3",
    ];
    const allZones = new Set([...mapA.keys(), ...mapB.keys()]);
    const sorted = [
      ...order.filter((z) => allZones.has(z)),
      ...Array.from(allZones).filter((z) => !order.includes(z)),
    ];
    return sorted.map((zone) => ({
      zone,
      a: mapA.get(zone) ?? null,
      b: mapB.get(zone) ?? null,
    }));
  }, [dataA, dataB]);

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

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-[11px] font-bold uppercase tracking-widest text-[#EA580C]">
            Head-to-Head · Cross-Season Supported
          </p>
          <h1 className="mt-0.5 text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl">
            Player Matchup
          </h1>
        </div>

        <div className="flex items-center gap-2">
          <div
            role="group"
            aria-label="Synchronized map mode"
            className="inline-flex rounded-full border border-[#E5E2DC] bg-[#F2F0EA] p-0.5"
          >
            {(["scatter", "hexbin"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setMapMode(tab)}
                className={`relative rounded-full px-3 py-1 text-xs font-semibold capitalize ${
                  mapMode === tab ? "text-[#0F172A]" : "text-[#64748B] hover:text-[#0F172A]"
                }`}
              >
                {mapMode === tab && (
                  <motion.span
                    layoutId="h2h-mode-pill"
                    transition={{ type: "spring", stiffness: 420, damping: 32 }}
                    className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-[#E5E2DC]"
                  />
                )}
                <span className="relative z-10">{tab}</span>
              </button>
            ))}
          </div>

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

      {/* Structured Side-by-Side Selectors: Season -> Team -> Player */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-11">
        {/* Player A Card */}
        <div className="space-y-2.5 rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)] lg:col-span-5">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#1D4ED8]">
              Side A
            </span>
            <select
              aria-label="Side A Season"
              value={seasonA}
              onChange={(e) => setSeasonA(e.target.value)}
              className="rounded-full border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-0.5 font-mono text-xs font-bold text-[#0F172A] focus:border-[#1D4ED8] focus:outline-none"
            >
              {allSeasons.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
          <TeamCombobox
            teams={metaA?.teams ?? []}
            selectedTeamId={teamAId}
            onSelect={(tid) => {
              setTeamAId(tid);
              if (tid !== null && metaA) {
                const roster = metaA.players.filter((p) => p.team_id === tid);
                if (roster.length > 0 && !roster.some((p) => p.player_id === playerAId)) {
                  setPlayerAId(roster[0].player_id);
                }
              }
            }}
            label="Team A"
            allowAll
            allLabel="All Teams"
          />
          <PlayerCombobox
            players={playersA}
            selectedPlayerId={playerAId}
            onSelect={(pid) => {
              setPlayerAId(pid);
              const p = metaA?.players.find((item) => item.player_id === pid);
              if (p) setTeamAId(p.team_id);
            }}
            label="Player A"
          />
        </div>

        {/* VS Divider */}
        <div className="flex items-center justify-center lg:col-span-1">
          <span className="rounded-full bg-[#0F172A] px-3 py-1.5 font-mono text-xs font-extrabold text-white shadow-sm">
            VS
          </span>
        </div>

        {/* Player B Card */}
        <div className="space-y-2.5 rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)] lg:col-span-5">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#EA580C]">
              Side B
            </span>
            <select
              aria-label="Side B Season"
              value={seasonB}
              onChange={(e) => setSeasonB(e.target.value)}
              className="rounded-full border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-0.5 font-mono text-xs font-bold text-[#0F172A] focus:border-[#EA580C] focus:outline-none"
            >
              {allSeasons.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
          <TeamCombobox
            teams={metaB?.teams ?? []}
            selectedTeamId={teamBId}
            onSelect={(tid) => {
              setTeamBId(tid);
              if (tid !== null && metaB) {
                const roster = metaB.players.filter((p) => p.team_id === tid);
                if (roster.length > 0 && !roster.some((p) => p.player_id === playerBId)) {
                  setPlayerBId(roster[0].player_id);
                }
              }
            }}
            label="Team B"
            allowAll
            allLabel="All Teams"
          />
          <PlayerCombobox
            players={playersB}
            selectedPlayerId={playerBId}
            onSelect={(pid) => {
              setPlayerBId(pid);
              const p = metaB?.players.find((item) => item.player_id === pid);
              if (p) setTeamBId(p.team_id);
            }}
            label="Player B"
          />
        </div>
      </section>

      {loading && (
        <div className="py-2 text-center font-mono text-xs text-[#64748B]">
          Loading matchup...
        </div>
      )}

      {/* Tale of the Tape KPI Comparison */}
      {dataA && dataB && (
        <motion.section
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          className="overflow-hidden rounded-2xl border border-[#E5E2DC] bg-white shadow-[0_1px_3px_rgba(15,23,42,0.04)]"
        >
          <div className="grid grid-cols-3 items-center border-b border-[#E5E2DC] bg-[#F8F7F4] px-4 py-3">
            <div className="flex items-center gap-2.5">
              <PlayerAvatar
                playerId={dataA.player_id}
                playerName={dataA.player_name}
                teamTricode={dataA.team_tricode}
                size="sm"
              />
              <div className="min-w-0">
                <div className="truncate text-sm font-bold text-[#0F172A]">
                  {dataA.player_name}
                </div>
                <div className="flex items-center gap-1.5 font-mono text-[11px] text-[#64748B]">
                  <TeamLogo teamId={dataA.team_id} tricode={dataA.team_tricode} size="xs" />
                  <span>
                    {dataA.team_tricode} · {dataA.season}
                  </span>
                </div>
              </div>
            </div>

            <div className="text-center font-mono text-[11px] font-bold uppercase tracking-widest text-[#94A3B8]">
              Tale of the Tape
            </div>

            <div className="flex items-center justify-end gap-2.5 text-right">
              <div className="min-w-0">
                <div className="truncate text-sm font-bold text-[#0F172A]">
                  {dataB.player_name}
                </div>
                <div className="flex items-center justify-end gap-1.5 font-mono text-[11px] text-[#64748B]">
                  <span>
                    {dataB.season} · {dataB.team_tricode}
                  </span>
                  <TeamLogo teamId={dataB.team_id} tricode={dataB.team_tricode} size="xs" />
                </div>
              </div>
              <PlayerAvatar
                playerId={dataB.player_id}
                playerName={dataB.player_name}
                teamTricode={dataB.team_tricode}
                size="sm"
              />
            </div>
          </div>

          <div className="divide-y divide-[#F2F0EA] px-4">
            {metricRows.map((row) => {
              const aWins = row.numA > row.numB;
              const bWins = row.numB > row.numA;
              return (
                <div
                  key={row.label}
                  className="grid grid-cols-3 items-center py-2.5 font-mono text-sm tabular-nums"
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={`font-bold ${aWins ? "text-[#059669]" : "text-[#475569]"}`}
                    >
                      {row.valA}
                    </span>
                    {aWins && (
                      <span className="hidden h-2 w-2 rounded-full bg-[#059669] sm:inline-block" />
                    )}
                  </div>
                  <div className="text-center font-sans text-xs font-semibold text-[#64748B]">
                    <MetricTooltip termKey={row.tip} label={row.label} align="center" />
                  </div>
                  <div className="flex items-center justify-end gap-2">
                    {bWins && (
                      <span className="hidden h-2 w-2 rounded-full bg-[#059669] sm:inline-block" />
                    )}
                    <span
                      className={`font-bold ${bWins ? "text-[#059669]" : "text-[#475569]"}`}
                    >
                      {row.valB}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </motion.section>
      )}

      {/* Twin Hardwood Shot Maps with Center-Court NBA Logos */}
      {dataA && dataB && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <HalfCourtShotMap
            shots={dataA.shots}
            mode={mapMode}
            showModeToggle={false}
            compact
            teamId={dataA.team_id}
            teamTricode={dataA.team_tricode}
            selectedShotId={selectedShotId}
            selectedHexKey={activeHex?.key ?? null}
            onSelectShot={handleSelectShot}
            onSelectHex={handleSelectHex}
            title={`${dataA.player_name} · ${dataA.season}`}
            subtitle={`${dataA.summary.fga} FGA · FG ${formatPct(dataA.summary.actual_fg_pct)} · xFG ${formatPct(dataA.summary.xfg_pct)} · ${formatSignedPp(dataA.summary.delta_fg_pp)}`}
          />
          <HalfCourtShotMap
            shots={dataB.shots}
            mode={mapMode}
            showModeToggle={false}
            compact
            teamId={dataB.team_id}
            teamTricode={dataB.team_tricode}
            selectedShotId={selectedShotId}
            selectedHexKey={activeHex?.key ?? null}
            onSelectShot={handleSelectShot}
            onSelectHex={handleSelectHex}
            title={`${dataB.player_name} · ${dataB.season}`}
            subtitle={`${dataB.summary.fga} FGA · FG ${formatPct(dataB.summary.actual_fg_pct)} · xFG ${formatPct(dataB.summary.xfg_pct)} · ${formatSignedPp(dataB.summary.delta_fg_pp)}`}
          />
        </div>
      )}

      {selectedShotId && (
        <ShapExplainerPanel
          shotId={selectedShotId}
          activeHex={activeHex}
          hexShotIndex={hexShotIndex}
          onHexShotIndexChange={(idx) => {
            setHexShotIndex(idx);
            if (activeHex?.shots[idx]) setSelectedShotId(activeHex.shots[idx].shot_id);
          }}
        />
      )}

      {/* Zone Splits Comparison */}
      {dataA && dataB && zoneComparison.length > 0 && (
        <section className="rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
          <h2 className="mb-3 text-sm font-bold tracking-tight text-[#0F172A]">
            Zone Comparison
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#E5E2DC] text-[11px] uppercase tracking-wider text-[#64748B]">
                  <th className="py-2.5 pr-3 font-semibold">Zone</th>
                  <th className="px-2 py-2.5 text-right font-semibold">
                    {dataA.player_name} ({dataA.season})
                  </th>
                  <th className="px-2 py-2.5 text-right font-semibold">FG / xFG</th>
                  <th className="px-2 py-2.5 text-right font-semibold">Δ A</th>
                  <th className="px-2 py-2.5 text-right font-semibold">
                    {dataB.player_name} ({dataB.season})
                  </th>
                  <th className="px-2 py-2.5 text-right font-semibold">FG / xFG</th>
                  <th className="py-2.5 pl-2 text-right font-semibold">Δ B</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F2F0EA] font-mono tabular-nums">
                {zoneComparison.map(({ zone, a, b }) => (
                  <tr key={zone} className="hover:bg-[#F8F7F4]">
                    <td className="py-2.5 pr-3 font-sans font-semibold text-[#0F172A]">{zone}</td>
                    <td className="px-2 py-2.5 text-right text-[#475569]">
                      {a ? `${a.fga} (${formatPct(a.fga_share_pct, 0)})` : "—"}
                    </td>
                    <td className="px-2 py-2.5 text-right text-[#334155]">
                      {a ? `${formatPct(a.actual_fg_pct)} / ${formatPct(a.xfg_pct)}` : "—"}
                    </td>
                    <td
                      className={`px-2 py-2.5 text-right font-bold ${
                        a ? deltaColorClass(a.delta_fg_pp) : "text-[#94A3B8]"
                      }`}
                    >
                      {a ? formatSignedPp(a.delta_fg_pp) : "—"}
                    </td>
                    <td className="px-2 py-2.5 text-right text-[#475569]">
                      {b ? `${b.fga} (${formatPct(b.fga_share_pct, 0)})` : "—"}
                    </td>
                    <td className="px-2 py-2.5 text-right text-[#334155]">
                      {b ? `${formatPct(b.actual_fg_pct)} / ${formatPct(b.xfg_pct)}` : "—"}
                    </td>
                    <td
                      className={`py-2.5 pl-2 text-right font-bold ${
                        b ? deltaColorClass(b.delta_fg_pp) : "text-[#94A3B8]"
                      }`}
                    >
                      {b ? formatSignedPp(b.delta_fg_pp) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
