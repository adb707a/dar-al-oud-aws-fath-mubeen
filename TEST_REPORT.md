# تقرير الاختبار — دار العود (فريق فتح مبين)

> تاريخ: 2026-12-08 · المنطقة: us-east-1 · الحساب: `[redacted]`
> حالة الستاك: `UPDATE_COMPLETE` · الحالة: **ناجح**

---

## 1. ملخص تنفيذي

النشر الحي يعمل بالكامل على AWS: المتجر + مستشار الهدايا + Bedrock (Nova) + Guardrails.
جميع الفحوصات الشاملة ناجحة (5/5)، واختبار الضغط الخفيف أعطى نسبة نجاح **100%** بدون أي خطأ.

| المعيار | النتيجة |
|---|---|
| الفحص الشامل | ✅ 5/5 ناجح |
| اختبار الضغط (100 طلب متزامن على `/`) | ✅ 100% نجاح |
| التوفر العالي (Target Group) | ✅ 2/2 حالات Healthy |
| CloudWatch Alarms | ✅ OK (بدون أي إنذار) |

---

## 2. حالة البنية التحتية

| المكوّن | الحالة |
|---|---|
| CloudFormation Stack | `UPDATE_COMPLETE` |
| EC2 (Auto Scaling Group) | خادمان `t3.micro` (Desired=2) |
| Target Group | كلا الخادمين `healthy` |
| RDS MySQL | `db.t3.micro` + `MultiAZ: true` (مفعّل رسميًا) |
| Load Balancer (منفذ 80) | يوجّه `forward` مباشرة |
| الخدمات على الخوادم | `dar-al-oud-store` active · `dar-al-oud-assistant` active · `nginx` active |

### ناتج الستاك
- **الموقع الآمن (HTTPS)**: `https://dvx00jqo594ek.cloudfront.net` ← **الرابط النهائي**
- **الموقع (ALB/HTTP مباشر)**: `http://dar-al-Appli-S2GZK576JFIf-1053653032.us-east-1.elb.amazonaws.com`
- **CloudFront (الصور)**: `https://d22nse2ja1dkks.cloudfront.net`
- **Guardrail ID**: `0oj1vxy5elr7` (الإصدار `1`)

---

## 3. الفحص الشامل (5/5 ناجح)

| # | الفحص | النتيجة | التفاصيل |
|---|---|---|---|
| 1 | الصفحة الرئيسية `/` | ✅ `200` | الحجم 9,641 بايت · ~0.62 ثانية |
| 2 | صفحة منتج `/product/1` | ✅ `200` | الحجم 1,262 بايت |
| 3 | صورة من CloudFront | ✅ `200` | `oud-001.jpg` · 16,852 بايت · `image/jpeg` |
| 4 | ملف `/ai/widget.js` | ✅ `200` | الحجم 21,281 بايت · يتضمّن إصلاحات iOS Safari |
| 5 | طلب `/ai/api/recommend` (Bedrock) | ✅ `200` | استجابة حقيقية من Nova · زمن 1.3 ثانية |

### 5. طلب `/ai/api/recommend` — تفاصيل رد Bedrock + Guardrails
- **الوضع**: `AI_MODE=bedrock` (مؤكَّد من `.env` على الخادم).
- **النموذج**: `amazon.nova-lite-v1:0` (Amazon Nova on-demand — بدون Claude).
- **Guardrail**: مُفعَّل — `GUARDRAIL_IDENTIFIER=0oj1vxy5elr7` / `GUARDRAIL_VERSION=1`.
- **الرد**: توصية حقيقية (أفضل منتج + 3 بدائل + سبب بالعربية الفصحى)، والحقل `blocked: false` يؤكد أن الحماية تحقّقت ولم تحجب الطلب الطبيعي.

**المحتوى المطلوب (طلب هدية طبيعي):**
```json
{"budget":300,"occasion":"parents","country":"Saudi Arabia","lang":"ar","wrap":false}
```
→ توصية: **سلة تمر وقهوة (240 ر.س)** + بدائل ضمن الميزانية، مع سبب مولّد بالذكاء الاصطناعي.

---

## 4. اختبار الضغط الخفيف (آمن للميزانية)

> ⚠️ تم الضغط على `/` فقط (100 طلب متزامن). **لم يتم الضغط على `/ai/api/recommend`** نهائيًا حفاظًا على رصيد Bedrock.

| المقياس | القيمة |
|---|---|
| عدد الطلبات | 100 (متزامن) |
| توزيع أكواد الحالة | `{200: 100}` |
| **نسبة النجاح** | **100.0%** |
| **متوسط زمن الاستجابة** | **1,699.6 ms** |
| الوسيط (P50) | 1,613.5 ms |
| الأدنى / الأقصى | 1,024.8 ms / 2,478.9 ms |
| الإنتاجية | 38.8 طلب/ثانية |
| زمن الاختبار الكلي | 2.58 ثانية |

