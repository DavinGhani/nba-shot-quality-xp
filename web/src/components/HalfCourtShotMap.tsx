"use client";

import React, { useId, useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  BACKBOARD_Y,
  CORNER_3_JOIN_Y,
  CORNER_3_X,
  COURT_HEIGHT,
  COURT_WIDTH,
  COURT_X_MIN,
  COURT_Y_MAX,
  COURT_Y_MIN,
  FT_CIRCLE_RADIUS,
  HOOP_RADIUS,
  HOOP_X,
  HOOP_Y,
  PAINT_HALF_W,
  PAINT_TOP_Y,
  RA_RADIUS,
  THREE_ARC_RADIUS,
  buildHexBins,
  deltaToHexColor,
  hexPolygonPoints,
  toSvgX,
  toSvgY,
  type HexBinCell,
} from "@/lib/court";
import {
  deltaColorClass,
  formatActionLabel,
  formatClock,
  formatPct,
  formatSignedPp,
  formatXp,
} from "@/lib/format";
import { getTeamBrand, getTeamLogoUrl } from "@/lib/nbaTeams";
import type { CourtShotInput } from "@/lib/types";

export type ShotMapMode = "scatter" | "hexbin";

interface HalfCourtShotMapProps {
  shots: CourtShotInput[];
  mode: ShotMapMode;
  onModeChange?: (mode: ShotMapMode) => void;
  selectedShotId?: string | null;
  selectedHexKey?: string | null;
  onSelectShot?: (shot: CourtShotInput) => void;
  onSelectHex?: (cell: HexBinCell) => void;
  title?: string;
  subtitle?: string;
  contextBadge?: { label: string; tone?: "offense" | "defense" };
  teamId?: number | null;
  teamTricode?: string | null;
  compact?: boolean;
  showModeToggle?: boolean;
}

const HEX_RADIUS = 15.5;
// Official NBA free-throw lane hash mark heights from hoop y-origin
const LANE_HASH_Y = [22.5, 32.5, 62.5, 92.5];

