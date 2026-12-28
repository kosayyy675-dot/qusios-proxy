"""Verified, region-aware OTA lookups backed by the oplus-ota catalog.

No guessed model/build combinations are generated here. A device is queryable
only when the installed oplus-ota catalog contains a matching model+region.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from oplus_ota import catalog
from oplus_ota.protocol import query

log = logging.getLogger(__name__)
VARIANTS = list(catalog.load())


def base_code(code: str) -> str:
    code = str(code or "").strip().upper()
    return code[:-2] if code.endswith("IN") else code


def _variant_model(v: Any) -> str:
    return str(getattr(v, "model", "") or "").strip().upper()


def _variant_region(v: Any) -> str:
    return str(getattr(v, "region", "") or "").strip().upper()


def _android_number(value: Any) -> int:
    if isinstance(value, int):
        return value
    match = re.search(r"\d+", str(value or ""))
    return int(match.group(0)) if match else 0


def supported_models() -> list[str]:
    """Model codes present in the upstream OTA catalog."""
    return sorted({m for m in (_variant_model(v) for v in VARIANTS) if m})


def model_variants(code: str, region: str | None = None) -> list[Any]:
    model = base_code(code)
    region = str(region or "").strip().upper()
    return [
        v for v in VARIANTS
        if _variant_model(v) == model and (not region or _variant_region(v) == region)
    ]


def regions(code: str) -> list[str]:
    """Return only regions explicitly present for this model in the OTA catalog."""
    available = sorted({_variant_region(v) for v in model_variants(code) if _variant_region(v)})
    if str(code).strip().upper().endswith("IN"):
        return ["IN"] if "IN" in available else []
    return available


def android_versions(code: str, region: str) -> list[int]:
    return sorted({
        _android_number(getattr(v, "android", 0))
        for v in model_variants(code, region)
        if _android_number(getattr(v, "android", 0)) > 0
    })


def package_name(code: str) -> str | None:
    names = sorted({
        str(getattr(v, "device", "") or "").strip()
        for v in model_variants(code)
        if str(getattr(v, "device", "") or "").strip()
    })
    return " / ".join(names) if names else None


def _select_variant(code: str, region: str, android: int | None = None) -> Any | None:
    candidates = model_variants(code, region)
    if not candidates:
        return None
    if android:
        exact = [v for v in candidates if _android_number(getattr(v, "android", 0)) == int(android)]
        if not exact:
            return None
        candidates = exact
    # Prefer stable/manual profiles, then the most specific/newest catalog row.
    candidates.sort(key=lambda v: (
        str(getattr(v, "req_mode", "manual")) != "manual",
        -_android_number(getattr(v, "android", 0)),
        str(getattr(v, "base_version", "")),
    ))
    return candidates[0]


def fetch_update_chain(
    code: str,
    region: str,
    current_android: int | None = None,
    from_ota_version: str | None = None,
    max_steps: int = 5,
) -> list[Any]:
    """Query sequential OTA offers, advancing from each returned OTA version.

    When ``from_ota_version`` is omitted, the upstream catalog's baseline for
    the selected Android generation is used. This is less exact than querying
    from the phone's own OTA version, so callers should offer that input.
    """
    model = base_code(code)
    region = str(region or "").strip().upper()
    if region not in regions(model):
        return []

    variant = _select_variant(model, region, current_android)
    if variant is None:
        return []

    start_version = str(from_ota_version or getattr(variant, "base_version", "") or "").strip()
    if not start_version or not start_version.startswith(model + "_"):
        return []

    try:
        limit = max(1, min(int(max_steps), 8))
    except (TypeError, ValueError):
        limit = 5

    chain: list[Any] = []
    seen = {start_version}
    current_version = start_version
    android = current_android or _android_number(getattr(variant, "android", 0))

    for step in range(limit):
        try:
            package = query(
                getattr(variant, "product"),
                current_version,
                getattr(variant, "server"),
                getattr(variant, "nv", ""),
                android,
                getattr(variant, "req_mode", "manual"),
            )
        except Exception as exc:
            log.info("OTA query stopped for %s/%s at step %s: %s", model, region, step + 1, type(exc).__name__)
            break

        next_version = str(getattr(package, "ota_version", "") or "").strip()
        package_url = str(getattr(package, "url", "") or "").strip()
        if not package_url:
            break

        # A repeated / missing OTA identifier cannot safely advance the chain.
        if next_version and next_version in seen:
            break

        chain.append(package)
        if not next_version:
            break

        seen.add(next_version)
        current_version = next_version

        returned_android = _android_number(getattr(package, "android", ""))
        if returned_android and returned_android != android:
            next_variant = _select_variant(model, region, returned_android)
            # Do not query a new Android generation with an old generation's profile.
            if next_variant is None:
                break
            variant = next_variant
            android = returned_android

    return chain


def latest(code: str, region: str, current_android: int | None = None):
    """Compatibility helper: return the first package from the selected branch."""
    chain = fetch_update_chain(code, region, current_android=current_android, max_steps=1)
    return chain[0] if chain else None


def major(ver: str) -> int:
    """Best-effort Android/ColorOS major parser retained for old DB entries."""
    text = str(ver or "")
    match = re.search(r"(?:ColorOS\s*|Realme\s*UI\s*|OxygenOS\s*|_|^)(1[3-8])(?=[._\s(]|$)", text, re.I)
    return int(match.group(1)) if match else 0


def next_version(versions: list[dict], current: int):
    """Choose the nearest higher major, or newest build in the current major."""
    def key(item):
        nums = re.findall(r"\d+", str(item.get("ver", "")).split("(")[0])
        return tuple(int(n) for n in nums[:6])

    newer = [x for x in versions if major(x.get("ver", "")) > current]
    if newer:
        step = min(major(x.get("ver", "")) for x in newer)
        return max((x for x in newer if major(x.get("ver", "")) == step), key=key)
    same = [x for x in versions if major(x.get("ver", "")) == current]
    return max(same, key=key) if same else None
