import os, json, re, asyncio, requests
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
        [InlineKeyboardButton("OPPO A Series", callback_data="cat_OPPO_A"), InlineKeyboardButton("OPPO Reno Series", callback_data="cat_OPPO_RENO")],
        [InlineKeyboardButton("Realme Devices", callback_data="cat_REALME_DZ"), InlineKeyboardButton("All Models (292)", callback_data="all_0")],
        [InlineKeyboardButton("Local Install Guide", callback_data="help"), InlineKeyboardButton("Join Channel", url=f"https://t." f"me/{CHANNEL_USER}")]
    ])

async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    track_user(u.effective_user.id)
    welcome = (
        f"Welcome {u.effective_user.first_name} to **OS** Official OTA Bot!\n\n"
        "Get direct high-speed official ColorOS & Realme UI firmware links, or ask our AI assistant anything about OPPO & Realme.\n\n"
        "Select a series below or send any phone name / question:"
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
    db[model] = {"url": c.args[-1], "ver": " ".join(c.args[1:-1]) or "Verified Official OTA", "source": "admin"}
    save_json(DB_FILE, db)
    await u.message.reply_text(f"Firmware Saved!\nModel: {model}")

async def send_link(cid, ctx, model, msg):
    db = load_json(DB_FILE, {})
    if model in db:
        raw_u, v = db[model]["url"], db[model]["ver"]
        u = "https://qusios-proxy.onrender." + "com/dl?url=" + raw_u
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Direct Download Link", url=u)],
            [InlineKeyboardButton("Install Guide", callback_data="help"), InlineKeyboardButton("Main Menu", callback_data="menu")]
        ])
        await msg.edit_text(f"Firmware Ready!\n\nModel: {model}\nVersion: {v}\n\nClick below to start direct download:", reply_markup=kb)
    else:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Request This Firmware from Admin", callback_data=f"req_{model}")],
            [InlineKeyboardButton("Main Menu", callback_data="menu")]
        ])
        await msg.edit_text(f"Model: {model}\n\nThis firmware is not cached yet.\nTap below to request it from Admin:", reply_markup=kb)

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
        page = int(q.data.split("_")[1])
        cat = sorted(load_json(CATALOG_FILE, {}).keys())
        per_page = 20
        chunk = cat[page*per_page:(page+1)*per_page]
        rows = []
        for i in range(0, len(chunk), 2):
            row = [InlineKeyboardButton(chunk[i], callback_data=f"dev_{chunk[i]}")]
            if i + 1 < len(chunk):
                row.append(InlineKeyboardButton(chunk[i+1], callback_data=f"dev_{chunk[i+1]}"))
            rows.append(row)
        nav = []
        if page > 0: nav.append(InlineKeyboardButton("<< Prev", callback_data=f"all_{page-1}"))
        if (page+1)*per_page < len(cat): nav.append(InlineKeyboardButton("Next >>", callback_data=f"all_{page+1}"))
        if nav: rows.append(nav)
        rows.append([InlineKeyboardButton("<< Main Menu", callback_data="menu")])
        total_p = max(1, (len(cat) - 1) // per_page + 1)
        await q.edit_message_text(f"All Supported Models (Page {page+1}/{total_p}):", reply_markup=InlineKeyboardMarkup(rows))
    elif q.data.startswith("dev_"):
        m = await q.edit_message_text(f"Fetching {q.data[4:]}...")
        await send_link(q.message.chat_id, c, q.data[4:], m)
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
    txt = u.message.text.strip()
    code = await asyncio.to_thread(detect_model, txt)
    if code != "NONE":
        if len(txt.split()) > 1:
            chk = await asyncio.to_thread(ask_gemini, f"User message: \"{txt}\". Extracted OPPO/Realme model code: {code}. Does the phone brand/name mentioned by the user contradict {code}? Reply ONLY with OK if valid/compatible, or a short 1-sentence warning in the user language explaining what phone {code} actually belongs to.")
            if chk not in ("OK", "ERR", "NO_KEY") and not chk.upper().startswith("OK"):
                await m.edit_text(f"⚠️ {chk}")
                return
        await send_link(u.message.chat_id, c, code, m)
    else:
        ans = await asyncio.to_thread(ask_gemini, u.message.text.strip())
        await m.edit_text("Set GEMINI_KEY in Render first." if ans == "NO_KEY" else ("AI service busy, try again." if ans == "ERR" else ans[:4000]))

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).connect_timeout(30).read_timeout(30).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("add", add_cmd))
    app.add_handler(CallbackQueryHandler(on_btn))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_msg))
    print("OS CLOUD PRO BOT RUNNING!")
    app.run_polling(drop_pending_updates=True)

main()
