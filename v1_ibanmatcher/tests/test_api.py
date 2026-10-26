import base64
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from api.main import app
from tests.helpers import make_pdf_bytes

client = TestClient(app)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("utf-8")


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_extract_pages_without_mime_header():
    pdf_bytes = make_pdf_bytes(5)
    response = client.post(
        "/pdf/extract-pages",
        json={"file": _b64(pdf_bytes), "page_range": "2-4", "reference_key": "t1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["page_count"] == 3
    assert body["source_page_count"] == 5
    assert body["page_range"] == "2-4"
    assert body["file"].startswith("data:application/pdf;base64,")


def test_extract_pages_range_outside_file_returns_whole_file():
    pdf_bytes = make_pdf_bytes(1)
    response = client.post(
        "/pdf/extract-pages",
        json={"file": _b64(pdf_bytes), "page_range": "6"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["page_count"] == 1
    assert body["source_page_count"] == 1
    assert body["page_range"] == "1"


def test_extract_pages_rejects_image():
    jpeg = bytes([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46])
    response = client.post(
        "/pdf/extract-pages",
        json={"file": _b64(jpeg), "page_range": "1"},
    )
    assert response.status_code == 400


@patch("api.routers.predict.process_base64_file", new_callable=AsyncMock)
def test_predict_contract(mock_process):
    mock_process.return_value = {"output": {"iban_match": True, "iban2_ai": "TR330006100519786457841326"}}
    jpeg = bytes([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46])
    response = client.post(
        "/predict",
        json={
            "file_base64": f"data:image/jpeg;base64,{_b64(jpeg)}",
            "distance_threshold": 2,
            "debug": False,
            "reference_key": "ref-1",
        },
    )
    assert response.status_code == 200
    assert response.json()["output"]["iban_match"] is True
    mock_process.assert_awaited_once()
