"""Latin Hypercube, replicate-LHS, and i.i.d. sampling with inverse CDF transforms."""

from typing import Dict, List, Tuple

import numpy as np
from scipy.stats import lognorm, qmc, triang

from ai_water_breakeven.params import Parameter

Z_95: float = 1.6448536269514722
VALID_SAMPLING_METHODS = {"replicate_lhs", "iid_mc"}


def sample_inverse_cdf(param: Parameter, u: np.ndarray) -> np.ndarray:
    """Transform standard uniform quantiles into parameter samples via inverse CDF."""
    dist, low, mode, high = param.distribution, param.low, param.mode, param.high
    if dist == "fixed" or high == low:
        return np.full_like(u, mode)
    if dist == "uniform":
        return low + u * (high - low)
    if dist == "triangular":
        c = np.clip((mode - low) / (high - low), 1e-9, 1.0 - 1e-9)
        return triang.ppf(u, c=c, loc=low, scale=high - low)
    if dist == "lognormal":
        sigma = (np.log(high) - np.log(low)) / (2.0 * Z_95)
        mu = (np.log(high) + np.log(low)) / 2.0
        return lognorm.ppf(u, s=sigma, scale=np.exp(mu))
    raise ValueError(f"Unsupported distribution '{dist}'")


def create_scenario_rng(master_seed: int, scenario_idx: int) -> np.random.Generator:
    """Spawn independent random number streams using SeedSequence."""
    return np.random.default_rng(np.random.SeedSequence([master_seed, scenario_idx]))


def sample_parameter_matrix_with_latents(
    params: List[Parameter],
    n: int,
    rng: np.random.Generator,
    *,
    method: str = "lhs",
) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    """Draw continuous samples, Bernoulli deployments, and retained latent deployment uniforms."""
    d = len(params) + 2
    if method == "lhs":
        u_mat = qmc.LatinHypercube(d=d, seed=rng).random(n=n)
    elif method == "iid":
        u_mat = rng.random((n, d))
    else:
        raise ValueError(f"Unsupported matrix sampling method '{method}'")

    sampled = {p.name: sample_inverse_cdf(p, u_mat[:, i]) for i, p in enumerate(params)}
    u_desal = u_mat[:, len(params)]
    u_solar_food = u_mat[:, len(params) + 1]
    k_des = (u_desal < sampled.get("p_desal", np.ones(n))).astype(float)
    k_food = (u_solar_food < sampled.get("p_solar_food", np.ones(n))).astype(float)
    return (
        sampled,
        {"s_desal": k_des, "s_solar_food": k_food},
        {"u_desal": u_desal, "u_solar_food": u_solar_food},
    )


def sample_parameter_matrix(
    params: List[Parameter], n: int, rng: np.random.Generator
) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    """Draw Latin Hypercube samples independently across all specified continuous parameters."""
    sampled, deployments, _ = sample_parameter_matrix_with_latents(params, n, rng, method="lhs")
    return sampled, deployments


def validate_replicate_counts(n_samples: int, n_replicates: int) -> List[int]:
    """Validate replicate count and divide total draws cleanly across K replicates."""
    if n_replicates < 2:
        raise ValueError(f"n_replicates must be at least 2 (got {n_replicates})")
    if n_samples < 2 * n_replicates:
        raise ValueError(
            f"n_samples ({n_samples}) must be at least 2 * n_replicates ({2 * n_replicates})"
        )
    base, rem = divmod(n_samples, n_replicates)
    return [base + 1 if idx < rem else base for idx in range(n_replicates)]


def sample_replicate_lhs(
    params: List[Parameter],
    n_samples: int,
    master_seed: int,
    n_replicates: int = 25,
    scenario_idx: int = 0,
    *,
    return_latents: bool = False,
) -> (
    Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray], np.ndarray]
    | Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray], Dict[str, np.ndarray], np.ndarray]
):
    """Draw K independent randomized Latin Hypercube replicates via SeedSequence spawning."""
    rep_sizes = validate_replicate_counts(n_samples, n_replicates)
    child_seeds = np.random.SeedSequence([master_seed, scenario_idx]).spawn(n_replicates)

    rep_samples: List[Dict[str, np.ndarray]] = []
    rep_deployments: List[Dict[str, np.ndarray]] = []
    rep_latents: List[Dict[str, np.ndarray]] = []
    rep_ids_list: List[np.ndarray] = []

    for rep_idx, (rep_n, child_ss) in enumerate(zip(rep_sizes, child_seeds)):
        rng = np.random.default_rng(child_ss)
        s_rep, d_rep, l_rep = sample_parameter_matrix_with_latents(params, rep_n, rng, method="lhs")
        rep_samples.append(s_rep)
        rep_deployments.append(d_rep)
        rep_latents.append(l_rep)
        rep_ids_list.append(np.full(rep_n, rep_idx, dtype=int))

    merged_samples = {
        name: np.concatenate([rep[name] for rep in rep_samples]) for name in rep_samples[0].keys()
    }
    merged_deployments = {
        key: np.concatenate([rep[key] for rep in rep_deployments])
        for key in ("s_desal", "s_solar_food")
    }
    merged_latents = {
        key: np.concatenate([rep[key] for rep in rep_latents])
        for key in ("u_desal", "u_solar_food")
    }
    replicate_ids = np.concatenate(rep_ids_list)

    if return_latents:
        return merged_samples, merged_deployments, merged_latents, replicate_ids
    return merged_samples, merged_deployments, replicate_ids


def sample_iid_mc(
    params: List[Parameter],
    n_samples: int,
    master_seed: int,
    scenario_idx: int = 0,
    *,
    return_latents: bool = False,
) -> (
    Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]
    | Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray], Dict[str, np.ndarray]]
):
    """Draw ordinary i.i.d. Monte Carlo samples where Wilson binomial CIs are valid."""
    rng = create_scenario_rng(master_seed, scenario_idx)
    sampled, deployments, latents = sample_parameter_matrix_with_latents(
        params, n_samples, rng, method="iid"
    )
    if return_latents:
        return sampled, deployments, latents
    return sampled, deployments
