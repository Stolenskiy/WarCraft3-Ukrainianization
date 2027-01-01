"""Наскрізний тест UI у справжньому Chrome з фейковим мікрофоном (Playwright, channel=chrome).

Запуск: make test (потрібен Google Chrome; локально без нього — пропуск, у CI — помилка)
Перевіряє те, що ламається лише в браузері: мікрофон/AudioWorklet, хвилі, клавіші, undo.
"""
import os
import threading

import pytest

pw = pytest.importorskip("playwright.sync_api")

from conftest import TMP_ROOT  # noqa: E402

GAME = TMP_ROOT / "game-files/Units/orc/peon/peonyes1.wav"


@pytest.fixture
def page(svc):
    from studio.server import serve
    httpd = serve(0, open_browser=False, svc=svc)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True, args=[
                "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                "--autoplay-policy=no-user-gesture-required"])
        except Exception as e:  # noqa: BLE001
            if os.environ.get("CI"):                      # у CI пропуск = непомічена регресія
                raise
            pytest.skip(f"Chrome недоступний: {e}")
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, permissions=["microphone"])
        pg = ctx.new_page()
        pg.on("dialog", lambda d: d.accept())
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text
              and errors.append(m.text))
        pg.on("response", lambda r: r.status >= 400 and errors.append(f"{r.status} {r.url}"))
        cdp = ctx.new_cdp_session(pg)                    # покриття JS-модулів (інформативно, друкується з -s)
        cdp.send("Profiler.enable")
        cdp.send("Profiler.startPreciseCoverage", {"callCount": False, "detailed": True})
        pg.goto(f"http://127.0.0.1:{httpd.server_address[1]}/")
        pg.wait_for_selector(".cue.on")
        pg.errors = errors
        yield pg
        _print_js_coverage(cdp)
        browser.close()
    httpd.shutdown()


def _print_js_coverage(cdp) -> None:
    """Частка байтів JS студії (сума по /static/js/*), що виконались (блоки з count=0 віднімаються від охоплюючих)."""
    total = used = 0
    for script in cdp.send("Profiler.takePreciseCoverage")["result"]:
        if "/static/js/" not in script["url"]:
            continue
        size = max(r["endOffset"] for f in script["functions"] for r in f["ranges"])
        hit = bytearray(size)
        for f in script["functions"]:
            for r in f["ranges"]:
                hit[r["startOffset"]:r["endOffset"]] = (b"\1" if r["count"] else b"\0") * (r["endOffset"] - r["startOffset"])
        total, used = total + size, used + sum(hit)
    if total:
        print(f"\napp.js coverage: {100 * used / total:.0f}%  (усі модулі /static/js/*)")


def record(pg, sec=1.2):
    n = pg.locator(".take:not(.deleted)").count()
    pg.keyboard.press("Space")
    pg.wait_for_selector("#recBtn.on", timeout=8000)
    pg.wait_for_timeout(int(sec * 1000))
    pg.keyboard.press("Space")
    pg.wait_for_function(f"() => document.querySelectorAll('.take:not(.deleted)').length > {n}", timeout=8000)


def test_full_flow(page):
    pg = page
    assert "Сделаю" in pg.inner_text(".ru-text")
    assert pg.input_value("#ua") == "Зроблю."

    # хвиля оригіналу намальована (є непрозорі пікселі)
    pg.wait_for_function("""() => { const c = document.querySelector('canvas[data-wave="ref"]');
        if (!c || !c.width) return false; const d = c.getContext('2d').getImageData(0,0,c.width,c.height).data;
        for (let i = 3; i < d.length; i += 4) if (d[i]) return true; return false; }""", timeout=8000)

    record(pg)                                           # мікрофон → дубль 1
    assert pg.inner_text(".take .take-head b") == "Дубль 1"
    record(pg)                                           # дубль 2 (миттєвий старт, мікрофон уже відкритий)
    assert pg.locator(".take:not(.deleted)").count() == 2

    # вибір мікрофона: після дозволу є пристрої з назвами; перемикання → запис іде далі
    pg.wait_for_function("() => document.querySelectorAll('#micSel option').length > 1")
    dev = pg.eval_on_selector("#micSel", "s => s.options[s.options.length - 1].value")
    pg.select_option("#micSel", dev)
    pg.wait_for_selector("text=Запис із:")
    record(pg)
    assert pg.locator(".take:not(.deleted)").count() == 3
    pg.reload()
    pg.wait_for_selector(".cue.on")
    assert pg.eval_on_selector("#micSel", "s => s.value") == dev          # запам'ятовано

    pg.locator(".take", has_text="Дубль 1").locator("[data-approve]").click()
    pg.wait_for_selector(".badge-game")
    assert GAME.exists()
    assert "Дубль 1" in pg.inner_text(".approved-banner")

    pg.locator(".take", has_text="Дубль 1").locator("[data-del]").click()   # у кошик + вибір знято
    pg.wait_for_selector("text=у кошику")
    assert not GAME.exists() and pg.locator(".badge-game").count() == 0
    pg.keyboard.press("Meta+z")                          # undo → відновлено й знову обрано
    pg.wait_for_selector(".badge-game")
    assert GAME.exists()

    pg.fill("#ua", "Зроблю, хазяїне.")                   # редагування тексту
    pg.keyboard.press("Enter")
    pg.wait_for_selector("text=✓ збережено")
    assert "Зроблю, хазяїне." in pg.inner_text(".cue.on .ua")

    pg.keyboard.press("ArrowDown")                       # навігація
    assert "удовольствием" in pg.inner_text(".ru-text")

    pg.keyboard.press("ArrowUp")
    with pg.expect_response(lambda r: "/audio/ref-en/" in r.url):   # мова оригіналу → англійська (хвиля вантажить EN)
        pg.click("#optLang [data-lang='en']")
    assert pg.inner_text("#refTag") == "EN"
    pg.keyboard.press("KeyR")                            # R грає вже завантажений EN-оригінал (з кешу)
    pg.reload()                                          # налаштування запам'ятовується
    pg.wait_for_selector(".cue.on")
    assert pg.inner_text("#refTag") == "EN"

    pg.click("#unitBtn")                                 # інша раса → інший юніт
    pg.click("[data-cat='units-human']")
    pg.click("[data-unit='footman']")
    pg.wait_for_function("() => document.querySelector('#unitSub').textContent.startsWith('Альянс')")
    assert pg.locator(".cue").count() == 3
    assert pg.inner_text("#refTag") == "RU"              # англійського немає → російський

    assert not pg.errors, pg.errors


