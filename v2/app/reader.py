import logging
from PIL import Image, ImageFilter, ImageOps
from typing import Optional


logger = logging.getLogger(__name__)


def _try_pyzbar(image: Image.Image) -> Optional[str]:
    try:
        from pyzbar.pyzbar import decode

        for result in decode(image):
            if result.type == "QRCODE":
                decoded = result.data.decode("utf-8")
                logger.debug("pyzbar decoded QR successfully")
                return decoded
    except Exception as exc:
        logger.debug("pyzbar decode failed: %s", exc)
    return None


def _try_zxingcpp(image: Image.Image) -> Optional[str]:
    try:
        import zxingcpp

        for barcode in zxingcpp.read_barcodes(image):
            text = getattr(barcode, "text", None)
            if text:
                decoded = text.strip()
                logger.debug("zxingcpp decoded QR successfully")
                return decoded
    except Exception as exc:
        logger.debug("zxingcpp decode failed: %s", exc)
    return None


def _try_upscale(image: Image.Image, scale: int = 4) -> Optional[str]:
    """4x upscale ile tekrar dene (kucuk QR'lar icin)."""
    try:
        upscaled = image.resize((image.width * scale, image.height * scale), Image.LANCZOS)
        logger.debug("Trying %dx upscale (%sx%s)", scale, upscaled.width, upscaled.height)
        result = _try_pyzbar(upscaled) or _try_zxingcpp(upscaled)
        if result:
            logger.debug("QR decoded after %dx upscale", scale)
        return result
    except Exception as exc:
        logger.debug("upscale failed: %s", exc)
        return None


def _try_sharpen_upscale(image: Image.Image, scale: int = 4) -> Optional[str]:
    """Sharpen + 4x upscale ile tekrar dene (bulanik QR'lar icin)."""
    try:
        sharpened = image.filter(ImageFilter.SHARPEN)
        upscaled = sharpened.resize((sharpened.width * scale, sharpened.height * scale), Image.LANCZOS)
        logger.debug("Trying sharpen + %dx upscale (%sx%s)", scale, upscaled.width, upscaled.height)
        result = _try_pyzbar(upscaled) or _try_zxingcpp(upscaled)
        if result:
            logger.debug("QR decoded after sharpen + %dx upscale", scale)
        return result
    except Exception as exc:
        logger.debug("sharpen+upscale failed: %s", exc)
        return None


def _try_threshold_upscale(image: Image.Image, scale: int = 4) -> Optional[str]:
    """Grayscale + threshold (binarizasyon) + upscale ile tekrar dene (kucuk/dusuk kontrastli QR'lar icin)."""
    try:
        upscaled = image.resize((image.width * scale, image.height * scale), Image.LANCZOS)
        gray = ImageOps.grayscale(upscaled)
        bw = gray.point(lambda x: 0 if x < 140 else 255, "1").convert("RGB")
        logger.debug("Trying threshold + %dx upscale (%sx%s)", scale, bw.width, bw.height)
        result = _try_pyzbar(bw) or _try_zxingcpp(bw)
        if result:
            logger.debug("QR decoded after threshold + %dx upscale", scale)
        return result
    except Exception as exc:
        logger.debug("threshold+upscale failed: %s", exc)
        return None


def read_qr_fast(image: Image.Image) -> Optional[str]:
    """Phase 1 only: pyzbar -> ZXing. PDF sayfalarinda kullanilir, DPI artisi zaten upscale etkisi yapar."""
    logger.debug("Starting fast QR read: mode=%s size=%s", image.mode, image.size)

    result = _try_pyzbar(image)
    if result:
        return result

    return _try_zxingcpp(image)


def read_qr_from_image(image: Image.Image) -> Optional[str]:
    """
    Decode a QR code from a standalone image (JPEG/PNG) using a two-phase fallback chain:
    Phase 1 (fast): pyzbar -> ZXing
    Phase 2 (slow): 4x upscale -> sharpen+4x upscale
    """
    result = read_qr_fast(image)
    if result:
        return result

    # Phase 2: Yavas ama etkili yontemler (sadece Phase 1 basarisiz olursa)
    result = _try_upscale(image, scale=4)
    if result:
        return result

    result = _try_sharpen_upscale(image, scale=4)
    if result:
        return result

    result = _try_threshold_upscale(image, scale=4)
    if result:
        return result

    logger.debug("QR decode failed after all fallback steps")
    return None
