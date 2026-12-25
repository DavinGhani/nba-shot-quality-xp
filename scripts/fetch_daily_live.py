"""
Pipeline ETL Idempoten & Backfill Musim 2026-27 berbasis nba_api.live (cdn.nba.com).

Guardrails:
- DILARANG menggunakan nba_api.stats HTTP endpoints (rawan blokir IP cloud).
- Wajib memakai build_all_features() dari src/features.py dan ShotQualityEngine dari src/inference.py.
- Menyimpan seluruh tembakan ke SQLite via src/db.py (termasuk flag is_heave_excluded).
"""

from __future__ import annotations

import argparse
import math
import os
import random
import re
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from nba_api.live.nba.endpoints import boxscore, playbyplay, scoreboard
from nba_api.live.nba.library.http import NBALiveHTTP
from nba_api.stats.static import players as static_players
from nba_api.stats.static import teams as static_teams

# Pastikan import src.* berjalan saat dipanggil dari mana saja
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.db import (  # noqa: E402
    DEFAULT_DB_PATH,
    SHOT_COLUMNS,
    checkpoint_db,
    get_db_summary,
    get_ingested_game_ids,
    get_known_player_names,
    init_db,
    record_pipeline_run,
    upsert_shots,
)
from src.features import build_all_features  # noqa: E402
from src.inference import ShotQualityEngine  # noqa: E402

DEFAULT_SEASON = "2026-27"
SCHEDULE_CDN_URLS = (
    "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
    "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json",
)
RETRY_DELAYS = (2.0, 5.0, 10.0)
CLOCK_PATTERN = re.compile(r"PT(\d+)M(\d+(?:\.\d+)?)S")


def season_regular_prefix(season: str) -> str:
    """Konversi label musim (mis. '2026-27') ke prefix game_id Regular Season ('00226')."""
    parts = season.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or not parts[0].isdigit():
        return "002"
    return f"002{parts[0][2:4]}"


def parse_iso_clock_to_seconds(clock_str: Any) -> float:
    """
    Konversi format clock Live CDN ('PT08M42.50S') ke sisa detik di-floor (522.0).
    Konsisten dengan kontrak design.md Section 2.2 & src/features.py.
    """
    if not isinstance(clock_str, str):
        return 0.0
    match = CLOCK_PATTERN.match(clock_str.strip())
    if not match:
        return 0.0
    minutes = int(match.group(1))
    seconds = float(match.group(2))
    return float(minutes * 60 + math.floor(seconds))


def _normalize_date_str(raw_date: Any) -> str:
    """Ambil tanggal format ISO 'YYYY-MM-DD' dari string tanggal CDN."""
    if not raw_date:
        return ""
    s = str(raw_date).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    try:
        dt = pd.to_datetime(s, errors="coerce")
        if pd.notna(dt):
            return dt.strftime("%Y-%m-%d")
    except Exception:
        pass
    return ""


def _build_static_team_tricodes() -> dict[int, str]:
    """Lookup team_id -> tricode lokal (offline, tanpa panggilan HTTP)."""
    return {int(t["id"]): str(t["abbreviation"]) for t in static_teams.get_teams()}


def build_initial_player_name_lookup(conn: sqlite3.Connection | None = None) -> dict[int, str]:
    """
    Bangun cache awal player_id -> nama lengkap secara lokal (offline):
    1. Daftar statis bawaan nba_api.stats.static.players (tanpa HTTP)
    2. Nama lengkap yang sudah tersimpan di SQLite (termasuk rookie yang sebelumnya diambil dari BoxScore)
    """
    lookup: dict[int, str] = {
        int(p["id"]): str(p["full_name"]).strip()
        for p in static_players.get_players()
        if p.get("id") and p.get("full_name")
    }
    if conn is not None:
        lookup.update(get_known_player_names(conn))
    return lookup


