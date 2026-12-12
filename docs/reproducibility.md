# Reproducibility Guide: AI Water Break-Even Model

This document specifies the exact environment, execution sequence, parameter controls, and reference outputs for version `0.3.0`.

## 1. Environment and System Requirements

- **Python Version:** 3.11 or 3.12 (tested on 3.11)
- **Dependencies:**
  - `numpy >= 1.26.0`
  - `scipy >= 1.11.0`
  - `pandas >= 2.1.0`
  - `matplotlib >= 3.8.0`
- **Optional Development Dependencies:**
  - `pytest >= 7.4.0`
  - `ruff >= 0.1.0`

### Installation

```bash
git clone https://github.com/tazwaryayyyy/ai-water-breakeven.git
cd ai-water-breakeven
pip install -e ".[dev]"
```

Verify linting, formatting, tests, and catalog validation before running simulations:

```bash
ruff check .
ruff format --check .
pytest -v
ai-water-breakeven validate
```

Expected `ai-water-breakeven validate` output:
- `Catalog audit passed (29 rows: 9 sourced, 7 assumption, 11 PLACEHOLDER, 2 MISSING). Scenario validation passed for region=global, basis=consumption.`

---

## 2. Scientific Framing and Parameter Basis

- **Default Scenario & CLI Configuration:** Both `configs/base.toml` and CLI defaults select `region = "global"` and `basis = "consumption"`. Mixing bases (`allow_mixed_basis`) is removed and prohibited.
- **Excluded Scenarios:**
  - `global / withdrawal`: Excluded because active agricultural withdrawal denominator rows (`A_solar_food`, `r_solar_food`) carry `MISSING` sources.
  - `us / consumption` and `us / withdrawal`: Excluded because US-scale benefit pathways (and US withdrawal rows) are uncataloged (`us` rows `W_direct_us` and `W_indirect_us` are retained for Scope 1 / Scope 2 reference only).
- **Global Compute Water Footprint:** Evaluates combined Scope 1 (on-site cooling) + Scope 2 (off-site electricity generation) AI water consumption from Li et al. (2025) (`W_direct_global_consumption` = `0.38–0.60 billion m³/yr`; never direct cooling alone). Indirect electricity water is not double-counted (`W_indirect_global_consumption = 0`, `k = 0`). The IEA *Energy and AI* (2025) figure (~560 billion L = 0.56 billion m³ in 2023 rising to ~1,200 billion L in 2030) cited in `g_global`, `G_global`, and `g2_global` is an all-data-center global consumption reference, not AI-only indirect water.
- **Agricultural Denominator (`A_solar_food_consumption`):** Separates primary blue-water crop consumption bounds:
  - Low: `0.899e12 m³/yr` (`899 Gm³/yr`, Mekonnen & Hoekstra, 2011, 1996–2005 world crop blue-water footprint).
  - Mode: `1.08e12 m³/yr` (`1,080 km³/yr`, Chukalla et al., 2025, 2020 global blue crop water consumption across 46 crops excluding paddy rice flooding).
  - High: `1.228e12 m³/yr` (`1,228 km³/yr`, Chukalla et al., 2025, 2020 including paddy rice flooding).
- **Exploratory Displacement Proxy (`illustrative_blue_water_displacement_share`):** Modeled as triangular `(0, 0.06, 0.13)` from Pikaar et al. (2018) cropland reduction (`6%`, range `0–13%`), serving strictly as a cropland proxy subject to the five physical gaps in `docs/model.md`.
- **Desalination Output (`D_desal`):** Supply-credit annual **production/output** (`m³/yr`, not installed or contracted capacity) anchored to the Jones et al. (2019) 2019 inventory (`95.37 million m³/day` = `34.81 km³/yr` → `35 km³/yr` mode) across `25–45 km³/yr` bounds, held as a low-to-moderate confidence (`B`) static 2027 baseline.
- **Calendar-Year Interpretation:**
  - Baseline reference year: **2027** ($t = 0$).
  - Evaluated steps: $t = 1$ through $t = 50$ represent calendar years **2028 through 2077**.
- **Sampling & Intervals:**
  - Default `sampling_method = "replicate_lhs"` with seed **42**, `N = 25,000` total draws split into `n_replicates = 25` independent randomized LHS replicates (`1,000` draws/replicate), and 95% Student-$t$ confidence intervals (`ci_method = "replicate_lhs_t"`, `df = 24`).
  - Optional secondary `sampling_method = "iid_mc"` uses i.i.d. draws with exact binomial Wilson intervals (`ci_method = "wilson"`).
  - Threshold grids: $15 \times 15$ cells, `n_per_cell = 5,000` (`25` replicates $\times$ `200` draws/replicate), yielding `1,125,000` total evaluations per grid.

---

## 3. Reproduction Pipeline and Reference Commands

### Full Pipeline (`reproduce`)

To regenerate the entire runnable scenario suite, all figures, knockouts, default threshold map, and scenario exclusion manifest in one command:

```bash
ai-water-breakeven reproduce --out-dir results
```

`reproduce_status.csv` records `1` ran (`global / consumption`) and `3` skipped (`global / withdrawal`, `us / consumption`, `us / withdrawal`) with explicit `missing_rows` and `reason` entries.

### Individual Subcommands

#### A. Monte Carlo Simulation (`run`)

```bash
ai-water-breakeven run \
  --region global \
  --basis consumption \
  --sampling-method replicate_lhs \
  --n-replicates 25 \
  --samples 25000 \
  --horizon 50 \
  --out-dir results
```

