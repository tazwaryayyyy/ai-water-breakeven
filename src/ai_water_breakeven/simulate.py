"""Vectorized Monte Carlo simulation and sensitivity analysis."""

from dataclasses import dataclass, field
from typing import Any, Dict, Tuple

import numpy as np
import pandas as pd
from scipy.stats import binomtest, rankdata
from scipy.stats import t as student_t

from ai_water_breakeven.model import (
    calc_benefit_desal,
    calc_benefit_solar_food,
    calc_cost,
    calc_net_balance,
    find_annual_crossover,
    find_sustained_breakeven,
)
from ai_water_breakeven.params import (
    Parameter,
    resolve_region_basis,
    select_scenario_parameters,
    validate_parameters,
)
from ai_water_breakeven.sample import (
    VALID_SAMPLING_METHODS,
    sample_iid_mc,
    sample_inverse_cdf,
    sample_replicate_lhs,
)


@dataclass
class SimulationResults:
    t_horizon: int
    n_samples: int
    cost_basis: str
    region: str
    basis: str
    cost_scope: str
    k_switch: float
    time_steps: np.ndarray
    net_balance_trajectories: np.ndarray
    be_years: np.ndarray
    crossover_years: np.ndarray
    final_net_balances: np.ndarray
    desal_benefits: np.ndarray
    solar_food_benefits: np.ndarray
    cost_trajectories: np.ndarray
    cost_at_zero: np.ndarray
    sampled_params: Dict[str, np.ndarray]
    active_parameters: Dict[str, Parameter]
    has_placeholder: bool
    deployments: Dict[str, np.ndarray] = field(default_factory=dict)
    basis_notice: str | None = None
    start_year: int = 2027
    sampling_method: str = "replicate_lhs"
    ci_method: str = "replicate_lhs_t"
    n_replicates: int | None = 25
    replicate_ids: np.ndarray | None = None


def _resolve_sampling_method(sampling_method: str) -> tuple[str, str]:
    method = sampling_method.strip().lower()
    if method not in VALID_SAMPLING_METHODS:
        raise ValueError(
            f"Unsupported sampling_method '{sampling_method}'. "
            f"Choose from {sorted(VALID_SAMPLING_METHODS)}."
        )
    ci_method = "replicate_lhs_t" if method == "replicate_lhs" else "iid_mc_wilson"
    return method, ci_method


def _draw_scenario_inputs(
    params: list[Parameter],
    n_samples: int,
    seed: int,
    scenario_idx: int,
    sampling_method: str,
    n_replicates: int,
    *,
    return_latents: bool = False,
) -> tuple[
    Dict[str, np.ndarray],
    Dict[str, np.ndarray],
    Dict[str, np.ndarray] | None,
    np.ndarray | None,
]:
    method, _ = _resolve_sampling_method(sampling_method)
    if method == "replicate_lhs":
        sampled, deployments, latents, rep_ids = sample_replicate_lhs(
            params,
            n_samples,
            seed,
            n_replicates=n_replicates,
            scenario_idx=scenario_idx,
            return_latents=True,
        )
        return sampled, deployments, (latents if return_latents else None), rep_ids
    sampled, deployments, latents = sample_iid_mc(
        params, n_samples, seed, scenario_idx=scenario_idx, return_latents=True
    )
    return sampled, deployments, (latents if return_latents else None), None


def run_simulation(
    params: Dict[str, Parameter],
    t_horizon: int = 50,
    n_samples: int = 25000,
    k_switch: float = 0.0,
    cost_basis: str | None = None,
    seed: int = 42,
    scenario_idx: int = 0,
    region: str | None = None,
    basis: str = "consumption",
    start_year: int = 2027,
    sampling_method: str = "replicate_lhs",
    n_replicates: int = 25,
) -> SimulationResults:
    """Execute vectorized Monte Carlo break-even simulation across an (N, T) array."""
    scenario_region, scenario_basis = resolve_region_basis(region or "global", basis, cost_basis)
    validate_parameters(params, region=scenario_region, basis=scenario_basis, strict=False)
    active, _ = select_scenario_parameters(params, scenario_region, scenario_basis)
    method, ci_method = _resolve_sampling_method(sampling_method)
    raw_samples, deployments, _, rep_ids = _draw_scenario_inputs(
        list(active.values()),
        n_samples,
        seed,
        scenario_idx,
        method,
        n_replicates,
        return_latents=False,
    )
    return _evaluate_samples(
        active,
        raw_samples,
        deployments,
        t_horizon,
        k_switch,
        scenario_region,
        scenario_basis,
        start_year=start_year,
        sampling_method=method,
        ci_method=ci_method,
        n_replicates=n_replicates if method == "replicate_lhs" else None,
        replicate_ids=rep_ids,
    )


