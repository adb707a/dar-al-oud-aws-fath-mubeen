# -*- coding: utf-8 -*-
"""لوحة اختبار حمل متجر «دار العود».

أداة سطح مكتب خفيفة (tkinter/ttk) لقياس أداء المتجر في ثلاث أوضاع:
  1) اختبار الثبات على AWS (CloudFront).
  2) اختبار الذروة والتوسّع على AWS (لإثارة Auto Scaling).
  3) اختبار المشكلة الأصلية على نسخة الاستضافة المجانية (عامل واحد).

تعمل الواجهة في الخيط الرئيسي، بينما يتم الإرسال عبر ThreadPoolExecutor +
urllib (مكتبة بايثون القياسية فقط — بدون أي اعتماد خارجي) في خيط منفصل،
فلا تتجمّد الواجهة إطلاقاً ولا يكون جهاز التشغيل عنق زجاجة.

قفل الأمان: تُرفض برمجياً أي روابط/مسارات تحتوي على /ai أو /recommend أو
bedrock، لضمان عدم استهلاك رصيد Amazon Bedrock نهائياً.
"""

import math
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import tkinter as tk
from tkinter import ttk, messagebox

# ---------------------------------------------------------------------------
# إعدادات ثابتة
# ---------------------------------------------------------------------------
AWS_URL = "https://dvx00jqo594ek.cloudfront.net/"
FREE_URL_DEFAULT = "https://dar-al-oud-free.onrender.com/"
LOCAL_URL = "http://127.0.0.1:8000/"

# كلمات محظورة لأي رابط (قفل الأمان — حماية رصيد Bedrock).
FORBIDDEN = ("/ai", "recommend", "bedrock")

# ألوان حالة هادئة فقط (أخضر / أحمر / رمادي).
GREEN = "#2e7d32"
RED = "#c62828"
GRAY = "#616161"
BG = "#f4f5f7"
CARD = "#ffffff"
FG = "#263238"

FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI", 13, "bold")
FONT_MONO = ("Consolas", 9)


# ---------------------------------------------------------------------------
# محرّك الاختبار (خيط منفصل — ThreadPoolExecutor + urllib قياسية)
# ---------------------------------------------------------------------------
class Stats:
    """حصيلة الاختبار — آمن للخيوط (تُحدَّث من عدة خيوط عامل)."""

    def __init__(self):
        self._lock = threading.Lock()
        self.sent = 0
        self.done = 0
        self.ok = 0
        self.fail = 0
        self.errors = 0
        self.timeouts = 0
        self.total_ms = 0.0
        self.min_ms = float("inf")
        self.max_ms = 0.0
        self.cached = 0
        self.miss = 0
        self.per_second = {}  # second_index -> [count, total_ms]

    def bump_sent(self):
        with self._lock:
            self.sent += 1

    def record_error(self, is_timeout):
        with self._lock:
            self.done += 1
            self.fail += 1
            if is_timeout:
                self.timeouts += 1
            else:
                self.errors += 1

    def record(self, status, lat_ms, sec, xcache):
        with self._lock:
            self.done += 1
            self.total_ms += lat_ms
            self.min_ms = min(self.min_ms, lat_ms)
            self.max_ms = max(self.max_ms, lat_ms)
            if status == 200:
                self.ok += 1
            else:
                self.fail += 1
            if "hit" in xcache:
                self.cached += 1
            elif "miss" in xcache:
                self.miss += 1
            b = self.per_second.setdefault(sec, [0, 0.0])
            b[0] += 1
            b[1] += lat_ms

    def snapshot(self, elapsed):
        with self._lock:
            done = self.done
            return {
                "sent": self.sent,
                "done": done,
                "ok": self.ok,
                "fail": self.fail,
                "errors": self.errors,
                "timeouts": self.timeouts,
                "avg_ms": round(self.total_ms / done, 1) if done else 0.0,
                "min_ms": round(self.min_ms, 1) if done else 0.0,
                "max_ms": round(self.max_ms, 1),
                "cached": self.cached,
                "miss": self.miss,
                "per_second": {k: v[:] for k, v in self.per_second.items()},
                "elapsed": round(elapsed, 2),
            }


