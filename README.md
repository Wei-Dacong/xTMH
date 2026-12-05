# xTMH
## Machine Learning for Transition Metal Hydride M-H Bond Property Predictions

This repository provides the code and data to create machine learning models for reliable predictions of transition metal hydride M-H bond properties, including **bond dissociation free energies (BDFE)**, **bond lengths (MH)** and **bond vibration (VMH)**. 

Three model categories are available, covering **from-scratch learning**, **transfer/delta-learning** and **physics-informed learning**. Each sub-directory  corresponding to a category is a self-contained pipeline with its own README.

| Directory | Purpose |
|-----------|---------|
| `data/` | Shared directory for input data|
| `base_models/` | **From-scratch learning** : 11 models (DT, GPR, KNN, KRR, Lasso, LGBM, NN, RF, SVR, XGB, Stacking) x 3 targets (BDFE / MH / VMH), one unified engine + one YAML config per target. See [`base_models/README.md`](base_models/README.md) |
| `pi_models/` | **Physics-informed learning** (delta/direct learning): RF/XGB based on `gxtb`/`orbmol` BDFE predictions. See [`pi_models/README.md`](pi_models/README.md) |
| `tl_models/` | **Transfer/delta-learning**: transfer learning (TL) and delta-learning of the pretrained BDFE XGB model to other functionals (`wb97xd`, `M06`). See [`tl_models/README.md`](transfer_learning/README.md) |
| `tools/` | Descriptor generation: shell scripts extracting metal/atom features from XYZ files and descriptor-collection helpers. |

