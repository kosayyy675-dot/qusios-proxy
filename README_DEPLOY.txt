qusiOS OTA Bot — OTA engine update
=================================

This release preserves the supplied bot, AI assistant, Telegram menus, admin
commands, Flask proxy, and Cloudflare Worker. It updates OTA lookup behavior.

OTA catalog and device list
---------------------------
- At bot startup, devices_catalog.json is rebuilt from models present in the
  installed oplus-ota catalog. Model names and supported regions are taken from
  that catalog; generic/unrecognized entries are not shown in the bot.
- The bot offers only regions actually listed for that model. It no longer
  guesses CN/GLO/EU/IN support or fabricates firmware build IDs for missing
  models.
- A model appearing in the upstream catalog means it has a query profile; it
  does NOT guarantee that a new update is currently available. A server may
  correctly report no update because the phone is current, a rollout is staged,
  or the queried build/region has no offer.

Sequential OTA lookup
---------------------
1. The user chooses the phone, its real catalog region, and Android generation.
2. The bot asks for the exact current OTA Version identifier when available.
3. The query uses that identifier as the starting build, then queries again
   from each OTA version returned by the vendor, up to five consecutive offers.
4. Each result displays the version, package size, Android version, and security
   patch when supplied by the server.
5. If the user does not know the exact OTA Version, the bot offers a catalog-
   baseline lookup. This is less specific to the user's installed build and is
   labelled as such.

Important: the server may offer a direct major upgrade. The bot must not invent
security updates or intermediate builds that the vendor did not return. A
sequential list is not an instruction to install every full package; users
should follow the manufacturer's supported upgrade path for their device.

Runtime environment
-------------------
Required Render variables:
- BOT_TOKEN
- GEMINI_KEY
- ADMIN_ID
- GITHUB_REPO / GITHUB_TOKEN (only if using the existing GitHub database flow)
- PROXY_URL (optional Cloudflare Worker URL, if configured)

No tokens or API keys are included in this archive. Python 3.11+ is required by
the current oplus-ota package release.

Validation performed
--------------------
- Python syntax compilation passed for project .py files.
- OTA engine unit simulation passed: exact region filtering and sequential
  query advancement were tested with mocked OTA responses.
- Live OPPO server, Telegram polling, Render deployment, and Cloudflare Worker
  behavior were not tested from this local environment.
