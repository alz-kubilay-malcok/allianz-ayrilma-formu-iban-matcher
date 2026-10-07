from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass

from iban_matcher.core.errors import ServiceError

PDF_MIME = "application/pdf"
JPEG_MIME = "image/jpeg"
PNG_MIME = "image/png"

PDF_MAGIC = b"%PDF"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"

KNOWN_IMAGE_MIMES = {"image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif"}


@dataclass(frozen=True)
class DecodedFile:
    payload: str
    file_bytes: bytes
    mime_type: str
    file_kind: str
    data_url: str


def extract_base64_payload(file_data: str) -> tuple[str, str]:
    """Return (header_mime, payload). header_mime is empty when not a data URL."""
    if not file_data:
        raise ServiceError(400, "Empty file payload")
    stripped = file_data.strip()
    if stripped.startswith("data:") and "," in stripped:
        header, payload = stripped.split(",", 1)
        mime_type = header.split(";", 1)[0].replace("data:", "").strip().lower()
        return mime_type, payload.strip()
    return "", stripped


def normalize_base64_payload(payload: str) -> str:
    normalized = re.sub(r"\s+", "", payload)
    normalized = normalized.replace("-", "+").replace("_", "/")
    padding = (-len(normalized)) % 4
    if padding:
        normalized += "=" * padding
    return normalized


def decode_base64(payload: str) -> bytes:
    normalized = normalize_base64_payload(payload)
    try:
        return base64.b64decode(normalized, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ServiceError(400, "Invalid base64 string") from exc


def detect_mime_from_bytes(file_bytes: bytes) -> str | None:
    if not file_bytes:
        return None
    if file_bytes.startswith(PDF_MAGIC) or file_bytes.lstrip().startswith(PDF_MAGIC):
        return PDF_MIME
    if file_bytes.startswith(PNG_MAGIC):
        return PNG_MIME
    if file_bytes.startswith(JPEG_MAGIC):
        return JPEG_MIME
    return None


def detect_mime_from_base64_prefix(payload: str) -> str | None:
    cleaned = re.sub(r"\s+", "", payload)
    if cleaned.startswith("JVBERi"):
        return PDF_MIME
    if cleaned.startswith("/9j/"):
        return JPEG_MIME
    if cleaned.startswith("iVBORw0KGgo"):
        return PNG_MIME
    return None


def file_kind_from_mime(mime_type: str) -> str:
    mime = (mime_type or "").lower()
    if "pdf" in mime:
        return "pdf"
    if mime.startswith("image/") or mime in KNOWN_IMAGE_MIMES:
        return "image"
    return "unknown"


def resolve_mime(header_mime: str, file_bytes: bytes, payload: str) -> str:
    magic_mime = detect_mime_from_bytes(file_bytes) or detect_mime_from_base64_prefix(payload)
    if magic_mime:
        return magic_mime

    candidate = (header_mime or "").lower()
    if "pdf" in candidate or candidate.startswith("image/") or candidate in KNOWN_IMAGE_MIMES:
        if candidate == "image/jpg":
            return JPEG_MIME
        return candidate

    raise ServiceError(400, "Unable to detect file type from magic bytes or MIME")


def to_data_url(payload: str, mime_type: str) -> str:
    safe_mime = mime_type or "application/octet-stream"
    return f"data:{safe_mime};base64,{payload}"


def decode_file_data(file_data: str) -> DecodedFile:
    header_mime, payload = extract_base64_payload(file_data)
    normalized_payload = normalize_base64_payload(payload)
    file_bytes = decode_base64(normalized_payload)
    mime_type = resolve_mime(header_mime, file_bytes, normalized_payload)
    kind = file_kind_from_mime(mime_type)
    return DecodedFile(
        payload=normalized_payload,
        file_bytes=file_bytes,
        mime_type=mime_type,
        file_kind=kind,
        data_url=to_data_url(normalized_payload, mime_type),
    )