Verified outputs on default `global / consumption` (`N = 25,000`, `25` replicates, `T = 50`):
- `summary.json` / `summary.csv`:
  - `p_breakeven_yr10 = 0.00004` (`95% replicate_lhs_t CI`: `[0.0, 0.000123]`, `mcse = 0.00004`, `count = 1`)
  - `p_breakeven_yr20 = 0.0378` (`[0.036215, 0.039385]`, `mcse = 0.000768`, `count = 945`)
  - `p_breakeven_yr30 = 0.18284` (`[0.179360, 0.186320]`, `mcse = 0.001686`, `count = 4,571`)
  - `p_breakeven_yr50 = 0.32280` (`[0.320402, 0.325198]`, `mcse = 0.001162`, `count = 8,070`)
  - `p_never = 0.6772` (`[0.674802, 0.679598]`, `count = 16,930`)
  - `be_year_median = 29.0` (`p5 = 18.0`, `p95 = 44.0`)
  - `n_T_p50 = -43,087,781,245 m³` (`n_T_p5 = -136,279,653,284 m³`, `n_T_p95 = 407,530,443,062 m³`)
  - `share_desal_benefit = 0.090528`, `share_solar_food_benefit = 0.909472`
- `conditional.csv` (4 deployment strata, all with `n_empty_replicates = 0`):
  - `solar_food` (`n = 8,719`, `p_deploy = 0.34876`): `yr30 = 0.523212` (`[0.513922, 0.532501]`), `yr50 = 0.920611` (`[0.914678, 0.926544]`), `p_never = 0.079389`, median `29.0` (`18.0–44.0`).
  - `desal` (`n = 18,107`, `p_deploy = 0.72428`): `yr30 = 0.188613` (`[0.184572, 0.192653]`), `yr50 = 0.324725` (`[0.320011, 0.329439]`), `p_never = 0.675275`, median `29.0` (`18.0–43.0`).
  - `both` (`n = 6,285`, `p_deploy = 0.25140`): `yr30 = 0.542052` (`[0.530987, 0.553116]`), `yr50 = 0.928467` (`[0.921408, 0.935527]`), `p_never = 0.071533`, median `29.0` (`18.0–43.0`).
  - `any` (`n = 20,541`, `p_deploy = 0.82164`): `yr30 = 0.222525` (`[0.218483, 0.226567]`), `yr50 = 0.392926` (`[0.389419, 0.396433]`), `p_never = 0.607074`, median `29.0` (`18.0–44.0`).
- `prcc.csv`, `sourcing_priority.csv`, `tornado.csv`, `conditions.csv`, `cost_trajectory.csv`, `net_balance_by_horizon.csv`, and `run_metadata.json`.

#### B. Publication Figures (`figures`)

```bash
ai-water-breakeven figures \
  --region global \
  --basis consumption \
  --samples 25000 \
  --n-replicates 25 \
  --horizon 50 \
  --out-dir results
```

Generates `fig1` through `fig5` and `fig8` in PNG (300 DPI) and SVG.

#### C. Common-Random-Number Knockout Scenarios (`knockouts`)

```bash
ai-water-breakeven knockouts \
  --region global \
  --basis consumption \
  --samples 25000 \
  --n-replicates 25 \
  --horizon 50 \
  --out-dir results
```

Outputs `knockouts.csv` (including replicate-LHS CIs and paired CRN `diff_vs_baseline_*` intervals), `fig6_knockouts.png`, `fig6_knockouts.svg`, and `run_metadata.json`.

#### D. Threshold Maps (`threshold`)

Default `threshold` run (included in `reproduce`): `g_global` vs. `illustrative_blue_water_displacement_share` over `15 x 15` grid, `5,000` draws/cell (`25` replicates), reporting horizon `30`, evaluation horizon `50`.

Example custom log-spaced attribution vs. displacement threshold map (`alpha_solar_food` vs. `illustrative_blue_water_displacement_share`, `15 x 15` grid, `5,000` draws/cell, reporting horizon = 30 yr, evaluation horizon = 50 yr):

```bash
ai-water-breakeven threshold \
  --region global \
  --basis consumption \
  --x alpha_solar_food \
  --y illustrative_blue_water_displacement_share \
  --x-range 0.001 0.5 \
  --y-range 0.001 0.13 \
  --log \
  --horizon 30 \
  --eval-horizon 50 \
  --grid 15 \
  --n-per-cell 5000 \
  --out-dir results/threshold_attribution
```

Optional deployment conditioning (`--conditional solar_food|desal|both`) forces the selected pathway(s) to deploy across all grid cells. Sweeping `p_desal` or `p_solar_food` dynamically resamples Bernoulli deployment indicators from retained latent uniforms `(u_desal, u_solar_food)` and rejects contradictory `--conditional` flags.

---

## 4. Analytical Semantics and Interpretation

1. **Unconditional Probability vs. Real-World Odds:**
   Monte Carlo break-even probabilities represent outcomes under sampled parameter distributions; they do not represent real-world forecast probabilities.
2. **Attribution Formulation:**
   Constant attribution share $\alpha_i$ is a modeling assumption, not an empirical observation. A technology acceleration framework is identified as future work.
3. **Threshold Reporting vs. Evaluation Horizon:**
   A run achieving cumulative balance $\ge 0$ by year 30 that subsequently turns negative before year 50 is not credited as sustained break-even through year 50.
4. **Dominance Safeguards:**
   Any continuous input with $|PRCC| > 0.85$ triggers a `dominance_warning`. Realized deployment draws $s_*$ and parameters with break-even correlation $> 0.85$ trigger `breakeven_dominance_warning`.
