"""Plastic-collapse envelope dataset: one DeepJEB bracket per seed design, 6 in-plane load directions.

Robust by construction (each guard answers a failure seen in steps 1-3):
- runs only on Modal: `orchestrate` is spawned from the deployed app, so a dropped laptop cancels nothing
- idempotent: a bracket whose /data/ds/<item>.json exists is never solved again
- every outcome (including errors) is written to the Volume, so nothing is rerun by hand
- mesh: deck-boundary remesh, sized to ~30k tets from the part volume; variants, then a 15% finer mesh
- solver: elastic pad <3 mm of couplings, 0.1% hardening, stop at the twice-elastic-slope crossing;
  a ramp that reaches the time limit is kept as a lower bound
- cost: worst case = brackets x TIMEOUT_S x rate, fixed below

modal deploy pipeline/modal_dataset.py
"""
import json
import subprocess
import time
import traceback
from pathlib import Path

import modal

import modal_step2 as m2

APP = "plastic-envelope-dataset"
app = modal.App(APP)
vol = m2.vol
image = m2.image.add_local_python_source("modal_step2")

THETAS = [0, 30, 60, 90, 120, 150]      # from +z toward -x; symmetry gives the opposite half-plane
TARGET_TETS, K_TETS = 30000, 5.4        # tets ~= K * volume / h^3 (calibrated on 10_30, 10_421, 10_460)
P_FACTOR = 10.0                         # ramp to 10x first yield (221_76 had r > 7 at 30 deg)
STATIC_PARAMS = "0.05,1.,1e-6,0.05"     # 5% steps: collapse within 1% of 1% steps on step-3c curves
RAMP_LIMIT_S = 1500
TIMEOUT_S = 1800
CPU, MEM_GIB = 6, 10                    # 6 ramps in parallel, one serial ccx each (pilot peak ~1 GiB each)
RATE = CPU * 0.0000131 + MEM_GIB * 0.00000222
GATE_PCT = 6.0                          # coarse max displacement vs DeepJEB labels (ver, hor)
BATCH = 40                              # brackets launched together; the budget is checked between batches


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


@app.function(image=image, volumes={"/data": vol}, cpu=2, memory=2048, timeout=4 * 3600, scaledown_window=10)
def extract(items: list):
    """Stream SolverDeck.tar.gz once and keep the decks of `items` (skips decks already on the Volume)."""
    import io
    import tarfile
    import requests
    want = {f"SolverDeck/{i}.fem" for i in items if not Path(f"/data/raw/SolverDeck/{i}.fem").exists()}
    log(f"need {len(want)} decks")
    if want:
        r = requests.get("https://huggingface.co/datasets/KAIST-SmartDesignLab/DeepJEB/resolve/main/SolverDeck.tar.gz",
                         stream=True, timeout=120)
        r.raise_for_status()
        with tarfile.open(fileobj=io.BufferedReader(r.raw, 1 << 22), mode="r|gz") as tar:
            for m in tar:
                if m.name in want:
                    out = Path("/data/raw") / m.name
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(tar.extractfile(m).read())
                    want.discard(m.name)
                    vol.commit()            # keep progress if the container is restarted
                    log(f"saved {m.name}, {len(want)} left")
                    if not want:
                        break
        r.close()
        vol.commit()
    return {"missing": sorted(want)}


