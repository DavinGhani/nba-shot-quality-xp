import json
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message=".*eval_set.*")

import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
from catboost import CatBoostClassifier
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.features import (
    FINAL_CAT_COLS,
    FINAL_FEATURE_COLS,
    FINAL_NUM_COLS,
    build_all_features,
)

DATA_PATH = Path("data/processed/historical_shots.parquet")
SAMPLE_LIVE = Path("data/sample/live_shots_0022600426.csv")
SAMPLE_STATS = Path("data/sample/stats_shots_0022600426.csv")
PROD_DIR = Path("models/production")
FIG_DIR = Path("reports/figures")

# Hyperparameter pemenang dari Phase 3b/3c
LGB_PARAMS = dict(
    learning_rate=0.025,
    num_leaves=31,
    min_child_samples=300,
    subsample=0.8,
    subsample_freq=1,
    colsample_bytree=0.75,
    reg_alpha=1.5,
    reg_lambda=20.0,
    random_state=42,
    n_jobs=-1,
    verbose=-1,
)
CB_PARAMS = dict(
    learning_rate=0.05,
    depth=6,
    l2_leaf_reg=8.0,
    random_strength=1.5,
    loss_function="Logloss",
    eval_metric="Logloss",
    random_seed=42,
    verbose=False,
)
ENSEMBLE_WEIGHTS = {"catboost": 0.5, "lightgbm": 0.5}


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


def prepare_X(df: pd.DataFrame, rare_ak_keep: set[str], cat_categories: dict[str, list[str]] | None) -> pd.DataFrame:
    out = df[FINAL_FEATURE_COLS].copy()
    out["action_key"] = np.where(out["action_key"].isin(rare_ak_keep), out["action_key"], "other")
    for c in FINAL_CAT_COLS:
        if cat_categories is not None:
            out[c] = pd.Categorical(out[c].astype(str), categories=cat_categories[c])
        else:
            out[c] = out[c].astype(str)
    return out


def predict_ensemble(
    df: pd.DataFrame,
    cb_model: CatBoostClassifier,
    lgb_model: lgb.LGBMClassifier,
    rare_ak_keep: set[str],
    cat_categories: dict[str, list[str]],
) -> np.ndarray:
    X_cb = prepare_X(df, rare_ak_keep, None)
    X_lgb = prepare_X(df, rare_ak_keep, cat_categories)
    p_cb = cb_model.predict_proba(X_cb)[:, 1]
    p_lgb = lgb_model.predict_proba(X_lgb)[:, 1]
    return np.clip(
        ENSEMBLE_WEIGHTS["catboost"] * p_cb + ENSEMBLE_WEIGHTS["lightgbm"] * p_lgb,
        1e-6,
        1.0 - 1e-6,
    )


def build_4fold_blocks(dev_df: pd.DataFrame) -> np.ndarray:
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


def run_spatial_stability(dev_df: pd.DataFrame, oof_p: np.ndarray, test_df: pd.DataFrame, test_p: np.ndarray) -> dict:
    def _bin(frame: pd.DataFrame, probs: np.ndarray) -> pd.DataFrame:
        s = frame.reset_index(drop=True).copy()
        s["resid"] = s["shot_made"] - probs
        s = s[(s["loc_y"] <= 300) & (s["loc_y"] >= -40)]
        s["bx"] = (s["loc_x"] / 25.0).round() * 25
        s["by"] = (s["loc_y"] / 25.0).round() * 25
        return s.groupby(["bx", "by"]).agg(n=("resid", "count"), mean_r=("resid", "mean"))

    g_dev = _bin(dev_df, oof_p)
    g_tst = _bin(test_df, test_p)
    m = g_dev.join(g_tst, how="inner", suffixes=("_dev", "_tst")) if "suffixes" in g_dev.join.__code__.co_varnames else g_dev.merge(g_tst, left_index=True, right_index=True, suffixes=("_dev", "_tst"))
    m_big = m[(m["n_dev"] >= 200) & (m["n_tst"] >= 100)]
    r_all = float(m_big["mean_r_dev"].corr(m_big["mean_r_tst"]))
    bx_vals = np.asarray(m_big.index.get_level_values("bx"), dtype=float)
    by_vals = np.asarray(m_big.index.get_level_values("by"), dtype=float)
    m_mid = m_big[(by_vals <= 175) & (np.abs(bx_vals) >= 75)]
    r_mid = float(m_mid["mean_r_dev"].corr(m_mid["mean_r_tst"])) if len(m_mid) >= 5 else float("nan")

    print("\n=== DIAGNOSTIK 5 (FIXED): STABILITAS RESIDUAL SPASIAL ===")
    print(f"  Korelasi 2023-25 OOF vs 2025-26 Test (semua area, {len(m_big)} bin): r = {r_all:+.3f}")
    print(f"  Korelasi area sayap mid-range ({len(m_mid)} bin)                     : r = {r_mid:+.3f}")
    return {"n_bins_all": int(len(m_big)), "r_all": round(r_all, 4), "n_bins_mid": int(len(m_mid)), "r_mid": round(r_mid, 4)}


