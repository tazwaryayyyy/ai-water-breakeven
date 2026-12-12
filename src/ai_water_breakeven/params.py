"""Parameter ingestion, unit conversion, and specification validation."""

import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from ai_water_breakeven.model import gallons_to_m3

VALID_DISTRIBUTIONS = {"fixed", "uniform", "triangular", "lognormal"}
VALID_BASES = {"withdrawal", "consumption", "n/a"}
VALID_REGIONS = {"global", "us"}

COST_ROLES = ("W_direct", "W_indirect", "g", "G", "g2")
BENEFIT_ROLES = (
    "p_desal",
    "alpha_desal",
    "rho_desal",
    "L_desal",
    "R_desal",
    "D_desal",
    "theta_desal",
    "p_solar_food",
    "alpha_solar_food",
    "rho_solar_food",
    "L_solar_food",
    "R_solar_food",
    "illustrative_blue_water_displacement_share",
    "A_solar_food",
    "r_solar_food",
)


@dataclass(frozen=True)
class Parameter:
    name: str
    description: str
    unit: str
    basis: str
    region: str
    year: int
    distribution: str
    low: float
    mode: float
    high: float
    source: str
    locator: str
    confidence: str
    notes: str

    @property
    def is_missing(self) -> bool:
        return "MISSING" in self.source.strip().upper()

    @property
    def is_placeholder(self) -> bool:
        return "PLACEHOLDER" in self.source.strip().upper()

    @property
    def is_placeholder_or_missing(self) -> bool:
        return self.is_placeholder or self.is_missing


def load_parameters(csv_path: str | Path) -> Dict[str, Parameter]:
    """Load parameter records from CSV and convert gallon volumes to cubic meters."""
    df = pd.read_csv(csv_path, skipinitialspace=True, keep_default_na=False)
    params: Dict[str, Parameter] = {}
    for _, r in df.iterrows():
        name, unit, basis = (
            str(r["name"]).strip(),
            str(r["unit"]).strip(),
            str(r["basis"]).strip().lower(),
        )
        if not basis or basis in ("", "na", "none"):
            basis = "n/a"
        if name in params:
            raise ValueError(f"Duplicate parameter name '{name}' in {csv_path}")
        low, mode, high = float(r["low"]), float(r["mode"]), float(r["high"])
        if unit in ("gal/yr", "gal"):
            low, mode, high, unit = (
                gallons_to_m3(low),
                gallons_to_m3(mode),
                gallons_to_m3(high),
                "m^3/yr",
            )
        params[name] = Parameter(
            name,
            str(r["description"]).strip(),
            unit,
            basis,
            str(r["region"]).strip(),
            int(r["year"]),
            str(r["distribution"]).strip().lower(),
            low,
            mode,
            high,
            str(r["source"]).strip(),
            str(r["locator"]).strip(),
            str(r["confidence"]).strip().upper(),
            str(r["notes"]).strip() if pd.notna(r["notes"]) else "",
        )
    return params


def resolve_region_basis(
    region: str = "global", basis: str = "consumption", cost_basis: str | None = None
) -> tuple[str, str]:
    """Normalize independent scenario dimensions and map the deprecated combined value."""
    legacy = cost_basis or (region if "_" in region else None)
    if legacy:
        parts = legacy.lower().split("_", maxsplit=1)
        if len(parts) != 2 or parts[0] not in VALID_REGIONS or parts[1] not in VALID_BASES:
            raise ValueError(f"Invalid legacy cost_basis '{legacy}'")
        warnings.warn(
            "cost_basis is deprecated; use separate region and basis config keys.",
            UserWarning,
            stacklevel=2,
        )
        return parts[0], parts[1]
    return region.lower(), basis.lower()


def _role_candidates(role: str, region: str) -> tuple[str, ...]:
    """Return accepted CSV names for a role, including a future region-specific suffix."""
    if role in ("W_direct", "W_indirect", "g", "G", "g2"):
        return (f"{role}_{region}",)
    return (role, f"{role}_{region}")


def select_scenario_parameters(
    params: Dict[str, Parameter], region: str, basis: str
) -> tuple[Dict[str, Parameter], List[str]]:
    """Select only rows compatible with one region and one physical water basis."""
    selected: Dict[str, Parameter] = {}
    missing: List[str] = []
    for role in (*COST_ROLES, *BENEFIT_ROLES):
        names = _role_candidates(role, region)
        candidates = [
            p
            for name, p in params.items()
            if (name in names or name.startswith(f"{names[0]}_"))
            and p.region.lower() == region
            and p.basis in {basis, "n/a"}
        ]
        if len(candidates) == 1:
            selected[role] = candidates[0]
        elif not candidates:
            missing.append(role)
        else:
            missing.append(f"{role} (ambiguous matching rows)")
    return selected, missing


def missing_rows_for_combination(
    params: Dict[str, Parameter], region: str, basis: str
) -> List[str]:
    """List the required logical rows absent from a requested scenario combination."""
    _, missing = select_scenario_parameters(params, region, basis)
    return missing


