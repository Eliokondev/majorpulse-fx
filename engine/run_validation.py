"""Nightly walk-forward validation + auto-quarantine. Usage: python -m engine.run_validation"""
from __future__ import annotations

import json
import logging
import sys

from . import config as C
from . import data_fetcher as D
from . import paper_tracker as P
from .signal_engine import MarketContext
from .validator import run_validation


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("majorpulse.validation")
    m15 = {}
    for pair in C.PAIRS:
        log.info("history %s", pair)
        df = D.fetch_history_m15(pair, C.VALIDATION.history_months)
        if len(df) < 5000:
            if C.PAIRS[pair].g10 or C.PAIRS[pair].strategies:
                log.error("%s: insufficient history (%d bars)", pair, len(df))
                return 1
            log.warning("%s: insufficient history (%d bars); strength matrix runs without it", pair, len(df))
            continue
        m15[pair] = df
    ctx = MarketContext.from_m15(m15)   # backtest always uses the synthetic DXY (consistent source)
    ledger = P.load_ledger()
    result = run_validation(ctx, P.live_by_combo(ledger))
    C.PATHS.validation.parent.mkdir(parents=True, exist_ok=True)
    C.PATHS.validation.write_text(json.dumps(result, indent=1, default=str))
    s = result["summary"]
    log.info("validation done: %d ACTIVE / %d QUARANTINED", s["n_active"], s["n_quarantined"])
    for c in result["combos"]:
        o = c["oos"]
        log.info("  %-8s %s %-11s trades=%-4s WR=%s PF=%s %s", c["pair"], c["strategy"], c["status"],
                 o["trades"], o["win_rate"], o["profit_factor"], "; ".join(c["reasons"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
