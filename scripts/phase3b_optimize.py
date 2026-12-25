import json
import sys
import time
from pathlib import Path

import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xgboost as xgb
from catboost import CatBoostClassifier
from sklearn.calibration import calibration_curve
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.features import clean_action_text

DATA_PATH = Path("data/processed/historical_shots.parquet")
RAW_TEAM_DIR = Path("data/raw/by_team")
OUT_MODEL_DIR = Path("models/phase3b")
FIG_DIR = Path("reports/figures")

# Fitur dasar Fase 3 (baseline F0)
BASE_NUM = [
    "loc_x", "loc_y", "abs_x", "dist_ft", "shot_angle_deg", "abs_angle_deg",
    "shot_value", "period_capped", "seconds_rem_period",
    "is_driving", "is_running", "is_cutting", "is_alley_oop",
    "is_putback_tip", "is_reverse", "is_bank",
    "is_overtime", "is_clutch_2m", "is_buzzer_3s", "is_heave",
]
BASE_CAT = ["shot_family", "shot_zone"]

MOD_EXTRA_NUM = [
    "is_floating", "is_hook", "is_step_back", "is_pullup",
    "is_fadeaway", "is_turnaround", "is_finger_roll", "is_jump",
    "action_mod_count",
]
GEO_EXTRA_NUM = [
    "dist_to_3pt_line_ft", "dist_to_ra_edge_ft",
    "dist_to_paint_edge_ft", "dist_to_baseline_ft",
    "dist_to_sideline_ft", "is_zero_loc", "is_corner_3",
    "angle_sin", "angle_cos",
]
CTX_EXTRA_NUM = [
    "seconds_rem_game", "is_q4", "is_first_half",
    "is_eoq_5s", "is_buzzer_1s",
]
CTX_EXTRA_CAT = ["shot_zone_family"]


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


