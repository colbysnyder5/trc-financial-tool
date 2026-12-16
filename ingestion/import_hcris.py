"""Download CMS HCRIS cost report files and save one hospital's reports.

Run from the project folder (this needs internet access to cms.gov):

    python -m ingestion.import_hcris                      # Mason Health, recent years
    python -m ingestion.import_hcris --years 2022 2023     # pick fiscal year files
    python -m ingestion.import_hcris --file HOSP10FY2023.ZIP   # a file you already have
    python -m ingestion.import_hcris --ccn 501336 --hospital-id MASON

Downloads are kept in data/hcris/ so each year is only fetched once. The
same screens are available in the app under Data Management.

Only public CMS data is handled here.
"""

from __future__ import annotations

import argparse
import shutil
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from ingestion.hcris import (
    HcrisFiles,
    ParsedReport,
    Progress,
    normalize_ccn,
    open_zip,
    parse_hcris,
)
from storage import Database
from storage.database import PROJECT_ROOT

MASON_CCN = "501336"
DOWNLOAD_DIR = PROJECT_ROOT / "data" / "hcris"
KNOWN_HOSPITALS = PROJECT_ROOT / "config" / "known_hospitals.csv"
CMS_URL = "https://downloads.cms.gov/Files/hcris/HOSP10FY{year}.ZIP"
CMS_PAGE = (
    "https://www.cms.gov/data-research/statistics-trends-and-reports/"
    "cost-reports/hospital-2552-2010-form"
)
SOURCE_LABEL = "CMS HCRIS public use file"


def default_years(today: date | None = None, count: int = 4) -> list[int]:
    """The most recent fiscal year files that are likely to exist."""
    last = (today or date.today()).year - 1
    return list(range(last - count + 1, last + 1))


# ----------------------------------------------------------------------
# Download
# ----------------------------------------------------------------------
def hcris_url(year: int) -> str:
    return CMS_URL.format(year=year)


