# -*- coding: utf-8 -*-
"""Unified training engine for the BDE / MH / VMH regression models.

step1  read data (descriptors + target column)
step2  hyperopt hyper-parameter search with 10-fold CV
step3  train the final model with the best parameters, evaluate,
       save the pickle and draw the result figures

Usage:
    python train_model.py --target BDFE --model RF
    python train_model.py --target BDFE --model all              # 10 base models
    python train_model.py --target BDFE --model all,stacking     # + StackingCVRegressor
    python train_model.py --target VMH --model stacking         # requires base pkls
"""

import argparse
import datetime
import time as time_mod
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
import matplotlib

matplotlib.use("Agg")  # headless-safe (works on clusters / CI)
import matplotlib.pyplot as plt

from hyperopt import STATUS_OK, Trials, fmin, hp, tpe
from hyperopt.early_stop import no_progress_loss

warnings.filterwarnings("ignore")

BASE_DIR = Path(__file__).resolve().parent

MODEL_ORDER = ["DT", "GPR", "KNN", "KRR", "Lasso", "LGBM", "NN", "RF", "SVR", "XGB"]


def printlog(info):
    nowtime = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("\n" + "==========" * 8 + "%s" % nowtime)
    print(info + "...\n")


def deep_merge(base, override):
    """Merge override into base (dicts only)."""
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


# hyperopt search-space spec helpers
def U(low, high):
    return {"type": "uniform", "low": low, "high": high}

def Q(low, high, q):
    return {"type": "quniform", "low": low, "high": high, "q": q}

def LU(low, high):
    return {"type": "loguniform", "low": low, "high": high}

def CH(choices):
    return {"type": "choice", "choices": choices}

def build_space(spec):
    space = {}
    for name, s in spec.items():
        if s["type"] == "uniform":
            space[name] = hp.uniform(name, s["low"], s["high"])
        elif s["type"] == "quniform":
            space[name] = hp.quniform(name, s["low"], s["high"], s["q"])
        elif s["type"] == "loguniform":
            space[name] = hp.loguniform(name, s["low"], s["high"])
        elif s["type"] == "choice":
            space[name] = hp.choice(name, s["choices"])
        else:
            raise ValueError(f"unknown space type: {s['type']}")
    return space

def resolve_best(best, spec):
    """Map fmin's best params (choice -> index) back to concrete values."""
    out = {}
    for name, s in spec.items():
        value = best[name]
        if s["type"] == "choice":
            value = s["choices"][int(value)]
        out[name] = value
    return out


def apply_sklearnex(enabled):
    if not enabled:
        return
    try:
        from sklearnex import patch_sklearn

        patch_sklearn()
        print("sklearnex patching enabled")
    except ImportError:
        print("[WARN] scikit-learn-intelex is not installed, continuing without it")


def load_config(target):
    path = BASE_DIR / "configs" / f"{target}.yaml"
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_data(cfg):
    df = pd.read_csv(_resolve_path(cfg["data"]["path"]))
    names = cfg["data"]["descriptors"]
    x = np.array(df[names]).reshape(-1, len(names))
    y = np.array(df[cfg["data"]["target_column"]]).reshape(-1)
    return x, y


def _resolve_path(path_str):
    path = Path(path_str)
    return path if path.is_absolute() else BASE_DIR / path


def output_dir(cfg, model_name):
    outdir = BASE_DIR / cfg["output"]["dir"] / model_name
    outdir.mkdir(parents=True, exist_ok=True)
    return outdir


def pkl_filename(cfg, model_name):
    case = cfg["output"].get("pkl_case", "lower")
    token = model_name.lower() if case == "lower" else model_name.upper()
    return cfg["output"]["pkl_name"].format(model=token)


