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
        cells = sample_db.get_cells(hospital_id, worksheet_code="G-3")
        for _, report in cells.groupby("report_id"):
            v = report.set_index("line_code")["value_numeric"]
            assert v["00100"] - v["00200"] == v["00300"]


def test_ensure_sample_data_does_not_duplicate(sample_db):
    before = len(sample_db.get_cells("SAMPLE-A"))
    ensure_sample_data(sample_db)
    assert len(sample_db.get_cells("SAMPLE-A")) == before
