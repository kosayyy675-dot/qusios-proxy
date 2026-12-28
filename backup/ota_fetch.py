import re
from oplus_ota import catalog
from oplus_ota.protocol import query

VARIANTS = catalog.load()
CN_PREFIX = ("PJ", "PH", "PG", "PF", "PE", "PK")
CN_RMX = {"RMX3800"}  # Chinese realme codes not covered by the catalog

# used only for models missing from the package catalog: (firmware letter, Android)
GUESSES = [("H", 16), ("F", 15), ("C", 14)]

def base_code(code):
    return code.removesuffix("IN")

def regions(code):
    """Regions a model may be queried in."""
    base = base_code(code)
    listed = {v.region for v in VARIANTS if v.model == base}
    if base.startswith(CN_PREFIX) or base in CN_RMX or listed == {"CN"}:
        return ["CN"]
    if code.endswith("IN"):
        return ["IN"]
    return ["GLO", "EU", "IN"]

def package_name(code):
    names = sorted({v.device for v in VARIANTS if v.model == base_code(code)})
    return " / ".join(names) if names else None

def _attempts(model, region):
    listed = sorted((v for v in VARIANTS if v.model == model and v.region == region),
                    key=lambda v: v.android, reverse=True)
    for v in listed:
        yield v.product, v.base_version, v.server, v.nv, v.android, v.req_mode
    if not listed:
        nv, server = catalog.REGIONS.get(region, ("", "GL"))
        for letter, android in GUESSES:
            yield model, f"{model}{nv}_11.{letter}.01_0001_100001010000", server, nv, android, "manual"

def latest(code, region):
    """Newest full package from OPPO's server, or None."""
    for args in _attempts(base_code(code), region):
        try:
            return query(*args)
        except Exception as e:
            print("OTA:", code, region, e)
    return None

def major(ver):
    """ColorOS major (13-17) from a version label, else 0."""
    m = re.search(r"(?:ColorOS\s*|_|^)(1[3-7])(?=[._\s(]|$)", ver, re.I)
    return int(m.group(1)) if m else 0

def next_version(versions, current):
    """The oldest major above the current one; else the newest build of the current major."""
    key = lambda x: tuple(int(n) for n in re.findall(r"\d+", x["ver"].split("(")[0].split("_", 1)[-1])[:4])
    newer = [x for x in versions if major(x["ver"]) > current]
    if newer:
        step = min(major(x["ver"]) for x in newer)
        return max((x for x in newer if major(x["ver"]) == step), key=key)
    same = [x for x in versions if major(x["ver"]) == current]
    return max(same, key=key) if same else None
