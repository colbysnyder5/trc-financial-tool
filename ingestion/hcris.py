"""Read CMS HCRIS public cost report files for one hospital.

CMS publishes every hospital's Medicare cost report (form CMS-2552-10) as
three linked CSV files per fiscal year, usually zipped together as
``HOSP10FY<year>.ZIP``:

* ``..._RPT.CSV``: one row per cost report (which hospital, which period,
  status). Its key is ``RPT_REC_NUM``.
* ``..._NMRC.CSV``: every numeric cell: report number, worksheet code,
  line, column, value.
* ``..._ALPHA.CSV`` (also called ALPHNMRC): every text cell, same layout.

The files have no header row and cover every US hospital, so this module
streams through them and keeps only the rows for the requested CMS
Certification Number (CCN). Nothing here touches the database; saving is
done by ``ingestion.import_hcris`` through ``storage``.
"""

from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import BinaryIO, Callable, Iterable

import pandas as pd

RPT_COLUMNS = [
    "RPT_REC_NUM", "PRVDR_CTRL_TYPE_CD", "PRVDR_NUM", "NPI", "RPT_STUS_CD",
    "FY_BGN_DT", "FY_END_DT", "PROC_DT", "INITL_RPT_SW", "LAST_RPT_SW",
    "TRNSMTL_NUM", "FI_NUM", "ADR_VNDR_CD", "FI_CREAT_DT", "UTIL_CD",
    "NPR_DT", "SPEC_IND", "FI_RCPT_DT",
]

# RPT_STUS_CD values, per the CMS HCRIS documentation.
STATUS_NAMES = {
    "1": "As submitted",
    "2": "Settled without audit",
    "3": "Settled with audit",
    "4": "Reopened",
    "5": "Amended",
}
SETTLED_CODES = {"2", "3"}

Progress = Callable[[str], None]


class HcrisFormatError(ValueError):
    """The files do not look like CMS HCRIS cost report files."""


@dataclass
class HcrisFiles:
    """The three HCRIS files, as openable binary streams."""

    rpt: Callable[[], BinaryIO]
    nmrc: Callable[[], BinaryIO]
    alpha: Callable[[], BinaryIO] | None
    name: str


@dataclass
class ParsedReport:
    """One hospital cost report pulled out of the HCRIS files."""

    rpt_rec_num: str
    ccn: str
    status_code: str
    fiscal_year_begin: date
    fiscal_year_end: date
    processed_date: date | None
    npr_date: date | None
    source_file: str
    cells: pd.DataFrame = field(repr=False, default_factory=pd.DataFrame)

    @property
    def status(self) -> str:
        return STATUS_NAMES.get(self.status_code, f"Status code {self.status_code}")

    @property
    def is_settled(self) -> bool:
        return self.status_code in SETTLED_CODES


# ----------------------------------------------------------------------
# Opening files
# ----------------------------------------------------------------------
def file_kind(name: str) -> str | None:
    upper = Path(name).name.upper()
    if not upper.endswith(".CSV"):
        return None
    if upper.endswith("_RPT.CSV"):
        return "rpt"
    if upper.endswith("_NMRC.CSV"):
        return "nmrc"
    if upper.endswith("_ALPHA.CSV") or upper.endswith("_ALPHNMRC.CSV"):
        return "alpha"
    return None


def open_zip(path: str | Path | BinaryIO, name: str | None = None) -> HcrisFiles:
    """Find the RPT, NMRC and ALPHA files inside an HCRIS ZIP."""
    zf = zipfile.ZipFile(path)
    members: dict[str, str] = {}
    for member in zf.namelist():
        kind = file_kind(member)
        if kind and kind not in members:
            members[kind] = member
    missing = [k.upper() for k in ("rpt", "nmrc") if k not in members]
    if missing:
        raise HcrisFormatError(
            f"This ZIP does not contain the HCRIS {' and '.join(missing)} file(s). "
            "Expected files ending in _RPT.CSV, _NMRC.CSV and _ALPHA.CSV."
        )
    label = name or (Path(path).name if isinstance(path, (str, Path)) else "uploaded ZIP")
    return HcrisFiles(
        rpt=lambda: zf.open(members["rpt"]),
        nmrc=lambda: zf.open(members["nmrc"]),
        alpha=(lambda: zf.open(members["alpha"])) if "alpha" in members else None,
        name=label,
    )


def open_csvs(rpt: bytes, nmrc: bytes, alpha: bytes | None, name: str) -> HcrisFiles:
    """Wrap three CSV files that were uploaded separately."""
    return HcrisFiles(
        rpt=lambda: io.BytesIO(rpt),
        nmrc=lambda: io.BytesIO(nmrc),
        alpha=(lambda: io.BytesIO(alpha)) if alpha is not None else None,
        name=name,
    )


