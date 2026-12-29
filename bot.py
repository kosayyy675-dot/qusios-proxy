from ver_manager import get_versions, save_version, ver_tuple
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
    "OPPO_RENO": [("Reno 13 Pro Global", "CPH2697"), ("Reno 13 Pro CN", "PKK110"), ("Reno 12 F 4G/5G", "CPH2637"), ("Reno 12 Pro Global", "CPH2629"), ("Reno 12 Pro CN", "PJX110"), ("Reno 11 F 5G", "CPH2603"), ("Reno 11 Pro Global", "CPH2607"), ("Reno 10 Pro+ CN", "PHU110"), ("Reno 8 T 4G/5G", "CPH2481")],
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

def main_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📱 OPPO A Series", callback_data="cat_OPPO_A"), InlineKeyboardButton("✨ OPPO Reno Series", callback_data="cat_OPPO_RENO")],
        [InlineKeyboardButton("⚡ Realme Devices", callback_data="cat_REALME_DZ")],
        [InlineKeyboardButton("📘 طريقة التثبيت", callback_data="help"), InlineKeyboardButton("📢 قناتنا @os_to_update", url=f"https://t." f"me/{CHANNEL_USER}")]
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

async def send_link(cid, ctx, model, msg, user_ver="", live=None):
    cat = load_json(CATALOG_FILE, {})
    dev_name = cat.get(model, {}).get("name", f"Device ({model})")
    reg = "China (CN)" if model.startswith(("PJ", "PH", "PG", "PF", "PE", "PK")) else "Global / Export"
    vers = get_versions(model)
    if user_ver:
        u_t = ver_tuple(user_ver)
        newer = [x for x in vers if ver_tuple(x["ver"]) > u_t]
        if newer: vers = newer
    if live:
        vers = [live] + [x for x in vers if x["ver"] != live["ver"]]
    if vers:
        kb = []
        for idx, item in enumerate(vers[:6]):
            u = "https://qusios-proxy.onrender." + "com/dl?url=" + quote(item["url"], safe="")
            kb.append([InlineKeyboardButton(f"⬇️ {item["ver"]} (.zip)", url=u)])
        kb.append([InlineKeyboardButton("📘 طريقة التثبيت", callback_data="help"), InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="menu")])
        note = f"\n🔎 تم فلترة الإصدارات الأحدث من `{user_ver}`:" if user_ver else "\nاختر الإصدار الأحدث من الموجود في إعدادات هاتفك:"
        card = f"📦 **{dev_name}** (`{model}`)\n• **Region:** {reg}\n• **Available Builds:** {len(vers)}{note}"
        await msg.edit_text(card, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    else:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📩 اطلب التحديث من الأدمن", callback_data=f"req_{model}")],
            [InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="menu")]
        ])
        await msg.edit_text(f"🔍 **{dev_name}** (`{model}`)\n\nلا يوجد تحديث أحدث مسجل حالياً. اطلبه من الأدمن:", reply_markup=kb, parse_mode="Markdown")

async def on_btn(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    try: await q.answer()
    except Exception: pass
    if q.data == "menu":
        await q.edit_message_text("Select a series or send any phone name / question:", reply_markup=main_kb())
    elif q.data.startswith("cat_"):
        kb = [[InlineKeyboardButton(f"{n} [{code}]", callback_data=f"dev_{code}")] for n, code in DEVICES.get(q.data[4:], [])] + [[InlineKeyboardButton("<< Back", callback_data="menu")]]
        await q.edit_message_text("Select your device model:", reply_markup=InlineKeyboardMarkup(kb))
    elif q.data.startswith("dev_"):
        code = q.data[4:]
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🇨🇳 China (CN)", callback_data=f"qry_{code}_CN"), InlineKeyboardButton("🌍 Global (GLO)", callback_data=f"qry_{code}_GLO")],
            [InlineKeyboardButton("🇪🇺 Europe (EU)", callback_data=f"qry_{code}_EU"), InlineKeyboardButton("🇮🇳 India (IN)", callback_data=f"qry_{code}_IN")],
            [InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="menu")]
        ])
        await q.edit_message_text(f"Selected Model: {code}\nSelect Target Region:", reply_markup=kb)
    elif q.data.startswith("qry_"):
        _, code, reg = q.data.split("_")
        await q.edit_message_text(f"⏳ Querying OPPO Server ({code} - {reg})...")
        res = await asyncio.to_thread(fetch_live_ota, code, reg)
        live = {"ver": f"{res['ver']} ({res['size']})", "url": res["url"]} if res else None
        await send_link(q.message.chat_id, c, code, q.message, live=live)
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
        vm = re.search(r"\b1[2-6]\.\d+\.\d+(?:\.\d+)?\b", u.message.text)
        reg = "CN" if code.startswith("P") else "IN" if code.endswith("IN") else "GLO"
        res = await asyncio.to_thread(fetch_live_ota, code.removesuffix("IN"), reg)
        live = {"ver": f"{res['ver']} ({res['size']})", "url": res["url"]} if res else None
        await send_link(u.message.chat_id, c, code, m, vm.group(0) if vm else "", live=live)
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
