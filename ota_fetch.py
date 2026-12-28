"""Catalog-backed OTA lookup helpers for OPPO, OnePlus and realme.

The upstream oplus-ota catalog is the source of model/region query profiles.
A catalog entry is not proof that a rollout is currently available: live query
results are the only source used for download offers.
"""
from __future__ import annotations

import logging
import os
import re
import time
import threading
from typing import Any
from urllib.parse import urlparse

import httpx

from oplus_ota import catalog
from oplus_ota.protocol import OtaError, query

log = logging.getLogger(__name__)
_CACHE_TTL = 45.0
DOMAINS = ("allawnfs.com", "allawnos.com", "allawntech.com")
_CACHE = {}
_CACHE_LOCK = threading.Lock()
try:
    VARIANTS = list(catalog.load())
except Exception:
    log.exception("Unable to load upstream OTA catalog")
    VARIANTS = []

CN_PREFIXES = ("PJ", "PH", "PK", "PG", "PF", "PE")
GLOBAL_REGIONS = {"GLO", "GL", "EU", "IN"}


def base_code(code: str) -> str:
    value = str(code or "").strip().upper()
    # Some catalog aliases append IN to the model code. The actual region is
    # still verified against the upstream variant list below.
    return value[:-2] if value.endswith("IN") and value[:-2].startswith("CPH") else value


def _get(obj: Any, key: str, default: Any = "") -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _model(v: Any) -> str:
    return str(_get(v, "model", "") or "").strip().upper()


def _region(v: Any) -> str:
    return str(_get(v, "region", "") or "").strip().upper()


def _android_number(value: Any) -> int:
    match = re.search(r"\d+", str(value or ""))
    return int(match.group()) if match else 0


def _usable(v: Any) -> bool:
    """Only expose profiles with the fields needed by protocol.query."""
    return all(str(_get(v, field, "") or "").strip() for field in ("product", "server", "base_version"))


def model_variants(code: str, region: str | None = None) -> list[Any]:
    model = base_code(code)
    wanted_region = str(region or "").strip().upper()
    return [v for v in VARIANTS if _model(v) == model and _usable(v)
            and (not wanted_region or _region(v) == wanted_region)]


def supported_models() -> list[str]:
    return sorted({_model(v) for v in VARIANTS if _model(v) and _usable(v)})


def regions(code: str) -> list[str]:
    model = base_code(code)
    available = {_region(v) for v in model_variants(model) if _region(v)}
    if model.startswith(CN_PREFIXES):
        available &= {"CN"}
    elif model.startswith("CPH"):
        available &= GLOBAL_REGIONS
    # RMX and OnePlus model families can have different region suffixes;
    # trust only explicit upstream model+region profiles for those.
    return sorted(available)


def android_versions(code: str, region: str) -> list[int]:
    return sorted({_android_number(_get(v, "android", 0)) for v in model_variants(code, region)
                   if _android_number(_get(v, "android", 0)) > 0})


def package_name(code: str) -> str | None:
    names = sorted({str(_get(v, "device", "") or "").strip() for v in model_variants(code)
                    if str(_get(v, "device", "") or "").strip()})
    return names[0] if names else None


def _select_variant(code: str, region: str, android: int | None = None) -> Any | None:
    candidates = model_variants(code, region)
    if android:
        candidates = [v for v in candidates if _android_number(_get(v, "android", 0)) == int(android)]
    if not candidates:
        return None
    candidates.sort(key=lambda v: (str(_get(v, "req_mode", "manual")) != "manual",
                                   -_android_number(_get(v, "android", 0)),
                                   str(_get(v, "base_version", ""))))
    return candidates[0]


class BadQuery(ValueError):
    pass


_INFLIGHT: dict = {}
RETRIES = 3
BACKOFF = 1.0


def valid_start(model: str, region: str, ota_version: str) -> bool:
    """The prefix is the model, optionally followed by the region NV id."""
    nv = catalog.REGIONS.get(region, ("", ""))[0]
    prefix = str(ota_version or "").split("_", 1)[0].upper()
    return "_" in str(ota_version) and prefix in {model, model + nv}


