"""Pick one bracket per seed design (random, seed 2026). Light, local.

v1: 50 seed designs -> dataset_items.json
v2: 200 more seed designs (seed 2027), new ones first -> dataset_items_v2.json (250 brackets, v1 included)

python3 pipeline/dataset_select.py <bracket_labels.csv> [v2]
"""
import csv
import json
import random
import sys
from pathlib import Path

rows = list(csv.DictReader(open(sys.argv[1])))
fam = {}
for r in rows:
    fam.setdefault(r["item_name"].split("_")[0], []).append(r)
rng = random.Random(2026)
seeds = rng.sample(sorted(k for k in fam if k != "10"), 50)   # seed design 10 was used in steps 1-3
items = []
for k in seeds:
    r = rng.choice(sorted(fam[k], key=lambda x: x["item_name"]))
    items.append({"item": r["item_name"], "volume_mm3": float(r["volume(mm3)"]),
                  "labels": {"ver": float(r["abs_max_ver_magdisp(mm)"]), "hor": float(r["abs_max_hor_magdisp(mm)"])}})
def pick(k, rng):
    r = rng.choice(sorted(fam[k], key=lambda x: x["item_name"]))
    return {"item": r["item_name"], "volume_mm3": float(r["volume(mm3)"]),
            "labels": {"ver": float(r["abs_max_ver_magdisp(mm)"]), "hor": float(r["abs_max_hor_magdisp(mm)"])}}


if sys.argv[2:] == ["v2"]:
    rng2 = random.Random(2027)
    rest = sorted(k for k in fam if k != "10" and k not in seeds)
    new = [pick(k, rng2) for k in rng2.sample(rest, 200)]
    Path(__file__).with_name("dataset_items_v2.json").write_text(json.dumps(new + items, indent=1))
    print(len(new), "new +", len(items), "v1 =", len(new + items), "from", len(fam), "seed designs")
else:
    Path(__file__).with_name("dataset_items.json").write_text(json.dumps(items, indent=1))
    print(len(items), [x["item"] for x in items])
