"""Importing CMS HCRIS cost report files (using a tiny fictional file)."""

from datetime import date

import pytest

from conftest import FAKE_CCN, OTHER_CCN
from ingestion import import_hcris as imp
from ingestion.hcris import HcrisFormatError, open_zip, parse_hcris
from reporting import cost_report as cr


def test_parse_finds_only_the_requested_hospital(fake_hcris_zip):
    reports = parse_hcris(open_zip(fake_hcris_zip), FAKE_CCN)
    assert [r.rpt_rec_num for r in reports] == ["700003", "700001"]  # oldest first
    assert all(r.ccn == FAKE_CCN for r in reports)
    other = parse_hcris(open_zip(fake_hcris_zip), OTHER_CCN)
    assert [r.rpt_rec_num for r in other] == ["700002"]


def test_parse_reads_header_fields(fake_hcris_zip):
    latest = parse_hcris(open_zip(fake_hcris_zip), FAKE_CCN)[-1]
    assert latest.fiscal_year_begin == date(2023, 1, 1)
    assert latest.fiscal_year_end == date(2023, 12, 31)
    assert latest.status == "As submitted" and not latest.is_settled
    settled = parse_hcris(open_zip(fake_hcris_zip), FAKE_CCN)[0]
    assert settled.status == "Settled with audit" and settled.is_settled
    assert settled.npr_date == date(2024, 7, 10)


def test_parse_keeps_codes_as_text_and_reads_text_cells(fake_hcris_zip):
    cells = parse_hcris(open_zip(fake_hcris_zip), FAKE_CCN)[-1].cells
    assert set(cells["line_code"].str.len()) == {5}
    row = cells[(cells.worksheet_code == "S200001") & (cells.line_code == "00300")]
    assert row["value_text"].iloc[0] == "FICTIONAL TEST HOSPITAL"
    fte = cells[(cells.worksheet_code == "S300001") & (cells.column_code == "01000")]
    assert fte["value_numeric"].iloc[0] == pytest.approx(210.55)


def test_ccn_with_no_reports_returns_nothing(fake_hcris_zip):
    assert parse_hcris(open_zip(fake_hcris_zip), "123456") == []


def test_zip_without_hcris_files_is_rejected(tmp_path):
    import zipfile
    path = tmp_path / "wrong.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("notes.txt", "hello")
    with pytest.raises(HcrisFormatError):
        open_zip(path)


def test_import_saves_reports_cells_and_log(empty_db, fake_hcris_zip):
    results = imp.import_files(empty_db, open_zip(fake_hcris_zip), FAKE_CCN,
                               hospital_id="TEST")
    assert [r.outcome for r in results] == ["saved", "saved"]
    reports = empty_db.list_cost_reports("TEST")
    assert set(reports["report_id"]) == {"HCRIS-700001", "HCRIS-700003"}
    assert set(reports["ccn"]) == {FAKE_CCN}
    log = empty_db.get_import_log("TEST")
    assert log["rows_loaded"].sum() == len(empty_db.get_cells("TEST"))
    # The other hospital in the same file was not imported.
    assert empty_db.find_hospital_by_ccn(OTHER_CCN) is None


def test_reimport_never_overwrites(empty_db, fake_hcris_zip):
    imp.import_files(empty_db, open_zip(fake_hcris_zip), FAKE_CCN, hospital_id="TEST")
    before = len(empty_db.get_cells("TEST"))
    again = imp.import_files(empty_db, open_zip(fake_hcris_zip), FAKE_CCN)
    assert [r.outcome for r in again] == ["already loaded", "already loaded"]
    assert len(empty_db.get_cells("TEST")) == before


def test_rereleased_report_is_stored_as_new_version(empty_db, fake_hcris_zip):
    reports = parse_hcris(open_zip(fake_hcris_zip), FAKE_CCN)
    imp.save_reports(empty_db, FAKE_CCN, reports, hospital_id="TEST")
    settled = reports[-1]
    settled.status_code, settled.processed_date = "2", date(2025, 3, 1)
    result = imp.save_reports(empty_db, FAKE_CCN, [settled])[0]
    assert result.outcome == "saved as new version"
    assert result.report_id == "HCRIS-700001-v2"
    assert len(empty_db.list_cost_reports("TEST")) == 3


