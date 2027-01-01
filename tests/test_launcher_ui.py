"""Наскрізні тести інтерфейсу лаунчера у справжньому Chrome з підставним сервером (tests/launcher_mock.py).

Запуск: .venv/bin/python -I -m pytest -q tests/test_launcher_ui.py (без Chrome локально — пропуск, у CI — помилка).
Кожен тест наприкінці перевіряє, що в консолі й у відповідях сервера немає помилок (page.errors).
"""
import os
import re

import pytest

pw = pytest.importorskip("playwright.sync_api")

from launcher_mock import GAME, SCENARIOS, Mock, serve  # noqa: E402

PRIMARY = ".btn.main"
TABS = ("home", "loc", "skins", "studio", "help")


@pytest.fixture(scope="module")
def chrome():
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception as e:  # noqa: BLE001
            if os.environ.get("CI"):                      # у CI пропуск = непомічена регресія
                raise
            pytest.skip(f"Chrome недоступний: {e}")
        yield browser
        browser.close()


@pytest.fixture
def launcher(chrome):
    """launcher(сценарій) → сторінка; .mock — сервер, .errors — помилки консолі та HTTP ≥ 400."""
    mock = Mock()
    httpd = serve(mock)
    ctx = chrome.new_context(viewport={"width": 1100, "height": 720})
    pg = ctx.new_page()
    pg.set_default_timeout(8000)
    pg.mock, pg.errors, pg.expect_errors = mock, [], False
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("console", lambda m: m.type in ("error", "warning") and "Failed to load resource" not in m.text and pg.errors.append(m.text))
    # «довгий/пакунок» навмисно без картинки: 404 на прев'ю — очікуваний шлях до власного візерунка
    pg.on("response", lambda r: r.status >= 400 and "/skins/" not in r.url and pg.errors.append(f"{r.status} {r.url}"))

    def start(scenario="empty", **setup):
        if pg.url.startswith("http"):
            pg.evaluate("sessionStorage.clear()")         # новий сценарій — як щойно відкритий лаунчер
        mock.reset(scenario)
        for k, v in setup.items():
            setattr(mock, k, v)
        pg.goto(f"http://127.0.0.1:{httpd.server_address[1]}/")
        pg.wait_for_selector(".home h1")
        return pg
    yield start
    errors = pg.errors
    ctx.close()
    httpd.shutdown()
    if not pg.expect_errors:
        assert errors == []


def key(pg, k):
    return pg.locator(f'[data-k="{k}"]')


def title(pg, text):
    pg.wait_for_selector(f"h1:has-text('{text}')")


def sent(pg, path):
    return [b for p, b in pg.mock.calls if p == path]


def test_install_from_empty_to_play(launcher):
    """Головний шлях: одна кнопка → підсумок → підтвердження → готово → гра."""
    pg = launcher("empty", hold=1)
    assert pg.locator(".part.on").count() == 0
    assert pg.locator(PRIMARY).all_inner_texts() == ["Встановити українську"]        # рівно одна головна дія
    key(pg, "install").click()
    title(pg, "Готуємо українізацію")
    pg.wait_for_function("() => document.querySelector('.counter').textContent.includes('437 МБ')")
    assert pg.get_attribute(".band", "aria-valuenow") == "42"
    share = "() => { const b = document.querySelector('.band'); return b.firstChild.offsetWidth / b.clientWidth; }"
    pg.wait_for_function(f"() => Math.abs(({share})() - 0.42) < 0.01")                   # вишито рівно стільки, скільки завантажено
    assert sent(pg, "/api/plan") == [{"parts": ["text", "voice"], "campaigns": True}]
    pg.mock.hold = None
    title(pg, "Ось що зміниться у грі")
    sheet = pg.inner_text(".sheet")
    assert "93 карти" in sheet and "214 реплік" in sheet and not sent(pg, "/api/apply")     # ще нічого не записано
    job = pg.mock.state["job"]["id"]
    key(pg, "apply").click()
    title(pg, "Готово, гра українською")
    assert sent(pg, "/api/apply") == [{"id": job}]
    pg.wait_for_function("() => document.querySelectorAll('.part.on').length === 3")
    key(pg, "play").click()
    title(pg, "Готово")
    key(pg, "job-close").click()
    title(pg, "Гра запущена")