def _evaluate_samples(
    active: Dict[str, Parameter],
    raw_samples: Dict[str, np.ndarray],
    deployments: Dict[str, np.ndarray],
    t_horizon: int,
    k_switch: float,
    scenario_region: str,
    scenario_basis: str,
    start_year: int = 2027,
    sampling_method: str = "replicate_lhs",
    ci_method: str = "replicate_lhs_t",
    n_replicates: int | None = 25,
    replicate_ids: np.ndarray | None = None,
) -> SimulationResults:
    """Evaluate pre-drawn inputs, keeping sampling separate from scenario modifications."""
    t_steps = np.arange(1, t_horizon + 1)
    s = {role: raw_samples[p.name] for role, p in active.items()}
    t = t_steps[np.newaxis, :]
    c = calc_cost(
        s["W_direct"][:, None],
        s["W_indirect"][:, None],
        1.0 if scenario_region == "global" else k_switch,
        s["g"][:, None],
        s["G"][:, None],
        s["g2"][:, None],
        t,
    )
    bd = calc_benefit_desal(
        deployments["s_desal"][:, None],
        s["alpha_desal"][:, None],
        s["D_desal"][:, None],
        s["theta_desal"][:, None],
        s["L_desal"][:, None],
        s["R_desal"][:, None],
        s["rho_desal"][:, None],
        t,
    )
    bf = calc_benefit_solar_food(
        deployments["s_solar_food"][:, None],
        s["alpha_solar_food"][:, None],
        s["illustrative_blue_water_displacement_share"][:, None],
        s["A_solar_food"][:, None],
        s["r_solar_food"][:, None],
        s["L_solar_food"][:, None],
        s["R_solar_food"][:, None],
        s["rho_solar_food"][:, None],
        t,
    )
    tot = bd + bf
    nb = calc_net_balance(tot, c)
    cost_scope = (
        "scope 1+2 combined"
        if scenario_region == "global"
        else ("direct only" if k_switch == 0 else "direct + electricity")
    )
    gross_d = s["D_desal"] * s["theta_desal"]
    gross_sf = (
        s["illustrative_blue_water_displacement_share"]
        * s["A_solar_food"]
        * (1.0 - s["r_solar_food"])
    )
    notices = []
    if float(np.max(gross_d)) == 0.0:
        notices.append(
            "desal benefit is identically zero under this parameter set "
            "(for example, unset sentinel inputs) - results reflect the remaining pathways only."
        )
    if float(np.max(gross_sf)) == 0.0:
        notices.append(
            "solar_food benefit is identically zero under this parameter set "
            "(for example, unset sentinel inputs) - results reflect the remaining pathways only."
        )
    basis_notice = "; ".join(notices) if notices else None

    return SimulationResults(
        t_horizon=t_horizon,
        n_samples=len(next(iter(raw_samples.values()))),
        cost_basis=f"{scenario_region}_{scenario_basis}",
        region=scenario_region,
        basis=scenario_basis,
        cost_scope=cost_scope,
        k_switch=k_switch,
        time_steps=t_steps,
        net_balance_trajectories=nb,
        be_years=find_sustained_breakeven(nb),
        crossover_years=find_annual_crossover(tot, c),
        final_net_balances=nb[:, -1],
        desal_benefits=bd,
        solar_food_benefits=bf,
        cost_trajectories=c,
        cost_at_zero=(
            s["W_direct"] + (1.0 if scenario_region == "global" else k_switch) * s["W_indirect"]
        ),
        sampled_params=raw_samples,
        active_parameters=active,
        has_placeholder=any(p.is_placeholder_or_missing for p in active.values()),
        deployments=deployments,
        basis_notice=basis_notice,
        start_year=start_year,
        sampling_method=sampling_method,
        ci_method=ci_method,
        n_replicates=n_replicates,
        replicate_ids=replicate_ids,
    )


def _copy_draws(
    samples: Dict[str, np.ndarray], deployments: Dict[str, np.ndarray]
) -> tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    return (
        {name: values.copy() for name, values in samples.items()},
        {name: values.copy() for name, values in deployments.items()},
    )


def _set_prefix(
    samples: Dict[str, np.ndarray], active: Dict[str, Parameter], prefix: str, value: float
) -> None:
    """Set every selected pathway parameter whose logical name starts with a prefix."""
    for role, param in active.items():
        if role.startswith(prefix):
            samples[param.name] = np.full_like(samples[param.name], value, dtype=float)


def _set_probability(
    samples: Dict[str, np.ndarray],
    deployments: Dict[str, np.ndarray],
    active: Dict[str, Parameter],
    role: str,
    value: float,
) -> None:
    """Apply a probability override and its deterministic Bernoulli consequence."""
    _set_prefix(samples, active, role, value)
    pathway = "s_desal" if role.endswith("desal") else "s_solar_food"
    deployments[pathway] = np.full_like(deployments[pathway], value, dtype=float)


def _apply_knockout(
    name: str,
    samples: Dict[str, np.ndarray],
    deployments: Dict[str, np.ndarray],
    active: Dict[str, Parameter],
) -> None:
    """Apply one deterministic knockout scenario to copies of the common base draws."""
    if name in {"alpha_1", "ceiling"}:
        _set_prefix(samples, active, "alpha_", 1.0)
    if name in {"success_1", "ceiling"}:
        _set_prefix(samples, active, "p_", 1.0)
        for key in deployments:
            deployments[key] = np.ones_like(deployments[key])
    if name in {"no_rebound", "ceiling"}:
        _set_prefix(samples, active, "rho_", 0.0)
    if name == "no_delay":
        _set_prefix(samples, active, "L_", 0.0)
        _set_prefix(samples, active, "R_", 0.0)
    if name == "flat_cost":
        for role in ("g", "g2"):
            samples[active[role].name] = np.zeros_like(samples[active[role].name])
    if name == "desal_only":
        _set_probability(samples, deployments, active, "p_solar_food", 0.0)
    if name == "solar_food_only":
        _set_probability(samples, deployments, active, "p_desal", 0.0)


KNOCKOUT_SCENARIOS = (
    "baseline",
    "alpha_1",
    "success_1",
    "no_rebound",
    "ceiling",
    "no_delay",
    "flat_cost",
    "desal_only",
    "solar_food_only",
)


