"""Layer query SQLite read-only yang dioptimalkan untuk seluruh endpoint FastAPI."""

from __future__ import annotations

import sqlite3
from functools import lru_cache
from typing import Any

import pandas as pd
from nba_api.stats.static import teams as static_teams

from src.db import get_db_summary, get_latest_pipeline_run, query_team_summary

CANONICAL_ZONES: tuple[str, ...] = (
    "Restricted Area",
    "In The Paint (Non-RA)",
    "Mid-Range",
    "Left Corner 3",
    "Right Corner 3",
    "Above the Break 3",
    "Backcourt",
)


@lru_cache(maxsize=1)
def get_team_name_lookup() -> dict[int, tuple[str, str]]:
    """Lookup statis lokal team_id -> (tricode, full_name) tanpa panggilan HTTP."""
    return {
        int(t["id"]): (str(t["abbreviation"]), str(t["full_name"]))
        for t in static_teams.get_teams()
    }


def resolve_team_name(team_id: int, fallback_tricode: str = "") -> str:
    info = get_team_name_lookup().get(int(team_id))
    if info:
        return info[1]
    return fallback_tricode or f"Team {team_id}"


def get_available_seasons(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT season FROM shots ORDER BY season DESC"
    ).fetchall()
    return [str(r["season"]) for r in rows]


def resolve_active_season(conn: sqlite3.Connection, requested: str | None = None) -> str:
    if requested:
        return requested
    seasons = get_available_seasons(conn)
    return seasons[0] if seasons else "2026-27"


def fetch_meta(conn: sqlite3.Connection, season: str | None = None) -> dict[str, Any]:
    seasons = get_available_seasons(conn)
    active_season = resolve_active_season(conn, season)
    summary = get_db_summary(conn, season=active_season)
    latest_run = get_latest_pipeline_run(conn)

    # Daftar tim di musim aktif
    team_rows = conn.execute(
        """
        SELECT team_id, MAX(team_tricode) AS tricode
        FROM shots
        WHERE season = ?
        GROUP BY team_id
        ORDER BY tricode ASC
        """,
        (active_season,),
    ).fetchall()
    teams_list = [
        {
            "team_id": int(r["team_id"]),
            "tricode": str(r["tricode"]),
            "name": resolve_team_name(int(r["team_id"]), str(r["tricode"])),
        }
        for r in team_rows
    ]

    # Daftar pemain di musim aktif (single-pass GROUP BY tanpa window sort berat)
    player_rows = conn.execute(
        """
        SELECT
            player_id,
            MAX(
                game_date || '|' || printf('%06d', event_id) || '|' ||
                team_id || '|' || team_tricode || '|' || player_name
            ) AS latest_packed,
            SUM(CASE WHEN is_heave_excluded = 0 THEN 1 ELSE 0 END) AS clean_fga,
            COUNT(*) AS all_fga
        FROM shots
        WHERE season = ?
        GROUP BY player_id
        """,
        (active_season,),
    ).fetchall()
    players_list = []
    for r in player_rows:
        parts = str(r["latest_packed"]).split("|", 4)
        clean_fga = int(r["clean_fga"])
        all_fga = int(r["all_fga"])
        players_list.append(
            {
                "player_id": int(r["player_id"]),
                "player_name": parts[4],
                "team_id": int(parts[2]),
                "team_tricode": parts[3],
                "fga": clean_fga if clean_fga > 0 else all_fga,
            }
        )
    players_list.sort(key=lambda p: (-p["fga"], p["player_name"]))

    fam_rows = conn.execute(
        "SELECT DISTINCT shot_family FROM shots WHERE season = ? ORDER BY shot_family ASC",
        (active_season,),
    ).fetchall()
    shot_families = [str(r["shot_family"]) for r in fam_rows]

    zone_rows = conn.execute(
        "SELECT DISTINCT shot_zone FROM shots WHERE season = ?",
        (active_season,),
    ).fetchall()
    present_zones = {str(r["shot_zone"]) for r in zone_rows}
    ordered_zones = [z for z in CANONICAL_ZONES if z in present_zones]
    for z in sorted(present_zones - set(ordered_zones)):
        ordered_zones.append(z)

    return {
        "last_updated_wib": latest_run["run_timestamp_wib"] if latest_run else None,
        "last_updated_utc": latest_run["run_timestamp_utc"] if latest_run else None,
        "last_run_status": latest_run["status"] if latest_run else None,
        "active_season": active_season,
        "total_games": int(summary.get("total_games", 0) or 0),
        "total_shots": int(summary.get("total_shots", 0) or 0),
        "clean_shots": int(summary.get("clean_shots", 0) or 0),
        "heave_excluded_shots": int(summary.get("heave_excluded_shots", 0) or 0),
        "min_game_date": summary.get("min_game_date"),
        "max_game_date": summary.get("max_game_date"),
        "seasons": seasons,
        "shot_zones": ordered_zones,
        "shot_families": shot_families,
        "teams": teams_list,
        "players": players_list,
    }


