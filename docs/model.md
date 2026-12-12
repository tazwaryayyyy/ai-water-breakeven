# Model Specification and Methodological Basis

## Accounting Framework

### Water Withdrawal vs. Water Consumption
Water accounting in this model maintains a strict separation between withdrawal and consumption:
- **Freshwater Withdrawal:** Total volume of freshwater extracted from surface or groundwater sources for operational cooling or industrial processing.
- **Freshwater Consumption:** The subset of withdrawn water evaporated, transpired, incorporated into products, or otherwise removed from the local hydrological basin.

Mixing withdrawal and consumption within a single scenario without an explicit hydrological conversion bridge represents a physical accounting error and is strictly prohibited (`allow_mixed_basis` is not supported). Scenarios must evaluate either withdrawal or consumption across both costs and benefits.

### Operational Scopes
Data center water footprints encompass multiple operational tiers:
- **Scope 1 (Direct):** On-site water consumed or withdrawn for facility cooling, humidification, and facility operations.
- **Scope 2 (Indirect):** Off-site water consumed or withdrawn at power plants to generate the electricity supplied to compute infrastructure.
- **Scope 3 (Embodied):** Water used in upstream semiconductor fabrication, server manufacturing, and data center construction (omitted from this model).

In the `global` scenario configuration, baseline values from Li et al. (2025) (`W_direct_global` for withdrawal: `4.2–6.6 billion m³/yr`; `W_direct_global_consumption` for consumption: `0.38–0.60 billion m³/yr`) already combine **Scope 1 (on-site cooling) + Scope 2 (off-site electricity generation)** operational AI water into a single direct parameter, rather than direct cooling alone, and set `W_indirect_global = 0` (`W_indirect_global_consumption = 0`) with `k = 0` so Scope 2 water is not double-counted. For `us` accounting, direct Scope 1 (`W_direct_us`, 17.4 billion gallons in 2023) and indirect Scope 2 (`W_indirect_us`, 211 billion gallons in 2023) rows are separated using empirical benchmarks from LBNL-2001637 (Shehabi et al., 2024, `doi:10.71468/P1WC7Q`), with $k \in [0, 1]$ controlling Scope 2 inclusion. Separately, the IEA *Energy and AI* (2025) water figure (~560 billion L = 0.56 billion m³ in 2023, rising to ~1,200 billion L in 2030) cited in `g_global`, `G_global`, and `g2_global` is an **all-data-center global water consumption reference** used to inform growth-rate assumptions—not an AI-only indirect water measurement.

### Regional Scopes and Boundary Consistency
- **`region = "global"`, `basis = "consumption"` (Runnable):** Evaluates combined global Scope 1+2 AI water consumption against global desalinated production supply credit (`D_desal`) and global agricultural crop blue-water consumption (`A_solar_food_consumption`).
- **`region = "global"`, `basis = "withdrawal"` (Excluded):** Agricultural withdrawal denominator rows (`A_solar_food`, `r_solar_food`) have `MISSING` sources. Validation fails fast and `reproduce` skips this combination with an explicit reason.
- **`region = "us"`, `basis = "consumption"` and `basis = "withdrawal"` (Excluded / Reserved):** US data center consumption baselines (`W_direct_us`, `W_indirect_us`) are recorded in `data/parameters.csv` for reference, but US-scale benefit pathways and US withdrawal baselines are uncataloged. Pairing US costs with global benefits is blocked during validation and skipped in `reproduce`.

### Calendar-Year Conventions
- **Baseline Reference Year:** **2027** ($t = 0$).
- **Compounding Steps:** Simulation time steps $t = 1$ through $t = 50$ represent calendar years **2028 through 2077** (50 annual steps after the baseline). 2027 is the baseline reference year, followed by 50 discrete annual growth and benefit increments.
- Trajectory outputs (`cost_trajectory.csv`, `net_balance_by_horizon.csv`, `conditions.csv`) provide explicit `calendar_year` columns mapped as $\text{calendar\_year} = 2027 + t$.

The default configuration (`configs/base.toml`) and CLI select `region = "global"` and `basis = "consumption"`.

---

## Governing Equations

### Two-Phase Operational Cost Trajectory
Annual operational water demand $C(t)$ across years $t \in [1, T]$ is governed by a two-phase compounding growth function:

```math
C(t) = (W_{\text{direct}} + k \cdot W_{\text{indirect}}) \cdot (1 + g_1)^{\min(t, G_1)} \cdot (1 + g_2)^{\max(t - G_1, 0)}
```

