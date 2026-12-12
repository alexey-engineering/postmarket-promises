import numpy as np
import pytest

from postmarket_promises import model


def simulate(rng, company_sd: float, products: int = 400, companies: int = 60):
    """Products of 1 to 8 studies whose studies tend to be late together."""
    owner = rng.integers(0, companies, products)
    size = rng.integers(1, 9, products)
    shift = rng.normal(0, company_sd, companies)[owner] + rng.normal(0, 1.5, products) - 0.6
    late = rng.random(size.sum()) < np.repeat(1 / (1 + np.exp(-shift)), size)
    return late.astype(float), np.repeat(np.arange(products), size), model.codes(np.repeat(owner, size))


def test_products_alone_do_not_look_like_a_company_effect():
    rng = np.random.default_rng(1)
    p = [model.company_effect(*simulate(rng, 0.0), 200, rng)["p"] for _ in range(60)]
    assert np.mean(np.array(p) < 0.05) < 0.15


def test_a_real_company_effect_is_detected():
    rng = np.random.default_rng(2)
    found = model.company_effect(*simulate(rng, 1.2), 500, rng)
    assert found["p"] < 0.01
    assert found["observed_over_chance"] > 1.2


def test_bootstrap_matches_the_binomial_error_when_studies_are_independent():
    rng = np.random.default_rng(3)
    hits = (rng.random((2000, 1)) < 0.3).astype(float)
    draws = model.cluster_bootstrap(hits, np.ones_like(hits), np.arange(2000), 4000, rng)
    assert draws.std() == pytest.approx(np.sqrt(0.3 * 0.7 / 2000), rel=0.1)


def test_bootstrap_widens_when_studies_of_a_company_move_together():
    rng = np.random.default_rng(4)
    company = np.repeat(np.arange(200), 10)
    hits = np.repeat(rng.random(200) < 0.3, 10).astype(float)[:, None]
    together = model.cluster_bootstrap(hits, np.ones_like(hits), company, 2000, rng).std()
    apart = model.cluster_bootstrap(hits, np.ones_like(hits), np.arange(2000), 2000, rng).std()
    assert together > 2.5 * apart


def test_bootstrap_ignores_studies_outside_the_measure():
    hits, counted = np.array([[1.0], [0.0], [0.0]]), np.array([[1.0], [1.0], [0.0]])
    draws = model.cluster_bootstrap(hits, counted, np.zeros(3, dtype=int), 10, np.random.default_rng(5))
    assert draws == pytest.approx(0.5)


def test_odds_recover_the_simulated_effect():
    rng = np.random.default_rng(6)
    x = np.column_stack([np.ones(20_000), rng.integers(0, 2, 20_000)]).astype(float)
    y = (rng.random(20_000) < 1 / (1 + np.exp(1 - np.log(2) * x[:, 1]))).astype(float)
    row = model.odds(y, x, np.arange(20_000), ["treated"])[0]
    assert row["low"] < 2 < row["high"]
    assert row["or"] == pytest.approx(2, rel=0.1)
