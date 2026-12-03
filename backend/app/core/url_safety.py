"""URL validation used for every URL the agent submits (SSRF / XSS hardening).

The backend itself never fetches agent-supplied URLs, but they are stored and
rendered as links in the dashboard, so we only accept public ``http(s)`` URLs:

* scheme must be http or https (blocks ``javascript:``, ``data:``, ``file:``)
* no embedded credentials (``user:pass@host``)
* host must not be localhost, a private/loopback/link-local/reserved IP
  literal, or an internal-only TLD
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit, urlunsplit

_BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".localdomain",
    ".lan",
    ".home",
    ".corp",
    ".invalid",
    ".test",
    ".example",
    ".onion",
)
_BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
MAX_URL_LENGTH = 2048


class UnsafeURLError(ValueError):
    """Raised when a URL is not a safe public http(s) URL."""


def _is_disallowed_ip(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or (isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None)
    )


def validate_public_url(url: str) -> str:
    """Return a normalised URL or raise ``UnsafeURLError``."""
    if not isinstance(url, str):
        raise UnsafeURLError("URL must be a string")
    url = url.strip()
    if not url:
        raise UnsafeURLError("URL is empty")
    if len(url) > MAX_URL_LENGTH:
        raise UnsafeURLError("URL is too long")
    if any(ch in url for ch in ("\n", "\r", "\t", " ", "\\")):
        raise UnsafeURLError("URL contains whitespace or backslashes")

    # Allow bare domains like "example-dental.co.uk" by assuming https.
    if "://" not in url:
        url = "https://" + url

    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise UnsafeURLError("Only http and https URLs are allowed")
    if parts.username is not None or parts.password is not None:
        raise UnsafeURLError("URLs with embedded credentials are not allowed")

    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UnsafeURLError("URL has no host")
    if host in _BLOCKED_HOSTS or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise UnsafeURLError("Internal or local hostnames are not allowed")
    if _is_disallowed_ip(host):
        raise UnsafeURLError("Private, loopback, or reserved IP addresses are not allowed")
    if "." not in host and ":" not in host:
        raise UnsafeURLError("Single-label hostnames are not allowed")

    try:
        port = parts.port
    except ValueError as exc:
        raise UnsafeURLError("Invalid port") from exc
    netloc = host if port is None else f"{host}:{port}"
    if ":" in host:  # IPv6 literal (public) – keep brackets
        netloc = f"[{host}]" if port is None else f"[{host}]:{port}"

    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))


def is_public_url(url: str) -> bool:
    try:
        validate_public_url(url)
    except UnsafeURLError:
        return False
    return True