# --------------------------------------------------------------------------
# model registry - one entry per algorithm, shared by all three targets.
# --------------------------------------------------------------------------
def build_registry(random_state=42):
    from sklearn.tree import DecisionTreeRegressor
    from sklearn.neighbors import KNeighborsRegressor
    from sklearn.linear_model import Lasso
    from sklearn.kernel_ridge import KernelRidge
    from sklearn.neural_network import MLPRegressor
    from sklearn.svm import SVR
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.gaussian_process import GaussianProcessRegressor
    from sklearn.gaussian_process.kernels import RBF, WhiteKernel

    import lightgbm as lgb
    import xgboost as xgb

    def gpr_kernel():
        return 1.0 * RBF(length_scale=1) + WhiteKernel(noise_level=1)

    registry = {
        "DT": dict(
            spec={
                "max_depth": Q(100, 800, 10),
                "min_samples_leaf": U(1, 20),
                "max_features": Q(100, 1000, 10),
            },
            make=lambda p, final: DecisionTreeRegressor(
                random_state=random_state,
                max_depth=int(p["max_depth"]),
                min_samples_leaf=int(p["min_samples_leaf"]),
                max_features=int(p["max_features"]),
            ),
        ),
        "GPR": dict(
            spec={
                "alpha": Q(0.04, 0.26, 0.01),
                "normalize_y": CH(["True", "False"]),
                "copy_X_train": CH(["True", "False"]),
            },
            make=lambda p, final: GaussianProcessRegressor(
                random_state=random_state,
                alpha=p["alpha"],
                normalize_y=bool(p["normalize_y"]),
                copy_X_train=bool(p["copy_X_train"]),
                kernel=gpr_kernel(),
            ),
        ),
        "KNN": dict(
            spec={
                "n_neighbors": Q(2, 40, 1),
                "weights": CH(["uniform", "distance"]),
                "algorithm": CH(["auto", "ball_tree", "kd_tree"]),
                "leaf_size": Q(20, 200, 10),
            },
            make=lambda p, final: KNeighborsRegressor(
                n_neighbors=int(p["n_neighbors"]),
                weights=p["weights"],
                algorithm=p["algorithm"],
                leaf_size=int(p["leaf_size"]),
            ),
        ),
        "KRR": dict(
            spec={
                "alpha": LU(-23, -20),
                "gamma": LU(-23, -20),
                "degree": LU(-23, -20),
            },
            make=lambda p, final: KernelRidge(
                alpha=p["alpha"],
                gamma=p["gamma"],
                degree=p["degree"],
                kernel="laplacian",
            ),
        ),
        "Lasso": dict(
            spec={"alpha": U(0.001, 0.1), "tol": U(0.02, 0.24)},
            make=lambda p, final: Lasso(
                random_state=random_state, alpha=p["alpha"], tol=p["tol"]
            ),
        ),
        "LGBM": dict(
            spec={
                "n_estimators": U(60, 120),
                "max_depth": U(60, 300),
                "num_leaves": U(300, 1200),
                "learning_rate": U(0.1, 0.3),
            },
            make=lambda p, final: lgb.LGBMRegressor(
                random_state=random_state,
                n_estimators=int(p["n_estimators"]),
                max_depth=int(p["max_depth"]),
                num_leaves=int(p["num_leaves"]),
                learning_rate=p["learning_rate"],
            ),
        ),
        "NN": dict(
            spec={
                "alpha": U(0.00002, 0.0008),
                "activation": CH(["identity", "logistic", "relu", "tanh"]),
                "batch_size": Q(10, 200, 2),
            },
            make=lambda p, final: MLPRegressor(
                random_state=random_state,
                alpha=p["alpha"],
                hidden_layer_sizes=[800, 800],
                activation=p["activation"],
                solver="lbfgs",
                batch_size=int(p["batch_size"]),
            ),
        ),
        "RF": dict(
            spec={"n_estimators": Q(10, 300, 10), "max_depth": Q(2, 30, 1)},
            make=lambda p, final: RandomForestRegressor(
                random_state=random_state,
                n_estimators=int(p["n_estimators"]),
                max_depth=int(p["max_depth"]),
                n_jobs=-1,
            ),
        ),
        "SVR": dict(
            spec={
                "gamma": Q(0.02, 0.2, 0.01),
                "C": Q(10, 60, 1),
                "kernel": CH(["linear", "poly", "rbf", "sigmoid"]),
            },
            make=lambda p, final: SVR(
                gamma=p["gamma"], C=p["C"], kernel=p["kernel"]
            ),
        ),
        "XGB": dict(
            spec={
                "n_estimators": U(100, 1000),
                "max_depth": U(5, 30),
                "learning_rate": U(0.01, 0.2),
                "min_child_weight": U(5, 12),
            },
            make=lambda p, final: xgb.XGBRegressor(
                random_state=random_state,
                n_estimators=int(p["n_estimators"]),
                max_depth=int(p["max_depth"]),
                learning_rate=p["learning_rate"],
                min_child_weight=(
                    int(p["min_child_weight"]) if final else p["min_child_weight"]
                ),
            ),
        ),
    }
    return registry


