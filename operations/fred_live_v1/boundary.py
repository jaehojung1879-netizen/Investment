"""Observe, without changing, what the production model code receives. INACTIVE.

`pipeline.model.current_signal` is called unmodified. Only module attributes it looks up at call time are wrapped for the duration of one
call: the model factory (to record fit inputs) and the calibrated-probability helper (to record calibration and inference inputs). Both
delegate to the originals and return their results unchanged.
"""
from __future__ import annotations

from contextlib import contextmanager

from pipeline import model as M


@contextmanager
def record():
    store = {"fit": [], "calibration": [], "predict": []}
    real_new_model, real_calibrated = M._new_model, M._calibrated_proba
    base = type(real_new_model())

    class Recording(base):
        def fit(self, X, y):
            store["fit"].append((X.copy(), y.copy()))
            return super().fit(X, y)

        def predict_proba(self, X):
            store["predict"].append(X.copy())
            return super().predict_proba(X)

    def calibrated(model, cal_X, cal_y, target_X):
        store["calibration"].append((cal_X.copy(), cal_y.copy(), target_X.copy()))
        return real_calibrated(model, cal_X, cal_y, target_X)

    M._new_model, M._calibrated_proba = Recording, calibrated
    try:
        yield store
    finally:
        M._new_model, M._calibrated_proba = real_new_model, real_calibrated