def fetch_player_shots(
    conn: sqlite3.Connection,
    *,
    player_id: int,
    season: str,
    date_from: str | None = None,
    date_to: str | None = None,
    period: int | None = None,
    shot_zone: str | None = None,
    shot_family: str | None = None,
    include_heaves: bool = False,
    clutch_only: bool = False,
) -> dict[str, Any] | None:
    # Cek keberadaan pemain pada musim tersebut + ambil tim terbaru
    identity = conn.execute(
        """
        SELECT player_id, player_name, team_id, team_tricode
        FROM shots
        WHERE season = ? AND player_id = ?
        ORDER BY game_date DESC, event_id DESC
        LIMIT 1
        """,
        (season, int(player_id)),
    ).fetchone()
    if identity is None:
        return None

    where_clauses = ["season = ?", "player_id = ?"]
    params: list[Any] = [season, int(player_id)]
    if date_from:
        where_clauses.append("game_date >= ?")
        params.append(date_from)
    if date_to:
        where_clauses.append("game_date <= ?")
        params.append(date_to)
    if period is not None:
        where_clauses.append("period = ?")
        params.append(int(period))
    if shot_zone:
        where_clauses.append("shot_zone = ?")
        params.append(shot_zone)
    if shot_family:
        where_clauses.append("shot_family = ?")
        params.append(shot_family)
    if clutch_only:
        where_clauses.append("is_clutch_2m = 1")

    base_where = " AND ".join(where_clauses)
    heaves_excluded_count = int(
        conn.execute(
            f"SELECT COUNT(*) FROM shots WHERE {base_where} AND is_heave_excluded = 1",
            params,
        ).fetchone()[0]
    )

    if not include_heaves:
        where_clauses.append("is_heave_excluded = 0")
    full_where = " AND ".join(where_clauses)

    rows = conn.execute(
        f"""
        SELECT
            shot_id, game_id, event_id, game_date, opponent_team_id, opponent_tricode,
            period, seconds_rem_period, is_clutch_2m, loc_x, loc_y, dist_ft,
            shot_angle_deg, shot_zone, shot_family, action_key, raw_action_text,
            shot_value, shot_made, actual_points, is_heave_excluded,
            xfg_prob, xp, points_added
        FROM shots
        WHERE {full_where}
        ORDER BY game_date DESC, game_id DESC, period ASC, seconds_rem_period DESC, event_id ASC
        """,
        params,
    ).fetchall()

    shots = [dict(r) for r in rows]
    fga = len(shots)

    if fga == 0:
        summary = {
            "fga": 0,
            "fgm": 0,
            "actual_fg_pct": 0.0,
            "xfg_pct": 0.0,
            "delta_fg_pp": 0.0,
            "avg_xp": 0.0,
            "points_added": 0.0,
            "three_pt_fga": 0,
            "three_pt_fgm": 0,
        }
        zone_breakdown: list[dict[str, Any]] = []
    else:
        fgm = sum(int(s["shot_made"]) for s in shots)
        sum_xfg = sum(float(s["xfg_prob"]) for s in shots)
        sum_xp = sum(float(s["xp"]) for s in shots)
        sum_pa = sum(float(s["points_added"]) for s in shots)
        three_fga = sum(1 for s in shots if int(s["shot_value"]) == 3)
        three_fgm = sum(int(s["shot_made"]) for s in shots if int(s["shot_value"]) == 3)

        actual_fg_pct = 100.0 * fgm / fga
        xfg_pct = 100.0 * sum_xfg / fga
        summary = {
            "fga": fga,
            "fgm": fgm,
            "actual_fg_pct": round(actual_fg_pct, 2),
            "xfg_pct": round(xfg_pct, 2),
            "delta_fg_pp": round(actual_fg_pct - xfg_pct, 2),
            "avg_xp": round(sum_xp / fga, 4),
            "points_added": round(sum_pa, 2),
            "three_pt_fga": three_fga,
            "three_pt_fgm": three_fgm,
        }

        # Agregasi per shot_zone
        by_zone: dict[str, list[dict[str, Any]]] = {}
        for s in shots:
            by_zone.setdefault(str(s["shot_zone"]), []).append(s)

        zone_order = [z for z in CANONICAL_ZONES if z in by_zone] + sorted(
            set(by_zone.keys()) - set(CANONICAL_ZONES)
        )
        zone_breakdown = []
        for z in zone_order:
            z_shots = by_zone[z]
            z_fga = len(z_shots)
            z_fgm = sum(int(s["shot_made"]) for s in z_shots)
            z_fg = 100.0 * z_fgm / z_fga
            z_xfg = 100.0 * sum(float(s["xfg_prob"]) for s in z_shots) / z_fga
            zone_breakdown.append(
                {
                    "shot_zone": z,
                    "fga": z_fga,
                    "fgm": z_fgm,
                    "fga_share_pct": round(100.0 * z_fga / fga, 2),
                    "actual_fg_pct": round(z_fg, 2),
                    "xfg_pct": round(z_xfg, 2),
                    "delta_fg_pp": round(z_fg - z_xfg, 2),
                    "avg_xp": round(sum(float(s["xp"]) for s in z_shots) / z_fga, 4),
                    "points_added": round(sum(float(s["points_added"]) for s in z_shots), 2),
                }
            )

    return {
        "player_id": int(identity["player_id"]),
        "player_name": str(identity["player_name"]),
        "team_id": int(identity["team_id"]),
        "team_tricode": str(identity["team_tricode"]),
        "season": season,
        "include_heaves": include_heaves,
        "heaves_excluded_count": heaves_excluded_count,
        "summary": summary,
        "zone_breakdown": zone_breakdown,
        "shots": shots,
    }


