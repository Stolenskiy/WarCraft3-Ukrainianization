"""tools/wc3map.py rebuild_map: перебудований архів має читати ГРА, а не лише наш MapArchive.

Регресія 2026-12-31: слот хеш-таблиці рахувався не з того хеша, а зашифровані (listfile)/(attributes)
переїжджали без перешифрування — 1.31.1 показувала порожнє вікно помилки, наш словниковий читач мовчав."""
import struct
import zlib

import pytest
import wc3map as w

FILES = {"war3map.j": b"function main takes nothing returns nothing\r\n" * 300,      # кілька секторів
         "war3map.w3i": bytes(range(256)) * 3, "war3map.w3e": b"W3E!" + b"\x07" * 9000,
         "war3map.wts": b"STRING 1\r\n{\r\nHello\r\n}\r\n", "war3mapMap.blp": b"BLP1abc",
         "_Locales\\deDE.w3mod\\war3map.wts": b"STRING 1\r\n{\r\nHallo\r\n}\r\n"}


def game_like(path, hash_count=32):
    """Архів у розкладці карт гри: файли, хеш-таблиця, таблиця блоків; (listfile)/(attributes) з FIX_KEY."""
    files = {**FILES, "(listfile)": "".join(n + "\r\n" for n in FILES).encode()}
    files["(attributes)"] = struct.pack("<II", 100, 1) + struct.pack(
        f"<{len(files) + 1}I", *[zlib.crc32(d) for d in files.values()], 0)
    body, blocks, ht = b"", [], [(0xFFFFFFFF,) * 4] * hash_count
    for i, (name, data) in enumerate(files.items()):
        off, flags, key = 0x20 + len(body), 0x80000200, None
        if name.startswith("("):
            flags = 0x80030200
            key = ((w.mpq_hash(name, 3) + off) & 0xFFFFFFFF) ^ len(data)
        raw = w.pack_sectors(data, 4096, key)
        blocks.append((off, len(raw), len(data), flags))
        body += raw
        slot = w.mpq_hash(name, 0) & (hash_count - 1)
        while ht[slot][3] != 0xFFFFFFFF:
            slot = (slot + 1) % hash_count
        ht[slot] = (w.mpq_hash(name, 1), w.mpq_hash(name, 2), 0, i)
    tables = [w.encrypt(b"".join(struct.pack("<IIII", *e) for e in t), w.mpq_hash(k, 3))
              for t, k in ((ht, "(hash table)"), (blocks, "(block table)"))]
    h = 0x20 + len(body)
    size = h + sum(map(len, tables))
    path.write_bytes(b"MPQ\x1a" + struct.pack("<IIHHIIII", 0x20, size, 0, 3, h, h + len(tables[0]), hash_count, len(blocks))
                     + body + b"".join(tables))
    return path


def rebuild(tmp_path, overrides):
    src = game_like(tmp_path / "src.w3m")
    out = tmp_path / "out.w3m"
    data, _ = w.rebuild_map(src, overrides)
    out.write_bytes(data)
    return w.MapArchive(src), w.MapArchive(out)


def test_encrypted_listfile_is_read(tmp_path):
    a = w.MapArchive(game_like(tmp_path / "a.w3m"))
    assert a.list_files() == list(FILES)


def test_rebuilt_files_are_found_the_way_the_game_looks_them_up(tmp_path):
    new = "STRING 1\r\n{\r\nПривіт\r\n}\r\n".encode() * 600                   # інший розмір → усі зсуви змінились
    src, out = rebuild(tmp_path, {"war3map.wts": new})
    for name in [*FILES, "(listfile)", "(attributes)"]:
        assert w.find_block(out, name) == w.find_block(src, name) is not None, name
    for name, data in FILES.items():
        assert out.read_file(name) == (new if name == "war3map.wts" else data), name
    assert out.list_files() == list(FILES)                                     # перешифровано під нову позицію
    assert [b[3] for b in out.block_table] == [b[3] for b in src.block_table]  # wts — сектори, не single unit


def test_rebuilt_attributes_carry_the_new_crc(tmp_path):
    src, out = rebuild(tmp_path, {"war3map.wts": b"new text"})
    crcs = [struct.unpack_from(f"<{len(a.block_table)}I", a.read_file("(attributes)"), 8) for a in (src, out)]
    i = w.find_block(out, "war3map.wts")
    assert crcs[1][i] == zlib.crc32(b"new text")
    assert [c for k, c in enumerate(crcs[1]) if k != i] == [c for k, c in enumerate(crcs[0]) if k != i]


def test_dropped_file_leaves_no_trace_and_keeps_the_rest_reachable(tmp_path):
    _, out = rebuild(tmp_path, {"war3map.w3e": None})
    assert w.find_block(out, "war3map.w3e") is None and "war3map.w3e" not in out.list_files()
    for name in set(FILES) - {"war3map.w3e"}:
        assert out.read_block(w.find_block(out, name), name) == FILES[name], name
    assert len(out.read_file("(attributes)")) == 8 + 4 * len(out.block_table)


def test_wrong_key_is_an_error_not_an_empty_file(tmp_path):
    a = w.MapArchive(game_like(tmp_path / "a.w3m"))
    with pytest.raises(ValueError, match="wrong key"):
        a.read_block(w.find_block(a, "(listfile)"), "інше ім'я")
