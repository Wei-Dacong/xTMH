import argparse

import numpy as np
import pandas as pd
import yaml
from sklearn.model_selection import KFold, RandomizedSearchCV
from xgboost import XGBRegressor

from data_filters import filter_digit_ids
from ml_utils import DeltaReconstructWrapper
import params_store

MODEL = "XGB"

# ---------- Configuration ----------
with open("config.yaml", encoding="utf-8") as fh:
    FILE_CONFIG = yaml.safe_load(fh)

parser = argparse.ArgumentParser(
    description="XGB hyperparameter search; the best params are saved to best_params.json")
parser.add_argument("--base-method", choices=["gxtb", "orbmol", "orbmolv2_opt"],
                    default=FILE_CONFIG["base_method"])
parser.add_argument("--mode", choices=["delta", "direct"],
                    default=FILE_CONFIG.get("mode", "direct"))
use_group = parser.add_mutually_exclusive_group()
use_group.add_argument("--use-base-energy", dest="use_base_energy",
                       action="store_true", default=None,
                       help="use the baseline method energy as a feature")
use_group.add_argument("--no-use-base-energy", dest="use_base_energy",
                       action="store_false", default=None,
                       help="do not use the baseline method energy")
parser.add_argument("--n-iter", type=int, default=400)
parser.add_argument("--params-file", default=params_store.DEFAULT_PATH)
args = parser.parse_args()

CONFIG = {
    "base_method": args.base_method,
    "mode": args.mode,
    "use_base_energy": (
        args.use_base_energy
        if args.use_base_energy is not None
        else FILE_CONFIG.get("use_base_energy", False)
    ),
}
BASE = CONFIG["base_method"]
MODE = CONFIG["mode"]
USE_BASE_ENERGY = CONFIG["use_base_energy"]
# Exclusion options come from the config file (not part of the best_params signature)
EXCLUDE_METALS = FILE_CONFIG.get("exclude_metals", []) or []
EXCLUDE_DIGIT_IDS = FILE_CONFIG.get("exclude_digit_ids", False)
N_FOLDS = FILE_CONFIG.get("n_folds", 5)
NON_DESCRIPTORS = ("ID", "Metal", "Group", "MH", "BDFE", "VMH", "gxtb", "orbmol",
                   "orbmolv2_opt", "BDFE_M06", "BDFE_wb97xd", "EA-H", "EN-H")


def descriptor_cols(df):
    return [c for c in df.columns if c not in NON_DESCRIPTORS]


def dataset():
    """Load the training data and return X, y, dft, base."""
    df = pd.read_csv("../data/TMH_data_pi.csv")
    if EXCLUDE_METALS:
        df = df[~df["Metal"].isin(EXCLUDE_METALS)]
    if EXCLUDE_DIGIT_IDS:
        df = filter_digit_ids(df)
    df = df[(df[BASE] >= 0) & (df[BASE] <= 200)]
    base = df[BASE].values
    dft = df["BDFE"].values
    y = dft - base if MODE == "delta" else dft
    features = descriptor_cols(df) + ([BASE] if USE_BASE_ENERGY else [])
    X = df[features].values
    return X, y, dft, base


X, y, dft, base = dataset()

# In delta mode the search target becomes the reconstructed DFT value
# (fitted delta + original base) instead of the raw delta.
if MODE == "delta":
    X_cv = np.column_stack([X, base])
    y_cv = dft
    estimator = DeltaReconstructWrapper(XGBRegressor(random_state=42))
else:
    X_cv, y_cv = X, y
    estimator = XGBRegressor(random_state=42)

param_dist = {
    "n_estimators": [100, 200, 300, 500],
    "learning_rate": [0.01, 0.05, 0.1, 0.2],
    "max_depth": [3, 4, 5, 6, 7],
    "min_child_weight": [1, 3, 5],
    "subsample": [0.7, 0.8, 0.9],
    "colsample_bytree": [0.7, 0.8, 0.9],
    "reg_alpha": [0, 0.001, 0.01, 0.1],
    "reg_lambda": [0.1, 1, 10],
    "gamma": [0, 0.1, 0.5],
}

random_search = RandomizedSearchCV(
    estimator=estimator,
    param_distributions=param_dist,
    n_iter=args.n_iter,
    cv=KFold(n_splits=N_FOLDS, shuffle=True, random_state=42),
    scoring="r2",
    verbose=2,
    random_state=42,
    n_jobs=-1,
)

random_search.fit(X_cv, y_cv)
print(f"Best R² score: {random_search.best_score_:.4f}")
print("Best params:", random_search.best_params_)
params_store.save_best_params(MODEL, CONFIG, random_search.best_params_,
                              args.params_file)
print(f"Best params saved: [{params_store.config_signature(CONFIG)}] -> {args.params_file}")
