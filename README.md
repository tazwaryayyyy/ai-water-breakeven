# AI Water Break-Even

Monte Carlo scenario model examining the conditions under which water benefits attributed to AI would offset the water used by AI compute. The two benefit pathways are desalination, where cost and energy gains add supply, and solar-driven food production that displaces agricultural crop water use.

Full formulation, equations, definitions, and limitations: [docs/model.md](docs/model.md).  
Step-by-step reproduction guide: [docs/reproducibility.md](docs/reproducibility.md).

> **Status Notice:** Deployment probabilities (`p_*`), counterfactual AI attribution shares (`alpha_*`), rebound factors (`rho_*`), and desalination efficiency gains (`theta_*`) remain exploratory placeholders (`PLACEHOLDER` in `data/parameters.csv`). Unconditional joint probabilities (e.g., break-even across all simulation runs) must not be cited as real-world forecasts. The analytical findings of this repository are the conditional-on-deployment trajectories, two-parameter break-even thresholds, structural knockouts, and sensitivity diagnostics. Sourced baseline inputs: global AI water baseline (Li et al., 2025), global agricultural blue-water consumption baseline `A_solar_food_consumption` (low bound from Mekonnen & Hoekstra, 2011; 2020 central and upper bounds from Chukalla et al., 2025), and global desalinated water production/output `D_desal` (2019 operational inventory from Jones et al., 2019, held as a low-to-moderate confidence static 2027 baseline). Source-informed assumptions (not measured empirical rates): `g_global`, `G_global`, `g2_global`, `illustrative_blue_water_displacement_share`, `r_solar_food_consumption`, `L_solar_food`, and `R_solar_food`.

## Quickstart

### Installation

Requires Python >= 3.11.

```bash
git clone https://github.com/tazwaryayyyy/ai-water-breakeven.git
cd ai-water-breakeven
pip install -e .
```

To install development dependencies (testing, linting):

```bash
pip install -e ".[dev]"
```

### Run Simulation

Validate the parameter catalog and active default scenario (`region = "global"`, `basis = "consumption"`), then run the default 25-replicate Latin Hypercube simulation (`N = 25,000` draws = `25` replicates $\times$ `1,000` draws/replicate) over a 50-year horizon (`2028–2077`):

```bash
# Validate catalog integrity (29 rows: 9 sourced, 7 assumption, 11 PLACEHOLDER, 2 MISSING)
# and physical consistency of the active default scenario (global / consumption)
ai-water-breakeven validate

# Execute default consumption-basis simulation (N=25,000 across 25 LHS replicates, T=50)
ai-water-breakeven run --out-dir results
```

To reproduce all runnable scenarios, figures, knockouts, and threshold maps:

```bash
ai-water-breakeven reproduce --out-dir results
```

For simulation outputs and parameter sensitivity rankings, see `summary.json`, `summary.csv`, `conditional.csv`, `knockouts.csv`, and `sourcing_priority.csv`.

## Headline Exploratory Results (`global` / `consumption`, `N = 25,000`, `25` LHS Replicates, `T = 50`)

Under the current exploratory distributions (where `11` rows remain `PLACEHOLDER`), in simulated scenarios:

- **Unconditional Break-Even Share:** `0.004%` at year 10 (`95% replicate-LHS t CI`: `0.00%–0.01%`), `3.78%` at year 20 (`3.62%–3.94%`), `18.28%` at year 30 (`17.94%–18.63%`), and `32.28%` at year 50 (`32.04%–32.52%`); `67.72%` (`67.48%–67.96%`) never achieve sustained break-even within 50 years. Median sustained break-even year among runs breaking even is `29` (calendar year `2056`; 5th–95th percentile `18–44`, i.e., `2045–2071`).
- **Terminal Net Balance $N(50)$:** Median `-43.09 km³` (`-43,087,781,245 m³`; IQR `-76.49` to `+90.05 km³`; 5th–95th percentile `-136.28` to `+407.53 km³`). Mean benefit share is `90.95%` from solar food and `9.05%` from desalination.
- **Conditional on Deployment (`conditional.csv`):**
  - `solar_food` deployed (`8,719` runs, `34.88%`): `52.32%` (`51.39%–53.25%`) break even by year 30 and `92.06%` (`91.47%–92.65%`) by year 50 (`7.94%` never; median year `29`).
  - `desal` deployed (`18,107` runs, `72.43%`): `18.86%` (`18.46%–19.27%`) by year 30 and `32.47%` (`32.00%–32.94%`) by year 50.
  - `both` deployed (`6,285` runs, `25.14%`): `54.21%` (`53.10%–55.31%`) by year 30 and `92.85%` (`92.14%–93.55%`) by year 50.
  - `any` deployed (`20,541` runs, `82.16%`): `22.25%` (`21.85%–22.66%`) by year 30 and `39.29%` (`38.94%–39.64%`) by year 50.
