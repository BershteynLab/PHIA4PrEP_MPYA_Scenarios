#!/bin/bash
# Cascade launcher: submits the full-grid sensitivity runs as a dependency
# chain so only ONE analysis (2750 sim tasks) is ever in the queue at a time,
# avoiding the per-user job limit. Each run is submitted with
#   --dependency=afterok:<previous job id>
# so it only starts once the previous run has SUCCEEDED (and downloaded).
#
# This script itself does NOT run simulations -- it just submits the chain and
# exits. Each chained job is a run_scenario_one.slurm orchestrator (cpu_long)
# that submits its own 250-task arrays, waits, and auto-downloads.
#
# Usage:
#   bash slurm_scripts/cascade_full_grids.slurm
#   DRY_RUN=1 bash slurm_scripts/cascade_full_grids.slurm   # print only
#
# To run a subset, edit RUNS below or export RUNS="a.csv b.csv".

set -euo pipefail

# PROJECT_DIR defaults to the repo root (parent of this script's directory).
PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
RUN_SCRIPT="$PROJECT_DIR/slurm_scripts/run_scenario_one.slurm"
DRY_RUN="${DRY_RUN:-0}"

# The five analyses that currently only have 40p/90p and need a full grid.
# Order = execution order. Edit to reorder or subset.
RUNS_DEFAULT="scenarios/scenarios_full_higher_adherence.csv \
scenarios/scenarios_full_lower_adherence.csv \
scenarios/scenarios_full_eff_high.csv \
scenarios/scenarios_full_eff_low.csv \
scenarios/scenarios_full_6mo_disc.csv"
RUNS="${RUNS:-$RUNS_DEFAULT}"

cd "$PROJECT_DIR"

prev_job=""
echo "=== Cascade: $(echo "$RUNS" | wc -w) runs, chained via afterok ==="

for table in $RUNS; do
    if [ ! -f "$table" ]; then
        echo "ERROR: scenario table '$table' not found in $PROJECT_DIR" >&2
        exit 1
    fi

    dep_arg=()
    if [ -n "$prev_job" ]; then
        dep_arg=(--dependency="afterok:${prev_job}")
    fi

    if [ "$DRY_RUN" = "1" ]; then
        echo "[dry-run] sbatch ${dep_arg[*]} --export=ALL,SCENARIO_TABLE=$table $RUN_SCRIPT"
        prev_job="<jobid>"
        continue
    fi

    if [ -n "$prev_job" ]; then
        out=$(sbatch --dependency="afterok:${prev_job}" \
                     --export=ALL,SCENARIO_TABLE="$table" \
                     "$RUN_SCRIPT")
    else
        out=$(sbatch --export=ALL,SCENARIO_TABLE="$table" "$RUN_SCRIPT")
    fi

    # sbatch prints: "Submitted batch job 12345"
    jobid=$(echo "$out" | grep -oE '[0-9]+$')
    if [ -z "$jobid" ]; then
        echo "ERROR: could not parse job id from: $out" >&2
        exit 1
    fi
    echo "submitted $table -> job $jobid (afterok:${prev_job:-none})"
    prev_job="$jobid"
done

echo "=== chain complete. Monitor with: squeue -u \$USER ==="