def test_equalizer_panel(page):
    pg = page
    pg.click("#tabProc")
    assert pg.input_value("#eqSel") == "orc-peon"
    pg.wait_for_function("() => document.querySelector('#eqLine').getAttribute('d').length > 100")      # крива намальована
    pg.click("#eqMode [data-mode='bands']")
    assert pg.get_attribute("#eqA", "aria-pressed") == "true"
    pg.locator("input[data-eq='gain'][data-i='1']").fill("-4")                 # зміна смуги → профіль змінено
    pg.locator("input[data-eq='gain'][data-i='1']").blur()
    pg.wait_for_selector("[data-saveas]")
    assert "змінено · Зберегти як" in pg.inner_text(".eq-head")
    assert pg.evaluate("(() => { const c = (h) => [1,3,5].map(i => parseInt(h.slice(i,i+2),16)/255).map(x => x <= .03928 ? x/12.92 : ((x+.055)/1.055)**2.4); const L = (h) => { const [r,g,b] = c(h); return .2126*r+.7152*g+.0722*b; }; const f = getComputedStyle(document.documentElement).getPropertyValue('--faint').trim(), p = '#1b1f26'; const [a, b] = [L(f), L(p)].sort((x, y) => y - x); return (a+.05)/(b+.05) >= 4.5; })()")      # токен --faint ≥ 4,5:1
    pg.click("#eqB")
    pg.click("#eqA")
    pg.click("#eqNew")
    pg.fill("#eqName", "Мій peon")
    pg.click("#eqSaveNew")
    pg.wait_for_selector("#eqDel")
    assert pg.eval_on_selector("#eqSel", "s => s.selectedOptions[0].text") == "Мій peon"
    pg.reload()
    pg.wait_for_selector(".cue.on")
    pg.click("#tabProc")
    assert pg.eval_on_selector("#eqSel", "s => s.selectedOptions[0].text") == "Мій peon"
    pg.click("#eqMode [data-mode='bands']")
    assert pg.input_value("input[data-eq='gain'][data-i='1']") == "-4"
    pg.click("#eqDel")                                                         # без confirm(): тост «Скасувати» (⌘Z)
    pg.wait_for_selector("#toast >> text=видалено")
    assert pg.locator("#eqDel").count() == 0
    pg.click("#undoBtn")
    pg.wait_for_selector("#eqDel")
    assert pg.eval_on_selector("#eqSel", "s => s.selectedOptions[0].text") == "Мій peon"
    assert not pg.errors, pg.errors


def test_eq_node_drag_wheel_and_macro(page):
    """Вузол кривої: колесо — Q, перетягування змінює freq/gain (Pointer Events); макрос додає зміну, «Сила» — повзунок."""
    pg = page
    pg.click("#tabProc")
    pg.wait_for_function("() => document.querySelector('#eqLine').getAttribute('d').length > 100")
    i = pg.evaluate("__studio.EQ.prof.bands.findIndex(b => b.type === 'peaking')")
    node = pg.locator(f".eq-node[data-node='{i}'] .dot")
    b0 = pg.evaluate(f"({{...__studio.EQ.prof.bands[{i}]}})")
    box = node.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    pg.mouse.move(x, y)
    pg.mouse.wheel(0, -100)                                                    # колесо вгору — Q більший
    assert pg.evaluate(f"__studio.EQ.prof.bands[{i}].q") > b0["q"]
    pg.mouse.down()
    pg.mouse.move(x + 40, y - 20, steps=5)
    pg.mouse.up()
    b1 = pg.evaluate(f"__studio.EQ.prof.bands[{i}]")
    assert b1["freq_hz"] > b0["freq_hz"] and b1["gain_db"] > b0["gain_db"], (b0, b1)
    assert "змінено" in pg.inner_text(".eq-head")
    n = pg.evaluate("__studio.EQ.prof.bands.length")
    pg.click("[data-macro='bright']")
    assert pg.evaluate("__studio.EQ.prof.bands.length") >= n
    pg.locator("input[data-eq='amount']").fill("50")
    assert pg.evaluate("__studio.EQ.prof.amount") == 0.5
    assert not pg.errors, pg.errors


