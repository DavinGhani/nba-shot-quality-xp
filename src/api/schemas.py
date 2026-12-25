"""Pydantic v2 response schemas sesuai kontrak API di design.md Section 3."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"
    engine_loaded: bool
    db_path: str


class TeamMetaItem(BaseModel):
    team_id: int
    tricode: str
    name: str


class PlayerMetaItem(BaseModel):
    player_id: int
    player_name: str
    team_id: int
    team_tricode: str
    fga: int


class MetaResponse(BaseModel):
    last_updated_wib: str | None = None
    last_updated_utc: str | None = None
    last_run_status: str | None = None
    active_season: str
    total_games: int
    total_shots: int
    clean_shots: int
    heave_excluded_shots: int
    min_game_date: str | None = None
    max_game_date: str | None = None
    seasons: list[str]
    shot_zones: list[str]
    shot_families: list[str]
    teams: list[TeamMetaItem]
    players: list[PlayerMetaItem]


class PlayerKpiSummary(BaseModel):
    fga: int
    fgm: int
    actual_fg_pct: float
    xfg_pct: float
    delta_fg_pp: float
    avg_xp: float
    points_added: float
    three_pt_fga: int
    three_pt_fgm: int


class ZoneSummaryItem(BaseModel):
    shot_zone: str
    fga: int
    fgm: int
    fga_share_pct: float
    actual_fg_pct: float
    xfg_pct: float
    delta_fg_pp: float
    avg_xp: float
    points_added: float


class ShotPointItem(BaseModel):
    shot_id: str
    game_id: str
    event_id: int
    game_date: str
    opponent_team_id: int
    opponent_tricode: str
    period: int
    seconds_rem_period: float
    is_clutch_2m: int
    loc_x: float
    loc_y: float
    dist_ft: float
    shot_angle_deg: float
    shot_zone: str
    shot_family: str
    action_key: str
    raw_action_text: str
    shot_value: int
    shot_made: int
    actual_points: int
    is_heave_excluded: int
    xfg_prob: float
    xp: float
    points_added: float


class PlayerShotsResponse(BaseModel):
    player_id: int
    player_name: str
    team_id: int
    team_tricode: str
    season: str
    include_heaves: bool
    heaves_excluded_count: int
    summary: PlayerKpiSummary
    zone_breakdown: list[ZoneSummaryItem]
    shots: list[ShotPointItem]


class ShapGroupFactor(BaseModel):
    factor: str
    impact_pp: float


class ShapFeatureItem(BaseModel):
    feature: str
    value: str
    impact_pp: float


class ShotExplainMetadata(BaseModel):
    shot_id: str
    game_id: str
    event_id: int
    game_date: str
    season: str
    player_id: int
    player_name: str
    team_id: int
    team_tricode: str
    opponent_team_id: int
    opponent_tricode: str
    period: int
    seconds_rem_period: float
    is_clutch_2m: int
    loc_x: float
    loc_y: float
    dist_ft: float
    shot_angle_deg: float
    shot_zone: str
    shot_family: str
    action_key: str
    raw_action_text: str
    shot_value: int
    shot_made: int
    actual_points: int
    is_heave_excluded: int
    xfg_prob: float
    xp: float
    points_added: float


class ShotExplainResponse(BaseModel):
    shot_id: str
    baseline_pct: float
    xfg_pct: float
    total_delta_pp: float
    grouped_factors: list[ShapGroupFactor] = Field(
        ..., description="4 grup faktor basket aditif terhadap total_delta_pp"
    )
    top_features: list[ShapFeatureItem] = Field(
        ..., description="Detail teknis fitur mentah teratas"
    )
    shot: ShotExplainMetadata


class LeaderboardRow(BaseModel):
    rank: int
    player_id: int
    player_name: str
    team_id: int
    team_tricode: str
    games: int
    fga: int
    fgm: int
    actual_fg_pct: float
    xfg_pct: float
    delta_fg_pp: float
    avg_xp: float
    points_added: float


class LeaderboardResponse(BaseModel):
    season: str
    scope: Literal["season", "latest_day"]
    latest_game_date: str | None = None
    min_fga: int
    sort_by: str
    order: Literal["desc", "asc"]
    include_heaves: bool
    total_players: int
    items: list[LeaderboardRow]


class TeamSummaryItem(BaseModel):
    team_id: int
    team_tricode: str
    team_name: str
    games: int
    off_fga: int
    off_fgm: int
    off_actual_fg_pct: float
    off_xfg_pct: float
    off_xp: float
    off_pts_added: float
    def_fga: int
    def_fgm: int
    def_actual_fg_allowed: float
    def_xfg_allowed: float
    def_xp_allowed: float
    def_pts_saved: float
    net_xp_diff: float


class TeamsSummaryResponse(BaseModel):
    season: str
    include_heaves: bool
    league_avg_xp: float
    league_avg_xfg_pct: float
    league_avg_fg_pct: float
    teams: list[TeamSummaryItem]


class TeamShotDietItem(BaseModel):
    shot_zone: str
    fga: int
    fgm: int
    team_share_pct: float
    league_share_pct: float
    share_diff_pp: float
    actual_fg_pct: float
    xfg_pct: float
    delta_fg_pp: float
    avg_xp: float
    points_added: float


class TeamPlayerDrilldownItem(BaseModel):
    player_id: int
    player_name: str
    team_tricode: str
    games: int
    fga: int
    fgm: int
    actual_fg_pct: float
    xfg_pct: float
    delta_fg_pp: float
    avg_xp: float
    points_added: float


class TeamShotMapPoint(BaseModel):
    shot_id: str
    loc_x: float
    loc_y: float
    shot_made: int
    shot_value: int
    xfg_prob: float
    xp: float
    shot_zone: str
    action_key: str
    player_name: str
    game_date: str
    is_heave_excluded: int


class TeamDetailResponse(BaseModel):
    team_id: int
    team_tricode: str
    team_name: str
    season: str
    mode: Literal["offense", "defense"]
    include_heaves: bool
    summary: TeamSummaryItem
    shot_diet: list[TeamShotDietItem]
    players: list[TeamPlayerDrilldownItem]
    total_shots_in_mode: int
    shots: list[TeamShotMapPoint]
