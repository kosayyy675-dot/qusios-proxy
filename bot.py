from ver_manager import get_versions, save_version
from ota_fetch import regions, package_name, base_code, major, next_version, supported_models, android_versions
from live_ota import fetch_live_ota
import os, json, re, asyncio, requests
from urllib.parse import quote
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

TELEGRAM_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or "0")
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

def ask_gemini(prompt, history=None):
    """Gemini chat with separate system instructions and bounded per-user history."""
    key = os.environ.get("GEMINI_KEY", "").strip()
    if not key:
        return "NO_KEY"

    base = "https://generativelanguage.googleapis.com/v1beta/"
    system_text = (
        "You are the technical assistant for OS Official OTA Bot (@os_to_update، ومطوري والأدمن الوحيد هو قصي (Qusay) فقط). "
        "You help with OPPO, OnePlus and Realme phones, ColorOS, OxygenOS, Realme UI "
        "and official OTA updates. Reply in the same language and script as the latest "
        "user message: Algerian Darija when the user uses Darija, Arabic when they use "
        "Arabic, and English when they use English. Do not randomly mix languages. "
        "Be concise, accurate and friendly. Do not repeat previous explanations unless "
        "the user asks. If information is uncertain or may have changed, say so. "
        "Never invent firmware links, build numbers, release dates or device support. "
        "Do not claim to be OPPO/OnePlus/Realme staff or that this bot is an official "
        "manufacturer service. For download/security problems, recommend official sources."
    )

    contents = []
    for item in (history or [])[-10:]:
        if item.get("role") in ("user", "model") and item.get("text"):
            contents.append({"role": item["role"], "parts": [{"text": item["text"][:3000]}]})
    contents.append({"role": "user", "parts": [{"text": prompt[:3000]}]})

    last_err = "service unavailable"
    for model in ("gemini-flash-lite-latest", "gemini-flash-latest", "gemini-2.5-flash-lite"):
        try:
            response = requests.post(
                f"{base}models/{model}:generateContent",
                params={"key": key},
                json={
                    "system_instruction": {"parts": [{"text": system_text}]},
                    "contents": contents,
                    "generationConfig": {
                        "temperature": 0.45,
                        "topP": 0.9,
                        "maxOutputTokens": 700
                    }
                },
                timeout=(10, 35)
            )
            if response.status_code == 200:
                data = response.json()
                candidates = data.get("candidates") or []
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    answer = "".join(p.get("text", "") for p in parts if p.get("text")).strip()
                    if answer:
                        return answer[:3900]
                last_err = "empty response"
            else:
                # Do not expose API response bodies, which may contain account details.
                last_err = f"HTTP {response.status_code}"
                if response.status_code not in (404, 429, 500, 502, 503):
                    break
        except requests.RequestException as exc:
            last_err = type(exc).__name__
        except (ValueError, KeyError, TypeError):
            last_err = "invalid API response"
    return f"AI_ERROR:{last_err}"

def detect_model(text):
    m = re.search(r"\b(PJ|PH|PG|PF|PE|PK|CPH|RMX|NE|LE|KB|IN|DN|MT|IV)[A-Z0-9]{3,6}\b", text.upper())
    return m.group(0) if m else "NONE"

# Build the visible device list from the upstream OTA catalog, not from guesses.
# The JSON file is curated on startup, while real-time update availability is
# still checked against the vendor server for the selected model/region/build.
_RAW_CATALOG = load_json(CATALOG_FILE, {})
_CATALOG_MODELS = set(supported_models())
CATALOG = {}
for _model in sorted(_CATALOG_MODELS):
    _old = _RAW_CATALOG.get(_model, {}) if isinstance(_RAW_CATALOG, dict) else {}
    _old_name = str(_old.get("name", "") or "")
    _generic = _old_name.startswith(("OPPO/Realme (", "OPPO (", "Realme (", "OnePlus ("))
    _name = package_name(_model) or (_old_name if not _generic else "") or _model
    _regions = regions(_model)
    if _regions:
        CATALOG[_model] = {
            "pid": str(_old.get("pid", "") or ""),
            "reg": ",".join(_regions),
            "name": _name,
        }
