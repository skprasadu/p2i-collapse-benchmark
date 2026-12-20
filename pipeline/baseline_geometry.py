"""Can cheap descriptors predict the collapse load lambda_c(theta) of an unseen bracket? Light, local (numpy).

Target: log lambda_c for the 278 uncensored ramps of dataset v1. Evaluation: leave-one-bracket-out;
the ridge penalty is chosen by an inner leave-one-bracket-out loop on the training brackets only.

python3 pipeline/baseline_geometry.py <bracket_labels.csv>
"""
import csv
import glob
import json
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
labels = {r["item_name"]: r for r in csv.DictReader(open(sys.argv[1]))}
R = [json.loads(Path(f).read_text()) for f in sorted(glob.glob(str(HERE / os.environ.get("DS_DIR", "evidence/ds") / "*.json")))]
R = [r for r in R if "error" not in r]
THETAS = [0, 30, 60, 90, 120, 150]
L = np.log

GEOM = ["volume(mm3)", "surface_area(mm2)", "I_1(kg*mm2)", "I_2(kg*mm2)", "I_3(kg*mm2)"]
LIN_LABELS = ["abs_max_ver_magdisp(mm)", "abs_max_hor_magdisp(mm)", "abs_max_dia_magdisp(mm)",
              "abs_max_tor_magdisp(mm)", "1st_mode_freq(Hz)", "2nd_mode_freq(Hz)"]

rows = []
for b, r in enumerate(R):
    lab = labels[r["item"]]
    g = [L(float(lab[k])) for k in GEOM]
    lin = [L(float(lab[k])) for k in LIN_LABELS]
    env = {e["theta_deg"]: e["first_yield_away_kN"] for e in r["first_yield_envelope"]}
    for th in THETAS:
        x = r["ramps"][str(th)]
        if x["collapse_tes_kN"] is None:
            continue
        onehot = [float(th == t) for t in THETAS]
        rows.append(dict(b=b, th=th, y=L(x["collapse_tes_kN"]), geom=g, lin=lin, onehot=onehot,
                         ly=[L(env[th]), L(min(env.values()))],          # first yield here, and the weakest direction
                         ke=[L(x["elastic_slope_kN_per_mm"])]))           # pin stiffness along theta (linear)
B = np.array([r["b"] for r in rows]); Y = np.array([r["y"] for r in rows])
print(f"{len(R)} brackets, {len(rows)} uncensored collapse loads")


def design(keys):
    return np.array([sum((r[k] for k in keys), []) for r in rows])


def ridge_fit(X, y, a):
    mu, sd = X.mean(0), X.std(0) + 1e-12
    Z = (X - mu) / sd
    w = np.linalg.solve(Z.T @ Z + a * np.eye(Z.shape[1]), Z.T @ (y - y.mean()))
    return lambda Xn: y.mean() + ((Xn - mu) / sd) @ w


ALPHAS = [0.01, 0.1, 1, 10, 100]


def lobo(X):
    pred = np.zeros_like(Y)
    for b in np.unique(B):
        tr, te = B != b, B == b
        best = None
        for a in ALPHAS:                         # inner leave-one-bracket-out on training brackets only
            e = []
            for bb in np.unique(B[tr]):
                itr, ite = tr & (B != bb), B == bb
                e.append(np.mean((ridge_fit(X[itr], Y[itr], a)(X[ite]) - Y[ite]) ** 2))
            if best is None or np.mean(e) < best[0]:
                best = (np.mean(e), a)
        pred[te] = ridge_fit(X[tr], Y[tr], best[1])(X[te])
    return pred


def report(name, pred):
    e = np.abs(np.exp(pred - Y) - 1)
    print(f"  {name:58s} median {100 * np.median(e):5.1f}%  90th {100 * np.percentile(e, 90):5.1f}%  worst {100 * e.max():6.1f}%")
    return e


print("predicting collapse load of an unseen bracket (leave-one-bracket-out):")
ly_here = np.array([r["ly"][0] for r in rows])
r_med = np.zeros_like(Y)
for b in np.unique(B):
    r_med[B == b] = np.median((Y - ly_here)[B != b])
report("A  first yield x global median reserve (previous baseline)", ly_here + r_med)
report("B  direction only (mean per direction)", lobo(design(["onehot"])))
report("C  geometry: volume, area, principal inertias + direction", lobo(design(["geom", "onehot"])))
report("D  C + DeepJEB linear labels (4 max disp, 2 mode freqs)", lobo(design(["geom", "lin", "onehot"])))
report("E  D + our linear solve (first yield here/min, pin stiffness)", lobo(design(["geom", "lin", "onehot", "ly", "ke"])))
report("F  first yield + pin stiffness + direction only", lobo(design(["ly", "ke", "onehot"])))
report("G  pin stiffness + direction only", lobo(design(["ke", "onehot"])))
report("H  first yield (here, weakest) + direction only", lobo(design(["ly", "onehot"])))
