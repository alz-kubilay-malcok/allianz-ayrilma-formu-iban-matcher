from io import BytesIO

from pypdf import PdfReader

from core.pdf import extract_pdf_pages, extracted_pdf_data_url, parse_page_range
from tests.helpers import make_pdf_bytes


def test_parse_page_range_single_and_span():
    assert parse_page_range("5", 10).as_string() == "5"
    parsed = parse_page_range("2-4", 10)
    assert parsed.start == 2
    assert parsed.end == 4
    assert parsed.page_count == 3


def test_parse_page_range_empty_means_all_pages():
    parsed = parse_page_range("", 5)
    assert parsed.start == 1
    assert parsed.end == 5


def test_parse_page_range_outside_file_uses_all_pages():
    parsed = parse_page_range("6", 1)
    assert parsed.start == 1
    assert parsed.end == 1
    parsed = parse_page_range("2-9", 5)
    assert parsed.as_string() == "1-5"


def test_extract_pages_2_to_4_from_five_page_pdf():
    source = make_pdf_bytes(5)
    extracted, parsed, source_count = extract_pdf_pages(source, "2-4")
    assert source_count == 5
    assert parsed.page_count == 3
    reader = PdfReader(BytesIO(extracted))
    assert len(reader.pages) == 3
    assert float(reader.pages[0].mediabox.width) == 220
    assert float(reader.pages[1].mediabox.width) == 240
    assert float(reader.pages[2].mediabox.width) == 260


def test_extracted_pdf_data_url_shape():
    source = make_pdf_bytes(3)
    result = extracted_pdf_data_url(source, "1")
    assert result["page_count"] == 1
    assert result["source_page_count"] == 3
    assert result["page_range"] == "1"
    assert result["file"].startswith("data:application/pdf;base64,")