- **Structural Knockouts (`knockouts.csv`, paired CRN year-50 break-even probability):** `ceiling` reaches `99.95%` (baseline minus scenario: `-0.6767`, 95% paired CRN CI `[-0.6792, -0.6743]`), `success_1` reaches `92.90%` (`-0.6062`, `[-0.6096, -0.6028]`), `alpha_1` reaches `58.99%` (`-0.2671`, `[-0.2721, -0.2621]`), `flat_cost` reaches `39.89%` (`-0.0761`, `[-0.0791, -0.0731]`), `no_delay` reaches `35.14%` (`-0.0286`, `[-0.0306, -0.0266]`; year-30 reaches `35.06%`, delta `-0.1678`), `no_rebound` reaches `33.33%` (`-0.0105`, `[-0.0115, -0.0094]`), `solar_food_only` reaches `31.53%` (`+0.0075`, `[+0.0065, +0.0086]`), and `desal_only` drops to `0.26%` (`+0.3202`, `[+0.3175, +0.3229]`).
- **Top PRCC Drivers on $N(50)$:** `g2_global` (`-0.367`), `p_solar_food` (`+0.273`), `G_global` (`-0.265`), `g_global` (`-0.153`), `W_direct_global_consumption` (`-0.153`), and `illustrative_blue_water_displacement_share` (`+0.118`). Conditional on solar-food deployment, break-even timing correlates most strongly with `L_solar_food` (`0.893`) and `illustrative_blue_water_displacement_share` (`0.765`).

## Model Formulation

### Cumulative Water Balance

The cumulative net freshwater balance $N(t)$ at year $t \in [1, T]$ is:

$$N(t) = \sum_{\tau=1}^t \left( \sum_{i} B_i(\tau) - C(\tau) \right)$$

where $C(t)$ is annual operational compute water requirement and $B_i(t)$ is attributable water benefit from technology pathway $i$.

The **sustained break-even year** $t^*$ is defined as the earliest year after which the cumulative net balance remains non-negative for the remainder of the horizon:

$$t^* = \min \{ t \in [1, T] : N(\tau) \ge 0 \quad \forall \tau \in [t, T] \}$$

### Calendar-Year Mapping

- **Baseline Reference Year:** **2027** ($t = 0$).
- **Projection Steps:** $t = 1$ through $t = 50$ represent calendar years **2028 through 2077** (50 annual compounding steps following the baseline). 2027 is the baseline reference year, followed by 50 discrete annual increments.

### Operational Cost Trajectory

Data center water demand follows a two-phase compounding growth path reflecting rapid near-term scaling followed by a long-term transition rate:

$$C(t) = (W_{\text{direct}} + k \cdot W_{\text{indirect}}) \cdot (1 + g_1)^{\min(t, G_1)} \cdot (1 + g_2)^{\max(t - G_1, 0)}$$

- $W_{\text{direct}}$: Baseline operational water volume (m³/yr). For `global` scenarios (`W_direct_global` on withdrawal; `W_direct_global_consumption` on consumption), Li et al. (2025) already combines **Scope 1 (on-site cooling) + Scope 2 (off-site electricity generation)** operational AI water (`4.2–6.6 billion m³/yr` withdrawal; `0.38–0.60 billion m³/yr` consumption)—it is **not** direct on-site cooling alone.
- $W_{\text{indirect}}$ and $k \in [0, 1]$: Scope 2 indirect electricity water parameterization. For `global`, $W_{\text{indirect}} = 0$ by construction and $k = 0$ (Scope 1+2 are combined in $W_{\text{direct}}$ so indirect water is never double-counted). For `us`, Scope 1 (`W_direct_us`) and Scope 2 (`W_indirect_us`) are separated per LBNL-2001637 (Shehabi et al., 2024), where $k$ switches Scope 2 inclusion.
- $g_1, G_1, g_2$: Phase 1 growth rate, Phase 1 duration (years), and Phase 2 growth rate. Global ranges in `data/parameters.csv` are author assumptions informed by IEA *Energy and AI* (2025) all-data-center global electricity and water consumption benchmarks (specifically ~560 billion L = 0.56 billion m³ in 2023 rising to ~1,200 billion L in 2030 across **all global data centers**, not AI-only indirect water), LBNL-2001637 US projections, and Xylem & GWI (Jan 2026). No empirical source covers 2035–2077.

