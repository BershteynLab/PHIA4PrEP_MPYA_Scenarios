#!/bin/bash
# Download (retrieve) results for an ALREADY-RUN suite without re-running sims.
#
# Replace SUITE_ID below with the suite id printed when the suite was created
# (format: <suite-name>_<YYYY_MM_DD_HH_MM_SS>_<microseconds>). Use a partition
# and memory appropriate for your cluster's download node.

#SBATCH --job-name=nyanza_dl
#SBATCH --output=logs/download_%x_%j.out
#SBATCH --error=logs/download_%x_%j.err
#SBATCH --time=4:00:00
#SBATCH --mem-per-cpu=32G
#SBATCH --partition=cpu_dev

set -euo pipefail

# PROJECT_DIR defaults to the repo root (parent of this script's directory).
PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$PROJECT_DIR"
mkdir -p logs

# Activate your dtk-tools environment (adjust VENV to your own).
VENV="${VENV:-$HOME/environments/dtk-tools-p36}"
if [ -f "$VENV/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "$VENV/bin/activate"
fi
export PYTHONPATH="$VENV/lib/python3.6/site-packages:${PYTHONPATH:-}"

# ---- EDIT THIS: suite id of the run to download ----------------------------
SUITE_ID="REPLACE_WITH_YOUR_SUITE_ID"

python run_scenarios.py \
    -c optim_script.py \
    --resample-method provided \
    --samples resampled_parameter_sets.csv \
    --output-dir "all_sensitivity" \
    --table scenarios/scenarios_partners.csv \
    --nsamples 250 \
    --suite-name 202406_Nyanza_PHIA4PrEP \
    -id "$SUITE_ID"