def prepare(item, d, h):
    """Coarse mesh + coupling map; returns a dict of arrays or raises."""
    import numpy as np
    from scipy.spatial import cKDTree
    last = None
    for hh in (h, 0.85 * h):
        for v in m2.VARIANTS:
            try:
                xyz, tets, surf, neg, route = m2.mesh(None, hh, d, v)
                if neg == 0:
                    break
                last = f"{neg} bad Jacobians"
            except Exception as e:
                last = str(e)[:200]
        else:
            continue
        break
    else:
        raise RuntimeError(f"all mesh attempts failed: {last}")
    ids = list(xyz)
    P = np.array([xyz[n] for n in ids])
    deck_xyz = np.array([d["grid"][n] for n in d["grid"] if n < 159001])
    if np.abs(P.min(0) - deck_xyz.min(0)).max() > 1.0 or np.abs(P.max(0) - deck_xyz.max(0)).max() > 1.0:
        raise RuntimeError("remeshed geometry does not match the deck bounding box")
    sids = np.array([n for n in ids if n in surf])
    S = np.array([xyz[n] for n in sids])

    def grab(nodes):
        dist, _ = cKDTree(np.array([d["grid"][n] for n in nodes])).query(S)
        return sids[dist < 1.0].tolist()
    bolt_groups = [grab(g) for g in d["bolts"].values()]
    pin = grab(d["pin_nodes"])
    if min(map(len, bolt_groups)) < 10 or len(pin) < 20:
        raise RuntimeError(f"coupling mapping failed: bolts {[len(g) for g in bolt_groups]}, pin {len(pin)}")
    bolt = sorted({n for g in bolt_groups for n in g})
    near = np.zeros(len(ids), bool)
    for p in np.array([xyz[n] for n in bolt + pin]):
        near |= ((P - p) ** 2).sum(1) < 9.0
    index = {n: i for i, n in enumerate(ids)}
    return dict(xyz=xyz, tets=tets, ids=ids, index=index, bolt=bolt, pin=pin, near=near,
                pad=near[np.vectorize(index.get)(tets)].any(1),
                info={"h_mm": round(hh, 3), "route": f"{route} {v}", "nodes": len(ids), "tets": int(len(tets)),
                      "bolt_nodes": [len(g) for g in bolt_groups], "pin_nodes": len(pin)})


def tes_of(c):
    if len(c) < 2:
        return None, float("nan")
    ke = c[1][0] / c[1][1]
    for (p0, d0), (p1, d1) in zip(c[:-1], c[1:]):
        g0, g1 = p0 - ke / 2 * d0, p1 - ke / 2 * d1
        if g0 > 0 >= g1:
            return p0 + g0 / (g0 - g1) * (p1 - p0), ke
    return None, ke


@app.function(image=image, volumes={"/data": vol}, cpu=CPU, memory=MEM_GIB * 1024, timeout=TIMEOUT_S,
              scaledown_window=10)
def bracket(item: str, volume_mm3: float, labels: dict):
    return _bracket(item, volume_mm3, labels)


FINE_H, FINE_RAMP_S, FINE_TIMEOUT_S = 0.8, 3000, 3600   # retry of a bracket that missed the gate on the coarse mesh


@app.function(image=image, volumes={"/data": vol}, cpu=CPU, memory=MEM_GIB * 1024, timeout=FINE_TIMEOUT_S,
              scaledown_window=10)
def retry_fine(item: str, volume_mm3: float, labels: dict):
    """Re-solve once with a 20% finer mesh, only if the stored result failed the linear gate.
    The failed attempt is archived to /data/ds/attempts/ so the retry stays on record."""
    out_path = Path(f"/data/ds/{item}.json")
    arch = Path(f"/data/ds/attempts/{item}_h1.json")
    vol.reload()
    if not out_path.exists() and arch.exists():     # a restarted retry: the failed attempt is already archived
        return _bracket(item, volume_mm3, labels, FINE_H, FINE_RAMP_S)
    old = json.loads(out_path.read_text()) if out_path.exists() else {}
    if old.get("gate", {}).get("pass", True) or old.get("config", {}).get("h_scale", 1.0) != 1.0:
        return {"item": item, "skipped": "no coarse-mesh gate failure on record"}
    arch.parent.mkdir(parents=True, exist_ok=True)
    arch.write_text(out_path.read_text())
    out_path.unlink()
    vol.commit()
    return _bracket(item, volume_mm3, labels, FINE_H, FINE_RAMP_S)


@app.function(image=image, volumes={"/data": vol}, cpu=CPU, memory=MEM_GIB * 1024, timeout=FINE_TIMEOUT_S,
              scaledown_window=10)
def fine_check(item: str, volume_mm3: float, labels: dict):
    """Mesh check: the full collapse analysis again on a 20% finer mesh, kept apart in /data/ds_fine/."""
    return _bracket(item, volume_mm3, labels, FINE_H, FINE_RAMP_S, "/data/ds_fine")


@app.function(image=image, volumes={"/data": vol}, cpu=CPU, memory=MEM_GIB * 1024, timeout=FINE_TIMEOUT_S,
              scaledown_window=10)
