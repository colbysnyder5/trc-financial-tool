"""Database access layer.

All reads and writes to the database go through this package. No other
part of the app should import duckdb directly. Keeping it in one place
means a future switch to another database only touches this package.
"""

from storage.database import DEFAULT_DB_PATH, Database, default_db_path

__all__ = ["Database", "DEFAULT_DB_PATH", "default_db_path"]
