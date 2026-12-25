import re
import numpy as np
import pandas as pd

FINAL_NUM_COLS = [
    "loc_x", "loc_y", "abs_x", "dist_ft", "shot_angle_deg", "abs_angle_deg",
    "shot_value", "period_capped", "seconds_rem_period",
    "is_driving", "is_running", "is_cutting", "is_alley_oop",
    "is_putback_tip", "is_reverse", "is_bank",
    "is_floating", "is_hook", "is_step_back", "is_pullup",
    "is_fadeaway", "is_turnaround", "is_finger_roll", "is_jump",
    "action_mod_count",
    "is_overtime", "is_clutch_2m", "is_buzzer_3s", "is_heave",
    # Causal pre-shot game-flow features (strictly past FGA in same period)
    "is_first_shot_period", "sec_since_prev_fga", "same_team_prev_fga",
    "prev_fga_made", "prev_fga_dist_ft", "prev_fga_is_3pt",
    "is_putback_window", "is_oreb_reset", "is_fastbreak_after_miss",
    "is_early_after_make", "is_late_after_fga",
]
FINAL_CAT_COLS = ["shot_family", "shot_zone", "action_key"]
FINAL_FEATURE_COLS = FINAL_NUM_COLS + FINAL_CAT_COLS


def clean_action_text(text: str) -> str:
    """Normalisasi lowercase, tanda hubung jadi spasi, dan seragamkan 'pullup'."""
    t = str(text or "").strip().lower()
    t = re.sub(r"[-_]+", " ", t)
    t = re.sub(r"\bpull\s+up\b", "pullup", t)
    t = re.sub(r"\bstep\s+back\b", "step back", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def clean_action_key(text: str) -> str:
    """
    Label aksi kanonik bebas mismatch antara ShotChartDetail (Stats) dan Live CDN.
    - Hapus akhiran 'shot'
    - Seragamkan 'bank jump' / 'jump bank' -> 'bank' (memperbaiki kasus fadeaway bank jump)
    """
    t = clean_action_text(text)
    t = re.sub(r"\s+shot$", "", t)
    if "bank" in t:
        t = re.sub(r"\bjump\b", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if t else "unknown"


def normalize_shot_family(text: str) -> str:
    """Petakan ACTION_TYPE (Stats) atau 'descriptor subType' (Live) ke kategori kanonik."""
    t = clean_action_text(text)
    if "dunk" in t:
        return "dunk"
    if "tip" in t or "putback" in t:
        return "tip_putback"
    if "layup" in t or "finger roll" in t:
        return "layup"
    if "hook" in t:
        return "hook"
    if "floating" in t or "floater" in t:
        return "floater"
    if "step back" in t or "stepback" in t:
        return "step_back"
    if "fadeaway" in t:
        return "fadeaway"
    if "turnaround" in t:
        return "turnaround"
    if "pullup" in t:
        return "pullup"
    return "jump_shot"


def add_common_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Hitung fitur geometris, multi-hot modifier, action_key, zona lapangan,
    dan flag heave. Wajib memiliki kolom:
    loc_x, loc_y, shot_value, period, seconds_rem_period, raw_action_text.
    """
    out = df.copy()
    x = out["loc_x"].astype(float)
    y = out["loc_y"].astype(float)

    # Gunakan floor detik agar Live CDN (float) & Stats (int) 100% identik
    out["seconds_rem_period"] = np.floor(out["seconds_rem_period"].astype(float))

    # 1. Geometri seragam
    out["dist_ft"] = np.hypot(x, y) / 10.0
    out["abs_x"] = np.abs(x)
    out["shot_angle_deg"] = np.degrees(np.arctan2(x, y))
    out["abs_angle_deg"] = np.abs(out["shot_angle_deg"])

    # 2. Normalisasi aksi tembakan (family + action_key + 15 modifier)
    cleaned = out["raw_action_text"].map(clean_action_text)
    out["shot_family"] = cleaned.map(normalize_shot_family)
    out["action_key"] = out["raw_action_text"].map(clean_action_key)

    out["is_driving"] = cleaned.str.contains(r"\bdriving\b").astype(int)
    out["is_running"] = cleaned.str.contains(r"\brunning\b").astype(int)
    out["is_cutting"] = cleaned.str.contains(r"\bcutting\b").astype(int)
    out["is_alley_oop"] = cleaned.str.contains(r"\balley oop\b").astype(int)
    out["is_putback_tip"] = cleaned.str.contains(r"\b(?:putback|tip)\b").astype(int)
    out["is_reverse"] = cleaned.str.contains(r"\breverse\b").astype(int)
    out["is_bank"] = cleaned.str.contains(r"\bbank\b").astype(int)
    out["is_floating"] = cleaned.str.contains(r"\b(?:floating|floater)\b").astype(int)
    out["is_hook"] = cleaned.str.contains(r"\bhook\b").astype(int)
    out["is_step_back"] = cleaned.str.contains(r"\b(?:step back|stepback)\b").astype(int)
    out["is_pullup"] = cleaned.str.contains(r"\bpullup\b").astype(int)
    out["is_fadeaway"] = cleaned.str.contains(r"\bfadeaway\b").astype(int)
    out["is_turnaround"] = cleaned.str.contains(r"\bturnaround\b").astype(int)
    out["is_finger_roll"] = cleaned.str.contains(r"\bfinger roll\b").astype(int)
    out["is_jump"] = out["action_key"].str.contains(r"\bjump\b").astype(int)

    mod_cols = [
        "is_driving", "is_running", "is_cutting", "is_alley_oop",
        "is_putback_tip", "is_reverse", "is_bank",
        "is_floating", "is_hook", "is_step_back", "is_pullup",
        "is_fadeaway", "is_turnaround", "is_finger_roll",
    ]
    out["action_mod_count"] = out[mod_cols].sum(axis=1).astype(int)

    # 3. Konteks waktu (aman dari data leakage)
    out["period_capped"] = out["period"].clip(upper=5)
    out["is_overtime"] = (out["period"] > 4).astype(int)
    out["is_clutch_2m"] = (
        (out["period"] >= 4) & (out["seconds_rem_period"] <= 120)
    ).astype(int)
    out["is_buzzer_3s"] = (out["seconds_rem_period"] <= 3).astype(int)
    out["is_heave"] = (out["dist_ft"] >= 40.0).astype(int)

    # 4. Zona lapangan deterministik (99.991% cocok dengan SHOT_ZONE_BASIC NBA)
    cond_backcourt = y >= 417.5
    cond_ra = (out["shot_value"] == 2) & ((x * x + y * y) < 1600.0)
    cond_paint = (out["shot_value"] == 2) & (out["abs_x"] <= 80.0) & (y <= 138.0)
    cond_corner_l = (out["shot_value"] == 3) & (y <= 87.0) & (x < 0)
    cond_corner_r = (out["shot_value"] == 3) & (y <= 87.0) & (x >= 0)
    cond_atb3 = out["shot_value"] == 3

    out["shot_zone"] = np.select(
        [cond_backcourt, cond_ra, cond_paint, cond_corner_l, cond_corner_r, cond_atb3],
        [
            "Backcourt",
            "Restricted Area",
            "In The Paint (Non-RA)",
            "Left Corner 3",
            "Right Corner 3",
            "Above the Break 3",
        ],
        default="Mid-Range",
    )

    # 5. Flag pengecualian heave (menangani perubahan aturan pencatatan heave 2025-26+)
    out["is_heave_excluded"] = (
        (out["shot_zone"] == "Backcourt")
        | ((out["dist_ft"] >= 36.0) & (out["seconds_rem_period"] <= 3.0))
    ).astype(int)
    return out


def add_game_flow_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Hitung fitur alur permainan kausal (hanya dari FGA sebelumnya di kuarter yang sama).
    WAJIB dipanggil sebelum memfilter is_heave_excluded agar urutan tembakan utuh.
    Membutuhkan: game_id, period, seconds_rem_period, event_id, team_id, shot_made, dist_ft, shot_value.
    """
    out = df.sort_values(
        ["game_id", "period", "seconds_rem_period", "event_id"],
        ascending=[True, True, False, True],
    ).reset_index(drop=True)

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

    out["is_putback_window"] = (
        (out["same_team_prev_fga"] == 1) & (out["prev_fga_made"] == 0) & (out["sec_since_prev_fga"] <= 3.0)
    ).astype(int)
    out["is_oreb_reset"] = (
        (out["same_team_prev_fga"] == 1)
        & (out["prev_fga_made"] == 0)
        & (out["sec_since_prev_fga"] > 3.0)
        & (out["sec_since_prev_fga"] <= 14.0)
    ).astype(int)
    out["is_fastbreak_after_miss"] = (
        (out["same_team_prev_fga"] == 0) & (out["prev_fga_made"] == 0) & (out["sec_since_prev_fga"] <= 7.0)
    ).astype(int)
    out["is_early_after_make"] = (
        (out["same_team_prev_fga"] == 0) & (out["prev_fga_made"] == 1) & (out["sec_since_prev_fga"] <= 7.0)
    ).astype(int)
    out["is_late_after_fga"] = (out["sec_since_prev_fga"] >= 20.0).astype(int)
    return out


def build_all_features(df: pd.DataFrame) -> pd.DataFrame:
    """Satu entry point produksi untuk training maupun daily inference."""
    return add_game_flow_features(add_common_features(df))