def linear_ladder(item: str, volume_mm3: float, labels: dict, scales: list):
    """Linear solves only, at several mesh sizes: where does the max displacement converge vs the DeepJEB label?"""
    out_path = Path(f"/data/ladder/{item}.json")
    rows = []
    for s in scales:
        rep = {"h_scale": s}
        t0 = time.time()
        try:
            _solve(item, volume_mm3, labels, rep, s, linear_only=True)
            rows.append({"h_scale": s, **rep["mesh"], **rep["gate"], "wall_s": round(time.time() - t0, 1)})
        except Exception:
            rows.append({"h_scale": s, "error": traceback.format_exc()[-600:]})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"item": item, "labels": labels, "rows": rows}, indent=1))
    vol.commit()
    return rows


def _bracket(item, volume_mm3, labels, h_scale=1.0, ramp_limit=RAMP_LIMIT_S, out_dir="/data/ds"):
    out_path = Path(f"{out_dir}/{item}.json")
    vol.reload()
    if out_path.exists():
        return json.loads(out_path.read_text())
    t0 = time.time()
    rep = {"item": item, "sigma_y_MPa": m2.SIGMA_Y, "E_t_MPa": m2.E_T, "thetas_deg": THETAS,
           "config": {"P_FACTOR": P_FACTOR, "STATIC": STATIC_PARAMS, "RAMP_LIMIT_S": ramp_limit, "h_scale": h_scale},
           "model": "C3D10 remesh, J2 + 0.1% hardening, elastic pad <3 mm of couplings, TES collapse"}
    if h_scale != 1.0 and out_dir == "/data/ds":
        rep["retry_of"] = f"attempts/{item}_h1.json"
    try:
        _solve(item, volume_mm3, labels, rep, h_scale, ramp_limit)
    except Exception:
        rep["error"] = traceback.format_exc()[-1500:]
    rep["wall_s"] = round(time.time() - t0, 1)
    rep["est_cost_usd"] = round(rep["wall_s"] * RATE, 4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, indent=1))
    vol.commit()
    return {k: v for k, v in rep.items() if k != "ramps"}


