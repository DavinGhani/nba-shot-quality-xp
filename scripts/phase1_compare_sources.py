import argparse
import re
import time
from pathlib import Path

import pandas as pd
from nba_api.live.nba.endpoints import playbyplay, scoreboard
from nba_api.stats.endpoints import leaguegamefinder, shotchartdetail

SEASON = "2026-27"
SEASON_TYPE = "Regular Season"
OUT_DIR = Path("data/sample")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def parse_iso_clock(clock_str: str) -> tuple[int | None, float | None]:
    """Konversi format clock live CDN (mis. 'PT08M42.00S') ke (menit, detik)."""
    if not isinstance(clock_str, str):
        return None, None
    match = re.match(r"PT(\d+)M(\d+(?:\.\d+)?)S", clock_str)
    if not match:
        return None, None
    return int(match.group(1)), float(match.group(2))


def pick_completed_game_id(manual_game_id: str | None = None) -> tuple[str, list[int]]:
    """
    Ambil game_id selesai beserta daftar 2 team_id yang bertanding.
    Urutan prioritas:
    1. Argumen --game-id dari CLI
    2. Game status Final (3) di scoreboard live hari ini
    3. Fallback: game Regular Season terbaru dari LeagueGameFinder
    """
    if manual_game_id:
        print(f"[INFO] Menggunakan game_id manual: {manual_game_id}")
        return manual_game_id, []

    try:
        sb = scoreboard.ScoreBoard(timeout=30)
        games = sb.get_dict().get("scoreboard", {}).get("games", [])
        final_games = [g for g in games if g.get("gameStatus") == 3]
        if final_games:
            g = final_games[0]
            gid = g["gameId"]
            tids = [g["homeTeam"]["teamId"], g["awayTeam"]["teamId"]]
            print(
                f"[INFO] Ambil game Final dari live ScoreBoard: {gid} "
                f"({g['awayTeam']['teamTricode']} @ {g['homeTeam']['teamTricode']})"
            )
            return gid, tids
        print("[INFO] Belum ada game Final di live ScoreBoard, beralih ke fallback LeagueGameFinder...")
    except Exception as exc:
        print(f"[WARN] Live ScoreBoard gagal ({exc}), beralih ke fallback LeagueGameFinder...")

    finder = leaguegamefinder.LeagueGameFinder(
        season_nullable=SEASON,
        season_type_nullable=SEASON_TYPE,
        league_id_nullable="00",
        timeout=60,
    )
    games_df = finder.get_data_frames()[0]
    games_df = games_df[games_df["WL"].notna()].sort_values("GAME_DATE", ascending=False)
    if games_df.empty:
        raise RuntimeError(f"Tidak menemukan game selesai untuk musim {SEASON}.")

    gid = str(games_df.iloc[0]["GAME_ID"])
    match_rows = games_df[games_df["GAME_ID"] == gid]
    tids = [int(t) for t in match_rows["TEAM_ID"].unique().tolist()]
    matchup = match_rows.iloc[0]["MATCHUP"]
    gdate = match_rows.iloc[0]["GAME_DATE"]
    print(f"[INFO] Ambil game terbaru: {gid} | {gdate} | {matchup} | team_ids={tids}")
    return gid, tids


def fetch_live_shots(game_id: str) -> pd.DataFrame:
    """Tarik data tembakan (FGA) dari nba_api.live PlayByPlay."""
    pbp = playbyplay.PlayByPlay(game_id=game_id, timeout=30)
    game_data = pbp.get_dict().get("game", {})
    actions = game_data.get("actions", [])
    if not actions:
        raise RuntimeError(f"Tidak ada action play-by-play untuk game_id={game_id}")

    df = pd.DataFrame(actions)

    # Filter hanya percobaan field goal (bukan free throw / rebound / turnover)
    if "isFieldGoal" in df.columns:
        shots = df[df["isFieldGoal"] == 1].copy()
    else:
        shots = df[df["actionType"].isin(["2pt", "3pt"])].copy()

    # Parse sisa waktu agar bisa dibandingkan dengan ShotChartDetail
    if "clock" in shots.columns:
        parsed = shots["clock"].apply(parse_iso_clock)
        shots["minutes_rem_parsed"] = parsed.apply(lambda x: x[0])
        shots["seconds_rem_parsed"] = parsed.apply(lambda x: x[1])

    # Standarisasi flag shot_made dan nilai poin
    if "shotResult" in shots.columns:
        shots["shot_made"] = (shots["shotResult"].str.lower() == "made").astype(int)
    if "actionType" in shots.columns:
        shots["shot_value"] = shots["actionType"].map({"2pt": 2, "3pt": 3})

    # Mapping opponent_team_id (kunci untuk fitur Team Defense)
    team_ids = [int(t) for t in shots["teamId"].dropna().unique().tolist()]
    if len(team_ids) == 2:
        opp_map = {team_ids[0]: team_ids[1], team_ids[1]: team_ids[0]}
        shots["opponent_team_id"] = shots["teamId"].map(opp_map)

    return shots.reset_index(drop=True)