def fetch_game_shots_for_explain(
    conn: sqlite3.Connection,
    shot_id: str,
) -> tuple[dict[str, Any], pd.DataFrame] | None:
    """
    Ambil metadata 1 tembakan target dan seluruh tembakan pada game_id yang sama
    untuk rekonstruksi 43 fitur kausal (build_all_features) sebelum SHAP explain.
    """
    target_row = conn.execute(
        "SELECT * FROM shots WHERE shot_id = ?",
        (shot_id,),
    ).fetchone()
    if target_row is None:
        return None

    target_meta = dict(target_row)
    game_id = str(target_meta["game_id"])
    game_rows = conn.execute(
        "SELECT * FROM shots WHERE game_id = ?",
        (game_id,),
    ).fetchall()
    game_df = pd.DataFrame([dict(r) for r in game_rows])
    return target_meta, game_df


def fetch_leaderboards(
    conn: sqlite3.Connection,
    *,
    season: str,
    scope: str = "season",
    min_fga: int | None = None,
    sort_by: str = "points_added",
    order: str = "desc",
    limit: int = 50,
    search: str | None = None,
    team_id: int | None = None,
    include_heaves: bool = False,
) -> dict[str, Any]:
    effective_min_fga = (
        int(min_fga) if min_fga is not None else (5 if scope == "latest_day" else 100)
    )
    sort_col_map = {
        "points_added": "points_added",
        "delta_fg_pp": "delta_fg_pp",
        "avg_xp": "avg_xp",
        "xfg_pct": "xfg_pct",
        "actual_fg_pct": "actual_fg_pct",
        "fga": "fga",
    }
    sort_col = sort_col_map.get(sort_by, "points_added")
    sort_dir = "ASC" if str(order).lower() == "asc" else "DESC"

    latest_date_row = conn.execute(
        "SELECT MAX(game_date) AS max_date FROM shots WHERE season = ?",
        (season,),
    ).fetchone()
    latest_game_date = latest_date_row["max_date"] if latest_date_row else None

    where_clauses = ["season = ?"]
    params: list[Any] = [season]
    if not include_heaves:
        where_clauses.append("is_heave_excluded = 0")
    if scope == "latest_day" and latest_game_date:
        where_clauses.append("game_date = ?")
        params.append(latest_game_date)
    if team_id is not None:
        where_clauses.append("team_id = ?")
        params.append(int(team_id))

    where_sql = " AND ".join(where_clauses)

    sql = f"""
        SELECT
            player_id,
            MAX(
                game_date || '|' || printf('%06d', event_id) || '|' ||
                team_id || '|' || team_tricode || '|' || player_name
            ) AS latest_packed,
            COUNT(DISTINCT game_id) AS games,
            COUNT(*) AS fga,
            SUM(shot_made) AS fgm,
            ROUND(100.0 * AVG(shot_made), 2) AS actual_fg_pct,
            ROUND(100.0 * AVG(xfg_prob), 2) AS xfg_pct,
            ROUND(100.0 * (AVG(shot_made) - AVG(xfg_prob)), 2) AS delta_fg_pp,
            ROUND(AVG(xp), 4) AS avg_xp,
            ROUND(SUM(points_added), 2) AS points_added
        FROM shots
        WHERE {where_sql}
        GROUP BY player_id
        HAVING COUNT(*) >= ?
    """
    raw_rows = conn.execute(sql, [*params, effective_min_fga]).fetchall()

    search_q = search.strip().lower() if search and search.strip() else None
    parsed_rows: list[dict[str, Any]] = []
    for r in raw_rows:
        parts = str(r["latest_packed"]).split("|", 4)
        p_name = parts[4]
        t_tri = parts[3]
        if search_q and (search_q not in p_name.lower() and search_q not in t_tri.lower()):
            continue
        parsed_rows.append(
            {
                "player_id": int(r["player_id"]),
                "player_name": p_name,
                "team_id": int(parts[2]),
                "team_tricode": t_tri,
                "games": int(r["games"]),
                "fga": int(r["fga"]),
                "fgm": int(r["fgm"]),
                "actual_fg_pct": float(r["actual_fg_pct"]),
                "xfg_pct": float(r["xfg_pct"]),
                "delta_fg_pp": float(r["delta_fg_pp"]),
                "avg_xp": float(r["avg_xp"]),
                "points_added": float(r["points_added"]),
            }
        )

    reverse = sort_dir == "DESC"
    parsed_rows.sort(
        key=lambda x: (x[sort_col], x["fga"] if reverse else -x["fga"]),
        reverse=reverse,
    )
    total_players = len(parsed_rows)
    items = []
    for idx, rec in enumerate(parsed_rows[: int(limit)], start=1):
        rec["rank"] = idx
        items.append(rec)

    return {
        "season": season,
        "scope": scope,
        "latest_game_date": latest_game_date,
        "min_fga": effective_min_fga,
        "sort_by": sort_col,
        "order": "asc" if sort_dir == "ASC" else "desc",
        "include_heaves": include_heaves,
        "total_players": total_players,
        "items": items,
    }