def test_tabs_keep_scroll_and_stale_counter_clears(page):
    """Вкладки зберігають власний скрол; лічильник «Оновити файли гри (N)» з'являється після зміни EQ і зникає після оновлення."""
    pg = page
    pg.set_viewport_size({"width": 1280, "height": 520})
    pg.click("#tabProc")
    pg.evaluate("document.querySelector('#paneProc').scrollTop = 120")
    y = pg.evaluate("document.querySelector('#paneProc').scrollTop")
    assert y > 0
    pg.click("#tabCues")
    pg.click("#tabProc")
    assert pg.evaluate("document.querySelector('#paneProc').scrollTop") == y
    pg.set_viewport_size({"width": 1440, "height": 900})
    pg.evaluate("document.activeElement.blur()")                              # Пробіл на кнопці вкладки не має бути «кліком»
    record(pg, 1.6)
    pg.locator("[data-approve]").first.click()
    pg.wait_for_selector(".badge-game")
    pg.select_option("#eqSel", "orc-grunt")                                    # інший профіль → файл у грі відстав
    pg.wait_for_function("() => document.querySelector('#eqReexport').textContent.includes('(1)')")
    pg.click("#eqReexport")
    pg.wait_for_function("() => !document.querySelector('#eqReexport').textContent.includes('(')")
    assert pg.locator(".stale-chip").count() == 0 and not pg.errors, pg.errors


def test_game_root_field_and_inline_install_prompt(page, tmp_path, monkeypatch):
    """Поле «Тека гри» (Обробка): шлях, джерело, бейдж, валідація; вікно встановлення без теки гри питає шлях, а не падає."""
    import gameconf
    import install_voices as iv
    game = tmp_path / "wc3"
    (game / "Data").mkdir(parents=True)
    monkeypatch.delenv("WC3_GAME_ROOT", raising=False)
    monkeypatch.setenv("WC3UA_ROOT", str(tmp_path / "repo"))                 # settings.json — у тимчасовий корінь
    monkeypatch.setattr(gameconf, "candidates", lambda: [str(game)])
    monkeypatch.setattr(iv, "GAME", tmp_path / "nope")                        # справжню теку гри не чіпаємо
    monkeypatch.setattr(iv, "ROOT", tmp_path / "repo")
    pg = page
    pg.reload()
    pg.wait_for_selector(".cue.on")
    pg.click("#tabProc")
    pg.wait_for_selector("#gameRoot .gr-badge")
    assert "автопошук" in pg.inner_text("#gameRoot") and "✓ гру знайдено" in pg.inner_text("#gameRoot .gr-badge")
    (tmp_path / "plain").mkdir()
    pg.fill("#gameRoot .gr-path", str(tmp_path / "plain"))
    pg.click("#gameRoot .gr-save")                                             # не тека WC3 → бейдж і пояснення
    pg.wait_for_selector("#gameRoot .gr-err")
    assert "✗ це не тека WC3" in pg.inner_text("#gameRoot .gr-badge") and "не схоже на теку Warcraft III" in pg.inner_text("#gameRoot .gr-err")
    assert not (tmp_path / "repo/data/local/settings.json").exists()
    pg.fill("#gameRoot .gr-path", str(game))
    pg.click("#gameRoot .gr-save")
    pg.wait_for_function("() => document.querySelector('#gameRoot .gr-src').textContent.includes('налаштування')")
    assert "✓ гру знайдено" in pg.inner_text("#gameRoot .gr-badge")
    pg.click("#gameRoot .gr-clear")                                            # скинути → автопошук
    pg.wait_for_function("() => document.querySelector('#gameRoot .gr-src').textContent.includes('автопошук')")
    # вікно встановлення: плану немає (тека гри не існує), але шлях валідний → просто помилка; з невалідним — поле
    monkeypatch.setattr(gameconf, "candidates", lambda: [])
    pg.click("#installBtn")
    pg.wait_for_selector("#instRoot .gr-path")
    assert "Вкажіть її" in pg.inner_text("#installBody")
    pg.fill("#instRoot .gr-path", str(game))
    pg.click("#instRoot .gr-save")
    pg.wait_for_selector("#installBody .inst-err")                             # теку знайдено; тепер лише «немає що встановлювати»
    assert "немає що встановлювати" in pg.inner_text("#installBody") and pg.locator("#instRoot").count() == 0
    assert all(e.startswith("400 ") for e in pg.errors), pg.errors            # лише очікувані відмови валідації


