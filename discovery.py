"""QUSIOS OTA Discovery: live queries for catalog profiles or user-supplied builds.

Only what a server actually answered is recorded. A failed query is
"inconclusive", never "unsupported".
"""
import argparse, asyncio, json, os, threading, time

import ota_fetch as of
from oplus_ota.config import SERVERS

REGISTRY = "ota_registry.json"
TTL = 6 * 3600
STOP_AFTER_FAILURES = 5
_LOCK = threading.Lock()


def load():
    if not os.path.exists(REGISTRY):
        return {}
    with open(REGISTRY, encoding="utf-8") as f:
        return json.load(f)


def classify(package, previous_android=0, previous_patch=""):
    """Derived by comparing two answers; the server does not label update types."""
    android = of._android_number(package.android)
    if previous_android and android > previous_android:
        return "Major"
    if previous_patch and package.security_patch > previous_patch and android == previous_android:
        return "Security patch"
    return "Unclassified"


def record(model, region, status, packages=()):
    """packages: dicts or library Package objects. Returns the stored entry."""
    with _LOCK:
        db = load()
        key = f"{of.base_code(model)}:{region}"
        entry = db.get(key, {})
        outcome = {"ok": "verified_update", "no_update": "answered_no_offer"}.get(status, "inconclusive")
        # a later failure never erases an earlier real answer
        if outcome != "inconclusive" or entry.get("state") in (None, "inconclusive"):
            entry["state"] = outcome
        entry["last_status"], entry["checked_at"] = status, int(time.time())
        get = lambda p, n: p.get(n, "") if isinstance(p, dict) else getattr(p, n, "")
        if packages:
            entry["packages"] = [{n: get(p, n) for n in
                                  ("ota_version", "android", "security_patch", "published", "md5")}
                                 for p in packages]  # signed URLs expire, so none is stored
        db[key] = entry
        with open(REGISTRY + ".tmp", "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2)
        os.replace(REGISTRY + ".tmp", REGISTRY)
        return entry


def candidates(region=None):
    """(model, region) pairs that have a query profile. Not proof of support."""
    return [(m, r) for m in of.supported_models() for r in of.regions(m)
            if region in (None, r)]


def probe(model, region, build=None, android=None, max_steps=3):
    status, packages = of.check_chain(model, region, android, build, max_steps)
    if status != "unsupported":
        record(model, region, status, packages)
    return status, packages


async def scan(region=None, limit=20, concurrency=2):
    db, now = load(), time.time()
    todo = [(m, r) for m, r in candidates(region)
            if now - db.get(f"{m}:{r}", {}).get("checked_at", 0) > TTL
            or db[f"{m}:{r}"]["state"] == "inconclusive"][:limit]
    gate, failures, results = asyncio.Semaphore(concurrency), 0, {}

    async def one(model, reg):
        nonlocal failures
        async with gate:
            if failures >= STOP_AFTER_FAILURES:
                return
            status, _ = await asyncio.to_thread(probe, model, reg, None, None, 1)
            failures = failures + 1 if status in ("network_error", "server_error") else 0
            results[(model, reg)] = status

    await asyncio.gather(*(one(m, r) for m, r in todo))
    if failures >= STOP_AFTER_FAILURES:
        print("Stopped: repeated failures (blocked, rate limited or offline).")
    return results


def report():
    db, pairs = load(), candidates()
    count = lambda s: sum(v["state"] == s for v in db.values())
    return "\n".join([
        "Servers: " + ", ".join(f"{k}={v.url}" for k, v in SERVERS.items()),
        f"Models with a query profile: {len({m for m, _ in pairs})} ({len(pairs)} model/region pairs)",
        f"Verified with an update: {count('verified_update')}",
        f"Server answered, no offer: {count('answered_no_offer')}",
        f"Inconclusive: {count('inconclusive')}",
        f"Not tested: {sum(f'{m}:{r}' not in db for m, r in pairs)}",
    ])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe"); p.add_argument("model"); p.add_argument("region")
    p.add_argument("--build"); p.add_argument("--android", type=int)
    s = sub.add_parser("scan"); s.add_argument("--region"); s.add_argument("--limit", type=int, default=20)
    sub.add_parser("report")
    a = ap.parse_args()
    if a.cmd == "probe":
        status, pk = probe(a.model.upper(), a.region.upper(), a.build, a.android)
        print(status)
        android, patch = a.android or 0, ""
        for x in pk:
            print(x.ota_version, x.android, x.security_patch, f"{x.size / 2**30:.2f} GB",
                  classify(x, android, patch))
            android, patch = of._android_number(x.android), x.security_patch
    elif a.cmd == "scan":
        for k, v in asyncio.run(scan(a.region and a.region.upper(), a.limit)).items():
            print(*k, v)
        print(report())
    else:
        print(report())
