# Jet-engine bracket demo — Phase 0: data license check

Date: 2026-12-17. Engineering reading of primary sources; **not legal advice**.

## Sources read

| Source | What it says |
|---|---|
| DeepJEB Hugging Face mirror (`KAIST-SmartDesignLab/DeepJEB`), `README.md`, `LICENSE.txt` | ODC-By v1.0. README: "Use, modification, and redistribution (including commercial) are permitted with attribution." Not gated, public. |
| ODC-By v1.0 preamble (in that `LICENSE.txt`) | "This license only governs the rights over the Database, and not the contents of the Database individually." |
| DeepJEB paper (arXiv 2406.09047, *J. Mech. Des.* 147(4) 041703), Licensing section | "A derivative work incorporating synthesized CAD models based on a subset of SimJEB, licensed under ODC-By." Does not mention GrabCAD terms. |
| SimJEB paper (arXiv 2105.03534), §5 | "Made available under ODC-By. **CAD files within the database are from the GE Jet Engine Bracket Challenge, and licensed for non-commercial use by GrabCAD.** All other rights in individual contents … ODC-By." |
| SimJEB MIT DSpace record | The *paper* is CC BY-NC-SA. |
| Point-DeepONet GitHub / Kaggle | No license found. |

## Findings

1. **DeepJEB contents:** 2,138 *synthesized* shapes. A DeepSDF-type model generated them from 263 filtered SimJEB designs, which are GrabCAD contest entries. Predefined bolt and interface geometry was merged in, so boundary regions are standardized.
2. **Gap:** SimJEB's own CAD files carry GrabCAD's non-commercial restriction. DeepJEB re-licenses its derived shapes under ODC-By without mentioning that restriction. Whether shapes synthesized by a model trained on non-commercial CAD inherit the restriction is **legally unsettled**.
3. **Point-DeepONet nonlinear data:** no license, so no rights granted. Cite its published metrics only.
4. **Load cases** (DeepJEB §3, from the GE challenge spec): vertical 35.6 kN (+z), horizontal 37.8 kN (+x), diagonal 42.3 kN at 42° from vertical, torsion 565 N·m about −z. The bolted interfaces are fixed (RBE2) and the loaded interface is distributed (RBE3). Material: Ti-6Al-4V. These are specifications, not CAD content.

## Verdict

| Use | Status |
|---|---|
| Research, benchmark, paper with attribution | **Green** |
| Public capability demo / marketing using DeepJEB shapes | **Amber**: likely low risk, not clean |
| Selling a product or model trained on DeepJEB shapes | **Amber/Red** until clarified |
| SimJEB original CAD in anything commercial | **Red** |
| Point-DeepONet data | **Red** (no license) |

## Next actions

1. Email the DeepJEB corresponding authors (KAIST Smart Design Lab) to ask whether the GrabCAD non-commercial term applies to the synthesized shapes, and keep the reply on file.
2. Meanwhile, use DeepJEB for research and benchmarking only, with ODC-By attribution.
3. For a commercially clean route, generate our own brackets inside the same public interface and load specification: four bolt holes, the interface hole, the four load cases above. Trained on our own shapes, the model is ours outright, and DeepJEB serves as an external benchmark.
4. Remaining Phase 0 item: download a DeepJEB sample and confirm the bolt and interface faces can be found automatically. The predefined boundary geometry should make this straightforward.
