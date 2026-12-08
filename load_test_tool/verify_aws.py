# -*- coding: utf-8 -*-
"""فحص تجريبي خفيف وآمن ضد رابط AWS (الجذر فقط — لا يلمس /ai إطلاقاً).

يتحقق من أن الطلبات تصل فعلياً إلى ALB/EC2 وليست مخدومة من كاش CloudFront،
وذلك بإضافة معامل فريد لكل طلب وفحص هيدر X-Cache.

يعتمد على مكتبة بايثون القياسية فقط (urllib + ThreadPoolExecutor).

الاستخدام:
    python verify_aws.py [عدد الطلبات]
"""

import sys
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

AWS_URL = "https://dvx00jqo594ek.cloudfront.net/"


def fetch(_i):
    url = f"{AWS_URL}?_load={uuid.uuid4().hex}"
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=30.0) as resp:
            resp.read()
            status = resp.status
            xcache = (resp.headers.get("X-Cache") or "none").lower()
    except Exception as exc:
        status = f"ERR:{type(exc).__name__}"
        xcache = "none"
    return status, xcache, (time.monotonic() - t0) * 1000.0


def main(n):
    cache = {"Miss": 0, "Hit": 0, "other": 0}
    statuses = {}
    latencies = []
    t0 = time.monotonic()

    with ThreadPoolExecutor(max_workers=20) as pool:
        for status, xcache, lat in pool.map(fetch, range(n)):
            latencies.append(lat)
            statuses[status] = statuses.get(status, 0) + 1
            if "miss" in xcache:
                cache["Miss"] += 1
            elif "hit" in xcache:
                cache["Hit"] += 1
            else:
                cache["other"] += 1

    elapsed = time.monotonic() - t0
    avg = sum(latencies) / len(latencies) if latencies else 0
    print("إجمالي الطلبات        :", n)
    print("توزيع أكواد الحالة    :", statuses)
    print(f"متوسط زمن الاستجابة   : {avg:.1f} ms")
    if latencies:
        print(f"أعلى زمن              : {max(latencies):.1f} ms")
    print(f"زمن الاختبار الكلي    : {elapsed:.2f} ثانية")
    print("حالة الكاش X-Cache    : "
          f"Miss={cache['Miss']}  Hit={cache['Hit']}  أخرى={cache['other']}")
    if cache["Hit"] == 0 and cache["Miss"] > 0:
        print("\n✔ جميع الطلبات وصلت فعلياً إلى الأصل (ALB/EC2) — غير مخبّأة.")
    elif cache["Hit"] > 0:
        print("\n⚠ بعض الطلبات خُدمت من كاش CloudFront (Hit) — تحقق من الإعداد.")
    else:
        print("\n(تعذّر تحديد حالة الكاش من الهيدر — تحقق من استجابة الخادم.)")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    main(n)
