import base64

import pytest

from core.errors import ServiceError
from core.files import (
    JPEG_MIME,
    PDF_MIME,
    PNG_MIME,
    decode_file_data,
    detect_mime_from_base64_prefix,
    detect_mime_from_bytes,
    resolve_mime,
)
from tests.helpers import make_pdf_bytes

JPEG_BYTES = bytes([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46])
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("utf-8")


def test_detect_pdf_jpeg_png_magic_bytes():
    pdf_bytes = make_pdf_bytes(1)
    assert detect_mime_from_bytes(pdf_bytes) == PDF_MIME
    assert detect_mime_from_bytes(JPEG_BYTES) == JPEG_MIME
    assert detect_mime_from_bytes(PNG_BYTES) == PNG_MIME
    assert detect_mime_from_bytes(b"not-a-file") is None


def test_detect_from_base64_prefix():
    assert detect_mime_from_base64_prefix(_b64(make_pdf_bytes(1))) == PDF_MIME
    assert detect_mime_from_base64_prefix(_b64(JPEG_BYTES)) == JPEG_MIME
    assert detect_mime_from_base64_prefix(_b64(PNG_BYTES)) == PNG_MIME


def test_raw_pdf_base64_without_mime():
    decoded = decode_file_data(_b64(make_pdf_bytes(2)))
    assert decoded.file_kind == "pdf"
    assert decoded.mime_type == PDF_MIME
    assert decoded.data_url.startswith("data:application/pdf;base64,")


def test_wrong_octet_stream_header_overridden_by_magic():
    payload = _b64(make_pdf_bytes(1))
    decoded = decode_file_data(f"data:application/octet-stream;base64,{payload}")
    assert decoded.file_kind == "pdf"
    assert decoded.mime_type == PDF_MIME


def test_image_header_overridden_when_bytes_are_pdf():
    payload = _b64(make_pdf_bytes(1))
    decoded = decode_file_data(f"data:image/jpeg;base64,{payload}")
    assert decoded.file_kind == "pdf"
    assert decoded.mime_type == PDF_MIME


def test_raw_jpeg_and_png_without_mime():
    jpeg = decode_file_data(_b64(JPEG_BYTES))
    png = decode_file_data(_b64(PNG_BYTES))
    assert jpeg.file_kind == "image"
    assert jpeg.mime_type == JPEG_MIME
    assert png.file_kind == "image"
    assert png.mime_type == PNG_MIME


def test_unknown_bytes_raise():
    with pytest.raises(ServiceError) as exc:
        decode_file_data(_b64(b"hello-world"))
    assert exc.value.status_code == 400


def test_resolve_mime_falls_back_to_known_header():
    mime = resolve_mime("image/png", b"not-magic", "AAAA")
    assert mime == "image/png"