def _solve(item, volume_mm3, labels, rep, h_scale=1.0, ramp_limit=RAMP_LIMIT_S, linear_only=False):
    import os
    import resource
    import numpy as np
    import deck
    d = deck.parse(f"/data/raw/SolverDeck/{item}.fem")
    h = h_scale * float(np.clip((K_TETS * volume_mm3 / TARGET_TETS) ** (1 / 3), 2.5, 5.0))
    g = prepare(item, d, h)
    rep["mesh"] = g["info"]
    log(f"{item} mesh {g['info']}")
    xyz, tets, pin, bolt, index, near = g["xyz"], g["tets"], g["pin"], g["bolt"], g["index"], g["near"]
    x_ref = np.array(d["grid"][d["pin_ref"]])
    pin_xyz = np.array([xyz[n] for n in pin])
    unit = lambda F: dict(zip(pin, deck.rbe3_forces(pin_xyz, x_ref, F, np.zeros(3))))
    env1 = {**os.environ, "OMP_NUM_THREADS": "1", "CCX_NPROC_STIFFNESS": "1", "CCX_NPROC_EQUATION_SOLVER": "1"}

    # Linear unit solves (+x, +z, 1 kN): gate against DeepJEB labels, first yield in every direction.
    work = Path("/tmp/lin"); work.mkdir(exist_ok=True)
    m2.write_inp(work / "lin.inp", xyz, tets, bolt, {n: np.zeros(3) for n in pin}, [], False)
    lines = (work / "lin.inp").read_text().splitlines()
    for F in (np.array([1000.0, 0, 0]), np.array([0, 0, 1000.0])):
        lines += ["*STEP", "*STATIC", "*CLOAD, OP=NEW"]
        lines += [f"{n},{k + 1},{f[k]:.9g}" for n, f in unit(F).items() for k in range(3)]
        lines += ["*NODE FILE", "U,RF", "*EL FILE", "S", "*END STEP"]
    (work / "lin.inp").write_text("\n".join(lines) + "\n")
    r = subprocess.run(["ccx", "-i", "lin"], cwd=work, capture_output=True, text=True,
                       env={**env1, "CCX_NPROC_STIFFNESS": "4"})
    if "Job finished" not in r.stdout:
        raise RuntimeError("linear ccx failed: " + r.stdout[-800:])
    b = {(k // 3, blk[1]): blk[2] for k, blk in enumerate(m2.frd_blocks(work / "lin.frd", index))}
    bolt_i = [index[n] for n in bolt]
    imb = max(float(np.linalg.norm(b[(k, "FORC")][bolt_i].sum(0) + F) / 1000)
              for k, F in enumerate([np.array([1000.0, 0, 0]), np.array([0, 0, 1000.0])]))
    sx, sz = b[(0, "STRESS")] / 1000, b[(1, "STRESS")] / 1000
    ux, uz = b[(0, "DISP")] / 1000, b[(1, "DISP")] / 1000
    ver = float(np.linalg.norm(uz, axis=1).max() * 35585.77)
    hor = float(np.linalg.norm(-ux, axis=1).max() * 37809.9)
    gate = {"force_imbalance": imb,
            "ver_disp_pct": 100 * (ver / labels["ver"] - 1), "hor_disp_pct": 100 * (hor / labels["hor"] - 1)}
    gate["pass"] = bool(imb < 1e-3 and abs(gate["ver_disp_pct"]) < GATE_PCT and abs(gate["hor_disp_pct"]) < GATE_PCT)
    rep["gate"] = gate
    envelope = []
    for th in range(0, 360, 15):
        t = np.radians(th)
        vm = deck.von_mises(-np.sin(t) * sx + np.cos(t) * sz)
        envelope.append({"theta_deg": th, "first_yield_away_kN": float(m2.SIGMA_Y / vm[~near].max() / 1e3)})
    rep["first_yield_envelope"] = envelope
    log(f"{item} gate {gate}")
    if linear_only:
        return
    if not gate["pass"]:
        raise RuntimeError("linear gate failed")

    # Plastic ramps: all directions in parallel, each stopped at its TES crossing or the time limit.
    m2.STATIC_PARAMS = STATIC_PARAMS
    pin_index = {n: i for i, n in enumerate(pin)}
    runs = {}
    for th in THETAS:
        t = np.radians(th)
        dvec = np.array([-np.sin(t), 0.0, np.cos(t)])
        lam_y = next(e["first_yield_away_kN"] for e in envelope if e["theta_deg"] == th) * 1e3
        wd = Path(f"/tmp/p{th}"); wd.mkdir(exist_ok=True)
        m2.write_inp(wd / "pl.inp", xyz, tets, bolt, unit(P_FACTOR * lam_y * dvec), [("ramp", 1.0)], True, g["pad"])
        proc = subprocess.Popen("exec ccx -i pl > ccx.log 2>&1", shell=True, cwd=wd, env=env1)
        runs[th] = dict(wd=wd, dvec=dvec, Pmax=P_FACTOR * lam_y, lam_y=lam_y, proc=proc, stop=None)

    def curve(rn):
        c = [(0.0, 0.0)]
        try:                      # the frd may be mid-write while ccx runs: keep the last good parse
            if (rn["wd"] / "pl.frd").exists():
                for tt, name, arr in m2.frd_blocks(rn["wd"] / "pl.frd", pin_index):
                    if name == "DISP" and not np.isnan(arr).any():
                        c.append((tt * rn["Pmax"] / 1e3, float((arr @ rn["dvec"]).mean())))
            rn["c"] = c
        except (ValueError, IndexError):
            pass
        return rn.get("c", [(0.0, 0.0)])

    t1 = time.time()
    while any(rn["stop"] is None for rn in runs.values()):
        time.sleep(15)
        for rn in runs.values():
            if rn["stop"] is not None:
                continue
            if rn["proc"].poll() is not None:
                rn["stop"] = "ccx finished"
            elif tes_of(curve(rn))[0] is not None:
                rn["stop"] = "TES crossed"; rn["proc"].kill()
            elif time.time() - t1 > ramp_limit:
                rn["stop"] = "time limit"; rn["proc"].kill()
    ramps = {}
    for th, rn in runs.items():
        rn["proc"].wait()
        tail = (rn["wd"] / "ccx.log").read_text()[-600:]
        c = curve(rn)
        stop = rn["stop"]
        if "increment size smaller than minimum" in tail:
            stop, c = "min increment", c[:-1]
        tes, ke = tes_of(c)
        ramps[str(th)] = {"first_yield_kN": rn["lam_y"] / 1e3, "Pmax_kN": rn["Pmax"] / 1e3, "stop": stop,
                          "collapse_tes_kN": tes, "reserve": tes / (rn["lam_y"] / 1e3) if tes else None,
                          "lower_bound_kN": None if tes else c[-1][0], "increments": len(c) - 1,
                          "elastic_slope_kN_per_mm": ke, "curve_kN_mm": np.round(c, 5).tolist(), "ccx_tail": tail}
    rep["ramps"] = ramps
    rep["ramp_wall_s"] = round(time.time() - t1, 1)
    rep["peak_rss_gib_one_ccx"] = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 2**20, 2)
    log(f"{item} done: " + str({th: (r_["stop"], r_["collapse_tes_kN"]) for th, r_ in ramps.items()}))


STATUS = "/data/ds/_status.json"


def status(**kw):
    p = Path(STATUS)
    p.parent.mkdir(parents=True, exist_ok=True)
    st = json.loads(p.read_text()) if p.exists() else {}
    st.update(kw, updated=time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()))
    p.write_text(json.dumps(st, indent=1))
    vol.commit()
    log(str(kw))