def download_year(year: int, dest_dir: Path = DOWNLOAD_DIR,
                  progress: Progress | None = None, force: bool = False) -> Path:
    """Download HOSP10FY<year>.ZIP from CMS (or reuse the saved copy)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / f"HOSP10FY{year}.ZIP"
    if target.exists() and not force:
        if progress:
            progress(f"Using the saved copy of {target.name}.")
        return target
    url = hcris_url(year)
    if progress:
        progress(f"Downloading {url} (about 100 MB, this can take a few minutes)...")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    partial = target.with_suffix(".part")
    try:
        with urllib.request.urlopen(request, timeout=120) as response, \
                open(partial, "wb") as out:
            shutil.copyfileobj(response, out, length=1024 * 1024)
    except urllib.error.HTTPError as err:
        partial.unlink(missing_ok=True)
        if err.code == 404:
            raise FileNotFoundError(
                f"CMS has no file for fiscal year {year} yet ({url})."
            ) from err
        raise
    partial.replace(target)
    return target


# ----------------------------------------------------------------------
# Hospitals
# ----------------------------------------------------------------------
def ensure_hospital(db: Database, ccn: str, hospital_id: str | None = None) -> str:
    """The hospital_id for a CCN, registering the hospital if it is new."""
    ccn = normalize_ccn(ccn)
    existing = db.find_hospital_by_ccn(ccn)
    if existing:
        return existing
    known = pd.read_csv(KNOWN_HOSPITALS, dtype=str)
    match = known[known["ccn"] == ccn]
    if not match.empty:
        row = match.iloc[0]
        hospital_id = hospital_id or row["hospital_id"]
        db.add_hospital(hospital_id, row["name"], ccn, row["state"], row["hospital_type"])
    else:
        hospital_id = hospital_id or f"CCN-{ccn}"
        db.add_hospital(hospital_id, f"Hospital CCN {ccn}", ccn)
    return hospital_id


# ----------------------------------------------------------------------
# Saving
# ----------------------------------------------------------------------
@dataclass
class SaveResult:
    report_id: str
    fiscal_year_end: date
    status: str
    cells: int
    outcome: str  # "saved", "saved as new version", "already loaded"


def _same_report(existing: dict, report: ParsedReport) -> bool:
    def as_date(value):
        return None if value is None or pd.isna(value) else pd.Timestamp(value).date()

    return (existing.get("status_code") == report.status_code
            and as_date(existing.get("processed_date")) == report.processed_date)


def save_report(db: Database, hospital_id: str, report: ParsedReport) -> SaveResult:
    """Store one parsed report. Never overwrites a report already stored.

    If CMS has re-released the same report (new status or processing
    date), it is stored next to the old one as a new version.
    """
    base_id = f"HCRIS-{report.rpt_rec_num}"
    report_id, version = base_id, 1
    while (existing := db.get_cost_report(hospital_id, report_id)) is not None:
        if _same_report(existing, report):
            return SaveResult(report_id, report.fiscal_year_end, report.status, 0,
                              "already loaded")
        version += 1
        report_id = f"{base_id}-v{version}"

    source = f"{SOURCE_LABEL}: {report.source_file}, RPT_REC_NUM {report.rpt_rec_num}"
    db.add_cost_report(
        hospital_id, report_id, report.fiscal_year_begin, report.fiscal_year_end,
        status=report.status, source=source, version=version, ccn=report.ccn,
        status_code=report.status_code, processed_date=report.processed_date,
        npr_date=report.npr_date, source_file=report.source_file,
    )
    cells = report.cells.assign(report_id=report_id)
    count = db.add_cells(hospital_id, cells, source=source)
    db.log_import(
        hospital_id, report.source_file, count,
        message=(f"{report.status} cost report for FY ending "
                 f"{report.fiscal_year_end:%m/%d/%Y} (RPT_REC_NUM {report.rpt_rec_num})"),
    )
    outcome = "saved" if version == 1 else "saved as new version"
    return SaveResult(report_id, report.fiscal_year_end, report.status, count, outcome)


def save_reports(db: Database, ccn: str, reports: list[ParsedReport],
                 hospital_id: str | None = None) -> list[SaveResult]:
    db.initialize()
    wrong = [r for r in reports if r.ccn != normalize_ccn(ccn)]
    if wrong:
        raise ValueError("Some reports belong to a different CCN; nothing was saved.")
    hospital_id = ensure_hospital(db, ccn, hospital_id)
    return [save_report(db, hospital_id, r) for r in reports]


def import_files(db: Database, files: HcrisFiles, ccn: str,
                 hospital_id: str | None = None,
                 progress: Progress | None = None) -> list[SaveResult]:
    reports = parse_hcris(files, ccn, progress)
    if not reports:
        return []
    return save_reports(db, ccn, reports, hospital_id)


# ----------------------------------------------------------------------
# Command line
# ----------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ccn", default=MASON_CCN,
                        help=f"CMS Certification Number (default {MASON_CCN}, Mason Health)")
    parser.add_argument("--hospital-id", default=None,
                        help="hospital_id to store under (default: from config/known_hospitals.csv)")
    parser.add_argument("--years", nargs="*", type=int, default=None,
                        help="CMS fiscal year files to download (default: last 4)")
    parser.add_argument("--file", action="append", default=[],
                        help="An HCRIS ZIP you already downloaded (can repeat)")
    parser.add_argument("--db", default=None, help="Database file path")
    args = parser.parse_args()

    db = Database(args.db)
    db.initialize()
    paths = [Path(f) for f in args.file]
    if not paths:
        for year in args.years or default_years():
            try:
                paths.append(download_year(year, progress=print))
            except FileNotFoundError as err:
                print(err)
            except (urllib.error.URLError, OSError) as err:
                print(f"Could not download fiscal year {year}: {err}")
                print(f"You can download it by hand from {CMS_PAGE}, put the ZIP in "
                      f"{DOWNLOAD_DIR}, and run this again with --file.")

    total = 0
    for path in paths:
        results = import_files(db, open_zip(path), args.ccn, args.hospital_id, print)
        if not results:
            print(f"{path.name}: no cost reports for CCN {args.ccn}.")
        for r in results:
            total += r.cells
            print(f"{path.name}: FY ending {r.fiscal_year_end:%m/%d/%Y}, {r.status}, "
                  f"{r.cells:,} cells, {r.outcome} ({r.report_id})")
    print(f"Done. {total:,} new cells saved to {db.path}")


if __name__ == "__main__":
    main()