def wilson_interval(
    count: int, n_samples: int, *, sampling_method: str = "iid_mc"
) -> tuple[float, float]:
    """Return the binomial 95% Wilson interval strictly for i.i.d. Monte Carlo draws."""
    if sampling_method != "iid_mc":
        raise ValueError(
            "Wilson binomial intervals are invalid for stratified LHS draws; "
            "use replicate_t_interval or sampling_method='iid_mc'."
        )
    if n_samples <= 0:
        raise ValueError("n_samples must be positive")
    ci = binomtest(count, n_samples).proportion_ci(confidence_level=0.95, method="wilson")
    return float(ci.low), float(ci.high)


def replicate_t_interval(
    values: np.ndarray, *, low_bound: float = 0.0, high_bound: float = 1.0
) -> tuple[float, float, float, float]:
    """Return (mean, se, ci_low, ci_high) via Student-t across independent replicates."""
    arr = np.asarray(values, dtype=float)
    valid = arr[np.isfinite(arr)]
    k = len(valid)
    if k < 2:
        mean_val = float(valid[0]) if k == 1 else float(np.nan)
        return mean_val, float(np.nan), float(np.nan), float(np.nan)
    mean = float(np.mean(valid))
    se = float(np.std(valid, ddof=1) / np.sqrt(k))
    if se == 0.0:
        clamped = float(np.clip(mean, low_bound, high_bound))
        return mean, 0.0, clamped, clamped
    t_crit = float(student_t.ppf(0.975, df=k - 1))
    ci_low = float(np.clip(mean - t_crit * se, low_bound, high_bound))
    ci_high = float(np.clip(mean + t_crit * se, low_bound, high_bound))
    return mean, se, ci_low, ci_high


def _replicate_proportion_estimates(
    indicator: np.ndarray, replicate_ids: np.ndarray, n_replicates: int
) -> np.ndarray:
    """Compute per-replicate sample proportions across replicate IDs 0..K-1."""
    est = np.full(n_replicates, np.nan, dtype=float)
    for rep_idx in range(n_replicates):
        mask = replicate_ids == rep_idx
        if np.any(mask):
            est[rep_idx] = float(np.mean(indicator[mask]))
    return est


def _indicator_for_event(be_years: np.ndarray, horizon: int | None) -> np.ndarray:
    if horizon is None:
        return np.isnan(be_years).astype(float)
    return ((~np.isnan(be_years)) & (be_years <= horizon)).astype(float)


def _interval_from_results(
    res: SimulationResults,
    indicator: np.ndarray,
) -> tuple[float, float | None, float, float]:
    """Return (estimate, se, ci_low, ci_high) honoring the simulation sampling design."""
    if res.sampling_method == "replicate_lhs":
        if res.replicate_ids is None or res.n_replicates is None:
            raise ValueError("replicate_lhs results require replicate_ids and n_replicates")
        rep_vals = _replicate_proportion_estimates(indicator, res.replicate_ids, res.n_replicates)
        mean, se, ci_low, ci_high = replicate_t_interval(rep_vals, low_bound=0.0, high_bound=1.0)
        count = int(np.sum(indicator))
        se_out = None if (count == 0 or count == res.n_samples) else se
        return mean, se_out, ci_low, ci_high

    count = int(np.sum(indicator))
    prob = count / res.n_samples
    ci_low, ci_high = wilson_interval(count, res.n_samples, sampling_method=res.sampling_method)
    se_out = (
        float(np.sqrt(prob * (1.0 - prob) / res.n_samples)) if 0 < count < res.n_samples else None
    )
    return prob, se_out, ci_low, ci_high


def run_knockout_scenarios(
    params: Dict[str, Parameter],
    t_horizon: int = 50,
    n_samples: int = 25000,
    k_switch: float = 0.0,
    seed: int = 42,
    region: str = "global",
    basis: str = "consumption",
    start_year: int = 2027,
    sampling_method: str = "replicate_lhs",
    n_replicates: int = 25,
) -> Dict[str, SimulationResults]:
    """Evaluate deterministic knockout columns against paired common-random-number draws."""
    validate_parameters(params, region=region, basis=basis, strict=False)
    active, _ = select_scenario_parameters(params, region, basis)
    method, ci_method = _resolve_sampling_method(sampling_method)
    base_samples, base_deployments, _, rep_ids = _draw_scenario_inputs(
        list(active.values()),
        n_samples,
        seed,
        0,
        method,
        n_replicates,
        return_latents=False,
    )
    results: Dict[str, SimulationResults] = {}
    for name in KNOCKOUT_SCENARIOS:
        samples, deployments = _copy_draws(base_samples, base_deployments)
        _apply_knockout(name, samples, deployments, active)
        results[name] = _evaluate_samples(
            active,
            samples,
            deployments,
            t_horizon,
            k_switch,
            region,
            basis,
            start_year=start_year,
            sampling_method=method,
            ci_method=ci_method,
            n_replicates=n_replicates if method == "replicate_lhs" else None,
            replicate_ids=rep_ids,
        )
    return results


def _paired_diff_stats(
    base_res: SimulationResults,
    ko_res: SimulationResults,
    horizon: int | None,
) -> tuple[float, float, float, float]:
    """Compute paired (baseline - knockout) probability difference mean, SE, and 95% CI."""
    base_ind = _indicator_for_event(base_res.be_years, horizon)
    ko_ind = _indicator_for_event(ko_res.be_years, horizon)
    if base_res.sampling_method == "replicate_lhs":
        if base_res.replicate_ids is None or base_res.n_replicates is None:
            raise ValueError("replicate_lhs results require replicate_ids and n_replicates")
        base_rep = _replicate_proportion_estimates(
            base_ind, base_res.replicate_ids, base_res.n_replicates
        )
        ko_rep = _replicate_proportion_estimates(
            ko_ind, base_res.replicate_ids, base_res.n_replicates
        )
        delta_k = base_rep - ko_rep
        return replicate_t_interval(delta_k, low_bound=-1.0, high_bound=1.0)

    diffs = base_ind - ko_ind
    mean = float(np.mean(diffs))
    se = float(np.std(diffs, ddof=1) / np.sqrt(len(diffs))) if len(diffs) > 1 else 0.0
    ci_low = float(np.clip(mean - 1.959963984540054 * se, -1.0, 1.0))
    ci_high = float(np.clip(mean + 1.959963984540054 * se, -1.0, 1.0))
    return mean, se, ci_low, ci_high


