import pytest

from ingestion.load_sample_data import load_sample_data
from storage import Database


@pytest.fixture
def empty_db(tmp_path):
    db = Database(tmp_path / "test.duckdb")
    db.initialize()
    return db


@pytest.fixture
def sample_db(empty_db):
    load_sample_data(empty_db)
    return empty_db