def verify_live_vs_stats_parity(
    cb_model: CatBoostClassifier,
    lgb_model: lgb.LGBMClassifier,
    rare_ak_keep: set[str],
    cat_categories: dict[str, list[str]],
) -> dict:
    """Uji paritas 43 fitur & output xFG% pada 200 tembakan 0022600426 (Live vs Stats)."""
    print("\n=== UJI PARITAS PRODUKSI: LIVE CDN vs STATS (0022600426, 200 TEMBAKAN) ===")
    l_raw = pd.read_csv(SAMPLE_LIVE)
    s_raw = pd.read_csv(SAMPLE_STATS)

    l_df = pd.DataFrame({
        "game_id": "0022600426",
        "event_id": l_raw["actionNumber"].astype(int),
        "team_id": l_raw["teamId"].astype(int),
        "period": l_raw["period"].astype(int),
        "seconds_rem_period": l_raw["minutes_rem_parsed"].astype(int) * 60 + l_raw["seconds_rem_parsed"].astype(float),
        "loc_x": l_raw["xLegacy"].astype(float),
        "loc_y": l_raw["yLegacy"].astype(float),
        "shot_value": l_raw["shot_value"].astype(int),
        "raw_action_text": (l_raw["descriptor"].fillna("").astype(str) + " " + l_raw["subType"].fillna("").astype(str)).str.strip(),
        "shot_made": l_raw["shot_made"].astype(int),
    })
    s_df = pd.DataFrame({
        "game_id": "0022600426",
        "event_id": s_raw["GAME_EVENT_ID"].astype(int),
        "team_id": s_raw["TEAM_ID"].astype(int),
        "period": s_raw["PERIOD"].astype(int),
        "seconds_rem_period": s_raw["MINUTES_REMAINING"].astype(int) * 60 + s_raw["SECONDS_REMAINING"].astype(float),
        "loc_x": s_raw["LOC_X"].astype(float),
        "loc_y": s_raw["LOC_Y"].astype(float),
        "shot_value": s_raw["SHOT_TYPE"].astype(str).str.startswith("3").map({True: 3, False: 2}).astype(int),
        "raw_action_text": s_raw["ACTION_TYPE"].astype(str),
        "shot_made": s_raw["SHOT_MADE_FLAG"].astype(int),
    })

    l_feat = build_all_features(l_df)
    s_feat = build_all_features(s_df)
    l_feat["xfg_live"] = predict_ensemble(l_feat, cb_model, lgb_model, rare_ak_keep, cat_categories)
    s_feat["xfg_stats"] = predict_ensemble(s_feat, cb_model, lgb_model, rare_ak_keep, cat_categories)

    m = l_feat.merge(s_feat, on="event_id", suffixes=("_live", "_stats"))
    ak_exact = int((m["action_key_live"] == m["action_key_stats"]).sum())
    sf_exact = int((m["shot_family_live"] == m["shot_family_stats"]).sum())
    sz_exact = int((m["shot_zone_live"] == m["shot_zone_stats"]).sum())
    flow_exact = int((m["sec_since_prev_fga_live"] == m["sec_since_prev_fga_stats"]).sum())

    abs_diff = np.abs(m["xfg_live"] - m["xfg_stats"])
    # Pisahkan event 427 (revisi koordinat scorekeeper yang sudah diketahui di Fase 1)
    no_427 = m[m["event_id"] != 427]
    abs_diff_clean = np.abs(no_427["xfg_live"] - no_427["xfg_stats"])

    print(f"  action_key cocok eksak       : {ak_exact}/{len(m)}")
    print(f"  shot_family cocok eksak      : {sf_exact}/{len(m)}")
    print(f"  shot_zone cocok eksak        : {sz_exact}/{len(m)}")
    print(f"  sec_since_prev_fga cocok     : {flow_exact}/{len(m)}")
    print(f"  Mean |xFG_live - xFG_stats|  : semua={abs_diff.mean()*100:.4f} pp | tanpa event 427={abs_diff_clean.mean()*100:.4f} pp (max={abs_diff_clean.max()*100:.4f} pp)")

    # Cek jika masih ada fitur yang beda di luar event 427
    diff_cols = []
    for col in FINAL_FEATURE_COLS:
        n_diff = int((no_427[f"{col}_live"] != no_427[f"{col}_stats"]).sum())
        if n_diff > 0:
            diff_cols.append((col, n_diff))
    if diff_cols:
        print(f"  Fitur beda di luar event 427 : {diff_cols}")
    else:
        print("  SELURUH 43 FITUR 100% IDENTIK DI LUAR EVENT 427 (revisi scorekeeper)!")

    return {
        "n_shots": int(len(m)),
        "action_key_exact": ak_exact,
        "mean_abs_diff_all_pp": round(float(abs_diff.mean() * 100), 4),
        "mean_abs_diff_no427_pp": round(float(abs_diff_clean.mean() * 100), 4),
        "diff_cols_outside_427": diff_cols,
    }


