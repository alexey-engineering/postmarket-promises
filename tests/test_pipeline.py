import csv
import gzip
import io
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from postmarket_promises import analysis, dashboard, fetch, ingest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = {"url": fetch.URL, "file": fetch.TABLE, "modified": "2026-10-30"}


def study(study_id: str, due: str = "1/31/2025", status: str = "Delayed", kind: str = "505 (o)(3)", **extra) -> dict:
    values = {"study_id": study_id, "application": "100000.00", "center": "CDER", "company": "ACME INC",
              "product": "Testium (testamab)", "approved": "6/1/2020 0:00:00", "type": kind, "status": status,
              "explanation": "", "due": f"{due} 0:00:00" if due else "", "reported": ""} | extra
    return {ingest.COLUMNS[k]: v for k, v in values.items()} | {"PMR/PMC Description": "Hidden protocol text"}


def table(rows: list[dict]) -> bytes:
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, rows[0], delimiter="~", quoting=csv.QUOTE_ALL)
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("cp1252")


def open_db(tmp_path: Path, rows: list[dict]) -> sqlite3.Connection:
    ingest.write_snapshot(table(rows), tmp_path / "snapshot", SOURCE)
    ingest.load_snapshot(tmp_path / "snapshot", tmp_path / "db/studies.db")
    con = sqlite3.connect(tmp_path / "db/studies.db")
    con.row_factory = sqlite3.Row
    con.executescript((ROOT / "sql/01_studies.sql").read_text())
    return con


@pytest.fixture(scope="module")
def queries() -> dict[str, str]:
    return analysis.named_queries((ROOT / "sql/02_questions.sql").read_text())


@pytest.mark.parametrize(("text", "expected"), [
    ("Original Final Report Due Date: 06/30/2015. There have been three Deferral Extensions", "2015-06-30"),
    ("Original Final Report Due Date:04/30/2024. Per FDA letter dated 08/11/2023", "2024-04-30"),
    ("Original Final Report Due Date: 02/2024; Deferral Extension granted", "2024-02-29"),
    ("Original Final Report Due Date: 1/5/2020. Original Final Report Due Date: 1/5/2018.", "2018-01-05"),
    ("Missed original final report submission due date of May 2020. Four deferral extensions", "2020-05-31"),
    ("The original final report submission due date was1/31/2022. The release request", "2022-01-31"),
    ("The original final report submission milestone was missed 2/28/2022. Deferral Extension", "2022-02-28"),
    ("original final report submission milestone (10/31/2024) were missed", "2024-10-31"),
    ("The original Final Report Submission of 10/2025 was missed.", "2025-10-31"),
    ("Original study completion due date was 12-2023. A deferral extension", ""),
    ("Original final report due date was missed. Per letter issued on 9/5/2024", ""),
    ("Final report due date extended to 10/31/2026. FDA letter dated 04/03/2025", ""),
])
def test_original_deadline_is_read_from_the_explanation(text, expected):
    assert ingest.original_due(text) == expected


def test_replaced_deadline_is_restored_but_a_later_one_never_is(tmp_path):
    note = "Original Final Report Due Date: {}; Deferral Extension granted per FDA letter dated 1/1/2023."
    kind = "Pediatric Research Equity Act"
    con = open_db(tmp_path, [study("1-1", "1/31/2028", kind=kind, explanation=note.format("01/31/2024")),
                             study("1-2", "1/31/2024", kind=kind, explanation=note.format("01/31/2028"))])
    rows = {r["study_id"]: r for r in con.execute("SELECT * FROM owed")}
    assert (rows["1-1"]["first_due"], rows["1-1"]["past_first"], rows["1-1"]["past_published"]) == ("2024-01-31", 1, 0)
    assert (rows["1-2"]["first_due"], rows["1-2"]["moved"]) == ("2024-01-31", 0)


def test_a_study_listed_under_several_applications_counts_once(tmp_path, queries):
    con = open_db(tmp_path, [study("1-1", application="100000.00"), study("1-1", application="200000.00"),
                             study("1-2", status="Fulfilled"), study("1-3", status="Submitted")])
    row = con.execute(queries["overview"]).fetchone()
    assert (row["records"], row["studies"], row["owed"], row["submitted"], row["closed_last_year"]) == (4, 3, 1, 1, 1)


def test_the_release_day_itself_is_not_past_due(tmp_path):
    con = open_db(tmp_path, [study("1-1", "10/29/2026"), study("1-2", "10/30/2026"), study("1-3", "")])
    assert [r["past_first"] for r in con.execute("SELECT past_first FROM owed ORDER BY study_id")] == [1, 0, None]


def test_median_handles_odd_and_even_counts(tmp_path, queries):
    days = ["10/30/2025", "10/30/2024", "10/30/2016", "10/30/2006"]
    for count, expected in ((3, 2), (4, 6)):
        con = open_db(tmp_path, [study(f"1-{i}", day) for i, day in enumerate(days[:count])])
        assert con.execute(queries["lateness"]).fetchone()[0] == pytest.approx(expected, abs=0.01)


