"""tools/skins.py і tools/skinpack.py на тимчасовій «грі»: імпорт чужих пакетів, встановлення, порядок, відкат, спільні теки з текстом
і озвучкою, збій посеред запису, зловмисні архіви."""
import hashlib
import importlib
import json
import os
import stat
import struct
import zipfile
import zlib
from pathlib import Path

import install_pack as ip
import install_voices as iv
import pytest
import skinpack
import skins
from studio import server as _studio_server  # noqa: F401  (імпорт до того, як інші тести змінять WC3UA_ROOT)

FOOT, PEON = "Units/Human/Footman/Footman.blp", "Units/Orc/Peon/peon.mdx"
GRUNT = "Units/orc/grunt"


def tree(d: Path) -> dict:
    """Знімок теки без Backups/: шлях → (тип, вміст або readlink)."""
    out = {}
    for p in sorted(d.rglob("*")):
        rel = p.relative_to(d).as_posix()
        if rel.split("/")[0] != "Backups":
            out[rel] = ("link", os.readlink(p)) if p.is_symlink() else ("dir", "") if p.is_dir() else ("file", p.read_bytes())
    return out


def put(base: Path, files: dict[str, bytes]) -> Path:
    for rel, data in files.items():
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_bytes(data)
    return base


def mkzip(path: Path, files: dict) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


@pytest.fixture
def world(tmp_path):
    """Корінь даних і «гра» як у репаку: лузові файли, симлінк-файл, симлінк-тека юніта, симлінк-тека з підтеками."""
    game, root = tmp_path / "game", tmp_path / "data home"
    put(game, {"Units/Human/Footman/Footman.blp": b"ORIG-FOOT", "Units/UnitData.slk": b"SLK", "Data/data.000": b"CASC",
               "Mods/M/Units/orc/grunt/grunt.mdx": b"MOD-GRUNT", "Mods/M/Units/orc/grunt/grunt.blp": b"MOD-BLP",
               "Mods/M/spells/undead/nova/nova.mdx": b"MOD-NOVA", "Mods/M/spells/undead/coil/coil.mdx": b"MOD-COIL",
               "Mods/M/Textures/garrison.blp": b"MOD-GARRISON"})
    for d in ("Units/orc", "Abilities/spells", "Textures"):
        (game / d).mkdir(parents=True, exist_ok=True)
    os.symlink(os.path.normpath("../../Mods/M/Units/orc/grunt"), game / GRUNT, target_is_directory=True)
    os.symlink(os.path.normpath("../../Mods/M/spells/undead"), game / "Abilities/spells/undead", target_is_directory=True)
    os.symlink(game / "Mods/M/Textures/garrison.blp", game / "Textures/garrison.blp")
    return root, game, tmp_path


def add(world, name: str, files: dict[str, bytes]) -> str:
    return skins.import_pack(world[0], put(world[2] / "src" / name, files))["id"]


# ---------------------------------------------------------------- імпорт
def test_import_messy_zip_finds_root_metadata_and_lists_skipped(world):
    root, _, tmp = world
    png = b"\x89PNG\r\n\x1a\n123"
    p = skins.import_pack(root, mkzip(tmp / "Pack.zip", {
        "Pack v2/Units/Human/Footman/Footman.blp": b"1" * 2048, "Pack v2/textures/a.DDS": b"2", "Pack v2/UNITS/human/x.mdx": b"3",
        "Pack v2/skin.json": json.dumps({"title": "Лицарі\u202e\n <b>", "author": 5, "description": "опис"}), "Pack v2/preview.png": png,
        "Pack v2/readme.txt": b"hi", "Pack v2/Units/UnitData.slk": b"no", "Pack v2/Units/Human/f.png": png, "loose.blp": b"?",
        "Pack v2/PathTextures/4x4.tga": b"no", "__MACOSX/Pack v2/Units/._Footman.blp": b"junk"}))
    d = root / "skins" / p["id"]
    assert (p["title"], p["author"], p["description"]) == ("Лицарі <b>", "", "опис")
    assert p["files"] == 3 and p["has_models"] and p["preview"] == "preview.png" and (d / "preview.png").read_bytes() == png
    got = {r.lower(): f.read_bytes() for r, f in skinpack.pack_files(root, p["id"]).items()}
    assert got == {"units/human/footman/footman.blp": b"1" * 2048, "textures/a.dds": b"2", "units/human/x.mdx": b"3"}
    assert len([x for x in os.listdir(d) if x.lower() == "units"]) == 1                     # регістр тек зведено до одного
    why = {s["rel"]: s["reason"] for s in p["skipped"]}
    assert set(why) == {"Pack v2/readme.txt", "Pack v2/Units/UnitData.slk", "Pack v2/Units/Human/f.png", "loose.blp",
                        "Pack v2/PathTextures/4x4.tga"}
    assert ".blp" in why["Pack v2/Units/Human/f.png"]
    assert skins.packs(root) == [p]                                                       # перелік після імпорту той самий