def test_header_one_row_split_menu_and_narrow_layout(page, tmp_path, monkeypatch):
    """Шапка ≤ 58 px на 1280 і 1440; меню «▾» відкриває вікна; на 820 px немає горизонтального переповнення, панель висувна (☰)."""
    import install_voices
    (tmp_path / "game").mkdir()
    monkeypatch.setattr(install_voices, "GAME", tmp_path / "game")             # не залежати від справжньої гри (у CI її нема)
    pg = page
    for w in (1440, 1280):
        pg.set_viewport_size({"width": w, "height": 800})
        assert pg.locator("header.top").bounding_box()["height"] <= 58, w
    assert pg.is_hidden("#installMenu")
    pg.click("#installMenuBtn")
    assert pg.get_attribute("#installMenuBtn", "aria-expanded") == "true"
    assert pg.locator("#installMenu [role=menuitem]").count() == 3
    pg.wait_for_function("() => document.querySelector('#voicesCount').textContent.includes('автор')")
    pg.click("#uninstallBtn")                                                  # «Прибрати з гри…» → вікно в режимі відкату
    pg.wait_for_selector("#installModal:not([hidden])")
    assert "on" in pg.get_attribute("#installMode [data-mode='uninstall']", "class")
    pg.keyboard.press("Escape")
    pg.click("#installMenuBtn")
    pg.click("#voicesBtn")
    pg.wait_for_selector("#voicesModal:not([hidden])")
    pg.click("#voicesClose")
    pg.click("#installMenuBtn")
    pg.keyboard.press("Escape")
    assert pg.is_hidden("#installMenu")
    pg.set_viewport_size({"width": 820, "height": 760})
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth && document.body.scrollWidth <= innerWidth")
    assert pg.locator("header.top").bounding_box()["height"] <= 58
    pg.wait_for_function("() => document.querySelector('#side').getBoundingClientRect().right <= 0")   # панель сховано
    pg.click("#sideToggle")
    pg.wait_for_function("() => document.querySelector('#side').getBoundingClientRect().left >= 0")
    pg.click("#side .cue >> nth=1")                                            # вибір репліки закриває панель
    pg.wait_for_function("() => document.querySelector('#side').getBoundingClientRect().right <= 0")
    assert pg.is_visible("#keepOrig") and not pg.errors, pg.errors            # «Залишити оригінал» досяжний


def test_voice_card_replaces_character_block(page):
    """Голосова картка: рядок над реплікою з чипами, поповер з повним текстом; у .side немає #character; тембр — «Чому так» в «Обробці»."""
    pg = page
    pg.wait_for_selector("#voice .vchip")
    assert pg.locator("#character").count() == 0 and pg.locator(".side #traits").count() == 0
    assert pg.locator("#voice").bounding_box()["height"] <= 60
    assert "низький" in pg.inner_text("#voice")
    assert pg.is_hidden("#voiceFull")
    pg.click("#voiceMore")
    assert pg.is_visible("#voiceFull") and "простодушний" in pg.inner_text("#voiceFull")
    pg.keyboard.press("Escape")
    assert pg.is_hidden("#voiceFull")
    pg.click("#voiceRef")                                                      # еталон звучить
    pg.wait_for_function("() => __studio.playing && __studio.playing.id === 'voice-ref'", timeout=8000)
    pg.click("#tabProc")
    assert "низький" in pg.inner_text("#eqWhy")
    assert not pg.errors, pg.errors


def test_screenshot_for_review(page):
    """Скріншот (2 дублі, один обраний) для візуального рев'ю агентом; шлях друкується (-s)."""
    out = os.environ.get("STUDIO_SCREENSHOT") or str(TMP_ROOT.parent / "wc3ua-studio.png")
    record(page, 0.9)
    record(page, 1.6)
    page.locator("[data-approve]").first.click()
    page.wait_for_selector(".badge-game")
    page.evaluate("document.querySelector('#toast').hidden = true")
    page.wait_for_timeout(600)
    page.screenshot(path=str(out))
    print(f"\nscreenshot: {out}")
    shots = os.environ.get("STUDIO_SCREENSHOT_DIR")                           # набір для рев'ю: обидва розміри, вкладки «Репліки» й «Обробка»
    if shots:
        for w, h in ((1440, 900), (1280, 800)):
            page.set_viewport_size({"width": w, "height": h})
            for tab in ("Cues", "Proc"):
                page.click(f"#tab{tab}")
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(shots, f"studio-{w}x{h}-{tab.lower()}.png"))


def _trim_of(pg):
    return pg.evaluate("""async () => { const g = await (await fetch(`/api/group/${__studio.S.cat}/${__studio.S.unit}`)).json();
        return g.lines.find((l) => l.id === __studio.S.phrases[__studio.S.idx].id).takes.map((t) => t.trim); }""")


def test_trim_handles(page):
    pg = page
    record(pg, 1.5)
    pg.wait_for_selector(".take .trim-h.start")
    pg.locator(".take .wave-box").first.scroll_into_view_if_needed()      # голосова картка зсунула дублі вниз
    pg.evaluate("document.querySelector('#toast').hidden = true")           # тост про перевантаження не перекриває ручки
    box = pg.locator(".take .wave-box").first.bounding_box()
    h = pg.locator(".take .trim-h.start").first.bounding_box()
    y = h["y"] + h["height"] / 2
    pg.mouse.move(h["x"] + h["width"] / 2, y)            # перетягнути ручку початку на ~30 % хвилі
    pg.mouse.down()
    pg.mouse.move(box["x"] + box["width"] * 0.3, y, steps=6)
    pg.mouse.up()
    pg.wait_for_selector("#toast >> text=обрізано")
    pg.wait_for_selector(".trim-info .trim-t")
    tr = _trim_of(pg)[0]
    assert tr and 0.2 < tr["start"] < 0.7 and tr["end"] > 1.0, tr

    pg.locator(".take .trim-h.end").first.focus()        # ←: крок ручки, а не перехід до іншої репліки
    idx_before = pg.inner_text(".ru-text")
    pg.keyboard.press("ArrowLeft")
    pg.keyboard.press("ArrowLeft")
    pg.wait_for_function("() => document.querySelector('#toast span')?.textContent.includes('обрізано')", timeout=5000)
    pg.wait_for_timeout(700)
    assert pg.inner_text(".ru-text") == idx_before
    tr2 = _trim_of(pg)[0]
    assert abs((tr["end"] - tr2["end"]) - 0.02) < 0.006, (tr, tr2)

    pg.locator("[data-trim-reset]").first.click()        # «Скинути»
    pg.wait_for_function("() => document.querySelectorAll('[data-trim-reset]').length === 0")
    assert _trim_of(pg) == [None]
    assert not pg.errors, pg.errors