if CATALOG and CATALOG != _RAW_CATALOG:
    save_json(CATALOG_FILE, CATALOG)

POPULAR = {code: n for items in DEVICES.values() for n, code in items if base_code(code) in CATALOG}
REGION_LABELS = {
    "CN": "🇨🇳 China (CN)", "GLO": "🌍 Global (GLO)", "GL": "🌍 Global (GL)",
    "EU": "🇪🇺 Europe (EU)", "IN": "🇮🇳 India (IN)", "SG": "🇸🇬 Singapore (SG)",
    "ID": "🇮🇩 Indonesia (ID)", "MY": "🇲🇾 Malaysia (MY)", "TH": "🇹🇭 Thailand (TH)",
    "RU": "🇷🇺 Russia (RU)", "TR": "🇹🇷 Türkiye (TR)", "TW": "🇹🇼 Taiwan (TW)",
    "VN": "🇻🇳 Vietnam (VN)",
}
MENU = InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="menu")

def dev_name(code):
    key = base_code(code)
    real = CATALOG.get(key, {}).get("name", "")
    if real:
        return real.rsplit(" (", 1)[0]
    return package_name(key) or POPULAR.get(key) or "OPPO/Realme"


def os_label(code, android):
    name = dev_name(code).lower()
    if "oneplus" in name:
        return f"OxygenOS {android}"
    if "realme" in name or base_code(code).startswith("RMX"):
        # realme UI 5/6/7/8 is based on Android 14/15/16/17 respectively.
        return f"Realme UI {int(android) - 9} (Android {android})"
    return f"ColorOS {android}"


# One entry per supported model. The upstream OTA catalog is the whitelist.
ALL_CODES = sorted(CATALOG, key=lambda k: (dev_name(k).lower(), k))

def region_kb(code):
    rows = [[InlineKeyboardButton(REGION_LABELS.get(r, r), callback_data=f"qry_{code}_{r}")] for r in regions(code)]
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
        [InlineKeyboardButton("📘 طريقة التثبيت", callback_data="help"), InlineKeyboardButton("📢 قناتنا @os_to_update، ومطوري والأدمن الوحيد هو قصي (Qusay) فقط", url=f"https://t.me/{CHANNEL_USER}")]
    ])

async def is_sub(bot, uid):
    if uid == ADMIN_ID: return True
    try:
        m = await bot.get_chat_member(f"@{CHANNEL_USER}", uid)
        return m.status in ("member", "administrator", "creator")
    except Exception:
        return True

async def check_sub(b,u):
 if str(u)==str(ADMIN_ID):return True
 try:return (await b.get_chat_member(f"@{CHANNEL_USER}",u)).status in ("member","administrator","creator")
 except:return True
def sub_kb():return InlineKeyboardMarkup([[InlineKeyboardButton("📢 اشترك في القناة @os_to_update، ومطوري والأدمن الوحيد هو قصي (Qusay) فقط",url=f"https://t." f"me/{CHANNEL_USER}")],[InlineKeyboardButton("✅ تحققت من الاشتراك",callback_data="chk_sub")]])
async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    track_user(u.effective_user.id)
    if not await check_sub(c.bot,u.effective_user.id):await u.message.reply_text("⚠️ لازم تشترك في قناتنا الرسمية أولاً باه تستعمل البوت:",reply_markup=sub_kb());return

    if not await is_sub(c.bot, u.effective_user.id):
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("📢 اشترك في القناة أولاً", url=f"https://t.me{CHANNEL_USER}")]])
        await u.message.reply_text("⚠️ باش تستعمل البوت وتتيليشارجي التحديثات مجاناً، لازم تشترك في قناتنا الرسمية أولاً ثم ابعث /start:", reply_markup=kb)
        return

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

