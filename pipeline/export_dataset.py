"""Build the Hugging Face dataset folder from the pipeline's evidence JSON. Light, local.

python3 pipeline/export_dataset.py <evidence dir> <out dir>
"""
import csv
import json
import shutil
import sys
from pathlib import Path

ev, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)


def load(d):
    return {json.loads(f.read_text())["item"]: json.loads(f.read_text()) for f in sorted(d.glob("*.json"))
            if not f.name.startswith("_")}


def write(name, rows):
    with open(out / name, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(name, len(rows))


def status(d):
    if "error" not in d:
        return "solved", ""
    e = d["error"].strip().splitlines()[-1]
    return ("failed_linear_gate" if "linear gate" in e else "failed_meshing"), e.replace("RuntimeError: ", "")


def ramps(d, item):
    for t in d["thetas_deg"]:
        r = d["ramps"][str(t)]
        yield {"item": item, "theta_deg": t, "first_yield_kN": r["first_yield_kN"], "collapse_kN": r["collapse_tes_kN"],
               "reserve": r["reserve"], "stop": r["stop"], "lower_bound_kN": r["lower_bound_kN"],
               "elastic_slope_kN_per_mm": r["elastic_slope_kN_per_mm"], "increments": r["increments"]}


ds = load(ev / "ds_v2")
brackets, labels = [], []
for item, d in ds.items():
    st, why = status(d)
    m, g = d.get("mesh", {}), d.get("gate", {})
    brackets.append({"item": item, "status": st, "failure": why, "h_scale": d.get("config", {}).get("h_scale", 1.0),
                     "retry_of_first_attempt": bool(d.get("retry_of")), "mesh_h_mm": m.get("h_mm"),
                     "tets": m.get("tets"), "nodes": m.get("nodes"), "gate_ver_disp_pct": g.get("ver_disp_pct"),
                     "gate_hor_disp_pct": g.get("hor_disp_pct"), "gate_force_imbalance": g.get("force_imbalance")})
    if st == "solved":
        labels += list(ramps(d, item))
write("brackets.csv", brackets)
write("collapse_labels.csv", labels)

fine = load(ev / "mesh_check" / "ds_fine")
rows = []
for item, f in fine.items():
    if "error" in f or "error" in ds[item]:
        continue
    for a, b in zip(ramps(ds[item], item), ramps(f, item)):
        rows.append({"item": item, "theta_deg": a["theta_deg"], "first_yield_kN": a["first_yield_kN"],
                     "first_yield_fine_kN": b["first_yield_kN"], "collapse_kN": a["collapse_kN"],
                     "collapse_fine_kN": b["collapse_kN"], "stop": a["stop"], "stop_fine": b["stop"]})
write("mesh_check.csv", rows)

geom = json.loads((ev / "geom_descriptors.json").read_text())
write("geometry_descriptors.csv", [{k: v for k, v in g.items() if not isinstance(v, (list, dict))} for g in geom])

for src, dst in [("ds_v2", "raw/results"), ("ds_v2_attempts", "raw/first_attempts"),
                 ("mesh_check/ds_fine", "raw/mesh_check_fine"), ("mesh_check/ladder", "raw/mesh_ladder")]:
    shutil.copytree(ev / src, out / dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("_*"))
