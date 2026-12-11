"""fnbf_guru_shot - forensics of an income screenshot: text, arithmetic, banners, metadata, reuse. Offline, read-only.

Dependencies on the host repository come in through the argument ctx (a dict of functions), with stdlib-only defaults:
  ctx["ocr"](path)       -> {"status": "OK", "backend": str, "text": str, "words": [{"text", "conf", "line"}]} or a status
                            other than OK with a "note"; default: no OCR (status SKIPPED)
  ctx["exiftool"](path)  -> {"status": "OK", **fields} or a status other than OK with a "note"; default: no exiftool

What the module does (all checks of the shared pack's screenshot_checks that a program can do):
  - reads the file as bytes: format, size, sha256; PNG text chunks and JPEG EXIF/XMP (Software, dates, editor),
    plus the host's exiftool when ctx has one;
  - OCR: the host's OCR when ctx has one, or the text the agent or user read off the image (ocr_text); no OCR is a
    note (status SKIPPED), never a guess;
  - arithmetic with integers (cents): start + profit = balance, profit / start = the stated percent, rows sum to
    the total; a mismatch is a hard fact (0.85);
  - demo, paper or simulated account banners; missing or fully masked account id; no date; mixed currencies;
    OCR confidence that jumps between the numbers of one line (when the host OCR returns word confidences);
  - a perceptual hash (dHash, PNG) compared with candidate images the user saved from elsewhere;
  - a MANUAL reverse-image plan: nothing is uploaded anywhere.
Font and layout consistency and cropping are listed for a person (or the agent's own look at the image) to check.
Evidence, never a verdict about a person.
"""
from __future__ import annotations

import hashlib
import re
import struct
import zlib
from pathlib import Path

import fnbf_guru_money

EDITORS = re.compile(r"photoshop|gimp|canva|pixelmator|snapseed|picsart|paint\.net|affinity|lightroom|photopea|fotor|krita|inpaint", re.I)
AI_GENERATORS = re.compile(r"stable ?diffusion|midjourney|dall[-\u00b7.\s]?e|firefly|novelai|comfyui|automatic1111|invokeai|"
                           r"leonardo\.ai|flux\.1|trainedalgorithmicmedia|steps: \d+, sampler", re.I)
DEMO_RX = re.compile(r"\b(demo(?: account)?|paper (?:trading|account)|simulated|simulation|practice account|virtual (?:account|money|funds)|konto demo|konto treningowe)\b", re.I)
ACCOUNT_RX = re.compile(r"\b(?:account|acct|konto|login|user(?:name)?|client id|id)\b[ \t]*(?:no\.?|number|nr)?[ \t]*[:#]?[ \t]*([A-Za-z0-9*\u2022x-]*[0-9*\u2022][A-Za-z0-9*\u2022x-]*)", re.I)
DATE_RX = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|"
                     r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}\b|"
                     r"\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|sty|lut|kwi|maj|cze|lip|sie|wrz|pa\u017a|lis|gru)[a-z]*\b", re.I)
CURRENCY_RX = re.compile(r"[$\u20ac\u00a3]|\b(?:usd|eur|gbp|pln|z\u0142)\b", re.I)
AMOUNT_RX = re.compile(r"([+-])?\s?(?:[$\u20ac\u00a3]|usd|eur|gbp|pln)?\s?(\d{1,3}(?:[ ,.\u00a0]\d{3})+(?:[.,]\d{2})?|\d+(?:[.,]\d{2})?)\s?(?:z\u0142|pln|usd|eur)?(?!\s?%)", re.I)
PERCENT_RX = re.compile(r"([+-]?\d{1,4}(?:[.,]\d{1,2})?)\s?%")
LABELS = (
    ("profit", re.compile(r"\b(?:net profit|total profit|profit|p&l|pnl|gain|earnings|zysk|wynik)\b", re.I)),
    ("start", re.compile(r"\b(?:starting|initial|start(?:ing)? balance|deposit(?:ed|s)?|start|kapita\u0142 pocz\u0105tkowy|wp\u0142at[ay])\b", re.I)),
    ("balance", re.compile(r"\b(?:balance|equity|ending|closing|saldo|stan konta)\b", re.I)),
    ("total", re.compile(r"\b(?:total|sum|razem|suma)\b", re.I)),
)
CONF = {"SHOT_ARITHMETIC_MISMATCH": 0.85, "SHOT_DEMO_ACCOUNT": 0.85, "SHOT_REUSED": 0.85, "SHOT_EDITOR_METADATA": 0.50,
        "SHOT_DATE_MISMATCH": 0.50, "SHOT_OCR_CONFIDENCE_JUMP": 0.40, "SHOT_MIXED_CURRENCY": 0.30,
        "SHOT_NO_ACCOUNT_ID": 0.25, "SHOT_NO_DATE": 0.25}
