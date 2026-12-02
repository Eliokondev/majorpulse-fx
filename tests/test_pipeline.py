"""Offline end-to-end test: validation -> scan -> paper tracking on synthetic data.

Run: python -m pytest -q tests   (or: python tests/test_pipeline.py)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MAJORPULSE_DATA_DIR", tempfile.mkdtemp())

from engine import config as C  # noqa: E402
from engine import data_fetcher as D  # noqa: E402
from engine import indicators as I  # noqa: E402
from engine import signal_engine as S  # noqa: E402
from tests.synthetic import make_market  # noqa: E402

MARKET = make_market(18, seed=3)


def _patch():
    D.fetch_history_m15 = lambda pair, months: MARKET[pair]
    D.fetch_live_m15 = lambda pair, days=60: (MARKET[pair].iloc[-60 * 96:], "synthetic")
    D.fetch_dxy_h1 = lambda m15: (D.resample(D.synthetic_dxy(m15), "1h"), "synthetic")
    D.fetch_calendar = lambda: {"ok": True, "source": "test", "events": [
        {"time": (pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=3)).isoformat(), "currency": "USD",
         "title": "Non-Farm Employment Change", "forecast": "", "previous": ""}]}


def test_indicators_no_lookahead():
    df = MARKET["EURUSD"].iloc[:3000]
    h1 = D.resample(df, "1h")
    a = I.align_htf(h1["close"].rename("c"), df.index, 60)["c"]
    # M15 bar at 10:45 closes at 11:00 and may see the 10:00 H1 bar; the 10:30 bar may not.
    t = df.index[(df.index.hour == 10) & (df.index > df.index[0] + pd.Timedelta(days=1))][0].normalize() \
        + pd.Timedelta(hours=10)   # a full day, so the 09:00 H1 bar exists
    assert a.loc[t + pd.Timedelta(minutes=45)] == h1["close"].loc[t]
    assert a.loc[t + pd.Timedelta(minutes=30)] == h1["close"].loc[t - pd.Timedelta(hours=1)]


def test_rr_resolver_never_forces():
    # Barrier only 0.7R away -> reject (floor is 1:0.8).
    assert S.resolve_rr("EURUSD", "B", 1, 1.1000, 1.0990, [(1.10085, "PDH")], True) is None
    # 1.1R of runway -> 1:1.0.
    assert S.resolve_rr("EURUSD", "B", 1, 1.1000, 1.0990, [(1.10125, "PDH")], True)["tier"] == "1:1.0"
    # Tier cap banks profit below the runway, never beyond it.
    r = S.resolve_rr("EURUSD", "B", 1, 1.1000, 1.0990, [(1.1030, "PDH")], True, max_tier=1.0)
    assert r["tier"] == "1:1.0" and abs(r["tp"] - 1.1010) < 1e-9
    # 1.6R of runway -> 1:1.5, never 1:2.0.
    r = S.resolve_rr("EURUSD", "B", 1, 1.1000, 1.0990, [(1.10175, "PDH")], True)
    assert r["tier"] == "1:1.5" and abs(r["tp"] - 1.1015) < 1e-9
    # 2.5R of runway but no trend unlock -> capped at 1:1.5.
    r = S.resolve_rr("EURUSD", "A", -1, 1.1000, 1.1010, [(1.0973, "Asian Low")], False)
    assert r["tier"] == "1:1.5"
    r = S.resolve_rr("EURUSD", "A", -1, 1.1000, 1.1010, [(1.0973, "Asian Low")], True)
    assert r["tier"] == "1:2.0" and r["breakeven"]


def test_walk_trade_breakeven():
    idx = pd.date_range("2026-03-02 08:00", periods=6, freq="15min", tz="UTC")
    bars = pd.DataFrame({"open": [1.1, 1.1, 1.101, 1.1005, 1.0995, 1.0995],
                         "high": [1.1005, 1.1011, 1.1012, 1.1008, 1.1, 1.1],
                         "low": [1.0995, 1.0998, 1.1003, 1.0999, 1.0990, 1.099],
                         "close": [1.1, 1.101, 1.1005, 1.1, 1.0995, 1.0995]}, index=idx)
    s = dict(pair="EURUSD", direction=1, entry=1.1, sl=1.099, tp=1.102, signal_time=idx[0].isoformat(),
             fill_deadline=idx[0].isoformat(), expiry=(idx[0] + pd.Timedelta(hours=8)).isoformat(),
             entry_type="MARKET", breakeven_at_1r=True)
    res = S.walk_trade(s, bars)
    assert res["status"] == "BE_HIT" and res["r"] < 0  # spread makes a scratch slightly negative


def test_full_pipeline():
    _patch()
    from engine import run_scan, run_validation
    assert run_validation.main() == 0
    val = json.loads(C.PATHS.validation.read_text())
    assert len(val["combos"]) == sum(len(m.strategies) for m in C.PAIRS.values())
    # Spec v3: modules disproven by the pooled 22-pair test can never come out ACTIVE.
    assert all(c["status"] == "QUARANTINED" for c in val["combos"] if c["strategy"] in C.POOLED_QUARANTINE)
    assert val["pooled_research"] and len(val["pooled_research"]["variants"]) == 12
    # Force every combo ACTIVE so the live path is exercised end to end.
    for c in val["combos"]:
        c["status"] = "ACTIVE"
        c["oos"]["win_rate"] = c["oos"]["win_rate"] or 0.6
    C.PATHS.validation.write_text(json.dumps(val, default=str))
    assert run_scan.main() == 0
    for p in (C.PATHS.signals, C.PATHS.strength, C.PATHS.status, C.PATHS.ledger):
        assert p.exists(), p
    assert len(list(C.PATHS.candles_dir.glob("*.json"))) == 20  # M15 + H1 per pair
    st = json.loads(C.PATHS.strength.read_text())
    assert set(st["scores"]) == set(C.CURRENCIES)


def test_m30_features():
    ctx = S.MarketContext.from_m15({p: MARKET[p].iloc[-8000:] for p in MARKET})
    f = ctx.features("EURJPY", "M30")
    assert f.attrs["tf_min"] == 30 and (f["t_close"] - f.index == pd.Timedelta(minutes=30)).all()
    S.generate_setups("EURJPY", "D", None, ctx, {"tf": "M30"})


if __name__ == "__main__":
    for name, fn in [(n, f) for n, f in list(globals().items()) if n.startswith("test_")]:
        fn()
        print("ok", name)
    print("data dir:", C.DATA_DIR)

