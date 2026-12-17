# Nyanza PHIA4PrEP — Scenario Simulation Run Repo

This repository contains the **configuration and run scripts** needed to reproduce
the PrEP scenario simulation results on a SLURM cluster. It includes the model
input/configuration JSONs, the calibrated parameter sets, the scenario definition
tables, and the Python/SLURM run scripts.

> **Note:** This repo does **not** include the downstream analysis code
> (plotting, LOESS target estimation, etc.) — only what is needed to *generate*
> the raw simulation outputs.

---

## 1. What's in this repo

```
.
├── run_scenarios.py                  # Main entry point: runs scenario sweeps on the cluster
├── optim_script.py                   # Calibration config module (defines templates, parameter
│                                     #   mapping, scenario_template_sets). Passed to
│                                     #   run_scenarios.py via -c; not run directly here.
├── generate_optimistic_pessimistic.py# Builds the composite optimistic/pessimistic campaign JSONs
├── generate_full_grid_tables.py      # Regenerates the full-coverage-grid scenario tables
├── simtools.ini                      # Cluster configuration (EDIT THIS — see §3)
├── post_channel_config.json          # Report-channel config (regenerated at runtime; included for reference)
│
├── InputFiles/
│   ├── Templates/                    # config.json, custom_reports.json, demographics overlays,
│   │   │                             #   and all campaign_*.json scenario campaign files
│   │   └── CampaignStorage/          # Historical baseline campaigns (not used by current runs)
│   └── Static/
│       └── Demographics.json         # Static demographic input (pointed to by simtools.ini input_root)
│
├── Data/
│   └── calibration_ingest_form_Nyanza.xlsm   # Parameter/reference definitions parsed by optim_script.py
│
├── composite_campaigns/              # Pre-built optimistic/pessimistic campaign JSONs + build manifest
│
├── resampled_parameter_sets.csv      # 250 calibrated parameter sets (primary seed set)
├── resampled_parameter_sets_125.csv  # First 125-seed batch
├── resampled_parameter_sets_125b.csv # Complementary 125-seed batch
├── paramsets_validate.csv            # Small validation seed set
│
├── scenarios*.csv                    # Scenario tables (one row = one experiment/coverage level)
│
└── slurm_scripts/
    ├── run_scenarios.slurm           # Generic single-table run (sbatch)
    ├── run_scenario_one.slurm        # One full-grid analysis (11 coverages), auto-downloads
    ├── cascade_full_grids.slurm      # Chains several full-grid runs via afterok dependencies
    ├── run_r26b_seeds.slurm          # Batch launcher for the 125b seed set (7 scenarios, parallel)
    ├── run_r26lo_lower_arms.slurm    # Batch launcher for lower-coverage arms (4 scenarios)
    └── download_scenarios.slurm      # Re-download results for an existing suite id
```

### How a run fits together

```
scenario table (CSV)  ──┐
                        ├──►  run_scenarios.py  ──►  simtools/SLURM sim task arrays
parameter sets (CSV)  ──┤         │                      │
                        │         │  uses config from    │  each task = 1 model run
optim_script.py  ───────┘         │  optim_script.py +   ▼
                                  │  simtools.ini     sim output dirs (sim_root)
                                  │                      │
                                  └── downloads report CSVs into --output-dir ◄──┘
```

* Each **scenario table row** defines one experiment (a campaign JSON + coverage
  values). Each experiment runs **N parameter sets** (default 250) → N simulations.
* The model executable and container are configured in `simtools.ini`.
* Results are downloaded as `ReportHIVByAgeAndGender_TPI####_REP#####.csv` files
  into the chosen `--output-dir`.

---

## 2. Prerequisites

You need the following on the cluster's **login/compute nodes**:

1. **Python 3.6 environment** with the Malaria/EMOD toolchain installed:
   - `dtk-tools` (DTKConfigBuilder, TemplateHelper, …)
   - `simtools` (SetupParser, ExperimentManager, slurm integration)
   - `calibtools` (CalibManager, ParameterSet)
   - `hiv` (HIVCalibSite, `add_post_channel_config_as_asset`, …)
   - plus `numpy`, `pandas`, `scipy`

   The run scripts assume this lives in a virtualenv you can `source`. Adjust
   the `VENV` variable in the SLURM scripts (or pre-activate it) to point at
   your environment.

2. **The model executable** (an EMOD/DTK build, e.g.
   `EradicationEmpirical_Distribution_2024_07_05`) and, if used, a
   **Singularity/Apptainer image** that can run it.

3. **SLURM** workload manager (`sbatch`, `squeue`, …) and a writable **scratch**
   directory for simulation working dirs.

---

## 3. Configure `simtools.ini` for your cluster

`simtools.ini` is the only file that knows about *your* machine. The block name
is `NYUCLUSTER` (referenced by `SetupParser.default_block` in the Python
scripts); edit the values inside it, or add your own block and pass
`-b <BLOCK>` to `run_scenarios.py`.

Set each of these:

| Key | What to set it to |
| --- | ----------------- |
| `sim_root` | Writable fast-scratch dir for sim working dirs, e.g. `/scratch/$USER/experiments` |
| `input_root` | **Absolute** path to this repo's `InputFiles/Static` directory |
| `singularity_command` | Your `singularity`/`apptainer` exec line, with your image path and the executable name. Remove/adjust if you run the model without a container. |
| `exe_path` | Absolute path to the model executable (used when not containerized) |
| `partition` | A partition on your cluster for the sim task arrays |
| `time_limit` | Per-sim wall-clock limit (`hrs:min:sec`) |
| `memory_per_cpu`, `cpu_per_task`, `nodes` | Per-sim resource request |
| `notification_email` | Your email |
| `account` | Your SLURM charge account, if your cluster requires one |

