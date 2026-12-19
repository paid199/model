import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backtest as bt  # noqa: E402
import strategies  # noqa: E402


def make_bars(opens, closes, iid=None, start="2026-01-05 14:30"):
    idx = pd.date_range(start, periods=len(opens), freq="1min", tz="UTC")
    df = pd.DataFrame({"open": opens, "close": closes}, index=idx, dtype=float)
    df["high"] = df[["open", "close"]].max(axis=1)
    df["low"] = df[["open", "close"]].min(axis=1)
    if iid is not None:
        df["instrument_id"] = iid
    return df


COSTS = bt.CostModel(tick_size=1.0, multiplier=1.0, fee_per_unit=1.0, slip_ticks=0.5)


def test_hand_computed_round_trip():
    bars = make_bars([100, 102, 104, 101], [101, 103, 102, 105])
    target = pd.Series([1, 1, 0, 0], index=bars.index, dtype=float)
    r = bt.run(bars, target, COSTS)

    assert r.bars["position"].tolist() == [0, 1, 1, 0]
    assert r.bars["fill_price"].iloc[1] == 102.5          # buy at open + slip
    assert r.bars["fill_price"].iloc[3] == 100.5          # sell at open - slip
    # (100.5 - 102.5) - 2 fees = -4
    assert r.stats["net_pnl"] == pytest.approx(-4.0)
    assert r.stats["fees"] == pytest.approx(2.0)
    assert r.stats["slippage"] == pytest.approx(1.0)
    assert r.stats["gross_pnl"] == pytest.approx(-1.0)    # 101 - 102 at mid
    assert len(r.trades) == 1
    t = r.trades.iloc[0]
    assert t["net_pnl"] == pytest.approx(-4.0)
    assert (t["entry_price"], t["exit_price"]) == (102.5, 100.5)


def test_signal_fills_next_bar_not_same_bar():
    # Signal on bar 0 must not earn bar 0's move.
    bars = make_bars([100, 200, 200], [200, 200, 200])
    target = pd.Series([1, 1, 1], index=bars.index, dtype=float)
    r = bt.run(bars, target, bt.CostModel(multiplier=1))
    assert r.stats["net_pnl"] == 0.0


def test_costs_scale_with_size_and_bps():
    bars = make_bars([100, 100, 100], [100, 100, 100])
    target = pd.Series([3, 0, 0], index=bars.index, dtype=float)
    c = bt.CostModel(tick_size=0.01, multiplier=10, fee_per_unit=0.5, fee_bps=1, slip_bps=2)
    r = bt.run(bars, target, c)
    # 6 units traded; fee/unit = 0.5 + 1bp * 100 * 10 = 0.6; slip/unit = 2bp*100*10 = 0.2
    assert r.stats["fees"] == pytest.approx(6 * 0.6)
    assert r.stats["slippage"] == pytest.approx(6 * 0.2)
    assert r.stats["net_pnl"] == pytest.approx(-6 * 0.8)


def test_flip_splits_into_two_trades():
    bars = make_bars([100, 101, 99, 98, 97], [101, 100, 98, 97, 97])
    target = pd.Series([1, -1, -1, -1, -1], index=bars.index, dtype=float)
    r = bt.run(bars, target, COSTS)
    assert r.bars["trade"].tolist() == [0, 1, -2, 0, 1]
    assert list(r.trades["side"]) == ["long", "short"]
    # long: buy 101.5, sell 98.5 -> -3, fees 2
    assert r.trades["net_pnl"].iloc[0] == pytest.approx(-5.0)
    # short: sell 98.5, buy 97.5 -> +1, fees 2
    assert r.trades["net_pnl"].iloc[1] == pytest.approx(-1.0)
    assert r.trades["net_pnl"].sum() == pytest.approx(r.stats["net_pnl"])


def test_roll_skips_price_jump_and_charges_round_trip():
    bars = make_bars([100, 100, 120, 120], [100, 100, 120, 120], iid=[1, 1, 2, 2])
    target = pd.Series([1, 1, 1, 0], index=bars.index, dtype=float)
    r = bt.run(bars, target, COSTS)
    assert r.stats["gross_pnl"] == pytest.approx(0.0)       # 100 -> 120 jump ignored
    # entry + exit + 2 for roll = 4 units: fees 4, slip 2
    assert r.stats["fees"] == pytest.approx(4.0)
    assert r.stats["slippage"] == pytest.approx(2.0)
    assert r.stats["rolls_while_holding"] == 1


@pytest.mark.parametrize("name", sorted(strategies.REGISTRY))
def test_strategies_costs_reconcile(name):
    rng = np.random.default_rng(0)
    n = 3000
    close = 5000 + np.cumsum(rng.normal(0, 1, n))
    opens = np.concatenate([[5000], close[:-1]]) + rng.normal(0, 0.25, n)
    bars = make_bars(opens, close)
    target = strategies.REGISTRY[name](bars, fast=10, slow=50, lookback=30, z=1.5)

    free = bt.run(bars, target, bt.CostModel(multiplier=50))
    paid = bt.run(bars, target, bt.INSTRUMENTS["ES"])
    s = paid.stats
    assert free.stats["net_pnl"] - s["net_pnl"] == pytest.approx(s["fees"] + s["slippage"])
    assert free.stats["gross_pnl"] == pytest.approx(s["gross_pnl"])
    assert paid.trades["net_pnl"].sum() == pytest.approx(s["net_pnl"])
    assert paid.trades["fees"].sum() == pytest.approx(s["fees"])
    assert paid.bars["position"].iloc[-1] == 0


def test_rth_only_flat_outside_session():
    idx = pd.date_range("2026-01-05 13:00", "2026-01-05 22:00", freq="1min", tz="UTC")
    bars = pd.DataFrame({"open": 1.0, "close": 1.0, "high": 1.0, "low": 1.0}, index=idx)
    target = strategies.rth_only(bars, pd.Series(1.0, index=idx))
    r = bt.run(bars, target, bt.CostModel())
    held = r.bars.index[r.bars["position"] != 0].tz_convert("America/New_York")
    assert held.min().strftime("%H:%M") == "09:30"
    assert held.max().strftime("%H:%M") == "15:59"


def test_cli_end_to_end(tmp_path, capsys):
    rng = np.random.default_rng(1)
    close = 100 + np.cumsum(rng.normal(0, 0.1, 500))
    bars = make_bars(np.concatenate([[100], close[:-1]]), close)
    bars.index.name = "ts_event"
    bars["symbol"] = "ES.c.0"
    path = tmp_path / "bars.parquet"
    bars.to_parquet(path)
    out = tmp_path / "bars_out.csv"
    trades = tmp_path / "trades.csv"
    assert bt.main([str(path), "--strategy", "sma", "--fast", "5", "--slow", "20",
                    "--out", str(out), "--trades-out", str(trades)]) == 0
    printed = capsys.readouterr().out
    assert "net_pnl" in printed and "fees" in printed
    assert out.exists() and trades.exists()
