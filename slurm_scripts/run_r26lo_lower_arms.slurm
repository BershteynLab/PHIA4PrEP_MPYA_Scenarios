#!/bin/bash
# Lower-coverage arms (50/60/70%) for the four scenarios whose target was only a
# one-sided UPPER bound at 80/90/100% (all arms already achieved the goal).
# Adding lower coverages extends each true-CTL band downward so the LOESS
# crossing falls INSIDE the observed range -> point estimate instead of bound.
#
#   eff_high   (k~0.17) -> ~8.5-11.9% CTL   (target was <=13.6%)
#   scale_slow (k~0.12) -> ~6.0-8.4%  CTL   (target was <=9.6%)
#   align_high (k~0.20) -> ~10.2-14.2% CTL  (target was <=16.3%)
#   align_low  (k~0.30) -> ~15.1-21.1% CTL  (target was <=24.1%)
#
# Uses the SAME 125 seeds as batch A (resampled_parameter_sets_125.csv) so the
# new arms pair seed-for-seed with the existing output_r26_* / output_2026_12_04_*
# 80/90/100% arms. Output dirs output_r26lo_<key> are kept separate; the
# analysis script pools them with the existing arms by (TPI,REP).
#
# Usage:
#   bash slurm_scripts/run_r26lo_lower_arms.slurm
#   DRY_RUN=1 bash slurm_scripts/run_r26lo_lower_arms.slurm

set -euo pipefail

# PROJECT_DIR defaults to the repo root (parent of this script's directory).
PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
RUN_SCRIPT="$PROJECT_DIR/slurm_scripts/run_scenario_one.slurm"
PARAM_SETS="${PARAM_SETS:-resampled_parameter_sets_125.csv}"
DRY_RUN="${DRY_RUN:-0}"
SUITE_NAME="${SUITE_NAME:-202406_Nyanza_PHIA4PrEP_lo}"

cd "$PROJECT_DIR"

# table | output-dir
RUNS_DEFAULT="
scenarios_r26lo_eff_high.csv|output_r26lo_eff_high
scenarios_r26lo_scale_slow.csv|output_r26lo_scale_slow
scenarios_r26lo_align_high.csv|output_r26lo_align_high
scenarios_r26lo_align_low.csv|output_r26lo_align_low
"
RUNS="${RUNS_OVERRIDE:-$RUNS_DEFAULT}"

if [ ! -f "$PARAM_SETS" ]; then
    echo "ERROR: parameter set file '$PARAM_SETS' not found" >&2
    exit 1
fi
echo "parameter sets : $PARAM_SETS ($(($(wc -l < "$PARAM_SETS") - 1)) rows)"

echo "=== submitting $(echo "$RUNS" | grep -c '|') lower-arm runs (parallel) ==="
submitted=0
while IFS='|' read -r table outdir; do
    [ -z "${table:-}" ] && continue
    [ -f "$table" ] || { echo "ERROR: table '$table' not found" >&2; exit 1; }
    [ -e "$outdir" ] && { echo "ERROR: output dir '$outdir' exists" >&2; exit 1; }
    if [ "$DRY_RUN" = "1" ]; then
        echo "[dry-run] sbatch SCENARIO_TABLE=$table OUTPUT_DIR=$outdir PARAM_SETS=$PARAM_SETS"
        continue
    fi
    out=$(sbatch --export=ALL,SCENARIO_TABLE="$table",OUTPUT_DIR="$outdir",PARAM_SETS="$PARAM_SETS",DO_GIT=0,SUITE_NAME="$SUITE_NAME" \
                 "$RUN_SCRIPT")
    jobid=$(echo "$out" | grep -oE '[0-9]+$')
    [ -z "$jobid" ] && { echo "ERROR: no job id from: $out" >&2; exit 1; }
    echo "submitted $table -> $outdir (job $jobid)"
    submitted=$((submitted + 1))
done <<< "$RUNS"
echo "=== $submitted jobs submitted. Monitor: squeue -u \$USER ==="