where:
- $W_{\text{direct}}$: Baseline operational water volume (m³/yr); Scope 1+2 combined for `global`, Scope 1 on-site only for `us`.
- $W_{\text{indirect}}$: Baseline Scope 2 indirect electricity water volume (m³/yr); `0` by construction for `global`, separated for `us`.
- $k \in [0, 1]$: Scope 2 indirect electricity water switch (active for `us` separated accounting; bypassed via $W_{\text{indirect}} = 0$ and $k = 0$ for `global`).
- $g_1$: Phase 1 annual compound growth rate (informed by IEA *Energy and AI* 2025, LBNL-2001637, and Xylem & GWI 2026).
- $G_1$: Duration of Phase 1 in years.
- $g_2$: Phase 2 long-term annual growth rate (reflecting saturation or post-transition efficiency gains).

### Technology Deployment and Ramp
For each potential benefit pathway $i \in \{\text{desal}, \text{solar food}\}$:

```math
s_i \sim \text{Bernoulli}(p_i)
```

```math
\text{ramp}_i(t) = \begin{cases}
1[t > L_i] & \text{if } R_i = 0 \\
\text{clip}\left(\frac{t - L_i}{R_i}, 0, 1\right) & \text{if } R_i > 0
\end{cases}
```

where $p_i$ is deployment probability, $L_i$ is adoption lag in years, and $R_i$ is ramp-up duration in years. Internally, $s_i = \mathbf{1}[u_i < p_i]$ is driven by retained latent uniform draws $u_i \sim \text{Uniform}(0, 1)$.

### Net Pathway Benefit
The net annual water savings credited to AI from pathway $i$ at year $t$ is:

```math
B_i(t) = s_i \cdot \alpha_i \cdot \text{Gross}_i \cdot \text{ramp}_i(t) \cdot (1 - \rho_i)
```

where:
- $\alpha_i \in [0, 1]$: Fractional attribution share credited to AI innovations. Attribution is modeled as a constant counterfactual share rather than an acceleration function; accelerating technology diffusion is documented as future work.
- $\rho_i \ge 0$: Rebound effect factor (additional water consumption induced by lower technology costs or efficiency gains).

### Gross Pathway Potentials
1. **Desalination Output:**
   ```math
   \text{Gross}_{\text{desal}} = D \cdot \theta
   ```
   where $D$ (`D_desal`) is global annual desalinated water **production/output** (m³/yr, NOT installed or contracted capacity) and $\theta$ (`theta_desal`) is the fractional increase in output from cost and energy improvements, from all causes. The AI share of the benefit is applied separately through $\alpha_{\text{desal}}$. `D_desal` uses the Jones et al. (2019) operational inventory (`95.37 million m³/day` across `15,906` operational plants = `34.81 km³/yr` at 365 d/yr, rounded to `35 km³/yr` mode), with `25–45 km³/yr` bounds across 2025–2026 assessments; Confidence `A` applies to the 2019 inventory, downgraded to `B` (low-to-moderate confidence) as a static 2027 baseline. Desalination adds supply; it does not reduce consumption (supply-credit interpretation).

2. **Electro-Agriculture / Solar Food Synthesis:**
   ```math
   \text{Gross}_{\text{solar food}} = \phi \cdot A \cdot (1 - r)
   ```
   where:
   - $A$ (`A_solar_food_consumption`): Global agricultural crop blue-water consumption baseline (`m³/yr`), separating `0.899e12` (`899 Gm³/yr`, 1996–2005 world crop blue-water footprint from Mekonnen & Hoekstra, 2011; out of `7,404 Gm³/yr` = `5,771` green + `899` blue + `733` grey), `1.08e12` mode (`1,080 km³/yr`, 2020 global blue crop water consumption across 46 crops excluding paddy rice flooding from Chukalla et al., 2025), and `1.228e12` high (`1,228 km³/yr`, 2020 including paddy rice flooding out of `6,817 km³/yr` = `5,588` green + `1,228` blue, from Chukalla et al., 2025). Held constant across 2027–2077.
   - $\phi$ (`illustrative_blue_water_displacement_share`): Exploratory land-displacement proxy share applied to $A$ (`0, 0.06, 0.13`), derived from Pikaar et al. (2018) (global cropland reduction `6%`, range `0–13%`, by 2050 from microbial protein replacing `10–19%` of crop-based animal feed protein). It is **not** a measured global agricultural blue-water displacement share and carries five physical gaps: (1) displaced feed crops are predominantly rainfed rather than irrigated; (2) water intensity varies dramatically across crops and basins; (3) feed cropland differs from the crop mix driving global blue-water consumption; (4) solar-food facilities incur direct and indirect energy, electrolyzer, and grid water footprints; and (5) regional location governs whether savings relieve local water scarcity.
   - $r$ (`r_solar_food_consumption`): Water intensity of solar-driven food relative to conventional production (`0.002, 0.01, 0.10`), referencing Sillman et al. (2020) and its explicit correction Sillman et al. (2022) (correcting the soybean protein comparator in Table 2 and Sect. 3.1.5 from `0.63` to `630 L/kg protein`, against `1–3.8 kg water/kg protein` best-case microbial protein). Verifying a single protein comparator does not validate the global `r` distribution or cross-study comparability with global agricultural blue-water consumption $A$.