def _knockout_row(
    name: str,
    result: SimulationResults,
    summary: Dict[str, Any],
    baseline_result: SimulationResults,
    baseline_summary: Dict[str, Any],
    t_horizon: int,
    basis_notice: str | None,
) -> Dict[str, Any]:
    """Build one knockout table row with paired difference uncertainty intervals."""
    row: Dict[str, Any] = {
        "scenario": name,
        "sampling_method": result.sampling_method,
        "ci_method": result.ci_method,
        "n_replicates": result.n_replicates,
    }
    for horizon in [10, 20, 30, 50]:
        if horizon <= t_horizon:
            for prefix in ("p_breakeven", "ci_low", "ci_high"):
                row[f"{prefix}_yr{horizon}"] = summary[f"{prefix}_yr{horizon}"]
            d_mean, d_se, d_low, d_high = _paired_diff_stats(baseline_result, result, horizon)
            row[f"diff_vs_baseline_yr{horizon}_mean"] = d_mean
            row[f"diff_vs_baseline_yr{horizon}_se"] = d_se
            row[f"diff_vs_baseline_yr{horizon}_ci_low"] = d_low
            row[f"diff_vs_baseline_yr{horizon}_ci_high"] = d_high

    never_mean, never_se, never_low, never_high = _paired_diff_stats(baseline_result, result, None)
    row.update(
        {
            "p_never": summary["p_never"],
            "ci_low_never": summary["ci_low_never"],
            "ci_high_never": summary["ci_high_never"],
            "diff_vs_baseline_never_mean": never_mean,
            "diff_vs_baseline_never_se": never_se,
            "diff_vs_baseline_never_ci_low": never_low,
            "diff_vs_baseline_never_ci_high": never_high,
            "be_year_median": summary["be_year_median"],
            "n_T_p5": summary["n_T_p5"],
            "n_T_p50": summary["n_T_p50"],
            "n_T_p95": summary["n_T_p95"],
            "change_p_breakeven_yr30_vs_baseline": (
                summary.get("p_breakeven_yr30", np.nan)
                - baseline_summary.get("p_breakeven_yr30", np.nan)
            ),
        }
    )
    if basis_notice:
        row["basis_notice"] = basis_notice
    return row


def compute_knockout_table(results: Dict[str, SimulationResults]) -> pd.DataFrame:
    """Summarize common-random-number scenarios against the baseline by fixed horizons."""
    baseline_res = results["baseline"]
    baseline_summary = compute_summary_metrics(baseline_res)
    rows = []
    for name, result in results.items():
        summary = compute_summary_metrics(result)
        rows.append(
            _knockout_row(
                name,
                result,
                summary,
                baseline_res,
                baseline_summary,
                result.t_horizon,
                baseline_res.basis_notice,
            )
        )
    return pd.DataFrame(rows)


