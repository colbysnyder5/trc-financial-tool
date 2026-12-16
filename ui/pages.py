"""One function per screen in the sidebar navigation.

Each screen receives the database and the selected hospital_id, and only
ever asks the database for that hospital's data. Every number shown names
the cost report worksheet, line and column it came from.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from reporting import cost_report as cr
from storage import Database
from ui import data_import

# The figures the dashboard leads with (ids from config/cost_report_dictionary.csv).
TREND_ITEMS = ["net_patient_revenue", "operating_expenses", "net_income"]


# ----------------------------------------------------------------------
# Formatting helpers
# ----------------------------------------------------------------------
def _money(value: float | None) -> str:
    if value is None:
        return "Not reported"
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.0f}"


def _number(value: float | None, decimals: int = 0) -> str:
    return "Not reported" if value is None else f"{value:,.{decimals}f}"


def _format_value(row) -> str:
    if row.data_type == "text":
        return row.value_text if isinstance(row.value_text, str) else "Not reported"
    value = None if pd.isna(row.value_numeric) else float(row.value_numeric)
    if row.data_type == "currency":
        return _money(value)
    if row.data_type == "ratio":
        return _number(value, 4)
    return _number(value, 2 if value is not None and not value.is_integer() else 0)


def _report_label(reports: pd.DataFrame, report_id: str) -> str:
    r = reports.set_index("report_id").loc[report_id]
    label = f"FY ending {pd.Timestamp(r['fiscal_year_end']):%b %d, %Y} ({r['status']})"
    return label + (f", version {r['version']}" if r["version"] > 1 else "")


def _pick_report(db: Database, hospital_id: str, key: str) -> str | None:
    reports = db.list_cost_reports(hospital_id)
    if reports.empty:
        st.info("No cost reports loaded for this hospital yet. "
                "Use Data Management to import them.")
        return None
    return st.selectbox(
        "Cost report year", reports["report_id"],
        format_func=lambda rid: _report_label(reports, rid),
        key=f"{key}_{hospital_id}",
    )


def _hospital_banner(db: Database, hospital_id: str) -> dict:
    hospital = db.get_hospital(hospital_id)
    st.subheader(hospital["name"])
    if hospital["is_sample"]:
        st.warning("This is a made-up sample hospital. The numbers are fictional.")
    else:
        st.caption(f"CCN {hospital['ccn']}. Public Medicare cost report data from "
                   "CMS (HCRIS). Every figure shows its worksheet, line and column.")
    return hospital


# ----------------------------------------------------------------------
# Dashboard
# ----------------------------------------------------------------------
def dashboard(db: Database, hospital_id: str) -> None:
    _hospital_banner(db, hospital_id)
    report_id = _pick_report(db, hospital_id, "dash_report")
    if report_id is None:
        return
    figures = cr.key_figures(db, hospital_id, report_id)
    f = lambda item: cr.figure(figures, item)  # noqa: E731
    src = lambda item: cr.figure_source(figures, item)  # noqa: E731

    revenue, expenses = f("net_patient_revenue"), f("operating_expenses")
    other_income, net_income = f("other_income_total"), f("net_income")
    margin = None if not revenue or expenses is None else (revenue - expenses) / revenue
    total_revenue = None if revenue is None else revenue + (other_income or 0.0)
    total_margin = (None if not total_revenue or net_income is None
                    else net_income / total_revenue)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Net patient revenue", _money(revenue), help=src("net_patient_revenue"))
    c2.metric("Operating expenses", _money(expenses), help=src("operating_expenses"))
    c3.metric("Patient service margin", "n/a" if margin is None else f"{margin:.1%}",
              help="Calculated: (net patient revenue - operating expenses) / net "
                   f"patient revenue, from {src('net_patient_revenue')} and "
                   f"{src('operating_expenses')}. Leaves out other income such as "
                   "tax levies, grants and 340B, which the cost report records "
                   "separately.")
    c4.metric("Net income", _money(net_income), help=src("net_income"))
    c5.metric("Total margin", "n/a" if total_margin is None else f"{total_margin:.1%}",
              help="Calculated: net income / (net patient revenue + total other "
                   f"income), from {src('net_income')}, {src('net_patient_revenue')} "
                   f"and {src('other_income_total')}.")

    days, medicare_days = f("inpatient_days_total"), f("inpatient_days_medicare")
    share = None if not days or medicare_days is None else medicare_days / days
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Beds", _number(f("beds")), help=src("beds"))
    c2.metric("Inpatient days", _number(days), help=src("inpatient_days_total"))
    c3.metric("Medicare share of days", "n/a" if share is None else f"{share:.0%}",
              help="Calculated: Medicare inpatient days / total inpatient days, from "
                   f"{src('inpatient_days_medicare')} and {src('inpatient_days_total')}")
    c4.metric("FTE employees", _number(f("fte_employees"), 1), help=src("fte_employees"))
    st.caption("Hover over the ? next to any figure to see where it comes from on "
               "the cost report.")

    left, right = st.columns(2)
    history = cr.trend(db, hospital_id, TREND_ITEMS).dropna(subset=["value"])
    if history["report_id"].nunique() > 1:
        fig = px.line(
            history.sort_values("fiscal_year_end"), x="fiscal_year_end", y="value",
            color="label", markers=True, hover_data={"source": True},
            labels={"fiscal_year_end": "Fiscal year end", "value": "Dollars",
                    "label": ""},
            title="Revenue, expenses and net income by year",
        )
        fig.update_layout(height=380, margin=dict(l=10, r=10, t=50, b=10),
                          legend=dict(orientation="h", y=-0.2))
        left.plotly_chart(fig, width="stretch")

    cells = db.get_cells(hospital_id, report_id=report_id)
    centers = cr.cost_centers(cells).nlargest(12, "value_numeric")
    if not centers.empty:
        fig = px.bar(
            centers.sort_values("value_numeric"), x="value_numeric", y="cost_center",
            orientation="h", hover_data={"source": True},
            labels={"value_numeric": "Net expenses for allocation ($)",
                    "cost_center": ""},
            title="Largest cost centers (Worksheet A, column 7)",
        )
        fig.update_layout(height=380, margin=dict(l=10, r=10, t=50, b=10))
        right.plotly_chart(fig, width="stretch")

    st.caption("These are values as reported on the cost report. No reimbursement "
               "calculations yet (that is Stage 2).")


# ----------------------------------------------------------------------
# Cost report viewer
# ----------------------------------------------------------------------
def cost_report_viewer(db: Database, hospital_id: str) -> None:
    _hospital_banner(db, hospital_id)
    report_id = _pick_report(db, hospital_id, "viewer_report")
    if report_id is None:
        return
    header = db.get_cost_report(hospital_id, report_id)
    st.caption(f"Source: {header['source']}")

    tabs = st.tabs(["Key figures", "Checks", "Worksheet browser", "Trend by year"])
    figures = cr.key_figures(db, hospital_id, report_id)
    cells = db.get_cells(hospital_id, report_id=report_id)

    with tabs[0]:
        st.write("Each figure with the exact place on the cost report it comes from.")
        for category, group in figures.groupby("category", sort=False):
            st.markdown(f"**{category}**")
            table = pd.DataFrame({
                "Figure": group["label"],
                "Value": [_format_value(r) for r in group.itertuples()],
                "Worksheet": group["worksheet_label"],
                "Line": group["line_code"].map(cr.format_line),
                "Column": group["column_code"].map(cr.format_column),
                "HCRIS code": group["worksheet_code"] + " / " + group["line_code"]
                              + " / " + group["column_code"],
            })
            st.dataframe(table, hide_index=True, width="stretch")
        with st.expander("Where the worksheet coordinates come from"):
            st.dataframe(
                figures[["label", "description", "source_reference", "verification"]]
                .rename(columns=str.capitalize),
                hide_index=True, width="stretch",
            )

    with tabs[1]:
        st.write("Totals recomputed from their parts, to confirm the import and the "
                 "coordinates are right. Differences up to $1 are allowed for rounding.")
        checks = cr.run_checks(cells)
        passed = (checks["result"] == "Pass").sum()
        failed = (checks["result"] == "Does not match").sum()
        (st.success if failed == 0 else st.error)(
            f"{passed} passed, {failed} do not match, "
            f"{len(checks) - passed - failed} not reported."
        )
        st.dataframe(checks.rename(columns=str.capitalize), hide_index=True,
                     width="stretch", column_config={
                         c: st.column_config.NumberColumn(format="dollar")
                         for c in ["Reported", "Recomputed", "Difference"]
                     })

    with tabs[2]:
        sheets = cr.worksheet_list(cells)
        code = st.selectbox(
            "Worksheet", sheets["worksheet_code"],
            format_func=lambda c: (
                lambda r: f"{r.worksheet_label} ({c}) {r.title}".strip()
            )(sheets.set_index("worksheet_code").loc[c]),
            key=f"viewer_ws_{hospital_id}",
        )
        st.caption(f"Every value as filed. Line and column numbers match the printed "
                   f"form; HCRIS worksheet code {code}.")
        st.dataframe(cr.worksheet_grid(cells, code), hide_index=True, width="stretch")

    with tabs[3]:
        items = figures.loc[figures["data_type"] != "text", "item_id"].tolist()
        history = cr.trend(db, hospital_id, items)
        if history.empty:
            st.info("No reports to compare.")
        else:
            history["year"] = pd.to_datetime(history["fiscal_year_end"]).dt.strftime(
                "FY %Y") + " " + history["report_id"]
            table = history.pivot_table(index=["label", "source"], columns="year",
                                        values="value", aggfunc="first", sort=False)
            st.dataframe(table, width="stretch")


# ----------------------------------------------------------------------
# Data management
# ----------------------------------------------------------------------
def data_management(db: Database, hospital_id: str) -> None:
    st.subheader("Data management")
    data_import.import_section(db)

    st.divider()
    hospital = db.get_hospital(hospital_id)
    st.write(f"Cost reports stored for **{hospital['name']}**:")
    st.dataframe(db.list_cost_reports(hospital_id), hide_index=True)
    st.write("Import history:")
    st.dataframe(db.get_import_log(hospital_id), hide_index=True)
    with st.expander("All stored cost report cells (one row per worksheet, line "
                     "and column)"):
        st.dataframe(db.get_cells(hospital_id), hide_index=True)


def _placeholder(title: str, stage: str, description: str):
    def render(db: Database, hospital_id: str) -> None:
        st.subheader(title)
        st.info(f"Planned for {stage}. {description}")

    return render


PAGES = {
    "Dashboard": dashboard,
    "Cost Report Viewer": cost_report_viewer,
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