def test_concentration_counts_the_fewest_companies(tmp_path, queries):
    names = ["A"] * 5 + ["B"] * 3 + ["C"] * 2 + ["D"]
    con = open_db(tmp_path, [study(f"1-{i}", company=f"{n} BRAND", status="Pending" if n == "A" else "Delayed")
                             for i, n in enumerate(names)])
    row = con.execute(queries["concentration"]).fetchone()
    assert (row["companies_half_owed"], row["companies_half_late"], row["companies"]) == (2, 1, 4)


@pytest.mark.parametrize(("a", "b", "same"), [
    ("JANSSEN BIOTECH INC", "Janssen Biotech, Inc.", True),
    ("Takeda Pharmaceuticals U.S.A., Inc.", "TAKEDA PHARMACEUTICALS USA INC", True),
    ("LEO PHARMA AS", "LEO Pharma A/S", True),
    ("MERCK SHARP AND DOHME LLC A SUB OF MERCK AND CO INC", "Merck Sharp & Dohme LLC", True),
    ("SUN PHARMA INDUSTRIES LTD", "SUNOVION PHARMACEUTICALS INC", False),
    ("FRESENIUS KABI USA LLC", "FRESENIUS MEDICAL CARE RENAL THERAPIES GROUP LLC", False),
])
def test_company_spellings_merge_without_joining_different_companies(a, b, same):
    assert (ingest.company_key(a) == ingest.company_key(b)) is same


def test_study_descriptions_never_reach_the_snapshot(tmp_path):
    open_db(tmp_path, [study("1-1")]).close()
    text = gzip.decompress((tmp_path / "snapshot/studies.csv.gz").read_bytes()).decode()
    assert "Testium" in text
    assert "Hidden" not in text


@pytest.mark.parametrize("change", [
    {"product": '=HYPERLINK("x")'}, {"company": "<script>{}"}, {"status": "Lost"}, {"due": "31/31/2025 0:00:00"},
    {"due": "1/1/1800 0:00:00"}, {"center": "CDRH"}, {"explanation": "a\x00b"}, {"study_id": "9" * 31},
    {"study_id": ""}])
def test_unexpected_content_stops_the_load(tmp_path, change):
    row = study("1-1") | {ingest.COLUMNS[k]: v for k, v in change.items()}
    with pytest.raises((ValueError, csv.Error)):
        ingest.write_snapshot(table([row]), tmp_path / "s", SOURCE)


def test_missing_columns_and_tampering_are_rejected(tmp_path):
    row = study("1-1")
    row.pop("PMR/PMC Status")
    with pytest.raises(ValueError, match="missing columns"):
        ingest.write_snapshot(table([row]), tmp_path / "s", SOURCE)
    open_db(tmp_path, [study("1-1")]).close()
    path = tmp_path / "snapshot/studies.csv.gz"
    path.write_bytes(gzip.compress(gzip.decompress(path.read_bytes()).replace(b"Delayed", b"Ongoing")))
    with pytest.raises(ValueError, match="manifest"):
        ingest.load_snapshot(tmp_path / "snapshot", tmp_path / "db/studies.db")


def archive(**files: bytes) -> bytes:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in ({"pmc/pmrpmc_commitments.txt": b"ok"} | files).items():
            z.writestr(name, content)
    return body.getvalue()


def test_expected_archive_is_read():
    assert fetch.extract(archive(**{"pmc/notes.pdf": b"x"})) == b"ok"


@pytest.mark.parametrize("files", [
    {"pmc/setup.pkg": b"x"}, {"pmc/run.command": b"x"}, {"pmc/macro.xlsm": b"x"}, {"../outside.txt": b"x"},
    {"pmc/bomb.txt": b"0" * 2_000_000}])
def test_archives_with_anything_unexpected_are_rejected(files):
    with pytest.raises(ValueError, match="archive"):
        fetch.extract(archive(**files))


def test_redirects_are_refused():
    with pytest.raises(ValueError, match="redirect"):
        fetch.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com/")


def close(a, b) -> bool:
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(close(x, y) for x, y in zip(a, b, strict=True))
    return a == pytest.approx(b, abs=2e-3, rel=1e-3) if isinstance(a, float) else a == b


def test_committed_results_come_from_the_committed_snapshot(tmp_path):
    manifest = ingest.load_snapshot(ROOT / "data/snapshot", tmp_path / "studies.db")
    results = analysis.run(tmp_path / "studies.db", ROOT / "sql", manifest)
    analysis.write_json(results, tmp_path / "results.json")
    fresh = json.loads((tmp_path / "results.json").read_text())
    published = json.loads((ROOT / "reports/results.json").read_text())
    assert [k for k in published if not close(published[k], fresh.get(k))] == []
    dashboard.build(results, tmp_path / "dashboard.xlsx")


def test_copies_of_a_study_agree_in_the_real_data(tmp_path):
    ingest.load_snapshot(ROOT / "data/snapshot", tmp_path / "studies.db")
    con = sqlite3.connect(tmp_path / "studies.db")
    assert con.execute("""SELECT COUNT(*) FROM (SELECT study_id FROM raw_study GROUP BY study_id HAVING
        COUNT(DISTINCT type || status || COALESCE(due, '') || COALESCE(explanation, '')) > 1)""").fetchone()[0] == 0
