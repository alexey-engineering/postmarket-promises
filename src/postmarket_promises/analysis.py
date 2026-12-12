"""Run the SQL questions and the models, and collect every reported number."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import numpy as np

from . import model

REPLICATES = 5000
SEED = 20261030
PEDIATRIC, SAFETY = "Pediatric Research Equity Act", "505 (o)(3)"
COMPARED = (PEDIATRIC, "Accelerated Approval", "506B PMC")


def named_queries(text: str) -> dict[str, str]:
    parts = re.split(r"^-- name: (\w+)\n", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def adjusted(f: dict[str, np.ndarray], keep: np.ndarray) -> list[dict]:
    """Odds of a late status by type of study, for the same time to deadline and FDA center."""
    years_left = -f["years_past"][keep]
    x = np.column_stack([np.ones(keep.sum()), *(f["type"][keep] == t for t in COMPARED),
                         years_left / 5, f["center"][keep] == "CDER"]).astype(float)
    return model.odds(f["late_status"][keep].astype(float), x, model.codes(f["company_key"][keep]),
                      [*COMPARED, "Per 5 years left", "CDER"])


def run(db: Path, sql: Path, manifest: dict) -> dict:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.executescript((sql / "01_studies.sql").read_text())
    rows = {name: [dict(r) for r in con.execute(query)]
            for name, query in named_queries((sql / "02_questions.sql").read_text()).items()}
    table = con.execute("SELECT * FROM owed ORDER BY study_id").fetchall()
    con.close()
    text = {"type", "center", "company_key", "product"}
    f = {k: np.array([r[k] for r in table], dtype=str if k in text else float)
         for k in (*text, "late_status", "past_first", "past_published", "years_past", "extended", "moved")}

    dated = ~np.isnan(f["years_past"])
    company = model.codes(f["company_key"])
    past_first, past_published = np.nan_to_num(f["past_first"]), np.nan_to_num(f["past_published"])
    grace = np.nan_to_num(f["years_past"]) > 0.5
    types = [r["type"] for r in rows["types"]]
    in_type = [dated & (f["type"] == t) for t in types]
    child = dated & (f["type"] == PEDIATRIC)
    counted = np.column_stack([dated, np.ones(len(dated)), child, *in_type]).astype(float)
    hits = np.column_stack([past_first, f["late_status"], past_published, *[past_first] * len(types)]) * counted
    rng = np.random.default_rng(SEED)
    draws = model.cluster_bootstrap(hits, counted, company, REPLICATES, rng)
    for i, row in enumerate(rows["types"]):
        row["first_low"], row["first_high"] = model.interval(draws[:, 3 + i])

    o, e = rows.pop("overview")[0], rows.pop("extensions")[0]
    unknown = child & (f["extended"] == 1) & (np.nan_to_num(f["moved"]) == 0) & (past_first == 0)
    common = np.isin(f["type"], [*COMPARED, SAFETY]) & dated
    return {
        "release": manifest["source"]["modified"], "overview": o,
        "past_first_share": o["past_first"] / o["with_deadline"], "past_first_ci": model.interval(draws[:, 0]),
        "past_published_share": o["past_published"] / o["with_deadline"],
        "grace_share": float(grace.sum() / dated.sum()),
        "late_status_share": o["late_status"] / o["owed"], "late_status_ci": model.interval(draws[:, 1]),
        "median_years_past": rows.pop("lateness")[0]["median_years"],
        "pediatric": {
            "published_share": float(past_published[child].mean()), "published_ci": model.interval(draws[:, 2]),
            "first_share": float(past_first[child].mean()),
            "first_ci": model.interval(draws[:, 3 + types.index(PEDIATRIC)]),
            "ceiling": float((past_first[child].sum() + unknown.sum()) / child.sum()), **e},
        "company_effect": model.company_effect(f["late_status"], model.codes(f["product"]), company, REPLICATES, rng),
        "concentration": rows.pop("concentration")[0],
        "adjusted_before_deadline": adjusted(f, common & (past_first == 0)), "adjusted_all": adjusted(f, common),
        **rows,
    }


def write_json(results: dict, path: Path) -> None:
    def tidy(v):
        if isinstance(v, float):
            return round(v, 6)
        if isinstance(v, dict):
            return {k: tidy(x) for k, x in v.items()}
        return [tidy(x) for x in v] if isinstance(v, list) else v

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tidy(results), indent=2, ensure_ascii=False) + "\n")
