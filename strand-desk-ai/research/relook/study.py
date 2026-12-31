"""Runs the four pre-registered hypotheses. Usage: study.py DAILY.parquet [--holdout HOLDOUT.parquet H1,H3]"""
import sys, json, math
import numpy as np, polars as pl

ETF = ["SPY", "QQQ", "DIA", "EWG", "EWU"]; GOLD = ["GLD"]
FX = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "NZDUSD", "AUDUSD"]
CRYPTO = ["BTC", "ETH", "SOL", "LTC", "BNB", "NEAR", "UNI", "DOGE", "HYPE", "XRP", "LINK", "AVAX"]
CLASSES = {"etf": ETF, "gold": GOLD, "fx": FX, "crypto": CRYPTO}
COST = {**{s: 1.5e-4 for s in ETF + GOLD}, **{s: 1e-4 for s in FX}, **{s: 5e-4 for s in CRYPTO}}
START = np.datetime64("2000-01-01"); YEAR = 252


def clean(df):
    """FX only. (1) Yahoo dates British-summer bars a day early: a week holding a Sunday bar moves forward one day.
    (2) Drop one-day spikes: a move over 4% that the next bar reverses to within 2%. Data errors, not trades."""
    fx = df.filter(pl.col("symbol").is_in(FX)); rest = df.filter(~pl.col("symbol").is_in(FX))
    wk = (pl.col("date") + pl.duration(days=1)).dt.truncate("1w")
    fx = fx.with_columns(wk.alias("wk")).with_columns((pl.col("date").dt.weekday() == 7).any().over("symbol", "wk").alias("early"))
    fx = fx.with_columns(pl.when("early").then(pl.col("date") + pl.duration(days=1)).otherwise(pl.col("date")).alias("date"))
    fx = fx.unique(["symbol", "date"], keep="last").sort("symbol", "date")
    r = (pl.col("adj") / pl.col("adj").shift(1).over("symbol") - 1).fill_null(0); q = (pl.col("adj").shift(-1).over("symbol") / pl.col("adj") - 1).fill_null(0)
    fx = fx.filter(~((r.abs() > .04) & (q.abs() > .04) & (r * q < 0) & ((r + q).abs() < .02))).drop("wk", "early")
    return pl.concat([rest, fx.select(rest.columns)]).sort("symbol", "date")


class Panel:
    def __init__(self, df):
        df = clean(df)
        df = df.filter(pl.col("date").dt.weekday() <= 5).with_columns((pl.col("adj") / pl.col("close")).alias("k"))
        self.dates = np.array(df.filter(pl.col("symbol") != "^IRX")["date"].unique().sort().to_list(), dtype="datetime64[D]")
        ix = {d: i for i, d in enumerate(self.dates)}
        self.syms = ETF + GOLD + FX + CRYPTO; n = len(self.dates)
        self.C = np.full((n, len(self.syms)), np.nan); self.O, self.H, self.L = (self.C.copy() for _ in range(3))
        for j, s in enumerate(self.syms):
            g = df.filter(pl.col("symbol") == s); i = [ix[np.datetime64(d)] for d in g["date"].to_list()]
            for M, c in ((self.C, "close"), (self.O, "open"), (self.H, "high"), (self.L, "low")):
                M[i, j] = (g[c] * g["k"]).to_numpy()
        r = df.filter(pl.col("symbol") == "^IRX"); rf = np.full(n, np.nan)
        for d, v in zip(r["date"].to_list(), r["close"].to_list()):
            if np.datetime64(d) in ix: rf[ix[np.datetime64(d)]] = v / 100 / YEAR
        self.rf = np.nan_to_num(ffill(rf[:, None])[:, 0]); self.CF = ffill(self.C)
        self.ret = np.zeros_like(self.CF); self.ret[1:] = np.nan_to_num(self.CF[1:] / self.CF[:-1] - 1)
        self.live = ~np.isnan(self.CF)
        self.j = {s: k for k, s in enumerate(self.syms)}


def ffill(a):
    a = a.copy()
    for i in range(1, len(a)): a[i] = np.where(np.isnan(a[i]), a[i - 1], a[i])
    return a


def finance(p, pos):
    """Daily financing charge given the position held into each day."""
    c = np.zeros(pos.shape)
    for s in ETF + GOLD: c[:, p.j[s]] = pos[:, p.j[s]] * p.rf          # shorts earn it, longs pay it (excess return)
    for s in CRYPTO: c[:, p.j[s]] = np.maximum(pos[:, p.j[s]], 0) * 0.10 / YEAR
    return c


def run_positions(p, target, mult=1.0):
    """target[t] decided on close t, traded at close t+1, earns from close t+1 on."""
    held = np.zeros_like(target); held[2:] = target[:-2]               # position held during day t
    cost = np.array([COST[s] for s in p.syms]) * mult
    trade = np.abs(np.diff(held, axis=0, prepend=0 * held[:1]))
    return (held * p.ret - finance(p, held) - trade * cost).sum(1), held


