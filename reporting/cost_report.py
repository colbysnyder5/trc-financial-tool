"""Turn stored cost report cells into labeled, traceable figures.

Every figure produced here keeps the worksheet, line and column it came
from, so the screens can always show "where did this number come from".
Nothing here does reimbursement math; that starts in Stage 2.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from storage import Database
from storage.database import PROJECT_ROOT

WORKSHEETS_PATH = PROJECT_ROOT / "config" / "hcris_worksheets.csv"
# HCRIS stores the description of each line (for example the cost center
# name on Worksheet A) as text in column 00000 of that line.
LABEL_COLUMN = "00000"
# Values are reported in whole dollars; allow for that rounding.
TOLERANCE = 1.0


def format_line(line_code: str) -> str:
    """'00300' -> '3', '00201' -> '2.01' (as printed on the form)."""
    if not (isinstance(line_code, str) and line_code.isdigit() and len(line_code) == 5):
        return str(line_code)
    whole, sub = int(line_code[:3]), line_code[3:]
    return f"{whole}" if sub == "00" else f"{whole}.{sub}"


format_column = format_line


def worksheet_names() -> pd.DataFrame:
    return pd.read_csv(WORKSHEETS_PATH, dtype=str)


def worksheet_label(code: str) -> str:
    names = worksheet_names().set_index("worksheet_code")["worksheet_label"]
    return names.get(code, code)


def describe_source(worksheet_label: str, line_code: str, column_code: str,
                    worksheet_code: str | None = None) -> str:
    text = (f"Worksheet {worksheet_label}, line {format_line(line_code)}, "
            f"column {format_column(column_code)}")
    return text + (f" (HCRIS {worksheet_code})" if worksheet_code else "")


# ----------------------------------------------------------------------
# Key figures from the dictionary
# ----------------------------------------------------------------------
def key_figures(db: Database, hospital_id: str, report_id: str) -> pd.DataFrame:
    """Dictionary items with this report's value next to each one."""
    dictionary = db.get_dictionary()
    cells = db.get_cells(hospital_id, report_id=report_id)
    merged = dictionary.merge(
        cells[["worksheet_code", "line_code", "column_code", "value_numeric",
               "value_text"]],
        on=["worksheet_code", "line_code", "column_code"], how="left",
    )
    merged["source"] = [
        describe_source(r.worksheet_label, r.line_code, r.column_code, r.worksheet_code)
        for r in merged.itertuples()
    ]
    return merged


def figure(figures: pd.DataFrame, item_id: str) -> float | None:
    row = figures.loc[figures["item_id"] == item_id]
    if row.empty or pd.isna(row["value_numeric"].iloc[0]):
        return None
    return float(row["value_numeric"].iloc[0])


def figure_text(figures: pd.DataFrame, item_id: str) -> str | None:
    row = figures.loc[figures["item_id"] == item_id]
    if row.empty or row["value_text"].iloc[0] is None or pd.isna(row["value_text"].iloc[0]):
        return None
    return str(row["value_text"].iloc[0])


def figure_source(figures: pd.DataFrame, item_id: str) -> str:
    row = figures.loc[figures["item_id"] == item_id]
    return "" if row.empty else row["source"].iloc[0]


def trend(db: Database, hospital_id: str, item_ids: list[str]) -> pd.DataFrame:
    """Selected dictionary items across every stored report for a hospital."""
    reports = db.list_cost_reports(hospital_id)
    rows = []
    for r in reports.itertuples():
        figures = key_figures(db, hospital_id, r.report_id)
        for item in item_ids:
            rows.append({
                "report_id": r.report_id,
                "fiscal_year_end": r.fiscal_year_end,
                "status": r.status,
                "item_id": item,
                "label": figures.loc[figures.item_id == item, "label"].iloc[0],
                "value": figure(figures, item),
                "source": figure_source(figures, item),
            })
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------
# Worksheet browser
# ----------------------------------------------------------------------
def worksheet_list(cells: pd.DataFrame) -> pd.DataFrame:
    """Worksheets present in a report, with friendly names where known."""
    codes = pd.DataFrame({"worksheet_code": sorted(cells["worksheet_code"].unique())})
    named = codes.merge(worksheet_names(), on="worksheet_code", how="left")
    named["worksheet_label"] = named["worksheet_label"].fillna(named["worksheet_code"])
    named["title"] = named["title"].fillna("")
    named["cells"] = named["worksheet_code"].map(cells["worksheet_code"].value_counts())
    return named


