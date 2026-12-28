import subprocess, re, json

def fetch_live_ota(model, region="CN"):
    # Map region to oplus-ota region code & server
    r_map = {"CN": ("CN", "CN"), "GLO": ("GLO", "GL"), "EU": ("EU", "GL"), "IN": ("IN", "IN")}
    reg_code, srv = r_map.get(region.upper(), ("CN", "CN"))
    # Try branch A and C with mode 0 (manual/auto)
    for branch in ["A", "C", "F"]:
        cmd = ["oplus-ota", model, f"{model}_11.{branch}.01_0001_202401010000", "-r", reg_code, "-s", srv, "-m", "0"]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=15).stdout
            url_m = re.search(r"https?://[^\s\"'<>]+\.zip", out)
            if url_m:
                ver_m = re.search(r"(PJ|CPH|RMX)[A-Z0-9_.-]+", out)
                size_m = re.search(r"(\d+(?:\.\d+)?\s*(?:GB|MB))", out, re.I)
                return {
                    "url": url_m.group(0),
                    "ver": ver_m.group(0) if ver_m else f"{model} Official OTA",
                    "size": size_m.group(1) if size_m else "Full OTA"
                }
        except Exception:
            continue
    return None
