# main.py
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import base64
import binascii
import os
import asyncio
import uvicorn
import logging
import importlib
from urllib import request as urllib_request
from urllib.error import HTTPError, URLError
from openai import AsyncOpenAI
import json
import re
from helpers import (
    check_iban_legitimacy,
    clean_iban_candidate,
    find_pages_with_text,
    fix_ocr_errors,
    levenshtein_distance,
    remove_base64_images,
    send_ai_req_async,
)
from prompts import (
    SYSTEM_PROMPT,
    PROMPT,
    KURUMSAL_PROMPT,
    iban_SCHEMA,
    kurumsal_iban_SCHEMA,
)
import time
 
# Initialize FastAPI app
app = FastAPI(title="IBAN Matcher API", description="Extracts and compares two IBANs from document images.")
logger = logging.getLogger('uvicorn.error')


def _is_true_env(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _log(level: str, reference_key: str, message: str, *args, **kwargs) -> None:
    ref = reference_key if reference_key else "-"
    prefix = f"[ref={ref}] "
    log_fn = getattr(logger, level, logger.info)
    log_fn(prefix + message, *args, **kwargs)


# Configuration (use env vars in production)
API_BASE_URL = os.getenv("API_BASE_URL", "http://10.70.6.60:8000/v1")
API_KEY = os.getenv("API_KEY", "")
MODEL_NAME = os.getenv("MODEL_NAME", "allianz-vision")
OCR_SERVICE_URL = os.getenv("OCR_SERVICE_URL", "http://10.70.6.60:8002/api/v1/extract/text")
SERVICE_DEBUG = _is_true_env(os.getenv("SERVICE_DEBUG", "false"))
PDF_RENDER_DPI = int(os.getenv("PDF_RENDER_DPI", "300"))
PDF_RENDER_JPEG_QUALITY = int(os.getenv("PDF_RENDER_JPEG_QUALITY", "92"))

if SERVICE_DEBUG:
    logger.setLevel(logging.DEBUG)
    _log("debug", None, "SERVICE_DEBUG is enabled. Detailed error logging is active.")

client = AsyncOpenAI(base_url=API_BASE_URL, api_key=API_KEY)
 
# Input model
class RequestBody(BaseModel):
    file_base64: str
    distance_threshold: int
    debug: bool
    reference_key: str


def _extract_base64_payload(file_data: str) -> str:
    if file_data.startswith("data:") and "," in file_data:
        _, payload = file_data.split(",", 1)
        return payload.strip()
    return file_data.strip()


def _normalize_base64_payload(payload: str) -> str:
    normalized = re.sub(r"\s+", "", payload)
    normalized = normalized.replace("-", "+").replace("_", "/")
    padding = (-len(normalized)) % 4
    if padding:
        normalized += "=" * padding
    return normalized


def _decode_base64_or_400(payload: str) -> bytes:
    normalized = _normalize_base64_payload(payload)
    try:
        return base64.b64decode(normalized, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="Invalid base64 string")


def validate_base64_payload(file_data: str) -> None:
    payload = _extract_base64_payload(file_data)
    _decode_base64_or_400(payload)

def _save_data_url_image(data_url: str, page_index: int) -> str:
    output_dir = os.getenv("DEBUG_IMAGE_SAVE_DIR", "debug_pages")
    os.makedirs(output_dir, exist_ok=True)
    image_b64 = data_url.split(",", 1)[1] if data_url.startswith("data:") and "," in data_url else data_url
    output_path = os.path.join(output_dir, f"vlm_page_{page_index}.png")
    with open(output_path, "wb") as f:
        f.write(base64.b64decode(image_b64))
    return output_path


def decode_file_data(file_data: str):
    if file_data.startswith("data:") and "," in file_data:
        header, payload = file_data.split(",", 1)
        mime_type = header.split(";", 1)[0].replace("data:", "").strip().lower()
    else:
        payload = _extract_base64_payload(file_data)
        mime_type = ""

    normalized_payload = _normalize_base64_payload(payload)
    file_bytes = _decode_base64_or_400(normalized_payload)

    if not mime_type:
        if file_bytes[:4] == b"%PDF":
            mime_type = "application/pdf"
        elif file_bytes[:8] == b"\x89PNG\r\n\x1a\n":
            mime_type = "image/png"
        elif file_bytes[:3] == b"\xff\xd8\xff":
            mime_type = "image/jpeg"
        else:
            mime_type = "application/octet-stream"

    return normalized_payload, file_bytes, mime_type


def _to_data_url(payload: str, mime_type: str) -> str:
    safe_mime = mime_type or "application/octet-stream"
    return f"data:{safe_mime};base64,{payload}"


def _pdf_to_page_data_urls(file_bytes: bytes):
    try:
        pdf2image = importlib.import_module("pdf2image")
        convert_from_bytes = getattr(pdf2image, "convert_from_bytes")
    except Exception:
        raise HTTPException(status_code=500, detail="PDF to image conversion dependency missing: pdf2image")

    try:
        images = convert_from_bytes(file_bytes, dpi=PDF_RENDER_DPI)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF to image conversion failed: {str(e)}")

    page_data_urls = []
    for img in images:
        import io

        if img.mode != "RGB":
            img = img.convert("RGB")
        buffer = io.BytesIO()
        img.save(buffer, format="JPEG", quality=PDF_RENDER_JPEG_QUALITY, optimize=True)
        page_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
        page_data_urls.append(f"data:image/jpeg;base64,{page_b64}")

    return page_data_urls


async def build_vlm_page_images(file_bytes: bytes, mime_type: str, payload: str):
    if "pdf" in mime_type:
        return await asyncio.to_thread(_pdf_to_page_data_urls, file_bytes)
    if "image" in mime_type:
        return [_to_data_url(payload, mime_type)]
    return []


def _extract_markdown_chunks(obj):
    chunks = []
    if obj is None:
        return chunks

    if isinstance(obj, str):
        text = remove_base64_images(obj).strip()
        if text:
            chunks.append(text)
        return chunks

    if isinstance(obj, list):
        for item in obj:
            chunks.extend(_extract_markdown_chunks(item))
        return chunks

    if isinstance(obj, dict):
        preferred_keys = [
            "md_content",
            "markdown",
            "markdown_file",
            "md",
            "text",
            "content",
            "result",
            "data",
            "pages",
            "results",
        ]
        for key in preferred_keys:
            if key in obj:
                chunks.extend(_extract_markdown_chunks(obj[key]))
        return chunks

    return chunks


def _call_ocr_service_sync(file_data: str, reference_key: str):
    body = json.dumps({"file": file_data, "ocr_tool": "lighton"}).encode("utf-8")
    req = urllib_request.Request(
        OCR_SERVICE_URL,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )

    try:
        with urllib_request.urlopen(req, timeout=120) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
        _log("exception", reference_key, "OCR service HTTP error")
        raise HTTPException(status_code=502, detail=f"OCR service HTTP error: {e.code} - {detail[:500]}")
    except URLError as e:
        _log("exception", reference_key, "OCR service unavailable")
        raise HTTPException(status_code=502, detail=f"OCR service unavailable: {str(e.reason)}")
    except json.JSONDecodeError:
        _log("exception", reference_key, "OCR service returned non-JSON response")
        raise HTTPException(status_code=502, detail="OCR service returned non-JSON response")
    except Exception as e:
        _log("exception", reference_key, "OCR service call failed")
        raise HTTPException(status_code=502, detail=f"OCR service call failed: {str(e)}")


async def call_ocr_service(file_data: str, reference_key: str):
    return await asyncio.to_thread(_call_ocr_service_sync, file_data, reference_key)

async def extract_markdown_and_page_images(file_data: str, file_bytes: bytes, mime_type: str, payload: str, reference_key: str):
    vlm_page_images = await build_vlm_page_images(file_bytes, mime_type, payload)

    # For PDFs, call OCR page-by-page to preserve page numbering.
    if "pdf" in mime_type and vlm_page_images:
        md_total_content = []
        for page_idx, page_image_data_url in enumerate(vlm_page_images):
            page_ocr_response = await call_ocr_service(page_image_data_url, reference_key)
            page_chunks = _extract_markdown_chunks(page_ocr_response)
            page_markdown = "\n".join([chunk for chunk in page_chunks if chunk]).strip()
            md_total_content.append(page_markdown)
            if SERVICE_DEBUG:
                _log("debug", reference_key, "OCR page %s extracted (chars=%s)", page_idx, len(page_markdown))
        return md_total_content, vlm_page_images

    # Non-PDFs (or PDF fallback): single OCR call.
    ocr_response = await call_ocr_service(file_data, reference_key)
    md_total_content = _extract_markdown_chunks(ocr_response)
    return md_total_content, vlm_page_images
 
# Main processing function
async def process_base64_file(file_data: str, distance_threshold: int, debug: bool, reference_key: str) -> dict:
    ts = time.time()
    validate_base64_payload(file_data)
    payload, file_bytes, mime_type = decode_file_data(file_data)

    _log("info", reference_key, "reading file with OCR service")
    md_total_content, vlm_page_images = await extract_markdown_and_page_images(
        file_data=file_data,
        file_bytes=file_bytes,
        mime_type=mime_type,
        payload=payload,
        reference_key=reference_key,
    )
    if not md_total_content:
        raise HTTPException(status_code=500, detail="OCR parsing failed: markdown content not found")

    _log("info", reference_key, "read file succeeded, took %.2f seconds", time.time()-ts)

    # Find relevant pages
    _log("info", reference_key, "extracting relevant pages")
    t_er = time.time()
    iban_pages = find_pages_with_text(md_total_content, keywords=["IBAN", "paparacard", "Banka Bilgileriniz"])
    if iban_pages:
        iban_texts = [(iban_page, md_total_content[iban_page]) for iban_page in sorted(iban_pages)]

        katilimci_section = [(i, re.search(r'(KAT.L.MC..*?)(?=..VEREN\sBANKA\sB.LG.LER.)', iban_text, flags=re.DOTALL | re.IGNORECASE)) for (i, iban_text) in iban_texts]
        katilimci_section = [x for x in katilimci_section if x[1] is not None]
        _log("info", reference_key, "relevant pages found=%s katilimci_sections=%s (%.2fs)", len(iban_pages), len(katilimci_section), time.time()-t_er)


        digital_ibans = []
        boxed_ibans = []

        iban_page_index = iban_pages[0]
        is_kurumsal = False

        if katilimci_section:
            is_kurumsal = True
            t_ir = time.time()
            iban_page_index = katilimci_section[0][0]
            katilimci_section_text = (katilimci_section[0][1].group(1).strip())
            iban_candidates = re.findall(r'([A-Z]{2}\d{2}(?:[ \t\r\n]*[\d\w])+)', katilimci_section_text)
            for cand in iban_candidates:
                cleaned = clean_iban_candidate(cand)
                if check_iban_legitimacy(cleaned):
                    digital_ibans.append(cleaned)
            _log("info", reference_key, "katilimci regex extracted digital_ibans=%s page_index=%s (%.2fs)", len(digital_ibans), iban_page_index, time.time()-t_ir)

        if not is_kurumsal:
            t_ei = time.time()
            first_iban_section = [(i, re.search(r'^.*?papar[ao]?', iban_text, flags=re.DOTALL | re.IGNORECASE)) for i, iban_text in iban_texts]
            first_iban_section = [x for x in first_iban_section if x[1] is not None]
            if first_iban_section:
                iban_page_index = first_iban_section[0][0]
                first_iban_text = (first_iban_section[0][1].group(0).strip())
                first_iban_candidates = re.findall(r'([A-Z]{2}\d{2}(?:[ \t\r\n]*[\d\w])+)', first_iban_text)
                for cand in first_iban_candidates:
                    cleaned = clean_iban_candidate(cand)
                    if check_iban_legitimacy(cleaned):
                        digital_ibans.append(cleaned)
                        break
            second_iban_section = [(i, re.search(r'papar[ao]\w*(.*?)nakit\s+i?htiyaci', iban_text, flags=re.DOTALL | re.IGNORECASE)) for i, iban_text in iban_texts]
            second_iban_section = [x for x in second_iban_section if x[1] is not None]
            if second_iban_section:
                if not first_iban_section:
                    iban_page_index = second_iban_section[0][0]
                second_iban_text = (second_iban_section[0][1].group(1).strip())
                second_iban_candidates = re.findall(r'([A-Z]{2}\d{2}(?:[ \t\r\n]*[\d\w])+)', second_iban_text)
                for cand in second_iban_candidates:
                    cleaned = clean_iban_candidate(cand)
                    if check_iban_legitimacy(cleaned):
                        boxed_ibans.append(cleaned)
                        break
            _log("info", reference_key, "bireysel regex extracted digital_ibans=%s boxed_ibans=%s page_index=%s (%.2fs)", len(digital_ibans), len(boxed_ibans), iban_page_index, time.time()-t_ei)

        if (not len(digital_ibans) or not len(boxed_ibans)):
            _log("warning", reference_key, "missing IBANs after regex, falling back to VLM")
            t_wd = time.time()
            prompt = KURUMSAL_PROMPT if katilimci_section else PROMPT
            schema = kurumsal_iban_SCHEMA if katilimci_section else iban_SCHEMA
            vlm_markdown = md_total_content[iban_page_index]
            vlm_content = [{"type": "text", "text": vlm_markdown}]
            if iban_page_index < len(vlm_page_images):
                vlm_content = [{"type": "image_url", "image_url": {"url": vlm_page_images[iban_page_index]}}]
                if SERVICE_DEBUG:
                    saved_path = _save_data_url_image(vlm_page_images[iban_page_index], iban_page_index)
                    _log("debug", reference_key, "saved VLM page image to disk: %s", saved_path)

            iban_qa_results = await send_ai_req_async(
                client=client,
                MODEL_NAME=MODEL_NAME,
                system_prompt=SYSTEM_PROMPT,
                user_prompt=prompt,
                content=vlm_content,
                schema=schema
            )
            _log("info", reference_key, "VLM results: %s", iban_qa_results)
            if iban_qa_results.get("IBAN1"):
                cleaned = re.sub(r'\s', '', fix_ocr_errors(iban_qa_results["IBAN1"]))
                if check_iban_legitimacy(cleaned) and not digital_ibans:
                    digital_ibans.append(cleaned)
            if iban_qa_results.get("IBAN2"):
                cleaned = re.sub(r'\s', '', fix_ocr_errors(iban_qa_results["IBAN2"]))
                if check_iban_legitimacy(cleaned) and not boxed_ibans:
                    boxed_ibans.append(cleaned)
            _log("info", reference_key, "VLM fallback completed digital_ibans=%s boxed_ibans=%s (%.2fs)", len(digital_ibans), len(boxed_ibans), time.time()-t_wd)

        is_match = None
        _log("info", reference_key, "Digital candidates=%s Boxed candidates=%s", digital_ibans, boxed_ibans)

        final_iban2 = boxed_ibans[0] if boxed_ibans else None
        if digital_ibans and boxed_ibans:
            distance = levenshtein_distance(digital_ibans[0][2:], boxed_ibans[0][2:])
            is_match = distance <= distance_threshold
        elif not digital_ibans and boxed_ibans:
            is_match = False

        res = {Ş
            "output": {
                "iban_match": is_match,
                "iban2_ai": final_iban2,
            }
        }
        if debug:
            _log("debug", reference_key, "debug response fields enabled")
            res["output"]["iban1"] = digital_ibans[0] if digital_ibans else ""
        return res
    else:
        _log("warning", reference_key, "no IBAN pages found")
        res = {
            "output": {
                "iban_match": False,
                "iban2_ai": "",
            }
        }
        return res

# API Endpoint
@app.post("/predict")
async def predict(request: RequestBody):
    _log("info", request.reference_key, "incoming request")
    try:
        result = await process_base64_file(request.file_base64, request.distance_threshold, request.debug, request.reference_key)
        return result
    except HTTPException as e:
        if SERVICE_DEBUG:
            _log("exception", request.reference_key, "request failed with HTTPException status=%s detail=%s", e.status_code, e.detail)
        else:
            _log("error", request.reference_key, "request failed status=%s", e.status_code)
        raise
    except Exception:
        if SERVICE_DEBUG:
            _log("exception", request.reference_key, "unhandled error in /predict")
        else:
            _log("error", request.reference_key, "unhandled error in /predict")
        raise HTTPException(status_code=500, detail="Internal server error")

# Health check
@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8017, log_level="info")