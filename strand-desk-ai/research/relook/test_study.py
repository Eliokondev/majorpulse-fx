"""Checks on the study itself: no look-ahead, and known answers on synthetic prices."""
import sys, numpy as np, polars as pl, study as S
df = pl.read_parquet(sys.argv[1]); p = S.Panel(df); cut = 5200
q = S.Panel(df); 
q.C[cut:] *= 1.3; q.O[cut:] *= 1.3; q.H[cut:] *= 1.3; q.L[cut:] *= 1.3
q.CF = S.ffill(q.C); q.ret[1:] = np.nan_to_num(q.CF[1:] / q.CF[:-1] - 1)
for lo in (False, True):
    a, b = S.trend(p, lo), S.trend(q, lo); assert np.array_equal(a[:cut - 1], b[:cut - 1]), "trend looks ahead"
    x, y = S.run_positions(p, a)[0], S.run_positions(q, b)[0]; assert np.array_equal(x[:cut], y[:cut])
for f in (S.pullback, S.turn_of_month):
    x, y = f(p)[0], f(q)[0]; assert np.allclose(x[:cut], y[:cut], atol=0), f.__name__ + " looks ahead"
# exact accounting: one unit held through a known path, traded one close after the signal
t = np.zeros_like(p.CF); j = p.j["EURUSD"]; t[4000:4010, j] = 1.0
x, held = S.run_positions(p, t); want = p.ret[4002:4012, j].sum() - 2e-4
assert held[4001, j] == 0 and held[4002, j] == 1 and abs(x.sum() - want) < 1e-12
# noise: the bootstrap must not find an edge in demeaned returns, and must find a planted one
rng = np.random.default_rng(1); z = rng.normal(0, .01, 5000); z -= z.mean()
assert .4 < S.boot_p(z, 1000) < .6 and S.boot_p(z + .001, 1000) < .01
assert (p.dates.astype("datetime64[D]").astype(int) % 7 != 2).all()
print("all study checks passed;", len(p.dates), "days", p.dates[0], p.dates[-1])
