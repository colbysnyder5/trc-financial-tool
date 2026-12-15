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
