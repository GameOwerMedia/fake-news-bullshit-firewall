"""fnbf_screenshot - offline hints for a screenshot of a post, a message or a page (fnbf.py screenshot, MCP check_screenshot).

  fnbf.py screenshot IMAGE [--claimed-url U] [--claimed-date D] [--claimed-handle H] [--ocr-text T | --ocr-json F] [--json] [--report R --claim ID]

What it does, with the standard library only and no network:
  * reads the file header and the metadata that the format carries (size, PNG text chunks, EXIF tags, XMP creator tool) without decoding a pixel;
  * reads the text of the screenshot: the user's --ocr-text, a stored OCR result (--ocr-json), or the optional OCR child process
    (fnbf_media_worker with rapidocr) when it is installed; with none of them the text checks are not run and the result says so;
  * returns HINTS: the shape of the account name for the claimed platform, a look-alike or invisible character in a name, a verification mark written
    into a name, a date the platform did not exist for or that lies in the future, a date that differs from the claimed one, counters that cannot be
    true (more likes than views), software tags of an editor, a generator or an AI tool, a file older than the post it shows, and weak rendering notes;
  * writes a manual reverse-image and text-search plan (nothing is uploaded or queried).

A hint is an aid for a human and never a finding. FAIL means a strong hint, PARTIAL a weaker one or a check that could not run, PASS that no hint of weight was
raised (it says nothing about authenticity), NOT_RUN that nothing could be checked. FAKE_SCREENSHOT is set by the analyst after comparing with the original
(docs/media.md), never by this module. The tables below (name rules, date forms, launch years) are small, built in and English-interface; the planned
`ui-eras` data file will replace the date forms (docs/ROADMAP.md).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import struct
import tempfile
import unicodedata
import urllib.parse
import zlib
from pathlib import Path

import fnbf_schema

SCHEMA = "fnbf.screenshot/1"
MAX_IMAGE_BYTES = 25_000_000
HEADER_BYTES = 4_000_000          # the metadata is looked for in the first part of the file
MAX_TEXT_LINES = 400
MAX_LINE_CHARS = 300
STRONG, WEAK_FROM = 0.6, 0.2      # FAIL at or above STRONG, PARTIAL at or above WEAK_FROM; below that a hint is listed only


def _chars(codes: str) -> str:
    """Characters from hexadecimal code points ('200b 200c'): the source file never holds an invisible character itself."""
    return "".join(chr(int(c, 16)) for c in codes.split())


PLATFORMS = {   # key: (label, hosts, first year the service was public)
    "x": ("X (Twitter)", ("x.com", "twitter.com", "t.co"), 2006),
    "instagram": ("Instagram", ("instagram.com",), 2010),
    "facebook": ("Facebook", ("facebook.com", "fb.com", "fb.watch"), 2004),
    "tiktok": ("TikTok", ("tiktok.com",), 2016),
    "youtube": ("YouTube", ("youtube.com", "youtu.be"), 2005),
    "reddit": ("Reddit", ("reddit.com", "redd.it"), 2005),
    "threads": ("Threads", ("threads.net", "threads.com"), 2023),
    "bluesky": ("Bluesky", ("bsky.app",), 2023),
    "telegram": ("Telegram", ("t.me", "telegram.me"), 2013),
    "linkedin": ("LinkedIn", ("linkedin.com",), 2003),
}
# Name rules as documented by each platform's own help pages at the date of this release. Platforms change them; the hint says so.
NAME_RULES = {
    "x": re.compile(r"^[A-Za-z0-9_]{1,15}$"),
    "instagram": re.compile(r"^(?!.*\.\.)(?!.*\.$)[A-Za-z0-9._]{1,30}$"),
    "threads": re.compile(r"^(?!.*\.\.)(?!.*\.$)[A-Za-z0-9._]{1,30}$"),
    "tiktok": re.compile(r"^(?!.*\.$)[A-Za-z0-9._]{2,24}$"),
    "youtube": re.compile(r"^[A-Za-z0-9._-]{3,30}$"),
    "facebook": re.compile(r"^(?!.*\.\.)[A-Za-z0-9.]{5,50}$"),
    "reddit": re.compile(r"^[A-Za-z0-9_-]{3,20}$"),
    "telegram": re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$"),
    "bluesky": re.compile(r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$"),
}
PROFILE_URL = {"x": "https://x.com/{h}", "instagram": "https://www.instagram.com/{h}/", "tiktok": "https://www.tiktok.com/@{h}",
               "youtube": "https://www.youtube.com/@{h}", "reddit": "https://www.reddit.com/user/{h}", "telegram": "https://t.me/{h}",
               "bluesky": "https://bsky.app/profile/{h}", "threads": "https://www.threads.net/@{h}", "facebook": "https://www.facebook.com/{h}"}
# Look-alike letters (Cyrillic, Greek, a few Latin forms), as 'code point:ASCII letter', folded to the letter they imitate.
HOMOGLYPHS = {_chars(pair.split(":")[0]): pair.split(":")[1] for pair in (
    "0430:a 0435:e 043e:o 0440:p 0441:c 0445:x 0443:y 0456:i 0458:j 0455:s 0501:d 0261:g 03bf:o 03bd:v 03b1:a 03c1:p 0131:i 04cf:l "
    "0410:a 0412:b 0415:e 041a:k 041c:m 041d:h 041e:o 0420:p 0421:c 0422:t 0425:x 0391:a 0392:b 0395:e 0397:h 0399:i 039a:k 039c:m "
    "039d:n 039f:o 03a1:p 03a4:t 03a7:x").split()}
INVISIBLE = _chars("200b 200c 200d 200e 200f 2060 feff 202a 202b 202c 202d 202e 2066 2067 2068 2069")
MARK_CHARS = _chars("2714 2705 2611 2713 2757")                       # heavy check mark, white check mark, ballot box with check, check mark, exclamation
MARK_WORDS = re.compile(r"\b(verified|official|real)\b", re.I)
_LINE_BREAKS = "\r\n\t\x0b\x0c\x85" + _chars("2028 2029")
EDITOR_RE = re.compile(r"\b(photoshop|gimp|canva|figma|pixelmator|snapseed|lightroom|paint\.net|affinity|photopea|picsart|sketch)\b", re.I)
GENERATOR_RE = re.compile(r"\b(fake|prank|generator|mockup|mock-up|template|simulator|tweetgen)\b", re.I)
AI_RE = re.compile(r"\b(midjourney|dall-e|dalle|stable[ -]?diffusion|firefly|imagen|trainedalgorithmicmedia|sora|flux)\b", re.I)
CAPTURE_RE = re.compile(r"\b(android|ios|iphone|ipad|macos|windows|screenshot|screen capture|snipping|gnome|kde)\b", re.I)
SCREENSHOT_SIZES = {(1080, 1920), (1080, 2400), (1080, 2340), (1170, 2532), (1179, 2556), (1284, 2778), (1290, 2796), (750, 1334), (828, 1792), (1125, 2436),
                    (1440, 3088), (1440, 3200), (1080, 2160), (720, 1280), (720, 1600), (1920, 1080), (2560, 1440), (3840, 2160), (1366, 768), (1536, 864),
                    (1440, 900), (2880, 1800), (2560, 1600), (1680, 1050), (1600, 900), (2048, 1536), (2732, 2048), (1668, 2388), (1640, 2360)}
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MONTH = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
DATE_PATTERNS = (
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "iso"),
    (re.compile(r"\b" + _MONTH + r"\s+(\d{1,2}),?\s+(\d{4})\b", re.I), "mdy"),
    (re.compile(r"\b(\d{1,2})\s+" + _MONTH + r",?\s+(\d{4})\b", re.I), "dmy"),
    (re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b"), "dotted"),
)
# Date forms this tool knows for an English interface, per platform; a date-like text that matches none of them is a WEAK hint (the interface may be another language).
KNOWN_DATE_FORMS = {"x": ("mdy", "dmy"), "instagram": ("mdy", "dmy"), "facebook": ("mdy", "dmy"), "threads": ("mdy", "dmy"), "reddit": ("mdy", "dmy"),
                    "youtube": ("mdy", "dmy"), "linkedin": ("mdy", "dmy"), "bluesky": ("mdy", "dmy"), "telegram": ("mdy", "dmy"),
                    "tiktok": ("iso", "mdy", "dmy")}
HANDLE_RE = re.compile(r"(?<![\w@.])@([\w.\-" + INVISIBLE + r"]{1,40})")
COUNTER_RE = re.compile(r"(\d{1,3}(?:[, ]\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)\s*([KkMmBb])?\s+(views?|likes?|reposts?|retweets?|replies|comments?|followers?|following|shares?)\b", re.I)
WORLD_POPULATION = 8_200_000_000


class ScreenshotError(ValueError):
    """A problem with the input: one clear line for the user."""


def clean_line(text) -> str:
    """One line of text: NFKC, control characters dropped, whitespace folded, length bounded. Invisible format characters are kept (they are evidence)."""
    s = unicodedata.normalize("NFKC", "" if text is None else str(text))
    s = "".join(" " if ch in _LINE_BREAKS else ch for ch in s)
    return re.sub(r" +", " ", "".join(ch for ch in s if ch >= " " and ch != "\x7f")).strip()[:MAX_LINE_CHARS]


def visible(text: str) -> str:
    """The same text with every invisible character written as <U+XXXX>, so that a hint never carries one itself."""
    return "".join(f"<U+{ord(c):04X}>" if c in INVISIBLE else c for c in text)


# --------------------------------------------------------------------------- the file: header and metadata, no pixels

def _tiff_tags(blob: bytes) -> dict:
    """Make, Model, Software, DateTime, DateTimeOriginal and DateTimeDigitized from a TIFF block (EXIF). Bounded; a malformed block gives what was read so far."""
    out: dict = {}
    if len(blob) < 8 or blob[:2] not in (b"II", b"MM"):
        return out
    e = "<" if blob[:2] == b"II" else ">"
    if struct.unpack(e + "H", blob[2:4])[0] != 42:
        return out
    names = {0x010F: "Make", 0x0110: "Model", 0x0131: "Software", 0x0132: "DateTime", 0x9003: "DateTimeOriginal", 0x9004: "DateTimeDigitized"}

    def ifd(offset: int, depth: int):
        if depth > 2 or offset < 8 or offset + 2 > len(blob):
            return
        n = min(struct.unpack(e + "H", blob[offset:offset + 2])[0], 200)
        for i in range(n):
            p = offset + 2 + 12 * i
            if p + 12 > len(blob):
                return
            tag, typ, cnt = struct.unpack(e + "HHI", blob[p:p + 8])
            raw = blob[p + 8:p + 12]
            if tag == 0x8769 and typ == 4:
                ifd(struct.unpack(e + "I", raw)[0], depth + 1)
            elif typ == 2 and tag in names and 0 < cnt <= 200:
                start = struct.unpack(e + "I", raw)[0]
                data = raw[:cnt] if cnt <= 4 else blob[start:start + cnt]
                out[names[tag]] = data.split(b"\x00")[0].decode("latin-1", "replace").strip()[:120]
    ifd(struct.unpack(e + "I", blob[4:8])[0], 0)
    return out


def _xmp_fields(blob: bytes) -> dict:
    text = blob[:65536].decode("utf-8", "replace")
    out = {}
    m = re.search(r"xmp:CreatorTool(?:=\"([^\"]{1,120})\"|>([^<]{1,120})<)", text)
    if m:
        out["CreatorTool"] = (m.group(1) or m.group(2)).strip()
    m = re.search(r"xmp:(?:CreateDate|ModifyDate)(?:=\"([^\"]{1,40})\"|>([^<]{1,40})<)", text)
    if m:
        out["XmpDate"] = (m.group(1) or m.group(2)).strip()
    if "photoshop:" in text or "stEvt:softwareAgent" in text:
        out["Editor"] = "an XMP block with editing history (photoshop: or stEvt:softwareAgent)"
    return out


def _png(data: bytes) -> dict:
    info: dict = {"type": "PNG", "text": {}, "exif": {}, "xmp": {}}
    pos, n = 8, 0
    while pos + 8 <= len(data) and n < 5000:
        n += 1
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + min(length, HEADER_BYTES)]
        if ctype == b"IHDR" and len(body) >= 8:
            info["width"], info["height"] = struct.unpack(">II", body[:8])
        elif ctype == b"tEXt" and b"\x00" in body:
            k, v = body.split(b"\x00", 1)
            info["text"][k.decode("latin-1")[:60]] = v.decode("latin-1", "replace")[:500]
        elif ctype in (b"zTXt", b"iTXt") and b"\x00" in body:
            k, rest = body.split(b"\x00", 1)
            try:
                if ctype == b"zTXt":
                    v = zlib.decompressobj().decompress(rest[1:], 65536)
                else:
                    parts = rest[2:].split(b"\x00", 2)
                    v = parts[2] if len(parts) == 3 else b""
                    if rest[0]:
                        v = zlib.decompressobj().decompress(v, 65536)
                text = v.decode("utf-8", "replace")
            except (zlib.error, IndexError, ValueError):
                text = ""
            key = k.decode("latin-1")[:60]
            if key == "XML:com.adobe.xmp":
                info["xmp"].update(_xmp_fields(text.encode("utf-8")))
            else:
                info["text"][key] = text[:500]
        elif ctype == b"eXIf":
            info["exif"].update(_tiff_tags(body))
        elif ctype == b"tIME" and len(body) == 7:
            y, mo, d = struct.unpack(">HBB", body[:4])
            info["modified"] = f"{y:04d}-{mo:02d}-{d:02d}"
        elif ctype == b"IEND":
            break
        pos += 12 + length
    return info


def _jpeg(data: bytes) -> dict:
    info: dict = {"type": "JPEG", "text": {}, "exif": {}, "xmp": {}}
    pos, n = 2, 0
    while pos + 4 <= len(data) and n < 300:
        n += 1
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker in (0xDA, 0xD9):
            break
        length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        body = data[pos + 4:pos + 2 + length]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC) and len(body) >= 5:
            info["height"], info["width"] = struct.unpack(">HH", body[1:5])
        elif marker == 0xE1 and body[:6] == b"Exif\x00\x00":
            info["exif"].update(_tiff_tags(body[6:]))
        elif marker == 0xE1 and body[:28].startswith(b"http://ns.adobe.com/xap/1.0/"):
            info["xmp"].update(_xmp_fields(body[29:]))
        elif marker == 0xED and body[:13] == b"Photoshop 3.0":
            info["xmp"]["Editor"] = "a Photoshop resource block (APP13)"
        elif marker == 0xFE:
            info["text"]["Comment"] = body.decode("latin-1", "replace")[:300]
        pos += 2 + length
    return info


def _webp(data: bytes) -> dict:
    info: dict = {"type": "WEBP", "text": {}, "exif": {}, "xmp": {}}
    pos, n = 12, 0
    while pos + 8 <= len(data) and n < 200:
        n += 1
        ctype, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + min(size, HEADER_BYTES)]
        if ctype == b"VP8X" and len(body) >= 10:
            info["width"], info["height"] = 1 + int.from_bytes(body[4:7], "little"), 1 + int.from_bytes(body[7:10], "little")
        elif ctype == b"VP8 " and len(body) >= 10 and body[3:6] == b"\x9d\x01\x2a":
            info.setdefault("width", struct.unpack("<H", body[6:8])[0] & 0x3FFF)
            info.setdefault("height", struct.unpack("<H", body[8:10])[0] & 0x3FFF)
        elif ctype == b"VP8L" and len(body) >= 5 and body[0] == 0x2F:
            bits = int.from_bytes(body[1:5], "little")
            info.setdefault("width", (bits & 0x3FFF) + 1)
            info.setdefault("height", ((bits >> 14) & 0x3FFF) + 1)
        elif ctype == b"EXIF":
            info["exif"].update(_tiff_tags(body[6:] if body[:6] == b"Exif\x00\x00" else body))
        elif ctype == b"XMP ":
            info["xmp"].update(_xmp_fields(body))
        pos += 8 + size + (size & 1)
    return info


def read_image(path) -> dict:
    """Type, size, sha256 and the metadata the format carries. Raises ScreenshotError for what cannot be read as an image file."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError as exc:
        raise ScreenshotError(f"cannot read {p.name}: {exc.strerror or type(exc).__name__}") from None
    if not p.is_file():
        raise ScreenshotError(f"{p.name} is not a regular file")
    if st.st_size > MAX_IMAGE_BYTES:
        raise ScreenshotError(f"{p.name} is larger than {MAX_IMAGE_BYTES // 1_000_000} MB")
    h = hashlib.sha256()
    try:
        with open(p, "rb") as f:
            head = f.read(HEADER_BYTES)
            h.update(head)
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError as exc:
        raise ScreenshotError(f"cannot read {p.name}: {exc.strerror or type(exc).__name__}") from None
    try:
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            info = _png(head)
        elif head[:3] == b"\xff\xd8\xff":
            info = _jpeg(head)
        elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            info = _webp(head)
        elif head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
            info = {"type": "GIF", "text": {}, "exif": {}, "xmp": {}}
            info["width"], info["height"] = struct.unpack("<HH", head[6:10])
        else:
            raise ScreenshotError(f"{p.name} is not a PNG, JPEG, WEBP or GIF image (the type is read from the file, not from its name)")
    except (struct.error, IndexError, ValueError) as exc:
        raise ScreenshotError(f"{p.name} looks damaged ({type(exc).__name__}); its header could not be read") from None
    info.update(sha256=h.hexdigest(), bytes=st.st_size)
    return info


