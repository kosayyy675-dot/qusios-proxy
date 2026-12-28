qusiOS OTA Bot - AI patch
========================

This bundle preserves the supplied project files and replaces bot.py with an AI-focused patch.

Render environment variables:
- BOT_TOKEN: Telegram bot token
- GEMINI_KEY: Google Gemini API key
- ADMIN_ID: Telegram numeric admin ID (set to your own ID)

New command:
- /resetai : clears the current user's in-memory AI conversation context.

Notes:
- No API keys or Telegram tokens are included.
- AI chat history is held in process memory and resets when the service restarts.
- The patch keeps the existing OTA menus, callbacks, /add and /stats commands.
- Verify the Gemini model names available to your API key if Google changes model aliases.
