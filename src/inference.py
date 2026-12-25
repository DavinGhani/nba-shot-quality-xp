import json
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
import shap
from catboost import CatBoostClassifier

from src.features import FINAL_CAT_COLS, FINAL_FEATURE_COLS

FACTOR_GROUPS: dict[str, list[str]] = {
    "Lokasi & Jarak": [
        "loc_x", "loc_y", "abs_x", "dist_ft", "shot_angle_deg",
        "abs_angle_deg", "shot_value", "shot_zone", "is_heave",
    ],
    "Jenis & Gerakan Tembakan": [
        "action_key", "shot_family", "action_mod_count",
        "is_driving", "is_running", "is_cutting", "is_alley_oop",
        "is_putback_tip", "is_reverse", "is_bank", "is_floating",
        "is_hook", "is_step_back", "is_pullup", "is_fadeaway",
        "is_turnaround", "is_finger_roll", "is_jump",
    ],
    "Alur Permainan & Transisi": [
        "is_first_shot_period", "sec_since_prev_fga", "same_team_prev_fga",
        "prev_fga_made", "prev_fga_dist_ft", "prev_fga_is_3pt",
        "is_putback_window", "is_oreb_reset", "is_fastbreak_after_miss",
        "is_early_after_make", "is_late_after_fga",
    ],
    "Situasi Waktu & Clutch": [
        "period_capped", "seconds_rem_period", "is_overtime",
        "is_clutch_2m", "is_buzzer_3s",
    ],
}


def _sigmoid(z: float) -> float:
    return float(1.0 / (1.0 + np.exp(-z)))


def _model_shap_to_pp(sv: np.ndarray, base_logit: float, pred_prob: float) -> tuple[float, np.ndarray]:
    """
    Konversi SHAP log-odds satu model ke percentage points (pp) secara aman.
    Bebas pembagian nol dan bebas sign-flip karena sigmoid monotonik ketat.
    """
    p_base = _sigmoid(base_logit)
    delta_z = float(sv.sum())
    if abs(delta_z) > 1e-6:
        scale = (pred_prob - p_base) / delta_z
    else:
        scale = p_base * (1.0 - p_base)
    return p_base, sv * scale * 100.0


def _resolve_artifact_path(raw_path: str, manifest_path: Path) -> str:
    """Normalisasi path artefak agar kompatibel lintas OS (Windows & Linux CI)."""
    normalized = Path(raw_path.replace("\\", "/"))
    if normalized.exists():
        return str(normalized)
    candidate = manifest_path.parent / normalized.name
    return str(candidate)