def test_trim_moves_marker_and_fit(page):
    pg = page
    record(pg, 1.6)
    pg.wait_for_selector(".take .trim-h.start")
    pg.locator(".take .wave-box").first.scroll_into_view_if_needed()      # голосова картка зсунула дублі вниз
    pg.evaluate("document.querySelector('#toast').hidden = true")           # тост про перевантаження не перекриває ручки
    cv = pg.locator(".take canvas.wave")
    pg.wait_for_function("() => document.querySelector('.take canvas.wave').dataset.markerSec")
    marker = lambda: float(cv.get_attribute("data-marker-sec"))  # noqa: E731
    fit0 = pg.inner_text(".take .fit")
    box = pg.locator(".take .wave-box").first.bounding_box()
    scale = pg.evaluate("() => __studio.waves.get(document.querySelector('.take canvas.wave').dataset.wave).opts.scale")
    h = pg.locator(".take .trim-h.start").first.bounding_box()
    y = h["y"] + h["height"] / 2
    pg.mouse.move(h["x"] + h["width"] / 2, y)
    pg.mouse.down()
    start_of = lambda: float(pg.locator(".take .trim-h.start").first.get_attribute("aria-valuenow"))  # noqa: E731
    pg.mouse.move(box["x"] + box["width"] * 0.4, y, steps=6)
    s1, k1 = start_of(), marker()
    pg.mouse.move(box["x"] + box["width"] * 0.55, y, steps=6)     # живе оновлення, ще до відпускання
    s2, k2 = start_of(), marker()
    assert s2 - s1 > 0.1 and abs((k2 - k1) - (s2 - s1)) < 0.02, (s1, s2, k1, k2)
    assert pg.inner_text(".take .fit") != fit0
    start = s2
    pg.mouse.up()
    pg.wait_for_selector("#toast >> text=обрізано")
    # зсув пунктиру в пікселях = зсув ручки в пікселях (в межах кількох px)
    assert abs((marker() - k1) * box["width"] / scale - (start - s1) * box["width"] / scale) < 4
    m1, fit1 = marker(), pg.inner_text(".take .fit")
    pg.reload()
    pg.wait_for_selector(".take .trim-h.start")
    pg.locator(".take .wave-box").first.scroll_into_view_if_needed()      # голосова картка зсунула дублі вниз
    pg.evaluate("document.querySelector('#toast').hidden = true")           # тост про перевантаження не перекриває ручки
    pg.wait_for_function("() => document.querySelector('.take canvas.wave').dataset.markerSec")
    assert abs(float(pg.locator(".take canvas.wave").get_attribute("data-marker-sec")) - m1) < 0.01
    assert pg.inner_text(".take .fit") == fit1
    assert not pg.errors, pg.errors


def test_tempo_fit_to_original_persists(page):
    pg = page
    record(pg, 2.0)                                      # довше за оригінал (0.8 с) → темп > 1
    pg.locator("[data-tempo-toggle]").first.click()
    pg.locator("[data-tempo-fit]").first.click()
    pg.wait_for_selector(".take .tempo-t")
    label = pg.inner_text(".take .tempo-t")
    assert label.startswith("×") and 1.0 < float(label[1:]) <= 1.3, label
    pg.reload()
    pg.wait_for_selector(".take .tempo-t")
    assert pg.inner_text(".take .tempo-t") == label
    assert not pg.errors, pg.errors


def test_game_preview_button_and_processing_toggles(page):
    pg = page
    record(pg, 1.2)
    with pg.expect_response(lambda r: "/api/preview" in r.url and r.status == 200):
        pg.locator("[data-preview]").first.click()
    pg.wait_for_function("() => typeof __studio.playing !== 'undefined' && (__studio.playing === null || __studio.playing.id.startsWith('preview:'))")
    pg.click("#tabProc")
    pg.click("label:has(#optDenoise)")                            # налаштування — на сервері, а не лише в localStorage
    pg.wait_for_function("async () => (await (await fetch('/api/settings')).json()).denoise === true")
    pg.reload()
    pg.wait_for_selector(".cue.on")
    assert pg.is_checked("#optDenoise")
    pg.click("#tabProc")                                          # після перезавантаження відкрита вкладка «Репліки»
    pg.click("label:has(#optLoudness)")
    pg.wait_for_function("async () => (await (await fetch('/api/settings')).json()).loudness === false")
    assert not pg.errors, pg.errors