def test_reload_keeps_running_job(launcher):
    pg = launcher("empty", hold=1)
    key(pg, "install").click()
    pg.wait_for_function("() => document.querySelector('.counter')?.textContent.includes('437 МБ')")
    pg.reload()
    title(pg, "Готуємо українізацію")
    pg.wait_for_function("() => document.querySelector('.counter')?.textContent.includes('437 МБ')")
    key(pg, "tab-help").click()                                                     # з іншого екрана роботу теж видно
    pg.wait_for_selector(".chip:has-text('42%')")
    pg.mock.hold = None
    key(pg, "tab-home").click()
    title(pg, "Ось що зміниться у грі")
    pg.reload()
    title(pg, "Ось що зміниться у грі")                                             # готовий план теж переживає перезавантаження
    key(pg, "job-close").click()
    title(pg, "Час грати українською")
    pg.reload()
    title(pg, "Час грати українською")
    assert len(sent(pg, "/api/plan")) == 1


def test_cancel_download(launcher):
    pg = launcher("empty", hold=1)
    key(pg, "install").click()
    key(pg, "job-cancel").click()
    title(pg, "Скасовано")
    assert "нічого не змінилося" in pg.inner_text(".job")
    key(pg, "job-close").click()
    title(pg, "Час грати українською")


def test_error_shows_next_step_and_log(launcher):
    pg = launcher("empty", fail="Не вдалося завантажити переклад: сервер не відповідає.")
    key(pg, "install").click()
    title(pg, "Не вдалося підготувати файли")
    assert "сервер не відповідає" in pg.inner_text("[role=alert]")
    assert not pg.is_visible(".log")                                                # журнал — лише на вимогу
    key(pg, "job-log").click()
    assert "plan:" in pg.inner_text(".log")
    pg.mock.fail = None
    key(pg, "job-retry").click()
    title(pg, "Ось що зміниться у грі")


@pytest.mark.parametrize(("scenario", "heading", "action"), [
    ("no-game", "Де у вас Warcraft III?", "pick-game"),
    ("wrong-folder", "У цій теці немає гри", "pick-game"),
    ("reforged", "Це Reforged, а не Classic", "pick-game"),
    ("legacy", "Ця версія гри застара", "pick-game"),
    ("unknown", "Не впізнаємо версію гри", "pick-game"),
    ("readonly", "Немає дозволу змінювати файли гри", "open-game"),
    ("readonly-windows", "Немає дозволу змінювати файли гри", "elevate"),
    ("running", "Гра запущена", "recheck"),
    ("local-files", "Лишився один крок", "local-files"),
    ("ready", "Ось що зміниться у грі", "apply"),
    ("error", "Не вдалося підготувати файли", "job-retry"),
    ("apply-error", "Не вдалося встановити", "job-retry"),
    ("cancelled", "Скасовано", "job-retry"),
    ("unfinished", "Минулого разу не завершили", "finish"),
    ("partial", "Можна грати українською", "play"),
    ("full", "Усе готово до бою", "play"),
])
def test_every_state_has_a_next_step(launcher, scenario, heading, action):
    pg = launcher(scenario)
    assert pg.inner_text(".side h1") == heading
    assert key(pg, action).is_enabled()
    blocked = scenario in ("no-game", "wrong-folder", "reforged", "legacy", "unknown", "readonly", "readonly-windows", "running")
    assert not blocked or key(pg, "install").count() == 0
    if blocked:
        key(pg, "tab-loc").click()
        pg.wait_for_selector(".note")
        assert key(pg, "plan").is_disabled()
    face = pg.inner_text("body").lower()
    assert not re.search(r"маніфест|коміт|undefined|null|nan|\[object", face)


