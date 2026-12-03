"""Unit tests: URL safety, secret redaction, dedupe normalisation, security helpers."""

from __future__ import annotations

import logging

import pytest

from app.core.config import get_settings
from app.core.logging import RedactingFilter, redact
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.core.url_safety import UnsafeURLError, is_public_url, validate_public_url
from app.services.dedupe import build_identity_key, normalize_business_name, normalize_domain

# ----------------------------------------------------------------------------- URL safety


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,<script>",
        "file:///etc/passwd",
        "ftp://example.com/",
        "http://localhost:8000/",
        "http://127.0.0.1/",
        "http://10.0.0.5/admin",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://printer.local/",
        "http://db.internal/",
        "https://user:pass@example.com/",
        "http://intranet/",
        "http://0.0.0.0/",
        "https://exa mple.com/",
    ],
)
def test_unsafe_urls_rejected(url: str) -> None:
    with pytest.raises(UnsafeURLError):
        validate_public_url(url)


def test_public_urls_accepted_and_normalised() -> None:
    assert validate_public_url("https://www.Example-Dental.co.uk/contact?x=1#frag") == (
        "https://www.example-dental.co.uk/contact?x=1"
    )
    assert validate_public_url("example-dental.co.uk") == "https://example-dental.co.uk/"
    assert is_public_url("http://93.184.216.34/")
    assert not is_public_url("")


# ----------------------------------------------------------------------------- redaction


def test_redact_masks_common_secrets() -> None:
    key = "sk-ant-api03-" + "A" * 40
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJlc2lnbmF0dXJl"
    text = (
        f"key={key} Authorization: Bearer abc123 token={jwt} "
        "postgresql+asyncpg://user:supersecret@localhost/db password=hunter2"
    )
    out = redact(text)
    assert key not in out
    assert jwt not in out
    assert "supersecret" not in out
    assert "hunter2" not in out
    assert "abc123" not in out


def test_logging_filter_redacts_messages_and_tracebacks(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("test.redaction")
    logger.addFilter(RedactingFilter())
    secret = "sk-ant-api03-" + "B" * 40
    with caplog.at_level(logging.INFO, logger="test.redaction"):
        logger.info("calling api with %s", secret)
        try:
            raise RuntimeError(f"failed with {secret}")
        except RuntimeError:
            logger.exception("boom")
    joined = "\n".join(r.getMessage() + (r.exc_text or "") for r in caplog.records)
    assert secret not in joined
    assert "[REDACTED]" in joined


def test_settings_repr_hides_secrets() -> None:
    settings = get_settings()
    assert "test-key-not-real" not in repr(settings)
    assert "test-jwt-secret" not in repr(settings)


# ----------------------------------------------------------------------------- dedupe


@pytest.mark.parametrize(
    "value",
    [
        "https://www.brightsmile-dental.co.uk/contact",
        "http://BRIGHTSMILE-DENTAL.CO.UK",
        "brightsmile-dental.co.uk/",
        "https://brightsmile-dental.co.uk:443/about?x=1",
        "www.brightsmile-dental.co.uk.",
    ],
)
def test_normalize_domain_variants(value: str) -> None:
    assert normalize_domain(value) == "brightsmile-dental.co.uk"


def test_normalize_domain_invalid() -> None:
    assert normalize_domain(None) is None
    assert normalize_domain("") is None
    assert normalize_domain("localhost") is None


def test_identity_key_ignores_noise() -> None:
    a = build_identity_key("The Bright Smile Dental Ltd", "London")
    b = build_identity_key("bright smile dental", " london ")
    c = build_identity_key("Bright Smile Dental & Co.", "LONDON")
    assert a == b == c
    assert build_identity_key("Bright Smile Dental", "Leeds") != a
    assert normalize_business_name("Café Dentaire") == "cafe dentaire"


# ----------------------------------------------------------------------------- security


def test_password_hashing_roundtrip() -> None:
    h = hash_password("a-very-long-password")
    assert h != "a-very-long-password"
    assert verify_password("a-very-long-password", h)
    assert not verify_password("wrong-password", h)
    with pytest.raises(ValueError):
        hash_password("x" * 73)
    assert not verify_password("x" * 73, h)


def test_jwt_roundtrip_and_tamper() -> None:
    settings = get_settings()
    token, _ = create_access_token("42", settings)
    assert decode_access_token(token, settings) == "42"
    assert decode_access_token(token + "x", settings) is None
    assert decode_access_token("not-a-token", settings) is None