def test_import_modular_pack_paths_start_after_payload(world):
    """Набір моделей Reforged із репаку: назви модулів Buildings і Environment збігаються з теками гри."""
    root, _, tmp = world
    p = skins.import_pack(root, put(tmp / "Reforged Models", {
        "Modules/Buildings/Payload/Buildings/human/farm/farm.mdx": b"1", "Modules/Buildings/Payload/Units/x.blp": b"2",
        "Modules/Environment/Payload/Doodads/tree.mdx": b"3", "Modules/Environment/Payload/TerrainArt/CliffTypes.slk": b"slk",
        "Modules/Shared/Payload/Textures/s.blp": b"4", "Modules/Buildings/Category.json": b"{}"}))
    assert set(skinpack.pack_files(root, p["id"])) == {"Buildings/human/farm/farm.mdx", "Units/x.blp", "Doodads/tree.mdx", "Textures/s.blp"}
    assert {s["rel"].rsplit("/", 1)[-1] for s in p["skipped"]} == {"CliffTypes.slk", "Category.json"}


def test_import_variants_w3mod_folder_named_units_and_default_title(world):
    root, _, tmp = world
    p = skins.import_pack(root, mkzip(tmp / "Мій скін.zip", {
        "war3.w3mod/units/a.blp": b"1", "war3.w3mod/_hd.w3mod/units/b.blp": b"hd", "Синій/Units/c.blp": b"blue", "Синій/Units/d.blp": b"blue",
        "Червоний/Units/c.blp": b"red", "Червоний/Units/e.blp": b"red"}))
    assert p["title"] == "Мій скін" and p["files"] == 3
    got = {r.lower(): f.read_bytes() for r, f in skinpack.pack_files(root, p["id"]).items()}
    assert got == {"units/a.blp": b"1", "units/c.blp": b"blue", "units/d.blp": b"blue"}      # варіанти не змішуються
    assert {s["rel"] for s in p["skipped"]} == {"war3.w3mod/_hd.w3mod/units/b.blp", "Червоний/Units/c.blp", "Червоний/Units/e.blp"}
    q = skins.import_pack(root, put(tmp / "x/Units", {"Human/Footman/F.blp": b"1"}))          # обрали саму теку Units
    assert list(skinpack.pack_files(root, q["id"])) == ["Units/Human/Footman/F.blp"] and q["id"] == "units"
    assert skins.import_pack(root, tmp / "x/Units")["id"] == "units-2"


@pytest.mark.parametrize("enc", ["utf-8", "cp866", "cp1251"])
def test_import_zip_name_encodings(world, enc):
    name = "Моделі та скіни/Units/a.txt" if enc != "cp866" else "Модели и скины/Units/a.txt"
    raw = name.encode(enc)
    z = mkzip(world[2] / "e.zip", {"Units/a.blp": b"1", "#" * len(raw): b"2"})
    z.write_bytes(z.read_bytes().replace(b"#" * len(raw), raw))
    assert [s["rel"] for s in skins.import_pack(world[0], z)["skipped"]] == [name]


BAD = ["../../Units/evil.blp", "/Units/evil.blp", "C:\\Units\\evil.blp", "C:Units/evil.blp", "Units\\..\\..\\evil.blp", "Units/../../../evil.blp",
       "Units/CON.blp", "Units/aux/evil.blp", "Units/nul .blp", "Units/evil.blp:ads.blp", "Units/dot./evil.blp", "Units/sp /evil.blp",
       "Units/a\x01.blp", "Units/" + "x" * 250 + ".blp", "Units/Scripts/evil.blp", "Maps/evil.blp", "Mods/evil.blp", "Data/evil.blp",
       "Backups/ua-skins/originals/evil.blp", "Units/x.slk", "Units/HumanUnitFunc.txt", "Scripts/common.j", "Units/good.blp",
       "Units/UnitData.slk/evil.blp"]


