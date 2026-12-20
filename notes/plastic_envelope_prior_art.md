# Prior art — predicting plastic-collapse envelopes (2026-12-18)

**Question:** does anyone already predict a part's plastic-collapse load as a function of load direction (the collapse envelope) for arbitrary 3D geometry, quickly and without a nonlinear solve per direction?

| Line of work | What it does | Overlap with us | Source |
|---|---|---|---|
| Point-DeepONet (Park & Kang, Neural Networks 2026) | Elastic–plastic (Ti-6Al-4V, σ_y 227.6 MPa, linear hardening) OptiStruct fields on **DeepJEB brackets**, load direction as a continuous input. 3,000 cases. | Same parts, same family of physics. Predicts **fields at a given load (35–45 kN)**, not collapse load, reserve or envelope. | arxiv.org/abs/2412.18362 |
| Geom-DeepONet / GINOT "bracket lug" | Elasto-plastic fields on a parametric lug (length, thickness, hole radius). | Field surrogate; no limit load. | arxiv.org/abs/2306.03645, arxiv.org/abs/2504.19452 |
| FELA + ML failure envelopes, anchor foundations (Int J Civ Eng 2026) | ML surrogates of 3D V-H-M **failure envelopes** trained on finite-element limit analysis. | **Same concept** (an envelope in load space, learned from limit analysis), but geotechnical and with parametric geometry. | link.springer.com/article/10.1007/s40999-026-01270-w |
| Composite failure envelopes (ANN biaxial envelope 2025; DeepONet granular envelopes 2026) | Learned failure surfaces under multiaxial load from simulations. | Same concept at the **material** level, not component geometry. | sciencedirect S0266353825001447; arxiv.org/abs/2604.19027 |
| Shakedown DNN (IJSS 2026) | Neural network *solves* the upper-bound shakedown/limit problem for a 3D structure over a load domain. | Replaces the solver for one structure; not a surrogate across geometries. | sciencedirect S0020768326005548 |
| Limit-load ML surrogates (civil frames, stiffened cylinders, XAI limit load 2025, PART Engineering) | Scalar collapse load from parametric inputs. | Scalar, parametric, usually one load direction. | ijoce.iust.ac.ir/article-1-546-en.pdf; sciencedirect S0263823125014545; scitepress 2025/135198 |
| Aerospace lug method (Melcon & Hoblit 1953; Air Force method) | Empirical **oblique-load interaction curves** for lug ultimate strength. | Direction-dependent capacity is long-standing practice, but only for the standard lug shape. | mechanicalc.com/theory/lug-analysis |
| DeepJEB / SimJEB surrogates (incl. OOD/UQ pipeline, Dec 2026) | Linear static fields and scalars. | No plasticity or collapse. | arxiv.org/abs/2612.12282 |

## What is taken
- Learned failure envelopes in load space (foundations, composites).
- Elastoplastic field surrogates on DeepJEB brackets with variable load direction (Point-DeepONet).
- Scalar limit-load surrogates for parametric structures.
- The engineering fact that capacity depends on direction (lug interaction curves; limit analysis textbooks).

## Gap found (not proven absent: web search only, not a full literature review)
1. Predicting the **full collapse envelope** (λ_c as a function of direction) for **non-parametric 3D CAD parts**.
2. An envelope representation that is **convex and symmetric by construction**. The lower-bound theorem guarantees this for EPP J2, and it would allow certified bounds from a few solves.
3. A public benchmark of collapse envelopes on DeepJEB. None exists; the step 3c pipeline produces one at about $0.07 per direction.

**Novelty level:** an applied, publishable gap (dataset + convex-envelope method + measured error against a constant-multiplier baseline). It is not a new physical effect. Closest threat: the Point-DeepONet authors extending to collapse loads.
