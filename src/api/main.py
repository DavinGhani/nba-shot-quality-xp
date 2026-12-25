"""
Backend FastAPI produksi untuk NBA Shot Quality & Expected Points (xP) Explorer.

Arsitektur Hybrid Multi-Season ($0/bulan, aman limit 100 MB GitHub):
- Musim live (2026-27): dibaca langsung dari data/processed/nba_shots.db (auto-update harian).
- Musim historis (2023-24, 2024-25, 2025-26): dibaca dari cache SQLite lokal (.historical_cache.db)
  yang otomatis dimaterialisasi sekali saat startup dari data/processed/historical_scored.parquet.
- ShotQualityEngine dimuat sekali saat startup (lifespan singleton) + pre-warm SHAP explainers.
"""

from __future__ import annotations

import os
import sqlite3
from collections import OrderedDict
from collections.abc import Callable
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Lock
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from src.api.queries import (
    fetch_game_shots_for_explain,
    fetch_leaderboards,
    fetch_meta,
    fetch_player_shots,
    fetch_team_detail,
    fetch_teams_summary,
    get_available_seasons,
)
from src.api.schemas import (
    HealthResponse,
    LeaderboardResponse,
    MetaResponse,
    PlayerShotsResponse,
    ShotExplainResponse,
    TeamDetailResponse,
    TeamsSummaryResponse,
)
from src.db import (
    DEFAULT_DB_PATH,
    DEFAULT_HISTORICAL_CACHE_DB,
    DEFAULT_HISTORICAL_PARQUET,
    ensure_historical_sqlite_cache,
    get_latest_pipeline_run,
)
from src.features import build_all_features
from src.inference import ShotQualityEngine


def _parse_cors_origins() -> list[str]:
    default_origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ]
    raw_extra = os.environ.get("CORS_ORIGINS", "")
    extras = [o.strip() for o in raw_extra.split(",") if o.strip()]
    return list(dict.fromkeys(default_origins + extras))


