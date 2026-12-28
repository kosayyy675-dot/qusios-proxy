export default {
  async fetch(request) {
    const url = new URL(request.url).searchParams.get("url");
    let host = "";
    try { host = new URL(url).hostname; } catch {}
    if (!host.endsWith(".allawnfs.com") && !host.endsWith(".allawnos.com") && !host.endsWith(".allawntech.com"))
      return new Response("Forbidden", { status: 403 });
    const headers = {"userId": "oplus-ota|16002018", "User-Agent": "okhttp/3.12.12"};
    const range = request.headers.get("Range");
    if (range) headers.Range = range;
    const r = await fetch(url, { headers });
    const out = new Headers(r.headers);
    out.set("Content-Disposition", 'attachment; filename="ColorOS_OTA_Update.zip"');
    return new Response(r.body, { status: r.status, headers: out });
  }
};
