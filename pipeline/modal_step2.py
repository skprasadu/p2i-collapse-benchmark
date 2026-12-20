"""Step 2: coarse remesh + linear check + elastic-perfectly-plastic ramp to collapse.

modal run --detach pipeline/modal_step2.py --item 10_30 --theta 150
"""
import json
import subprocess
import time
from pathlib import Path

import modal

HERE = Path(__file__).parent
app = modal.App("plastic-envelope-step2")
vol = modal.Volume.from_name("deepjeb-envelope")
image = (
    modal.Image.debian_slim(python_version="3.11")
    .run_commands("printf 'deb https://deb.debian.org/debian bookworm main\\n' > /etc/apt/sources.list.d/calculix.list",
                  "printf 'Package: *\\nPin: release n=bookworm\\nPin-Priority: 100\\n' > /etc/apt/preferences.d/calculix")
    .apt_install("calculix-ccx=2.20-1", "libgl1", "libglu1-mesa", "libxrender1", "libxcursor1", "libxft2", "libxinerama1")
    .pip_install("numpy==2.2.6", "scipy==1.15.3", "gmsh==4.13.1", "requests==2.32.3")
    # Multithreaded SPOOLES gave a non-equilibrium solution in step 1; factorization stays serial.
    .env({"OMP_NUM_THREADS": "4", "CCX_NPROC_EQUATION_SOLVER": "1", "CCX_NPROC_STIFFNESS": "4"})
    .add_local_file(HERE / "deck.py", "/root/deck.py")
)
CPU, MEM_GIB = 2, 8      # SPOOLES factorization is serial; 2 cores / 8 GiB halve the rate
RATE_CPU, RATE_GIB = 0.0000131, 0.00000222
SIGMA_Y = 880.0
CCX_LIMIT_S = 3300   # 18 runs x 3600 s x $0.000044/s = $2.85 worst case, under the $4 step-3c cap
E_T = 0.001 * 113800.0  # 0.1% linear hardening tangent: the ramp cannot stall at a flat plateau
STATIC_PARAMS = "0.02,1.,1e-6,0.03"   # step 3c-b (10_30 in step 3c used max 0.01); dataset overrides
P_FACTOR = 6.0          # ramp to 6x first yield; the run stops at the twice-elastic-slope crossing


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def merged_tets(d):
    """Corner tets with coincident deck nodes (same coordinates to 1e-6 mm) merged to one id."""
    import numpy as np
    ids = np.array(sorted(d["grid"]))
    X = np.array([d["grid"][n] for n in ids])
    _, first, canon = np.unique(np.round(X, 6), axis=0, return_index=True, return_inverse=True)
    m = dict(zip(ids.tolist(), ids[first][canon.ravel()].tolist()))
    t = np.vectorize(m.get)(d["tets"][:, :4])
    return t, int(len(ids) - len(first))


def boundary_stl(d, path):
    """Closed boundary of the deck's fine tet mesh (corner nodes) as ASCII STL."""
    import numpy as np
    t, dup = merged_tets(d)
    faces = np.concatenate([t[:, [0, 2, 1]], t[:, [0, 1, 3]], t[:, [1, 2, 3]], t[:, [0, 3, 2]]])
    key = np.sort(faces, 1)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    outer = faces[cnt[inv.ravel()] == 1]
    lines = ["solid b"]
    for f in outer:
        p = [d["grid"][int(n)] for n in f]
        lines += ["facet normal 0 0 0", "outer loop"] + [f"vertex {x} {y} {z}" for x, y, z in p] + ["endloop", "endfacet"]
    Path(path).write_text("\n".join(lines + ["endsolid b"]) + "\n")
    log(f"boundary: {len(outer)} faces, {dup} duplicate deck nodes merged")
    return len(outer)


# Surface-rebuild variants tried in order; 10_421/10_460 failed with "overlapping facets" on the default.
# 10_421 fails parametrization ("Wrong topology") at 40 deg: try other surface/curve split angles.
VARIANTS = [{}, {"angle": 60}, {"angle": 80}, {"curve": 40}, {"angle": 30, "curve": 30}, {"angle": 10}]


def mesh(step_path, h, d=None, v=None):
    import gmsh
    gmsh.initialize()
    try:
        return _mesh(gmsh, step_path, h, d, v or {})
    finally:
        gmsh.finalize()