PERCENT_TOLERANCE_BP = 50
DHASH_MATCH = 6
REVERSE_IMAGE_PLAN = [
    "Open https://lens.google.com and upload the file yourself; look for the same image under another name or date.",
    "Open https://tineye.com and upload the file yourself; sort by oldest to find the first appearance.",
    "Open https://www.bing.com/visualsearch and upload the file yourself.",
    "Open https://yandex.com/images and upload the file yourself.",
    "Save any match you find as a local file and rerun with it in compare to measure the perceptual distance.",
]


# --------------------------------------------------------------------------- file facts


def sniff(head: bytes) -> str:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return "unknown"


def png_chunks(data: bytes):
    i = 8
    while i + 8 <= len(data):
        n, typ = struct.unpack(">I4s", data[i:i + 8])
        yield typ.decode("latin-1"), data[i + 8:i + 8 + n]
        i += 12 + n
        if typ == b"IEND":
            break


def png_meta(data: bytes) -> dict:
    meta, text = {}, {}
    for typ, body in png_chunks(data):
        if typ == "IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", body[:13])
            meta.update(width=w, height=h, bit_depth=depth, color_type=ctype, interlace=inter)
        elif typ == "tEXt" and b"\x00" in body:
            k, v = body.split(b"\x00", 1)
            text[k.decode("latin-1")] = v.decode("latin-1", "replace")[:2000]
        elif typ == "zTXt" and b"\x00" in body:
            k, v = body.split(b"\x00", 1)
            try:
                text[k.decode("latin-1")] = zlib.decompress(v[1:]).decode("latin-1", "replace")[:2000]
            except zlib.error:
                pass
        elif typ == "iTXt" and b"\x00" in body:
            k, rest = body.split(b"\x00", 1)
            parts = rest[2:].split(b"\x00", 2)
            if len(parts) == 3:
                raw = parts[2]
                try:
                    raw = zlib.decompress(raw) if rest[0] == 1 else raw
                except zlib.error:
                    raw = b""
                text[k.decode("latin-1")] = raw.decode("utf-8", "replace")[:2000]
        elif typ in ("caBX", "c2pa"):
            meta["c2pa_chunk"] = True
    meta["text"] = text
    soft = text.get("Software") or text.get("software")
    if soft:
        meta["software"] = soft
    for k in ("Creation Time", "creation_time", "CreationTime"):
        if text.get(k):
            meta["created"] = text[k]
    return meta


def _tiff_ifd(t: bytes, off: int, endian: str, want: dict) -> dict:
    out = {}
    try:
        (n,) = struct.unpack(endian + "H", t[off:off + 2])
        for i in range(n):
            e = t[off + 2 + 12 * i: off + 14 + 12 * i]
            tag, typ, cnt = struct.unpack(endian + "HHI", e[:8])
            if tag not in want:
                continue
            if typ == 2:
                vo = struct.unpack(endian + "I", e[8:12])[0] if cnt > 4 else None
                raw = t[vo:vo + cnt] if vo is not None else e[8:8 + cnt]
                out[want[tag]] = raw.rstrip(b"\x00").decode("latin-1", "replace")
            elif typ == 4:
                out[want[tag]] = struct.unpack(endian + "I", e[8:12])[0]
    except struct.error:
        pass
    return out


