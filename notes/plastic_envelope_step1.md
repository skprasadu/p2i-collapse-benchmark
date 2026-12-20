# Plastic-reserve envelope — Step 1: linear parity and first-yield envelope (DeepJEB 10_30)

Hypothesis and gates: [plastic_reserve_envelope_math.md](./plastic_reserve_envelope_math.md). Code: [pipeline/](../pipeline/). Raw output: [evidence/step1_10_30.json](https://huggingface.co/datasets/HF_ORG/p2i-collapse-envelopes/tree/main/evidence/step1_10_30.json).

**Setup.** The DeepJEB OptiStruct deck was converted directly to CalculiX 2.20:
- Mesh: 158,221 nodes, 96,871 C3D10 elements, 469,383 equations.
- Bolts: RBE2 (4 × 440 nodes), translational DOFs fixed.
- Pin: RBE3 (811 nodes), applied as an exact equal-weight static distribution. Σf = F and Σr×f = M are asserted.
- Material: E = 113,800 MPa, ν = 0.342.

"Away" means outside 3 mm of any coupling node (14,303 nodes excluded).

| Hypothesis | Parameters | Hardware | Latency ms | Peak VRAM MB | Physics error % | Verdict |
|---|---|---|---|---|---|---|
| G0: boundary interfaces recoverable automatically | Deck RBE2/RBE3 sets | — | — | N/A | — | PASS |
| G1: max displacement within 5% of DeepJEB | 4 load cases | Modal CPU 4 cores / 16 GiB, serial SPOOLES | 494,500 (ccx, 5 steps) | N/A | ver +0.016, hor +0.026, dia −0.21, tor +0.004 | PASS |
| G2: reaction imbalance < 1% | All 5 steps | same | — | N/A | < 1e-5 | PASS |
| Superposition: diagonal = a·vertical + b·horizontal | Stress fields | same | — | N/A | 8.0e-4 (max relative) | PASS |
| Run 1, multithreaded SPOOLES (8 threads) | same | Modal CPU 8 cores | 219,500 | N/A | diagonal step: 0.49% force imbalance, spurious 3,362 MPa | FAIL: solver |

**Root cause of the run 1 failure.** Multithreaded SPOOLES returned a non-equilibrium solution for one of five steps. The other four steps and all loads were correct. The force-imbalance gate detected it. The factorization is now kept serial.

**Stress parity (not gated).** Peak von Mises against DeepJEB:

| Case | Ours (MPa) | DeepJEB (MPa) |
|---|---|---|
| Vertical | 1,566.9 | 1,566.6 |
| Diagonal | 673.5 | 675.3 |
| Torsion | 331.0 | 328.7 |
| Horizontal | 948 | 887 |

**Finding: coupling artefacts.** Peak stresses sit at the coupling attachments. Under the vertical case the peak is 1,567 MPa overall but 533 MPa away from couplings. DeepJEB's peak-stress labels, where 75% of designs exceed the nominal 880 MPa yield under vertical load, are therefore dominated by RBE attachment singularities and should not be read as yield.

**First-yield envelope**, x–z plane, σ_Y = 880 MPa (nominal assumption), θ measured from +z toward −x:

| θ (deg) | 0 | 15 | 30 | 45 | 60 | 75 | 90 | 105 | 120 | 135 | 150 | 165 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Away, kN | 58.7 | 71.7 | 93.5 | 132.5 | 164.8 | 141.3 | 97.1 | 69.7 | 57.4 | 51.8 | 50.3 | 52.3 |
| Hot node | 8121 | 4011 | 103158 | 103158 | 109493 | 139219 | 8121 | 8121 | 8121 | 8121 | 8121 | 8121 |

- The envelope has 180° symmetry, as linear theory requires.
- The strongest direction carries 3.3× the load of the weakest.
- The critical location changes with direction: one hotspot governs most directions, and three others take over between 15° and 75°.
- Lateral (+y) first yield is about 46 kN. Torsion first yield is about 1.64 kN·m.

**Cost.** Modal list-price estimate for all step 1 runs (reconnaissance, run 1, one cancelled run, final run) is about **$0.13**, against a $1 cap. The cancelled run (no error reported by Modal) was re-run detached, with results also persisted to the Volume.

**Next (step 2).** One elastic-perfectly-plastic ramp to collapse on the same mesh and direction, to measure the reserve ratio r = λ_c/λ_y and the per-run cost. Open definitional choice: first yield is measured away from couplings, so the collapse criterion must also be insensitive to local yielding at the RBE attachments.

---

# Step 2: first collapse ramp (10_30, θ = 150°)

Raw output: [evidence/step2_10_30_150_h3.0.json](https://huggingface.co/datasets/HF_ORG/p2i-collapse-envelopes/tree/main/evidence/step2_10_30_150_h3.0.json).

**Mesh route.** DeepJEB STEP files are open B-spline shells: 3,990 faces, `SHELL_BASED_SURFACE_MODEL`, and sewing yields 0 solids. The coarse mesh was therefore built from the closed boundary of the deck's fine tetrahedral mesh: Gmsh classify, reparametrize and remesh at a uniform 3 mm. Couplings were mapped as coarse surface nodes within 1 mm of the deck's RBE nodes (bolts 366/317/383/315, pin 793).

| Hypothesis | Parameters | Hardware | Latency ms | Peak VRAM MB | Physics error % | Verdict |
|---|---|---|---|---|---|---|
| Coarse mesh reproduces fine linear response | 51,644 nodes / 29,911 C3D10, 0 non-positive Jacobians | Modal CPU 4 / 16 GiB | 30,500 (2 steps) | N/A | first yield 49.09 vs 50.27 kN (−2.3%); max disp ver −2.6%, hor −1.8%; imbalance < 1e-6 | PASS (screening accuracy) |
| Elastic–perfectly-plastic J2 limit load exists and is reached | σ_Y = 880 MPa, small strain, ramp to 4 λ_y, 48 increments | same | 1,795,900 | N/A | collapse at 148.9 kN, by non-convergence; pin displacement 4.22 mm at collapse against 2.37 mm elastic extrapolation | PASS |

**Result.** Plastic reserve r = λ_c/λ_y = 148.9 / 49.1 = **3.03** (2.96 against the fine-mesh first yield).

**Run failures and root causes.**
- Gmsh `libGL` missing from the slim image.
- 0 solids from the STEP files (see mesh route above).
- STL facet sizes inherited, giving 318k nodes and an out-of-memory kill reported as "cancelled". Fixed by forcing uniform sizing plus a size guard.
- The local client dropped during a network loss and cancelled the detached call. Fixed by deploying and spawning, so results are persisted to the Volume.
- Gmsh multithreading made meshes non-reproducible (51,657 vs 51,644 nodes). Fixed by meshing single-threaded.

**Cost.** This run, $0.16 (31 min wall). Estimated total for steps 1–2 including failed attempts: about $0.45.

**Implication for the kill test.** A reserve of about 3× is large: first yield is governed by a local stress concentration, while collapse is governed by global load redistribution. Beyond the CV(r) ≥ 10% gate, add a sharper kill test: if λ_c is predicted within 10% by a closed-form function of linear quantities (for example, a nominal-section estimate from the linear field), a learned model is unnecessary.

## Step 3 — kill test, partial (2026-12-17)

| Item | θ (°) | First yield λ_y (kN) | Collapse λ_c (kN) | Reserve r |
|---|---|---|---|---|
| 10_30 | 0 | 54.4 | 173.4 | 3.19 |
| 10_30 | 30 | 93.1 | 180.3 | 1.94 |
| 10_30 | 60 | 147.0 | 181.0 | 1.23 |
| 10_30 | 90 | 95.1 | 182.8 | 1.92 |
| 10_30 | 120 | 55.0 | 166.4 | 3.02 |
| 10_30 | 150 | 49.1 | 148.9 | 3.03 |

Setup: CalculiX 2.20 on Modal CPU (4 cores), coarse remesh h = 3 mm, elastic–perfectly-plastic J2 with σ_y = 880 MPa; collapse is taken as non-convergence.

- **H1 (pre-registered, kill if CV(r) < 10%):** CV(r) = 30.7% on 10_30 → **CONTINUE for 10_30 only**. The test across brackets is incomplete.
- **Observation:** λ_c is nearly the same in every direction (149–183 kN, CV ≈ 7%). λ_y varies about 3×. The spread in r comes from first yield, not from collapse. A constant-multiplier predictor (λ_c = mean r × λ_y) is off by as much as 48.5%.
- **Sharper kill test, still open:** a near-constant λ_c means a cheap closed-form predictor, such as net-section limit load, may already explain collapse. This must be checked before claiming novelty.
- **Failure:** 10_421 and 10_460 failed in all 12 runs at Gmsh createGeometry with "Invalid boundary mesh (overlapping facets)". The cause is in the STL boundary reconstruction, not in the physics. No solver ran for these runs.
- **Not yet checked:** mesh convergence of λ_c (h = 3 mm only).

## Step 3b — the other two brackets, plus a validity audit (2026-12-17)

**Mesh fix:** the STEP files of 10_421 and 10_460 heal to one solid whose B-spline faces overlap. All brackets now remesh the deck's closed boundary. 10_421 needs a 60° surface-classification angle. h = 3.7 mm for both (about 31k tets, the same size as 10_30 at 3 mm). Solver limit 2,400 s.

**Fine linear gate (step 1 on Modal):** 10_460 displacement parity is within 0.21% on all cases. 10_421 passed the same gate inside the launcher; its JSON download failed on a flaky network and is still on the Volume.

**Coarse vs fine first yield:** 10_421 is 8–14% low except at 90° (+8%). 10_460 is 4–18% low. 10_30 at 3 mm was 2% low. The 3.7 mm mesh is too coarse for a 5% λ_y gate.

**Validity audit (new rule, applied to all 18):** a collapse counts only if the pin displacement is at least 1.5× the elastic extrapolation at that load (a mechanism). A min-increment stop or a timeout without that is a solver stall, so λ_c is only a lower bound.

| Item | θ | λ_y (kN) | last λ (kN) | r | status |
|---|---|---|---|---|---|
| 10_30 | 0 / 120 / 150 | 54.4 / 55.0 / 49.1 | 173.4 / 166.4 / 148.9 | 3.19 / 3.02 / 3.03 | mechanism |
| 10_30 | 30 / 60 / 90 | 93.1 / 147.0 / 95.1 | 180.3 / 181.0 / 182.8 | ≥1.94 / ≥1.23 / ≥1.92 | stall (1.01–1.14× elastic) |
| 10_421 | 0 / 30 / 90 / 120 | 90.5 / 144.8 / 187.8 / 98.7 | 315.1 / 391.2 / 341.1 / 284.3 | 3.48 / 2.70 / 1.82 / 2.88 | mechanism (timeout after it) |
| 10_421 | 60 / 150 | 236.6 / 81.8 | 430.4 / 261.7 | ≥1.82 / ≥3.20 | stall / timeout |
| 10_460 | 60 / 90 | 198.0 / 167.4 | 156.5 / 210.3 | 0.79 / 1.26 | mechanism, but r < 1 is impossible for global collapse → local mechanism at a coupling |
| 10_460 | 0 / 30 / 120 / 150 | — | — | — | stall |

**Verdict: INCONCLUSIVE. The step 3 claims are retracted.**
1. "λ_c is nearly constant across directions on 10_30" was an artifact: 3 of those 6 values were solver stalls at similar loads.
2. "CONTINUE (CV 30.7%)" on 10_30 rested on those stalls. The 3 genuine mechanisms give r = 3.0–3.2.
3. **Root cause:** elastic–perfectly-plastic material with loads applied as nodal forces at the couplings. Elements at the coupling nodes yield first (they carry the stress peaks we excluded from λ_y). Newton then stalls at the 1e-5 minimum increment, or a local punch-through mechanism forms below the global first yield.

**Next iteration (proposed, not run):** keep elements within 3 mm of the couplings elastic, matching the "away" definition of λ_y. Add 0.1% linear hardening so the ramp never stalls. Define collapse by the twice-elastic-slope criterion only. Use h ≤ 3 mm so coarse λ_y is within 5% of fine.

**Spend:** step 3b about $2.7 (12 runs about $2.43, fine checks $0.19, probes about $0.05). Running total about $4.6.

## Step 3c — elastic coupling pad, 0.1% hardening, twice-elastic-slope collapse (2026-12-17)

**Setup:** elements within 3 mm of the couplings are elastic (4.3k elements). E_t = 113.8 MPa. Ramp to 6λ_y; ccx is stopped once the twice-elastic-slope (TES) line is crossed. h = 3 mm on all brackets. Modal 2 CPU / 8 GiB; solver limit 3,300 s.

| Item | θ | λ_y coarse (kN) | λ_y fine (kN) | λ_c TES (kN) | r (coarse λ_y) | stop | increments | cost $ |
|---|---|---|---|---|---|---|---|---|
| 10_30 | 0 | 54.4 | 58.7 | 216.1 | 3.97 | TES crossed | 67 | 0.072 |
| 10_30 | 30 | 93.1 | 93.5 | 325.6 | 3.50 | TES crossed | 59 | 0.067 |
| 10_30 | 60 | 147.0 | 164.8 | 436.7 | 2.97 | TES crossed | 50 | 0.048 |
| 10_30 | 90 | 95.1 | 97.1 | 272.7 | 2.87 | TES crossed | 48 | 0.054 |
| 10_30 | 120 | 55.0 | 57.4 | 204.7 | 3.72 | TES crossed | 63 | 0.072 |
| 10_30 | 150 | 47.4 | 50.3 | 187.2 | 3.95 | TES crossed | 66 | 0.078 |
| 10_421 | all 6 | 76–243 | — | — | — | time limit at 20–25 increments, still elastic-dominated (disp/elastic = 1.0) | — | ≈0.154 each |
| 10_460 | all 6 | 76–236 | — | — | — | time limit at 25–33 increments, same | — | ≈0.152 each |

- **10_30 (all 6 runs valid, pin displacement 2.0–2.3× elastic at the stop):** mean r 3.50, CV(r) 12.6%, range 2.87–3.97. A constant multiplier is off by up to 18%. With fine-mesh λ_y as the denominator, CV is about 12.9%.
- **H1 (kill if CV < 10%) on 10_30 alone:** continue, but only 2.6 points above the line. The 3-bracket test is still incomplete.
- **Modelling sensitivity:** the elastic pad raised λ_c on 10_30 by about 25% compared with step 3b's genuine EPP mechanisms (e.g. 0°: 216 vs 173 kN). The reserve depends materially on how the coupling zone is modelled.
- **Failure:** at h = 3 mm, 10_421 and 10_460 have about 55–57k tets. Serial SPOOLES on 2 cores took about 130–165 s per increment, and the runs stopped at 1.2–1.5λ_y. Coarse λ_y on these brackets is still up to 22% below fine at h = 3 mm. The 3 mm exclusion boundary sits on a steep stress gradient, so "away" λ_y is cutoff-sensitive there.
- **Spend:** step 3c $2.23. Running total about $6.8.

## Step 3c-b — 10_421 and 10_460 at h = 3.7 mm; three-bracket verdict (2026-12-17)

**Setup:** as step 3c, with increment max 0.03 (10_30 used 0.01). r = λ_c(TES, coarse) / λ_y(fine, step 1).

| Item | r at θ = 0 / 30 / 60 / 90 / 120 / 150 | CV(r) |
|---|---|---|
| 10_30 | 3.68 / 3.48 / 2.65 / 2.81 / 3.57 / 3.72 | 12.9% |
| 10_421 | 4.52 / 4.39 / 3.18 / 3.13 / 3.76 / 4.24 | 14.4% |
| 10_460 | 4.32 / 4.28 / 3.28 / 2.77 / 3.66 / 4.06 | 15.1% |

All 18 runs crossed TES, with pin displacement 2.0–2.7× elastic at the stop. 10_421 and 10_460 cost $0.87 for all 12 runs.

**H1 (pre-registered, kill if CV(r) < 10%):** CV = 15.6% over 18 runs → **CONTINUE.**

**Sharper kill test (closed-form predictor of λ_c from linear quantities; error relative to the true λ_c):**

| Predictor | Worst error | Mean error |
|---|---|---|
| constant r × λ_y | 37.4% | 13.6% |
| power law a·λ_y^b, global fit (b = 0.89) | 30.4% | 12.5% |
| power law, leave-one-out within bracket | 33.6% | 10.6% |
| power law, leave-one-bracket-out | 46.9% | 19.3% |

None reach 10% → **not killed.** λ_y alone does not predict collapse.

**Pattern:** all three brackets show the same shape. r is lowest at 60–90° (in-plane, near horizontal) and highest at 0° and 150°. The direction dependence is systematic, not noise.

**Caveats:**
- 3 brackets of 2,138; one mesh size per bracket.
- The elastic coupling pad raised λ_c by about 25% on 10_30, so the absolute values are model-dependent.
- TES is a code convention, not a physical failure.
- The direction dependence of plastic reserve is known in limit analysis; any novelty must come from fast prediction of the full envelope, not from the effect itself.

**Spend:** about $7.7 in total (kill-test budget $10).

## Correction and dataset plan (2026-12-18)

**Correction:** 10_30, 10_421 and 10_460 are all variants of DeepJEB seed design **10**. DeepJEB has 2,138 brackets from 263 seed designs. The shared reserve-vs-direction pattern in step 3c-b is therefore shown within **one design family**, not across designs.

**Dataset (pipeline/modal_dataset.py):**
- **Brackets:** 50 brackets, one from each of 50 randomly chosen seed designs (random seed 2026; design 10 excluded). The list is in pipeline/dataset_items.json.
- **Load directions:** 6 in-plane directions.
- **Mesh:** h chosen so tets ≈ 30k (h = (5.4·V/30000)^{1/3}, clamped 2.5–5 mm).
- **Gate:** linear max displacement within 6% of the DeepJEB labels (ver, hor). No fine step-1 solve.
- **Ramp:** to 7λ_y in 5% steps. Subsampling the step-3c curves shows TES changes by at most 1% between 1% and 5% steps.
- **Execution:** the 6 ramps run in parallel in one 6-CPU / 16 GiB container. Ramp limit 1,400 s; container limit 1,750 s.
- **Cost bound:** worst case 50 × 1,750 s × $0.000114/s = $9.98.
- **Robustness:**
  - The job is idempotent; a finished bracket is never solved again.
  - Every outcome, including errors, is written to the Volume.
  - Containers scale down after 10 s.
  - A deploy counts only if the "App deployed" line appears. A failed deploy earlier left old code live.

## Dataset v1 — 50 seed designs × 6 directions (2026-12-18)

**Run:** a detached Modal pipeline (extract → pilot → automatic gate → main), pipeline/modal_dataset.py.
- **Pilot 1 stopped the run automatically:** 221_76 had r > 7 at 30°. P_FACTOR was raised to 10, the ramp limit to 1,500 s and memory reduced to 10 GiB. The fix was applied once, with no manual reruns of the main batch.
- **Pilot 2:** passed.
- **Main batch:** 47 brackets in parallel, finished in 20 minutes, no container exceptions.

| Metric | Value |
|---|---|
| Brackets solved | 48 / 50 (485_170: remesh bbox mismatch; 551_425: Gmsh parametrization failure on every variant) |
| Ramps | 288: 278 collapses (TES), 10 lower bounds (survived 10λ_y; all in 209_302, 416_499, 523_163) |
| Linear gate (max \|Δdisp\| vs DeepJEB labels) | ≤ 5.97% (all passed the 6% gate) |
| Peak memory per ccx | ≤ 1.2 GiB |
| Cost | brackets $3.41; plus extraction, orchestration and the failed pilot ≈ $3.9 in total |

**Results (r uses coarse-mesh λ_y "away"):**
- **Reserve:** median r 3.88; 5–95% range 2.63–6.22.
- **Within-bracket spread:** CV(r) median 13.3% (3.6–25.9%). 76% of the 45 fully uncensored brackets reach ≥ 10%.
- **Direction of lowest reserve:** 90° in 30/48 brackets, 60° in 13, others in 5.

**Predicting λ_c from linear first yield (error relative to true λ_c):**

| Predictor | Median | 90th percentile | Worst |
|---|---|---|---|
| global median r × λ_y | 14.3% | 42.9% | 158% |
| power law in λ_y, leave-one-bracket-out | 15.6% | 41.5% | 175% |
| each bracket's own median r × λ_y (oracle) | 8.4% | 33.0% | 136% |

**Interpretation:**
- First yield is a poor proxy for collapse across designs, so collapse needs its own predictor.
- The censored and extreme-r cases have very low λ_y (22–30 kN), i.e. a local stress concentration just outside the 3 mm exclusion zone. **λ_c is the robust label; r inherits the hot-spot and mesh sensitivity of λ_y.**

**Caveats:**
- One mesh per bracket (h 2.8–4.6 mm), with no fine-mesh λ_y.
- The elastic coupling pad is a modelling choice.
- TES is a code convention.

## Baseline — predicting λ_c of an unseen bracket from cheap quantities (2026-12-18)

**Setup:**
- **Script:** pipeline/baseline_geometry.py, numpy ridge regression on log features with target log λ_c.
- **Data:** 48 brackets, 278 uncensored ramps.
- **Evaluation:** leave-one-bracket-out; the penalty is chosen by inner leave-one-bracket-out on the training brackets only.
- **Labels:** DeepJEB bracket_labels.csv, stored in data/ (downloaded from DeepJEB) .

| Model (features + direction one-hot) | Median error | 90th percentile | Worst |
|---|---|---|---|
| A: first yield × global median r (previous baseline) | 15.0% | 43.2% | 163% |
| B: direction only | 27.0% | 79.2% | 248% |
| C: volume, area, principal inertias | 12.0% | 30.3% | 104% |
| D: C + DeepJEB linear labels (4 max displacements, 2 mode frequencies) | 9.3% | 24.9% | 92% |
| E: D + our linear solve (first yield here and minimum, pin stiffness along θ) | **7.4%** | **18.6%** | 78% |
| F: first yield + pin stiffness | 7.8% | 21.9% | 71% |
| G: **pin stiffness along θ only** | **7.9%** | **21.3%** | 72% |
| H: first yield only | 14.0% | 39.1% | 157% |

**Findings:**
- **Stiffness predicts collapse; first yield does not.** The elastic pin stiffness along the load direction, from one linear solve, predicts collapse of an unseen design with 7.9% median error. First yield gives 14%, and adding it to stiffness adds nothing.
- **Sharper kill test (closed-form from linear quantities within 10%):** passed at the median (7.9%), failed in the tail (90th percentile 21%, worst 72%). A learned geometry model is only justified if it cuts the tail substantially below G.

**Caveats:**
- 48 brackets; feature selection was exploratory (8 models reported, all shown).
- The stiffness feature is the first elastic increment of the ramp (equal to a linear solve).

## Tail analysis of the stiffness-only predictor G (2026-12-18)

Script: pipeline/tail_cases.py. The tail is the worst 10% of 278 predictions (|error| ≥ 21.3%, n = 28).

- **Bracket-level, not direction-level:** 3 brackets hold 17 of the 28 tail cases. 35_561 has 6/6 directions in the tail with a mean error of 63%; 25_234 has 5/6 (35%); 163_605 has 6/6 (24%). Within a bracket the error has the same sign in every direction, so it is a whole-part offset.
- **Unsafe direction:** 15 of 28 tail cases overestimate collapse. All of 35_561 and 25_234 are overestimates (+29% to +72%).
- **35_561 at 90°:** collapse 129 kN against stiffness 86 kN/mm, so collapse/stiffness = 1.5 mm. Brackets with similar stiffness (147_59, 59_422; 63–64 kN/mm) reach about 3 mm. It is the thinnest-walled part (mean wall 2V/A = 6.3 mm) with the lowest reserve (r = 1.5–2.2, collapse within 4–5 increments).
- **Not explained by the run metadata:** mesh size, elements across the wall, gate error, first-yield hot-spot ratio, inertia anisotropy and TES step size all have |Spearman| ≤ 0.19 with the error.
- **Hypothesis (not yet tested):** the load-path type sets the stiffness-to-collapse ratio. Membrane/tension-dominated parts have a low reserve (shape factor ≈ 1) and are stiff for their strength; bending-dominated parts have a high reserve. If so, a strain-energy split (membrane vs bending), or the location and extent of yielding at collapse, would separate the tail.

## Tail diagnostic — load-path uniformity and yielded region at 0.97 λ_c (2026-12-18)

Script: pipeline/modal_diag.py. The mesh is identical to dataset v1. "Share" counts nodes outside the 3 mm coupling zone; meshes are near-uniform, so node share ≈ volume share. Cost $0.33.

| Bracket (G error) | Linear share > 50% of peak | Mean σ/σ_peak | Yielded share at 0.97 λ_c | Yield location: pin / bolt / elsewhere |
|---|---|---|---|---|
| 35_561 (+46…+72%, tail) | **4.8–13.5%** | **0.19–0.27** | 4–10% | 0–5% / 0–9% / **88–100%** |
| 25_234 (+29…+50%, tail) | 0.2–1.7% | 0.11–0.14 | 7–9% | 1–2% / 29–41% / 58–71% |
| 29_388 (≈4%, typical) | 0.8–3.2% | 0.16–0.23 | **18–20%** | 4–10% / 26–35% / 61–67% |
| 466_324 (≈4%, typical) | 0.0–0.9% | 0.13–0.16 | ≥ 6–17% (time limit at 900 s, load < 0.97 λ_c) | 9–19% / 12–46% / 40–72% |

- **Uniform-stress (tension-like) hypothesis:** holds for 35_561, which is 3–10× more uniformly stressed than the others and collapses by a body mechanism away from the couplings. It **does not hold for 25_234**, which is as non-uniform as the typical brackets. Not confirmed as a general explanation.
- **Weaker common signal:** both tail brackets collapse with a small yielded region (4–10%), against 18–20% for 29_388, i.e. little plastic redistribution. 466_324 is incomplete, so this rests on one clean comparison.
- **Verdict:** the tail is not explained by one linear-solve feature. Explaining it needs either many more tail examples or the yielded-region pattern itself, which a field-level geometry model would have to learn.

## Dataset v2 — 250 brackets, one per seed design (2026-12-19, phase 1)

Scripts: pipeline/dataset_select.py (v2, seed 2027), modal_dataset.py (`pipeline` with pilot 5 / allowed 1 bad / budget-capped batches of 40; `retry_fine`), dataset_launch.py. Evidence: evidence/ (Hugging Face dataset) ds_v2/ (250 results), ds_v2_attempts/ (8 archived first attempts), _status_v2.json, dataset_pipeline_call_v2.txt, dataset_retry_calls_v2.json. Config identical to v1 (C3D10 ~30k tets, J2 + 0.1% hardening, elastic pad, TES, P_FACTOR 10, 6 directions).

| Hypothesis | Parameters | Hardware | Wall | Peak RSS | Physics check | Verdict |
|---|---|---|---|---|---|---|
| The v1 pipeline scales to 250 seed designs with < 5% failed brackets | 200 new + 50 v1 (cached); budget cap US$25 | Modal CPU, 6 cores / 10 GiB per bracket, 40 parallel | ~2.5 h after extract | ≤ 1.2 GiB per ccx | Linear gate: max displacement within 6% of DeepJEB labels | **Pass: 10/250 failed (4.0%)**; 8/200 new (4.0%) |

- **Outcome:** 240/250 brackets solved. 1,440 ramps: 1,414 TES collapses and 26 that survived the full ramp to 10× first yield (lower bounds). No time-limit stops.
- **Failures (reported, not replaced):** 5 meshing (2 parametrization, 3 bounding-box mismatch; 2 of them from v1), 5 linear-gate misses (all too stiff by 6.1–7.3%).
- **Retry rule (decided before results):** gate misses re-solved once with h × 0.8; the first attempt is archived. 3 of 8 then passed (150_291, 207_238, 572_485). 411_295 was restarted by Modal mid-retry and skipped because of a bug (fixed: a restarted retry now resumes from the archive); its rerun also failed.
- **Cost:** US$14.41 for brackets and retries (cap US$25; expected US$14).

### Systematic offset against DeepJEB labels
- Our max displacement is lower (stiffer) than the DeepJEB label in 93% (vertical) and 95% (horizontal) of brackets; median −2.6% / −2.3%, 5th–95th percentile −5.4% to +0.6%.
- **Mesh ladder** (linear only, h × 1.0 / 0.8 / 0.65, ~30k → ~100k tets; ×0.5 failed to mesh for all five): three typical brackets stay at −2.4% to −3.3% at every size, so **the offset is not our discretization**; it is a model difference with DeepJEB (geometry from the remeshed boundary, coupling, element formulation or how the label is measured). The two persistent gate misses converge toward the labels (634_476: −7.3% → −3.2%), so for thin or detailed parts the ~30k-tet mesh is too coarse.
- Cost US$0.29. Script: `linear_ladder`. Evidence: evidence/ (Hugging Face dataset) mesh_check/ladder/.

### Fine-mesh check of the nonlinear labels (phase 1 step 2)

| Hypothesis | Parameters | Hardware | Cost | Physics error | Verdict |
|---|---|---|---|---|---|
| Collapse loads change < 5% on a finer mesh | 20 random clean brackets (seed 2028), all 6 directions, h × 0.8 (~55k tets), ramp limit 3000 s | Modal CPU 6 cores / 10 GiB | US$4.20 (cap US$10) | Collapse: median \|Δ\| 1.4%, 90th pct 4.3%, max 7.6%; 94% of 112 directions within 5% | **Pass for collapse**, with a stated label uncertainty |

- **First yield is mesh-sensitive:** median |Δ| 5.6%, 90th percentile 14.2%, max 138%. Only 43% of directions are within 5%. The reserve ratio (collapse / first yield) inherits this (90th percentile 13.4%). Peak-stress quantities depend on the mesh; the collapse load does not.
- 525_22 passed the gate on the normal mesh and failed it on the finer mesh; 2 directions stopped at the time limit.
- Refinement ratio is 1.25 in h, below the ≥ 1.3 usually asked for a grid-convergence index. Stated as a limitation.
- Evidence: evidence/ (Hugging Face dataset) mesh_check/ds_fine/, mesh_check_items.json, mesh_check_calls.json.

### Baselines on v2 (240 brackets, 1,419 uncensored collapse loads, leave-one-bracket-out)

| Model | Median | 90th pct | Worst |
|---|---|---|---|
| A first yield × median reserve | 14.4% | 42.9% | 166.7% |
| G pin stiffness + direction | 8.5% | 20.5% | 68.7% |
| D geometry + DeepJEB linear labels | 7.4% | 20.0% | 81.2% |
| E all features incl. our linear solve | 5.5% | 14.8% | 55.9% |

- The v1 picture holds at 5× the data: the stiffness rule (G) is at 8.5% median / 20.5% 90th percentile, versus 7.9% / 21.3% on 48 brackets.
- label noise floor from the fine-mesh check (median 1.4%, 90th percentile 4.3%) is well below every model's error, so the models are not limited by label noise yet.

### Gate G1
- Failed brackets < 5%: **met** (4.0%).
- Fine-mesh check within 5%: **met for the collapse load** at the median and for 94% of directions; 7 of 112 directions differ by 5–7.6%. Publish the collapse labels with this uncertainty, and do not publish first-yield or reserve ratio as precise labels.
- Total phase 1 compute so far: about US$19 (cap US$35).
