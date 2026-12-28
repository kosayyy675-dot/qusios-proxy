QUSIOS OTA - Android version safety guard

Changes in this build:
- ota_fetch.py keeps the selected Android generation as a hard minimum for every OTA offer in a chain.
- Offers with a lower Android version are rejected before being appended to the download list.
- Offers whose Android version is missing/unparseable are withheld and return status `version_unverified`.
- bot.py explains that the submitted OTA Version should belong to the selected current Android generation and explains withheld unverified offers.
- Existing project files and verified_models.json are preserved.

Validation performed:
- Python syntax compilation passed for app.py, bot.py, ota_fetch.py, live_ota.py, ver_manager.py and discovery.py.
- Isolated mocked OTA logic tests passed: Android 16 rejects Android 15, accepts Android 16, and withholds offers with unknown Android metadata.
- ZIP integrity check passed.

Not performed:
- No live OPPO/OnePlus/realme OTA query was made.
- No Telegram or Render deployment test was performed.
- The external `oplus-ota` package was not installed in this build environment, so integration with the live vendor service remains to be verified after deployment.
