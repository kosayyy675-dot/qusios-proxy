import os, json, re, asyncio, subprocess, requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

TELEGRAM_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = 6542067332
DB_FILE = os.path.expanduser("firmware_db.json")

DEVICES = {
    "OPPO_A": [("OPPO A3 Pro 5G CN", "PJY110"), ("OPPO A3 Pro 5G Global", "CPH2639"), ("OPPO A3 / A3x Global", "CPH2683"), ("OPPO A60 Global", "CPH2631"), ("OPPO A78 4G/5G", "CPH2565"), ("OPPO A58 4G/5G", "CPH2577"), ("OPPO A98 5G", "CPH2529"), ("OPPO A79 5G", "CPH2553"), ("OPPO A2 Pro CN", "PJG110")],
    "OPPO_RENO": [("Reno 13 Pro Global", "CPH2697"), ("Reno 13 Pro CN", "PKK110"), ("Reno 12 F 4G/5G", "CPH2637"), ("Reno 12 Pro Global", "CPH2629"), ("Reno 12 Pro CN", "PJX110"), ("Reno 11 F 5G", "CPH2603"), ("Reno 11 Pro Global", "CPH2607"), ("Reno 10 Pro+ CN", "PHU110"), ("Reno 8 T 4G/5G", "CPH2481")],
    "REALME_DZ": [("Realme C67 4G", "RMX3890"), ("Realme C65 / C63", "RMX3910"), ("Realme C55", "RMX3710"), ("Realme C53", "RMX3760"), ("Realme 13 Pro+ Global", "RMX3921"), ("Realme 12 Pro+ Global", "RMX3841"), ("Realme 12+ 5G", "RMX3867"), ("Realme 11 Pro+ Global", "RMX3741"), ("Realme GT 6 Global", "RMX3851"), ("Realme GT 6 CN", "RMX3800"), ("Realme GT Neo 6 CN", "RMX3852")]
}

MODEL_SPECS = {"PJY110": ("23035", "CN", "PJY110_11.A.28_0280_202412121631"), "PJG110": ("22631", "CN", "PJG110_11.C.30_1300_202411010000"), "PJX110": ("23261", "CN", "PJX110_11.A.40_0400_202411010000"), "PKK110": ("24811", "CN", "PKK110_11.A.20_0200_202412010000"), "RMX3800": ("23601", "CN", "RMX3800_11.A.40_0400_202411010000")}
CLOUD_FEEDS = ["https://raw.githubusercontent." "com/florinelul/oppo-ota-tracker/main/ota.json", "https://raw.githubusercontent." "com/R0rt1z2/realme-ota-db/main/data.json"]
def ask_gemini(prompt):
    kf = os.path.expanduser("key.txt")
    key = os.environ.get("GEMINI_KEY", "")
    if not key: return "NO_KEY"
    base = "https://generativelanguage.googleapis." + "com/v1beta/"
    for target in ["models/gemini-flash-lite-latest", "models/gemini-flash-latest", "models/gemini-pro-latest", "models/gemma-3-27b-it"]:
        try:
            r = requests.post(f"{base}{target}:generateContent?key={key}", json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25)
            if r.status_code == 200:
                return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            print(f"[{target}] {r.status_code}")
        except Exception as e:
            print(f"[{target}] Ex: {e}")
    return "ERR"

def load_db(): return json.load(open(DB_FILE, "r", encoding="utf-8")) if os.path.exists(DB_FILE) else {}
def save_db(data): json.dump(data, open(DB_FILE, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

def run_auto_sync():
    db = load_db()
    all_models = [c for cat in DEVICES.values() for _, c in cat]
    added = 0
    for feed in CLOUD_FEEDS:
        try:
            r = requests.get(feed, timeout=12)
            if r.status_code != 200: continue
            for m in all_models:
                if m in db and db[m].get("source") == "admin": continue
                idx = r.text.upper().find(m.upper())
                if idx != -1:
                    links = re.findall(r"https?://[^\s\"'<>]+\.zip", r.text[max(0, idx-150):idx+1500])
                    if links:
                        best = next((l for l in links if "costmanual" in l), links[0])
                        if m not in db or db[m]["url"] != best:
                            db[m] = {"url": best, "ver": "Auto-Synced Latest OTA", "source": "auto"}
                            added += 1
        except Exception: continue
    if added > 0: save_db(db)
    return added

def auto_fetch(model):
    pid, reg, bver = MODEL_SPECS.get(model, ("", "CN" if model.startswith(("PJ","PH","PG","PF","PE","PK")) else "GLO", f"{model}_11.A.20_0200_202411010000"))
    for vg in ["15", "14"]:
        try:
            cmd = ["oplus-ota", "query", model, "-r", reg, "-a", vg, "-m", "manual", "-o", bver] + (["-p", pid] if pid else [])
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            zm = re.search(r"https?://[^\s\"']+\.zip", res.stdout + "\n" + res.stderr)
            if zm: return {"url": zm.group(0), "ver": f"Official {reg} OTA", "source": "server"}
        except Exception: continue
    return None

def detect_model(text):
    m = re.search(r"\b(PJ|PH|PG|PF|PE|PK|CPH|RMX)[A-Z0-9]{3,6}\b", text.upper())
    if m: return m.group(0)
    res = ask_gemini("Reply ONLY with exact OPPO/Realme model code (like PJY110 or CPH2637) or NONE: " + text).upper()
    return res if re.match(r"^(PJ|PH|PG|PF|PE|PK|CPH|RMX)[A-Z0-9]{3,6}$", res) else "NONE"
def main_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("OPPO A Series", callback_data="cat_OPPO_A"), InlineKeyboardButton("OPPO Reno Series", callback_data="cat_OPPO_RENO")], [InlineKeyboardButton("Realme Devices", callback_data="cat_REALME_DZ")], [InlineKeyboardButton("Fix 403 in ADM & Install Guide", callback_data="help")]])

