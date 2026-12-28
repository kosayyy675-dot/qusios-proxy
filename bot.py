from ver_manager import get_versions, save_version
from ota_fetch import regions, package_name, base_code, major, next_version
from live_ota import fetch_live_ota
import os, json, re, asyncio, requests
from urllib.parse import quote
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

TELEGRAM_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = 6542067332
CHANNEL_USER = "os_to_update"
DB_FILE = "firmware_db.json"
USERS_FILE = "users_db.json"
CATALOG_FILE = "devices_catalog.json"

DEVICES = {
    "OPPO_A": [("OPPO A3 Pro 5G CN", "PJY110"), ("OPPO A3 Pro 5G Global", "CPH2639"), ("OPPO A3 / A3x Global", "CPH2683"), ("OPPO A60 Global", "CPH2631"), ("OPPO A78 4G/5G", "CPH2565"), ("OPPO A58 4G/5G", "CPH2577"), ("OPPO A98 5G", "CPH2529"), ("OPPO A79 5G", "CPH2553"), ("OPPO A2 Pro CN", "PJG110")],
    "OPPO_RENO": [("Reno 13 Pro Global", "CPH2697"), ("Reno 13 Pro CN", "PKK110"), ("Reno 12 F 4G/5G", "CPH2637"), ("Reno 12 Pro Global", "CPH2629"), ("Reno 11 F 5G", "CPH2603"), ("Reno 11 Pro Global", "CPH2607"), ("Reno 10 Pro+ CN", "PHU110"), ("Reno 8 T 4G/5G", "CPH2481")],
    "REALME_DZ": [("Realme C67 4G", "RMX3890"), ("Realme C65 / C63", "RMX3910"), ("Realme C55", "RMX3710"), ("Realme C53", "RMX3760"), ("Realme 13 Pro+ Global", "RMX3921"), ("Realme 12 Pro+ Global", "RMX3841"), ("Realme 12+ 5G", "RMX3867"), ("Realme 11 Pro+ Global", "RMX3741"), ("Realme GT 6 Global", "RMX3851"), ("Realme GT 6 CN", "RMX3800"), ("Realme GT Neo 6 CN", "RMX3852")]
}

def load_json(path, default):
    return json.load(open(path, "r", encoding="utf-8")) if os.path.exists(path) else default

def save_json(path, data):
    json.dump(data, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

def track_user(user_id):
    users = set(load_json(USERS_FILE, []))
    if user_id not in users:
        users.add(user_id)
        save_json(USERS_FILE, list(users))

def ask_gemini(prompt):
    key = os.environ.get("GEMINI_KEY", "").strip()
    if not key: return "NO_KEY"
    base = "https://generativelanguage.googleapis." + "com/v1beta/"
    sys_prompt = "You are the official AI assistant for OS channel (@os_to_update), an expert in OPPO & Realme devices and ColorOS / Realme UI. Reply concisely in the exact language the user speaks (Algerian Darija, Arabic, or English): "
    last_err = "UNKNOWN"
    for target in ["models/gemini-flash-lite-latest", "models/gemini-flash-latest", "models/gemma-3-27b-it", "models/gemini-pro-latest"]:
        try:
            r = requests.post(f"{base}{target}:generateContent?key={key}", json={"contents": [{"parts": [{"text": sys_prompt + prompt}]}]}, timeout=20)
            if r.status_code == 200:
                return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            last_err = f"{r.status_code}: {r.text[:80]}"
        except Exception as e:
            last_err = str(e)[:80]
    return f"ERR ({last_err})"

def detect_model(text):
    m = re.search(r"\b(PJ|PH|PG|PF|PE|PK|CPH|RMX|NE|LE|KB|IN|DN|MT|IV)[A-Z0-9]{3,6}\b", text.upper())
    return m.group(0) if m else "NONE"

CATALOG = load_json(CATALOG_FILE, {})
POPULAR = {code: n for items in DEVICES.values() for n, code in items}
REGION_LABELS = {"CN": "🇨🇳 China (CN)", "GLO": "🌍 Global (GLO)", "EU": "🇪🇺 Europe (EU)", "IN": "🇮🇳 India (IN)"}
MENU = InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="menu")

