"""Spawn the detached dataset pipeline on Modal and record its call id. Light, local.

python3 pipeline/dataset_launch.py v2 25
(after: modal deploy pipeline/modal_dataset.py)
"""
import json
import sys
from pathlib import Path

import modal

tag, budget = sys.argv[1], float(sys.argv[2])
here = Path(__file__).parent
items = json.loads((here / f"dataset_items_{tag}.json").read_text())
call = modal.Function.from_name("plastic-envelope-dataset", "pipeline").spawn(
    items, pilot_n=5, allowed_bad=1, tag=tag, budget_usd=budget)
(here / "evidence" / f"dataset_pipeline_call_{tag}.txt").write_text(call.object_id)
print(len(items), "items, call", call.object_id)
