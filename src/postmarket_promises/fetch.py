"""Read the official FDA archive in memory and return the one text table it needs."""
from __future__ import annotations

import io
import ssl
import urllib.request
import zipfile
from email.utils import parsedate_to_datetime
from pathlib import Path

URL = "https://www.fda.gov/media/71024/download?attachment"
TABLE = "pmc/pmrpmc_commitments.txt"
EXPECTED_SUFFIXES = {".txt", ".xlsx", ".pdf"}
MAX_ARCHIVE, MAX_TABLE, MAX_RATIO = 10_000_000, 20_000_000, 50
MACOS_CA = Path("/etc/ssl/cert.pem")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"refusing redirect to {newurl}")


def extract(body: bytes) -> bytes:
    """Return the table after checking every archive entry. Nothing is written to disk or opened."""
    if len(body) > MAX_ARCHIVE:
        raise ValueError("archive is larger than expected")
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        for item in archive.infolist():
            if item.is_dir():
                continue
            if Path(item.filename).suffix.lower() not in EXPECTED_SUFFIXES or ".." in Path(item.filename).parts:
                raise ValueError(f"unexpected file in archive: {item.filename!r}")
            if item.flag_bits & 1:
                raise ValueError(f"encrypted file in archive: {item.filename!r}")
            if item.file_size > MAX_TABLE or item.file_size > MAX_RATIO * max(item.compress_size, 1):
                raise ValueError(f"suspicious size in archive: {item.filename!r}")
        return archive.read(TABLE)  # also verifies the CRC


def download() -> tuple[bytes, dict]:
    """Return the current table and where it came from."""
    context = ssl.create_default_context()
    if not context.get_ca_certs() and MACOS_CA.exists():  # python.org builds ship without a CA store
        context.load_verify_locations(MACOS_CA)
    opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=context))
    opener.addheaders = [("User-Agent", "Mozilla/5.0 (compatible; postmarket-promises)")]
    with opener.open(URL, timeout=60) as response:
        body = response.read(MAX_ARCHIVE + 1)
        modified = parsedate_to_datetime(response.headers["Last-Modified"]).date().isoformat()
    return extract(body), {"url": URL, "file": TABLE, "modified": modified}