def worksheet_grid(cells: pd.DataFrame, worksheet_code: str) -> pd.DataFrame:
    """One worksheet laid out like the form: lines down, columns across."""
    ws = cells[cells["worksheet_code"] == worksheet_code]
    labels = (ws[ws["column_code"] == LABEL_COLUMN]
              .set_index("line_code")["value_text"])
    data = ws[ws["column_code"] != LABEL_COLUMN].copy()
    data["value"] = data["value_numeric"].astype(object).where(
        data["value_numeric"].notna(), data["value_text"])
    if data.empty:
        return pd.DataFrame()
    grid = data.pivot(index="line_code", columns="column_code", values="value")
    grid = grid.sort_index().sort_index(axis=1)
    grid.columns = [f"Col {format_column(c)}" for c in grid.columns]
    grid.insert(0, "Description", [labels.get(l, "") for l in grid.index])
    grid.insert(0, "Line", [format_line(l) for l in grid.index])
    return grid.reset_index(drop=True)


def line_labels(cells: pd.DataFrame, worksheet_code: str) -> pd.Series:
    ws = cells[(cells["worksheet_code"] == worksheet_code)
               & (cells["column_code"] == LABEL_COLUMN)]
    return ws.set_index("line_code")["value_text"]


def cost_centers(cells: pd.DataFrame, column_code: str = "00700") -> pd.DataFrame:
    """Worksheet A cost centers (net expenses for allocation by default).

    Leaves out the subtotal and total lines (118 and 200 and above).
    """
    a = cells[(cells["worksheet_code"] == "A000000")
              & (cells["column_code"] == column_code)
              & cells["value_numeric"].notna()].copy()
    a = a[a["line_code"] < "11800"]
    labels = line_labels(cells, "A000000")
    a["cost_center"] = [
        labels.get(l) or f"Line {format_line(l)}" for l in a["line_code"]
    ]
    a["source"] = [describe_source("A", l, column_code, "A000000") for l in a["line_code"]]
    return a[["line_code", "cost_center", "value_numeric", "source"]]


# ----------------------------------------------------------------------
# Reconciliation checks (roadmap section 1.6)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Check:
    name: str
    worksheet_code: str
    worksheet_label: str
    total: tuple[str, str]               # (line, column) of the reported total
    parts: tuple[tuple[str, str, int], ...]  # (line, column, +1 or -1)


CHECKS = [
    Check("Net patient revenue = gross revenue - allowances", "G300000", "G-3",
          ("00300", "00100"), (("00100", "00100", 1), ("00200", "00100", -1))),
    Check("Net income from patients = net patient revenue - operating expenses",
          "G300000", "G-3", ("00500", "00100"),
          (("00300", "00100", 1), ("00400", "00100", -1))),
    Check("Total income = net income from patients + other income", "G300000", "G-3",
          ("02600", "00100"), (("00500", "00100", 1), ("02500", "00100", 1))),
    Check("Net income = total income - other expenses", "G300000", "G-3",
          ("02900", "00100"), (("02600", "00100", 1), ("02800", "00100", -1))),
    Check("Total patient revenue = inpatient + outpatient", "G200000", "G-2",
          ("02800", "00300"), (("02800", "00100", 1), ("02800", "00200", 1))),
    Check("Worksheet A total expenses = salaries + other", "A000000", "A",
          ("20000", "00300"), (("20000", "00100", 1), ("20000", "00200", 1))),
    Check("Balance sheet balances (general fund): assets = liabilities + fund balances",
          "G000000", "G", ("03600", "00100"), (("06000", "00100", 1),)),
]


def run_checks(cells: pd.DataFrame) -> pd.DataFrame:
    """Recompute reported totals from their parts.

    HCRIS leaves out cells whose value is zero, so a missing part counts
    as zero. A check is "not reported" when its total is missing.
    """
    values = cells.set_index(["worksheet_code", "line_code", "column_code"])["value_numeric"]

    def get(ws: str, line: str, col: str) -> float | None:
        v = values.get((ws, line, col))
        return None if v is None or pd.isna(v) else float(v)

    rows = []
    for c in CHECKS:
        reported = get(c.worksheet_code, *c.total)
        parts = [get(c.worksheet_code, l, col) for l, col, _ in c.parts]
        if reported is None and all(p is None for p in parts):
            result, computed, diff = "Not reported", None, None
        else:
            computed = sum((p or 0.0) * sign for p, (_, _, sign) in zip(parts, c.parts))
            diff = (reported or 0.0) - computed
            result = "Pass" if abs(diff) <= TOLERANCE else "Does not match"
        formula = " ".join(
            f"{'+' if sign > 0 else '-'} L{format_line(l)} C{format_column(col)}"
            for l, col, sign in c.parts
        ).lstrip("+ ")
        rows.append({
            "check": c.name,
            "result": result,
            "reported": reported,
            "recomputed": computed,
            "difference": diff,
            "where": (f"Worksheet {c.worksheet_label}: L{format_line(c.total[0])} "
                      f"C{format_column(c.total[1])} = {formula}"),
        })
    return pd.DataFrame(rows)