### Technology Benefit Pathways

For each benefit pathway $i \in \{\text{desal}, \text{solar food}\}$:

$$B_i(t) = s_i \cdot \alpha_i \cdot \text{Gross}_i \cdot \text{ramp}_i(t) \cdot (1 - \rho_i)$$

- $s_i \sim \text{Bernoulli}(p_i)$: Binary deployment success flag.
- $\alpha_i \in [0, 1]$: Constant fractional credit attributed to AI (constant attribution assumption; acceleration dynamics noted as future work).
- $\rho_i \ge 0$: Rebound effect consumption fraction.
- $\text{ramp}_i(t)$: Piecewise linear adoption ramp starting after lag $L_i$ and taking $R_i$ years to reach full deployment.
- **Desalination:** Gross benefit $D \cdot \theta$, where `D_desal` is global annual desalinated water **production/output** (m³/yr, NOT installed or contracted capacity) and $\theta$ is the fractional increase in output from cost and energy improvements from all causes. The AI share is applied separately through $\alpha$. `D_desal` is anchored to Jones et al. (2019) (`95.37 million m³/day` across `15,906` operational plants = `34.81 km³/yr` at 365 d/yr, rounded to `35 km³/yr` mode), with `25–45 km³/yr` author-judgment bounds across 2025–2026 assessments; Confidence `A` applies to the 2019 inventory, downgraded to `B` (low-to-moderate confidence) as a static 2027 baseline (`t=0`). Desalination adds supply; it does not reduce consumption (explicit supply-credit interpretation).
- **Solar food:** Gross benefit $\phi \cdot A \cdot (1 - r)$, where:
  - `A_solar_food_consumption` ($A$, `0.899e12`, `1.08e12`, `1.228e12` m³/yr) separates primary bounds cleanly: `0.899e12 m³/yr` (`899 Gm³/yr`, 1996–2005 world crop blue-water footprint from Mekonnen & Hoekstra, 2011), `1.08e12 m³/yr` (`1,080 km³/yr`, 2020 global crop blue-water consumption across 46 crops excluding paddy rice flooding from Chukalla et al., 2025), and `1.228e12 m³/yr` (`1,228 km³/yr`, 2020 including paddy rice flooding from Chukalla et al., 2025). Held constant across 2027–2077.
  - `illustrative_blue_water_displacement_share` ($\phi$, triangular `0, 0.06, 0.13`) is an **exploratory land-displacement proxy** taken from Pikaar et al. (2018) (global cropland reduction of `6%`, range `0–13%`, by 2050 from microbial protein replacing `10–19%` of crop-based animal feed protein)—**not** a measured global agricultural blue-water displacement share. Five physical gaps separate cropland displacement from blue-water savings: (1) displaced feed crops are predominantly rainfed rather than irrigated; (2) water intensity varies dramatically across crops and basins; (3) feed cropland differs from the crop mix driving global blue-water consumption; (4) solar-food facilities carry direct and indirect energy, electrolyzer, and grid water footprints; and (5) regional location governs whether savings relieve local scarcity.
  - `r_solar_food_consumption` ($r$, `0.002, 0.01, 0.10`) reflects Sillman et al. (2020) and its explicit correction Sillman et al. (2022) fixing the soybean protein comparator in Table 2 and Sect. 3.1.5 from `0.63` to `630 L/kg protein` (against `1–3.8 kg water/kg protein` best-case microbial protein). Verifying one protein comparator does not validate the global `r` distribution or resolve cross-study comparability between protein-level LCA intensity and global agricultural blue-water consumption $A$.

## Accounting Rules and Scope Safeguards

1. **Physical Basis Consistency:**
   - `withdrawal`: Total volume extracted from surface/groundwater sources.
   - `consumption`: Volume evaporated or permanently incorporated into products.
   - Mixing withdrawal and consumption within a single scenario is prohibited (`allow_mixed_basis` is not supported).
   - Default configuration (`configs/base.toml` and CLI) selects `region = "global"`, `basis = "consumption"`. On `global` + `withdrawal`, agricultural withdrawal rows (`A_solar_food`, `r_solar_food`) have `MISSING` sources, so `global/withdrawal` fails validation fast and is skipped in `reproduce`.

