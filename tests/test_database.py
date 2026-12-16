"""Checks on the database layer, especially hospital separation."""

import pandas as pd
import pytest

HOSPITAL_TABLES = ["hospitals", "cost_report_headers", "cost_report_cells", "import_log"]


def test_schema_creates_expected_tables(empty_db):
    assert set(HOSPITAL_TABLES) <= set(empty_db.table_names())


@pytest.mark.parametrize("table", HOSPITAL_TABLES)
def test_every_table_has_hospital_id(empty_db, table):
    assert "hospital_id" in empty_db.table_columns(table)


def test_initialize_is_safe_to_run_twice(sample_db):
    sample_db.initialize()
    assert len(sample_db.list_hospitals()) == 2


def test_queries_only_return_the_requested_hospital(sample_db):
    a = sample_db.get_cells("SAMPLE-A")
    b = sample_db.get_cells("SAMPLE-B")
    assert not a.empty and not b.empty
    assert set(a["report_id"]).isdisjoint(set(b["report_id"]))
    assert set(sample_db.list_cost_reports("SAMPLE-B")["report_id"]) == {"SB-2025"}
    assert (sample_db.get_import_log("SAMPLE-A")["source_file"] != "").all()


def test_cannot_read_another_hospitals_report_by_id(sample_db):
    # Asking for Hospital B's report while viewing Hospital A returns nothing.
    assert sample_db.get_cells("SAMPLE-A", report_id="SB-2025").empty


@pytest.mark.parametrize("bad_id", ["", "   ", None])
def test_hospital_id_is_required(sample_db, bad_id):
    with pytest.raises(ValueError):
        sample_db.get_cells(bad_id)


def test_add_cells_rejects_rows_for_another_hospital(sample_db):
    cells = sample_db.get_cells("SAMPLE-B")
    cells["hospital_id"] = "SAMPLE-B"
    with pytest.raises(ValueError, match="different hospital"):
        sample_db.add_cells("SAMPLE-A", cells, source="test")


def test_cells_need_a_matching_cost_report(empty_db):
    empty_db.add_hospital("H1", "Test Hospital")
    cells = pd.DataFrame([{
        "report_id": "NOPE", "worksheet_code": "A", "line_code": "00100",
        "column_code": "00100", "value_numeric": 1.0, "value_text": None,
    }])
    with pytest.raises(Exception):
        empty_db.add_cells("H1", cells, source="test")


def test_identifiers_keep_leading_zeros(sample_db):
    cells = sample_db.get_cells("SAMPLE-A", worksheet_code="A000000")
    assert cells["line_code"].str.startswith("0").all()
    assert cells["column_code"].str.len().eq(5).all()


def test_duplicate_cells_are_rejected(sample_db):
    existing = sample_db.get_cells("SAMPLE-A").head(1)
    with pytest.raises(Exception):
        sample_db.add_cells("SAMPLE-A", existing, source="duplicate")