def metadata_date(info: dict) -> str:
    """The earliest creation date the file claims (YYYY-MM-DD), or ''. A modified date is not a creation date and is not used."""
    cands = []
    for key in ("DateTimeOriginal", "DateTimeDigitized", "DateTime"):
        m = re.match(r"^(\d{4}):(\d{2}):(\d{2})", (info.get("exif") or {}).get(key, ""))
        if m:
            cands.append("-".join(m.groups()))
    for key in ("Creation Time", "date:create"):
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", (info.get("text") or {}).get(key, ""))
        if m:
            cands.append("-".join(m.groups()))
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", (info.get("xmp") or {}).get("XmpDate", ""))
    if m:
        cands.append("-".join(m.groups()))
    return min((c for c in cands if fnbf_schema._is_date(c)), default="")


# --------------------------------------------------------------------------- the text: OCR child process, stored result, user text

def lines_from_text(text) -> list:
    return [x for x in (clean_line(t) for t in str(text or "").splitlines()) if x][:MAX_TEXT_LINES]


def lines_from_ocr_result(res) -> list:
    """Lines from a stored OCR result: {"lines": [...]} or the worker's shape {"frames": {name: [{"text", "box", "score"}]}}."""
    out = []
    if isinstance(res, dict) and isinstance(res.get("lines"), list):
        out = [clean_line(x.get("text") if isinstance(x, dict) else x) for x in res["lines"]]
    elif isinstance(res, dict) and isinstance(res.get("frames"), dict):
        for rows in res["frames"].values():
            for r in rows if isinstance(rows, list) else []:
                if isinstance(r, dict):
                    out.append(clean_line(r.get("text")))
    return [x for x in out if x][:MAX_TEXT_LINES]