2. **Regional Scopes:**
   - `global` + `consumption`: Fully runnable (1 supported scenario combination out of 4).
   - `global` + `withdrawal`: Excluded (`MISSING` sources on `A_solar_food` and `r_solar_food`).
   - `us` + `consumption` and `us` + `withdrawal`: Excluded (`us` data center consumption rows `W_direct_us` = 17.4B gal/yr Scope 1 and `W_indirect_us` = 211B gal/yr Scope 2 for 2023 from LBNL-2001637 are cataloged for reference, but US benefit pathways and US withdrawal baselines are uncataloged). Comparing US costs against global benefits is blocked during validation.

3. **Validation & Strict Mode:**
   - `validate` audits the full catalog via `validate_catalog()` (all `29` rows: `9 sourced`, `7 assumption`, `11 PLACEHOLDER`, `2 MISSING`) and validates the active scenario (`validate_parameters()`).
   - Any `MISSING` source on an active scenario row always fails validation. `--strict` rejects `PLACEHOLDER` inputs on **active scenario rows only** (inactive regional/basis rows do not block an active run).

4. **Sampling Design & Intervals:**
   - Default `sampling_method = "replicate_lhs"` splits `N = 25,000` draws into `n_replicates = 25` independent randomized Latin Hypercube replicates (`1,000` draws/replicate) via `SeedSequence` child streams, reporting Student-$t$ 95% confidence intervals (`replicate_lhs_t`, `df = K - 1`).
   - Optional `sampling_method = "iid_mc"` uses ordinary i.i.d. Monte Carlo draws and exact binomial Wilson 95% intervals (`wilson_interval` is prohibited for LHS runs).
   - Knockouts reuse replicate Common Random Numbers (`CRN`) and report paired replicate difference CIs (`diff_vs_baseline_*_mean`, `*_se`, `*_ci_low`, `*_ci_high`).
   - `threshold` retains latent uniforms `(u_desal, u_solar_food)` and resamples deployment draws when `p_desal` or `p_solar_food` is swept as an axis, rejecting contradictory `--conditional` flags.

5. **Dominance Auditing:**
   - Any continuous parameter with $|PRCC| > 0.85$ trips a `dominance_warning` in `sourcing_priority.csv` and triggers a console notice.
   - `breakeven_dominance_warning` flags rows (including realized deployment draws) with absolute break-even correlation $> 0.85$.
   - Consult `abs_corr_breakeven_given_solar_food` for timing sensitivity among deployed runs.

## CLI Reference

| Command | Flags | Defaults | Description |
| :--- | :--- | :--- | :--- |
| `validate` | `[--parameters PARAMETERS] [--config CONFIG] [--strict] [--region {global,us}] [--basis {withdrawal,consumption}]` | `data/parameters.csv`, `configs/base.toml`, `global`, `consumption` | Audits full catalog counts/bounds (`validate_catalog`) and validates active scenario rows. `--strict` rejects `PLACEHOLDER` inputs on active rows. |
| `run` | `[--parameters PARAMETERS] [--config CONFIG] [--strict] [--region {global,us}] [--basis {withdrawal,consumption}] [--sampling-method {replicate_lhs,iid_mc}] [--n-replicates N] [--out-dir OUT_DIR] [--samples SAMPLES] [--horizon HORIZON]` | `--out-dir results`, `--samples 25000`, `--n-replicates 25`, `--sampling-method replicate_lhs`, `--horizon 50` | Executes Monte Carlo simulation; writes `summary.json`/`.csv`, `conditional.csv`, `prcc.csv`, `tornado.csv`, `sourcing_priority.csv`, trajectory files, and `run_metadata.json`. |
| `figures` | Same scenario/sampling flags + `[--out-dir OUT_DIR] [--samples SAMPLES] [--horizon HORIZON]` | `--out-dir results`, `--samples 25000`, `--n-replicates 25`, `--horizon 50` | Generates publication figures (`fig1` through `fig5`, `fig8`) in PNG (300 DPI) and SVG. |
| `knockouts` | Same scenario/sampling flags + `[--out-dir OUT_DIR] [--samples SAMPLES] [--horizon HORIZON]` | `--out-dir results`, `--samples 25000`, `--n-replicates 25`, `--horizon 50` | Runs Common-Random-Number structural knockouts with paired replicate difference CIs; writes `knockouts.csv` and `fig6_knockouts`. |
| `threshold` | Same scenario/sampling flags + `[--out-dir OUT_DIR] [--x X] [--y Y] [--horizon HORIZON] [--eval-horizon EVAL_HORIZON] [--grid GRID] [--n-per-cell N_PER_CELL] [--x-range LO HI] [--y-range LO HI] [--log] [--conditional {none,solar_food,desal,both}]` | `--out-dir results`, `--x g_global`, `--y illustrative_blue_water_displacement_share`, `--horizon 30`, `--eval-horizon 50`, `--grid 15`, `--n-per-cell 5000`, `--conditional none` | Evaluates 2D break-even parameter response surfaces over shared base draws with latent-uniform resampling on probability axes; writes `threshold_map.csv` and `fig7_threshold_map`. Uses `--n-per-cell` (`--samples` is rejected). |
| `reproduce` | Same scenario/sampling flags + `[--out-dir OUT_DIR] [--samples SAMPLES] [--horizon HORIZON] [--threshold-*]` | `--out-dir results`, `--samples 25000`, `--n-replicates 25`, `--horizon 50` | Runs complete pipeline on supported `(region, basis)` scenarios, explicitly logs skipped combinations and reasons, and records manifests. |

