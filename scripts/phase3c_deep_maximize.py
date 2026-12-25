import json
import re
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message=".*eval_set.*")

import lightgbm as lgb
import numpy as np
import pandas as pd
import xgboost as xgb
from catboost import CatBoostClassifier
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.features import clean_action_text

DATA_PATH = Path("data/processed/historical_shots.parquet")
RAW_TEAM_DIR = Path("data/raw/by_team")
SAMPLE_LIVE = Path("data/sample/live_shots_0022600426.csv")
SAMPLE_STATS = Path("data/sample/stats_shots_0022600426.csv")
OUT_DIR = Path("models/phase3c")

F1_NUM = [
    "loc_x", "loc_y", "abs_x", "dist_ft", "shot_angle_deg", "abs_angle_deg",
    "shot_value", "period_capped", "seconds_rem_period",
    "is_driving", "is_running", "is_cutting", "is_alley_oop",
    "is_putback_tip", "is_reverse", "is_bank",
    "is_floating", "is_hook", "is_step_back", "is_pullup",
    "is_fadeaway", "is_turnaround", "is_finger_roll", "is_jump",
    "action_mod_count",
    "is_overtime", "is_clutch_2m", "is_buzzer_3s", "is_heave",
]
F1_CAT = ["shot_family", "shot_zone"]

FLOW_NUM = [
    "is_first_shot_period", "sec_since_prev_fga", "same_team_prev_fga",
    "prev_fga_made", "prev_fga_dist_ft", "prev_fga_is_3pt",
    "is_putback_window", "is_oreb_reset", "is_fastbreak_after_miss",
    "is_early_after_make", "is_late_after_fga",
]
REST_NUM = ["is_home", "team_rest_days", "opp_rest_days", "rest_diff", "is_team_b2b", "is_opp_b2b"]
GEO_MIN_NUM = ["dist_to_3pt_line_ft", "dist_to_baseline_ft", "angle_sin", "angle_cos"]


def clean_action_key(text: str) -> str:
    """Bentuk label aksi kanonik tanpa akhiran 'shot' agar identik antara Stats & Live."""
    t = clean_action_text(text)
    t = re.sub(r"\s+shot$", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if t else "unknown"


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 15) -> float:
    y_true = np.asarray(y_true, dtype=float)
    y_prob = np.asarray(y_prob, dtype=float)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (y_prob >= lo) & (y_prob <= hi if i == n_bins - 1 else y_prob < hi)
        if mask.any():
            ece += (mask.sum() / n) * abs(y_true[mask].mean() - y_prob[mask].mean())
    return float(ece)


def eval_metrics(y_true: np.ndarray, y_prob: np.ndarray) -> dict:
    p = np.clip(y_prob, 1e-6, 1.0 - 1e-6)
    return {
        "log_loss": round(float(log_loss(y_true, p)), 6),
        "brier": round(float(brier_score_loss(y_true, p)), 6),
        "roc_auc": round(float(roc_auc_score(y_true, p)), 6),
        "ece_15": round(compute_ece(y_true, p, n_bins=15), 6),
        "bias_pp": round(float((y_true.mean() - p.mean()) * 100), 3),
    }


def _logit(p: np.ndarray) -> np.ndarray:
    p_clip = np.clip(p, 1e-6, 1.0 - 1e-6)
    return np.log(p_clip / (1.0 - p_clip)).reshape(-1, 1)


def attach_is_home(df: pd.DataFrame) -> pd.DataFrame:
    from nba_api.stats.static import teams
    abbr_to_id = {t["abbreviation"]: int(t["id"]) for t in teams.get_teams()}
    files = sorted(RAW_TEAM_DIR.glob("shots_*.parquet"))
    frames = [pd.read_parquet(f, columns=["GAME_ID", "GAME_EVENT_ID", "TEAM_ID", "HTM"]) for f in files]
    meta = pd.concat(frames, ignore_index=True)
    meta["game_id"] = meta["GAME_ID"].astype(str).str.zfill(10)
    meta["event_id"] = meta["GAME_EVENT_ID"].astype(int)
    meta = meta.drop_duplicates(subset=["game_id", "event_id"])
    meta["is_home"] = (meta["TEAM_ID"].astype(int) == meta["HTM"].map(abbr_to_id)).astype(int)
    out = df.merge(meta[["game_id", "event_id", "is_home"]], on=["game_id", "event_id"], how="left")
    out["is_home"] = out["is_home"].fillna(0).astype(int)
    return out


