from io import BytesIO

from pypdf import PdfWriter


def make_pdf_bytes(page_count: int = 5, widths=None) -> bytes:
    writer = PdfWriter()
    for index in range(page_count):
        width = 200 + index * 20 if widths is None else widths[index]
        writer.add_blank_page(width=width, height=300)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
