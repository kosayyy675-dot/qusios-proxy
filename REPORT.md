# تقرير v4

## الملفات المعدلة
ota_fetch.py, live_ota.py, ver_manager.py, bot.py, app.py, worker.js, requirements.txt, devices_catalog.json (مولد). جديد: tests/, .env.example, REPORT.md.

## المشاكل المكتشفة والمصلحة
- الاستعلام العام كان يرجع فارغا لكل منطقة لها رمز NV.
- كل الأخطاء كانت تظهر على أنها "لا يوجد تحديث"، والنتيجة الفاشلة كانت تحفظ في الكاش.
- ver_manager فقد الحفظ في GitHub (الروابط تضيع بعد إعادة تشغيل Render).
- إمكانية تشغيل أكثر من نسخة من البوت.
- لا إعادة محاولة، ولا دمج للطلبات المتزامنة، ولا منع للرجوع إلى بناء أقدم.
- مفتاح Gemini كان في رابط الطلب (صار في header).

## الأجهزة
208 طرازا Supported (لها ملف استعلام)، و3 Unverified: CPH2499, PHK110YS, PJE110YS. غير ذلك Unsupported.
PJY110 (الموجود في firmware_db.json) ليس في المكتبة، فلا يظهر في القوائم ولا يخمن له بناء. رابطه المحفوظ باق.
devices_catalog.json في الملف المرفق كان فارغا ({}).

## حدود oplus-ota 0.1.0
- ترجع حزمة كاملة واحدة (الأحدث حسب الطلب)، لا سجل التحديثات. التسلسل لا يظهر إلا إذا رجعه السيرفر خطوة خطوة، ولا ضمان لذلك. لا يمكن ضمان عدم القفز فوق تحديثات وسيطة.
- ترسل isRealme=0 و IMEI صفريا، وتعرف نفسها كعميل OTA.
- لا تعطي نوع التحديث أو Beta أو ARB.
- تفتح اتصالا جديدا لكل طلب (لا إعادة استخدام)، ومهلتها 30 ثانية ثابتة.

## Headers
حسب طلبك، /dl و Worker لا يرسلان userId ولا User-Agent مستعارا افتراضيا. قد يرفض المصدر بعض الروابط (403 أو خطأ 2306). OTA_CLIENT_HEADERS=1 يرجع السلوك السابق، والقرار لك.

## الاختبارات
نجحت 12 اختبارا (mock): بحث، طراز مجهول، منطقة خاطئة، وصول الاستعلام العام للسيرفر، فشل الشبكة، أمني ثم رئيسي، الحلقات، رابط منتهي مع Range، SSRF، مهلة Gemini، صلاحية الأدمن، الاشتراك.
فحص صياغة Python و JavaScript وسلامة ZIP.

## لم يختبر
لا سيرفرات أوبو، ولا روابط حية، ولا Telegram أو Gemini أو Render أو Cloudflare. لم يقس زمن الاستعلام قبل/بعد لأنه يحتاج اتصالا حيا. تصنيف الأجهزة حسب الفئة (A/Reno) لم يضف لعدم وجود بيانات موثوقة.

## ملاحظة
users_db.json ما زال محليا ويضيع بعد إعادة التشغيل. لم أرفعه إلى GitHub لأن المستودع عام.

## التثبيت (Termux)
    cp ~/storage/downloads/qusios_v4.zip ~/ && cd ~/qusios_proxy
    cp -r . ~/qusios_backup && unzip -o ~/qusios_v4.zip
    pip install -r requirements.txt && python tests/test_all.py
    git add -A . ':!users_db.json' && git commit -m v4 && git push origin master
أول مرة فقط للتخزين الدائم: git push origin HEAD:data

## Render
Start command كما هو (python app.py أو gunicorn app:app). المتغيرات في .env.example. يلزم Python 3.11 أو أحدث. GITHUB_TOKEN من نوع fine-grained بصلاحية Contents لهذا المستودع فقط.

## Cloudflare
الصق worker.js في Worker جديد، اعمل Deploy، ثم ضع رابطه في PROXY_URL. (متغير OTA_CLIENT_HEADERS يضبط داخل الـWorker أيضا).

## التغييرات (v4)
حالات خطأ منفصلة، retry مع backoff، دمج الطلبات، منع البناء الأقدم، البناء الحالي وتاريخ النشر في البطاقة، حفظ GitHub، قفل نسخة البوت.
