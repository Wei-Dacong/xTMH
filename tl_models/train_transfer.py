"""
Transfer learning / delta-learning of the pretrained BDFE XGB model
to other functionals.

The pretrained model (trained on B3LYP-D3-BDFE with the BDFE descriptor set) 
is adapted to the BDFE of another functional (e.g. wb97xd, M06) in one of two ways:

  tl      fine-tune: continue training the pretrained model on the target
          functional's data;
  deltal  delta-learning: learn the residual  BDFE_<func> - pred(pretrained)
          with hyperopt, and reconstruct predictions by adding the pretrained
          prediction back.

Usage:
    python train_transfer.py --method tl --func wb97xd
    python train_transfer.py --method deltal --func M06
"""

import argparse
import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import KFold, cross_val_score
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from hyperopt import STATUS_OK, Trials, fmin, hp, tpe
from hyperopt.early_stop import no_progress_loss

BASE_DIR = Path(__file__).resolve().parent

# BDE descriptor set (identical to the models/BDFE pipeline)
FEAT = ["PN-M", "CR-M", "GN-M", "LTrans", "CN", "EA-M", "X", "Q", "P", "N",
        "H", "O", "EA-Si", "S", "EA-S", "EN-S", "B", "EN-C", "EN-B", "EA-B",
        "F", "EN-F", "EA-F", "EA-H", "EN-H"]

RANDOM_STATE = 42

# tuned parameters of the pretrained B3LYP-D3-BDFE model (pretrained_model.get_params(),
# the learning rate is lowered for fine-tuning
#ORIGINAL_PARAMS = {
#    "learning_rate": 0.13,
#    "max_depth": 7,
#    "min_child_weight": 6,
#    "n_estimators": 741,
#}


def load_data(data_dir, func):
    """Return x/y for train, test and the OOS set, for the given functional."""
    train = pd.read_csv(Path(data_dir) / "TMH_train_tl.csv")
    test = pd.read_csv(Path(data_dir) / "TMH_test_tl.csv")
    oos = pd.read_csv(Path(data_dir) / "oos_data.csv")

    x_train = np.array(train[FEAT]).reshape(-1, len(FEAT))
    x_test = np.array(test[FEAT]).reshape(-1, len(FEAT))
    x_oos = np.array(oos[FEAT]).reshape(-1, len(FEAT))
    y_train = np.array(train[f"BDFE_{func}"]).reshape(-1)
    y_test = np.array(test[f"BDFE_{func}"]).reshape(-1)
    y_oos = np.array(oos[f"BDFE_{func}"]).reshape(-1)
    return x_train, x_test, y_train, y_test, x_oos, y_oos


def evaluate(model, x, y, label):
    pred = model.predict(x)
    mae = mean_absolute_error(y, pred)
    rmse = np.sqrt(mean_squared_error(y, pred))
    r2 = r2_score(y, pred)
    print(f"{label}: MAE: {mae:.3f} | RMSE: {rmse:.3f} | R2: {r2:.3f}")
    return pred


# --------------------------------------------------------------------------
# method 1: transfer learning (fine-tuning)
# --------------------------------------------------------------------------
def run_tl(args):
    x_train, x_test, y_train, y_test, x_oos, y_oos = load_data(args.data_dir, args.func)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    pretrained_model = joblib.load(args.pretrained)
    json_path = outdir / "pretrained_xgb_model.json"
    pretrained_model.save_model(str(json_path))

    model = xgb.XGBRegressor(
        random_state=RANDOM_STATE,
        early_stopping_rounds=40,
        n_jobs=-1,
    )
    model.load_model(str(json_path))
    model.set_params(early_stopping_rounds=None)
    model.fit(x_train, y_train, verbose=False)

    evaluate(model, x_test, y_test, "test")
    evaluate(model, x_oos, y_oos, "oos")
    evaluate(model, x_train, y_train, "train")

    pkl = outdir / f"xgb_TL_{args.func}.pkl"
    joblib.dump(model, filename=str(pkl))
    print(f"Saved: {pkl}")


