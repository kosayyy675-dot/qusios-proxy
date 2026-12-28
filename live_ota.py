"""Convert sequential official OTA package results to bot-friendly records."""

from ota_fetch import fetch_update_chain


def _human_size(size):
    try:
        size = int(size or 0)
    except (TypeError, ValueError):
        size = 0
    if size <= 0:
        return "الحجم غير متاح"
    if size >= 1024 ** 3:
        return f"{size / (1024 ** 3):.2f} GB"
    return f"{size / (1024 ** 2):.0f} MB"


def fetch_live_ota(model, region="CN", current_android=None, from_ota_version=None, max_steps=5):
    """Return a list of verified OTA steps, or an empty list if none are offered."""
    packages = fetch_update_chain(
        model,
        region,
        current_android=current_android,
        from_ota_version=from_ota_version,
        max_steps=max_steps,
    )
    result = []
    for package in packages:
        url = str(getattr(package, "url", "") or "").strip()
        if not url:
            continue
        result.append({
            "ver": str(getattr(package, "version", "") or getattr(package, "ota_version", "") or "Official OTA"),
            "ota_version": str(getattr(package, "ota_version", "") or ""),
            "url": url,
            "size": _human_size(getattr(package, "size", 0)),
            "size_bytes": int(getattr(package, "size", 0) or 0),
            "md5": str(getattr(package, "md5", "") or ""),
            "security_patch": str(getattr(package, "security_patch", "") or ""),
            "android": str(getattr(package, "android", "") or ""),
            "published": int(getattr(package, "published", 0) or 0),
            "changelog": str(getattr(package, "changelog", "") or ""),
        })
    return result
