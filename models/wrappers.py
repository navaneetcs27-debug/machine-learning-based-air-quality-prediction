"""Shared scaler and multi-horizon estimator wrappers for serialization."""

import numpy as np


class SimpleScaler:
    """StandardScaler implementing z = (x - mu) / sigma (Eq. 11)."""

    def __init__(self):
        self.mean_ = None
        self.scale_ = None

    def fit(self, X: np.ndarray):
        self.mean_ = np.mean(X, axis=0)
        std = np.std(X, axis=0)
        self.scale_ = np.where(std < 1e-8, 1.0, std)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        return (X - self.mean_) / self.scale_

    def fit_transform(self, X: np.ndarray) -> np.ndarray:
        return self.fit(X).transform(X)


class MultiHorizonWrapper:
    """Fits one regressor per forecast horizon (t+1 .. t+24)."""

    def __init__(self, estimator_cls, estimator_params: dict):
        self.estimator_cls = estimator_cls
        self.estimator_params = dict(estimator_params)
        self.estimators_ = []

    def fit(self, X: np.ndarray, Y: np.ndarray):
        self.estimators_ = []
        for h_idx in range(Y.shape[1]):
            est = self.estimator_cls(**self.estimator_params)
            est.fit(X, Y[:, h_idx])
            self.estimators_.append(est)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        preds = [est.predict(X) for est in self.estimators_]
        return np.column_stack(preds)
