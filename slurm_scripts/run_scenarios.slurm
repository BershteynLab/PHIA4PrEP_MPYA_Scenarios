#!/bin/bash
# Generic single-scenario-table run on a SLURM cluster.
#
# Submits one orchestrator job that runs run_scenarios.py over a scenario
# table (one experiment per row), submits the sim task arrays, waits for
# completion, and downloads the report CSVs into OUTPUT_DIR.
#
# Usage:
#   mkdir -p logs
#   sbatch --export=ALL,SCENARIO_TABLE=scenarios/scenarios_slow.csv slurm_scripts/run_scenarios.slurm
#
# Override defaults with:
#   sbatch --export=ALL,SCENARIO_TABLE=...,OUTPUT_DIR=...,SUITE_NAME=...,NSAMPLES=... \
#          slurm_scripts/run_scenarios.slurm

#SBATCH --job-name=nyanza_scen
# Log paths are relative to the submission directory (run `mkdir -p logs` first).
#SBATCH --output=logs/run_scenarios_%x_%j.out
#SBATCH --error=logs/run_scenarios_%x_%j.err
# Use a partition/time limit appropriate for your cluster. The orchestrator
# waits for all sim arrays to finish before downloading, so give it enough time.
#SBATCH --time=7-00:00:00
#SBATCH --mem-per-cpu=8G
#SBATCH --cpus-per-task=1
#SBATCH --partition=cpu_long

set -euo pipefail

# ---- parameters (override with --export=ALL,VAR=value) ---------------------
# PROJECT_DIR defaults to the repo root (parent of this script's directory).
PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
SCENARIO_TABLE="${SCENARIO_TABLE:-scenarios/scenarios_slow.csv}"
SUITE_NAME="${SUITE_NAME:-202406_Nyanza_PHIA4PrEP}"
NSAMPLES="${NSAMPLES:-250}"
PARAM_SETS="${PARAM_SETS:-resampled_parameter_sets.csv}"
CONFIG="${CONFIG:-optim_script.py}"

cd "$PROJECT_DIR"
mkdir -p logs

# ---- activate the dtk-tools venv (sbatch jobs don't source ~/.bashrc) ------
# Point VENV at your own environment that has dtk-tools / calibtools / hiv.
VENV="${VENV:-$HOME/environments/dtk-tools-p36}"
if [ -f "$VENV/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "$VENV/bin/activate"
fi
export PYTHONPATH="$VENV/lib/python3.6/site-packages:${PYTHONPATH:-}"
echo "python = $(which python) ($(python --version 2>&1))"

datestr=$(date +%Y_%m_%d_%H_%M)
OUTPUT_DIR="${OUTPUT_DIR:-output_$datestr}"
echo "=== $(date) ==="
echo "SCENARIO_TABLE = $SCENARIO_TABLE"
echo "OUTPUT_DIR     = $OUTPUT_DIR"
echo "SUITE_NAME     = $SUITE_NAME"

python run_scenarios.py \
    -c "$CONFIG" \
    --resample-method provided \
    --samples "$PARAM_SETS" \
    --output-dir "$OUTPUT_DIR" \
    --table "$SCENARIO_TABLE" \
    --nsamples "$NSAMPLES" \
    --suite-name "$SUITE_NAME"

echo "=== $(date) DONE: $OUTPUT_DIR ==="