export function HalfCourtShotMap({
  shots,
  mode,
  onModeChange,
  selectedShotId = null,
  selectedHexKey = null,
  onSelectShot,
  onSelectHex,
  title = "Half-Court Shot Map",
  subtitle,
  contextBadge,
  teamId = null,
  teamTricode = null,
  compact = false,
  showModeToggle = true,
}: HalfCourtShotMapProps) {
  const uid = useId().replace(/:/g, "");
  const [hoveredShot, setHoveredShot] = useState<CourtShotInput | null>(null);
  const [hoveredHex, setHoveredHex] = useState<HexBinCell | null>(null);

  const brand = getTeamBrand(teamTricode);

  const hexCells = useMemo(
    () => (mode === "hexbin" ? buildHexBins(shots, HEX_RADIUS) : []),
    [shots, mode],
  );

  // Exact NBA half-court coordinates (1 unit = 0.1 ft)
  const hoopSvgY = COURT_Y_MAX - HOOP_Y; // 422.5
  const backboardSvgY = COURT_Y_MAX - BACKBOARD_Y; // 430.0
  const baselineSvgY = COURT_Y_MAX - COURT_Y_MIN; // 470.0
  const paintTopSvgY = COURT_Y_MAX - PAINT_TOP_Y; // 280.0
  const cornerJoinSvgY = COURT_Y_MAX - CORNER_3_JOIN_Y; // ~333.02

  const selectedShot = useMemo(
    () => (selectedShotId ? shots.find((s) => s.shot_id === selectedShotId) ?? null : null),
    [shots, selectedShotId],
  );

  return (
    <section className="flex flex-col rounded-2xl border border-[#E5E2DC] bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
      {/* Compact Header + Animated Mode Toggle */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="truncate text-sm font-bold tracking-tight text-[#0F172A]">
              {title}
            </h2>
            {contextBadge && (
              <span
                className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider ${
                  contextBadge.tone === "defense"
                    ? "bg-[#EFF6FF] text-[#1D4ED8] ring-1 ring-[#BFDBFE]"
                    : "bg-[#ECFDF5] text-[#059669] ring-1 ring-[#A7F3D0]"
                }`}
              >
                {contextBadge.label}
              </span>
            )}
          </div>
          {subtitle && (
            <p className="mt-0.5 font-mono text-[11px] text-[#64748B] tabular-nums">
              {subtitle}
            </p>
          )}
        </div>

        {showModeToggle && onModeChange && (
          <div
            role="group"
            aria-label="Shot map display mode"
            className="inline-flex rounded-full border border-[#E5E2DC] bg-[#F2F0EA] p-0.5"
          >
            {(["scatter", "hexbin"] as const).map((tab) => {
              const active = mode === tab;
              return (
                <button
                  key={tab}
                  type="button"
                  onClick={() => onModeChange(tab)}
                  className={`relative rounded-full px-3 py-1 text-xs font-semibold capitalize transition-colors ${
                    active ? "text-[#0F172A]" : "text-[#64748B] hover:text-[#0F172A]"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId={`court-mode-${uid}`}
                      transition={{ type: "spring", stiffness: 420, damping: 32 }}
                      className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-[#E5E2DC]"
                    />
                  )}
                  <span className="relative z-10">{tab}</span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Anchored Live Readout Strip */}
      <div className="mb-3 flex min-h-[38px] flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E5E2DC] bg-[#F8F7F4] px-3 py-1.5 text-xs">
        {hoveredShot ? (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded px-1.5 py-0.5 font-mono text-[11px] font-bold ${
                  hoveredShot.shot_made
                    ? "bg-[#ECFDF5] text-[#059669]"
                    : "bg-[#FEF2F2] text-[#DC2626]"
                }`}
              >
                {hoveredShot.shot_made ? `MAKE +${hoveredShot.shot_value}` : "MISS"}
              </span>
              <span className="font-semibold text-[#0F172A]">
                {formatActionLabel(hoveredShot.action_key)}
              </span>
              <span className="text-[#64748B]">{hoveredShot.shot_zone}</span>
              {hoveredShot.opponent_tricode && (
                <span className="font-mono text-[11px] text-[#64748B]">
                  vs {hoveredShot.opponent_tricode}
                </span>
              )}
              {hoveredShot.period !== undefined &&
                hoveredShot.seconds_rem_period !== undefined && (
                  <span className="font-mono text-[11px] text-[#64748B] tabular-nums">
                    {formatClock(hoveredShot.period, hoveredShot.seconds_rem_period)}
                  </span>
                )}
            </div>
            <div className="flex items-center gap-3 font-mono text-[11px] font-semibold tabular-nums">
              <span className="text-[#1D4ED8]">
                xFG {formatPct(hoveredShot.xfg_prob * 100)}
              </span>
              <span className="text-[#D97706]">xP {formatXp(hoveredShot.xp)}</span>
            </div>
          </>
        ) : hoveredHex ? (
          <>
            <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
              <span className="rounded bg-white px-1.5 py-0.5 font-bold text-[#0F172A] ring-1 ring-[#E5E2DC]">
                {hoveredHex.fgm}/{hoveredHex.fga} FGA
              </span>
              <span className="text-[#475569]">
                FG {formatPct(hoveredHex.actualFgPct)} vs xFG {formatPct(hoveredHex.xfgPct)}
              </span>
            </div>
            <div className="flex items-center gap-3 font-mono text-[11px] font-semibold tabular-nums">
              <span className={deltaColorClass(hoveredHex.deltaPp)}>
                {formatSignedPp(hoveredHex.deltaPp)}
              </span>
              <span className="text-[#D97706]">xP {formatXp(hoveredHex.avgXp)}</span>
            </div>
          </>
        ) : (
          <div className="flex w-full items-center justify-between text-[#64748B]">
            <span className="font-mono text-[11px] tabular-nums">
              {shots.length > 0
                ? `${shots.length.toLocaleString()} FGA plotted · Click any ${mode === "scatter" ? "shot" : "hex"} for SHAP`
                : "No shots match filters"}
            </span>
            <span className="hidden font-mono text-[11px] text-[#94A3B8] sm:inline">
              50×47 ft
            </span>
          </div>
        )}
      </div>

      {/* Authentic Warm Maple Hardwood NBA Half-Court SVG */}
      <div
        className={`relative mx-auto w-full ${
          compact ? "max-w-[460px]" : "max-w-[560px]"
        }`}
      >
        <svg
          viewBox={`${COURT_X_MIN} 0 ${COURT_WIDTH} ${COURT_HEIGHT}`}
          className="h-auto w-full rounded-xl border-2 border-[#D6C3A3] shadow-inner select-none"
          role="img"
          aria-label={`${title} (${shots.length} shots)`}
        >
          <defs>
            {/* Subtle Maple Hardwood Plank Grain Pattern */}
            <pattern
              id={`hardwood-${uid}`}
              width="80"
              height="18"
              patternUnits="userSpaceOnUse"
            >
              <rect width="80" height="18" fill="#F4E7D0" />
              <rect y="0" width="42" height="9" fill="#F0DFC2" fillOpacity="0.65" />
              <rect x="42" y="9" width="38" height="9" fill="#EBD6B3" fillOpacity="0.55" />
              <line x1="0" y1="9" x2="80" y2="9" stroke="#DFC8A2" strokeWidth="0.45" />
              <line x1="0" y1="18" x2="80" y2="18" stroke="#DFC8A2" strokeWidth="0.45" />
            </pattern>

            <radialGradient id={`courtSheen-${uid}`} cx="50%" cy="85%" r="65%">
              <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.32" />
              <stop offset="100%" stopColor="#D6B98C" stopOpacity="0.16" />
            </radialGradient>
          </defs>

          {/* Maple Floor */}
          <rect
            x={COURT_X_MIN}
            y={0}
            width={COURT_WIDTH}
            height={COURT_HEIGHT}
            fill={`url(#hardwood-${uid})`}
          />
          <rect
            x={COURT_X_MIN}
            y={0}
            width={COURT_WIDTH}
            height={COURT_HEIGHT}
            fill={`url(#courtSheen-${uid})`}
          />

          {/* Authentic Center-Court NBA Franchise Logo Watermark */}
          {teamId ? (
            <image
              href={getTeamLogoUrl(teamId)}
              x={-48}
              y={-42}
              width={96}
              height={96}
              opacity={0.2}
              preserveAspectRatio="xMidYMid meet"
              pointerEvents="none"
            />
          ) : (
            teamTricode && (
              <text
                x={0}
                y={34}
                textAnchor="middle"
                fill={brand.primary}
                fillOpacity="0.14"
                fontSize="26"
                fontWeight="800"
                fontFamily="monospace"
                letterSpacing="0.12em"
              >
                {teamTricode}
              </text>
            )
          )}

          {/* NBA Painted Key with Subtle Team Color Fill */}
          <rect
            x={-PAINT_HALF_W}
            y={paintTopSvgY}
            width={PAINT_HALF_W * 2}
            height={baselineSvgY - paintTopSvgY}
            fill={brand.primary}
            fillOpacity="0.11"
          />

          {/* Official NBA Court Lines (exact 1 unit = 0.1 ft) */}
          <g
            fill="none"
            stroke="#1E293B"
            strokeOpacity="0.52"
            strokeWidth="1.6"
            strokeLinecap="round"
          >
            {/* Outer Half-Court Frame */}
            <rect
              x={COURT_X_MIN}
              y={0}
              width={COURT_WIDTH}
              height={COURT_HEIGHT}
              strokeWidth="2.2"
            />

            {/* Half-Court Center Circle */}
            <path d="M -60 0 A 60 60 0 0 0 60 0" />
            <path d="M -20 0 A 20 20 0 0 0 20 0" />

            {/* Paint / Key Outline + Inner Lane Lines */}
            <rect
              x={-PAINT_HALF_W}
              y={paintTopSvgY}
              width={PAINT_HALF_W * 2}
              height={baselineSvgY - paintTopSvgY}
            />
            <line
              x1={-60}
              y1={paintTopSvgY}
              x2={-60}
              y2={baselineSvgY}
              strokeOpacity="0.35"
            />
            <line
              x1={60}
              y1={paintTopSvgY}
              x2={60}
              y2={baselineSvgY}
              strokeOpacity="0.35"
            />

            {/* Authentic NBA Lane Hash Marks */}
            {LANE_HASH_Y.map((ly) => {
              const sy = COURT_Y_MAX - ly;
              return (
                <g key={ly} strokeOpacity="0.45">
                  <line x1={-PAINT_HALF_W - 6} y1={sy} x2={-PAINT_HALF_W} y2={sy} />
                  <line x1={PAINT_HALF_W} y1={sy} x2={PAINT_HALF_W + 6} y2={sy} />
                </g>
              );
            })}

            {/* Free Throw Circle (center (0, 142.5), radius 60) */}
            <path
              d={`M ${-FT_CIRCLE_RADIUS} ${paintTopSvgY} A ${FT_CIRCLE_RADIUS} ${FT_CIRCLE_RADIUS} 0 0 1 ${FT_CIRCLE_RADIUS} ${paintTopSvgY}`}
            />
            <path
              d={`M ${-FT_CIRCLE_RADIUS} ${paintTopSvgY} A ${FT_CIRCLE_RADIUS} ${FT_CIRCLE_RADIUS} 0 0 0 ${FT_CIRCLE_RADIUS} ${paintTopSvgY}`}
              strokeDasharray="6 6"
              strokeOpacity="0.45"
            />

            {/* Restricted Area Arc (radius 40 centered at hoop (0, 0)) */}
            <path
              d={`M ${-RA_RADIUS} ${hoopSvgY} A ${RA_RADIUS} ${RA_RADIUS} 0 0 1 ${RA_RADIUS} ${hoopSvgY}`}
            />

            {/* Corner 3 Lines (x = ±220 to exact arc junction y ≈ 89.48) */}
            <line
              x1={-CORNER_3_X}
              y1={baselineSvgY}
              x2={-CORNER_3_X}
              y2={cornerJoinSvgY}
            />
            <line
              x1={CORNER_3_X}
              y1={baselineSvgY}
              x2={CORNER_3_X}
              y2={cornerJoinSvgY}
            />

            {/* 3-Point Arc (radius 237.5 centered at hoop (0, 0)) */}
            <path
              d={`M ${-CORNER_3_X} ${cornerJoinSvgY} A ${THREE_ARC_RADIUS} ${THREE_ARC_RADIUS} 0 0 1 ${CORNER_3_X} ${cornerJoinSvgY}`}
            />

            {/* Backboard (-30..30 at y = -7.5), Stanchion, and NBA Orange Rim */}
            <line
              x1={-30}
              y1={backboardSvgY}
              x2={30}
              y2={backboardSvgY}
              stroke="#334155"
              strokeOpacity="0.9"
              strokeWidth="3"
            />
            <line
              x1={0}
              y1={backboardSvgY}
              x2={0}
              y2={hoopSvgY + HOOP_RADIUS}
              stroke="#EA580C"
              strokeOpacity="0.9"
              strokeWidth="2"
            />
            <circle
              cx={HOOP_X}
              cy={hoopSvgY}
              r={HOOP_RADIUS}
              fill="#EA580C"
              fillOpacity="0.12"
              stroke="#EA580C"
              strokeOpacity="1"
              strokeWidth="2.4"
            />
          </g>

          {/* DATA LAYER: HEXBIN */}
          {mode === "hexbin" && (
            <g>
              {hexCells.map((cell) => {
                const isSelected = selectedHexKey === cell.key;
                const isHovered = hoveredHex?.key === cell.key;
                const r = HEX_RADIUS * cell.scale;
                const fill = deltaToHexColor(cell.deltaPp);
                return (
                  <polygon
                    key={cell.key}
                    points={hexPolygonPoints(cell.svgX, cell.svgY, r)}
                    fill={fill}
                    fillOpacity={isSelected || isHovered ? 0.96 : 0.84}
                    stroke={isSelected ? "#0F172A" : isHovered ? "#1D4ED8" : "#FFFDF9"}
                    strokeWidth={isSelected ? 2.6 : isHovered ? 1.9 : 1.1}
                    className="cursor-pointer transition-opacity"
                    onMouseEnter={() => setHoveredHex(cell)}
                    onMouseLeave={() => setHoveredHex(null)}
                    onClick={() => onSelectHex?.(cell)}
                  />
                );
              })}
            </g>
          )}

          {/* DATA LAYER: SCATTER */}
          {mode === "scatter" && (
            <g>
              {shots.map((shot) => {
                const sx = toSvgX(shot.loc_x);
                const sy = toSvgY(shot.loc_y);
                const isSelected = shot.shot_id === selectedShotId;
                const isHovered = hoveredShot?.shot_id === shot.shot_id;
                const isHeave = shot.is_heave_excluded === 1;
                const baseRadius = compact ? 3.9 : 4.5;
                const radius = isSelected ? 6.6 : isHovered ? 6.1 : baseRadius;

                if (isHeave) {
                  const d = radius + 1.2;
                  return (
                    <polygon
                      key={shot.shot_id}
                      points={`${sx},${sy - d} ${sx + d},${sy} ${sx},${sy + d} ${sx - d},${sy}`}
                      fill={shot.shot_made ? "#D97706" : "#FFFBEB"}
                      fillOpacity={0.95}
                      stroke="#B45309"
                      strokeWidth={isSelected ? 2.4 : 1.6}
                      className="cursor-pointer"
                      onMouseEnter={() => setHoveredShot(shot)}
                      onMouseLeave={() => setHoveredShot(null)}
                      onClick={() => onSelectShot?.(shot)}
                    />
                  );
                }

                // Dual channel: Made = solid Emerald dot, Miss = crisp hollow Crimson ring
                return (
                  <circle
                    key={shot.shot_id}
                    cx={sx}
                    cy={sy}
                    r={radius}
                    fill={shot.shot_made ? "#059669" : "#FFFDF9"}
                    fillOpacity={shot.shot_made ? (isSelected ? 1 : 0.86) : 0.72}
                    stroke={
                      isSelected
                        ? "#0F172A"
                        : shot.shot_made
                          ? "#065F46"
                          : "#DC2626"
                    }
                    strokeWidth={isSelected ? 2.2 : shot.shot_made ? 0.9 : 1.65}
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredShot(shot)}
                    onMouseLeave={() => setHoveredShot(null)}
                    onClick={() => onSelectShot?.(shot)}
                  />
                );
              })}
            </g>
          )}

          {/* Animated Target Reticle for Active SHAP Shot */}
          {selectedShot && (
            <g pointerEvents="none">
              <motion.circle
                key={`ring-${selectedShot.shot_id}`}
                cx={toSvgX(selectedShot.loc_x)}
                cy={toSvgY(selectedShot.loc_y)}
                initial={{ r: 6, opacity: 0.9 }}
                animate={{ r: 13.5, opacity: 1 }}
                transition={{ type: "spring", stiffness: 260, damping: 20 }}
                fill="none"
                stroke="#0F172A"
                strokeWidth="2.1"
                strokeDasharray="4 3"
              />
              <motion.circle
                key={`dot-${selectedShot.shot_id}`}
                cx={toSvgX(selectedShot.loc_x)}
                cy={toSvgY(selectedShot.loc_y)}
                initial={{ r: 3 }}
                animate={{ r: 5.8 }}
                transition={{ type: "spring", stiffness: 320, damping: 20 }}
                fill={selectedShot.shot_made ? "#059669" : "#DC2626"}
                stroke="#FFFFFF"
                strokeWidth="2.2"
              />
            </g>
          )}
        </svg>
      </div>

      {/* Minimal Legend Strip */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#E5E2DC] pt-2.5 text-[11px] text-[#475569]">
        {mode === "scatter" ? (
          <div className="flex flex-wrap items-center gap-4">
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-[#059669]" />
              <span>Make</span>
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full border-2 border-[#DC2626] bg-white" />
              <span>Miss</span>
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rotate-45 border border-[#B45309] bg-[#FDE68A]" />
              <span>Heave</span>
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full border border-dashed border-[#0F172A]" />
              <span>SHAP</span>
            </span>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3 font-mono">
            <span className="font-sans font-medium text-[#0F172A]">FG% − xFG%:</span>
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#B91C1C]" />
              <span>≤-12pp</span>
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#64748B]" />
              <span>0</span>
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#047857]" />
              <span>≥+12pp</span>
            </span>
          </div>
        )}
        <span className="font-mono text-[11px] text-[#94A3B8]">
          x [-250, 250] · y [-47.5, 422.5]
        </span>
      </div>
    </section>
  );
}
