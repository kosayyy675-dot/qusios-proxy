from ota_fetch import latest

def fetch_live_ota(model, region="CN"):
    """Returns {url, ver, size} or None."""
    p = latest(model, region)
    if not p:
        return None
    return {"url": p.url, "ver": p.version or p.ota_version, "size": f"{p.size / 2**30:.2f} GB"}
