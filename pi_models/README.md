# Physics-informed Learning for BDFE Predictions

Standalone pipeline that studies how well tree-based models (RF & XGB) can
reproduce BDFE predictions based on semi-empirical method `gxtb` or machine learning potential `orbmol`. 

## Layout

```
kfold_package/
├── config.yaml             # experiment configuration (see below)
├── RF_para_search.py       # RandomizedSearchCV for RF  -> best_params.json
├── XGB_para_search.py      # RandomizedSearchCV for XGB -> best_params.json
├── RF_kfold.py             # K-fold CV + OOS evaluation for RF
├── XGB_kfold.py            # K-fold CV + OOS evaluation for XGB
├── ml_utils.py             # DeltaReconstructWrapper (delta-learning wrapper)
├── data_filters.py         # digit-ID variant filtering rule
├── params_store.py         # best_params.json read/write by config signature
├── run_all_combos.sh       # runs all 4 mode/use_base_energy combinations
├── summarize_kfold_logs.py # parses *_kfold.log -> summary CSV
└── best_params.json        # tuned hyper-parameters (already populated)
```

## Configuration

`config.yaml`:

```yaml
base_method: gxtb        # baseline: gxtb | orbmol | orbmolv2_opt
mode: delta              # delta: learn DFT - baseline; direct: learn DFT
use_base_energy: True    # add the baseline energy as an input feature
n_folds: 5               # number of KFold splits
exclude_metals: [Ta]     # drop molecules containing these metals
exclude_digit_ids: False # drop digit-ID variants (see data_filters.py)
```

## Usage

Run the commands below from inside `pi_models/` — the scripts read
`config.yaml`, the CSVs and `best_params.json` relative to the current
directory.

Two-stage workflow; both stages read `config.yaml`:

```bash
# stage 1 (optional): tune hyper-parameters, saved to best_params.json
python RF_para_search.py --n-iter 50          # XGB defaults to 400 iterations
python XGB_para_search.py --n-iter 400

# stage 2: K-fold CV, each fold also evaluated on oos_v3.csv
python RF_kfold.py                            # appends a result block to RF_kfold.log
python XGB_kfold.py                           # appends a result block to XGB_kfold.log
```

The kfold scripts use the tuned parameters found in `best_params.json` for
the current config signature, and fall back to built-in defaults when there
is no entry.

All four `mode x use_base_energy` combinations can be run in one go:

```bash
./run_all_combos.sh                  # defaults
./run_all_combos.sh --n-iter 50      # override search iterations
```

Then summarize the logs into a CSV (per model/base_method/mode/combination,
mean and std of test and OOS metrics):

```bash
python summarize_kfold_logs.py --since "2026-08-08 17:49:00" --out kfold_results_summary.csv
python summarize_kfold_logs.py --last 4 --out last_run.csv
```

## Data

* `TMH_data_pi.csv` — training and test sets; contains an `ID` column, a
  `Metal` column, the target `BDFE`, every baseline column in use, and
  the descriptor columns.
* `oos_data.csv` — out-of-sample molecules, same columns.