def run_engine(url, total, duration, cache_bust, stop_event, out_queue):
    """يرسل `total` طلباً موزّعاً بالتساوي على `duration` ثانية (في خيط منفصل)."""
    stats = Stats()
    start = time.monotonic()
    interval = duration / total if total else 0.0
    opener = urllib.request.build_opener()

    def worker(_i):
        target = url
        if cache_bust:
            sep = "&" if "?" in url else "?"
            target = f"{url}{sep}_load={uuid.uuid4().hex}"
        stats.bump_sent()
        t0 = time.monotonic()
        try:
            with opener.open(target, timeout=30.0) as resp:
                resp.read()
                status = resp.status
                xcache = (resp.headers.get("X-Cache") or "").lower()
        except Exception as exc:
            is_timeout = isinstance(exc, TimeoutError) or (
                isinstance(exc, urllib.error.URLError)
                and isinstance(getattr(exc, "reason", None), TimeoutError))
            stats.record_error(is_timeout)
            return
        lat = (time.monotonic() - t0) * 1000.0
        sec = max(0, int(t0 - start))
        stats.record(status, lat, sec, xcache)

    done_flag = threading.Event()

    def reporter():
        while True:
            time.sleep(0.5)
            out_queue.put(("progress", stats.snapshot(time.monotonic() - start)))
            if done_flag.is_set():
                break

    rep = threading.Thread(target=reporter, daemon=True)
    rep.start()

    futures = []
    with ThreadPoolExecutor(max_workers=100) as pool:
        next_at = start
        for i in range(total):
            if stop_event.is_set():
                break
            futures.append(pool.submit(worker, i))
            next_at += interval
            delay = next_at - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        for f in futures:
            try:
                f.result()
            except Exception:
                pass

    done_flag.set()
    out_queue.put(("done", stats.snapshot(time.monotonic() - start)))
    rep.join(timeout=1.0)


# ---------------------------------------------------------------------------
# إعدادات الأوضاع الثلاثة
# ---------------------------------------------------------------------------
# كل وضع: (عنوان، وصف، مدى إجمالي الطلبات، مدى المدة، القيم الافتراضية،
#          أقصى معدل طلب/ثانية، هل الرابط ثابت؟، هل نكسر الكاش؟)
MODES = {
    1: dict(
        title="اختبار الثبات (AWS)",
        desc=("إثبات صمود المتجر بنسبة نجاح عالية جداً مع بقاء التصفح سلساً\n"
              "أمام اللجنة دون إسقاط الخادمين. موجّه إلى المتجر الحي فقط."),
        total_range=(100, 3000), dur_range=(5, 60),
        total_default=800, dur_default=25, max_rate=100,
        fixed_url=True, cache_bust=True,
    ),
    2: dict(
        title="اختبار الذروة والتوسّع (AWS)",
        desc=("موجات مستمرة بمعدل مرتفع لدفع استهلاك المعالج وإثارة\n"
              "Auto Scaling فعلياً. كل طلب يحمل معاملاً فريداً ليتجاوز كاش\n"
              "CloudFront ويصل فعلياً إلى ALB و EC2. استخدم زر «إيقاف فوري»."),
        total_range=(1000, 20000), dur_range=(60, 300),
        total_default=9750, dur_default=150, max_rate=150,
        fixed_url=True, cache_bust=True,
    ),
    3: dict(
        title="اختبار المشكلة الأصلية (استضافة مجانية)",
        desc=("عدد محدود من الطلبات على نسخة المتجر المستضافة مجاناً (عامل واحد)\n"
              "لإظهار البطء والتكدّس الحقيقي. حد أمان أقصى 80 طلباً لتجنّب\n"
              "مخالفة شروط المنصة المجانية."),
        total_range=(5, 80), dur_range=(1, 10),
        total_default=50, dur_default=3, max_rate=80,
        fixed_url=False, cache_bust=False,
    ),
}