def test_interrupted_install_is_finished_or_undone(launcher):
    pg = launcher("unfinished")
    assert "не завершено" in pg.inner_text(".banner") and key(pg, "play").count() == 0
    key(pg, "finish").click()
    title(pg, "Ось що зміниться у грі")
    assert sent(pg, "/api/plan") == [{"parts": ["text", "voice"], "campaigns": True}]
    pg = launcher("unfinished")
    key(pg, "undo-unfinished").click()
    title(pg, "Оригінал повернуто")
    assert sent(pg, "/api/uninstall") == [{"parts": ["text", "voice"]}]


def test_blocking_states_are_resolved(launcher):
    pg = launcher("wrong-folder")
    key(pg, f"cand-{GAME}").click()
    title(pg, "Час грати українською")
    assert sent(pg, "/api/game-root") == [{"path": GAME}]
    pg = launcher("local-files")
    key(pg, "local-files").click()
    title(pg, "Усе готово до бою")
    pg = launcher("readonly-windows")
    key(pg, "elevate").click()
    pg.wait_for_function("() => !document.querySelector('[data-k=elevate]').disabled")
    assert sent(pg, "/api/elevate") == [{}]


def test_typed_path_and_server_message(launcher):
    pg = launcher("no-game")
    pg.expect_errors = True                                                         # відповідь 400 тут очікувана
    key(pg, "typed-path").click()
    key(pg, "game-path").fill("/nope")
    key(pg, "game-path").press("Enter")
    pg.wait_for_selector(".toast.bad:has-text('Такої теки немає.')")
    assert key(pg, "game-path").input_value() == "/nope"                            # введене не губиться
    key(pg, "game-path").fill("/Games/War3")
    key(pg, "game-path").press("Enter")
    title(pg, "Час грати українською")
    assert [e for e in pg.errors if "400" not in e] == []


def test_server_gone_and_back(launcher):
    pg = launcher("full")
    pg.route("**/api/**", lambda r: r.abort())
    key(pg, "play").click()
    title(pg, "Лаунчер зупинився")
    pg.unroute("**/api/**")
    key(pg, "retry").click()
    title(pg, "Усе готово до бою")


def test_localization_choices_and_undo(launcher):
    pg = launcher("partial")
    key(pg, "tab-loc").click()
    title(pg, "Українізація")
    key(pg, "opt-text").uncheck()
    assert not key(pg, "opt-campaigns").is_checked()                                # місій без текстів не буває
    key(pg, "opt-campaigns").check()
    assert key(pg, "opt-text").is_checked()
    key(pg, "voice-halychanka").check()
    pg.wait_for_function("() => document.querySelectorAll('.voices input:checked').length === 3")
    key(pg, "voice-halychanka-up").click()
    key(pg, "voice-local").uncheck()
    pg.wait_for_function("() => document.querySelectorAll('.voices input:checked').length === 2")
    assert sent(pg, "/api/voices/choice")[-1] == {"default": ["halychanka", "stolensskyi-voice"]}
    for v in ("halychanka", "stolensskyi-voice"):
        key(pg, f"voice-{v}").uncheck()
        pg.wait_for_function(f"() => !document.querySelector('[data-k=\"voice-{v}\"]').checked")
    assert key(pg, "plan").is_disabled()
    key(pg, "opt-voice").uncheck()
    key(pg, "plan").click()
    title(pg, "Ось що зміниться у грі")
    assert sent(pg, "/api/plan") == [{"parts": ["text"], "campaigns": True}]
    key(pg, "job-close").click()
    key(pg, "undo-text").click()
    key(pg, "ask-no").click()
    assert sent(pg, "/api/uninstall") == []
    key(pg, "undo-text").click()
    key(pg, "ask-yes").click()
    title(pg, "Оригінал повернуто")
    assert sent(pg, "/api/uninstall") == [{"parts": ["text"]}]


