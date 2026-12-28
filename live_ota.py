"""Normalize live vendor OTA offers for Telegram presentation."""
from __future__ import annotations
from urllib.parse import urlparse
from ota_fetch import check_chain

ALLOWED_DOMAINS = ("allawnfs.com", "allawnos.com", "allawntech.com")


def _value(obj, name, default=""):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def _size(size):
    try:
        size = int(size or 0)
    except (TypeError, ValueError):
        size = 0
    if size <= 0:
        return "الحجم غير متاح"
    if size >= 1024 ** 3:
        return f"{size / (1024 ** 3):.2f} GB"
    return f"{size / (1024 ** 2):.0f} MB"


def _safe_url(raw):
    parsed = urlparse(str(raw or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS):
        return ""
    return parsed.geturl()


def fetch_live_ota(model, region="CN", current_android=None, from_ota_version=None, max_steps=5):
    return fetch_live_ota_status(model, region, current_android, from_ota_version, max_steps)[1]


def fetch_live_ota_status(model, region="CN", current_android=None, from_ota_version=None, max_steps=5):
    status, packages = check_chain(model, region, current_android, from_ota_version, max_steps)
    result = []
    for package in packages:
        url = _safe_url(_value(package, "url", ""))
        if not url:
            continue
        size = _value(package, "size", 0)
        try:
            size_bytes = int(size or 0)
        except (TypeError, ValueError):
            size_bytes = 0
        # Do not label beta/hidden/ARB unless the upstream object explicitly
        # supplies such metadata. Unknown is safer than an invented guarantee.
        channel = str(_value(package, "channel", "") or _value(package, "type", "") or _value(package, "release_type", "") or "Unknown")
        is_beta = _value(package, "is_beta", _value(package, "beta", None))
        is_hidden = _value(package, "is_hidden", _value(package, "hidden", None))
        if is_beta is True:
            channel = "Beta"
        elif is_hidden is True:
            channel = "Hidden"
        arb = _value(package, "arb_safe", _value(package, "anti_rollback_safe", None))
        result.append({
            "ver": str(_value(package, "version", "") or _value(package, "ota_version", "") or "OTA package"),
            "ota_version": str(_value(package, "ota_version", "") or ""),
            "url": url,
            "size": _size(size_bytes),
            "size_bytes": size_bytes,
            "md5": str(_value(package, "md5", "") or ""),
            "security_patch": str(_value(package, "security_patch", "") or ""),
            "android": str(_value(package, "android", "") or ""),
            "published": int(_value(package, "published", 0) or 0),
            "changelog": str(_value(package, "changelog", "") or ""),
            "channel": channel,
            "is_beta": is_beta,
            "is_hidden": is_hidden,
            "arb_safe": arb,
        })
    try:
        import discovery
        if status != "unsupported":
            discovery.record(model, region, status, result)
    except Exception:
        pass  # the registry must never break a user's lookup
    return status, result
