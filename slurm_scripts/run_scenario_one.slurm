#!/bin/bash
# One sensitivity-analysis run: a SINGLE campaign over the FULL coverage grid
# (11 rows -> 11 x 250 = 2750 sim tasks). Designed to be chained via
# --dependency=afterok:<prev> by cascade_full_grids.slurm so that only one
# analysis is ever in the queue at a time (avoids the per-user job limit).
#
# The orchestrator runs on cpu_long (28-day limit) so it can submit, wait for
# all 250-task arrays to finish, and auto-download -- the earlier slow run got
# stranded precisely because it ran on cpu_short (12h) and was killed before
# its download step completed. The 250-task sim arrays themselves go to the
# partition set in simtools.ini (cpu_short).
#
# Usage (normally called by the cascade launcher, not directly):
#   SCENARIO_TABLE=scenarios/scenarios_full_eff_high.csv sbatch run_scenario_one.slurm
#
# sbatch --export=ALL,SCENARIO_TABLE=scenarios/scenarios_full_eff_high.csv run_scenario_one.slurm

#SBATCH --job-name=nyanza_full_grid
# NOTE: log paths are relative to the submission directory; run `mkdir -p logs`
# first (see README). Adjust --partition / --time to your cluster's names+limits.
#SBATCH --output=logs/run_full_grid_%x_%j.out
#SBATCH --error=logs/run_full_grid_%x_%j.err
#SBATCH --time=7-00:00:00
#SBATCH --mem-per-cpu=8G
#SBATCH --cpus-per-task=1
#SBATCH --partition=cpu_long

set -euo pipefail

# ---- parameters (override with --export=ALL,VAR=value) ---------------------
# PROJECT_DIR defaults to the repo root (parent of this script's directory).
PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
SCENARIO_TABLE="${SCENARIO_TABLE:?SCENARIO_TABLE must be set (e.g. scenarios/scenarios_full_eff_high.csv)}"
SUITE_NAME="${SUITE_NAME:-202406_Nyanza_PHIA4PrEP}"
NSAMPLES="${NSAMPLES:-250}"
PARAM_SETS="${PARAM_SETS:-resampled_parameter_sets.csv}"
CONFIG="${CONFIG:-optim_script.py}"
DO_GIT="${DO_GIT:-1}"   # set DO_GIT=0 to skip git commit/tag (e.g. for a test)

cd "$PROJECT_DIR"
mkdir -p logs

# ---- activate the dtk-tools venv (sbatch jobs don't source ~/.bashrc) ------
VENV="${VENV:-$HOME/environments/dtk-tools-p36}"
if [ -f "$VENV/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "$VENV/bin/activate"
fi
export PYTHONPATH="$VENV/lib/python3.6/site-packages:${PYTHONPATH:-}"
echo "python = $(which python) ($(python --version 2>&1))"

# ---- git tag (matches output-dir name; skipped when DO_GIT=0 or no repo) ----
datestr=$(date +%Y_%m_%d_%H_%M)
if [ "$DO_GIT" = "1" ]; then
    git add -u 2>/dev/null || true
    git commit -m "auto commit for full-grid run $datestr ($SCENARIO_TABLE)" || true
    git tag "$datestr" || true
fi

OUTPUT_DIR="${OUTPUT_DIR:-output_$datestr}"
echo "=== $(date) ==="
echo "SCENARIO_TABLE = $SCENARIO_TABLE"
echo "OUTPUT_DIR     = $OUTPUT_DIR"
echo "SUITE_NAME     = $SUITE_NAME"
echo "rows in table  = $(($(awk 'END{print NR}' "$SCENARIO_TABLE") - 1))"

# ---- run (submits 250-task arrays per row, throttled internally; auto-downloads)
python run_scenarios.py \
    -c "$CONFIG" \
    --resample-method provided \
    --samples "$PARAM_SETS" \
    --output-dir "$OUTPUT_DIR" \
    --table "$SCENARIO_TABLE" \
    --nsamples "$NSAMPLES" \
    --suite-name "$SUITE_NAME"

echo "=== $(date) DONE: $OUTPUT_DIR ==="
