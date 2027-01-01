"""Хід і скасування підготовки перекладу: на час завдання підміняємо функції textpack (сам textpack не змінюємо).

  announce        — скільки всього мегабайтів;
  http_download   — мегабайти в Job, скасування між порціями, перевірка довжини;
  casc_extract    — файли гри читаються в тимчасову теку й переносяться цілими теками: textpack вважає наявну теку
                    готовою, тож обірване читання інакше лишило б неповний кеш назавжди;
  build_map       — лічильник зібраних місій.
Підміна діє лише для потоку завдання: студія в цьому ж процесі користується справжніми функціями.

Обірване завантаження: textpack.fetch пише в `<варіант>.part` і переносить теку в кеш лише цілою, а файли звіряє
(git sha1). Гіршого за зайве місце на диску не буває; `.part` прибирає drop_partial().
"""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import campaign131
import campaign_translations
import install_voices as iv
import textpack

from .errors import LauncherError
from .jobs import Job

CHUNK, TIMEOUT, MB = 1 << 18, 30, 1_000_000
BUILD_ROOM = 4                                            # завантажене + карти з гри + зібране


def drop_partial(commit: str, full: bool) -> None:
    shutil.rmtree(textpack.cache_root() / "textpack" / commit / f"{'full' if full else 'light'}.part", ignore_errors=True)


def _graft(src: Path, dst: Path) -> None:
    """Перенести дерево: відсутню теку — одним перейменуванням, у наявну — вміст."""
    if src.is_dir() and dst.is_dir():
        for child in src.iterdir():
            _graft(child, dst / child.name)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dst)


def _announcer(job: Job) -> Callable:
    def announce(total_bytes: int) -> None:
        full = iv.shortage(textpack.cache_root(), BUILD_ROOM * total_bytes)
        if full:
            raise LauncherError(full[:1].upper() + full[1:])
        job.step("Завантажую переклад", total=max(1, round(total_bytes / MB)), unit="MB")
    return announce


def _downloader(job: Job) -> Callable:
    got = 0

    def download(url: str, dest: Path) -> tuple[str, int]:
        nonlocal got
        job.check()
        dest.parent.mkdir(parents=True, exist_ok=True)
        h, n = hashlib.sha256(), 0
        req = urllib.request.Request(url, headers={"User-Agent": textpack.UA})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r, open(dest, "wb") as f:
            size = int(r.headers.get("Content-Length") or 0)
            while chunk := r.read1(CHUNK):
                job.check()
                f.write(chunk)
                h.update(chunk)
                n += len(chunk)
                job.done = (got + n) // MB
        if size and n != size:
            raise ConnectionError(f"отримано {n} із {size} байтів")
        got += n                                      # лише цілі файли: повтор обірваного не рахується двічі
        return h.hexdigest(), n
    return download


def _extractor(job: Job, real: Callable) -> Callable:
    def extract(game: Path, filt: str, out: Path) -> list[Path]:
        job.step("Читаю файли гри")
        tmp = out.with_name(out.name + ".casc-part")
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            real(game, filt, tmp)
            job.check()
            if tmp.is_dir():
                _graft(tmp, out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return sorted(p for p in out.rglob("*") if p.is_file()) if out.is_dir() else []
    return extract


def _map_builder(job: Job, real: Callable) -> Callable:
    def build(en: Path, ua: Path, out: Path, *a, **k):
        if job.unit != "files":
            maps = [p for p in ua.parents[1].glob("*/*.w3?") if p.name.lower() not in campaign_translations.CREDITS_MAPS]
            job.step("Збираю українські місії", total=len(maps), unit="files")
        res = real(en, ua, out, *a, **k)
        job.tick()
        return res
    return build


@contextmanager
def hooked(job: Job) -> Iterator[None]:
    me = threading.get_ident()
    spots = [(textpack, "announce", _announcer(job)),
             (textpack, "http_download", _downloader(job)),
             (textpack, "casc_extract", _extractor(job, textpack.casc_extract)),
             (campaign131, "build_map", _map_builder(job, campaign131.build_map))]
    old = [(mod, name, getattr(mod, name)) for mod, name, _ in spots]

    def only_mine(new: Callable, real: Callable) -> Callable:
        return lambda *a, **k: (new if threading.get_ident() == me else real)(*a, **k)

    for (mod, name, new), (_, _, real) in zip(spots, old, strict=True):
        setattr(mod, name, only_mine(new, real))
    try:
        yield
    finally:
        for mod, name, real in old:
            setattr(mod, name, real)