async def reset_ai(u: Update, c: ContextTypes.DEFAULT_TYPE):
    c.user_data.pop("ai_history", None)
    await u.message.reply_text("تم مسح سياق المحادثة مع المساعد. / AI chat context cleared.")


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
    title = f"📦 {dev_name(code)} ({code}) - {reg}\nنظامك الحالي: {os_label(code, current)}"
    if live:
        rows = []
        details = ["\nالمسار الذي أعاده خادم OTA، بالترتيب:"]
        for index, item in enumerate(live[:5], 1):
            version = item.get("ver") or item.get("ota_version") or "Official OTA"
            patch = item.get("security_patch")
            android = item.get("android")
            details.append(f"\n{index}. {version} — {item.get('size', 'الحجم غير متاح')}")
            if patch:
                details.append(f"\n   Security patch: {patch}")
            if android:
                details.append(f"\n   Android: {android}")
            url = "https://qusios-proxy.onrender.com/dl?url=" + quote(item["url"], safe="")
            short_version = str(version)[:28]
            label = f"خطوة {index}" if len(live) > 1 else "التحديث المتاح"
            rows.append([InlineKeyboardButton(f"⬇️ {label}: {short_version}", url=url)])
        if len(live) >= 5:
            details.append("\n\nتم عرض أول 5 نتائج متتابعة كحد أقصى.")
        details.append("\n\nملاحظة: هذه عروض أرجعها خادم OTA؛ لا تفترض أن تثبيت كل حزمة إلزامي. اتبع تعليمات الشركة لجهازك، وقد يعرض الخادم ترقية مباشرة إذا كانت مدعومة.")
        rows.append([InlineKeyboardButton("📘 طريقة التثبيت", callback_data="help"), MENU])
        await msg.edit_text(title + "\n" + "".join(details), reply_markup=InlineKeyboardMarkup(rows))
        return

    # Keep manually saved admin links as a clearly-labelled fallback only.
    # They are not mixed with live server results or presented as a verified chain.
    vers = get_versions(code) if len(regions(code)) == 1 else []
    item = next_version(vers, current)
    if not item:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📩 اطلب فحص التحديث من الأدمن", callback_data=f"req_{code}")],
            [MENU],
        ])
        await msg.edit_text(title + "\n\nلم يعرض خادم الشركة تحديثاً لهذا المسار حالياً، ولم أجد رابطاً محفوظاً مناسباً.", reply_markup=kb)
        return
    url = "https://qusios-proxy.onrender.com/dl?url=" + quote(item["url"], safe="")
    rows = [
        [InlineKeyboardButton(f"⬇️ رابط محفوظ: {item['ver']}", url=url)],
        [InlineKeyboardButton("📘 طريقة التثبيت", callback_data="help"), MENU],
    ]
    await msg.edit_text(title + "\n\nتنبيه: هذا رابط محفوظ يدوياً وليس نتيجة فحص حيّ حالياً؛ تحقق من توافقه مع جهازك ومنطقته.", reply_markup=InlineKeyboardMarkup(rows))


def normalize_ota_version(value, code):
    value = str(value or "").strip().upper()
    expected = base_code(code)
    if len(value) > 120 or not re.fullmatch(r"[A-Z0-9]{5,16}_[A-Z0-9][A-Z0-9._-]{4,}", value):
        return None
    if value.split("_", 1)[0] != expected:
        return None
    return value


async def run_ota_search(msg, code, reg, current, from_ota_version=None):
    try:
        chain = await asyncio.to_thread(fetch_live_ota, code, reg, int(current), from_ota_version, 5)
    except Exception as exc:
        print("OTA lookup failed:", code, reg, type(exc).__name__)
        chain = []
    await send_link(msg, code, reg, int(current), chain)

