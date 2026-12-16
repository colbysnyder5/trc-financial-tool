"""The "Import Medicare cost reports" section of Data Management.

Flow (roadmap section 1.3): choose files, preview what was found, then
save. Nothing is written to the database until "Save" is pressed, and a
report that is already stored is never overwritten.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from ingestion import import_hcris as imp
from ingestion.hcris import (
    HcrisFormatError,
    file_kind,
    normalize_ccn,
    open_csvs,
    open_zip,
    parse_hcris,
)
from storage import Database

PREVIEW_KEY = "hcris_preview"
RESULT_KEY = "hcris_last_save"


def _saved_zips() -> list[Path]:
    if not imp.DOWNLOAD_DIR.exists():
        return []
    return sorted(p for p in imp.DOWNLOAD_DIR.iterdir() if p.suffix.lower() == ".zip")


def _parse_all(sources, ccn: str) -> tuple[list, list[str]]:
    reports, notes = [], []
    with st.status("Reading cost report files...", expanded=True) as status:
        for files in sources:
            found = parse_hcris(files, ccn, progress=status.write)
            notes.append(f"{files.name}: {len(found)} report(s) for CCN {ccn}")
            reports.extend(found)
        status.update(label="Finished reading files", state="complete")
    return reports, notes


def import_section(db: Database) -> None:
    st.markdown("#### Import Medicare cost reports (public CMS data)")
    st.caption(
        "Uses the CMS Healthcare Cost Report Information System (HCRIS) public "
        "files for form CMS-2552-10. Public data only."
    )

    if RESULT_KEY in st.session_state:
        st.success(st.session_state[RESULT_KEY])

    ccn = normalize_ccn(st.text_input(
        "Hospital CCN (CMS Certification Number)", value=imp.MASON_CCN,
        help="501336 is Mason General Hospital & Family of Clinics (Mason Health).",
    ))
    method = st.radio(
        "Where should the files come from?",
        ["Download from CMS", "A ZIP already saved on this computer", "Upload files"],
        horizontal=True,
    )

    sources = []
    if method == "Download from CMS":
        years = st.multiselect(
            "CMS fiscal year files", list(range(2011, pd.Timestamp.today().year + 1)),
            default=imp.default_years(),
            help="Each file is about 100 MB and holds every US hospital's reports "
                 "for that year. Downloads are kept in data/hcris so each year is "
                 "only fetched once.",
        )
        if st.button("Download and preview", type="primary", disabled=not years):
            paths = []
            for year in years:
                try:
                    with st.spinner(f"Downloading fiscal year {year} from CMS..."):
                        paths.append(imp.download_year(year))
                except FileNotFoundError as err:
                    st.info(str(err))
                except Exception as err:  # network problems: explain the fallback
                    st.error(
                        f"Could not download fiscal year {year}: {err}. You can "
                        f"download HOSP10FY{year}.ZIP by hand from the "
                        f"[CMS cost report page]({imp.CMS_PAGE}), put it in the "
                        f"data/hcris folder, and choose \"A ZIP already saved\"."
                    )
            sources = [open_zip(p) for p in paths]
    elif method == "A ZIP already saved on this computer":
        zips = _saved_zips()
        if not zips:
            st.info(f"No ZIP files in {imp.DOWNLOAD_DIR} yet.")
        chosen = st.multiselect("Files in data/hcris", zips, format_func=lambda p: p.name)
        if st.button("Preview", type="primary", disabled=not chosen):
            sources = [open_zip(p) for p in chosen]
    else:
        uploads = st.file_uploader(
            "An HCRIS ZIP, or the RPT, NMRC and ALPHA CSV files",
            type=["zip", "csv"], accept_multiple_files=True,
        )
        if st.button("Preview", type="primary", disabled=not uploads):
            zips = [u for u in uploads if u.name.lower().endswith(".zip")]
            sources = [open_zip(u, name=u.name) for u in zips]
            csvs = {file_kind(u.name): u for u in uploads if u.name.lower().endswith(".csv")}
            if csvs:
                if not {"rpt", "nmrc"} <= set(csvs):
                    st.error("Please include both the _RPT.CSV and _NMRC.CSV files.")
                else:
                    sources.append(open_csvs(
                        csvs["rpt"].getvalue(), csvs["nmrc"].getvalue(),
                        csvs["alpha"].getvalue() if "alpha" in csvs else None,
                        name=csvs["rpt"].name,
                    ))

    if sources:
        try:
            reports, notes = _parse_all(sources, ccn)
        except HcrisFormatError as err:
            st.error(str(err))
        else:
            st.session_state[PREVIEW_KEY] = {"ccn": ccn, "reports": reports,
                                             "notes": notes}
            st.session_state.pop(RESULT_KEY, None)

    preview = st.session_state.get(PREVIEW_KEY)
    if not preview:
        return
    st.markdown("**Preview (nothing saved yet)**")
    for note in preview["notes"]:
        st.caption(note)
    reports = preview["reports"]
    if not reports:
        st.warning(f"No cost reports for CCN {preview['ccn']} in these files.")
        return
    st.dataframe(pd.DataFrame([{
        "Fiscal year begins": r.fiscal_year_begin,
        "Fiscal year ends": r.fiscal_year_end,
        "Status": r.status,
        "Processed by CMS": r.processed_date,
        "Report number (RPT_REC_NUM)": r.rpt_rec_num,
        "Cells": len(r.cells),
        "Worksheets": r.cells["worksheet_code"].nunique(),
        "File": r.source_file,
    } for r in reports]), hide_index=True)

    save, cancel = st.columns([1, 5])
    if save.button("Save to database", type="primary"):
        results = imp.save_reports(db, preview["ccn"], reports)
        saved = sum(r.outcome != "already loaded" for r in results)
        skipped = len(results) - saved
        cells = sum(r.cells for r in results)
        st.session_state[RESULT_KEY] = (
            f"Saved {saved} report(s), {cells:,} cells."
            + (f" {skipped} were already loaded and left unchanged." if skipped else "")
            + " Choose the hospital in the sidebar to view them."
        )
        del st.session_state[PREVIEW_KEY]
        st.rerun()
    if cancel.button("Discard preview"):
        del st.session_state[PREVIEW_KEY]
        st.rerun()