def sizing(p):
    n, m = p.CF.shape; vol = np.full((n, m), np.nan); lam = 1 - 2 / 61
    for j in range(m):
        v, k = np.nan, 0
        for i in range(1, n):
            if p.live[i - 1, j] and p.live[i, j]:
                r2 = p.ret[i, j] ** 2; v = r2 if k == 0 else lam * v + (1 - lam) * r2; k += 1
                if k >= 60: vol[i, j] = math.sqrt(v * YEAR)
    return np.minimum(0.10 / np.maximum(vol, 1e-6), 2.0)


def trend(p, long_only, passive=False):
    sz = sizing(p); n = len(p.dates); sig = np.full(p.CF.shape, np.nan)
    sig[252:] = np.mean([np.sign(p.CF[252:] / p.CF[252 - k:n - k] - 1) for k in (21, 63, 252)], axis=0)
    ok = ~np.isnan(sig) & ~np.isnan(sz)
    if passive: sig = np.where(ok, 1.0, np.nan)
    elif long_only: sig = np.maximum(sig, 0)
    w = np.zeros_like(sig); classes = {k: v for k, v in CLASSES.items() if not (long_only and k == "fx")}
    if passive and not long_only: classes = {k: v for k, v in CLASSES.items() if k != "fx"}
    cnt = {k: ok[:, [p.j[s] for s in v]].sum(1) for k, v in classes.items()}
    avail = sum((c > 0).astype(int) for c in cnt.values())
    for k, v in classes.items():
        for s in v:
            j = p.j[s]; w[:, j] = np.where(ok[:, j], np.nan_to_num(sig[:, j] * sz[:, j]) / np.maximum(cnt[k], 1) / np.maximum(avail, 1), 0)
    wd = (p.dates.astype("datetime64[D]").view("int64") - 4) % 7        # 0 = Monday
    out = np.zeros_like(w); cur = np.zeros(w.shape[1])
    for i in range(n):
        if i + 1 == n or wd[i + 1] < wd[i]: cur = w[i]                  # last trading day of the week
        out[i] = cur
    return out


def rsi2(c):
    d = np.diff(c, prepend=c[0]); u = np.maximum(d, 0); v = np.maximum(-d, 0); au = av = 0.0; r = np.full(len(c), 50.0)
    for i in range(1, len(c)):
        au = (au + u[i]) / 2; av = (av + v[i]) / 2; r[i] = 100 * au / (au + av) if au + av > 0 else 50
    return r


def pullback(p, mult=1.0):
    n = len(p.dates); port = np.zeros(n); trades = []; expo = np.zeros(n)
    for s in ETF:
        j = p.j[s]; idx = np.where(~np.isnan(p.C[:, j]))[0]; o, h, l, c = (M[idx, j] for M in (p.O, p.H, p.L, p.C)); rf = p.rf[idx]
        cs = np.cumsum(np.insert(c, 0, 0)); sma = lambda k: np.concatenate([np.full(k - 1, np.nan), (cs[k:] - cs[:-k]) / k])
        s200, s5, r = sma(200), sma(5), rsi2(c)
        tr = np.maximum(h[1:], c[:-1]) - np.minimum(l[1:], c[:-1]); atr = np.full(len(c), np.nan)
        if len(tr) >= 14: atr[14:] = np.convolve(tr, np.ones(14) / 14, "valid")[:len(c) - 14]
        i = 200; ck = COST[s] * mult
        while i < len(c) - 1:
            if not (c[i] > s200[i] and r[i] < 10): i += 1; continue
            exit_next = False; e = i + 1; px = o[e]; stop = px - 3 * atr[i]; prev = px; k = e; net = 0.0
            while True:
                if k > e and exit_next: x, why = o[k], "rule"
                elif k > e and o[k] <= stop: x, why = o[k], "stop"
                elif l[k] <= stop: x, why = stop, "stop"
                else: x = None
                day = ((x if x is not None else c[k]) / prev - 1) - rf[k] - (ck if k == e else 0) - (ck if x is not None else 0)
                port[idx[k]] += day / 5; expo[idx[k]] += .2; net += day
                if x is not None or k == len(c) - 1: break
                exit_next = c[k] > s5[k] or k - e + 1 >= 10; prev = c[k]; k += 1
            trades.append((s, str(p.dates[idx[e]]), net, net / (3 * atr[i] / px), why if x is not None else "open"))
            i = k if x is not None and why == "rule" else k + 1        # an exit at the open leaves that day's close usable
    return port, trades, expo


def turn_of_month(p, mult=1.0):
    n = len(p.dates); port = np.zeros(n); trades = []; expo = np.zeros(n)
    for s in ETF:
        j = p.j[s]; idx = np.where(~np.isnan(p.C[:, j]))[0]; c = p.C[idx, j]; mth = p.dates[idx].astype("datetime64[M]")
        for f in np.where(mth[1:] != mth[:-1])[0] + 1:                 # first trading day of the month
            a, b = f - 2, f + 2                                        # second-last day close -> third day close
            if a < 0 or b >= len(c): continue
            net = 0
            for k in range(a + 1, b + 1):
                day = c[k] / c[k - 1] - 1 - p.rf[idx[k]] - (COST[s] * mult if k in (a + 1, b) else 0)
                port[idx[k]] += day / 5; expo[idx[k]] += .2; net += day
            trades.append((s, str(p.dates[idx[a]]), net, None, "rule"))
    return port, trades, expo


