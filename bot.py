import os, json, re, asyncio, requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

TELEGRAM_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = 6542067332
CHANNEL_USER = "os_to_update"
DB_FILE = "firmware_db.json"
USERS_FILE = "users_db.json"
CATALOG_FILE = "devices_catalog.json"

POPULAR = {
    "OPPO_CN": [("OPPO A3 Pro 5G CN", "PJY110"), ("OPPO Reno 13 Pro CN", "PKK110"), ("OPPO Reno 12 Pro CN", "PJX110"), ("OPPO A2 Pro CN", "PJG110"), ("OPPO Reno 10 Pro+ CN", "PHU110"), ("OPPO Find X7 Ultra CN", "PHY110")],
    "OPPO_GLO": [("OPPO A3 Pro 5G Global", "CPH2639"), ("OPPO A3 / A3x Global", "CPH2683"), ("OPPO A60 Global", "CPH2631"), ("OPPO Reno 13 Pro Global", "CPH2697"), ("OPPO Reno 12 F 4G/5G", "CPH2637"), ("OPPO Reno 11 F 5G", "CPH2603")],
    "REALME_CN": [("Realme GT 6 CN", "RMX3800"), ("Realme GT Neo 6 CN", "RMX3852"), ("Realme GT 5 Pro CN", "RMX3888")],
    "REALME_GLO": [("Realme C67 4G", "RMX3890"), ("Realme C65 / C63", "RMX3910"), ("Realme C55", "RMX3710"), ("Realme 13 Pro+ Global", "RMX3921"), ("Realme 12 Pro+ Global", "RMX3841"), ("Realme GT 6 Global", "RMX3851")]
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
    sys_prompt = "You are the smart AI assistant of OS channel (@os_to_update), developed and managed ONLY by Qusay (قصي). Never invent any other admin names. You are an expert in OPPO & Realme phones and ColorOS / Realme UI. Reply concisely and naturally in the user language: "
    for target in ["models/gemini-flash-lite-latest", "models/gemini-flash-latest", "models/gemma-3-27b-it", "models/gemini-pro-latest"]:
        try:
            r = requests.post(f"{base}{target}:generateContent?key={key}", json={"contents": [{"parts": [{"text": sys_prompt + prompt}]}]}, timeout=20)
            if r.status_code == 200:
                return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception:
            pass
    return "ERR"

def detect_model(text):
    m = re.search(r"\b(PJ|PH|PG|PF|PE|PK|CPH|RMX|NE|LE|KB|IN|DN|MT|IV)[A-Z0-9]{3,6}\b", text.upper())
    return m.group(0) if m else "NONE"

def main_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📱 هواتف OPPO", callback_data="brand_OPPO"), InlineKeyboardButton("⚡ هواتف Realme", callback_data="brand_REALME")],
        [InlineKeyboardButton("🗂️ كل الطرازات (292 موديل)", callback_data="all_0")],
        [InlineKeyboardButton("📘 طريقة التثبيت اليدوي", callback_data="help"), InlineKeyboardButton("📢 قناتنا الرسمية", url=f"https://t." f"me/{CHANNEL_USER}")]
    ])

async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    track_user(u.effective_user.id)
    welcome = (
        f"Welcome {u.effective_user.first_name} to **OS** OTA Finder!\n\n"
        "Select your **Brand -> Region -> Device Model** just like OTA Pulse to get direct official ColorOS & Realme UI firmware packages, or ask our AI assistant:"
    )
    await u.message.reply_text(welcome, reply_markup=main_kb(), parse_mode="Markdown")

async def stats_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.effective_user.id != ADMIN_ID: return
    users = load_json(USERS_FILE, [])
    db = load_json(DB_FILE, {})
    await u.message.reply_text(f"OS Bot Stats:\n\n- Total Users: {len(users)}\n- Cached Firmwares: {len(db)}")

async def add_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.effective_user.id != ADMIN_ID or len(c.args) < 2 or not c.args[-1].startswith("http"): return
    db = load_json(DB_FILE, {})
    model = c.args[0].upper()
    db[model] = {"url": c.args[-1], "ver": " ".join(c.args[1:-1]) or "Official Full OTA", "source": "admin"}
    save_json(DB_FILE, db)
    await u.message.reply_text(f"Firmware Published!\nModel: {model}")

async def send_link(cid, ctx, model, msg):
    db = load_json(DB_FILE, {})
    reg = "China (CN)" if model.startswith(("PJ", "PH", "PG", "PF", "PE", "PK")) else "Global / Export"
    if model in db:
        raw_u, v = db[model]["url"], db[model]["ver"]
        u = "https://qusios-proxy.onrender." + "com/dl?url=" + raw_u
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬇️ تيليشارجي ديراكت (.zip)", url=u)],
            [InlineKeyboardButton("📘 طريقة التثبيت", callback_data="help"), InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="menu")]
        ])
        card = (
            f"📦 **Official OTA Package Found**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"• **Device:** **{dev_name}**\n• **Model:** `{model}`\n"
            f"• **Region:** {reg}\n"
            f"• **Version:** {v}\n"
            f"• **Format:** Full Recovery/Local ZIP\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"⚠️ Verify your exact model code in *Settings > About Device* before installing."
        )
        await msg.edit_text(card, reply_markup=kb, parse_mode="Markdown")
    else:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📩 اطلب هاد التحديث من الأدمن", callback_data=f"req_{model}")],
            [InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="menu")]
        ])
        card = (
            f"🔍 **Device:** **{dev_name}**\n• **Model:** `{model}` ({reg})\n\n"
            f"This OTA link is not uploaded to the cloud database yet.\n"
            f"Tap below to notify Admin to fetch & publish it:"
        )
        await msg.edit_text(card, reply_markup=kb, parse_mode="Markdown")

