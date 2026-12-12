"""Uncertainty and comparisons that account for studies sharing a company or a product."""
from __future__ import annotations

import numpy as np
import statsmodels.api as sm


def codes(values) -> np.ndarray:
    return np.unique(np.asarray(values), return_inverse=True)[1]


def interval(draws) -> list[float]:
    return [float(x) for x in np.percentile(draws, [2.5, 97.5])]


def cluster_bootstrap(hits: np.ndarray, counted: np.ndarray, cluster: np.ndarray, replicates: int,
                      rng: np.random.Generator) -> np.ndarray:
    """Draws of sum(hits) / sum(counted) per column, resampling whole clusters.

    Both arrays are studies x measures; a study outside a measure has zero in both.
    """
    size = cluster.max() + 1
    top, bottom = np.zeros((size, hits.shape[1])), np.zeros((size, hits.shape[1]))
    np.add.at(top, cluster, hits)
    np.add.at(bottom, cluster, counted)
    weights = rng.multinomial(size, np.full(size, 1 / size), size=replicates)
    return (weights @ top) / (weights @ bottom)


def between(late: np.ndarray, total: np.ndarray, company: np.ndarray) -> float:
    """Between-company dispersion of the late share, from products given as (late, total)."""
    n = np.bincount(company, total)
    k = np.bincount(company, late)
    return float((k**2 / n).sum() - k.sum() ** 2 / n.sum())


def company_effect(late: np.ndarray, product: np.ndarray, company: np.ndarray, replicates: int,
                   rng: np.random.Generator) -> dict[str, float]:
    """Do companies differ beyond what their products explain by chance?

    Whole products are dealt again among companies, swapping only products with a similar number of
    studies, because studies of one product tend to be late together.
    """
    unit = codes(product * (company.max() + 1) + company)
    total = np.bincount(unit)
    hits = np.bincount(unit, late)
    owner = np.zeros(len(total), dtype=int)
    owner[unit] = company
    strata = np.digitize(total, [2, 3, 4, 6, 9])
    observed = between(hits, total, owner)
    draws = np.empty(replicates)
    for i in range(replicates):
        dealt = owner.copy()
        for s in np.unique(strata):
            where = np.flatnonzero(strata == s)
            dealt[where] = owner[rng.permutation(where)]
        draws[i] = between(hits, total, dealt)
    return {"observed_over_chance": observed / float(draws.mean()),
            "p": float((1 + (draws >= observed).sum()) / (replicates + 1)), "products": len(total)}


def odds(y: np.ndarray, x: np.ndarray, cluster: np.ndarray, terms: list[str]) -> list[dict]:
    """Logistic regression with company-clustered errors; the first column of x is the intercept."""
    fit = sm.GLM(y, x, family=sm.families.Binomial()).fit(cov_type="cluster", cov_kwds={"groups": cluster})
    low, high = np.exp(fit.conf_int()).T
    return [{"term": t, "or": float(np.exp(fit.params[i])), "low": float(low[i]), "high": float(high[i])}
            for i, t in enumerate(terms, start=1)]