def jpeg_meta(data: bytes) -> dict:
    meta = {}
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker in (0xD9, 0xDA):
            break
        (n,) = struct.unpack(">H", data[i + 2:i + 4])
        seg = data[i + 4:i + 2 + n]
        if marker == 0xE1 and seg.startswith(b"Exif\x00\x00"):
            t = seg[6:]
            endian = "<" if t[:2] == b"II" else ">"
            (ifd0,) = struct.unpack(endian + "I", t[4:8])
            got = _tiff_ifd(t, ifd0, endian, {0x0131: "software", 0x0132: "modified", 0x010F: "make", 0x0110: "model", 0x8769: "_exif"})
            if "_exif" in got:
                got.update(_tiff_ifd(t, got.pop("_exif"), endian, {0x9003: "created"}))
            meta.update(got)
        elif marker == 0xE1 and b"http://ns.adobe.com/xap/1.0/" in seg[:40]:
            m = re.search(rb"CreatorTool(?:>|=\")([^<\"]{1,120})", seg)
            if m:
                meta["creator_tool"] = m.group(1).decode("utf-8", "replace")
        elif marker == 0xED and seg.startswith(b"Photoshop 3.0"):
            meta["photoshop_irb"] = True
        elif 0xC0 <= marker <= 0xC3:
            meta["height"], meta["width"] = struct.unpack(">HH", seg[1:5])
        i += 2 + n
    return meta


def exiftool_meta(path: str, ctx: dict | None = None) -> dict:
    fn = (ctx or {}).get("exiftool")
    if fn is None:
        return {"status": "SKIPPED", "note": "exiftool not available (optional)"}
    try:
        got = fn(str(path))
    except Exception as e:  # noqa: BLE001 - a tool that fails is a note, never a crash
        return {"status": "FAILED", "note": f"exiftool failed ({type(e).__name__})"}
    if not isinstance(got, dict):
        return {"status": "FAILED", "note": "exiftool output not a mapping"}
    got = {k: v for k, v in got.items() if k != "SourceFile"}
    return {"status": got.get("status", "OK"), **{k: (str(v)[:200] if k != "status" else v) for k, v in got.items() if k != "status"}}


def file_facts(path: str, use_exiftool: bool = True, ctx: dict | None = None) -> dict:
    data = Path(path).read_bytes()
    fmt = sniff(data[:16])
    meta = png_meta(data) if fmt == "png" else jpeg_meta(data) if fmt == "jpeg" else {}
    if use_exiftool:
        meta["exiftool"] = exiftool_meta(path, ctx)
    blob = " ".join(str(v) for k, v in meta.items() if k != "text") + " " + " ".join(f"{k} {v}" for k, v in (meta.get("text") or {}).items())
    et = meta.get("exiftool") or {}
    blob += " " + " ".join(str(v) for v in et.values())
    editor = EDITORS.search(blob)
    if not editor and meta.get("photoshop_irb"):
        editor_name = "Photoshop (image resource block)"
    else:
        editor_name = editor.group(0) if editor else None
    ai = AI_GENERATORS.search(blob)
    return {"file": Path(path).name, "format": fmt, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "width": meta.get("width"), "height": meta.get("height"), "metadata": meta, "editor": editor_name,
            "ai_generator_hint": ai.group(0) if ai else None}


# --------------------------------------------------------------------------- pixels and dHash (PNG, 8-bit)


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else (b if pb <= pc else c)