def pilot_ok(res, allowed_bad=0):
    """Pilot passes if at most `allowed_bad` pilot brackets fail; a bracket passes if it solved, >= 5 of 6 ramps ended in a collapse or survived the full ramp
    (r >= P_FACTOR, a valid lower bound), and one ccx fits its memory share. Time-limit stops count against it."""
    bad = [r["item"] for r in res if "error" in r
           or sum(x["stop"] in ("TES crossed", "ccx finished") for x in r.get("ramps", {}).values()) < 5
           or r.get("peak_rss_gib_one_ccx", 99) > 0.8 * MEM_GIB / len(THETAS)]
    return len(bad) <= allowed_bad, bad


@app.function(image=image, volumes={"/data": vol}, cpu=0.25, memory=1024, timeout=24 * 3600, scaledown_window=10)
def pipeline(items: list, pilot_n: int = 3, allowed_bad: int = 0, tag: str = "", budget_usd: float = 0.0):
    """Detached end-to-end run: extract -> pilot -> automatic pilot check -> remaining brackets -> status.
    items: [{"item", "volume_mm3", "labels": {"ver", "hor"}}]. Safe to restart: every stage skips finished work.
    budget_usd > 0: brackets run in batches, and a batch starts only if its worst case still fits the budget."""
    global STATUS
    if tag:
        STATUS = f"/data/ds/_status_{tag}.json"
    status(stage="extract", n_items=len(items), worst_case_usd=round(len(items) * TIMEOUT_S * RATE, 2))
    ex = extract.remote([x["item"] for x in items])
    vol.reload()
    done = [x["item"] for x in items if Path(f"/data/ds/{x['item']}.json").exists()]
    todo = [x for x in items if x["item"] not in ex["missing"] and x["item"] not in done]
    status(stage="pilot", missing_decks=ex["missing"], n_already_done=len(done), n_todo=len(todo))
    args = lambda xs: [(x["item"], x["volume_mm3"], x["labels"]) for x in xs]
    res = list(bracket.starmap(args(todo[:pilot_n]), return_exceptions=True))
    vol.reload()
    full = [json.loads(Path(f"/data/ds/{x['item']}.json").read_text()) if Path(f"/data/ds/{x['item']}.json").exists()
            else {"item": x["item"], "error": f"container failed: {str(r)[:200]}"} for x, r in zip(todo[:pilot_n], res)]
    ok, bad = pilot_ok(full, allowed_bad)
    status(stage="pilot done", pilot_ok=ok, pilot_failed=bad,
           pilot_cost_usd=round(sum(r.get("est_cost_usd", 0) for r in full), 3))
    if not ok:
        status(stage="stopped: pilot failed, main run not launched")
        return
    spent = sum(r.get("est_cost_usd", 0) for r in full)
    rest, errs = todo[pilot_n:], []
    step = BATCH if budget_usd > 0 else len(rest)
    for i in range(0, len(rest), step):
        batch = rest[i:i + step]
        if budget_usd > 0 and spent + len(batch) * TIMEOUT_S * RATE > budget_usd:
            status(stage=f"stopped: budget, {len(rest) - i} brackets not launched", spent_usd=round(spent, 2))
            return
        status(stage="main", batch=f"{i + len(batch)}/{len(rest)}", spent_usd=round(spent, 2))
        res = list(bracket.starmap(args(batch), return_exceptions=True))
        errs += [str(r)[:200] for r in res if isinstance(r, Exception)]
        spent += sum(r.get("est_cost_usd", 0) for r in res if isinstance(r, dict))
    status(stage="done", container_exceptions=errs, spent_usd=round(spent, 2))
