import sqlite3
from typing import Optional

from fastapi import FastAPI, Query

from iban_matcher.api.routers.pdf import router as pdf_router
from iban_matcher.api.routers.predict import router as predict_router
from iban_matcher.core.config import DB_PATH

app = FastAPI(
    title="IBAN Matcher API",
    description="Extracts and compares two IBANs from document images.",
)

app.include_router(predict_router)
app.include_router(pdf_router, prefix="/pdf")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/logs")
def get_logs(
    reference_key: Optional[str] = Query(default=None),
    limit: int = Query(default=50, le=500),
    include_file: bool = Query(default=False),
):
    """Query request logs from SQLite. Set include_file=true to get base64 data."""
    try:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        cols = "id, ts, reference_key, endpoint, file_size_bytes, distance_threshold, debug, status, error_detail, duration_ms, response_json"
        if include_file:
            cols += ", file_base64"
        if reference_key:
            rows = conn.execute(
                f"SELECT {cols} FROM requests WHERE reference_key = ? ORDER BY id DESC LIMIT ?",
                (reference_key, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {cols} FROM requests ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception as exc:
        return {"error": str(exc)}