def ocr_with_worker(path, runner=None, env=None, timeout: int = 600):
    """(lines, note). Runs the optional OCR child process on a copy of the image in a temporary folder; nothing leaves the machine."""
    import fnbf_media
    tools = fnbf_media.tool_paths(env=env)
    if not (tools.get("rapidocr") or {}).get("found"):
        return [], "rapidocr not found: the text of the screenshot was not read. Optional: pip install rapidocr onnxruntime, or give the text with --ocr-text."
    run = runner or fnbf_media.Runner(env=env)
    with tempfile.TemporaryDirectory(prefix="fnbf-shot-") as work:
        folder = Path(work)
        (folder / "kf_0001.jpg").write_bytes(Path(path).read_bytes())     # the worker reads kf_*.jpg; the content is sniffed, not the name
        res, why = fnbf_media.run_worker("ocr", [folder], folder / "ocr.json", run, timeout=timeout)
    if res is None:
        return [], f"OCR failed ({why}); give the text with --ocr-text"
    if res.get("failed"):
        return [], "OCR failed on the image (" + "; ".join(f"{k}: {v}" for k, v in list(res["failed"].items())[:1]) + "); give the text with --ocr-text"
    return lines_from_ocr_result(res), ""


# --------------------------------------------------------------------------- hints

