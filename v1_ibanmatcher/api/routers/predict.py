from fastapi import APIRouter, HTTPException

from iban_matcher.api.schemas import PredictRequest, PredictResponse
from iban_matcher.core.config import SERVICE_DEBUG
from iban_matcher.core.db import RequestTimer
from iban_matcher.core.errors import ServiceError
from iban_matcher.core.logging import log
from iban_matcher.core.matcher import process_base64_file

router = APIRouter()


@router.post("/predict", response_model=PredictResponse)
async def predict(request: PredictRequest):
    log("info", request.reference_key, "incoming request")
    timer = RequestTimer(
        reference_key=request.reference_key,
        endpoint="/predict",
        file_base64=request.file_base64,
        distance_threshold=request.distance_threshold,
        debug=request.debug,
    )
    timer.__enter__()
    try:
        result = await process_base64_file(
            request.file_base64,
            request.distance_threshold,
            request.debug,
            request.reference_key,
        )
        timer.response = result
        return result
    except ServiceError as exc:
        if SERVICE_DEBUG:
            log(
                "exception",
                request.reference_key,
                "request failed with ServiceError status=%s detail=%s",
                exc.status_code,
                exc.detail,
            )
        else:
            log("error", request.reference_key, "request failed status=%s", exc.status_code)
        timer.status = "error"
        timer.error_detail = f"{exc.status_code}: {exc.detail}"
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except HTTPException as exc:
        if SERVICE_DEBUG:
            log(
                "exception",
                request.reference_key,
                "request failed with HTTPException status=%s detail=%s",
                exc.status_code,
                exc.detail,
            )
        else:
            log("error", request.reference_key, "request failed status=%s", exc.status_code)
        timer.status = "error"
        timer.error_detail = str(exc.detail)
        raise
    except Exception:
        if SERVICE_DEBUG:
            log("exception", request.reference_key, "unhandled error in /predict")
        else:
            log("error", request.reference_key, "unhandled error in /predict")
        timer.status = "error"
        timer.error_detail = "Internal server error"
        raise HTTPException(status_code=500, detail="Internal server error") from None
    finally:
        timer.__exit__(None, None, None)
