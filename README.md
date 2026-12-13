# MrALW Clip

ينقل صور الحافظة من Windows إلى iPhone عبر الشبكة المحلية. يتيح تطبيق الهاتف معاينة الصور ونسخها وتحريرها واستخراج النص منها. يعمل النقل بين الجهازين مباشرة ولا يحتاج إلى حساب سحابي.

**نسخة المصدر** — Windows `0.3.5` وiPhone `0.2.2` على iOS 16 أو أحدث.

## التحميل

افتح [GitHub Releases](https://github.com/alwaleedalharti/MrALW-Clips-Public/releases) واختر **Assets**. إذا كانت الصفحة فارغة، فلم يُنشر إصدار جاهز للتنزيل بعد.

| الجهاز | الملف | طريقة الاستخدام |
| --- | --- | --- |
| Windows x64 | `MrALWClip.exe` | ضعه في مجلد ثابت وشغّله |
| iPhone | `MrALWClip-unsigned.ipa` | يتطلب توقيعًا متوافقًا مع جهازك قبل التثبيت |

يمكنك مقارنة بصمة الملف مع `SHA256SUMS.txt` المرفق بالإصدار. لحسابها على Windows استخدم `Get-FileHash .\MrALWClip.exe -Algorithm SHA256` في PowerShell.

## أول صورة

1. صِل الجهازين بالشبكة المحلية نفسها. استخدم شبكة موثوقة.
2. افتح التطبيق على Windows واختر **بدء الاتصال** ثم **ربط جهاز**.
3. امسح رمز QR من داخل تطبيق iPhone واسمح له بالوصول إلى الكاميرا والشبكة المحلية. أبقِ التطبيق مفتوحًا في المقدمة أثناء النقل.
4. التقط صورة تجريبية عبر `Win + Shift + S` وتحقّق من ظهورها مرة واحدة على الهاتف.

مراقبة صور الحافظة تلقائية افتراضيًا أثناء عمل الاتصال. للتحكم في كل صورة افتح **الإعدادات ← النقل والحافظة ← الإرسال اليدوي فقط** واحفظ. أرسل الصورة من الزر أو عبر `Ctrl + Shift + Enter` داخل نافذة التطبيق.

### بدء التشغيل في Windows

افتح **الإعدادات ← التشغيل والخلفية** وفعّل **تسجيل التطبيق في بدء تشغيل Windows** ثم احفظ. يمكنك التراجع من المكان نفسه. إذا عطّلت التطبيق من **إدارة المهام ← تطبيقات بدء التشغيل** فأعد تمكينه من هناك. سجّل التطبيق بعد وضعه في مساره النهائي.

## البناء والاختبار

- على Windows ثبّت Python 3.12 وشغّل `.\windows\build.ps1` من PowerShell في جذر المشروع. تجد الملف التنفيذي في `windows\dist`.
- على macOS استخدم Xcode مع iOS 26 SDK وXcodeGen، ثم شغّل `bash ios/build-unsigned.sh`. يوجد الناتج في `ios/build/`. تتطلب اختبارات `bash ios/preview-ui.sh` محاكي iPhone بنظام iOS 26.2.
- لاختبارات Python ثبّت `windows/requirements.txt` في بيئة افتراضية ثم شغّل `python -m unittest discover -s tests -v`.

### للمشرفين

من [Build MrALW Clip](https://github.com/alwaleedalharti/MrALW-Clips-Public/actions/workflows/build.yml) اختر **Run workflow** على الفرع `main`. يبني `windows` أو `ios` منصة واحدة، ويختبر `all` المنصتين دون نشر إصدار. تُحفظ مخرجات البناء في Artifacts لثلاثة أيام.

اختيار `release` ينشر إصدارًا عامًا بعد نجاح المنصتين وفحوص الملفات. راجع الإصدارات وحدّث بيان البصمات بعد تجهيز الملفات للتثبيت في Git. نفّذ الأوامر التالية من جذر المشروع في Bash مع GNU coreutils، مع التأكد من أن الملفات المتتبعة تطابق النسخة المراد نشرها.

```bash
git ls-files -z | grep -zvx 'SOURCE-SHA256.txt' | xargs -0 sha256sum > SOURCE-SHA256.txt
sha256sum -c --quiet SOURCE-SHA256.txt
git add SOURCE-SHA256.txt
```

[الخصوصية والإبلاغ](SECURITY.md) · [بروتوكول النقل](docs/PROTOCOL.md) · [مصادر الرسوم وترخيص الأيقونات](windows/assets/PROVENANCE.md)