# --------------------------------------------------------------------------
# core workflow
# --------------------------------------------------------------------------
def run_search(entry, x_train, y_train, kf, n_iter, early_stop, random_state):
    """Hyperopt search with CV; returns (best, trials)."""
    from sklearn.model_selection import cross_val_score

    make = entry["make"]

    def objective(params):
        model = make(params, final=False)
        try:
            mae = -cross_val_score(
                model, x_train, y_train, cv=kf,
                scoring="neg_mean_absolute_error", n_jobs=-1,
            ).mean()
        except Exception:
            return {"loss": 1e6, "status": STATUS_OK}
        return {"loss": mae, "status": STATUS_OK}

    trials = Trials()
    best = fmin(
        fn=objective,
        space=build_space(entry["spec"]),
        algo=tpe.suggest,
        max_evals=n_iter,
        trials=trials,
        early_stop_fn=no_progress_loss(early_stop),
        rstate=np.random.RandomState(random_state),
    )
    for trial in trials:
        print(trial)
    print("\n" + "Best params:", best)
    return best, trials


def evaluate(model, x_train, x_test, y_train, y_test):
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    pred_test = model.predict(x_test)
    pred_train = model.predict(x_train)

    print("Test MAE : %.3f" % mean_absolute_error(y_test, pred_test))
    print("Train MAE: %.3f" % mean_absolute_error(y_train, pred_train))
    print("Test RMSE : %.3f" % np.sqrt(mean_squared_error(y_test, pred_test)))
    print("Train RMSE: %.3f" % np.sqrt(mean_squared_error(y_train, pred_train)))
    print("Test R2 : %.3f" % r2_score(y_test, pred_test))
    print("Train R2: %.3f" % r2_score(y_train, pred_train))
    return pred_train, pred_test


def _styled_legend(plot_cfg):
    legend_cfg = plot_cfg.get("legend")
    if legend_cfg:
        plt.legend(["Train", "Test"], **legend_cfg)
    else:
        plt.legend(["Train", "Test"])


def plot_scatter(outdir, label, plot_cfg, y_train, y_test, pred_train, pred_test):
    plt.plot(pred_train, y_train, "ro", label="Train")
    plt.plot(pred_test, y_test, "bs", label="Test")
    _styled_legend(plot_cfg)
    plt.xlabel(plot_cfg["xlabel"], fontsize=14, fontweight="bold")
    plt.ylabel(plot_cfg["ylabel"], fontsize=14, fontweight="bold")
    plt.rcParams.update({"font.family": "sans-serif"})
    tick = plot_cfg.get("tick_fontsize")
    if tick:
        plt.xticks(fontsize=tick)
        plt.yticks(fontsize=tick)
    if plot_cfg.get("xlim"):
        plt.xlim(*plot_cfg["xlim"])
    if plot_cfg.get("ylim"):
        plt.ylim(*plot_cfg["ylim"])
    plt.savefig(outdir / f"{label}.png", dpi=400)
    plt.close()


