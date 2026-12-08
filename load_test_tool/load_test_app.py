# -*- coding: utf-8 -*-
"""دار العود — اختبار الأداء (واجهة ويب محلية حديثة).

خادم محلي صغير (مكتبة بايثون القياسية فقط — http.server) يخدم واجهة
HTML5/CSS3/JS حادة ونظيفة على منفذ عشوائي في 127.0.0.1، ويفتحها في وضع
تطبيق مستقل عبر Microsoft Edge أو Chrome (بلا شريط عنوان ولا تبويبات).

آلية الإيقاف التلقائي (متينة):
  - لا يُغلق الخادم أبداً قبل استقبال أول طلب من الواجهة.
  - المتصفح يرسل نبضة قلب كل ثانيتين؛ يُغلق الخادم فقط بعد 15 ثانية كاملة
    بدون أي نبضة (أي عند إغلاق النافذة فعلياً، وليس عند تحديث الصفحة).

قفل الأمان: تُرفض برمجياً أي روابط تحتوي على /ai أو /recommend أو /bedrock،
بصمت ودون أي تحذير في الواجهة.
"""

import json
import os
import random
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"

AWS_URL = "https://dvx00jqo594ek.cloudfront.net/"
FORBIDDEN = ("/ai", "recommend", "bedrock")
HEARTBEAT_TIMEOUT = 15  # ثانية بدون نبضة قبل الإيقاف

# (إجمالي: min, max, موصى به)، (مدة: min, max, موصى به)
MODES = {
    1: dict(total=(100, 1000, 600), duration=(15, 45, 25), cache_bust=True),
    2: dict(total=(1500, 10000, 5000), duration=(45, 180, 90), cache_bust=True),
}


# ---------------------------------------------------------------------------
# حصيلة الاختبار (آمنة للخيوط)
# ---------------------------------------------------------------------------
class Stats:
    def __init__(self):
        self._lock = threading.Lock()
        self.start_time = time.monotonic()
        self.target = 0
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
        self.per_second = {}  # sec -> [count, total_ms, ok]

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
            ok = (status == 200)
            if ok:
                self.ok += 1
            else:
                self.fail += 1
            if "hit" in xcache:
                self.cached += 1
            elif "miss" in xcache:
                self.miss += 1
            b = self.per_second.setdefault(sec, [0, 0.0, 0])
            b[0] += 1
            b[1] += lat_ms
            if ok:
                b[2] += 1

    def snapshot(self):
        with self._lock:
            done = self.done
            return {
                "target": self.target,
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
                "per_second": {str(k): v[:] for k, v in self.per_second.items()},
                "elapsed": round(time.monotonic() - self.start_time, 2),
            }


# ---------------------------------------------------------------------------
# محرّك الاختبار
# ---------------------------------------------------------------------------
def run_engine(stats, url, total, duration, cache_bust, stop_event):
    start = time.monotonic()
    stats.start_time = start
    stats.target = total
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

    with ThreadPoolExecutor(max_workers=100) as pool:
        next_at = start
        for i in range(total):
            if stop_event.is_set():
                break
            pool.submit(worker, i)
            next_at += interval
            delay = next_at - time.monotonic()
            if delay > 0:
                time.sleep(delay)


# ---------------------------------------------------------------------------
# حالة التطبيق
# ---------------------------------------------------------------------------
class State:
    def __init__(self):
        self._lock = threading.Lock()
        self.running = False
        self.mode = None
        self.stats = None
        self.stop_event = threading.Event()
        self.engine_thread = None
        self.first_seen = None      # أول طلب من الواجهة
        self.last_heartbeat = None  # آخر نبضة قلب مستلمة
        self.status = "جاهز"

    def touch(self):
        """يُستدعى عند كل طلب؛ يبدأ عدّ المهلة بعد أول طلب فقط."""
        if self.first_seen is None:
            self.first_seen = time.time()

    def public_state(self):
        with self._lock:
            return {
                "running": self.running,
                "mode": self.mode,
                "status": self.status,
                "snapshot": self.stats.snapshot() if self.stats else None,
            }

    def start(self, data):
        mode = int(data.get("mode", 1))
        total = int(data.get("total", 0))
        duration = int(data.get("duration", 0))
        if mode not in MODES:
            return {"ok": False, "error": "وضع غير معروف"}
        cfg = MODES[mode]
        total = max(cfg["total"][0], min(cfg["total"][1], total))
        duration = max(cfg["duration"][0], min(cfg["duration"][1], duration))

        # إيقاف أي اختبار سابق
        self.stop()

        url = AWS_URL
        if not self._safe(url):
            return {"ok": False, "error": "تعذّر بدء الاختبار (الرابط غير صالح)"}

        with self._lock:
            self.stats = Stats()
            self.mode = mode
            self.running = True
            self.status = "جارٍ الاختبار..."
            self.stop_event.clear()

        self.engine_thread = threading.Thread(
            target=self._engine_main,
            args=(url, total, duration, cfg["cache_bust"]),
            daemon=True)
        self.engine_thread.start()
        return {"ok": True, "url": url, "total": total, "duration": duration}

    def _engine_main(self, url, total, duration, cache_bust):
        try:
            run_engine(self.stats, url, total, duration, cache_bust,
                       self.stop_event)
        finally:
            with self._lock:
                self.running = False
                self.status = "اكتمل الاختبار"

    def stop(self):
        self.stop_event.set()
        with self._lock:
            if self.running:
                self.status = "جارٍ الإيقاف..."

    def _safe(self, url):
        low = (url or "").lower()
        return not any(w in low for w in FORBIDDEN)


