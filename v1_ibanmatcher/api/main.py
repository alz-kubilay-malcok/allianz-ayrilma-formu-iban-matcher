from typing import Optional

from fastapi import FastAPI, Query

from api.routers.pdf import router as pdf_router
from api.routers.predict import router as predict_router
from api.schemas import WorkflowLogRequest
from core.db import log_workflow_event, query_requests, query_workflow_events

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
async def get_logs(
    reference_key: Optional[str] = Query(default=None),
    limit: int = Query(default=50, le=500),
    include_file: bool = Query(default=False),
):
    """Query service-level request logs. Set include_file=true to get base64 data."""
    return await query_requests(reference_key, limit, include_file)


@app.get("/logs/workflow")
async def get_workflow_logs(
    reference_key: Optional[str] = Query(default=None),
    limit: int = Query(default=100, le=500),
):
    """Query workflow-level event logs pushed by n8n."""
    return await query_workflow_events(reference_key, limit)


@app.post("/log")
async def log_event(body: WorkflowLogRequest):
    """Push a workflow event from n8n. Fire-and-forget, always returns 200."""
    await log_workflow_event(
        reference_key=body.reference_key,
        form_type=body.form_type,
        step=body.step,
        status=body.status,
        detail=body.detail,
        duration_ms=body.duration_ms,
    )
    return {"status": "ok"}
