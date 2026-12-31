"""Fetch Yahoo daily history, split at the sealed holdout date. Usage: fetch_daily.py OUTDIR"""
import sys, time, pathlib, datetime as dt
import httpx, polars as pl
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
CR = {"BTC": "BTC-USD", "ETH": "ETH-USD", "SOL": "SOL-USD", "LTC": "LTC-USD", "BNB": "BNB-USD", "NEAR": "NEAR-USD",
      "UNI": "UNI7083-USD", "DOGE": "DOGE-USD", "HYPE": "HYPE32196-USD", "XRP": "XRP-USD", "LINK": "LINK-USD", "AVAX": "AVAX-USD"}
T = {**{x: x for x in ("SPY", "QQQ", "DIA", "EWG", "EWU", "GLD", "^IRX")},
     **{x: x + "=X" for x in ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "NZDUSD", "AUDUSD")}, **CR}
SPLIT = dt.date(2025, 12, 1)
out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
frames = []
with httpx.Client(headers=UA, timeout=40) as c:
    for name, tick in T.items():
        for k in range(5):
            r = c.get(f"https://query2.finance.yahoo.com/v8/finance/chart/{tick}",
                      params={"period1": 0, "period2": int(time.time()), "interval": "1d", "events": "div,splits"})
            if r.status_code == 200: break
            time.sleep(3 * (k + 1))
        r.raise_for_status()
        x = r.json()["chart"]["result"][0]; q = x["indicators"]["quote"][0]
        off = x["meta"].get("gmtoffset", 0)
        adj = x["indicators"].get("adjclose", [{}])[0].get("adjclose") or q["close"]
        d = pl.DataFrame({"date": [dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date() for t in x["timestamp"]],
                          **{k: q[k] for k in ("open", "high", "low", "close")}, "adj": adj}, strict=False)
        d = d.drop_nulls().unique("date", keep="last").sort("date").with_columns(pl.lit(name).alias("symbol"))
        d = d.filter(pl.col("date") < dt.datetime.now(dt.timezone.utc).date())
        print(name, d.height, d["date"][0], d["date"][-1], flush=True); frames.append(d); time.sleep(0.5)
a = pl.concat(frames)
a.filter(pl.col("date") < SPLIT).write_parquet(out / "daily_dev.parquet")
a.filter(pl.col("date") >= SPLIT).write_parquet(out / "daily_HOLDOUT_SEALED.parquet")