def attach_is_home(df: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """Ambil is_home dari file raw by_team jika tersedia (HTM vs TEAM_ID)."""
    files = sorted(RAW_TEAM_DIR.glob("shots_*.parquet"))
    if not files:
        return df, False
    try:
        from nba_api.stats.static import teams
        abbr_to_id = {t["abbreviation"]: int(t["id"]) for t in teams.get_teams()}
        frames = [
            pd.read_parquet(f, columns=["GAME_ID", "GAME_EVENT_ID", "TEAM_ID", "HTM"])
            for f in files
        ]
        meta = pd.concat(frames, ignore_index=True)
        meta["game_id"] = meta["GAME_ID"].astype(str).str.zfill(10)
        meta["event_id"] = meta["GAME_EVENT_ID"].astype(int)
        meta = meta.drop_duplicates(subset=["game_id", "event_id"])
        meta["is_home"] = (meta["TEAM_ID"].astype(int) == meta["HTM"].map(abbr_to_id)).astype(int)
        merged = df.merge(meta[["game_id", "event_id", "is_home"]], on=["game_id", "event_id"], how="left")
        if merged["is_home"].isna().any():
            return df, False
        merged["is_home"] = merged["is_home"].astype(int)
        return merged, True
    except Exception as exc:
        print(f"[WARN] Gagal attach is_home ({exc}), lanjut tanpa is_home.")
        return df, False


def build_extended_features(df: pd.DataFrame) -> pd.DataFrame:
    """Tambahkan kandidat fitur F1–F3 yang konsisten antara Stats & Live CDN."""
    out = df.copy()
    x = out["loc_x"].astype(float)
    y = out["loc_y"].astype(float)
    abs_x = out["abs_x"].astype(float)
    rad = np.radians(out["shot_angle_deg"].astype(float))

    # F1: Multi-hot modifier lengkap (menghindari kehilangan info di if/elif shot_family)
    cleaned = out["raw_action_text"].map(clean_action_text)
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

    # F2: Geometri fisika lapangan NBA
    corner_dist = (abs_x - 220.0) / 10.0
    arc_dist = (np.hypot(x, y) - 237.5) / 10.0
    out["dist_to_3pt_line_ft"] = np.where(y <= 87.0, corner_dist, arc_dist)
    out["dist_to_ra_edge_ft"] = out["dist_ft"] - 4.0
    dx_paint = np.maximum(0.0, abs_x - 80.0) / 10.0
    dy_paint = np.maximum(0.0, y - 138.0) / 10.0
    out["dist_to_paint_edge_ft"] = np.hypot(dx_paint, dy_paint)
    out["dist_to_baseline_ft"] = (y + 52.5) / 10.0
    out["dist_to_sideline_ft"] = (250.0 - abs_x) / 10.0
    out["is_zero_loc"] = ((x == 0.0) & (y == 0.0)).astype(int)
    out["is_corner_3"] = out["shot_zone"].isin(["Left Corner 3", "Right Corner 3"]).astype(int)
    out["angle_sin"] = np.sin(rad)
    out["angle_cos"] = np.cos(rad)

    # F3: Konteks waktu & interaksi kategori
    out["seconds_rem_game"] = np.where(
        out["period"] <= 4,
        (4 - out["period"]) * 720.0 + out["seconds_rem_period"],
        out["seconds_rem_period"],
    )
    out["is_q4"] = (out["period"] == 4).astype(int)
    out["is_first_half"] = (out["period"] <= 2).astype(int)
    out["is_eoq_5s"] = (out["seconds_rem_period"] <= 5.0).astype(int)
    out["is_buzzer_1s"] = (out["seconds_rem_period"] <= 1.0).astype(int)
    out["shot_zone_family"] = out["shot_zone"].astype(str) + "__" + out["shot_family"].astype(str)

    # Flag pengecualian heave (untuk menghindari regime shift 2025-26)
    out["is_heave_excluded"] = (
        (out["shot_zone"] == "Backcourt")
        | ((out["dist_ft"] >= 36.0) & (out["seconds_rem_period"] <= 3.0))
    ).astype(int)
    return out


def audit_heave_boundary(df: pd.DataFrame) -> None:
    print("\n=== STAGE 1: AUDIT BATAS HEAVE (2025-26, dist_ft >= 34 & sec <= 5) ===")
    sub = df[
        (df["season"] == "2025-26")
        & (df["dist_ft"] >= 34.0)
        & (df["seconds_rem_period"] <= 5.0)
    ].copy()
    sub["dist_bin"] = pd.cut(sub["dist_ft"], bins=[34, 36, 40, 47, 100], right=False)
    sub["sec_bin"] = pd.cut(sub["seconds_rem_period"], bins=[-0.1, 1.0, 2.0, 3.0, 5.1])
    tbl = sub.groupby(["dist_bin", "sec_bin"], observed=True).agg(
        n=("shot_made", "count"),
        fgm=("shot_made", "sum"),
    )
    tbl["fg_pct"] = (tbl["fgm"] / tbl["n"] * 100).round(1)
    print(tbl.to_string())

    print("\n=== JUMLAH BARIS DIKECUALIKAN (is_heave_excluded) PER MUSIM ===")
    ex = df.groupby("season")["is_heave_excluded"].agg(["sum", "count"])
    ex["pct"] = (ex["sum"] / ex["count"] * 100).round(3)
    print(ex.to_string())


def chronological_split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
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
    fit_ids = set(games_2425.iloc[:cut_idx]["game_id"])
    val_ids = set(games_2425.iloc[cut_idx:]["game_id"])

    df_fit = pd.concat([df_2324, df_2425[df_2425["game_id"].isin(fit_ids)]], ignore_index=True)
    df_val = df_2425[df_2425["game_id"].isin(val_ids)].reset_index(drop=True)
    df_test = df_test.reset_index(drop=True)
    return df_fit, df_val, df_test


def make_X(df: pd.DataFrame, feat_cols: list[str], cat_cols: list[str], cat_cats: dict | None = None) -> pd.DataFrame:
    out = df[feat_cols].copy()
    for c in cat_cols:
        if cat_cats is not None:
            out[c] = pd.Categorical(out[c].astype(str), categories=cat_cats[c])
        else:
            out[c] = out[c].astype(str)
    return out


def compute_recency_weights(game_dates: pd.Series, halflife_days: float | None) -> np.ndarray | None:
    if halflife_days is None:
        return None
    dt = pd.to_datetime(game_dates)
    max_dt = dt.max()
    age_days = (max_dt - dt).dt.days.to_numpy(dtype=float)
    w = np.power(0.5, age_days / halflife_days)
    return w / w.mean()


def fit_lgb(X_fit, y_fit, X_val, y_val, params: dict, sample_weight=None):
    base = dict(
        n_estimators=2500,
        learning_rate=0.025,
        subsample=0.8,
        subsample_freq=1,
        random_state=42,
        n_jobs=-1,
        verbose=-1,
    )
    base.update(params)
    m = lgb.LGBMClassifier(**base)
    m.fit(
        X_fit, y_fit,
        sample_weight=sample_weight,
        eval_set=[(X_val, y_val)],
        callbacks=[lgb.early_stopping(100, verbose=False)],
    )
    return m


def fit_xgb(X_fit, y_fit, X_val, y_val, params: dict, sample_weight=None):
    base = dict(
        n_estimators=2500,
        learning_rate=0.025,
        subsample=0.8,
        tree_method="hist",
        enable_categorical=True,
        eval_metric="logloss",
        early_stopping_rounds=100,
        random_state=42,
        n_jobs=-1,
    )
    base.update(params)
    m = xgb.XGBClassifier(**base)
    m.fit(X_fit, y_fit, sample_weight=sample_weight, eval_set=[(X_val, y_val)], verbose=False)
    return m


def fit_cb(X_fit, y_fit, X_val, y_val, cat_cols: list[str], params: dict, sample_weight=None):
    base = dict(
        iterations=2500,
        learning_rate=0.04,
        loss_function="Logloss",
        eval_metric="Logloss",
        random_seed=42,
        early_stopping_rounds=100,
        verbose=False,
    )
    base.update(params)
    m = CatBoostClassifier(**base)
    m.fit(
        X_fit, y_fit,
        sample_weight=sample_weight,
        cat_features=cat_cols,
        eval_set=(X_val, y_val),
        use_best_model=True,
    )
    return m


def evaluate_calibration_modes(
    val_y: np.ndarray, val_p: np.ndarray, val_sv: np.ndarray, val_groups: np.ndarray,
    test_y: np.ndarray, test_p: np.ndarray, test_sv: np.ndarray,
) -> tuple[str, dict]:
    gkf = GroupKFold(n_splits=5)
    oof_global = np.zeros_like(val_p)
    oof_by_sv = np.zeros_like(val_p)

    for tr, ev in gkf.split(val_p, val_y, groups=val_groups):
        g_cal = LogisticRegression(C=1.0, max_iter=500).fit(_logit(val_p[tr]), val_y[tr])
        oof_global[ev] = g_cal.predict_proba(_logit(val_p[ev]))[:, 1]
        for sv in (2, 3):
            tr_m = tr[val_sv[tr] == sv]
            ev_m = ev[val_sv[ev] == sv]
            c_sv = LogisticRegression(C=1.0, max_iter=500).fit(_logit(val_p[tr_m]), val_y[tr_m])
            oof_by_sv[ev_m] = c_sv.predict_proba(_logit(val_p[ev_m]))[:, 1]

    # Fit final calibrators on full val solely to inspect test behavior honestly
    g_full = LogisticRegression(C=1.0, max_iter=500).fit(_logit(val_p), val_y)
    test_global = g_full.predict_proba(_logit(test_p))[:, 1]

    test_by_sv = np.zeros_like(test_p)
    for sv in (2, 3):
        c_sv = LogisticRegression(C=1.0, max_iter=500).fit(_logit(val_p[val_sv == sv]), val_y[val_sv == sv])
        test_by_sv[test_sv == sv] = c_sv.predict_proba(_logit(test_p[test_sv == sv]))[:, 1]

    report = {
        "raw": {"val_oof": eval_metrics(val_y, val_p), "test": eval_metrics(test_y, test_p)},
        "global_sigmoid": {"val_oof": eval_metrics(val_y, oof_global), "test": eval_metrics(test_y, test_global)},
        "by_shot_value_sigmoid": {"val_oof": eval_metrics(val_y, oof_by_sv), "test": eval_metrics(test_y, test_by_sv)},
    }
    best = min(report.keys(), key=lambda k: report[k]["val_oof"]["log_loss"])
    return best, report


def plot_spatial_residuals(df_test: pd.DataFrame, probs: np.ndarray) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    sub = df_test[df_test["loc_y"] <= 320].copy()
    sub["resid"] = sub["shot_made"] - probs[sub.index]

    fig, ax = plt.subplots(figsize=(8.5, 7.2))
    hb = ax.hexbin(
        sub["loc_x"], sub["loc_y"], C=sub["resid"],
        gridsize=26, mincnt=80, reduce_C_function=np.mean,
        cmap="RdBu_r", vmin=-0.06, vmax=0.06, linewidths=0.2, edgecolors="#E2E8F0",
    )
    cbar = plt.colorbar(hb, ax=ax, shrink=0.82)
    cbar.set_label("Residual Bias (Actual FG% - Pred xFG%)")
    ax.set_xlim(-255, 255)
    ax.set_ylim(-55, 325)
    ax.set_aspect("equal")
    ax.set_title("Spatial Residual Map — NBA 2025-26 (Non-Heave)\nMerah = Underpredict | Biru = Overpredict", fontsize=11, fontweight="bold")
    ax.set_xlabel("loc_x (1/10 ft)")
    ax.set_ylabel("loc_y (1/10 ft)")
    plt.tight_layout()
    out_path = FIG_DIR / "spatial_residual_hexbin.png"
    plt.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"[PLOT] {out_path}")


