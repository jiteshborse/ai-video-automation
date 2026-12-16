"""Centralized rotating logger with automatic secret/token redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from studio.config import CONFIG

SECRET_PATTERNS = [
    re.compile(r"(ya29\.[A-Za-z0-9\-_]+)"),
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(GOCSPX-[0-9A-Za-z\-_]+)"),
    re.compile(r"(Bearer\s+[A-Za-z0-9\-_\.]+)", re.IGNORECASE),
    re.compile(r"((?:access_token|refresh_token|client_secret|password)\s*[:=]\s*['\"]?)([^'\",\s}]+)", re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    masked = text
    for pat in SECRET_PATTERNS:
        if pat.groups == 2:
            masked = pat.sub(r"\1[REDACTED]", masked)
        else:
            masked = pat.sub("[REDACTED]", masked)
    return masked


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            record.args = tuple(
                redact_secrets(a) if isinstance(a, str) else a for a in record.args
            )
        return True


def get_automation_logger(log_path: Path | None = None) -> logging.Logger:
    target = log_path or (CONFIG.logs_dir / "automation.log")
    target.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ai_shorts_studio.automation")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fh = RotatingFileHandler(target, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        fh.setFormatter(fmt)
        fh.addFilter(RedactingFilter())
        logger.addHandler(fh)
    return logger