async def on_btn(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    try: await q.answer()
    except Exception: pass
    if q.data == "menu":
        await q.edit_message_text("Select a series or send any phone name / question:", reply_markup=main_kb())
    elif q.data.startswith("cat_"):
        kb = [[InlineKeyboardButton(f"{n} [{code}]", callback_data=f"dev_{code}")] for n, code in DEVICES.get(q.data[4:], []) if base_code(code) in CATALOG] + [[InlineKeyboardButton("<< Back", callback_data="menu")]]
        await q.edit_message_text("Select your device model:", reply_markup=InlineKeyboardMarkup(kb))
    elif q.data.startswith("all_"):
        await q.edit_message_text("اختر جهازك:", reply_markup=page_kb(int(q.data[4:])))
    elif q.data.startswith("dev_"):
        code = q.data[4:]
        await q.edit_message_text(f"{dev_name(code)} ({code})\nاختر المنطقة:", reply_markup=region_kb(code))
    elif q.data.startswith("qry_"):
        _, code, reg = q.data.split("_")
        if reg not in regions(code):
            return
        choices = android_versions(code, reg)
        if not choices:
            await q.edit_message_text("لا توجد نسخة Android موثقة لهذا الطراز والمنطقة في كتالوج OTA.", reply_markup=InlineKeyboardMarkup([[MENU]]))
            return
        rows = [[InlineKeyboardButton(os_label(code, v), callback_data=f"ver_{code}_{reg}_{v}")] for v in choices]
        rows.append([MENU])
        await q.edit_message_text("اختر إصدار النظام الحالي الموجود على هاتفك:", reply_markup=InlineKeyboardMarkup(rows))
    elif q.data.startswith("ver_"):
        _, code, reg, cur = q.data.split("_")
        if reg not in regions(code):
            return
        c.user_data["pending_ota_query"] = {"code": code, "region": reg, "android": int(cur)}
        prompt = (
            f"📦 {dev_name(code)} ({code}) — {reg}\n\n"
            "لأفضل مسار تحديث، أرسل قيمة OTA Version الحالية كاملة من معلومات النظام، "
            f"ويجب أن تبدأ بـ `{base_code(code)}_` وتحتوي على رقم البناء كاملاً.\n\n"
            "إذا لم تكن تعرفها، اضغط على زر الاستعلام العام؛ سيستخدم نقطة البداية الموجودة في كتالوج OTA، "
            "وقد لا يعرض كل التحديثات الوسيطة الخاصة ببنائك تحديداً."
        )
        rows = [
            [InlineKeyboardButton("استخدم الاستعلام العام", callback_data=f"auto_{code}_{reg}_{cur}")],
            [MENU],
        ]
        await q.edit_message_text(prompt, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")
    elif q.data.startswith("auto_"):
        _, code, reg, cur = q.data.split("_")
        if reg not in regions(code):
            return
        c.user_data.pop("pending_ota_query", None)
        await q.edit_message_text(f"⏳ أفحص المسار المتاح لـ {code} — {reg}...")
        await run_ota_search(q.message, code, reg, int(cur), None)
    elif q.data.startswith("req_"):
        model = q.data[4:]
        user = q.from_user
        await q.edit_message_text(f"Request sent to Admin for ({model})! It will be added soon.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("<< Main Menu", callback_data="menu")]]))
        try:
            await c.bot.send_message(ADMIN_ID, f"New Firmware Request!\n\nUser: {user.first_name} (@{user.username or 'no_user'})\nModel: {model}\n\nQuick Add:\n/add {model} ColorOS_15 LINK")
        except Exception:
            pass
    elif q.data == "fail_help":
        txt = "⚠️ حلول مشاكل فشل التثبيت (Verification / Installation Failed):\n\n✅ تطمّن: كل الملفات في البوت رسمية 100% ومن سيرفر الشركة مباشرة.\n\nإذا ظهر لك فشل التثبيت فالسبب أحد 4 أمور:\n1️⃣ اختلاف المنطقة: لا تثبّت روم عالمي على هاتف صيني (CN) أو العكس، ولا تخلط بين الهندي (IN) والأوروبي (EU).\n2️⃣ الرجوع لإصدار أقدم: لا يمكن تثبيت تحديث أقدم من الإصدار الموجود حالياً في هاتفك.\n3️⃣ تلف الملف: إذا انقطع النت أثناء التحميل في المتصفح قد يتلف الملف؛ استعمل تطبيق ADM أو 1DM.\n4️⃣ نقص المساحة: اترك 15GB فارغة على الأقل لفك ضغط التحديث."
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="menu")]]))
    elif q.data == "help":
        txt = "Local Install Guide:\n\n1. Download the .zip OTA package.\n2. Open Settings > About Device.\n3. Tap the ColorOS / Realme UI banner at the top.\n4. Tap the 3 dots (top right) > Local Install.\n5. Select the downloaded .zip file and reboot."
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("<< Back", callback_data="menu")]]))

