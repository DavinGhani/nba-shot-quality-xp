"""Modul koneksi, skema, upsert idempoten, dan query analitik SQLite."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_DB_PATH = Path("data/processed/nba_shots.db")
DEFAULT_HISTORICAL_PARQUET = Path("data/processed/historical_scored.parquet")
DEFAULT_HISTORICAL_CACHE_DB = Path("data/processed/.historical_cache.db")
WIB_TZ = timezone(timedelta(hours=7))

SHOT_COLUMNS: tuple[str, ...] = (
    "shot_id",
    "game_id",
    "event_id",
    "game_date",
    "season",
    "player_id",
    "player_name",
    "team_id",
    "team_tricode",
    "opponent_team_id",
    "opponent_tricode",
    "period",
    "seconds_rem_period",
    "is_clutch_2m",
    "loc_x",
    "loc_y",
    "dist_ft",
    "shot_angle_deg",
    "shot_zone",
    "shot_family",
    "action_key",
    "raw_action_text",
    "shot_value",
    "shot_made",
    "actual_points",
    "is_heave_excluded",
    "xfg_prob",
    "xp",
    "points_added",
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS shots (
    shot_id TEXT PRIMARY KEY,
    game_id TEXT NOT NULL,
    event_id INTEGER NOT NULL,
    game_date TEXT NOT NULL,
    season TEXT NOT NULL,
    player_id INTEGER NOT NULL,
    player_name TEXT NOT NULL,
    team_id INTEGER NOT NULL,
    team_tricode TEXT NOT NULL,
    opponent_team_id INTEGER NOT NULL,
    opponent_tricode TEXT NOT NULL,
    period INTEGER NOT NULL,
    seconds_rem_period REAL NOT NULL,
    is_clutch_2m INTEGER NOT NULL,
    loc_x REAL NOT NULL,
    loc_y REAL NOT NULL,
    dist_ft REAL NOT NULL,
    shot_angle_deg REAL NOT NULL,
    shot_zone TEXT NOT NULL,
    shot_family TEXT NOT NULL,
    action_key TEXT NOT NULL,
    raw_action_text TEXT NOT NULL,
    shot_value INTEGER NOT NULL,
    shot_made INTEGER NOT NULL,
    actual_points INTEGER NOT NULL,
    is_heave_excluded INTEGER NOT NULL,
    xfg_prob REAL NOT NULL,
    xp REAL NOT NULL,
    points_added REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_timestamp_utc TEXT NOT NULL,
    run_timestamp_wib TEXT NOT NULL,
    season TEXT NOT NULL,
    mode TEXT NOT NULL,
    games_checked INTEGER NOT NULL,
    games_ingested INTEGER NOT NULL,
    shots_ingested INTEGER NOT NULL,
    status TEXT NOT NULL,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_shots_season_player ON shots(season, player_id);
CREATE INDEX IF NOT EXISTS idx_shots_season_team ON shots(season, team_id);
CREATE INDEX IF NOT EXISTS idx_shots_season_opp ON shots(season, opponent_team_id);
CREATE INDEX IF NOT EXISTS idx_shots_game_id ON shots(game_id);
CREATE INDEX IF NOT EXISTS idx_shots_season_date ON shots(season, game_date);
CREATE INDEX IF NOT EXISTS idx_shots_season_heave ON shots(season, is_heave_excluded);
"""

_UPSERT_SHOTS_SQL = (
    f"INSERT OR REPLACE INTO shots ({', '.join(SHOT_COLUMNS)}) "
    f"VALUES ({', '.join(['?'] * len(SHOT_COLUMNS))})"
)


