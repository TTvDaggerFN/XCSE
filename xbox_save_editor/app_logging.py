"""Application logging with credential redaction.

Log files are written under ``%LOCALAPPDATA%\\XboxSaveEditor\\logs``. Xbox tokens,
signatures, cookies, lock identifiers and long opaque strings are removed before
a message reaches a log file, the GUI log box, or an error dialog.
"""
from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path

from .core import APPDATA

LOG_DIR = APPDATA / "logs"
LOG_FILE = LOG_DIR / "xcse.log"

_REDACTIONS = (
    # Bearer tokens, whatever header they arrive in.
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]+"), "Bearer [redacted]"),
    # Header-like secrets: Authorization: ..., Signature: ..., Cookie: ...
    (re.compile(r"(?i)\b(authorization|proxy-authorization|signature|cookie|set-cookie|x-xbl-lock-ext)"
                r"(\s*[:=]\s*)[^\s,;]+"), r"\1\2[redacted]"),
    # Query-string and key=value secrets.
    (re.compile(r"(?i)\b([?&](?:sig|token|access_token|key|secret|password|code)=)[^&\s]+"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(sig|token|access_token|key|secret|password|code)=[^&\s,;]+"), r"\1=[redacted]"),
    # JSON Web Tokens and other long opaque blobs.
    (re.compile(r"\beyJ[A-Za-z0-9_.\-]{8,}"), "[redacted]"),
    (re.compile(r"\b[A-Za-z0-9+/=_\-]{48,}\b"), "[redacted]"),
    # Account identifiers shown as xuid(123...).
    (re.compile(r"(?i)\bxuid\(\d{3,}\)"), "xuid([redacted])"),
)


def redact(text: object) -> str:
    """Return *text* with credentials, tokens and long opaque strings removed."""
    value = str(text)
    for pattern, replacement in _REDACTIONS:
        value = pattern.sub(replacement, value)
    return value


class _RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact(record.getMessage())
            record.args = ()
        except Exception:
            record.msg = "[unprintable log record]"
            record.args = ()
        return True


_configured = False


def get_logger(name: str = "xcse") -> logging.Logger:
    """Return the shared application logger, configured once."""
    global _configured
    logger = logging.getLogger("xcse")
    if _configured:
        return logger
    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True
        )
        handler.setFormatter(formatter)
        handler.addFilter(_RedactingFilter())
        logger.addHandler(handler)
    except OSError:
        # A read-only or unavailable profile folder must not stop the app.
        pass
    _configured = True
    return logger


def log_event(message: object, level: int = logging.INFO, name: str = "xcse") -> str:
    """Log *message* after redaction and return the redacted text."""
    clean = redact(message)
    get_logger(name).log(level, clean)
    return clean