async def start(u: Update, c: ContextTypes.DEFAULT_TYPE): await u.message.reply_text("Welcome to qusiOS OPPO & Realme OTA Bot!\nSelect a series or ask any question:", reply_markup=main_kb())

async def sync_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.effective_user.id != ADMIN_ID: return
    m = await u.message.reply_text("Running Auto-Sync...")
    cnt = await asyncio.to_thread(run_auto_sync)
    await m.edit_text(f"Auto-Sync Done! New links: {cnt} | Total: {len(load_db())}")

async def add_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.effective_user.id != ADMIN_ID or len(c.args) < 2 or not c.args[-1].startswith("http"): return
    db = load_db()
    db[c.args[0].upper()] = {"url": c.args[-1], "ver": " ".join(c.args[1:-1]) or "Verified OTA", "source": "admin"}
    save_db(db)
    await u.message.reply_text(f"Saved: {c.args[0].upper()}")

async def send_link(cid, ctx, model, msg):
    db = load_db()
    if model not in db:
        await msg.edit_text(f"Searching server for {model}...")
        f = await asyncio.to_thread(auto_fetch, model)
        if f: db[model] = f; save_db(db)
    if model in db:
        raw_u, v = db[model]["url"], db[model]["ver"]; u = "https://qusios-proxy.onrender." "com/dl?url=" + raw_u
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("Direct Download Link", url=u)], [InlineKeyboardButton("Fix 403 Error", callback_data="help"), InlineKeyboardButton("Menu", callback_data="menu")]])
        await msg.edit_text(f"Firmware Ready!\nModel: {model}\nVersion: {v}\n\nLink:\n{u}", reply_markup=kb, disable_web_page_preview=True)
    else:
        await msg.edit_text(f"Model: {model}\nWaiting for next Auto-Sync or Admin /add.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Fix 403 & Guide", callback_data="help")], [InlineKeyboardButton("Menu", callback_data="menu")]]))

async def on_btn(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    try: await q.answer()
    except Exception: pass
    if q.data == "menu": await q.edit_message_text("Select a series or ask a question:", reply_markup=main_kb())
    elif q.data.startswith("cat_"):
        kb = [[InlineKeyboardButton(f"{n} [{code}]", callback_data=f"dev_{code}")] for n, code in DEVICES.get(q.data[4:], [])] + [[InlineKeyboardButton("<< Back", callback_data="menu")]]
        await q.edit_message_text("Select your device:", reply_markup=InlineKeyboardMarkup(kb))
    elif q.data.startswith("dev_"):
        m = await q.edit_message_text(f"Fetching {q.data[4:]}...")
        await send_link(q.message.chat_id, c, q.data[4:], m)
    elif q.data == "help":
        await q.edit_message_text("Fix 403 in ADM:\nSettings > Downloading > User-Agent > Custom:\nDalvik/2.1.0 (Linux; U; Android 15; PJY110 Build/AP3A.240617.008)\n\nLocal Install:\nSettings > About Device > ColorOS > 3 dots > Local Install.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("<< Back", callback_data="menu")]]))

async def on_msg(u: Update, c: ContextTypes.DEFAULT_TYPE):
    m = await u.message.reply_text("Processing...")
    code = await asyncio.to_thread(detect_model, u.message.text.strip())
    if code != "NONE": await send_link(u.message.chat_id, c, code, m)
    else:
        ans = await asyncio.to_thread(ask_gemini, "You are an OPPO/Realme expert. Reply in user's language (Arabic/Darija/English): " + u.message.text)

async def err_h(u, c): print("Network hiccup ignored...")

def main():
    print(f"Auto-Sync fetched {run_auto_sync()} links!")
    app = Application.builder().token(TELEGRAM_TOKEN).connect_timeout(30).read_timeout(30).build()
    app.add_handler(CommandHandler("start", start)); app.add_handler(CommandHandler("sync", sync_cmd)); app.add_handler(CommandHandler("add", add_cmd))
    app.add_handler(CallbackQueryHandler(on_btn)); app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_msg)); app.add_error_handler(err_h)
    print("qusiOS BOT RUNNING!")
    app.run_polling(drop_pending_updates=True)

main()
