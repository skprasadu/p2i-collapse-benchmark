"""Summarize the 50-bracket collapse-envelope dataset and test simple predictors. Light, local.

python3 pipeline/analyze_dataset.py
"""
import glob
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
R = [json.loads(Path(f).read_text()) for f in sorted(glob.glob(str(HERE / "evidence/ds/*.json")))]
ok = [r for r in R if "error" not in r]
print(f"brackets {len(R)}, solved {len(ok)}, failed {[r['item'] for r in R if 'error' in r]}")

rows = []   # (bracket index, theta, lam_y, lam_c, censored)
for b, r in enumerate(ok):
    for th, x in r["ramps"].items():
        cens = x["collapse_tes_kN"] is None
        rows.append((b, int(th), x["first_yield_kN"], x["collapse_tes_kN"] or x["lower_bound_kN"], cens))
A = np.array([(b, t, y, c) for b, t, y, c, _ in rows]); cens = np.array([c for *_, c in rows])
b_, t_, y_, c_ = A.T
r_ = c_ / y_
print(f"ramps {len(rows)}: collapse {int((~cens).sum())}, lower bound only (r >= 10) {int(cens.sum())}")
print(f"reserve r (uncensored): median {np.median(r_[~cens]):.2f}, 5-95% {np.percentile(r_[~cens], 5):.2f}-{np.percentile(r_[~cens], 95):.2f}")

cv = []
for b in range(len(ok)):
    m = (b_ == b) & ~cens
    if m.sum() == 6:
        cv.append(r_[m].std() / r_[m].mean())
cv = np.array(cv)
print(f"within-bracket CV(r), {len(cv)} fully uncensored brackets: median {100 * np.median(cv):.1f}%, "
      f"min {100 * cv.min():.1f}%, max {100 * cv.max():.1f}%, share >= 10%: {100 * (cv >= 0.10).mean():.0f}%")
amin = [int(t_[(b_ == b)][np.argmin(r_[b_ == b])]) for b in range(len(ok))]
print("direction of lowest reserve (count):", {t: amin.count(t) for t in sorted(set(amin))})

# Predictors of collapse from linear quantities, error relative to true collapse (uncensored only).
u = ~cens
def err(pred, name):
    e = np.abs(pred[u] / c_[u] - 1)
    print(f"  {name:55s} median {100 * np.median(e):5.1f}%   90th {100 * np.percentile(e, 90):5.1f}%   worst {100 * e.max():5.1f}%")
print("predicting collapse load (bracket-held-out where fitted):")
err(np.median(r_[u]) * y_, "constant r (global median) x first yield")
p = np.zeros_like(c_)
for b in range(len(ok)):
    m = (b_ != b) & u
    k, a = np.polyfit(np.log(y_[m]), np.log(c_[m]), 1)
    p[b_ == b] = np.exp(a) * y_[b_ == b] ** k
err(p, "power law a*y^k, leave-one-bracket-out")
own = np.zeros_like(c_)
for b in range(len(ok)):
    m = (b_ == b) & u
    own[b_ == b] = np.median(r_[m]) * y_[b_ == b]
err(own, "bracket's own median r x first yield (oracle per part)")