def add_all_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    x = out["loc_x"].astype(float)
    y = out["loc_y"].astype(float)
    abs_x = out["abs_x"].astype(float)
    rad = np.radians(out["shot_angle_deg"].astype(float))

    cleaned = out["raw_action_text"].map(clean_action_text)
    out["action_key"] = out["raw_action_text"].map(clean_action_key)
    out["is_floating"] = cleaned.str.contains(r"\b(?:floating|floater)\b").astype(int)
    out["is_hook"] = cleaned.str.contains(r"\bhook\b").astype(int)
    out["is_step_back"] = cleaned.str.contains(r"\b(?:step back|stepback)\b").astype(int)
    out["is_pullup"] = cleaned.str.contains(r"\bpullup\b").astype(int)
    out["is_fadeaway"] = cleaned.str.contains(r"\bfadeaway\b").astype(int)
    out["is_turnaround"] = cleaned.str.contains(r"\bturnaround\b").astype(int)
    out["is_finger_roll"] = cleaned.str.contains(r"\bfinger roll\b").astype(int)
    out["is_jump"] = cleaned.str.contains(r"\bjump\b").astype(int)
    mod_cols = [
        "is_driving", "is_running", "is_cutting", "is_alley_oop",
        "is_putback_tip", "is_reverse", "is_bank",
        "is_floating", "is_hook", "is_step_back", "is_pullup",
        "is_fadeaway", "is_turnaround", "is_finger_roll",
    ]
    out["action_mod_count"] = out[mod_cols].sum(axis=1).astype(int)

    # Minimal geometry extras
    corner_dist = (abs_x - 220.0) / 10.0
    arc_dist = (np.hypot(x, y) - 237.5) / 10.0
    out["dist_to_3pt_line_ft"] = np.where(y <= 87.0, corner_dist, arc_dist)
    out["dist_to_baseline_ft"] = (y + 52.5) / 10.0
    out["angle_sin"] = np.sin(rad)
    out["angle_cos"] = np.cos(rad)

    # Flag heave (dicek batas 34-36 ft dulu di diagnostik)
    out["is_heave_excluded"] = (
        (out["shot_zone"] == "Backcourt")
        | ((out["dist_ft"] >= 36.0) & (out["seconds_rem_period"] <= 3.0))
    ).astype(int)

    # Rest days & back-to-back per tim (dari seluruh jadwal game yang ada)
    g_team = out[["game_id", "game_date", "team_id"]].drop_duplicates().copy()
    g_team["dt"] = pd.to_datetime(g_team["game_date"])
    g_team = g_team.sort_values(["team_id", "dt", "game_id"])
    g_team["rest_days"] = g_team.groupby("team_id")["dt"].diff().dt.days.fillna(4).clip(1, 7).astype(int)
    g_team["is_b2b"] = (g_team["rest_days"] == 1).astype(int)

    out = out.merge(
        g_team[["game_id", "team_id", "rest_days", "is_b2b"]].rename(
            columns={"rest_days": "team_rest_days", "is_b2b": "is_team_b2b"}
        ),
        on=["game_id", "team_id"], how="left",
    )
    out = out.merge(
        g_team[["game_id", "team_id", "rest_days", "is_b2b"]].rename(
            columns={"team_id": "opponent_team_id", "rest_days": "opp_rest_days", "is_b2b": "is_opp_b2b"}
        ),
        on=["game_id", "opponent_team_id"], how="left",
    )
    out["team_rest_days"] = out["team_rest_days"].fillna(3).astype(int)
    out["opp_rest_days"] = out["opp_rest_days"].fillna(3).astype(int)
    out["is_team_b2b"] = out["is_team_b2b"].fillna(0).astype(int)
    out["is_opp_b2b"] = out["is_opp_b2b"].fillna(0).astype(int)
    out["rest_diff"] = out["team_rest_days"] - out["opp_rest_days"]

    # Causal pre-shot game-flow features (strictly past shots di periode yg sama)
    # Dihitung sebelum filter heave agar putback/transition setelah heave tidak terpotong
    out = out.sort_values(["game_id", "period", "seconds_rem_period", "event_id"], ascending=[True, True, False, True]).reset_index(drop=True)
    grp = out.groupby(["game_id", "period"], sort=False)
    prev_sec = grp["seconds_rem_period"].shift(1)
    prev_team = grp["team_id"].shift(1)
    prev_made = grp["shot_made"].shift(1)
    prev_dist = grp["dist_ft"].shift(1)
    prev_val = grp["shot_value"].shift(1)

    out["is_first_shot_period"] = prev_sec.isna().astype(int)
    out["sec_since_prev_fga"] = (prev_sec - out["seconds_rem_period"]).clip(lower=0.0, upper=60.0).fillna(24.0)
    out["same_team_prev_fga"] = (out["team_id"] == prev_team).fillna(False).astype(int)
    out["prev_fga_made"] = prev_made.fillna(-1).astype(int)
    out["prev_fga_dist_ft"] = prev_dist.fillna(-1.0)
    out["prev_fga_is_3pt"] = (prev_val == 3).fillna(False).astype(int)

    out["is_putback_window"] = ((out["same_team_prev_fga"] == 1) & (out["prev_fga_made"] == 0) & (out["sec_since_prev_fga"] <= 3.0)).astype(int)
    out["is_oreb_reset"] = ((out["same_team_prev_fga"] == 1) & (out["prev_fga_made"] == 0) & (out["sec_since_prev_fga"] > 3.0) & (out["sec_since_prev_fga"] <= 14.0)).astype(int)
    out["is_fastbreak_after_miss"] = ((out["same_team_prev_fga"] == 0) & (out["prev_fga_made"] == 0) & (out["sec_since_prev_fga"] <= 7.0)).astype(int)
    out["is_early_after_make"] = ((out["same_team_prev_fga"] == 0) & (out["prev_fga_made"] == 1) & (out["sec_since_prev_fga"] <= 7.0)).astype(int)
    out["is_late_after_fga"] = (out["sec_since_prev_fga"] >= 20.0).astype(int)
    return out


