"""Unit tests Fase 4: Skema SQLite, idempotensi ETL, parsing nba_api.live, dan agregasi tim."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from scripts.fetch_daily_live import (
    extract_final_games_from_schedule,
    extract_final_games_from_scoreboard,
    ingest_games,
    parse_iso_clock_to_seconds,
    parse_live_playbyplay_to_shots,
    transform_and_score_shots,
)
from src.api.main import create_app
from src.db import (
    DEFAULT_DB_PATH,
    DEFAULT_HISTORICAL_PARQUET,
    SHOT_COLUMNS,
    get_db_summary,
    get_latest_pipeline_run,
    init_db,
    query_player_leaderboard,
    query_team_summary,
    record_pipeline_run,
    upsert_shots,
)
from src.inference import ShotQualityEngine


@pytest.fixture(scope="module")
def engine() -> ShotQualityEngine:
    return ShotQualityEngine()


def _build_sample_pbp_from_csv(csv_path: str = "data/sample/live_shots_0022600426.csv") -> tuple[dict, dict]:
    """Bangun payload PlayByPlay & game_meta realistis dari sampel resmi laga 0022600426."""
    df = pd.read_csv(csv_path)
    actions = []
    # Sisipkan beberapa non-FGA (rebound/turnover/free throw) untuk uji filter FGA
    actions.append(
        {
            "actionNumber": 1,
            "clock": "PT12M00.00S",
            "period": 1,
            "teamId": 1610612738,
            "actionType": "jumpball",
            "isFieldGoal": 0,
        }
    )
    actions.append(
        {
            "actionNumber": 2,
            "clock": "PT11M50.00S",
            "period": 1,
            "teamId": 1610612738,
            "actionType": "freethrow",
            "isFieldGoal": 0,
            "shotResult": "Made",
        }
    )
    for rec in df.to_dict(orient="records"):
        actions.append(
            {
                "actionNumber": int(rec["actionNumber"]),
                "clock": rec["clock"],
                "timeActual": rec["timeActual"],
                "period": int(rec["period"]),
                "teamId": int(rec["teamId"]),
                "teamTricode": rec["teamTricode"],
                "actionType": rec["actionType"],
                "subType": "" if pd.isna(rec["subType"]) else str(rec["subType"]),
                "descriptor": "" if pd.isna(rec["descriptor"]) else str(rec["descriptor"]),
                "xLegacy": float(rec["xLegacy"]),
                "yLegacy": float(rec["yLegacy"]),
                "isFieldGoal": int(rec["isFieldGoal"]),
                "personId": int(rec["personId"]),
                "playerName": "" if pd.isna(rec["playerName"]) else str(rec["playerName"]),
                "playerNameI": "" if pd.isna(rec["playerNameI"]) else str(rec["playerNameI"]),
                "shotResult": rec["shotResult"],
            }
        )

    game_meta = {
        "game_id": "0022600426",
        "game_date": "2026-12-23",
        "home_team_id": 1610612738,
        "home_tricode": "BOS",
        "away_team_id": 1610612757,
        "away_tricode": "POR",
    }
    return {"game": {"gameId": "0022600426", "actions": actions}}, game_meta


def test_sqlite_schema_and_indexes(tmp_path: Path):
    db_file = tmp_path / "test_nba_shots.db"
    conn = init_db(db_file)
    try:
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert {"shots", "pipeline_runs"}.issubset(tables)

        shot_cols = [r["name"] for r in conn.execute("PRAGMA table_info(shots)").fetchall()]
        assert shot_cols == list(SHOT_COLUMNS)

        run_cols = {r["name"] for r in conn.execute("PRAGMA table_info(pipeline_runs)").fetchall()}
        assert {
            "run_id",
            "run_timestamp_utc",
            "run_timestamp_wib",
            "season",
            "mode",
            "games_checked",
            "games_ingested",
            "shots_ingested",
            "status",
            "notes",
        }.issubset(run_cols)

        indexes = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        expected_indexes = {
            "idx_shots_season_player",
            "idx_shots_season_team",
            "idx_shots_season_opp",
            "idx_shots_game_id",
            "idx_shots_season_date",
            "idx_shots_season_heave",
        }
        assert expected_indexes.issubset(indexes)
    finally:
        conn.close()


def test_live_cdn_parsing_and_game_discovery(engine: ShotQualityEngine):
    # 1. Uji parser ISO clock (floor detik konsisten dengan src/features.py)
    assert parse_iso_clock_to_seconds("PT11M42.90S") == 702.0
    assert parse_iso_clock_to_seconds("PT00M02.80S") == 2.0
    assert parse_iso_clock_to_seconds("PT00M00.00S") == 0.0
    assert parse_iso_clock_to_seconds(None) == 0.0

    # 2. Uji filter ScoreBoard: hanya Regular Season 2026-27 (00226*) dan status Final (3)
    sb_payload = {
        "scoreboard": {
            "gameDate": "2026-12-23",
            "games": [
                {
                    "gameId": "0022600426",
                    "gameStatus": 3,
                    "homeTeam": {"teamId": 1610612738, "teamTricode": "BOS"},
                    "awayTeam": {"teamId": 1610612757, "teamTricode": "POR"},
                },
                {
                    "gameId": "0022600427",
                    "gameStatus": 2,  # Masih berlangsung -> harus diabaikan
                    "homeTeam": {"teamId": 1610612747, "teamTricode": "LAL"},
                    "awayTeam": {"teamId": 1610612744, "teamTricode": "GSW"},
                },
                {
                    "gameId": "0062600001",  # NBA Cup Championship -> bukan Regular Season 002
                    "gameStatus": 3,
                    "homeTeam": {"teamId": 1610612749, "teamTricode": "MIL"},
                    "awayTeam": {"teamId": 1610612760, "teamTricode": "OKC"},
                },
            ],
        }
    }
    sb_games = extract_final_games_from_scoreboard(sb_payload, season="2026-27")
    assert [g["game_id"] for g in sb_games] == ["0022600426"]

    # 3. Uji filter Schedule CDN dengan lookback_days
    sched_payload = {
        "leagueSchedule": {
            "seasonYear": "2026-27",
            "gameDates": [
                {
                    "gameDate": "10/20/2026 00:00:00",
                    "games": [
                        {
                            "gameId": "0022600001",
                            "gameDateEst": "2026-10-20T00:00:00Z",
                            "gameStatus": 3,
                            "homeTeam": {"teamId": 1610612765, "teamTricode": "DET"},
                            "awayTeam": {"teamId": 1610612738, "teamTricode": "BOS"},
                        }
                    ],
                },
                {
                    "gameDate": "12/23/2026 00:00:00",
                    "games": [
                        {
                            "gameId": "0022600426",
                            "gameDateEst": "2026-12-23T00:00:00Z",
                            "gameStatus": 3,
                            "homeTeam": {"teamId": 1610612738, "teamTricode": "BOS"},
                            "awayTeam": {"teamId": 1610612757, "teamTricode": "POR"},
                        }
                    ],
                },
            ],
        }
    }
    all_sched = extract_final_games_from_schedule(sched_payload, season="2026-27", lookback_days=None)
    assert [g["game_id"] for g in all_sched] == ["0022600001", "0022600426"]

    recent_sched = extract_final_games_from_schedule(
        sched_payload, season="2026-27", lookback_days=3, as_of_date=date(2026, 12, 25)
    )
    assert [g["game_id"] for g in recent_sched] == ["0022600426"]

    # 4. Uji parsing PlayByPlay 0022600426 + scoring end-to-end
    pbp_dict, game_meta = _build_sample_pbp_from_csv()
    raw_df = parse_live_playbyplay_to_shots(
        pbp_dict=pbp_dict,
        game_meta=game_meta,
        player_name_lookup={1628369: "Jayson Tatum"},
        season="2026-27",
    )
    assert len(raw_df) == 200
    assert set(raw_df["team_tricode"].unique()) == {"BOS", "POR"}
    assert set(raw_df["opponent_tricode"].unique()) == {"BOS", "POR"}
    assert (raw_df["team_id"] != raw_df["opponent_team_id"]).all()
    assert raw_df.loc[raw_df["player_id"] == 1628369, "player_name"].iloc[0] == "Jayson Tatum"

    scored_df = transform_and_score_shots(raw_df, engine=engine)
    assert list(scored_df.columns) == list(SHOT_COLUMNS)
    assert len(scored_df) == 200
    assert scored_df["xfg_prob"].between(0.001, 0.999).all()
    assert np.allclose(scored_df["xp"], scored_df["xfg_prob"] * scored_df["shot_value"])
    assert np.allclose(scored_df["points_added"], scored_df["actual_points"] - scored_df["xp"])


def test_etl_idempotency_and_graceful_no_new_games(tmp_path: Path, engine: ShotQualityEngine):
    db_file = tmp_path / "idempotent.db"
    conn = init_db(db_file)
    pbp_dict, game_meta = _build_sample_pbp_from_csv()
    try:
        # Run 1: ingest 1 game (200 tembakan)
        res1 = ingest_games(
            conn,
            [game_meta],
            engine=engine,
            season="2026-27",
            mode="daily",
            sleep_sec=0.0,
            pbp_fetcher=lambda gid: pbp_dict,
            boxscore_enricher=None,
            player_name_lookup={1628369: "Jayson Tatum"},
        )
        assert res1["status"] == "success"
        assert res1["games_ingested"] == 1
        assert res1["shots_ingested"] == 200

        # Run 2 (normal): game sudah ada -> graceful exit status no_new_games, 0 duplikasi
        res2 = ingest_games(
            conn,
            [game_meta],
            engine=engine,
            season="2026-27",
            mode="daily",
            sleep_sec=0.0,
            pbp_fetcher=lambda gid: (_ for _ in ()).throw(AssertionError("Tidak boleh fetch ulang")),
            boxscore_enricher=None,
        )
        assert res2["status"] == "no_new_games"
        assert res2["games_ingested"] == 0
        assert res2["shots_ingested"] == 0

        # Run 3 (--force UPSERT): menarik & UPSERT ulang tetap bebas duplikat
        res3 = ingest_games(
            conn,
            [game_meta],
            engine=engine,
            season="2026-27",
            mode="daily",
            force=True,
            sleep_sec=0.0,
            pbp_fetcher=lambda gid: pbp_dict,
            boxscore_enricher=None,
            player_name_lookup={1628369: "Jayson Tatum"},
        )
        assert res3["status"] == "success"
        assert res3["shots_ingested"] == 200

        summary = get_db_summary(conn, season="2026-27")
        assert summary["total_games"] == 1
        assert summary["total_shots"] == 200

        # Run 4: daftar laga kosong (hari libur / All-Star) -> no_new_games aman
        res4 = ingest_games(
            conn,
            [],
            engine=engine,
            season="2026-27",
            mode="daily",
            sleep_sec=0.0,
        )
        assert res4["status"] == "no_new_games"
        latest_run = get_latest_pipeline_run(conn)
        assert latest_run is not None
        assert latest_run["status"] == "no_new_games"
        assert latest_run["run_timestamp_wib"].endswith("WIB")
    finally:
        conn.close()


def test_team_offense_defense_and_heave_exclusion(tmp_path: Path):
    db_file = tmp_path / "agg_test.db"
    conn = init_db(db_file)
    try:
        # 2 tim (BOS vs POR): 2 tembakan bersih per tim + 1 heave buzzer-beater BOS (meleset)
        synthetic = pd.DataFrame(
            [
                # BOS offense clean: 1 made 2pt (xp=1.20), 1 made 3pt (xp=1.10) -> avg_xp=1.15, pts_added=+2.70
                {
                    "shot_id": "0022609999_1",
                    "game_id": "0022609999",
                    "event_id": 1,
                    "game_date": "2026-12-23",
                    "season": "2026-27",
                    "player_id": 101,
                    "player_name": "Alpha Guard",
                    "team_id": 1610612738,
                    "team_tricode": "BOS",
                    "opponent_team_id": 1610612757,
                    "opponent_tricode": "POR",
                    "period": 1,
                    "seconds_rem_period": 500.0,
                    "is_clutch_2m": 0,
                    "loc_x": 0.0,
                    "loc_y": 15.0,
                    "dist_ft": 1.5,
                    "shot_angle_deg": 0.0,
                    "shot_zone": "Restricted Area",
                    "shot_family": "layup",
                    "action_key": "layup",
                    "raw_action_text": "Layup",
                    "shot_value": 2,
                    "shot_made": 1,
                    "actual_points": 2,
                    "is_heave_excluded": 0,
                    "xfg_prob": 0.60,
                    "xp": 1.20,
                    "points_added": 0.80,
                },
                {
                    "shot_id": "0022609999_2",
                    "game_id": "0022609999",
                    "event_id": 2,
                    "game_date": "2026-12-23",
                    "season": "2026-27",
                    "player_id": 101,
                    "player_name": "Alpha Guard",
                    "team_id": 1610612738,
                    "team_tricode": "BOS",
                    "opponent_team_id": 1610612757,
                    "opponent_tricode": "POR",
                    "period": 1,
                    "seconds_rem_period": 420.0,
                    "is_clutch_2m": 0,
                    "loc_x": 225.0,
                    "loc_y": 30.0,
                    "dist_ft": 22.7,
                    "shot_angle_deg": 82.4,
                    "shot_zone": "Right Corner 3",
                    "shot_family": "jump_shot",
                    "action_key": "jump",
                    "raw_action_text": "Jump Shot",
                    "shot_value": 3,
                    "shot_made": 1,
                    "actual_points": 3,
                    "is_heave_excluded": 0,
                    "xfg_prob": 0.366667,
                    "xp": 1.10,
                    "points_added": 1.90,
                },
                # BOS Backcourt Heave (is_heave_excluded = 1): harus dikecualikan secara default
                {
                    "shot_id": "0022609999_3",
                    "game_id": "0022609999",
                    "event_id": 3,
                    "game_date": "2026-12-23",
                    "season": "2026-27",
                    "player_id": 101,
                    "player_name": "Alpha Guard",
                    "team_id": 1610612738,
                    "team_tricode": "BOS",
                    "opponent_team_id": 1610612757,
                    "opponent_tricode": "POR",
                    "period": 1,
                    "seconds_rem_period": 1.0,
                    "is_clutch_2m": 0,
                    "loc_x": 10.0,
                    "loc_y": 480.0,
                    "dist_ft": 48.01,
                    "shot_angle_deg": 1.2,
                    "shot_zone": "Backcourt",
                    "shot_family": "jump_shot",
                    "action_key": "jump",
                    "raw_action_text": "Jump Shot",
                    "shot_value": 3,
                    "shot_made": 0,
                    "actual_points": 0,
                    "is_heave_excluded": 1,
                    "xfg_prob": 0.05,
                    "xp": 0.15,
                    "points_added": -0.15,
                },
                # POR offense clean: 2 missed mid-range (xp=0.90 each) -> avg_xp=0.90, pts_added=-1.80
                {
                    "shot_id": "0022609999_4",
                    "game_id": "0022609999",
                    "event_id": 4,
                    "game_date": "2026-12-23",
                    "season": "2026-27",
                    "player_id": 202,
                    "player_name": "Beta Wing",
                    "team_id": 1610612757,
                    "team_tricode": "POR",
                    "opponent_team_id": 1610612738,
                    "opponent_tricode": "BOS",
                    "period": 2,
                    "seconds_rem_period": 300.0,
                    "is_clutch_2m": 0,
                    "loc_x": 140.0,
                    "loc_y": 100.0,
                    "dist_ft": 17.2,
                    "shot_angle_deg": 54.5,
                    "shot_zone": "Mid-Range",
                    "shot_family": "pullup",
                    "action_key": "pullup jump",
                    "raw_action_text": "pullup Jump Shot",
                    "shot_value": 2,
                    "shot_made": 0,
                    "actual_points": 0,
                    "is_heave_excluded": 0,
                    "xfg_prob": 0.45,
                    "xp": 0.90,
                    "points_added": -0.90,
                },
                {
                    "shot_id": "0022609999_5",
                    "game_id": "0022609999",
                    "event_id": 5,
                    "game_date": "2026-12-23",
                    "season": "2026-27",
                    "player_id": 202,
                    "player_name": "Beta Wing",
                    "team_id": 1610612757,
                    "team_tricode": "POR",
                    "opponent_team_id": 1610612738,
                    "opponent_tricode": "BOS",
                    "period": 2,
                    "seconds_rem_period": 250.0,
                    "is_clutch_2m": 0,
                    "loc_x": -140.0,
                    "loc_y": 100.0,
                    "dist_ft": 17.2,
                    "shot_angle_deg": -54.5,
                    "shot_zone": "Mid-Range",
                    "shot_family": "pullup",
                    "action_key": "pullup jump",
                    "raw_action_text": "pullup Jump Shot",
                    "shot_value": 2,
                    "shot_made": 0,
                    "actual_points": 0,
                    "is_heave_excluded": 0,
                    "xfg_prob": 0.45,
                    "xp": 0.90,
                    "points_added": -0.90,
                },
            ]
        )
        assert upsert_shots(conn, synthetic) == 5

        # Default (include_heaves=False): heave BOS tidak ikut agregasi
        teams_clean = {t["team_tricode"]: t for t in query_team_summary(conn, season="2026-27")}
        assert set(teams_clean.keys()) == {"BOS", "POR"}

        bos = teams_clean["BOS"]
        por = teams_clean["POR"]
        assert bos["off_fga"] == 2
        assert bos["off_xp"] == pytest.approx(1.15, abs=1e-4)
        assert bos["def_xp_allowed"] == pytest.approx(0.90, abs=1e-4)
        assert bos["net_xp_diff"] == pytest.approx(0.25, abs=1e-4)
        assert bos["off_pts_added"] == pytest.approx(2.70, abs=1e-2)
        assert bos["def_pts_saved"] == pytest.approx(1.80, abs=1e-2)

        assert por["off_fga"] == 2
        assert por["def_fga"] == 2
        assert por["net_xp_diff"] == pytest.approx(-0.25, abs=1e-4)

        # Toggle include_heaves=True: heave BOS masuk (off_fga = 3)
        teams_all = {
            t["team_tricode"]: t
            for t in query_team_summary(conn, season="2026-27", include_heaves=True)
        }
        assert teams_all["BOS"]["off_fga"] == 3
        assert teams_all["POR"]["def_fga"] == 3

        # Leaderboard pemain juga mengecualikan heave secara default
        lb_clean = query_player_leaderboard(conn, season="2026-27", min_fga=1, limit=5)
        assert lb_clean[0]["player_name"] == "Alpha Guard"
        assert lb_clean[0]["fga"] == 2
        assert lb_clean[0]["points_added"] == pytest.approx(2.70, abs=1e-2)

        lb_all = query_player_leaderboard(
            conn, season="2026-27", min_fga=1, limit=5, include_heaves=True
        )
        assert lb_all[0]["fga"] == 3
        assert lb_all[0]["points_added"] == pytest.approx(2.55, abs=1e-2)
    finally:
        conn.close()


# =============================================================================
# FASE 5: FastAPI Backend Unit & Integration Tests (TestClient)
# =============================================================================


@pytest.fixture()
def seeded_api_client(tmp_path: Path, engine: ShotQualityEngine):
    """
    TestClient dengan SQLite terisolasi berisi:
    - 1 laga nyata 0022600426 (200 tembakan BOS vs POR pada 2026-12-23)
    - 1 laga tambahan 0022609998 (pada 2026-12-24, 3 tembakan termasuk 1 Backcourt heave)
    """
    db_file = tmp_path / "api_test.db"
    conn = init_db(db_file)
    pbp_dict, game_meta = _build_sample_pbp_from_csv()
    try:
        ingest_games(
            conn,
            [game_meta],
            engine=engine,
            season="2026-27",
            mode="backfill",
            sleep_sec=0.0,
            pbp_fetcher=lambda gid: pbp_dict,
            boxscore_enricher=None,
            player_name_lookup={1628369: "Jayson Tatum", 1641739: "Toumani Camara"},
        )
        # Tambahkan 1 laga hari berikutnya + 1 tembakan heave untuk uji latest_day & heave toggle
        extra_shots = pd.DataFrame(
            [
                {
                    "shot_id": "0022609998_10",
                    "game_id": "0022609998",
                    "event_id": 10,
                    "game_date": "2026-12-24",
                    "season": "2026-27",
                    "player_id": 1628369,
                    "player_name": "Jayson Tatum",
                    "team_id": 1610612738,
                    "team_tricode": "BOS",
                    "opponent_team_id": 1610612757,
                    "opponent_tricode": "POR",
                    "period": 1,
                    "seconds_rem_period": 600.0,
                    "is_clutch_2m": 0,
                    "loc_x": 0.0,
                    "loc_y": 15.0,
                    "dist_ft": 1.5,
                    "shot_angle_deg": 0.0,
                    "shot_zone": "Restricted Area",
                    "shot_family": "layup",
                    "action_key": "driving layup",
                    "raw_action_text": "driving Layup",
                    "shot_value": 2,
                    "shot_made": 1,
                    "actual_points": 2,
                    "is_heave_excluded": 0,
                    "xfg_prob": 0.60,
                    "xp": 1.20,
                    "points_added": 0.80,
                },
                {
                    "shot_id": "0022609998_20",
                    "game_id": "0022609998",
                    "event_id": 20,
                    "game_date": "2026-12-24",
                    "season": "2026-27",
                    "player_id": 1628369,
                    "player_name": "Jayson Tatum",
                    "team_id": 1610612738,
                    "team_tricode": "BOS",
                    "opponent_team_id": 1610612757,
                    "opponent_tricode": "POR",
                    "period": 1,
                    "seconds_rem_period": 1.0,
                    "is_clutch_2m": 0,
                    "loc_x": 0.0,
                    "loc_y": 460.0,
                    "dist_ft": 46.0,
                    "shot_angle_deg": 0.0,
                    "shot_zone": "Backcourt",
                    "shot_family": "jump_shot",
                    "action_key": "jump",
                    "raw_action_text": "Jump Shot",
                    "shot_value": 3,
                    "shot_made": 0,
                    "actual_points": 0,
                    "is_heave_excluded": 1,
                    "xfg_prob": 0.04,
                    "xp": 0.12,
                    "points_added": -0.12,
                },
                {
                    "shot_id": "0022609998_30",
                    "game_id": "0022609998",
                    "event_id": 30,
                    "game_date": "2026-12-24",
                    "season": "2026-27",
                    "player_id": 1641739,
                    "player_name": "Toumani Camara",
                    "team_id": 1610612757,
                    "team_tricode": "POR",
                    "opponent_team_id": 1610612738,
                    "opponent_tricode": "BOS",
                    "period": 1,
                    "seconds_rem_period": 550.0,
                    "is_clutch_2m": 0,
                    "loc_x": 225.0,
                    "loc_y": 20.0,
                    "dist_ft": 22.59,
                    "shot_angle_deg": 84.9,
                    "shot_zone": "Right Corner 3",
                    "shot_family": "jump_shot",
                    "action_key": "jump",
                    "raw_action_text": "Jump Shot",
                    "shot_value": 3,
                    "shot_made": 1,
                    "actual_points": 3,
                    "is_heave_excluded": 0,
                    "xfg_prob": 0.38,
                    "xp": 1.14,
                    "points_added": 1.86,
                },
            ]
        )
        upsert_shots(conn, extra_shots)
        record_pipeline_run(
            conn,
            season="2026-27",
            mode="daily",
            games_checked=1,
            games_ingested=1,
            shots_ingested=3,
            status="success",
            notes="seeded test run",
        )
    finally:
        conn.close()

    app = create_app(db_path=db_file, engine=engine)
    with TestClient(app) as client:
        yield client


def test_api_meta_health_and_singleton_engine(seeded_api_client: TestClient, engine: ShotQualityEngine):
    # Pastikan engine yang dipakai adalah singleton pada app.state (tidak reload per request)
    assert seeded_api_client.app.state.engine is engine

    r_health = seeded_api_client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"
    assert r_health.json()["engine_loaded"] is True

    r_meta = seeded_api_client.get("/api/meta")
    assert r_meta.status_code == 200
    meta = r_meta.json()
    assert meta["active_season"] == "2026-27"
    assert meta["total_games"] == 2
    assert meta["total_shots"] == 203
    assert meta["heave_excluded_shots"] >= 1
    assert meta["last_updated_wib"].endswith("WIB")
    assert len(meta["teams"]) == 2
    assert {t["tricode"] for t in meta["teams"]} == {"BOS", "POR"}
    assert any(p["player_name"] == "Jayson Tatum" for p in meta["players"])


def test_api_player_shots_filters_and_heaves(seeded_api_client: TestClient):
    # Default: include_heaves=false (heave Tatum 0022609998_20 dikecualikan)
    r_clean = seeded_api_client.get("/api/players/1628369/shots", params={"season": "2026-27"})
    assert r_clean.status_code == 200
    d_clean = r_clean.json()
    assert d_clean["player_name"] == "Jayson Tatum"
    assert d_clean["include_heaves"] is False
    assert d_clean["heaves_excluded_count"] >= 1
    assert all(s["is_heave_excluded"] == 0 for s in d_clean["shots"])

    # Toggle include_heaves=true
    r_all = seeded_api_client.get(
        "/api/players/1628369/shots", params={"season": "2026-27", "include_heaves": "true"}
    )
    assert r_all.status_code == 200
    d_all = r_all.json()
    assert d_all["summary"]["fga"] == d_clean["summary"]["fga"] + d_clean["heaves_excluded_count"]

    # Filter rentang tanggal khusus 2026-12-24 (1 tembakan bersih Tatum: 2pt made, xp=1.20)
    r_day = seeded_api_client.get(
        "/api/players/1628369/shots",
        params={"season": "2026-27", "date_from": "2026-12-24", "date_to": "2026-12-24"},
    )
    assert r_day.status_code == 200
    d_day = r_day.json()
    assert d_day["summary"]["fga"] == 1
    assert d_day["summary"]["fgm"] == 1
    assert d_day["summary"]["actual_fg_pct"] == 100.0
    assert d_day["summary"]["xfg_pct"] == 60.0
    assert d_day["summary"]["delta_fg_pp"] == 40.0
    assert d_day["summary"]["avg_xp"] == 1.2
    assert d_day["summary"]["points_added"] == 0.8
    assert sum(z["fga_share_pct"] for z in d_day["zone_breakdown"]) == pytest.approx(100.0, abs=0.1)

    # Filter period & shot_zone
    r_zone = seeded_api_client.get(
        "/api/players/1628369/shots",
        params={"season": "2026-27", "period": 1, "shot_zone": "Restricted Area"},
    )
    assert r_zone.status_code == 200
    assert all(s["period"] == 1 and s["shot_zone"] == "Restricted Area" for s in r_zone.json()["shots"])

    # Filter clutch_only (is_clutch_2m == 1)
    r_clutch = seeded_api_client.get(
        "/api/players/1628369/shots",
        params={"season": "2026-27", "clutch_only": "true"},
    )
    assert r_clutch.status_code == 200
    assert all(s["is_clutch_2m"] == 1 for s in r_clutch.json()["shots"])

    # Pemain tidak ada -> 404
    assert seeded_api_client.get("/api/players/999999999/shots").status_code == 404


def test_api_shot_explain_shap_additivity_and_parity(seeded_api_client: TestClient):
    # Uji SHAP on-demand pada tembakan nyata dari game 0022600426 (actionNumber=7, Jayson Tatum)
    r = seeded_api_client.get("/api/shots/0022600426_7/explain", params={"top_n": 10})
    assert r.status_code == 200
    exp = r.json()

    assert exp["shot_id"] == "0022600426_7"
    assert len(exp["grouped_factors"]) == 4
    assert len(exp["top_features"]) == 10

    # 1. Total 4 grup faktor aditif terhadap total_delta_pp
    grp_sum = sum(g["impact_pp"] for g in exp["grouped_factors"])
    assert abs(grp_sum - exp["total_delta_pp"]) <= 0.1
    assert abs((exp["baseline_pct"] + exp["total_delta_pp"]) - exp["xfg_pct"]) <= 0.05

    # 2. Paritas rekonstruksi 43 fitur: xfg_pct SHAP == xfg_prob tersimpan di SQLite * 100
    stored_pct = exp["shot"]["xfg_prob"] * 100.0
    assert abs(exp["xfg_pct"] - stored_pct) <= 0.02

    # 3. shot_id tidak ada -> 404
    assert seeded_api_client.get("/api/shots/0022600426_999999/explain").status_code == 404


def test_api_leaderboards_season_and_latest_day(seeded_api_client: TestClient):
    # Mode season
    r_season = seeded_api_client.get(
        "/api/leaderboards",
        params={"season": "2026-27", "scope": "season", "min_fga": 5, "sort_by": "points_added", "order": "desc"},
    )
    assert r_season.status_code == 200
    lb = r_season.json()
    assert lb["scope"] == "season"
    assert lb["total_players"] > 0
    assert [row["rank"] for row in lb["items"]] == list(range(1, len(lb["items"]) + 1))
    pa_vals = [row["points_added"] for row in lb["items"]]
    assert pa_vals == sorted(pa_vals, reverse=True)

    # Mode latest_day (hanya 2026-12-24 -> Tatum & Camara, 1 FGA bersih masing-masing)
    r_day = seeded_api_client.get(
        "/api/leaderboards",
        params={"season": "2026-27", "scope": "latest_day", "min_fga": 1, "sort_by": "points_added"},
    )
    assert r_day.status_code == 200
    day_lb = r_day.json()
    assert day_lb["latest_game_date"] == "2026-12-24"
    assert day_lb["total_players"] == 2
    assert day_lb["items"][0]["player_name"] == "Toumani Camara"
    assert day_lb["items"][0]["points_added"] == pytest.approx(1.86, abs=0.01)

    # Search filter
    r_search = seeded_api_client.get(
        "/api/leaderboards",
        params={"season": "2026-27", "scope": "latest_day", "min_fga": 1, "search": "tatum"},
    )
    assert r_search.status_code == 200
    assert len(r_search.json()["items"]) == 1
    assert r_search.json()["items"][0]["player_name"] == "Jayson Tatum"


def test_api_teams_summary_and_detail_offense_defense(seeded_api_client: TestClient):
    r_sum = seeded_api_client.get("/api/teams/summary", params={"season": "2026-27"})
    assert r_sum.status_code == 200
    summary = r_sum.json()
    assert summary["season"] == "2026-27"
    assert summary["league_avg_xp"] > 0.5
    assert len(summary["teams"]) == 2
    bos = next(t for t in summary["teams"] if t["team_tricode"] == "BOS")
    assert bos["team_name"] == "Boston Celtics"
    assert bos["net_xp_diff"] == pytest.approx(bos["off_xp"] - bos["def_xp_allowed"], abs=1e-4)

    # Team Detail mode=offense
    r_off = seeded_api_client.get(
        "/api/teams/1610612738/detail", params={"season": "2026-27", "mode": "offense"}
    )
    assert r_off.status_code == 200
    d_off = r_off.json()
    assert d_off["team_tricode"] == "BOS"
    assert d_off["mode"] == "offense"
    assert sum(z["team_share_pct"] for z in d_off["shot_diet"]) == pytest.approx(100.0, abs=0.2)
    assert sum(z["league_share_pct"] for z in d_off["shot_diet"]) == pytest.approx(100.0, abs=0.2)
    assert len(d_off["players"]) > 0
    assert all(p["team_tricode"] == "BOS" for p in d_off["players"])
    assert len(d_off["shots"]) == d_off["total_shots_in_mode"]

    # Team Detail mode=defense (tembakan lawan POR melawan pertahanan BOS)
    r_def = seeded_api_client.get(
        "/api/teams/1610612738/detail", params={"season": "2026-27", "mode": "defense"}
    )
    assert r_def.status_code == 200
    d_def = r_def.json()
    assert d_def["mode"] == "defense"
    assert d_def["total_shots_in_mode"] == bos["def_fga"]
    assert all(p["team_tricode"] == "POR" for p in d_def["players"])

    # Tim tidak ada -> 404
    assert seeded_api_client.get("/api/teams/999999/detail").status_code == 404


@pytest.mark.skipif(not DEFAULT_DB_PATH.exists(), reason="Production SQLite DB belum ada")
def test_api_integration_production_db_2026_27(engine: ShotQualityEngine):
    """Integration test menyeluruh pada 6 endpoint menggunakan database produksi 2026-27."""
    app = create_app(db_path=DEFAULT_DB_PATH, engine=engine)
    with TestClient(app) as client:
        meta = client.get("/api/meta").json()
        assert meta["active_season"] == "2026-27"
        assert meta["total_games"] >= 450
        assert len(meta["teams"]) == 30

        teams_res = client.get("/api/teams/summary").json()
        assert len(teams_res["teams"]) == 30
        top_team_id = teams_res["teams"][0]["team_id"]

        for mode in ("offense", "defense"):
            td = client.get(f"/api/teams/{top_team_id}/detail", params={"mode": mode})
            assert td.status_code == 200
            assert len(td.json()["shot_diet"]) >= 6

        lb = client.get("/api/leaderboards", params={"min_fga": 100, "limit": 5}).json()
        assert len(lb["items"]) == 5
        top_player_id = lb["items"][0]["player_id"]

        ps = client.get(f"/api/players/{top_player_id}/shots").json()
        assert ps["summary"]["fga"] >= 100
        sample_shot_id = ps["shots"][0]["shot_id"]

        ex = client.get(f"/api/shots/{sample_shot_id}/explain").json()
        assert len(ex["grouped_factors"]) == 4
        grp_sum = sum(g["impact_pp"] for g in ex["grouped_factors"])
        assert abs(grp_sum - ex["total_delta_pp"]) <= 0.1
        assert abs(ex["xfg_pct"] - ex["shot"]["xfg_prob"] * 100.0) <= 0.02


@pytest.mark.skipif(
    not (DEFAULT_DB_PATH.exists() and DEFAULT_HISTORICAL_PARQUET.exists()),
    reason="Production SQLite atau historical_scored.parquet belum tersedia",
)
def test_api_multi_season_hybrid_routing(engine: ShotQualityEngine):
    """Verifikasi 4 musim (2023-24 s.d. 2026-27) aktif & SHAP on-demand bekerja pada musim historis."""
    app = create_app(engine=engine)
    with TestClient(app) as client:
        meta = client.get("/api/meta").json()
        assert {"2026-27", "2025-26", "2024-25", "2023-24"}.issubset(set(meta["seasons"]))

        # Cek musim historis 2024-25: 30 tim, leaderboard, player shots, dan SHAP explain
        teams_24 = client.get("/api/teams/summary", params={"season": "2024-25"}).json()
        assert len(teams_24["teams"]) == 30

        lb_24 = client.get(
            "/api/leaderboards", params={"season": "2024-25", "min_fga": 500, "limit": 3}
        ).json()
        assert len(lb_24["items"]) == 3
        pid = lb_24["items"][0]["player_id"]

        ps_24 = client.get(f"/api/players/{pid}/shots", params={"season": "2024-25"}).json()
        assert ps_24["season"] == "2024-25"
        assert ps_24["summary"]["fga"] >= 500

        hist_shot_id = ps_24["shots"][0]["shot_id"]
        exp_24 = client.get(f"/api/shots/{hist_shot_id}/explain").json()
        assert len(exp_24["grouped_factors"]) == 4
        grp_sum = sum(g["impact_pp"] for g in exp_24["grouped_factors"])
        assert abs(grp_sum - exp_24["total_delta_pp"]) <= 0.1
        assert abs(exp_24["xfg_pct"] - exp_24["shot"]["xfg_prob"] * 100.0) <= 0.03


def test_hf_space_bundle_staging_and_url_formatting(tmp_path: Path, seeded_api_client: TestClient):
    """Verifikasi endpoint root '/' untuk Docker health probe dan staging bundle Hugging Face Spaces."""
    root_res = seeded_api_client.get("/")
    assert root_res.status_code == 200
    assert root_res.json()["status"] == "ok"

    from scripts.sync_hf_space import format_hf_space_url, stage_hf_space_bundle

    assert format_hf_space_url("DavinGhani/nba-shot-quality-api") == "https://davinghani-nba-shot-quality-api.hf.space"
    assert format_hf_space_url("My_User/NBA.XP_Api") == "https://my-user-nba-xp-api.hf.space"
    with pytest.raises(ValueError):
        format_hf_space_url("invalid-space-id")

    repo_root = Path(__file__).resolve().parent.parent
    staged = stage_hf_space_bundle(repo_root, tmp_path / "hf_stage")
    staged_set = set(staged)

    # Artefak produksi wajib hadir
    assert "README.md" in staged_set
    assert "Dockerfile" in staged_set
    assert "requirements.txt" in staged_set
    assert "data/processed/nba_shots.db" in staged_set
    assert "data/processed/historical_scored.parquet" in staged_set
    assert "models/production/model_manifest.json" in staged_set
    assert "src/api/main.py" in staged_set

    # README Space wajib memakai YAML frontmatter sdk: docker & app_port: 7860
    space_readme = (tmp_path / "hf_stage" / "README.md").read_text(encoding="utf-8")
    assert space_readme.startswith("---")
    assert "sdk: docker" in space_readme
    assert "app_port: 7860" in space_readme

    # Pastikan file internal & frontend tidak pernah bocor ke bundle backend HF Space
    for forbidden in ("AGENTS.md", "BRAND.md", "design.md", "prd.md"):
        assert forbidden not in staged_set
    assert not any(p.startswith("web/") or p.startswith("test/") for p in staged)


