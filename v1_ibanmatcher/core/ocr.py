from __future__ import annotations

import asyncio
import json
from urllib import request as urllib_request
from urllib.error import HTTPError, URLError

from iban_matcher.core.config import OCR_SERVICE_URL, OCR_TIMEOUT_SECONDS, SERVICE_DEBUG
from iban_matcher.core.errors import ServiceError
from iban_matcher.core.files import to_data_url
from iban_matcher.core.logging import log
from iban_matcher.core.pdf import pdf_to_page_data_urls


def remove_base64_images(content):
    import re

    content = re.sub(r"!\[.*?\]\(data:image/[^)]+\)", "", content)
    content = re.sub(r'<img[^>]+src="data:image/[^">]+"[^>]*>', "", content)
    content = re.sub(r"\n\s*\n", "\n", content).strip()
    return content


def extract_markdown_chunks(obj):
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
            chunks.extend(extract_markdown_chunks(item))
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
                chunks.extend(extract_markdown_chunks(obj[key]))
        return chunks

    return chunks


def call_ocr_service_sync(file_data: str, reference_key: str):
    body = json.dumps({"file": file_data, "ocr_tool": "lighton"}).encode("utf-8")
    req = urllib_request.Request(
        OCR_SERVICE_URL,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )

    try:
        with urllib_request.urlopen(req, timeout=OCR_TIMEOUT_SECONDS) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
        log("exception", reference_key, "OCR service HTTP error")
        raise ServiceError(502, f"OCR service HTTP error: {exc.code} - {detail[:500]}") from exc
    except URLError as exc:
        log("exception", reference_key, "OCR service unavailable")
        raise ServiceError(502, f"OCR service unavailable: {str(exc.reason)}") from exc
    except json.JSONDecodeError as exc:
        log("exception", reference_key, "OCR service returned non-JSON response")
        raise ServiceError(502, "OCR service returned non-JSON response") from exc
    except Exception as exc:
        log("exception", reference_key, "OCR service call failed")
        raise ServiceError(502, f"OCR service call failed: {str(exc)}") from exc


async def call_ocr_service(file_data: str, reference_key: str):
    return await asyncio.to_thread(call_ocr_service_sync, file_data, reference_key)


async def build_vlm_page_images(file_bytes: bytes, mime_type: str, payload: str):
    if "pdf" in mime_type:
        return await asyncio.to_thread(pdf_to_page_data_urls, file_bytes)
    if "image" in mime_type:
        return [to_data_url(payload, mime_type)]
    return []


async def extract_markdown_and_page_images(
    file_data: str,
    file_bytes: bytes,
    mime_type: str,
    payload: str,
    reference_key: str,
):
    vlm_page_images = await build_vlm_page_images(file_bytes, mime_type, payload)

    if "pdf" in mime_type and vlm_page_images:
        md_total_content = []
        for page_idx, page_image_data_url in enumerate(vlm_page_images):
            page_ocr_response = await call_ocr_service(page_image_data_url, reference_key)
            page_chunks = extract_markdown_chunks(page_ocr_response)
            page_markdown = "\n".join([chunk for chunk in page_chunks if chunk]).strip()
            md_total_content.append(page_markdown)
            if SERVICE_DEBUG:
                log("debug", reference_key, "OCR page %s extracted (chars=%s)", page_idx, len(page_markdown))
        return md_total_content, vlm_page_images

    ocr_response = await call_ocr_service(file_data, reference_key)
    md_total_content = extract_markdown_chunks(ocr_response)
    return md_total_content, vlm_page_images
