export type GlossaryCategory = "metrics" | "model" | "zones";

export interface GlossaryEntry {
  key: string;
  term: string;
  shortLabel?: string;
  category: GlossaryCategory;
  formula?: string;
  shortTip: string;
  detail: string;
  example?: string;
}

export const GLOSSARY_ENTRIES: GlossaryEntry[] = [
  // CORE METRICS
  {
    key: "fga",
    term: "FGA / FGM",
    category: "metrics",
    shortTip: "Field Goal Attempts / Made (excludes free throws & heaves by default).",
    detail: "Total field goal attempts and makes taken from the floor. Free throws are excluded.",
    example: "466 FGA · 236 FGM = 50.6% FG%",
  },
  {
    key: "actual_fg",
    term: "Actual FG%",
    category: "metrics",
    formula: "FGM / FGA × 100",
    shortTip: "Observed shooting percentage on attempts in the selected sample.",
    detail: "Raw field goal percentage made by the player or team without adjusting for shot difficulty.",
  },
  {
    key: "xfg",
    term: "Expected xFG%",
    category: "metrics",
    formula: "P̂(Make | 43 features)",
    shortTip: "Model-predicted make probability based on shot location, type, flow & clock (Shot Selection).",
    detail:
      "Average make probability predicted by our calibrated CatBoost + LightGBM ensemble. Measures Shot Selection quality — higher xFG% means easier looks created.",
    example: "Rim dunk ≈ 85% xFG · Contested pull-up 3 ≈ 33% xFG",
  },
  {
    key: "delta_pp",
    term: "Shot Making Δ (pp)",
    category: "metrics",
    formula: "Actual FG% − xFG%",
    shortTip: "Execution above or below league expectation in percentage points (Shot Making).",
    detail:
      "Percentage-point gap between actual makes and model expectation. Positive values indicate tough shot-making skill above an average NBA shooter taking the exact same looks.",
    example: "50.6% FG% − 43.6% xFG% = +7.0 pp",
  },
  {
    key: "avg_xp",
    term: "Avg xP",
    category: "metrics",
    formula: "xFG% × (2 or 3)",
    shortTip: "Expected Points per attempt — combines make probability with 2PT/3PT value.",
    detail:
      "Expected points yielded per field goal attempt. A 38% corner 3 (1.140 xP) is more valuable than a 44% mid-range jumper (0.880 xP).",
    example: "38.0% × 3 pts = 1.140 xP",
  },
  {
    key: "points_added",
    term: "Points Added",
    category: "metrics",
    formula: "Σ (Actual Pts − xP)",
    shortTip: "Cumulative points scored above/below model expectation (rewards volume + efficiency).",
    detail:
      "Total extra points contributed through shot making over the selected sample. Default leaderboard ranking metric because it balances efficiency with real volume.",
    example: "+82.4 Pts Added across 466 FGA",
  },
  {
    key: "off_xp",
    term: "Offense Avg xP",
    category: "metrics",
    formula: "Mean xP on team FGA",
    shortTip: "Average expected points per shot created by a team's offensive system.",
    detail:
      "Measures how valuable a team's offensive shot diet is (rim looks, corner 3s, transition) regardless of whether shots happened to fall.",
  },
  {
    key: "def_xp",
    term: "Defense xP Allowed",
    category: "metrics",
    formula: "Mean xP on opponent FGA",
    shortTip: "Expected points per shot conceded — lower is better (forced shot diet, no defender tracking).",
    detail:
      "Quality of shot locations, shot types, and transition looks a defense allows opponents to attempt. Lower values indicate stronger shot-diet suppression. Public NBA CDN does not include closest-defender distance.",
  },
  {
    key: "net_xp",
    term: "Net xP Diff",
    category: "metrics",
    formula: "Off Avg xP − Def xP Allowed",
    shortTip: "Team shot-quality margin per attempt (positive = better looks created than allowed).",
    detail:
      "Net expected-point advantage per shot between a team's offense and defense shot diet.",
    example: "1.135 Off − 1.090 Def = +0.0455 Net xP",
  },
  {
    key: "pts_saved",
    term: "Defense Pts Saved",
    category: "metrics",
    formula: "−Σ (Opp Actual Pts − Opp xP)",
    shortTip: "Points opponents missed below expected against this team (positive = defense saved points).",
    detail:
      "Cumulative points prevented because opponents shot below their expected value against this team.",
  },
  {
    key: "shot_diet",
    term: "Shot Diet",
    category: "metrics",
    formula: "Zone FGA / Total FGA",
    shortTip: "Share of attempts by court zone compared against the NBA league average.",
    detail:
      "Tactical fingerprint of where a team attacks or forces opponents to shoot, compared directly with the league-wide share in each zone.",
  },

  // MODEL & SHAP
  {
    key: "shap_base",
    term: "League Base & SHAP Shift",
    category: "model",
    formula: "League Base + Σ Factor Δ = xFG%",
    shortTip: "Additive decomposition from league baseline probability to a single shot's xFG%.",
    detail:
      "Every shot starts at the ensemble's league baseline (~48.3%) and shifts up or down in percentage points (pp) across 4 additive basketball factor groups.",
  },
  {
    key: "shap_4factors",
    term: "4-Factor Attribution",
    category: "model",
    shortTip: "Location & Distance · Shot Type & Mechanics · Game Flow & Transition · Clock & Clutch.",
    detail:
      "All 43 canonical features are grouped into four intuitive basketball drivers: (1) court coordinates & distance, (2) shot mechanics (dunk, floater, step-back, pull-up), (3) causal pre-shot sequence (putback, OREB reset, fastbreak), and (4) quarter & clutch clock.",
  },
  {
    key: "heave",
    term: "Heave Excluded",
    category: "model",
    formula: "Backcourt OR (≥36 ft & ≤3s)",
    shortTip: "Desperation quarter-end heaves excluded by default to prevent leaderboard noise.",
    detail:
      "Shots taken from the backcourt or ≥36 ft with ≤3 seconds left in a period. Excluded from KPIs and leaderboards by default due to NBA's 2025-26 heave recording rule change; toggle 'Heaves' anytime to include them.",
  },
  {
    key: "clutch",
    term: "Clutch (≤2m Q4/OT)",
    category: "model",
    formula: "Period ≥ 4 & Clock ≤ 2:00",
    shortTip: "Shots attempted inside the final 2 minutes of the 4th quarter or any overtime period.",
    detail:
      "High-leverage late-game attempts during the final 120 seconds of regulation (Q4) or overtime.",
  },

  // COURT ZONES
  {
    key: "zone_ra",
    term: "Restricted Area (RA)",
    category: "zones",
    formula: "2PT & dist < 4.0 ft",
    shortTip: "Inside the 4-ft arc right at the basket — highest-value 2PT zone.",
    detail: "Attempts inside the 4-foot restricted arc around the rim (dunks, layups, tips).",
  },
  {
    key: "zone_paint",
    term: "In The Paint (Non-RA)",
    category: "zones",
    formula: "2PT, |x| ≤ 8 ft, y ≤ 13.8 ft",
    shortTip: "Inside the painted lane outside the 4-ft restricted arc (floaters, hooks, short push shots).",
    detail: "Paint attempts between the restricted arc and the free-throw line.",
  },
  {
    key: "zone_mid",
    term: "Mid-Range",
    category: "zones",
    formula: "2PT outside the paint",
    shortTip: "All 2-point shots taken outside the painted key.",
    detail: "Pull-ups, fadeaways, and baseline jumpers inside the 3-point arc but outside the paint.",
  },
  {
    key: "zone_corner3",
    term: "Left / Right Corner 3",
    category: "zones",
    formula: "3PT & y ≤ 8.7 ft (22 ft)",
    shortTip: "Shortest 3-point distance (22 ft) along the sidelines — premium Shot Diet target.",
    detail: "Corner three-pointers at the shortest arc distance (22 ft vs. 23.75 ft above the break).",
  },
  {
    key: "zone_atb3",
    term: "Above the Break 3",
    category: "zones",
    formula: "3PT & y > 8.7 ft (23.75+ ft)",
    shortTip: "Wings, slots, and top-of-the-key 3-pointers beyond the curved arc.",
    detail: "All non-corner three-pointers taken along the 23.75-ft arc or deeper.",
  },
];

export const GLOSSARY_BY_KEY: Record<string, GlossaryEntry> = Object.fromEntries(
  GLOSSARY_ENTRIES.map((e) => [e.key, e]),
);