def extract_final_games_from_scoreboard(
    scoreboard_dict: dict[str, Any],
    season: str = DEFAULT_SEASON,
) -> list[dict[str, Any]]:
    """Ekstrak laga Regular Season berstatus Final (gameStatus == 3) dari ScoreBoard live."""
    prefix = season_regular_prefix(season)
    sb = scoreboard_dict.get("scoreboard", {}) or {}
    sb_date = _normalize_date_str(sb.get("gameDate"))

    results: list[dict[str, Any]] = []
    for g in sb.get("games", []) or []:
        gid = str(g.get("gameId", "")).zfill(10)
        if not gid.startswith(prefix):
            continue
        if int(g.get("gameStatus", 0) or 0) != 3:
            continue

        home = g.get("homeTeam", {}) or {}
        away = g.get("awayTeam", {}) or {}
        gdate = _normalize_date_str(g.get("gameTimeUTC")) or sb_date
        if sb_date:
            # ScoreBoard gameDate adalah tanggal jadwal resmi NBA (Eastern Time)
            gdate = sb_date

        results.append(
            {
                "game_id": gid,
                "game_date": gdate,
                "home_team_id": int(home.get("teamId", 0) or 0),
                "home_tricode": str(home.get("teamTricode", "") or ""),
                "away_team_id": int(away.get("teamId", 0) or 0),
                "away_tricode": str(away.get("teamTricode", "") or ""),
            }
        )
    return results


def extract_final_games_from_schedule(
    schedule_dict: dict[str, Any],
    season: str = DEFAULT_SEASON,
    lookback_days: int | None = None,
    as_of_date: date | None = None,
) -> list[dict[str, Any]]:
    """Ekstrak laga Regular Season berstatus Final dari CDN scheduleLeagueV2."""
    prefix = season_regular_prefix(season)
    league_sched = schedule_dict.get("leagueSchedule", {}) or {}

    cutoff_date: date | None = None
    if lookback_days is not None and lookback_days > 0:
        ref_date = as_of_date or datetime.now(timezone.utc).date()
        cutoff_date = ref_date - timedelta(days=lookback_days)

    seen: set[str] = set()
    results: list[dict[str, Any]] = []
    for day_block in league_sched.get("gameDates", []) or []:
        block_date = _normalize_date_str(day_block.get("gameDate"))
        for g in day_block.get("games", []) or []:
            gid = str(g.get("gameId", "")).zfill(10)
            if not gid.startswith(prefix) or gid in seen:
                continue
            if int(g.get("gameStatus", 0) or 0) != 3:
                continue

            gdate = _normalize_date_str(g.get("gameDateEst")) or block_date
            if cutoff_date is not None and gdate:
                try:
                    gd_obj = date.fromisoformat(gdate)
                    if gd_obj < cutoff_date:
                        continue
                except ValueError:
                    pass

            home = g.get("homeTeam", {}) or {}
            away = g.get("awayTeam", {}) or {}
            seen.add(gid)
            results.append(
                {
                    "game_id": gid,
                    "game_date": gdate,
                    "home_team_id": int(home.get("teamId", 0) or 0),
                    "home_tricode": str(home.get("teamTricode", "") or ""),
                    "away_team_id": int(away.get("teamId", 0) or 0),
                    "away_tricode": str(away.get("teamTricode", "") or ""),
                }
            )

    results.sort(key=lambda x: (x["game_date"], x["game_id"]))
    return results


