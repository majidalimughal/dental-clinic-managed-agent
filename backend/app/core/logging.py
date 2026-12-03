"""Logging setup with secret redaction.

Every log record passes through ``RedactingFilter``, which masks Anthropic API
keys, bearer tokens, JWTs, passwords in URLs, and ``key=value`` style secrets,
so a secret that ends up in an exception message is never written to logs.
"""

from __future__ import annotations

import logging
import re
import sys

_REDACTED = "[REDACTED]"

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Anthropic keys (sk-ant-api03-..., sk-ant-admin01-...)
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"), _REDACTED),
    # Generic sk-/pk- style secret keys
    (re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}"), _REDACTED),
    # JWTs (three base64url segments)
    (re.compile(r"eyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}"), _REDACTED),
    # Authorization headers
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(bearer\s+)?[^\s,;'\"]+"), r"\1" + _REDACTED),
    (re.compile(r"(?i)(x-api-key\s*[:=]\s*)[^\s,;'\"]+"), r"\1" + _REDACTED),
    # Passwords embedded in connection URLs: scheme://user:pass@host
    (re.compile(r"([a-z][a-z0-9+.\-]*://[^/\s:@]+:)[^@\s/]+(@)", re.I), r"\1" + _REDACTED + r"\2"),
    # key=value / "key": "value" secrets
    (
        re.compile(
            r"(?i)((?:api[_-]?key|secret|password|passwd|token|jwt[_-]?secret)"
            r"[\"']?\s*[:=]\s*[\"']?)([^\s\"',;}]+)"
        ),
        r"\1" + _REDACTED,
    ),
]


def redact(text: str) -> str:
    """Mask anything that looks like a secret in ``text``."""
    if not text:
        return text
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - malformed record
            return True
        record.msg = redact(message)
        record.args = None
        if record.exc_info and record.exc_info[1] is not None:
            # Render the traceback now so it is redacted too.
            formatter = logging.Formatter()
            record.exc_text = redact(formatter.formatException(record.exc_info))
            record.exc_info = None
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    handler.addFilter(RedactingFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # Make sure uvicorn's own loggers also go through the redacting handler.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
    # The HTTP client logs request lines at DEBUG; keep it quiet.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
