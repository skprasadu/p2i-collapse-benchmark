"""DeepJEB OptiStruct deck -> CalculiX model pieces. Pure Python + NumPy."""
import re
import numpy as np


def nf(s):
    """Nastran small-field number, including '4.47-9' style exponents."""
    s = s.strip()
    return float(re.sub(r"(?<=[0-9.])([+-])(?=\d+$)", r"E\1", s)) if s else 0.0


def read_bulk(path, wanted=("GRID", "CTETRA", "RBE2", "RBE3", "FORCE", "MOMENT", "MAT1")):
    cards, cur, bulk = {k: [] for k in wanted}, None, False
    for line in open(path, errors="replace"):
        line = line.rstrip("\n")
        if not bulk:
            bulk = line.startswith("BEGIN BULK")
            continue
        if line.startswith("+") and cur is not None:
            cur.extend(line[8 + 8 * i: 16 + 8 * i] for i in range(8))
            continue
        name = line[:8].strip()
        cur = None
        if name in cards:
            cur = [line[8 + 8 * i: 16 + 8 * i] for i in range(8)]
            cards[name].append(cur)
    return cards


def parse(path):
    c = read_bulk(path)
    grid = {int(f[0]): [nf(f[2]), nf(f[3]), nf(f[4])] for f in c["GRID"]}
    tets = np.array([[int(x) for x in f[2:12]] for f in c["CTETRA"]])
    ints = lambda fs: [int(x) for x in fs if x.strip()]
    bolts = {int(f[1]): ints(f[3:]) for f in c["RBE2"]}           # independent -> dependents
    (r3,) = c["RBE3"]
    if r3[5].strip() != "123" or any("." in x for x in r3[6:]):
        raise ValueError("Unexpected RBE3 layout (multiple weight groups)")
    pin_ref, pin_nodes = int(r3[2]), ints(r3[6:])
    loads = {}
    for f in c["FORCE"]:
        loads[int(f[0])] = ("F", nf(f[3]) * np.array([nf(f[4]), nf(f[5]), nf(f[6])]))
    for f in c["MOMENT"]:
        loads[int(f[0])] = ("M", nf(f[3]) * np.array([nf(f[4]), nf(f[5]), nf(f[6])]))
    (mat,) = c["MAT1"]
    return dict(grid=grid, tets=tets, bolts=bolts, pin_ref=pin_ref, pin_nodes=pin_nodes,
                loads=loads, E=nf(mat[1]), nu=nf(mat[3]))


def rbe3_forces(xyz, x_ref, F, M):
    """Equal-weight RBE3 load distribution: sum f = F, sum r x f = M about the reference."""
    c = xyz.mean(0)
    r = xyz - c
    Mc = M + np.cross(x_ref - c, F)
    J = (r * r).sum() * np.eye(3) - r.T @ r
    w = np.linalg.solve(J, Mc)
    f = F / len(xyz) + np.cross(w, r)
    assert np.allclose(f.sum(0), F, atol=1e-6 * (1 + np.abs(F).max()))
    assert np.allclose(np.cross(xyz - x_ref, f).sum(0), M, atol=1e-6 * (1 + np.abs(M).max() + np.abs(F).max()))
    return f


def von_mises(s):
    """s[..., 6] = xx yy zz xy yz zx."""
    xx, yy, zz, xy, yz, zx = np.moveaxis(s, -1, 0)
    return np.sqrt(0.5 * ((xx - yy) ** 2 + (yy - zz) ** 2 + (zz - xx) ** 2) + 3 * (xy ** 2 + yz ** 2 + zx ** 2))
