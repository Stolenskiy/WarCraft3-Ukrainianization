#!/usr/bin/env python3
"""Minimal MPQ v1 reader/writer for Warcraft III maps (campaign and melee).

Reads:  extract files by name from a .w3m/.w3x map (handles compressed,
encrypted (listfile), pkware/zlib decompression).
Writes: rebuild_map() re-packs a map in the layout of the originals (zlib
sectors, original hash-table slots, re-encrypted (listfile)/(attributes));
check the result with find_block(), which looks files up like the game.
build_map() makes simple synthetic archives (single units) for tests.

w3i helpers: parse/patch the map info file (name, author, description,
suggested players), following TRIGSTR references into war3map.wts.
"""
import struct
import zlib

# ---------------------------------------------------------------------------
# MPQ crypt table (standard)
# ---------------------------------------------------------------------------

def _make_crypt_table():
    table = [0] * 0x500
    seed = 0x00100001
    for i in range(0x100):
        idx = i
        for _ in range(5):
            seed = (seed * 125 + 3) % 0x2AAAAB
            t1 = (seed & 0xFFFF) << 0x10
            seed = (seed * 125 + 3) % 0x2AAAAB
            t2 = (seed & 0xFFFF)
            table[idx] = (t1 | t2)
            idx += 0x100
    return table

CRYPT_TABLE = _make_crypt_table()

MPQ_HASH_TABLE_INDEX = 0
MPQ_HASH_NAME_A = 1
MPQ_HASH_NAME_B = 2
MPQ_HASH_FILE_KEY = 3