def plot_hist(outdir, label, plot_cfg, y_train, y_test, pred_train, pred_test):
    plt.hist(pred_train - y_train, bins=20)
    plt.hist(pred_test - y_test, bins=20)
    plt.xlabel(plot_cfg["hist_xlabel"], fontsize=14, fontweight="bold")
    plt.ylabel("Counts", fontsize=14, fontweight="bold")
    plt.rcParams.update({"font.family": "sans-serif"})
    _styled_legend(plot_cfg)
    tick = plot_cfg.get("tick_fontsize")
    if tick:
        plt.xticks(fontsize=tick)
        plt.yticks(fontsize=tick)
    plt.savefig(outdir / f"Hist-{label}.png", dpi=400)
    plt.close()


def plot_trials(outdir, label, trials, params):
    rows = [
        [t["result"]["loss"]] + [t["misc"]["vals"][p][0] for p in params]
        for t in trials.trials
    ]
    results_df = pd.DataFrame(rows, columns=["MAE"] + params)
    results_df.plot(subplots=True, figsize=(10, 10))
    plt.xlabel("Trials", fontsize=14, fontweight="bold")
    plt.rcParams.update({"font.family": "sans-serif"})
    plt.savefig(outdir / f"params-{label}.png", dpi=400)
    plt.close()


def plot_params_vs_mae(outdir, plot_cfg, trials, params):
    cols = len(params)
    f, axes = plt.subplots(nrows=1, ncols=cols, figsize=(20, 5))
    cmap = plt.cm.hsv_r
    for i, val in enumerate(params):
        xs = np.array([t["misc"]["vals"][val] for t in trials.trials]).ravel()
        ys = [t["result"]["loss"] for t in trials.trials]
        xs, ys = zip(*sorted(zip(xs, ys)))
        ys = np.array(ys)
        ax = axes[i] if cols > 1 else axes
        ax.scatter(xs, ys, s=200, linewidth=0.5, alpha=0.5,
                   c=cmap(float(i) / len(params)))
        ax.set_xlabel(val, fontsize=14, fontweight="bold")
        ax.set_ylabel(plot_cfg["mae_ylabel"], fontsize=14, fontweight="bold")
    plt.savefig(outdir / "paramsMAE.png", dpi=400)
    plt.close()


def run_model(cfg, registry, name):
    """Run the full search-train-evaluate-plot workflow for one model."""
    import joblib
    from sklearn.model_selection import KFold, train_test_split

    split = cfg["split"]
    random_state = split["random_state"]
    override = cfg.get("model_overrides", {}).get(name, {})

    printlog("step1: reading data...")
    t1 = time_mod.time()
    x, y = load_data(cfg)
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=split["test_size"], shuffle=True,
        random_state=random_state,
    )

    printlog("step2: searching parameters...")
    entry = {"make": registry[name]["make"],
             "spec": deep_merge(registry[name]["spec"], override.get("space", {}))}
    kf = KFold(n_splits=split["cv_folds"], random_state=random_state, shuffle=True)
    n_iter = override.get("n_iter", cfg["search"]["n_iter"])
    best, trials = run_search(
        entry, x_train, y_train, kf, n_iter,
        cfg["search"]["early_stop"], random_state,
    )

    printlog("step3: training and evaluating model using best params...")
    model = entry["make"](resolve_best(best, entry["spec"]), final=True)
    model.fit(x_train, y_train)
    pred_train, pred_test = evaluate(model, x_train, x_test, y_train, y_test)

    outdir = output_dir(cfg, name)
    joblib.dump(model, filename=str(outdir / pkl_filename(cfg, name)))

    plot_cfg = cfg["plot"]
    plt.style.use("bmh")
    plt.rcParams.update({"font.family": "sans-serif"})
    plot_trials(outdir, name, trials, list(entry["spec"]))
    plot_scatter(outdir, name, plot_cfg, y_train, y_test, pred_train, pred_test)
    plot_hist(outdir, name, plot_cfg, y_train, y_test, pred_train, pred_test)
    plot_params_vs_mae(outdir, plot_cfg, trials, list(entry["spec"]))

    elapsed = time_mod.time() - t1
    printlog("task end...")
    print("wall time (s): %.3f" % elapsed)