class ShotQualityEngine:
    """Wrapper produksi untuk inferensi ensemble (50% CatBoost + 50% LightGBM) dan SHAP."""

    def __init__(self, manifest_path: str | Path = "models/production/model_manifest.json") -> None:
        self.manifest_path = Path(manifest_path)
        self.manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.weights = self.manifest["ensemble_weights"]
        self.rare_keep = set(self.manifest["rare_action_keys_keep"])
        self.cat_categories = self.manifest["cat_categories"]

        self.cb_model = CatBoostClassifier()
        self.cb_model.load_model(
            _resolve_artifact_path(self.manifest["artifacts"]["catboost"], self.manifest_path)
        )
        self.lgb_booster = lgb.Booster(
            model_file=_resolve_artifact_path(self.manifest["artifacts"]["lightgbm"], self.manifest_path)
        )

        # Lazy init agar cold-start batch pipeline tetap ringan
        self._exp_cb: shap.TreeExplainer | None = None
        self._exp_lgb: shap.TreeExplainer | None = None

    def _prepare_X(self, df: pd.DataFrame, as_category: bool) -> pd.DataFrame:
        X = df[FINAL_FEATURE_COLS].copy()
        X["action_key"] = np.where(X["action_key"].isin(self.rare_keep), X["action_key"], "other")
        for c in FINAL_CAT_COLS:
            if as_category:
                X[c] = pd.Categorical(X[c].astype(str), categories=self.cat_categories[c])
            else:
                X[c] = X[c].astype(str)
        return X

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        X_cb = self._prepare_X(df, as_category=False)
        X_lgb = self._prepare_X(df, as_category=True)
        p_cb = self.cb_model.predict_proba(X_cb)[:, 1]
        p_lgb = self.lgb_booster.predict(X_lgb)
        p = self.weights["catboost"] * p_cb + self.weights["lightgbm"] * p_lgb
        return np.clip(p, 1e-6, 1.0 - 1e-6)

    def score_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Tambahkan kolom xfg_prob, xp, dan points_added ke DataFrame berfitur lengkap."""
        out = df.copy()
        out["xfg_prob"] = self.predict_proba(out)
        out["xp"] = out["xfg_prob"] * out["shot_value"].astype(float)
        if "actual_points" in out.columns:
            out["points_added"] = out["actual_points"].astype(float) - out["xp"]
        elif "shot_made" in out.columns:
            out["actual_points"] = out["shot_made"].astype(int) * out["shot_value"].astype(int)
            out["points_added"] = out["actual_points"].astype(float) - out["xp"]
        return out

    def _ensure_explainers(self) -> None:
        if self._exp_cb is None:
            self._exp_cb = shap.TreeExplainer(self.cb_model)
        if self._exp_lgb is None:
            self._exp_lgb = shap.TreeExplainer(self.lgb_booster)

    def explain_shot(self, row_df: pd.DataFrame, top_n: int = 8) -> dict[str, Any]:
        """
        Jelaskan 1 tembakan (DataFrame 1 baris) dalam satuan percentage points (pp).
        Mengembalikan ringkasan faktor basket (4 grup) + top fitur mentah.
        """
        if len(row_df) != 1:
            raise ValueError("explain_shot mengharapkan DataFrame tepat 1 baris.")
        self._ensure_explainers()

        X_cb = self._prepare_X(row_df, as_category=False)
        X_lgb = self._prepare_X(row_df, as_category=True)
        p_cb = float(self.cb_model.predict_proba(X_cb)[0, 1])
        p_lgb = float(self.lgb_booster.predict(X_lgb)[0])
        w_cb, w_lgb = float(self.weights["catboost"]), float(self.weights["lightgbm"])
        p_ens = float(np.clip(w_cb * p_cb + w_lgb * p_lgb, 1e-6, 1.0 - 1e-6))

        sv_cb = np.asarray(self._exp_cb.shap_values(X_cb)).reshape(-1)
        base_cb = float(np.asarray(self._exp_cb.expected_value).reshape(-1)[-1])

        sv_lgb_raw = self._exp_lgb.shap_values(X_lgb)
        if isinstance(sv_lgb_raw, list):
            sv_lgb_raw = sv_lgb_raw[1]
        sv_lgb = np.asarray(sv_lgb_raw).reshape(-1)
        base_lgb = float(np.asarray(self._exp_lgb.expected_value).reshape(-1)[-1])

        p_base_cb, contrib_cb = _model_shap_to_pp(sv_cb, base_cb, p_cb)
        p_base_lgb, contrib_lgb = _model_shap_to_pp(sv_lgb, base_lgb, p_lgb)

        p_base_ens = w_cb * p_base_cb + w_lgb * p_base_lgb
        contrib_ens = w_cb * contrib_cb + w_lgb * contrib_lgb
        by_feat = dict(zip(FINAL_FEATURE_COLS, contrib_ens))

        grouped = []
        for grp_name, cols in FACTOR_GROUPS.items():
            val = float(sum(by_feat[c] for c in cols))
            grouped.append({"factor": grp_name, "impact_pp": round(val, 2)})
        grouped.sort(key=lambda d: abs(d["impact_pp"]), reverse=True)

        raw_sorted = sorted(by_feat.items(), key=lambda kv: abs(kv[1]), reverse=True)[:top_n]
        top_features = [
            {"feature": k, "value": str(X_cb[k].iloc[0]), "impact_pp": round(float(v), 2)}
            for k, v in raw_sorted
        ]

        return {
            "baseline_pct": round(p_base_ens * 100.0, 2),
            "xfg_pct": round(p_ens * 100.0, 2),
            "total_delta_pp": round((p_ens - p_base_ens) * 100.0, 2),
            "grouped_factors": grouped,
            "top_features": top_features,
        }