def dev_name(code):
    real = CATALOG.get(code, {}).get("name", "")
    if real and not real.startswith("OPPO/Realme ("):
        return real.rsplit(" (", 1)[0]
    return package_name(code) or POPULAR.get(code) or "OPPO/Realme"

# one entry per model code (CODEIN merged into CODE when both exist)
ALL_CODES = sorted((k for k in CATALOG if not (k.endswith("IN") and k[:-2] in CATALOG)),
                   key=lambda k: (dev_name(k).lower(), k))

def region_kb(code):
    rows = [[InlineKeyboardButton(REGION_LABELS[r], callback_data=f"qry_{code}_{r}")] for r in regions(code)]
    return InlineKeyboardMarkup(rows + [[MENU]])

def page_kb(n):
    rows = [[InlineKeyboardButton(f"{dev_name(k)} [{k}]", callback_data=f"dev_{k}")] for k in ALL_CODES[n * 10:n * 10 + 10]]
    nav = []
    if n:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"all_{n - 1}"))
    if (n + 1) * 10 < len(ALL_CODES):
        nav.append(InlineKeyboardButton("➡️", callback_data=f"all_{n + 1}"))
    return InlineKeyboardMarkup(rows + [nav, [MENU]])

def main_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📱 OPPO A Series", callback_data="cat_OPPO_A"), InlineKeyboardButton("✨ OPPO Reno Series", callback_data="cat_OPPO_RENO")],
        [InlineKeyboardButton("⚡ Realme Devices", callback_data="cat_REALME_DZ"), InlineKeyboardButton("📋 كل الأجهزة", callback_data="all_0")],
        [InlineKeyboardButton("📘 طريقة التثبيت", callback_data="help"), InlineKeyboardButton("📢 قناتنا @os_to_update", url=f"https://t.me/{CHANNEL_USER}")]
    ])

async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    track_user(u.effective_user.id)
    welcome = (
        f"Welcome {u.effective_user.first_name} to **qusiOS** Official OTA Bot!\n\n"
        "Get direct high-speed official ColorOS & Realme UI firmware links, or ask our AI assistant anything about OPPO & Realme.\n\n"
        "Select a series below or send any phone name / question:"
    )
    await u.message.reply_text(welcome, reply_markup=main_kb(), parse_mode="Markdown")

async def stats_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.effective_user.id != ADMIN_ID: return
    users = load_json(USERS_FILE, [])
    db = load_json(DB_FILE, {})
    await u.message.reply_text(f"qusiOS Bot Stats:\n\n- Total Users: {len(users)}\n- Cached Firmwares: {len(db)}")

async def add_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.effective_user.id != ADMIN_ID or len(c.args) < 2 or not c.args[-1].startswith("http"): return
    model = c.args[0].upper()
    ver = " ".join(c.args[1:-1]) or "Verified Official OTA"
    try:
        await asyncio.to_thread(save_version, model, ver, c.args[-1])
    except Exception as e:
        await u.message.reply_text(f"Save failed: {type(e).__name__}")
        return
    await u.message.reply_text(f"Firmware Saved!\nModel: {model}")

async def send_link(msg, code, reg, current, live=None):
    # stored links carry no region, so they are used only for single-region models
    vers = get_versions(code) if len(regions(code)) == 1 else []
    if live:
        vers = [live] + [x for x in vers if x["ver"] != live["ver"]]
    item = next_version(vers, current)
    title = f"📦 {dev_name(code)} ({code}) - {reg}\nإصدارك: ColorOS {current}"
    if not item:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("📩 اطلب التحديث من الأدمن", callback_data=f"req_{code}")], [MENU]])
        await msg.edit_text(title + "\n\nلم أجد تحديثا مناسبا حاليا.", reply_markup=kb)
        return
    def button(x, label):
        u = "https://qusios-proxy.onrender.com/dl?url=" + quote(x["url"], safe="")
        return InlineKeyboardButton(f"⬇️ {label}: {x['ver']}", url=u)
    same = major(item["ver"]) == current
    rows = [[button(item, "آخر إصدار" if same else "التالي")]]
    top = max(vers, key=lambda x: major(x["ver"]))
    if major(top["ver"]) > major(item["ver"]):
        rows.append([button(top, "الأحدث")])
    rows.append([InlineKeyboardButton("📘 طريقة التثبيت", callback_data="help"), MENU])
    note = "\nلا يوجد إصدار رئيسي أحدث، هذا آخر بناء متوفر لإصدارك." if same else ""
    await msg.edit_text(title + note, reply_markup=InlineKeyboardMarkup(rows))