def detect_platform(claimed_url: str, lines: list):
    host = (urllib.parse.urlsplit(claimed_url).hostname or "").lower() if claimed_url else ""
    for key, (_label, hosts, _year) in PLATFORMS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return key, "the claimed address"
    blob = " ".join(lines).lower()
    for key, (_label, hosts, _year) in PLATFORMS.items():
        if any(re.search(r"(?<![\w.-])" + re.escape(h) + r"(?![\w-])", blob) for h in hosts):
            return key, "an address shown in the image text"
    return None, ""


def skeleton(name: str) -> str:
    """The name as a look-alike check sees it: look-alike letters folded, separators dropped, 0 to o, 1 and i to l, rn to m, vv to w."""
    s = "".join(HOMOGLYPHS.get(ch, ch) for ch in unicodedata.normalize("NFKC", name) if ch not in INVISIBLE).lower()
    s = re.sub(r"[._\-]", "", s).replace("rn", "m").replace("vv", "w")
    return s.translate(str.maketrans({"0": "o", "1": "l", "i": "l", "5": "s", "3": "e"}))


def scripts_of(text: str) -> set:
    out = set()
    for ch in text:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            out.add("LATIN" if name.startswith("LATIN") else (name.split(" ")[0] if name else "OTHER"))
    return out


