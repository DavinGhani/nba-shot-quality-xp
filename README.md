# COURT·XP — NBA Shot Quality & Expected Points (xP) Explorer

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-000000?logo=next.js&logoColor=white)
![Models](https://img.shields.io/badge/Ensemble-CatBoost%20%2B%20LightGBM-EA580C)
![Tests](https://img.shields.io/badge/pytest-15%2F15%20passed-059669)
![Cost](https://img.shields.io/badge/Infrastructure-%240%2Fmonth-1D4ED8)
[![Live Demo](https://img.shields.io/badge/Live%20App-Cloudflare%20Workers-F38020?logo=cloudflare&logoColor=white)](https://nba-shot-quality-xp.davinghani-portofolio.workers.dev/)
[![Live API](https://img.shields.io/badge/Live%20API-Railway%20FastAPI-0B0D0E?logo=railway&logoColor=white)](https://nba-shot-quality-api-production.up.railway.app/docs)

> **Live Web App:** https://nba-shot-quality-xp.davinghani-portofolio.workers.dev/  
> **Live API Swagger Docs:** https://nba-shot-quality-api-production.up.railway.app/docs

An end-to-end Machine Learning & Sports Analytics platform covering **4 NBA Regular Seasons (`2023–24` to `2026–27`, `736,319` scored shots)** that separates **Shot Selection** (`xFG%`, `Avg xP`) from **Shot Making** (`Actual FG% − xFG%`, `Points Added`), explains every single shot via **on-demand 4-factor SHAP attribution**, and auto-updates daily from NBA Live CDN at **\$0/month**.

---

## 1. Business Problem & Analytical Thesis

Traditional **FG%** rewards shot proximity over shooting skill: a rim-running center taking dunks looks dramatically more efficient than a guard hitting tough pull-up threes. **COURT·XP** models every attempt's baseline make probability using a calibrated, player-agnostic ML ensemble so analysts can isolate two distinct skills:

| Dimension | Core Metrics | What It Measures |
| :--- | :--- | :--- |
| **Shot Selection** | **`xFG%`**, **`Avg xP`** (`xFG% × 2 or 3`) | Quality and expected point value of looks created by a player or offensive system |
| **Shot Making** | **`Shot Making Δ (pp)`** (`FG% − xFG%`), **`Points Added`** (`Σ(Actual Pts − xP)`) | Execution skill above or below an average NBA shooter taking the exact same looks |
| **Team Profile** | **`Offense Avg xP`**, **`Defense xP Allowed`**, **`Net xP Diff`**, **`Shot Diet`** | Tactical court-zone distribution vs. league average on both ends of the floor |

---

## 2. Hybrid Decoupled Architecture (\$0/Month)

Because `stats.nba.com` aggressively blocks cloud datacenter IPs, historical training data and live daily updates are decoupled cleanly:

```mermaid
flowchart LR
    subgraph Historical["Offline Historical Store (2023–26 · 3 Seasons)"]
        S["nba_api.stats<br/>ShotChartDetail (Local)"] --> F1["src/features.py<br/>43 Canonical Features"]
        F1 --> M["models/production/<br/>50% CatBoost + 50% LightGBM (2.9 MB)"]
        M --> HP["historical_scored.parquet<br/>657,387 shots · 19.9 MB ZSTD"]
    end

    subgraph Daily["Daily Auto-Update (GitHub Actions · 14:30 WIB / 07:30 UTC)"]
        L["nba_api.live (cdn.nba.com)<br/>ScoreBoard + Schedule + PlayByPlay"] --> ETL["scripts/fetch_daily_live.py<br/>Idempotent UPSERT + Graceful Exit"]
        ETL --> F1
        ETL --> DB["data/processed/nba_shots.db<br/>2026-27 Live SQLite · 29.9 MB"]
    end

    subgraph Serving["Serving Layer ($0/Month Free Tier)"]
        HP -. "Auto-materialized<br/>local SQLite cache" .-> API["FastAPI Backend (src/api/main.py)<br/>Singleton ShotQualityEngine + On-Demand SHAP"]
        DB --> API
        API --> WEB["Next.js 15 + Tailwind + Framer Motion (web/)<br/>Maple Hardwood Court · 30-Team Logo Quadrant · Glossary (?)"]
    end
```

**Why this hybrid storage pattern stays under GitHub's 100 MB file limit:**
- `data/processed/nba_shots.db` (`29.9 MB`) holds ONLY live `2026–27` shots so daily GitHub Actions commits stay lean.
- `data/processed/historical_scored.parquet` (`19.9 MB`, ZSTD compressed) stores all 3 historical seasons (`657,387` shots). At FastAPI startup (`lifespan`), it auto-materializes an indexed local SQLite cache (`data/processed/.historical_cache.db`, gitignored) so queries across all 4 seasons execute in `< 25 ms`.

---

## 3. Feature Engineering (43 Canonical Features) & Live/Stats Parity

One single production entry point `build_all_features(df)` in [`src/features.py`](src/features.py) drives both training and daily inference (100% player-agnostic, zero data leakage):

| Feature Group | Count | Signals Engineered |
| :--- | :---: | :--- |
| **1. Location & Distance** | 9 | `loc_x`, `loc_y`, `abs_x`, recomputed `dist_ft` ($\sqrt{x^2+y^2}/10$), `shot_angle_deg`, `abs_angle_deg`, `shot_value`, deterministic `shot_zone` (`99.991%` match to NBA `SHOT_ZONE_BASIC`), `is_heave` |
| **2. Shot Type & Mechanics** | 18 | Canonical `shot_family`, normalized `action_key` (including `"bank jump" -> "bank"`), `action_mod_count`, and 15 multi-hot modifiers (`driving`, `running`, `cutting`, `alley_oop`, `putback_tip`, `reverse`, `bank`, `floating`, `hook`, `step_back`, `pullup`, `fadeaway`, `turnaround`, `finger_roll`, `jump`) |
| **3. Causal Pre-Shot Game Flow** | 11 | Strictly past-only FGA sequence inside the same period (computed *before* heave filtering): `is_first_shot_period`, `sec_since_prev_fga`, `same_team_prev_fga`, `prev_fga_made`, `prev_fga_dist_ft`, `prev_fga_is_3pt`, `is_putback_window`, `is_oreb_reset`, `is_fastbreak_after_miss`, `is_early_after_make`, `is_late_after_fga` |
| **4. Clock & Clutch** | 5 | `period_capped`, floored `seconds_rem_period` (exact Live/Stats alignment), `is_overtime`, `is_clutch_2m` (Q4/OT ≤ 2 min), `is_buzzer_3s` |

### Train/Serve Parity Audit (`Live CDN` vs `ShotChartDetail`)
Tested on real `2026–27` game `0022600426` (`200` shots) in [`test/test_model_pipeline.py`](test/test_model_pipeline.py):
- `actionNumber == GAME_EVENT_ID`: **`200 / 200`** exact match (`dFGA = 0`, `dFGM = 0`)
- `action_key`, `shot_family`, `shot_zone`, `is_jump`, `sec_since_prev_fga`: **`200 / 200`** exact match
- Ensemble `xFG%` delta: **`< 1e-9`** across all shots outside 1 post-game scorekeeper coordinate revision (`event 427`).

---

## 4. Modeling Benchmark & Production Results (Phase 3)

Model selection used **4-Fold Chronological Block CV** on `2023–25` (`436,959` clean shots) and a full **Out-of-Time Test** on `2025–26` (`219,089` clean shots):

| Evaluation Split / Model | Log-Loss ↓ | Brier Score ↓ | ROC-AUC ↑ | ECE (15 bins) ↓ | Calibration Bias |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Baseline (`2025–26` Out-of-Time) | `0.638184` | — | `0.660610` | — | — |
| **Final Ensemble 50% CatBoost + 50% LightGBM (`raw`) — 4-Fold CV (`2023–25`)** | **`0.635775`** | **`0.223596`** | **`0.662623`** | **`0.001233`** | **`-0.001 pp`** |
| **Final Ensemble 50% CatBoost + 50% LightGBM (`raw`) — Out-of-Time (`2025–26`)** | **`0.634731`** (`-0.003453`) | **`0.223051`** | **`0.666807`** (`+0.006197`) | **`0.006806`** | **`-0.046 pp`** |

- **Why Raw Probabilities (No Post-Hoc Calibrator):** 4-Fold Block CV demonstrated that raw ensemble probabilities beat both `global_sigmoid` and `by_shot_value_sigmoid` calibration while preserving sub-`0.05 pp` bias.
- **Spatial Residual Stability:** Bin-level residual correlation between `2023–25 OOF` and `2025–26 Test` is **`r = +0.016`**, confirming zero leftover spatial court bias.
- **Sign-Flip-Free SHAP Attribution (`src/inference.py`):** Log-odds SHAP values are converted to percentage points (`pp`) **per model first** before 50/50 averaging (eliminating Jensen's inequality sign-flip), yielding exact additive attribution across 4 intuitive basketball groups.
- **Production Artifacts (`models/production/`):** Refit on all 3 full seasons (`656,048` clean shots) — `xfg_catboost.cbm` + `xfg_lightgbm.txt` (`~2.9 MB` total).

### Diagnostic Visuals

| Calibration Curve (`2025–26` Test) | Spatial Residual Stability (`r = +0.016`) | Global SHAP Feature Impact |
| :---: | :---: | :---: |
| ![Calibration Curve](reports/figures/calibration_phase3b.png) | ![Spatial Residual Hexbin](reports/figures/spatial_residual_hexbin.png) | ![SHAP Summary](reports/figures/shap_summary_final.png) |

---

## 5. Honest Limitations & Business Guardrails

1. **No Spatial Player-Tracking (Closest Defender Distance):** Public NBA APIs do not include closest-defender distance or player sprint speed. Consequently, **Team Defense (`xP Allowed`)** explicitly measures *forced shot-diet quality* (shot locations, shot mechanics, and game-flow context conceded), **not** hand-contest tightness. This disclaimer is surfaced directly in the Team Analytics UI and Glossary.
2. **Quarter-End Heave Exclusion (`is_heave_excluded`):** Following NBA's `2025–26` heave recording rule change (where missed quarter-end heaves stopped consistently registering as individual FGA), shots matching `shot_zone == 'Backcourt'` OR `(dist_ft >= 36.0 & seconds_rem_period <= 3.0)` are flagged `is_heave_excluded = 1` and excluded from training, KPIs, and leaderboards by default (with an opt-in **`Include Heaves`** toggle across the UI).
3. **Daily H+1 Batch Cadence:** Updates run automatically once per day at **14:30 WIB (`07:30 UTC`)** via GitHub Actions after games reach `Final` status — not sub-second live play-by-play.

---

## 6. Web Application Highlights (`web/`)

Built with **Next.js 15 (App Router)**, **TypeScript**, **Tailwind CSS v4**, and **Framer Motion** under a warm light editorial **NBA Maple Hardwood** visual system (live specimen at `/brand`):

- **Player Explorer (`/`):** Orderly **`1. Season → 2. Team → 3. Player`** selection, NBA player headshots + official franchise logos, date/quarter/zone/shot-type filters, **`Clutch ≤2m (Q4/OT)`** & **`Include Heaves`** toggles, shareable URL state, 5 KPI cards, precision **Maple Hardwood Half-Court SVG** (`x ∈ [-250, 250]`, `y ∈ [-47.5, 422.5]`, **Scatter** & **Hexbin** modes), click-to-SHAP **4-Factor Waterfall Panel** (with Raw Top-8/15 feature accordion), and clickable Zone Splits table.
- **Head-to-Head Compare (`/head-to-head`):** Independent **`Season → Team → Player`** selectors on both sides (supporting cross-season comparisons like `2023–24` vs `2026–27`), Tale-of-the-Tape KPI matrix, synchronized twin Maple Hardwood courts, shared click-to-SHAP panel, and zone-by-zone splits.
- **Team Analytics (`/teams`):** **30-Team Logo Quadrant** (`Offense Avg xP` vs inverted `Defense xP Allowed`, collision-aware logo layout with exact anchor dots + collapsible sortable 30-Team Table), `Offense` / `Defense Allowed` toggle, animated **Shot Diet vs. League Avg** bars, collective Team Shot Map with contextual badges, and Roster Drill-Down.
- **Leaderboards (`/leaderboards`):** Full Season vs. Latest Game Day scope, Team filter, live search, `Min FGA` slider + presets, sortable columns, and click-through directly to Player Explorer.
- **2-Layer Progressive Glossary:** Press **`?`** (or click **`Glossary`** in the navbar) for a searchable slide-over drawer without leaving your chart, plus hover micro-tooltips on KPI and table headers.

---

## 7. Local Quickstart & Testing

### Prerequisites
- Python 3.11 (Conda environment `nba_xp_env` recommended)
- Node.js 20+ (`npm`)

### 1. Backend API (FastAPI)
```bash
conda activate nba_xp_env
pip install -r requirements.txt

# Start FastAPI server (auto-loads singleton ShotQualityEngine + 4-season hybrid store)
uvicorn src.api.main:app --host 127.0.0.1 --port 8000
# Interactive Swagger docs -> http://127.0.0.1:8000/docs
```

### 2. Frontend Web App (Next.js)
```bash
cd web
cp .env.example .env.local   # NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
npm ci
npm run dev                  # -> http://localhost:3000
```

### 3. Manual ETL Update / Backfill (`2026–27`, Live CDN Only)
```bash
# Daily incremental update (idempotent, exits 0 with status=no_new_games on off-days)
python scripts/fetch_daily_live.py

# Resumable full 2026-27 season backfill
python scripts/fetch_daily_live.py --backfill
```

### 4. Automated Verification Suite
```bash
# Backend, ML feature/parity/SHAP, ETL idempotency, and 4-season API tests (14 tests)
python -m pytest -v

# Frontend TypeScript, ESLint, and production build
cd web && npm run typecheck && npm run lint && npm run build
```

---

## 8. \$0/Month Production Deployment Guide

| Component | Recommended Free Host | Configuration File | Required Env Vars |
| :--- | :--- | :--- | :--- |
| **Daily ETL Cron** | GitHub Actions (`30 7 * * *` UTC / 14:30 WIB) | [`.github/workflows/daily_update.yml`](.github/workflows/daily_update.yml) | Built-in `GITHUB_TOKEN` (`contents: write`) |
| **CI Pipeline** | GitHub Actions (`push` / `pull_request`) | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | None |
| **Backend API** | **Railway** (Docker, Singapore edge `sin1`, runtime RAM ~278 MB, live at `https://nba-shot-quality-api-production.up.railway.app`) — also auto-published to GHCR (`ghcr.io/davinghani/nba-shot-quality-api:latest`) | [`Dockerfile`](Dockerfile), [`.github/workflows/publish_docker.yml`](.github/workflows/publish_docker.yml) | Zero secrets needed; pre-built SQLite cache in Docker; CORS allows `*.workers.dev` automatically |
| **Frontend Web** | **Cloudflare Workers Static Assets** (Unlimited Free Static Bandwidth · Root Directory: `web`, live at `https://nba-shot-quality-xp.davinghani-portofolio.workers.dev/`) | [`web/wrangler.jsonc`](web/wrangler.jsonc), [`web/next.config.ts`](web/next.config.ts) (`output: "export"`) | Build Variable `NEXT_PUBLIC_API_BASE_URL=https://nba-shot-quality-api-production.up.railway.app` (Build: `npm run build`, Deploy: `npx wrangler deploy`) |

---

## 9. Repository Structure

```text
nba_shot_quality/
├── .github/workflows/
│   ├── ci.yml                              # Automated pytest + Next.js typecheck/lint/build
│   └── daily_update.yml                    # Daily 14:30 WIB Live CDN ETL & auto-commit
├── data/processed/
│   ├── historical_scored.parquet           # 2023–26 scored shots (657,387 rows · 19.9 MB ZSTD)
│   └── nba_shots.db                        # 2026–27 live SQLite DB (452 games · 29.9 MB)
├── models/production/                      # Frozen v1.0 ensemble artifacts (2.9 MB)
├── reports/figures/                        # Calibration, spatial residual & SHAP diagnostics
├── scripts/
│   ├── fetch_daily_live.py                 # Idempotent Live CDN ETL & resumable backfill
│   ├── build_historical_scored.py          # Generates compressed 2023–26 scored Parquet
│   └── phase1..3_*.py                      # Historical collection, CV tuning & refit scripts
├── src/
│   ├── features.py                         # 43 canonical player-agnostic features
│   ├── inference.py                        # ShotQualityEngine (50/50 ensemble + SHAP 4 groups)
│   ├── db.py                               # SQLite schema, indexes, WAL upsert & historical cache
│   └── api/                                # FastAPI app, Pydantic v2 schemas & SQLite queries
├── test/
│   ├── test_model_pipeline.py              # Feature coverage, Live vs Stats parity & SHAP bounds
│   └── test_etl_and_api.py                 # SQLite, ETL idempotency, FastAPI & multi-season tests
├── web/                                    # Next.js 15 App Router + TypeScript + Tailwind + Framer Motion (wrangler.jsonc)
├── Dockerfile & render.yaml                # $0/month backend deployment configs
└── requirements.txt & pytest.ini           # Python runtime & test configuration
```
