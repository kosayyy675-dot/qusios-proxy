# QUSIOS Discovery Engine

## 1. الواجهات
| السيرفر | العنوان |
|---|---|
| CN | component-otapc-cn.allawntech.com/update/v3 |
| EU | component-otapc-eu.allawnos.com/update/v3 |
| IN | component-otapc-in.allawnos.com/update/v3 |
| GL | component-otapc-sg.allawnos.com/update/v3 |

مأخوذة من مكتبة oplus-ota. **لم يتم الاتصال بأي منها من بيئتي** (ConnectError). هي ليست API عامة موثقة للمطورين: المكتبة تحاكي عميل الهاتف، ولا أستطيع تأكيد أن الشركة تصرح بهذا الاستعمال.

## 2. البيانات المعادة (حسب كود المكتبة)
اسم الإصدار، OTA Version، الرابط، الحجم، MD5، Security Patch، Android، تاريخ النشر، رابط سجل التغييرات.
لا يوجد حقل لنوع التحديث. تصنيف Major / Security مستنتج من مقارنة ردين، وإلا Unclassified. الحزم كاملة، وليست Incremental.

## 3. الحدود
- كل استعلام يرجع حزمة واحدة، ولا توجد قائمة أجهزة أو سجل تحديثات من السيرفر.
- حدود السيرفر غير معلنة. المحرك: طلب واحد كل ثانية (OTA_MIN_INTERVAL)، تزامن 2، توقف بعد 5 إخفاقات متتالية.
- لا تخمين بناءات أو روابط. الأجهزة خارج المكتبة غير قابلة للاستعلام عبر المحرك حاليا.
- السجل ota_registry.json محلي ويضيع عند إعادة تشغيل Render.

## 4 و5. الأجهزة
208 طرازا (625 زوج طراز/منطقة) لها ملف استعلام. **المتحقق منها فعليا: 0**. 3 محاولات غير حاسمة (فشل اتصال)، و622 لم تختبر. لا يعني هذا أنها غير مدعومة.

## 6. حقيقي مقابل محاكاة
- حقيقي: محاولة واحدة لـ3 طرازات CN، كلها فشل اتصال.
- محاكاة: 14 اختبارا ناجحا.

## الاستعمال (Termux)
    python discovery.py probe NE2210 CN
    python discovery.py probe <MODEL> <REGION> --build <OTA_VERSION> --android 15
    python discovery.py scan --region CN --limit 20
    python discovery.py report