def fetch_stats_shots(game_id: str, team_ids: list[int]) -> pd.DataFrame:
    """Tarik data tembakan dari stats.nba.com ShotChartDetail (dengan fallback per team_id)."""
    time.sleep(2)  # Jeda aman untuk rate limit stats.nba.com
    sc = shotchartdetail.ShotChartDetail(
        team_id=0,
        player_id=0,
        game_id_nullable=game_id,
        context_measure_simple="FGA",
        season_nullable=SEASON,
        season_type_all_star=SEASON_TYPE,
        timeout=60,
    )
    df = sc.get_data_frames()[0]

    # Fallback jika query team_id=0 mengembalikan kosong
    if df.empty and team_ids:
        print("[INFO] ShotChartDetail team_id=0 kosong; mencoba tarik per team_id...")
        frames = []
        for tid in team_ids:
            time.sleep(2)
            sc_team = shotchartdetail.ShotChartDetail(
                team_id=tid,
                player_id=0,
                game_id_nullable=game_id,
                context_measure_simple="FGA",
                season_nullable=SEASON,
                season_type_all_star=SEASON_TYPE,
                timeout=60,
            )
            frames.append(sc_team.get_data_frames()[0])
        df = pd.concat(frames, ignore_index=True)

    if "GAME_ID" in df.columns and not df.empty:
        df = df[df["GAME_ID"].astype(str) == str(game_id)].copy()

    return df.reset_index(drop=True)


def print_coord_stats(df: pd.DataFrame, cols: list[str], label: str) -> None:
    print(f"\n--- Rentang Koordinat & Jarak ({label}) ---")
    existing = [c for c in cols if c in df.columns]
    if not existing:
        print("  (Kolom koordinat tidak ditemukan)")
        return
    summary = df[existing].agg(["min", "max", "mean", "count"]).T
    print(summary.round(2).to_string())


