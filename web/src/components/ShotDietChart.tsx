"use client";

import React from "react";
import { motion } from "framer-motion";
import { TeamLogo } from "./TeamLogo";
import { deltaColorClass, formatPct, formatSignedPp, formatXp } from "@/lib/format";
import { getTeamBrand } from "@/lib/nbaTeams";
import type { TeamShotDietItem } from "@/lib/types";

interface ShotDietChartProps {
  items: TeamShotDietItem[];
  teamId: number;
  teamTricode: string;
  mode: "offense" | "defense";
}

export function ShotDietChart({ items, teamId, teamTricode, mode }: ShotDietChartProps) {
  const brand = getTeamBrand(teamTricode);
  const maxShare = Math.max(
    35,
    ...items.map((z) => Math.max(z.team_share_pct, z.league_share_pct)),
  );

  return (
    <section className="rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <TeamLogo teamId={teamId} tricode={teamTricode} size="sm" />
          <h3 className="text-sm font-bold tracking-tight text-[#0F172A]">
            Shot Diet — {mode === "offense" ? "Offense" : "Defense Allowed"} vs. NBA Avg
          </h3>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-[#64748B]">
          <span className="flex items-center gap-1.5">
            <span
              className="h-2.5 w-2.5 rounded-sm"
              style={{ backgroundColor: brand.primary }}
            />
            <span>{teamTricode} Share</span>
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-3 w-0.5 bg-[#EA580C]" />
            <span>League Avg</span>
          </span>
        </div>
      </div>

      <div className="space-y-3.5">
        {items.map((z, idx) => {
          const teamW = Math.min(100, (z.team_share_pct / maxShare) * 100);
          const leagueLeft = Math.min(100, (z.league_share_pct / maxShare) * 100);

          return (
            <div key={z.shot_zone} className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-[#0F172A]">{z.shot_zone}</span>
                  <span className="font-mono text-[11px] text-[#94A3B8] tabular-nums">
                    {z.fga.toLocaleString()}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] tabular-nums">
                  <span className="font-semibold text-[#0F172A]">
                    {formatPct(z.team_share_pct)}{" "}
                    <span className="font-normal text-[#94A3B8]">
                      / {formatPct(z.league_share_pct)}
                    </span>
                  </span>
                  <span
                    className={`min-w-[60px] text-right font-semibold ${
                      z.share_diff_pp > 0.2
                        ? "text-[#1D4ED8]"
                        : z.share_diff_pp < -0.2
                          ? "text-[#64748B]"
                          : "text-[#94A3B8]"
                    }`}
                  >
                    {formatSignedPp(z.share_diff_pp)}
                  </span>
                  <span className="hidden text-[#D97706] sm:inline">
                    xP {formatXp(z.avg_xp)}
                  </span>
                  <span
                    className={`hidden min-w-[60px] text-right font-semibold md:inline ${deltaColorClass(
                      z.delta_fg_pp,
                    )}`}
                  >
                    {formatSignedPp(z.delta_fg_pp)}
                  </span>
                </div>
              </div>

              {/* Animated Share Bar + League Marker */}
              <div className="relative h-3 w-full rounded-full bg-[#F2F0EA]">
                <motion.div
                  key={`${teamTricode}-${mode}-${z.shot_zone}`}
                  initial={{ width: 0 }}
                  animate={{ width: `${teamW}%` }}
                  transition={{
                    type: "spring",
                    stiffness: 240,
                    damping: 26,
                    delay: idx * 0.035,
                  }}
                  className="h-full rounded-full"
                  style={{ backgroundColor: brand.primary, opacity: 0.88 }}
                />
                <div
                  title={`NBA Avg: ${formatPct(z.league_share_pct)}`}
                  className="absolute top-[-2px] h-4 w-[2.5px] rounded-full bg-[#EA580C]"
                  style={{ left: `${leagueLeft}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
