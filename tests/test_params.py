"""Tests for parameter validation, catalog audit, basis matching, and strict rejection."""

import pytest

from ai_water_breakeven.params import (
    Parameter,
    load_parameters,
    missing_rows_for_combination,
    select_scenario_parameters,
    unsupported_reason_for_combination,
    validate_catalog,
    validate_parameters,
)


@pytest.fixture
def base_params():
    return load_parameters("data/parameters.csv")


def test_validation_rejects_bad_ordering(base_params):
    """Low > high and triangular ordering violations are rejected."""
    bad_triang = dict(base_params)
    p = bad_triang["theta_desal"]
    bad_triang["theta_desal"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        "triangular",
        low=0.20,
        mode=0.05,
        high=0.30,
        source=p.source,
        locator=p.locator,
        confidence=p.confidence,
        notes=p.notes,
    )
    with pytest.raises(ValueError, match="triangular requires low <= mode <= high"):
        validate_parameters(bad_triang)

    bad_uniform = dict(base_params)
    p_u = bad_uniform["W_direct_global_consumption"]
    bad_uniform["W_direct_global_consumption"] = Parameter(
        p_u.name,
        p_u.description,
        p_u.unit,
        p_u.basis,
        p_u.region,
        p_u.year,
        "uniform",
        low=7.0e9,
        mode=5.0e9,
        high=4.0e9,
        source=p_u.source,
        locator=p_u.locator,
        confidence=p_u.confidence,
        notes=p_u.notes,
    )
    with pytest.raises(ValueError, match="low > high"):
        validate_parameters(bad_uniform)


def test_validation_rejects_illegal_negatives(base_params):
    """Illegal negative values for volume, probability, and bounds > 1 are rejected."""
    bad_vol = dict(base_params)
    p_v = bad_vol["W_direct_global_consumption"]
    bad_vol["W_direct_global_consumption"] = Parameter(
        p_v.name,
        p_v.description,
        p_v.unit,
        p_v.basis,
        p_v.region,
        p_v.year,
        p_v.distribution,
        low=-1.0,
        mode=0.0,
        high=10.0,
        source=p_v.source,
        locator=p_v.locator,
        confidence=p_v.confidence,
        notes=p_v.notes,
    )
    with pytest.raises(ValueError, match="invalid domain/sign"):
        validate_parameters(bad_vol)

    bad_prob = dict(base_params)
    p_p = bad_prob["p_desal"]
    bad_prob["p_desal"] = Parameter(
        p_p.name,
        p_p.description,
        p_p.unit,
        p_p.basis,
        p_p.region,
        p_p.year,
        p_p.distribution,
        low=0.5,
        mode=0.8,
        high=1.5,
        source=p_p.source,
        locator=p_p.locator,
        confidence=p_p.confidence,
        notes=p_p.notes,
    )
    with pytest.raises(ValueError, match="invalid domain/sign"):
        validate_parameters(bad_prob)


def test_validation_rejects_unknown_distributions(base_params):
    """Unsupported distribution names raise validation errors."""
    bad_dist = dict(base_params)
    p = bad_dist["p_desal"]
    bad_dist["p_desal"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        "cauchy",
        low=0.1,
        mode=0.5,
        high=0.9,
        source=p.source,
        locator=p.locator,
        confidence=p.confidence,
        notes=p.notes,
    )
    with pytest.raises(ValueError, match="invalid distribution/basis"):
        validate_parameters(bad_dist)


def test_validation_basis_matching_and_unsupported_scenarios(base_params):
    """US scenarios and MISSING-source withdrawal scenarios fail fast."""
    with pytest.raises(ValueError, match="Unsupported scenario"):
        validate_parameters(base_params, region="us", basis="consumption")

    with pytest.raises(ValueError, match="MISSING source"):
        validate_parameters(base_params, region="global", basis="withdrawal")

    assert "MISSING source" in (
        unsupported_reason_for_combination(base_params, "global", "withdrawal") or ""
    )
    assert unsupported_reason_for_combination(base_params, "global", "consumption") is None

    missing = missing_rows_for_combination(base_params, "us", "consumption")
    assert missing == [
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
    ]


def test_basis_selection_uses_matching_or_na_rows(base_params):
    """Global consumption uses consumption rows and n/a rows, never withdrawal rows."""
    selected, missing = select_scenario_parameters(base_params, "global", "consumption")
    assert not missing
    assert selected["W_direct"].name == "W_direct_global_consumption"
    assert selected["A_solar_food"].name == "A_solar_food_consumption"
    assert selected["D_desal"].basis == "n/a"
    assert (
        selected["illustrative_blue_water_displacement_share"].name
        == "illustrative_blue_water_displacement_share"
    )
    assert all(p.basis in {"consumption", "n/a"} for p in selected.values())