# --------------------------------------------------------------------------
# method 2: delta learning
# --------------------------------------------------------------------------
def run_deltal(args):
    x_train, x_test, y_train, y_test, x_oos, y_oos = load_data(args.data_dir, args.func)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    pretrained_model = joblib.load(args.pretrained)
    pred_train_orig = pretrained_model.predict(x_train).reshape(-1)
    pred_test_orig = pretrained_model.predict(x_test).reshape(-1)
    pred_oos_orig = pretrained_model.predict(x_oos).reshape(-1)

    # residual target: BDE_<func> - pred(pretrained)
    y_train_delta = y_train - pred_train_orig
    y_test_delta = y_test - pred_test_orig
    y_oos_delta = y_oos - pred_oos_orig

    num_folds = 5
    kf = KFold(n_splits=num_folds, random_state=RANDOM_STATE, shuffle=True)

    def hyperopt_cv(params, cv=kf, X=x_train, y=y_train):
        params = {
            "n_estimators": int(params["n_estimators"]),
            "max_depth": int(params["max_depth"]),
            "learning_rate": params["learning_rate"],
            "min_child_weight": params["min_child_weight"],
        }
        model = xgb.XGBRegressor(random_state=RANDOM_STATE, **params, n_jobs=-1)
        mae = -cross_val_score(model, X, y, cv=cv,
                               scoring="neg_mean_absolute_error", n_jobs=-1).mean()
        return {"loss": mae, "status": STATUS_OK}

    space = {
        "n_estimators": hp.uniform("n_estimators", 100, 1000),
        "max_depth": hp.uniform("max_depth", 5, 30),
        "learning_rate": hp.uniform("learning_rate", 0.001, 0.2),
        "min_child_weight": hp.uniform("min_child_weight", 3, 12),
    }

    trials = Trials()
    best = fmin(
        fn=hyperopt_cv, space=space, algo=tpe.suggest,
        max_evals=args.n_iter, trials=trials,
        early_stop_fn=no_progress_loss(30),
        rstate=np.random.RandomState(RANDOM_STATE),
    )
    for trial in trials:
        print(trial)
    print("\n" + "Best params:", best)

    model = xgb.XGBRegressor(
        random_state=RANDOM_STATE,
        n_estimators=int(best["n_estimators"]),
        max_depth=int(best["max_depth"]),
        learning_rate=best["learning_rate"],
        min_child_weight=int(best["min_child_weight"]),
        n_jobs=-1,
    )
    model.fit(x_train, y_train_delta)

    # metrics in residual space
    evaluate(model, x_test, y_test_delta, "delta test")
    evaluate(model, x_train, y_train_delta, "delta train")

    pkl = outdir / f"xgb_deltaL_{args.func}.pkl"
    joblib.dump(model, filename=str(pkl))
    print(f"Saved: {pkl}")

    # reconstruct: delta prediction + pretrained prediction
    pred_test = model.predict(x_test)
    pred_train = model.predict(x_train)
    pred_oos = model.predict(x_oos)

    pred_bdfe_test = pred_test + pred_test_orig
    pred_bdfe_train = pred_train + pred_train_orig
    pred_bdfe_oos = pred_oos + pred_oos_orig

    for label, pred, truth in (
        ("test", pred_bdfe_test, y_test),
        ("train", pred_bdfe_train, y_train),
        ("oos", pred_bdfe_oos, y_oos),
    ):
        mae = mean_absolute_error(truth, pred)
        rmse = np.sqrt(mean_squared_error(truth, pred))
        r2 = r2_score(truth, pred)
        print(f"reconstructed {label}: MAE: {mae:.3f} | RMSE: {rmse:.3f} | R2: {r2:.3f}")


def main():
    parser = argparse.ArgumentParser(
        description="Transfer/delta-learning of the pretrained BDFE XGB model to "
                    "other functionals."
    )
    parser.add_argument("--method", required=True, choices=["tl", "deltal"],
                        help="transfer learning or delta learning")
    parser.add_argument("--func", required=True,
                        help="target functional column suffix, e.g. wb97xd or M06 "
                             "(expects a BDFE_<func> column in the data)")
    parser.add_argument("--data-dir", default="../data",
                        help="directory holding TMH_{train,test}_tl.csv "
                             "and oos_data.csv "
                             "(default: %(default)s)")
    parser.add_argument("--pretrained", default="../base_models/results/BDFE/XGB/xgb_model.pkl",
                        help="pretrained BDFE XGBoost model (default: %(default)s)")
    parser.add_argument("--n-iter", type=int, default=150,
                        help="hyperopt iterations for deltal (default: %(default)s)")
    parser.add_argument("--outdir", default="results",
                        help="output directory (default: %(default)s)")
    args = parser.parse_args()

    if args.method == "tl":
        run_tl(args)
    else:
        run_deltal(args)


if __name__ == "__main__":
    main()
