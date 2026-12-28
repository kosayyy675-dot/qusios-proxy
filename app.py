import os, requests
from flask import Flask, request, Response, stream_with_context

app = Flask(__name__)

import subprocess, threading
def run_tg_bot():
    subprocess.run(["python", "bot.py"])
threading.Thread(target=run_tg_bot, daemon=True).start()

@app.route("/")
def home():
    return "qusiOS Direct OTA Proxy is Active!"

@app.route("/dl")
def download_proxy():
    target_url = request.args.get("url")
    if not target_url:
        return "Missing URL", 400
    headers = {"User-Agent": "Dalvik/2.1.0 (Linux; U; Android 15; PJY110 Build/AP3A.240617.008)"}
    if "Range" in request.headers:
        headers["Range"] = request.headers["Range"]
    req = requests.get(target_url, headers=headers, stream=True, allow_redirects=True, timeout=30)
    excluded = ["content-encoding", "content-length", "transfer-encoding", "connection"]
    resp_headers = [(k, v) for k, v in req.raw.headers.items() if k.lower() not in excluded]
    if "Content-Length" in req.headers:
        resp_headers.append(("Content-Length", req.headers["Content-Length"]))
    resp_headers.append(("Content-Disposition", 'attachment; filename="ColorOS_OTA_Update.zip"'))
    return Response(stream_with_context(req.iter_content(chunk_size=65536)), status=req.status_code, headers=resp_headers)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