def fetch_teams_summary(
    conn: sqlite3.Connection,
    *,
    season: str,
    include_heaves: bool = False,
) -> dict[str, Any]:
    heave_filter = "" if include_heaves else "AND is_heave_excluded = 0"
    league_row = conn.execute(
        f"""
        SELECT
            COALESCE(ROUND(AVG(xp), 4), 0.0) AS league_avg_xp,
            COALESCE(ROUND(100.0 * AVG(xfg_prob), 2), 0.0) AS league_avg_xfg_pct,
            COALESCE(ROUND(100.0 * AVG(shot_made), 2), 0.0) AS league_avg_fg_pct
        FROM shots
        WHERE season = ? {heave_filter}
        """,
        (season,),
    ).fetchone()

    raw_teams = query_team_summary(conn, season=season, include_heaves=include_heaves)
    teams_enriched = []
    for t in raw_teams:
        item = dict(t)
        item["team_name"] = resolve_team_name(int(item["team_id"]), str(item["team_tricode"]))
        teams_enriched.append(item)

    return {
        "season": season,
        "include_heaves": include_heaves,
        "league_avg_xp": float(league_row["league_avg_xp"] or 0.0),
        "league_avg_xfg_pct": float(league_row["league_avg_xfg_pct"] or 0.0),
        "league_avg_fg_pct": float(league_row["league_avg_fg_pct"] or 0.0),
        "teams": teams_enriched,
    }


