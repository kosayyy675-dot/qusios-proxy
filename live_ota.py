from oplus_ota import catalog
from oplus_ota.protocol import query

# used only for models missing from the package catalog: (firmware letter, Android)
GUESSES = [("H", 16), ("F", 15), ("C", 14), ("A", 13)]

def _attempts(model, region):
    for v in catalog.find(model, region):
        yield v.product, v.base_version, v.server, v.nv, v.android, v.req_mode
    nv, server = catalog.REGIONS.get(region, ("", "CN"))
    for letter, android in GUESSES:
        yield model, f"{model}{nv}_11.{letter}.01_0001_100001010000", server, nv, android, "manual"

def fetch_live_ota(model, region="CN"):
    """Ask OPPO's server for the newest full package. Returns {url, ver, size} or None."""
    for args in _attempts(model, region):
        try:
            p = query(*args)
            return {"url": p.url, "ver": p.version or p.ota_version, "size": f"{p.size / 2**30:.2f} GB"}
        except Exception as e:
            print("OTA:", model, region, e)
    return None