def compute_conditional_table(
    results: SimulationResults, horizons: Tuple[int, ...] = (10, 20, 30, 50)
) -> pd.DataFrame:
    """Break-even statistics restricted to runs in which a pathway deploys."""
    active_horizons = [h for h in horizons if h <= results.t_horizon]
    columns = ["pathway", "n_deployed", "p_deploy", "n_empty_replicates"]
    for h in active_horizons:
        columns += [
            f"p_breakeven_yr{h}",
            f"ci_low_yr{h}",
            f"ci_high_yr{h}",
            f"se_yr{h}",
            f"count_yr{h}",
        ]
    columns += [
        "p_never",
        "ci_low_never",
        "ci_high_never",
        "be_year_median",
        "be_year_p5",
        "be_year_p95",
        "sampling_method",
        "ci_method",
    ]
    if not results.deployments:
        return pd.DataFrame(columns=columns)

    zeros = np.zeros(results.n_samples)
    masks = {
        pathway: results.deployments.get(f"s_{pathway}", zeros) == 1
        for pathway in ("solar_food", "desal")
    }
    masks["both"] = masks["solar_food"] & masks["desal"]
    masks["any"] = masks["solar_food"] | masks["desal"]

    rows = []
    for pathway in ("solar_food", "desal", "both", "any"):
        mask = masks[pathway]
        be = results.be_years[mask]
        n_deployed = int(len(be))
        row: Dict[str, Any] = {
            "pathway": pathway,
            "n_deployed": n_deployed,
            "p_deploy": n_deployed / results.n_samples,
            "n_empty_replicates": 0,
            "sampling_method": results.sampling_method,
            "ci_method": results.ci_method,
        }

        if results.sampling_method == "replicate_lhs":
            if results.replicate_ids is None or results.n_replicates is None:
                raise ValueError("replicate_lhs results require replicate_ids and n_replicates")
            n_reps = results.n_replicates
            rep_masks = [(results.replicate_ids == r) & mask for r in range(n_reps)]
            non_empty = [rm for rm in rep_masks if np.any(rm)]
            row["n_empty_replicates"] = n_reps - len(non_empty)

            for h in active_horizons:
                count = int(np.sum((~np.isnan(be)) & (be <= h)))
                row[f"count_yr{h}"] = count
                if len(non_empty) >= 2:
                    p_hats = np.array(
                        [
                            float(
                                np.mean(
                                    (~np.isnan(results.be_years[rm])) & (results.be_years[rm] <= h)
                                )
                            )
                            for rm in non_empty
                        ],
                        dtype=float,
                    )
                    mean, se, ci_low, ci_high = replicate_t_interval(
                        p_hats, low_bound=0.0, high_bound=1.0
                    )
                    row[f"p_breakeven_yr{h}"] = mean
                    row[f"ci_low_yr{h}"] = ci_low
                    row[f"ci_high_yr{h}"] = ci_high
                    row[f"se_yr{h}"] = se
                else:
                    row[f"p_breakeven_yr{h}"] = count / n_deployed if n_deployed else np.nan
                    row[f"ci_low_yr{h}"] = np.nan
                    row[f"ci_high_yr{h}"] = np.nan
                    row[f"se_yr{h}"] = np.nan

            if len(non_empty) >= 2:
                never_hats = np.array(
                    [float(np.mean(np.isnan(results.be_years[rm]))) for rm in non_empty],
                    dtype=float,
                )
                n_mean, _, n_low, n_high = replicate_t_interval(
                    never_hats, low_bound=0.0, high_bound=1.0
                )
                row["p_never"] = n_mean
                row["ci_low_never"] = n_low
                row["ci_high_never"] = n_high
            else:
                row["p_never"] = float(np.mean(np.isnan(be))) if n_deployed else np.nan
                row["ci_low_never"] = np.nan
                row["ci_high_never"] = np.nan
        else:
            for h in active_horizons:
                count = int(np.sum((~np.isnan(be)) & (be <= h)))
                row[f"count_yr{h}"] = count
                if n_deployed:
                    p_est = count / n_deployed
                    row[f"p_breakeven_yr{h}"] = p_est
                    ci_l, ci_h = wilson_interval(
                        count, n_deployed, sampling_method=results.sampling_method
                    )
                    row[f"ci_low_yr{h}"] = ci_l
                    row[f"ci_high_yr{h}"] = ci_h
                    row[f"se_yr{h}"] = float(np.sqrt(p_est * (1.0 - p_est) / n_deployed))
                else:
                    row[f"p_breakeven_yr{h}"] = np.nan
                    row[f"ci_low_yr{h}"] = np.nan
                    row[f"ci_high_yr{h}"] = np.nan
                    row[f"se_yr{h}"] = np.nan

            if n_deployed:
                never_count = int(np.sum(np.isnan(be)))
                row["p_never"] = never_count / n_deployed
                row["ci_low_never"], row["ci_high_never"] = wilson_interval(
                    never_count, n_deployed, sampling_method=results.sampling_method
                )
            else:
                row["p_never"] = np.nan
                row["ci_low_never"] = np.nan
                row["ci_high_never"] = np.nan

        broke = be[~np.isnan(be)]
        row["be_year_median"] = float(np.median(broke)) if len(broke) else np.nan
        row["be_year_p5"] = float(np.percentile(broke, 5)) if len(broke) else np.nan
        row["be_year_p95"] = float(np.percentile(broke, 95)) if len(broke) else np.nan
        rows.append(row)
    return pd.DataFrame(rows, columns=columns)