## Generated Artifacts

| File | Description |
| :--- | :--- |
| `summary.json` / `.csv` | Horizon break-even probabilities, replicate-LHS Student-$t$ (or Wilson for `iid_mc`) 95% confidence intervals, MCSE, $N(T)$ quantiles, benefit shares, and disclosures. |
| `prcc.csv` | Partial Rank Correlation Coefficients against cumulative net balance $N(T)$. |
| `tornado.csv` | One-at-a-time low/high sensitivity on final net balance $N(T)$, ranked by swing, with deterministic distribution-midpoint baselines (no Bernoulli draws). |
| `sourcing_priority.csv` | Parameters ranked by `abs_corr_breakeven` and `abs_prcc` with source traceability, confidence tiers, dominance warnings, and break-even correlations conditional on solar-food deployment (`abs_corr_breakeven_given_solar_food`). |
| `conditions.csv` | Parameter medians and IQRs stratified by runs achieving sustained break-even by the configured reporting horizon (default 30). |
| `cost_trajectory.csv` | Cost percentiles $C(t)$, compounding ratios $C(t)/C(0)$, and explicit calendar years at benchmark years (5, 10, 25, 50). |
| `net_balance_by_horizon.csv` | Cumulative balance $N(t)$ percentiles and calendar years across comparison horizons. |
| `knockouts.csv` | Break-even probabilities, intervals, and paired CRN differences vs. baseline (`diff_vs_baseline_*`) across deterministic knockout scenarios. |
| `conditional.csv` | Break-even probabilities with replicate-LHS $t$ (or Wilson) intervals, `n_empty_replicates`, `p_never`, and break-even year percentiles across four deployment strata (`solar_food`, `desal`, `both`, `any`). |
| `threshold_map.csv` | Grid of break-even probabilities, standard errors, and confidence intervals across two chosen parameter ranges. |
| `run_metadata.json` | Execution metadata including sampling method, replicate count, CI method, Git commit/tag when available, execution timestamp, Python and package versions, seed, sample counts, horizons, and input SHA-256 hashes. |
| `reproduce_status.csv` | Per region/basis combination: `ran` or `skipped`, with missing roles and explicit `reason` for skipped combinations. |
| `reproduce_manifest.json` | Ran and skipped combinations with their output directories and metadata. |
| `fig1_breakeven_dist`, `fig2_p_breakeven_horizon`, `fig3_net_balance_fan`, `fig4_tornado`, `fig5_scope_comparison`, `fig6_knockouts`, `fig7_threshold_map`, `fig8_breakeven_given_solar_food` (`.png` and `.svg`) | Complete publication figure set in PNG (300 DPI) and vector SVG. |

## Limitations

