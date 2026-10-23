"""SQLite request logger for the IBAN matcher service."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional

from iban_matcher.core.config import DB_PATH

_lock = threading.Lock()
_conn: Optional[sqlite3.Connection] = None


def _get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute(
            """
            CREATE TABLE IF NOT EXISTS requests (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                ts              TEXT    NOT NULL,
                reference_key   TEXT    NOT NULL DEFAULT '',
                endpoint        TEXT    NOT NULL,
                file_base64     TEXT,
                file_size_bytes INTEGER,
                distance_threshold INTEGER,
                debug           INTEGER,
                status          TEXT    NOT NULL,
                error_detail    TEXT,
                duration_ms     INTEGER,
                response_json   TEXT
            )
            """
        )
        _conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_requests_ref ON requests(reference_key)"
        )
        _conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_requests_ts ON requests(ts)"
        )
        _conn.commit()
    return _conn


def log_request(
    reference_key: str,
    endpoint: str,
    file_base64: str = "",
    distance_threshold: Optional[int] = None,
    debug: bool = False,
    status: str = "success",
    error_detail: Optional[str] = None,
    duration_ms: int = 0,
    response: Optional[dict[str, Any]] = None,
) -> None:
    """Insert a request log row. Safe to call from any thread."""
    try:
        with _lock:
            conn = _get_conn()
            conn.execute(
                """
                INSERT INTO requests
                    (ts, reference_key, endpoint, file_base64, file_size_bytes,
                     distance_threshold, debug, status, error_detail,
                     duration_ms, response_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now(timezone.utc).isoformat(),
                    reference_key,
                    endpoint,
                    file_base64,
                    len(file_base64) if file_base64 else 0,
                    distance_threshold,
                    int(debug),
                    status,
                    error_detail,
                    duration_ms,
                    json.dumps(response, ensure_ascii=False) if response else None,
                ),
            )
            conn.commit()
    except Exception:
        # Logging must never break the request path
        pass


class RequestTimer:
    """Context manager that measures duration and logs the request."""

    def __init__(
        self,
        reference_key: str,
        endpoint: str,
        file_base64: str = "",
        distance_threshold: Optional[int] = None,
        debug: bool = False,
    ):
        self.reference_key = reference_key
        self.endpoint = endpoint
        self.file_base64 = file_base64
        self.distance_threshold = distance_threshold
        self.debug = debug
        self.status = "success"
        self.error_detail: Optional[str] = None
        self.response: Optional[dict[str, Any]] = None
        self._start = 0.0

    def __enter__(self) -> "RequestTimer":
        self._start = time.monotonic()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        duration_ms = int((time.monotonic() - self._start) * 1000)
        if exc_type is not None:
            self.status = "error"
            self.error_detail = str(exc_val)
        log_request(
            reference_key=self.reference_key,
            endpoint=self.endpoint,
            file_base64=self.file_base64,
            distance_threshold=self.distance_threshold,
            debug=self.debug,
            status=self.status,
            error_detail=self.error_detail,
            duration_ms=duration_ms,
            response=self.response,
        )