STATE = State()
SHUTDOWN_EVENT = threading.Event()


# ---------------------------------------------------------------------------
# خادم HTTP
# ---------------------------------------------------------------------------
CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "DarAlOud/1.0"

    def log_message(self, *a):
        pass

    def _common_headers(self, extra_len):
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Content-Length", str(extra_len))

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._common_headers(len(body))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, name, ctype):
        p = WEB_DIR / name
        if not p.exists():
            self.send_error(404)
            return
        data = p.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self._common_headers(len(data))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        for k, v in CORS_HEADERS.items():
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        STATE.touch()
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._file("index.html", "text/html; charset=utf-8")
        elif path == "/style.css":
            self._file("style.css", "text/css; charset=utf-8")
        elif path == "/app.js":
            self._file("app.js", "application/javascript; charset=utf-8")
        elif path == "/api/state":
            self._json(STATE.public_state())
        elif path == "/api/heartbeat":
            STATE.last_heartbeat = time.time()
            STATE.touch()
            self._json({"ok": True})
        else:
            self.send_error(404)

    def do_POST(self):
        STATE.touch()
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            data = {}
        path = self.path.split("?", 1)[0]
        if path == "/api/start":
            self._json(STATE.start(data))
        elif path == "/api/stop":
            STATE.stop()
            self._json({"ok": True})
        elif path == "/api/shutdown":
            SHUTDOWN_EVENT.set()
            self._json({"ok": True})
        else:
            self.send_error(404)


# ---------------------------------------------------------------------------
# أدوات مساعدة
# ---------------------------------------------------------------------------
def find_free_port():
    for _ in range(50):
        port = random.randint(20000, 60000)
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            s.close()
            return port
        except OSError:
            continue
    raise RuntimeError("لا يوجد منفذ متاح")


def _browsers():
    cands = []
    for name in ("msedge", "chrome", "brave", "chromium"):
        p = shutil.which(name)
        if p:
            cands.append(p)
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    ):
        if os.path.exists(p):
            cands.append(p)
    return cands


def launch_browser(url):
    """يفتح الواجهة في وضع تطبيق مستقل؛ لا ينتظر انتهاء العملية إطلاقاً."""
    for exe in _browsers():
        try:
            subprocess.Popen([exe, f"--app={url}", "--window-size=1120,760"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            continue
    try:
        import webbrowser
        webbrowser.open(url)
        return True
    except Exception:
        return False


def cleanup(server):
    STATE.stop_event.set()
    try:
        server.shutdown()
    except Exception:
        pass


def main():
    port = find_free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    url = f"http://127.0.0.1:{port}/"
    launched = launch_browser(url)

    try:
        if launched:
            # الإيقاف فقط بعد أول طلب + غياب نبضة 15 ثانية كاملة.
            while not SHUTDOWN_EVENT.is_set():
                time.sleep(2)
                if (STATE.first_seen is not None
                        and STATE.last_heartbeat is not None
                        and time.time() - STATE.last_heartbeat > HEARTBEAT_TIMEOUT):
                    break
        else:
            print(f"افتح المتصفح على: {url}")
            SHUTDOWN_EVENT.wait()
    except KeyboardInterrupt:
        pass
    finally:
        cleanup(server)


if __name__ == "__main__":
    main()
