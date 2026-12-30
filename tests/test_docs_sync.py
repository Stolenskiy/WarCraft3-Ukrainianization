"""Дрейф документації: маршрути сервера ↔ docstring і README студії, AGENTS.md ↔ Makefile і файли, ліміти розміру."""
import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SERVER = REPO / "tools/studio/server.py"
AGENTS = (REPO / "AGENTS.md").read_text(encoding="utf-8")
PATH_RE = re.compile(r"`((?:docs|tools|tests|\.github|\.claude|\.githooks)/[^`\s→«»<>]*)`")


def server_routes() -> set[str]:
    """Усі маршрути з реєстру: `@route("GET", "/api/…")` у tools/studio/routes/*.py (шаблон обрізається до першого «<»)."""
    routes: set[str] = set()
    for f in sorted((REPO / "tools/studio/routes").glob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "route" and len(n.args) == 2
                    and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str)):
                path = n.args[1].value.split("<")[0].rstrip("/")
                if re.fullmatch(r"/(api|audio)/[\w/-]+|/audio", path):
                    routes.add(path)
    return routes


def test_routes_are_found():
    r = server_routes()
    assert {"/api/take", "/api/approve", "/api/catalogs", "/api/install/plan", "/api/group", "/audio/voice"} <= r


@pytest.mark.parametrize("where", ["docstring", "readme"])
def test_every_route_documented(where):
    tree = ast.parse(SERVER.read_text(encoding="utf-8"))
    text = ast.get_docstring(tree, clean=False) if where == "docstring" else (REPO / "tools/studio/README.md").read_text(encoding="utf-8")
    missing = sorted(r for r in server_routes() if r not in text)
    assert not missing, f"маршрути без опису ({where}): {missing} — додайте в docstring server.py і tools/studio/README.md"


def makefile_targets() -> set[str]:
    return set(re.findall(r"^([a-z][\w-]*):", (REPO / "Makefile").read_text(encoding="utf-8"), re.M))


def test_agents_make_targets_exist():
    used = set(re.findall(r"`make ([a-z][\w-]*)", AGENTS))
    assert {"verify", "check", "doctor", "setup-dev"} <= used
    assert not used - makefile_targets(), f"AGENTS.md згадує неіснуючі цілі: {sorted(used - makefile_targets())}"


def test_agents_paths_exist():
    paths = set(PATH_RE.findall(AGENTS))
    assert len(paths) >= 12
    bad = sorted(p for p in paths if not (REPO / p).exists() and not list(REPO.glob(p)))
    assert not bad, f"AGENTS.md посилається на неіснуючі шляхи: {bad}"


def test_claude_md_imports_agents():
    assert (REPO / "CLAUDE.md").read_text(encoding="utf-8").lstrip().startswith("@AGENTS.md")


def test_skills_point_to_existing_docs_and_stay_thin():
    for sk in sorted((REPO / ".claude/skills").glob("*/SKILL.md")):
        text = sk.read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 40, f"{sk}: скіл має бути ≤ 40 рядків"
        assert re.search(r"^description: Use (when|before)", text, re.M), f"{sk}: опис має починатися з «Use when/before»"
        for p in re.findall(r"`(docs/[^`\s]+\.md)`", text):
            assert (REPO / p).exists(), f"{sk}: немає {p}"


@pytest.mark.parametrize(("path", "limit"), [("AGENTS.md", 80), ("docs/STATUS.md", 40)])
def test_size_budgets(path, limit):
    assert len((REPO / path).read_text(encoding="utf-8").splitlines()) <= limit


def test_every_adr_has_contract_entry():
    """Each ADR in docs/decisions/ has a row in docs/contracts.md (agreement -> test, or an explicit manual check)."""
    doc = (REPO / "docs/contracts.md").read_text(encoding="utf-8")
    adrs = sorted((REPO / "docs/decisions").glob("0*.md"))
    assert adrs
    missing = [a.name for a in adrs if not re.search(rf"^\|\s*{re.escape(a.stem[:4])}\s*\|", doc, re.M)]
    assert not missing, f"ADRs without a contracts.md row: {missing}"


def test_adrs_are_short():
    adrs = sorted((REPO / "docs/decisions").glob("0*.md"))
    assert len(adrs) >= 5
    for a in adrs:
        assert len(a.read_text(encoding="utf-8").splitlines()) <= 25, a.name


def test_studio_files_stay_small():
    """Агентна готовність: жоден файл студії (py/js/css) не більший за 300 рядків — типова зміна читає ≲ 200."""
    studio = REPO / "tools/studio"
    files = [*studio.rglob("*.py"), *(studio / "web").rglob("*.js"), *(studio / "web").rglob("*.css")]
    big = sorted(f"{f.relative_to(REPO)}: {len(f.read_text(encoding='utf-8').splitlines())}" for f in files
                 if len(f.read_text(encoding="utf-8").splitlines()) > 300)
    assert len(files) > 25 and not big, f"файли > 300 рядків: {big}"


def test_every_web_module_is_loaded():
    """Кожен web/js/*.js досяжний із main.js (ланцюжком імпортів) — інакше мертвий код."""
    js = REPO / "tools/studio/web/js"
    seen, todo = set(), ["main"]
    while todo:
        m = todo.pop()
        if m not in seen:
            seen.add(m)
            todo += re.findall(r'(?:from|import) "\./([\w-]+)\.js"', (js / f"{m}.js").read_text(encoding="utf-8"))
    assert {p.stem for p in js.glob("*.js")} <= seen


def studio_module_map() -> set[str]:
    """Paths (relative to tools/studio) named in the first column of the README «Modules» table; a bare `x.css` → `web/css/x.css`."""
    readme = (REPO / "tools/studio/README.md").read_text(encoding="utf-8")
    section = readme.split("\n## Modules", 1)[1].split("\n## ", 1)[0]
    listed: set[str] = set()
    for row in re.findall(r"^\|([^|\n]+)\|", section, re.M):
        for name in re.findall(r"`([^`]+)`", row):
            listed.add(name if "/" in name or not name.endswith(".css") else f"web/css/{name}")
    return listed


def test_every_studio_file_is_in_module_map():
    """Every studio source file (Python, UI JS/CSS, web/index.html) has a row in the README module map, and every row exists."""
    studio = REPO / "tools/studio"
    files = sorted([*studio.rglob("*.py"), *(studio / "web").rglob("*.js"), *(studio / "web").rglob("*.css"),
                    studio / "web/index.html"])
    required = {f.relative_to(studio).as_posix() for f in files}
    listed = studio_module_map()
    missing, stale = sorted(required - listed), sorted(p for p in listed if not (studio / p).is_file())
    assert not missing, (
        f"studio files missing from the module map (tools/studio/README.md «Modules»): {missing} — "
        "add a row (`path relative to tools/studio` | purpose) to the module map table")
    assert not stale, f"module map rows for files that no longer exist: {stale} — remove or rename them in tools/studio/README.md"
