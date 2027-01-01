# PyInstaller: тека (не один файл — швидший старт, менше хибних спрацювань антивірусів). Запускає build.py, не вручну.
# ruff: noqa
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, SPECPATH)
import build

cfg = json.loads(Path(os.environ["WC3UA_BUILD_CONFIG"]).read_text(encoding="utf-8"))
stage = Path(cfg["stage"])
mac, win = sys.platform == "darwin", sys.platform.startswith("win")
icon = os.path.join(SPECPATH, "icon", "icon.icns" if mac else "icon.ico")
exe_name = "ffmpeg.exe" if win else "ffmpeg"

a = Analysis(
    [os.path.join(SPECPATH, "entry.py")],
    pathex=[cfg["neutral"]],                 # раніше за stdlib: _sysconfigdata без шляхів збирача (build.neutral_sysconfig)
    binaries=[(os.path.join(cfg["ffmpeg"], exe_name), "bin")],
    hiddenimports=cfg["modules"],
    excludes=[m for m in ("tkinter", "test", "idlelib", "lib2to3", "pip", "setuptools", "wheel", "pkg_resources", "PyInstaller")
              if m not in cfg["modules"]],
)
a.datas = [d for d in a.datas if not d[0].endswith((".jar", ".pdb"))]      # pywebview/clr_loader: Android і налагоджувальні символи
sources = [src for _, src, _ in (*a.pure, *a.binaries, *a.datas) if src]
Path(cfg["notices"]).write_text(build.notices(sources, Path(cfg["ffmpeg"])), encoding="utf-8")
a.datas += [("THIRD-PARTY-NOTICES.txt", cfg["notices"], "DATA")]
# сирці проєкту — дані з розкладкою репозиторію: пошук ресурсів через __file__ у tools/ працює без змін
a.datas += [(p.relative_to(stage).as_posix().replace("/", os.sep), str(p), "DATA") for p in sorted(stage.rglob("*")) if p.is_file()]

version_info = None
if win:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
                                                     VSVersionInfo)
    nums = tuple(([int(x) for x in cfg["numeric"].split(".")] + [0] * 4)[:4])
    version_info = VSVersionInfo(ffi=FixedFileInfo(filevers=nums, prodvers=nums), kids=[
        StringFileInfo([StringTable("042204B0", [StringStruct("FileDescription", "WC3UA: українська локалізація Warcraft III"),
                                                 StringStruct("ProductName", cfg["name"]), StringStruct("FileVersion", cfg["version"]),
                                                 StringStruct("ProductVersion", cfg["version"]),
                                                 StringStruct("OriginalFilename", cfg["name"] + ".exe")])]),
        VarFileInfo([VarStruct("Translation", [0x0422, 1200])])])

exe = EXE(PYZ(a.pure), a.scripts, [("X utf8", None, "OPTION")], exclude_binaries=True, name=cfg["name"], console=False, upx=False,
          icon=icon, version=version_info)
coll = COLLECT(exe, a.binaries, a.datas, name=cfg["name"], upx=False)
if mac:
    BUNDLE(coll, name=cfg["name"] + ".app", icon=icon, bundle_identifier=cfg["bundle_id"], version=cfg["numeric"], info_plist={
        "CFBundleDisplayName": cfg["name"], "CFBundleVersion": cfg["numeric"], "CFBundleGetInfoString": cfg["version"],
        "CFBundleDevelopmentRegion": "uk", "LSMinimumSystemVersion": cfg["macos_min"], "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.utilities",
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True}})      # вікно показує http://127.0.0.1
