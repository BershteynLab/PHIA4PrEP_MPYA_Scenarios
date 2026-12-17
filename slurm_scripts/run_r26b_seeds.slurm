#!/bin/bash
# Launcher for the REMAINING 125 calibration seeds (the complement of
# resampled_parameter_sets_125.csv within the 250-set) for the seven R2-6
# three-arm (80/90/100%) sensitivity scenarios.
#
# The first batch (output_r26_* / output_2026_12_04_*) used
# resampled_parameter_sets_125.csv = 125 of the paper's 250 parameter sets.
# This submits the other 125 (resampled_parameter_sets_125b.csv) into
# parallel output dirs output_r26b_<key>, so the two batches can be pooled
# back to the full 250-seed grid for the target/incidence analyses.
#
# Keyed on parameterization_id (NOT run_number -- the 250-set contains two
# duplicated run_numbers, 29951 and 21062, so run_number is not unique).
# 'provided' resampling keeps parameterization_id from the CSV, so downloaded
# filenames (ReportHIVByAgeAndGender_TPI####_REP#####.csv) never collide
# between the two batches.
#
# Submits one run_scenario_one.slurm orchestrator per scenario, all at once
# (same pattern as the 12-04 batch, which ran 5 in parallel without trouble).
#
# Usage:
#   bash slurm_scripts/run_r26b_seeds.slurm            # submit
#   DRY_RUN=1 bash slurm_scripts/run_r26b_seeds.slurm  # print only
#   RUNS_OVERRIDE="scenarios_r26_eff_high.csv" bash ... # subset

set -euo pipefail

# PROJECT_DIR defaults to the repo root (parent of this script's directory).
PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
RUN_SCRIPT="$PROJECT_DIR/slurm_scripts/run_scenario_one.slurm"
PARAM_SETS="${PARAM_SETS:-resampled_parameter_sets_125b.csv}"
DRY_RUN="${DRY_RUN:-0}"
SUITE_NAME="${SUITE_NAME:-202406_Nyanza_PHIA4PrEP_b}"

cd "$PROJECT_DIR"

# table | output-dir  (key must match the scenario keys used in reviewer_analyses)
RUNS_DEFAULT="
scenarios_r26_eff_high.csv|output_r26b_eff_high
scenarios_r26_eff_low.csv|output_r26b_eff_low
scenarios_r26_align_high.csv|output_r26b_align_high
scenarios_r26_align_low.csv|output_r26b_align_low
scenarios_r26_disc_6mo.csv|output_r26b_disc_6mo
scenarios_r26_scale_fast.csv|output_r26b_scale_fast
scenarios_r26_scale_slow.csv|output_r26b_scale_slow
"
RUNS="${RUNS_OVERRIDE:-$RUNS_DEFAULT}"

# sanity: the complement file must exist, have 125 rows, and be disjoint
if [ ! -f "$PARAM_SETS" ]; then
    echo "ERROR: parameter set file '$PARAM_SETS' not found" >&2
    exit 1
fi
n_ps=$(($(wc -l < "$PARAM_SETS") - 1))
echo "parameter sets : $PARAM_SETS ($n_ps rows)"
if [ "$n_ps" -ne 125 ]; then
    echo "ERROR: expected 125 complement rows, found $n_ps" >&2
    exit 1
fi

echo "=== submitting $(echo "$RUNS" | grep -c '|') runs (all parallel) ==="
submitted=0
while IFS='|' read -r table outdir; do
    [ -z "${table:-}" ] && continue
    if [ ! -f "$table" ]; then
        echo "ERROR: scenario table '$table' not found" >&2
        exit 1
    fi
    if [ -e "$outdir" ]; then
        echo "ERROR: output dir '$outdir' already exists -- refusing to overwrite" >&2
        exit 1
    fi
    if [ "$DRY_RUN" = "1" ]; then
        echo "[dry-run] sbatch SCENARIO_TABLE=$table OUTPUT_DIR=$outdir PARAM_SETS=$PARAM_SETS"
        continue
    fi
    out=$(sbatch --export=ALL,SCENARIO_TABLE="$table",OUTPUT_DIR="$outdir",PARAM_SETS="$PARAM_SETS",DO_GIT=0,SUITE_NAME="$SUITE_NAME" \
                 "$RUN_SCRIPT")
    jobid=$(echo "$out" | grep -oE '[0-9]+$')
    [ -z "$jobid" ] && { echo "ERROR: could not parse job id from: $out" >&2; exit 1; }
    echo "submitted $table -> $outdir (job $jobid)"
    submitted=$((submitted + 1))
done <<< "$RUNS"

echo "=== $submitted jobs submitted. Monitor: squeue -u \$USER ==="
