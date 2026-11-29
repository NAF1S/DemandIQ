"""Intermittent-demand forecaster using the Syntetos-Boylan Approximation (SBA)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.models.base import BaseForecaster, ForecastResult
from app.models.features import TARGET


class CrostonSBAForecaster(BaseForecaster):
    """Separately smooths non-zero demand size and inter-demand interval.

    Applies the Syntetos-Boylan bias correction ``(1 - alpha / 2)`` so
    intermittent SKU forecasts stay unbiased over multi-day horizons.
    """

    name = "croston"
    version = "croston-sba-v1"
    min_rows = 7

    def __init__(self, alpha: float = 0.15, interval_z: float = 1.96) -> None:
        super().__init__()
        self.alpha = float(alpha)
        self.interval_z = float(interval_z)
        self._rate = 0.0
        self._sigma = 0.5
        self._last_date: date | None = None

    def _fit(self, frame: pd.DataFrame) -> None:
        values = frame[TARGET].to_numpy(dtype=float)
        nonzero_idx = np.flatnonzero(values > 0)

        if len(nonzero_idx) == 0:
            self._rate = 0.0
            self._sigma = 0.25
            self._last_date = frame["ds"].max().date()
            return

        # Initialize demand size and inter-arrival interval from observed non-zero events
        z = float(values[nonzero_idx[0]])
        p = float(nonzero_idx[0] + 1)
        prev = int(nonzero_idx[0])

        for idx in nonzero_idx[1:]:
            interval = float(idx - prev)
            z = self.alpha * float(values[idx]) + (1.0 - self.alpha) * z
            p = self.alpha * interval + (1.0 - self.alpha) * p
            prev = int(idx)

        self._rate = max(0.0, (1.0 - self.alpha / 2.0) * (z / max(p, 1.0)))
        self._sigma = max(float(np.std(values - self._rate)), 0.25)
        self._last_date = frame["ds"].max().date()

    def _predict(self, periods: int, frame: pd.DataFrame) -> list[ForecastResult]:
        if self._last_date is None:
            raise RuntimeError("Croston SBA model is not fitted.")

        results: list[ForecastResult] = []
        margin = self.interval_z * self._sigma

        for step in range(1, periods + 1):
            forecast_date = self._last_date + timedelta(days=step)
            predicted = self._rate
            results.append(
                ForecastResult(
                    forecast_date=forecast_date,
                    predicted_quantity=round(predicted, 4),
                    lower_bound=round(max(0.0, predicted - margin), 4),
                    upper_bound=round(predicted + margin, 4),
                )
            )

        return results

    def get_hyperparameters(self) -> dict:
        return {
            "alpha": self.alpha,
            "interval_z": self.interval_z,
            "rate": round(self._rate, 6),
        }
