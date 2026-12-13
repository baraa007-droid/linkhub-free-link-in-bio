# LinkHub — منصة روابط مجانية بالكامل 🔗

منصة Link-in-Bio أصلية التصميم والبرمجة، بوظائف مكافئة لمنصات الروابط المدفوعة — **وكل الميزات مجانية، بدون خطط مدفوعة وبدون مفاتيح API**.

An original link-in-bio platform with the full feature set — **every feature free, no paid tiers, no API keys**.

## الميزات / Features
- 🔐 حسابات وتسجيل دخول + **بروفايلات متعددة** لكل حساب
- 🧱 بلوكات: رابط، نص، صورة، فيديو، سوشيال، فورم اشتراك، منتج، FAQ، عدّاد تنازلي + **Collections**
- ↕️ سحب وإفلات للترتيب، إظهار/إخفاء، **جدولة** بداية/نهاية، **أنيميشن** (pulse/bounce/glow)، **أولوية/تثبيت**، **قفل برمز**، قواعد عرض
- 🎨 تصميم كامل: ثيمات، خلفية/تدرّج، ألوان أزرار ونص، شكل الزر، خطوط، تخطيط هيدر، أيقونات سوشيال، معاينة حية بشكل هاتف
- 📊 تحليلات: مشاهدات، نقرات، CTR، روابط الأكثر نقراً، مصادر الزيارة، أجهزة، دول، رسم يومي، **تصدير CSV**، Media Kit
- 🛍️ متجر: منتجات، طلبات، أكواد خصم، Checkout تجريبي (بدون دفع حقيقي)
- 💬 جمهور ورسائل: مشتركون، صندوق وارد، ردود، Broadcasts للمشتركين
- 📱 مشاركة: **QR Code** قابل للتنزيل، بطاقة أعمال، روابط مختصرة `/s/code` مع عدّاد نقرات
- ⚙️ إعدادات: Slug، SEO، ظهور عام/خاص، تحذير محتوى حساس
- 🌍 واجهة عربي/إنجليزي (RTL/LTR) وصفحة عامة `/u/slug`
- 👤 حساب تجريبي جاهز: `demo@linkhub.local` / `demo1234` وبروفايل `/u/baraa`

## التشغيل / Run
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
# افتح http://localhost:8000
```

## النشر المجاني / Deploy (Vercel)
المشروع جاهز بـ `vercel.json` و`api/index.py` — استورد الريبو على Vercel واختر Preset: **Other**، بدون أي متغيرات بيئة.
ملاحظة: على Vercel قاعدة SQLite تعيش في `/tmp` (بيانات تجريبية مؤقتة تتصفّر عند إعادة تشغيل النسخة) — للإنتاج الدائم وصّل قاعدة خارجية وغيّر `DATABASE_PATH`.

## الاختبارات / Tests
```bash
pip install -r requirements-dev.txt
pytest -q
```

## التقنيات
Python · FastAPI · SQLite · Vanilla JS/CSS · segno (QR) — صفر تكلفة تشغيل.

MIT License · Built by Baraa Abu Musameh
