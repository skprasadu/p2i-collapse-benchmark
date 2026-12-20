# Plastic-reserve load envelope: mathematical formulation

## Problem

A bracket $\Omega$ (Ti-6Al-4V) has its bolt interfaces fixed and carries a resultant load $\mathbf{P}\in\mathbb{R}^m$ at the pin interface. Here $\mathbf{P}=(F_x,F_y,F_z,T_z)$, applied through a distributing coupling (RBE3-equivalent).

**Linear range.** Small strain, isotropic elasticity. By superposition,

$$\boldsymbol\sigma(\mathbf{x};\mathbf{P})=\sum_{k=1}^{m}P_k\,\hat{\boldsymbol\sigma}_k(\mathbf{x}),$$

where $\hat{\boldsymbol\sigma}_k$ is the stress field for unit load case $k$. Von Mises stress is therefore a quadratic form in the load:

$$\sigma_{vm}^2(\mathbf{x};\mathbf{P})=\mathbf{P}^\top \mathbf{Q}(\mathbf{x})\,\mathbf{P},\qquad Q_{kl}(\mathbf{x})=\tfrac32\,\hat{\mathbf{s}}_k(\mathbf{x}):\hat{\mathbf{s}}_l(\mathbf{x}),$$

with $\hat{\mathbf{s}}_k$ the deviatoric part of $\hat{\boldsymbol\sigma}_k$.

**First-yield envelope** along a load direction $\mathbf{d}$ with $\|\mathbf{d}\|=1$:

$$\lambda_y(\mathbf{d})=\frac{\sigma_Y}{\max_{\mathbf{x}\in\Omega_h}\sqrt{\mathbf{d}^\top\mathbf{Q}(\mathbf{x})\,\mathbf{d}}}.$$

This is exact given $m$ linear solves; no learning is involved. Nodes inside the coupling-influence zone are excluded and reported separately, because stress there is a modelling artefact.

**Collapse envelope.** For elastic-perfectly-plastic $J_2$ material, $\lambda_c(\mathbf{d})$ is the limit-load multiplier. It comes from an incremental nonlinear solve with a fixed displacement-based collapse criterion: the twice-elastic-slope rule on the load versus pin-displacement curve, or non-convergence at the arc-length limit. Lower-bound theorem: the set $\{\mathbf{P}:\ \mathbf{P}\text{ is safe}\}$ is **convex** and contains the first-yield set.

**Plastic reserve:** $r(\mathbf{d})=\lambda_c(\mathbf{d})/\lambda_y(\mathbf{d})\ge 1$.

## Hypothesis (falsifiable kill test)

$H_1$: $r$ varies materially with both direction and geometry. Across 3 DeepJEB brackets × 6 in-plane directions ($F_x$–$F_z$ plane, 0–150°), the coefficient of variation of $r$ is at least **10%**.

**Kill:** CV$(r)<10\%$. Then $\lambda_c\approx \bar r\,\lambda_y$ needs no learned model.

## Gates

- **G0, data:** bolt and pin interfaces are identified automatically on the DeepJEB B-rep or solver deck.
- **G1, parity:** our linear CalculiX solve reproduces DeepJEB's maximum displacement magnitude within 5% per load case. Stress parity is reported but not gated, because peak stress depends on mesh and coupling.
- **G2, equilibrium:** reaction force imbalance below 1%.
- **Budget:** step 1 at most \$1; whole kill test at most \$10 on Modal CPU; no GPU.

## Data

DeepJEB (ODC-By; research use, see `notes/jeb_phase0_license_check.md`). Load definitions from the DeepJEB paper §3: vertical 35.6 kN (+z), horizontal 37.8 kN (+x), diagonal 42.3 kN at 42° from vertical, torsion 565 N·m about −z.