def test_validation_strict_mode_checks_active_rows_only(base_params, synthetic_params):
    """Strict mode rejects active PLACEHOLDER rows, and ignores inactive PLACEHOLDER/MISSING."""
    with pytest.raises(ValueError, match="Strict rejection:"):
        validate_parameters(base_params, region="global", basis="consumption", strict=True)

    # Active global/consumption rows are all sourced, while inactive US/withdrawal rows
    # remain PLACEHOLDER/MISSING -> strict=True must pass for global/consumption.
    mixed_catalog = dict(synthetic_params())
    mixed_catalog["G_us"] = base_params["G_us"]
    mixed_catalog["A_solar_food_withdrawal_unused"] = Parameter(
        "A_solar_food_withdrawal_unused",
        "",
        "m^3/yr",
        "withdrawal",
        "global",
        2027,
        "fixed",
        1.0,
        1.0,
        1.0,
        "MISSING",
        "",
        "C",
        "",
    )
    validate_parameters(mixed_catalog, region="global", basis="consumption", strict=True)


def test_validate_catalog_audits_all_rows_and_reports_counts(base_params):
    """validate_catalog audits the entire CSV and summarizes PLACEHOLDER/MISSING counts."""
    summary = validate_catalog(base_params)
    assert summary["total_rows"] == len(base_params)
    assert len(summary["missing_rows"]) == 2
    assert len(summary["placeholder_rows"]) == 11
    assert summary["supported_combinations"] == [("global", "consumption")]

    bad_catalog = dict(base_params)
    p = bad_catalog["W_direct_global"]
    bad_catalog["W_direct_global"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        "uniform",
        low=9.0e9,
        mode=5.0e9,
        high=4.0e9,
        source=p.source,
        locator=p.locator,
        confidence=p.confidence,
        notes=p.notes,
    )
    with pytest.raises(ValueError, match="Catalog validation failed"):
        validate_catalog(bad_catalog)


def test_validation_domain_bounds(base_params):
    """Enforce fraction [0, 1], nonnegative >= 0, and growth > -1 bounds."""
    bad_phi = dict(base_params)
    p = bad_phi["illustrative_blue_water_displacement_share"]
    bad_phi["illustrative_blue_water_displacement_share"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        p.distribution,
        0.1,
        0.5,
        1.2,
        p.source,
        p.locator,
        p.confidence,
        p.notes,
    )
    with pytest.raises(ValueError, match="invalid domain/sign"):
        validate_parameters(bad_phi)

    bad_theta = dict(base_params)
    p = bad_theta["theta_desal"]
    bad_theta["theta_desal"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        p.distribution,
        -0.05,
        0.05,
        0.15,
        p.source,
        p.locator,
        p.confidence,
        p.notes,
    )
    with pytest.raises(ValueError, match="invalid domain/sign"):
        validate_parameters(bad_theta)

    bad_r = dict(base_params)
    p = bad_r["r_solar_food_consumption"]
    bad_r["r_solar_food_consumption"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        p.distribution,
        0.1,
        0.5,
        1.5,
        p.source,
        p.locator,
        p.confidence,
        p.notes,
    )
    with pytest.raises(ValueError, match="invalid domain/sign"):
        validate_parameters(bad_r)

    high_rho = dict(base_params)
    p = high_rho["rho_desal"]
    high_rho["rho_desal"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        p.distribution,
        1.2,
        1.5,
        2.0,
        p.source,
        p.locator,
        p.confidence,
        p.notes,
    )
    validate_parameters(high_rho)

    bad_rho = dict(base_params)
    p = bad_rho["rho_desal"]
    bad_rho["rho_desal"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        p.distribution,
        -0.1,
        0.1,
        0.3,
        p.source,
        p.locator,
        p.confidence,
        p.notes,
    )
    with pytest.raises(ValueError, match="invalid domain/sign"):
        validate_parameters(bad_rho)

    bad_g = dict(base_params)
    p = bad_g["g_global"]
    bad_g["g_global"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        p.distribution,
        -1.0,
        0.1,
        0.25,
        p.source,
        p.locator,
        p.confidence,
        p.notes,
    )
    with pytest.raises(ValueError, match="invalid domain/sign"):
        validate_parameters(bad_g)

    bad_g2 = dict(base_params)
    p = bad_g2["g2_global"]
    bad_g2["g2_global"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        p.distribution,
        -1.2,
        -0.5,
        0.1,
        p.source,
        p.locator,
        p.confidence,
        p.notes,
    )
    with pytest.raises(ValueError, match="invalid domain/sign"):
        validate_parameters(bad_g2)

    neg_g2 = dict(base_params)
    p = neg_g2["g2_global"]
    neg_g2["g2_global"] = Parameter(
        p.name,
        p.description,
        p.unit,
        p.basis,
        p.region,
        p.year,
        p.distribution,
        -0.5,
        -0.2,
        0.1,
        p.source,
        p.locator,
        p.confidence,
        p.notes,
    )
    validate_parameters(neg_g2)
