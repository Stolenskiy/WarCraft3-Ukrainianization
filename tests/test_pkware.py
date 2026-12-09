"""PKWARE DCL (implode) explode у tools/wc3map.py: синтетичні потоки + читання MPQ-секторів.

Реальні карти з pkware-секторами в git не потрапляють (кеш gitignored), тож тести — на
синтетиці: міні-компресор implode у цьому файлі + рукописні байтові вектори, що фіксують
порядок бітів (LSB-first). Заодно перевіряється читання секторів MPQ: pkware-маска,
zlib-маска і НЕстиснутий останній сектор (без байта-маски) — саме на останньому читач
ламався до виправлення.
"""
import random
import struct
import zlib

import pytest
import wc3map

FLAG_EXISTS = wc3map.FLAG_EXISTS
FLAG_COMPRESSED = wc3map.FLAG_COMPRESSED
FLAG_SINGLE_UNIT = wc3map.FLAG_SINGLE_UNIT
SECTOR = 4096  # sector_bits = 3


# ---------------------------------------------------------------- міні-implode
class _BitWriter:
    def __init__(self):
        self.buf = bytearray()
        self.cur = 0
        self.n = 0

    def write(self, value, nbits):
        for i in range(nbits):
            self.cur |= ((value >> i) & 1) << self.n
            self.n += 1
            if self.n == 8:
                self.buf.append(self.cur)
                self.cur = self.n = 0

    def bytes(self):
        if self.n:
            self.buf.append(self.cur)
        return bytes(self.buf)


def _len_sym(length):
    """Символ коду довжини для копії length (2..519)."""
    v = length - 2
    for s in range(16):
        if wc3map._DCL_LEN_BASE[s] <= v < wc3map._DCL_LEN_BASE[s] + (1 << wc3map._DCL_EX_LEN_BITS[s]):
            return s
    raise ValueError(length)


def implode(data, dsize_bits=6):
    """Навчальний implode (CMP_BINARY): жадібний пошук найдовшого збігу у вікні словника."""
    w = _BitWriter()
    i = 0
    while i < len(data):
        best_len, best_dist = 0, 0
        for j in range(max(0, i - (64 << dsize_bits)), i):
            n = 0
            while n < 518 and i + n < len(data) and data[j + n] == data[i + n]:  # 519 = маркер кінця
                n += 1
            if n > best_len:
                best_len, best_dist = n, i - j
        if best_len >= 3:
            sym = _len_sym(best_len)
            w.write(1, 1)
            w.write(wc3map._DCL_LEN_CODE[sym], wc3map._DCL_LEN_BITS[sym])
            extra = best_len - 2 - wc3map._DCL_LEN_BASE[sym]
            if wc3map._DCL_EX_LEN_BITS[sym]:
                w.write(extra, wc3map._DCL_EX_LEN_BITS[sym])
            d = best_dist - 1
            if best_len == 2:
                w.write(wc3map._DCL_DIST_CODE[d >> 2], wc3map._DCL_DIST_BITS[d >> 2])
                w.write(d & 3, 2)
            else:
                w.write(wc3map._DCL_DIST_CODE[d >> dsize_bits], wc3map._DCL_DIST_BITS[d >> dsize_bits])
                w.write(d & ((1 << dsize_bits) - 1), dsize_bits)
            i += best_len
        else:
            w.write(0, 1)
            w.write(data[i], 8)
            i += 1
    w.write(1, 1)                                        # кінець потоку: sym 15 + extra 0xFF
    w.write(wc3map._DCL_LEN_CODE[15], wc3map._DCL_LEN_BITS[15])
    w.write(0xFF, 8)
    return bytes([0, dsize_bits]) + w.bytes()


def _pack(bits):
    """Запакувати біти в байти LSB-first (як читає їх pkware_explode)."""
    out = bytearray()
    cur = n = 0
    for b in bits:
        cur |= b << n
        n += 1
        if n == 8:
            out.append(cur)
            cur = n = 0
    if n:
        out.append(cur)
    return bytes(out)


def _lit(v):
    return [0] + [(v >> i) & 1 for i in range(8)]


_END = [1] + [0] * 7 + [1] * 8     # кінець потоку: flag 1, sym15 (код 0x00, 7 біт), extra 0xFF


def test_explode_hand_packed_vectors():
    # «abc»: три літерали + кінець потоку
    stream = _pack(_lit(0x61) + _lit(0x62) + _lit(0x63) + _END)
    assert wc3map.pkware_explode(b"\x00\x06" + stream) == b"abc"
    # «aaaa»: літерал 'a' + копія довжини 3 (sym1: код 0x03) з відстані 1 (pos0: код 0x03, 6 нульових біт)
    stream = _pack(_lit(0x61) + [1] + [1, 1] + [1, 1] + [0] * 6 + _END)
    assert wc3map.pkware_explode(b"\x00\x06" + stream) == b"aaaa"
    # «aaaaaa»: копія довжини 5 (sym3: код 0x06, 3 біти)
    stream = _pack(_lit(0x61) + [1] + [0, 1, 1] + [1, 1] + [0] * 6 + _END)
    assert wc3map.pkware_explode(b"\x00\x06" + stream) == b"aaaaaa"