def parse_live_playbyplay_to_shots(
    pbp_dict: dict[str, Any],
    game_meta: dict[str, Any],
    player_name_lookup: dict[int, str] | None = None,
    season: str = DEFAULT_SEASON,
) -> pd.DataFrame:
    """
    Konversi JSON PlayByPlay Live CDN menjadi DataFrame tembakan baku
    sesuai kontrak design.md Section 2.2 sebelum build_all_features().
    """
    game_data = pbp_dict.get("game", {}) or {}
    actions = game_data.get("actions", []) or []
    if not actions:
        return pd.DataFrame()

    game_id = str(game_meta.get("game_id") or game_data.get("gameId") or "").zfill(10)
    game_date = str(game_meta.get("game_date") or "")
    name_map = player_name_lookup or {}
    static_tricodes = _build_static_team_tricodes()

    # Bangun peta tim & lawan dari metadata laga terlebih dahulu
    team_tricodes: dict[int, str] = {}
    home_id = int(game_meta.get("home_team_id") or 0)
    away_id = int(game_meta.get("away_team_id") or 0)
    if home_id:
        team_tricodes[home_id] = str(game_meta.get("home_tricode") or static_tricodes.get(home_id, ""))
    if away_id:
        team_tricodes[away_id] = str(game_meta.get("away_tricode") or static_tricodes.get(away_id, ""))

    # Filter hanya percobaan field goal (2pt / 3pt)
    fga_actions: list[dict[str, Any]] = []
    observed_teams: list[int] = []
    for act in actions:
        is_fg = act.get("isFieldGoal")
        act_type = str(act.get("actionType") or "").lower()
        if is_fg == 1 or (is_fg is None and act_type in ("2pt", "3pt")):
            fga_actions.append(act)
            tid_raw = act.get("teamId")
            if tid_raw is not None and pd.notna(tid_raw):
                tid_int = int(tid_raw)
                if tid_int not in observed_teams:
                    observed_teams.append(tid_int)
                if tid_int not in team_tricodes or not team_tricodes[tid_int]:
                    team_tricodes[tid_int] = str(
                        act.get("teamTricode") or static_tricodes.get(tid_int, "UNK")
                    )

    if not fga_actions:
        return pd.DataFrame()

    # Tentukan peta lawan (opponent_team_id)
    opp_map: dict[int, int] = {}
    if home_id and away_id and home_id != away_id:
        opp_map = {home_id: away_id, away_id: home_id}
    elif len(observed_teams) == 2:
        opp_map = {observed_teams[0]: observed_teams[1], observed_teams[1]: observed_teams[0]}

    rows: list[dict[str, Any]] = []
    for act in fga_actions:
        x_val = act.get("xLegacy")
        y_val = act.get("yLegacy")
        tid_raw = act.get("teamId")
        pid_raw = act.get("personId")
        ev_raw = act.get("actionNumber")
        period_raw = act.get("period")

        if any(v is None or pd.isna(v) for v in (x_val, y_val, tid_raw, pid_raw, ev_raw, period_raw)):
            continue

        team_id = int(tid_raw)
        opp_id = opp_map.get(team_id)
        if opp_id is None:
            continue

        player_id = int(pid_raw)
        event_id = int(ev_raw)
        act_type = str(act.get("actionType") or "").lower()
        shot_value = 3 if act_type == "3pt" else 2
        shot_made = 1 if str(act.get("shotResult") or "").strip().lower() == "made" else 0
        actual_points = shot_made * shot_value

        descriptor = str(act.get("descriptor") or "").strip()
        sub_type = str(act.get("subType") or "").strip()
        raw_action_text = f"{descriptor} {sub_type}".strip()

        resolved_date = game_date or _normalize_date_str(act.get("timeActual"))
        player_name = (
            name_map.get(player_id)
            or str(act.get("playerNameI") or "").strip()
            or str(act.get("playerName") or "").strip()
            or f"Player {player_id}"
        )

        team_tri = str(act.get("teamTricode") or team_tricodes.get(team_id) or static_tricodes.get(team_id, "UNK"))
        opp_tri = str(team_tricodes.get(opp_id) or static_tricodes.get(opp_id, "UNK"))

        rows.append(
            {
                "shot_id": f"{game_id}_{event_id}",
                "game_id": game_id,
                "event_id": event_id,
                "game_date": resolved_date,
                "season": season,
                "player_id": player_id,
                "player_name": player_name,
                "team_id": team_id,
                "team_tricode": team_tri,
                "opponent_team_id": opp_id,
                "opponent_tricode": opp_tri,
                "period": int(period_raw),
                "seconds_rem_period": parse_iso_clock_to_seconds(act.get("clock")),
                "loc_x": float(x_val),
                "loc_y": float(y_val),
                "shot_value": shot_value,
                "raw_action_text": raw_action_text,
                "shot_made": shot_made,
                "actual_points": actual_points,
            }
        )

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    df = df.drop_duplicates(subset=["game_id", "event_id"], keep="last").reset_index(drop=True)
    return df


def transform_and_score_shots(
    raw_shots_df: pd.DataFrame,
    engine: ShotQualityEngine,
) -> pd.DataFrame:
    """
    Hitung 43 fitur kanonik lewat src/features.py (sebelum filter apa pun)
    lalu jalankan scoring lewat ShotQualityEngine.
    """
    if raw_shots_df.empty:
        return pd.DataFrame(columns=list(SHOT_COLUMNS))

    featured = build_all_features(raw_shots_df)
    scored = engine.score_dataframe(featured)
    scored["shot_id"] = scored["game_id"].astype(str) + "_" + scored["event_id"].astype(int).astype(str)
    return scored[list(SHOT_COLUMNS)].copy()


