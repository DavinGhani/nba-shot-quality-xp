import argparse
import random
import sys
import time
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import shotchartdetail
from nba_api.stats.static import teams

# Pastikan import src.* berjalan saat dipanggil dari root repo
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.features import add_common_features

DEFAULT_SEASONS = ["2023-24", "2024-25", "2025-26"]
SEASON_TYPE = "Regular Season"
RAW_DIR = Path("data/raw/by_team")
PROCESSED_PATH = Path("data/processed/historical_shots.parquet")

RETRY_DELAYS = [5, 12, 25, 45]


def fetch_team_season(season: str, team_id: int, team_abbr: str, force: bool = False) -> Path:
    """Tarik semua FGA satu tim dalam satu musim dengan checkpoint Parquet + retry backoff."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RAW_DIR / f"shots_{season}_{team_id}.parquet"

    if out_path.exists() and not force:
        print(f"  [SKIP] {season} | {team_abbr} ({team_id}) sudah ada.")
        return out_path

    last_exc = None
    for attempt in range(1, len(RETRY_DELAYS) + 2):
        try:
            sc = shotchartdetail.ShotChartDetail(
                team_id=team_id,
                player_id=0,
                game_id_nullable="",
                context_measure_simple="FGA",
                season_nullable=season,
                season_type_all_star=SEASON_TYPE,
                timeout=60,
            )
            df = sc.get_data_frames()[0]
            if df.empty:
                raise RuntimeError(f"Data kosong untuk {season} {team_abbr}")

            df["GAME_ID"] = df["GAME_ID"].astype(str).str.zfill(10)
            df["SEASON"] = season
            df.to_parquet(out_path, index=False)
            print(f"  [OK]   {season} | {team_abbr} ({team_id}) -> {len(df):,} baris")
            return out_path

        except Exception as exc:
            last_exc = exc
            if attempt <= len(RETRY_DELAYS):
                wait = RETRY_DELAYS[attempt - 1] + random.uniform(0.5, 2.0)
                print(
                    f"  [RETRY {attempt}] {season} | {team_abbr} gagal ({exc}). "
                    f"Tunggu {wait:.1f} dtk..."
                )
                time.sleep(wait)

    raise RuntimeError(f"Gagal total menarik {season} {team_abbr} ({team_id}): {last_exc}")


def build_unified_dataset(paths: list[Path]) -> pd.DataFrame:
    """Gabungkan semua file tim-musim, petakan opponent_team_id, dan hitung fitur kanonik."""
    frames = [pd.read_parquet(p) for p in paths]
    raw = pd.concat(frames, ignore_index=True)

    raw["GAME_ID"] = raw["GAME_ID"].astype(str).str.zfill(10)
    raw = raw.drop_duplicates(subset=["GAME_ID", "GAME_EVENT_ID"]).reset_index(drop=True)

    # Mapping opponent_team_id dari HTM/VTM tricode (+ fallback antar TEAM_ID dalam 1 GAME_ID)
    abbr_to_id = {t["abbreviation"]: int(t["id"]) for t in teams.get_teams()}
    htm_id = raw["HTM"].map(abbr_to_id)
    vtm_id = raw["VTM"].map(abbr_to_id)
    opp_from_codes = vtm_id.where(raw["TEAM_ID"].astype(int) == htm_id, htm_id)
    raw["opponent_team_id"] = opp_from_codes

    # Fallback jika ada tricode historis tidak cocok
    missing_opp = raw["opponent_team_id"].isna()
    if missing_opp.any():
        game_teams = raw.groupby("GAME_ID")["TEAM_ID"].unique().to_dict()
        def _resolve_opp(row):
            tlist = game_teams.get(row["GAME_ID"], [])
            for tid in tlist:
                if int(tid) != int(row["TEAM_ID"]):
                    return int(tid)
            return None
        raw.loc[missing_opp, "opponent_team_id"] = raw.loc[missing_opp].apply(_resolve_opp, axis=1)

    # Standarisasi nama kolom ke skema kontrak tabel 'shots'
    shot_value = raw["SHOT_TYPE"].astype(str).str.startswith("3").map({True: 3, False: 2})
    game_date = pd.to_datetime(raw["GAME_DATE"].astype(str), format="%Y%m%d", errors="coerce")
    if game_date.isna().any():
        fallback_dt = pd.to_datetime(raw["GAME_DATE"], errors="coerce")
        game_date = game_date.fillna(fallback_dt)

    unified = pd.DataFrame({
        "game_id": raw["GAME_ID"],
        "event_id": raw["GAME_EVENT_ID"].astype(int),
        "season": raw["SEASON"],
        "game_date": game_date.dt.strftime("%Y-%m-%d"),
        "player_id": raw["PLAYER_ID"].astype(int),
        "player_name": raw["PLAYER_NAME"].astype(str),
        "team_id": raw["TEAM_ID"].astype(int),
        "opponent_team_id": raw["opponent_team_id"].astype("Int64"),
        "period": raw["PERIOD"].astype(int),
        "seconds_rem_period": (
            raw["MINUTES_REMAINING"].astype(int) * 60
            + raw["SECONDS_REMAINING"].astype(float)
        ),
        "loc_x": raw["LOC_X"].astype(float),
        "loc_y": raw["LOC_Y"].astype(float),
        "shot_value": shot_value.astype(int),
        "raw_action_text": raw["ACTION_TYPE"].astype(str),
        "shot_made": raw["SHOT_MADE_FLAG"].astype(int),
        "actual_points": raw["SHOT_MADE_FLAG"].astype(int) * shot_value.astype(int),
        # Kolom referensi NBA untuk audit validasi (bukan fitur ML)
        "nba_shot_zone_basic": raw["SHOT_ZONE_BASIC"].astype(str),
    })

    unified = add_common_features(unified)
    PROCESSED_PATH.parent.mkdir(parents=True, exist_ok=True)
    unified.to_parquet(PROCESSED_PATH, index=False)
    return unified


def print_validation_report(df: pd.DataFrame) -> None:
    print("\n=== RINGKASAN DATASET HISTORIS ===")
    by_season = (
        df.groupby("season")
        .agg(
            games=("game_id", "nunique"),
            shots=("event_id", "count"),
            fg_pct=("shot_made", "mean"),
            null_opp=("opponent_team_id", lambda s: int(s.isna().sum())),
        )
    )
    by_season["fg_pct"] = (by_season["fg_pct"] * 100).round(2)
    print(by_season.to_string())

    print("\n=== DISTRIBUSI shot_family ===")
    print(df["shot_family"].value_counts().to_string())

    print("\n=== AUDIT ZONA: shot_zone (kita) vs nba_shot_zone_basic (resmi) ===")
    ct = pd.crosstab(df["shot_zone"], df["nba_shot_zone_basic"])
    print(ct.to_string())

    print(f"\nNull loc_x: {int(df['loc_x'].isna().sum())} | Null loc_y: {int(df['loc_y'].isna().sum())}")
    print(f"File tersimpan di: {PROCESSED_PATH} ({PROCESSED_PATH.stat().st_size / (1024*1024):.1f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fase 2: Tarik data historis ShotChartDetail ke Parquet")
    parser.add_argument("--seasons", nargs="+", default=DEFAULT_SEASONS, help="Daftar musim (contoh: 2024-25 2025-26)")
    parser.add_argument("--force", action="store_true", help="Tarik ulang walau file Parquet tim sudah ada")
    args = parser.parse_args()

    all_teams = sorted(teams.get_teams(), key=lambda t: t["id"])
    total_jobs = len(args.seasons) * len(all_teams)
    paths: list[Path] = []

    print(f"[START] Menarik {total_jobs} file tim-musim untuk musim: {args.seasons}")
    done = 0
    for season in args.seasons:
        for t in all_teams:
            done += 1
            out_path = RAW_DIR / f"shots_{season}_{t['id']}.parquet"
            already_exists = out_path.exists() and not args.force
            print(f"[{done}/{total_jobs}]", end="")
            paths.append(fetch_team_season(season, int(t["id"]), t["abbreviation"], force=args.force))
            if not already_exists:
                time.sleep(2.5 + random.uniform(0.5, 1.5))

    print("\n[BUILD] Menggabungkan file & menghitung fitur kanonik...")
    unified = build_unified_dataset(paths)
    print_validation_report(unified)


if __name__ == "__main__":
    main()