import os, requests, subprocess, threading
from urllib.parse import urlparse, quote
from flask import Flask, request, Response, stream_with_context, redirect

app = Flask(__name__)
ALLOWED = (".allawnfs.com", ".allawnos.com", ".allawntech.com")

def run_tg_bot():
    subprocess.run(["python", "bot.py"])
threading.Thread(target=run_tg_bot, daemon=True).start()

@app.route("/")
def home():
    return "qusiOS Direct OTA Proxy is Active!"

@app.route("/dl")
def download_proxy():
    url = request.args.get("url")
    if not url:
        return "Missing URL", 400
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not (p.hostname or "").endswith(ALLOWED):
        return "Forbidden", 403
    worker = os.environ.get("PROXY_URL")
    if worker:
        return redirect(worker + "?url=" + quote(url, safe=""))
    headers = {"userId": "oplus-ota|16002018", "User-Agent": "okhttp/3.12.12"}
    if "Range" in request.headers:
        headers["Range"] = request.headers["Range"]
    req = requests.get(url, headers=headers, stream=True, timeout=30)
    excluded = ["content-encoding", "content-length", "transfer-encoding", "connection", "content-disposition"]
    out = [(k, v) for k, v in req.raw.headers.items() if k.lower() not in excluded]
    if "Content-Length" in req.headers:
        out.append(("Content-Length", req.headers["Content-Length"]))
    out.append(("Content-Disposition", 'attachment; filename="ColorOS_OTA_Update.zip"'))
    return Response(stream_with_context(req.iter_content(chunk_size=65536)), status=req.status_code, headers=out)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
