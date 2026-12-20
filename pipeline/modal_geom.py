"""Stage B geometry descriptors for the learned collapse model (pre-registered in
notes/collapse_learned_model_math.md). Read-only on the DeepJEB decks; writes /data/geom/<item>.json.

Per bracket, from the deck's own tetrahedral mesh (corner nodes):
- load path: slices normal to the bolt-centroid -> pin axis; per slice the area and the second moments about the two
  in-plane axes (x and z after removing the axis component); weakest slice and its position
- wall thickness: 2 x distance from element centroids to the nearest surface node, quantiles
- layout: pin-to-bolt distances, bolt spread, pin offset from the bolt plane

modal run pipeline/modal_geom.py
"""
import json
from pathlib import Path

import modal

import modal_step2 as m2

app = modal.App("plastic-envelope-geom")
image = m2.image.add_local_python_source("modal_step2")
N_SLICES = 20


@app.function(image=image, volumes={"/data": m2.vol}, cpu=1, memory=4096, timeout=3600, scaledown_window=10)
def descriptors(items: list):
    import numpy as np
    from scipy.spatial import cKDTree
    import deck
    out = []
    for item in items:
        path = Path(f"/data/geom/{item}.json")
        if path.exists() and "error" not in json.loads(path.read_text()):
            out.append(json.loads(path.read_text()))
            continue
        try:
            d = deck.parse(f"/data/raw/SolverDeck/{item}.fem")
            ids = {n: i for i, n in enumerate(d["grid"])}
            X = np.array(list(d["grid"].values()), float)
            T = np.vectorize(ids.get)(d["tets"][:, :4])
            P = X[T]                                                     # (n, 4, 3) corner coordinates
            vol = np.abs(np.einsum("ij,ij->i", P[:, 1] - P[:, 0], np.cross(P[:, 2] - P[:, 0], P[:, 3] - P[:, 0]))) / 6
            cen = P.mean(1)
            faces = np.sort(np.concatenate([T[:, [0, 1, 2]], T[:, [0, 1, 3]], T[:, [0, 2, 3]], T[:, [1, 2, 3]]]), 1)
            uniq, cnt = np.unique(faces, axis=0, return_counts=True)
            surf = np.unique(uniq[cnt == 1])
            thick = 2 * cKDTree(X[surf]).query(cen)[0]
            pin = np.array(d["grid"][d["pin_ref"]], float)
            bolts = np.array([X[[ids[n] for n in g if n in ids]].mean(0) for g in d["bolts"].values()])
            base = bolts.mean(0)
            axis = pin - base
            L = float(np.linalg.norm(axis)); u = axis / L
            s = (cen - base) @ u / L
            e1 = np.array([1.0, 0, 0]) - u[0] * u; e1 /= np.linalg.norm(e1)
            e2 = np.cross(u, e1)
            edges = np.linspace(0.05, 0.95, N_SLICES + 1)
            A, I1, I2 = [], [], []
            for lo, hi in zip(edges[:-1], edges[1:]):
                m = (s >= lo) & (s < hi)
                dz = (hi - lo) * L
                a = vol[m].sum() / dz
                c = (cen[m] * vol[m, None]).sum(0) / max(vol[m].sum(), 1e-12)
                r1, r2 = (cen[m] - c) @ e1, (cen[m] - c) @ e2
                A.append(a); I1.append((vol[m] * r1 ** 2).sum() / dz); I2.append((vol[m] * r2 ** 2).sum() / dz)
            A, I1, I2 = map(np.array, (A, I1, I2))
            k = int(np.argmin(A))
            pair = [float(np.linalg.norm(a - b)) for i, a in enumerate(bolts) for b in bolts[i + 1:]]
            rep = {"item": item, "volume_mm3": float(vol.sum()), "path_len_mm": L,
                   "area_min": float(A.min()), "area_med": float(np.median(A)), "area_min_pos": float((k + 0.5) / N_SLICES),
                   "I1_min": float(I1.min()), "I2_min": float(I2.min()), "I1_med": float(np.median(I1)), "I2_med": float(np.median(I2)),
                   "thick_p10": float(np.percentile(thick, 10)), "thick_p50": float(np.percentile(thick, 50)),
                   "thick_p90": float(np.percentile(thick, 90)),
                   "pin_bolt_dist": sorted(float(np.linalg.norm(pin - b)) for b in bolts),
                   "bolt_span": max(pair), "bolt_min_gap": min(pair),
                   "pin_offset_x": float(pin[0] - base[0]), "pin_offset_z": float(pin[2] - base[2]),
                   "axis": u.tolist(), "n_tets": int(len(T)), "n_surface_nodes": int(len(surf))}
        except Exception as e:
            rep = {"item": item, "error": str(e)[:300]}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rep, indent=1))
        m2.vol.commit()
        out.append(rep)
    return out


@app.local_entrypoint()
def main(n: int = 0):
    here = Path(__file__).parent
    items = [x["item"] for x in json.loads((here / "dataset_items_v2.json").read_text())][: n or None]
    chunks = [items[i:i + 25] for i in range(0, len(items), 25)]
    res = [r for part in descriptors.map(chunks) for r in part]
    if not n:
        (here / "evidence" / "geom_descriptors.json").write_text(json.dumps(res, indent=1))
    print(len(res), "descriptors;", sum("error" in r for r in res), "errors")
    if n:
        print(json.dumps(res, indent=1)[:2500])