def main() -> None:
    parser = argparse.ArgumentParser(description="Fase 1: Bandingkan ShotChartDetail vs nba_api.live")
    parser.add_argument("--game-id", type=str, default=None, help="Game ID NBA 10 digit (opsional)")
    args = parser.parse_args()

    game_id, team_ids = pick_completed_game_id(args.game_id)

    print("\n[1/3] Menarik data dari nba_api.live (PlayByPlay)...")
    df_live = fetch_live_shots(game_id)

    if not team_ids and "teamId" in df_live.columns:
        team_ids = [int(t) for t in df_live["teamId"].dropna().unique().tolist()]

    print("[2/3] Menarik data dari nba_api.stats (ShotChartDetail)...")
    df_stats = fetch_stats_shots(game_id, team_ids)

    # Simpan hasil mentah untuk inspeksi di VS Code / notebook
    live_path = OUT_DIR / f"live_shots_{game_id}.csv"
    stats_path = OUT_DIR / f"stats_shots_{game_id}.csv"
    df_live.to_csv(live_path, index=False)
    df_stats.to_csv(stats_path, index=False)
    print(f"\n[3/3] Sampel tersimpan ke:\n  - {live_path}\n  - {stats_path}")

    # 1. Perbandingan Volume (FGA & FGM)
    print("\n=== 1. PERBANDINGAN VOLUME TEMBAKAN ===")
    live_fga = len(df_live)
    live_fgm = int(df_live["shot_made"].sum()) if "shot_made" in df_live.columns else -1
    stats_fga = len(df_stats)
    stats_fgm = int(df_stats["SHOT_MADE_FLAG"].sum()) if "SHOT_MADE_FLAG" in df_stats.columns else -1
    print(f"Live CDN (PlayByPlay)  : FGA = {live_fga}, FGM = {live_fgm}")
    print(f"Stats (ShotChartDetail): FGA = {stats_fga}, FGM = {stats_fgm}")
    print(f"Selisih                : dFGA = {live_fga - stats_fga}, dFGM = {live_fgm - stats_fgm}")

    # 2. Perbandingan Skema Kolom
    print("\n=== 2. DAFTAR KOLOM ===")
    print(f"Live cols ({len(df_live.columns)}): {list(df_live.columns)}")
    print(f"Stats cols ({len(df_stats.columns)}): {list(df_stats.columns)}")

    # 3. Perbandingan Koordinat & Jarak
    print_coord_stats(df_live, ["x", "y", "xLegacy", "yLegacy", "shotDistance"], "Live CDN")
    print_coord_stats(df_stats, ["LOC_X", "LOC_Y", "SHOT_DISTANCE"], "ShotChartDetail")

    # 4. Perbandingan Label Jenis Tembakan
    print("\n=== 3. CONTOH JENIS TEMBAKAN (TOP 15) ===")
    if "subType" in df_live.columns:
        live_combos = (
            df_live.assign(
                combo=df_live.get("actionType", "").astype(str)
                + " | "
                + df_live.get("subType", "").astype(str)
                + " | "
                + df_live.get("descriptor", pd.Series("", index=df_live.index)).fillna("").astype(str)
            )["combo"]
            .value_counts()
            .head(15)
        )
        print("Live (actionType | subType | descriptor):")
        print(live_combos.to_string())

    if "ACTION_TYPE" in df_stats.columns:
        print("\nStats (ACTION_TYPE):")
        print(df_stats["ACTION_TYPE"].value_counts().head(15).to_string())

    # 5. Sampel Perbandingan Baris Pertama (Quarter 1)
    print("\n=== 4. SAMPEL 5 TEMBAKAN PERTAMA (Q1) ===")
    live_preview_cols = [
        c for c in ["actionNumber", "period", "minutes_rem_parsed", "seconds_rem_parsed", "playerNameI", "actionType", "subType", "xLegacy", "yLegacy", "shotDistance", "shot_made", "opponent_team_id"]
        if c in df_live.columns
    ]
    stats_preview_cols = [
        c for c in ["GAME_EVENT_ID", "PERIOD", "MINUTES_REMAINING", "SECONDS_REMAINING", "PLAYER_NAME", "ACTION_TYPE", "LOC_X", "LOC_Y", "SHOT_DISTANCE", "SHOT_MADE_FLAG"]
        if c in df_stats.columns
    ]
    print("\n[LIVE]")
    print(df_live[live_preview_cols].head(5).to_string(index=False))
    print("\n[STATS]")
    print(df_stats[stats_preview_cols].head(5).to_string(index=False))

    # 6. Tes Pencocokan Sederhana (Player + Period + Menit + Detik)
    if not df_stats.empty and {"period", "personId", "minutes_rem_parsed", "seconds_rem_parsed", "xLegacy", "yLegacy"}.issubset(df_live.columns):
        l_tmp = df_live[["period", "personId", "minutes_rem_parsed", "seconds_rem_parsed", "xLegacy", "yLegacy", "shot_made", "subType"]].copy()
        l_tmp["sec_int"] = l_tmp["seconds_rem_parsed"].fillna(-1).round().astype(int)
        s_tmp = df_stats[["PERIOD", "PLAYER_ID", "MINUTES_REMAINING", "SECONDS_REMAINING", "LOC_X", "LOC_Y", "SHOT_MADE_FLAG", "ACTION_TYPE"]].copy()
        merged = l_tmp.merge(
            s_tmp,
            left_on=["period", "personId", "minutes_rem_parsed", "sec_int"],
            right_on=["PERIOD", "PLAYER_ID", "MINUTES_REMAINING", "SECONDS_REMAINING"],
            how="inner",
        )
        print(f"\n=== 5. UJI KESELARASAN KOORDINAT ({len(merged)} tembakan cocok eksak by waktu) ===")
        if not merged.empty:
            merged["dx"] = merged["xLegacy"] - merged["LOC_X"]
            merged["dy"] = merged["yLegacy"] - merged["LOC_Y"]
            print(merged[["dx", "dy"]].describe().round(2).to_string())
            print("\nContoh pasangan subType (Live) vs ACTION_TYPE (Stats):")
            print(merged[["subType", "ACTION_TYPE"]].drop_duplicates().head(15).to_string(index=False))
        else:
            print("Belum ada match eksak by detik (cek apakah detik dibulatkan vs floor di CSV).")


if __name__ == "__main__":
    main()