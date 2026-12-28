const ALLOWED_DOMAINS = ["allawnfs.com", "allawnos.com", "allawntech.com"];
const USER_AGENT = "okhttp/3.12.12";
const VENDOR_USER_ID = "oplus-ota|16002018";

function isAllowed(value) {
  try {
    const u = new URL(value);
    return u.protocol === "https:" && ALLOWED_DOMAINS.some(
      d => u.hostname === d || u.hostname.endsWith("." + d)
    );
  } catch (_) {
    return false;
  }
}

export default {
  async fetch(request, env = {}) {
    if (!["GET", "HEAD"].includes(request.method))
      return new Response("Method not allowed", { status: 405, headers: { Allow: "GET, HEAD" } });

    const source = new URL(request.url).searchParams.get("url") || "";
    if (!isAllowed(source)) return new Response("Invalid OTA URL", { status: 403 });

    const headers = new Headers();
    if (env.OTA_CLIENT_HEADERS === "1") {
      headers.set("User-Agent", USER_AGENT);
      headers.set("userId", VENDOR_USER_ID);
    }
    for (const name of ["Range", "If-Range"]) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }

    let target = source;
    let upstream;
    for (let i = 0; i < 5; i++) {
      upstream = await fetch(target, { method: request.method, headers, redirect: "manual" });
      if (![301, 302, 303, 307, 308].includes(upstream.status)) break;
      const location = upstream.headers.get("Location");
      if (!location) return new Response("Invalid vendor redirect", { status: 502 });
      target = new URL(location, target).toString();
      if (!isAllowed(target)) return new Response("Redirect outside allowed OTA domains", { status: 403 });
    }
    if (!upstream || [301, 302, 303, 307, 308].includes(upstream.status))
      return new Response("Too many redirects", { status: 502 });

    const out = new Headers(upstream.headers);
    for (const name of ["connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade"])
      out.delete(name);
    out.set("Content-Disposition", 'attachment; filename="OTA_Update.zip"');
    out.set("X-Content-Type-Options", "nosniff");
    return new Response(upstream.body, { status: upstream.status, headers: out });
  }
};