def build_key(ota_version: str):
    """Orderable key for MODEL_11.H.01_0001_202501010000, else None."""
    m = re.fullmatch(r"[A-Z0-9]+_(\d+)\.([A-Z])\.(\d+)_(\d+)_(\d+)", str(ota_version).upper())
    if not m:
        return None
    a, letter, b, c, stamp = m.groups()
    return int(a), letter, int(b), int(c), int(stamp)


def vendor_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == d or host.endswith("." + d) for d in DOMAINS)


_RATE_LOCK = threading.Lock()
_LAST_QUERY = 0.0
MIN_INTERVAL = float(os.environ.get("OTA_MIN_INTERVAL", "1.0"))


def _throttle():
    """At most one vendor query per MIN_INTERVAL seconds in this process."""
    global _LAST_QUERY
    with _RATE_LOCK:
        wait = _LAST_QUERY + MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _LAST_QUERY = time.monotonic()


def _query_with_retry(*args):
    for attempt in range(RETRIES):
        try:
            _throttle()
            return query(*args)
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", 0)
            if (status and status < 500 and status != 429) or attempt == RETRIES - 1:
                raise
            time.sleep(BACKOFF * 2 ** attempt)


def check_chain(code, region, current_android=None, from_ota_version=None, max_steps=5):
    """Return (status, packages). Status: ok, no_update, network_error, server_error, unsupported."""
    model, region = base_code(code), str(region or "").strip().upper()
    limit = max(1, min(int(max_steps or 5), 8))
    variant = _select_variant(model, region, current_android) if region in regions(model) else None
    if variant is None:
        return "unsupported", []
    start = str(from_ota_version or variant.base_version).strip().upper()
    if not valid_start(model, region, start):
        return "unsupported", []
    key = (model, region, int(current_android or 0), start, limit)
    with _CACHE_LOCK:
        lock = _INFLIGHT.setdefault(key, threading.Lock())
    with lock:  # identical concurrent requests wait and then hit the cache
        cached = _CACHE.get(key)
        if cached and time.monotonic() - cached[0] < _CACHE_TTL:
            return cached[1], list(cached[2])
        status, chain = _walk(variant, model, region, current_android, start, limit)
        if status in ("ok", "no_update"):
            with _CACHE_LOCK:
                if len(_CACHE) >= 256:
                    _CACHE.clear()
                _CACHE[key] = (time.monotonic(), status, list(chain))
    return status, chain


def _walk(variant, model, region, current_android, start, limit):
    chain, seen, current = [], {start}, start
    android = int(current_android or variant.android)
    for _ in range(limit):
        try:
            package = _query_with_retry(variant.product, current, variant.server,
                                        variant.nv, android, variant.req_mode)
        except OtaError as exc:
            log.info("No offer for %s/%s: %s", model, region, exc)
            none = "no update" in str(exc) or "check failed" in str(exc)
            return ("ok" if chain else "no_update" if none else "server_error"), chain
        except httpx.HTTPError as exc:
            log.warning("Network error for %s/%s: %s", model, region, type(exc).__name__)
            return ("ok" if chain else "network_error"), chain
        except Exception as exc:
            log.warning("Query failed for %s/%s: %s", model, region, type(exc).__name__)
            return ("ok" if chain else "server_error"), chain
        new = str(package.ota_version or "").strip()
        if not new or new in seen:
            break
        old_key, new_key = build_key(current), build_key(new)
        if old_key and new_key and new_key <= old_key:
            break  # never offer the same or an older build
        offered = _android_number(package.android)
        if current_android and offered and offered < int(current_android):
            break  # never offer an older Android than the phone runs
        if not vendor_url(str(package.url or "")):
            return ("ok" if chain else "server_error"), chain
        chain.append(package)
        seen.add(new)
        current = new
        returned = _android_number(package.android)
        if returned and returned != android:
            nxt = _select_variant(model, region, returned)
            if nxt is None:
                break
            variant, android = nxt, returned
    return ("ok" if chain else "no_update"), chain


