"""Checks that the made-up sample data loads and is internally consistent."""

from ingestion.load_sample_data import ensure_sample_data


def test_sample_data_loads(sample_db):
    hospitals = sample_db.list_hospitals()
    assert set(hospitals["hospital_id"]) == {"SAMPLE-A", "SAMPLE-B"}
    assert hospitals["is_sample"].all()
    assert len(sample_db.list_cost_reports("SAMPLE-A")) == 2


def test_sample_hospitals_are_clearly_fictional(sample_db):
    hospitals = sample_db.list_hospitals()
    assert hospitals["name"].str.contains("fictional").all()
    assert hospitals["ccn"].str.startswith("FAKE").all()


def test_every_load_is_logged(sample_db):
    for hospital_id in ["SAMPLE-A", "SAMPLE-B"]:
        log = sample_db.get_import_log(hospital_id)
        cells = sample_db.get_cells(hospital_id)
        assert log["rows_loaded"].sum() == len(cells)


def test_net_revenue_equals_gross_minus_allowances(sample_db):
    for hospital_id in ["SAMPLE-A", "SAMPLE-B"]:
        cells = sample_db.get_cells(hospital_id, worksheet_code="G300000")
        for _, report in cells.groupby("report_id"):
            v = report[report.column_code == "00100"].set_index("line_code")["value_numeric"]
            assert v["00100"] - v["00200"] == v["00300"]


def test_ensure_sample_data_does_not_duplicate(sample_db):
    before = len(sample_db.get_cells("SAMPLE-A"))
    ensure_sample_data(sample_db)
    assert len(sample_db.get_cells("SAMPLE-A")) == before


def test_stage0_database_is_upgraded_in_place(tmp_path):
    """A database created by Stage 0 keeps working after the upgrade."""
    from pathlib import Path

    import pandas as pd

    from storage import Database

    db = Database(tmp_path / "old.duckdb")
    old_schema = (Path(__file__).parent / "stage0_schema.sql").read_text()
    with db.connect() as con:
        con.execute(old_schema)
    db.add_hospital("SAMPLE-A", "Sample Valley Hospital (fictional)", "FAKE01",
                    is_sample=True)
    with db.connect() as con:
        con.execute("INSERT INTO cost_report_headers (hospital_id, report_id, "
                    "fiscal_year_begin, fiscal_year_end, status, source) VALUES "
                    "('SAMPLE-A', 'SA-2024', '2024-01-01', '2024-12-31', 'settled', 'old')")
    db.add_cells("SAMPLE-A", pd.DataFrame([{
        "report_id": "SA-2024", "worksheet_code": "G-3", "line_code": "00300",
        "column_code": "00100", "value_numeric": 1.0, "value_text": None}]), "old")

    ensure_sample_data(db)

    assert "status_code" in db.table_columns("cost_report_headers")
    assert not db.get_dictionary().empty
    codes = db.get_cells("SAMPLE-A")["worksheet_code"]
    assert (codes.str.len() == 7).all()
    assert set(db.list_hospitals()["hospital_id"]) == {"SAMPLE-A", "SAMPLE-B"}
