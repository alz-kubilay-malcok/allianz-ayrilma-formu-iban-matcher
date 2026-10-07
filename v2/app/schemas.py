from pydantic import BaseModel, Field
from typing import Optional


class ScanQRRequest(BaseModel):
    file: Optional[str] = Field(
        default=None,
        description="Base64-encoded file (with or without data-URI prefix)",
    )
    base64_data: Optional[str] = Field(
        default=None,
        description="Alternative n8n-compatible input field for base64 payload",
    )


class ScanQRResponse(BaseModel):
    success: bool
    data: Optional[str] = None
    qr_prompt_text: str = ""
    error: Optional[str] = None