# ---------------------------------------------------------------------------
# الواجهة
# ---------------------------------------------------------------------------
class LoadTestApp:
    def __init__(self, root):
        self.root = root
        self.root.title("لوحة اختبار حمل متجر دار العود")
        self.root.configure(bg=BG)
        self.root.minsize(720, 640)

        self.msg_q = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.running = False
        self.local_proc = None
        self._syncing = False

        self.vars = {}
        for m, cfg in MODES.items():
            self.vars[m] = {
                "total": tk.IntVar(value=cfg["total_default"]),
                "dur": tk.IntVar(value=cfg["dur_default"]),
                "rate": tk.StringVar(value=""),
                "url": tk.StringVar(value=self._default_url(m)),
            }

        # ملخص النتائج
        self.summary = {k: tk.StringVar(value="—") for k in (
            "sent", "ok", "fail", "rate_pct", "avg", "max", "min",
            "actual", "cache", "status")}

        self._build_ui()
        self.root.after(100, self._poll_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------ أدوات مساعدة ------------------------------
    def _default_url(self, mode):
        return AWS_URL if MODES[mode]["fixed_url"] else FREE_URL_DEFAULT

    def _current_mode(self):
        return self.notebook.index(self.notebook.select()) + 1

    # ------------------------------ بناء الواجهة ------------------------------
    def _build_ui(self):
        outer = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        outer.pack(fill="both", expand=True)

        # العنوان
        title = tk.Label(outer, text="لوحة اختبار حمل متجر دار العود",
                         font=FONT_TITLE, bg=BG, fg=FG, anchor="e", justify="right")
        title.pack(fill="x")
        sub = tk.Label(outer, text="قياس أداء المتجر على AWS وفي الاستضافة المجانية — "
                                    "آمن للميزانية (لا يلمس /ai إطلاقاً)",
                       font=("Segoe UI", 9), bg=BG, fg=GRAY,
                       anchor="e", justify="right")
        sub.pack(fill="x", pady=(2, 10))

        # تبويبات الأوضاع الثلاثة
        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill="x")
        self.tabs = {}
        for m in (1, 2, 3):
            frame = tk.Frame(self.notebook, bg=BG)
            self.notebook.add(frame, text=MODES[m]["title"])
            self.tabs[m] = frame
            self._build_mode_tab(m, frame)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # شريط الرابط الهدف + الأزرار
        urlbar = tk.Frame(outer, bg=CARD, relief="groove", bd=1, padx=10, pady=8)
        urlbar.pack(fill="x", pady=8)
        tk.Label(urlbar, text="الرابط الهدف:", font=FONT_BOLD, bg=CARD, fg=FG,
                 anchor="e").pack(side="right")
        self.url_label = tk.Label(urlbar, textvariable=self.vars[1]["url"],
                                  font=FONT_MONO, bg=CARD, fg=GRAY, anchor="e")
        self.url_label.pack(side="right", padx=(8, 0))

        btns = tk.Frame(outer, bg=BG)
        btns.pack(fill="x", pady=(0, 8))
        self.start_btn = tk.Button(btns, text="بدء الاختبار", font=FONT_BOLD,
                                   bg=GREEN, fg="white", activebackground=GREEN,
                                   relief="flat", padx=18, pady=6,
                                   command=self._on_start)
        self.start_btn.pack(side="right")
        self.stop_btn = tk.Button(btns, text="إيقاف فوري", font=FONT_BOLD,
                                  bg=RED, fg="white", activebackground=RED,
                                  relief="flat", padx=18, pady=6,
                                  state="disabled", command=self._on_stop)
        self.stop_btn.pack(side="right", padx=(8, 0))
        self.local_btn = tk.Button(btns, text="خادم محلي احتياطي (محاكاة استضافة محدودة)",
                                   font=FONT, bg=CARD, fg=FG, relief="groove",
                                   padx=12, pady=6, command=self._on_local_server)
        self.local_btn.pack(side="left")

        # ملخص النتائج
        summary = tk.LabelFrame(outer, text="ملخص النتائج", font=FONT_BOLD,
                                bg=CARD, fg=FG, padx=10, pady=8, labelanchor="ne")
        summary.pack(fill="x")
        grid = tk.Frame(summary, bg=CARD)
        grid.pack(fill="x")
        cells = [
            ("sent", "إجمالي الطلبات"),
            ("ok", "الناجحة (200)"),
            ("fail", "الفاشلة / المتأخرة"),
            ("rate_pct", "نسبة النجاح"),
            ("avg", "متوسط الزمن (ms)"),
            ("max", "أعلى زمن (ms)"),
            ("min", "أدنى زمن (ms)"),
            ("actual", "المعدل الفعلي (طلب/ث)"),
            ("cache", "من الكاش / من الأصل"),
        ]
        for idx, (key, label) in enumerate(cells):
            r, c = divmod(idx, 3)
            cell = tk.Frame(grid, bg=CARD, padx=6, pady=2)
            cell.grid(row=r, column=c, sticky="w")
            tk.Label(cell, text=label + ":", font=FONT, bg=CARD, fg=GRAY,
                     anchor="e").pack(side="right")
            tk.Label(cell, textvariable=self.summary[key], font=FONT_BOLD,
                     bg=CARD, fg=FG).pack(side="right", padx=(4, 0))
        for c in range(3):
            grid.columnconfigure(c, weight=1)

        # شريط الحالة
        self.status_var = tk.StringVar(value="جاهز. اختر الوضع ثم اضغط «بدء الاختبار».")
        status = tk.Label(outer, textvariable=self.status_var, font=FONT,
                          bg=BG, fg=GRAY, anchor="e", justify="right")
        status.pack(fill="x", pady=(6, 2))

        # جدول ملخص كل ثانية
        table_lbl = tk.Label(outer, text="ملخص كل ثانية", font=FONT_BOLD,
                             bg=BG, fg=FG, anchor="e")
        table_lbl.pack(fill="x", pady=(6, 2))
        tree_frame = tk.Frame(outer, bg=CARD)
        tree_frame.pack(fill="both", expand=True)
        cols = ("sec", "count", "avg")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings",
                                 height=8)
        self.tree.heading("sec", text="الثانية")
        self.tree.heading("count", text="عدد الطلبات")
        self.tree.heading("avg", text="متوسط الزمن (ms)")
        self.tree.column("sec", anchor="center", width=120)
        self.tree.column("count", anchor="center", width=140)
        self.tree.column("avg", anchor="center", width=180)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="right", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

    def _build_mode_tab(self, m, frame):
        cfg = MODES[m]
        v = self.vars[m]

        tk.Label(frame, text=cfg["desc"], font=FONT, bg=BG, fg=FG,
                 anchor="e", justify="right", wraplength=640).pack(
            fill="x", pady=(10, 8))

        # شريط إجمالي الطلبات
        row = tk.Frame(frame, bg=BG)
        row.pack(fill="x", pady=4)
        tk.Label(row, text="إجمالي الطلبات:", font=FONT, bg=BG, fg=GRAY,
                 anchor="e").pack(side="right")
        tk.Label(row, textvariable=v["total"], font=FONT_BOLD, bg=BG, fg=FG,
                 width=6, anchor="e").pack(side="right")
        s1 = ttk.Scale(frame, from_=cfg["total_range"][0], to=cfg["total_range"][1],
                       variable=v["total"], command=lambda _x, mm=m: self._sync(mm))
        s1.pack(fill="x", pady=(0, 6))

        # شريط المدة
        row = tk.Frame(frame, bg=BG)
        row.pack(fill="x", pady=4)
        tk.Label(row, text="المدة (ثانية):", font=FONT, bg=BG, fg=GRAY,
                 anchor="e").pack(side="right")
        tk.Label(row, textvariable=v["dur"], font=FONT_BOLD, bg=BG, fg=FG,
                 width=6, anchor="e").pack(side="right")
        s2 = ttk.Scale(frame, from_=cfg["dur_range"][0], to=cfg["dur_range"][1],
                       variable=v["dur"], command=lambda _x, mm=m: self._sync(mm))
        s2.pack(fill="x", pady=(0, 6))

        # المعدل المحسوب
        tk.Label(frame, textvariable=v["rate"], font=FONT_BOLD, bg=BG, fg=GREEN,
                 anchor="e", justify="right").pack(fill="x", pady=(2, 2))

        # حقل الرابط (للأوضاع ذات الرابط القابل للتعديل فقط)
        if not cfg["fixed_url"]:
            urlrow = tk.Frame(frame, bg=BG)
            urlrow.pack(fill="x", pady=(4, 4))
            tk.Label(urlrow, text="رابط النسخة المجانية:", font=FONT, bg=BG,
                     fg=GRAY, anchor="e").pack(side="right")
            tk.Entry(urlrow, textvariable=v["url"], font=FONT_MONO, width=44,
                     justify="right").pack(side="right", padx=(8, 0))

        self._sync(m)

    # ------------------------------ ربط الشريطين ------------------------------
    def _sync(self, m):
        if self._syncing:
            return
        self._syncing = True
        try:
            cfg = MODES[m]
            v = self.vars[m]
            total = int(v["total"].get())
            dur = int(v["dur"].get())

            tmin, tmax = cfg["total_range"]
            dmin, dmax = cfg["dur_range"]
            total = max(tmin, min(tmax, total))
            dur = max(dmin, min(dmax, dur))
            dur = max(1, dur)                     # المدة لا تقل عن ثانية واحدة

            # قاعدة "يستحيل اختيار أرقام متناقضة": المعدل لا يتجاوز إجمالي
            # الطلبات (المدة >= 1) ولا يتجاوز السقف المسموح للوضع.
            if dur > total:
                dur = total
            if total / dur > cfg["max_rate"]:
                dur = math.ceil(total / cfg["max_rate"])
            if dur > dmax:
                dur = dmax
                total = min(tmax, int(dur * cfg["max_rate"]))

            v["total"].set(int(total))
            v["dur"].set(int(dur))
            rate = total / dur
            rate_txt = f"{rate:.1f}".rstrip("0").rstrip(".")
            v["rate"].set(f"المعدل المحسوب: {int(total)} طلب ÷ {int(dur)} ثانية"
                          f" ≈ {rate_txt} طلب/ثانية")
        finally:
            self._syncing = False

    def _on_tab_changed(self, _evt):
        m = self._current_mode()
        self.url_label.configure(textvariable=self.vars[m]["url"])

    # ------------------------------ قفل الأمان ------------------------------
    def _security_check(self, url):
        low = (url or "").lower()
        for word in FORBIDDEN:
            if word in low:
                return False, word
        return True, ""

    # ------------------------------ البدء / الإيقاف ------------------------------
    def _on_start(self):
        if self.running:
            return
        m = self._current_mode()
        v = self.vars[m]
        self._sync(m)
        total = int(v["total"].get())
        dur = int(v["dur"].get())
        url = v["url"].get().strip()

        if not url.startswith(("http://", "https://")):
            messagebox.showerror("رابط غير صالح",
                                 "أدخل رابطاً يبدأ بـ http:// أو https://")
            return
        ok, word = self._security_check(url)
        if not ok:
            messagebox.showerror(
                "قفل الأمان — الطلب مرفوض",
                f"هذا الرابط يحتوي على مسار محظور ({word}).\n"
                "يُمنع إرسال أي طلب إلى /ai أو /recommend حفاظاً على رصيد Bedrock.")
            return

        # تفريغ النتائج السابقة
        for k in self.summary:
            self.summary[k].set("—")
        for row in self.tree.get_children():
            self.tree.delete(row)

        self.stop_event.clear()
        self.running = True
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status_var.set(f"جارٍ الإرسال: {total} طلب خلال {dur} ثانية → {url}")

        self.worker = threading.Thread(
            target=run_engine,
            args=(url, total, dur, MODES[m]["cache_bust"],
                  self.stop_event, self.msg_q),
            daemon=True)
        self.worker.start()

    def _on_stop(self):
        self.stop_event.set()
        self.status_var.set("تم طلب الإيقاف الفوري — في انتظار إنهاء الطلبات الجارية...")

    def _on_local_server(self):
        """خطة الطوارئ: تشغيل نسخة المتجر محلياً بعامل واحد على localhost."""
        if self.local_proc and self.local_proc.poll() is None:
            messagebox.showinfo("الخادم المحلي", "الخادم المحلي يعمل بالفعل.")
            return
        script_dir = Path(__file__).resolve().parent
        run_local = script_dir.parent / "free_store" / "run_local.py"
        if not run_local.exists():
            messagebox.showerror("ملف مفقود",
                                 f"لم يتم العثور على {run_local}")
            return
        try:
            # استخدم python.exe (وليس pythonw) ليعمل الخادم بنافذة أوامر مرئية
            # تظهر سجلاته أثناء التشغيل.
            python_exe = sys.executable.replace("pythonw", "python")
            self.local_proc = subprocess.Popen(
                [python_exe, str(run_local)],
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        except Exception as exc:
            messagebox.showerror("خطأ", f"تعذّر تشغيل الخادم المحلي:\n{exc}")
            return
        # وجّه الوضع الثالث إلى الخادم المحلي
        self.vars[3]["url"].set(LOCAL_URL)
        self.notebook.select(2)
        self.url_label.configure(textvariable=self.vars[3]["url"])
        self.status_var.set("تم تشغيل الخادم المحلي — محاكاة استضافة محدودة الموارد (عامل واحد).")
        # تأكّد بعد ثوانٍ أنه استجاب
        self.root.after(2500, self._check_local)

    def _check_local(self):
        import urllib.request
        try:
            with urllib.request.urlopen(LOCAL_URL + "health", timeout=3) as r:
                body = r.read(200).decode("utf-8", "ignore")
            self.status_var.set("الخادم المحلي يعمل ✓ (محاكاة استضافة محدودة الموارد — عامل واحد)")
        except Exception:
            self.status_var.set("الخادم المحلي لم يستجب بعد — تحقّق من نافذة التشغيل.")

    # ------------------------------ تحديث الواجهة ------------------------------
    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.msg_q.get_nowait()
                if kind == "progress":
                    self._render_snapshot(payload, final=False)
                elif kind == "done":
                    self._render_snapshot(payload, final=True)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _render_snapshot(self, s, final):
        done = s["done"]
        self.summary["sent"].set(str(s["sent"]))
        self.summary["ok"].set(str(s["ok"]))
        self.summary["fail"].set(str(s["fail"] + s["errors"] + s["timeouts"]))
        pct = (s["ok"] / done * 100.0) if done else 0.0
        self.summary["rate_pct"].set(f"{pct:.1f}%")
        self.summary["avg"].set(str(s["avg_ms"]))
        self.summary["max"].set(str(s["max_ms"]))
        self.summary["min"].set(str(s["min_ms"]))
        actual = (done / s["elapsed"]) if s["elapsed"] > 0 else 0.0
        self.summary["actual"].set(f"{actual:.1f}")
        self.summary["cache"].set(f"{s['cached']} / {s['miss']}")

        # جدول كل ثانية
        self.tree.delete(*self.tree.get_children())
        for sec in sorted(s["per_second"]):
            cnt, total_ms = s["per_second"][sec]
            avg = round(total_ms / cnt, 1) if cnt else 0.0
            self.tree.insert("", "end", values=(sec + 1, cnt, avg))

        if final:
            self.running = False
            self.start_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            self.status_var.set(
                f"انتهى الاختبار: {s['done']} طلباً، نجاح {pct:.1f}%، "
                f"متوسط {s['avg_ms']} ms خلال {s['elapsed']} ثانية.")

    def _on_close(self):
        self.stop_event.set()
        self.root.destroy()


# ---------------------------------------------------------------------------
def main():
    root = tk.Tk()
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    app = LoadTestApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
