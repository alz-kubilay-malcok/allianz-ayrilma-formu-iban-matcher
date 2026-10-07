from fastapi import APIRouter, HTTPException

from iban_matcher.api.schemas import PredictRequest, PredictResponse
from iban_matcher.core.config import SERVICE_DEBUG
from iban_matcher.core.errors import ServiceError
from iban_matcher.core.logging import log
from iban_matcher.core.matcher import process_base64_file

router = APIRouter()


@router.post("/predict", response_model=PredictResponse)
async def predict(request: PredictRequest):
    log("info", request.reference_key, "incoming request")
    try:
        return await process_base64_file(
            request.file_base64,
            request.distance_threshold,
            request.debug,
            request.reference_key,
        )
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
        raise
    except Exception:
        if SERVICE_DEBUG:
            log("exception", request.reference_key, "unhandled error in /predict")
        else:
            log("error", request.reference_key, "unhandled error in /predict")
        raise HTTPException(status_code=500, detail="Internal server error") from None
