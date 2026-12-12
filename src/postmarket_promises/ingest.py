"""Reduce the FDA table to the analysis columns, recover original deadlines and load SQLite."""
from __future__ import annotations

import calendar
import csv
import gzip
import hashlib
import io
import json
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

# Allow-list: the free-text study description never enters the repository.
COLUMNS = {
    "study_id": "PMR/PMC Unique Identifier",
    "application": "Application Number",
    "center": "FDA Center",
    "company": "Applicant Name",
    "product": "Product Name",
    "approved": "Original Application Approval Date",
    "type": "PMR/PMC Type",
    "status": "PMR/PMC Status",
    "explanation": "PMR/PMC Status Explanation",
    "due": "PMR/PMC Original Final Report Due Date",
    "reported": "Last Annual Status Report Received Date",
}
DATES = {"approved", "due", "reported"}
VALUES = {
    "center": {"CBER", "CDER"},
    "type": {"505 (o)(3)", "506B PMC", "Accelerated Approval", "Animal Efficacy", "Pediatric Research Equity Act"},
    "status": {"Pending", "Ongoing", "Delayed", "Terminated", "Submitted", "Fulfilled", "Released"},
}
LIMITS = {"study_id": 30, "application": 12, "company": 120, "product": 250, "explanation": 2000}
TEXT = re.compile(r"[\w\s.,;:()/\-'\"&%+#<>=\[\]®™–’‘“”*]*")
LEADING_FORMULA = re.compile(r"\s*[=+@]")

MONTHS = [m.lower() for m in calendar.month_name[1:]]
ORIGINAL = re.compile(  # "Original Final Report Due Date: 06/30/2015", "... was 12/2023", "... of May 2020"
    r"original final report (?:submission )?(?:milestone )?(?:due date)? ?(?:was missed|was|of|:|\()? ?"
    rf"(?:({'|'.join(MONTHS)}) |(\d{{1,2}})/(?:(\d{{1,2}})/)?)(\d{{4}})", re.IGNORECASE)
EXTENDED = re.compile(r"Extensions?\s+(?:was\s+)?granted|extended\s+to", re.IGNORECASE)

LEGAL = re.compile(r"\b(inc|incorporated|corp|corporation|llc|ltd|limited|lp|co|company|gmbh|ag|sa|sas|spa|plc|bv|ab|"
                   r"as|usa|us|dac|pharmaceuticals?|pharma|a wholly owned.*|a sub of.*|an indirect.*)\b")
# FDA lists some of these under two spellings or under a subsidiary that carries the parent's name.
GROUPS = ("abbvie", "amgen", "astrazeneca", "bausch", "bayer", "biogen", "biomarin", "chiesi", "csl behring",
          "eli lilly", "emergent", "fresenius kabi", "gilead", "glaxosmithkline", "janssen", "jazz", "merck sharp",
          "novartis", "novo nordisk", "pfizer", "sanofi", "sun", "takeda", "teva")


def company_key(name: str) -> str:
    """Merge spellings of one company name. Subsidiaries with another name stay apart."""
    key = re.sub(r"\b(\w) (?=\w\b)", r"\1", re.sub(r"[^a-z0-9]+", " ", name.lower())).strip()
    key = " ".join(LEGAL.sub(" ", key).split()) or key
    return next((g for g in GROUPS if key == g or key.startswith(g + " ")), key)


def original_due(explanation: str) -> str:
    """Earliest original deadline quoted in the explanation; month-only dates count to the month's end."""
    found = []
    for name, month, day, year in ORIGINAL.findall(explanation):
        y, m = int(year), int(month or MONTHS.index(name.lower()) + 1)
        found.append(date(y, m, int(day) if day else calendar.monthrange(y, m)[1]).isoformat())
    return min(found, default="")


def clean(name: str, value: str) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    if name in DATES:
        if not value:
            return ""
        day = datetime.strptime(value, "%m/%d/%Y %H:%M:%S").date()  # noqa: DTZ007 - the source has no time zone
        if not 1930 <= day.year <= 2070:
            raise ValueError(f"{name} out of range: {value!r}")
        return day.isoformat()
    if name in VALUES:
        if value not in VALUES[name]:
            raise ValueError(f"unknown {name}: {value!r}")
    elif not TEXT.fullmatch(value) or len(value) > LIMITS[name] or LEADING_FORMULA.match(value):
        raise ValueError(f"unexpected text in {name}: {value[:80]!r}")
    return value


def sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def write_snapshot(body: bytes, snapshot: Path, source: dict) -> None:
    reader = csv.DictReader(io.StringIO(body.decode("cp1252"), newline=""), delimiter="~", strict=True)
    missing = set(COLUMNS.values()) - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"FDA changed the table; missing columns: {sorted(missing)}")
    rows = []
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"malformed record near line {reader.line_num}")
        rows.append([clean(name, row[header]) for name, header in COLUMNS.items()])
    rows.sort()
    if not rows or not all(r[0] for r in rows):
        raise ValueError("study identifiers are missing")
    text = io.StringIO(newline="")
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(rows)
    snapshot.mkdir(parents=True, exist_ok=True)
    (snapshot / "studies.csv.gz").write_bytes(gzip.compress(text.getvalue().encode(), mtime=0))
    manifest = {"source": source, "source_sha256": sha256(body), "rows": len(rows),
                "snapshot_sha256": sha256(text.getvalue().encode())}
    (snapshot / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def load_snapshot(snapshot: Path, db: Path) -> dict:
    """Verify the snapshot against its manifest and load it. Returns the manifest."""
    manifest = json.loads((snapshot / "manifest.json").read_text())
    body = gzip.decompress((snapshot / "studies.csv.gz").read_bytes())
    if sha256(body) != manifest["snapshot_sha256"]:
        raise ValueError("snapshot does not match its manifest")
    reader = csv.DictReader(io.StringIO(body.decode(), newline=""))
    if reader.fieldnames != list(COLUMNS):
        raise ValueError("unexpected snapshot columns")
    names = [*COLUMNS, "company_key", "original_due", "extended"]
    rows = [[*(v or None for v in row.values()), company_key(row["company"]), original_due(row["explanation"]) or None,
             int(bool(EXTENDED.search(row["explanation"])))] for row in reader]
    db.parent.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE raw_study (" + ", ".join(
        f"{n} {'INTEGER' if n == 'extended' else 'TEXT'}" for n in names) + ") STRICT")
    con.executemany(f"INSERT INTO raw_study VALUES ({','.join('?' * len(names))})", rows)  # noqa: S608
    con.execute("CREATE TABLE release (day TEXT NOT NULL) STRICT")
    con.execute("INSERT INTO release VALUES (?)", (manifest["source"]["modified"],))
    con.commit()
    con.close()
    return manifest
