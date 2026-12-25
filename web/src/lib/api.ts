import type {
  LeaderboardResponse,
  MetaResponse,
  PlayerShotsResponse,
  ShotExplainResponse,
  TeamDetailResponse,
  TeamsSummaryResponse,
} from "./types";

const DEFAULT_LOCAL_API_URL = "http://127.0.0.1:8000";
const DEFAULT_PROD_API_URL = "https://nba-shot-quality-api-production.up.railway.app";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configured) {
    return configured.replace(/\/$/, "");
  }
  if (
    typeof window !== "undefined" &&
    window.location.hostname !== "localhost" &&
    window.location.hostname !== "127.0.0.1"
  ) {
    return DEFAULT_PROD_API_URL;
  }
  return DEFAULT_LOCAL_API_URL;
}

export const API_BASE_URL = getApiBaseUrl();

async function apiGet<T>(
  path: string,
  params?: Record<string, string | number | boolean | undefined | null>,
  signal?: AbortSignal,
): Promise<T> {
  const url = new URL(`${getApiBaseUrl()}${path}`);
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== "") {
        url.searchParams.set(k, String(v));
      }
    }
  }

  const res = await fetch(url.toString(), {
    method: "GET",
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // Abaikan jika body bukan JSON
    }
    throw new Error(detail);
  }

  return (await res.json()) as T;
}

export function getMeta(season?: string, signal?: AbortSignal): Promise<MetaResponse> {
  return apiGet<MetaResponse>("/api/meta", { season }, signal);
}

export interface PlayerShotsQuery {
  season?: string;
  date_from?: string;
  date_to?: string;
  period?: number;
  shot_zone?: string;
  shot_family?: string;
  include_heaves?: boolean;
  clutch_only?: boolean;
}

export function getPlayerShots(
  playerId: number,
  query: PlayerShotsQuery = {},
  signal?: AbortSignal,
): Promise<PlayerShotsResponse> {
  return apiGet<PlayerShotsResponse>(
    `/api/players/${playerId}/shots`,
    {
      season: query.season,
      date_from: query.date_from,
      date_to: query.date_to,
      period: query.period,
      shot_zone: query.shot_zone,
      shot_family: query.shot_family,
      include_heaves: query.include_heaves ?? false,
      clutch_only: query.clutch_only ? true : undefined,
    },
    signal,
  );
}

export function getShotExplain(
  shotId: string,
  topN = 8,
  signal?: AbortSignal,
): Promise<ShotExplainResponse> {
  return apiGet<ShotExplainResponse>(
    `/api/shots/${encodeURIComponent(shotId)}/explain`,
    { top_n: topN },
    signal,
  );
}

export interface LeaderboardQuery {
  season?: string;
  scope?: "season" | "latest_day";
  min_fga?: number;
  sort_by?: "points_added" | "delta_fg_pp" | "avg_xp" | "xfg_pct" | "actual_fg_pct" | "fga";
  order?: "desc" | "asc";
  limit?: number;
  search?: string;
  team_id?: number;
  include_heaves?: boolean;
}

export function getLeaderboards(
  query: LeaderboardQuery = {},
  signal?: AbortSignal,
): Promise<LeaderboardResponse> {
  return apiGet<LeaderboardResponse>(
    "/api/leaderboards",
    {
      season: query.season,
      scope: query.scope ?? "season",
      min_fga: query.min_fga,
      sort_by: query.sort_by ?? "points_added",
      order: query.order ?? "desc",
      limit: query.limit ?? 50,
      search: query.search,
      team_id: query.team_id,
      include_heaves: query.include_heaves ?? false,
    },
    signal,
  );
}

export function getTeamsSummary(
  season?: string,
  includeHeaves = false,
  signal?: AbortSignal,
): Promise<TeamsSummaryResponse> {
  return apiGet<TeamsSummaryResponse>(
    "/api/teams/summary",
    { season, include_heaves: includeHeaves },
    signal,
  );
}

export function getTeamDetail(
  teamId: number,
  options: {
    season?: string;
    mode?: "offense" | "defense";
    include_heaves?: boolean;
    shot_limit?: number;
  } = {},
  signal?: AbortSignal,
): Promise<TeamDetailResponse> {
  return apiGet<TeamDetailResponse>(
    `/api/teams/${teamId}/detail`,
    {
      season: options.season,
      mode: options.mode ?? "offense",
      include_heaves: options.include_heaves ?? false,
      shot_limit: options.shot_limit ?? 1200,
    },
    signal,
  );
}