def _mesh(gmsh, step_path, h, d, v):
    import math
    import numpy as np
    gmsh.option.setNumber("General.Terminal", 0)
    # Always rebuild from the deck's closed boundary: 10_30's STEP heals to 0 solids, and 10_421/10_460
    # heal to 1 solid whose B-spline faces overlap ("overlapping facets"). One route for all brackets.
    boundary_stl(d, "/tmp/boundary.stl")
    gmsh.merge("/tmp/boundary.stl")
    gmsh.model.mesh.classifySurfaces(v.get("angle", 40) * math.pi / 180, True, True, v.get("curve", 180) * math.pi / 180)
    gmsh.model.mesh.createGeometry()
    gmsh.model.geo.addVolume([gmsh.model.geo.addSurfaceLoop([s for _, s in gmsh.model.getEntities(2)])])
    gmsh.model.geo.synchronize()
    route = "remeshed deck boundary"
    gmsh.option.setNumber("General.NumThreads", 1)   # deterministic meshes
    gmsh.option.setNumber("Mesh.MeshSizeMax", h)
    # Uniform size: do not inherit the fine STL facets or refine on B-spline curvature.
    gmsh.option.setNumber("Mesh.MeshSizeMin", h)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
    gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
    gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
    for k, val in v.items():
        if k.startswith("Mesh."):
            gmsh.option.setNumber(k, val)
    gmsh.model.mesh.generate(3)
    log("volume mesh done")
    if len(gmsh.model.mesh.getElementsByType(4)[0]) > 150000:
        raise RuntimeError("mesh too fine for the memory budget")
    gmsh.option.setNumber("Mesh.SecondOrderLinear", 1)
    gmsh.model.mesh.setOrder(2)
    tags, coords, _ = gmsh.model.mesh.getNodes()
    xyz_all = np.asarray(coords).reshape(-1, 3)
    eids, conn = gmsh.model.mesh.getElementsByType(11)
    tets = np.asarray(conn, dtype=np.int64).reshape(-1, 10)[:, [0, 1, 2, 3, 4, 5, 6, 7, 9, 8]]
    _, tri = gmsh.model.mesh.getElementsByType(9)
    surf = np.unique(np.asarray(tri, dtype=np.int64))
    det = np.asarray(gmsh.model.mesh.getElementQualities(eids, "minDetJac"))
    used = np.unique(tets)
    pos = {int(t): i for i, t in enumerate(tags)}
    xyz = {int(n): xyz_all[pos[int(n)]] for n in used}
    return xyz, tets, set(map(int, surf)), int((det <= 0).sum()), route


def elset(name, ids):
    return [f"*ELSET, ELSET={name}"] + [",".join(map(str, ids[i:i + 12])) for i in range(0, len(ids), 12)]


def write_inp(path, xyz, tets, bolt, pin_f, steps, plastic, pad=None):
    out = ["*NODE, NSET=NALL"] + [f"{n},{p[0]:.7g},{p[1]:.7g},{p[2]:.7g}" for n, p in xyz.items()]
    out.append("*ELEMENT, TYPE=C3D10, ELSET=EALL")
    out += [f"{i + 1}," + ",".join(map(str, t)) for i, t in enumerate(tets.tolist())]
    if plastic:   # elements touching the 3 mm coupling zone stay elastic (the zone excluded from first yield)
        out += elset("PAD", [i + 1 for i in range(len(tets)) if pad[i]])
        out += elset("BODY", [i + 1 for i in range(len(tets)) if not pad[i]])
    out.append("*NSET, NSET=BOLT")
    out += [",".join(map(str, bolt[i:i + 12])) for i in range(0, len(bolt), 12)]
    pins = list(pin_f)
    out.append("*NSET, NSET=PIN")
    out += [",".join(map(str, pins[i:i + 12])) for i in range(0, len(pins), 12)]
    out += ["*MATERIAL, NAME=TI", "*ELASTIC", "113800,0.342"]
    if plastic:
        H = 113800.0 * E_T / (113800.0 - E_T)        # plastic modulus from the tangent modulus
        out += ["*PLASTIC", f"{SIGMA_Y},0.", f"{SIGMA_Y + H:.6g},1.",
                "*MATERIAL, NAME=TIEL", "*ELASTIC", "113800,0.342",
                "*SOLID SECTION, ELSET=BODY, MATERIAL=TI", "*SOLID SECTION, ELSET=PAD, MATERIAL=TIEL"]
    else:
        out += ["*SOLID SECTION, ELSET=EALL, MATERIAL=TI"]
    out += ["*BOUNDARY", "BOLT,1,3"]
    for name, scale in steps:
        if plastic:
            out += ["*STEP, INC=1000", "*STATIC", STATIC_PARAMS]
        else:
            out += ["*STEP", "*STATIC"]
        out.append("*CLOAD, OP=NEW")
        out += [f"{n},{k + 1},{scale * f[k]:.9g}" for n, f in pin_f.items() for k in range(3) if f[k] != 0]
        out += (["*NODE FILE, NSET=PIN", "U"] if plastic else ["*NODE FILE", "U,RF", "*EL FILE", "S"]) + ["*END STEP"]
    Path(path).write_text("\n".join(out) + "\n")


