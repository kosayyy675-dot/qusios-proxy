"""QUSIOS downloader (Termux): resume, fresh link on expiry, MD5 check.

    python tools/qdl.py PJY110 CN
"""
import hashlib, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
from oplus_ota.protocol import DOWNLOAD_HEADERS
from ota_fetch import scan_branches

OUT = os.path.expanduser("~/storage/downloads")


def find(model, region, ota_version=None):
    status, found = scan_branches(model, region)
    if not found:
        sys.exit(f"No package: {status}")
    if ota_version:
        return next((p for p in found if p.ota_version == ota_version), None)
    for i, p in enumerate(found, 1):
        print(f"{i}. {p.version}  {p.android}  {p.size / 2**30:.2f} GB")
    choice = input("Number: ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(found):
        sys.exit("Invalid choice")
    return found[int(choice) - 1]


def md5_of(path):
    digest = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(model, region, pkg, path, tries=30):
    failures = 0
    while failures < tries:
        have = os.path.getsize(path) if os.path.exists(path) else 0
        if pkg.size and have >= pkg.size:
            return True
        try:
            headers = dict(DOWNLOAD_HEADERS, Range=f"bytes={have}-")
            with requests.get(pkg.url, headers=headers, stream=True, timeout=(15, 60)) as r:
                if r.status_code in (403, 404, 410):
                    print("\nLink rejected or expired, asking for a new one...")
                    pkg = find(model, region, pkg.ota_version) or sys.exit("Package no longer offered")
                    failures += 1
                    time.sleep(3)
                    continue
                if r.status_code != 206 and not (r.status_code == 200 and have == 0):
                    raise requests.HTTPError(f"HTTP {r.status_code}")
                with open(path, "ab") as f:
                    for block in r.iter_content(1 << 18):
                        f.write(block)
                        have += len(block)
                        print(f"\r{have / 2**30:.2f} / {pkg.size / 2**30:.2f} GB", end="", flush=True)
            if not pkg.size:
                return True
            failures = 0 if os.path.getsize(path) > 0 else failures + 1
        except (requests.RequestException, OSError) as exc:
            failures += 1
            print(f"\nRetry {failures}: {type(exc).__name__}")
            time.sleep(min(failures * 2, 30))
    return False


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    model, region = sys.argv[1].upper(), sys.argv[2].upper()
    if not os.path.isdir(OUT):
        sys.exit("Run first: termux-setup-storage")
    pkg = find(model, region)
    path = os.path.join(OUT, f"{model}_{region}_{pkg.ota_version}.zip")
    if not download(model, region, pkg, path):
        sys.exit("\nStopped. Run the same command again to resume.")
    print("\nChecking MD5...")
    if pkg.md5 and md5_of(path).lower() != pkg.md5.lower():
        os.replace(path, path + ".bad")
        sys.exit("MD5 mismatch: do not install this file.")
    print(("OK: " if pkg.md5 else "Done (no MD5 from server): ") + path)


if __name__ == "__main__":
    main()
