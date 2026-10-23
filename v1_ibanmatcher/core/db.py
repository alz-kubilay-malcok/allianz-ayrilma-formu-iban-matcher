"""PostgreSQL request & workflow logger for the IBAN matcher service."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any, Optional

import psycopg2
import psycopg2.extras

from core.config import DATABASE_URL

_lock = threading.Lock()
_conn: Optional[psycopg2.extensions.connection] = None


def _get_conn() -> psycopg2.extensions.connection:
    global _conn
    if _conn is None or _conn.closed:
        _conn = psycopg2.connect(DATABASE_URL)
        _conn.autocommit = True
    return _conn


# ---------------------------------------------------------------------------
# Service-level request log  (auto-logged by /predict, /extract-pages)
# ---------------------------------------------------------------------------

def _log_request_sync(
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
    try:
        with _lock:
            conn = _get_conn()
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO requests
                    (reference_key, endpoint, file_base64, file_size_bytes,
                     distance_threshold, debug, status, error_detail,
                     duration_ms, response_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    reference_key,
                    endpoint,
                    file_base64,
                    len(file_base64) if file_base64 else 0,
                    distance_threshold,
                    debug,
                    status,
                    error_detail,
                    duration_ms,
                    json.dumps(response) if response else None,
                ),
            )
            cur.close()
    except Exception:
        pass  # logging must never break the request path


async def log_request(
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
    await asyncio.to_thread(
        _log_request_sync,
        reference_key,
        endpoint,
        file_base64,
        distance_threshold,
        debug,
        status,
        error_detail,
        duration_ms,
        response,
    )


# ---------------------------------------------------------------------------
# Workflow-level event log  (pushed by n8n via POST /log)
# ---------------------------------------------------------------------------

def _log_workflow_event_sync(
    reference_key: str,
    form_type: Optional[str],
    step: str,
    status: str,
    detail: Optional[dict[str, Any]] = None,
    duration_ms: Optional[int] = None,
) -> None:
    try:
        with _lock:
            conn = _get_conn()
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO workflow_events
                    (reference_key, form_type, step, status, detail, duration_ms)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    reference_key,
                    form_type,
                    step,
                    status,
                    json.dumps(detail) if detail else None,
                    duration_ms,
                ),
            )
            cur.close()
    except Exception:
        pass


async def log_workflow_event(
    reference_key: str,
    form_type: Optional[str],
    step: str,
    status: str,
    detail: Optional[dict[str, Any]] = None,
    duration_ms: Optional[int] = None,
) -> None:
    await asyncio.to_thread(
        _log_workflow_event_sync,
        reference_key,
        form_type,
        step,
        status,
        detail,
        duration_ms,
    )


# ---------------------------------------------------------------------------
# Query helpers  (used by GET /logs)
# ---------------------------------------------------------------------------

def _query_requests_sync(
    reference_key: Optional[str] = None,
    limit: int = 50,
    include_file: bool = False,
) -> list[dict]:
    try:
        with _lock:
            conn = _get_conn()
            cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cols = (
                "id, ts, reference_key, endpoint, file_size_bytes, "
                "distance_threshold, debug, status, error_detail, "
                "duration_ms, response_json"
            )
            if include_file:
                cols += ", file_base64"
            if reference_key:
                cur.execute(
                    f"SELECT {cols} FROM requests WHERE reference_key = %s ORDER BY id DESC LIMIT %s",
                    (reference_key, limit),
                )
            else:
                cur.execute(
                    f"SELECT {cols} FROM requests ORDER BY id DESC LIMIT %s",
                    (limit,),
                )
            rows = cur.fetchall()
            cur.close()
            return [dict(r) for r in rows]
    except Exception as exc:
        return [{"error": str(exc)}]


def _query_workflow_events_sync(
    reference_key: Optional[str] = None,
    limit: int = 100,
) -> list[dict]:
    try:
        with _lock:
            conn = _get_conn()
            cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            if reference_key:
                cur.execute(
                    "SELECT * FROM workflow_events WHERE reference_key = %s ORDER BY id DESC LIMIT %s",
                    (reference_key, limit),
                )
            else:
                cur.execute(
                    "SELECT * FROM workflow_events ORDER BY id DESC LIMIT %s",
                    (limit,),
                )
            rows = cur.fetchall()
            cur.close()
            return [dict(r) for r in rows]
    except Exception as exc:
        return [{"error": str(exc)}]


async def query_requests(
    reference_key: Optional[str] = None,
    limit: int = 50,
    include_file: bool = False,
) -> list[dict]:
    return await asyncio.to_thread(_query_requests_sync, reference_key, limit, include_file)


async def query_workflow_events(
    reference_key: Optional[str] = None,
    limit: int = 100,
) -> list[dict]:
    return await asyncio.to_thread(_query_workflow_events_sync, reference_key, limit)


# ---------------------------------------------------------------------------
# RequestTimer  (context manager for service-level auto-logging)
# ---------------------------------------------------------------------------

class RequestTimer:
    """Measures duration and logs the request to PostgreSQL."""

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
        # Fire-and-forget: schedule the async log, don't block the response
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(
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
            )
        except RuntimeError:
            pass  # no running event loop
