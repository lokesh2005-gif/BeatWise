"""Shared FastAPI dependencies and domain-friendly API exception."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Iterator

from fastapi import Request

from src.api.db import open_connection, utc_now


class ApiError(Exception):
    """Structured API error rendered as {"error": {"code": ..., "message": ...}}."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    conn = open_connection(request.app.state.db_path)
    try:
        yield conn
    finally:
        conn.close()


def get_clock() -> datetime:
    """Injectable UTC clock dependency (override in tests for deterministic durations)."""
    return utc_now()