def _open_readonly_connection(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Database SQLite tidak ditemukan di '{db_path}'. Jalankan backfill Fase 4 terlebih dahulu.",
        )
    conn = sqlite3.connect(
        f"file:{db_path.resolve().as_posix()}?mode=ro",
        uri=True,
        timeout=30.0,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA temp_store=MEMORY;")
    conn.execute("PRAGMA cache_size=-16000;")
    return conn


@contextmanager
def _ro_conn(db_path: Path):
    conn = _open_readonly_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


def _db_signature(db_path: Path) -> tuple[str, int, int]:
    st = db_path.stat()
    return (str(db_path.resolve()), st.st_mtime_ns, st.st_size)


class _MtimeLRUCache:
    """Cache in-memory ringan yang otomatis invalidate saat file SQLite diperbarui."""

    def __init__(self, maxsize: int = 256) -> None:
        self._maxsize = maxsize
        self._data: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        self._lock = Lock()

    def get_or_compute(self, key: tuple[Any, ...], fn: Callable[[], Any]) -> Any:
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
                return self._data[key]
        val = fn()
        with self._lock:
            self._data[key] = val
            self._data.move_to_end(key)
            while len(self._data) > self._maxsize:
                self._data.popitem(last=False)
        return val


def _discover_season_routing(
    live_db: Path,
    hist_db: Path | None,
) -> tuple[list[str], dict[str, Path]]:
    """Petakan setiap season tersedia ke file SQLite-nya (live diprioritaskan jika overlap)."""
    season_map: dict[str, Path] = {}
    if hist_db is not None and hist_db.exists():
        with _ro_conn(hist_db) as hconn:
            for s in get_available_seasons(hconn):
                season_map[s] = hist_db
    if live_db.exists():
        with _ro_conn(live_db) as lconn:
            for s in get_available_seasons(lconn):
                season_map[s] = live_db
    seasons_sorted = sorted(season_map.keys(), reverse=True)
    return seasons_sorted, season_map


def _resolve_season_db(request: Request, requested_season: str | None) -> tuple[str, Path]:
    live_db = Path(request.app.state.db_path)
    hist_db: Path | None = request.app.state.historical_db_path
    seasons, season_map = _discover_season_routing(live_db, hist_db)

    if not requested_season:
        default_season = seasons[0] if seasons else "2026-27"
        return default_season, season_map.get(default_season, live_db)

    if requested_season in season_map:
        return requested_season, season_map[requested_season]

    return requested_season, live_db


def create_app(
    *,
    db_path: str | Path | None = None,
    historical_parquet_path: str | Path | None = None,
    historical_cache_db_path: str | Path | None = None,
    engine: ShotQualityEngine | None = None,
) -> FastAPI:
    """Factory FastAPI agar mudah diuji dengan TestClient dan database terisolasi."""
    is_custom_db = db_path is not None
    resolved_db_path = Path(db_path or os.environ.get("NBA_DB_PATH", str(DEFAULT_DB_PATH)))

    if historical_parquet_path is not None:
        resolved_hist_parquet: Path | None = Path(historical_parquet_path)
    elif not is_custom_db:
        resolved_hist_parquet = Path(
            os.environ.get("NBA_HISTORICAL_PARQUET", str(DEFAULT_HISTORICAL_PARQUET))
        )
    else:
        resolved_hist_parquet = None

    resolved_hist_cache = Path(
        historical_cache_db_path
        or os.environ.get("NBA_HISTORICAL_CACHE_DB", str(DEFAULT_HISTORICAL_CACHE_DB))
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db_path = resolved_db_path
        app.state.historical_db_path = (
            ensure_historical_sqlite_cache(resolved_hist_parquet, resolved_hist_cache)
            if resolved_hist_parquet is not None
            else None
        )
        app.state.cache = _MtimeLRUCache(maxsize=256)
        if engine is not None:
            app.state.engine = engine
        else:
            loaded = ShotQualityEngine()
            loaded._ensure_explainers()
            app.state.engine = loaded
        yield

    app = FastAPI(
        title="NBA Shot Quality & Expected Points (xP) API",
        version="1.1.0",
        description=(
            "REST API analitik NBA multi-season berbasis ensemble 50% CatBoost + 50% LightGBM "
            "(43 fitur kanonik) dengan penjelasan SHAP 4 faktor basket secara on-demand."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_cors_origins(),
        allow_origin_regex=r"https://.*\.(workers\.dev|pages\.dev|vercel\.app)",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/", tags=["System"])
    def root() -> dict[str, str]:
        return {
            "service": "COURT-XP NBA Shot Quality & Expected Points (xP) API",
            "status": "ok",
            "health": "/health",
            "docs": "/docs",
        }

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    def health(request: Request) -> HealthResponse:
        return HealthResponse(
            status="ok",
            engine_loaded=getattr(request.app.state, "engine", None) is not None,
            db_path=str(request.app.state.db_path),
        )

    @app.get("/api/meta", response_model=MetaResponse, tags=["Metadata"])
    def api_meta(
        request: Request,
        season: str | None = Query(default=None, description="Musim NBA opsional (mis. 2026-27)"),
    ) -> MetaResponse:
        live_db = Path(request.app.state.db_path)
        hist_db: Path | None = request.app.state.historical_db_path
        all_seasons, _ = _discover_season_routing(live_db, hist_db)
        target_season, target_db = _resolve_season_db(request, season)

        sig_live = _db_signature(live_db) if live_db.exists() else ("", 0, 0)
        sig_target = _db_signature(target_db)
        key = ("meta", sig_live, sig_target, target_season, tuple(all_seasons))

        def _compute() -> dict[str, Any]:
            with _ro_conn(target_db) as conn:
                data = fetch_meta(conn, season=target_season)
            data["seasons"] = all_seasons or data["seasons"]
            # Selalu ambil metadata Last Updated dari database live (pipeline_runs)
            if target_db != live_db and live_db.exists():
                with _ro_conn(live_db) as lconn:
                    latest_run = get_latest_pipeline_run(lconn)
                if latest_run:
                    data["last_updated_wib"] = latest_run["run_timestamp_wib"]
                    data["last_updated_utc"] = latest_run["run_timestamp_utc"]
                    data["last_run_status"] = latest_run["status"]
            return data

        return MetaResponse(**request.app.state.cache.get_or_compute(key, _compute))

    @app.get("/api/players/{player_id}/shots", response_model=PlayerShotsResponse, tags=["Players"])
    def api_player_shots(
        player_id: int,
        request: Request,
        season: str | None = Query(default=None),
        date_from: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
        date_to: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
        period: int | None = Query(default=None, ge=1, le=10),
        shot_zone: str | None = Query(default=None),
        shot_family: str | None = Query(default=None),
        include_heaves: bool = Query(default=False),
        clutch_only: bool = Query(default=False),
    ) -> PlayerShotsResponse:
        target_season, target_db = _resolve_season_db(request, season)
        with _ro_conn(target_db) as conn:
            result = fetch_player_shots(
                conn,
                player_id=player_id,
                season=target_season,
                date_from=date_from,
                date_to=date_to,
                period=period,
                shot_zone=shot_zone,
                shot_family=shot_family,
                include_heaves=include_heaves,
                clutch_only=clutch_only,
            )
        if result is None:
            raise HTTPException(
                status_code=404,
                detail=f"Player player_id={player_id} not found for season {target_season}.",
            )
        return PlayerShotsResponse(**result)

    @app.get("/api/shots/{shot_id}/explain", response_model=ShotExplainResponse, tags=["SHAP"])
    def api_explain_shot(
        shot_id: str,
        request: Request,
        top_n: int = Query(default=8, ge=1, le=43),
    ) -> ShotExplainResponse:
        live_db = Path(request.app.state.db_path)
        hist_db: Path | None = request.app.state.historical_db_path

        loaded = None
        source_db = live_db
        with _ro_conn(live_db) as conn:
            loaded = fetch_game_shots_for_explain(conn, shot_id=shot_id)

        if loaded is None and hist_db is not None and hist_db.exists():
            with _ro_conn(hist_db) as hconn:
                loaded = fetch_game_shots_for_explain(hconn, shot_id=shot_id)
                if loaded is not None:
                    source_db = hist_db

        if loaded is None:
            raise HTTPException(status_code=404, detail=f"Shot shot_id='{shot_id}' not found.")

        target_meta, game_df = loaded
        featured_game = build_all_features(game_df)
        target_row = featured_game.loc[featured_game["shot_id"] == shot_id].head(1)
        if target_row.empty:
            raise HTTPException(
                status_code=404,
                detail=f"Failed to reconstruct feature row for shot_id='{shot_id}'.",
            )

        eng: ShotQualityEngine = request.app.state.engine
        key = ("explain", _db_signature(source_db), shot_id, top_n)
        explanation = request.app.state.cache.get_or_compute(
            key, lambda: eng.explain_shot(target_row, top_n=top_n)
        )
        return ShotExplainResponse(
            shot_id=shot_id,
            baseline_pct=explanation["baseline_pct"],
            xfg_pct=explanation["xfg_pct"],
            total_delta_pp=explanation["total_delta_pp"],
            grouped_factors=explanation["grouped_factors"],
            top_features=explanation["top_features"],
            shot=target_meta,
        )

    @app.get("/api/leaderboards", response_model=LeaderboardResponse, tags=["Leaderboards"])
    def api_leaderboards(
        request: Request,
        season: str | None = Query(default=None),
        scope: Literal["season", "latest_day"] = Query(default="season"),
        min_fga: int | None = Query(default=None, ge=1, le=2000),
        sort_by: Literal[
            "points_added", "delta_fg_pp", "avg_xp", "xfg_pct", "actual_fg_pct", "fga"
        ] = Query(default="points_added"),
        order: Literal["desc", "asc"] = Query(default="desc"),
        limit: int = Query(default=50, ge=1, le=500),
        search: str | None = Query(default=None),
        team_id: int | None = Query(default=None),
        include_heaves: bool = Query(default=False),
    ) -> LeaderboardResponse:
        target_season, target_db = _resolve_season_db(request, season)
        key = (
            "leaderboards",
            _db_signature(target_db),
            target_season,
            scope,
            min_fga,
            sort_by,
            order,
            limit,
            search,
            team_id,
            include_heaves,
        )

        def _compute() -> dict[str, Any]:
            with _ro_conn(target_db) as conn:
                return fetch_leaderboards(
                    conn,
                    season=target_season,
                    scope=scope,
                    min_fga=min_fga,
                    sort_by=sort_by,
                    order=order,
                    limit=limit,
                    search=search,
                    team_id=team_id,
                    include_heaves=include_heaves,
                )

        return LeaderboardResponse(**request.app.state.cache.get_or_compute(key, _compute))

    @app.get("/api/teams/summary", response_model=TeamsSummaryResponse, tags=["Teams"])
    def api_teams_summary(
        request: Request,
        season: str | None = Query(default=None),
        include_heaves: bool = Query(default=False),
    ) -> TeamsSummaryResponse:
        target_season, target_db = _resolve_season_db(request, season)
        key = ("teams_summary", _db_signature(target_db), target_season, include_heaves)

        def _compute() -> dict[str, Any]:
            with _ro_conn(target_db) as conn:
                return fetch_teams_summary(
                    conn,
                    season=target_season,
                    include_heaves=include_heaves,
                )

        return TeamsSummaryResponse(**request.app.state.cache.get_or_compute(key, _compute))

    @app.get("/api/teams/{team_id}/detail", response_model=TeamDetailResponse, tags=["Teams"])
    def api_team_detail(
        team_id: int,
        request: Request,
        season: str | None = Query(default=None),
        mode: Literal["offense", "defense"] = Query(default="offense"),
        include_heaves: bool = Query(default=False),
        shot_limit: int = Query(default=1500, ge=50, le=5000),
    ) -> TeamDetailResponse:
        target_season, target_db = _resolve_season_db(request, season)
        key = (
            "team_detail",
            _db_signature(target_db),
            team_id,
            target_season,
            mode,
            include_heaves,
            shot_limit,
        )

        def _compute() -> dict[str, Any] | None:
            with _ro_conn(target_db) as conn:
                return fetch_team_detail(
                    conn,
                    team_id=team_id,
                    season=target_season,
                    mode=mode,
                    include_heaves=include_heaves,
                    shot_limit=shot_limit,
                )

        result = request.app.state.cache.get_or_compute(key, _compute)
        if result is None:
            raise HTTPException(
                status_code=404,
                detail=f"Team team_id={team_id} not found for season {target_season}.",
            )
        return TeamDetailResponse(**result)

    return app


app = create_app()