def parse_dates(lines: list) -> list:
    """[(YYYY-MM-DD or '', form, text)]: dates written in the image text; '' when the date is impossible."""
    found = []
    for line in lines:
        for rx, form in DATE_PATTERNS:
            for m in rx.finditer(line):
                g = m.groups()
                try:
                    if form == "iso":
                        y, mo, d = int(g[0]), int(g[1]), int(g[2])
                    elif form == "mdy":
                        y, mo, d = int(g[2]), MONTHS[g[0][:3].lower()], int(g[1])
                    elif form == "dmy":
                        y, mo, d = int(g[2]), MONTHS[g[1][:3].lower()], int(g[0])
                    else:
                        y, mo, d = int(g[2]), int(g[1]), int(g[0])
                    iso = dt.date(y, mo, d).isoformat()
                except (ValueError, KeyError):
                    iso = ""
                found.append((iso, form, m.group(0)))
    return found[:20]


def counters(lines: list) -> dict:
    """{'view': n, 'like': n, 'repost': n, 'reply': n, 'follower': n, ...} from texts such as '1.2K likes' or '3,400 views' (the first of each kind)."""
    out: dict = {}
    for line in lines:
        for m in COUNTER_RE.finditer(line):
            num = m.group(1)
            if m.group(2) and re.fullmatch(r"\d+,\d{1,2}", num):
                num = num.replace(",", ".")           # 1,5K is one and a half thousand
            try:
                v = float(re.sub(r"[, ]", "", num)) * {"k": 1e3, "m": 1e6, "b": 1e9}.get((m.group(2) or "").lower(), 1)
            except ValueError:
                continue
            label = m.group(3).lower().rstrip("s")
            label = {"retweet": "repost", "replie": "reply", "comment": "reply", "share": "repost"}.get(label, label)
            out.setdefault(label, v)
    return out


