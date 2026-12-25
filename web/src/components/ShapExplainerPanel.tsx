"use client";

import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from "lucide-react";
import { getShotExplain } from "@/lib/api";
import type { HexBinCell } from "@/lib/court";
import { TeamLogo } from "./TeamLogo";
import {
  deltaColorClass,
  formatActionLabel,
  formatClock,
  formatPct,
  formatSignedNum,
  formatSignedPp,
  formatXp,
} from "@/lib/format";
import { translateShapFactor } from "@/lib/nbaTeams";
import type { ShotExplainResponse } from "@/lib/types";

interface ShapExplainerPanelProps {
  shotId: string | null;
  activeHex?: HexBinCell | null;
  hexShotIndex?: number;
  onHexShotIndexChange?: (nextIdx: number) => void;
}

export function ShapExplainerPanel({
  shotId,
  activeHex = null,
  hexShotIndex = 0,
  onHexShotIndexChange,
}: ShapExplainerPanelProps) {
  const [data, setData] = useState<ShotExplainResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [showTechDetails, setShowTechDetails] = useState<boolean>(false);
  const [topN, setTopN] = useState<number>(8);

  useEffect(() => {
    if (!shotId) {
      setData(null);
      setError(null);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    getShotExplain(shotId, topN, controller.signal)
      .then((res) => {
        setData(res);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Failed to load SHAP explanation");
        setLoading(false);
      });

    return () => controller.abort();
  }, [shotId, topN]);

  if (!shotId) {
    return (
      <aside className="flex h-full min-h-[300px] flex-col items-center justify-center rounded-2xl border border-dashed border-[#CBD5E1] bg-white p-6 text-center">
        <p className="text-sm font-bold text-[#0F172A]">SHAP Shot Breakdown</p>
        <p className="mt-1 text-xs text-[#64748B]">
          Select any shot or hex cell on the hardwood court.
        </p>
      </aside>
    );
  }

  const maxAbsFactor = data
    ? Math.max(8, ...data.grouped_factors.map((f) => Math.abs(f.impact_pp)))
    : 10;

  return (
    <aside className="flex flex-col rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-[#E5E2DC] pb-3">
        <div className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full bg-[#EA580C]" />
          <h3 className="text-sm font-bold tracking-tight text-[#0F172A]">
            SHAP Shot Breakdown
          </h3>
        </div>
        {loading && (
          <span className="font-mono text-[11px] text-[#64748B]">Scoring...</span>
        )}
      </div>

      {/* Hexbin Shot Stepper */}
      {activeHex && activeHex.shots.length > 0 && onHexShotIndexChange && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-3 py-2 text-xs">
          <span className="font-mono text-[11px] font-semibold text-[#0F172A] tabular-nums">
            Hex: {activeHex.fgm}/{activeHex.fga} ({formatPct(activeHex.actualFgPct)} vs{" "}
            {formatPct(activeHex.xfgPct)})
          </span>
          {activeHex.shots.length > 1 && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                aria-label="Previous shot in hex"
                onClick={() =>
                  onHexShotIndexChange(
                    (hexShotIndex - 1 + activeHex.shots.length) % activeHex.shots.length,
                  )
                }
                className="rounded border border-[#E5E2DC] bg-white p-1 text-[#475569] hover:border-[#CBD5E1] hover:text-[#0F172A]"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </button>
              <span className="font-mono text-[11px] text-[#64748B] tabular-nums">
                {hexShotIndex + 1}/{activeHex.shots.length}
              </span>
              <button
                type="button"
                aria-label="Next shot in hex"
                onClick={() =>
                  onHexShotIndexChange((hexShotIndex + 1) % activeHex.shots.length)
                }
                className="rounded border border-[#E5E2DC] bg-white p-1 text-[#475569] hover:border-[#CBD5E1] hover:text-[#0F172A]"
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </div>
      )}

      {error && (
        <div className="mt-3 rounded-lg border border-[#FECACA] bg-[#FEF2F2] p-3 text-xs text-[#991B1B]">
          {error}
        </div>
      )}

      {data && (
        <motion.div
          key={data.shot_id}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2 }}
          className="mt-3 space-y-4"
        >
          {/* Compact Shot Context Card */}
          <div className="rounded-xl border border-[#E5E2DC] bg-[#F8F7F4] p-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <TeamLogo
                    teamId={data.shot.team_id}
                    tricode={data.shot.team_tricode}
                    size="xs"
                  />
                  <span className="text-sm font-bold text-[#0F172A]">
                    {data.shot.player_name}
                  </span>
                  <span className="font-mono text-[11px] text-[#64748B]">
                    vs {data.shot.opponent_tricode}
                  </span>
                </div>
                <p className="mt-1 text-xs font-medium text-[#475569]">
                  {formatActionLabel(data.shot.action_key)} · {data.shot.shot_zone} ·{" "}
                  <span className="font-mono tabular-nums">
                    {data.shot.dist_ft.toFixed(1)} ft
                  </span>
                </p>
                <p className="mt-0.5 font-mono text-[11px] text-[#64748B] tabular-nums">
                  {data.shot.game_date} ·{" "}
                  {formatClock(data.shot.period, data.shot.seconds_rem_period)} ·{" "}
                  {data.shot.shot_value}PT
                  {data.shot.is_clutch_2m === 1 ? " · CLUTCH" : ""}
                </p>
              </div>

              <div className="flex flex-col items-end gap-1">
                <span
                  className={`rounded-full px-2.5 py-0.5 font-mono text-[11px] font-bold ${
                    data.shot.shot_made
                      ? "bg-[#ECFDF5] text-[#059669] ring-1 ring-[#A7F3D0]"
                      : "bg-[#FEF2F2] text-[#DC2626] ring-1 ring-[#FECACA]"
                  }`}
                >
                  {data.shot.shot_made ? `MAKE +${data.shot.actual_points}` : "MISS 0"}
                </span>
                {data.shot.is_heave_excluded === 1 && (
                  <span className="rounded-full bg-[#FFFBEB] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#B45309] ring-1 ring-[#FDE68A]">
                    HEAVE
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Probability Bridge: Baseline -> SHAP -> xFG% */}
          <div className="grid grid-cols-3 gap-2">
            <div className="rounded-xl border border-[#E5E2DC] bg-[#F8F7F4] p-2.5">
              <div className="text-[11px] font-medium text-[#64748B]">League Base</div>
              <div className="mt-0.5 font-mono text-base font-bold text-[#334155] tabular-nums">
                {formatPct(data.baseline_pct, 1)}
              </div>
            </div>
            <div className="rounded-xl border border-[#E5E2DC] bg-[#F8F7F4] p-2.5">
              <div className="text-[11px] font-medium text-[#64748B]">SHAP Shift</div>
              <div
                className={`mt-0.5 font-mono text-base font-bold tabular-nums ${deltaColorClass(
                  data.total_delta_pp,
                )}`}
              >
                {formatSignedPp(data.total_delta_pp, 1)}
              </div>
            </div>
            <div className="rounded-xl border border-[#1D4ED8]/30 bg-[#EFF6FF] p-2.5">
              <div className="text-[11px] font-semibold text-[#1D4ED8]">Model xFG%</div>
              <div className="mt-0.5 font-mono text-base font-bold text-[#0F172A] tabular-nums">
                {formatPct(data.xfg_pct, 1)}
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between rounded-lg bg-[#F2F0EA]/70 px-3 py-1.5 font-mono text-xs tabular-nums">
            <span className="text-[#475569]">
              xP <strong className="text-[#D97706]">{formatXp(data.shot.xp)}</strong>
            </span>
            <span className="text-[#475569]">
              Pts Added{" "}
              <strong className={deltaColorClass(data.shot.points_added)}>
                {formatSignedNum(data.shot.points_added, 2)}
              </strong>
            </span>
          </div>

          {/* 4 Animated Horizontal Diverging Factor Bars */}
          <div>
            <div className="mb-2.5 flex items-center justify-between">
              <h4 className="text-[11px] font-bold uppercase tracking-wider text-[#64748B]">
                4-Factor Attribution
              </h4>
              <span className="font-mono text-[11px] text-[#94A3B8]">pp impact</span>
            </div>

            <div className="space-y-3">
              {data.grouped_factors.map((g, idx) => {
                const isPos = g.impact_pp >= 0;
                const widthPct = Math.min(
                  100,
                  (Math.abs(g.impact_pp) / maxAbsFactor) * 100,
                );
                return (
                  <div key={g.factor} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-[#0F172A]">
                        {translateShapFactor(g.factor)}
                      </span>
                      <span
                        className={`font-mono font-bold tabular-nums ${
                          isPos ? "text-[#059669]" : "text-[#DC2626]"
                        }`}
                      >
                        {formatSignedPp(g.impact_pp, 2)}
                      </span>
                    </div>
                    <div className="relative grid h-2.5 grid-cols-2 overflow-hidden rounded-full bg-[#F2F0EA]">
                      <div className="flex justify-end border-r border-[#CBD5E1]">
                        {!isPos && (
                          <motion.div
                            key={`${data.shot_id}-${g.factor}`}
                            initial={{ width: 0 }}
                            animate={{ width: `${widthPct}%` }}
                            transition={{
                              type: "spring",
                              stiffness: 260,
                              damping: 26,
                              delay: idx * 0.04,
                            }}
                            className="h-full rounded-l-full bg-[#DC2626]"
                          />
                        )}
                      </div>
                      <div className="flex justify-start">
                        {isPos && (
                          <motion.div
                            key={`${data.shot_id}-${g.factor}`}
                            initial={{ width: 0 }}
                            animate={{ width: `${widthPct}%` }}
                            transition={{
                              type: "spring",
                              stiffness: 260,
                              damping: 26,
                              delay: idx * 0.04,
                            }}
                            className="h-full rounded-r-full bg-[#059669]"
                          />
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Collapsible Raw Features */}
          <div className="border-t border-[#E5E2DC] pt-3">
            <button
              type="button"
              onClick={() => setShowTechDetails((prev) => !prev)}
              aria-expanded={showTechDetails}
              className="flex w-full items-center justify-between rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-3 py-2 text-xs font-semibold text-[#334155] transition-colors hover:border-[#CBD5E1] hover:bg-[#F2F0EA]"
            >
              <span>Raw Features (Top {topN})</span>
              {showTechDetails ? (
                <ChevronUp className="h-4 w-4 text-[#64748B]" />
              ) : (
                <ChevronDown className="h-4 w-4 text-[#64748B]" />
              )}
            </button>

            <AnimatePresence initial={false}>
              {showTechDetails && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={{ duration: 0.2 }}
                  className="overflow-hidden"
                >
                  <div className="mt-2.5 space-y-2">
                    <div className="flex items-center justify-between text-[11px] text-[#64748B]">
                      <span>43-feature live reconstruction</span>
                      <div className="flex items-center gap-1">
                        {[8, 15].map((n) => (
                          <button
                            key={n}
                            type="button"
                            onClick={() => setTopN(n)}
                            className={`rounded px-2 py-0.5 font-mono text-[11px] font-semibold ${
                              topN === n
                                ? "bg-[#0F172A] text-white"
                                : "bg-[#F2F0EA] text-[#64748B] hover:text-[#0F172A]"
                            }`}
                          >
                            Top {n}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="overflow-x-auto rounded-lg border border-[#E5E2DC]">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="border-b border-[#E5E2DC] bg-[#F8F7F4] text-[11px] uppercase text-[#64748B]">
                            <th className="px-2.5 py-1.5 font-semibold">Feature</th>
                            <th className="px-2.5 py-1.5 font-semibold">Value</th>
                            <th className="px-2.5 py-1.5 text-right font-semibold">Impact</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#F2F0EA] font-mono text-[11px] tabular-nums">
                          {data.top_features.map((f) => (
                            <tr key={f.feature} className="hover:bg-[#F8F7F4]">
                              <td className="px-2.5 py-1.5 text-[#0F172A]">{f.feature}</td>
                              <td className="max-w-[120px] truncate px-2.5 py-1.5 text-[#64748B]">
                                {f.value}
                              </td>
                              <td
                                className={`px-2.5 py-1.5 text-right font-bold ${deltaColorClass(
                                  f.impact_pp,
                                )}`}
                              >
                                {formatSignedPp(f.impact_pp, 2)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </motion.div>
      )}
    </aside>
  );
}
