from fastapi import APIRouter, HTTPException

from iban_matcher.api.schemas import ExtractPagesRequest, ExtractPagesResponse
from iban_matcher.core.config import SERVICE_DEBUG
from iban_matcher.core.db import RequestTimer
from iban_matcher.core.errors import ServiceError
from iban_matcher.core.files import decode_file_data
from iban_matcher.core.logging import log
from iban_matcher.core.pdf import extracted_pdf_data_url

router = APIRouter()


@router.post("/extract-pages", response_model=ExtractPagesResponse)
async def extract_pages(request: ExtractPagesRequest):
    reference_key = request.reference_key or "-"
    log("info", reference_key, "incoming extract-pages request")
    timer = RequestTimer(
        reference_key=reference_key,
        endpoint="/pdf/extract-pages",
        file_base64=request.file,
    )
    timer.__enter__()
    try:
        decoded = decode_file_data(request.file)
        if decoded.file_kind != "pdf":
            raise ServiceError(400, f"PDF required for extract-pages, got {decoded.mime_type}")
        result = extracted_pdf_data_url(decoded.file_bytes, request.page_range)
        log(
            "info",
            reference_key,
            "extracted pages page_range=%s page_count=%s source_page_count=%s",
            result["page_range"],
            result["page_count"],
            result["source_page_count"],
        )
        timer.response = result
        return result
    except ServiceError as exc:
        if SERVICE_DEBUG:
            log(
                "exception",
                reference_key,
                "extract-pages failed status=%s detail=%s",
                exc.status_code,
                exc.detail,
            )
        else:
            log("error", reference_key, "extract-pages failed status=%s", exc.status_code)
        timer.status = "error"
        timer.error_detail = f"{exc.status_code}: {exc.detail}"
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except Exception:
        if SERVICE_DEBUG:
            log("exception", reference_key, "unhandled error in /pdf/extract-pages")
        else:
            log("error", reference_key, "unhandled error in /pdf/extract-pages")
        timer.status = "error"
        timer.error_detail = "Internal server error"
        raise HTTPException(status_code=500, detail="Internal server error") from None
    finally:
        timer.__exit__(None, None, None)