> `run_scenarios.py` reads `simtools.ini` from the **current working directory**,
> so always run from the repo root (the SLURM scripts `cd` there automatically).

---

## 4. Running scenarios

### 4.1 Quick single-table run

```bash
cd /path/to/this/repo
mkdir -p logs

# Edit partition/time in the script if needed, then:
sbatch --export=ALL,SCENARIO_TABLE=scenarios_slow.csv slurm_scripts/run_scenarios.slurm
```

Useful overridable variables (pass via `--export=ALL,VAR=value`):

| Variable | Default | Meaning |
| -------- | ------- | ------- |
| `SCENARIO_TABLE` | `scenarios_slow.csv` | The scenario table to run |
| `OUTPUT_DIR` | `output_<timestamp>` | Where downloaded report CSVs go |
| `SUITE_NAME` | `202406_Nyanza_PHIA4PrEP` | SLURM/simtools suite name |
| `NSAMPLES` | `250` | Number of parameter sets |
| `PARAM_SETS` | `resampled_parameter_sets.csv` | Parameter-set CSV |
| `CONFIG` | `optim_script.py` | Calibration config module |
| `VENV` | `$HOME/environments/dtk-tools-p36` | Python env to activate |
| `PROJECT_DIR` | repo root | Working directory |

### 4.2 Full-grid sensitivity run (one campaign × 11 coverages)

```bash
mkdir -p logs
sbatch --export=ALL,SCENARIO_TABLE=scenarios_full_eff_high.csv \
       slurm_scripts/run_scenario_one.slurm
```

This submits the sim arrays, waits for them to finish, and auto-downloads.

### 4.3 Cascade several full-grid runs (queue-friendly)

To avoid hitting a per-user job limit, chain runs so only one is in the queue at
a time:

```bash
DRY_RUN=1 bash slurm_scripts/cascade_full_grids.slurm   # preview
bash slurm_scripts/cascade_full_grids.slurm             # submit the chain
# subset/reorder:  RUNS="a.csv b.csv" bash slurm_scripts/cascade_full_grids.slurm
```

### 4.4 Batch launchers (multi-scenario, parallel)

```bash
DRY_RUN=1 bash slurm_scripts/run_r26b_seeds.slurm        # preview
bash slurm_scripts/run_r26b_seeds.slurm                  # 125b seeds × 7 scenarios
bash slurm_scripts/run_r26lo_lower_arms.slurm            # lower-coverage arms × 4 scenarios
```

### 4.5 Download results for an already-run suite

Edit `SUITE_ID` in `slurm_scripts/download_scenarios.slurm` (the id is printed
when the suite is created), then:

```bash
mkdir -p logs
sbatch slurm_scripts/download_scenarios.slurm
```

### 4.6 Run `run_scenarios.py` directly (no SLURM wrapper)

```bash
python run_scenarios.py \
    -c optim_script.py \
    --resample-method provided \
    --samples resampled_parameter_sets.csv \
    --output-dir output_manual \
    --table scenarios_slow.csv \
    --nsamples 250 \
    --suite-name my_suite
```

Add `--no-download` to submit without waiting/downloading, or `-id <SUITE_ID>`
to download an existing suite without re-running.

---

## 5. Regenerating configuration (optional)

These are **not** needed to run simulations — only to rebuild inputs:

```bash
# Rebuild the optimistic/pessimistic composite campaign JSONs
# (reads the campaign JSONs from InputFiles/Templates, writes to composite_campaigns/)
python generate_optimistic_pessimistic.py --input-dir InputFiles/Templates --output-dir composite_campaigns

# Regenerate the full-coverage-grid scenario tables
python generate_full_grid_tables.py
```

---

## 6. Outputs

Each run writes downloaded report CSVs (default
`ReportHIVByAgeAndGender_TPI####_REP#####.csv`, where `TPI` = parameterization
id and `REP` = run number) into its `--output-dir`, grouped by scenario
subfolder. SLURM stdout/err go to `logs/`.

---

## 7. Notes / gotchas

* **Always run from the repo root** — `simtools.ini`, `post_channel_config.json`,
  `./InputFiles/...`, and `Data/...` are resolved relative to the CWD.
* `post_channel_config.json` is **regenerated** at runtime from the ingest form;
  the copy in the repo is for reference.
* The `--partition`/`--time` values in the SLURM scripts (`cpu_short`,
  `cpu_long`, `cpu_dev`) are examples — replace them with your cluster's real
  partition names and limits.
* The sim scripts auto-`git commit`/`tag` by default; set `DO_GIT=0` to skip
  (harmless if the repo isn't a git checkout).
* `--resample-method provided` uses the supplied parameter-set CSVs directly.
  The `roulette` method (not used by these scripts) instead resamples from a
  calibration directory via `-d CALIB_DIR`.
* **Python versions:** `run_scenarios.py` / `optim_script.py` run under the
  Python 3.6 dtk-tools environment. The two `generate_*.py` config helpers use
  `from __future__ import annotations` and need **Python ≥ 3.7** (they don't
  require the dtk toolchain).