async def on_btn(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    try: await q.answer()
    except Exception: pass
    if q.data == "menu":
        await q.edit_message_text("Select a series or send any phone name / question:", reply_markup=main_kb())
    elif q.data.startswith("cat_"):
        kb = [[InlineKeyboardButton(f"{n} [{code}]", callback_data=f"dev_{code}")] for n, code in DEVICES.get(q.data[4:], [])] + [[InlineKeyboardButton("<< Back", callback_data="menu")]]
        await q.edit_message_text("Select your device model:", reply_markup=InlineKeyboardMarkup(kb))
    elif q.data.startswith("all_"):
        await q.edit_message_text("اختر جهازك:", reply_markup=page_kb(int(q.data[4:])))
    elif q.data.startswith("dev_"):
        code = q.data[4:]
        await q.edit_message_text(f"{dev_name(code)} ({code})\nاختر المنطقة:", reply_markup=region_kb(code))
    elif q.data.startswith("qry_"):
        _, code, reg = q.data.split("_")
        rows = [[InlineKeyboardButton(f"ColorOS {v}", callback_data=f"ver_{code}_{reg}_{v}") for v in (14, 15, 16)], [MENU]]
        await q.edit_message_text("ما هو إصدارك الحالي؟ (Realme UI 5 = 14، و6 = 15، و7 = 16)", reply_markup=InlineKeyboardMarkup(rows))
    elif q.data.startswith("ver_"):
        _, code, reg, cur = q.data.split("_")
        if reg not in regions(code):
            return
        await q.edit_message_text(f"⏳ Querying OPPO Server ({code} - {reg})...")
        res = await asyncio.to_thread(fetch_live_ota, code, reg)
        live = {"ver": f"{res['ver']} ({res['size']})", "url": res["url"]} if res else None
        await send_link(q.message, code, reg, int(cur), live)
    elif q.data.startswith("req_"):
        model = q.data[4:]
        user = q.from_user
        await q.edit_message_text(f"Request sent to Admin for ({model})! It will be added soon.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("<< Main Menu", callback_data="menu")]]))
        try:
            await c.bot.send_message(ADMIN_ID, f"New Firmware Request!\n\nUser: {user.first_name} (@{user.username or 'no_user'})\nModel: {model}\n\nQuick Add:\n/add {model} ColorOS_15 LINK")
        except Exception:
            pass
    elif q.data == "help":
        txt = "Local Install Guide:\n\n1. Download the .zip OTA package.\n2. Open Settings > About Device.\n3. Tap the ColorOS / Realme UI banner at the top.\n4. Tap the 3 dots (top right) > Local Install.\n5. Select the downloaded .zip file and reboot."
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("<< Back", callback_data="menu")]]))

async def on_msg(u: Update, c: ContextTypes.DEFAULT_TYPE):
    track_user(u.effective_user.id)
    m = await u.message.reply_text("Processing...")
    code = await asyncio.to_thread(detect_model, u.message.text.strip())
    if code != "NONE":
        await m.edit_text(f"{dev_name(code)} ({code})\nاختر المنطقة:", reply_markup=region_kb(code))
    else:
        ans = await asyncio.to_thread(ask_gemini, u.message.text.strip())
        await m.edit_text("Set GEMINI_KEY in Render first." if ans == "NO_KEY" else (ans[:4000]))

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).connect_timeout(30).read_timeout(30).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("add", add_cmd))
    app.add_handler(CallbackQueryHandler(on_btn))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_msg))
    print("qusiOS CLOUD PRO BOT RUNNING!")
    app.run_polling(drop_pending_updates=True)

main()