def run_diagnostics(df: pd.DataFrame) -> None:
    print("\n=== DIAGNOSTIK 1: FG% BULANAN & SPLIT LAMA (PENJELAS BIAS SIGMOID) ===")
    tmp = df[df["is_heave_excluded"] == 0].copy()
    tmp["ym"] = pd.to_datetime(tmp["game_date"]).dt.to_period("M").astype(str)
    for s in ["2023-24", "2024-25", "2025-26"]:
        sub = tmp[tmp["season"] == s]
        m_tbl = sub.groupby("ym").agg(n=("shot_made", "count"), fg=("shot_made", lambda x: round(x.mean() * 100, 2)))
        line = " | ".join([f"{idx}:{row.fg:.2f}%" for idx, row in m_tbl.iterrows()])
        print(f"  {s} (avg {sub['shot_made'].mean()*100:.2f}%): {line}")

    # Cek khusus fit 75% vs val 25% di 2024-25
    d24 = tmp[tmp["season"] == "2024-25"]
    games = d24[["game_date", "game_id"]].drop_duplicates().sort_values(["game_date", "game_id"])
    cut = int(len(games) * 0.75)
    f_ids = set(games.iloc[:cut]["game_id"])
    print(
        f"  --> 2024-25 early 75%: {d24[d24['game_id'].isin(f_ids)]['shot_made'].mean()*100:.2f}% "
        f"| late 25% (val lama): {d24[~d24['game_id'].isin(f_ids)]['shot_made'].mean()*100:.2f}%"
    )

    print("\n=== DIAGNOSTIK 2: BATAS 34-36 ft (sec <= 1.0) ANTAR-MUSIM ===")
    s34 = df[(df["dist_ft"] >= 34.0) & (df["dist_ft"] < 36.0) & (df["seconds_rem_period"] <= 1.0)]
    print(s34.groupby("season").agg(n=("shot_made", "count"), fgm=("shot_made", "sum"), fg_pct=("shot_made", lambda x: round(x.mean()*100, 1))).to_string())

    print("\n=== DIAGNOSTIK 3: PARITAS action_key STATS vs LIVE (SAMPEL 0022600426) ===")
    print(f"Jumlah action_key unik di 3 musim: {df['action_key'].nunique()}")
    if SAMPLE_LIVE.exists() and SAMPLE_STATS.exists():
        l = pd.read_csv(SAMPLE_LIVE)
        s = pd.read_csv(SAMPLE_STATS)
        l["raw_live"] = (l["descriptor"].fillna("").astype(str) + " " + l["subType"].fillna("").astype(str)).str.strip()
        l["ak_live"] = l["raw_live"].map(clean_action_key)
        s["ak_stats"] = s["ACTION_TYPE"].fillna("").astype(str).map(clean_action_key)
        m = l[["actionNumber", "period", "seconds_rem_parsed", "teamId", "shot_made", "ak_live"]].merge(
            s[["GAME_EVENT_ID", "PERIOD", "SECONDS_REMAINING", "TEAM_ID", "SHOT_MADE_FLAG", "ak_stats"]],
            left_on="actionNumber", right_on="GAME_EVENT_ID", how="inner",
        )
        exact = (m["ak_live"] == m["ak_stats"]).sum()
        print(f"Cocok eksak action_key Live vs Stats: {exact}/{len(m)} ({exact/len(m)*100:.1f}%)")
        mm = m[m["ak_live"] != m["ak_stats"]][["actionNumber", "ak_live", "ak_stats"]].drop_duplicates()
        if not mm.empty:
            print("Mismatch yang ditemukan:")
            print(mm.to_string(index=False))

    # Cek apakah same_team & prev_made (causal ordering) sama
    print("\n=== DIAGNOSTIK 4: DISTRIBUSI CONTOH FG% PER KONTEKS GAME-FLOW (2023-25) ===")
    dev = tmp[tmp["season"].isin(["2023-24", "2024-25"])]
    for flag in ["is_putback_window", "is_oreb_reset", "is_fastbreak_after_miss", "is_early_after_make", "is_late_after_fga"]:
        g = dev.groupby(flag)["shot_made"].agg(["count", "mean"])
        if 1 in g.index and 0 in g.index:
            print(f"  {flag:25s}: n=1 -> {int(g.loc[1,'count']):6,} ({g.loc[1,'mean']*100:5.2f}%) | n=0 -> {g.loc[0,'mean']*100:5.2f}%")