async def on_btn(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    try: await q.answer()
    except Exception: pass
    if q.data == "menu":
        await q.edit_message_text("Step 1: Select your device brand:", reply_markup=main_kb())
    elif q.data.startswith("brand_"):
        b = q.data.split("_")[1]
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🇨🇳 النسخة الصينية (CN)", callback_data=f"reg_{b}_CN")],
            [InlineKeyboardButton("🌍 النسخة العالمية (Global)", callback_data=f"reg_{b}_GLO")],
            [InlineKeyboardButton("<< Back", callback_data="menu")]
        ])
        await q.edit_message_text(f"Step 2: Select **{b}** firmware region:", reply_markup=kb, parse_mode="Markdown")
    elif q.data.startswith("reg_"):
        key = q.data[4:]
        devs = POPULAR.get(key, [])
        kb = [[InlineKeyboardButton(f"{n} [{code}]", callback_data=f"dev_{code}")] for n, code in devs]
        kb.append([InlineKeyboardButton("🗂️ كل الطرازات (292 موديل)", callback_data="all_0")])
        kb.append([InlineKeyboardButton("<< Back", callback_data=f"brand_{key.split("_")[0]}")])
        await q.edit_message_text("Step 3: Select your exact model:", reply_markup=InlineKeyboardMarkup(kb))
    elif q.data.startswith("all_"):
        page = int(q.data.split("_")[1])
        cat_dict = load_json(CATALOG_FILE, {})
        cat = sorted(cat_dict.keys())
        per_page = 10
        chunk = cat[page*per_page:(page+1)*per_page]
        rows = []
        for code in chunk:
            dname = cat_dict.get(code, {}).get("name", code)
            label = f"{dname} [{code}]" if code not in dname else dname
            rows.append([InlineKeyboardButton(label[:42], callback_data=f"dev_{code}")])
        nav = []
        if page > 0: nav.append(InlineKeyboardButton("<< Prev", callback_data=f"all_{page-1}"))
        if (page+1)*per_page < len(cat): nav.append(InlineKeyboardButton("Next >>", callback_data=f"all_{page+1}"))
        if nav: rows.append(nav)
        rows.append([InlineKeyboardButton("<< Main Menu", callback_data="menu")])
        total_p = max(1, (len(cat) - 1) // per_page + 1)
        await q.edit_message_text(f"All Supported Models (Page {page+1}/{total_p}):", reply_markup=InlineKeyboardMarkup(rows))
    elif q.data.startswith("dev_"):
        m = await q.edit_message_text(f"Fetching OTA info for {q.data[4:]}...")
        await send_link(q.message.chat_id, c, q.data[4:], m)
    elif q.data.startswith("req_"):
        model = q.data[4:]
        user = q.from_user
        await q.edit_message_text(f"Request sent to Admin for ({model})! It will be published soon.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("<< Main Menu", callback_data="menu")]]))
        try:
            await c.bot.send_message(ADMIN_ID, f"New OTA Request!\n\nUser: {user.first_name} (@{user.username or "no_user"})\nModel: {model}\n\nQuick Publish:\n/add {model} ColorOS_15 LINK")
        except Exception:
            pass
    elif q.data == "help":
        txt = "Local Install Guide:\n\n1. Download the .zip OTA package.\n2. Open Settings > About Device.\n3. Tap the ColorOS / Realme UI banner at the top.\n4. Tap the 3 dots (top right) > Local Install.\n5. Select the downloaded .zip file and reboot."
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("<< Back", callback_data="menu")]]))

async def on_msg(u: Update, c: ContextTypes.DEFAULT_TYPE):
    track_user(u.effective_user.id)
    m = await u.message.reply_text("Processing...")
    txt = u.message.text.strip()
    code = await asyncio.to_thread(detect_model, txt)
    if code != "NONE":
        if len(txt.split()) > 1:
            q_chk = "User message: " + txt + ". Model code: " + code + ". Does the phone brand/name contradict " + code + "? Reply ONLY OK if valid, or a short 1-sentence warning in user language."
            chk = await asyncio.to_thread(ask_gemini, q_chk)
            if chk not in ("OK", "ERR", "NO_KEY") and not chk.upper().startswith("OK"):
                await m.edit_text("⚠️ " + chk)
                return
        await send_link(u.message.chat_id, c, code, m)
    else:
        ans = await asyncio.to_thread(ask_gemini, txt)
        await m.edit_text("Set GEMINI_KEY in Render first." if ans == "NO_KEY" else ("AI service busy, try again." if ans == "ERR" else ans[:4000]))

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).connect_timeout(30).read_timeout(30).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("add", add_cmd))
    app.add_handler(CallbackQueryHandler(on_btn))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_msg))
    print("OS OTA PULSE EDITION RUNNING!")
    app.run_polling(drop_pending_updates=True)

main()