### Cumulative Balance and Break-Even Criteria
The cumulative net water balance from year 1 to year $t$ is:

```math
N(t) = \sum_{\tau=1}^t \left( \sum_i B_i(\tau) - C(\tau) \right)
```

- **Sustained Break-Even Year ($t^*$):** The earliest year such that cumulative balance stays non-negative for all subsequent years through horizon $T$:
```math
t^* = \min \{ t \in [1, T] : N(\tau) \ge 0 \quad \forall \tau \in [t, T] \}
```
- **Annual Crossover Year:** The earliest individual year where annual benefit meets or exceeds annual cost:
```math
t_{\text{cross}} = \min \left\{ t \in [1, T] : \sum_i B_i(t) \ge C(t) \right\}
```
- **Horizon Net Balance ($N(T)$):** Cumulative freshwater surplus or deficit at the terminal simulation year $T$.

---

## Sensitivity and Scenario Methods

### Replicate Latin Hypercube Sampling (`replicate_lhs`) and `iid_mc`
Continuous parameters and latent deployment uniforms $(u_{\text{desal}}, u_{\text{solar\_food}})$ are sampled independently across specified distributions (uniform, triangular, lognormal, or fixed):
- **`replicate_lhs` (Default):** Splits total sample count $N$ (default `25,000`) into $K$ independent randomized Latin Hypercube replicates (`n_replicates = 25`, each with `1,000` stratified LHS draws) using independent `numpy.random.SeedSequence` child streams. Because draws within a single LHS block are negatively correlated by stratification, standard binomial Wilson intervals are statistically invalid and explicitly prohibited (`wilson_interval` raises `ValueError` unless `sampling_method == "iid_mc"`). Instead, confidence intervals (`ci_method = "replicate_lhs_t"`) and Monte Carlo standard errors (`mcse`) are computed from the $K$ independent replicate estimates using the Student-$t$ distribution with $K - 1$ degrees of freedom ($t_{0.975, K-1}$), clamped to $[0, 1]$ for probabilities.
- **`iid_mc` (Secondary Option):** Generates ordinary i.i.d. pseudo-random draws, where exact binomial Wilson 95% confidence intervals (`ci_method = "wilson"`) are valid.

### Partial Rank Correlation Coefficients (PRCC)
Sensitivity rankings evaluate monotonic non-linear relationships between sampled input parameters and cumulative balance $N(T)$ using PRCC:
- PRCC measures the correlation between rank-transformed inputs and rank-transformed outputs after partialling out rank correlations with all other inputs.
- PRCC is an index of monotonic sensitivity, not a decomposition of variance explained ($R^2$).
- **Dominance Safeguard:** If any continuous parameter exhibits $|PRCC| > 0.85$, it is flagged with a `dominance_warning` in `sourcing_priority.csv` and triggers a console warning during simulation execution.

The `sourcing_priority.csv` table includes two sensitivity columns and one deployment row per pathway:
- `abs_corr_breakeven`: Absolute partial rank correlation of each sampled continuous parameter and realized deployment draw against the sustained break-even year, with "never" coded as $T+1$.
- `abs_prcc`: Absolute partial rank correlation of each sampled continuous parameter against the cumulative net balance $N(T)$.
- `s_<pathway>` rows: Realized Bernoulli deployment draws whose break-even correlations are reported in `abs_corr_breakeven`, with `prcc` and `abs_prcc` left empty because the dominance check applies only to continuous parameters.
- `abs_corr_breakeven_given_solar_food`: Absolute partial rank correlation against the sustained break-even year restricted to runs where solar food deployed (`s_solar_food = 1`), excluding `p_solar_food` and its draw from the inputs. Empty when no deployment draws exist, fewer than three runs deployed, or the correlation is undefined.
- `breakeven_dominance_warning`: True when `abs_corr_breakeven` > 0.85, including deployment-draw rows. The separate `dominance_warning` applies only to continuous-parameter PRCC.
- `rank_notice`: Ranks depend on the current input ranges and are provisional. Pooled break-even correlations of the deployment probabilities `p_*` are mediated (attenuated) by their Bernoulli draws `s_*`; consult `abs_corr_breakeven_given_solar_food` for timing among deployed runs.

