import logging

from iban_matcher.core.config import SERVICE_DEBUG

logger = logging.getLogger("uvicorn.error")

if SERVICE_DEBUG:
    logger.setLevel(logging.DEBUG)


def log(level: str, reference_key: str | None, message: str, *args, **kwargs) -> None:
    ref = reference_key if reference_key else "-"
    prefix = f"[ref={ref}] "
    log_fn = getattr(logger, level, logger.info)
    log_fn(prefix + message, *args, **kwargs)
