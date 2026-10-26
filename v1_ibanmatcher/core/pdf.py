from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from core.config import PDF_RENDER_DPI
from core.errors import ServiceError
from core.files import PDF_MIME, to_data_url


@dataclass(frozen=True)
class PageRange:
    start: int
    end: int

    def as_string(self) -> str:
        if self.start == self.end:
            return str(self.start)
        return f"{self.start}-{self.end}"

    @property
    def page_count(self) -> int:
        return self.end - self.start + 1


def parse_page_range(page_range: str | None, source_page_count: int) -> PageRange:
    raw = (page_range or "").strip()
    if not raw:
        if source_page_count < 1:
            raise ServiceError(400, "PDF has no pages")
        return PageRange(1, source_page_count)

    match = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", raw)
    if not match:
        raise ServiceError(400, f"Invalid page_range: {page_range}")

    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else start
    if start < 1 or end < 1:
        raise ServiceError(400, "page_range must be 1-indexed and greater than 0")
    if start > end:
        raise ServiceError(400, "page_range start must be less than or equal to end")
    # pageRange orijinal belgedeki sayfa numarasidir. Dosya zaten kirpilmis geldiyse
    # aralik bu dosyaya sigmaz; hata degil, dosyanin tamami kullanilir.
    if source_page_count < 1:
        raise ServiceError(400, "PDF has no pages")
    if start > source_page_count or end > source_page_count:
        return PageRange(1, source_page_count)
    return PageRange(start, end)


def extract_pdf_pages(file_bytes: bytes, page_range: str | None) -> tuple[bytes, PageRange, int]:
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
    except PdfReadError as exc:
        raise ServiceError(400, f"Invalid PDF: {exc}") from exc
    except Exception as exc:
        raise ServiceError(400, f"Failed to read PDF: {exc}") from exc

    source_page_count = len(reader.pages)
    parsed = parse_page_range(page_range, source_page_count)

    writer = PdfWriter()
    writer.append(reader, pages=(parsed.start - 1, parsed.end))

    output = io.BytesIO()
    writer.write(output)
    return output.getvalue(), parsed, source_page_count


def extracted_pdf_data_url(file_bytes: bytes, page_range: str | None) -> dict:
    extracted_bytes, parsed, source_page_count = extract_pdf_pages(file_bytes, page_range)
    payload = base64.b64encode(extracted_bytes).decode("utf-8")
    return {
        "file": to_data_url(payload, PDF_MIME),
        "page_count": parsed.page_count,
        "source_page_count": source_page_count,
        "page_range": parsed.as_string(),
    }


def pdf_to_page_data_urls(file_bytes: bytes) -> list[str]:
    try:
        from pdf2image import convert_from_bytes
    except Exception as exc:
        raise ServiceError(500, "PDF to image conversion dependency missing: pdf2image") from exc

    try:
        images = convert_from_bytes(file_bytes, dpi=PDF_RENDER_DPI)
    except Exception as exc:
        raise ServiceError(500, f"PDF to image conversion failed: {exc}") from exc

    page_data_urls = []
    for img in images:
        if img.mode not in {"RGB", "RGBA"}:
            img = img.convert("RGB")
        buffer = io.BytesIO()
        img.save(buffer, format="PNG", optimize=True)
        page_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
        page_data_urls.append(f"data:image/png;base64,{page_b64}")
    return page_data_urls