def build_4fold_blocks(dev_df: pd.DataFrame) -> np.ndarray:
    """4 fold kronologis seimbang: 2023-24 H1, 2023-24 H2, 2024-25 H1, 2024-25 H2."""
    fold_map = {}
    for idx, season in enumerate(["2023-24", "2024-25"]):
        sub = dev_df[dev_df["season"] == season]
        games = sub[["game_date", "game_id"]].drop_duplicates().sort_values(["game_date", "game_id"])
        half = len(games) // 2
        for gid in games.iloc[:half]["game_id"]:
            fold_map[gid] = idx * 2
        for gid in games.iloc[half:]["game_id"]:
            fold_map[gid] = idx * 2 + 1
    return dev_df["game_id"].map(fold_map).to_numpy(dtype=int)


def prep_df_for_fold(df: pd.DataFrame, feat_cols: list[str], cat_cols: list[str], cat_cats: dict | None, rare_ak_keep: set | None = None) -> pd.DataFrame:
    out = df[feat_cols].copy()
    if "action_key" in out.columns and rare_ak_keep is not None:
        out["action_key"] = np.where(out["action_key"].isin(rare_ak_keep), out["action_key"], "other")
    for c in cat_cols:
        if cat_cats is not None:
            out[c] = pd.Categorical(out[c].astype(str), categories=cat_cats[c])
        else:
            out[c] = out[c].astype(str)
    return out


def cv_probe_lgb(dev_df: pd.DataFrame, test_df: pd.DataFrame, folds: np.ndarray, num_c: list[str], cat_c: list[str]) -> tuple[dict, dict, np.ndarray, np.ndarray]:
    y_dev = dev_df["shot_made"].to_numpy(dtype=int)
    y_test = test_df["shot_made"].to_numpy(dtype=int)
    cols = num_c + cat_c
    oof = np.zeros(len(dev_df), dtype=float)
    test_pred = np.zeros(len(test_df), dtype=float)

    for f in range(4):
        tr = folds != f
        va = folds == f
        d_tr = dev_df.iloc[tr]
        d_va = dev_df.iloc[va]

        rare_keep = None
        if "action_key" in cat_c:
            vc = d_tr["action_key"].value_counts()
            rare_keep = set(vc[vc >= 50].index.tolist())

        cats = {}
        tmp_tr = d_tr[cols].copy()
        if rare_keep is not None:
            tmp_tr["action_key"] = np.where(tmp_tr["action_key"].isin(rare_keep), tmp_tr["action_key"], "other")
        for c in cat_c:
            cats[c] = sorted(tmp_tr[c].astype(str).unique().tolist())

        X_tr = prep_df_for_fold(d_tr, cols, cat_c, cats, rare_keep)
        X_va = prep_df_for_fold(d_va, cols, cat_c, cats, rare_keep)
        X_te = prep_df_for_fold(test_df, cols, cat_c, cats, rare_keep)

        m = lgb.LGBMClassifier(
            n_estimators=2000, learning_rate=0.03,
            num_leaves=31, min_child_samples=250,
            subsample=0.8, subsample_freq=1, colsample_bytree=0.75,
            reg_alpha=1.0, reg_lambda=15.0,
            random_state=42 + f, n_jobs=-1, verbose=-1,
        )
        m.fit(X_tr, y_dev[tr], eval_set=[(X_va, y_dev[va])], callbacks=[lgb.early_stopping(80, verbose=False)])
        oof[va] = m.predict_proba(X_va)[:, 1]
        test_pred += m.predict_proba(X_te)[:, 1] / 4.0

    return eval_metrics(y_dev, oof), eval_metrics(y_test, test_pred), oof, test_pred


