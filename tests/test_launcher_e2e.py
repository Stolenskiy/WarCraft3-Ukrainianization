"""Справжня сторінка лаунчера в Chrome зі справжнім бекендом (launcher_fakes: фейкова гра, підмінена мережа).
Ловить розбіжності контракту, яких не видно з підставним сервером test_launcher_ui.py."""
import os
import threading

import launcher_fakes as lf
import pytest

pw = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def w(tmp_path, monkeypatch):
    path = os.environ.get("PATH", "")
    world = lf.World(tmp_path, monkeypatch)
    monkeypatch.setenv("PATH", path)                       # потрібен запуску Chrome
    return world


@pytest.fixture
def page(w):
    with lf.serving(w.svc, watch_page=True) as c, pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception as e:  # noqa: BLE001
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Chrome недоступний: {e}")
        pg, errors = browser.new_page(), []
        pg.set_default_timeout(10000)
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(c.base)
        yield pg
        browser.close()
        assert not errors


def test_install_and_play_by_buttons(page, w):
    before = lf.tree(w.game)
    page.get_by_role("button", name="Встановити українську").click()
    page.get_by_role("heading", name="Ось що зміниться у грі").wait_for()
    assert lf.tree(w.game) == before and w.svc.jobs.last.result["text"]["campaigns"] == 0
    page.get_by_role("button", name="Встановити", exact=True).click()
    page.get_by_role("heading", name="Готово, гра українською").wait_for()
    assert (w.game / lf.VOICE_REL).is_file() and w.allow
    page.get_by_role("button", name="Грати", exact=True).first.click()
    page.get_by_text("Запускаємо гру").first.wait_for()
    assert len(w.launched) == 1


def test_cancel_reaches_final_state(page, w, monkeypatch):
    started = threading.Event()

    def slow(job):
        def download(url, dest):
            started.set()
            while True:
                job.check()
                threading.Event().wait(0.02)
        return download
    monkeypatch.setattr(lf.downloads, "_downloader", slow)
    page.get_by_role("button", name="Встановити українську").click()
    assert started.wait(5)
    page.get_by_role("button", name="Скасувати").click()
    page.get_by_role("heading", name="Скасовано").wait_for()


def test_skin_pack_from_folder(page, w, tmp_path):
    w.dialogs.answer = str(lf.skin_pack(tmp_path / "Мій скін", {"Units/Human/Footman/Footman.blp": b"S"}))
    with page.expect_response(lambda r: r.url.endswith("/preview")) as got:
        page.get_by_text("Скіни", exact=True).first.click()
        page.get_by_role("button", name="Додати теку").click()
    assert got.value.status == 200
    page.get_by_role("button", name="Застосувати").click()
    page.get_by_role("button", name="Зрозуміло, застосувати").click()
    page.get_by_role("heading", name="Скіни застосовано").wait_for()
    assert (w.game / "Units/Human/Footman/Footman.blp").read_bytes() == b"S"
