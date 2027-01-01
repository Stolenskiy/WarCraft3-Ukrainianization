"""Лаунчер для гравця: `python tools/run.py launcher` або зібрана програма (packaging/launcher кличе main(argv)).

  --no-window   лише сервер: надрукувати адресу й працювати до Ctrl+C
  --port N      сталий порт (типово — будь-який вільний)
  --smoke       самоперевірка без екрана: підняти сервер, прочитати / і /api/state, надрукувати рядок JSON, код 0 або 1

Потоки: HTTP — у фоні, вікно pywebview — у головному (вимога macOS). Немає pywebview чи його рушія — типовий браузер.
Завершення. Вікно: закрили — виходимо; якщо пишуться файли гри чи працює студія, спершу питаємо. Браузер: вікна немає, тож
сторінка тримає з'єднання /api/alive, і програма завершується за хвилину після закриття останньої вкладки (або за 10 хвилин,
якщо сторінка так і не відкрилась). Завдання дочекаємось; студія тримає програму, доки нею користуються: годину після
останнього запиту. У будь-якому разі запис у гру, що триває, закінчуємо, а підготовку скасовуємо.
Другий запуск показує вже запущений лаунчер і завершується (instance.py).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import logging
import sys
import threading
import time
import webbrowser
from pathlib import Path

TOOLS = str(Path(__file__).resolve().parent.parent)
if TOOLS not in sys.path:                 # `python -I` не додає теку скрипта
    sys.path.insert(0, TOOLS)
import gameconf  # noqa: E402

from launcher import dialogs, system, window  # noqa: E402
from launcher.errors import explain  # noqa: E402
from launcher.instance import Instance, local_open  # noqa: E402
from launcher.server import Server  # noqa: E402
from launcher.service import Service  # noqa: E402

log = logging.getLogger("launcher")
GRACE, FIRST_PAGE, STUDIO_IDLE = 60, 600, 3600      # секунди; див. «Завершення» вище


def _log_to_file(root: Path) -> None:
    d = root / "logs"                                   # той самий файл, що й у packaging/launcher/entry.py: гравець надсилає один журнал
    d.mkdir(parents=True, exist_ok=True)
    f = d / "launcher.log"
    if f.is_file() and f.stat().st_size > 1_000_000:
        with contextlib.suppress(OSError):              # Windows: файл уже відкрив entry.py
            f.unlink()
    h = logging.FileHandler(f, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)


def smoke(port: int) -> int:
    srv = Server(port, Service())
    srv.start()
    out: dict = {"ok": False, "url": srv.url}
    try:
        with local_open(srv.url, 30) as r:
            page = r.read().decode("utf-8")
        with local_open(srv.url + "api/state", 60) as r:
            st = json.load(r)
        out |= {"ok": "<html" in page and "game" in st, "version": st["version"], "platform": st["platform"], "game": st["game"]}
    except (OSError, ValueError, KeyError) as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"
    finally:
        srv.stop()
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1


def idle(srv: Server) -> bool:
    """Режим браузера: чи вже ніхто не користується програмою."""
    svc = srv.svc
    studio = svc.studio.url is not None and time.monotonic() - svc.studio.used < STUDIO_IDLE
    return srv.pages == 0 and not svc.jobs.running and not svc.jobs.held and not studio


def wait_browser(srv: Server, stop: threading.Event, poll: float = 1.0) -> None:
    since = time.monotonic()
    while not stop.wait(poll):
        if not idle(srv):
            since = time.monotonic()
        elif time.monotonic() - since > (GRACE if srv.seen_page else FIRST_PAGE):
            return


def _run_window(srv: Server, webview) -> bool:
    """False — вікно так і не з'явилось, треба браузер."""
    w = None
    try:
        w = window.Window(webview, srv.url, srv.svc)
        srv.svc.dialogs, srv.svc.show, srv.svc.quit = w, w.show, w.close
        w.run()
    except Exception:      # noqa: BLE001 — рушій вікна може не стартувати (немає .NET, оновлення WebView2…)
        log.exception("вікно")
    if w is not None and w.shown:
        return True
    srv.svc.dialogs = dialogs.SystemDialogs()
    return False


def serve(a: argparse.Namespace, inst: Instance) -> int:
    webview = None if a.no_window else window.load()
    srv = Server(a.port, Service(inst.dir.parent.parent))
    svc, stop = srv.svc, threading.Event()
    svc.quit = stop.set
    svc.clean_skins()
    srv.start()
    try:
        inst.publish(srv.url)
        print(f"Лаунчер: {srv.url}", flush=True)
        if a.no_window:
            stop.wait()
        elif webview is None or not _run_window(srv, webview):
            srv.watch_page, svc.quit = True, stop.set
            svc.show = lambda: webbrowser.open(srv.url)
            webbrowser.open(srv.url)
            wait_browser(srv, stop)
    except KeyboardInterrupt:
        pass
    finally:
        svc.close()
        srv.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="launcher", description="Warcraft III українською: лаунчер")
    ap.add_argument("--no-window", action="store_true", help="лише сервер, без вікна")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--smoke", action="store_true", help="самоперевірка без екрана")
    ap.add_argument(system.AFTER_ELEVATE, action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    tell = print if a.no_window or a.smoke else dialogs.alert
    try:
        system.prepare()
        if a.smoke:
            return smoke(a.port)
        root = gameconf._repo_root()
        inst = Instance(root)
        if not inst.acquire(wait=20 if a.after_elevate else 0):
            url = inst.show_running()
            if url is None:
                tell("Лаунчер уже запущено, але він не відповідає. Якщо ви щойно закрили його під час встановлення, він ще дописує файли гри: "
                     "зачекайте кілька хвилин і відкрийте знову. Якщо не допомогло, перезавантажте комп'ютер.")
                return 1
            print(f"Лаунчер уже запущено: {url}")
            return 0
        try:
            _log_to_file(root)
            return serve(a, inst)
        finally:
            inst.release()
    except Exception as ex:      # noqa: BLE001 — віконна програма без консолі інакше просто зникла б
        log.exception("старт")
        port = f"Можливо, порт {a.port} зайнятий іншою програмою. " if a.port and isinstance(ex, OSError) else ""
        tell(f"Лаунчер не запустився. {port}{explain(ex)}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
