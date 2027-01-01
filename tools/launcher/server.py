"""HTTP-сервер лаунчера на 127.0.0.1 (stdlib). Захист той самий, що в студії: Host має бути цим комп'ютером (DNS-rebinding),
POST — із заголовком X-Launcher: 1 і, якщо є, Origin цього ж сервера. Маршрути API — api.py; помилка — {"error": "текст для гравця"}.

Режим браузера (`watch_page`): сторінка тримає відкритим GET /api/alive (EventSource із /alive.js, який додаємо в index.html);
за `pages` app.py бачить, що всі вкладки закрито. Відкрите з'єднання, на відміну від таймерів, фонова вкладка не присипляє.
"""
from __future__ import annotations

import json
import logging
import mimetypes
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlparse

from .api import ROUTES
from .errors import LauncherError, explain
from .service import Service

log = logging.getLogger("launcher")
WEB = Path(__file__).resolve().parent / "web"
MAX_BODY = 1_000_000
PING = 5.0
ALIVE_JS = b'new EventSource("/api/alive");\n'
PLACEHOLDER = """<!doctype html><html lang="uk"><meta charset="utf-8"><title>Warcraft III українською</title>
<body><h1>Warcraft III українською</h1><p>Сторінку лаунчера ще не зібрано (немає tools/launcher/web/index.html).</p></body></html>"""


class Server(ThreadingHTTPServer):
    allow_reuse_address = not sys.platform.startswith("win")     # у Windows це дозволило б зайняти чужий порт

    def __init__(self, port: int, svc: Service, watch_page: bool = False) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.svc, self.watch_page = svc, watch_page
        self.pages, self.seen_page = 0, False
        self.stopping = threading.Event()
        self.pages_lock = threading.Lock()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/"

    def start(self) -> None:
        threading.Thread(target=self.serve_forever, args=(0.1,), name="launcher-http", daemon=True).start()

    def stop(self) -> None:
        self.stopping.set()
        self.shutdown()
        self.server_close()


class Handler(BaseHTTPRequestHandler):
    server: Server
    server_version = "WC3UALauncher"

    def log_message(self, *a) -> None:
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: dict, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _call(self, method: str, path: str, data: dict) -> None:
        fn = ROUTES.get((method, path))
        if fn is None:
            return self._json({"error": "Такої дії в лаунчері немає."}, 404)
        try:
            res, code = fn(self.server.svc, data), 200
        except LauncherError as ex:
            res, code = {"error": str(ex), **ex.extra}, ex.status
        except (KeyError, TypeError) as ex:
            log.exception("%s %s", method, path)
            res, code = {"error": f"Некоректний запит ({ex})."}, 400
        except Exception as ex:      # noqa: BLE001 — гравець має побачити причину, а не обірване з'єднання
            log.exception("%s %s", method, path)
            res, code = {"error": explain(ex)}, 500
        self._json(res, code)

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._json({"error": "Доступ заборонено."}, 403)
        u = urlparse(self.path)
        path = unquote(u.path)
        if path == "/":
            return self._index()
        if path == "/alive.js":
            return self._send(200, ALIVE_JS, "text/javascript; charset=utf-8")
        if path == "/api/alive":
            return self._alive()
        if path.startswith("/web/"):
            return self._static(path[len("/web/"):])
        if path.startswith("/skins/") and path.endswith("/preview"):
            return self._preview(path[len("/skins/"):-len("/preview")])
        self._call("GET", path, dict(parse_qsl(u.query)))

    def do_POST(self) -> None:
        origin = self.headers.get("Origin")
        if (not self._host_ok() or self.headers.get("X-Launcher") != "1"
                or (origin and urlparse(origin).netloc != self.headers.get("Host"))):
            return self._json({"error": "Доступ заборонено."}, 403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= MAX_BODY:
                return self._json({"error": "Завеликий запит."}, 413)
            data = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return self._json({"error": "Некоректний запит."}, 400)
        self._call("POST", urlparse(self.path).path, data)

    def _index(self) -> None:
        p = WEB / "index.html"
        html = p.read_text(encoding="utf-8") if p.is_file() else PLACEHOLDER
        if self.server.watch_page:
            head, sep, tail = html.rpartition("</body>")
            html = f'{head if sep else tail}<script src="/alive.js" defer></script>{sep}{tail if sep else ""}'
        self._send(200, html.encode(), "text/html; charset=utf-8")

    def _static(self, rel: str) -> None:
        # «\\\\хост\\тека» чи «C:» у Windows не мають дійти навіть до resolve(): той звернувся б до чужого сервера
        p = WEB if any(c in rel for c in "\0\\:") or rel.startswith("/") else (WEB / rel).resolve()
        self._file(p if p.is_relative_to(WEB.resolve()) else None)

    def _preview(self, sid: str) -> None:
        try:
            p = self.server.svc.skin_preview(sid)
        except LauncherError:
            p = None
        self._file(p)

    def _file(self, p: Path | None) -> None:
        if p is None or not p.is_file():
            return self._json({"error": "Немає такого файлу."}, 404)
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        text = ctype.startswith("text/") or ctype.endswith(("javascript", "json"))
        self._send(200, p.read_bytes(), ctype + ("; charset=utf-8" if text else ""))

    def _alive(self) -> None:
        srv = self.server
        with srv.pages_lock:
            srv.pages, srv.seen_page = srv.pages + 1, True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            while not srv.stopping.is_set():
                self.wfile.write(b":\n\n")           # закриту вкладку видно лише з невдалого запису
                srv.stopping.wait(PING)
        except OSError:
            pass
        finally:
            with srv.pages_lock:
                srv.pages -= 1
