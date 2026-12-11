"""Draw synthetic income screenshots (fictional numbers) as real PNG files, standard library only.

Text is drawn with a tiny 3x5 bitmap font so the images are genuine pictures; the tests pair each image with the
text it shows (a fake OCR backend), because no OCR engine is required to run the tests.
"""
import struct
import zlib

FONT = {
    "0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111",
    "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001001001001",
    "8": "111101111101111", "9": "111101111001111", "$": "011110010011110", ",": "000000000010100",
    ".": "000000000000010", ":": "000010000010000", "%": "101001010100101", "+": "000010111010000",
    "-": "000000111000000", " ": "000000000000000",
}
BOX = "111101101101111"


def _png(width, height, rows, text_chunks=None):
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(typ, body):
        return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body) & 0xFFFFFFFF)
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
    for k, v in (text_chunks or {}).items():
        out += chunk(b"tEXt", k.encode("latin-1") + b"\x00" + v.encode("latin-1"))
    return out + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def draw(path, lines, software=None, scale=3):
    width = max(len(s) for s in lines) * 4 * scale + 8
    height = len(lines) * 7 * scale + 8
    px = [[255] * width for _ in range(height)]
    for li, line in enumerate(lines):
        for ci, ch in enumerate(line.upper()):
            g = FONT.get(ch, BOX)
            for gy in range(5):
                for gx in range(3):
                    if g[gy * 3 + gx] == "1":
                        for dy in range(scale):
                            for dx in range(scale):
                                px[4 + (li * 7 + gy) * scale + dy][4 + (ci * 4 + gx) * scale + dx] = 20
    chunks = {"Software": software} if software else None
    with open(path, "wb") as f:
        f.write(_png(width, height, px, chunks))
    return path
