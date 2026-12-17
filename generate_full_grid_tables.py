#!/usr/bin/env python
"""
Generate per-campaign FULL-coverage-grid scenario tables for the sensitivity
analyses that currently only have 40p/90p (alignment x2, efficacy x2, 6mo
persistence). One campaign per file so each run_scenarios.slurm invocation
submits a single 11-row table (11 x 250 = 2750 jobs) instead of overflowing
the per-user queue limit.

Grid matches the main analysis: 5,10,20,...,100% (PrEP_NNp, Values [0.0, f, f]).
"""
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(ROOT, "scenarios")
GRID = [5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]

# campaign json stem -> output table filename
CAMPAIGNS = {
    "campaign_Nyanza_PrEP_202301_mult_parters_higher_adherence": "scenarios_full_higher_adherence.csv",
    "campaign_Nyanza_PrEP_202301_mult_parters_lower_adherence": "scenarios_full_lower_adherence.csv",
    "campaign_Nyanza_PrEP_202301_eff_uncertainty_high": "scenarios_full_eff_high.csv",
    "campaign_Nyanza_PrEP_202301_eff_uncertainty_low": "scenarios_full_eff_low.csv",
    "campaign_Nyanza_PrEP_202301_6mo_disc": "scenarios_full_6mo_disc.csv",
}

HEADER = "Scenario,Campaign,Values__KP__PrEP_Scale_4_Values"


# Exact string forms used by the existing scenario tables (5% -> 0.05, 100% -> 1.0).
FRAC = {
    5: "0.05", 10: "0.1", 20: "0.2", 30: "0.3", 40: "0.4", 50: "0.5",
    60: "0.6", 70: "0.7", 80: "0.8", 90: "0.9", 100: "1.0",
}


def fmt(cov):
    fs = FRAC[cov]
    return f'"[0.0, {fs}, {fs}]"'


for stem, fname in CAMPAIGNS.items():
    lines = [HEADER]
    for cov in GRID:
        lines.append(f"PrEP_{cov}p,{stem}.json,{fmt(cov)}")
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, fname)
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"wrote scenarios/{fname}  ({len(GRID)} rows, campaign {stem})")