def test_malicious_zip_writes_only_safe_files_inside_pack(world):
    root, game, tmp = world
    z = tmp / "evil.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Units/Good.blp", b"ok")
        for n in BAD:
            f.writestr(n, b"evil")
        link = zipfile.ZipInfo("Units/link.blp")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        f.writestr(link, "/etc/passwd")
        dlink = zipfile.ZipInfo("Units/dir")                       # посилання-тека, а далі файл «крізь» неї
        dlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        f.writestr(dlink, str(game))
        f.writestr("Units/dir/through.blp", b"ok2")
        f.writestr("Units/Good.blp/child.blp", b"file as dir")
    before = {k: v for k, v in tree(tmp).items() if not k.startswith("data home")}
    p = skins.import_pack(root, z)
    d = root / "skins" / p["id"]
    assert {r for r, v in tree(d).items() if v[0] != "dir"} == {"Units/Good.blp", "Units/dir/through.blp", "skin.json"}
    assert {k: v for k, v in tree(tmp).items() if not k.startswith("data home")} == before
    assert {x.name for x in (root / "skins").iterdir()} == {p["id"]} and len(p["skipped"]) == len(BAD) + 3


def test_archive_bombs_password_and_broken_zip_leave_nothing(world, monkeypatch):
    root, _, tmp = world
    monkeypatch.setattr(skinpack, "MAX_BYTES", 1000)
    monkeypatch.setattr(skinpack, "MAX_FILES", 5)
    bomb = mkzip(tmp / "bomb.zip", {"Units/a.blp": b"0" * 600, "Units/b.blp": b"0" * 600})
    many = mkzip(tmp / "many.zip", {f"Units/{i}.blp": b"" for i in range(6)})
    liar = mkzip(tmp / "liar.zip", {"Units/a.blp": b"0" * 5000})                         # каталог бреше про розмір
    liar.write_bytes(liar.read_bytes().replace(struct.pack("<I", 5000), struct.pack("<I", 10)))
    broken = mkzip(tmp / "broken.zip", {"Units/a.blp": os.urandom(500)})
    broken.write_bytes(broken.read_bytes()[:60] + b"XXXX" + broken.read_bytes()[64:])
    locked = mkzip(tmp / "locked.zip", {"Units/a.blp": b"1"})
    b = bytearray(locked.read_bytes())
    b[b.index(b"PK\x01\x02") + 8] |= 1
    locked.write_bytes(b)
    for z, text in ((bomb, "завеликий"), (many, "забагато"), (liar, "liar.zip"), (broken, "broken.zip"), (locked, "паролем")):
        with pytest.raises(skins.SkinError, match=text):
            skins.import_pack(root, z)
        assert not (root / "skins").exists() or not list((root / "skins").iterdir()), z
    with pytest.raises(skins.SkinError, match="забагато"):
        skins.import_pack(root, put(tmp / "dir", {f"Units/{i}.blp": b"" for i in range(6)}))


@pytest.mark.parametrize("name,data,text", [
    ("a.mpq", b"MPQ\x1a", "MPQ Editor"), ("map.w3x", b"HM3W", "MPQ Editor"), ("fake.zip", b"Rar!\x1a\x07", "RAR"),
    ("a.7z", b"7z\xbc\xaf", "Розпакуйте"), ("a.zip", b"hello", "справний архів"), ("setup.exe", b"MZ", "потрібна тека")])
def test_import_other_archives_explains_what_to_do(world, name, data, text):
    (world[2] / name).write_bytes(data)
    with pytest.raises(skins.SkinError, match=text):
        skins.import_pack(world[0], world[2] / name)


@pytest.mark.parametrize("files,text", [
    ({"readme.txt": b"1"}, "немає текстур"), ({"x/war3.mpq": b"1"}, "MPQ Editor"), ({"x/in.rar": b"1"}, "ще один архів"),
    ({"Footman.blp": b"1"}, "невідомо, куди"), ({"Units/a.png": b"1"}, "звичайні картинки")])