def plot_calibration(y_test: np.ndarray, p_map: dict[str, np.ndarray]) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 6))
    ax.plot([0, 1], [0, 1], "--", color="#64748B", lw=1.2, label="Sempurna")
    colors = {"catboost": "#1D4ED8", "xgboost": "#F59E0B", "lightgbm": "#0EA5E9", "ensemble": "#0F172A"}
    for name, p in p_map.items():
        fp, mp = calibration_curve(y_test, p, n_bins=15, strategy="quantile")
        ax.plot(mp, fp, marker="o", ms=4, lw=2.2 if name == "ensemble" else 1.7, color=colors.get(name, "#334155"), label=name.upper())
    ax.set_title("Kurva Kalibrasi Phase 3b (NBA 2025-26 Non-Heave)", fontsize=12, fontweight="bold")
    ax.set_xlabel("Prediksi xFG%")
    ax.set_ylabel("Aktual FG%")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="upper left")
    plt.tight_layout()
    out_path = FIG_DIR / "calibration_phase3b.png"
    plt.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"[PLOT] {out_path}")


def main() -> None:
    OUT_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(DATA_PATH)
    df, has_home = attach_is_home(df)
    print(f"[LOAD] {len(df):,} baris | is_home tersedia: {has_home}")

    df = build_extended_features(df)
    audit_heave_boundary(df)

    # Filter clean universe (non-heave) untuk perbandingan apel-ke-apel
    clean_df = df[df["is_heave_excluded"] == 0].reset_index(drop=True)
    df_fit, df_val, df_test = chronological_split(clean_df)
    y_fit = df_fit["shot_made"].to_numpy(dtype=int)
    y_val = df_val["shot_made"].to_numpy(dtype=int)
    y_test = df_test["shot_made"].to_numpy(dtype=int)
    val_groups = df_val["game_id"].to_numpy()
    print(
        f"\n[CLEAN SPLIT] fit={len(df_fit):,} | val={len(df_val):,} | "
        f"test_2025_26={len(df_test):,} (excluded={len(df) - len(clean_df):,})"
    )

    # --- STAGE 2: Feature Engineering Ablation (LightGBM cepat) ---
    print("\n=== STAGE 2: FEATURE ENGINEERING ABLATION (LightGBM, Non-Heave) ===")
    feature_sets: dict[str, tuple[list[str], list[str]]] = {
        "F0_baseline": (BASE_NUM, BASE_CAT),
        "F1_modifiers": (BASE_NUM + MOD_EXTRA_NUM, BASE_CAT),
        "F2_geometry": (BASE_NUM + MOD_EXTRA_NUM + GEO_EXTRA_NUM, BASE_CAT),
        "F3_context": (BASE_NUM + MOD_EXTRA_NUM + GEO_EXTRA_NUM + CTX_EXTRA_NUM, BASE_CAT + CTX_EXTRA_CAT),
    }
    if has_home:
        feature_sets["F3_plus_home"] = (
            BASE_NUM + MOD_EXTRA_NUM + GEO_EXTRA_NUM + CTX_EXTRA_NUM + ["is_home"],
            BASE_CAT + CTX_EXTRA_CAT,
        )

    probe_params = dict(num_leaves=63, min_child_samples=100, colsample_bytree=0.8, reg_lambda=5.0)
    fe_rows = []
    for name, (num_c, cat_c) in feature_sets.items():
        cols = num_c + cat_c
        cats = {c: sorted(df_fit[c].astype(str).unique().tolist()) for c in cat_c}
        Xf = make_X(df_fit, cols, cat_c, cats)
        Xv = make_X(df_val, cols, cat_c, cats)
        Xt = make_X(df_test, cols, cat_c, cats)
        m = fit_lgb(Xf, y_fit, Xv, y_val, probe_params)
        vm = eval_metrics(y_val, m.predict_proba(Xv)[:, 1])
        tm = eval_metrics(y_test, m.predict_proba(Xt)[:, 1])
        fe_rows.append({
            "feature_set": name, "n_feat": len(cols),
            "val_ll": vm["log_loss"], "test_ll": tm["log_loss"],
            "test_brier": tm["brier"], "test_auc": tm["roc_auc"], "test_ece": tm["ece_15"],
        })

    fe_df = pd.DataFrame(fe_rows).sort_values("val_ll")
    print(fe_df.to_string(index=False))
    best_fe_name = fe_df.iloc[0]["feature_set"]
    win_num, win_cat = feature_sets[best_fe_name]
    win_cols = win_num + win_cat
    win_cats = {c: sorted(df_fit[c].astype(str).unique().tolist()) for c in win_cat}
    print(f"--> Feature set terpilih (berdasarkan val_ll): {best_fe_name} ({len(win_cols)} fitur)")

    X_fit_cat = make_X(df_fit, win_cols, win_cat, win_cats)
    X_val_cat = make_X(df_val, win_cols, win_cat, win_cats)
    X_test_cat = make_X(df_test, win_cols, win_cat, win_cats)

    X_fit_str = make_X(df_fit, win_cols, win_cat, None)
    X_val_str = make_X(df_val, win_cols, win_cat, None)
    X_test_str = make_X(df_test, win_cols, win_cat, None)

    # --- STAGE 3: Recency Sample Weighting Ablation ---
    print("\n=== STAGE 3: RECENCY SAMPLE WEIGHTING ABLATION (LightGBM) ===")
    hl_candidates = [None, 730.0, 540.0, 365.0, 240.0]
    rw_rows = []
    for hl in hl_candidates:
        sw = compute_recency_weights(df_fit["game_date"], hl)
        m = fit_lgb(X_fit_cat, y_fit, X_val_cat, y_val, probe_params, sample_weight=sw)
        vm = eval_metrics(y_val, m.predict_proba(X_val_cat)[:, 1])
        tm = eval_metrics(y_test, m.predict_proba(X_test_cat)[:, 1])
        rw_rows.append({
            "halflife_days": "uniform" if hl is None else int(hl),
            "val_ll": vm["log_loss"], "test_ll": tm["log_loss"],
            "test_brier": tm["brier"], "test_bias_pp": tm["bias_pp"], "test_ece": tm["ece_15"],
        })
    rw_df = pd.DataFrame(rw_rows).sort_values("val_ll")
    print(rw_df.to_string(index=False))
    best_hl_raw = rw_df.iloc[0]["halflife_days"]
    best_hl = None if best_hl_raw == "uniform" else float(best_hl_raw)
    win_sw = compute_recency_weights(df_fit["game_date"], best_hl)
    print(f"--> Weighting terpilih (berdasarkan val_ll): {best_hl_raw}")

    # --- STAGE 4: Hyperparameter Sweep (LGB, XGB, CatBoost) ---
    print("\n=== STAGE 4A: LIGHTGBM SWEEP ===")
    lgb_grid = [
        dict(num_leaves=31, min_child_samples=100, colsample_bytree=0.8, reg_lambda=5.0),
        dict(num_leaves=31, min_child_samples=250, colsample_bytree=0.75, reg_lambda=15.0),
        dict(num_leaves=63, min_child_samples=150, colsample_bytree=0.8, reg_lambda=5.0),
        dict(num_leaves=63, min_child_samples=300, colsample_bytree=0.7, reg_lambda=20.0),
        dict(num_leaves=95, min_child_samples=250, colsample_bytree=0.7, reg_lambda=20.0),
        dict(num_leaves=127, min_child_samples=400, colsample_bytree=0.7, reg_lambda=30.0),
    ]
    best_lgb = (999.0, None, None, None)
    lgb_rows = []
    for p in lgb_grid:
        m = fit_lgb(X_fit_cat, y_fit, X_val_cat, y_val, p, sample_weight=win_sw)
        vp = m.predict_proba(X_val_cat)[:, 1]
        tp = m.predict_proba(X_test_cat)[:, 1]
        vm, tm = eval_metrics(y_val, vp), eval_metrics(y_test, tp)
        lgb_rows.append({**p, "iter": m.best_iteration_, "val_ll": vm["log_loss"], "test_ll": tm["log_loss"], "test_auc": tm["roc_auc"]})
        if vm["log_loss"] < best_lgb[0]:
            best_lgb = (vm["log_loss"], m, p, (vp, tp))
    print(pd.DataFrame(lgb_rows).sort_values("val_ll").to_string(index=False))

    print("\n=== STAGE 4B: XGBOOST SWEEP ===")
    xgb_grid = [
        dict(max_depth=5, min_child_weight=50, colsample_bytree=0.8, reg_lambda=5.0),
        dict(max_depth=5, min_child_weight=150, colsample_bytree=0.7, reg_lambda=15.0),
        dict(max_depth=6, min_child_weight=80, colsample_bytree=0.8, reg_lambda=5.0),
        dict(max_depth=6, min_child_weight=200, colsample_bytree=0.7, reg_lambda=20.0),
        dict(max_depth=7, min_child_weight=150, colsample_bytree=0.7, reg_lambda=15.0),
        dict(max_depth=8, min_child_weight=250, colsample_bytree=0.65, reg_lambda=25.0),
    ]
    best_xgb = (999.0, None, None, None)
    xgb_rows = []
    for p in xgb_grid:
        m = fit_xgb(X_fit_cat, y_fit, X_val_cat, y_val, p, sample_weight=win_sw)
        vp = m.predict_proba(X_val_cat)[:, 1]
        tp = m.predict_proba(X_test_cat)[:, 1]
        vm, tm = eval_metrics(y_val, vp), eval_metrics(y_test, tp)
        xgb_rows.append({**p, "iter": m.best_iteration, "val_ll": vm["log_loss"], "test_ll": tm["log_loss"], "test_auc": tm["roc_auc"]})
        if vm["log_loss"] < best_xgb[0]:
            best_xgb = (vm["log_loss"], m, p, (vp, tp))
    print(pd.DataFrame(xgb_rows).sort_values("val_ll").to_string(index=False))

    print("\n=== STAGE 4C: CATBOOST SWEEP ===")
    cb_grid = [
        dict(depth=5, l2_leaf_reg=5.0, random_strength=1.0),
        dict(depth=6, l2_leaf_reg=5.0, random_strength=1.0),
        dict(depth=7, l2_leaf_reg=10.0, random_strength=1.5),
        dict(depth=8, l2_leaf_reg=15.0, random_strength=2.0),
    ]
    best_cb = (999.0, None, None, None)
    cb_rows = []
    for p in cb_grid:
        t0 = time.perf_counter()
        m = fit_cb(X_fit_str, y_fit, X_val_str, y_val, win_cat, p, sample_weight=win_sw)
        dt = time.perf_counter() - t0
        vp = m.predict_proba(X_val_str)[:, 1]
        tp = m.predict_proba(X_test_str)[:, 1]
        vm, tm = eval_metrics(y_val, vp), eval_metrics(y_test, tp)
        cb_rows.append({**p, "iter": m.get_best_iteration(), "sec": round(dt, 1), "val_ll": vm["log_loss"], "test_ll": tm["log_loss"], "test_auc": tm["roc_auc"]})
        if vm["log_loss"] < best_cb[0]:
            best_cb = (vm["log_loss"], m, p, (vp, tp))
    print(pd.DataFrame(cb_rows).sort_values("val_ll").to_string(index=False))

    # --- STAGE 5: Weighted Ensemble Blend ---
    print("\n=== STAGE 5: WEIGHTED ENSEMBLE BLEND (CB + XGB + LGB) ===")
    v_cb, t_cb = best_cb[3]
    v_xgb, t_xgb = best_xgb[3]
    v_lgb, t_lgb = best_lgb[3]

    best_w = (1.0, 0.0, 0.0)
    best_ens_val_ll = 999.0
    for w_cb_i in range(0, 21):
        w_cb = w_cb_i / 20.0
        for w_xgb_i in range(0, 21 - w_cb_i):
            w_xgb = w_xgb_i / 20.0
            w_lgb = 1.0 - w_cb - w_xgb
            blend_v = w_cb * v_cb + w_xgb * v_xgb + w_lgb * v_lgb
            ll = log_loss(y_val, np.clip(blend_v, 1e-6, 1.0 - 1e-6))
            if ll < best_ens_val_ll:
                best_ens_val_ll = ll
                best_w = (round(w_cb, 2), round(w_xgb, 2), round(w_lgb, 2))

    w_cb, w_xgb, w_lgb = best_w
    v_ens = w_cb * v_cb + w_xgb * v_xgb + w_lgb * v_lgb
    t_ens = w_cb * t_cb + w_xgb * t_xgb + w_lgb * t_lgb

    comp = pd.DataFrame([
        {"model": "CatBoost (tuned)", **eval_metrics(y_test, t_cb)},
        {"model": "XGBoost (tuned)", **eval_metrics(y_test, t_xgb)},
        {"model": "LightGBM (tuned)", **eval_metrics(y_test, t_lgb)},
        {"model": f"Ensemble ({w_cb}/{w_xgb}/{w_lgb})", **eval_metrics(y_test, t_ens)},
    ]).sort_values("log_loss")
    print(f"Bobot optimal (berdasarkan val_ll): CB={w_cb}, XGB={w_xgb}, LGB={w_lgb}")
    print(comp.to_string(index=False))

    # --- STAGE 6: Kalibrasi Comparison ---
    print("\n=== STAGE 6: KALIBRASI (RAW vs GLOBAL vs PER-SHOT-VALUE) ===")
    best_cal, cal_rep = evaluate_calibration_modes(
        y_val, v_ens, df_val["shot_value"].to_numpy(), val_groups,
        y_test, t_ens, df_test["shot_value"].to_numpy(),
    )
    for k, v in cal_rep.items():
        print(f"  {k:22s} | Val OOF LL={v['val_oof']['log_loss']:.6f} ECE={v['val_oof']['ece_15']:.5f} | Test LL={v['test']['log_loss']:.6f} ECE={v['test']['ece_15']:.5f} Bias={v['test']['bias_pp']:+.3f}pp")
    print(f"--> Kalibrasi terpilih (val_oof): {best_cal.upper()}")

    # --- STAGE 7: Slice Check, Importance, Player & Team Sanity ---
    eval_df = df_test[["player_id", "player_name", "team_id", "opponent_team_id", "shot_zone", "shot_value", "shot_made", "actual_points"]].copy()
    eval_df["xfg_prob"] = t_ens
    eval_df["xp"] = eval_df["xfg_prob"] * eval_df["shot_value"]
    eval_df["points_added"] = eval_df["actual_points"] - eval_df["xp"]

    print("\n=== SLICE CHECK PER shot_zone (ENSEMBLE RAW, 2025-26 NON-HEAVE) ===")
    zs = eval_df.groupby("shot_zone").agg(fga=("shot_made", "count"), actual=("shot_made", "mean"), pred=("xfg_prob", "mean"))
    zs["bias_pp"] = ((zs["actual"] - zs["pred"]) * 100).round(2)
    zs["actual"] = (zs["actual"] * 100).round(2)
    zs["pred"] = (zs["pred"] * 100).round(2)
    print(zs.sort_values("fga", ascending=False).to_string())

    print("\n=== TOP 15 FEATURE IMPORTANCE (CatBoost Tuned) ===")
    imp = pd.DataFrame({
        "feature": win_cols,
        "importance": best_cb[1].get_feature_importance(),
    }).sort_values("importance", ascending=False)
    print(imp.head(15).round(2).to_string(index=False))

    # Player sanity (min 500 FGA, urutkan by pts_added)
    ps = eval_df.groupby(["player_id", "player_name"], as_index=False).agg(
        fga=("shot_made", "count"), actual_fg=("shot_made", "mean"),
        mean_xfg=("xfg_prob", "mean"), avg_xp=("xp", "mean"), pts_added=("points_added", "sum"),
    )
    ps = ps[ps["fga"] >= 500].copy()
    ps["delta_pp"] = ((ps["actual_fg"] - ps["mean_xfg"]) * 100).round(2)
    ps["actual_fg"] = (ps["actual_fg"] * 100).round(2)
    ps["mean_xfg"] = (ps["mean_xfg"] * 100).round(2)
    ps["avg_xp"] = ps["avg_xp"].round(3)
    ps["pts_added"] = ps["pts_added"].round(1)
    pcols = ["player_name", "fga", "actual_fg", "mean_xfg", "delta_pp", "avg_xp", "pts_added"]
    print("\n=== TOP 10 SHOT MAKERS 2025-26 (min 500 FGA, by pts_added) ===")
    print(ps.sort_values("pts_added", ascending=False)[pcols].head(10).to_string(index=False))
    print("\n=== BOTTOM 10 SHOT MAKERS 2025-26 (min 500 FGA, by pts_added) ===")
    print(ps.sort_values("pts_added", ascending=True)[pcols].head(10).to_string(index=False))

    # Team Offense & Defense preview
    from nba_api.stats.static import teams
    id_to_abbr = {int(t["id"]): t["abbreviation"] for t in teams.get_teams()}
    to = eval_df.groupby("team_id").agg(fga=("shot_made", "count"), off_xp=("xp", "mean"), off_actual_pts=("actual_points", "mean"), off_pts_added=("points_added", "sum"))
    td = eval_df.groupby("opponent_team_id").agg(def_xp_allowed=("xp", "mean"), def_actual_allowed=("actual_points", "mean"), def_pts_saved=("points_added", lambda s: -s.sum()))
    tm_tbl = to.join(td).reset_index()
    tm_tbl["team"] = tm_tbl["team_id"].map(id_to_abbr)
    tm_tbl["net_xp_diff"] = (tm_tbl["off_xp"] - tm_tbl["def_xp_allowed"]).round(3)
    tm_tbl["off_xp"] = tm_tbl["off_xp"].round(3)
    tm_tbl["def_xp_allowed"] = tm_tbl["def_xp_allowed"].round(3)
    tm_tbl["off_pts_added"] = tm_tbl["off_pts_added"].round(1)
    tm_tbl["def_pts_saved"] = tm_tbl["def_pts_saved"].round(1)
    print("\n=== TOP 8 & BOTTOM 5 TIM BY SHOT QUALITY NET (off_xp - def_xp_allowed, 2025-26) ===")
    tcols = ["team", "fga", "off_xp", "def_xp_allowed", "net_xp_diff", "off_pts_added", "def_pts_saved"]
    t_sorted = tm_tbl.sort_values("net_xp_diff", ascending=False)
    print(t_sorted[tcols].head(8).to_string(index=False))
    print("...")
    print(t_sorted[tcols].tail(5).to_string(index=False))

    plot_spatial_residuals(df_test, t_ens)
    plot_calibration(y_test, {"catboost": t_cb, "xgboost": t_xgb, "lightgbm": t_lgb, "ensemble": t_ens})

    summary = {
        "has_home": has_home,
        "best_feature_set": best_fe_name,
        "win_num_cols": win_num,
        "win_cat_cols": win_cat,
        "best_halflife_days": best_hl_raw,
        "best_params": {
            "lightgbm": best_lgb[2],
            "xgboost": best_xgb[2],
            "catboost": best_cb[2],
        },
        "ensemble_weights": {"catboost": w_cb, "xgboost": w_xgb, "lightgbm": w_lgb},
        "test_comparison": comp.to_dict(orient="records"),
        "calibration_report": cal_rep,
        "selected_calibration": best_cal,
    }
    (OUT_MODEL_DIR / "phase3b_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\n[SAVE] Ringkasan eksperimen tersimpan di {OUT_MODEL_DIR / 'phase3b_summary.json'}")


if __name__ == "__main__":
    main()