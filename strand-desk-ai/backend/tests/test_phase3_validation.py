"""Gate 3: the report exists with real counts, the statistics match the stored trades, and
intra-bar ambiguity resolves as a loss."""
from __future__ import annotations

import json

import numpy as np
import pytest

from backend.config import DUCKDB_PATH, GATES, REPORT_PATH, TIERS
from backend.data.store import MarketStore
from backend.validation.backtester import LOSS, WIN, simulate
from backend.validation.run_audit import STATUS_PATH
from backend.validation.statistics import half_life_minutes, max_drawdown, profit_factor


@pytest.fixture(scope="module")
def result():
    assert REPORT_PATH.exists(), "run `python -m backend.validation.run_audit` first"
    assert STATUS_PATH.exists()
    return json.loads(STATUS_PATH.read_text())


@pytest.fixture(scope="module")
def store():
    s = MarketStore(read_only=True)
    yield s
    s.close()


def test_report_has_real_counts(result):
    text = REPORT_PATH.read_text()
    assert "Validation Report" in text and result["commit"] in text
    assert result["data"]["candidates"] > 1000
    for t in TIERS:
        assert result["data"]["resolved_by_tier"][t.name] > 500
        assert f"| {t.name} |" in text
    assert any(f["used"] for f in result["folds"]), "no walk-forward fold had enough training data"


def test_stats_match_stored_trades(result, store):
    run_id = result["run_id"]
    for t in TIERS:
        rows = store.query_pl("SELECT net_r, gross_r, cost_r, win, outcome FROM audit_trades WHERE run_id=? AND tier=?", [run_id, t.name])
        s = result["tiers"][t.name]
        assert rows.height == s["n"]
        if rows.height == 0:
            continue
        net = rows["net_r"].to_numpy()
        assert np.allclose(net, rows["gross_r"].to_numpy() - rows["cost_r"].to_numpy())
        assert abs(net.mean() - s["expectancy_r"]) < 1e-9
        assert abs(rows["win"].to_numpy().mean() - s["win_rate"]) < 1e-12
        assert (rows["win"].to_numpy() == (rows["outcome"].to_numpy() == WIN)).all()
        pf = profit_factor(net)
        assert s["profit_factor"] is None or pf is None or abs(pf - s["profit_factor"]) < 1e-9
        # positive expectancy <=> gains exceed losses
        assert (net.mean() > 0) == (net[net > 0].sum() > -net[net < 0].sum())
        wins = rows.filter(rows["win"] == 1)["gross_r"].to_numpy()
        assert np.allclose(wins, t.reward), "a win must realise exactly the tier's reward before costs"


def test_status_rules(result):
    for s in result["strategies"]:
        if s["n"] and s["expectancy_r"] is not None and s["expectancy_r"] <= 0:
            assert s["status"] == "RETIRED"
        if s["status"] == "PRODUCTION":
            tier = next(t for t in TIERS if t.name == s["tier"])
            assert s["n"] >= GATES.min_oos_trades
            assert tier.wr_low <= s["posterior"]["mean"] <= tier.wr_high
            assert s["profit_factor"] >= GATES.min_profit_factor and s["dsr"] >= GATES.min_dsr
        if s["status"] == "EXPERIMENTAL":
            assert s["failed_gates"], "an EXPERIMENTAL strategy must say which gate it failed"


def test_intrabar_ambiguity_is_a_loss_on_real_bars(store):
    bars = store.candles("BTC", "1h")
    o, h, l, c = (bars[x].to_numpy() for x in ("open", "high", "low", "close"))
    # find real bars wide enough on both sides of their open to hold a stop and a target
    room_up, room_dn = h - o, o - l
    idx = np.where((room_up > 0.3 * (h - l)) & (room_dn > 0.3 * (h - l)) & (h - l > 0))[0]
    idx = idx[(idx > 0) & (idx < len(o) - 30)][:50]
    assert len(idx) >= 10
    for direction in (1, -1):
        sig = idx - 1
        sd = 0.9 * np.minimum(room_up[idx], room_dn[idx])
        res = simulate(o, h, l, c, sig, np.full(len(idx), direction), sd, reward=1.0, max_hold=24)
        assert (res.outcome == LOSS).all()
        assert np.allclose(res.gross_r, -1.0)


def test_drawdown_and_half_life_helpers():
    r = np.array([1.0, -1.0, -1.0, 2.0, -1.0])
    assert max_drawdown(r) == 2.0
    assert half_life_minutes({0: 0.4, 1: 0.3, 2: 0.1, 4: 0.0}, 60) == pytest.approx(60 + 60 * (0.3 - 0.2) / 0.2)
    assert half_life_minutes({0: -0.1, 1: 0.2}, 60) == 0.0