def test_mason_is_registered_from_known_hospitals(empty_db):
    hospital_id = imp.ensure_hospital(empty_db, "501336")
    assert hospital_id == "MASON"
    assert empty_db.get_hospital("MASON")["ccn"] == "501336"
    assert not empty_db.get_hospital("MASON")["is_sample"]
    assert imp.ensure_hospital(empty_db, "501336") == "MASON"  # no duplicate


def test_unknown_ccn_gets_a_generic_hospital(empty_db):
    assert imp.ensure_hospital(empty_db, "990009") == "CCN-990009"


def test_key_figures_trace_to_worksheet_line_column(empty_db, fake_hcris_zip):
    imp.import_files(empty_db, open_zip(fake_hcris_zip), FAKE_CCN, hospital_id="TEST")
    figures = cr.key_figures(empty_db, "TEST", "HCRIS-700001")
    assert cr.figure(figures, "net_patient_revenue") == 35_000_000
    assert cr.figure_source(figures, "net_patient_revenue") == (
        "Worksheet G-3, line 3, column 1 (HCRIS G300000)")
    assert cr.figure_text(figures, "hospital_name") == "FICTIONAL TEST HOSPITAL"


def test_checks_pass_on_consistent_data(empty_db, fake_hcris_zip):
    imp.import_files(empty_db, open_zip(fake_hcris_zip), FAKE_CCN, hospital_id="TEST")
    checks = cr.run_checks(empty_db.get_cells("TEST", report_id="HCRIS-700001"))
    results = dict(zip(checks["check"], checks["result"]))
    assert results["Net patient revenue = gross revenue - allowances"] == "Pass"
    assert results["Net income = total income - other expenses"] == "Pass"
    assert results["Worksheet A total expenses = salaries + other"] == "Pass"
    assert "Does not match" not in results.values()


def test_checks_catch_a_wrong_number(empty_db, fake_hcris_zip):
    imp.import_files(empty_db, open_zip(fake_hcris_zip), FAKE_CCN, hospital_id="TEST")
    cells = empty_db.get_cells("TEST", report_id="HCRIS-700001")
    mask = (cells.worksheet_code == "G300000") & (cells.line_code == "00300")
    cells.loc[mask, "value_numeric"] += 5
    checks = cr.run_checks(cells).set_index("check")
    assert checks.loc["Net patient revenue = gross revenue - allowances",
                      "result"] == "Does not match"


def test_worksheet_grid_uses_hospital_line_names(empty_db, fake_hcris_zip):
    imp.import_files(empty_db, open_zip(fake_hcris_zip), FAKE_CCN, hospital_id="TEST")
    cells = empty_db.get_cells("TEST", report_id="HCRIS-700001")
    grid = cr.worksheet_grid(cells, "A000000")
    row = grid[grid["Line"] == "5"].iloc[0]
    assert row["Description"] == "ADMINISTRATIVE & GENERAL"
    assert row["Col 7"] == 6_000_000
    centers = cr.cost_centers(cells)
    assert "200" not in centers["line_code"].map(cr.format_line).tolist()


@pytest.mark.parametrize("code,text", [("00300", "3"), ("00201", "2.01"),
                                        ("20000", "200"), ("00000", "0")])
def test_line_numbers_display_like_the_form(code, text):
    assert cr.format_line(code) == text


def test_default_years_are_recent():
    assert imp.default_years(date(2026, 12, 16)) == [2022, 2023, 2024, 2025]


def test_download_reuses_saved_file(tmp_path, monkeypatch):
    saved = tmp_path / "HOSP10FY2023.ZIP"
    saved.write_bytes(b"already here")
    monkeypatch.setattr(imp.urllib.request, "urlopen",
                        lambda *a, **k: pytest.fail("should not download"))
    assert imp.download_year(2023, dest_dir=tmp_path) == saved
