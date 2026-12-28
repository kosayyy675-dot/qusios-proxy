QUSIOS — OTA engine refresh
===========================

This archive keeps the Flask/Render entry point, Telegram bot, Gemini history,
admin commands, firmware history file, and Cloudflare Worker. OTA model menus
are now generated at startup from queryable profiles in the installed
oplus-ota catalog. The static devices_catalog.json is intentionally empty:
it is rebuilt from upstream profiles instead of trusting stale hand-entered
model names.

IMPORTANT SUPPORT LIMIT
-----------------------
A model in the upstream oplus-ota catalog means a query profile exists. It does
NOT prove a new OTA rollout is currently available or that every build has an
offer. Only a successful live vendor query returns a download offer. The bot
never invents intermediate builds, beta/hidden labels, or ARB safety status.
Those fields are displayed only when the upstream response explicitly supplies
them. A direct major upgrade returned by the vendor is not expanded into fake
security updates.

OTA behavior
------------
- Models and regions come from usable upstream profiles (model, region,
  product, server, and base OTA version).
- CPH profiles are restricted to GLO/EU/IN; Chinese OPPO prefixes PJ/PH/PK/PG/
  PF/PE are restricted to CN. Other families use explicit upstream region
  profiles; no guessed region buttons are created.
- User may provide the exact current OTA Version identifier. This is the most
  accurate query start. The general lookup uses the upstream catalog baseline
  and is explicitly less specific.
- Sequential queries advance only with the exact ota_version returned by the
  vendor. Maximum chain length is capped at 5 in the bot (8 hard cap in engine).
- Vendor URLs must be HTTPS and belong to allawnfs.com, allawnos.com, or
  allawntech.com. Manual database links are retained for history but are not
  automatically offered because their region, build compatibility, and expiry
  cannot be verified.

Telegram UI and access
----------------------
- Brand lists are generated from the live queryable catalog, with paging.
- Search supports device names and model codes.
- Channel membership is enforced. If Telegram cannot verify membership, access
  is denied rather than silently bypassing the gate. The bot must be an admin
  of @os_to_update (or have permission to inspect members) for reliable checks.
- /stats, /add, and admin notifications are restricted to ADMIN_ID.
- /add accepts only HTTPS links from the allowlisted OTA domains.

Render environment variables
----------------------------
Required:
  BOT_TOKEN       Telegram bot token
  ADMIN_ID        Numeric Telegram user ID of the administrator
  GEMINI_KEY      Gemini API key

Optional:
  PUBLIC_BASE_URL  Public Render service URL, e.g. https://your-service.onrender.com
  PROXY_URL        Full Cloudflare Worker URL (without a pre-filled url= value)
  GITHUB_REPO / GITHUB_TOKEN if your separate GitHub persistence integration uses them

Do not put tokens or API keys in source files or ZIP archives.

Deployment
----------
1. Back up the current Render deployment and persistent data files.
2. Extract the ZIP into the project directory in Termux, preserving the same
   file names and app.py entry point.
3. Keep Render start command compatible with your existing deployment. For
   Gunicorn, use: gunicorn app:app
4. Set the environment variables above. If using Cloudflare, set PROXY_URL to
   the Worker endpoint and deploy worker.js to Cloudflare Workers.
5. Ensure the bot is an administrator in @os_to_update.
6. Restart Render and inspect logs. At startup, the bot will rebuild
   devices_catalog.json from installed oplus-ota profiles.

Validation performed in this workspace
---------------------------------------
- Python syntax compilation passed for all project Python files.
- Mocked OTA tests passed for CPH region restriction, Chinese CN restriction,
  explicit OnePlus catalog regions, sequential advancement, and vendor-domain
  URL validation.
- ZIP integrity checked after packaging.

Not tested here
---------------
- Live OPPO/OnePlus/realme vendor endpoints (network unavailable here).
- Actual Render deployment, Telegram channel permissions, Gemini API, or live
  Cloudflare Worker execution.
- Current rollout availability for any individual model/build/region.
