export interface TeamMetaItem {
  team_id: number;
  tricode: string;
  name: string;
}

export interface PlayerMetaItem {
  player_id: number;
  player_name: string;
  team_id: number;
  team_tricode: string;
  fga: number;
}

export interface MetaResponse {
  last_updated_wib: string | null;
  last_updated_utc: string | null;
  last_run_status: string | null;
  active_season: string;
  total_games: number;
  total_shots: number;
  clean_shots: number;
  heave_excluded_shots: number;
  min_game_date: string | null;
  max_game_date: string | null;
  seasons: string[];
  shot_zones: string[];
  shot_families: string[];
  teams: TeamMetaItem[];
  players: PlayerMetaItem[];
}

export interface PlayerKpiSummary {
  fga: number;
  fgm: number;
  actual_fg_pct: number;
  xfg_pct: number;
  delta_fg_pp: number;
  avg_xp: number;
  points_added: number;
  three_pt_fga: number;
  three_pt_fgm: number;
}

export interface ZoneSummaryItem {
  shot_zone: string;
  fga: number;
  fgm: number;
  fga_share_pct: number;
  actual_fg_pct: number;
  xfg_pct: number;
  delta_fg_pp: number;
  avg_xp: number;
  points_added: number;
}

export interface ShotPointItem {
  shot_id: string;
  game_id: string;
  event_id: number;
  game_date: string;
  opponent_team_id: number;
  opponent_tricode: string;
  period: number;
  seconds_rem_period: number;
  is_clutch_2m: number;
  loc_x: number;
  loc_y: number;
  dist_ft: number;
  shot_angle_deg: number;
  shot_zone: string;
  shot_family: string;
  action_key: string;
  raw_action_text: string;
  shot_value: number;
  shot_made: number;
  actual_points: number;
  is_heave_excluded: number;
  xfg_prob: number;
  xp: number;
  points_added: number;
}

export interface PlayerShotsResponse {
  player_id: number;
  player_name: string;
  team_id: number;
  team_tricode: string;
  season: string;
  include_heaves: boolean;
  heaves_excluded_count: number;
  summary: PlayerKpiSummary;
  zone_breakdown: ZoneSummaryItem[];
  shots: ShotPointItem[];
}

export interface ShapGroupFactor {
  factor: string;
  impact_pp: number;
}

export interface ShapFeatureItem {
  feature: string;
  value: string;
  impact_pp: number;
}

export interface ShotExplainMetadata extends ShotPointItem {
  season: string;
  player_id: number;
  player_name: string;
  team_id: number;
  team_tricode: string;
}

export interface ShotExplainResponse {
  shot_id: string;
  baseline_pct: number;
  xfg_pct: number;
  total_delta_pp: number;
  grouped_factors: ShapGroupFactor[];
  top_features: ShapFeatureItem[];
  shot: ShotExplainMetadata;
}

export interface LeaderboardRow {
  rank: number;
  player_id: number;
  player_name: string;
  team_id: number;
  team_tricode: string;
  games: number;
  fga: number;
  fgm: number;
  actual_fg_pct: number;
  xfg_pct: number;
  delta_fg_pp: number;
  avg_xp: number;
  points_added: number;
}

export interface LeaderboardResponse {
  season: string;
  scope: "season" | "latest_day";
  latest_game_date: string | null;
  min_fga: number;
  sort_by: string;
  order: "desc" | "asc";
  include_heaves: boolean;
  total_players: number;
  items: LeaderboardRow[];
}

export interface TeamSummaryItem {
  team_id: number;
  team_tricode: string;
  team_name: string;
  games: number;
  off_fga: number;
  off_fgm: number;
  off_actual_fg_pct: number;
  off_xfg_pct: number;
  off_xp: number;
  off_pts_added: number;
  def_fga: number;
  def_fgm: number;
  def_actual_fg_allowed: number;
  def_xfg_allowed: number;
  def_xp_allowed: number;
  def_pts_saved: number;
  net_xp_diff: number;
}

export interface TeamsSummaryResponse {
  season: string;
  include_heaves: boolean;
  league_avg_xp: number;
  league_avg_xfg_pct: number;
  league_avg_fg_pct: number;
  teams: TeamSummaryItem[];
}

export interface TeamShotDietItem {
  shot_zone: string;
  fga: number;
  fgm: number;
  team_share_pct: number;
  league_share_pct: number;
  share_diff_pp: number;
  actual_fg_pct: number;
  xfg_pct: number;
  delta_fg_pp: number;
  avg_xp: number;
  points_added: number;
}

export interface TeamPlayerDrilldownItem {
  player_id: number;
  player_name: string;
  team_tricode: string;
  games: number;
  fga: number;
  fgm: number;
  actual_fg_pct: number;
  xfg_pct: number;
  delta_fg_pp: number;
  avg_xp: number;
  points_added: number;
}

export interface TeamShotMapPoint {
  shot_id: string;
  loc_x: number;
  loc_y: number;
  shot_made: number;
  shot_value: number;
  xfg_prob: number;
  xp: number;
  shot_zone: string;
  action_key: string;
  player_name: string;
  game_date: string;
  is_heave_excluded: number;
}

export interface TeamDetailResponse {
  team_id: number;
  team_tricode: string;
  team_name: string;
  season: string;
  mode: "offense" | "defense";
  include_heaves: boolean;
  summary: TeamSummaryItem;
  shot_diet: TeamShotDietItem[];
  players: TeamPlayerDrilldownItem[];
  total_shots_in_mode: number;
  shots: TeamShotMapPoint[];
}

export interface CourtShotInput {
  shot_id: string;
  loc_x: number;
  loc_y: number;
  shot_made: number;
  shot_value: number;
  xfg_prob: number;
  xp: number;
  shot_zone: string;
  action_key: string;
  game_date: string;
  is_heave_excluded: number;
  player_name?: string;
  opponent_tricode?: string;
  period?: number;
  seconds_rem_period?: number;
  dist_ft?: number;
}
