import fitz
from PIL import Image
from typing import List


def pdf_to_images(pdf_bytes: bytes, dpi: int = 300) -> List[Image.Image]:
    """PDF'in tum sayfalarini PIL Image listesine cevir."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images = []
    for page in doc:
        pix = page.get_pixmap(matrix=fitz.Matrix(dpi/72, dpi/72))
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        images.append(image)
    doc.close()
    return images


def pdf_to_image(pdf_bytes: bytes, dpi: int = 300) -> Image.Image:
    """Geriye uyumluluk: sadece ilk sayfa."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    pix = page.get_pixmap(matrix=fitz.Matrix(dpi/72, dpi/72))
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    doc.close()
    return image
