#!/usr/bin/env python3
"""Bar-by-bar backtester for 1-minute OHLCV data, with fees and slippage.

Execution model (no look-ahead):
  * A strategy sees bars up to and including bar t and returns a target
    position for each bar (in contracts/shares, may be fractional or negative).
  * The target chosen on bar t's close is filled at bar t+1's OPEN, moved
    against you by the slippage: buys fill at open + slip, sells at open - slip.
  * Slippage per unit = slip_ticks * tick_size + slip_bps/1e4 * price.
  * Fees per unit traded = fee_per_unit + fee_bps/1e4 * price * multiplier.
  * Bar P&L = old_pos * (open - prev_close) * mult        (gap while holding)
            + new_pos * (close - open) * mult              (rest of the bar)
            - |trade| * slip * mult                        (slippage cost)
            - fees
  * Contract rolls (instrument_id changes, as in Databento continuous symbols
    like ES.c.0): the price jump between contracts is NOT counted as P&L, and
    a held position pays a round trip of fees + slippage to roll.

Usage:
    python backtest.py ohlcv_1m.parquet --instrument ES --strategy sma --fast 20 --slow 100
    python backtest.py data.csv --tick-size 0.01 --multiplier 1 --fee-per-unit 0.005 --slip-ticks 1
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

import strategies


# ---------------------------------------------------------------------------
# Cost model
# ---------------------------------------------------------------------------

@dataclass
class CostModel:
    tick_size: float = 0.25
    multiplier: float = 50.0          # $ per 1.0 point per contract
    fee_per_unit: float = 0.0         # $ per contract/share, per side
    fee_bps: float = 0.0              # bps of notional, per side
    slip_ticks: float = 0.0           # ticks against you, per side
    slip_bps: float = 0.0             # bps of price against you, per side

    def slip_points(self, price: np.ndarray) -> np.ndarray:
        """Slippage per unit, in price points."""
        return self.slip_ticks * self.tick_size + self.slip_bps / 1e4 * price

    def fee_dollars(self, units: np.ndarray, price: np.ndarray) -> np.ndarray:
        """Fees in $ for trading |units| at price."""
        units = np.abs(units)
        return units * (self.fee_per_unit + self.fee_bps / 1e4 * price * self.multiplier)


# Rough per-side defaults. Check them against your broker and exchange fees.
INSTRUMENTS: dict[str, CostModel] = {
    "ES":  CostModel(tick_size=0.25, multiplier=50, fee_per_unit=2.10, slip_ticks=1),
    "MES": CostModel(tick_size=0.25, multiplier=5, fee_per_unit=0.62, slip_ticks=1),
    "NQ":  CostModel(tick_size=0.25, multiplier=20, fee_per_unit=2.10, slip_ticks=1),
    "MNQ": CostModel(tick_size=0.25, multiplier=2, fee_per_unit=0.62, slip_ticks=1),
    "CL":  CostModel(tick_size=0.01, multiplier=1000, fee_per_unit=2.20, slip_ticks=1),
    "GC":  CostModel(tick_size=0.10, multiplier=100, fee_per_unit=2.20, slip_ticks=1),
    "EQUITY": CostModel(tick_size=0.01, multiplier=1, fee_per_unit=0.005, slip_ticks=1),
}


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------

@dataclass
class Result:
    bars: pd.DataFrame                 # per-bar position, fills, costs, P&L, equity
    trades: pd.DataFrame               # round trips
    stats: dict = field(default_factory=dict)

    def summary(self) -> str:
        width = max(len(k) for k in self.stats)
        lines = []
        for k, v in self.stats.items():
            if isinstance(v, float):
                s = f"{v:,.4f}" if abs(v) < 10 else f"{v:,.2f}"
            else:
                s = str(v)
            lines.append(f"{k:<{width}}  {s}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

def load_bars(path: str) -> pd.DataFrame:
    """Load bars written by pull_databento_1m.py (parquet or csv)."""
    if path.endswith(".csv"):
        df = pd.read_csv(path)
    else:
        df = pd.read_parquet(path)
    if "ts_event" in df.columns:
        df = df.set_index("ts_event")
    df.index = pd.to_datetime(df.index, utc=True)
    df = df.sort_index()
    missing = {"open", "high", "low", "close"} - set(df.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    if "symbol" in df.columns and df["symbol"].nunique() > 1:
        raise ValueError("file has several symbols; filter to one first: "
                         f"{sorted(df['symbol'].unique())[:10]}")
    return df


def run(bars: pd.DataFrame, target: pd.Series, costs: CostModel,
        initial_capital: float = 100_000.0, flatten_at_end: bool = True) -> Result:
    """Backtest a target-position series against bars.

    target[t] is the position wanted after seeing bar t; it is filled at
    bars.open[t+1]. NaN targets mean "keep the current position".
    """
    if not target.index.equals(bars.index):
        raise ValueError("target must share the bars' index")

    o = bars["open"].to_numpy(float)
    c = bars["close"].to_numpy(float)
    n = len(bars)
    m = costs.multiplier

    tgt = target.ffill().fillna(0.0).to_numpy(float, copy=True)
    if flatten_at_end and n > 1:
        tgt[-2] = 0.0                        # filled at the last bar's open
    pos = np.zeros(n)
    pos[1:] = tgt[:-1]                       # held during bar t = decided at t-1
    prev = np.concatenate([[0.0], pos[:-1]])
    trade = pos - prev

    # Contract rolls
    if "instrument_id" in bars.columns:
        iid = bars["instrument_id"].to_numpy()
        roll = np.concatenate([[False], iid[1:] != iid[:-1]])
    else:
        roll = np.zeros(n, bool)

    prev_close = np.concatenate([[o[0]], c[:-1]])
    gap = np.where(roll, 0.0, o - prev_close)

    slip_pts = costs.slip_points(o)
    fill_px = o + np.sign(trade) * slip_pts

    gross = (prev * gap + pos * (c - o)) * m
    slip_cost = np.abs(trade) * slip_pts * m
    fees = costs.fee_dollars(trade, o)
    # Rolling a held position = close old contract + open new one
    roll_units = np.where(roll, 2 * np.abs(prev), 0.0)
    slip_cost += roll_units * slip_pts * m
    fees += costs.fee_dollars(roll_units, o)

    net = gross - slip_cost - fees
    equity = initial_capital + np.cumsum(net)

    out = pd.DataFrame({
        "open": o, "close": c, "target": tgt, "position": pos, "trade": trade,
        "fill_price": np.where(trade != 0, fill_px, np.nan), "roll": roll,
        "gross_pnl": gross, "slippage": slip_cost, "fees": fees,
        "net_pnl": net, "equity": equity,
    }, index=bars.index)

    trades = _round_trips(out, m)
    stats = _stats(out, trades, initial_capital)
    return Result(out, trades, stats)


def _round_trips(b: pd.DataFrame, mult: float) -> pd.DataFrame:
    """Split per-bar P&L and costs into round trips.

    A round trip runs from flat to flat; a flip (long -> short) closes one
    and opens the next on the same bar. On that bar the gap P&L and the
    closing share of the costs go to the old trade, the rest to the new one.
    Resizing without changing sign stays in the same trade.
    """
    pos = b["position"].to_numpy()
    n = len(pos)
    sign = np.sign(pos)
    prev_sign = np.concatenate([[0.0], sign[:-1]])
    starts = (sign != prev_sign) & (sign != 0)
    id_new = np.where(sign != 0, np.cumsum(starts), 0)
    id_old = np.concatenate([[0], id_new[:-1]])
    n_trades = int(id_new.max()) if n else 0
    if n_trades == 0:
        return pd.DataFrame(columns=["entry_time", "exit_time", "side", "max_size", "entry_price",
                                     "exit_price", "bars", "fees", "slippage", "net_pnl"])

    prev = np.concatenate([[0.0], pos[:-1]])
    gap = np.where(b["roll"].to_numpy(), 0.0, b["open"].to_numpy() - np.concatenate([[np.nan], b["close"].to_numpy()[:-1]]))
    gap = np.nan_to_num(gap)
    gap_pnl = prev * gap * mult
    body_pnl = pos * (b["close"].to_numpy() - b["open"].to_numpy()) * mult
    fees = b["fees"].to_numpy()
    slip = b["slippage"].to_numpy()
    trade = np.abs(b["trade"].to_numpy())

    # Share of this bar's costs that belongs to the closing trade
    changed = id_old != id_new
    old_share = np.where(changed, np.divide(np.abs(prev), trade, out=np.ones(n), where=trade > 0), 1.0)
    old_share = np.where(id_old == 0, 0.0, old_share)

    net = np.zeros(n_trades + 1)
    f_acc = np.zeros(n_trades + 1)
    s_acc = np.zeros(n_trades + 1)
    np.add.at(net, id_old, gap_pnl - old_share * (fees + slip))
    np.add.at(net, id_new, body_pnl - (1 - old_share) * (fees + slip))
    np.add.at(f_acc, id_old, old_share * fees)
    np.add.at(f_acc, id_new, (1 - old_share) * fees)
    np.add.at(s_acc, id_old, old_share * slip)
    np.add.at(s_acc, id_new, (1 - old_share) * slip)

    idx = b.index
    fill = b["fill_price"].to_numpy()
    rows = []
    for tid in range(1, n_trades + 1):
        held = np.flatnonzero(id_new == tid)
        exits = np.flatnonzero((id_old == tid) & changed)
        i0 = held[0]
        ix = exits[0] if len(exits) else None
        rows.append({
            "entry_time": idx[i0],
            "exit_time": idx[ix] if ix is not None else pd.NaT,
            "side": "long" if pos[i0] > 0 else "short",
            "max_size": float(np.abs(pos[held]).max()),
            "entry_price": fill[i0],
            "exit_price": fill[ix] if ix is not None else np.nan,
            "bars": len(held),
            "fees": f_acc[tid], "slippage": s_acc[tid], "net_pnl": net[tid],
        })
    return pd.DataFrame(rows)


def _stats(b: pd.DataFrame, trades: pd.DataFrame, capital: float) -> dict:
    eq = b["equity"]
    dd = eq - eq.cummax()
    daily = b["net_pnl"].resample("1D").sum()
    daily = daily[b["position"].resample("1D").count() > 0]   # days with data
    rets = daily / capital
    sharpe = float(np.sqrt(252) * rets.mean() / rets.std()) if rets.std() > 0 else float("nan")
    gross, fees, slip = b["gross_pnl"].sum(), b["fees"].sum(), b["slippage"].sum()
    n_tr = len(trades)
    wins = int((trades["net_pnl"] > 0).sum()) if n_tr else 0
    return {
        "start": str(b.index[0]), "end": str(b.index[-1]), "bars": len(b),
        "gross_pnl": float(gross), "fees": float(fees), "slippage": float(slip),
        "net_pnl": float(b["net_pnl"].sum()),
        "costs_pct_of_gross": float((fees + slip) / abs(gross) * 100) if gross else float("nan"),
        "return_pct": float(b["net_pnl"].sum() / capital * 100),
        "max_drawdown": float(dd.min()),
        "max_drawdown_pct": float((dd / eq.cummax()).min() * 100),
        "sharpe_daily_ann": sharpe,
        "units_traded": float(b["trade"].abs().sum()),
        "rolls_while_holding": int((b["roll"] & (b["position"].shift(fill_value=0) != 0)).sum()),
        "round_trips": n_tr,
        "win_rate_pct": float(wins / n_tr * 100) if n_tr else float("nan"),
        "avg_trade_net": float(trades["net_pnl"].mean()) if n_tr else float("nan"),
        "time_in_market_pct": float((b["position"] != 0).mean() * 100),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("data", help="parquet/csv of 1-minute bars (from pull_databento_1m.py)")
    p.add_argument("--instrument", choices=sorted(INSTRUMENTS), default="ES",
                   help="cost/contract preset (default ES); flags below override it")
    p.add_argument("--tick-size", type=float)
    p.add_argument("--multiplier", type=float)
    p.add_argument("--fee-per-unit", type=float, help="$ per contract/share per side")
    p.add_argument("--fee-bps", type=float, help="bps of notional per side")
    p.add_argument("--slip-ticks", type=float, help="ticks of slippage per side")
    p.add_argument("--slip-bps", type=float, help="bps of slippage per side")
    p.add_argument("--no-costs", action="store_true", help="zero fees and slippage (for comparison)")
    p.add_argument("--capital", type=float, default=100_000.0)
    p.add_argument("--size", type=float, default=1.0, help="contracts/shares per signal unit")
    p.add_argument("--strategy", choices=sorted(strategies.REGISTRY), default="sma")
    p.add_argument("--fast", type=int, default=20)
    p.add_argument("--slow", type=int, default=100)
    p.add_argument("--lookback", type=int, default=60)
    p.add_argument("--z", type=float, default=2.0)
    p.add_argument("--long-only", action="store_true")
    p.add_argument("--rth-only", action="store_true", help="only hold 09:30-16:00 New York time; flat otherwise")
    p.add_argument("--out", help="write per-bar results to this csv")
    p.add_argument("--trades-out", help="write round trips to this csv")
    a = p.parse_args(argv)

    base = INSTRUMENTS[a.instrument]
    costs = CostModel(**{k: v for k, v in base.__dict__.items()})
    for flag, attr in [("tick_size", "tick_size"), ("multiplier", "multiplier"),
                       ("fee_per_unit", "fee_per_unit"), ("fee_bps", "fee_bps"),
                       ("slip_ticks", "slip_ticks"), ("slip_bps", "slip_bps")]:
        if getattr(a, flag) is not None:
            setattr(costs, attr, getattr(a, flag))
    if a.no_costs:
        costs.fee_per_unit = costs.fee_bps = costs.slip_ticks = costs.slip_bps = 0.0

    bars = load_bars(a.data)
    target = strategies.REGISTRY[a.strategy](bars, **vars(a)) * a.size
    if a.long_only:
        target = target.clip(lower=0)
    if a.rth_only:
        target = strategies.rth_only(bars, target)

    res = run(bars, target, costs, initial_capital=a.capital)
    print(f"costs: {costs}")
    print(res.summary())
    if a.out:
        res.bars.to_csv(a.out)
    if a.trades_out:
        res.trades.to_csv(a.trades_out, index=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