def compute_threshold_map(
    params: Dict[str, Parameter],
    x_name: str,
    y_name: str,
    horizon: int = 30,
    grid: int = 15,
    n_per_cell: int = 5000,
    seed: int = 42,
    k_switch: float = 0.0,
    region: str = "global",
    basis: str = "consumption",
    x_range: Tuple[float, float] | None = None,
    y_range: Tuple[float, float] | None = None,
    log_spacing: bool = False,
    conditional: str | None = None,
    eval_horizon: int | None = None,
    sampling_method: str = "replicate_lhs",
    n_replicates: int = 25,
) -> pd.DataFrame:
    """Map break-even probability by fixing two columns over shared CRN base draws."""
    if horizon <= 0:
        raise ValueError(f"horizon must be positive (got {horizon})")
    if eval_horizon is not None:
        if eval_horizon <= 0:
            raise ValueError(f"eval_horizon must be positive (got {eval_horizon})")
        if eval_horizon < horizon:
            raise ValueError(f"eval_horizon ({eval_horizon}) must be at least horizon ({horizon})")
    if grid < 2:
        raise ValueError("grid must be at least 2")
    if conditional not in (None, "none", "solar_food", "desal", "both"):
        raise ValueError("conditional must be None, 'none', 'solar_food', 'desal', or 'both'")
    conditional = None if conditional in (None, "none") else conditional

    validate_parameters(params, region=region, basis=basis, strict=False)
    active, _ = select_scenario_parameters(params, region, basis)
    role_by_name = {param.name: role for role, param in active.items()}
    if x_name not in role_by_name or y_name not in role_by_name:
        raise ValueError(
            "Threshold axes must be selected parameters for the requested region and basis"
        )

    axis_roles = {role_by_name[x_name], role_by_name[y_name]}
    if "p_desal" in axis_roles and conditional in ("desal", "both"):
        raise ValueError(
            "Contradictory settings: cannot sweep 'p_desal' as a threshold axis while "
            f"conditional='{conditional}' forces desalination deployment to 1.0."
        )
    if "p_solar_food" in axis_roles and conditional in ("solar_food", "both"):
        raise ValueError(
            "Contradictory settings: cannot sweep 'p_solar_food' as a threshold axis while "
            f"conditional='{conditional}' forces solar_food deployment to 1.0."
        )

    x_param, y_param = active[role_by_name[x_name]], active[role_by_name[y_name]]
    if x_range is not None:
        x_lo, x_hi = x_range
    else:
        x_lo, x_hi = sample_inverse_cdf(x_param, np.array([0.05, 0.95]))

    if y_range is not None:
        y_lo, y_hi = y_range
    else:
        y_lo, y_hi = sample_inverse_cdf(y_param, np.array([0.05, 0.95]))

    if log_spacing:
        if min(x_lo, x_hi, y_lo, y_hi) <= 0:
            raise ValueError("log_spacing requires strictly positive range bounds")
        x_values = np.geomspace(x_lo, x_hi, grid)
        y_values = np.geomspace(y_lo, y_hi, grid)
    else:
        x_values = np.linspace(x_lo, x_hi, grid)
        y_values = np.linspace(y_lo, y_hi, grid)

    method, ci_method = _resolve_sampling_method(sampling_method)
    base_samples, base_deployments, base_latents, rep_ids = _draw_scenario_inputs(
        list(active.values()),
        n_per_cell,
        seed,
        17,
        method,
        n_replicates,
        return_latents=True,
    )
    assert base_latents is not None

    t_eval = horizon if eval_horizon is None else eval_horizon
    rows = []
    for x_value in x_values:
        for y_value in y_values:
            samples, deployments = _copy_draws(base_samples, base_deployments)
            samples[x_name] = np.full(n_per_cell, x_value)
            samples[y_name] = np.full(n_per_cell, y_value)

            if "p_desal" in axis_roles:
                deployments["s_desal"] = (
                    base_latents["u_desal"] < samples[active["p_desal"].name]
                ).astype(float)
            if "p_solar_food" in axis_roles:
                deployments["s_solar_food"] = (
                    base_latents["u_solar_food"] < samples[active["p_solar_food"].name]
                ).astype(float)

            if conditional in ("solar_food", "both"):
                _set_probability(samples, deployments, active, "p_solar_food", 1.0)
            if conditional in ("desal", "both"):
                _set_probability(samples, deployments, active, "p_desal", 1.0)

            result = _evaluate_samples(
                active,
                samples,
                deployments,
                t_eval,
                k_switch,
                region,
                basis,
                sampling_method=method,
                ci_method=ci_method,
                n_replicates=n_replicates if method == "replicate_lhs" else None,
                replicate_ids=rep_ids,
            )
            ind = _indicator_for_event(result.be_years, horizon)
            p_est, se_est, ci_low, ci_high = _interval_from_results(result, ind)
            rows.append(
                {
                    "x": x_value,
                    "y": y_value,
                    "P": p_est,
                    "se": se_est,
                    "ci_low": ci_low,
                    "ci_high": ci_high,
                    "n": n_per_cell,
                    "n_replicates": n_replicates if method == "replicate_lhs" else None,
                    "sampling_method": method,
                    "ci_method": ci_method,
                }
            )
    return pd.DataFrame(rows)


def compute_summary_metrics(res: SimulationResults) -> Dict[str, Any]:
    """Compute break-even probabilities, uncertainty intervals, quantiles, and pathway shares."""
    n, be = res.n_samples, res.be_years
    sm: Dict[str, Any] = {
        "n_samples": n,
        "t_horizon": res.t_horizon,
        "cost_basis": res.cost_basis,
        "cost_scope": res.cost_scope,
        "k_switch": res.k_switch,
        "sampling_method": res.sampling_method,
        "ci_method": res.ci_method,
        "n_replicates": res.n_replicates,
        "has_placeholder": res.has_placeholder,
    }
    for h in [10, 20, 30, 50]:
        if h <= res.t_horizon:
            ind = _indicator_for_event(be, h)
            _add_probability_metrics(sm, f"breakeven_yr{h}", res, ind)
    _add_probability_metrics(sm, "never", res, _indicator_for_event(be, None))

    succ = be[~np.isnan(be)]
    sm["be_year_median"] = float(np.median(succ)) if len(succ) else None
    sm["be_year_p5"] = float(np.percentile(succ, 5)) if len(succ) else None
    sm["be_year_p95"] = float(np.percentile(succ, 95)) if len(succ) else None
    for q in [5, 25, 50, 75, 95]:
        sm[f"n_T_p{q}"] = float(np.percentile(res.final_net_balances, q))
    td, tf = float(np.sum(res.desal_benefits)), float(np.sum(res.solar_food_benefits))
    sm["share_desal_benefit"] = td / (td + tf) if (td + tf) > 0 else 0.0
    sm["share_solar_food_benefit"] = tf / (td + tf) if (td + tf) > 0 else 0.0
    if res.basis_notice:
        sm["basis_notice"] = res.basis_notice
    return sm


def _add_probability_metrics(
    summary: Dict[str, Any], label: str, res: SimulationResults, indicator: np.ndarray
) -> None:
    """Add point estimate, replicate-t or Wilson CI, count, and MCSE fields."""
    count = int(np.sum(indicator))
    probability, se, ci_low, ci_high = _interval_from_results(res, indicator)
    suffix = label.removeprefix("breakeven_")
    summary[f"p_{label}"] = probability
    summary[f"ci_low_{suffix}"] = ci_low
    summary[f"ci_high_{suffix}"] = ci_high
    summary[f"count_{suffix}"] = count
    if count == 0 or count == res.n_samples:
        summary[f"count_display_{suffix}"] = f"{count} of {res.n_samples} runs"
    summary[f"mcse_{suffix}"] = se


