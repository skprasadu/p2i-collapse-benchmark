# Learned collapse model — pre-registration (2026-12-19, phase 1 step 4)

## Target
For bracket $b$ and in-plane load direction $\theta \in \{0,30,\dots,150\}^\circ$, predict
$$y_{b\theta} = \ln \lambda_c(b,\theta)$$
where $\lambda_c$ is the twice-elastic-slope collapse load (kN) from the dataset v2 nonlinear solves (J2 plasticity, $\sigma_y = 880$ MPa, $E_t = 113.8$ MPa). Censored directions (survived $10\lambda_y$) are excluded. Data: 240 brackets, 1,419 uncensored loads.

## Protocol
- Leave-one-bracket-out (LOBO): every direction of a test bracket is predicted by a model that never saw that bracket. Hyperparameters are chosen inside the training folds only.
- Error per prediction: $e = |\hat\lambda_c/\lambda_c - 1|$. Report median, 90th percentile and worst.
- **Unsafe rate:** the share of predictions with $\hat\lambda_c > 1.10\,\lambda_c$ (strength over-predicted by more than 10%).
- **Label noise floor** from the fine-mesh check: median 1.4%, 90th percentile 4.3%.

## Baselines (already measured, LOBO, 240 brackets)
- G, stiffness rule (ridge on $\ln k_e$ + direction): median 8.5%, 90th percentile 20.5%.
- E, best linear model (ridge on geometry scalars, DeepJEB linear labels, first yield, $\ln k_e$, direction): median 5.5%, 90th percentile 14.8%.

## Hypothesis
A nonlinear learner with geometry information beats the best linear model on unseen designs. **Pass** if, for at least one pre-declared model:
1. the 90th-percentile error is $\le 12\%$ (at least 20% below E's 14.8%), **and**
2. the unsafe rate is lower than E's.

## Stages
- **A (local, free):** gradient-boosted trees on the same features as E, and on E without first yield (first yield is mesh-sensitive: median change 5.6% under refinement).
- **B (Modal, < US$1):** add geometry descriptors computed from each deck: wall-thickness distribution, smallest cross-section between the pin and the bolts, pin-to-bolt distances and bolt spacing. Then repeat A.

## Kill criterion
If neither stage passes, conclude that on 240 designs, learned models do not beat simple stiffness-based features. Publish that as a negative result. More data is then the bottleneck, which motivates the P2i-owned geometry generator in phase 3. Do not try further model families on these 240 brackets after seeing the results.

## Result (2026-12-19): did not pass

| Model (LOBO, 240 brackets, 1,419 loads) | Median | 90th pct | Worst | Unsafe (> +10%) |
|---|---|---|---|---|
| G ridge: stiffness + direction | 8.5% | 20.5% | 68.7% | 20.5% |
| E ridge: all features (reference) | 5.5% | 14.8% | 55.9% | 13.9% |
| E− ridge without first yield | 5.5% | 14.8% | 56.6% | 13.6% |
| A1 boosted trees: all features | 5.0% | 13.9% | 81.3% | 13.4% |
| A2 boosted trees without first yield | 4.9% | 13.8% | 79.2% | 12.8% |
| B1 ridge + geometry descriptors | 5.0% | 14.0% | 47.3% | 12.8% |
| B2 boosted trees + geometry descriptors | 4.7% | 13.1% | 66.3% | 12.3% |
| **B3 boosted trees without first yield + geometry descriptors** | **4.6%** | **12.9%** | 59.7% | **11.4%** |

- **Verdict: FAIL** against the pre-registered bar. The best model (B3) cut the 90th percentile from 14.8% to 12.9% (−13% relative; the bar was ≤ 12%, −20%) and lowered the unsafe rate from 13.9% to 11.4% (criterion 2 met).
- **What the data says:**
  - Learned models and geometry each help, consistently but modestly.
  - Removing first yield never hurts, which is consistent with its mesh sensitivity (study 003).
  - Trees have worse single worst cases than ridge (60–81% vs 47–56%): with 240 designs they extrapolate badly on unusual parts.
- **Per the kill criterion:** no further model families on these 240 brackets. Data is the bottleneck. This supports the P2i-owned geometry generator (phase 3) and makes the tail cases (bracket-level offsets, study 002) the target for a field-level model trained on more designs.
- Runtime: about 30 min per stage on a laptop CPU. Geometry descriptors: Modal, 10 × 1-CPU containers, < US$0.10.
- Scripts: pipeline/learned_model.py (stage A; `B` argument for stage B), pipeline/modal_geom.py. Evidence: evidence/ (Hugging Face dataset) geom_descriptors.json.
