from typing import Optional

from pydantic import BaseModel, Field


class PredictRequest(BaseModel):
    file_base64: str
    distance_threshold: int = 2
    debug: bool = False
    reference_key: str = ""


class PredictOutput(BaseModel):
    iban_match: Optional[bool] = None
    iban1_ai: Optional[str] = None
    iban2_ai: Optional[str] = None
    iban1: Optional[str] = None


class PredictResponse(BaseModel):
    output: dict


class ExtractPagesRequest(BaseModel):
    file: str
    page_range: Optional[str] = Field(default=None)
    reference_key: Optional[str] = None


class ExtractPagesResponse(BaseModel):
    file: str
    page_count: int
    source_page_count: int
    page_range: str


class WorkflowLogRequest(BaseModel):
    reference_key: str
    form_type: Optional[str] = None
    step: str
    status: str = "info"
    detail: Optional[dict] = None
    duration_ms: Optional[int] = None
