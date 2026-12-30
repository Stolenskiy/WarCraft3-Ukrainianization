"""Drift test for the module maps: `tools/README.md` and `tools/aistudio/README.md`.

- every `tools/*.py|mjs|sh` and every module of other `tools/` subpackages (not `studio/`, `aistudio/`) is named in `tools/README.md`;
- every `tools/aistudio/**/*.py` except `__init__.py` is named in `tools/aistudio/README.md`;
- every backticked repo path (`tools/…`, `tests/…`, `docs/…`) in both maps exists (globs are allowed).

Fast: reads text only, never imports the tools.
"""
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TOOLS_README = REPO / "tools/README.md"
AISTUDIO_README = REPO / "tools/aistudio/README.md"
PATH_RE = re.compile(r"`((?:tools|tests|docs)/[^`\s→«»<>]*)`")
GLOB_CHARS = set("*?[")


def _ignored(f: Path) -> bool:
    """Gitignored local checkouts (e.g. tools/fish-speech/) are not part of the repo map."""
    rel = f.relative_to(REPO).as_posix()
    return any(rel.startswith(d) for d in _ignored_dirs())


def _ignored_dirs() -> list[str]:
    gi = REPO / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    return [ln.strip().lstrip("/") for ln in lines if ln.strip().startswith(("tools/", "/tools/")) and ln.strip().endswith("/")]


def test_tools_readme_names_every_script():
    text = TOOLS_README.read_text(encoding="utf-8")
    own_maps = {"studio", "aistudio"}  # packages with their own README map
    files = sorted(f for f in [*REPO.glob("tools/*.py"), *REPO.glob("tools/*.mjs"), *REPO.glob("tools/*.sh"),
                               *(f for f in REPO.glob("tools/*/**/*.py") if f.relative_to(REPO / "tools").parts[0] not in own_maps
                                 and "__pycache__" not in f.parts and f.name != "__init__.py")]
                   if not _ignored(f))
    missing = [f"tools/{f.relative_to(REPO / 'tools').as_posix()}" for f in files if not re.search(
        rf"(?<![\w.-]){re.escape(f.name)}(?![\w])", text)]
    assert not missing, (
        "tools/README.md: add a table row for each of these files (purpose, entry point, tests); "
        f"every tools/*.py|mjs|sh and every module of other tools/ subpackages (not studio/, aistudio/) must be in the map: {missing}")


def test_aistudio_readme_names_every_module():
    text = AISTUDIO_README.read_text(encoding="utf-8")
    root = REPO / "tools/aistudio"
    files = sorted(p for p in root.rglob("*.py") if p.name != "__init__.py")
    missing = [p.relative_to(root).as_posix() for p in files if p.relative_to(root).as_posix() not in text]
    assert not missing, (
        "tools/aistudio/README.md: add these modules to the Modules table (role, flow); "
        f"every tools/aistudio/**/*.py except __init__.py must be named by its path under tools/aistudio/: {missing}")


@pytest.mark.parametrize("readme", [TOOLS_README, AISTUDIO_README], ids=["tools", "aistudio"])
def test_map_paths_exist(readme):
    text = readme.read_text(encoding="utf-8")
    rel_readme = readme.relative_to(REPO).as_posix()
    bad = []
    for path in sorted(set(PATH_RE.findall(text))):
        if any(ch in path for ch in GLOB_CHARS):
            ok = bool(list(REPO.glob(path)))
        else:
            ok = (REPO / path).exists()
        if not ok:
            bad.append(path)
    assert not bad, (
        f"{rel_readme}: fix or remove these backticked paths that do not exist in the repo "
        f"(or add the missing file): {bad}")