def run_stacking(cfg, registry):
    """StackingCVRegressor using previously trained base-model pkls."""
    import joblib
    from sklearn.linear_model import LinearRegression
    from sklearn.model_selection import KFold, train_test_split, cross_val_score
    from mlxtend.regressor import StackingCVRegressor

    split = cfg["split"]
    random_state = split["random_state"]

    printlog("step1: reading data...")
    t1 = time_mod.time()
    x, y = load_data(cfg)
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=split["test_size"], shuffle=True,
        random_state=random_state,
    )

    printlog("step2: initializing models...")
    base_names = cfg["stacking"]["base_models"]
    estimators, labels = [], []
    for base in base_names:
        path = output_dir(cfg, base) / pkl_filename(cfg, base)
        estimators.append(joblib.load(str(path)))
        labels.append(base)

    model = StackingCVRegressor(
        regressors=estimators,
        meta_regressor=LinearRegression(),
        cv=10,
        random_state=random_state,
        use_features_in_secondary=True,
        n_jobs=-1,
    )

    print("10-fold cross validation scores:\n")
    for clf, label in zip(estimators + [model], labels + ["StackingCVLR"]):
        mae = -cross_val_score(
            clf, x_train, y_train, cv=10, scoring="neg_mean_absolute_error"
        ).mean()
        print("val.MAE: %0.2f [%s]" % (mae, label))

    printlog("step3: building and evaluating final model...")
    model.fit(x_train, y_train)
    pred_train, pred_test = evaluate(model, x_train, x_test, y_train, y_test)

    outdir = output_dir(cfg, "Stacking")
    joblib.dump(model, filename=str(outdir / cfg["output"]["stacking_pkl"]))

    plot_cfg = cfg["plot"]
    plt.style.use("bmh")
    plt.rcParams.update({"font.family": "sans-serif"})
    plot_scatter(outdir, "Stacking", plot_cfg, y_train, y_test,
                 pred_train, pred_test)
    plot_hist(outdir, "Stacking", plot_cfg, y_train, y_test,
              pred_train, pred_test)

    elapsed = time_mod.time() - t1
    printlog("task end...")
    print("wall time (s): %.3f" % elapsed)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def parse_model_arg(arg):
    tokens = [tok.strip() for tok in arg.split(",") if tok.strip()]
    models = []
    for tok in tokens:
        if tok == "all":
            models.extend(MODEL_ORDER)
        elif tok == "stacking":
            models.append("stacking")
        elif tok in MODEL_ORDER:
            models.append(tok)
        else:
            raise SystemExit(
                f"unknown model '{tok}'. Valid: {', '.join(MODEL_ORDER)}, all, stacking"
            )
    return models


def main():
    parser = argparse.ArgumentParser(
        description="Train MH/BDFE/VMH models with one unified workflow."
    )
    parser.add_argument("--target", required=True,
                        help="prediction target: MH | BDFE | VMH")
    parser.add_argument("--model", default="all",
                        help="comma-separated list, e.g. 'RF,DT' or "
                             "'all,stacking' (default: all)")
    args = parser.parse_args()

    cfg = load_config(args.target)
    apply_sklearnex(cfg.get("sklearnex", False))

    registry = build_registry(random_state=cfg["split"]["random_state"])

    for name in parse_model_arg(args.model):
        if name == "stacking":
            run_stacking(cfg, registry)
        else:
            run_model(cfg, registry, name)


if __name__ == "__main__":
    main()
