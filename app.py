import fcntl
import os
import subprocess
import sys
import threading
import time
from urllib.parse import quote, urlparse, urljoin

import requests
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


@app.route("/")
def home():
    return "qusiOS Direct OTA Proxy is Active!"


@app.route("/health")
def health():
    return {"status": "ok", "service": "qusiOS OTA proxy"}, 200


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

    headers = {}
    if os.environ.get("OTA_CLIENT_HEADERS") == "1":
        headers = {"userId": VENDOR_USER_ID, "User-Agent": USER_AGENT}
    for header in ("Range", "If-Range"):
        if request.headers.get(header):
            headers[header] = request.headers[header]

    # Follow only a small number of HTTPS redirects that remain on vendor CDN domains.
    session = requests.Session()
    current = url
    response = None
    try:
        for _ in range(5):
            response = session.get(current, headers=headers, stream=True, timeout=(15, 60), allow_redirects=False)
            if response.status_code not in (301, 302, 303, 307, 308):
                break
            location = response.headers.get("Location")
            response.close()
            if not location:
                return "Invalid vendor redirect", 502
            current = urljoin(current, location)
            if not allowed_url(current):
                p = urlparse(current)  # show only scheme and host, never the signed query
                print("Blocked redirect:", p.scheme, p.hostname, flush=True)
                return f"Redirect outside allowed OTA domains: {p.scheme}://{p.hostname}", 403
        else:
            return "Too many redirects", 502

        excluded = {"content-encoding", "transfer-encoding", "connection", "keep-alive", "proxy-authenticate",
                    "proxy-authorization", "te", "trailers", "upgrade", "content-disposition"}
        out = [(k, v) for k, v in response.headers.items() if k.lower() not in excluded]
        out.append(("Content-Disposition", 'attachment; filename="OTA_Update.zip"'))
        if request.method == "HEAD":
            status = response.status_code
            response.close()
            return Response(status=status, headers=out)

        def generate():
            try:
                for chunk in response.raw.stream(amt=1024 * 256, decode_content=False):
                    if chunk:
                        yield chunk
            finally:
                response.close()
                session.close()

        return Response(stream_with_context(generate()), status=response.status_code, headers=out, direct_passthrough=True)
    except requests.RequestException:
        if response is not None:
            response.close()
        session.close()
        return "Vendor download request failed", 502


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