def get_connection(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Buka koneksi SQLite dengan mode WAL dan row_factory aktif."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Inisialisasi tabel dan indeks SQLite secara idempoten."""
    conn = get_connection(db_path)
    with conn:
        conn.executescript(SCHEMA_SQL)
    return conn


def checkpoint_db(conn: sqlite3.Connection) -> None:
    """Flush WAL ke file utama agar aman saat commit di GitHub Actions."""
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")


def ensure_historical_sqlite_cache(
    parquet_path: str | Path = DEFAULT_HISTORICAL_PARQUET,
    cache_db_path: str | Path = DEFAULT_HISTORICAL_CACHE_DB,
) -> Path | None:
    """
    Materialisasi file Parquet historis terkompresi (2023-24 s.d. 2025-26) ke cache
    SQLite lokal terindeks jika belum ada atau lebih lama dari file Parquet.
    Mendukung pre-built cache SQLite di dalam Docker image (zero RAM spike saat startup)
    serta streaming PyArrow batch (25k baris) agar hemat memori (<200 MB).
    """
    src = Path(parquet_path)
    dst = Path(cache_db_path)

    # Jika cache SQLite pre-built sudah tersedia dan up-to-date (atau Parquet telah dihapus di Docker),
    # langsung gunakan tanpa memuat ulang Parquet saat startup.
    if dst.exists() and dst.stat().st_size > 0:
        if not src.exists() or dst.stat().st_mtime >= src.stat().st_mtime:
            return dst

    if not src.exists():
        return None

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = dst.with_suffix(".db.tmp")
    if tmp_dst.exists():
        tmp_dst.unlink()

    import pyarrow.parquet as pq

    conn = sqlite3.connect(str(tmp_dst), timeout=60.0)
    try:
        conn.execute("PRAGMA journal_mode=OFF;")
        conn.execute("PRAGMA synchronous=OFF;")
        conn.execute("PRAGMA temp_store=FILE;")
        conn.execute("PRAGMA cache_size=-16000;")

        # Buat tabel tanpa indeks terlebih dahulu agar bulk insert 657k baris jauh lebih cepat
        table_ddl = SCHEMA_SQL.split("CREATE INDEX")[0]
        conn.executescript(table_ddl)

        pf = pq.ParquetFile(src)
        with conn:
            for batch in pf.iter_batches(batch_size=25_000, columns=list(SHOT_COLUMNS)):
                chunk = batch.to_pandas()
                conn.executemany(_UPSERT_SHOTS_SQL, _prepare_shot_records(chunk))

        # Bangun seluruh 6 indeks sekaligus setelah insert selesai
        index_lines = [
            line for line in SCHEMA_SQL.splitlines() if line.strip().startswith("CREATE INDEX")
        ]
        with conn:
            conn.executescript("\n".join(index_lines))
        conn.execute("ANALYZE;")
        conn.execute("PRAGMA journal_mode=DELETE;")
    finally:
        conn.close()

    tmp_dst.replace(dst)
    return dst


def get_ingested_game_ids(conn: sqlite3.Connection, season: str | None = None) -> set[str]:
    """Kembalikan seluruh game_id yang sudah tersimpan di tabel shots."""
    if season:
        rows = conn.execute(
            "SELECT DISTINCT game_id FROM shots WHERE season = ?",
            (season,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT DISTINCT game_id FROM shots").fetchall()
    return {str(r["game_id"]) for r in rows}


def get_known_player_names(conn: sqlite3.Connection) -> dict[int, str]:
    """Ambil cache player_id -> player_name yang sudah ada di DB (prioritas nama lengkap)."""
    rows = conn.execute(
        "SELECT player_id, player_name FROM shots GROUP BY player_id"
    ).fetchall()
    result: dict[int, str] = {}
    for r in rows:
        pid = int(r["player_id"])
        name = str(r["player_name"]).strip()
        # Abaikan nama singkatan seperti 'J. Tatum' agar tetap bisa di-upgrade jika ada nama lengkap
        if name and not (len(name) >= 3 and name[1] == "." and name[2] == " "):
            result[pid] = name
    return result


def _prepare_shot_records(df: pd.DataFrame) -> list[tuple[Any, ...]]:
    missing = [c for c in SHOT_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"DataFrame kekurangan kolom wajib untuk tabel shots: {missing}")

    records: list[tuple[Any, ...]] = []
    for row in df[list(SHOT_COLUMNS)].itertuples(index=False, name=None):
        records.append(
            (
                str(row[0]),     # shot_id
                str(row[1]),     # game_id
                int(row[2]),     # event_id
                str(row[3]),     # game_date
                str(row[4]),     # season
                int(row[5]),     # player_id
                str(row[6]),     # player_name
                int(row[7]),     # team_id
                str(row[8]),     # team_tricode
                int(row[9]),     # opponent_team_id
                str(row[10]),    # opponent_tricode
                int(row[11]),    # period
                float(row[12]),  # seconds_rem_period
                int(row[13]),    # is_clutch_2m
                float(row[14]),  # loc_x
                float(row[15]),  # loc_y
                float(row[16]),  # dist_ft
                float(row[17]),  # shot_angle_deg
                str(row[18]),    # shot_zone
                str(row[19]),    # shot_family
                str(row[20]),    # action_key
                str(row[21]),    # raw_action_text
                int(row[22]),    # shot_value
                int(row[23]),    # shot_made
                int(row[24]),    # actual_points
                int(row[25]),    # is_heave_excluded
                float(row[26]),  # xfg_prob
                float(row[27]),  # xp
                float(row[28]),  # points_added
            )
        )
    return records


def upsert_shots(conn: sqlite3.Connection, df: pd.DataFrame) -> int:
    """
    Simpan tembakan ke SQLite secara idempoten (INSERT OR REPLACE) dalam satu transaksi.
    Mengembalikan jumlah baris yang diproses.
    """
    if df.empty:
        return 0
    records = _prepare_shot_records(df)
    with conn:
        conn.executemany(_UPSERT_SHOTS_SQL, records)
    return len(records)


def record_pipeline_run(
    conn: sqlite3.Connection,
    *,
    season: str,
    mode: str,
    games_checked: int,
    games_ingested: int,
    shots_ingested: int,
    status: str,
    notes: str | None = None,
    now_utc: datetime | None = None,
) -> int:
    """Catat metadata eksekusi ETL ke tabel pipeline_runs (UTC & WIB)."""
    ts_utc = now_utc or datetime.now(timezone.utc)
    if ts_utc.tzinfo is None:
        ts_utc = ts_utc.replace(tzinfo=timezone.utc)
    ts_wib = ts_utc.astimezone(WIB_TZ)

    utc_str = ts_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    wib_str = ts_wib.strftime("%Y-%m-%d %H:%M:%S WIB")

    with conn:
        cur = conn.execute(
            """
            INSERT INTO pipeline_runs (
                run_timestamp_utc, run_timestamp_wib, season, mode,
                games_checked, games_ingested, shots_ingested, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                utc_str,
                wib_str,
                season,
                mode,
                int(games_checked),
                int(games_ingested),
                int(shots_ingested),
                status,
                notes,
            ),
        )
    return int(cur.lastrowid)


def get_latest_pipeline_run(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """Ambil catatan eksekusi ETL terakhir."""
    row = conn.execute(
        "SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    return dict(row) if row is not None else None


def get_db_summary(conn: sqlite3.Connection, season: str = "2026-27") -> dict[str, Any]:
    """Ringkasan isi tabel shots untuk musim tertentu."""
    row = conn.execute(
        """
        SELECT
            COUNT(DISTINCT game_id) AS total_games,
            COUNT(*) AS total_shots,
            COALESCE(SUM(CASE WHEN is_heave_excluded = 1 THEN 1 ELSE 0 END), 0) AS heave_excluded_shots,
            COALESCE(SUM(CASE WHEN is_heave_excluded = 0 THEN 1 ELSE 0 END), 0) AS clean_shots,
            MIN(game_date) AS min_game_date,
            MAX(game_date) AS max_game_date
        FROM shots
        WHERE season = ?
        """,
        (season,),
    ).fetchone()
    summary = dict(row) if row is not None else {}
    summary["season"] = season
    summary["latest_run"] = get_latest_pipeline_run(conn)
    return summary


def query_player_leaderboard(
    conn: sqlite3.Connection,
    season: str = "2026-27",
    min_fga: int = 100,
    sort_by: str = "points_added",
    limit: int = 10,
    include_heaves: bool = False,
) -> list[dict[str, Any]]:
    """Agregasi leaderboard pemain dengan pengecualian heave secara default."""
    allowed_sorts = {
        "points_added": "points_added DESC",
        "delta_fg_pp": "delta_fg_pp DESC",
        "avg_xp": "avg_xp DESC",
        "fga": "fga DESC",
    }
    order_clause = allowed_sorts.get(sort_by, "points_added DESC")
    heave_filter = "" if include_heaves else "AND is_heave_excluded = 0"

    sql = f"""
        SELECT
            player_id,
            player_name,
            (
                SELECT s2.team_tricode
                FROM shots s2
                WHERE s2.season = s.season AND s2.player_id = s.player_id
                ORDER BY s2.game_date DESC, s2.event_id DESC
                LIMIT 1
            ) AS team_tricode,
            COUNT(*) AS fga,
            SUM(shot_made) AS fgm,
            ROUND(100.0 * AVG(shot_made), 2) AS actual_fg_pct,
            ROUND(100.0 * AVG(xfg_prob), 2) AS xfg_pct,
            ROUND(100.0 * (AVG(shot_made) - AVG(xfg_prob)), 2) AS delta_fg_pp,
            ROUND(AVG(xp), 4) AS avg_xp,
            ROUND(SUM(points_added), 2) AS points_added
        FROM shots s
        WHERE season = ? {heave_filter}
        GROUP BY player_id, player_name
        HAVING COUNT(*) >= ?
        ORDER BY {order_clause}
        LIMIT ?
    """
    rows = conn.execute(sql, (season, int(min_fga), int(limit))).fetchall()
    return [dict(r) for r in rows]


def query_team_summary(
    conn: sqlite3.Connection,
    season: str = "2026-27",
    include_heaves: bool = False,
) -> list[dict[str, Any]]:
    """
    Agregasi kualitas tim (Offense vs Defense) untuk kuadran xP.
    Secara default mengecualikan is_heave_excluded = 1.
    """
    heave_filter = "" if include_heaves else "AND is_heave_excluded = 0"

    sql = f"""
        WITH off AS (
            SELECT
                team_id,
                MAX(team_tricode) AS team_tricode,
                COUNT(DISTINCT game_id) AS games,
                COUNT(*) AS off_fga,
                SUM(shot_made) AS off_fgm,
                ROUND(100.0 * AVG(shot_made), 2) AS off_actual_fg_pct,
                ROUND(100.0 * AVG(xfg_prob), 2) AS off_xfg_pct,
                ROUND(AVG(xp), 4) AS off_xp,
                ROUND(SUM(points_added), 2) AS off_pts_added
            FROM shots
            WHERE season = ? {heave_filter}
            GROUP BY team_id
        ),
        def AS (
            SELECT
                opponent_team_id AS team_id,
                MAX(opponent_tricode) AS def_tricode,
                COUNT(*) AS def_fga,
                SUM(shot_made) AS def_fgm,
                ROUND(100.0 * AVG(shot_made), 2) AS def_actual_fg_allowed,
                ROUND(100.0 * AVG(xfg_prob), 2) AS def_xfg_allowed,
                ROUND(AVG(xp), 4) AS def_xp_allowed,
                ROUND(-SUM(points_added), 2) AS def_pts_saved
            FROM shots
            WHERE season = ? {heave_filter}
            GROUP BY opponent_team_id
        )
        SELECT
            off.team_id,
            COALESCE(off.team_tricode, def.def_tricode) AS team_tricode,
            off.games,
            off.off_fga,
            off.off_fgm,
            off.off_actual_fg_pct,
            off.off_xfg_pct,
            off.off_xp,
            off.off_pts_added,
            def.def_fga,
            def.def_fgm,
            def.def_actual_fg_allowed,
            def.def_xfg_allowed,
            def.def_xp_allowed,
            def.def_pts_saved,
            ROUND(off.off_xp - def.def_xp_allowed, 4) AS net_xp_diff
        FROM off
        INNER JOIN def ON off.team_id = def.team_id
        ORDER BY net_xp_diff DESC
    """
    rows = conn.execute(sql, (season, season)).fetchall()
    return [dict(r) for r in rows]
