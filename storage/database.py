"""The single place that talks to DuckDB.

Every function that reads or writes hospital data takes a hospital_id
and filters on it. There is deliberately no function that returns
cost report data for "all hospitals" at once.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

import duckdb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "simulator.duckdb"
DICTIONARY_PATH = PROJECT_ROOT / "config" / "cost_report_dictionary.csv"


def default_db_path() -> Path:
    """The database file to use. Set TRC_DB_PATH to point somewhere else."""
    return Path(os.environ.get("TRC_DB_PATH", DEFAULT_DB_PATH))

CELL_COLUMNS = [
    "report_id",
    "worksheet_code",
    "line_code",
    "column_code",
    "value_numeric",
    "value_text",
]


class Database:
    """Small wrapper around a DuckDB file.

    A new connection is opened for each operation and closed right
    after, so the file is never held open between page loads.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_db_path()

    # ------------------------------------------------------------------
    # Connection and setup
    # ------------------------------------------------------------------
    @contextmanager
    def connect(self, read_only: bool = False) -> Iterator[duckdb.DuckDBPyConnection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect(str(self.path), read_only=read_only)
        try:
            yield con
        finally:
            con.close()

    def initialize(self) -> None:
        """Create (or upgrade) the tables and refresh the cost report dictionary."""
        with self.connect() as con:
            con.execute(SCHEMA_PATH.read_text())
            if DICTIONARY_PATH.exists():
                dictionary = pd.read_csv(DICTIONARY_PATH, dtype=str, keep_default_na=False)
                con.register("incoming_dictionary", dictionary)
                con.execute("DELETE FROM cost_report_dictionary")
                con.execute(
                    "INSERT INTO cost_report_dictionary BY NAME "
                    "SELECT * FROM incoming_dictionary"
                )

    def exists(self) -> bool:
        return self.path.exists()

    def table_names(self) -> list[str]:
        with self.connect() as con:
            rows = con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'main' ORDER BY table_name"
            ).fetchall()
        return [r[0] for r in rows]

    def table_columns(self, table: str) -> list[str]:
        with self.connect() as con:
            rows = con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = ? ORDER BY ordinal_position",
                [table],
            ).fetchall()
        return [r[0] for r in rows]

    # ------------------------------------------------------------------
    # Hospitals
    # ------------------------------------------------------------------
    def add_hospital(
        self,
        hospital_id: str,
        name: str,
        ccn: str | None = None,
        state: str | None = None,
        hospital_type: str | None = None,
        is_sample: bool = False,
    ) -> None:
        _require_id(hospital_id)
        with self.connect() as con:
            con.execute(
                "INSERT INTO hospitals "
                "(hospital_id, name, ccn, state, hospital_type, is_sample) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [hospital_id, name, ccn, state, hospital_type, is_sample],
            )

    def list_hospitals(self) -> pd.DataFrame:
        """Hospital names and IDs (used to pick which hospital to view)."""
        with self.connect() as con:
            return con.execute(
                "SELECT hospital_id, name, ccn, state, hospital_type, is_sample "
                "FROM hospitals ORDER BY name"
            ).df()

    def find_hospital_by_ccn(self, ccn: str) -> str | None:
        """The hospital_id registered for a CMS Certification Number, if any."""
        with self.connect() as con:
            row = con.execute(
                "SELECT hospital_id FROM hospitals WHERE ccn = ? ORDER BY hospital_id",
                [str(ccn)],
            ).fetchone()
        return None if row is None else row[0]

    def delete_hospital_data(self, hospital_id: str) -> None:
        """Remove one hospital and everything stored for it.

        Used to refresh the fictional sample hospitals. Only ever touches
        the hospital_id it is given.
        """
        _require_id(hospital_id)
        with self.connect() as con:
            for table in ["cost_report_cells", "import_log", "cost_report_headers",
                          "hospitals"]:
                con.execute(f"DELETE FROM {table} WHERE hospital_id = ?", [hospital_id])

    def get_hospital(self, hospital_id: str) -> dict | None:
        _require_id(hospital_id)
        with self.connect() as con:
            df = con.execute(
                "SELECT * FROM hospitals WHERE hospital_id = ?", [hospital_id]
            ).df()
        return None if df.empty else df.iloc[0].to_dict()

    # ------------------------------------------------------------------
    # Cost reports
    # ------------------------------------------------------------------
    def add_cost_report(
        self,
        hospital_id: str,
        report_id: str,
        fiscal_year_begin: date | str,
        fiscal_year_end: date | str,
        status: str,
        source: str,
        version: int = 1,
        ccn: str | None = None,
        status_code: str | None = None,
        processed_date: date | str | None = None,
        npr_date: date | str | None = None,
        source_file: str | None = None,
    ) -> None:
        _require_id(hospital_id)
        with self.connect() as con:
            con.execute(
                "INSERT INTO cost_report_headers "
                "(hospital_id, report_id, fiscal_year_begin, fiscal_year_end, "
                " status, version, source, ccn, status_code, processed_date, "
                " npr_date, source_file) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [hospital_id, report_id, fiscal_year_begin, fiscal_year_end,
                 status, version, source, ccn, status_code, processed_date,
                 npr_date, source_file],
            )

    def get_cost_report(self, hospital_id: str, report_id: str) -> dict | None:
        _require_id(hospital_id)
        with self.connect() as con:
            df = con.execute(
                "SELECT * FROM cost_report_headers "
                "WHERE hospital_id = ? AND report_id = ?",
                [hospital_id, report_id],
            ).df()
        return None if df.empty else df.iloc[0].to_dict()

    def list_cost_reports(self, hospital_id: str) -> pd.DataFrame:
        _require_id(hospital_id)
        with self.connect() as con:
            return con.execute(
                "SELECT report_id, fiscal_year_begin, fiscal_year_end, status, "
                "version, source, ccn, status_code, processed_date, npr_date, "
                "source_file FROM cost_report_headers "
                "WHERE hospital_id = ? ORDER BY fiscal_year_end DESC, version DESC",
                [hospital_id],
            ).df()

    def add_cells(self, hospital_id: str, cells: pd.DataFrame, source: str) -> int:
        """Store cost report cells for one hospital. Returns rows added."""
        _require_id(hospital_id)
        missing = [c for c in CELL_COLUMNS if c not in cells.columns]
        if missing:
            raise ValueError(f"Cell data is missing columns: {missing}")
        if "hospital_id" in cells.columns and (cells["hospital_id"] != hospital_id).any():
            raise ValueError("Cell data contains rows for a different hospital.")

        frame = cells[CELL_COLUMNS].copy()
        for col in ["report_id", "worksheet_code", "line_code", "column_code"]:
            frame[col] = frame[col].astype(str)
        frame.insert(0, "hospital_id", hospital_id)
        frame["source"] = source

        with self.connect() as con:
            con.register("incoming_cells", frame)
            con.execute(
                "INSERT INTO cost_report_cells "
                "(hospital_id, report_id, worksheet_code, line_code, column_code, "
                " value_numeric, value_text, source) "
                "SELECT hospital_id, report_id, worksheet_code, line_code, "
                "column_code, value_numeric, value_text, source FROM incoming_cells"
            )
        return len(frame)

    def get_cells(
        self,
        hospital_id: str,
        report_id: str | None = None,
        worksheet_code: str | None = None,
    ) -> pd.DataFrame:
        _require_id(hospital_id)
        sql = (
            "SELECT report_id, worksheet_code, line_code, column_code, "
            "value_numeric, value_text, source FROM cost_report_cells "
            "WHERE hospital_id = ?"
        )
        params: list = [hospital_id]
        if report_id is not None:
            sql += " AND report_id = ?"
            params.append(report_id)
        if worksheet_code is not None:
            sql += " AND worksheet_code = ?"
            params.append(worksheet_code)
        sql += " ORDER BY report_id, worksheet_code, line_code, column_code"
        with self.connect() as con:
            return con.execute(sql, params).df()

    # ------------------------------------------------------------------
    # Cost report dictionary (shared by all hospitals, not hospital data)
    # ------------------------------------------------------------------
    def get_dictionary(self) -> pd.DataFrame:
        with self.connect() as con:
            return con.execute(
                "SELECT * FROM cost_report_dictionary ORDER BY rowid"
            ).df()

    # ------------------------------------------------------------------
    # Import log
    # ------------------------------------------------------------------
    def log_import(
        self,
        hospital_id: str,
        source_file: str,
        rows_loaded: int,
        status: str = "success",
        message: str | None = None,
    ) -> None:
        _require_id(hospital_id)
        with self.connect() as con:
            con.execute(
                "INSERT INTO import_log "
                "(hospital_id, source_file, rows_loaded, status, message) "
                "VALUES (?, ?, ?, ?, ?)",
                [hospital_id, source_file, rows_loaded, status, message],
            )

    def get_import_log(self, hospital_id: str) -> pd.DataFrame:
        _require_id(hospital_id)
        with self.connect() as con:
            return con.execute(
                "SELECT import_id, source_file, rows_loaded, status, message, "
                "imported_at FROM import_log WHERE hospital_id = ? "
                "ORDER BY import_id",
                [hospital_id],
            ).df()


def _require_id(hospital_id: str) -> None:
    if not isinstance(hospital_id, str) or not hospital_id.strip():
        raise ValueError("A hospital_id is required for every database operation.")