> ملاحظة: متوسط زمن الاستجابة (~1.7 ثانية) سببه أن 100 طلب متزامن تتوزع على 4 عمليات gunicorn فقط (خادمان × عاملَين). لا أخطاء ولا انقطاع — السلوك متوقع على `t3.micro` مع هذا العدد.

---

## 5. المراقبة بعد الاختبار

| الفحص | الحالة |
|---|---|
| Target Group | كلا الخادمين `healthy` |
| CloudWatch Alarm `high-cpu` (CPU > 80%) | `OK` |
| CloudWatch Alarm `unhealthy-hosts` | `OK` |

**الخلاصة**: لا توجد إنذارات، ولا حالة غير صحية، ولا تجاوز للحدود بعد الضغط.

---

## 6. الإصلاحات المطبّقة في هذه الجولة

1. **RDS Multi-AZ**: فعّلت `MultiAZ: true` (تحديث الهاكاثون الرسمي).
2. **نموذج Amazon Nova**: `amazon.nova-lite-v1:0` في `app.py` + `cloudformation.yaml` + `.env` (بدل Claude).
3. **Listener منفذ 80**: يوجّه `forward` مباشرة للـ TargetGroup (عند غياب شهادة SSL).
4. **صلاحيات IAM**: أضفت `bedrock:InvokeModel`/`ApplyGuardrail` + قراءة بكيت النشر `s3:GetObject`/`ListBucket` لدور `AppInstanceRole`.
5. **SSM Parameters للـ Guardrail**: `guardrail_id`/`guardrail_version` (كانت مفقودة).
6. **gunicorn**: `$(command -v python3) -m gunicorn` + `gunicorn>=22.0,<24` في `requirements.txt`.
7. **Nginx**: `/ai/` → منفذ 5001 + `proxy_set_header Accept-Encoding ""` (لتفعيل `sub_filter`).
8. **بيئة Bedrock على EC2**: `EnvironmentFile=/opt/dar-al-oud/ai_assistant/.env` في وحدة systemd.
9. **iOS Safari**: `safe-area-inset-bottom` + `translateZ(0)` + `overscroll-behavior: contain` + قفل تمرير الخلفية.
10. **رفع نسخة محدّثة** إلى S3 (`app-bundle.tar.gz` 6.4 MiB + `bootstrap.sh`) وتحديث الخوادم الحية عبر SSM **بدون توقف** (كلا الخادمين ظلّا `healthy` طوال العملية).

---

## 7. روابط المعاينة

| الغرض | الرابط |
|---|---|
| **المتجر الحي (HTTPS)** | https://dvx00jqo594ek.cloudfront.net |
| المتجر (ALB/HTTP مباشر) | http://dar-al-Appli-S2GZK576JFIf-1053653032.us-east-1.elb.amazonaws.com |
| مستشار الهدايا (Lambda) | https://t2us4upqn6434urrt2opekjqjm0zdrvl.lambda-url.us-east-1.on.aws/ |
| صور CloudFront | https://d22nse2ja1dkks.cloudfront.net/ |

---

## 8. تفعيل HTTPS عبر CloudFront (جديد)

تم إنشاء توزيع CloudFront جديد يوجّه إلى ALB كـ Origin لخدمة المتجر عبر HTTPS بشكل دائم ونظيف.

| الإعداد | القيمة |
|---|---|
| Origin | ALB (`dar-al-Appli-...elb.amazonaws.com`) عبر HTTP (منفذ 80) |
| ViewerProtocolPolicy | `redirect-to-https` (أي رابط http أو https ينتهي على HTTPS) |
| AllowedMethods | GET, HEAD, OPTIONS, PUT, POST, PATCH, DELETE |
| CachedMethods | GET, HEAD, OPTIONS |
| الكوكيز | `Forward: all` (لجلسة السلة) |
| QueryString | `true` |
| Headers | `Host`, `Origin` |
| الضغط (Compress) | `false` (لضمان عمل `sub_filter` لحقن السكربت) |
| الشهادة | شهادة CloudFront الافتراضية (`*.cloudfront.net`) |

### نتائج اختبار HTTPS (من الخارج)

| الفحص | الرابط | النتيجة |
|---|---|---|
| الصفحة الرئيسية `/` | `https://dvx00jqo594ek.cloudfront.net/` | ✅ `200` (9,641 بايت) |
| التحويل التلقائي | `http://dvx00jqo594ek.cloudfront.net/` | ✅ `301` → `https://...` |
| ملف `/ai/widget.js` | `https://dvx00jqo594ek.cloudfront.net/ai/widget.js` | ✅ `200` (21,281 بايت) |
| حقن السكربت في HTML | (فحص الاستجابة) | ✅ وسم `<script src="/ai/widget.js">` موجود |
| طلب `/ai/api/recommend` (POST) | `https://dvx00jqo594ek.cloudfront.net/ai/api/recommend` | ✅ `200` (رد Bedrock + `blocked:false`) |

**الخلاصة**: كل الروابط تعمل عبر HTTPS بدون كسر مسار `/ai/` ولا حقن السكربت، مع تحويل تلقائي دائم من HTTP إلى HTTPS.
