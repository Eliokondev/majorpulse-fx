"""Download Dukascopy bid candles at any minute timeframe for one instrument (round 7 research).

Usage: python scripts/export_smc_history.py XAU-USD XAUUSD 5 2020-01-01 out_dir/

Writes <out_dir>/<NAME>_M<minutes>.csv.gz and <NAME>_M<minutes>_gaps.txt.
Chunks are 31 days (M5) or 7 days (M1); failed chunks are listed, not hidden.
"""
from __future__ import annotations

import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.data_fetcher import _clean, fetch_dukascopy  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("export_smc")


def main(code: str, name: str, minutes: str, start: str, out_dir: str) -> None:
    m = int(minutes)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    step = timedelta(days=7 if m == 1 else 31)
    cursor = datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    chunks, gaps = [], []
    while cursor < end:
        stop = min(cursor + step, end)
        try:
            chunks.append(fetch_dukascopy(code, cursor, stop, minutes=m))
            log.info("%s M%d %s ok (%d rows)", code, m, cursor.date(), len(chunks[-1]))
        except Exception as exc:  # noqa: BLE001
            log.warning("%s M%d chunk %s failed: %s", code, m, cursor.date(), exc)
            gaps.append(f"{cursor.date()}..{stop.date()}")
        cursor = stop
    df = _clean(pd.concat(chunks)) if chunks else pd.DataFrame()
    if df.empty:
        raise SystemExit(f"no data for {code} M{m}")
    df.to_csv(out / f"{name}_M{m}.csv.gz", compression="gzip")
    (out / f"{name}_M{m}_gaps.txt").write_text("\n".join(gaps))
    log.info("%s M%d: %d rows %s -> %s, %d gaps", name, m, len(df), df.index[0], df.index[-1], len(gaps))


if __name__ == "__main__":
    main(*sys.argv[1:6])