### One-at-a-Time Tornado
`tornado.csv` perturbs each continuous parameter to its low and high bound while all others sit at a deterministic baseline: the arithmetic midpoint $(low + high)/2$ for uniform inputs, the geometric median $\sqrt{low \cdot high}$ for lognormal inputs, and the mode for triangular or fixed inputs. Deployment probabilities enter the baseline deterministically (as expected-value multipliers, with no Bernoulli draws), so the swings isolate parameter sensitivity from deployment luck. Rows are ranked by the larger absolute swing in $N(T)$.

### Common-Random-Number (CRN) Knockouts
To isolate structural drivers without Monte Carlo sampling variance, knockout scenarios reuse identical replicate pseudo-random streams (`CRN`) from the baseline run while selectively overriding target parameter subsets:
- `alpha_1`: Attribution $\alpha_i = 1.0$ across all pathways.
- `success_1`: Success probability $p_i = 1.0$ across all pathways.
- `no_rebound`: Rebound factors $\rho_i = 0$.
- `no_delay`: Adoption lags $L_i = 0$ and ramps $R_i = 0$.
- `flat_cost`: Cost growth rates $g_1 = 0, g_2 = 0$.
- `desal_only`: Only the desalination pathway can deploy (`p_solar_food = 0`).
- `solar_food_only`: Only the solar-food pathway can deploy (`p_desal = 0`).
- `ceiling`: Attribution $\alpha_i = 1.0$, all deployment probabilities $p_i = 1.0$ with realized deployments forced to 1, rebound $\rho_i = 0$; lags, ramps and cost growth unchanged.

For every horizon and `p_never`, `knockouts.csv` reports both absolute probability intervals and paired CRN differences vs. baseline (`diff_vs_baseline_*_mean`, `*_se`, `*_ci_low`, `*_ci_high`, defined as `baseline - scenario` across matched replicates). For horizons below 10 years no `p_breakeven_yr*` columns exist; `fig6_knockouts` then plots `p_never` with its interval instead.

### Break-Even Threshold Surface
A 2D threshold grid spans the 5th to 95th percentiles of two selected parameters across $G \times G$ cells. For each cell, the break-even probability (with replicate-LHS $t$ or `iid_mc` Wilson intervals) is computed over shared base replicate draws of all remaining parameters, showing where the break-even probability changes.

The threshold analysis explicitly separates two horizons:
- **Reporting Horizon ($H_{\text{rep}}$):** The year by which cumulative break-even must have occurred (default: 30 years).
- **Evaluation Horizon ($H_{\text{eval}}$):** The terminal year through which the cumulative balance must remain non-negative to qualify as sustained break-even (default: 50 years, with $H_{\text{eval}} \ge H_{\text{rep}}$).
A scenario that becomes positive by year 30 but subsequently turns negative before year 50 does not count as sustained break-even through the 50-year evaluation horizon.

Threshold analysis supports optional range overrides (`--x-range LO HI`, `--y-range LO HI`) and log-spacing (`--log`) for grids spanning multiple orders of magnitude. Axis labels and the x and y columns of `threshold_map.csv` reflect the range actually used. With `--log`, both figure axes use log scales and all range bounds must be strictly positive.

Optional conditioning (`--conditional {none,solar_food,desal,both}`) forces the chosen pathway(s) to deploy in every cell, reporting thresholds conditional on deployment; the default `none` leaves deployment draws active. When a deployment probability (`p_desal` or `p_solar_food`) is swept as `--x` or `--y`, `compute_threshold_map()` retains the underlying latent uniform draws $(u_{\text{desal}}, u_{\text{solar\_food}})$ and dynamically resamples $s_i = \mathbf{1}[u_i < p_i]$ across every grid cell; combining a swept `p_*` axis with contradictory conditioning (e.g., `p_solar_food` with `--conditional solar_food` or `both`, or `p_desal` with `desal` or `both`) raises `ValueError`.

---

## Reading Results

Results are stated as "in X% of simulated scenarios under these inputs", never as real-world probabilities; "never" means no sustained break-even within $T$.

Deployment is a single Bernoulli draw per pathway, so the unconditional break-even probability cannot exceed the probability that at least one pathway deploys; report the `success_1` knockout and the threshold map alongside it.

