import base64
import binascii


def decode_base64_input(data: str) -> bytes:
    """
    Decode a base64 string, stripping an optional data-URI prefix.
    Example: "data:application/pdf;base64,JVBERi0x..." -> raw bytes
    """
    if "," in data:
        data = data.split(",", 1)[1]

    data += "=" * (-len(data) % 4)

    try:
        return base64.b64decode(data, validate=False)
    except binascii.Error as exc:
        raise ValueError("Invalid base64 input") from exc


def is_pdf(raw_bytes: bytes) -> bool:
    """Detect PDF by magic bytes; do not rely on Content-Type."""
    return raw_bytes[:4] == b"%PDF"