def unsupported_reason_for_combination(
    params: Dict[str, Parameter], region: str, basis: str
) -> str | None:
    """Return an explicit reason if (region, basis) cannot be simulated, else None."""
    region, basis = resolve_region_basis(region, basis)
    if region not in VALID_REGIONS or basis not in VALID_BASES - {"n/a"}:
        return f"Invalid scenario combination: region={region}, basis={basis}"
    selected, missing = select_scenario_parameters(params, region, basis)
    if missing:
        return (
            f"Unsupported scenario (region={region}, basis={basis}): "
            f"missing parameter role(s): {', '.join(missing)}"
        )
    missing_sources = [p.name for p in selected.values() if p.is_missing]
    if missing_sources:
        return (
            f"Unsupported scenario (region={region}, basis={basis}): "
            f"active parameter(s) have MISSING sources: {', '.join(missing_sources)}"
        )
    return None


def available_combinations(params: Dict[str, Parameter] | None = None) -> List[tuple[str, str]]:
    """Return all valid (region, basis) combinations in deterministic order."""
    return sorted((r, b) for r in VALID_REGIONS for b in VALID_BASES - {"n/a"})


def _validate_row_schema(name: str, p: Parameter) -> List[str]:
    """Check distribution, ordering, basis/region membership, and domain bounds for one row."""
    errors: List[str] = []
    if p.distribution not in VALID_DISTRIBUTIONS or p.basis not in VALID_BASES:
        errors.append(f"'{name}': invalid distribution/basis")
    if p.region.lower() not in VALID_REGIONS:
        errors.append(f"'{name}': invalid region '{p.region}'")
    if not p.unit.strip():
        errors.append(f"'{name}': missing unit")
    if p.distribution == "triangular" and not (p.low <= p.mode <= p.high):
        errors.append(f"'{name}': triangular requires low <= mode <= high")
    elif p.distribution in ("uniform", "lognormal") and p.low > p.high:
        errors.append(f"'{name}': low > high")
    if p.distribution == "lognormal" and p.low <= 0:
        errors.append(f"'{name}': lognormal low must be strictly positive")

    values = (p.low, p.mode, p.high)
    is_fraction = name.startswith(
        ("alpha_", "p_", "phi_", "theta_", "r_", "illustrative_blue_water_displacement_share")
    )
    is_nonnegative = name.startswith(("rho_", "L_", "R_", "W_", "A_", "D_", "G_"))
    is_growth = name.startswith(("g_", "g2_"))
    if (
        (is_fraction and (min(values) < 0 or max(values) > 1))
        or (is_nonnegative and min(values) < 0)
        or (is_growth and min(values) <= -1)
    ):
        errors.append(f"'{name}': invalid domain/sign")
    return errors


def validate_catalog(params: Dict[str, Parameter]) -> Dict[str, Any]:
    """Audit every row's schema, bounds, units, and distributions across the parameter CSV."""
    errors: List[str] = []
    placeholder_rows: List[str] = []
    missing_rows: List[str] = []
    sourced_rows: List[str] = []
    assumption_rows: List[str] = []

    for name, p in params.items():
        errors.extend(_validate_row_schema(name, p))
        if p.is_missing:
            missing_rows.append(name)
        elif p.is_placeholder:
            placeholder_rows.append(name)
        elif p.confidence.strip().upper() == "C":
            assumption_rows.append(name)
        else:
            sourced_rows.append(name)

    if errors:
        raise ValueError("Catalog validation failed:\n  - " + "\n  - ".join(errors))

    supported: List[tuple[str, str]] = []
    unsupported: List[Dict[str, str]] = []
    for region, basis in available_combinations(params):
        reason = unsupported_reason_for_combination(params, region, basis)
        if reason is None:
            supported.append((region, basis))
        else:
            unsupported.append({"region": region, "basis": basis, "reason": reason})

    return {
        "total_rows": len(params),
        "placeholder_rows": placeholder_rows,
        "missing_rows": missing_rows,
        "sourced_rows": sourced_rows,
        "assumption_rows": assumption_rows,
        "supported_combinations": supported,
        "unsupported_combinations": unsupported,
    }


def validate_parameters(
    params: Dict[str, Parameter],
    region: str = "global",
    basis: str = "consumption",
    strict: bool = False,
    *,
    cost_basis: str | None = None,
) -> List[str]:
    """Validate active scenario rows for ordering, domain signs, basis matching, and sources."""
    errors: List[str] = []
    region, basis = resolve_region_basis(region, basis, cost_basis)
    if region not in VALID_REGIONS or basis not in VALID_BASES - {"n/a"}:
        errors.append(f"Invalid scenario combination: region={region}, basis={basis}")
        raise ValueError("Parameter validation failed:\n  - " + "\n  - ".join(errors))

    selected, missing = select_scenario_parameters(params, region, basis)
    if missing:
        errors.append(
            f"Unsupported scenario (region={region}, basis={basis}): "
            f"missing parameter role(s): {', '.join(missing)}"
        )
    else:
        for param in selected.values():
            errors.extend(_validate_row_schema(param.name, param))
            if param.is_missing:
                errors.append(
                    f"Unsupported scenario (region={region}, basis={basis}): "
                    f"active parameter '{param.name}' has MISSING source"
                )
            elif strict and param.is_placeholder:
                errors.append(
                    f"Strict rejection: active parameter '{param.name}' has "
                    f"PLACEHOLDER source '{param.source}'"
                )

    if errors:
        raise ValueError("Parameter validation failed:\n  - " + "\n  - ".join(errors))
    return errors