async def on_msg(u: Update, c: ContextTypes.DEFAULT_TYPE):
    track_user(u.effective_user.id)
    if not await check_sub(c.bot,u.effective_user.id):await u.message.reply_text("⚠️ لازم تشترك في قناتنا الرسمية أولاً باه تستعمل البوت:",reply_markup=sub_kb());return

    if not await is_sub(c.bot, u.effective_user.id):
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("📢 اشترك في القناة أولاً", url=f"https://t.me{CHANNEL_USER}")]])
        await u.message.reply_text("⚠️ باش تستعمل البوت وتتيليشارجي التحديثات مجاناً، لازم تشترك في قناتنا الرسمية أولاً ثم ابعث /start:", reply_markup=kb)
        return

    pending = c.user_data.get("pending_ota_query")
    if pending:
        raw = u.message.text.strip()
        if raw.lower() in ("cancel", "الغاء", "إلغاء", "رجوع"):
            c.user_data.pop("pending_ota_query", None)
            await u.message.reply_text("تم إلغاء فحص OTA.", reply_markup=main_kb())
            return
        ota_version = normalize_ota_version(raw, pending["code"])
        if not ota_version:
            await u.message.reply_text(
                f"صيغة غير مطابقة. أرسل OTA Version يبدأ بـ `{base_code(pending['code'])}_`، "
                "أو اضغط زر الاستعلام العام في الرسالة السابقة.",
                parse_mode="Markdown",
            )
            return
        c.user_data.pop("pending_ota_query", None)
        m = await u.message.reply_text("⏳ أفحص التحديثات انطلاقاً من بناء هاتفك الحالي...")
        await run_ota_search(m, pending["code"], pending["region"], pending["android"], ota_version)
        return

    m = await u.message.reply_text("Processing...")
    code = await asyncio.to_thread(detect_model, u.message.text.strip())
    if code != "NONE":
        await m.edit_text(f"{dev_name(code)} ({code})\nاختر المنطقة:", reply_markup=region_kb(code))
    else:
        history = c.user_data.get("ai_history", [])
        ans = await asyncio.to_thread(ask_gemini, u.message.text.strip(), history)
        if ans == "NO_KEY":
            await m.edit_text("المساعد غير مهيأ حالياً. يرجى ضبط GEMINI_KEY في Render.")
        elif ans.startswith("AI_ERROR:"):
            await m.edit_text("تعذر على المساعد الرد الآن بسبب مشكلة مؤقتة في خدمة الذكاء الاصطناعي. حاول بعد قليل.")
        else:
            history = (history + [
                {"role": "user", "text": u.message.text.strip()},
                {"role": "model", "text": ans}
            ])[-12:]
            c.user_data["ai_history"] = history
            await m.edit_text(ans[:4000])

def main():
    if not TELEGRAM_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing")
    app = Application.builder().token(TELEGRAM_TOKEN).connect_timeout(30).read_timeout(30).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("add", add_cmd))
    app.add_handler(CommandHandler("resetai", reset_ai))
    app.add_handler(CallbackQueryHandler(on_btn))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_msg))
    print("qusiOS CLOUD PRO BOT RUNNING!")
    app.run_polling(drop_pending_updates=True)

main()