def test_import_without_usable_files(world, files, text):
    for src in (mkzip(world[2] / "n.zip", files), put(world[2] / "n", files)):
        with pytest.raises(skins.SkinError, match=text):
            skins.import_pack(world[0], src)
    with pytest.raises(skins.SkinError, match="не знайдено"):
        skins.import_pack(world[0], world[2] / "nope")


def test_folder_symlinks_are_not_followed(world):
    root, game, tmp = world
    src = put(tmp / "s", {"Units/a.blp": b"1"})
    os.symlink(game / FOOT, src / "Units/b.blp")
    os.symlink(game / "Units", src / "Textures", target_is_directory=True)
    p = skins.import_pack(root, src)
    assert p["files"] == 1 and {s["rel"] for s in p["skipped"]} == {"Units/b.blp", "Textures"}


def test_remove_pack_frees_disk_conflicts_and_bad_ids(world):
    root = world[0]
    a, b, c = add(world, "a", {FOOT: b"A", PEON: b"A"}), add(world, "b", {FOOT.lower(): b"B"}), add(world, "c", {"UI/c.tga": b"C"})
    assert skins.conflicts(root, [a, b, c]) == {a: [{"with": b, "files": 1}], b: [{"with": a, "files": 1}], c: []}
    skins.remove_pack(root, a)
    assert [p["id"] for p in skins.packs(root)] == [b, c]
    assert sorted(x.name for x in (root / "skins").iterdir()) == [b, c]
    for bad in ("../src", ".tmp-1", "", a):
        with pytest.raises(skins.SkinError, match="немає такого"):
            skins.remove_pack(root, bad)
    assert skins.packs(world[2] / "empty") == []


# ---------------------------------------------------------------- гра
def test_full_cycle_returns_game_byte_identical(world):
    root, game, _ = world
    before = tree(game)
    a = add(world, "a", {FOOT.lower(): b"A", PEON: b"A", f"{GRUNT}/grunt.mdx": b"A", "Textures/garrison.blp": b"A"})
    b = add(world, "b", {FOOT: b"B", f"{GRUNT}/new.blp": b"B", "Abilities/Spells/Undead/Nova/nova.mdx": b"B",
                         "Abilities/Spells/Undead/new/deep/x.blp": b"B"})
    c = add(world, "c", {FOOT: b"C", "Textures/garrison.blp": b"C"})
    pl = skins.plan(root, game, [a, b])
    assert tree(game) == before and not (game / "Backups").exists()                         # план нічого не пише
    assert {f["rel"]: (f["pack"], f["status"]) for f in pl["files"]}[FOOT] == (b, "update")
    assert [m["rel"] for m in pl["materialize"]] == ["Abilities/spells/undead", "Abilities/spells/undead/nova", GRUNT]
    steps = []
    r = skins.apply(root, game, [a, b], lambda n, total: steps.append((n, total)))
    assert r == {"installed": 7, "removed": 0, "unchanged": 0, "skipped": []} and steps[-1] == (7, 7)
    assert (game / FOOT).read_bytes() == b"B" and (game / "Textures/garrison.blp").read_bytes() == b"A"
    assert (game / "Abilities/spells/undead/coil/coil.mdx").read_bytes() == b"MOD-COIL"    # сусіди видно й далі
    assert skins.installed(game) == {"packs": [a, b], "files": 7}

    def frozen():
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in (game / "Backups").rglob("*") if p.is_file()}
    snap, backups = tree(game), frozen()
    assert skins.apply(root, game, [a, b]) == {"installed": 0, "removed": 0, "unchanged": 7, "skipped": []}
    assert tree(game) == snap and frozen() == backups                                       # вдруге не змінює нічого
    assert skins.apply(root, game, [b, a])["installed"] == 1 and (game / FOOT).read_bytes() == b"A"      # інший порядок
    assert skins.apply(root, game, [a, c])["removed"] == 3                                  # b вимкнено
    assert (game / FOOT).read_bytes() == b"C" and (game / "Abilities/spells/undead").is_symlink()
    assert not (game / GRUNT / "new.blp").exists() and (game / "Textures/garrison.blp").read_bytes() == b"C"
    assert {k: v for k, v in tree(game).items() if k.startswith(("Mods", "Data"))} == \
           {k: v for k, v in before.items() if k.startswith(("Mods", "Data"))}
    assert skins.uninstall(game) == {"removed": 1, "restored": 3, "kept": []}
    assert tree(game) == before and skins.installed(game) == {"packs": [], "files": 0}
    assert skins.uninstall(game) == {"removed": 0, "restored": 0, "kept": []} and tree(game) == before
    skins.apply(root, game, [a, b, c])
    skins.apply(root, game, [])                                                             # [] — те саме, що відкат
    assert tree(game) == before
    assert "INSTALLED" in (game / "Backups/ua-skins/CHANGE-LOG.txt").read_text(encoding="utf-8")


