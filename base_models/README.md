# Unified Base Model Training (MH / BDFE / VMH)

Machine learning models for three prediction targets over the same
transition metal hydride dataset:

| Target | Meaning | Target column | Descriptors |
|--------|------------------------|---------------|-------------|
| **MH**  | M-H bond lengths (Å) | `MH` | 16 |
| **BDFE** | M-H bond dissociation free energy (kcal/mol) | `BDFE` | 25 |
| **VMH** | M-H bond vibration ($cm^{-1}$) | `VMH` | 19 |

11 models per target: DT, GPR, KNN, KRR, Lasso, LGBM, NN, RF, SVR, XGB
and StackingCVRegressor (built on top of
the saved base models).

## Layout

```
base_models/
├── configs/
│   ├── BDE.yaml        # target column, descriptors, plot labels, overrides
│   ├── MH.yaml
│   └── VMH.yaml
├── train_model.py      # unified engine (model registry + workflow + CLI)
└── results/            # created on run: results/<TARGET>/<MODEL>/
```

## Environment

Tested on python 3.8 with:

```
pip install numpy==1.23.0 mlxtend==0.20.0 scikit-learn==1.1.2 lightgbm==3.3.2 xgboost==2.0.0 hyperopt==0.2.5 joblib==1.2.0
pip install scikit-learn-intelex pandas pyyaml matplotlib
```

(`scikit-learn-intelex` is optional.)

## Usage

Run from the `base_models/` directory:

```bash
# one model
python train_model.py --target BDFE --model RF

# all ten base models
python train_model.py --target MH --model all

# everything, including StackingCVRegressor (needs the base-model pkls first)
python train_model.py --target VMH --model all,stacking

# stacking only, after the base models exist
python train_model.py --target BDFE --model stacking
```

Each run writes to `results/<TARGET>/<MODEL>/`:

| File | Content |
|------|---------|
| `<model>_model.pkl` | fitted model |
| `params-<MODEL>.png` | hyperopt trials: loss and sampled values |
| `<MODEL>.png` | predicted vs DFT scatter (train + test) |
| `Hist-<MODEL>.png` | prediction-error histogram |
| `paramsMAE.png` | hyper-parameter vs CV MAE |


