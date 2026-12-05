import argparse
import datetime
import os

import numpy as np
import pandas as pd
import yaml
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import KFold

from data_filters import filter_digit_ids
import params_store

MODEL = "RF"
LOG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "RF_kfold.log"
)

# ---------- Configuration ----------
with open("config.yaml", encoding="utf-8") as fh:
    CONFIG = yaml.safe_load(fh)

parser = argparse.ArgumentParser(description="RF k-fold cross-validation")
parser.add_argument("--params-file", default=params_store.DEFAULT_PATH,
                    help="path to the best_params file (default: %(default)s)")
parser.add_argument("--folds", type=int, default=None,
                    help="number of CV folds, defaults to n_folds in config.yaml")
args = parser.parse_args()

BASE = CONFIG["base_method"]                            # baseline method: gxtb or orbmol
MODE = CONFIG.get("mode", "direct")                     # delta or direct
USE_BASE_ENERGY = CONFIG.get("use_base_energy", False)  # use the baseline energy as a feature
N_FOLDS = CONFIG.get("n_folds", 5)                      # number of KFold splits
EXCLUDE_METALS = CONFIG.get("exclude_metals", []) or []  # metals to exclude
EXCLUDE_DIGIT_IDS = CONFIG.get("exclude_digit_ids", False)  # drop molecules whose ID contains digits
FOLDS = args.folds if args.folds is not None else N_FOLDS
NON_DESCRIPTORS = ("ID", "Metal", "Group", "MH", "BDFE", "VMH", "gxtb", "orbmol",
                   "orbmolv2_opt", "BDFE_M06", "BDFE_wb97xd", "EA-H", "EN-H")
BEST_PARAMS = params_store.load_best_params(MODEL, CONFIG, args.params_file)


def descriptor_cols(df):
    return [c for c in df.columns if c not in NON_DESCRIPTORS]


def load_data(path, exclude_digit_ids=None):
    """Read a CSV and return X, y, dft, base. Target and features follow the config."""
    df = pd.read_csv(path)
    if EXCLUDE_METALS:
        df = df[~df["Metal"].isin(EXCLUDE_METALS)]
    use_digit_filter = EXCLUDE_DIGIT_IDS if exclude_digit_ids is None else exclude_digit_ids
    if use_digit_filter:
        df = filter_digit_ids(df)
    df = df[(df[BASE] >= 0) & (df[BASE] <= 200)]
    base = df[BASE].round(2).values
    dft = df["BDFE"].round(2).values
    y = dft - base if MODE == "delta" else dft.copy()
    features = descriptor_cols(df) + ([BASE] if USE_BASE_ENERGY else [])
    X = df[features].round(2).values
    return X, y, dft, base


def dataset():
    return load_data("../data/TMH_data_pi.csv")


def dataset_oos():
    # oos keeps molecules with digit IDs
    try:
        return load_data("../data/oos_data.csv", exclude_digit_ids=False)
    except FileNotFoundError:
        raise FileNotFoundError(
            "oos data file is missing; run the data generation script first") from None


def evaluate(truth, pred):
    mae = mean_absolute_error(truth, pred)
    r2 = r2_score(truth, pred)
    print(f"MAE: {mae:.3f}")
    print(f"R²: {r2:.3f}")
    return mae, r2


def predict_dft(model, X, base):
    """Convert the model output back to a DFT energy according to MODE."""
    pred = model.predict(X)
    return pred + base if MODE == "delta" else pred


def make_model():
    """Return a RandomForestRegressor with the hyperparameters for MODE."""
    if MODE == "delta":
        defaults = dict(n_estimators=100, max_features=None, max_depth=50,
                        min_samples_split=5, min_samples_leaf=1)
    else:
        defaults = dict(n_estimators=500, max_features="sqrt", max_depth=20,
                        min_samples_split=2, min_samples_leaf=1)
    params = {**defaults, **BEST_PARAMS}
    if BEST_PARAMS:
        print(f"Using best_params [{params_store.config_signature(CONFIG)}]: {BEST_PARAMS}")
    else:
        print(f"No best_params for [{params_store.config_signature(CONFIG)}], "
              "using default hyperparameters")
    return RandomForestRegressor(random_state=42, **params)


def save_log():
    """Append the config and results of this run to RF_kfold.log."""
    lines = [
        f"============ {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ============",
        f"config: base_method={BASE}, mode={MODE}, use_base_energy={USE_BASE_ENERGY}, "
        f"exclude_metals={EXCLUDE_METALS}, exclude_digit_ids={EXCLUDE_DIGIT_IDS}",
        f"n_train={len(X)}, n_oos={len(X_oos)}",
        f"folds={FOLDS}",
        f"best_params: {BEST_PARAMS if BEST_PARAMS else 'not used (default hyperparameters)'}",
        f"model_params: {rf_model.get_params()}",
        f"test_mae: {[round(v, 3) for v in test_mae]}  mean={np.mean(test_mae):.3f} std={np.std(test_mae, ddof=1):.3f}",
        f"test_r2: {[round(v, 3) for v in test_r2]}  mean={np.mean(test_r2):.3f} std={np.std(test_r2, ddof=1):.3f}",
        f"oos_mae: {[round(v, 3) for v in oos_mae]}  mean={np.mean(oos_mae):.3f} std={np.std(oos_mae, ddof=1):.3f}",
        f"oos_r2: {[round(v, 3) for v in oos_r2]}  mean={np.mean(oos_r2):.3f} std={np.std(oos_r2, ddof=1):.3f}",
        "",
    ]
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print(f"Saved config and results to {LOG_PATH}")


X, y, dft, base = dataset()
X_oos, y_oos, dft_oos, base_oos = dataset_oos()

rf_model = make_model()
kf = KFold(n_splits=FOLDS, shuffle=True, random_state=42)
test_mae, test_r2 = [], []
oos_mae, oos_r2 = [], []

for i, (train_index, test_index) in enumerate(kf.split(X)):
    print(f"--- Fold {i+1} ---")
    X_train, X_test = X[train_index], X[test_index]
    y_train = y[train_index]
    dft_test = dft[test_index]
    base_test = base[test_index]

    rf_model.fit(X_train, y_train)
    y_pred_dft = predict_dft(rf_model, X_test, base_test)
    mae, r2 = evaluate(dft_test, y_pred_dft)

    y_pred_oos_dft = predict_dft(rf_model, X_oos, base_oos)
    mae_oos = mean_absolute_error(dft_oos, y_pred_oos_dft)
    r2_oos = r2_score(dft_oos, y_pred_oos_dft)
    print(f"oos MAE: {mae_oos:.3f}")
    print(f"oos R²: {r2_oos:.3f}")

    test_mae.append(mae)
    test_r2.append(r2)
    oos_mae.append(mae_oos)
    oos_r2.append(r2_oos)

for key, val in {
    "test_mae": test_mae,
    "test_r2": test_r2,
    "oos_mae": oos_mae,
    "oos_r2": oos_r2,
}.items():
    print(f"{key}: Mean = {np.mean(val):.3f}, Std = {np.std(val, ddof=1):.3f}")

save_log()