def test_player_changed_file_is_kept(world):
    root, game, _ = world
    a, b = add(world, "a", {FOOT: b"A", PEON: b"A"}), add(world, "b", {FOOT: b"B"})
    skins.apply(root, game, [a])
    (game / FOOT).write_bytes(b"MINE")
    next(game.rglob("peon.mdx")).unlink()                 # тека гри — «orc», а не «Orc»: на Linux це інший шлях
    r = skins.apply(root, game, [a, b])
    assert r["skipped"] == [{"rel": FOOT, "pack": b, "reason": skins.CHANGED}] and r["installed"] == 1      # стертий файл повернуто
    r = skins.uninstall(game)
    assert [k["rel"] for k in r["kept"]] == [FOOT] and (game / FOOT).read_bytes() == b"MINE"
    assert (game / "Backups/ua-skins/originals" / FOOT).read_bytes() == b"ORIG-FOOT"
    skins.apply(root, game, [b])                                                            # тепер це файл гравця: бекап і назад
    skins.uninstall(game)
    assert (game / FOOT).read_bytes() == b"MINE"
    assert any(p.read_bytes() == b"ORIG-FOOT" for p in (game / "Backups/ua-skins/originals-old").rglob("*") if p.is_file())


def test_lost_backup_keeps_skin_and_says_so(world):
    root, game, _ = world
    skins.apply(root, game, [add(world, "a", {FOOT: b"A"})])
    (game / "Backups/ua-skins/originals" / FOOT).unlink()
    assert "резервна копія" in skins.uninstall(game)["kept"][0]["reason"] and (game / FOOT).read_bytes() == b"A"


def test_same_content_as_game_is_not_touched(world):
    root, game, _ = world
    before = tree(game)
    a = add(world, "a", {FOOT: b"ORIG-FOOT", f"{GRUNT}/grunt.mdx": b"MOD-GRUNT"})
    assert skins.apply(root, game, [a])["unchanged"] == 2 and tree(game) == before and skins.installed(game) == {"packs": [a], "files": 0}


def test_only_the_pinned_cliff_table_is_allowed(world, monkeypatch):
    """ADR 0008: єдиний .slk, який можна ставити, — таблиця скель із відомим вмістом; підробка з тією ж назвою не проходить."""
    root, game, tmp = world
    good, rel = b"ID;PWXL;N;E cliffs", "TerrainArt/CliffTypes.slk"
    monkeypatch.setitem(skinpack.CLIFFS, rel.lower(), (len(good), zlib.crc32(good), hashlib.sha256(good).hexdigest()))
    before = tree(game)
    a = skins.import_pack(root, mkzip(tmp / "a.zip", {rel: good, "TerrainArt/x.blp": b"1", "Units/UnitData.slk": good}))
    assert a["files"] == 2 and [s["rel"] for s in a["skipped"]] == ["Units/UnitData.slk"]
    skins.apply(root, game, [a["id"]])
    assert (game / rel).read_bytes() == good and (game / "Units/UnitData.slk").read_bytes() == b"SLK"
    skins.uninstall(game)
    assert tree(game) == before
    evil = bytes(len(good))                                       # той самий розмір, інший вміст
    b = skins.import_pack(root, mkzip(tmp / "b.zip", {rel: evil, "TerrainArt/x.blp": b"1"}))
    assert b["files"] == 1 and b["skipped"][0]["rel"] == rel
    put(root / "skins" / a["id"], {rel: evil})                    # підмінили вже після імпорту
    skins.apply(root, game, [a["id"]])
    assert not (game / rel).exists()


