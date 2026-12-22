"""Pure-Python baseline forecasting and data-driven partial-month detection."""
from __future__ import annotations

import math
import statistics
from datetime import date
from typing import Any


def is_newest_month_partial(
    month_values: list[tuple[str, float]],
    *,
    today: date | None = None,
) -> bool:
    """Return True if the newest month is partial.

    A newest month is partial if:
      (a) it matches the calendar month of ``today``, OR
      (b) its activity is strictly under 50% of the median of the previous 3 months.
    A newest month that fails both tests is complete even if the calendar has moved on.
    """
    if not month_values:
        return False

    newest_month, newest_val = month_values[-1]
    ref_day = today or date.today()
    if str(newest_month)[:7] == ref_day.strftime("%Y-%m"):
        return True

    if len(month_values) >= 2:
        prev_vals = [float(v) for _, v in month_values[-4:-1]]
        if prev_vals:
            med = float(statistics.median(prev_vals))
            if med > 0 and float(newest_val) < 0.5 * med:
                return True

    return False


def advance_month_ym(base_month: str, steps: int) -> str:
    """Advance a 'YYYY-MM' or 'YYYY-MM-DD' month string by ``steps`` calendar months."""
    ym = str(base_month)[:7]
    year_s, month_s = ym.split("-")
    year = int(year_s)
    month = int(month_s) - 1 + steps
    out_year = year + (month // 12)
    out_month = (month % 12) + 1
    return f"{out_year:04d}-{out_month:02d}"


def forecast_next_months(values: list[float], horizon: int = 1) -> dict[str, Any]:
    """Compute a 50/50 blend of least-squares linear trend and 3-month trailing mean.

    Requires at least 4 complete monthly values; caps horizon at 3; clamps outputs >= 0.
    """
    n = len(values)
    if n < 4:
        return {"insufficient_data": True, "months_used": n}

    h = max(1, min(int(horizon or 1), 3))
    ys = [float(v) for v in values]
    xs = list(range(n))
    x_mean = (n - 1) / 2.0
    y_mean = sum(ys) / n
    denom = sum((x - x_mean) ** 2 for x in xs)
    slope = (sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denom) if denom > 0 else 0.0
    intercept = y_mean - slope * x_mean
    recent_mean = sum(ys[-3:]) / 3.0

    resid_std = 0.0
    if n >= 6:
        residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
        resid_std = math.sqrt(sum(r * r for r in residuals) / max(1, n - 2))

    forecast_list: list[float] = []
    low_list: list[float] = []
    high_list: list[float] = []

    for step in range(1, h + 1):
        future_x = (n - 1) + step
        trend_val = intercept + slope * future_x
        raw_pred = 0.5 * trend_val + 0.5 * recent_mean
        pred = max(0.0, round(raw_pred, 2))
        margin = (0.15 * pred) if n < 6 else resid_std
        low_val = max(0.0, round(pred - margin, 2))
        high_val = max(0.0, round(pred + margin, 2))
        forecast_list.append(pred)
        low_list.append(low_val)
        high_list.append(high_val)

    trend_pct_per_month = round((slope / y_mean) * 100.0, 2) if y_mean != 0 else 0.0

    return {
        "insufficient_data": False,
        "forecast": forecast_list,
        "low": low_list,
        "high": high_list,
        "method": "blended_linear_trend_and_3m_mean",
        "months_used": n,
        "trend_pct_per_month": trend_pct_per_month,
    }
