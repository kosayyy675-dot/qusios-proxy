import fcntl
import os
import re
import subprocess
import sys
import threading
import time
from urllib.parse import quote, urlparse, urljoin

import requests
import urllib3
from flask import Flask, request, Response, stream_with_context, redirect

app = Flask(__name__)
ALLOWED_DOMAINS = ("allawnfs.com", "allawnofs.com", "allawnos.com", "allawntech.com")
USER_AGENT = "okhttp/3.12.12"
VENDOR_USER_ID = "oplus-ota|16002018"


def allowed_url(value):
    try:
        if not value or "\\" in value:
            return False
        parsed = urlparse(value)
        if parsed.username or parsed.password:
            return False
        host = (parsed.hostname or "").lower()
        return parsed.scheme == "https" and any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS)
    except Exception:
        return False


def run_tg_bot():
    # The lock keeps a single bot even with several web workers on one instance.
    lock = open("/tmp/qusios_bot.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    delay = 5
    while True:
        subprocess.run([sys.executable, "bot.py"], check=False)
        time.sleep(delay)
        delay = min(delay * 2, 300)


if os.environ.get("RUN_BOT", "1") == "1":
    threading.Thread(target=run_tg_bot, daemon=True).start()


CHUNK = max(1, int(os.environ.get("DL_CHUNK_MB", "4"))) * 1024 * 1024


class ProxyError(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.message, self.status = message, status


def open_vendor(session, url, headers):
    """GET with redirects followed only inside the allowed vendor domains."""
    current = url
    for _ in range(5):
        response = session.get(current, headers=headers, stream=True, timeout=(15, 60), allow_redirects=False)
        if response.status_code not in (301, 302, 303, 307, 308):
            return response, current
        location = response.headers.get("Location")
        response.close()
        if not location:
            raise ProxyError("Invalid vendor redirect", 502)
        current = urljoin(current, location)
        if not allowed_url(current):
            p = urlparse(current)  # show only scheme and host, never the signed query
            print("Blocked redirect:", p.scheme, p.hostname, flush=True)
            raise ProxyError(f"Redirect outside allowed OTA domains: {p.scheme}://{p.hostname}", 403)
    raise ProxyError("Too many redirects", 502)


@app.route("/")
def home():
    return "qusiOS Direct OTA Proxy is Active!"


@app.route("/health")
def health():
    return {"status": "ok", "service": "qusiOS OTA proxy"}, 200


_FRESH: dict = {}
_FRESH_LOCK = threading.Lock()


def fresh_packages(model, region):
    """Ask the vendor at click time, so a shared link never carries an expired URL."""
    from ota_fetch import scan_branches
    with _FRESH_LOCK:  # one scan at a time protects the vendor from floods
        hit = _FRESH.get((model, region))
        if hit and time.monotonic() - hit[0] < 300:
            return hit[1]
        status, found = scan_branches(model, region)
        if status == "ok":
            if len(_FRESH) >= 200:
                _FRESH.clear()
            _FRESH[(model, region)] = (time.monotonic(), found)
        return found


@app.route("/get/<model>/<region>/<int:android>")
def get_fresh(model, region, android):
    model, region = model.upper(), region.upper()
    if not re.fullmatch(r"[A-Z0-9]{5,12}", model) or not re.fullmatch(r"[A-Z]{2,4}", region):
        return "Bad model or region", 400
    matches = [p for p in fresh_packages(model, region)
               if re.sub(r"\D", "", str(p.android)) == str(android)]
    if not matches:
        return "No package offered by the vendor right now", 404
    return redirect("/dl?url=" + quote(matches[-1].url, safe=""))


@app.route("/dl", methods=["GET", "HEAD"])
def download_proxy():
    url = request.args.get("url", "", type=str)
    if not allowed_url(url):
        return "Invalid or unsupported OTA URL", 403

    worker = os.environ.get("PROXY_URL", "").strip()
    if worker:
        if not worker.startswith("https://"):
            return "Invalid proxy configuration", 500
        return redirect(worker + ("&" if "?" in worker else "?") + "url=" + quote(url, safe=""), code=302)

    headers = {"Accept-Encoding": "identity"}
    if os.environ.get("OTA_CLIENT_HEADERS") == "1":
        headers.update({"userId": VENDOR_USER_ID, "User-Agent": USER_AGENT})

    # Like a download manager: many short Range requests, one response to the client.
    client_range = request.headers.get("Range", "")
    wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", client_range or "bytes=0-")
    is_cn = "-cn." in (urlparse(url).hostname or "")
    chunked = bool(wanted) and (is_cn or not client_range)
    start = int(wanted[1]) if chunked else 0
    stop = int(wanted[2]) if chunked and wanted[2] else None
    if chunked and stop is not None and stop < start:
        chunked, start, stop = False, 0, None

    first_headers = dict(headers)
    if chunked:
        end = start + CHUNK - 1
        first_headers["Range"] = f"bytes={start}-{end if stop is None else min(end, stop)}"
    else:
        for name in ("Range", "If-Range"):
            if request.headers.get(name):
                first_headers[name] = request.headers[name]

    session = requests.Session()
    started = time.monotonic()
    try:
        response, final = open_vendor(session, url, first_headers)
    except ProxyError as exc:
        session.close()
        return exc.message, exc.status
    except requests.RequestException:
        session.close()
        return "Vendor download request failed", 502
    print(f"dl {urlparse(final).hostname} status={response.status_code} "
          f"wait={time.monotonic() - started:.1f}s chunked={chunked}", flush=True)

    excluded = {"content-encoding", "transfer-encoding", "connection", "keep-alive", "proxy-authenticate",
                "proxy-authorization", "te", "trailers", "upgrade", "content-disposition"}
    out = [(k, v) for k, v in response.headers.items() if k.lower() not in excluded]
    out.append(("Content-Disposition", 'attachment; filename="OTA_Update.zip"'))
    status = response.status_code

    total = None
    if chunked and status == 206:
        got = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
        if not got or int(got[1]) != start:
            response.close()
            session.close()
            return "Vendor returned an unexpected range", 502
        total = int(got[3])
        stop = total - 1 if stop is None else min(stop, total - 1)
        out = [(k, v) for k, v in out if k.lower() not in ("content-range", "content-length", "accept-ranges")]
        out += [("Content-Length", str(stop - start + 1)), ("Accept-Ranges", "bytes")]
        if client_range:
            out.append(("Content-Range", f"bytes {start}-{stop}/{total}"))
        else:
            status = 200

    if request.method == "HEAD":
        response.close()
        session.close()
        return Response(status=status, headers=out)

    def plain():
        try:
            yield from response.raw.stream(amt=1024 * 256, decode_content=False)
        finally:
            response.close()
            session.close()

    def chunks():
        current, position, failures = response, start, 0
        try:
            while position <= stop:
                before = position
                try:
                    if current is None:
                        h = dict(headers, Range=f"bytes={position}-{min(position + CHUNK - 1, stop)}")
                        current, _ = open_vendor(session, url, h)
                        expected = f"bytes {position}-"
                        rng = current.headers.get("Content-Range", "")
                        if current.status_code != 206 or not rng.startswith(expected) or not rng.endswith(f"/{total}"):
                            raise ProxyError("unexpected chunk", 502)
                    for piece in current.raw.stream(amt=1024 * 256, decode_content=False):
                        piece = piece[:stop - position + 1]
                        position += len(piece)
                        if piece:
                            yield piece
                except (requests.RequestException, urllib3.exceptions.HTTPError, ProxyError) as exc:
                    print(f"dl chunk at {position} failed: {type(exc).__name__}", flush=True)
                finally:
                    if current is not None:
                        current.close()
                    current = None
                failures = 0 if position > before else failures + 1
                if failures >= 3:
                    # Abort so the browser sees an incomplete file and can resume it.
                    raise IOError("vendor download stopped")
                if failures:
                    time.sleep(failures)
        finally:
            session.close()

    body = chunks() if total is not None else plain()
    return Response(stream_with_context(body), status=status, headers=out, direct_passthrough=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
