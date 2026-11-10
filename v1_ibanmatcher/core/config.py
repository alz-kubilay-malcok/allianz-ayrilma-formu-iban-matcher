import os


def is_true_env(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


API_BASE_URL = os.getenv("API_BASE_URL", "http://10.70.6.60:8000/v1")
API_KEY = os.getenv("API_KEY", "")
MODEL_NAME = os.getenv("MODEL_NAME", "allianz-vision")
OCR_SERVICE_URL = os.getenv("OCR_SERVICE_URL", "http://10.70.6.60:8002/api/v1/extract/text")
SERVICE_DEBUG = is_true_env(os.getenv("SERVICE_DEBUG", "false"))
PDF_RENDER_DPI = int(os.getenv("PDF_RENDER_DPI", "200"))
DEBUG_IMAGE_SAVE_DIR = os.getenv("DEBUG_IMAGE_SAVE_DIR", "debug_pages")
OCR_TIMEOUT_SECONDS = int(os.getenv("OCR_TIMEOUT_SECONDS", "120"))

# PostgreSQL
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "iban")
DB_PASSWORD = os.getenv("DB_PASSWORD", "iban")
DB_NAME = os.getenv("DB_NAME", "iban_matcher")
DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
