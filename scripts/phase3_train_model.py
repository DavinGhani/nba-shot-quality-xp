import json
import time
from pathlib import Path

import joblib
import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
import xgboost as xgb
from catboost import CatBoostClassifier
from sklearn.calibration import calibration_curve
from sklearn.compose import ColumnTransformer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

DATA_PATH = Path("data/processed/historical_shots.parquet")
MODELS_DIR = Path("models")
FIG_DIR = Path("reports/figures")

NUM_COLS = [
    "loc_x", "loc_y", "abs_x", "dist_ft", "shot_angle_deg", "abs_angle_deg",
    "shot_value", "period_capped", "seconds_rem_period",
    "is_driving", "is_running", "is_cutting", "is_alley_oop",
    "is_putback_tip", "is_reverse", "is_bank",
    "is_overtime", "is_clutch_2m", "is_buzzer_3s", "is_heave",
]
CAT_COLS = ["shot_family", "shot_zone"]
FEATURE_COLS = NUM_COLS + CAT_COLS
TARGET_COL = "shot_made"


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 15) -> float:
    """Expected Calibration Error dengan bobot jumlah sampel per bin."""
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
    }


def _logit(p: np.ndarray) -> np.ndarray:
    p_clip = np.clip(p, 1e-6, 1.0 - 1e-6)
    return np.log(p_clip / (1.0 - p_clip)).reshape(-1, 1)


def select_and_fit_calibrator(
    val_y: np.ndarray, val_p: np.ndarray, val_groups: np.ndarray
) -> tuple[str, object | None, dict]:
    """Pilih metode kalibrasi via 5-fold GroupKFold (per game_id) di validation set."""
    gkf = GroupKFold(n_splits=5)
    oof_sig = np.zeros_like(val_p, dtype=float)
    oof_iso = np.zeros_like(val_p, dtype=float)

    for tr_idx, ev_idx in gkf.split(val_p, val_y, groups=val_groups):
        sig = LogisticRegression(C=1.0, max_iter=500)
        sig.fit(_logit(val_p[tr_idx]), val_y[tr_idx])
        oof_sig[ev_idx] = sig.predict_proba(_logit(val_p[ev_idx]))[:, 1]

        iso = IsotonicRegression(out_of_bounds="clip")
        iso.fit(val_p[tr_idx], val_y[tr_idx])
        oof_iso[ev_idx] = iso.predict(val_p[ev_idx])

    scores = {
        "raw": eval_metrics(val_y, val_p),
        "sigmoid": eval_metrics(val_y, oof_sig),
        "isotonic": eval_metrics(val_y, oof_iso),
    }
    best_method = min(scores.keys(), key=lambda m: scores[m]["log_loss"])

    if best_method == "sigmoid":
        final_cal = LogisticRegression(C=1.0, max_iter=500)
        final_cal.fit(_logit(val_p), val_y)
    elif best_method == "isotonic":
        final_cal = IsotonicRegression(out_of_bounds="clip")
        final_cal.fit(val_p, val_y)
    else:
        final_cal = None

    return best_method, final_cal, scores


def apply_calibrator(method: str, calibrator: object | None, probs: np.ndarray) -> np.ndarray:
    if method == "raw" or calibrator is None:
        return np.clip(probs, 1e-6, 1.0 - 1e-6)
    if method == "sigmoid":
        return np.clip(calibrator.predict_proba(_logit(probs))[:, 1], 1e-6, 1.0 - 1e-6)
    return np.clip(calibrator.predict(probs), 1e-6, 1.0 - 1e-6)


