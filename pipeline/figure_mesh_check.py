"""Figure for Lab note 003: how much collapse load and first yield change on a 20% finer mesh (20 brackets, 112 directions).

python3 -I pipeline/figure_mesh_check.py <out.png>
"""
import glob
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).parent
coarse = {json.loads(Path(f).read_text())["item"]: json.loads(Path(f).read_text()) for f in glob.glob(str(HERE / "evidence/ds_v2/*.json"))}
pairs = []
for f in glob.glob(str(HERE / "evidence/mesh_check/ds_fine/*.json")):
    r = json.loads(Path(f).read_text())
    if "error" in r:
        continue
    for th, x in r["ramps"].items():
        c = coarse[r["item"]]["ramps"][th]
        if x["collapse_tes_kN"] and c["collapse_tes_kN"]:
            pairs.append((c["collapse_tes_kN"], x["collapse_tes_kN"], c["first_yield_kN"], x["first_yield_kN"]))
P = np.array(pairs)
panels = [("Collapse load", P[:, 0], 100 * (P[:, 1] / P[:, 0] - 1)), ("First yield", P[:, 2], 100 * (P[:, 3] / P[:, 2] - 1))]

INK, INK2, SURF, BLUE, GRID = "#202c30", "#536366", "#f5f4ef", "#257de0", "#d4d7d2"
plt.rcParams.update({"font.family": "Arial", "font.size": 11, "text.color": INK, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2})
fig, axes = plt.subplots(1, 2, figsize=(11, 5.0), facecolor=SURF, sharey=True)
YL = 40
for ax, (title, x, d) in zip(axes, panels):
    a = np.abs(d)
    ax.set_facecolor(SURF)
    ax.axhspan(-5, 5, color=GRID, alpha=0.6, linewidth=0)
    ax.axhline(0, color=INK2, linewidth=1)
    inside = a <= YL
    ax.scatter(x[inside], d[inside], s=26, color=BLUE, edgecolor=SURF, linewidth=0.8, zorder=3)
    out = ~inside
    if out.any():
        ax.scatter(x[out], np.sign(d[out]) * (YL - 1.5), s=46, marker="^", color=BLUE, edgecolor=SURF, linewidth=0.8, zorder=3)
        ax.text(x[out].max() * 1.12, YL - 2.5, f"{out.sum()} off scale (up to {d[out].max():+.0f}%)", fontsize=9.5, color=INK2, va="center")
    ax.set_xscale("log"); ax.set_ylim(-YL, YL)
    ax.set_title(title, loc="left", fontsize=13, color=INK, pad=10)
    ax.text(0.04, 0.06, f"median change {np.median(a):.1f}%\n90th percentile {np.percentile(a, 90):.1f}%\nwithin ±5%: {100 * np.mean(a <= 5):.0f}% of directions",
            transform=ax.transAxes, va="bottom", fontsize=10.5, color=INK)
    ax.set_xlabel("Value on the normal mesh (kN)")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(length=0)
    ticks = [t for t in (20, 50, 100, 200, 500, 1000, 2000) if x.min() / 1.5 <= t <= x.max() * 1.5]
    ax.set_xticks(ticks, [str(t) for t in ticks]); ax.minorticks_off()
    ax.grid(True, which="major", color=GRID, linewidth=0.6)
axes[0].set_ylabel("Change on a 20% finer mesh (%)")
fig.text(0.01, 0.01, f"{len(P)} load directions on 20 randomly chosen DeepJEB brackets, each solved on ~30k and ~55k quadratic tetrahedra. Shaded band: within ±5%.",
         fontsize=9, color=INK2)
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig(sys.argv[1], dpi=150, facecolor=SURF)
print("saved", sys.argv[1], len(P))