def hint(kind: str, confidence: float, note: str, excerpt: str = "") -> dict:
    h = {"kind": kind, "confidence": round(confidence, 2), "note": note}
    if excerpt:
        h["excerpt"] = visible(clean_line(excerpt))[:80]
    return h


def find_hints(info: dict, lines: list, *, platform, claimed_date: str, claimed_handle: str, today: dt.date) -> tuple[list, list]:
    """(hints, notes). Notes are counter-signals and limits that are not hints."""
    hints, notes = [], []
    label, year0 = (PLATFORMS[platform][0], PLATFORMS[platform][2]) if platform else ("", 0)
    # --- the file: software tags, creation date, rendering
    tags = {**info.get("text", {}), **info.get("exif", {}), **info.get("xmp", {})}
    blob = " ".join(str(v) for k, v in tags.items() if k in ("Software", "CreatorTool", "Editor", "Comment", "Source", "Description", "parameters", "Title"))
    if re.search(r"steps:\s*\d+", info.get("text", {}).get("parameters", ""), re.I):
        hints.append(hint("ai_generation_tag", 0.6, "the PNG text holds generation settings (steps, sampler) as an image generator writes them: evidence that the file came from one", "parameters"))
    elif AI_RE.search(blob):
        hints.append(hint("ai_generation_tag", 0.5, "a metadata field names an AI image tool: evidence that the file came from one, never a verdict", AI_RE.search(blob).group(0)))
    if GENERATOR_RE.search(blob):
        hints.append(hint("generator_tag", 0.6, "a metadata field reads like a mock-up or fake-post generator", GENERATOR_RE.search(blob).group(0)))
    if EDITOR_RE.search(blob):
        hints.append(hint("editor_tag", 0.4, "an editing program is named in the metadata: the file is not a raw capture (annotating a screenshot does this too)", EDITOR_RE.search(blob).group(0)))
    if CAPTURE_RE.search(blob):
        notes.append(f"the metadata names a capture or system tag ({CAPTURE_RE.search(blob).group(0)}); that is expected for a screenshot and proves nothing")
    made = metadata_date(info)
    if made and claimed_date and made < claimed_date:
        hints.append(hint("file_older_than_post", 0.6, f"the file says it was created on {made}, before the claimed date of the post ({claimed_date}): a screenshot cannot predate what it shows", made))
    elif made and made > today.isoformat():
        hints.append(hint("file_date_in_future", 0.5, f"the file's own creation date ({made}) lies after today", made))
    if info.get("type") == "JPEG":
        hints.append(hint("render_jpeg", 0.1, "the image is a JPEG; devices save screenshots as PNG by default, but messengers and shares re-save them as JPEG (weak)"))
    w, h = info.get("width"), info.get("height")
    if w and h and (w, h) not in SCREENSHOT_SIZES and (h, w) not in SCREENSHOT_SIZES:
        hints.append(hint("render_size", 0.1, f"{w}x{h} is not a full-screen capture size of a common device; a crop or a resize is normal, so this is weak", f"{w}x{h}"))
    if not lines:
        notes.append("no text of the screenshot was available, so the checks of names, dates and counters were not run")
        return sorted(hints, key=lambda x: -x["confidence"]), notes
    # --- names
    shown = []
    for line in lines:
        for m in HANDLE_RE.finditer(line):
            n = m.group(1).rstrip(".")
            if n and n not in shown:
                shown.append(n)
    shown = shown[:10]
    claimed = claimed_handle.lstrip("@").strip()
    if claimed:
        if shown and all(skeleton(s) != skeleton(claimed) for s in shown):
            hints.append(hint("handle_mismatch", 0.6, f"the claim names the account @{claimed}, the image shows {', '.join('@' + visible(s) for s in shown[:3])}", shown[0]))
        for s in shown:
            if s.lower() != claimed.lower() and skeleton(s) == skeleton(claimed):
                hints.append(hint("handle_lookalike_of_claimed", 0.7, "a name in the image looks like the claimed account name but is spelled differently (look-alike characters, 0 for o, rn for m, ...): the pattern of an impostor account", s))
    rule = NAME_RULES.get(platform) if platform else None
    for s in ([claimed] if claimed else []) + shown:
        if rule and not rule.match(s):
            hints.append(hint("handle_syntax", 0.5, f"@{visible(s)} is not a name {label} allows (its help pages give the length and the characters; platforms change these rules, so check the date)", s))
        sc = scripts_of(s)
        if len(sc) > 1 or (sc and sc != {"LATIN"}):
            hints.append(hint("handle_mixed_script", 0.5, "a name mixes alphabets or uses letters outside the Latin alphabet that can imitate Latin ones", s))
        if any(c in INVISIBLE for c in s):
            hints.append(hint("invisible_in_name", 0.5, "a name holds an invisible or direction-changing character", s))
    for line in lines[:6]:
        if any(c in INVISIBLE for c in line):
            hints.append(hint("invisible_in_name", 0.5, "the header of the screenshot holds an invisible or direction-changing character", line))
            break
    for line in lines[:4]:
        if any(c in line for c in MARK_CHARS) or MARK_WORDS.search(line):
            hints.append(hint("verification_mark_in_name", 0.4, "a verification mark or the word verified or official sits in the line where the name is; a badge written as a character is not a platform badge", line))
            break
    # --- dates
    dates = parse_dates(lines)
    for iso, form, text in dates:
        if not iso:
            continue
        if iso > today.isoformat():
            hints.append(hint("date_in_future", 0.7, f"the image shows {iso}, a date after today", text))
        elif platform and int(iso[:4]) < year0:
            hints.append(hint("date_before_platform", 0.7, f"the image shows {iso}, before {label} existed ({year0})", text))
        if platform and form not in KNOWN_DATE_FORMS.get(platform, ()):
            hints.append(hint("date_format", 0.15, f"the date is written in a form ({form}) that this tool does not know for {label}; the interface language may differ (weak)", text))
    if claimed_date:
        shown_dates = [d for d, _f, _t in dates if d]
        if shown_dates and claimed_date not in shown_dates:
            hints.append(hint("date_mismatch", 0.6, f"the claim dates the post {claimed_date}, the image shows {', '.join(sorted(set(shown_dates))[:3])}", shown_dates[0]))
    # --- counters
    c = counters(lines)
    for k, v in c.items():
        if v > WORLD_POPULATION:
            hints.append(hint("counter_impossible", 0.7, f"{k} {int(v):,} is more than the number of people on earth", k))
    views = c.get("view")
    if views:
        for k in ("like", "repost", "reply"):
            if c.get(k, 0) > views:
                hints.append(hint("counter_exceeds_views", 0.5, f"more {k}s ({int(c[k]):,}) than views ({int(views):,}): a counter that cannot be true on a platform that counts both", k))
    return sorted(hints, key=lambda x: -x["confidence"]), notes