def boot_p(x, draws=5000, block=21, seed=7):
    rng = np.random.default_rng(seed); n = len(x); m = np.empty(draws)
    for d in range(draws):
        new = rng.random(n) < 1 / block; new[0] = True; st = rng.integers(0, n, n); ids = np.arange(n)
        last = np.maximum.accumulate(np.where(new, ids, 0)); m[d] = x[(st[last] + ids - last) % n].mean()
    return float((m - x.mean() >= x.mean()).mean())


def alpha_t(y, b, lags=21):
    X = np.column_stack([np.ones(len(b)), b]); inv = np.linalg.inv(X.T @ X); beta = inv @ X.T @ y; u = (y - X @ beta)[:, None] * X
    S = u.T @ u
    for L in range(1, lags + 1): G = u[L:].T @ u[:-L]; S += (1 - L / (lags + 1)) * (G + G.T)
    return float(beta[0] * YEAR), float(beta[0] / math.sqrt((inv @ S @ inv)[0, 0])), float(beta[1])


def sharpe(x): return float(x.mean() / x.std() * math.sqrt(YEAR)) if x.std() > 0 else 0.0


def episodes(p, held):
    out = []
    for j in range(held.shape[1]):
        sgn = np.sign(held[:, j]); i = 0
        while i < len(sgn):
            if sgn[i] == 0: i += 1; continue
            k = i
            while k + 1 < len(sgn) and sgn[k + 1] == sgn[i]: k += 1
            out.append(float((held[i:k + 1, j] * p.ret[i:k + 1, j]).sum())); i = k + 1
    return np.array(out)


def evaluate(p, lo, hi=None):
    d = p.dates; hi = hi or d[-1] + 1; passive_etf = np.zeros(len(d))
    for s in ETF: passive_etf += np.where(p.live[:, p.j[s]], p.ret[:, p.j[s]] - p.rf, 0) / 5
    res = {}; series = {}
    for h in ("H1", "H2", "H3", "H4"):
        if h in ("H1", "H2"):
            w = trend(p, h == "H2"); x, held = run_positions(p, w); x2, _ = run_positions(p, w, 2.0); g, _ = run_positions(p, w, 0.0)
            b, _ = run_positions(p, trend(p, h == "H2", passive=True)); tr = episodes(p, held); pub = np.datetime64("2012-06-01")
        else:
            f = pullback if h == "H3" else turn_of_month
            x, t, expo = f(p); x2 = f(p, 2.0)[0]; g = f(p, 0.0)[0]; b = passive_etf; pub = np.datetime64("2009-01-01")
            tr = np.array([q[2] for q in t if lo <= np.datetime64(q[1]) < hi])
        first = np.argmax((np.abs(x) > 0) & (d >= lo)); m = (d >= max(lo, d[first])) & (d < hi)
        y = x[m]; eq = np.cumsum(y); a, ta, beta = alpha_t(y, b[m]); mp = m & (d >= pub)
        win, los = tr[tr > 0], tr[tr <= 0]
        r = dict(start=str(d[m][0]), end=str(d[m][-1]), ann_return=y.mean() * YEAR, ann_vol=y.std() * math.sqrt(YEAR), sharpe=sharpe(y),
                 gross_sharpe=sharpe(g[m]), max_dd=float((np.maximum.accumulate(np.r_[0, eq]) - np.r_[0, eq]).max()), boot_p=boot_p(y),
                 sharpe_post_pub=sharpe(x[mp]) if mp.any() else None, ann_return_2x_cost=x2[m].mean() * YEAR, alpha_ann=a, alpha_t=ta, beta=beta,
                 benchmark_sharpe=sharpe(b[m]), trades=len(tr), win_rate=float((tr > 0).mean()), payoff=float(win.mean() / -los.mean()),
                 profit_factor=float(win.sum() / -los.sum()))
        r["gates"] = {"sharpe>=0.5": r["sharpe"] >= .5, "boot_p<0.0125": r["boot_p"] < .0125, "post_pub>=0.3": (r["sharpe_post_pub"] or 0) >= .3,
                      "2x_cost>0": r["ann_return_2x_cost"] > 0, "alpha_t>2": ta > 2}
        r["pass"] = all(r["gates"].values()); res[h] = r; series[h] = x
    return res, series


if __name__ == "__main__":
    dev = pl.read_parquet(sys.argv[1])
    if "--holdout" in sys.argv:
        k = sys.argv.index("--holdout"); which = sys.argv[k + 2].split(",")
        p = Panel(pl.concat([dev, pl.read_parquet(sys.argv[k + 1])])); res, _ = evaluate(p, np.datetime64("2025-12-01"))
        res = {h: res[h] for h in which}
    else:
        assert dev["date"].max().isoformat() < "2025-12-01"; p = Panel(dev); res, _ = evaluate(p, START)
    print(json.dumps(res, indent=1, default=lambda v: v.item()))
