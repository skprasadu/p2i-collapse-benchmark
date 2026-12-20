"""Step 1: linear CalculiX solve of one DeepJEB bracket on its own mesh.

Gates: equilibrium, parity with DeepJEB labels, superposition; then first-yield envelope.
modal run pipeline/modal_step1.py --item 10_30
"""
import json
import os
import subprocess
import time
from pathlib import Path

import modal

HERE = Path(__file__).parent
app = modal.App("plastic-envelope-step1")
vol = modal.Volume.from_name("deepjeb-envelope")
image = (
    modal.Image.debian_slim(python_version="3.11")
    .run_commands("printf 'deb https://deb.debian.org/debian bookworm main\\n' > /etc/apt/sources.list.d/calculix.list",
                  "printf 'Package: *\\nPin: release n=bookworm\\nPin-Priority: 100\\n' > /etc/apt/preferences.d/calculix")
    .apt_install("calculix-ccx=2.20-1")
    .pip_install("numpy==2.2.6")
    # Multithreaded SPOOLES returned a non-equilibrium solution for one load case; keep the factorization serial.
    .env({"OMP_NUM_THREADS": "4", "CCX_NPROC_EQUATION_SOLVER": "1", "CCX_NPROC_STIFFNESS": "4"})
    .add_local_file(HERE / "deck.py", "/root/deck.py")
)
CPU, MEM_GIB = 4, 16
RATE_CPU, RATE_GIB = 0.0000131, 0.00000222   # Modal list prices, USD per core-second / GiB-second
SIGMA_Y = 880.0                               # MPa, nominal Ti-6Al-4V yield (assumption, stated in report)
CASES = [("ver", 932), ("hor", 936), ("dia", 940), ("tor", 944)]


def write_inp(path, d, node_ids, steps):
    import numpy as np
    out = ["*NODE, NSET=NALL"]
    out += [f"{n},{x:.7g},{y:.7g},{z:.7g}" for n in node_ids for x, y, z in [d["grid"][n]]]
    out.append("*ELEMENT, TYPE=C3D10, ELSET=EALL")
    out += [f"{i + 1}," + ",".join(map(str, t)) for i, t in enumerate(d["tets"])]
    bolt = sorted({n for v in d["bolts"].values() for n in v})
    out.append("*NSET, NSET=BOLT")
    out += [",".join(map(str, bolt[i:i + 12])) for i in range(0, len(bolt), 12)]
    out += ["*MATERIAL, NAME=TI", "*ELASTIC", f"{d['E']},{d['nu']}",
            "*SOLID SECTION, ELSET=EALL, MATERIAL=TI", "*BOUNDARY", "BOLT,1,3"]
    for name, f in steps:
        out += ["*STEP", "*STATIC", "*CLOAD, OP=NEW"]
        out += [f"{n},{k + 1},{f[i, k]:.9g}" for i, n in enumerate(d["pin_nodes"]) for k in range(3) if f[i, k] != 0]
        out += ["*NODE FILE", "U,RF", "*EL FILE", "S", "*END STEP"]
    Path(path).write_text("\n".join(out) + "\n")


def read_frd(path, index):
    """Blocks in file order: list of (name, array[n_nodes, ncomp])."""
    import numpy as np
    blocks, cur = [], None
    with open(path) as fh:
        for line in fh:
            if line.startswith(" -4"):
                name = line.split()[1]
                ncomp = {"DISP": 3, "FORC": 3, "STRESS": 6}.get(name)
                cur = (name, np.zeros((len(index), ncomp))) if ncomp else None
                if cur:
                    blocks.append(cur)
            elif cur is not None and line.startswith(" -1"):
                i = index.get(int(line[3:13]))
                if i is not None:
                    k = cur[1].shape[1]
                    cur[1][i] = [float(line[13 + 12 * j: 25 + 12 * j]) for j in range(k)]
            elif line.startswith(" -3"):
                cur = None
    return blocks