def status_of(hints: list, have_text: bool, have_metadata: bool) -> str:
    top = max((h["confidence"] for h in hints), default=0)
    if top >= STRONG:
        return "FAIL"
    if top >= WEAK_FROM:
        return "PARTIAL"
    if not have_text:
        return "PARTIAL" if have_metadata else "NOT_RUN"
    return "PASS"


def reverse_image_plan(info: dict, lines: list, platform, claimed_url: str, claimed_handle: str, shown_handle: str) -> dict:
    import fnbf_media
    body = [x for x in lines if len(x.split()) >= 5][:2]
    plan = {"manual": True, "note": "Manual steps only: FNBF uploads nothing and queries nothing. The screenshot stays on this machine; open the pages yourself.",
            "image_sha256": info["sha256"], "upload_at": dict(fnbf_media.REVERSE_UPLOAD),
            "text_queries": ['"' + clean_line(b).replace('"', "")[:120] + '"' for b in body], "originals": []}
    if claimed_url and fnbf_schema._is_http(claimed_url):
        plan["originals"] += [{"what": "the post at the claimed address (is it there, with these words and this date?)", "url": claimed_url},
                              {"what": "archive captures of the claimed address", "url": "https://web.archive.org/web/*/" + claimed_url}]
    handle = (claimed_handle or shown_handle or "").lstrip("@")
    if handle and platform in PROFILE_URL and NAME_RULES.get(platform) and NAME_RULES[platform].match(handle):
        plan["originals"].append({"what": f"the profile of @{handle} on {PLATFORMS[platform][0]} (does the account exist, is it the real one, does it hold this post?)",
                                  "url": PROFILE_URL[platform].format(h=urllib.parse.quote(handle, safe=""))})
    plan["originals"].append({"what": "ask the account or the outlet named in the screenshot whether they posted it", "url": ""})
    return plan


