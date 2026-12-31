"""tools/install_all.py: одна команда для гравця (setup і install підмінено, у гру й систему нічого не пишемо)."""
from argparse import Namespace

import install_all as ia
import pytest


@pytest.fixture
def env(tmp_path, monkeypatch):
    game, log = tmp_path / "game", []
    (game / "Data").mkdir(parents=True)
    monkeypatch.setattr(ia.gameconf, "describe", lambda: {"valid": True, "path": str(game)})
    monkeypatch.setattr(ia.shutil, "which", lambda c: f"/x/{c}")
    monkeypatch.setattr(ia, "choose_voices", lambda root: ["local", "a"])
    monkeypatch.setattr(ia.doctor, "allow_local_files", lambda: None)
    monkeypatch.setattr(ia, "allow_local_files", lambda: log.append("local-files") or True)

    def go(yes=True, setup_rc=0, plan_rc=0):
        return ia.main(Namespace(game=None, yes=yes), lambda a: log.append(("setup", a.runtime)) or setup_rc,
                       lambda a: log.append((a.parts, a.full, a.apply, len(a.ref))) or plan_rc)
    return go, log, game


def test_everything_in_order_with_campaigns_and_pinned_version(env):
    go, log, _ = env
    assert go() == 0
    assert log == [("setup", True), ("text,voice", True, False, 40), ("text,voice", True, True, 40), "local-files"]


@pytest.mark.parametrize("answer", ["", "н", "no"])
def test_no_confirmation_no_writes(env, monkeypatch, answer):
    go, log, _ = env
    monkeypatch.setattr("builtins.input", lambda *_: answer)
    assert go(yes=False) == 1 and log == [("setup", True), ("text,voice", True, False, 40)]


def test_confirmation_and_closed_stdin(env, monkeypatch):
    go, log, _ = env
    monkeypatch.setattr("builtins.input", lambda *_: "Так")
    assert go(yes=False) == 0 and "local-files" in log
    monkeypatch.setattr("builtins.input", lambda *_: (_ for _ in ()).throw(EOFError()))
    assert go(yes=False) == 1


def test_failures_stop_before_the_game(env):
    go, log, game = env
    assert go(setup_rc=1) == 1 and log == [("setup", True)]
    log.clear()
    assert go(plan_rc=1) == 1 and log[-1][2] is False
    log.clear()
    (game / "_retail_").mkdir()
    assert go() == 1 and not log


def test_without_ffmpeg_text_only(env, monkeypatch, capsys):
    go, log, _ = env
    monkeypatch.setattr(ia.shutil, "which", lambda c: None)
    assert go() == 0 and log[1][0] == "text" and "ffmpeg" in capsys.readouterr().out


def test_fresh_clone_enables_all_voice_packs_but_keeps_a_saved_choice(tmp_path, monkeypatch):
    monkeypatch.setattr(ia.voices, "authors", lambda root: ["ivan", "olena"])
    assert ia.choose_voices(tmp_path) == ["local", "ivan", "olena"]
    ia.voices.save_choice(tmp_path, {"default": ["olena"]})
    assert ia.choose_voices(tmp_path) == ["olena"]


def test_game_not_found(monkeypatch, capsys):
    monkeypatch.setattr(ia.gameconf, "describe", lambda: {"valid": False, "path": "/none"})
    assert ia.main(Namespace(game=None, yes=True), None, None) == 1 and "--game" in capsys.readouterr().out
