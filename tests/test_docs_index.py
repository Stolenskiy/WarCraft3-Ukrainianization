"""Drift of docs/README.md: every docs/**/*.md is indexed there, and every path it mentions exists."""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOCS = REPO / "docs"
INDEX = DOCS / "README.md"

BACKTICK = re.compile(r"`([^`\n]+)`")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
PATH_PREFIXES = ("docs/", "tools/", "tests/", "data/", "voices/", ".github/", ".claude/", ".githooks/")


def index_text() -> str:
    return INDEX.read_text(encoding="utf-8")


def exists(path: str) -> bool:
    """Repo-relative path exists; a `*` glob (e.g. `docs/install/*.md`) matches at least one path."""
    if "*" in path:
        return any(REPO.glob(path))
    return (REPO / path).exists()


def test_every_doc_is_indexed():
    text = index_text()
    missing = []
    for doc in sorted(DOCS.rglob("*.md")):
        rel = doc.relative_to(REPO).as_posix()
        if doc == INDEX or (doc.parent.name == "status" and doc.name != "README.md"):
            continue  # per-branch notes in docs/status/ are transient (folded into STATUS.md at merge)
        if rel not in text and doc.relative_to(DOCS).as_posix() not in text:  # repo-relative or docs-relative link
            missing.append(rel)
    assert not missing, (
        "docs/README.md does not list: " + ", ".join(missing)
        + " — add a row (link + one-line purpose + status) under the right section of docs/README.md"
    )


def test_backticked_paths_exist():
    bad = []
    for token in BACKTICK.findall(index_text()):
        token = token.strip()
        if not (token.startswith(PATH_PREFIXES) or token == "Makefile"):
            continue
        if not exists(token):
            bad.append(token)
    assert not bad, (
        "docs/README.md backticks paths that do not exist: " + ", ".join(sorted(set(bad)))
        + " — fix the path or remove it from the row in docs/README.md"
    )


def test_linked_paths_exist():
    bad = []
    for target in LINK.findall(index_text()):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        rel = target.split("#", 1)[0]
        if rel and not (DOCS / rel).exists():
            bad.append(target)
    assert not bad, (
        "docs/README.md links to files that do not exist (links are relative to docs/): "
        + ", ".join(sorted(set(bad)))
        + " — fix the link in docs/README.md or restore the file"
    )