def check_spatial_residual_stability(dev_df: pd.DataFrame, oof_p: np.ndarray, test_df: pd.DataFrame, test_p: np.ndarray) -> None:
    print("\n=== DIAGNOSTIK 5: KORELASI RESIDUAL SPASIAL (2023-25 OOF vs 2025-26 TEST) ===")
    def _bin_resid(frame, probs):
        s = frame[(frame["loc_y"] <= 300) & (frame["loc_y"] >= -40)].copy()
        s["resid"] = s["shot_made"] - probs[frame.index.get_indexer(s.index)]
        s["bx"] = (s["loc_x"] / 25.0).round() * 25
        s["by"] = (s["loc_y"] / 25.0).round() * 25
        g = s.groupby(["bx", "by"]).agg(n=("resid", "count"), mean_r=("resid", "mean"))
        return g

    g_dev = _bin_resid(dev_df.reset_index(drop=True), oof_p)
    g_tst = _bin_resid(test_df.reset_index(drop=True), test_p)
    m = g_dev.join(g_tst, lsuffix="_dev", rsuffix="_tst", how="inner")
    m_big = m[(m["n_dev"] >= 200) & (m["n_tst"] >= 100)]
    r_all = m_big["mean_r_dev"].corr(m_big["mean_r_tst"])
    m_mid = m_big[(m_big.index.get_level_values("by") <= 175) & (m_big.index.get_level_values("bx").abs() >= 75)]
    r_mid = m_mid["mean_r_dev"].corr(m_mid["mean_r_tst"]) if len(m_mid) >= 5 else float("nan")
    print(f"  Korelasi bin 2.5x2.5 ft (semua area, {len(m_big)} bin): r = {r_all:+.3f}")
    print(f"  Korelasi area sayap mid-range ({len(m_mid)} bin)     : r = {r_mid:+.3f}")
    # Top konsisten bias (rata-rata sama tanda di dev & tst)
    cons = m_big[(m_big["mean_r_dev"] * m_big["mean_r_tst"] > 0)].copy()
    cons["avg_r_pp"] = ((cons["mean_r_dev"] + cons["mean_r_tst"]) / 2 * 100).round(2)
    cons["dev_pp"] = (cons["mean_r_dev"] * 100).round(2)
    cons["tst_pp"] = (cons["mean_r_tst"] * 100).round(2)
    print("  Top 6 bin bias KONSISTEN antar-musim (n_dev>=200, n_tst>=100):")
    print(cons.reindex(cons["avg_r_pp"].abs().sort_values(ascending=False).index)[["n_dev", "n_tst", "dev_pp", "tst_pp"]].head(6).to_string())


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(DATA_PATH)
    df = attach_is_home(df)
    df = add_all_features(df)
    print(f"[LOAD] {len(df):,} baris selesai diproses.")

    run_diagnostics(df)

    clean = df[df["is_heave_excluded"] == 0].reset_index(drop=True)
    dev_df = clean[clean["season"].isin(["2023-24", "2024-25"])].reset_index(drop=True)
    test_df = clean[clean["season"] == "2025-26"].reset_index(drop=True)
    folds = build_4fold_blocks(dev_df)
    y_dev = dev_df["shot_made"].to_numpy(dtype=int)
    y_test = test_df["shot_made"].to_numpy(dtype=int)
    print(f"\n[4-FOLD BLOCK CV] dev={len(dev_df):,} (4 fold ~{len(dev_df)//4:,}/fold) | test_2025_26={len(test_df):,}")

    # --- STAGE A: Ablation dengan 4-Fold Block CV ---
    print("\n=== STAGE A: FEATURE ABLATION (4-FOLD BLOCK CV, LightGBM) ===")
    sets = {
        "A0_F1_base": (F1_NUM, F1_CAT),
        "A1_plus_action_key": (F1_NUM, F1_CAT + ["action_key"]),
        "A2_plus_home_rest": (F1_NUM + REST_NUM, F1_CAT + ["action_key"]),
        "A3_plus_game_flow": (F1_NUM + FLOW_NUM, F1_CAT + ["action_key"]),
        "A4_flow_home_rest": (F1_NUM + FLOW_NUM + REST_NUM, F1_CAT + ["action_key"]),
        "A5_all_plus_geo_min": (F1_NUM + FLOW_NUM + REST_NUM + GEO_MIN_NUM, F1_CAT + ["action_key"]),
    }
    ab_rows = []
    for name, (nc, cc) in sets.items():
        t0 = time.perf_counter()
        cv_m, te_m, _, _ = cv_probe_lgb(dev_df, test_df, folds, nc, cc)
        dt = time.perf_counter() - t0
        ab_rows.append({
            "feature_set": name, "n_feat": len(nc) + len(cc), "sec": round(dt, 1),
            "cv_ll": cv_m["log_loss"], "cv_auc": cv_m["roc_auc"],
            "test_ll": te_m["log_loss"], "test_auc": te_m["roc_auc"], "test_ece": te_m["ece_15"],
        })
    ab_df = pd.DataFrame(ab_rows).sort_values("cv_ll")
    print(ab_df.to_string(index=False))

    win_name = ab_df.iloc[0]["feature_set"]
    win_num, win_cat = sets[win_name]
    win_cols = win_num + win_cat
    print(f"--> Feature set terpilih (berdasarkan 4-fold cv_ll): {win_name} ({len(win_cols)} fitur)")

    # --- STAGE B: 4-Fold Model Family Comparison (LGB, XGB, CatBoost, MLP) ---
    print("\n=== STAGE B: 4 MODEL BERBEDA PADA 4-FOLD BLOCK CV ===")
    oof_preds = {}
    test_preds = {}
    model_rows = []

    # 1. LightGBM
    t0 = time.perf_counter()
    lgb_oof, lgb_tst = np.zeros(len(dev_df)), np.zeros(len(test_df))
    for f in range(4):
        tr, va = folds != f, folds == f
        d_tr, d_va = dev_df.iloc[tr], dev_df.iloc[va]
        rare_keep = None
        if "action_key" in win_cat:
            vc = d_tr["action_key"].value_counts()
            rare_keep = set(vc[vc >= 50].index.tolist())
        tmp = d_tr[win_cols].copy()
        if rare_keep is not None:
            tmp["action_key"] = np.where(tmp["action_key"].isin(rare_keep), tmp["action_key"], "other")
        cats = {c: sorted(tmp[c].astype(str).unique().tolist()) for c in win_cat}
        X_tr = prep_df_for_fold(d_tr, win_cols, win_cat, cats, rare_keep)
        X_va = prep_df_for_fold(d_va, win_cols, win_cat, cats, rare_keep)
        X_te = prep_df_for_fold(test_df, win_cols, win_cat, cats, rare_keep)
        m = lgb.LGBMClassifier(
            n_estimators=2500, learning_rate=0.025, num_leaves=31, min_child_samples=300,
            subsample=0.8, subsample_freq=1, colsample_bytree=0.75,
            reg_alpha=1.5, reg_lambda=20.0, random_state=100 + f, n_jobs=-1, verbose=-1,
        )
        m.fit(X_tr, y_dev[tr], eval_set=[(X_va, y_dev[va])], callbacks=[lgb.early_stopping(100, verbose=False)])
        lgb_oof[va] = m.predict_proba(X_va)[:, 1]
        lgb_tst += m.predict_proba(X_te)[:, 1] / 4.0
    oof_preds["lightgbm"], test_preds["lightgbm"] = lgb_oof, lgb_tst
    cv_m, te_m = eval_metrics(y_dev, lgb_oof), eval_metrics(y_test, lgb_tst)
    model_rows.append({"model": "lightgbm", "sec": round(time.perf_counter()-t0, 1), "cv_ll": cv_m["log_loss"], "cv_auc": cv_m["roc_auc"], "test_ll": te_m["log_loss"], "test_brier": te_m["brier"], "test_auc": te_m["roc_auc"], "test_ece": te_m["ece_15"], "test_bias": te_m["bias_pp"]})
    print(f"  [1/4] LightGBM selesai ({model_rows[-1]['sec']}s) | cv_ll={cv_m['log_loss']} | test_ll={te_m['log_loss']}")

    # 2. XGBoost
    t0 = time.perf_counter()
    xgb_oof, xgb_tst = np.zeros(len(dev_df)), np.zeros(len(test_df))
    for f in range(4):
        tr, va = folds != f, folds == f
        d_tr, d_va = dev_df.iloc[tr], dev_df.iloc[va]
        rare_keep = None
        if "action_key" in win_cat:
            vc = d_tr["action_key"].value_counts()
            rare_keep = set(vc[vc >= 50].index.tolist())
        tmp = d_tr[win_cols].copy()
        if rare_keep is not None:
            tmp["action_key"] = np.where(tmp["action_key"].isin(rare_keep), tmp["action_key"], "other")
        cats = {c: sorted(tmp[c].astype(str).unique().tolist()) for c in win_cat}
        X_tr = prep_df_for_fold(d_tr, win_cols, win_cat, cats, rare_keep)
        X_va = prep_df_for_fold(d_va, win_cols, win_cat, cats, rare_keep)
        X_te = prep_df_for_fold(test_df, win_cols, win_cat, cats, rare_keep)
        m = xgb.XGBClassifier(
            n_estimators=2500, learning_rate=0.025, max_depth=6, min_child_weight=200,
            subsample=0.8, colsample_bytree=0.7, reg_alpha=1.5, reg_lambda=20.0,
            tree_method="hist", enable_categorical=True, eval_metric="logloss",
            early_stopping_rounds=100, random_state=200 + f, n_jobs=-1,
        )
        m.fit(X_tr, y_dev[tr], eval_set=[(X_va, y_dev[va])], verbose=False)
        xgb_oof[va] = m.predict_proba(X_va)[:, 1]
        xgb_tst += m.predict_proba(X_te)[:, 1] / 4.0
    oof_preds["xgboost"], test_preds["xgboost"] = xgb_oof, xgb_tst
    cv_m, te_m = eval_metrics(y_dev, xgb_oof), eval_metrics(y_test, xgb_tst)
    model_rows.append({"model": "xgboost", "sec": round(time.perf_counter()-t0, 1), "cv_ll": cv_m["log_loss"], "cv_auc": cv_m["roc_auc"], "test_ll": te_m["log_loss"], "test_brier": te_m["brier"], "test_auc": te_m["roc_auc"], "test_ece": te_m["ece_15"], "test_bias": te_m["bias_pp"]})
    print(f"  [2/4] XGBoost selesai ({model_rows[-1]['sec']}s)  | cv_ll={cv_m['log_loss']} | test_ll={te_m['log_loss']}")

    # 3. CatBoost
    t0 = time.perf_counter()
    cb_oof, cb_tst = np.zeros(len(dev_df)), np.zeros(len(test_df))
    cb_imp = np.zeros(len(win_cols))
    for f in range(4):
        tr, va = folds != f, folds == f
        d_tr, d_va = dev_df.iloc[tr], dev_df.iloc[va]
        rare_keep = None
        if "action_key" in win_cat:
            vc = d_tr["action_key"].value_counts()
            rare_keep = set(vc[vc >= 50].index.tolist())
        X_tr = prep_df_for_fold(d_tr, win_cols, win_cat, None, rare_keep)
        X_va = prep_df_for_fold(d_va, win_cols, win_cat, None, rare_keep)
        X_te = prep_df_for_fold(test_df, win_cols, win_cat, None, rare_keep)
        m = CatBoostClassifier(
            iterations=2200, learning_rate=0.05, depth=6, l2_leaf_reg=8.0, random_strength=1.5,
            loss_function="Logloss", eval_metric="Logloss",
            random_seed=300 + f, early_stopping_rounds=100, verbose=False,
        )
        m.fit(X_tr, y_dev[tr], cat_features=win_cat, eval_set=(X_va, y_dev[va]), use_best_model=True)
        cb_oof[va] = m.predict_proba(X_va)[:, 1]
        cb_tst += m.predict_proba(X_te)[:, 1] / 4.0
        cb_imp += m.get_feature_importance() / 4.0
    oof_preds["catboost"], test_preds["catboost"] = cb_oof, cb_tst
    cv_m, te_m = eval_metrics(y_dev, cb_oof), eval_metrics(y_test, cb_tst)
    model_rows.append({"model": "catboost", "sec": round(time.perf_counter()-t0, 1), "cv_ll": cv_m["log_loss"], "cv_auc": cv_m["roc_auc"], "test_ll": te_m["log_loss"], "test_brier": te_m["brier"], "test_auc": te_m["roc_auc"], "test_ece": te_m["ece_15"], "test_bias": te_m["bias_pp"]})
    print(f"  [3/4] CatBoost selesai ({model_rows[-1]['sec']}s) | cv_ll={cv_m['log_loss']} | test_ll={te_m['log_loss']}")

    # 4. MLP Neural Network (smooth spatial diversity)
    t0 = time.perf_counter()
    mlp_oof, mlp_tst = np.zeros(len(dev_df)), np.zeros(len(test_df))
    for f in range(4):
        tr, va = folds != f, folds == f
        d_tr, d_va = dev_df.iloc[tr], dev_df.iloc[va]
        rare_keep = None
        if "action_key" in win_cat:
            vc = d_tr["action_key"].value_counts()
            rare_keep = set(vc[vc >= 50].index.tolist())
        X_tr = prep_df_for_fold(d_tr, win_cols, win_cat, None, rare_keep)
        X_va = prep_df_for_fold(d_va, win_cols, win_cat, None, rare_keep)
        X_te = prep_df_for_fold(test_df, win_cols, win_cat, None, rare_keep)
        pre = ColumnTransformer([
            ("num", StandardScaler(), win_num),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), win_cat),
        ])
        mlp = Pipeline([
            ("pre", pre),
            ("clf", MLPClassifier(
                hidden_layer_sizes=(128, 64), activation="relu", alpha=2e-3,
                batch_size=1024, learning_rate_init=1e-3, max_iter=25,
                early_stopping=True, validation_fraction=0.1, n_iter_no_change=4,
                random_state=400 + f,
            )),
        ])
        mlp.fit(X_tr, y_dev[tr])
        mlp_oof[va] = mlp.predict_proba(X_va)[:, 1]
        mlp_tst += mlp.predict_proba(X_te)[:, 1] / 4.0
    oof_preds["mlp"], test_preds["mlp"] = mlp_oof, mlp_tst
    cv_m, te_m = eval_metrics(y_dev, mlp_oof), eval_metrics(y_test, mlp_tst)
    model_rows.append({"model": "mlp", "sec": round(time.perf_counter()-t0, 1), "cv_ll": cv_m["log_loss"], "cv_auc": cv_m["roc_auc"], "test_ll": te_m["log_loss"], "test_brier": te_m["brier"], "test_auc": te_m["roc_auc"], "test_ece": te_m["ece_15"], "test_bias": te_m["bias_pp"]})
    print(f"  [4/4] MLP selesai ({model_rows[-1]['sec']}s)      | cv_ll={cv_m['log_loss']} | test_ll={te_m['log_loss']}")

    # --- STAGE C: Ensemble Blend (Optimasi pada 4-Fold OOF!) ---
    print("\n=== STAGE C: ENSEMBLE BLEND (DIOPTIMASI PADA 4-FOLD OOF) ===")
    names = ["catboost", "lightgbm", "xgboost", "mlp"]
    O = np.column_stack([oof_preds[n] for n in names])
    T = np.column_stack([test_preds[n] for n in names])

    best_w = np.array([1.0, 0.0, 0.0, 0.0])
    best_ll = 999.0
    for i in range(0, 11):
        for j in range(0, 11 - i):
            for k in range(0, 11 - i - j):
                l_i = 10 - i - j - k
                w = np.array([i, j, k, l_i], dtype=float) / 10.0
                ll = log_loss(y_dev, np.clip(O @ w, 1e-6, 1.0 - 1e-6))
                if ll < best_ll:
                    best_ll = ll
                    best_w = w

    ens_oof = O @ best_w
    ens_tst = T @ best_w
    w_dict = {n: round(float(w), 2) for n, w in zip(names, best_w)}
    cv_e, te_e = eval_metrics(y_dev, ens_oof), eval_metrics(y_test, ens_tst)
    model_rows.append({"model": f"ensemble_{w_dict}", "sec": 0.0, "cv_ll": cv_e["log_loss"], "cv_auc": cv_e["roc_auc"], "test_ll": te_e["log_loss"], "test_brier": te_e["brier"], "test_auc": te_e["roc_auc"], "test_ece": te_e["ece_15"], "test_bias": te_e["bias_pp"]})
    print(pd.DataFrame(model_rows).sort_values("cv_ll").to_string(index=False))

    # --- STAGE D: Kalibrasi di atas FULL 4-Fold OOF (Bebas Bias Maret-April!) ---
    print("\n=== STAGE D: KALIBRASI PADA FULL 4-FOLD OOF ===")
    g_oof = np.zeros_like(ens_oof)
    sv_oof = np.zeros_like(ens_oof)
    sv_dev = dev_df["shot_value"].to_numpy()
    sv_tst = test_df["shot_value"].to_numpy()
    for f in range(4):
        tr, va = folds != f, folds == f
        gc = LogisticRegression(C=1.0, max_iter=500).fit(_logit(ens_oof[tr]), y_dev[tr])
        g_oof[va] = gc.predict_proba(_logit(ens_oof[va]))[:, 1]
        for sv in (2, 3):
            tr_m = tr & (sv_dev == sv)
            va_m = va & (sv_dev == sv)
            sc = LogisticRegression(C=1.0, max_iter=500).fit(_logit(ens_oof[tr_m]), y_dev[tr_m])
            sv_oof[va_m] = sc.predict_proba(_logit(ens_oof[va_m]))[:, 1]

    g_full = LogisticRegression(C=1.0, max_iter=500).fit(_logit(ens_oof), y_dev)
    g_tst = g_full.predict_proba(_logit(ens_tst))[:, 1]
    sv_tst_p = np.zeros_like(ens_tst)
    for sv in (2, 3):
        sc = LogisticRegression(C=1.0, max_iter=500).fit(_logit(ens_oof[sv_dev == sv]), y_dev[sv_dev == sv])
        sv_tst_p[sv_tst == sv] = sc.predict_proba(_logit(ens_tst[sv_tst == sv]))[:, 1]

    for lbl, p_o, p_t in [("raw", ens_oof, ens_tst), ("global_sigmoid", g_oof, g_tst), ("by_shot_value_sig", sv_oof, sv_tst_p)]:
        mo, mt = eval_metrics(y_dev, p_o), eval_metrics(y_test, p_t)
        print(f"  {lbl:18s} | CV OOF LL={mo['log_loss']:.6f} ECE={mo['ece_15']:.5f} | Test LL={mt['log_loss']:.6f} ECE={mt['ece_15']:.5f} Bias={mt['bias_pp']:+.3f}pp")

    # Feature importance & spatial residual stability
    print("\n=== TOP 15 FEATURE IMPORTANCE (CatBoost 4-Fold Avg) ===")
    imp_df = pd.DataFrame({"feature": win_cols, "importance": cb_imp}).sort_values("importance", ascending=False)
    print(imp_df.head(15).round(2).to_string(index=False))

    check_spatial_residual_stability(dev_df, ens_oof, test_df, ens_tst)

    payload = {
        "winning_feature_set": win_name,
        "win_num_cols": win_num,
        "win_cat_cols": win_cat,
        "ablation": ab_rows,
        "models": model_rows,
        "ensemble_weights": w_dict,
    }
    (OUT_DIR / "phase3c_summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\n[SAVE] Tersimpan di {OUT_DIR / 'phase3c_summary.json'}")


if __name__ == "__main__":
    main()