def _with_retry(fn, description: str, retry_delays: tuple[float, ...] = RETRY_DELAYS):
    last_exc: Exception | None = None
    for attempt in range(1, len(retry_delays) + 2):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt <= len(retry_delays):
                wait = retry_delays[attempt - 1] + random.uniform(0.2, 0.8)
                print(f"  [RETRY {attempt}] {description} gagal ({exc}). Tunggu {wait:.1f} dtk...")
                time.sleep(wait)
    raise RuntimeError(f"Gagal total {description}: {last_exc}") from last_exc


def fetch_schedule_json(timeout: int = 30) -> dict[str, Any]:
    """Ambil jadwal musim penuh dari CDN statis NBA (cdn.nba.com)."""
    def _call() -> dict[str, Any]:
        last_err: Exception | None = None
        for url in SCHEDULE_CDN_URLS:
            try:
                resp = requests.get(url, headers=NBALiveHTTP.headers, timeout=timeout)
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:
                last_err = exc
        raise RuntimeError(f"Semua URL jadwal CDN gagal: {last_err}")

    return _with_retry(_call, "fetch scheduleLeagueV2 CDN")


def fetch_scoreboard_json(timeout: int = 30) -> dict[str, Any]:
    """Ambil scoreboard live hari ini dari nba_api.live."""
    return _with_retry(
        lambda: scoreboard.ScoreBoard(timeout=timeout).get_dict(),
        "fetch live ScoreBoard",
    )


def fetch_playbyplay_json(game_id: str, timeout: int = 30) -> dict[str, Any]:
    """Ambil PlayByPlay live untuk satu game_id dari cdn.nba.com."""
    return _with_retry(
        lambda: playbyplay.PlayByPlay(game_id=game_id, timeout=timeout).get_dict(),
        f"fetch live PlayByPlay {game_id}",
    )


def enrich_player_names_from_boxscore(
    game_id: str,
    player_ids: set[int],
    player_name_lookup: dict[int, str],
    timeout: int = 30,
) -> None:
    """
    Jika ada player_id (mis. rookie 2026-27) belum ada di cache nama lengkap,
    tarik nama resmi dari BoxScore Live CDN (cdn.nba.com).
    """
    missing_ids = [pid for pid in player_ids if pid not in player_name_lookup]
    if not missing_ids:
        return

    try:
        bs = _with_retry(
            lambda: boxscore.BoxScore(game_id=game_id, timeout=timeout).get_dict(),
            f"fetch live BoxScore {game_id}",
        )
        game_obj = bs.get("game", {}) or {}
        for side in ("homeTeam", "awayTeam"):
            team_obj = game_obj.get(side, {}) or {}
            for p in team_obj.get("players", []) or []:
                pid = p.get("personId")
                full_name = str(p.get("name") or "").strip()
                if not full_name:
                    first = str(p.get("firstName") or "").strip()
                    last = str(p.get("familyName") or "").strip()
                    full_name = f"{first} {last}".strip()
                if pid and full_name:
                    player_name_lookup[int(pid)] = full_name
    except Exception as exc:
        print(f"  [WARN] BoxScore fallback gagal untuk {game_id} ({exc}); memakai nama PlayByPlay.")


