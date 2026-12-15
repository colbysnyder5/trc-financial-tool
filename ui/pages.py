"""One function per screen in the sidebar navigation.

Each screen receives the database and the selected hospital_id, and only
ever asks the database for that hospital's data.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from storage import Database

LABELS_PATH = Path(__file__).resolve().parent.parent / "config" / "sample_line_labels.csv"


def _labels() -> pd.DataFrame:
    return pd.read_csv(LABELS_PATH, dtype=str)


def _labelled_cells(db: Database, hospital_id: str, report_id: str) -> pd.DataFrame:
    cells = db.get_cells(hospital_id, report_id=report_id)
    return cells.merge(_labels(), on=["worksheet_code", "line_code", "column_code"],
                       how="left")


def _value(cells: pd.DataFrame, label: str) -> float | None:
    match = cells.loc[cells["label"] == label, "value_numeric"]
    return None if match.empty else float(match.iloc[0])


def _money(value: float | None) -> str:
    return "n/a" if value is None else f"${value:,.0f}"


def dashboard(db: Database, hospital_id: str) -> None:
    hospital = db.get_hospital(hospital_id)
    st.subheader(hospital["name"])
    if hospital["is_sample"]:
        st.warning("This is a made-up sample hospital. The numbers are fictional.")

    reports = db.list_cost_reports(hospital_id)
    if reports.empty:
        st.info("No cost reports loaded for this hospital yet.")
        return

    report_id = st.selectbox(
        "Cost report year",
        reports["report_id"],
        format_func=lambda rid: (
            f"FY ending {reports.set_index('report_id').loc[rid, 'fiscal_year_end']:%b %d, %Y}"
            f" ({reports.set_index('report_id').loc[rid, 'status']})"
        ),
    )
    cells = _labelled_cells(db, hospital_id, report_id)

    revenue = _value(cells, "Net patient revenue")
    expenses = _value(cells, "Total operating expenses")
    margin = None if not revenue or expenses is None else (revenue - expenses) / revenue

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Net patient revenue", _money(revenue))
    c2.metric("Operating expenses", _money(expenses))
    c3.metric("Operating margin", "n/a" if margin is None else f"{margin:.1%}")
    c4.metric("Inpatient days", f"{_value(cells, 'Inpatient days') or 0:,.0f}")

    expense_rows = cells[cells["worksheet_code"] == "A"].dropna(subset=["label"])
    if not expense_rows.empty:
        fig = px.bar(
            expense_rows.sort_values("value_numeric"),
            x="value_numeric",
            y="label",
            orientation="h",
            labels={"value_numeric": "Direct expense ($)", "label": ""},
            title="Direct expenses by cost center (sample)",
        )
        fig.update_layout(height=380, margin=dict(l=10, r=10, t=50, b=10))
        st.plotly_chart(fig, width="stretch")

    st.caption(
        "Stage 0 only displays stored values. No reimbursement calculations yet. "
        "Worksheet codes are illustrative, not verified CMS coordinates."
    )


def data_management(db: Database, hospital_id: str) -> None:
    st.subheader("Data management")
    st.write("Cost reports stored for this hospital:")
    st.dataframe(db.list_cost_reports(hospital_id), hide_index=True)

    st.write("Stored cost report cells (one row per worksheet, line and column):")
    st.dataframe(db.get_cells(hospital_id), hide_index=True)

    st.write("Import history:")
    st.dataframe(db.get_import_log(hospital_id), hide_index=True)
    st.info("Stage 1 adds uploading public CMS cost report (HCRIS) files here.")


def _placeholder(title: str, stage: str, description: str):
    def render(db: Database, hospital_id: str) -> None:
        st.subheader(title)
        st.info(f"Planned for {stage}. {description}")

    return render


PAGES = {
    "Dashboard": dashboard,
    "Data Management": data_management,
    "Reimbursement": _placeholder(
        "Reimbursement", "Stage 2",
        "Rebuilds Medicare cost allocation and reimbursement from cost report data."),
    "Assumptions": _placeholder(
        "Assumptions", "Stage 5",
        "Editable assumptions that scenarios use, kept separate from source data."),
    "Scenarios": _placeholder(
        "Scenarios", "Stage 5",
        "Build, save and compare what-if scenarios, such as a $1M expense cut."),
    "Financial Forecast": _placeholder(
        "Financial Forecast", "Stage 6",
        "Multiyear income statement, balance sheet and cash flow projections."),
}