# ----------------------------------------------------------------------
# Parsing
# ----------------------------------------------------------------------
def _parse_date(text: str) -> date | None:
    text = (text or "").strip()
    if not text:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y%m%d", "%m/%d/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise HcrisFormatError(f"Unrecognized date in RPT file: {text!r}")


def normalize_ccn(ccn: str) -> str:
    ccn = str(ccn).strip().upper()
    return ccn.zfill(6) if ccn.isdigit() else ccn


def _code(text: str) -> str:
    """Line and column numbers are 5-character text: keep leading zeros."""
    text = text.strip().strip('"')
    return text.zfill(5) if text.isdigit() else text


def read_reports(files: HcrisFiles, ccn: str) -> list[dict]:
    """Rows of the RPT file for one CCN, as dictionaries."""
    ccn = normalize_ccn(ccn)
    found = []
    with files.rpt() as raw:
        reader = csv.reader(io.TextIOWrapper(raw, encoding="latin-1", newline=""))
        for i, row in enumerate(reader):
            if not row:
                continue
            if i == 0 and not row[0].strip().strip('"').isdigit():
                continue  # header row, if CMS ever adds one
            if len(row) < 7:
                raise HcrisFormatError(
                    f"The RPT file has {len(row)} columns; HCRIS RPT files have 18."
                )
            record = dict(zip(RPT_COLUMNS, (v.strip() for v in row)))
            if normalize_ccn(record["PRVDR_NUM"]) == ccn:
                found.append(record)
    return found


def _stream_rows(open_file: Callable[[], BinaryIO], rec_nums: Iterable[str],
                 progress: Progress | None, label: str) -> list[list[str]]:
    """Rows whose first field is one of rec_nums. Fast prefix test first."""
    prefixes = tuple(
        p for n in rec_nums for p in (f"{n},".encode(), f'"{n}",'.encode())
    )
    rows: list[list[str]] = []
    with open_file() as raw:
        for count, line in enumerate(raw, start=1):
            if progress and count % 2_000_000 == 0:
                progress(f"Scanned {count:,} {label} rows...")
            if line.startswith(prefixes):
                rows.append(next(csv.reader([line.decode("latin-1")])))
    return rows


def read_cells(files: HcrisFiles, rec_nums: list[str],
               progress: Progress | None = None) -> dict[str, pd.DataFrame]:
    """Every numeric and text cell for the given report numbers."""
    numeric = _stream_rows(files.nmrc, rec_nums, progress, "numeric")
    text = _stream_rows(files.alpha, rec_nums, progress, "text") if files.alpha else []

    def frame(rows: list[list[str]], value_col: str) -> pd.DataFrame:
        records = [
            (r[0].strip().strip('"'), r[1].strip().strip('"').upper(), _code(r[2]),
             _code(r[3]), ",".join(r[4:]).strip())
            for r in rows if len(r) >= 5
        ]
        return pd.DataFrame(records, columns=["rpt_rec_num", "worksheet_code",
                                              "line_code", "column_code", value_col])

    num = frame(numeric, "value_numeric")
    num["value_numeric"] = pd.to_numeric(num["value_numeric"], errors="raise")
    txt = frame(text, "value_text")
    keys = ["rpt_rec_num", "worksheet_code", "line_code", "column_code"]
    # A coordinate is normally numeric or text, not both; merging keeps
    # both values on one row if CMS ever reports both.
    cells = num.merge(txt, on=keys, how="outer")
    cells["value_text"] = cells["value_text"].astype(object).where(
        cells["value_text"].notna(), None)
    return {n: g.drop(columns="rpt_rec_num").reset_index(drop=True)
            for n, g in cells.groupby("rpt_rec_num")}


def parse_hcris(files: HcrisFiles, ccn: str,
                progress: Progress | None = None) -> list[ParsedReport]:
    """All cost reports for one CCN found in one set of HCRIS files."""
    if progress:
        progress(f"Looking for CCN {normalize_ccn(ccn)} in {files.name}...")
    records = read_reports(files, ccn)
    if not records:
        return []
    rec_nums = [r["RPT_REC_NUM"] for r in records]
    cells = read_cells(files, rec_nums, progress)
    reports = []
    for r in records:
        reports.append(ParsedReport(
            rpt_rec_num=r["RPT_REC_NUM"],
            ccn=normalize_ccn(r["PRVDR_NUM"]),
            status_code=r["RPT_STUS_CD"],
            fiscal_year_begin=_parse_date(r["FY_BGN_DT"]),
            fiscal_year_end=_parse_date(r["FY_END_DT"]),
            processed_date=_parse_date(r.get("PROC_DT", "")),
            npr_date=_parse_date(r.get("NPR_DT", "")),
            source_file=files.name,
            cells=cells.get(r["RPT_REC_NUM"], pd.DataFrame(
                columns=["worksheet_code", "line_code", "column_code",
                         "value_numeric", "value_text"])),
        ))
    return sorted(reports, key=lambda p: p.fiscal_year_end)
