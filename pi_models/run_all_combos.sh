#!/bin/bash
# run_all_combos.sh — step through the four mode / use_base_energy combinations
# and, for each combination, run RF_para_search, XGB_para_search, RF_kfold and
# XGB_kfold in turn.
#
# Usage:
#   ./run_all_combos.sh                 # use each script's default search iterations
#   ./run_all_combos.sh --n-iter 50     # override the search iterations (XGB
#                                       # defaults to 400, which is slow)
#
# Notes:
#   - only the mode and use_base_energy lines of config.yaml are changed
#     temporarily; the other settings (base_method / n_folds / exclude_*) stay
#     as they are;
#   - config.yaml is restored automatically when the script exits;
#   - best_params are stored per (base_method|mode|use_base_energy), and kfold
#     reads the params matching its own combination;
#   - all output is appended to run_all_combos.log.

set -euo pipefail
cd "$(dirname "$0")"

LOG="run_all_combos.log"
BAK="config.yaml.bak.$$"
START_TS="$(date '+%Y-%m-%d %H:%M:%S')"

restore_config() {
    if [[ -f "$BAK" ]]; then
        mv -f "$BAK" config.yaml
        echo "$(date '+%F %T') restored config.yaml" | tee -a "$LOG"
    fi
}
trap restore_config EXIT INT TERM

N_ITER_OPT=""
N_ITER_VAL=""
if [[ "${1:-}" == "--n-iter" ]]; then
    N_ITER_VAL="$2"
    N_ITER_OPT="--n-iter $2"
    shift 2
fi

cp -f config.yaml "$BAK"

echo "$START_TS starting 4 combinations" | tee -a "$LOG"
if [[ -n "$N_ITER_OPT" ]]; then
    echo "search iterations: $N_ITER_VAL" | tee -a "$LOG"
fi

for MODE in direct delta; do
    for USE_BASE in false true; do
        echo "====================================================" | tee -a "$LOG"
        echo "$(date '+%F %T') combination: mode=$MODE, use_base_energy=$USE_BASE" | tee -a "$LOG"
        sed -i -E "s/^(mode:).*/\1 $MODE/" config.yaml
        sed -i -E "s/^(use_base_energy:).*/\1 $USE_BASE/" config.yaml
        grep -E "^(mode|use_base_energy):" config.yaml | tee -a "$LOG"

        echo "---- RF_para_search ----" | tee -a "$LOG"
        # Hyperparameter search is optional: best_params.json stores the tuned
        # parameters per (base_method|mode|use_base_energy) and the kfold
        # scripts fall back to their built-in defaults when there is no entry
        # for the current combination. Uncomment the two lines below to re-run
        # the search (XGB defaults to 400 iterations, which is slow).
        #python RF_para_search.py $N_ITER_OPT 2>&1 | tee -a "$LOG"
        echo "---- XGB_para_search ----" | tee -a "$LOG"
        #python XGB_para_search.py $N_ITER_OPT 2>&1 | tee -a "$LOG"
        echo "---- RF_kfold ----" | tee -a "$LOG"
        python RF_kfold.py 2>&1 | tee -a "$LOG"
        echo "---- XGB_kfold ----" | tee -a "$LOG"
        python XGB_kfold.py 2>&1 | tee -a "$LOG"
    done
done

echo "$(date '+%F %T') all 4 combinations finished" | tee -a "$LOG"
echo "---- summary CSV ----" | tee -a "$LOG"
python summarize_kfold_logs.py --since "$START_TS" --out "${1:-kfold_results_summary.csv}" 2>&1 | tee -a "$LOG"