def test_skins_order_warning_and_restore(launcher):
    """Верхній пакунок перемагає на екрані = останній у запиті; перше застосування — лише після попередження."""
    pg = launcher("partial")
    key(pg, "tab-skins").click()
    pg.wait_for_selector(".skin")
    assert pg.locator(".skin h3").all_inner_texts()[2] == "<img src=x onerror=alert(1)>"   # чужа назва — лише текст
    pg.wait_for_function("() => document.querySelectorAll('#view img').length === 1 && document.querySelector('#view img').naturalWidth === 96")
    assert pg.get_attribute("#view img", "src") == "/skins/winter/preview"           # решта — власний візерунок замість картинки
    assert pg.locator(".skin .pic .stitch").count() == 3
    key(pg, "skin-on-old-horde").check()
    key(pg, "skin-on-winter").check()
    assert pg.locator(".skin.on h3").all_inner_texts() == ["Зимовий Лордерон", "Стара Орда"]
    assert "Перекриває пакунок «Стара Орда»: 12 файлів" in pg.inner_text(".skin.on >> nth=0")
    key(pg, "skin-winter-down").click()
    assert pg.locator(".skin.on h3").all_inner_texts() == ["Стара Орда", "Зимовий Лордерон"]
    key(pg, "skins-apply").click()
    assert "через мережу" in pg.inner_text("dialog")
    key(pg, "ask-no").click()
    assert sent(pg, "/api/skins/apply") == []
    key(pg, "skins-apply").click()
    key(pg, "ask-yes").click()
    title(pg, "Скіни застосовано")
    assert sent(pg, "/api/skins/apply") == [{"enabled": ["winter", "old-horde"], "ack_network": True}]
    key(pg, "job-close").click()
    pg.wait_for_selector(".ingame")
    assert pg.locator(".skin.on h3").all_inner_texts() == ["Стара Орда", "Зимовий Лордерон"]
    assert key(pg, "skins-apply").is_disabled()
    key(pg, "skins-restore").click()
    key(pg, "ask-yes").click()
    title(pg, "Оригінальний вигляд повернуто")
    assert sent(pg, "/api/skins/apply")[-1]["enabled"] == []


def test_skins_import_and_remove(launcher):
    pg = launcher("full")
    key(pg, "tab-skins").click()
    assert key(pg, "skin-del-old-horde").count() == 0                               # встановлений не видаляють
    key(pg, "skin-zip").click()
    pg.wait_for_selector(".skin.on:has-text('Нові дерева Ашенвале')")
    assert sent(pg, "/api/skins/import") == [{"pick": "zip"}]
    key(pg, "skin-del-winter").click()
    key(pg, "ask-yes").click()
    pg.wait_for_function("() => !document.body.textContent.includes('Зимовий Лордерон')")
    assert sent(pg, "/api/skins/remove") == [{"id": "winter"}]


def test_skins_import_progress_and_cancel(launcher):
    """Великий пакунок копіюється довго: видно відсотки, роботу можна скасувати, недокопійованого в переліку немає."""
    pg = launcher("full", hold=1)
    key(pg, "tab-skins").click()
    key(pg, "skin-typed").click()
    key(pg, "skin-path").fill("/Downloads/big.zip")
    key(pg, "skin-path").press("Enter")
    title(pg, "Додаємо пакунок скінів")
    pg.wait_for_function("() => document.querySelector('.counter')?.textContent.includes('50% · 1,5 ГБ із 2,9 ГБ')")
    key(pg, "job-cancel").click()
    title(pg, "Скасовано")
    assert "Пакунок не додано" in pg.inner_text(".job")
    key(pg, "job-close").click()
    title(pg, "Скіни")
    assert "Нові дерева" not in pg.inner_text("#view")
    assert sent(pg, "/api/skins/import") == [{"path": "/Downloads/big.zip"}]