def fetch_team_detail(
    conn: sqlite3.Connection,
    *,
    team_id: int,
    season: str,
    mode: str = "offense",
    include_heaves: bool = False,
    shot_limit: int = 1500,
) -> dict[str, Any] | None:
    heave_filter = "" if include_heaves else "AND is_heave_excluded = 0"

    # Ringkasan 1 tim via indeks (idx_shots_season_team & idx_shots_season_opp)
    off_row = conn.execute(
        f"""
        SELECT
            MAX(team_tricode) AS team_tricode,
            COUNT(DISTINCT game_id) AS games,
            COUNT(*) AS off_fga,
            SUM(shot_made) AS off_fgm,
            ROUND(100.0 * AVG(shot_made), 2) AS off_actual_fg_pct,
            ROUND(100.0 * AVG(xfg_prob), 2) AS off_xfg_pct,
            ROUND(AVG(xp), 4) AS off_xp,
            ROUND(SUM(points_added), 2) AS off_pts_added
        FROM shots
        WHERE season = ? AND team_id = ? {heave_filter}
        """,
        (season, int(team_id)),
    ).fetchone()
    if off_row is None or int(off_row["off_fga"] or 0) == 0:
        return None

    def_row = conn.execute(
        f"""
        SELECT
            MAX(opponent_tricode) AS def_tricode,
            COUNT(*) AS def_fga,
            SUM(shot_made) AS def_fgm,
            ROUND(100.0 * AVG(shot_made), 2) AS def_actual_fg_allowed,
            ROUND(100.0 * AVG(xfg_prob), 2) AS def_xfg_allowed,
            ROUND(AVG(xp), 4) AS def_xp_allowed,
            ROUND(-SUM(points_added), 2) AS def_pts_saved
        FROM shots
        WHERE season = ? AND opponent_team_id = ? {heave_filter}
        """,
        (season, int(team_id)),
    ).fetchone()

    tricode = str(off_row["team_tricode"] or (def_row["def_tricode"] if def_row else "") or "UNK")
    off_xp = float(off_row["off_xp"] or 0.0)
    def_xp = float(def_row["def_xp_allowed"] or 0.0) if def_row else 0.0
    team_summary = {
        "team_id": int(team_id),
        "team_tricode": tricode,
        "team_name": resolve_team_name(int(team_id), tricode),
        "games": int(off_row["games"] or 0),
        "off_fga": int(off_row["off_fga"] or 0),
        "off_fgm": int(off_row["off_fgm"] or 0),
        "off_actual_fg_pct": float(off_row["off_actual_fg_pct"] or 0.0),
        "off_xfg_pct": float(off_row["off_xfg_pct"] or 0.0),
        "off_xp": off_xp,
        "off_pts_added": float(off_row["off_pts_added"] or 0.0),
        "def_fga": int(def_row["def_fga"] or 0) if def_row else 0,
        "def_fgm": int(def_row["def_fgm"] or 0) if def_row else 0,
        "def_actual_fg_allowed": float(def_row["def_actual_fg_allowed"] or 0.0) if def_row else 0.0,
        "def_xfg_allowed": float(def_row["def_xfg_allowed"] or 0.0) if def_row else 0.0,
        "def_xp_allowed": def_xp,
        "def_pts_saved": float(def_row["def_pts_saved"] or 0.0) if def_row else 0.0,
        "net_xp_diff": round(off_xp - def_xp, 4),
    }

    team_col = "team_id" if mode == "offense" else "opponent_team_id"

    # 1. Distribusi rata-rata liga per shot_zone (sebagai pembanding Shot Diet)
    league_zones = conn.execute(
        f"""
        SELECT shot_zone, COUNT(*) AS fga
        FROM shots
        WHERE season = ? {heave_filter}
        GROUP BY shot_zone
        """,
        (season,),
    ).fetchall()
    league_total_fga = sum(int(r["fga"]) for r in league_zones) or 1
    league_share_map = {
        str(r["shot_zone"]): 100.0 * int(r["fga"]) / league_total_fga for r in league_zones
    }

    # 2. Shot Diet tim (offense atau defense allowed)
    team_zones = conn.execute(
        f"""
        SELECT
            shot_zone,
            COUNT(*) AS fga,
            SUM(shot_made) AS fgm,
            ROUND(100.0 * AVG(shot_made), 2) AS actual_fg_pct,
            ROUND(100.0 * AVG(xfg_prob), 2) AS xfg_pct,
            ROUND(100.0 * (AVG(shot_made) - AVG(xfg_prob)), 2) AS delta_fg_pp,
            ROUND(AVG(xp), 4) AS avg_xp,
            ROUND(SUM(points_added), 2) AS points_added
        FROM shots
        WHERE season = ? AND {team_col} = ? {heave_filter}
        GROUP BY shot_zone
        """,
        (season, int(team_id)),
    ).fetchall()
    team_zone_map = {str(r["shot_zone"]): dict(r) for r in team_zones}
    total_shots_in_mode = sum(int(v["fga"]) for v in team_zone_map.values())
    denom = total_shots_in_mode or 1

    ordered_zones = [
        z for z in CANONICAL_ZONES if z in team_zone_map or (z != "Backcourt" and z in league_share_map)
    ]
    for z in sorted(set(team_zone_map.keys()) - set(ordered_zones)):
        ordered_zones.append(z)

    shot_diet = []
    for z in ordered_zones:
        row = team_zone_map.get(z)
        fga = int(row["fga"]) if row else 0
        fgm = int(row["fgm"]) if row else 0
        t_share = 100.0 * fga / denom
        l_share = league_share_map.get(z, 0.0)
        shot_diet.append(
            {
                "shot_zone": z,
                "fga": fga,
                "fgm": fgm,
                "team_share_pct": round(t_share, 2),
                "league_share_pct": round(l_share, 2),
                "share_diff_pp": round(t_share - l_share, 2),
                "actual_fg_pct": float(row["actual_fg_pct"]) if row else 0.0,
                "xfg_pct": float(row["xfg_pct"]) if row else 0.0,
                "delta_fg_pp": float(row["delta_fg_pp"]) if row else 0.0,
                "avg_xp": float(row["avg_xp"]) if row else 0.0,
                "points_added": float(row["points_added"]) if row else 0.0,
            }
        )

    # 3. Drill-down pemain (pemain tim untuk offense, penembak lawan untuk defense)
    player_order = "points_added DESC, fga DESC" if mode == "offense" else "fga DESC, points_added DESC"
    player_rows = conn.execute(
        f"""
        SELECT
            player_id,
            player_name,
            MAX(team_tricode) AS team_tricode,
            COUNT(DISTINCT game_id) AS games,
            COUNT(*) AS fga,
            SUM(shot_made) AS fgm,
            ROUND(100.0 * AVG(shot_made), 2) AS actual_fg_pct,
            ROUND(100.0 * AVG(xfg_prob), 2) AS xfg_pct,
            ROUND(100.0 * (AVG(shot_made) - AVG(xfg_prob)), 2) AS delta_fg_pp,
            ROUND(AVG(xp), 4) AS avg_xp,
            ROUND(SUM(points_added), 2) AS points_added
        FROM shots
        WHERE season = ? AND {team_col} = ? {heave_filter}
        GROUP BY player_id, player_name
        ORDER BY {player_order}
        LIMIT 50
        """,
        (season, int(team_id)),
    ).fetchall()
    players = [dict(r) for r in player_rows]

    # 4. Sampel koordinat tembakan untuk team shot map (terbaru hingga shot_limit)
    shot_rows = conn.execute(
        f"""
        SELECT
            shot_id, loc_x, loc_y, shot_made, shot_value, xfg_prob, xp,
            shot_zone, action_key, player_name, game_date, is_heave_excluded
        FROM shots
        WHERE season = ? AND {team_col} = ? {heave_filter}
        ORDER BY game_date DESC, event_id DESC
        LIMIT ?
        """,
        (season, int(team_id), int(shot_limit)),
    ).fetchall()
    shots = [dict(r) for r in shot_rows]

    return {
        "team_id": int(team_summary["team_id"]),
        "team_tricode": str(team_summary["team_tricode"]),
        "team_name": str(team_summary["team_name"]),
        "season": season,
        "mode": mode,
        "include_heaves": include_heaves,
        "summary": team_summary,
        "shot_diet": shot_diet,
        "players": players,
        "total_shots_in_mode": total_shots_in_mode,
        "shots": shots,
    }
