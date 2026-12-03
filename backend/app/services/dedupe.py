"""Clinic identity normalisation used to prevent duplicate prospects.

Two identities are enforced by unique indexes:

* ``normalized_domain`` – the registrable host of the clinic website
  (``https://www.Smile-Dental.co.uk/contact`` -> ``smile-dental.co.uk``)
* ``identity_key`` – normalised business name + city, which also catches
  clinics without a website, or listed under different domains.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

# Words that don't distinguish one practice from another.
_NAME_STOPWORDS = {
    "the", "ltd", "limited", "llp", "llc", "inc", "plc", "co", "company",
    "and", "&", "of",
}
_COMMON_HOST_PREFIXES = ("www.", "www2.", "m.")


def normalize_domain(url_or_host: str | None) -> str | None:
    """Return a lowercase host without scheme, ``www.``, port, path or trailing dot."""
    if not url_or_host:
        return None
    value = url_or_host.strip()
    if not value:
        return None
    if "://" not in value:
        value = "//" + value
    try:
        host = urlsplit(value).hostname
    except ValueError:
        return None
    if not host:
        return None
    host = host.lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    for prefix in _COMMON_HOST_PREFIXES:
        if host.startswith(prefix) and host.count(".") >= 2:
            host = host[len(prefix):]
            break
    if "." not in host:
        return None
    return host


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def normalize_business_name(name: str) -> str:
    folded = _fold(name).replace("&", " and ")
    tokens = re.findall(r"[a-z0-9]+", folded)
    kept = [t for t in tokens if t not in _NAME_STOPWORDS]
    return " ".join(kept or tokens)


def normalize_city(city: str | None) -> str:
    if not city:
        return ""
    return " ".join(re.findall(r"[a-z0-9]+", _fold(city)))


def build_identity_key(business_name: str, city: str | None) -> str:
    return f"{normalize_business_name(business_name)}|{normalize_city(city)}"
