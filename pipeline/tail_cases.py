"""Where does the stiffness-only predictor (model G) miss? Light, local.

python3 -I pipeline/tail_cases.py pipeline/data/bracket_labels.csv
"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
with contextlib.redirect_stdout(io.StringIO()):
    import baseline_geometry as bg          # builds rows/features and runs the table (output suppressed)

pred = bg.lobo(bg.design(["ke", "onehot"]))
err = np.exp(pred - bg.Y) - 1                # > 0: predictor overestimates collapse (unsafe)
labels = bg.labels

feat = []
for i, row in enumerate(bg.rows):
    r = bg.R[row["b"]]
    lab = labels[r["item"]]
    x = r["ramps"][str(row["th"])]
    V, A = float(lab["volume(mm3)"]), float(lab["surface_area(mm2)"])
    env = {e["theta_deg"]: e["first_yield_away_kN"] for e in r["first_yield_envelope"]}
    c = np.array(x["curve_kN_mm"])
    feat.append(dict(
        item=r["item"], th=row["th"], err=err[i], r=x["reserve"], n_inc=x["increments"],
        h=r["mesh"]["h_mm"], thick_el=(2 * V / A) / r["mesh"]["h_mm"],       # mean wall thickness / element size
        gate=max(abs(r["gate"]["ver_disp_pct"]), abs(r["gate"]["hor_disp_pct"])),
        hot=env[row["th"]] / max(env.values()),                              # first yield here vs best direction
        aniso=float(lab["I_3(kg*mm2)"]) / float(lab["I_1(kg*mm2)"]),
        lb_in_bracket=sum(v["collapse_tes_kN"] is None for v in r["ramps"].values()),
        tes_step=(c[-1, 0] - c[-2, 0]) / x["collapse_tes_kN"] if len(c) > 2 else np.nan))

E = np.abs(err)
tail = E >= np.percentile(E, 90)
print(f"{len(E)} predictions; tail = worst 10% (|error| >= {100 * np.percentile(E, 90):.1f}%), n = {tail.sum()}")
print(f"sign in tail: overestimates (unsafe) {int((err[tail] > 0).sum())}, underestimates {int((err[tail] < 0).sum())}")
print("\nworst 15:")
for i in np.argsort(-E)[:15]:
    f = feat[i]
    print(f"  {f['item']:8s} th {f['th']:3d}  err {100 * f['err']:+6.1f}%  r {f['r']:.2f}  inc {f['n_inc']:2d}  "
          f"h {f['h']:.2f}  wall/h {f['thick_el']:.2f}  gate {f['gate']:.1f}%  hot {f['hot']:.2f}  lb/6 {f['lb_in_bracket']}")

print("\ntail vs rest (median), and rank correlation with |error|:")
def rank(a):
    return np.argsort(np.argsort(a))
for k in ["r", "n_inc", "h", "thick_el", "gate", "hot", "aniso", "lb_in_bracket", "tes_step"]:
    v = np.array([f[k] for f in feat], float)
    ok = ~np.isnan(v)
    rho = np.corrcoef(rank(v[ok]), rank(E[ok]))[0, 1]
    print(f"  {k:14s} tail {np.median(v[tail & ok]):7.3f}   rest {np.median(v[~tail & ok]):7.3f}   spearman {rho:+.2f}")

items = [f["item"] for f in feat]
per = {}
for it, e in zip(items, E):
    per.setdefault(it, []).append(e)
worst_b = sorted(per, key=lambda k: -np.mean(per[k]))[:8]
print("\nbrackets with the largest mean |error| (6 directions):")
for it in worst_b:
    print(f"  {it:8s} mean {100 * np.mean(per[it]):5.1f}%  directions in tail {sum(tail[i] for i in range(len(items)) if items[i] == it)}")
th = np.array([f["th"] for f in feat])
print("\ntail share by direction:", {int(t): f"{100 * tail[th == t].mean():.0f}%" for t in sorted(set(th))})