def fetch_update_chain(code, region, current_android=None, from_ota_version=None, max_steps=5):
    return check_chain(code, region, current_android, from_ota_version, max_steps)[1]


def latest(code: str, region: str, current_android: int | None = None):
    chain = fetch_update_chain(code, region, current_android=current_android, max_steps=1)
    return chain[0] if chain else None


LETTER_ANDROID = {"A": 13, "C": 14, "F": 15, "H": 16}


def manual_query(model, region, ota_version):
    """Query any model with a real build read from the phone. Returns (status, package)."""
    model, region = model.strip().upper(), region.strip().upper()
    ota_version = ota_version.strip().upper()
    if region not in catalog.REGIONS or not valid_start(model, region, ota_version) or not build_key(ota_version):
        return "bad_input", None
    nv, server = catalog.REGIONS[region]
    android = LETTER_ANDROID.get(build_key(ota_version)[1], 16)
    try:
        p = _query_with_retry(model, ota_version, server, nv, android, "manual")
    except OtaError as exc:
        none = "no update" in str(exc) or "check failed" in str(exc)
        return ("no_update" if none else "server_error"), None
    except httpx.HTTPError:
        return "network_error", None
    except Exception:
        log.exception("Manual query failed")
        return "server_error", None
    new = build_key(p.ota_version)
    offered = _android_number(p.android)
    if (new and new <= build_key(ota_version)) or (offered and offered < android):
        return "no_update", None
    return ("ok", p) if vendor_url(str(p.url or "")) else ("server_error", None)


BRANCHES = (("A", 13), ("C", 14), ("F", 15), ("H", 16), ("J", 16))


def scan_branches(model, region):
    """Ask for the latest full package of every branch from a baseline version.
    Returns (status, packages ordered from oldest to newest)."""
    model, region = model.strip().upper(), region.strip().upper()
    if region not in catalog.REGIONS or not re.fullmatch(r"[A-Z0-9]{5,12}", model):
        return "bad_input", []
    nv, server = catalog.REGIONS[region]
    suffix = {"IN": "IN", "EU": "EEA"}.get(region)
    found, errors = {}, []
    for product in [model] + ([model + suffix] if suffix else []):
        for letter, android in BRANCHES:
            base = f"{model}{nv}_11.{letter}.01_0001_100001010000"
            try:
                p = _query_with_retry(product, base, server, nv, android, "manual")
            except OtaError as exc:
                if not ("no update" in str(exc) or "check failed" in str(exc)):
                    errors.append("server_error")
                continue
            except httpx.HTTPError:
                errors.append("network_error")
                if errors.count("network_error") >= 2:
                    return ("ok" if found else "network_error"), _ordered(found)
                continue
            except Exception:
                log.exception("Branch query failed")
                errors.append("server_error")
                continue
            if vendor_url(str(p.url or "")):
                found[p.ota_version] = p
        if found:
            break
    if found:
        return "ok", _ordered(found)
    return (errors[0] if errors else "no_update"), []


def _ordered(found):
    return sorted(found.values(), key=lambda p: (_android_number(p.android), build_key(p.ota_version) or ()))


def status_of(code: str) -> str:
    """Supported / Unverified / Unsupported (catalog support, not rollout availability)."""
    if regions(code):
        return "Supported"
    return "Unverified" if model_variants(code) else "Unsupported"


def major(ver: str) -> int:
    match = re.search(r"(?:ColorOS\s*|Realme\s*UI\s*|OxygenOS\s*|_|^)(1[3-8])(?=[._\s(]|$)", str(ver or ""), re.I)
    return int(match.group(1)) if match else 0


def next_version(versions: list[dict], current: int):
    """Legacy manual-link selector; do not use it to infer a live OTA chain."""
    same = [x for x in versions if major(x.get("ver", "")) == current]
    if same:
        return max(same, key=lambda x: tuple(int(n) for n in re.findall(r"\d+", str(x.get("ver", "")))[:6]))
    newer = [x for x in versions if major(x.get("ver", "")) > current]
    return min(newer, key=lambda x: major(x.get("ver", ""))) if newer else None