def compute_prcc(sampled_params: Dict[str, np.ndarray], y_target: np.ndarray) -> pd.DataFrame:
    """Compute Partial Rank Correlation Coefficients using inverted Spearman rank matrix."""
    keys = [k for k in sampled_params.keys() if np.std(sampled_params[k]) > 1e-12]
    if not keys:
        return pd.DataFrame(columns=["parameter", "prcc"])
    if np.std(y_target) <= 1e-12:
        return pd.DataFrame({"parameter": keys, "prcc": np.nan})
    cols = [rankdata(sampled_params[k]) for k in keys] + [rankdata(y_target)]
    corr = np.corrcoef(np.column_stack(cols), rowvar=False) + np.eye(len(cols)) * 1e-12
    prec = np.linalg.pinv(corr)
    y_idx = len(keys)
    vals = [
        {"parameter": k, "prcc": float(-prec[i, y_idx] / np.sqrt(prec[i, i] * prec[y_idx, y_idx]))}
        for i, k in enumerate(keys)
    ]
    return (
        pd.DataFrame(vals).sort_values(by="prcc", key=abs, ascending=False).reset_index(drop=True)
    )


def compute_cost_trajectory(
    results: SimulationResults, start_year: int | None = None
) -> pd.DataFrame:
    """Report C(t) and C(t)/C(0) percentiles at predefined comparison years."""
    base_year = results.start_year if start_year is None else start_year
    rows = []
    for year in [5, 10, 25, 50]:
        if year <= results.t_horizon:
            cost = results.cost_trajectories[:, year - 1]
            ratio = np.divide(
                cost,
                results.cost_at_zero,
                out=np.full_like(cost, np.nan),
                where=results.cost_at_zero != 0,
            )
            row: Dict[str, Any] = {
                "year": year,
                "calendar_year": base_year + year,
            }
            for percentile in [5, 25, 50, 75, 95]:
                row[f"C_p{percentile}"] = float(np.nanpercentile(cost, percentile))
                row[f"C_over_C0_p{percentile}"] = float(np.nanpercentile(ratio, percentile))
            rows.append(row)
    return pd.DataFrame(rows)


def compute_net_balance_by_horizon(
    results: SimulationResults, start_year: int | None = None
) -> pd.DataFrame:
    """Report baseline cumulative net-balance percentiles at fixed horizons within T."""
    base_year = results.start_year if start_year is None else start_year
    rows = []
    for horizon in [10, 20, 30, 50]:
        if horizon <= results.t_horizon:
            row: Dict[str, Any] = {
                "horizon": horizon,
                "calendar_year": base_year + horizon,
            }
            for percentile in [5, 25, 50, 75, 95]:
                row[f"N_p{percentile}"] = float(
                    np.percentile(results.net_balance_trajectories[:, horizon - 1], percentile)
                )
            rows.append(row)
    return pd.DataFrame(rows)


RANK_NOTICE = (
    "Ranks depend on the current input ranges and are provisional; pooled break-even "
    "correlations of p_* parameters are mediated (attenuated) by their Bernoulli deployment "
    "draws s_*, so consult abs_corr_breakeven_given_solar_food for deployed-run timing. "
    "Desalination may still deploy independently in the solar-food-conditioned subset."
)


def compute_sourcing_priority(results: SimulationResults) -> pd.DataFrame:
    """Rank sampled inputs by absolute PRCC and retain traceable source metadata."""
    prcc = compute_prcc(results.sampled_params, results.final_net_balances)
    parameter_by_name = {p.name: p for p in results.active_parameters.values()}

    be_years_coded = np.where(np.isnan(results.be_years), results.t_horizon + 1, results.be_years)

    all_inputs = dict(results.sampled_params)
    if results.deployments:
        for key, values in results.deployments.items():
            all_inputs[key] = values

    prcc_be = compute_prcc(all_inputs, be_years_coded)
    prcc_be_dict = {row["parameter"]: abs(row["prcc"]) for _, row in prcc_be.iterrows()}

    given_sf_dict: Dict[str, float] = {}
    sf_draws = results.deployments.get("s_solar_food") if results.deployments else None
    if sf_draws is not None:
        sf_mask = sf_draws == 1
        if int(np.sum(sf_mask)) >= 3:
            excluded = {"s_solar_food"}
            sf_param = results.active_parameters.get("p_solar_food")
            if sf_param is not None:
                excluded.add(sf_param.name)
            cond_inputs = {k: v[sf_mask] for k, v in all_inputs.items() if k not in excluded}
            prcc_given_sf = compute_prcc(cond_inputs, be_years_coded[sf_mask])
            given_sf_dict = {
                row["parameter"]: abs(row["prcc"]) for _, row in prcc_given_sf.iterrows()
            }

    rows = []
    for _, row in prcc.iterrows():
        parameter = parameter_by_name.get(row["parameter"])
        if parameter is None:
            continue
        source_upper = parameter.source.upper()
        if "MISSING" in source_upper:
            status = "MISSING"
        elif "PLACEHOLDER" in source_upper:
            status = "PLACEHOLDER"
        elif parameter.confidence.strip().upper() == "C" and bool(parameter.source.strip()):
            status = "assumption"
        else:
            status = "sourced"
        abs_prcc = abs(row["prcc"])
        abs_corr_be = prcc_be_dict.get(parameter.name, np.nan)
        rows.append(
            {
                "parameter": parameter.name,
                "prcc": row["prcc"],
                "abs_prcc": abs_prcc,
                "abs_corr_breakeven": abs_corr_be,
                "abs_corr_breakeven_given_solar_food": given_sf_dict.get(parameter.name, np.nan),
                "status": status,
                "confidence": parameter.confidence,
                "source": parameter.source,
                "rank_notice": RANK_NOTICE,
                "dominance_warning": bool(abs_prcc > 0.85),
                "breakeven_dominance_warning": bool(pd.notna(abs_corr_be) and abs_corr_be > 0.85),
            }
        )

    if results.deployments:
        for key in results.deployments.keys():
            abs_corr_be = prcc_be_dict.get(key, np.nan)
            rows.append(
                {
                    "parameter": key,
                    "prcc": np.nan,
                    "abs_prcc": np.nan,
                    "abs_corr_breakeven": abs_corr_be,
                    "abs_corr_breakeven_given_solar_food": given_sf_dict.get(key, np.nan),
                    "status": "deployment",
                    "confidence": "",
                    "source": "",
                    "rank_notice": RANK_NOTICE,
                    "dominance_warning": False,
                    "breakeven_dominance_warning": bool(
                        pd.notna(abs_corr_be) and abs_corr_be > 0.85
                    ),
                }
            )

    if not rows:
        return pd.DataFrame(
            columns=[
                "parameter",
                "prcc",
                "abs_prcc",
                "abs_corr_breakeven",
                "abs_corr_breakeven_given_solar_food",
                "status",
                "confidence",
                "source",
                "rank_notice",
                "dominance_warning",
                "breakeven_dominance_warning",
            ]
        )
    return (
        pd.DataFrame(rows).sort_values("abs_corr_breakeven", ascending=False).reset_index(drop=True)
    )


