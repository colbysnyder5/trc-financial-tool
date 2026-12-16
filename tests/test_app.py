"""Smoke test: the Streamlit app starts and every page renders without errors."""

import pytest
from streamlit.testing.v1 import AppTest

from ui.pages import PAGES


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("TRC_DB_PATH", str(tmp_path / "app.duckdb"))
    return AppTest.from_file("../app.py", default_timeout=30)


def test_app_starts_on_dashboard(app):
    app.run()
    assert not app.exception
    assert app.title[0].value == "Rural Hospital Financial Simulator"
    assert any("fictional" in w.value for w in app.warning)


@pytest.mark.parametrize("page", list(PAGES))
def test_each_page_renders(app, page):
    app.run()
    app.sidebar.radio(key="page").set_value(page).run()
    assert not app.exception


def test_switching_hospital(app):
    app.run()
    app.sidebar.selectbox(key="hospital_id").set_value("SAMPLE-B").run()
    assert not app.exception
    assert app.subheader[0].value.startswith("Sample Ridge")


@pytest.fixture
def app_with_import(tmp_path, monkeypatch, fake_hcris_zip):
    from ingestion import import_hcris as imp
    from ingestion.hcris import open_zip
    from storage import Database

    path = tmp_path / "app.duckdb"
    db = Database(path)
    db.initialize()
    imp.import_files(db, open_zip(fake_hcris_zip), "990001", hospital_id="TEST")
    monkeypatch.setenv("TRC_DB_PATH", str(path))
    return AppTest.from_file("../app.py", default_timeout=30)


def test_imported_hospital_is_listed_first(app_with_import):
    app_with_import.run()
    assert not app_with_import.exception
    assert app_with_import.sidebar.selectbox(key="hospital_id").value == "TEST"
    assert not any("fictional" in w.value for w in app_with_import.warning)


@pytest.mark.parametrize("page", ["Dashboard", "Cost Report Viewer", "Data Management"])
def test_pages_render_imported_reports(app_with_import, page):
    app_with_import.run()
    app_with_import.sidebar.radio(key="page").set_value(page).run()
    assert not app_with_import.exception


def test_viewer_checks_pass_for_imported_report(app_with_import):
    app_with_import.run()
    app_with_import.sidebar.radio(key="page").set_value("Cost Report Viewer").run()
    assert any("0 do not match" in s.value for s in app_with_import.success)