def save_final_shap(lgb_model: lgb.LGBMClassifier, df_sample: pd.DataFrame, rare_ak_keep: set[str], cat_categories: dict) -> None:
    try:
        FIG_DIR.mkdir(parents=True, exist_ok=True)
        X_s = prepare_X(df_sample, rare_ak_keep, cat_categories)
        explainer = shap.TreeExplainer(lgb_model)
        sv = explainer.shap_values(X_s)
        if isinstance(sv, list):
            sv = sv[1]
        elif isinstance(sv, np.ndarray) and sv.ndim == 3:
            sv = sv[:, :, 1]
        plt.figure(figsize=(9.5, 6.8))
        shap.summary_plot(sv, X_s, show=False, max_display=18)
        plt.title("SHAP Summary — Model Final 43 Fitur (Sampel 5.000 Tembakan 2025-26)", fontsize=11, fontweight="bold")
        plt.tight_layout()
        out_p = FIG_DIR / "shap_summary_final.png"
        plt.savefig(out_p, dpi=150, bbox_inches="tight")
        plt.close()
        print(f"[PLOT] {out_p}")
    except Exception as exc:
        print(f"[WARN] SHAP plot dilewati ({exc}).")


def main() -> None:
    PROD_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[1/5] Membaca {DATA_PATH} dan membangun 43 fitur final...")
    raw_df = pd.read_parquet(DATA_PATH)
    # Pastikan kolom dasar lengkap, lalu hitung ulang 43 fitur secara seragam
    base_cols = [
        "game_id", "event_id", "season", "game_date",
        "player_id", "player_name", "team_id", "opponent_team_id",
        "period", "seconds_rem_period", "loc_x", "loc_y",
        "shot_value", "raw_action_text", "shot_made", "actual_points",
    ]
    full_df = build_all_features(raw_df[base_cols])
    clean_df = full_df[full_df["is_heave_excluded"] == 0].reset_index(drop=True)

    dev_df = clean_df[clean_df["season"].isin(["2023-24", "2024-25"])].reset_index(drop=True)
    test_df = clean_df[clean_df["season"] == "2025-26"].reset_index(drop=True)
    folds = build_4fold_blocks(dev_df)
    y_dev = dev_df["shot_made"].to_numpy(dtype=int)
    y_test = test_df["shot_made"].to_numpy(dtype=int)

    # --- STEP 2: 4-Fold CV Resmi (CatBoost + LightGBM) untuk mencatat iterasi optimal & OOF benchmark ---
    print(f"[2/5] Menjalankan 4-Fold Benchmark Resmi (dev={len(dev_df):,}, test_2025_26={len(test_df):,})...")
    lgb_oof, lgb_tst = np.zeros(len(dev_df)), np.zeros(len(test_df))
    cb_oof, cb_tst = np.zeros(len(dev_df)), np.zeros(len(test_df))
    lgb_iters, cb_iters = [], []

    for f in range(4):
        tr, va = folds != f, folds == f
        d_tr, d_va = dev_df.iloc[tr], dev_df.iloc[va]
        vc = d_tr["action_key"].value_counts()
        rare_keep = set(vc[vc >= 50].index.tolist())
        tmp = d_tr[FINAL_FEATURE_COLS].copy()
        tmp["action_key"] = np.where(tmp["action_key"].isin(rare_keep), tmp["action_key"], "other")
        cats = {c: sorted(tmp[c].astype(str).unique().tolist()) for c in FINAL_CAT_COLS}

        # LightGBM
        m_lgb = lgb.LGBMClassifier(n_estimators=2500, **{**LGB_PARAMS, "random_state": 100 + f})
        m_lgb.fit(
            prepare_X(d_tr, rare_keep, cats), y_dev[tr],
            eval_set=[(prepare_X(d_va, rare_keep, cats), y_dev[va])],
            callbacks=[lgb.early_stopping(100, verbose=False)],
        )
        lgb_iters.append(int(m_lgb.best_iteration_))
        lgb_oof[va] = m_lgb.predict_proba(prepare_X(d_va, rare_keep, cats))[:, 1]
        lgb_tst += m_lgb.predict_proba(prepare_X(test_df, rare_keep, cats))[:, 1] / 4.0

        # CatBoost
        m_cb = CatBoostClassifier(iterations=2200, early_stopping_rounds=100, **{**CB_PARAMS, "random_seed": 300 + f})
        m_cb.fit(
            prepare_X(d_tr, rare_keep, None), y_dev[tr],
            cat_features=FINAL_CAT_COLS,
            eval_set=(prepare_X(d_va, rare_keep, None), y_dev[va]),
            use_best_model=True,
        )
        cb_iters.append(int(m_cb.get_best_iteration()))
        cb_oof[va] = m_cb.predict_proba(prepare_X(d_va, rare_keep, None))[:, 1]
        cb_tst += m_cb.predict_proba(prepare_X(test_df, rare_keep, None))[:, 1] / 4.0
        print(f"  Fold {f+1}/4 selesai | LGB iter={lgb_iters[-1]} | CB iter={cb_iters[-1]}")

    ens_oof = 0.5 * cb_oof + 0.5 * lgb_oof
    ens_tst = 0.5 * cb_tst + 0.5 * lgb_tst
    cv_metrics = eval_metrics(y_dev, ens_oof)
    test_metrics = eval_metrics(y_test, ens_tst)
    print(f"  Benchmark 4-Fold OOF (2023-25) : {cv_metrics}")
    print(f"  Benchmark Out-of-Time (2025-26): {test_metrics}")

    spatial_stats = run_spatial_stability(dev_df, ens_oof, test_df, ens_tst)

    # --- STEP 3: Refit Produksi pada SELURUH 3 Musim Penuh (2023-24, 2024-25, 2025-26) ---
    # Skala iterasi ~1.15x karena ukuran data training naik dari ~328k ke ~656k
    prod_lgb_iter = int(round(np.mean(lgb_iters) * 1.15))
    prod_cb_iter = int(round(np.mean(cb_iters) * 1.15))
    print(
        f"\n[3/5] Refit Produksi pada 3 Musim Penuh ({len(clean_df):,} tembakan) | "
        f"LGB n_estimators={prod_lgb_iter}, CB iterations={prod_cb_iter}..."
    )

    vc_full = clean_df["action_key"].value_counts()
    prod_rare_keep = sorted(vc_full[vc_full >= 50].index.tolist())
    prod_rare_set = set(prod_rare_keep)

    tmp_full = clean_df[FINAL_FEATURE_COLS].copy()
    tmp_full["action_key"] = np.where(tmp_full["action_key"].isin(prod_rare_set), tmp_full["action_key"], "other")
    prod_cats = {c: sorted(tmp_full[c].astype(str).unique().tolist()) for c in FINAL_CAT_COLS}
    y_full = clean_df["shot_made"].to_numpy(dtype=int)

    t0 = time.perf_counter()
    prod_lgb = lgb.LGBMClassifier(n_estimators=prod_lgb_iter, **LGB_PARAMS)
    prod_lgb.fit(prepare_X(clean_df, prod_rare_set, prod_cats), y_full)
    t_lgb = time.perf_counter() - t0
    print(f"  LightGBM produksi selesai ({t_lgb:.1f}s)")

    t0 = time.perf_counter()
    prod_cb = CatBoostClassifier(iterations=prod_cb_iter, **CB_PARAMS)
    prod_cb.fit(prepare_X(clean_df, prod_rare_set, None), y_full, cat_features=FINAL_CAT_COLS)
    t_cb = time.perf_counter() - t0
    print(f"  CatBoost produksi selesai ({t_cb:.1f}s)")

    # --- STEP 4: Uji Paritas Live vs Stats pada sampel 0022600426 ---
    parity = verify_live_vs_stats_parity(prod_cb, prod_lgb, prod_rare_set, prod_cats)

    # --- STEP 5: Simpan Artefak Produksi & SHAP Plot ---
    print(f"\n[5/5] Menyimpan artefak produksi ke {PROD_DIR}/...")
    cb_path = PROD_DIR / "xfg_catboost.cbm"
    lgb_path = PROD_DIR / "xfg_lightgbm.txt"
    prod_cb.save_model(str(cb_path))
    prod_lgb.booster_.save_model(str(lgb_path))

    manifest = {
        "model_version": "v1.0-prod",
        "architecture": "weighted_ensemble_raw",
        "ensemble_weights": ENSEMBLE_WEIGHTS,
        "calibration_method": "none_raw",
        "artifacts": {
            "catboost": str(cb_path),
            "lightgbm": str(lgb_path),
        },
        "num_cols": FINAL_NUM_COLS,
        "cat_cols": FINAL_CAT_COLS,
        "feature_cols": FINAL_FEATURE_COLS,
        "rare_action_keys_keep": prod_rare_keep,
        "cat_categories": prod_cats,
        "heave_exclusion_rule": "shot_zone == 'Backcourt' OR (dist_ft >= 36.0 AND seconds_rem_period <= 3.0)",
        "production_train_seasons": ["2023-24", "2024-25", "2025-26"],
        "production_train_rows": int(len(clean_df)),
        "production_iterations": {
            "catboost": prod_cb_iter,
            "lightgbm": prod_lgb_iter,
            "cv_cb_iters": cb_iters,
            "cv_lgb_iters": lgb_iters,
        },
        "benchmark_metrics": {
            "cv_4fold_2023_25": cv_metrics,
            "out_of_time_2025_26": test_metrics,
            "spatial_residual_stability": spatial_stats,
            "live_vs_stats_parity_0022600426": parity,
        },
    }
    (PROD_DIR / "model_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Simpan juga dataset historis yang sudah dilengkapi 43 fitur final untuk referensi
    full_df.to_parquet(DATA_PATH, index=False)
    save_final_shap(prod_lgb, test_df.sample(n=5000, random_state=42), prod_rare_set, prod_cats)

    cb_mb = cb_path.stat().st_size / (1024 * 1024)
    lgb_mb = lgb_path.stat().st_size / (1024 * 1024)
    print(f"[DONE] Artefak siap produksi: CatBoost ({cb_mb:.2f} MB) + LightGBM ({lgb_mb:.2f} MB)")


if __name__ == "__main__":
    main()