def test_clipping_indicator_and_badge(page):
    pg = page
    assert pg.locator("#clipFlag").count() == 1 and pg.locator("#clipFlag").is_hidden()
    pg.evaluate("__studio.Rec.t0 = 123.5; __studio.clipCheck(new Float32Array([0.2, -0.5]))")          # без перевантаження
    assert pg.locator("#clipFlag").is_hidden() and "clip" not in pg.get_attribute("#meter", "class")
    pg.evaluate("__studio.clipCheck(new Float32Array([0.2, -0.99]))")
    assert pg.locator("#clipFlag").is_visible() and "clip" in pg.get_attribute("#meter", "class")
    pg.wait_for_function("() => !document.querySelector('#meter').classList.contains('clip')", timeout=3000)   # спалах згасає
    assert pg.locator("#clipFlag").is_visible()                                       # індикатор лишається до кінця дубля
    pg.evaluate("__studio.Rec.t0 = 999; __studio.clipCheck(new Float32Array([0.1]))")                  # новий дубль → скинуто
    assert pg.locator("#clipFlag").is_hidden()
    row = pg.evaluate("__studio.takeRow(__studio.cur(), {file: 'x.take1.wav', n: 1, clipped: true, exists: true, dur: 1}, false)")
    assert 'class="badge-clip"' in row and "10–15 см" in row
    assert "badge-clip" not in pg.evaluate("__studio.takeRow(__studio.cur(), {file: 'y.take1.wav', n: 2, clipped: false, exists: true, dur: 1}, false)")


def test_install_modal(page, tmp_path, monkeypatch):
    import install_voices as iv
    from conftest import synth
    game, root = tmp_path / "game", tmp_path / "repo"
    (game / "Mods/m/grunt").mkdir(parents=True)
    (game / "Mods/m/grunt/g.mdx").write_bytes(b"M")
    (game / "Units/orc/peon").mkdir(parents=True)
    (game / "Units/human/footman").mkdir(parents=True)
    os.symlink("../../Mods/m/grunt", game / "Units/orc/grunt")
    for rel in ("orc/peon/peonyes1", "orc/peon/peonwhat1", "orc/grunt/gruntyes1", "human/footman/footmanyes1"):
        synth(root / f"game-files/Units/{rel}.wav")
    monkeypatch.setattr(iv, "GAME", game)
    monkeypatch.setattr(iv, "ROOT", root)
    pg = page
    pg.click("#installBtn")
    pg.wait_for_selector("details.inst-race")
    assert pg.locator("details.inst-race[open]").count() == 0                         # усе згорнуто
    orc = pg.locator('details.inst-race[data-key="orc"]')
    assert "Орда" in orc.inner_text() and "3 з 3 обрано" in orc.locator("> summary").inner_text()
    assert "потребує перетворення теки" in orc.text_content()
    orc.locator("> summary b").click()                                                  # розгорнути / згорнути
    assert orc.evaluate("d => d.open") is True
    orc.locator("> summary b").click()
    assert orc.evaluate("d => d.open") is False
    orc.locator("> summary b").click()
    grunt = pg.locator('details.inst-unit[data-key="orc/grunt"]')
    grunt.locator("> summary input[data-g]").uncheck()                                 # зняти персонажа цілком
    assert "2 з 3 обрано" in orc.locator("> summary").inner_text()
    assert orc.locator("> summary input[data-g]").evaluate("e => e.indeterminate") is True
    pg.evaluate("document.activeElement.blur()")
    pg.keyboard.press("Space")                                                       # у вікні Пробіл не пише
    assert not pg.locator("#recBtn.on").count()
    pg.click("#installGo")
    pg.wait_for_selector("#toast >> text=Встановлено файлів: 3")
    assert (game / "Units/orc/grunt").is_symlink()                                   # не обрано → симлінк лишився
    landed = sorted(p.relative_to(game).as_posix() for p in (game / "Units").rglob("*.wav"))
    assert landed == ["Units/human/footman/footmanyes1.wav", "Units/orc/peon/peonwhat1.wav", "Units/orc/peon/peonyes1.wav"]

    pg.click("#installBtn")                                                           # прибрати лише Альянс
    pg.click("#installMode button[data-mode=uninstall]")
    pg.wait_for_selector('details.inst-race[data-key="orc"]')
    assert pg.locator("details.inst-race").count() == 2
    pg.locator('details.inst-race[data-key="orc"] > summary input[data-g]').uncheck()
    pg.click("#installGo")
    pg.wait_for_selector("#toast >> text=Прибрано з гри файлів: 1")
    assert not (game / "Units/human/footman/footmanyes1.wav").exists() and (game / "Units/orc/peon/peonyes1.wav").exists()
    assert pg.locator("#installModal").is_hidden()