def analyze(image, *, claimed_url: str = "", claimed_date: str = "", claimed_handle: str = "", ocr_text=None, ocr_json=None,
            use_ocr: bool = True, runner=None, env=None, today=None) -> dict:
    """The whole pass. `ocr_text` (a string) and `ocr_json` (a stored OCR result) replace the OCR child process; with neither, the process runs when rapidocr is installed."""
    today = today or dt.date.today()
    url = clean_line(claimed_url)
    if url and not fnbf_schema._is_http(url):
        raise ScreenshotError("--claimed-url must be an http(s) address without credentials")
    if claimed_date and not fnbf_schema._is_date(claimed_date):
        raise ScreenshotError("--claimed-date must be YYYY-MM-DD")
    handle = clean_line(claimed_handle).lstrip("@")
    if handle and not re.fullmatch(r"[^\s@/\\,;|]{1,64}", handle):
        raise ScreenshotError("--claimed-handle must be one account name (no spaces, lists, paths or addresses)")
    info = read_image(image)
    notes: list = []
    if ocr_text is not None:
        lines, source = lines_from_text(ocr_text), "the --ocr-text given"
    elif ocr_json is not None:
        lines, source = lines_from_ocr_result(ocr_json), "a stored OCR result"
    elif use_ocr:
        lines, why = ocr_with_worker(image, runner=runner, env=env)
        source = "the OCR child process"
        if why:
            notes.append(why)
    else:
        lines, source = [], "none"
    platform, via = detect_platform(url, lines)
    if not platform and lines:
        notes.append("the platform could not be told from the claimed address or the text, so the name and date rules of a platform were not applied; give --claimed-url")
    hints, more = find_hints(info, lines, platform=platform, claimed_date=claimed_date, claimed_handle=handle, today=today)
    notes += more
    have_meta = bool(info.get("exif") or info.get("text") or info.get("xmp"))
    status = status_of(hints, bool(lines), have_meta)
    shown = next((m.group(1).rstrip(".") for line in lines for m in HANDLE_RE.finditer(line)), "")
    note = (f"{len(hints)} hint(s), strongest {hints[0]['kind']} ({hints[0]['confidence']})" if hints else "no hint raised") \
        + ("; text not read" if not lines else "") + ". Hints are aids for a human, never findings: FAKE_SCREENSHOT is set only after comparing with the original."
    check = {"status": status, "note": note, "hints": hints,
             "image": {k: info.get(k) for k in ("type", "width", "height", "bytes", "sha256")},
             "reverse_image_plan": reverse_image_plan(info, lines, platform, url, handle, shown)}
    return {"schema": SCHEMA, "check": check, "platform": {"key": platform, "label": PLATFORMS[platform][0] if platform else "", "from": via},
            "text": {"source": source, "lines": len(lines)}, "metadata": {k: info.get(k) for k in ("exif", "text", "xmp") if info.get(k)},
            "notes": notes,
            "limits": ["Nothing was uploaded or queried; the screenshot never left this machine.",
                       "The name rules, date forms and launch years are small built-in tables for an English interface; platforms change them.",
                       "Pixels were not decoded: no error-level or compression analysis was done, and a clean result says nothing about authenticity."]}


def render_text(res: dict) -> str:
    c = res["check"]
    out = [f"screenshot check: {c['status']}",
           f"image: {c['image']['type']} {c['image'].get('width')}x{c['image'].get('height')}, sha256 {c['image']['sha256'][:16]}...",
           f"platform: {res['platform']['label'] or 'not known'}" + (f" (from {res['platform']['from']})" if res["platform"]["from"] else ""),
           f"text: {res['text']['lines']} line(s) from {res['text']['source']}"]
    out += [f"  hint {h['confidence']:.2f} {h['kind']}: {h['note']}" + (f" [{h['excerpt']}]" if h.get("excerpt") else "") for h in c["hints"]] or ["  no hint raised"]
    out += [f"note: {n}" for n in res["notes"]]
    p = c["reverse_image_plan"]
    out += ["", "reverse-image and text search (manual; nothing was sent):"] + [f"  upload at {k}: {v}" for k, v in p["upload_at"].items()]
    out += [f"  search the words: {q}" for q in p["text_queries"]] + [f"  {o['what']}" + (f": {o['url']}" if o["url"] else "") for o in p["originals"]]
    out += ["", c["note"]] + [f"limit: {x}" for x in res["limits"]]
    return "\n".join(out)
