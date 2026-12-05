"""Model wrappers for delta learning."""

import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin


class DeltaReconstructWrapper(BaseEstimator, RegressorMixin):
    """Reconstruct DFT energies from delta predictions, for use with RandomizedSearchCV.

    The last column of X is always the baseline energy base:
    - fit: the inner model learns y - base (the delta target);
    - predict: inner prediction + base (i.e. fitted delta plus original data);
    - get_params/set_params are forwarded to the inner model so hyperparameter
      search works as usual.
    """

    def __init__(self, estimator):
        self.estimator = estimator

    def fit(self, X, y):
        self.estimator.fit(X[:, :-1], y - X[:, -1])
        return self

    def predict(self, X):
        return self.estimator.predict(X[:, :-1]) + X[:, -1]

    def get_params(self, deep=True):
        return {"estimator": self.estimator}

    def set_params(self, **params):
        params = dict(params)
        if "estimator" in params:
            self.estimator = params.pop("estimator")
        if params:
            self.estimator.set_params(**params)
        return self
