"""Tail diagnostic: how is load carried, and where does the part yield at collapse?

For each bracket (same mesh as dataset v1) and each direction:
- linear: share of the part (nodes outside the coupling zone) stressed above 50% / 80% of its peak,
  a stress-uniformity index (tension-like members are uniformly stressed, bent members are not)
- plastic: ramp to 0.97 x the dataset collapse load; share of the part yielded (PEEQ > 0.2%) and where
  (within 15 mm of the pin, of a bolt, or elsewhere)

modal deploy pipeline/modal_diag.py
"""
import json
import os
import subprocess
import time
from pathlib import Path

import modal

import modal_dataset as ds
import modal_step2 as m2

app = modal.App("plastic-envelope-diag")
image = m2.image.add_local_python_source("modal_step2", "modal_dataset")
RAMP_LIMIT_S, TIMEOUT_S = 900, 1150          # 4 x 1150 s x $0.0001008/s = $0.46 worst case
CPU, MEM_GIB = 6, 10


def blocks_pe(path, index):
    """Last complete PEEQ block of an frd (block name PE or PEEQ, one component per node)."""
    import numpy as np
    last, cur = None, None
    with open(path) as fh:
        for line in fh:
            if line.startswith(" -4"):
                cur = np.full(len(index), np.nan) if line.split()[1] in ("PE", "PEEQ") else None
            elif cur is not None and line.startswith(" -1"):
                i = index.get(int(line[3:13]))
                if i is not None:
                    cur[i] = float(line[13:25])
            elif line.startswith(" -3") and cur is not None:
                if not np.isnan(cur).any():
                    last = cur
                cur = None
    return last


@app.function(image=image, volumes={"/data": ds.vol}, cpu=CPU, memory=MEM_GIB * 1024, timeout=TIMEOUT_S,
              scaledown_window=10)
def diagnose(item: str, volume_mm3: float, collapse_kN: dict):
    import numpy as np
    from scipy.spatial import cKDTree
    import deck
    t0 = time.time()
    d = deck.parse(f"/data/raw/SolverDeck/{item}.fem")
    h = float(np.clip((ds.K_TETS * volume_mm3 / ds.TARGET_TETS) ** (1 / 3), 2.5, 5.0))
    g = ds.prepare(item, d, h)
    xyz, tets, pin, bolt, index, near, ids = g["xyz"], g["tets"], g["pin"], g["bolt"], g["index"], g["near"], g["ids"]
    P = np.array([xyz[n] for n in ids])
    x_ref = np.array(d["grid"][d["pin_ref"]])
    pin_xyz = np.array([xyz[n] for n in pin])
    unit = lambda F: dict(zip(pin, deck.rbe3_forces(pin_xyz, x_ref, F, np.zeros(3))))
    env1 = {**os.environ, "OMP_NUM_THREADS": "1", "CCX_NPROC_STIFFNESS": "1"}
    rep = {"item": item, "mesh": g["info"], "dirs": {}}

    work = Path("/tmp/lin"); work.mkdir(exist_ok=True)
    m2.write_inp(work / "lin.inp", xyz, tets, bolt, {n: np.zeros(3) for n in pin}, [], False)
    lines = (work / "lin.inp").read_text().splitlines()
    for F in (np.array([1000.0, 0, 0]), np.array([0, 0, 1000.0])):
        lines += ["*STEP", "*STATIC", "*CLOAD, OP=NEW"]
        lines += [f"{n},{k + 1},{f[k]:.9g}" for n, f in unit(F).items() for k in range(3)]
        lines += ["*NODE FILE", "U", "*EL FILE", "S", "*END STEP"]
    (work / "lin.inp").write_text("\n".join(lines) + "\n")
    subprocess.run(["ccx", "-i", "lin"], cwd=work, capture_output=True, text=True, env={**env1, "CCX_NPROC_STIFFNESS": "6"})
    b = {(k // 2, blk[1]): blk[2] for k, blk in enumerate(m2.frd_blocks(work / "lin.frd", index))}
    sx, sz = b[(0, "STRESS")], b[(1, "STRESS")]

    dist_pin = cKDTree(np.array([xyz[n] for n in pin])).query(P)[0]
    dist_bolt = cKDTree(np.array([xyz[n] for n in bolt])).query(P)[0]
    m2.STATIC_PARAMS = "0.05,1.,1e-6,0.05"
    runs = {}
    for th, lam_c in collapse_kN.items():
        t = np.radians(int(th))
        dvec = np.array([-np.sin(t), 0.0, np.cos(t)])
        vm = deck.von_mises(dvec[0] * sx + dvec[2] * sz)[~near]
        rel = vm / vm.max()
        rep["dirs"][th] = {"lin_share_above_50pct": float((rel > 0.5).mean()), "lin_share_above_80pct": float((rel > 0.8).mean()),
                           "lin_mean_rel_stress": float(rel.mean()), "collapse_kN": lam_c}
        wd = Path(f"/tmp/d{th}"); wd.mkdir(exist_ok=True)
        m2.write_inp(wd / "pl.inp", xyz, tets, bolt, unit(0.97 * lam_c * 1e3 * dvec), [("ramp", 1.0)], True, g["pad"])
        txt = (wd / "pl.inp").read_text().replace("*NODE FILE, NSET=PIN\nU", "*NODE FILE, NSET=PIN\nU\n*EL FILE\nPEEQ")
        (wd / "pl.inp").write_text(txt)
        runs[th] = (wd, subprocess.Popen("exec ccx -i pl > ccx.log 2>&1", shell=True, cwd=wd, env=env1))
    t1 = time.time()
    while any(p.poll() is None for _, p in runs.values()) and time.time() - t1 < RAMP_LIMIT_S:
        time.sleep(15)
    for th, (wd, p) in runs.items():
        timed_out = p.poll() is None
        if timed_out:
            p.kill()
        p.wait()
        pe = blocks_pe(wd / "pl.frd", index) if (wd / "pl.frd").exists() else None
        r = rep["dirs"][th]
        r["timed_out"] = timed_out
        r["ccx_tail"] = (wd / "ccx.log").read_text()[-300:]
        if pe is None:
            r["error"] = "no PEEQ block"
            continue
        y = (pe > 0.002) & ~near
        r["yielded_share"] = float(y.sum() / (~near).sum())
        r["peeq_max"] = float(pe[~near].max())
        if y.any():
            r["yield_near_pin"] = float((dist_pin[y] < 15).mean())
            r["yield_near_bolt"] = float(((dist_bolt[y] < 15) & (dist_pin[y] >= 15)).mean())
            r["yield_elsewhere"] = float(((dist_bolt[y] >= 15) & (dist_pin[y] >= 15)).mean())
    rep["wall_s"] = round(time.time() - t0, 1)
    rep["est_cost_usd"] = round(rep["wall_s"] * (CPU * 0.0000131 + MEM_GIB * 0.00000222), 4)
    Path("/data/diag").mkdir(exist_ok=True)
    Path(f"/data/diag/{item}.json").write_text(json.dumps(rep, indent=1))
    ds.vol.commit()
    return rep
