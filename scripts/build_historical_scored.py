"""
Score dataset historis (2023-24, 2024-25, 2025-26) menggunakan ShotQualityEngine produksi
dan simpan ke data/processed/historical_scored.parquet (kompresi ZSTD, <30 MB, aman untuk GitHub).

Guardrails:
- TIDAK memodifikasi models/production/ maupun src/features.py / src/inference.py.
- Menyimpan tepat 29 kolom kontrak SHOT_COLUMNS agar identik 100% dengan tabel SQLite live 2026-27.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from nba_api.stats.static import teams as static_teams

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.db import DEFAULT_HISTORICAL_PARQUET, SHOT_COLUMNS, ensure_historical_sqlite_cache  # noqa: E402
from src.inference import ShotQualityEngine  # noqa: E402

INPUT_PARQUET = Path("data/processed/historical_shots.parquet")
OUTPUT_PARQUET = DEFAULT_HISTORICAL_PARQUET


def build_historical_scored(
    input_path: Path = INPUT_PARQUET,
    output_path: Path = OUTPUT_PARQUET,
    build_cache: bool = True,
) -> Path:
    t0 = time.perf_counter()
    print(f"[1/4] Membaca {input_path}...")
    df = pd.read_parquet(input_path)
    print(f"      Baris: {len(df):,} | Musim: {sorted(df['season'].unique().tolist())}")

    id_to_tri = {int(t["id"]): str(t["abbreviation"]) for t in static_teams.get_teams()}
    df["game_id"] = df["game_id"].astype(str).str.zfill(10)
    df["event_id"] = df["event_id"].astype(int)
    df["shot_id"] = df["game_id"] + "_" + df["event_id"].astype(str)
    df["team_id"] = df["team_id"].astype(int)
    df["opponent_team_id"] = df["opponent_team_id"].astype(int)
    df["team_tricode"] = df["team_id"].map(id_to_tri).fillna("UNK")
    df["opponent_tricode"] = df["opponent_team_id"].map(id_to_tri).fillna("UNK")

    print("[2/4] Memuat ShotQualityEngine produksi & scoring per musim...")
    engine = ShotQualityEngine()
    scored_chunks: list[pd.DataFrame] = []
    for season in sorted(df["season"].unique().tolist()):
        sub = df[df["season"] == season].copy()
        s_t0 = time.perf_counter()
        scored = engine.score_dataframe(sub)
        scored_chunks.append(scored[list(SHOT_COLUMNS)])
        print(
            f"      {season}: {len(scored):,} tembakan selesai dalam {time.perf_counter() - s_t0:.1f}s "
            f"(FG={scored['shot_made'].mean()*100:.2f}%, xFG={scored['xfg_prob'].mean()*100:.2f}%)"
        )

    out = pd.concat(scored_chunks, ignore_index=True)

    # Downcast aman agar file Parquet ringkas (<25 MB, jauh di bawah batas 100 MB GitHub)
    for col in ("event_id", "player_id", "team_id", "opponent_team_id"):
        out[col] = out[col].astype(np.int32)
    for col in ("period", "is_clutch_2m", "shot_value", "shot_made", "actual_points", "is_heave_excluded"):
        out[col] = out[col].astype(np.int16)
    for col in ("seconds_rem_period", "loc_x", "loc_y", "dist_ft", "shot_angle_deg", "xfg_prob", "xp", "points_added"):
        out[col] = out[col].astype(np.float32)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"[3/4] Menyimpan {output_path} (kompresi ZSTD)...")
    out.to_parquet(output_path, index=False, compression="zstd")
    size_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"      Selesai: {output_path} ({size_mb:.2f} MB) dalam {time.perf_counter() - t0:.1f}s")

    if build_cache:
        print("[4/4] Mematerialisasi cache SQLite historis lokal (.historical_cache.db)...")
        cache_path = ensure_historical_sqlite_cache(output_path)
        if cache_path:
            c_mb = cache_path.stat().st_size / (1024 * 1024)
            print(f"      Cache siap: {cache_path} ({c_mb:.2f} MB)")

    return output_path


if __name__ == "__main__":
    build_historical_scored()