def test_skins_import_error(launcher):
    pg = launcher("full", fail="На диску бракує місця: потрібно 3,1 ГБ, а вільно 1,0 ГБ.")
    key(pg, "tab-skins").click()
    key(pg, "skin-zip").click()
    title(pg, "Не вдалося додати пакунок")
    assert "бракує місця" in pg.inner_text(".job")


def test_studio_first_open_prepares_lines(launcher):
    """Без реплік із гри студія порожня: перше відкриття дістає їх саме й лише тоді відкриває студію."""
    pg = launcher("empty")
    key(pg, "tab-studio").click()
    assert key(pg, "originals").count() == 0
    key(pg, "studio-start").click()
    key(pg, "studio-stop").click()
    pg.wait_for_selector("[data-k=studio-stop]", state="detached")
    pg.wait_for_selector("text=980 реплік")
    assert [p for p, _ in pg.mock.calls if p.startswith("/api/studio/")] == ["/api/studio/originals", "/api/studio/start", "/api/studio/stop"]
    key(pg, "studio-start").click()                                                 # далі відкривається одразу
    pg.wait_for_selector("[data-k=studio-stop]")
    assert len(sent(pg, "/api/studio/originals")) == 1
    key(pg, "originals").click()
    title(pg, "Оригінали готові")
    assert len(sent(pg, "/api/studio/start")) == 2


def test_keyboard_and_focus(launcher):
    """Усе досяжне з клавіатури; фокус переживає перемальовування і переходить на заголовок нового екрана."""
    pg = launcher("empty")
    for _ in range(40):
        pg.keyboard.press("Tab")
        if pg.evaluate("document.activeElement.dataset.k") == "install":
            break
    assert pg.evaluate("document.activeElement.dataset.k") == "install"
    key(pg, "tab-loc").focus()
    pg.keyboard.press("Enter")
    title(pg, "Українізація")
    assert pg.evaluate("document.activeElement.dataset.k") == "tab-loc"
    key(pg, "opt-voice").focus()
    pg.keyboard.press("Space")
    assert pg.evaluate("document.activeElement.dataset.k") == "opt-voice"
    nameless = pg.evaluate("""() => [...document.querySelectorAll('button, input')].filter((e) =>
        !(e.textContent.trim() || e.getAttribute('aria-label') || e.labels?.length)).length""")
    assert nameless == 0


@pytest.mark.parametrize("size", [(1100, 720), (860, 600)])
def test_nothing_is_clipped(launcher, size):
    """У кожному сценарії на кожному екрані немає горизонтальної прокрутки й обрізаних слів."""
    bad = []
    for scenario in SCENARIOS:
        pg = launcher(scenario)
        pg.set_viewport_size({"width": size[0], "height": size[1]})
        for tab in TABS:
            key(pg, f"tab-{tab}").click()
            pg.wait_for_selector("#view h1")
            bad += pg.evaluate("""(where) => { const v = document.querySelector('#view'), out = [];
                if (v.scrollWidth > v.clientWidth) out.push(where + ': прокрутка вбік');
                for (const e of v.querySelectorAll('button, h1, h2, h3, p, b, small'))
                  if (e.clientWidth && e.scrollWidth > e.clientWidth + 1) out.push(where + ': ' + e.textContent.slice(0, 40));
                return out; }""", f"{scenario}/{tab}")
    assert bad == []


def test_page_is_offline_and_reduced_motion(launcher):
    pg = launcher("full")
    urls = []
    pg.on("request", lambda r: urls.append(r.url))
    pg.emulate_media(reduced_motion="reduce")
    pg.reload()
    pg.wait_for_selector(".home h1")
    assert urls and all(u.startswith(("http://127.0.0.1:", "data:")) for u in urls)
    assert pg.evaluate("document.getAnimations().length") == 0
