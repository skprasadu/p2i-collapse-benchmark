"""Stage A of the learned collapse model (pre-registered in notes/collapse_learned_model_math.md).

Gradient-boosted trees vs the best linear model E, leave-one-bracket-out, hyperparameters chosen inside training folds.
DS_DIR=evidence/ds_v2 python3 pipeline/learned_model.py pipeline/data/bracket_labels.csv
"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).parent))
with contextlib.redirect_stdout(io.StringIO()):
    import baseline_geometry as bg

Y, B = bg.Y, bg.B
GRID = [dict(max_depth=2, learning_rate=0.05, max_iter=300), dict(max_depth=3, learning_rate=0.05, max_iter=300),
        dict(max_depth=3, learning_rate=0.03, max_iter=600)]


def gbt(**kw):
    return HistGradientBoostingRegressor(min_samples_leaf=20, l2_regularization=1.0, random_state=0, **kw)


def lobo_gbt(X):
    pred = np.zeros_like(Y)
    for b in np.unique(B):
        tr, te = B != b, B == b
        score = []
        for cfg in GRID:                       # inner 5-fold grouped CV on the training brackets only
            e = [np.mean((gbt(**cfg).fit(X[tr][i], Y[tr][i]).predict(X[tr][j]) - Y[tr][j]) ** 2)
                 for i, j in GroupKFold(5).split(X[tr], Y[tr], B[tr])]
            score.append(np.mean(e))
        pred[te] = gbt(**GRID[int(np.argmin(score))]).fit(X[tr], Y[tr]).predict(X[te])
    return pred


def report(name, pred):
    ratio = np.exp(pred - Y)
    e = np.abs(ratio - 1)
    print(f"  {name:52s} median {100 * np.median(e):5.1f}%  90th {100 * np.percentile(e, 90):5.1f}%  "
          f"worst {100 * e.max():6.1f}%  unsafe(>+10%) {100 * np.mean(ratio > 1.10):4.1f}%", flush=True)


GD = ["volume_mm3", "area_min", "area_med", "I1_min", "I2_min", "I1_med", "I2_med", "thick_p10", "thick_p50", "thick_p90"]


def add_geometry(path):
    """Stage B: attach log geometry descriptors (modal_geom.py) to every row as key "gd"."""
    import json
    g = {r["item"]: r for r in json.loads(Path(path).read_text())}
    for r in bg.rows:
        d = g[bg.R[r["b"]]["item"]]
        r["gd"] = [float(np.log(d[k])) for k in GD] + [d["area_min_pos"]]


if __name__ == "__main__" and sys.argv[2:3] == ["B"]:
    add_geometry(Path(__file__).parent / "evidence/geom_descriptors.json")
    print(f"stage B: {len(bg.R)} brackets, {len(Y)} collapse loads; leave-one-bracket-out", flush=True)
    E = ["geom", "lin", "onehot", "ly", "ke"]
    E_noly = ["geom", "lin", "onehot", "ke"]
    report("E  ridge: all features (reference)", bg.lobo(bg.design(E)))
    report("B1 ridge: all features + geometry descriptors", bg.lobo(bg.design(E + ["gd"])))
    report("B2 boosted trees: all features + geometry descriptors", lobo_gbt(bg.design(E + ["gd"])))
    report("B3 boosted trees: without first yield + geometry descriptors", lobo_gbt(bg.design(E_noly + ["gd"])))
elif __name__ == "__main__":
    print(f"{len(bg.R)} brackets, {len(Y)} collapse loads; leave-one-bracket-out", flush=True)
    E = ["geom", "lin", "onehot", "ly", "ke"]
    E_noly = ["geom", "lin", "onehot", "ke"]
    report("G  ridge: stiffness + direction", bg.lobo(bg.design(["ke", "onehot"])))
    report("E  ridge: all features", bg.lobo(bg.design(E)))
    report("E- ridge: all features without first yield", bg.lobo(bg.design(E_noly)))
    report("A1 boosted trees: all features", lobo_gbt(bg.design(E)))
    report("A2 boosted trees: all features without first yield", lobo_gbt(bg.design(E_noly)))