def chronological_split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    fit  : 2023-24 + 75% game awal 2024-25
    val  : 25% game terakhir 2024-25 (by game_date, game_id)
    test : seluruh 2025-26 (untouched out-of-time)
    """
    df_2324 = df[df["season"] == "2023-24"].copy()
    df_2425 = df[df["season"] == "2024-25"].copy()
    df_test = df[df["season"] == "2025-26"].copy()

    games_2425 = (
        df_2425[["game_date", "game_id"]]
        .drop_duplicates()
        .sort_values(["game_date", "game_id"])
        .reset_index(drop=True)
    )
    cut_idx = int(len(games_2425) * 0.75)
    fit_game_ids = set(games_2425.iloc[:cut_idx]["game_id"])
    val_game_ids = set(games_2425.iloc[cut_idx:]["game_id"])

    df_fit = pd.concat(
        [df_2324, df_2425[df_2425["game_id"].isin(fit_game_ids)]],
        ignore_index=True,
    )
    df_val = df_2425[df_2425["game_id"].isin(val_game_ids)].reset_index(drop=True)
    df_test = df_test.reset_index(drop=True)
    return df_fit, df_val, df_test


def cast_categories(df: pd.DataFrame, cat_categories: dict[str, list[str]]) -> pd.DataFrame:
    out = df[FEATURE_COLS].copy()
    for c in CAT_COLS:
        out[c] = pd.Categorical(out[c].astype(str), categories=cat_categories[c])
    return out


def cast_strings(df: pd.DataFrame) -> pd.DataFrame:
    out = df[FEATURE_COLS].copy()
    for c in CAT_COLS:
        out[c] = out[c].astype(str)
    return out


def plot_calibration_comparison(y_test: np.ndarray, preds: dict[str, np.ndarray], best_label: str) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 6))
    ax.plot([0, 1], [0, 1], linestyle="--", color="#64748B", linewidth=1.2, label="Kalibrasi Sempurna")

    style_map = {
        "logreg": ("#F59E0B", "-", 2.0, "Logistic Regression (Baseline)"),
        "lightgbm": ("#0EA5E9", "--", 1.8, "LightGBM"),
        "xgboost": ("#6366F1", "-.", 1.8, "XGBoost"),
        "catboost": ("#1D4ED8", "-", 2.2, "CatBoost"),
    }
    for name, p in preds.items():
        if name == "naive_constant":
            continue
        frac_pos, mean_pred = calibration_curve(y_test, p, n_bins=15, strategy="quantile")
        color, ls, lw, lbl = style_map.get(name, ("#334155", "-", 1.8, name))
        if name == best_label:
            color, ls, lw = "#1D4ED8", "-", 2.6
            lbl = f"{lbl} (Terbaik)"
        ax.plot(mean_pred, frac_pos, marker="o", markersize=4, color=color, linestyle=ls, linewidth=lw, label=lbl)

    ax.set_title("Kurva Kalibrasi xFG% pada Data Out-of-Time (NBA 2025-26)", fontsize=12, fontweight="bold")
    ax.set_xlabel("Rata-rata Prediksi xFG%")
    ax.set_ylabel("Proporsi Masuk Aktual (FG%)")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="upper left", frameon=True)
    plt.tight_layout()
    out_path = FIG_DIR / "calibration_curve.png"
    plt.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"[PLOT] Kurva kalibrasi tersimpan di {out_path}")


def plot_shap_summary(best_name: str, best_model: object, df_test: pd.DataFrame, cat_categories: dict) -> None:
    try:
        sample_df = df_test.sample(n=min(4000, len(df_test)), random_state=42)
        if best_name == "catboost":
            X_shap = cast_strings(sample_df)
        elif best_name in ("lightgbm", "xgboost"):
            X_shap = cast_categories(sample_df, cat_categories)
        else:
            print("[INFO] Skip TreeSHAP karena pemenang bukan tree model.")
            return

        explainer = shap.TreeExplainer(best_model)
        sv = explainer.shap_values(X_shap)
        if isinstance(sv, list):
            sv = sv[1]
        elif isinstance(sv, np.ndarray) and sv.ndim == 3:
            sv = sv[:, :, 1]

        plt.figure(figsize=(9, 6.5))
        shap.summary_plot(sv, X_shap, show=False, max_display=15)
        plt.title(f"SHAP Summary — {best_name.upper()} (Sampel 4.000 Tembakan 2025-26)", fontsize=11, fontweight="bold")
        plt.tight_layout()
        out_path = FIG_DIR / "shap_summary.png"
        plt.savefig(out_path, dpi=150, bbox_inches="tight")
        plt.close()
        print(f"[PLOT] SHAP summary tersimpan di {out_path}")
    except Exception as exc:
        print(f"[WARN] Gagal membuat plot SHAP ({exc}). Training & Artefak model tetap aman.")


def save_artifacts(
    best_name: str,
    best_model: object,
    cal_method: str,
    calibrator: object | None,
    cat_categories: dict[str, list[str]],
    metrics_payload: dict,
) -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if best_name == "catboost":
        model_file = MODELS_DIR / "xfg_model.cbm"
        best_model.save_model(str(model_file))
    elif best_name == "lightgbm":
        model_file = MODELS_DIR / "xfg_model.txt"
        best_model.booster_.save_model(str(model_file))
    elif best_name == "xgboost":
        model_file = MODELS_DIR / "xfg_model.json"
        best_model.save_model(str(model_file))
    else:
        model_file = MODELS_DIR / "xfg_model.joblib"
        joblib.dump(best_model, model_file)

    cal_file = None
    if calibrator is not None:
        cal_file = MODELS_DIR / "xfg_calibrator.joblib"
        joblib.dump(calibrator, cal_file)

    manifest = {
        "best_model": best_name,
        "model_path": str(model_file),
        "calibration_method": cal_method,
        "calibrator_path": str(cal_file) if cal_file else None,
        "num_cols": NUM_COLS,
        "cat_cols": CAT_COLS,
        "feature_cols": FEATURE_COLS,
        "cat_categories": cat_categories,
        "train_scope": "2023-24 + 75% early 2024-25",
        "val_scope": "25% late 2024-25",
        "test_scope": "2025-26 full regular season",
    }
    (MODELS_DIR / "model_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (MODELS_DIR / "metrics_phase3.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    print(f"[SAVE] Model & manifest tersimpan di folder {MODELS_DIR}/")


def main() -> None:
    print(f"[LOAD] Membaca {DATA_PATH}...")
    df = pd.read_parquet(DATA_PATH)
    df_fit, df_val, df_test = chronological_split(df)
    print(
        f"[SPLIT] fit={len(df_fit):,} ({df_fit['game_id'].nunique()} game) | "
        f"val={len(df_val):,} ({df_val['game_id'].nunique()} game) | "
        f"test={len(df_test):,} ({df_test['game_id'].nunique()} game)"
    )

    y_fit = df_fit[TARGET_COL].to_numpy(dtype=int)
    y_val = df_val[TARGET_COL].to_numpy(dtype=int)
    y_test = df_test[TARGET_COL].to_numpy(dtype=int)
    val_groups = df_val["game_id"].to_numpy()

    cat_categories = {c: sorted(df_fit[c].astype(str).unique().tolist()) for c in CAT_COLS}
    X_fit_cat = cast_categories(df_fit, cat_categories)
    X_val_cat = cast_categories(df_val, cat_categories)
    X_test_cat = cast_categories(df_test, cat_categories)

    X_fit_str = cast_strings(df_fit)
    X_val_str = cast_strings(df_val)
    X_test_str = cast_strings(df_test)

    results = {}
    fitted_models = {}
    val_preds = {}
    test_preds = {}

    # 1. Naive Constant Baseline
    const_p = float(y_fit.mean())
    p_val_const = np.full(len(y_val), const_p)
    p_test_const = np.full(len(y_test), const_p)
    results["naive_constant"] = {
        "train_sec": 0.0,
        "val": eval_metrics(y_val, p_val_const),
        "test_2025_26": eval_metrics(y_test, p_test_const),
    }

    # 2. Logistic Regression Baseline
    print("\n[1/4] Training Logistic Regression (Baseline)...")
    t0 = time.perf_counter()
    pre = ColumnTransformer([
        ("num", StandardScaler(), NUM_COLS),
        ("cat", OneHotEncoder(handle_unknown="ignore"), CAT_COLS),
    ])
    logreg = Pipeline([
        ("pre", pre),
        ("clf", LogisticRegression(C=1.0, max_iter=500)),
    ])
    logreg.fit(X_fit_str, y_fit)
    dt = time.perf_counter() - t0
    val_preds["logreg"] = logreg.predict_proba(X_val_str)[:, 1]
    test_preds["logreg"] = logreg.predict_proba(X_test_str)[:, 1]
    fitted_models["logreg"] = logreg
    results["logreg"] = {
        "train_sec": round(dt, 1),
        "val": eval_metrics(y_val, val_preds["logreg"]),
        "test_2025_26": eval_metrics(y_test, test_preds["logreg"]),
    }
    print(f"  Done ({dt:.1f}s) | Test LogLoss={results['logreg']['test_2025_26']['log_loss']}")

    # 3. LightGBM
    print("\n[2/4] Training LightGBM...")
    t0 = time.perf_counter()
    lgbm_model = lgb.LGBMClassifier(
        n_estimators=2000,
        learning_rate=0.03,
        num_leaves=63,
        min_child_samples=80,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_alpha=1.0,
        reg_lambda=2.0,
        random_state=42,
        n_jobs=-1,
        verbose=-1,
    )
    lgbm_model.fit(
        X_fit_cat,
        y_fit,
        eval_set=[(X_val_cat, y_val)],
        callbacks=[lgb.early_stopping(80, verbose=False)],
    )
    dt = time.perf_counter() - t0
    val_preds["lightgbm"] = lgbm_model.predict_proba(X_val_cat)[:, 1]
    test_preds["lightgbm"] = lgbm_model.predict_proba(X_test_cat)[:, 1]
    fitted_models["lightgbm"] = lgbm_model
    results["lightgbm"] = {
        "train_sec": round(dt, 1),
        "best_iteration": int(lgbm_model.best_iteration_),
        "val": eval_metrics(y_val, val_preds["lightgbm"]),
        "test_2025_26": eval_metrics(y_test, test_preds["lightgbm"]),
    }
    print(f"  Done ({dt:.1f}s, iter={lgbm_model.best_iteration_}) | Test LogLoss={results['lightgbm']['test_2025_26']['log_loss']}")

    # 4. XGBoost
    print("\n[3/4] Training XGBoost...")
    t0 = time.perf_counter()
    xgb_model = xgb.XGBClassifier(
        n_estimators=2000,
        learning_rate=0.03,
        max_depth=6,
        min_child_weight=30,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=1.0,
        reg_lambda=2.0,
        tree_method="hist",
        enable_categorical=True,
        eval_metric="logloss",
        early_stopping_rounds=80,
        random_state=42,
        n_jobs=-1,
    )
    xgb_model.fit(
        X_fit_cat,
        y_fit,
        eval_set=[(X_val_cat, y_val)],
        verbose=False,
    )
    dt = time.perf_counter() - t0
    val_preds["xgboost"] = xgb_model.predict_proba(X_val_cat)[:, 1]
    test_preds["xgboost"] = xgb_model.predict_proba(X_test_cat)[:, 1]
    fitted_models["xgboost"] = xgb_model
    results["xgboost"] = {
        "train_sec": round(dt, 1),
        "best_iteration": int(xgb_model.best_iteration),
        "val": eval_metrics(y_val, val_preds["xgboost"]),
        "test_2025_26": eval_metrics(y_test, test_preds["xgboost"]),
    }
    print(f"  Done ({dt:.1f}s, iter={xgb_model.best_iteration}) | Test LogLoss={results['xgboost']['test_2025_26']['log_loss']}")

    # 5. CatBoost
    print("\n[4/4] Training CatBoost...")
    t0 = time.perf_counter()
    cb_model = CatBoostClassifier(
        iterations=2000,
        learning_rate=0.05,
        depth=6,
        loss_function="Logloss",
        eval_metric="Logloss",
        random_seed=42,
        early_stopping_rounds=80,
        verbose=False,
    )
    cb_model.fit(
        X_fit_str,
        y_fit,
        cat_features=CAT_COLS,
        eval_set=(X_val_str, y_val),
        use_best_model=True,
    )
    dt = time.perf_counter() - t0
    val_preds["catboost"] = cb_model.predict_proba(X_val_str)[:, 1]
    test_preds["catboost"] = cb_model.predict_proba(X_test_str)[:, 1]
    fitted_models["catboost"] = cb_model
    results["catboost"] = {
        "train_sec": round(dt, 1),
        "best_iteration": int(cb_model.get_best_iteration()),
        "val": eval_metrics(y_val, val_preds["catboost"]),
        "test_2025_26": eval_metrics(y_test, test_preds["catboost"]),
    }
    print(f"  Done ({dt:.1f}s, iter={cb_model.get_best_iteration()}) | Test LogLoss={results['catboost']['test_2025_26']['log_loss']}")

    # Pilih pemenang berdasarkan Validation Log-Loss (tidak mengintip Test set!)
    candidates = ["logreg", "lightgbm", "xgboost", "catboost"]
    best_name = min(candidates, key=lambda m: results[m]["val"]["log_loss"])
    best_model = fitted_models[best_name]

    # Cek kalibrasi post-hoc di Validation set via 5-fold GroupKFold
    cal_method, calibrator, cal_oof_scores = select_and_fit_calibrator(
        y_val, val_preds[best_name], val_groups
    )
    final_test_prob = apply_calibrator(cal_method, calibrator, test_preds[best_name])
    final_test_metrics = eval_metrics(y_test, final_test_prob)

    # Ringkasan perbandingan
    print("\n=== PERBANDINGAN MODEL (TEST OUT-OF-TIME: 2025-26) ===")
    summary_rows = []
    for m in ["naive_constant"] + candidates:
        row = {"model": m, "time_s": results[m]["train_sec"]}
        row.update(results[m]["test_2025_26"])
        summary_rows.append(row)
    print(pd.DataFrame(summary_rows).sort_values("log_loss").to_string(index=False))

    print(f"\n=== PEMENANG BERDASARKAN VAL LOG-LOSS: {best_name.upper()} ===")
    print(f"Kalibrasi OOF Val (5-fold GroupKFold):")
    for cm, sc in cal_oof_scores.items():
        print(f"  - {cm:8s}: LogLoss={sc['log_loss']:.6f} | Brier={sc['brier']:.6f} | ECE={sc['ece_15']:.6f}")
    print(f"Kalibrasi terpilih: {cal_method.upper()}")
    print(f"Test 2025-26 (Setelah Kalibrasi): {final_test_metrics}")

    # Slice Check per shot_zone & shot_family
    eval_df = df_test[["player_id", "player_name", "team_id", "shot_zone", "shot_family", "shot_value", "shot_made", "actual_points"]].copy()
    eval_df["xfg_prob"] = final_test_prob
    eval_df["xp"] = eval_df["xfg_prob"] * eval_df["shot_value"]
    eval_df["points_added"] = eval_df["actual_points"] - eval_df["xp"]

    print("\n=== SLICE CHECK PER shot_zone (2025-26) ===")
    zone_slice = (
        eval_df.groupby("shot_zone")
        .agg(
            fga=("shot_made", "count"),
            actual_fg=("shot_made", "mean"),
            mean_xfg=("xfg_prob", "mean"),
        )
    )
    zone_slice["bias_pp"] = (zone_slice["actual_fg"] - zone_slice["mean_xfg"]) * 100
    zone_slice["actual_fg"] = (zone_slice["actual_fg"] * 100).round(2)
    zone_slice["mean_xfg"] = (zone_slice["mean_xfg"] * 100).round(2)
    zone_slice["bias_pp"] = zone_slice["bias_pp"].round(2)
    print(zone_slice.sort_values("fga", ascending=False).to_string())

    # Sanity check pemain (min 300 FGA di 2025-26)
    player_stats = (
        eval_df.groupby(["player_id", "player_name"], as_index=False)
        .agg(
            fga=("shot_made", "count"),
            actual_fg=("shot_made", "mean"),
            mean_xfg=("xfg_prob", "mean"),
            avg_xp=("xp", "mean"),
            pts_added=("points_added", "sum"),
        )
    )
    player_stats = player_stats[player_stats["fga"] >= 300].copy()
    player_stats["delta_fg_pp"] = ((player_stats["actual_fg"] - player_stats["mean_xfg"]) * 100).round(2)
    player_stats["actual_fg"] = (player_stats["actual_fg"] * 100).round(2)
    player_stats["mean_xfg"] = (player_stats["mean_xfg"] * 100).round(2)
    player_stats["avg_xp"] = player_stats["avg_xp"].round(3)
    player_stats["pts_added"] = player_stats["pts_added"].round(1)

    print("\n=== TOP 10 SHOT MAKERS 2025-26 (min 300 FGA, by delta_fg_pp) ===")
    cols_show = ["player_name", "fga", "actual_fg", "mean_xfg", "delta_fg_pp", "avg_xp", "pts_added"]
    print(player_stats.sort_values("delta_fg_pp", ascending=False)[cols_show].head(10).to_string(index=False))

    print("\n=== BOTTOM 10 SHOT MAKERS 2025-26 (min 300 FGA, by delta_fg_pp) ===")
    print(player_stats.sort_values("delta_fg_pp", ascending=True)[cols_show].head(10).to_string(index=False))

    # Plot & Simpan artefak
    test_preds_for_plot = dict(test_preds)
    test_preds_for_plot[best_name] = final_test_prob
    plot_calibration_comparison(y_test, test_preds_for_plot, best_name)
    plot_shap_summary(best_name, best_model, df_test, cat_categories)

    metrics_payload = {
        "models": results,
        "best_model_by_val": best_name,
        "calibration_oof_val": cal_oof_scores,
        "selected_calibration": cal_method,
        "final_test_2025_26": final_test_metrics,
        "zone_slice_2025_26": zone_slice.reset_index().to_dict(orient="records"),
    }
    save_artifacts(best_name, best_model, cal_method, calibrator, cat_categories, metrics_payload)


if __name__ == "__main__":
    main()