def test_forbidden_and_owned_files_never_written(world):
    root, game, _ = world
    a = add(world, "a", {FOOT: b"A", "UI/x.blp": b"A"})
    d = root / "skins" / a
    put(d, {"Units/UnitData.slk": b"EVIL", "Units/HumanUnitFunc.txt": b"EVIL", "Maps/m.w3x": b"EVIL", "Mods/x.blp": b"EVIL",
            "Data/x.blp": b"EVIL", "Scripts/common.j": b"EVIL", "PathTextures/x.tga": b"EVIL"})          # підклали в готовий пакет
    ip._save(game, {"files": {"UI/X.blp": {"sha256": "0", "backup": False}}, "materialized": {}})
    before = tree(game)
    r = skins.apply(root, game, [a])
    assert r["installed"] == 1 and [(s["rel"], "текст" in s["reason"]) for s in r["skipped"]] == [("UI/x.blp", True)]
    assert {k for k, v in tree(game).items() if v != before.get(k)} == {FOOT}


def _fail_at(monkeypatch, n: int, ex: BaseException):
    real, seen = ip._put, []

    def flaky(src, t):
        if "originals" not in t.parts:
            seen.append(t)
            if len(seen) == n:
                raise ex
        return real(src, t)
    monkeypatch.setattr(ip, "_put", flaky)


@pytest.mark.parametrize("n", range(1, 6))
@pytest.mark.parametrize("ex", [PermissionError("файл зайнятий"), KeyboardInterrupt()])
def test_error_midway_rolls_back_whole_run(world, monkeypatch, n, ex):
    root, game, _ = world
    a = add(world, "a", {FOOT: b"A", PEON: b"A", f"{GRUNT}/grunt.blp": b"A"})
    b = add(world, "b", {FOOT: b"B", f"{GRUNT}/grunt.mdx": b"B", "Abilities/spells/undead/nova/nova.mdx": b"B", "Textures/garrison.blp": b"B",
                         "Units/New/n.blp": b"B"})
    clean = tree(game)
    with monkeypatch.context() as m:
        _fail_at(m, min(n, 3), ex)
        with pytest.raises(skins.SkinError if isinstance(ex, OSError) else KeyboardInterrupt):
            skins.apply(root, game, [a])                                                    # з чистої гри
    assert tree(game) == clean and not (game / "Backups/ua-skins/manifest.json").exists()
    skins.apply(root, game, [a])
    before, man = tree(game), (game / "Backups/ua-skins/manifest.json").read_text(encoding="utf-8")
    with monkeypatch.context() as m:
        _fail_at(m, n, ex)
        with pytest.raises(skins.SkinError if isinstance(ex, OSError) else KeyboardInterrupt):
            skins.apply(root, game, [b])                                                    # поверх іншого пакета
    assert tree(game) == before and json.loads((game / "Backups/ua-skins/manifest.json").read_text(encoding="utf-8")) == json.loads(man)
    skins.apply(root, game, [b])
    skins.uninstall(game)
    assert tree(game) == clean


CALLS = ("replace", "rename", "symlink", "unlink", "rmdir", "mkdir")


def _flaky(real, n: list[int], stop: int, killed: bool):
    def call(*args, **kw):
        n[0] += 1
        if n[0] == stop or (killed and n[0] > stop):
            raise PermissionError("обрив")
        return real(*args, **kw)
    return call


