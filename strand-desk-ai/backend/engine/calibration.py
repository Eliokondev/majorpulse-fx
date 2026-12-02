"""Triple R:R probability calibration.

Each tier (1:1, 1:1.5, 1:2) has its own LightGBM classifier predicting P(target before
stop). The raw score is mapped to a calibrated probability by isotonic regression fitted
on a later, purged slice of the training window. A selection threshold is chosen on that
same calibration slice only. Strategy-level win rates are then reported as Beta-Binomial
posteriors over out-of-sample trades, which is what the PRODUCTION gate reads.

Models serialise to JSON (LightGBM model string + isotonic knots) so live inference uses
exactly what validation produced and the files can be inspected by hand.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import lightgbm as lgb
import numpy as np
from scipy import stats
from sklearn.isotonic import IsotonicRegression

from backend.config import LIGHTGBM_PARAMS
from backend.engine.strategies import CATEGORICAL, FEATURES

MIN_SELECTED_CAL = 30


def _lgb_params() -> tuple[dict, int]:
    p = LIGHTGBM_PARAMS
    params = {
        "objective": p["objective"], "learning_rate": p["learning_rate"], "num_leaves": p["num_leaves"],
        "max_depth": p["max_depth"], "min_data_in_leaf": p["min_child_samples"],
        "bagging_fraction": p["subsample"], "bagging_freq": p["subsample_freq"],
        "feature_fraction": p["colsample_bytree"], "lambda_l2": p["reg_lambda"], "seed": p["random_state"],
        "num_threads": p["n_jobs"], "verbose": -1, "deterministic": True, "force_row_wise": True,
    }
    return params, int(p["n_estimators"])


@dataclass
class TierCalibrator:
    tier: str
    model_str: str = ""
    iso_x: list[float] = field(default_factory=list)
    iso_y: list[float] = field(default_factory=list)
    threshold: float = 1.01
    base_rate: float = 0.0
    n_fit: int = 0
    n_cal: int = 0
    cal_selected: int = 0
    cal_expectancy: float | None = None
    _booster: lgb.Booster | None = field(default=None, repr=False)

    # -------------------------------------------------------------- training
    def fit(self, x_fit: np.ndarray, y_fit: np.ndarray, x_cal: np.ndarray, y_cal: np.ndarray,
            r_cal: np.ndarray) -> "TierCalibrator":
        params, rounds = _lgb_params()
        cat_idx = [FEATURES.index(cn) for cn in CATEGORICAL]
        ds = lgb.Dataset(x_fit, label=y_fit, categorical_feature=cat_idx, free_raw_data=False)
        self._booster = lgb.train(params, ds, num_boost_round=rounds)
        self.model_str = self._booster.model_to_string()
        raw = self._booster.predict(x_cal)
        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(raw, y_cal)
        self.iso_x = [float(v) for v in iso.X_thresholds_]
        self.iso_y = [float(v) for v in iso.y_thresholds_]
        self.base_rate = float(np.mean(y_fit))
        self.n_fit, self.n_cal = int(len(y_fit)), int(len(y_cal))
        self._choose_threshold(self.predict(x_cal), r_cal)
        return self

    def _choose_threshold(self, p_cal: np.ndarray, r_cal: np.ndarray) -> None:
        """Pick the probability cut that maximises net expectancy on the calibration slice."""
        best_t, best_e, best_n = 1.01, 0.0, 0
        min_n = max(MIN_SELECTED_CAL, int(0.05 * len(p_cal)))
        for t in np.unique(np.quantile(p_cal, np.linspace(0.0, 0.95, 39))):
            sel = p_cal >= t
            n = int(sel.sum())
            if n < min_n:
                continue
            e = float(r_cal[sel].mean())
            if e > best_e:
                best_t, best_e, best_n = float(t), e, n
        self.threshold = best_t
        self.cal_selected = best_n
        self.cal_expectancy = best_e if best_n else None

    # -------------------------------------------------------------- inference
    def _model(self) -> lgb.Booster:
        if self._booster is None:
            self._booster = lgb.Booster(model_str=self.model_str)
        return self._booster

    def predict_raw(self, x: np.ndarray) -> np.ndarray:
        return self._model().predict(x)

    def predict(self, x: np.ndarray) -> np.ndarray:
        raw = self.predict_raw(x)
        if not self.iso_x:
            return raw
        return np.interp(raw, self.iso_x, self.iso_y)

    def select(self, p: np.ndarray) -> np.ndarray:
        return p >= self.threshold

    # -------------------------------------------------------------- persistence
    def to_dict(self) -> dict:
        return {"tier": self.tier, "model_str": self.model_str, "iso_x": self.iso_x, "iso_y": self.iso_y,
                "threshold": self.threshold, "base_rate": self.base_rate, "n_fit": self.n_fit, "n_cal": self.n_cal,
                "cal_selected": self.cal_selected, "cal_expectancy": self.cal_expectancy, "features": FEATURES}

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict()))

    @classmethod
    def load(cls, path: Path) -> "TierCalibrator":
        d = json.loads(path.read_text())
        if d.get("features") != FEATURES:
            raise ValueError(f"{path} was trained on a different feature list; rerun the audit")
        d.pop("features", None)
        return cls(**d)


def beta_posterior(wins: int, n: int, prior_a: float = 1.0, prior_b: float = 1.0, ci: float = 0.90) -> dict:
    """Beta-Binomial posterior for a win rate (uniform prior by default)."""
    a, b = prior_a + wins, prior_b + (n - wins)
    lo, hi = stats.beta.ppf([(1 - ci) / 2, 1 - (1 - ci) / 2], a, b)
    return {"mean": a / (a + b), "ci_low": float(lo), "ci_high": float(hi), "alpha": a, "beta": b, "n": n, "wins": wins}


def reliability_curve(p: np.ndarray, y: np.ndarray, bins: int = 10) -> list[dict]:
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for i in range(bins):
        m = (p >= edges[i]) & ((p < edges[i + 1]) if i < bins - 1 else (p <= edges[i + 1]))
        if m.sum() == 0:
            continue
        out.append({"bin_low": float(edges[i]), "bin_high": float(edges[i + 1]), "n": int(m.sum()),
                    "mean_predicted": float(p[m].mean()), "observed": float(y[m].mean())})
    return out
