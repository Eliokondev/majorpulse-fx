"""Render research/results/ROUND3_REPORT.md from the round-3 trade log (reporting only, no gating).

Every variant × pair row reports trades, raw and decided WR, PF, expectancy (R) and the Monte Carlo
p95 drawdown (1,000 shuffles, 1 % risk), for the whole development period and for its first 70 %
("IS") and last 30 % ("OOS") by date. The rules were fixed before the data was seen, so this split is
descriptive; the pre-registered gate is applied to the whole development period (see PREREGISTRATION.md).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import config as C  # noqa: E402
from engine.validator import monte_carlo, trade_stats  # noqa: E402

RES = Path(__file__).resolve().parent / "results"


def _fmt(st: dict, dd=None) -> list[str]:
    p = lambda x: "—" if x is None else f"{x * 100:.1f}%"  # noqa: E731
    return [str(st["trades"]), p(st["win_rate"]), p(st["decided_win_rate"]),
            "—" if st["profit_factor"] is None else f"{st['profit_factor']:.2f}",
            "—" if st["expectancy_r"] is None else f"{st['expectancy_r']:+.3f}",
            "—" if dd is None else f"{dd:.1f}%"]


def main() -> None:
    res = json.loads((RES / "dev_results.json").read_text())
    t = pd.read_csv(RES / "dev_trades.csv.gz", parse_dates=["time"])
    start, end = pd.Timestamp(res["period"][0]), pd.Timestamp(res["period"][1])
    split = start + (end - start) * 0.7
    lines = [f"# Research round 3: full results (development period {start.date()} → {end.date()})", "",
             f"Data: Dukascopy M15 bid, {res['data_range'][0][:10]} → {res['data_range'][1][:10]}. "
             f"Costs: round-trip spread per pair plus half-spread entry slippage (H1 families). "
             f"IS = {start.date()} → {split.date()}, OOS = {split.date()} → {end.date()} (descriptive split). "
             f"The sealed holdout ({end.date()} → now) was **not opened**: no variant passed development.", "",
             "## Pooled, per variant", "",
             "| Variant | Trades | Raw WR | Decided WR | PF | Exp. (R) | p-value | Worst-year MC p95 DD | IS PF | OOS PF | Trades/day | Dev gate |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for v, r in res["variants"].items():
        g = t[t["strategy"] == v]
        st = r["stats"]
        isd, oos = g[g["time"] < split], g[g["time"] >= split]
        worst = max((b["dd_p95"] for b in r["mc_blocks"] if b["dd_p95"] is not None), default=None)
        f = _fmt(st, worst)
        lines.append(f"| {v} {C.STRATEGY_NAMES.get(v, v)} | {' | '.join(f[:5])} | {r['p_value']:.4f} | {f[5]} | "
                     f"{trade_stats(isd['r'].tolist())['profit_factor']} | {trade_stats(oos['r'].tolist())['profit_factor']} | "
                     f"{r['trades_per_day']} | {'PASS' if r['pass'] else 'fail'} |")
    lines += ["", "## Per variant × pair", "",
              "MC = Monte Carlo p95 drawdown of that pair's own trade sequence over the whole development period.", ""]
    for v in res["variants"]:
        g = t[t["strategy"] == v]
        lines += [f"### {v} — {C.STRATEGY_NAMES.get(v, v)}", "",
                  "| Pair | Trades | Raw WR | Decided WR | PF | Exp. (R) | MC p95 DD | IS trades | IS dWR | IS PF | OOS trades | OOS dWR | OOS PF |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for pair in C.TRADEABLE:
            gp = g[g["pair"] == pair]
            if gp.empty:
                lines.append(f"| {C.PAIRS[pair].symbol} | 0 | not routed (rule skips this pair) | | | | | | | | | | |")
                continue
            st = trade_stats(gp["r"].tolist(), gp["status"].tolist())
            mc = monte_carlo(gp["r"].tolist())
            a, b = gp[gp["time"] < split], gp[gp["time"] >= split]
            sa, sb = trade_stats(a["r"].tolist(), a["status"].tolist()), trade_stats(b["r"].tolist(), b["status"].tolist())
            fa, fb = _fmt(sa), _fmt(sb)
            lines.append(f"| {C.PAIRS[pair].symbol}{' (G10)' if C.PAIRS[pair].g10 else ''} | "
                         f"{' | '.join(_fmt(st, mc['dd_p95']))} | {fa[0]} | {fa[2]} | {fa[3]} | {fb[0]} | {fb[2]} | {fb[3]} |")
        lines.append("")
    (RES / "ROUND3_REPORT.md").write_text("\n".join(lines))
    print("wrote", RES / "ROUND3_REPORT.md")


if __name__ == "__main__":
    main()