def test_explode_roundtrip():
    rng = random.Random(20261209)
    chunks = []
    for _ in range(40):
        kind = rng.random()
        if kind < 0.3:
            chunks.append(bytes([rng.randrange(4) * 61]) * rng.randrange(1, 600))   # перекривні копії
        elif kind < 0.6:
            chunk = bytearray(rng.randrange(256) for _ in range(rng.randrange(1, 300)))
            chunks.append(bytes(chunk))
        else:
            base = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 50)))
            chunks.append(base * rng.randrange(1, 10))                              # словникові збіги
    data = b"".join(chunks)
    assert wc3map.pkware_explode(implode(data, 6)) == data
    assert wc3map.pkware_explode(implode(data[:2000], 4)) == data[:2000]            # словник 1 КБ
    assert wc3map.pkware_explode(implode(data[:2000], 5)) == data[:2000]            # словник 2 КБ


def test_explode_rejects_bad_streams():
    with pytest.raises(ValueError):                      # CMP_ASCII не підтримується
        wc3map.pkware_explode(b"\x01\x06" + implode(b"x")[2:])
    with pytest.raises(ValueError):                      # словник поза 4..6
        wc3map.pkware_explode(b"\x00\x03" + implode(b"x")[2:])
    with pytest.raises(ValueError):                      # обріаний потік
        wc3map.pkware_explode(b"\x00\x06\xc2")
    with pytest.raises(ValueError):                      # занадто короткий
        wc3map.pkware_explode(b"\x00\x06")


# ---------------------------------------------------------------- MPQ-сектори
def _mini_mpq(files):
    """Мінімальний MPQ v1: files = [(name, blob, csize, fsize, flags)]."""
    names = [n for n, *_ in files]
    hash_count = 16
    block_off = 0x20 + hash_count * 16
    data_off = block_off + len(names) * 16
    ht = [(0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)] * hash_count
    blocks, packed, cur = [], bytearray(), data_off
    for bi, (name, blob, csize, fsize, flags) in enumerate(files):
        blocks.append((cur, csize, fsize, flags))   # MPQ-заголовок на нульовому зсуві
        idx = wc3map.mpq_hash(name, wc3map.MPQ_HASH_TABLE_INDEX) & (hash_count - 1)
        while ht[idx][3] != 0xFFFFFFFF:
            idx = (idx + 1) % hash_count
        ht[idx] = (wc3map.mpq_hash(name, wc3map.MPQ_HASH_NAME_A),
                   wc3map.mpq_hash(name, wc3map.MPQ_HASH_NAME_B), 0, bi)
        packed += blob
        cur += len(blob)
    header = b"MPQ\x1a" + struct.pack("<IIHHIIII", 0x20, cur - data_off, 0, 3,
                                      0x20, block_off, hash_count, len(names))
    ht_raw = wc3map.encrypt(b"".join(struct.pack("<IIII", *e) for e in ht),
                            wc3map.mpq_hash("(hash table)", wc3map.MPQ_HASH_FILE_KEY))
    bt_raw = wc3map.encrypt(b"".join(struct.pack("<IIII", *e) for e in blocks),
                            wc3map.mpq_hash("(block table)", wc3map.MPQ_HASH_FILE_KEY))
    return header + ht_raw + bt_raw + bytes(packed)


def _sectored(payload):
    """Multi-sector blob: сектор 0 — pkware, сектор 1 — zlib, останній — НЕстиснутий."""
    c0 = b"\x08" + implode(payload[:SECTOR])
    c1 = b"\x02" + zlib.compress(payload[SECTOR:2 * SECTOR])   # стандартний zlib-потік, як у MPQ
    tail = payload[2 * SECTOR:]                          # короткий останній сектор, без байта-маски
    table = struct.pack("<4I", 16, 0, 0, 0)              # попередньо: розмір таблиці = (nsect+1)*4
    offs = (len(table), len(table) + len(c0), len(table) + len(c0) + len(c1),
            len(table) + len(c0) + len(c1) + len(tail))
    table = struct.pack("<4I", *offs)
    fsize = len(payload)
    blob = table + bytes(c0) + c1 + tail
    return blob, fsize, len(blob), FLAG_EXISTS | FLAG_COMPRESSED


def test_read_sectors_pkware_zlib_and_stored_tail(tmp_path):
    payload = bytes(range(256)) * 48 + b"The end of war3map.wts"          # 2 сектори + хвіст
    blob, fsize, csize, flags = _sectored(payload)
    p = tmp_path / "map.w3m"
    p.write_bytes(_mini_mpq([("war3map.wts", blob, csize, fsize, flags)]))
    arc = wc3map.MapArchive(p)
    assert arc.read_file("war3map.wts") == payload


def test_read_single_unit_compressed(tmp_path):
    payload = b"single unit payload" * 20
    raw = b"\x02" + zlib.compress(payload)               # стандартний zlib-потік з байтом-маскою
    p = tmp_path / "map.w3m"
    p.write_bytes(_mini_mpq([("war3map.wts", raw, len(raw), len(payload),
                              FLAG_EXISTS | FLAG_COMPRESSED | FLAG_SINGLE_UNIT)]))
    arc = wc3map.MapArchive(p)
    assert arc.read_file("war3map.wts") == payload