@app.function(image=image, volumes={"/data": vol}, cpu=CPU, memory=MEM_GIB * 1024, timeout=1500)
def solve(item: str, labels: dict):
    import numpy as np
    import deck
    t0 = time.time()
    d = deck.parse(f"/data/raw/SolverDeck/{item}.fem")
    node_ids = sorted(set(d["tets"].ravel().tolist()))
    index = {n: i for i, n in enumerate(node_ids)}
    xyz = np.array([d["grid"][n] for n in node_ids])
    pin_xyz = np.array([d["grid"][n] for n in d["pin_nodes"]])
    x_ref = np.array(d["grid"][d["pin_ref"]])
    applied, steps = {}, []
    for name, lid in CASES + [("lat", None)]:
        kind, v = d["loads"][lid] if lid else ("F", np.array([0.0, 40000.0, 0.0]))
        F, M = (v, np.zeros(3)) if kind == "F" else (np.zeros(3), v)
        applied[name] = (F, M)
        steps.append((name, deck.rbe3_forces(pin_xyz, x_ref, F, M)))
    work = Path("/tmp/job"); work.mkdir(exist_ok=True)
    write_inp(work / "job.inp", d, node_ids, steps)
    t1 = time.time()
    run = subprocess.run(["ccx", "-i", "job"], cwd=work, capture_output=True, text=True)
    t2 = time.time()
    if "Job finished" not in run.stdout:
        return {"error": run.stdout[-3000:] + run.stderr[-2000:]}
    blocks = read_frd(work / "job.frd", index)
    res = {}
    for (name, _), k in zip(steps, range(len(steps))):
        res[name] = {b: arr for b, arr in blocks[3 * k: 3 * k + 3]}
    near = np.zeros(len(node_ids), bool)
    coup = np.array([d["grid"][n] for n in d["pin_nodes"] + [m for v in d["bolts"].values() for m in v]])
    for p in coup:                                  # exclude 3 mm around coupling nodes
        near |= ((xyz - p) ** 2).sum(1) < 9.0
    bolt_i = np.array([index[n] for v in d["bolts"].values() for n in v])
    out = {"item": item, "nodes": len(node_ids), "tets": int(len(d["tets"])),
           "excluded_near_coupling": int(near.sum()), "sigma_y_MPa": SIGMA_Y, "cases": {}}
    for name, r in res.items():
        u, s, rf = r["DISP"], r["STRESS"], r["FORC"]
        vm = deck.von_mises(s)
        F, M = applied[name]
        Rf = rf[bolt_i].sum(0)
        Rm = np.cross(xyz[bolt_i] - x_ref, rf[bolt_i]).sum(0)
        scale = max(np.linalg.norm(F), np.linalg.norm(M) / 50.0)
        c = {"max_disp_mm": float(np.linalg.norm(u, axis=1).max()),
             "max_vm_MPa": float(vm.max()), "max_vm_away_MPa": float(vm[~near].max()),
             "force_imbalance": float(np.linalg.norm(Rf + F) / scale),
             "moment_imbalance": float(np.linalg.norm(Rm + M) / (scale * 50.0))}
        if name in labels:
            c["deepjeb_max_disp_mm"] = labels[name]["disp"]
            c["deepjeb_max_stress_MPa"] = labels[name]["stress"]
            c["disp_diff_pct"] = 100 * (c["max_disp_mm"] / labels[name]["disp"] - 1)
        out["cases"][name] = c
    # Superposition: diagonal from vertical + horizontal.
    Fv, Fh, Fd = applied["ver"][0], applied["hor"][0], applied["dia"][0]
    a = Fd[2] / Fv[2]; b = Fd[0] / Fh[0]
    combo = a * res["ver"]["STRESS"] + b * res["hor"]["STRESS"]
    out["superposition_rel_err"] = float(np.abs(combo - res["dia"]["STRESS"]).max() / np.abs(res["dia"]["STRESS"]).max())
    # First-yield envelope in the x-z plane; theta from +z toward -x (diagonal case = 42 deg).
    sx = res["hor"]["STRESS"] / Fh[0]; sz = res["ver"]["STRESS"] / Fv[2]
    env = []
    for th in range(0, 361, 15):
        t = np.radians(th)
        vm = deck.von_mises(-np.sin(t) * sx + np.cos(t) * sz)
        env.append({"theta_deg": th, "first_yield_kN": SIGMA_Y / vm.max() / 1e3,
                    "first_yield_away_kN": SIGMA_Y / vm[~near].max() / 1e3,
                    "hot_node": int(node_ids[np.where(~near)[0][vm[~near].argmax()]])})
    out["first_yield_envelope_xz"] = env
    out["torsion_first_yield_Nm_away"] = float(SIGMA_Y / deck.von_mises(res["tor"]["STRESS"] / 564924.2)[~near].max() / 1e3)
    np.savez_compressed(f"/data/step1_{item}.npz", node_ids=np.array(node_ids), xyz=xyz, near=near,
                        **{f"s_{n}": res[n]["STRESS"].astype("float32") for n in res},
                        **{f"u_{n}": res[n]["DISP"].astype("float32") for n in res})
    vol.commit()
    wall = time.time() - t0
    out["timing_s"] = {"prep": round(t1 - t0, 1), "ccx": round(t2 - t1, 1), "total": round(wall, 1)}
    out["est_cost_usd"] = round(wall * (CPU * RATE_CPU + MEM_GIB * RATE_GIB), 4)
    out["ccx_tail"] = run.stdout[-600:]
    Path(f"/data/step1_{item}.json").write_text(json.dumps(out, indent=1))
    vol.commit()
    return out


@app.local_entrypoint()
def main(item: str = "10_30",
         labels_csv: str = "data/bracket_labels.csv"):
    import csv
    row = next(r for r in csv.DictReader(open(labels_csv)) if r["item_name"] == item)
    labels = {k: {"disp": float(row[f"abs_max_{k}_magdisp(mm)"]), "stress": float(row[f"max_{k}_stress(MPa)"])}
              for k, _ in CASES}
    out = solve.remote(item, labels)
    Path(HERE / "evidence").mkdir(exist_ok=True)
    (HERE / "evidence" / f"step1_{item}.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "first_yield_envelope_xz"}, indent=1))
    for e in out.get("first_yield_envelope_xz", []):
        print(f"theta {e['theta_deg']:3d}  first yield {e['first_yield_kN']:7.2f} kN  (away from couplings {e['first_yield_away_kN']:7.2f} kN)")
