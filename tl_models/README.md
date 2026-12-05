# Transfer/delta-learning of the Pretrained BDFE Model

Adapting the pretrained XGB model (trained on `B3LYP-D3-BDFE` with the BDFE
descriptor set) to predict the BDFE of **other functionals** (e.g. `wb97xd`, `M06`). 

| Method | Note |
|--------|------|
| `tl` | **transfer learning**: continue training the pretrained model on the target functional's data|
| `deltal` | **delta-learning**: learn the residual `BDE_<func> - pred(pretrained)`, reconstruct by adding the pretrained predictions back |

**It requires a trained model as its input**, uses pre-split train/test files (subsets of the base train/test splits) and the OOS files.

## Required inputs

1. **Pretrained model**: 
   * `xgb_model.pkl` of the BDFE/XGB pipeline in `base_models/`(default: `../base_models/results/BDFE/XGB/xgb_model.pkl`, override with `--pretrained`).
2. **Data directory** (default: `../data`, override with `--data-dir`):
   * `TMH_train_tl.csv` / `TMH_test_tl.csv` — the
     pre-split train/test sets **with the functional BDFE columns** added
     (`BDFE_wb97xd`, `BDFE_M06`).
   * `oos_data.csv` — the OOS set.

## Usage

```bash
python train_transfer.py --method tl --func wb97xd
python train_transfer.py --method deltal --func M06
python train_transfer.py --method deltal --func M06 --n-iter 150
```

`--func` is the target functional column suffix (expects a `BDE_<func>`
column in all three CSVs). 

Each run prints MAE/RMSE/R2 on train, test and OOS (for `deltal`, first in residual space, then after reconstruction),
and writes to `results/`:

| File | Content |
|------|---------|
| `xgb_TL_<func>.pkl` | fine-tuned model (`tl`) |
| `xgb_deltaL_<func>.pkl` | residual model (`deltal`) |
| `pretrained_xgb_model.json` | snapshot of the pretrained model, the continuation point of the TL fit |

