"""Independent plain re-implementation of H3 (pandas, own indicators), plus post-hoc description. Selects nothing."""
import sys, numpy as np, pandas as pd, polars as pl, study as S
raw = pl.read_parquet(sys.argv[1]); p = S.Panel(raw); lo = "2000-01-01"
def h3(sym, th=10, ex=5, stop=3.0, cost=1.5e-4, trend=True):
    g = pd.DataFrame(raw.filter(pl.col("symbol") == sym).sort("date").to_dict(as_series=False)); k = g.adj / g.close
    o, h, l, c = (g[x] * k for x in ("open", "high", "low", "close")); d = c.diff()
    a = 0.5; up = d.clip(lower=0).fillna(0).ewm(alpha=a, adjust=False).mean(); dn = (-d).clip(lower=0).fillna(0).ewm(alpha=a, adjust=False).mean()
    rsi = (100 * up / (up + dn)).fillna(50); s200, sx = c.rolling(200).mean(), c.rolling(ex).mean()
    tr = pd.concat([h, c.shift()], axis=1).max(axis=1) - pd.concat([l, c.shift()], axis=1).min(axis=1); atr = tr[1:].rolling(14).mean().reindex(tr.index)
    rf = {np.datetime64(x): v for x, v in zip(p.dates, p.rf)}; out = []; free = 200
    for i in range(200, len(c) - 1):
        if i < free or not ((c[i] > s200[i] or not trend) and rsi[i] < th): continue
        e = i + 1; px = o[e]; sl = px - stop * atr[i]; carry = 0; x = None
        for j in range(e, len(c)):
            carry += rf[np.datetime64(g.date[j])]
            if j > e and (c[j - 1] > sx[j - 1] or j - e >= 10): x, why, free = o[j], "rule", j; break
            if j > e and o[j] <= sl: x, why, free = o[j], "stop", j + 1; break
            if l[j] <= sl: x, why, free = sl, "stop", j + 1; break
        if x is None: break
        out.append((sym, str(g.date[e]), x / px - 1 - carry - 2 * cost, (x / px - 1 - carry - 2 * cost) * px / (stop * atr[i]), why, j - e))
    return out
mine = [t for s in S.ETF for t in h3(s) if t[1] >= lo]; ref = [t for t in S.pullback(p)[1] if t[1] >= lo and t[4] != "open"]
A = {(t[0], t[1]): t[2] for t in mine}; B = {(t[0], t[1]): t[2] for t in ref}
print("independent", len(A), "study", len(B), "same entries", len(A.keys() & B.keys()), "max return difference", f"{max(abs(A[k]-B[k]) for k in A.keys() & B.keys()):.5f}")
t = pd.DataFrame(mine, columns=["sym", "date", "ret", "R", "why", "days"]); t["yr"] = t.date.str[:4].astype(int)
def desc(x): return dict(n=len(x), win=round((x.ret > 0).mean(), 3), avg_ret_pct=round(100 * x.ret.mean(), 3), avg_R=round(x.R.mean(), 3), avg_win_R=round(x.R[x.ret > 0].mean(), 2), avg_loss_R=round(x.R[x.ret <= 0].mean(), 2), PF=round(x.ret[x.ret > 0].sum() / -x.ret[x.ret <= 0].sum(), 2), stopped=round((x.why == "stop").mean(), 3), days=round(x.days.mean(), 1))
print("ALL", desc(t))
for s, x in t.groupby("sym"): print(s, desc(x))
for a, b in ((2000, 2008), (2009, 2014), (2015, 2019), (2020, 2025)): print(a, b, desc(t[t.yr.between(a, b)]))
y = t.groupby("yr").ret.sum(); print("losing years", list(y[y < 0].index), "of", len(y)); print("distinct entry dates", t.date.nunique())
print("post-hoc robustness (not used to choose anything)")
for th in (5, 10, 15, 20):
    for ex in (3, 5, 10):
        q = pd.DataFrame([z for s in S.ETF for z in h3(s, th, ex) if z[1] >= lo], columns=t.columns[:6]); d = desc(q); print(f"RSI<{th} exit SMA{ex}:", d["n"], d["win"], "PF", d["PF"], "avg", d["avg_ret_pct"])
q = pd.DataFrame([z for s in S.ETF for z in h3(s, trend=False) if z[1] >= lo], columns=t.columns[:6]); print("no trend filter", desc(q))
w = max(A.keys() & B.keys(), key=lambda k: abs(A[k] - B[k])); print("largest difference", w, "independent (compounded)", round(A[w], 4), "study (summed daily)", round(B[w], 4), "| mean trade", round(np.mean(list(A.values())), 5), round(np.mean(list(B.values())), 5))