def frd_blocks(path, index):
    """[(time, name, array)] for DISP/FORC/STRESS blocks; partial files are fine."""
    import numpy as np
    blocks, cur, t = [], None, None
    with open(path) as fh:
        for line in fh:
            if line[2:7] == "100CL":
                t = float(line[13:25])
            elif line.startswith(" -4"):
                name = line.split()[1]
                k = {"DISP": 3, "FORC": 3, "STRESS": 6}.get(name)
                cur = (t, name, np.full((len(index), k), np.nan)) if k else None
                if cur:
                    blocks.append(cur)
            elif cur is not None and line.startswith(" -1"):
                i = index.get(int(line[3:13]))
                if i is not None:
                    cur[2][i] = [float(line[13 + 12 * j: 25 + 12 * j]) for j in range(cur[2].shape[1])]
            elif line.startswith(" -3"):
                cur = None
    return blocks


@app.function(image=image, volumes={"/data": vol}, cpu=CPU, memory=MEM_GIB * 1024, timeout=3600)
def run(item: str, theta: float, h: float, fine: dict):
    import numpy as np
    from scipy.spatial import cKDTree
    import deck
    t0 = time.time()
    rep = {"item": item, "theta_deg": theta, "h_mm": h, "sigma_y_MPa": SIGMA_Y}
    d = deck.parse(f"/data/raw/SolverDeck/{item}.fem")
    log("deck parsed")
    for v in VARIANTS:
        try:
            xyz, tets, surf, neg, route = mesh(f"/data/raw/BRep/{item}.step", h, d, v)
            if neg == 0:
                break
            log(f"variant {v}: {neg} bad Jacobians")
        except Exception as e:
            log(f"variant {v} failed: {e}")
    else:
        return {**rep, "error": "all mesh variants failed"}
    route += f" {v}"
    ids = list(xyz)
    P = np.array([xyz[n] for n in ids])
    fine_xyz = np.array([d["grid"][n] for n in d["grid"] if n < 159001])
    rep["mesh"] = {"route": route, "nodes": len(ids), "tets": int(len(tets)), "nonpositive_jac": neg,
                   "bbox_new": [P.min(0).round(2).tolist(), P.max(0).round(2).tolist()],
                   "bbox_deck": [fine_xyz.min(0).round(2).tolist(), fine_xyz.max(0).round(2).tolist()]}
    if np.abs(P.min(0) - fine_xyz.min(0)).max() > 1.0 or np.abs(P.max(0) - fine_xyz.max(0)).max() > 1.0:
        return {**rep, "error": "CAD and deck geometry do not coincide"}
    # Map couplings: surface nodes within 1 mm of the deck's coupling nodes.
    sids = np.array([n for n in ids if n in surf])
    S = np.array([xyz[n] for n in sids])
    def grab(nodes):
        dist, _ = cKDTree(np.array([d["grid"][n] for n in nodes])).query(S)
        return sids[dist < 1.0].tolist()
    bolt_groups = [grab(v) for v in d["bolts"].values()]
    pin = grab(d["pin_nodes"])
    bolt = sorted({n for g in bolt_groups for n in g})
    rep["couplings"] = {"bolt_nodes": [len(g) for g in bolt_groups], "pin_nodes": len(pin)}
    if min(map(len, bolt_groups)) < 10 or len(pin) < 20:
        return {**rep, "error": "coupling mapping failed"}
    x_ref = np.array(d["grid"][d["pin_ref"]])
    pin_xyz = np.array([xyz[n] for n in pin])
    t = np.radians(theta)
    dvec = np.array([-np.sin(t), 0.0, np.cos(t)])
    unit = lambda F: dict(zip(pin, deck.rbe3_forces(pin_xyz, x_ref, F, np.zeros(3))))
    near = np.zeros(len(ids), bool)
    for p in np.array([xyz[n] for n in bolt + pin]):
        near |= ((P - p) ** 2).sum(1) < 9.0
    index = {n: i for i, n in enumerate(ids)}
    work = Path("/tmp/w"); work.mkdir(exist_ok=True)

    # Linear check on the coarse mesh: unit +x and +z (1 kN each).
    write_inp(work / "lin.inp", xyz, tets, bolt,
              {n: np.zeros(3) for n in pin}, [], False)
    fx, fz = unit(np.array([1000.0, 0, 0])), unit(np.array([0, 0, 1000.0]))
    lines = Path(work / "lin.inp").read_text().splitlines()
    for name, fmap in (("x", fx), ("z", fz)):
        lines += ["*STEP", "*STATIC", "*CLOAD, OP=NEW"]
        lines += [f"{n},{k + 1},{f[k]:.9g}" for n, f in fmap.items() for k in range(3)]
        lines += ["*NODE FILE", "U,RF", "*EL FILE", "S", "*END STEP"]
    Path(work / "lin.inp").write_text("\n".join(lines) + "\n")
    log(f"mesh {rep['mesh']} couplings {rep['couplings']}")
    t1 = time.time()
    r = subprocess.run(["ccx", "-i", "lin"], cwd=work, capture_output=True, text=True)
    if "Job finished" not in r.stdout:
        return {**rep, "error": "linear ccx failed", "tail": r.stdout[-2000:]}
    b = {(k // 3, blk[1]): blk[2] for k, blk in enumerate(frd_blocks(work / "lin.frd", index))}
    bolt_i = [index[n] for n in bolt]
    imb = [float(np.linalg.norm(b[(k, "FORC")][bolt_i].sum(0) + F) / 1000) for k, F in
           enumerate([np.array([1000.0, 0, 0]), np.array([0, 0, 1000.0])])]
    sx, sz = b[(0, "STRESS")] / 1000, b[(1, "STRESS")] / 1000      # per N
    vm_d = deck.von_mises(dvec[0] * sx + dvec[2] * sz)
    lam_y = SIGMA_Y / vm_d[~near].max()                              # N
    ud = (dvec[0] * b[(0, "DISP")] + dvec[2] * b[(1, "DISP")])
    k_lin = 1.0 / float((ud[[index[n] for n in pin]] @ dvec).mean())  # N/mm along d
    disp_ver = float(np.linalg.norm(b[(1, "DISP")], axis=1).max() * 35585.77 / 1000)
    disp_hor = float(np.linalg.norm(b[(0, "DISP")], axis=1).max() * 37809.9 / 1000)
    rep["linear"] = {"force_imbalance": imb, "first_yield_away_kN": lam_y / 1e3,
                     "fine_first_yield_away_kN": fine.get("first_yield_away_kN"),
                     "max_disp_ver_mm": disp_ver, "fine_ver_mm": fine.get("ver"),
                     "max_disp_hor_mm": disp_hor, "fine_hor_mm": fine.get("hor"),
                     "pin_stiffness_kN_per_mm": k_lin / 1e3, "ccx_s": round(time.time() - t1, 1)}

    # Plastic ramp along d; collapse = twice-elastic-slope (TES) crossing; ccx is stopped once it is crossed.
    log(f"linear {rep['linear']}")
    Pmax = P_FACTOR * lam_y
    fd = unit(Pmax * dvec)
    pad = near[np.vectorize(index.get)(tets)].any(1)
    rep["pad_elements"] = int(pad.sum())
    write_inp(work / "pl.inp", xyz, tets, bolt, fd, [("ramp", 1.0)], True, pad)
    pin_index = {n: i for i, n in enumerate(pin)}

    def curve_now():
        c = [(0.0, 0.0)]
        if (work / "pl.frd").exists():
            for tt, name, arr in frd_blocks(work / "pl.frd", pin_index):
                if name == "DISP" and not np.isnan(arr).any():
                    c.append((tt * Pmax / 1e3, float((arr @ dvec).mean())))
        return np.array(c)

    def tes_of(c):
        if len(c) < 2:
            return None, np.nan
        ke = c[1, 0] / c[1, 1]
        for (p0, d0), (p1, d1) in zip(c[:-1], c[1:]):
            g0, g1 = p0 - ke / 2 * d0, p1 - ke / 2 * d1
            if g0 > 0 >= g1:
                return p0 + g0 / (g0 - g1) * (p1 - p0), ke
        return None, ke

    t2 = time.time()
    proc = subprocess.Popen("exec ccx -i pl > ccx.log 2>&1", shell=True, cwd=work)
    stop = "ccx finished"
    while proc.poll() is None:
        time.sleep(20)
        if tes_of(curve_now())[0] is not None:
            stop = "TES crossed"; proc.kill(); break
        if time.time() - t2 > CCX_LIMIT_S:
            stop = "time limit"; proc.kill(); break
    proc.wait()
    tail = (work / "ccx.log").read_text()[-1500:]
    curve = curve_now()
    if "increment size smaller than minimum" in tail:
        stop = "min increment"
        curve = curve[:-1]          # last frd block is the non-converged "best solution", not an equilibrium state
    tes, ke = tes_of(curve)
    rep["plastic"] = {"model": f"EPP + E_t={E_T:g} MPa hardening, elastic pad <3 mm of couplings",
                      "Pmax_kN": Pmax / 1e3, "increments": len(curve) - 1, "stop": stop,
                      "timed_out": stop == "time limit",
                      "last_converged_kN": float(curve[-1, 0]), "tes_collapse_kN": tes,
                      "reserve_tes": (tes / (lam_y / 1e3)) if tes else None,
                      "elastic_slope_kN_per_mm": float(ke), "curve_kN_mm": curve.round(5).tolist(),
                      "ccx_s": round(time.time() - t2, 1), "ccx_tail": tail}
    wall = time.time() - t0
    rep["wall_s"] = round(wall, 1)
    rep["est_cost_usd"] = round(wall * (CPU * RATE_CPU + MEM_GIB * RATE_GIB), 4)
    Path(f"/data/step3c_{item}_{int(theta)}_h{h}.json").write_text(json.dumps(rep, indent=1))
    vol.commit()
    return rep


@app.function(image=image, volumes={"/data": vol}, cpu=CPU, memory=MEM_GIB * 1024, timeout=1200)
def probe(item: str, h: float = 3.0):
    """Mesh-only check of every variant (no solve)."""
    import deck
    d = deck.parse(f"/data/raw/SolverDeck/{item}.fem")
    out = {"item": item, "duplicate_nodes": merged_tets(d)[1], "variants": []}
    for v in VARIANTS:
        t = time.time()
        try:
            xyz, tets, _, neg, _ = mesh(f"/data/raw/BRep/{item}.step", h, d, v)
            out["variants"].append({"v": v, "tets": int(len(tets)), "bad_jac": neg, "s": round(time.time() - t)})
        except Exception as e:
            out["variants"].append({"v": v, "error": str(e)[:150], "s": round(time.time() - t)})
    return out


@app.function(image=image, volumes={"/data": vol}, cpu=0.25, memory=1024, timeout=3000)
def launch(item: str, labels: dict, h: float, thetas: list):
    """Runs on Modal so a dropped laptop cannot cancel it: fine linear check (gate G1/G2), then spawn the collapse runs."""
    s1 = json.loads(Path(f"/data/step1_{item}.json").read_text()) if labels is None else \
        modal.Function.from_name("plastic-envelope-step1", "solve").remote(item, labels)
    c = s1["cases"]
    gate = all(abs(c[k]["disp_diff_pct"]) < 5 for k in ("ver", "hor", "dia", "tor")) and \
        max(c[k]["force_imbalance"] for k in c) < 0.01
    log(f"{item} step1 gate {gate} " + str({k: round(c[k].get("disp_diff_pct", 0), 3) for k in c}))
    if not gate:
        return {"item": item, "gate": False, "step1": c}
    env = {e["theta_deg"]: e["first_yield_away_kN"] for e in s1["first_yield_envelope_xz"]}
    ids = [run.spawn(item, float(t), h, {"ver": c["ver"]["max_disp_mm"], "hor": c["hor"]["max_disp_mm"],
                                         "first_yield_away_kN": env.get(int(t))}).object_id for t in thetas]
    return {"item": item, "gate": True, "calls": ids, "step1_cost": s1["est_cost_usd"]}


@app.local_entrypoint()
def main(item: str = "10_30", theta: float = 150.0, h: float = 3.0):
    s1 = json.loads((HERE / "evidence" / f"step1_{item}.json").read_text())
    env = {e["theta_deg"]: e for e in s1["first_yield_envelope_xz"]}
    fine = {"ver": s1["cases"]["ver"]["max_disp_mm"], "hor": s1["cases"]["hor"]["max_disp_mm"],
            "first_yield_away_kN": env.get(int(theta), {}).get("first_yield_away_kN")}
    rep = run.remote(item, theta, h, fine)
    (HERE / "evidence" / f"step2_{item}_{int(theta)}_h{h}.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: v for k, v in rep.items() if k != "plastic"}, indent=1))
    p = rep.get("plastic", {})
    print(json.dumps({k: v for k, v in p.items() if k not in ("curve_kN_mm",)}, indent=1))