`conditional.csv` reports, for all four deployment strata (`solar_food`, `desal`, `both`, and `any`), the runs in which that stratum applies: `n_deployed`, `p_deploy`, `n_empty_replicates`, the share of those runs with sustained break-even by each horizon (with `replicate_lhs_t` or `wilson` 95% intervals, yielding `NaN` intervals when fewer than 2 replicates contain deployments in that stratum), `p_never`, and the median and 5th to 95th percentile break-even year among those that break even.

Each single-pathway conditional row conditions on that pathway deploying while the other pathway deploys independently (`solar_food_only` and `desal_only` knockouts isolate each pathway's standalone contribution, and the `both` stratum reports joint deployment).

---

## Boundary Conditions and Methodological Limitations

1. **Spatial Aggregation:** Volumetric balances are calculated at global scale. Water is physically non-fungible across regional watersheds; savings in an agricultural basin cannot offset cooling extraction from a stressed urban aquifer thousands of miles away.
2. **Absence of Scarcity Weighting:** Cubic meters are aggregated without weighting by watershed-level baseline water stress, groundwater depletion rates, or seasonal flow variability.
3. **Exclusion of Embodied Water (Scope 3):** Upstream water consumption in semiconductor supply chains (wafer fabrication, chemical refining) and facility construction is omitted.
4. **Long-Horizon Projection Gaps:** Empirical data center power and water projections extend through 2030–2035 (IEA, LBNL). Growth assumptions between 2035 and 2077 reflect scenario assumptions rather than empirical forecasts.
5. **Static Macroeconomic Baselines:** Desalination baseline `D_desal` (a 2019 annual production inventory applied as a 2027 baseline with `B` confidence) and agricultural baseline `A_solar_food_consumption` are held constant over 2027–2077 without dynamic feedback from climate change, desalination buildout, population growth, or dietary shifts.
6. **Cropland-to-Blue-Water Proxy Gaps:** `illustrative_blue_water_displacement_share` ($\phi$) uses cropland displacement from Pikaar et al. (2018) as an exploratory proxy for blue-water displacement; rainfed feed dominance, crop/basin water-intensity heterogeneity, crop-mix differences, facility energy/grid water use, and spatial mismatch remain unmodeled.
7. **Interpretive Boundary:** All outputs reflect conditional outcomes under exploratory input distributions (`11` of `29` catalog rows remain `PLACEHOLDER`, and `2` withdrawal rows are `MISSING`). They do not constitute empirical forecasts of real-world water balances.
8. **No Discounting:** No discounting is applied.
9. **Independent Sampling:** Inputs are sampled independently across parameters.
10. **Sentinel Gross Benefits:** A `basis_notice` flags any pathway whose sampled gross benefit is identically zero; with the current `global/consumption` inputs none is.
11. **AI-System Footprint:** The water footprint of the AI-enabled systems themselves (sensors, inference, electrolyzers) is not modeled beyond the pathway intensity $r$.
12. **Deployment Bound:** Each pathway deploys or does not (one Bernoulli draw per run), so the break-even probability cannot exceed the probability that at least one pathway deploys. Use `conditional.csv` for results given deployment.
13. **Desalination Supply:** Desalination adds supply and does not reduce consumption; on the consumption basis its contribution is a supply credit, separable with the `desal_only` and `solar_food_only` knockouts.
14. **Timing Assumptions:** The solar-food lag and ramp (`L_solar_food`, `R_solar_food`) are assumptions informed by historical diffusion of energy technologies (Bento & Wilson, 2016; Grubler et al., 2016; Gross et al., 2018), which may not transfer to a food technology.

---

## Parameters and Verification

The parameter catalog is `data/parameters.csv`. Each row gives unit, basis, region, distribution (low, mode, high), source, locator, confidence, and notes. Confidence A: point value reported by the cited primary source (any spread is the author's). Confidence B: range published by, or arithmetically derived from, the cited source (including `D_desal`, where Confidence A for the 2019 inventory is downgraded to B for a static 2027 baseline); the distribution shape is the author's. Confidence C: assumption informed by sources; the mode is a judgment. Rows whose source is `PLACEHOLDER` or `MISSING` are unverified.

`validate_catalog()` audits all `29` rows (`9 sourced`, `7 assumption`, `11 PLACEHOLDER`, `2 MISSING`). `validate_parameters()` validates active scenario rows only, always rejects `MISSING` sources on active rows, and under `--strict` rejects `PLACEHOLDER` inputs on active rows only.