def test_community_voices_flow(page, tmp_path, monkeypatch):
    """«Голоси спільноти»: публікація зі згодою → інший автор для юніта у вікні встановлення → гра отримує його файл."""
    import wave

    import install_voices as iv
    from conftest import synth

    import voices

    def pcm(p):
        with wave.open(str(p), "rb") as w:
            return w.readframes(w.getnframes())

    game = tmp_path / "game"
    (game / "Units").mkdir(parents=True)
    monkeypatch.setattr(iv, "GAME", game)
    monkeypatch.setattr(iv, "ROOT", TMP_ROOT)
    rels = ["Units/orc/peon/peonyes1.wav", "Units/orc/peon/peonwhat1.wav"]
    for r in rels:
        synth(TMP_ROOT / "game-files" / r, freq=300)
    bob_pcm = {r: pcm(TMP_ROOT / "game-files" / r) for r in rels}
    voices.publish("bob", "bob", TMP_ROOT, consent=True)                  # «чужий» голос
    for r in rels:
        synth(TMP_ROOT / "game-files" / r, freq=440)                     # мій локальний
    mine = {r: pcm(TMP_ROOT / "game-files" / r) for r in rels}
    pg = page

    pg.click("#installMenuBtn")
    pg.click("#voicesBtn")
    pg.wait_for_selector(".v-row")
    assert pg.locator(".v-row").count() == 2 and "bob" in pg.inner_text("#voicesBody")
    pg.fill("#vNick", "alice")
    pg.click("#vPublish")                                                # без згоди — відмова
    assert not (TMP_ROOT / "voices/alice").exists()
    pg.check("#vConsent")
    pg.click("#vPublish")
    pg.wait_for_selector(".v-result pre")
    assert "git push -u origin voices/alice" in pg.inner_text(".v-result pre")
    assert (TMP_ROOT / "voices/alice/units/orc/peon/peonyes1.flac").is_file()
    assert voices.get_nickname(TMP_ROOT) == "alice"
    with pg.expect_response("**/api/voices/choice"):
        pg.check(".v-row[data-id=bob] [data-von]")                       # bob — серед пріоритетних
    with pg.expect_response("**/api/voices/choice"):
        pg.click(".v-row[data-id=bob] [data-vup]")                       # і вище
    assert "bob" in voices.load_choice(TMP_ROOT)["default"]
    pg.keyboard.press("Escape")
    assert pg.locator("#voicesModal").is_hidden()

    voices.save_choice(TMP_ROOT, {"default": ["local"]})                 # тест: типово — власні
    pg.click("#installBtn")
    pg.wait_for_selector('details.inst-race[data-key="orc"]')
    pg.locator('details.inst-race[data-key="orc"] > summary b').click()
    unit = pg.locator('details.inst-unit[data-key="orc/peon"]')
    assert unit.locator("select[data-vu]").input_value() == ""
    with pg.expect_response("**/api/voices/choice"):
        unit.locator("select[data-vu]").select_option("bob")             # чий голос для юніта
    pg.wait_for_selector("details.inst-unit")
    assert voices.load_choice(TMP_ROOT)["unit"] == {"orc/peon": "bob"}
    unit = pg.locator('details.inst-unit[data-key="orc/peon"]')
    assert unit.evaluate("d => d.open") is False and pg.locator('details.inst-race[data-key="orc"]').evaluate("d => d.open")   # стан дерева збережено
    unit.locator("> summary b").click()
    assert unit.locator("button[data-play]").first.get_attribute("data-a") == "bob"          # звідки файл
    assert unit.locator("select[data-vl]").count() == 2                                       # є вибір для кожного рядка
    unit.locator("button[data-play]").first.click()                       # ▶ без помилок (404 ловить перехоплювач)
    pg.wait_for_timeout(300)
    pg.click("#installGo")
    pg.wait_for_selector("#toast >> text=Встановлено файлів: 2")
    for r in rels:
        assert pcm(game / r) == bob_pcm[r] != mine[r]
    assert not pg.errors


def test_keep_original_flow(page):
    pg = page
    with pg.expect_response(lambda r: "/audio/ref-en/" in r.url):
        pg.click("#optLang [data-lang='en']")
    pg.click("#keepOrig")
    pg.wait_for_selector(".approved-banner.orig")
    assert "Залишено оригінал (EN)" in pg.inner_text(".approved-banner.orig")
    assert "ориг. EN" in pg.inner_text(".cue.on")
    assert GAME.exists() and (TMP_ROOT / "game-files/.originals.json").exists()
    pg.reload()
    pg.wait_for_selector(".cue.on")
    pg.locator(".cue", has_text="ориг. EN").click()      # після перезавантаження відкривається перша незроблена репліка
    pg.wait_for_selector(".approved-banner.orig")
    pg.click("#clearOrig")
    pg.wait_for_selector(".approved-banner.orig", state="detached")
    assert not GAME.exists()
    pg.keyboard.press("KeyO")                            # гаряча клавіша
    pg.wait_for_selector(".approved-banner.orig")
    pg.click("#clearOrig")
    pg.wait_for_selector(".approved-banner.orig", state="detached")
    record(pg)                                           # звичайний вибір дубля працює
    pg.locator(".take", has_text="Дубль 1").locator("[data-approve]").click()
    pg.wait_for_selector(".badge-game")
    pg.click("#keepOrig")                                # оригінал замінює дубль
    pg.wait_for_selector(".approved-banner.orig")
    assert pg.locator(".badge-game").count() == 0


