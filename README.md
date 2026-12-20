# P2i collapse-envelope benchmark

Nonlinear collapse labels for jet-engine brackets, and the cloud pipeline that makes them.
Most public engineering ML datasets label linear quantities: displacement, or stress at one load.
This one labels **plastic collapse**, the load at which a part stops carrying more. It covers 240 DeepJEB brackets, each under 6 load directions.

From P2i Lab: [p2i.ai/research](https://p2i.ai/research). The write-ups are
[study 002: collapse envelopes](https://p2i.ai/research/collapse-envelope) and
[study 003: collapse is robust, first yield is not](https://p2i.ai/research/collapse-labels).

## What is measured

| Item | Value |
|---|---|
| Designs | 250 DeepJEB brackets, one per seed design; 240 solved, 10 failed (5 meshing, 5 linear-gate) |
| Analyses | 1,440 load ramps (6 directions, 0–150° in the x–z plane); 1,414 reach collapse |
| Solver | CalculiX 2.20, C3D10 tetrahedra remeshed in Gmsh, J2 plasticity (σ_y 880 MPa, 0.1% hardening) |
| Collapse point | twice-elastic-slope (TES) criterion on the load–displacement curve |
| Linear gate | max displacement within 6% of the DeepJEB labels for the vertical and horizontal cases |
| Mesh check | 20 brackets re-solved on a 20% finer mesh: collapse median change 1.4%, 90th percentile 4.3%; first yield 90th percentile 14.2% |
| Compute | US$14.41 for the 250-bracket run on Modal CPUs |

Results from the first models, leave-one-bracket-out on the 240 solved designs. Unsafe means the model over-predicts collapse by more than 10%.

| Predictor | Median error | 90th percentile | Unsafe |
|---|---|---|---|
| Stiffness rule (one feature) | 8.5% | 20.5% | 20.5% |
| Linear model, all features | 5.5% | 14.8% | 13.9% |
| Gradient-boosted trees + load-path geometry | 4.6% | 12.9% | 11.4% |

The learned model missed its pre-registered bar (90th percentile ≤ 12%). See [notes/collapse_learned_model_math.md](notes/collapse_learned_model_math.md).

## Layout

- `pipeline/`: the code.
  - `deck.py`: DeepJEB solver-deck parser.
  - `modal_step1.py`, `modal_step2.py`: linear check, meshing, nonlinear ramp.
  - `modal_dataset.py`: the detached, idempotent batch pipeline (pilot gate, budget cap, retry, fine-mesh check).
  - `modal_geom.py`: load-path geometry descriptors.
  - `dataset_*.py`: select and launch a run.
  - `baseline_geometry.py`, `tail_cases.py`, `learned_model.py`, `analyze_dataset.py`, `figure_mesh_check.py`: the local analysis.
- `notes/`: hypotheses written before each run, the results log (including failures), prior art, and the data licence check.

## Reproduce

Heavy compute runs on [Modal](https://modal.com); the analysis runs on a laptop CPU.

```bash
pip install -r requirements.txt
# DeepJEB labels for bracket selection and the linear gate
mkdir -p pipeline/data && curl -L https://huggingface.co/datasets/KAIST-SmartDesignLab/DeepJEB/resolve/main/Scalar.tar.gz \
  | tar -xzO Scalar/bracket_labels.csv > pipeline/data/bracket_labels.csv
modal deploy pipeline/modal_step2.py && modal deploy pipeline/modal_dataset.py
python pipeline/dataset_launch.py v2 25      # detached run; the second argument is the US$ budget cap
modal volume get deepjeb-envelope /ds pipeline/evidence/ds_v2   # results land on the Modal Volume
# or skip the solves: the published results are in the dataset's raw/results/
DS_DIR=evidence/ds_v2 python pipeline/learned_model.py pipeline/data/bracket_labels.csv B
```

The run is idempotent: relaunching skips brackets that already have a result.

## Data and licences

- **Code:** MIT ([LICENSE](LICENSE)).
- **Labels:** [praskrishna/p2i-collapse-envelopes](https://huggingface.co/datasets/praskrishna/p2i-collapse-envelopes) on Hugging Face, CC BY-NC-SA 4.0. Rebuild it from pipeline output with `pipeline/export_dataset.py`.
- **Geometry:** the brackets are from [DeepJEB](https://huggingface.co/datasets/KAIST-SmartDesignLab/DeepJEB) (ODC-By), which derives from [SimJEB](https://arxiv.org/abs/2105.03534). SimJEB's CAD files come from the GE Jet Engine Bracket Challenge and are licensed by GrabCAD for non-commercial use. The non-commercial label licence follows from that.
- This repository contains no DeepJEB files. The pipeline downloads them from the source.

## Citing

Until a preprint exists, cite this repository and the DeepJEB and SimJEB papers:

- DeepJEB: arXiv [2406.09047](https://arxiv.org/abs/2406.09047), *J. Mech. Des.* 147(4) 041703.
- SimJEB: arXiv [2105.03534](https://arxiv.org/abs/2105.03534).