- **Spatial Aggregation:** Balances are evaluated globally. The model does not capture watershed-level hydrological stress or local basin extraction constraints.
- **Unweighted Scarcity:** All cubic meters are treated equally regardless of local aquifer depletion or regional water stress indices.
- **Scope 3 Excluded:** Embodied water from semiconductor manufacturing, hardware supply chains, and facility construction is omitted.
- **Post-2035 Uncertainty:** Growth trajectories past 2035 have no empirical backing and serve as exploratory scenario bounds.
- **Static Baselines:** Global agricultural water demand ($A$) and desalinated output ($D$) are held static without dynamic climate or demographic feedback.
- **Independent Sampling:** Inputs are sampled independently (no correlation structure).
- **No Discounting:** No discounting is applied.
- **Attribution Shares:** Attribution shares ($\alpha$) are constant modeling assumptions, not empirical measurements.
- **Deployment Bound:** Each pathway deploys or does not (one Bernoulli draw per run), so the break-even probability cannot exceed the probability that at least one pathway deploys.
- **Desalination Supply & Inventory Lag:** Desalination adds supply and does not reduce consumption (supply credit); `D_desal` relies on a 2019 production inventory applied as a static 2027 baseline with low-to-moderate (`B`) confidence.
- **Cropland Proxy & Timing Assumptions:** `illustrative_blue_water_displacement_share` ($\phi$) uses global cropland reduction from microbial-protein feed substitution (Pikaar et al., 2018) as an exploratory proxy for agricultural blue-water displacement; `L_solar_food` and `R_solar_food` are energy-technology diffusion analogies.

Full limitations discussion: [docs/limitations.md](docs/limitations.md).

## Citation and References

```bibtex
@software{ai_water_breakeven_2026,
  title  = {AI Water Break-Even: A Monte Carlo Scenario Model},
  author = {Tazwar},
  year   = {2026},
  version= {0.3.0},
  url    = {https://github.com/tazwaryayyyy/ai-water-breakeven}
}
```

Primary bibliographic references:
- Li, P., Yang, J., Islam, M. A., & Ren, S. (2025). "Making AI Less 'Thirsty': Uncovering and Addressing the Secret Water Footprint of AI Models." *Communications of the ACM*, 68(7), 54–61. [DOI: 10.1145/3724499](https://doi.org/10.1145/3724499).
- Shehabi, A., et al. (2024). *2024 United States Data Center Energy Usage Report* (LBNL-2001637). Lawrence Berkeley National Laboratory. [DOI: 10.71468/P1WC7Q](https://doi.org/10.71468/P1WC7Q).
- Jones, E., Qadir, M., van Vliet, M. T. H., Smakhtin, V., & Kang, S. (2019). "The state of desalination and brine production: A global outlook." *Science of The Total Environment*, 657, 1343–1356. [DOI: 10.1016/j.scitotenv.2018.12.076](https://doi.org/10.1016/j.scitotenv.2018.12.076).
- Mekonnen, M. M., & Hoekstra, A. Y. (2011). *Hydrology and Earth System Sciences*, 15(5), 1577–1600. [DOI: 10.5194/hess-15-1577-2011](https://doi.org/10.5194/hess-15-1577-2011).
- Chukalla, A. D., et al. (2025). *Nature Food*, 6(10), 983–994. [DOI: 10.1038/s43016-025-01231-x](https://doi.org/10.1038/s43016-025-01231-x).
- Pikaar, I., et al. (2018). *Environmental Science & Technology*, 52(13), 7351–7359. [DOI: 10.1021/acs.est.8b00216](https://doi.org/10.1021/acs.est.8b00216).
- Sillman, J., et al. (2020), *International Journal of Life Cycle Assessment*, 25(11), 2190–2203 ([DOI: 10.1007/s11367-020-01771-3](https://doi.org/10.1007/s11367-020-01771-3)), and Correction (2022), *International Journal of Life Cycle Assessment*, 27, 189 ([DOI: 10.1007/s11367-021-01962-6](https://doi.org/10.1007/s11367-021-01962-6)).

Supporting diffusion and demand context cited in `data/parameters.csv`:
- Bento, N., & Wilson, C. (2016). "Measuring the duration of formative phases for energy technologies." *Environmental Innovation and Societal Transitions*, 21, 95–112. [DOI: 10.1016/j.eist.2016.04.004](https://doi.org/10.1016/j.eist.2016.04.004).
- Grubler, A., Wilson, C., & Nemet, G. (2016). *Energy Research & Social Science*, 22, 18–25; Gross, R., et al. (2018). *Energy Policy*, 123, 682–699; International Energy Agency (IEA, 2025), *Energy and AI*; Xylem & Global Water Intelligence (GWI, Jan 2026), *Watering the New Economy*.

## License

MIT License. Copyright (c) 2026 Tazwar. See [LICENSE](LICENSE) for details.
