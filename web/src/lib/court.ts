import type { CourtShotInput } from "./types";

/**
 * Spesifikasi resmi sistem koordinat half-court NBA (1 unit = 0.1 ft)
 * sesuai design.md Section 4.2:
 * - x ∈ [-250, 250] (lebar 500 unit = 50 ft)
 * - y ∈ [-47.5, 422.5] (tinggi 470 unit = 47 ft)
 * - Ring di (0, 0), ditampilkan di bagian bawah lapangan: svgY = 422.5 - loc_y
 */
export const COURT_X_MIN = -250;
export const COURT_X_MAX = 250;
export const COURT_Y_MIN = -47.5;
export const COURT_Y_MAX = 422.5;
export const COURT_WIDTH = 500;
export const COURT_HEIGHT = 470;

export const HOOP_X = 0;
export const HOOP_Y = 0;
export const HOOP_RADIUS = 7.5;
export const BACKBOARD_Y = -7.5;
export const RA_RADIUS = 40;
export const PAINT_HALF_W = 80;
export const PAINT_TOP_Y = 142.5;
export const FT_CIRCLE_RADIUS = 60;
export const CORNER_3_X = 220;
export const THREE_ARC_RADIUS = 237.5;
// Titik potong persis garis corner-3 (x = ±220) dengan busur 3pt (r = 237.5): ~89.48 unit
export const CORNER_3_JOIN_Y = Math.sqrt(
  THREE_ARC_RADIUS * THREE_ARC_RADIUS - CORNER_3_X * CORNER_3_X,
);

export function toSvgX(locX: number): number {
  return Math.max(COURT_X_MIN + 4, Math.min(COURT_X_MAX - 4, locX));
}

export function toSvgY(locY: number): number {
  const clampedY = Math.max(COURT_Y_MIN + 4, Math.min(COURT_Y_MAX - 6, locY));
  return COURT_Y_MAX - clampedY;
}

export interface HexBinCell {
  key: string;
  cx: number;
  cy: number;
  svgX: number;
  svgY: number;
  fga: number;
  fgm: number;
  actualFgPct: number;
  xfgPct: number;
  deltaPp: number;
  avgXp: number;
  pointsAdded: number;
  scale: number;
  shots: CourtShotInput[];
}

const SQRT3 = Math.sqrt(3);

function cubeRound(qf: number, rf: number): [number, number] {
  const sf = -qf - rf;
  let q = Math.round(qf);
  let r = Math.round(rf);
  const s = Math.round(sf);

  const dq = Math.abs(q - qf);
  const dr = Math.abs(r - rf);
  const ds = Math.abs(s - sf);

  if (dq > dr && dq > ds) {
    q = -r - s;
  } else if (dr > ds) {
    r = -q - s;
  }
  return [q, r];
}

/**
 * Agregasi tembakan ke grid hexagonal pointy-top dalam satuan koordinat NBA (1 unit = 0.1 ft).
 * Setiap cell menyimpan array shots aslinya agar klik hexbin bisa langsung memicu SHAP explain.
 */
export function buildHexBins(shots: CourtShotInput[], hexRadius = 15.5): HexBinCell[] {
  if (shots.length === 0) return [];

  const buckets = new Map<string, { q: number; r: number; shots: CourtShotInput[] }>();

  for (const s of shots) {
    const x = Math.max(COURT_X_MIN + 6, Math.min(COURT_X_MAX - 6, s.loc_x));
    const y = Math.max(COURT_Y_MIN + 6, Math.min(COURT_Y_MAX - 8, s.loc_y));

    const qf = ((SQRT3 / 3) * x - (1 / 3) * y) / hexRadius;
    const rf = ((2 / 3) * y) / hexRadius;
    const [q, r] = cubeRound(qf, rf);
    const key = `${q}:${r}`;

    const existing = buckets.get(key);
    if (existing) {
      existing.shots.push(s);
    } else {
      buckets.set(key, { q, r, shots: [s] });
    }
  }

  let maxFga = 1;
  for (const b of buckets.values()) {
    if (b.shots.length > maxFga) maxFga = b.shots.length;
  }

  const cells: HexBinCell[] = [];
  for (const [key, b] of buckets.entries()) {
    const fga = b.shots.length;
    const fgm = b.shots.reduce((acc, s) => acc + s.shot_made, 0);
    const sumXfg = b.shots.reduce((acc, s) => acc + s.xfg_prob, 0);
    const sumXp = b.shots.reduce((acc, s) => acc + s.xp, 0);
    const sumPa = b.shots.reduce(
      (acc, s) => acc + (s.shot_made * s.shot_value - s.xp),
      0,
    );

    const actualFgPct = (fgm / fga) * 100;
    const xfgPct = (sumXfg / fga) * 100;
    const deltaPp = actualFgPct - xfgPct;

    const cx = hexRadius * SQRT3 * (b.q + b.r / 2);
    const cy = hexRadius * 1.5 * b.r;
    const normVol = Math.sqrt(fga / maxFga);
    const scale = 0.44 + normVol * 0.52;

    cells.push({
      key,
      cx,
      cy,
      svgX: toSvgX(cx),
      svgY: toSvgY(cy),
      fga,
      fgm,
      actualFgPct,
      xfgPct,
      deltaPp,
      avgXp: sumXp / fga,
      pointsAdded: sumPa,
      scale,
      shots: b.shots,
    });
  }

  // Gambar hex kecil lebih dulu agar hex volume besar & terpilih selalu tajam
  cells.sort((a, b) => a.fga - b.fga);
  return cells;
}

export function hexPolygonPoints(svgX: number, svgY: number, radius: number): string {
  const pts: string[] = [];
  for (let i = 0; i < 6; i++) {
    const angle = (Math.PI / 180) * (60 * i - 30);
    const px = svgX + radius * Math.cos(angle);
    const py = svgY + radius * Math.sin(angle);
    pts.push(`${px.toFixed(2)},${py.toFixed(2)}`);
  }
  return pts.join(" ");
}

/**
 * Diverging color ramp for Hexbin (Actual FG% - xFG% in pp) tuned for crisp contrast
 * on Warm Maple Hardwood (#F4E7D0).
 */
export function deltaToHexColor(deltaPp: number): string {
  if (deltaPp >= 12) return "#047857";
  if (deltaPp >= 5) return "#059669";
  if (deltaPp >= 1.5) return "#10B981";
  if (deltaPp > -1.5) return "#64748B";
  if (deltaPp > -5) return "#EF4444";
  if (deltaPp > -12) return "#DC2626";
  return "#B91C1C";
}
