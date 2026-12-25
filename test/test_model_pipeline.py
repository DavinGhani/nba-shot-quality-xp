import numpy as np
import pandas as pd
import pytest

from src.features import FINAL_FEATURE_COLS, build_all_features
from src.inference import FACTOR_GROUPS, ShotQualityEngine


@pytest.fixture(scope="module")
def engine():
    return ShotQualityEngine()


def test_factor_groups_cover_all_43_features():
    grouped_cols = [c for cols in FACTOR_GROUPS.values() for c in cols]
    assert len(grouped_cols) == len(set(grouped_cols)), "Ada fitur duplikat di FACTOR_GROUPS"
    assert set(grouped_cols) == set(FINAL_FEATURE_COLS), "FACTOR_GROUPS tidak mencakup tepat 43 fitur"


def test_live_vs_stats_zero_action_skew(engine):
    l_raw = pd.read_csv("data/sample/live_shots_0022600426.csv")
    s_raw = pd.read_csv("data/sample/stats_shots_0022600426.csv")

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

    lf = engine.score_dataframe(build_all_features(l_df))
    sf = engine.score_dataframe(build_all_features(s_df))
    m = lf.merge(sf, on="event_id", suffixes=("_live", "_stats"))
    assert len(m) == 200
    assert (m["action_key_live"] == m["action_key_stats"]).all()
    assert (m["is_jump_live"] == m["is_jump_stats"]).all()

    # Kecualikan event 427 (revisi koordinat scorekeeper) & penerus prev_fga_dist_ft-nya
    clean = m[(m["event_id"] != 427) & (m["prev_fga_dist_ft_live"] == m["prev_fga_dist_ft_stats"])]
    assert np.max(np.abs(clean["xfg_prob_live"] - clean["xfg_prob_stats"])) < 1e-9


def test_shap_additivity_and_bounds(engine):
    df = pd.read_parquet("data/processed/historical_shots.parquet")
    sample = df[(df["season"] == "2025-26") & (df["is_heave_excluded"] == 0)].head(10).reset_index(drop=True)
    scored = engine.score_dataframe(sample)

    assert scored["xfg_prob"].between(0.01, 0.99).all()
    for i in range(5):
        exp = engine.explain_shot(sample.iloc[[i]])
        grp_sum = sum(g["impact_pp"] for g in exp["grouped_factors"])
        assert abs(grp_sum - exp["total_delta_pp"]) <= 0.1  # toleransi pembulatan 2 desimal
        assert abs((exp["baseline_pct"] + exp["total_delta_pp"]) - exp["xfg_pct"]) <= 0.05