def ingest_games(
    conn: sqlite3.Connection,
    games: list[dict[str, Any]],
    *,
    engine: ShotQualityEngine,
    season: str = DEFAULT_SEASON,
    mode: str = "daily",
    force: bool = False,
    sleep_sec: float = 0.3,
    pbp_fetcher=fetch_playbyplay_json,
    boxscore_enricher=enrich_player_names_from_boxscore,
    player_name_lookup: dict[int, str] | None = None,
) -> dict[str, Any]:
    """
    Jalankan ETL idempoten untuk daftar kandidat laga Final.
    Mengembalikan ringkasan run dan mencatatnya ke tabel pipeline_runs.
    """
    existing_ids = set() if force else get_ingested_game_ids(conn, season=season)
    to_process = [g for g in games if g["game_id"] not in existing_ids]

    games_checked = len(games)
    if not to_process:
        note = f"0 laga Final baru (checked={games_checked}, already_ingested={len(existing_ids)})"
        record_pipeline_run(
            conn,
            season=season,
            mode=mode,
            games_checked=games_checked,
            games_ingested=0,
            shots_ingested=0,
            status="no_new_games",
            notes=note,
        )
        checkpoint_db(conn)
        return {
            "status": "no_new_games",
            "games_checked": games_checked,
            "games_ingested": 0,
            "shots_ingested": 0,
            "failed_games": [],
            "notes": note,
        }

    name_lookup = (
        player_name_lookup
        if player_name_lookup is not None
        else build_initial_player_name_lookup(conn)
    )

    games_ingested = 0
    shots_ingested = 0
    failed_games: list[str] = []
    total_todo = len(to_process)

    for idx, gmeta in enumerate(to_process, start=1):
        gid = gmeta["game_id"]
        gdate = gmeta.get("game_date", "")
        matchup = f"{gmeta.get('away_tricode', '?')}@{gmeta.get('home_tricode', '?')}"
        try:
            pbp_dict = pbp_fetcher(gid)

            # Kumpulkan player_id penembak agar rookie otomatis dapat nama lengkap dari BoxScore CDN
            actions = (pbp_dict.get("game", {}) or {}).get("actions", []) or []
            shooter_ids = {
                int(a["personId"])
                for a in actions
                if (a.get("isFieldGoal") == 1 or str(a.get("actionType") or "").lower() in ("2pt", "3pt"))
                and a.get("personId") is not None
                and pd.notna(a.get("personId"))
            }
            if boxscore_enricher is not None and shooter_ids:
                boxscore_enricher(gid, shooter_ids, name_lookup)

            raw_df = parse_live_playbyplay_to_shots(
                pbp_dict=pbp_dict,
                game_meta=gmeta,
                player_name_lookup=name_lookup,
                season=season,
            )
            if raw_df.empty:
                print(f"  [{idx}/{total_todo}] [SKIP] {gid} ({gdate} {matchup}): 0 FGA ditemukan.")
                continue

            scored_df = transform_and_score_shots(raw_df, engine=engine)
            n_rows = upsert_shots(conn, scored_df)
            games_ingested += 1
            shots_ingested += n_rows
            if idx == 1 or idx == total_todo or idx % 25 == 0 or total_todo <= 20:
                print(
                    f"  [{idx}/{total_todo}] [OK] {gid} ({gdate} {matchup}) -> "
                    f"{n_rows} tembakan (kumulatif: {shots_ingested:,})"
                )
        except Exception as exc:
            failed_games.append(gid)
            print(f"  [{idx}/{total_todo}] [ERR] {gid} ({gdate} {matchup}): {exc}")

        if idx < total_todo and sleep_sec > 0:
            time.sleep(sleep_sec + random.uniform(0.0, sleep_sec * 0.35))

    if games_ingested == 0 and failed_games:
        status = "failed"
    elif games_ingested == 0:
        status = "no_new_games"
    else:
        status = "success"

    notes_parts = [f"ingested={games_ingested}/{total_todo}"]
    if failed_games:
        notes_parts.append(f"failed={len(failed_games)} ({','.join(failed_games[:5])})")
    notes = "; ".join(notes_parts)

    record_pipeline_run(
        conn,
        season=season,
        mode=mode,
        games_checked=games_checked,
        games_ingested=games_ingested,
        shots_ingested=shots_ingested,
        status=status,
        notes=notes,
    )
    checkpoint_db(conn)

    return {
        "status": status,
        "games_checked": games_checked,
        "games_ingested": games_ingested,
        "shots_ingested": shots_ingested,
        "failed_games": failed_games,
        "notes": notes,
    }