@pytest.mark.parametrize("killed", [False, True], ids=["помилка", "вбито"])
def test_interrupted_at_every_disk_operation(world, monkeypatch, killed):
    """Обрив на кожній дисковій операції переходу «пакет a → пакет b». Помилка: гра як до запуску. Вбитий процес (далі не вдається
    вже нічого, зокрема відкат): наступний запуск або ставить b, або повертає гру точно як була."""
    root, game, _ = world
    a = add(world, "a", {FOOT: b"A", PEON: b"A", f"{GRUNT}/grunt.blp": b"A", "Textures/garrison.blp": b"A"})
    b = add(world, "b", {FOOT: b"B", "Units/UnitUI.blp": b"B", "Abilities/spells/undead/nova/nova.mdx": b"B", "Textures/garrison.blp": b"B",
                         "Units/New/n.blp": b"B"})
    clean = tree(game)
    skins.apply(root, game, [a])
    with_a = tree(game)
    skins.apply(root, game, [b])
    with_b = tree(game)
    skins.apply(root, game, [a])
    for stop in range(1, 1000):
        n = [0]
        with monkeypatch.context() as m:
            m.setattr(iv, "LOCK_WAITS", ())                       # інакше у Windows кожен обрив чекає ~13 с
            for name in CALLS:
                m.setattr(os, name, _flaky(getattr(os, name), n, stop, killed))
            try:
                skins.apply(root, game, [b])
            except skins.SkinError:
                pass
        if n[0] < stop:
            break                                                                           # операції скінчились — обриву не було
        if not killed and skins.installed(game)["packs"] == [a]:
            assert tree(game) == with_a, stop
        if stop % 2:
            assert skins.apply(root, game, [b])["skipped"] == [], stop
            assert tree(game) == with_b, stop
        assert skins.uninstall(game)["kept"] == [], stop
        assert tree(game) == clean, stop
        skins.apply(root, game, [a])
        assert tree(game) == with_a, stop
    assert stop > 30


def test_missing_game_pack_and_broken_manifest(world):
    root, game, tmp = world
    for call in (lambda: skins.apply(root, game, ["nope"]), lambda: skins.plan(root, tmp / "nogame", []), lambda: skins.installed(tmp / "nogame")):
        with pytest.raises(skins.SkinError):
            call()
    put(game, {"Backups/ua-skins/manifest.json": b"{oops"})
    with pytest.raises(skins.SkinError, match="manifest.json"):
        skins.installed(game)


# ---------------------------------------------------------------- разом із текстом і озвучкою (справжні інсталятори)
ORDERS = ["tvs", "tsv", "vts", "vst", "stv", "svt"]


@pytest.mark.parametrize("off", ORDERS)
@pytest.mark.parametrize("on", ORDERS)
def test_uninstall_in_any_order_with_real_text_and_voice(world, on, off):
    importlib.reload(iv)                                                                    # інші тести перезавантажують модуль
    root, game, tmp = world
    clean = tree(game)
    wav, txt = tmp / "w.wav", tmp / "t.txt"
    wav.write_bytes(b"RIFF")
    txt.write_bytes(b"text")
    a = add(world, "a", {f"{GRUNT}/grunt.mdx": b"A", "Abilities/spells/undead/nova/nova.mdx": b"A"})
    install = {"s": lambda: skins.apply(root, game, [a]),
               "v": lambda: iv.apply(game, root, sources={f"{GRUNT}/gruntyes1.wav": wav}),
               "t": lambda: ip.apply_text(game, {f"{GRUNT}/note.txt": txt}, {})}
    remove = {"s": lambda: skins.uninstall(game), "v": lambda: iv.uninstall(game), "t": lambda: ip.uninstall_text(game)}
    for k in on:
        install[k]()
    assert [(game / GRUNT / n).read_bytes() for n in ("grunt.mdx", "gruntyes1.wav", "note.txt")] == [b"A", b"RIFF", b"text"]
    for k in off:
        remove[k]()
    assert tree(game) == clean


def test_no_room_on_disk_changes_nothing(world, monkeypatch):
    root, game, tmp = world
    a, before = add(world, "a", {FOOT: b"A"}), tree(game)
    monkeypatch.setattr(iv, "SPARE", 10**18)
    with pytest.raises(skins.SkinError, match="бракує місця"):
        skins.apply(root, game, [a])
    with pytest.raises(skins.SkinError, match="бракує місця"):
        add(world, "b", {FOOT: b"B"})
    assert tree(game) == before and [p["id"] for p in skins.packs(root)] == [a]
    monkeypatch.setattr(iv.shutil, "disk_usage", lambda p: (_ for _ in ()).throw(OSError("x")))      # невідомо — не заважаємо
    assert skins.apply(root, game, [a])["installed"] == 1


def test_import_reports_bytes_and_stops_when_asked(world):
    seen, src = [], put(world[2] / "src/p", {FOOT: b"A" * 5, PEON: b"B" * 7})
    skins.import_pack(world[0], src, lambda *a: seen.append(a))
    assert seen[0] == (0, 12) and seen[-1] == (12, 12)

    def stop(done, total):
        if done:
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        skins.import_pack(world[0], src, stop)
    assert len(list((world[0] / "skins").iterdir())) == 1
