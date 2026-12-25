---
title: COURT-XP NBA Shot Quality API
emoji: 🏀
colorFrom: yellow
colorTo: red
sdk: docker
app_port: 7860
short_description: FastAPI backend for NBA Shot Quality & xP Explorer (CatBoost + LightGBM + SHAP)
pinned: false
---

# COURT·XP — NBA Shot Quality & Expected Points (xP) API

Production **FastAPI** backend serving the **COURT·XP NBA Shot Quality & Expected Points (xP) Explorer** across 4 NBA Regular Seasons (`2023–24` to `2026–27`, `736,319+` scored shots).

## Highlights
- **Frozen Production Ensemble (`v1.0`):** 50% CatBoost + 50% LightGBM trained on **43 canonical player-agnostic features** (`2025–26` Out-of-Time `Log-Loss 0.634731`, `ROC-AUC 0.666807`).
- **On-Demand 4-Factor SHAP:** Explains any shot across *Location & Distance*, *Shot Type & Mechanics*, *Game Flow*, and *Clock & Clutch* with sign-flip-free probability attribution (`pp`).
- **Automated Daily Updates:** Synced automatically from GitHub Actions (`daily_update.yml` at 14:30 WIB / 07:30 UTC) using official NBA Live CDN (`cdn.nba.com`).

## Key Endpoints
- `GET /` — Service status
- `GET /health` — Health & model readiness probe
- `GET /docs` — Interactive OpenAPI / Swagger UI
- `GET /api/meta` — Available seasons, last update timestamp (WIB/UTC), player & team catalog
- `GET /api/players/{player_id}/shots` — Player shot coordinates, KPIs, and zone splits
- `GET /api/shots/{shot_id}/explain` — On-demand 4-factor SHAP waterfall + raw features
- `GET /api/leaderboards` — League-wide & latest game day leaderboards
- `GET /api/teams/summary` — 30-team Offense vs. Defense `xP` quadrant summary
- `GET /api/teams/{team_id}/detail` — Team shot diet vs. league average, shot map & roster breakdown

Source repository: https://github.com/DavinGhani/nba-shot-quality-xp
