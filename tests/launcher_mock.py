"""Підставний сервер лаунчера для розробки інтерфейсу й тестів: контракт із docs/plans/launcher.md, без гри й без запису на диск.

Руками: `.venv/bin/python -I tests/launcher_mock.py --scenario full --port 8790` (сценарії — SCENARIOS).
У тестах: `Mock(scenario)` → `serve(mock)`; робота просувається на крок за кожен GET /api/job, `mock.hold` зупиняє її на кроці.
"""
from __future__ import annotations

import argparse
import copy
import json
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

WEB = Path(__file__).resolve().parent.parent / "tools/launcher/web"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
GAME = "/Applications/Warcraft III Classic"


def _png(w: int = 96, h: int = 96) -> bytes:
    """Намальований тут само прев'ю-пейзаж: небо, сніг і дахи."""
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            roof, hill = abs(x - 46) * 0.9 + 34, 62 + 9 * ((x * 7 // w) % 2)
            rows += bytes((196, 214, 226) if roof < y < roof + 7 else (74, 62, 66) if roof <= y < 78 and abs(x - 46) < 34
                          else (226, 234, 240) if y > hill else (52 + y, 78 + y, 112 + y))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b"")


PIC = _png()


def base_state() -> dict:
    return {"version": "0.1.0", "platform": "macos",
            "game": {"path": GAME, "source": "auto", "valid": True, "flavor": "classic-1.31", "supported": True, "writable": True, "running": False,
                     "candidates": [GAME], "env_overrides": False},
            "local_files": False,
            "parts": {"text": {"installed": False, "files": 0, "commit": None, "campaigns": False}, "voice": {"installed": False, "files": 0},
                      "skins": {"installed": [], "files": 0}},
            "studio": {"running": False, "url": None, "originals": 0}, "cache_mb": 0, "job": None, "unfinished": []}


def _pack(pid: str, title: str, **kw) -> dict:
    return {"id": pid, "title": title, "author": "", "description": "", "files": 24, "size_mb": 8.4, "preview": None, "skipped": [], "conflicts": [], "has_models": False, **kw}


PACKS = [
    _pack("old-horde", "Стара Орда", author="Kargath", description="Темніша бронза й потерта шкіра для ґрунтів, рейдерів і тауренів.", files=86, size_mb=41.2, has_models=True,
          conflicts=[{"with": "winter", "files": 12}]),
    _pack("winter", "Зимовий Лордерон", author="Rivendare", description="Сніг на дахах, паморозь на обладунках Альянсу та Нежиті.", files=140, size_mb=96, preview="preview.png",
          conflicts=[{"with": "old-horde", "files": 12}], skipped=[{"rel": "Units/UnitData.slk", "reason": "змінює правила гри, а не вигляд", "pack": "winter"},
                                                                  {"rel": "readme.txt", "reason": "не текстура і не модель", "pack": "winter"}]),
    _pack("xss", "<img src=x onerror=alert(1)>", author="<b>хтось</b>", files=3, size_mb=0.4),
    _pack("довгий/пакунок", "НайдовшаНазваПакунка" * 20, author="Дуже довгий автор " * 20, description="Опис без кінця. " * 200, preview="preview.jpg",
          skipped=[{"rel": f"Textures/{i}.psd", "reason": "не текстура і не модель", "pack": "довгий/пакунок"} for i in range(5000)]),
]
AUTHORS = [{"id": "local", "name": "Мій голос (локально)", "local": True, "license": "", "files": 0, "coverage": {}},
           {"id": "stolensskyi-voice", "name": "stolensskyi-voice", "local": False, "license": "CC BY 4.0", "files": 214, "coverage": {"orc": {"peon": 17, "grunt": 15, "shaman": 12}}},
           {"id": "halychanka", "name": "halychanka", "local": False, "license": "CC BY 4.0", "files": 96, "coverage": {"nightelf": {"archer": 14, "huntress": 13}, "human": {"peasant": 16}}}]


def _installed(s: dict, campaigns=True, voice=True, skins=()) -> None:
    s["parts"]["text"] = {"installed": True, "files": 312, "commit": "8793b3a", "campaigns": campaigns}
    s["parts"]["voice"] = {"installed": voice, "files": 214 if voice else 0}
    s["parts"]["skins"] = {"installed": list(skins), "files": 86 if skins else 0}
    s.update(local_files=True, cache_mb=1124)


def _job(s: dict, kind: str, state: str, **kw) -> None:
    s["job"] = {"id": "j0", "kind": kind, "state": state, "phase": "", "done": None, "total": None, "unit": None,
                "log": ["git: clone --depth 1 warcraft-in-ua", "HTTP 503, спроба 3 з 3"], "result": None, "error": None, **kw}


PLAN = {"text": {"new": 298, "update": 14, "same": 0, "skipped": [{"rel": "Scripts/common.j", "reason": "правила гри, не чіпаємо"}], "commit": "8793b3a", "campaigns": 93},
        "voice": {"files": 214, "same": 0, "skipped": []}, "warnings": [], "local_files": False}


def _scenarios() -> dict:
    def game(**kw):
        return lambda s: s["game"].update(kw)

    def windows_readonly(s):
        s["platform"] = "windows"
        s["game"].update(writable=False, path="C:\\Program Files\\Warcraft III")
    return {
        "empty": lambda s: None,
        "full": lambda s: _installed(s, skins=["old-horde"]),
        "partial": lambda s: _installed(s, campaigns=False, voice=False),
        "no-game": game(path=None, source=None, valid=False, flavor=None, supported=False, writable=False, candidates=[]),
        "wrong-folder": game(path="/Users/me/Downloads", valid=False, flavor=None, supported=False, writable=False, candidates=[GAME, "/Volumes/Ігри/Warcraft III"]),
        "reforged": game(flavor="reforged", supported=False, path="/Applications/Warcraft III"),
        "legacy": game(flavor="legacy", supported=False),
        "unknown": game(flavor="unknown", supported=False),
        "readonly": game(writable=False),
        "readonly-windows": windows_readonly,
        "running": lambda s: (_installed(s), s["game"].update(running=True)),
        "local-files": lambda s: (_installed(s), s.update(local_files=False)),
        "ready": lambda s: _job(s, "plan", "ready", result=copy.deepcopy(PLAN)),
        "error": lambda s: _job(s, "plan", "error", error="Не вдалося завантажити переклад: сервер не відповідає."),
        "apply-error": lambda s: _job(s, "apply", "error", error="Бракує місця на диску. Усе, що встигли записати, повернено назад."),
        "unfinished": lambda s: (_installed(s, voice=False), s.update(unfinished=["text", "campaigns", "voice"])),
        "cancelled": lambda s: _job(s, "plan", "cancelled"),
    }


SCENARIOS = _scenarios()
STEPS = {
    "plan": [("Завантажуємо переклад…", 0, 1040, "MB"), ("Завантажуємо переклад…", 437, 1040, "MB"), ("Завантажуємо переклад…", 1040, 1040, "MB"), ("Збираємо кампанії…", None, None, None)],
    "apply": [("Зберігаємо оригінали…", 0, 619, "files"), ("Записуємо тексти й кампанії…", 260, 619, "files"), ("Записуємо озвучку…", 560, 619, "files")],
    "uninstall": [("Повертаємо оригінальні файли…", 40, 312, "files")], "skins": [("Розкладаємо текстури…", 30, 86, "files")],
    "originals": [("Читаємо архів гри…", 120, 980, "files")],
}


class Mock:
    def __init__(self, scenario: str = "empty"):
        self.calls: list[tuple[str, dict]] = []
        self.lock = threading.RLock()
        self.reset(scenario)

    def reset(self, scenario: str) -> None:
        self.state = base_state()
        SCENARIOS[scenario](self.state)
        self.packs = copy.deepcopy(PACKS)
        self.choice = ["local", "stolensskyi-voice"]
        self.enabled = list(self.state["parts"]["skins"]["installed"])
        self.hold: int | None = None
        self.fail: str | None = None
        self.import_gate: threading.Event | None = None    # поки не відкрито — імпорт «копіює»
        self.step = self.seq = 0
        self.plan_body: dict = {}

    # --- роботи
    def start(self, kind: str) -> dict:
        self.seq += 1
        self.step = 0
        self.state["job"] = {"id": f"j{self.seq}", "kind": kind, "state": "running", "phase": "Починаємо…", "done": None, "total": None, "unit": None, "log": [], "result": None, "error": None}
        return self.state["job"]

    def advance(self) -> dict:
        j = self.state["job"]
        if j["state"] != "running":
            return j
        steps = STEPS[j["kind"]]
        if self.step < len(steps):
            j["phase"], j["done"], j["total"], j["unit"] = steps[self.step]
            j["log"].append(f"{j['kind']}: {steps[self.step][0]}")
            if self.hold is None or self.step < self.hold:
                self.step += 1
            return j
        if self.fail:
            j.update(state="error", error=self.fail)
            return j
        j.update(state="ready" if j["kind"] == "plan" else "done", result=self.finish(j["kind"]))
        return j

    def finish(self, kind: str) -> dict:
        p = self.state["parts"]
        if kind == "plan":
            r = copy.deepcopy(PLAN)
            parts = self.plan_body.get("parts", [])
            if "text" not in parts:
                r["text"] = None
            elif not self.plan_body.get("campaigns"):
                r["text"]["campaigns"] = 0
            if "voice" not in parts:
                r["voice"] = None
            self.ready = r
            return r
        if kind == "apply":
            t, v = self.ready["text"], self.ready["voice"]
            _installed(self.state, campaigns=bool(t and t["campaigns"]) or p["text"]["campaigns"], voice=bool(v) or p["voice"]["installed"], skins=p["skins"]["installed"])
            return {"text": t and {"installed": 312, "unchanged": 0}, "voice": v and {"installed": 214, "unchanged": 0}, "local_files": True}
        if kind == "uninstall":
            for part in self.body["parts"]:
                p[part] = {"installed": [], "files": 0} if part == "skins" else {**base_state()["parts"][part]}
        if kind == "skins":
            self.enabled = self.body["enabled"]
            p["skins"] = {"installed": list(self.enabled), "files": 86 * len(self.enabled)}
        if kind == "originals":
            self.state["studio"]["originals"] = 980
        return {}

    def skins(self) -> dict:
        inst = self.state["parts"]["skins"]["installed"]
        order = {pid: i for i, pid in enumerate(self.enabled)}
        packs = sorted(self.packs, key=lambda p: order.get(p["id"], 99))
        return {"packs": [{**p, "enabled": p["id"] in self.enabled, "installed": p["id"] in inst} for p in packs], "installed": inst, "folder": "/data/skins",
                "warning": "Ми ще не перевіряли скіни у грі з друзями через мережу."}

    # --- маршрути
    def get(self, path: str) -> tuple[int, dict]:
        with self.lock:
            if path == "/api/state":
                return 200, self.state
            if path == "/api/job":
                return 200, self.advance()
            if path == "/api/skins":
                return 200, self.skins()
            if path == "/api/voices":
                return 200, {"authors": AUTHORS, "choice": {"default": self.choice}}
            return 404, {"error": "немає такої адреси"}

    def post(self, path: str, b: dict) -> tuple[int, dict]:
        if path == "/api/skins/import" and self.import_gate:
            self.import_gate.wait(10)
        with self.lock:
            self.calls.append((path, b))
            s, g, kinds = self.state, self.state["game"], {"/api/plan": "plan", "/api/apply": "apply", "/api/uninstall": "uninstall", "/api/skins/apply": "skins", "/api/studio/originals": "originals"}
            if path in kinds:
                if s["job"] and s["job"]["state"] == "running":
                    return 409, {"error": "Зачекайте, поки завершиться поточна дія.", "job": s["job"]}
                if path == "/api/skins/apply" and b.get("ack_network") is not True:
                    return 400, {"error": "Підтвердьте попередження про гру в мережі."}
                if path == "/api/plan":
                    self.plan_body = b
                if path == "/api/apply":
                    self.ready = s["job"]["result"] or PLAN
                self.body = b
                return 200, self.start(kinds[path])
            if path == "/api/job/cancel":
                if s["job"]["kind"] not in ("plan", "originals"):
                    return 400, {"error": "Зараз зупинити не можна: записуємо файли гри."}
                s["job"]["state"] = "cancelled"
                return 200, s["job"]
            if path == "/api/game-root":
                if b.get("path") == "/nope":
                    return 400, {"error": "Такої теки немає."}
                g.update({**base_state()["game"], "path": b.get("path") or GAME})
            elif path == "/api/local-files":
                s["local_files"] = True
            elif path == "/api/play":
                g["running"] = True
            elif path in ("/api/studio/start", "/api/studio/stop"):
                on = path.endswith("start")
                s["studio"].update(running=on, url="http://127.0.0.1:8765/" if on else None)
            elif path in ("/api/open", "/api/elevate"):
                return 200, {"ok": True}
            elif path == "/api/voices/choice":
                self.choice = b["default"]
                return self.get("/api/voices")
            elif path == "/api/skins/import":
                if b.get("path", "").endswith(".rar"):
                    return 400, {"error": "Це не архів .zip. Розпакуйте його й додайте теку."}
                self.packs.append(_pack("new-pack", "Нові дерева Ашенвале", author="Illiya", files=18, size_mb=12))
                return 200, self.skins()
            elif path == "/api/skins/remove":
                if b["id"] in s["parts"]["skins"]["installed"]:
                    return 400, {"error": "Спершу вимкніть цей пакунок і застосуйте зміни."}
                self.packs = [p for p in self.packs if p["id"] != b["id"]]
                return 200, self.skins()
            else:
                return 404, {"error": "немає такої адреси"}
            return 200, s


def serve(mock: Mock, port: int = 0) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict) -> None:
            with mock.lock:
                body = json.dumps(obj, ensure_ascii=False).encode()
            self._send(code, body, "application/json; charset=utf-8")

        def do_GET(self):
            u = urlparse(self.path)
            if u.path.startswith("/api/"):
                assert u.path != "/api/job" or parse_qs(u.query).get("id")
                return self._json(*mock.get(u.path))
            if u.path.startswith("/skins/"):
                pid = unquote(u.path.split("/")[2])
                if pid != "winter":                       # зокрема «довгий/пакунок»: файл є в описі, а картинка не читається
                    return self._json(404, {"error": "немає зображення"})
                return self._send(200, PIC, "image/png")
            f = (WEB / ("index.html" if u.path == "/" else unquote(u.path).removeprefix("/web/"))).resolve()
            if not f.is_file() or not f.is_relative_to(WEB):
                return self._json(404, {"error": "немає файлу"})
            return self._send(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"))

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.headers.get("X-Launcher") != "1":
                return self._json(403, {"error": "немає заголовка X-Launcher"})
            return self._json(*mock.post(self.path, body))

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=sorted(SCENARIOS), default="empty")
    ap.add_argument("--port", type=int, default=8790)
    a = ap.parse_args()
    server = serve(Mock(a.scenario), a.port)
    print(f"http://127.0.0.1:{server.server_address[1]}/  ({a.scenario}), Ctrl+C — зупинити")
    threading.Event().wait()
