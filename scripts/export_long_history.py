"""Download long Dukascopy M15 bid history for one Dukascopy instrument (research only).

Usage: python scripts/export_long_history.py EUR-AUD 2019-01-01 out_dir/

Writes <out_dir>/<EURAUD>_M15.csv.gz. Monthly chunks, each retried; a chunk that still
fails is logged and listed in <out_dir>/<EURAUD>_gaps.txt so gaps are visible, not hidden.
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
log = logging.getLogger("export")


def main(code: str, start: str, out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    key = code.replace("-", "")
    cursor = datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    chunks, gaps = [], []
    while cursor < end:
        stop = min(cursor + timedelta(days=31), end)
        try:
            chunks.append(fetch_dukascopy(code, cursor, stop))
            log.info("%s %s ok (%d rows)", code, cursor.date(), len(chunks[-1]))
        except Exception as exc:  # noqa: BLE001
            log.warning("%s chunk %s failed: %s", code, cursor.date(), exc)
            gaps.append(f"{cursor.date()}..{stop.date()}")
        cursor = stop
    df = _clean(pd.concat(chunks)) if chunks else pd.DataFrame()
    if df.empty:
        raise SystemExit(f"no data for {code}")
    df.to_csv(out / f"{key}_M15.csv.gz", compression="gzip")
    (out / f"{key}_gaps.txt").write_text("\n".join(gaps))
    log.info("%s: %d rows %s -> %s, %d gaps", code, len(df), df.index[0], df.index[-1], len(gaps))


if __name__ == "__main__":
    main(*sys.argv[1:4])
