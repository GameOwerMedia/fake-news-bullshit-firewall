"""Fictional screenshots drawn by a script (standard library only): flat-colour mock-ups of a post card, never a real post.

  python tests/screenshot_fixtures.py OUTDIR      writes the files the tests build in memory, for a look

A PNG is encoded here from scratch (zlib + chunks); a JPEG and a WEBP are header-only files (the structure the metadata reader walks), not decodable
pictures. Text in these screenshots is not drawn: tests give the text as an OCR fixture (a JSON list of lines), as the brief asks.
"""
import functools
import struct
import sys
import zlib
from pathlib import Path

BG, CARD, BAR, DARK, BLUE = (245, 245, 245), (255, 255, 255), (200, 200, 205), (40, 40, 45), (29, 155, 240)


class Canvas:
    def __init__(self, w, h, bg=BG):
        self.w, self.h = w, h
        self.rows = [bytearray(bytes(bg) * w) for _ in range(h)]
        self._raw = None

    def rect(self, x, y, w, h, color):
        self._raw = None
        x0, x1 = max(0, x), min(self.w, x + w)
        for yy in range(max(0, y), min(self.h, y + h)):
            self.rows[yy][x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)
        return self

    def raw(self):
        return b"".join(b"\x00" + bytes(r) for r in self.rows)


@functools.lru_cache(maxsize=4)
def mock_post(w=1080, h=1920):
    """A post card: avatar, name bar, handle bar, three text bars, a picture block, a counter row."""
    c = Canvas(w, h)
    m = w // 18
    c.rect(m, h // 8, w - 2 * m, h // 2, CARD)
    c.rect(2 * m, h // 8 + m, m * 2, m * 2, BLUE)                      # avatar
    c.rect(5 * m, h // 8 + m, w // 3, m // 2, DARK)                    # display name
    c.rect(5 * m, h // 8 + m + m, w // 4, m // 3, BAR)                 # handle
    for i in range(3):
        c.rect(2 * m, h // 8 + 4 * m + i * m, w - 4 * m - (i * m), m // 2, BAR)
    c.rect(2 * m, h // 8 + 8 * m, w - 4 * m, h // 5, (180, 200, 215))    # picture
    c.rect(2 * m, h // 8 + 8 * m + h // 5 + m, w // 2, m // 2, BAR)     # counters
    return c


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def tiff(ifd0=None, exif=None) -> bytes:
    """A little-endian TIFF block (the EXIF payload): ASCII tags of IFD0 {tag: text} and of the Exif sub-IFD."""
    ifd0, exif = dict(ifd0 or {}), dict(exif or {})
    n0 = len(ifd0) + (1 if exif else 0)
    ifd0_size = 2 + 12 * n0 + 4
    exif_at = 8 + ifd0_size
    exif_size = 2 + 12 * len(exif) + 4 if exif else 0
    data_at = exif_at + exif_size
    blob = bytearray()

    def entries(tags):
        nonlocal data_at
        out = bytearray()
        for tag, text in sorted(tags.items()):
            raw = text.encode("latin-1") + b"\x00"
            if len(raw) <= 4:
                out += struct.pack("<HHI", tag, 2, len(raw)) + raw.ljust(4, b"\x00")
            else:
                out += struct.pack("<HHII", tag, 2, len(raw), data_at)
                blob.extend(raw)
                data_at += len(raw)
        return out
    body0 = entries(ifd0)
    if exif:
        body0 += struct.pack("<HHII", 0x8769, 4, 1, exif_at)
    ifd = struct.pack("<H", n0) + bytes(body0) + struct.pack("<I", 0)
    out = b"II*\x00" + struct.pack("<I", 8) + ifd
    if exif:
        out += struct.pack("<H", len(exif)) + bytes(entries(exif)) + struct.pack("<I", 0)
    return out + bytes(blob)


@functools.lru_cache(maxsize=8)
def _idat(canvas) -> bytes:
    return zlib.compress(canvas.raw(), 3)


def png(canvas, text=None, exif=None, time=None, ztxt=None, extra=b"") -> bytes:
    """text: {key: value} tEXt chunks; ztxt: {key: value} compressed; exif: a tiff() block; time: (y, m, d)."""
    out = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", canvas.w, canvas.h, 8, 2, 0, 0, 0))
    for k, v in (text or {}).items():
        out += _chunk(b"tEXt", k.encode("latin-1") + b"\x00" + v.encode("latin-1"))
    for k, v in (ztxt or {}).items():
        out += _chunk(b"zTXt", k.encode("latin-1") + b"\x00\x00" + zlib.compress(v.encode("latin-1")))
    if exif:
        out += _chunk(b"eXIf", exif)
    if time:
        out += _chunk(b"tIME", struct.pack(">HBBBBB", time[0], time[1], time[2], 0, 0, 0))
    out += extra
    return out + _chunk(b"IDAT", _idat(canvas)) + _chunk(b"IEND", b"")


def jpeg_header(width, height, exif=None, xmp=None, photoshop=False, comment=None) -> bytes:
    """SOI, optional APP1 Exif or XMP, APP13, COM, SOF0, EOI: the structure a reader walks; not a decodable picture."""
    out = b"\xff\xd8"
    if exif:
        body = b"Exif\x00\x00" + exif
        out += b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body
    if xmp:
        body = b"http://ns.adobe.com/xap/1.0/\x00" + xmp.encode("utf-8")
        out += b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body
    if photoshop:
        body = b"Photoshop 3.0\x00" + b"8BIM"
        out += b"\xff\xed" + struct.pack(">H", len(body) + 2) + body
    if comment:
        out += b"\xff\xfe" + struct.pack(">H", len(comment) + 2) + comment.encode("latin-1")
    sof = bytes([8]) + struct.pack(">HH", height, width) + bytes([3, 1, 0x22, 0, 2, 0x11, 1, 3, 0x11, 1])
    return out + b"\xff\xc0" + struct.pack(">H", len(sof) + 2) + sof + b"\xff\xd9"


def webp_header(width, height, exif=None) -> bytes:
    vp8x = bytes([0x08, 0, 0, 0]) + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    chunks = b"VP8X" + struct.pack("<I", len(vp8x)) + vp8x
    if exif:
        chunks += b"EXIF" + struct.pack("<I", len(exif)) + exif + (b"\x00" if len(exif) & 1 else b"")
    return b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WEBP" + chunks


def gif_header(width, height) -> bytes:
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00\x00\x00;"


def write_all(out: Path) -> list:
    out.mkdir(parents=True, exist_ok=True)
    files = {"post.png": png(mock_post()),
             "post-edited.png": png(mock_post(), text={"Software": "Adobe Photoshop 25.0"}),
             "post-small.png": png(mock_post(540, 960)),
             "post.jpg": jpeg_header(1080, 1920, exif=tiff({0x0131: "Photoshop"}, {0x9003: "2026:03:04 10:00:00"})),
             "post.webp": webp_header(1080, 1920), "post.gif": gif_header(1080, 1920)}
    for name, data in files.items():
        (out / name).write_bytes(data)
    return sorted(files)


if __name__ == "__main__":
    print("\n".join(write_all(Path(sys.argv[1] if len(sys.argv) > 1 else "screenshot-fixtures"))))
