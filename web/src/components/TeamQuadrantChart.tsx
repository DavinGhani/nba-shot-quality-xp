"use client";

import React, { useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp } from "lucide-react";
import { MetricTooltip } from "./MetricTooltip";
import { TeamLogo } from "./TeamLogo";
import { deltaColorClass, formatPct, formatSignedNum, formatXp } from "@/lib/format";
import { getTeamLogoUrl } from "@/lib/nbaTeams";
import type { TeamSummaryItem } from "@/lib/types";

interface TeamQuadrantChartProps {
  teams: TeamSummaryItem[];
  leagueAvgXp: number;
  selectedTeamId: number | null;
  onSelectTeam: (teamId: number) => void;
}

const W = 760;
const H = 480;
const PAD = { top: 40, right: 38, bottom: 54, left: 68 };
const PLOT_W = W - PAD.left - PAD.right;
const PLOT_H = H - PAD.top - PAD.bottom;

type TeamSortKey = "net_xp_diff" | "off_xp" | "def_xp_allowed" | "off_pts_added" | "def_pts_saved";

interface PlacedTeam {
  team: TeamSummaryItem;
  rawX: number;
  rawY: number;
  x: number;
  y: number;
  nudged: boolean;
}

export function TeamQuadrantChart({
  teams,
  leagueAvgXp,
  selectedTeamId,
  onSelectTeam,
}: TeamQuadrantChartProps) {
  const [hovered, setHovered] = useState<TeamSummaryItem | null>(null);
  const [showTable, setShowTable] = useState<boolean>(false);
  const [sortKey, setSortKey] = useState<TeamSortKey>("net_xp_diff");
  const [sortAsc, setSortAsc] = useState<boolean>(false);

  const bounds = useMemo(() => {
    if (teams.length === 0) {
      return { minX: 1.0, maxX: 1.2, minY: 1.0, maxY: 1.2 };
    }
    const xs = teams.map((t) => t.off_xp);
    const ys = teams.map((t) => t.def_xp_allowed);
    const padX = Math.max(0.014, (Math.max(...xs) - Math.min(...xs)) * 0.16);
    const padY = Math.max(0.014, (Math.max(...ys) - Math.min(...ys)) * 0.18);
    return {
      minX: Math.min(...xs, leagueAvgXp) - padX,
      maxX: Math.max(...xs, leagueAvgXp) + padX,
      minY: Math.min(...ys, leagueAvgXp) - padY,
      maxY: Math.max(...ys, leagueAvgXp) + padY,
    };
  }, [teams, leagueAvgXp]);

  const toPxX = (offXp: number) =>
    PAD.left + ((offXp - bounds.minX) / (bounds.maxX - bounds.minX || 1)) * PLOT_W;

  // Inverted Y-Axis: lower Defense xP Allowed sits HIGHER on the plot
  const toPxY = (defXp: number) =>
    PAD.top + ((defXp - bounds.minY) / (bounds.maxY - bounds.minY || 1)) * PLOT_H;

  const avgX = toPxX(leagueAvgXp);
  const avgY = toPxY(leagueAvgXp);

  const xTicks = useMemo(() => {
    const out: number[] = [];
    for (let i = 0; i <= 4; i++) {
      out.push(bounds.minX + ((bounds.maxX - bounds.minX) * i) / 4);
    }
    return out;
  }, [bounds]);

  const yTicks = useMemo(() => {
    const out: number[] = [];
    for (let i = 0; i <= 4; i++) {
      out.push(bounds.minY + ((bounds.maxY - bounds.minY) * i) / 4);
    }
    return out;
  }, [bounds]);

  // Deterministic anti-overlap nudge so nearby logos remain clickable while showing true anchor dots
  const placedTeams = useMemo<PlacedTeam[]>(() => {
    const minDist = 27;
    const nodes = teams.map((team) => {
      const rx = PAD.left + ((team.off_xp - bounds.minX) / (bounds.maxX - bounds.minX || 1)) * PLOT_W;
      const ry = PAD.top + ((team.def_xp_allowed - bounds.minY) / (bounds.maxY - bounds.minY || 1)) * PLOT_H;
      return { team, rawX: rx, rawY: ry, x: rx, y: ry };
    });

    for (let iter = 0; iter < 14; iter++) {
      for (let i = 0; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
          const dx = nodes[j].x - nodes[i].x;
          const dy = nodes[j].y - nodes[i].y;
          const dist = Math.hypot(dx, dy);
          if (dist < minDist) {
            const angle = dist > 0.01 ? Math.atan2(dy, dx) : ((i + j) % 6) * (Math.PI / 3);
            const push = (minDist - dist) * 0.45;
            const px = Math.cos(angle) * push;
            const py = Math.sin(angle) * push;
            nodes[i].x -= px;
            nodes[i].y -= py;
            nodes[j].x += px;
            nodes[j].y += py;
          }
        }
      }
      // Keep logos inside plot frame and gently tethered to true position
      for (const n of nodes) {
        n.x = n.x * 0.92 + n.rawX * 0.08;
        n.y = n.y * 0.92 + n.rawY * 0.08;
        n.x = Math.max(PAD.left + 16, Math.min(W - PAD.right - 16, n.x));
        n.y = Math.max(PAD.top + 16, Math.min(H - PAD.bottom - 16, n.y));
      }
    }

    return nodes
      .map((n) => ({
        ...n,
        nudged: Math.hypot(n.x - n.rawX, n.y - n.rawY) > 4.5,
      }))
      .sort((a, b) => {
        const rank = (t: TeamSummaryItem) =>
          hovered?.team_id === t.team_id ? 2 : selectedTeamId === t.team_id ? 1 : 0;
        return rank(a.team) - rank(b.team);
      });
  }, [teams, bounds, selectedTeamId, hovered]);

  const sortedTableTeams = useMemo(() => {
    const copy = [...teams];
    copy.sort((a, b) => {
      const diff = a[sortKey] - b[sortKey];
      return sortAsc ? diff : -diff;
    });
    return copy;
  }, [teams, sortKey, sortAsc]);

  const toggleTableSort = (key: TeamSortKey) => {
    if (sortKey === key) {
      setSortAsc((prev) => !prev);
    } else {
      setSortKey(key);
      // Lower Defense xP Allowed is better, so default ascending for def_xp_allowed
      setSortAsc(key === "def_xp_allowed");
    }
  };

  const activeInfo =
    hovered || teams.find((t) => t.team_id === selectedTeamId) || null;

  return (
    <section className="rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold tracking-tight text-[#0F172A]">
          30-Team Shot Quality Quadrant
        </h2>
        <div className="flex items-center gap-2">
          <span className="rounded-full bg-[#FFF7ED] px-2.5 py-0.5 font-mono text-[11px] font-semibold text-[#C2410C] ring-1 ring-[#FED7AA] tabular-nums">
            League Avg {formatXp(leagueAvgXp)} xP
          </span>
          <button
            type="button"
            onClick={() => setShowTable((prev) => !prev)}
            className="inline-flex items-center gap-1 rounded-full border border-[#E5E2DC] bg-[#F8F7F4] px-2.5 py-0.5 text-[11px] font-semibold text-[#334155] transition-colors hover:border-[#CBD5E1] hover:text-[#0F172A]"
          >
            <span>30-Team Table</span>
            {showTable ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      </div>

      {/* Anchored Readout Strip */}
      <div className="mb-3 flex min-h-[42px] flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-3 py-1.5 text-xs">
        {activeInfo ? (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <TeamLogo
                teamId={activeInfo.team_id}
                tricode={activeInfo.team_tricode}
                size="sm"
              />
              <span className="font-bold text-[#0F172A]">{activeInfo.team_name}</span>
              <span className="font-mono text-[11px] text-[#64748B] tabular-nums">
                {activeInfo.games} GP
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] tabular-nums">
              <span className="text-[#475569]">
                Off <strong className="text-[#0F172A]">{formatXp(activeInfo.off_xp)}</strong>
              </span>
              <span className="text-[#475569]">
                Def{" "}
                <strong className="text-[#0F172A]">{formatXp(activeInfo.def_xp_allowed)}</strong>
              </span>
              <span className={`font-bold ${deltaColorClass(activeInfo.net_xp_diff)}`}>
                Net {formatSignedNum(activeInfo.net_xp_diff, 4)}
              </span>
              <span className="hidden text-[#64748B] sm:inline">
                FG {formatPct(activeInfo.off_actual_fg_pct)}
              </span>
            </div>
          </>
        ) : (
          <span className="text-[#64748B]">Click any NBA team logo to inspect.</span>
        )}
      </div>

      {/* Quadrant SVG */}
      <div className="w-full overflow-x-auto">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="h-auto w-full min-w-[580px] rounded-xl border border-[#E5E2DC] bg-[#FCFBF8] select-none"
          role="img"
          aria-label="NBA 30-Team Offense xP vs Defense xP Allowed Quadrant"
        >
          <defs>
            <filter id="logoShadow" x="-30%" y="-30%" width="160%" height="160%">
              <feDropShadow dx="0" dy="1.5" stdDeviation="2" floodColor="#0F172A" floodOpacity="0.16" />
            </filter>
          </defs>

          {/* Subtle Quadrant Tints */}
          <rect
            x={avgX}
            y={PAD.top}
            width={Math.max(0, W - PAD.right - avgX)}
            height={Math.max(0, avgY - PAD.top)}
            fill="#059669"
            fillOpacity="0.06"
          />
          <rect
            x={PAD.left}
            y={avgY}
            width={Math.max(0, avgX - PAD.left)}
            height={Math.max(0, H - PAD.bottom - avgY)}
            fill="#DC2626"
            fillOpacity="0.045"
          />

          {/* Gridlines */}
          <g stroke="#E5E2DC" strokeWidth="1">
            {xTicks.map((t, idx) => (
              <line
                key={`gx-${idx}`}
                x1={toPxX(t)}
                y1={PAD.top}
                x2={toPxX(t)}
                y2={H - PAD.bottom}
              />
            ))}
            {yTicks.map((t, idx) => (
              <line
                key={`gy-${idx}`}
                x1={PAD.left}
                y1={toPxY(t)}
                x2={W - PAD.right}
                y2={toPxY(t)}
              />
            ))}
          </g>

          {/* Plot Border */}
          <rect
            x={PAD.left}
            y={PAD.top}
            width={PLOT_W}
            height={PLOT_H}
            fill="none"
            stroke="#CBD5E1"
            strokeWidth="1.2"
          />

          {/* League Average Crosshairs */}
          <g stroke="#EA580C" strokeWidth="1.4" strokeDasharray="5 4" strokeOpacity="0.7">
            <line x1={avgX} y1={PAD.top} x2={avgX} y2={H - PAD.bottom} />
            <line x1={PAD.left} y1={avgY} x2={W - PAD.right} y2={avgY} />
          </g>

          {/* Opsi A Process-Clear Quadrant Labels */}
          <text
            x={W - PAD.right - 10}
            y={PAD.top + 18}
            textAnchor="end"
            fill="#047857"
            fontSize="11"
            fontWeight="700"
            letterSpacing="0.05em"
          >
            GOOD SHOTS · FEW ALLOWED
          </text>
          <text
            x={PAD.left + 10}
            y={PAD.top + 18}
            textAnchor="start"
            fill="#1D4ED8"
            fontSize="11"
            fontWeight="700"
            letterSpacing="0.05em"
          >
            TOUGH SHOTS · FEW ALLOWED
          </text>
          <text
            x={W - PAD.right - 10}
            y={H - PAD.bottom - 10}
            textAnchor="end"
            fill="#C2410C"
            fontSize="11"
            fontWeight="700"
            letterSpacing="0.05em"
          >
            GOOD SHOTS · MANY ALLOWED
          </text>
          <text
            x={PAD.left + 10}
            y={H - PAD.bottom - 10}
            textAnchor="start"
            fill="#64748B"
            fontSize="11"
            fontWeight="700"
            letterSpacing="0.05em"
          >
            TOUGH SHOTS · MANY ALLOWED
          </text>

          {/* Axis Ticks */}
          <g fill="#64748B" fontSize="11" fontFamily="monospace">
            {xTicks.map((t, idx) => (
              <text
                key={`tx-${idx}`}
                x={toPxX(t)}
                y={H - PAD.bottom + 18}
                textAnchor="middle"
              >
                {t.toFixed(3)}
              </text>
            ))}
            {yTicks.map((t, idx) => (
              <text
                key={`ty-${idx}`}
                x={PAD.left - 8}
                y={toPxY(t) + 4}
                textAnchor="end"
              >
                {t.toFixed(3)}
              </text>
            ))}
          </g>

          {/* Axis Titles */}
          <text
            x={PAD.left + PLOT_W / 2}
            y={H - 12}
            textAnchor="middle"
            fill="#334155"
            fontSize="12"
            fontWeight="700"
          >
            Offense Avg xP (Better →)
          </text>
          <text
            x={16}
            y={PAD.top + PLOT_H / 2}
            textAnchor="middle"
            fill="#334155"
            fontSize="12"
            fontWeight="700"
            transform={`rotate(-90 16 ${PAD.top + PLOT_H / 2})`}
          >
            ← Defense xP Allowed (Better ↑)
          </text>

          {/* True-coordinate anchor dots & subtle leader lines for nudged logos */}
          <g pointerEvents="none">
            {placedTeams
              .filter((p) => p.nudged)
              .map((p) => (
                <g key={`anchor-${p.team.team_id}`}>
                  <line
                    x1={p.rawX}
                    y1={p.rawY}
                    x2={p.x}
                    y2={p.y}
                    stroke="#94A3B8"
                    strokeWidth="1"
                    strokeDasharray="2 2"
                  />
                  <circle cx={p.rawX} cy={p.rawY} r={2.5} fill="#64748B" />
                </g>
              ))}
          </g>

          {/* 30 Official NBA Team SVG Logos */}
          <g>
            {placedTeams.map(({ team: t, x, y }) => {
              const isSelected = t.team_id === selectedTeamId;
              const isHovered = hovered?.team_id === t.team_id;
              const logoSize = isSelected || isHovered ? 38 : 31;
              const half = logoSize / 2;

              return (
                <g
                  key={t.team_id}
                  transform={`translate(${x}, ${y})`}
                  className="cursor-pointer"
                  onMouseEnter={() => setHovered(t)}
                  onMouseLeave={() => setHovered(null)}
                  onClick={() => onSelectTeam(t.team_id)}
                >
                  {isSelected && (
                    <motion.circle
                      initial={{ r: 16 }}
                      animate={{ r: 23 }}
                      transition={{ type: "spring", stiffness: 280, damping: 20 }}
                      fill="#FFFFFF"
                      fillOpacity="0.92"
                      stroke="#EA580C"
                      strokeWidth="2.4"
                      strokeDasharray="4 3"
                    />
                  )}
                  <motion.g
                    whileHover={{ scale: 1.18 }}
                    transition={{ type: "spring", stiffness: 400, damping: 22 }}
                    filter="url(#logoShadow)"
                  >
                    <circle
                      r={isSelected || isHovered ? 19 : 15.5}
                      fill="#FFFFFF"
                      fillOpacity={isSelected || isHovered ? 0.96 : 0.86}
                      stroke={isSelected ? "#EA580C" : isHovered ? "#0F172A" : "#E5E2DC"}
                      strokeWidth={isSelected || isHovered ? 1.8 : 1}
                    />
                    <image
                      href={getTeamLogoUrl(t.team_id)}
                      x={-half}
                      y={-half}
                      width={logoSize}
                      height={logoSize}
                      preserveAspectRatio="xMidYMid meet"
                    />
                  </motion.g>
                </g>
              );
            })}
          </g>
        </svg>
      </div>

      {/* Collapsible 30-Team Ranking Table for Instant Precision Lookup */}
      <AnimatePresence initial={false}>
        {showTable && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22 }}
            className="overflow-hidden"
          >
            <div className="mt-4 overflow-x-auto rounded-xl border border-[#E5E2DC]">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#E5E2DC] bg-[#F8F7F4] text-[11px] uppercase tracking-wider text-[#64748B]">
                    <th className="px-3 py-2.5 font-semibold">#</th>
                    <th className="px-3 py-2.5 font-semibold">Team</th>
                    <th className="px-2 py-2.5 text-right font-semibold">GP</th>
                    {(
                      [
                        { key: "off_xp", label: "Off xP", tip: "off_xp" },
                        { key: "def_xp_allowed", label: "Def Allowed", tip: "def_xp" },
                        { key: "net_xp_diff", label: "Net xP", tip: "net_xp" },
                        { key: "off_pts_added", label: "Off Pts+", tip: "points_added" },
                        { key: "def_pts_saved", label: "Def Saved", tip: "pts_saved" },
                      ] as const
                    ).map((col) => {
                      const active = sortKey === col.key;
                      return (
                        <th key={col.key} className="px-3 py-2.5 text-right font-semibold">
                          <button
                            type="button"
                            onClick={() => toggleTableSort(col.key)}
                            className={`inline-flex items-center gap-1 uppercase ${
                              active ? "text-[#EA580C]" : "text-[#64748B] hover:text-[#0F172A]"
                            }`}
                          >
                            <MetricTooltip termKey={col.tip} label={col.label} align="right" />
                            {active &&
                              (sortAsc ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </button>
                        </th>
                      );
                    })}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F2F0EA] font-mono tabular-nums">
                  {sortedTableTeams.map((t, idx) => {
                    const isSel = t.team_id === selectedTeamId;
                    return (
                      <tr
                        key={t.team_id}
                        onClick={() => onSelectTeam(t.team_id)}
                        className={`cursor-pointer transition-colors ${
                          isSel ? "bg-[#FFF7ED]" : "hover:bg-[#F8F7F4]"
                        }`}
                      >
                        <td className="px-3 py-2 text-[#94A3B8]">{idx + 1}</td>
                        <td className="px-3 py-2 font-sans font-semibold text-[#0F172A]">
                          <span className="inline-flex items-center gap-2">
                            <TeamLogo teamId={t.team_id} tricode={t.team_tricode} size="xs" />
                            <span>{t.team_name}</span>
                          </span>
                        </td>
                        <td className="px-2 py-2 text-right text-[#64748B]">{t.games}</td>
                        <td className="px-3 py-2 text-right font-semibold text-[#D97706]">
                          {formatXp(t.off_xp)}
                        </td>
                        <td className="px-3 py-2 text-right font-semibold text-[#1D4ED8]">
                          {formatXp(t.def_xp_allowed)}
                        </td>
                        <td
                          className={`px-3 py-2 text-right font-bold ${deltaColorClass(
                            t.net_xp_diff,
                          )}`}
                        >
                          {formatSignedNum(t.net_xp_diff, 4)}
                        </td>
                        <td
                          className={`px-3 py-2 text-right font-semibold ${deltaColorClass(
                            t.off_pts_added,
                          )}`}
                        >
                          {formatSignedNum(t.off_pts_added, 1)}
                        </td>
                        <td
                          className={`px-3 py-2 text-right font-semibold ${deltaColorClass(
                            t.def_pts_saved,
                          )}`}
                        >
                          {formatSignedNum(t.def_pts_saved, 1)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}
