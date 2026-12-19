"""Example strategies for backtest.py.

A strategy takes the bars DataFrame (plus keyword options) and returns a
target position per bar: +1 long, -1 short, 0 flat (scaled by --size later).
The value at bar t may use data up to and including bar t only; the engine
fills it at bar t+1's open.

To add one, write a function with this signature and add it to REGISTRY.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def sma_cross(bars: pd.DataFrame, fast: int = 20, slow: int = 100, **_) -> pd.Series:
    """Long when the fast SMA is above the slow SMA, short when below."""
    c = bars["close"]
    f, s = c.rolling(fast).mean(), c.rolling(slow).mean()
    sig = pd.Series(np.sign(f - s), index=bars.index)
    return sig.where(s.notna(), 0.0)


def mean_reversion(bars: pd.DataFrame, lookback: int = 60, z: float = 2.0, **_) -> pd.Series:
    """Fade moves of more than z standard deviations from the rolling mean;
    exit when price crosses back over the mean."""
    c = bars["close"]
    mu, sd = c.rolling(lookback).mean(), c.rolling(lookback).std()
    score = (c - mu) / sd
    sig = pd.Series(np.nan, index=bars.index)
    sig[score > z] = -1.0
    sig[score < -z] = 1.0
    # exit at the mean: flat once the score changes sign
    cross = np.sign(score) != np.sign(score.shift())
    sig[cross & sig.isna()] = 0.0
    return sig.ffill().fillna(0.0)


def buy_and_hold(bars: pd.DataFrame, **_) -> pd.Series:
    return pd.Series(1.0, index=bars.index)


def rth_only(bars: pd.DataFrame, target: pd.Series,
             start: str = "09:30", end: str = "16:00", tz: str = "America/New_York") -> pd.Series:
    """Zero the target so positions are only held during regular trading hours.

    target[t] is held during bar t+1, so this checks bar t+1's start time.
    """
    nxt = pd.Series(bars.index, index=bars.index).shift(-1)
    local = pd.DatetimeIndex(nxt).tz_convert(tz)
    tod = local.strftime("%H:%M")
    inside = (tod >= start) & (tod < end)
    return target.where(inside, 0.0)


REGISTRY = {
    "sma": sma_cross,
    "meanrev": mean_reversion,
    "hold": buy_and_hold,
}
