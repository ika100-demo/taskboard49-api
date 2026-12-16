"""Database access: connection handling and migrations."""

from .connection import Database, DatabaseUnavailable, get_database

__all__ = ["Database", "DatabaseUnavailable", "get_database"]