def compute_tornado(
    params: Dict[str, Parameter],
    t_horizon: int = 50,
    k_switch: float = 0.0,
    cost_basis: str | None = None,
    region: str | None = None,
    basis: str = "consumption",
) -> pd.DataFrame:
    """Evaluate one-at-a-time low/high sensitivity on final net water balance N(T)."""
    scenario_region, scenario_basis = resolve_region_basis(region or "global", basis, cost_basis)
    validate_parameters(params, region=scenario_region, basis=scenario_basis, strict=False)
    active, _ = select_scenario_parameters(params, scenario_region, scenario_basis)

    b_vals = {}
    for k, p in active.items():
        if p.distribution == "uniform":
            b_vals[k] = (p.low + p.high) / 2.0
        elif p.distribution == "lognormal":
            b_vals[k] = float(np.sqrt(p.low * p.high))
        else:
            b_vals[k] = p.mode
    t = np.arange(1, t_horizon + 1)[np.newaxis, :]

    def ev(p: Dict[str, float]) -> float:
        c = calc_cost(
            p["W_direct"],
            p["W_indirect"],
            1.0 if scenario_region == "global" else k_switch,
            p["g"],
            p["G"],
            p["g2"],
            t,
        )
        bd = calc_benefit_desal(
            p["p_desal"],
            p["alpha_desal"],
            p["D_desal"],
            p["theta_desal"],
            p["L_desal"],
            p["R_desal"],
            p["rho_desal"],
            t,
        )
        bf = calc_benefit_solar_food(
            p["p_solar_food"],
            p["alpha_solar_food"],
            p["illustrative_blue_water_displacement_share"],
            p["A_solar_food"],
            p["r_solar_food"],
            p["L_solar_food"],
            p["R_solar_food"],
            p["rho_solar_food"],
            t,
        )
        return float(calc_net_balance(bd + bf, c)[0, -1])

    base = ev(b_vals)
    rows = []
    for k, param in active.items():
        vl, vh = ev({**b_vals, k: param.low}), ev({**b_vals, k: param.high})
        rows.append(
            {"parameter": k, "base": base, "val_low": vl, "val_high": vh, "swing": abs(vh - vl)}
        )
    return pd.DataFrame(rows).sort_values(by="swing", ascending=False).reset_index(drop=True)


def compute_conditions_table(
    results: SimulationResults,
    conditions_horizon: int = 30,
    start_year: int | None = None,
) -> pd.DataFrame:
    """Compute parameter medians and IQRs stratified by sustained break-even horizon."""
    base_year = results.start_year if start_year is None else start_year
    mask = (results.be_years <= conditions_horizon) & (~np.isnan(results.be_years))
    n_success = int(np.sum(mask))
    n_failure = int(np.sum(~mask))
    rows = []
    for k, v in results.sampled_params.items():
        s, f = v[mask], v[~mask]
        rows.append(
            {
                "parameter": k,
                "conditions_horizon": conditions_horizon,
                "calendar_year": base_year + conditions_horizon,
                "n_success": n_success,
                "n_failure": n_failure,
                "success_median": float(np.median(s)) if len(s) else np.nan,
                "success_iqr": float(np.percentile(s, 75) - np.percentile(s, 25))
                if len(s)
                else np.nan,
                "failure_median": float(np.median(f)) if len(f) else np.nan,
                "failure_iqr": float(np.percentile(f, 75) - np.percentile(f, 25))
                if len(f)
                else np.nan,
                f"success_median_by_{conditions_horizon}yr": float(np.median(s))
                if len(s)
                else np.nan,
                f"success_iqr_by_{conditions_horizon}yr": float(
                    np.percentile(s, 75) - np.percentile(s, 25)
                )
                if len(s)
                else np.nan,
                f"failure_median_by_{conditions_horizon}yr": float(np.median(f))
                if len(f)
                else np.nan,
                f"failure_iqr_by_{conditions_horizon}yr": float(
                    np.percentile(f, 75) - np.percentile(f, 25)
                )
                if len(f)
                else np.nan,
            }
        )
    return pd.DataFrame(rows)
