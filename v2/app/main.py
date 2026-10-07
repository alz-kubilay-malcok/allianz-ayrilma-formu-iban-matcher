import io
import logging
import time
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from PIL import Image, UnidentifiedImageError

from app.config import LOG_LEVEL, PDF_RENDER_DPIS
from app.pdf_utils import pdf_to_images
from app.reader import read_qr_fast, read_qr_from_image
from app.schemas import ScanQRRequest, ScanQRResponse
from app.utils import decode_base64_input, is_pdf

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="QR Reader Service",
    description="Decode QR codes from base64-encoded PDF or image files.",
    version="1.0.0",
)


def _scan_bytes(raw_bytes: bytes) -> Optional[str]:
    if is_pdf(raw_bytes):
        for dpi in PDF_RENDER_DPIS:
            images = pdf_to_images(raw_bytes, dpi=dpi)
            for page_idx, image in enumerate(images):
                logger.debug("PDF page %d/%d @ %s dpi", page_idx + 1, len(images), dpi)
                result = read_qr_fast(image)
                if result:
                    logger.debug("QR found on PDF page %d/%d @ %s dpi", page_idx + 1, len(images), dpi)
                    return result
        return None

    image = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    return read_qr_from_image(image)


@app.post("/scan-qr", response_model=ScanQRResponse)
async def scan_qr(payload: ScanQRRequest):
    t0 = time.perf_counter()
    input_b64 = payload.base64_data or payload.file
    if not input_b64:
        logger.warning("Rejected request: missing file/base64_data payload")
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "data": None,
                "qr_prompt_text": "",
                "error": "Missing file/base64_data payload",
            },
        )

    try:
        raw_bytes = decode_base64_input(input_b64)
    except ValueError:
        logger.warning("Rejected request: invalid base64 input")
        return JSONResponse(
            status_code=400,
            content={"success": False, "data": None, "qr_prompt_text": "", "error": "Invalid base64 input"},
        )

    if not raw_bytes:
        logger.warning("Rejected request: empty file payload")
        return JSONResponse(
            status_code=400,
            content={"success": False, "data": None, "qr_prompt_text": "", "error": "Empty file payload"},
        )

    file_type = "pdf" if is_pdf(raw_bytes) else "image"

    try:
        result = _scan_bytes(raw_bytes)
    except UnidentifiedImageError:
        logger.warning("Rejected request: unsupported/corrupt file format (%d bytes)", len(raw_bytes))
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "data": None,
                "qr_prompt_text": "",
                "error": "Unsupported or corrupt file format",
            },
        )
    except Exception:
        logger.exception("Unexpected error while scanning QR code (%s, %d bytes)", file_type, len(raw_bytes))
        return JSONResponse(
            status_code=500,
            content={"success": False, "data": None, "qr_prompt_text": "", "error": "Internal server error"},
        )

    elapsed = time.perf_counter() - t0

    if result is None:
        logger.info("scan-qr result=NOT_FOUND type=%s size=%dB time=%.2fs", file_type, len(raw_bytes), elapsed)
        return JSONResponse(
            status_code=200,
            content={"success": False, "data": None, "qr_prompt_text": "", "error": "QR code could not be read"},
        )

    logger.info("scan-qr result=OK type=%s size=%dB time=%.2fs", file_type, len(raw_bytes), elapsed)
    return ScanQRResponse(success=True, data=result, qr_prompt_text=result)


@app.get("/health")
def health():
    return {"status": "ok"}
