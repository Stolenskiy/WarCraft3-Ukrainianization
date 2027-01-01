"""Спільне для test_launcher_*: фейкова гра, підмінений upstream, фейковий модуль skins, HTTP-клієнт. Мережі, Chrome і гри не треба."""
import hashlib
import json
import sys
import time
import types
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import gameconf
import test_textpack as ttp
import textpack
from launcher import downloads, install, studio_ctl, system
from launcher import game as gm
from launcher.server import Server
from launcher.service import Service

import voices

real_downloader = downloads._downloader
VOICE_REL = "Units/Orc/Peon/PeonYes1.wav"


def tree(d: Path, backups: bool = False) -> dict[str, str]:
    """Вміст гри: шлях → sha256. Backups/ (журнали інсталяторів) і порожні теки, які лишає відкат тексту, — поза порівнянням."""
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(d.rglob("*")) if p.is_file() and (backups or p.relative_to(d).parts[0] != "Backups")}


def make_game(d: Path) -> Path:
    for sub in ("Data", "x86_64/Warcraft III.app", "Units", "UI"):
        (d / sub).mkdir(parents=True)
    (d / "x86_64/Warcraft III.exe").write_bytes(b"MZ")
    (d / "Units/HumanUnitStrings.txt").write_bytes(b"ORIGINAL")
    return d


class FakeStudio(studio_ctl.Studio):
    """Без справжнього сервера студії."""

    def _start(self, port):
        self.used = time.monotonic()
        self._httpd = types.SimpleNamespace(server_address=("127.0.0.1", 9), shutdown=lambda: None, server_close=lambda: None)


class Dialogs:
    answer: str | None = None

    def folder(self, prompt):
        return self.answer

    zip = folder


class World:
    """Сервіс на тимчасових теках; `opened`, `launched` — що «відкрили»."""

    def __init__(self, tmp: Path, mp) -> None:
        self.root, self.game = tmp / "дані гравця", make_game(tmp / "Мої ігри/Warcraft III")
        self.opened, self.launched, self.running, self.allow = [], [], False, False
        self.root.mkdir()
        mp.setenv("WC3UA_ROOT", str(self.root))
        mp.setenv("PATH", "")                              # ffmpeg і системні команди — лише там, де тест їх просить
        mp.delenv("WC3_GAME_ROOT", raising=False)
        mp.setattr(gameconf, "detect", lambda *a, **k: [str(self.game)])
        self.net = ttp.Net()
        mp.setattr(textpack, "http_json", self.net.json)
        mp.setattr(textpack, "http_download", self.net.download)
        mp.setattr(downloads, "_downloader", lambda job: self.net.download)      # інакше hooked() пішов би у справжню мережу
        mp.setattr(textpack, "casc_extract", lambda game, filt, out: [])
        mp.setattr(gm, "running", lambda game: self.running)
        mp.setattr(system, "local_files", lambda: self.allow)
        mp.setattr(system, "enable_local_files", self._enable)
        mp.setattr(system, "launch", self.launched.append)
        mp.setattr("opener.open_dir", lambda p: self.opened.append(Path(p)) or True)
        mp.setattr("webbrowser.open", lambda u: self.opened.append(u) or True)
        mp.setitem(sys.modules, "skins", fake_skins())
        wav = self.root / "voice.wav"
        wav.write_bytes(b"RIFF-voice")
        mp.setattr(voices, "build_sources", lambda root: {VOICE_REL: wav})
        mp.setattr("install_all.choose_voices", lambda root: ["a"])
        # прив'язаний коміт цілі у фейковому upstream
        self.net.head = textpack.load_target(install.TARGET)["tested_ref"]
        gameconf.set_game_root(self.game, self.root)
        self.dialogs = Dialogs()
        self.svc = Service(self.root, self.dialogs, FakeStudio())

    def _enable(self):
        self.allow = True
        return True


def fake_skins():
    """Модуль із підписами контракту: один файл на пакет, маніфест у Backups/ua-skins."""
    m = types.ModuleType("skins")

    class SkinError(Exception):
        pass

    def skins_dir(root):
        return root / "skins"

    def packs(root):
        d = skins_dir(root)
        return [{"id": p.name, "title": p.name, "author": "", "description": "", "files": 1, "size_mb": 0.1, "preview": "preview.png",
                 "skipped": [], "has_models": False} for p in sorted(d.iterdir()) if p.name[0] != "."] if d.is_dir() else []

    def import_pack(root, src):
        if not src.is_dir():
            raise SkinError("у теці немає скінів")
        d = skins_dir(root) / src.name
        d.mkdir(parents=True)
        (d / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\nx")
        return {"id": src.name}

    def remove_pack(root, id):
        (skins_dir(root) / ".trash").mkdir(exist_ok=True)
        (skins_dir(root) / id).rename(skins_dir(root) / ".trash" / id)

    def man(game):
        return game / "Backups/ua-skins/manifest.json"

    def apply(root, game, ids, on_progress=None):
        man(game).parent.mkdir(parents=True, exist_ok=True)
        man(game).write_text(json.dumps(ids), encoding="utf-8")
        (game / "Textures").mkdir(exist_ok=True)
        for n, i in enumerate(ids, 1):
            (game / "Textures" / f"{i}.blp").write_bytes(b"BLP")
            on_progress(n, len(ids))
        return {"installed": len(ids), "removed": 0, "unchanged": 0, "skipped": []}

    def installed(game):
        ids = json.loads(man(game).read_text(encoding="utf-8")) if man(game).is_file() else []
        return {"packs": ids, "files": len(ids)}

    def uninstall(game):
        ids = installed(game)["packs"]
        for i in ids:
            (game / "Textures" / f"{i}.blp").unlink()
        if ids:
            (game / "Textures").rmdir()
        man(game).unlink(missing_ok=True)
        return {"removed": len(ids), "restored": 0, "kept": []}

    m.conflicts = lambda root, ids: {}
    for f in (SkinError, skins_dir, packs, import_pack, remove_pack, apply, installed, uninstall):
        setattr(m, f.__name__, f)
    return m


class Client:
    def __init__(self, srv: Server) -> None:
        self.srv, self.base = srv, srv.url

    def raw(self, path, data=None, headers=None, method=None):
        body = data if data is None or isinstance(data, bytes) else json.dumps(data).encode()
        h = {"X-Launcher": "1"} if headers is None else headers
        req = urllib.request.Request(self.base + path.lstrip("/"), data=body, headers=h, method=method)
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as ex:
            return ex.code, dict(ex.headers), ex.read()

    def __call__(self, path, data=None, **k):
        code, _, body = self.raw(path, data, **k)
        return code, json.loads(body)

    def wait(self, job: dict, timeout: float = 20) -> dict:
        end = time.monotonic() + timeout
        while job["state"] == "running":
            assert time.monotonic() < end, job
            time.sleep(0.02)
            job = self(f"/api/job?id={job['id']}")[1]
        return job

    def run(self, path, data) -> dict:
        code, job = self(path, data)
        assert code == 200, job
        return self.wait(job)


@contextmanager
def serving(svc: Service, **k):
    srv = Server(0, svc, **k)
    srv.start()
    try:
        yield Client(srv)
    finally:
        srv.stop()
        svc.close()