def test_ai_variants_section(page):
    """ШІ-варіанти: секція, ▶, A/B «оригінал → ШІ» і «мій дубль ↔ ШІ», «Взяти в дублі» → дубль із позначкою «ШІ»."""
    from conftest import synth
    from studio import ai
    d = TMP_ROOT / "audio/ai/units-orc/peon"
    for k in (1, 2, 3):
        w = synth(d / f"peonyes1.ai{k}.wav", 0.6 + 0.1 * k, 300 + 20 * k)
        ai.write_sidecar(w, {"ai": True, "engine": "fish-s2-pro", "model": "m", "seed": k, "temperature": 0.7,
                             "style": "[cheerful]" if k > 1 else None, "ref_takes": [], "text": "Зроблю.",
                             "cer": 0.0, "similarity": 0.92, "dur": 0.6 + 0.1 * k, "created": "2026-11-22T10:00:00"})
    pg = page
    pg.reload()
    pg.wait_for_selector(".cue.on")
    # власних дублів немає → позначка в списку реплік, секція з 3 рядками й кнопка A/B неактивна
    assert pg.inner_text(".cue.on .ai-mark") == "ШІ 3"
    pg.wait_for_selector("#aiSection")
    assert pg.locator("#aiSection .ai-take").count() == 3
    assert pg.locator("#aiSection .badge-ai").count() == 3 and "fish-s2-pro" in pg.inner_text("#aiSection")
    assert "92%" in pg.inner_text("#aiSection") and "CER 0%" in pg.inner_text("#aiSection")
    assert pg.locator("#aiSection [data-ai-ab-own]").first.is_disabled()
    pg.wait_for_function("""() => { const c = document.querySelector('canvas[data-wave="ai:peonyes1.ai1.wav"]');
        if (!c || !c.width) return false; const d = c.getContext('2d').getImageData(0,0,c.width,c.height).data;
        for (let i = 3; i < d.length; i += 4) if (d[i]) return true; return false; }""", timeout=8000)

    # ▶ грає саме цей варіант
    pg.locator("#aiSection [data-ai-row='peonyes1.ai2.wav'] .play").click()
    pg.wait_for_function("() => __studio.playing && __studio.playing.id === 'ai:peonyes1.ai2.wav'", timeout=5000)
    pg.keyboard.press("1")                               # клавіша = варіант 1
    pg.wait_for_function("() => __studio.playing && __studio.playing.id === 'ai:peonyes1.ai1.wav'", timeout=5000)

    # «Оригінал → ШІ»: спершу оригінал, потім варіант
    pg.evaluate_handle("() => { const s = []; const t = setInterval(() => { if (__studio.playing && s[s.length-1] !== __studio.playing.id) s.push(__studio.playing.id); }, 20); window.__seen = s; window.__t = t; return s; }")
    pg.locator("#aiSection [data-ai-ab-ref='peonyes1.ai3.wav']").click()
    pg.wait_for_function("() => window.__seen.includes('ai:peonyes1.ai3.wav')", timeout=8000)
    assert pg.evaluate("() => window.__seen.slice(window.__seen.indexOf('ref'))") == ["ref", "ai:peonyes1.ai3.wav"]

    # власний дубль → «Мій дубль ↔ ШІ» стає активною і грає власний, потім ШІ
    record(pg)
    pg.wait_for_selector("#aiSection")
    own_btn = pg.locator("#aiSection [data-ai-ab-own='peonyes1.ai2.wav']")
    assert own_btn.is_enabled() and pg.locator(".cue.on .ai-mark").count() == 0     # власний дубль є → позначки в списку немає
    pg.evaluate("() => { window.__seen.length = 0; }")
    own_btn.click()
    pg.wait_for_function("() => window.__seen.includes('ai:peonyes1.ai2.wav')", timeout=8000)
    assert pg.evaluate("() => window.__seen.slice(window.__seen.indexOf('take:peonyes1.take1.wav'))") == ["take:peonyes1.take1.wav", "ai:peonyes1.ai2.wav"]
    pg.evaluate("() => clearInterval(window.__t)")

    # «Взяти в дублі»: новий дубль 2 із позначкою «ШІ» у звичайному списку; власний дубль 1 без неї
    pg.locator("#aiSection [data-ai-adopt='peonyes1.ai2.wav']").click()
    pg.wait_for_selector(".takes:not(#aiSection .takes) .badge-ai")
    row = pg.locator(".take:not(.ai-take)", has_text="Дубль 2")
    assert row.locator(".badge-ai").count() == 1
    assert pg.locator(".take:not(.ai-take)", has_text="Дубль 1").locator(".badge-ai").count() == 0
    assert pg.locator("#aiSection [data-ai-row='peonyes1.ai2.wav'] [data-ai-adopt]").is_disabled()
    row.locator("[data-approve]").click()                # як будь-який дубль: «Обрати для гри»
    pg.wait_for_selector(".take:not(.ai-take) .badge-game")
    assert GAME.exists()

    # «Сховати» прибирає варіант зі списку
    pg.locator("#aiSection [data-ai-discard='peonyes1.ai3.wav']").click()
    pg.wait_for_function("() => document.querySelectorAll('#aiSection .ai-take').length === 2")
    assert not pg.errors, pg.errors


def test_studio_without_lines_says_what_to_do_and_wakes_up(page):
    """Чиста установка: реплік із гри ще немає. Раніше сторінка мовчки лишалася на «Завантаження…»."""
    page.route("**/api/catalogs", lambda r: r.fulfill(json=[]))
    page.reload()
    page.wait_for_selector("#main:has-text('Підготувати й відкрити студію')")
    assert "Завантаження" not in page.inner_text("body")
    page.unroute("**/api/catalogs")
    page.wait_for_selector(".cue")                          # репліки з'явилися — сторінка ожила сама


def test_cues_without_original_text_show_ua_once(page):
    """У гравця текстів оригіналу немає: у списку лише українська репліка, без пояснення в кожному рядку."""
    cues = page.inner_text("#cues")
    assert "тексту оригіналу немає" not in page.inner_text(".cue:has(.solo)") and "Гей!" in cues
    assert page.evaluate("""() => { const t = document.querySelector('.unit-btn-text').getBoundingClientRect(),
        b = document.querySelector('#unitBtn').getBoundingClientRect(); return t.right <= b.right; }""")