def discover_candidate_games(
    *,
    mode: str,
    season: str,
    lookback_days: int,
    manual_game_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Temukan kandidat laga Final dari endpoint cdn.nba.com (ScoreBoard & Schedule)."""
    if manual_game_ids:
        sched_dict = fetch_schedule_json()
        all_sched = {
            g["game_id"]: g
            for g in extract_final_games_from_schedule(sched_dict, season=season, lookback_days=None)
        }
        chosen: list[dict[str, Any]] = []
        for raw_gid in manual_game_ids:
            gid = str(raw_gid).zfill(10)
            chosen.append(
                all_sched.get(
                    gid,
                    {
                        "game_id": gid,
                        "game_date": "",
                        "home_team_id": 0,
                        "home_tricode": "",
                        "away_team_id": 0,
                        "away_tricode": "",
                    },
                )
            )
        return chosen

    if mode == "backfill":
        sched_dict = fetch_schedule_json()
        return extract_final_games_from_schedule(sched_dict, season=season, lookback_days=None)

    # Mode daily: gabungkan ScoreBoard live hari ini + lookback jadwal CDN (tahan jeda/late finish)
    by_id: dict[str, dict[str, Any]] = {}
    try:
        sb_dict = fetch_scoreboard_json()
        for g in extract_final_games_from_scoreboard(sb_dict, season=season):
            by_id[g["game_id"]] = g
    except Exception as exc:
        print(f"[WARN] ScoreBoard live gagal ({exc}); melanjutkan dengan jadwal CDN.")

    if lookback_days > 0:
        sched_dict = fetch_schedule_json()
        for g in extract_final_games_from_schedule(
            sched_dict, season=season, lookback_days=lookback_days
        ):
            by_id[g["game_id"]] = g

    games = sorted(by_id.values(), key=lambda x: (x["game_date"], x["game_id"]))
    return games


def _write_github_outputs(result: dict[str, Any]) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as fh:
        fh.write(f"status={result['status']}\n")
        fh.write(f"games_checked={result['games_checked']}\n")
        fh.write(f"games_ingested={result['games_ingested']}\n")
        fh.write(f"shots_ingested={result['shots_ingested']}\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pipeline ETL Harian & Backfill NBA 2026-27 (nba_api.live -> SQLite)"
    )
    parser.add_argument(
        "--mode",
        choices=("daily", "backfill"),
        default="daily",
        help="Mode eksekusi: 'daily' (default) atau 'backfill' penuh musim.",
    )
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Shortcut untuk --mode backfill.",
    )
    parser.add_argument(
        "--season",
        default=DEFAULT_SEASON,
        help=f"Musim NBA target (default: {DEFAULT_SEASON}).",
    )
    parser.add_argument(
        "--db-path",
        default=str(DEFAULT_DB_PATH),
        help=f"Lokasi file database SQLite (default: {DEFAULT_DB_PATH}).",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=3,
        help="Jumlah hari ke belakang di jadwal CDN pada mode daily (0 = ScoreBoard saja).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Batasi jumlah laga baru yang diproses (berguna untuk uji sampel).",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.25,
        help="Jeda dasar antar request CDN dalam detik (default: 0.25).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Tarik ulang dan UPSERT walau game_id sudah ada di database.",
    )
    parser.add_argument(
        "--game-ids",
        nargs="+",
        default=None,
        help="Daftar game_id spesifik untuk diproses.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    mode = "backfill" if args.backfill else args.mode
    print(f"[START] NBA Live ETL | mode={mode} | season={args.season} | db={args.db_path}")

    conn = init_db(args.db_path)
    try:
        candidates = discover_candidate_games(
            mode=mode,
            season=args.season,
            lookback_days=args.lookback_days,
            manual_game_ids=args.game_ids,
        )
        print(f"[INFO] Kandidat laga Final ditemukan: {len(candidates)}")

        existing_ids = set() if args.force else get_ingested_game_ids(conn, season=args.season)
        pending = [g for g in candidates if g["game_id"] not in existing_ids]
        if args.limit is not None and args.limit > 0:
            pending = pending[: args.limit]
            candidates_for_run = [g for g in candidates if g["game_id"] in existing_ids] + pending
        else:
            candidates_for_run = candidates

        # Lazy-load ShotQualityEngine hanya jika ada laga baru yang perlu di-scoring
        if pending:
            print(f"[INFO] Memuat ShotQualityEngine untuk {len(pending)} laga baru...")
            engine = ShotQualityEngine()
        else:
            engine = None  # type: ignore[assignment]

        result = ingest_games(
            conn,
            candidates_for_run,
            engine=engine,
            season=args.season,
            mode=mode,
            force=args.force,
            sleep_sec=args.sleep,
        )
        _write_github_outputs(result)

        summary = get_db_summary(conn, season=args.season)
        print(
            f"[DONE] status={result['status']} | games_ingested={result['games_ingested']} | "
            f"shots_ingested={result['shots_ingested']:,} | "
            f"total_db_games={summary['total_games']} | total_db_shots={summary['total_shots']:,}"
        )

        if result["status"] == "failed":
            return 1
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