def png_gray(data: bytes):
    """(width, height, rows of grey values 0..255) for non-interlaced 8-bit PNG; None otherwise."""
    meta = png_meta(data)
    if meta.get("bit_depth") != 8 or meta.get("interlace"):
        return None
    ctype = meta.get("color_type")
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if not bpp:
        return None
    palette = None
    idat = b"".join(body for typ, body in png_chunks(data) if typ == "IDAT")
    for typ, body in png_chunks(data):
        if typ == "PLTE":
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
    try:
        raw = zlib.decompress(idat)
    except zlib.error:
        return None
    w, h = meta["width"], meta["height"]
    stride = w * bpp
    rows, prev, pos = [], bytearray(stride), 0
    for _ in range(h):
        f = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + ((a + b) >> 1)) & 255
            elif f == 4:
                line[x] = (line[x] + _paeth(a, b, c)) & 255
        prev = line
        g = []
        for x in range(w):
            px = line[x * bpp:(x + 1) * bpp]
            if ctype in (0, 4):
                g.append(px[0])
            elif ctype == 3:
                r_, g_, b_ = palette[px[0]] if palette and px[0] < len(palette) else (0, 0, 0)
                g.append((299 * r_ + 587 * g_ + 114 * b_) // 1000)
            else:
                g.append((299 * px[0] + 587 * px[1] + 114 * px[2]) // 1000)
        rows.append(g)
    return w, h, rows


def dhash(path: str) -> str | None:
    """64-bit difference hash as 16 hex digits (PNG only, stdlib)."""
    data = Path(path).read_bytes()
    if sniff(data[:16]) != "png":
        return None
    got = png_gray(data)
    if not got:
        return None
    w, h, rows = got
    cells = []
    for gy in range(8):
        y0, y1 = gy * h // 8, max(gy * h // 8 + 1, (gy + 1) * h // 8)
        row = []
        for gx in range(9):
            x0, x1 = gx * w // 9, max(gx * w // 9 + 1, (gx + 1) * w // 9)
            vals = [rows[y][x] for y in range(y0, y1) for x in range(x0, x1)]
            row.append(sum(vals) / len(vals))
        cells.append(row)
    bits = 0
    for row in cells:
        for x in range(8):
            bits = (bits << 1) | (1 if row[x] > row[x + 1] else 0)
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


# --------------------------------------------------------------------------- OCR and text checks


def no_ocr(path: str) -> dict:
    return {"status": "SKIPPED", "backend": None,
            "note": "no OCR available: read the numbers off the image and pass them as the OCR text"}


def run_ocr(path: str, ctx: dict | None = None) -> dict:
    fn = (ctx or {}).get("ocr") or no_ocr
    try:
        got = fn(str(path))
    except Exception as e:  # noqa: BLE001 - an OCR that fails is a note, never a crash
        return {"status": "FAILED", "backend": None, "note": f"OCR failed ({type(e).__name__})"}
    return got if isinstance(got, dict) else {"status": "FAILED", "backend": None, "note": "OCR output not a mapping"}


def to_cents(num: str) -> int | None:
    """'12,500.00' -> 1250000, '12 500,00' -> 1250000, '12,500' -> 1250000 (a 3-digit tail is thousands)."""
    s = num.replace("\u00a0", " ").strip()
    m = re.match(r"^(.*?)[.,](\d{2})$", s)
    if m and not re.search(r"[ ,.]\d{3}$", s):
        whole, dec = m.group(1), m.group(2)
    else:
        whole, dec = s, None
    digits = re.sub(r"[ ,.]", "", whole)
    if not digits.isdigit():
        return None
    return int(digits) * 100 + (int(dec) if dec else 0)


def parse_amounts(text: str) -> dict:
    found = {"start": [], "profit": [], "balance": [], "total": [], "rows": [], "percent": []}
    for n, line in enumerate((text or "").splitlines(), 1):
        if not line.strip():
            continue
        for m in PERCENT_RX.finditer(line):
            found["percent"].append({"line": n, "value": float(m.group(1).replace(",", "."))})
        line_wo_pct = PERCENT_RX.sub(" ", line)
        amounts = [m for m in AMOUNT_RX.finditer(line_wo_pct) if re.search(r"\d", m.group(2))]
        amounts = [m for m in amounts if not re.fullmatch(r"\d{1,2}", m.group(2)) or CURRENCY_RX.search(m.group(0))]
        if not amounts:
            continue
        m = amounts[-1]
        cents = to_cents(m.group(2))
        if cents is None:
            continue
        if m.group(1) == "-":
            cents = -cents
        label = next((k for k, rx in LABELS if rx.search(line)), None)
        found[label or "rows"].append({"line": n, "cents": cents, "text": line.strip()[:120]})
    return found


def arithmetic(text: str) -> list:
    a = parse_amounts(text)
    checks = []
    first = {k: (v[0] if v else None) for k, v in a.items()}
    s, p, b = first["start"], first["profit"], first["balance"]
    if s and b and p:
        diff = b["cents"] - s["cents"] - p["cents"]
        checks.append({"check": "start + profit = balance", "status": "OK" if abs(diff) <= 1 else "FAIL",
                       "detail": f"lines {s['line']}, {p['line']}, {b['line']}: {s['cents']} + {p['cents']} vs {b['cents']} cents (difference {diff})"})
    if s and p and a["percent"] and s["cents"]:
        stated = round(a["percent"][0]["value"] * 100)
        expected = round(p["cents"] * 10000 / s["cents"])
        checks.append({"check": "profit / start = stated percent", "status": "OK" if abs(stated - expected) <= PERCENT_TOLERANCE_BP else "FAIL",
                       "detail": f"stated {stated / 100:.2f}% (line {a['percent'][0]['line']}), computed {expected / 100:.2f}%"})
    if first["total"] and len(a["rows"]) >= 2:
        sm = sum(r["cents"] for r in a["rows"])
        t = first["total"]["cents"]
        checks.append({"check": "rows sum to the total", "status": "OK" if abs(sm - t) <= 1 else "FAIL",
                       "detail": f"{len(a['rows'])} rows sum to {sm} cents, total line {first['total']['line']} says {t}"})
    return checks


def text_checks(text: str, words=None) -> list:
    t = text or ""
    out = []
    d = DEMO_RX.search(t)
    out.append({"check": "demo, paper or simulated banner", "status": "FAIL" if d else "OK", "detail": f"'{d.group(0)}' found" if d else "none found"})
    acc = [m.group(1) for m in ACCOUNT_RX.finditer(t)]
    real = [x for x in acc if re.search(r"[A-Za-z0-9]", x.replace("x", "").replace("X", ""))]
    out.append({"check": "account id or username", "status": "OK" if real else "FAIL",
                "detail": "present" if real else ("fully masked" if acc else "missing")})
    out.append({"check": "date or time range", "status": "OK" if DATE_RX.search(t) else "FAIL",
                "detail": "present" if DATE_RX.search(t) else "missing"})
    cur = {c.lower().replace("$", "usd").replace("\u20ac", "eur").replace("\u00a3", "gbp").replace("z\u0142", "pln") for c in CURRENCY_RX.findall(t)}
    out.append({"check": "one currency", "status": "FAIL" if len(cur) > 1 else "OK", "detail": ", ".join(sorted(cur)) or "no currency"})
    if words:
        jumps = []
        by_line = {}
        for w in words:
            if re.search(r"\d", w.get("text", "")) and w.get("conf", -1) >= 0:
                by_line.setdefault(w.get("line"), []).append(w["conf"])
        for ln, confs in by_line.items():
            if len(confs) >= 2 and max(confs) - min(confs) > 40:
                jumps.append(f"line {ln}: {min(confs):.0f}..{max(confs):.0f}")
        out.append({"check": "OCR confidence steady inside numbers", "status": "FAIL" if jumps else "OK", "detail": "; ".join(jumps) or "steady"})
    return out


# --------------------------------------------------------------------------- the analysis


def analyze(path: str, ocr_text: str | None = None, claimed_date: str | None = None, compare=(), ocr_backend=None,
            use_exiftool: bool = True, ctx: dict | None = None) -> dict:
    p = Path(path)
    if not p.is_file():
        return {"file": p.name, "status": "NO_FILE", "signals": [], "checks": [], "limits": ["file not found"]}
    facts = file_facts(str(p), use_exiftool=use_exiftool, ctx=ctx)
    loc = f"shot:{p.name}"
    if ocr_text is not None:
        ocr = {"status": "OK", "backend": "supplied text (read by the agent or the user)", "text": ocr_text, "words": []}
    else:
        ocr = ocr_backend(str(p)) if ocr_backend else run_ocr(str(p), ctx)
    text = ocr.get("text") or ""
    checks, signals, limits = [], [], []
    if ocr.get("status") != "OK":
        limits.append(ocr.get("note") or "no OCR text: the text checks did not run")
    else:
        checks += arithmetic(text)
        checks += text_checks(text, ocr.get("words"))

    def sig(kind, ev, note=""):
        signals.append({"kind": kind, "confidence": CONF[kind], "modality": None, "evidence": ev, "note": note})

    for c in checks:
        if c["status"] != "FAIL":
            continue
        ev = [f"{loc}: {c['check']}: {c['detail']}"]
        if c["check"].startswith(("start + profit", "profit / start", "rows sum")):
            sig("SHOT_ARITHMETIC_MISMATCH", ev, "numbers do not reconcile (integer arithmetic): a hard fact about the image, not about a person")
        elif c["check"].startswith("demo"):
            sig("SHOT_DEMO_ACCOUNT", ev, "a demo or paper account is not real money")
        elif c["check"].startswith("account"):
            sig("SHOT_NO_ACCOUNT_ID", ev)
        elif c["check"].startswith("date"):
            sig("SHOT_NO_DATE", ev)
        elif c["check"].startswith("one currency"):
            sig("SHOT_MIXED_CURRENCY", ev)
        elif c["check"].startswith("OCR"):
            sig("SHOT_OCR_CONFIDENCE_JUMP", ev, "possible edited digits; confirm by eye")
    if facts["editor"]:
        sig("SHOT_EDITOR_METADATA", [f"{loc}: metadata names an image editor: {facts['editor']}"], "editing is common for cropping; it is a lead, not proof of a fake")
    meta = facts["metadata"]
    if claimed_date:
        for k in ("created", "modified"):
            v = str(meta.get(k) or "")
            m = re.search(r"(\d{4})[:-](\d{2})[:-](\d{2})", v)
            if m and f"{m.group(1)}-{m.group(2)}-{m.group(3)}" != claimed_date:
                sig("SHOT_DATE_MISMATCH", [f"{loc}: metadata {k} {m.group(0)} vs claimed {claimed_date}"])
                break
    h = dhash(str(p))
    comparisons = []
    for other in compare or ():
        op = Path(other)
        if not op.is_file():
            comparisons.append({"file": op.name, "status": "NO_FILE"})
            continue
        same = hashlib.sha256(op.read_bytes()).hexdigest() == facts["sha256"]
        oh = dhash(str(op))
        dist = hamming(h, oh) if h and oh else None
        comparisons.append({"file": op.name, "identical": same, "dhash_distance": dist})
        if same or (dist is not None and dist <= DHASH_MATCH):
            sig("SHOT_REUSED", [f"{loc} ~ {op.name}: " + ("identical bytes" if same else f"dHash distance {dist} (<= {DHASH_MATCH})")],
                "the same image appears elsewhere; check the names and dates on both")
    hard = []
    if any(s["kind"] == "SHOT_ARITHMETIC_MISMATCH" for s in signals):
        hard.append("ARITHMETIC_MISMATCH")
    if any(s["kind"] == "SHOT_REUSED" for s in signals):
        hard.append("REUSED_SCREENSHOT")
    money = fnbf_guru_money.analyze(text, hard_facts=hard, location=loc) if text else None
    if h is None:
        limits.append("perceptual hash only for 8-bit PNG files; JPEG reuse needs exact bytes or a manual look")
    limits.append("cropping, fonts and layout are not judged by the engine: look at the image (manual checks below)")
    return {"file": p.name, "status": "OK", "sha256": facts["sha256"], "format": facts["format"],
            "width": facts["width"], "height": facts["height"], "metadata": {k: v for k, v in meta.items() if k != "text"},
            "metadata_text_keys": sorted((meta.get("text") or {}).keys()), "editor": facts["editor"],
            "ocr": {"status": ocr.get("status"), "backend": ocr.get("backend"), "chars": len(text)},
            "checks": checks, "dhash": h, "comparisons": comparisons, "signals": signals,
            "money": {"confidence": money["confidence"], "ids": money["ids"], "hard_facts": money["hard_facts"]} if money else None,
            "manual_checks": list(fnbf_guru_money.load_pack()["screenshot_checks"]), "reverse_image_plan": list(REVERSE_IMAGE_PLAN),
            "limits": limits}
