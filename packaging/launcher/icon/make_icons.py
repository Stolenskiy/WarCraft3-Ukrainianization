#!/usr/bin/env python3
"""icon.svg → icon.icns + icon.ico (результат у git; запускати лише після зміни малюнка, macOS + Google Chrome).

  .venv/bin/python -I packaging/launcher/icon/make_icons.py
"""
from __future__ import annotations

import struct
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ICNS = {"16x16": 16, "16x16@2x": 32, "32x32": 32, "32x32@2x": 64, "128x128": 128, "128x128@2x": 256, "256x256": 256,
        "256x256@2x": 512, "512x512": 512, "512x512@2x": 1024}
ICO = (16, 24, 32, 48, 64, 128, 256)


def render(sizes: set[int]) -> dict[int, bytes]:
    svg = (HERE / "icon.svg").read_text(encoding="utf-8").split("?>", 1)[1]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page()
        out = {}
        for n in sorted(sizes):
            page.set_viewport_size({"width": n, "height": n})
            page.set_content(f"<style>*{{margin:0}}svg{{display:block;width:{n}px;height:{n}px}}</style>{svg}")
            out[n] = page.screenshot(omit_background=True)
        browser.close()
    return out


def ico(images: dict[int, bytes]) -> bytes:
    """Контейнер ICO з PNG усередині (Windows Vista+)."""
    head, body, offset = struct.pack("<HHH", 0, 1, len(ICO)), b"", 6 + 16 * len(ICO)
    for n in ICO:
        head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(images[n]), offset + len(body))
        body += images[n]
    return head + body


def main() -> None:
    images = render({*ICNS.values(), *ICO})
    (HERE / "icon.ico").write_bytes(ico(images))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "icon.iconset"
        folder.mkdir()
        for name, n in ICNS.items():
            (folder / f"icon_{name}.png").write_bytes(images[n])
        subprocess.run(["iconutil", "-c", "icns", "-o", str(HERE / "icon.icns"), str(folder)], check=True)


if __name__ == "__main__":
    main()