def mpq_hash(name, hash_type):
    seed1, seed2 = 0x7FED7FED, 0xEEEEEEEE
    for ch in name.upper().encode("ascii", "replace"):
        ch = 0x20 if ch == 0x2F else ch  # '/' -> '\'
        seed1 = (CRYPT_TABLE[(hash_type << 8) + ch] ^ (seed1 + seed2)) & 0xFFFFFFFF
        seed2 = (ch + seed1 + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
    return seed1


def _crypt_words(data, key, decrypt_dir):
    """MPQ block crypt (StormLib-compatible). seed1 starts at the key.

    Both directions share the same keystream except that the seed2 update
    uses the plaintext word in encrypt mode and the decrypted word in
    decrypt mode.
    """
    n = len(data) // 4
    seed1, seed2 = key, 0xEEEEEEEE
    out = bytearray(len(data))
    for i in range(n):
        v = struct.unpack_from("<I", data, i * 4)[0]
        seed2 = (seed2 + CRYPT_TABLE[0x400 + (seed1 & 0xFF)]) & 0xFFFFFFFF
        ch = (v ^ ((seed1 + seed2) & 0xFFFFFFFF)) & 0xFFFFFFFF
        struct.pack_into("<I", out, i * 4, ch)
        seed1 = (((~seed1) << 0x15) + 0x11111111 | (seed1 >> 0x0B)) & 0xFFFFFFFF
        fb = (v if not decrypt_dir else ch)
        seed2 = (fb + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
    return bytes(out)


def decrypt(data, key):
    return _crypt_words(data, key, True)


def encrypt(data, key):
    return _crypt_words(data, key, False)


def _crypt_sector(data, key, decrypt_dir):
    """Sector crypt: whole 32-bit words only, a 1-3 byte tail stays plain."""
    n = len(data) & ~3
    return _crypt_words(data[:n], key & 0xFFFFFFFF, decrypt_dir) + data[n:]


def file_key(name, off, fsize, flags):
    """Encryption key of an archived file. With FIX_KEY it depends on the file's OFFSET in the
    archive, so an encrypted file cannot be moved without re-encrypting it."""
    key = mpq_hash(name.split("\\")[-1], MPQ_HASH_FILE_KEY)
    if flags & FLAG_FIX_KEY:
        key = ((key + off) & 0xFFFFFFFF) ^ fsize
    return key


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------

FLAG_EXISTS = 0x80000000
FLAG_SINGLE_UNIT = 0x01000000
FLAG_ENCRYPTED = 0x00010000
FLAG_FIX_KEY = 0x00020000
FLAG_COMPRESSED = 0x00000200


class MapArchive:
    def __init__(self, path):
        self.path = path
        self.raw = open(path, "rb").read()
        data = self.raw
        pos = data.find(b"MPQ\x1a")
        if pos < 0:
            raise ValueError("no MPQ header")
        (hdr_size, arc_size, fmt_ver, block_size, hash_pos, block_pos,
         hash_size, block_size_n) = struct.unpack_from("<IIHHIIII", data, pos + 4)
        self.mpq_header_off = pos
        self.sector_size = 512 << block_size
        self.hash_pos = pos + hash_pos
        self.block_pos = pos + block_pos
        self.hash_table = self._read_table(self.hash_pos, hash_size,
                                           mpq_hash("(hash table)", MPQ_HASH_FILE_KEY))
        self.block_table = self._read_table(self.block_pos, block_size_n,
                                            mpq_hash("(block table)", MPQ_HASH_FILE_KEY))
        self.entries = {}  # normalized name -> block index
        for _i, h in enumerate(self.hash_table):
            if h[0] == 0xFFFFFFFF and h[1] == 0xFFFFFFFF and h[3] == 0xFFFFFFFF:
                continue
            bi = h[3]
            if bi >= len(self.block_table):
                continue
            self.entries.setdefault((h[0], h[1]), bi)

    def _read_table(self, off, count, key):
        raw = decrypt(self.raw[off:off + count * 16], key)
        return [struct.unpack_from("<IIII", raw, i * 16) for i in range(count)]

    def list_files(self):
        names = []
        try:
            lf = self.read_file("(listfile)")
            names = [n for n in lf.decode("utf-8", "replace").split("\r\n") if n]
        except Exception:
            pass
        return names

    def read_file(self, name):
        h1, h2 = mpq_hash(name, MPQ_HASH_NAME_A), mpq_hash(name, MPQ_HASH_NAME_B)
        bi = self.entries.get((h1, h2))
        if bi is None:
            raise KeyError(name)
        return self.read_block(bi, name)

    def read_block(self, bi, name=""):
        off, csize, fsize, flags = self.block_table[bi]
        start = self.mpq_header_off + off
        data = self.raw[start:start + csize]
        key = 0
        if flags & FLAG_ENCRYPTED:
            key = file_key(name, off, fsize, flags)
        if not (flags & FLAG_EXISTS):
            raise ValueError("block not exists: %s" % name)
        if flags & FLAG_ENCRYPTED:
            if flags & FLAG_SINGLE_UNIT:
                data = decrypt(data, key)
            else:
                # sector table is encrypted too
                nsect = (fsize + self.sector_size - 1) // self.sector_size
                sect_tbl = decrypt(data[: (nsect + 1) * 4], (key - 1) & 0xFFFFFFFF)
                offs = struct.unpack("<%dI" % (nsect + 1), sect_tbl)
                if offs[0] != len(sect_tbl) or offs[-1] != csize:
                    raise ValueError("wrong key or corrupt sector table: %s" % (name or bi))
                body = b"".join(_crypt_sector(data[offs[s]:offs[s + 1]], key + s, True) for s in range(nsect))
                return self._read_sectors(sect_tbl + body, fsize, flags)
        if flags & FLAG_SINGLE_UNIT:
            if flags & FLAG_COMPRESSED:
                if csize < fsize:
                    data = _decompress_chunk(data)     # mask byte + compressed data
                elif csize > fsize and data[:1] == b"\x00":
                    data = data[1:]                    # stored with an empty mask byte
            return data
        # multi-sector, not encrypted
        return self._read_sectors(data, fsize, flags)

    def _read_sectors(self, data, fsize, flags):
        nsect = (fsize + self.sector_size - 1) // self.sector_size
        offs = struct.unpack("<%dI" % (nsect + 1), data[: (nsect + 1) * 4])
        out = bytearray()
        for s in range(nsect):
            chunk = data[offs[s]:offs[s + 1]]
            # a short final sector can also be stored uncompressed (no mask byte)
            rem = min(self.sector_size, fsize - s * self.sector_size)
            if flags & FLAG_COMPRESSED and chunk and len(chunk) < rem:
                chunk = _decompress_chunk(chunk)
            out += chunk
        return bytes(out)


# ---------------------------------------------------------------------------
# PKWARE DCL ("implode") explode — decompressor for the MPQ mask bit 0x08.
# Port of the documented stream format (see StormLib pklib/explode.c).
# Only CMP_BINARY (type 0) streams — the kind WC3/MPQ produce; bit stream is
# LSB-first, seeded by the third byte, with fixed prefix-code tables below.
# ---------------------------------------------------------------------------

_DCL_DIST_BITS = (0x02, 0x04, 0x04, 0x05, 0x05, 0x05, 0x05, 0x06, 0x06, 0x06, 0x06, 0x06, 0x06, 0x06, 0x06, 0x06,
                  0x06, 0x06, 0x06, 0x06, 0x06, 0x06, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07,
                  0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07,
                  0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08, 0x08)
_DCL_DIST_CODE = (0x03, 0x0D, 0x05, 0x19, 0x09, 0x11, 0x01, 0x3E, 0x1E, 0x2E, 0x0E, 0x36, 0x16, 0x26, 0x06, 0x3A,
                  0x1A, 0x2A, 0x0A, 0x32, 0x12, 0x22, 0x42, 0x02, 0x7C, 0x3C, 0x5C, 0x1C, 0x6C, 0x2C, 0x4C, 0x0C,
                  0x74, 0x34, 0x54, 0x14, 0x64, 0x24, 0x44, 0x04, 0x78, 0x38, 0x58, 0x18, 0x68, 0x28, 0x48, 0x08,
                  0xF0, 0x70, 0xB0, 0x30, 0xD0, 0x50, 0x90, 0x10, 0xE0, 0x60, 0xA0, 0x20, 0xC0, 0x40, 0x80, 0x00)
_DCL_EX_LEN_BITS = (0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8)
_DCL_LEN_BASE = (0x0000, 0x0001, 0x0002, 0x0003, 0x0004, 0x0005, 0x0006, 0x0007,
                 0x0008, 0x000A, 0x000E, 0x0016, 0x0026, 0x0046, 0x0086, 0x0106)
_DCL_LEN_BITS = (3, 2, 3, 3, 4, 4, 4, 5, 5, 5, 5, 6, 6, 6, 7, 7)
_DCL_LEN_CODE = (0x05, 0x03, 0x01, 0x06, 0x0A, 0x02, 0x0C, 0x14, 0x04, 0x18, 0x08, 0x30, 0x10, 0x20, 0x40, 0x00)


def _dcl_decode_tabs(start_indexes, length_bits):
    """Expand each prefix code over all 8-bit lookup windows (pklib GenDecodeTabs)."""
    tab = [0] * 0x100
    for i, (code, bits) in enumerate(zip(start_indexes, length_bits)):
        for idx in range(code, 0x100, 1 << bits):
            tab[idx] = i
    return tab


_DCL_LENGTH_CODES = _dcl_decode_tabs(_DCL_LEN_CODE, _DCL_LEN_BITS)
_DCL_DIST_POS_CODES = _dcl_decode_tabs(_DCL_DIST_CODE, _DCL_DIST_BITS)


def pkware_explode(data):
    """Decompress a PKWARE DCL implode stream (including the 2 header bytes)."""
    if len(data) < 4:
        raise ValueError("pkware stream too short")
    if data[0] != 0:  # CMP_BINARY; CMP_ASCII (1) is not produced by WC3/MPQ
        raise ValueError("pkware ASCII mode unsupported")
    dsize_bits = data[1]
    if not 4 <= dsize_bits <= 6:
        raise ValueError("invalid pkware dictionary size %d" % dsize_bits)
    dsize_mask = 0xFFFF >> (0x10 - dsize_bits)
    state = {"bit_buf": data[2], "extra": 0, "pos": 3}   # 16-bit LSB-first bit buffer

    def waste(nbits):
        """Consume nbits; False = end of input (pklib PKDCL_STREAM_END)."""
        if nbits <= state["extra"]:
            state["extra"] -= nbits
            state["bit_buf"] >>= nbits
            return True
        state["bit_buf"] >>= state["extra"]
        pos = state["pos"]
        if pos >= len(data):
            return False
        state["bit_buf"] |= data[pos] << 8
        state["pos"] = pos + 1
        state["bit_buf"] >>= nbits - state["extra"]
        state["extra"] = state["extra"] - nbits + 8
        return True

    out = bytearray()
    while True:
        if not state["bit_buf"] & 1:                     # literal
            if not waste(1):
                raise ValueError("truncated pkware stream")
            value = state["bit_buf"] & 0xFF              # next 8 bits, then skip them
            if not waste(8):
                raise ValueError("truncated pkware stream")
            out.append(value)
            continue
        if not waste(1):
            raise ValueError("truncated pkware stream")
        length_code = _DCL_LENGTH_CODES[state["bit_buf"] & 0xFF]
        if not waste(_DCL_LEN_BITS[length_code]):
            raise ValueError("truncated pkware stream")
        extra_len = 0
        nbits = _DCL_EX_LEN_BITS[length_code]
        if nbits:
            extra_len = state["bit_buf"] & ((1 << nbits) - 1)
            if not waste(nbits):
                # input may end right at the end marker (length 518)
                if length_code + extra_len != 0x10E:
                    raise ValueError("truncated pkware stream")
                break
        literal = _DCL_LEN_BASE[length_code] + extra_len + 0x100
        if literal == 0x305:                             # end-of-stream marker
            break
        rep_length = literal - 0xFE                      # 0x100 -> 2 bytes .. 0x304 -> 518
        dist_pos = _DCL_DIST_POS_CODES[state["bit_buf"] & 0xFF]
        if not waste(_DCL_DIST_BITS[dist_pos]):
            raise ValueError("truncated pkware stream")
        if rep_length == 2:
            dist = (dist_pos << 2) | (state["bit_buf"] & 0x03)
            if not waste(2):
                raise ValueError("truncated pkware stream")
        else:
            dist = (dist_pos << dsize_bits) | (state["bit_buf"] & dsize_mask)
            if not waste(dsize_bits):
                raise ValueError("truncated pkware stream")
        start = len(out) - dist - 1
        if start < 0:
            raise ValueError("pkware copy before start of output")
        if start + rep_length > len(out):                # overlapping copy, byte by byte
            for i in range(rep_length):
                out.append(out[start + i])
        else:
            out += out[start:start + rep_length]
    return bytes(out)


def _decompress_chunk(chunk):
    """Decompress one MPQ sector or single-unit blob (first byte is the mask)."""
    mask = chunk[0]
    data = chunk[1:]
    if mask & 0x08:                       # pkware DCL
        data = pkware_explode(data)
    elif mask & 0x01:                     # MPQ huffman (audio/small chunks; not used by maps)
        raise ValueError("huffman compression unsupported")
    if mask & 0x02:                       # zlib
        d = zlib.decompressobj(15)
        out = d.decompress(data)
        return out + d.flush()
    if mask & ~0x0B:                      # bzip2/lzma/sparse/adpcm bits are never set in maps
        raise ValueError("unsupported compression mask 0x%02x" % mask)
    return data


# ---------------------------------------------------------------------------
# Writer: rebuild map archive, all files stored uncompressed
# ---------------------------------------------------------------------------

def build_map(header_0x200, files, listfile_names=None):
    """files: list of (name, data bytes). Returns full map file bytes with the
    original 0x200-byte W3X header preserved and a fresh MPQ v1 archive."""
    if listfile_names is None:
        listfile_names = [n for n, _ in files]
    names = list(listfile_names) + ["(listfile)"]
    blobs = [d for _, d in files] + ["\r\n".join(names).encode("utf-8")]

    sector_bits = 3  # 512 << 3 = 4096
    hash_count = len(names) * 2
    # round hash count up to a reasonable power-of-two-ish size
    hash_count = max(16, 1 << (hash_count - 1).bit_length())

    header_size = 0x20
    mpq_off = len(header_0x200)  # 0x200
    hash_off = mpq_off + header_size
    block_off = hash_off + hash_count * 16
    data_off = block_off + len(names) * 16

    blocks = []
    cur = data_off - mpq_off
    packed = bytearray()
    for blob in blobs:
        packed += blob
        # single-unit без стиснення: read_block читає вміст напряму (без таблиці секторів)
        blocks.append((cur, len(blob), len(blob), FLAG_EXISTS | FLAG_SINGLE_UNIT))
        cur += len(blob)

    # hash table
    _hashtable = [b"\xff" * 16] * hash_count  # filled below
    ht = [(0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)] * hash_count
    _free = 0
    for i, name in enumerate(names):
        idx = mpq_hash(name, MPQ_HASH_TABLE_INDEX) & (hash_count - 1)
        while ht[idx][3] != 0xFFFFFFFF:
            idx = (idx + 1) % hash_count
        ht[idx] = (mpq_hash(name, MPQ_HASH_NAME_A),
                   mpq_hash(name, MPQ_HASH_NAME_B),
                   0,  # locale/platform
                   i)
    ht_raw = b"".join(struct.pack("<IIII", *e) for e in ht)
    ht_raw = encrypt(ht_raw, mpq_hash("(hash table)", MPQ_HASH_FILE_KEY))
    bt_raw = b"".join(struct.pack("<IIII", *e) for e in blocks)
    bt_raw = encrypt(bt_raw, mpq_hash("(block table)", MPQ_HASH_FILE_KEY))

    arc_size = block_off + len(bt_raw) - mpq_off
    header = struct.pack("<IIHHIIII",
                         0x20,          # header size
                         arc_size,      # archive size (relative to MPQ header)
                         0,             # format version 0 (classic)
                         sector_bits,
                         0x20,          # hash table pos (relative to MPQ header)
                         0x20 + hash_count * 16,
                         hash_count,
                         len(names))
    out = bytearray(header_0x200)
    out += b"MPQ\x1a" + header              # magic (4) + поля (28) = 0x20 байтів заголовка MPQ
    out += ht_raw
    out += bt_raw
    out += packed
    assert len(out) == data_off + len(packed)
    return bytes(out)


# ---------------------------------------------------------------------------
# war3map.w3i parsing / patching
# ---------------------------------------------------------------------------

def read_cstr(buf, pos):
    end = buf.index(b"\x00", pos)
    return buf[pos:end].decode("utf-8", "replace"), end + 1


def write_cstr(s):
    return s.encode("utf-8") + b"\x00"


def parse_w3i(data):
    pos = 0
    version, saves, editor = struct.unpack_from("<III", data, pos)
    pos += 12
    if version >= 27:
        # 1.31+/Reforged format: four extra u32 before the string block
        pos += 16
    name, pos = read_cstr(data, pos)
    author, pos = read_cstr(data, pos)
    desc, pos = read_cstr(data, pos)
    players, pos = read_cstr(data, pos)
    return {
        "version": version, "saves": saves, "editor": editor,
        "name": name, "author": author, "description": desc,
        "players": players, "rest_offset": pos,
    }


def patch_w3i(data, name=None, author=None, description=None, players=None):
    """Rewrite the four leading strings; everything else (incl. the v27+ 16-byte block) is copied verbatim."""
    meta = parse_w3i(data)
    out = bytearray()
    out += struct.pack("<III", meta["version"], meta["saves"], meta["editor"])
    if meta["version"] >= 27:
        out += data[12:28]
    out += write_cstr(name if name is not None else meta["name"])
    out += write_cstr(author if author is not None else meta["author"])
    out += write_cstr(description if description is not None else meta["description"])
    out += write_cstr(players if players is not None else meta["players"])
    out += data[meta["rest_offset"]:]
    return bytes(out)


def resolve_trigstr(value, wts):
    """If value is a TRIGSTR_xxx reference, look it up in parsed wts strings."""
    if value.upper().startswith("TRIGSTR_"):
        try:
            key = int(value[8:])
        except ValueError:
            return value
        return wts.get(key, value)
    return value


def parse_wts(data):
    """Parse war3map.wts into {id: text}."""
    import re
    out = {}
    for m in re.finditer(rb"STRING (\d+)\s*\r?\n\{\r?\n(.*?)\r?\n\}", data, re.S):
        out[int(m.group(1))] = m.group(2).decode("utf-8", "replace")
    return out


def pack_sectors(data, sector_size, key=None):
    """Pack a file the way the World Editor does: sector offset table + zlib sectors (mask 0x02;
    a sector that does not shrink is stored as is). key = encrypt with this file key."""
    nsect = (len(data) + sector_size - 1) // sector_size
    chunks = []
    for s in range(nsect):
        raw = data[s * sector_size:(s + 1) * sector_size]
        z = b"\x02" + zlib.compress(raw, 9)
        chunks.append(z if len(z) < len(raw) else raw)
    offs = [4 * (nsect + 1)]
    for c in chunks:
        offs.append(offs[-1] + len(c))
    tbl = struct.pack("<%dI" % len(offs), *offs)
    if key is not None:
        tbl = encrypt(tbl, (key - 1) & 0xFFFFFFFF)
        chunks = [_crypt_sector(c, key + s, False) for s, c in enumerate(chunks)]
    return tbl + b"".join(chunks)


ATTR_CRC32 = 1


def _rebuild_attributes(old, src_blocks, new_crc):
    """(attributes) v100 with CRC32 only: old CRCs of untouched files, fresh ones for overridden files."""
    ver, flags = struct.unpack_from("<II", old, 0)
    if not flags & ATTR_CRC32:
        return struct.pack("<II", ver, 0)
    crcs = [new_crc[i] if i in new_crc else struct.unpack_from("<I", old, 8 + 4 * bi)[0]
            for i, bi in enumerate(src_blocks)]
    return struct.pack("<II", ver, ATTR_CRC32) + struct.pack("<%dI" % len(crcs), *crcs)


def rebuild_map(src_path, overrides=None):
    """Rebuild a map archive so that the GAME can read it, not only MapArchive.

    overrides: dict {name-or-block-index: bytes-or-None}; None = drop file.
    Same layout as the source: header, files, hash table, block table. Rules that matter to the game
    (broken before 2026-12-31: 1.31.1 showed an empty error dialog on every rebuilt map):
      * the hash table keeps its size and slots — the slot comes from mpq_hash(name, TABLE_INDEX), which
        cannot be derived from a stored entry (it holds only NAME_A/NAME_B);
      * (listfile) and (attributes) are encrypted with an offset-dependent key — re-encrypted here;
        (attributes) gets the CRC32 of the overridden files, (listfile) loses the dropped ones;
      * overridden files are zlib sectors (0x80000200) like the originals, not single units.
    Other unchanged files are copied verbatim. Returns (bytes, kept), kept = [(hash_entry, data)].
    """
    m = MapArchive(src_path)
    overrides = dict(overrides or {})
    ov = {}                                             # block index -> bytes | None
    dropped = set()
    for name, data in overrides.items():
        bi = name if isinstance(name, int) else m.entries.get((mpq_hash(name, MPQ_HASH_NAME_A),
                                                               mpq_hash(name, MPQ_HASH_NAME_B)))
        if bi is None:
            continue
        ov[bi] = data
        if data is None and isinstance(name, str):
            dropped.add(name.lower())

    special = {}                                        # block index -> "(listfile)" | "(attributes)"
    for name in ("(listfile)", "(attributes)"):
        bi = m.entries.get((mpq_hash(name, MPQ_HASH_NAME_A), mpq_hash(name, MPQ_HASH_NAME_B)))
        if bi is not None:
            special[bi] = name

    used = {h[3] for h in m.hash_table if h[3] < len(m.block_table)}   # битий хеш-запис — поза таблицею блоків
    src_blocks = [bi for bi in range(len(m.block_table)) if bi in used and ov.get(bi, b"") is not None]
    new_index = {bi: i for i, bi in enumerate(src_blocks)}

    contents = {}                                       # block index -> новий вміст (решта — байт у байт)
    for bi, data in ov.items():
        if data is not None:
            contents[bi] = data
    for bi, name in special.items():
        if bi in ov or bi not in new_index:
            continue
        data = m.read_block(bi, name)
        if name == "(listfile)" and dropped:
            data = b"".join(ln for ln in data.splitlines(keepends=True)
                            if ln.strip().decode("utf-8", "replace").lower() not in dropped)
        contents[bi] = data
    for bi, name in special.items():
        if name == "(attributes)" and bi in contents and bi not in ov:
            new_crc = {new_index[b]: zlib.crc32(d) for b, d in ov.items() if d is not None}
            contents[bi] = _rebuild_attributes(contents[bi], src_blocks, new_crc)

    packed, blocks, raws = bytearray(), [], {}
    for bi in src_blocks:
        off, csize, fsize, flags = m.block_table[bi]
        cur = 0x20 + len(packed)
        if bi in contents:
            data, flags = contents[bi], FLAG_EXISTS | FLAG_COMPRESSED
            key = None
            if bi in special and m.block_table[bi][3] & FLAG_ENCRYPTED:
                flags |= FLAG_ENCRYPTED | FLAG_FIX_KEY
                key = file_key(special[bi], cur, len(data), flags)
            raw, fsize = pack_sectors(data, m.sector_size, key) if data else b"", len(data)
        else:
            if flags & FLAG_FIX_KEY:
                raise ValueError("encrypted block %d has an unknown name: cannot be moved" % bi)
            raw = m.raw[m.mpq_header_off + off: m.mpq_header_off + off + csize]
        blocks.append((cur, len(raw), fsize, flags))
        raws[bi] = raw
        packed += raw

    deleted = (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFE)   # «видалено»: ланцюжок пошуку не рветься
    ht = [h if h[3] >= 0xFFFFFFFE else ((*h[:3], new_index[h[3]]) if h[3] in new_index else deleted)
          for h in m.hash_table]
    kept = [(h, contents.get(src_blocks[h[3]], raws[src_blocks[h[3]]])) for h in ht if h[3] < len(blocks)]

    ht_raw = encrypt(b"".join(struct.pack("<IIII", *e) for e in ht), mpq_hash("(hash table)", MPQ_HASH_FILE_KEY))
    bt_raw = encrypt(b"".join(struct.pack("<IIII", *e) for e in blocks), mpq_hash("(block table)", MPQ_HASH_FILE_KEY))
    hash_off = 0x20 + len(packed)
    block_off = hash_off + len(ht_raw)
    header = b"MPQ\x1a" + struct.pack("<IIHHIIII", 0x20, block_off + len(bt_raw), 0,
                                       (m.sector_size // 512).bit_length() - 1, hash_off, block_off, len(ht), len(blocks))
    out = m.raw[:m.mpq_header_off] + header + bytes(packed) + ht_raw + bt_raw     # W3X-заголовок (HM3W), якщо є, — як був
    return out, kept


def find_block(archive, name):
    """Find a file the way the game does: start at TABLE_INDEX, probe until an empty slot.
    MapArchive.entries is a dict and hides a misplaced hash table — use this to check built maps."""
    n = len(archive.hash_table)
    start, a, b = (mpq_hash(name, t) for t in (MPQ_HASH_TABLE_INDEX, MPQ_HASH_NAME_A, MPQ_HASH_NAME_B))
    for k in range(n):
        h = archive.hash_table[(start + k) % n]
        if h[3] == 0xFFFFFFFF:
            return None
        if h[0] == a and h[1] == b and h[3] < len(archive.block_table):
            return h[3]
    return None
