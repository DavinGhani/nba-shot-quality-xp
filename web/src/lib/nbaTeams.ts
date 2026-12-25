export interface NbaTeamBrand {
  tricode: string;
  primary: string;
  secondary: string;
  inkOnPrimary: string;
}

const DEFAULT_TEAM: NbaTeamBrand = {
  tricode: "NBA",
  primary: "#1D4ED8",
  secondary: "#EA580C",
  inkOnPrimary: "#FFFFFF",
};

export const NBA_TEAM_BRANDS: Record<string, NbaTeamBrand> = {
  ATL: { tricode: "ATL", primary: "#C8102E", secondary: "#FDB927", inkOnPrimary: "#FFFFFF" },
  BOS: { tricode: "BOS", primary: "#007A33", secondary: "#BA9653", inkOnPrimary: "#FFFFFF" },
  BKN: { tricode: "BKN", primary: "#111827", secondary: "#94A3B8", inkOnPrimary: "#FFFFFF" },
  CHA: { tricode: "CHA", primary: "#00788C", secondary: "#1D1160", inkOnPrimary: "#FFFFFF" },
  CHI: { tricode: "CHI", primary: "#CE1141", secondary: "#111827", inkOnPrimary: "#FFFFFF" },
  CLE: { tricode: "CLE", primary: "#860038", secondary: "#FDBB30", inkOnPrimary: "#FFFFFF" },
  DAL: { tricode: "DAL", primary: "#00538C", secondary: "#002B5E", inkOnPrimary: "#FFFFFF" },
  DEN: { tricode: "DEN", primary: "#0E2240", secondary: "#FEC524", inkOnPrimary: "#FFFFFF" },
  DET: { tricode: "DET", primary: "#C8102E", secondary: "#1D42BA", inkOnPrimary: "#FFFFFF" },
  GSW: { tricode: "GSW", primary: "#1D428A", secondary: "#FFC72C", inkOnPrimary: "#FFFFFF" },
  HOU: { tricode: "HOU", primary: "#CE1141", secondary: "#111827", inkOnPrimary: "#FFFFFF" },
  IND: { tricode: "IND", primary: "#002D62", secondary: "#FDBB30", inkOnPrimary: "#FFFFFF" },
  LAC: { tricode: "LAC", primary: "#1D428A", secondary: "#C8102E", inkOnPrimary: "#FFFFFF" },
  LAL: { tricode: "LAL", primary: "#552583", secondary: "#FDB927", inkOnPrimary: "#FFFFFF" },
  MEM: { tricode: "MEM", primary: "#5D76A9", secondary: "#12173F", inkOnPrimary: "#FFFFFF" },
  MIA: { tricode: "MIA", primary: "#98002E", secondary: "#F9A01B", inkOnPrimary: "#FFFFFF" },
  MIL: { tricode: "MIL", primary: "#00471B", secondary: "#EEE1C6", inkOnPrimary: "#FFFFFF" },
  MIN: { tricode: "MIN", primary: "#0C2340", secondary: "#78BE20", inkOnPrimary: "#FFFFFF" },
  NOP: { tricode: "NOP", primary: "#0C2340", secondary: "#C8102E", inkOnPrimary: "#FFFFFF" },
  NYK: { tricode: "NYK", primary: "#006BB6", secondary: "#F58426", inkOnPrimary: "#FFFFFF" },
  OKC: { tricode: "OKC", primary: "#007AC1", secondary: "#EF3B24", inkOnPrimary: "#FFFFFF" },
  ORL: { tricode: "ORL", primary: "#0077C0", secondary: "#111827", inkOnPrimary: "#FFFFFF" },
  PHI: { tricode: "PHI", primary: "#006BB6", secondary: "#ED174C", inkOnPrimary: "#FFFFFF" },
  PHX: { tricode: "PHX", primary: "#1D1160", secondary: "#E56020", inkOnPrimary: "#FFFFFF" },
  POR: { tricode: "POR", primary: "#E03A3E", secondary: "#111827", inkOnPrimary: "#FFFFFF" },
  SAC: { tricode: "SAC", primary: "#5A2D81", secondary: "#63727A", inkOnPrimary: "#FFFFFF" },
  SAS: { tricode: "SAS", primary: "#1F2937", secondary: "#9CA3AF", inkOnPrimary: "#FFFFFF" },
  TOR: { tricode: "TOR", primary: "#CE1141", secondary: "#111827", inkOnPrimary: "#FFFFFF" },
  UTA: { tricode: "UTA", primary: "#3E1175", secondary: "#00A9E0", inkOnPrimary: "#FFFFFF" },
  WAS: { tricode: "WAS", primary: "#002B5C", secondary: "#E31837", inkOnPrimary: "#FFFFFF" },
};

export function getTeamBrand(tricode?: string | null): NbaTeamBrand {
  if (!tricode) return DEFAULT_TEAM;
  return NBA_TEAM_BRANDS[tricode.toUpperCase()] ?? DEFAULT_TEAM;
}

export function getPlayerHeadshotUrl(playerId: number): string {
  return `https://cdn.nba.com/headshots/nba/latest/260x190/${playerId}.png`;
}

export function getTeamLogoUrl(teamId: number): string {
  return `https://cdn.nba.com/logos/nba/${teamId}/primary/L/logo.svg`;
}

export function getPlayerInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "NB";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

const SHAP_FACTOR_EN: Record<string, string> = {
  "Lokasi & Jarak": "Location & Distance",
  "Jenis & Gerakan Tembakan": "Shot Type & Mechanics",
  "Alur Permainan & Transisi": "Game Flow & Transition",
  "Situasi Waktu & Clutch": "Clock & Clutch",
};

export function translateShapFactor(factor: string): string {
  return SHAP_FACTOR_EN[factor] ?? factor;
}
