"""fnbf_media - Phase 3: a public video or a local media file -> claims with timestamps and media hints.

  yt-dlp (public videos only: metadata first, then a small download)  -> ffprobe (metadata)
  -> ffmpeg (scene scores, audio levels, keyframes)  -> rapidocr on keyframes (subtitles, chyrons, tickers)
  -> faster-whisper (transcript with timestamps)  -> claims in the fnbf.report/1 schema
  -> hints for a human: the words before and after each quote, cuts and audio discontinuities near it,
     shorter versions of earlier words (a possible out-of-context splice), picture-in-picture boxes and tickers,
     a manual reverse-image-search plan, an earliest-appearance plan, provenance (exiftool, c2patool)

A video address goes through the same address guard as every page fetch (fnbf_netguard): the address is checked
before robots.txt, and yt-dlp runs behind a local guard proxy so that its own DNS lookups and redirects are
checked too. Every tool is optional and runs as an external process (GPL tools are never bundled or imported). A missing tool
gives a notice, not a crash. Nothing here logs in, uses cookies, or passes a site's block: a video that needs a
login, a subscription or an age check is reported as BLOCKED_BY_SITE. Hints SUGGEST manipulation codes; they never
set a verdict, and AI-generation signals are evidence only, never a verdict.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

import fnbf_claims
import fnbf_fetch
import fnbf_integrations as FI
import fnbf_netguard
import fnbf_schema

MISSING = "TOOLS_MISSING"
MEDIA_EXT = (".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".mpg", ".mpeg", ".ts", ".mp3", ".m4a", ".wav", ".ogg",
             ".oga", ".opus", ".flac", ".aac")
VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "dailymotion.com", "tiktok.com", "twitch.tv", "rumble.com",
               "streamable.com", "bitchute.com", "odysee.com", "kick.com", "cda.pl", "vod.tvp.pl")
MEDIA_TOOLS = ("yt-dlp", "ffmpeg", "ffprobe", "exiftool", "c2patool", "rapidocr", "faster-whisper")
MAX_SECONDS = 1800        # analyse at most the first 30 minutes
MAX_FRAMES = 90
CONTEXT_WINDOW = 15.0     # seconds of "what came before / after" around a quote
SCENE_CUT = 0.30
ABRUPT = 0.06
GRAY_W, GRAY_H = 320, 180
YTDLP_BASE = ("--ignore-config", "--no-playlist", "--no-warnings", "--no-cookies", "--no-progress")
YTDLP_FORMAT = "best[height<=480][ext=mp4]/best[height<=480]/worst"
LOCAL_ONLY = "file"   # ffmpeg/ffprobe read the local file only: a playlist disguised as media cannot pull in network or other protocols
PLAYLIST_SKIP = bytes([0xEF, 0xBB, 0xBF, 0x20, 0x09, 0x0D, 0x0A])  # BOM and leading whitespace
PLAYLIST_MARKS = (b"#EXTM3U", b"#EXT-X-", b"ffconcat", b"<?xml", b"<MPD", b"[playlist]", b"file '")  # a playlist STARTS with one of these
LOGIN_RE = re.compile(r"sign in|log in|login|cookies|members[- ]only|private video|video is private|confirm your age|"
                      r"age[- ]restrict|inappropriate for some users|premium|subscri|paywall|captcha|not a bot|"
                      r"requires authentication|account", re.I)
NEG = {"not", "no", "never", "nobody", "nothing", "none", "neither", "nor", "unless", "without", "except", "cannot",
       "can't", "won't", "don't", "doesn't", "didn't", "isn't", "aren't", "wasn't", "weren't", "nie", "nigdy", "bez",
       "chyba", "ani", "żaden", "żadnych", "only", "if"}
NEWS_PREFIX = re.compile(r"^(?:[A-Z0-9]{2,5}\s+)?(?:breaking(?: news)?|live|news|alert|update|pilne|na żywo|"
                         r"z ostatniej chwili)\s*[:\-–|]\s*", re.I)
SPEAKER_LINE = re.compile(r"^([A-ZÀ-ŽĄĆĘŁŃÓŚŹŻ][\w.'’\- ]{1,48}?)\s*:\s+(.{6,})$")
NAME_PARTICLES = {"von", "van", "de", "der", "da", "di", "du", "la", "le", "bin", "al", "el"}
AI_TAGS = ("sora", "veo", "runway", "kling", "pika", "luma dream", "midjourney", "dall-e", "stable diffusion", "synthesia",
           "heygen", "hailuo", "trainedalgorithmicmedia")
REVERSE_BY_URL = {"TinEye": "https://tineye.com/search?url={u}",
                  "Google Lens": "https://lens.google.com/uploadbyurl?url={u}",
                  "Bing Visual Search": "https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{u}",
                  "Yandex Images": "https://yandex.com/images/search?rpt=imageview&url={u}"}
REVERSE_UPLOAD = {"TinEye": "https://tineye.com/", "Google Lens": "https://lens.google.com/",
                  "Bing Visual Search": "https://www.bing.com/visualsearch", "Yandex Images": "https://yandex.com/images/"}
NOTICE = {
    "yt-dlp": "yt-dlp not found: a video page cannot be read. Optional: install yt-dlp, set FNBF_YTDLP, or give a local file with --file.",
    "ffmpeg": "ffmpeg not found: no frames, scene cuts or audio analysis. Optional: install ffmpeg or set FNBF_FFMPEG.",
    "ffprobe": "ffprobe not found: no media metadata. Optional: install ffmpeg (it brings ffprobe) or set FNBF_FFPROBE.",
    "rapidocr": "rapidocr not found: on-screen text (subtitles, chyrons, tickers) was not read. Optional: pip install rapidocr onnxruntime.",
    "faster-whisper": "faster-whisper not found: no transcript. Optional: pip install faster-whisper (a small model, run on CPU).",
    "exiftool": "exiftool not found: embedded metadata (dates, device, editing software) was not read. Optional: install exiftool or set FNBF_EXIFTOOL.",
    "c2patool": "c2patool not found: C2PA content credentials were not read. Optional: install c2patool or set FNBF_C2PATOOL. A missing credential would prove nothing anyway.",
}


# ---- targets, tools, processes -------------------------------------------------------------

def is_media_target(url=None, file=None, subject_type="") -> bool:
    if subject_type in ("video", "audio"):
        return True
    if file:
        return Path(file).suffix.lower() in MEDIA_EXT
    if url:
        p = urllib.parse.urlsplit(url)
        host = (p.hostname or "").lower()
        if Path(p.path).suffix.lower() in MEDIA_EXT:
            return True
        return any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS)
    return False


def tool_paths(cfg=None, env=None, **kw) -> dict:
    cfg = cfg if cfg is not None else FI.load_config(env)
    return {t["name"]: FI.detect(t, cfg, env, **kw) for t in FI.TOOLS if t["name"] in MEDIA_TOOLS}


def child_env(env=None) -> dict:
    env = os.environ if env is None else env
    keep = FI.SAFE_ENV_KEYS + ("HF_HOME", "HF_HUB_CACHE", "XDG_CACHE_HOME")
    out = {k: env[k] for k in keep if k in env}  # no tokens, no keys
    out.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1", HF_HUB_OFFLINE="1",
               HF_HUB_DISABLE_TELEMETRY="1", OMP_NUM_THREADS="2")
    return out


def _resume_threads(k32, pid: int) -> bool:
    """Windows only: resume the threads of a process created suspended (documented toolhelp and thread calls)."""
    import ctypes
    from ctypes import wintypes

    class _ThreadEntry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ThreadID", wintypes.DWORD),
                    ("th32OwnerProcessID", wintypes.DWORD), ("tpBasePri", wintypes.LONG), ("tpDeltaPri", wintypes.LONG),
                    ("dwFlags", wintypes.DWORD)]

    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry)]
    k32.Thread32First.restype = wintypes.BOOL
    k32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry)]
    k32.Thread32Next.restype = wintypes.BOOL
    k32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenThread.restype = wintypes.HANDLE
    k32.ResumeThread.argtypes = [wintypes.HANDLE]
    k32.ResumeThread.restype = wintypes.DWORD
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x00000004, 0)          # TH32CS_SNAPTHREAD
    if not snap or snap == wintypes.HANDLE(-1).value:
        return False
    resumed = False
    try:
        te = _ThreadEntry()
        te.dwSize = ctypes.sizeof(te)
        ok = k32.Thread32First(snap, ctypes.byref(te))
        while ok:
            if te.th32OwnerProcessID == pid:
                th = k32.OpenThread(0x0002, False, te.th32ThreadID)   # THREAD_SUSPEND_RESUME
                if th:
                    if k32.ResumeThread(th) != 0xFFFFFFFF:
                        resumed = True
                    k32.CloseHandle(th)
            ok = k32.Thread32Next(snap, ctypes.byref(te))
    finally:
        k32.CloseHandle(snap)
    return resumed


def _run_in_job(argv: list[str], **kw):
    """Windows only: run the child inside a Job Object with KILL_ON_JOB_CLOSE so a timeout terminates
    grandchildren (e.g. ffmpeg started by yt-dlp) together with the direct child."""
    import ctypes
    from ctypes import wintypes

    class _BasicLimit(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class _ExtendedLimit(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimit),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.SetInformationJobObject.restype = wintypes.BOOL
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.AssignProcessToJobObject.restype = wintypes.BOOL
    k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.TerminateJobObject.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    timeout = kw.pop("timeout", None)
    kw.pop("capture_output", None)
    kw["stdout"] = subprocess.PIPE
    kw["stderr"] = subprocess.PIPE
    job = k32.CreateJobObjectW(None, None)
    if job:
        info = _ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            k32.CloseHandle(job)
            job = None
    if job:   # start suspended, join the job, then resume: the child cannot start a grandchild before it is in the job
        kw["creationflags"] = kw.get("creationflags", 0) | 0x00000004   # CREATE_SUSPENDED
    try:
        with subprocess.Popen(argv, **kw) as proc:
            if job:
                try:
                    k32.AssignProcessToJobObject(job, int(proc._handle))
                    if not _resume_threads(k32, proc.pid):
                        raise OSError("could not resume the suspended child process")
                except BaseException:
                    k32.TerminateJobObject(job, 1)
                    proc.terminate()
                    proc.communicate()
                    raise
            try:
                out, err = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                if job:
                    k32.TerminateJobObject(job, 1)
                proc.kill()
                proc.communicate()
                raise
            return subprocess.CompletedProcess(argv, proc.returncode, out, err)
    finally:
        if job:
            k32.CloseHandle(job)


class Runner:
    """One external process at a time, below-normal priority on Windows, a timeout, no shell, a clean env."""

    def __init__(self, runner=subprocess.run, env=None, log=None):
        self.runner, self.env, self.log = runner, child_env(env), (log if log is not None else [])

    def __call__(self, argv, timeout=300, cwd=None) -> dict:
        argv = [str(a) for a in argv]
        kw = dict(capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, shell=False, env=self.env)
        if cwd:
            kw["cwd"] = str(cwd)
        if os.name == "nt":
            kw["creationflags"] = FI.BELOW_NORMAL
        entry = {"tool": Path(argv[0]).stem, "args": len(argv) - 1}
        try:
            p = _run_in_job(argv, **kw) if (os.name == "nt" and self.runner is subprocess.run) else self.runner(argv, **kw)
        except subprocess.TimeoutExpired:
            entry["result"] = f"timeout after {timeout}s"
            self.log.append(entry)
            return dict(ok=False, code=None, out="", err=entry["result"])
        except OSError as exc:
            entry["result"] = type(exc).__name__
            self.log.append(entry)
            return dict(ok=False, code=None, out="", err=f"{type(exc).__name__}: {str(exc)[:200]}")
        entry["result"] = f"exit {p.returncode}"
        self.log.append(entry)
        return dict(ok=p.returncode == 0, code=p.returncode, out=p.stdout or "", err=p.stderr or "")


def _short(msg: str, n: int = 220) -> str:
    msg = re.sub(r"\s+", " ", msg or "").strip()
    return msg[-n:]


# ---- yt-dlp: public videos only ------------------------------------------------------------

def ytdlp_info(url: str, exe: str, run, proxy: str | None = None) -> tuple[str, dict | None, str]:
    r = run([exe, *YTDLP_BASE, *(["--proxy", proxy] if proxy else []), "--dump-single-json", "--skip-download", "--", url], timeout=120)
    if not r["ok"]:
        msg = r["err"] or r["out"]
        return (fnbf_fetch.BLOCKED if LOGIN_RE.search(msg) else fnbf_fetch.UNREACHABLE), None, _short(msg)
    try:
        return fnbf_fetch.OK, json.loads(r["out"]), ""
    except ValueError:
        return fnbf_fetch.UNREACHABLE, None, "yt-dlp gave no metadata"


def public_gate(info: dict, max_seconds: int = MAX_SECONDS) -> tuple[str, str, list]:
    av = info.get("availability")
    if av in ("private", "premium_only", "subscriber_only", "needs_auth"):
        return fnbf_fetch.BLOCKED, f"availability '{av}': not public, FNBF does not log in", []
    if (info.get("age_limit") or 0) >= 18:
        return fnbf_fetch.BLOCKED, "age-restricted: confirming the age needs a login, FNBF does not log in", []
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        return fnbf_fetch.REFUSED, "a live or upcoming stream: check the recording when it is published", []
    if info.get("_type") == "playlist":
        return fnbf_fetch.REFUSED, "a playlist: give the address of one video", []
    notes = []
    if av == "unlisted":
        notes.append("The video is unlisted: anyone with the link can watch it, but the site does not list it.")
    d = info.get("duration") or 0
    if d and d > max_seconds:
        notes.append(f"Only the first {max_seconds // 60} min of {int(d // 60)} min were analysed.")
    return fnbf_fetch.OK, "", notes


def video_meta(info: dict) -> dict:
    up = str(info.get("upload_date") or "")
    published = f"{up[:4]}-{up[4:6]}-{up[6:8]}" if re.fullmatch(r"\d{8}", up) else ""
    keep = ("id", "title", "uploader", "channel", "uploader_url", "channel_url", "duration", "webpage_url", "extractor_key",
            "availability", "thumbnail", "was_live", "live_status")
    out = {k: info.get(k) for k in keep if info.get(k) not in (None, "")}
    out["published"] = published
    if info.get("description"):
        out["description_excerpt"] = str(info["description"])[:400]  # untrusted data
    return out


def ytdlp_download(url: str, exe: str, folder: Path, duration, max_seconds: int, run, proxy: str | None = None) -> tuple[Path | None, str]:
    folder.mkdir(parents=True, exist_ok=True)
    argv = [exe, *YTDLP_BASE, *(["--proxy", proxy] if proxy else []), "-f", YTDLP_FORMAT, "--max-filesize", "200M", "--no-part", "--restrict-filenames", "--no-mtime",
            "-o", str(folder / "media.%(ext)s")]
    if duration and duration > max_seconds:
        argv += ["--download-sections", f"*0-{max_seconds}"]
    r = run(argv + ["--", url], timeout=1200)
    files = sorted(p for p in folder.glob("media.*") if p.suffix.lower() in MEDIA_EXT)
    if not files:
        msg = r["err"] or r["out"]
        return None, ("blocked: " if LOGIN_RE.search(msg) else "") + (_short(msg) or "no file was downloaded")
    return files[0], ""


# ---- ffprobe and ffmpeg --------------------------------------------------------------------

def probe(path: Path, exe: str, run) -> dict:
    r = run([exe, "-v", "error", "-protocol_whitelist", LOCAL_ONLY, "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=90)
    try:
        j = json.loads(r["out"])
    except ValueError:
        return {"error": _short(r["err"]) or "ffprobe failed"}
    fmt = j.get("format") or {}
    streams = j.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)

    def fps(s):
        try:
            n, d = str(s.get("avg_frame_rate") or "0/1").split("/")
            return round(float(n) / float(d), 3) if float(d) else None
        except (ValueError, ZeroDivisionError):
            return None
    tags = {k: str(val)[:120] for k, val in (fmt.get("tags") or {}).items()
            if not re.search(r"gps|location|xyz", k, re.I)}  # no positions: they can point at private persons
    out = {"duration": float(fmt.get("duration") or 0) or None, "size": int(fmt.get("size") or 0) or None,
           "format": fmt.get("format_name"), "tags": dict(list(tags.items())[:20]),
           "video": ({"codec": v.get("codec_name"), "width": v.get("width"), "height": v.get("height"), "fps": fps(v)} if v else None),
           "audio": ({"codec": a.get("codec_name"), "sample_rate": a.get("sample_rate"), "channels": a.get("channels")} if a else None)}
    return out


def parse_frame_meta(text: str, key: str) -> list:
    """Lines written by ffmpeg's metadata=print / ametadata=print: (pts_time, value) pairs."""
    out, t = [], None
    for line in (text or "").splitlines():
        m = re.search(r"pts_time:\s*([-\d.]+)", line)
        if m:
            t = float(m.group(1))
            continue
        m = re.match(r"\s*" + re.escape(key) + r"=(\S+)", line)
        if m and t is not None:
            try:
                val = float(m.group(1))
            except ValueError:
                val = float("-inf")
            out.append((t, val))
    return out


def scene_scores(path: Path, exe: str, work: Path, run, max_seconds: int, *, stage: dict | None = None) -> list:
    work.mkdir(parents=True, exist_ok=True)
    f = work / "scene.txt"
    f.unlink(missing_ok=True)
    r = run([exe, "-hide_banner", "-nostdin", "-loglevel", "error", "-t", str(max_seconds), "-protocol_whitelist", LOCAL_ONLY, "-i", str(path), "-an",
             "-vf", "scale=160:90,select='gte(scene,0)',metadata=print:file=scene.txt", "-f", "null", "-"], timeout=900, cwd=work)
    if not r["ok"]:
        f.unlink(missing_ok=True)
        if stage is not None:
            stage.update(status="failed", detail=_short(r["err"]) or "ffmpeg failed")
        return []
    if not f.is_file():
        if stage is not None:
            stage.update(status="failed", detail="ffmpeg wrote no scene scores")
        return []
    out = parse_frame_meta(f.read_text(encoding="utf-8", errors="replace"), "lavfi.scene_score")
    if stage is not None:
        stage.update(status="ok", samples=len(out))
    return out


def audio_levels(path: Path, exe: str, work: Path, run, max_seconds: int, *, stage: dict | None = None) -> list:
    work.mkdir(parents=True, exist_ok=True)
    f = work / "audio.txt"
    f.unlink(missing_ok=True)
    af = ("aresample=8000,asetnsamples=n=400:p=0,astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=RMS_level,"
          "ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=audio.txt")
    r = run([exe, "-hide_banner", "-nostdin", "-loglevel", "error", "-t", str(max_seconds), "-protocol_whitelist", LOCAL_ONLY, "-i", str(path), "-vn", "-af", af,
             "-f", "null", "-"], timeout=900, cwd=work)
    if not r["ok"]:
        f.unlink(missing_ok=True)
        if stage is not None:
            stage.update(status="failed", detail=_short(r["err"]) or "ffmpeg failed")
        return []
    if not f.is_file():
        if stage is not None:
            stage.update(status="failed", detail="ffmpeg wrote no audio levels")
        return []
    out = parse_frame_meta(f.read_text(encoding="utf-8", errors="replace"), "lavfi.astats.Overall.RMS_level")
    if stage is not None:
        stage.update(status="ok", samples=len(out))
    return out


def keyframes(path: Path, exe: str, frames: Path, run, max_seconds: int, duration, width=None, height=None, *, stage: dict | None = None) -> list:
    """One keyframe at the start, at every scene cut and at least every few seconds. Writes kf_NNNN.jpg
    (640 px wide) and gray.raw (320x180 8-bit, the same frames) for hashing and box detection."""
    frames.mkdir(parents=True, exist_ok=True)
    for old in frames.glob("kf_*.jpg"):
        old.unlink(missing_ok=True)
    (frames / "gray.raw").unlink(missing_ok=True)
    interval = max(2.0, round(min(duration or max_seconds, max_seconds) / MAX_FRAMES, 1))
    sel = f"select='isnan(prev_selected_t)+gt(scene\\,{SCENE_CUT})+gte(t-prev_selected_t\\,{interval})'"
    fc = f"[0:v]{sel},showinfo,split=2[a][b];[a]scale=640:-2[o1];[b]scale={GRAY_W}:{GRAY_H},format=gray[o2]"
    r = run([exe, "-hide_banner", "-nostdin", "-loglevel", "info", "-t", str(max_seconds), "-protocol_whitelist", LOCAL_ONLY, "-i", str(path), "-an",
             "-filter_complex", fc, "-map", "[o1]", "-fps_mode", "vfr", "-frames:v", str(MAX_FRAMES * 2), "-q:v", "4", "kf_%04d.jpg",
             "-map", "[o2]", "-fps_mode", "vfr", "-frames:v", str(MAX_FRAMES * 2), "-f", "rawvideo", "gray.raw"], timeout=900, cwd=frames)
    if not r["ok"]:
        for old in frames.glob("kf_*.jpg"):
            old.unlink(missing_ok=True)
        (frames / "gray.raw").unlink(missing_ok=True)
        if stage is not None:
            stage.update(status="failed", detail=_short(r["err"]) or "ffmpeg failed")
        return []
    times = [float(m.group(1)) for m in re.finditer(r"Parsed_showinfo.*?pts_time:\s*([-\d.]+)", r["err"])]
    files = sorted(frames.glob("kf_*.jpg"))
    raw = (frames / "gray.raw").read_bytes() if (frames / "gray.raw").is_file() else b""
    size = GRAY_W * GRAY_H
    jw = 640
    jh = int(round(640 * height / width / 2) * 2) if width and height else 360
    out = []
    for i, f in enumerate(files):
        g = raw[i * size:(i + 1) * size]
        out.append({"file": f.name, "t": round(times[i], 3) if i < len(times) else None, "w": jw, "h": jh,
                    "gray": g if len(g) == size else b""})
    if stage is not None:
        stage.update(status="ok", frames=len(out))
    return out


# ---- picture analysis (pure Python) --------------------------------------------------------

def dhash(gray: bytes, w: int = GRAY_W, h: int = GRAY_H) -> str:
    if len(gray) != w * h:
        return ""
    cells = []
    for r in range(8):
        y0, y1 = r * h // 8, (r + 1) * h // 8
        row = []
        for c in range(9):
            x0, x1 = c * w // 9, (c + 1) * w // 9
            s = sum(sum(gray[y * w + x0:y * w + x1]) for y in range(y0, y1))
            row.append(s / max(1, (y1 - y0) * (x1 - x0)))
        cells.append(row)
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = (bits << 1) | (1 if cells[r][c] > cells[r][c + 1] else 0)
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _runs(flags, min_len: int, gap: int = 2) -> list:
    runs, start, last = [], None, None
    for i, f in enumerate(flags):
        if f:
            if start is None:
                start = i
            elif i - last > gap + 1:
                if last - start + 1 >= min_len:
                    runs.append((start, last))
                start = i
            last = i
    if start is not None and last - start + 1 >= min_len:
        runs.append((start, last))
    return runs


def _ridges(lines, d: int, thr: int, min_len: int) -> list:
    """Thin lines that differ from both sides (a drawn border), not plain steps between two areas."""
    out = []
    for i in range(d, len(lines) - d):
        a, b, c = lines[i - d], lines[i], lines[i + d]
        flags = [(m - p >= thr and m - q >= thr) or (p - m >= thr and q - m >= thr) for p, m, q in zip(a, b, c)]
        out += [(i, s, e) for s, e in _runs(flags, min_len)]
    return out


def find_boxes(gray: bytes, w: int = GRAY_W, h: int = GRAY_H, d: int = 3, thr: int = 35) -> list:
    """Bordered rectangles inside the frame (inset / picture-in-picture candidates): (x0, y0, x1, y1)."""
    if len(gray) != w * h:
        return []
    rows = [gray[y * w:(y + 1) * w] for y in range(h)]
    cols = [gray[x::w] for x in range(w)]
    hl = _ridges(rows, d, thr, int(0.12 * w))
    vl = _ridges(cols, d, thr, int(0.12 * h))

    def covered(x, y0, y1):
        span = max(1, y1 - y0)
        best = 0
        for vx, s, e in vl:
            if abs(vx - x) <= 3:
                best = max(best, min(e, y1) - max(s, y0))
        return best / span >= 0.7
    boxes = []
    for y0, a0, a1 in hl:
        for y1, b0, b1 in hl:
            if y1 - y0 < 0.12 * h or abs(a0 - b0) > 4 or abs(a1 - b1) > 4:
                continue
            x0, x1 = min(a0, b0), max(a1, b1)
            if x0 <= d + 1 or y0 <= d + 1 or x1 >= w - d - 2 or y1 >= h - d - 2:
                continue  # touches the frame edge: a band, a letterbox or the frame itself
            if not 0.02 <= (x1 - x0) * (y1 - y0) / (w * h) <= 0.5:
                continue
            if covered(x0, y0, y1) and covered(x1, y0, y1):
                boxes.append((x0, y0, x1, y1))
    keep = []
    for b in sorted(boxes, key=lambda b: -(b[2] - b[0]) * (b[3] - b[1])):
        if not any(_iou(b, k) > 0.6 for k in keep):
            keep.append(b)
    return keep


def _steps(lines, thr: int, min_len: int) -> list:
    """Plain step edges (one area against another): where a borderless inset meets the picture."""
    out = []
    for i in range(1, len(lines) - 1):
        a, c = lines[i - 1], lines[i + 1]
        flags = [abs(p - q) >= thr for p, q in zip(a, c)]
        out += [(i, s, e) for s, e in _runs(flags, min_len)]
    return out


def _stats(gray: bytes, w: int, x0: int, y0: int, x1: int, y1: int) -> tuple[float, float]:
    vals = [gray[y * w + x] for y in range(y0, y1, 2) for x in range(x0, x1, 2)]
    if not vals:
        return 0.0, 0.0
    m = sum(vals) / len(vals)
    return m, (sum((v - m) ** 2 for v in vals) / len(vals)) ** 0.5


def find_insets(gray: bytes, w: int = GRAY_W, h: int = GRAY_H, thr: int = 30) -> list:
    """Borderless insets: a rectangle closed by step edges on all four sides, inside the frame, whose inside has
    its own content (texture) and differs from the ring of picture around it. Flat shapes (a solid card, a box
    of colour) are not insets. (x0, y0, x1, y1, inside_std)."""
    if len(gray) != w * h:
        return []
    rows = [gray[y * w:(y + 1) * w] for y in range(h)]
    cols = [gray[x::w] for x in range(w)]
    hl = _steps(rows, thr, int(0.15 * w))
    vl = _steps(cols, thr, int(0.15 * h))

    def covered(x, y0, y1):
        best = 0
        for vx, s, e in vl:
            if abs(vx - x) <= 2:
                best = max(best, min(e, y1) - max(s, y0))
        return best / max(1, y1 - y0) >= 0.7
    found = []
    for y0, a0, a1 in hl:
        for y1, b0, b1 in hl:
            if y1 - y0 < 0.15 * h or abs(a0 - b0) > 3 or abs(a1 - b1) > 3:
                continue
            x0, x1 = min(a0, b0), max(a1, b1)
            if x0 <= 3 or y0 <= 3 or x1 >= w - 4 or y1 >= h - 4:
                continue
            if not 0.03 <= (x1 - x0) * (y1 - y0) / (w * h) <= 0.4:
                continue
            if not (covered(x0, y0, y1) and covered(x1, y0, y1)):
                continue
            m_in, s_in = _stats(gray, w, x0 + 3, y0 + 3, x1 - 2, y1 - 2)
            pad = 6
            ring = [_stats(gray, w, max(0, x0 - pad), y0, x0, y1), _stats(gray, w, x1, y0, min(w, x1 + pad), y1),
                    _stats(gray, w, x0, max(0, y0 - pad), x1, y0), _stats(gray, w, x0, y1, x1, min(h, y1 + pad))]
            m_out = sum(r[0] for r in ring) / 4
            if s_in >= 12 and abs(m_in - m_out) >= 10:
                found.append((x0, y0, x1, y1, round(s_in, 1)))
    keep = []
    for b in sorted(found, key=lambda b: -(b[2] - b[0]) * (b[3] - b[1])):
        if not any(_iou(b[:4], k[:4]) > 0.6 for k in keep):
            keep.append(b)
    return keep


def _change(a: bytes, b: bytes, w: int, box) -> tuple[float, float]:
    """Mean absolute change between two frames inside and outside a box (a hint of separate motion)."""
    if len(a) != len(b) or not a:
        return 0.0, 0.0
    x0, y0, x1, y1 = box[:4]
    ins, outs = [], []
    h = len(a) // w
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            d = abs(a[y * w + x] - b[y * w + x])
            (ins if x0 <= x < x1 and y0 <= y < y1 else outs).append(d)
    return (sum(ins) / len(ins) if ins else 0.0), (sum(outs) / len(outs) if outs else 0.0)


def _iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def overlays(frames: list) -> list:
    """Boxes seen in at least two keyframes (or the only one), in keyframe pixels."""
    tracks = []
    for f in frames:
        bordered = find_boxes(f["gray"])
        cands = [(b, "inset box") for b in bordered]
        cands += [(b[:4], "inset region (no border)") for b in find_insets(f["gray"]) if not any(_iou(b[:4], k) > 0.5 for k in bordered)]
        for b, kind in cands:
            t = next((t for t in tracks if _iou(t["b"], b) > 0.6), None)
            if t is None:
                tracks.append({"b": b, "frames": [f], "kind": kind})
            else:
                t["frames"].append(f)
                if kind == "inset box":
                    t["kind"] = kind
    out = []
    for t in tracks:
        if len(t["frames"]) < 2 and len(frames) > 1:
            continue
        x0, y0, x1, y1 = t["b"]
        f0 = t["frames"][0]
        sx, sy = f0["w"] / GRAY_W, f0["h"] / GRAY_H
        motion = [_change(a["gray"], b["gray"], GRAY_W, t["b"]) for a, b in zip(t["frames"], t["frames"][1:])]
        out.append({"kind": t["kind"],
                    "motion": ({"inside": round(sum(m[0] for m in motion) / len(motion), 2),
                                "outside": round(sum(m[1] for m in motion) / len(motion), 2)} if motion else None),
                    "box": [round(x0 * sx), round(y0 * sy), round((x1 - x0) * sx), round((y1 - y0) * sy)],
                    "rel": [round(x0 / GRAY_W, 3), round(y0 / GRAY_H, 3), round((x1 - x0) / GRAY_W, 3), round((y1 - y0) / GRAY_H, 3)],
                    "first": t["frames"][0]["t"], "last": t["frames"][-1]["t"], "frames": [f["file"] for f in t["frames"]]})
    return out


# ---- cuts and audio ------------------------------------------------------------------------

def detect_cuts(scores: list, cut: float = SCENE_CUT, abrupt: float = ABRUPT) -> list:
    vals = [s for _, s in scores]
    out = []
    for i, (t, s) in enumerate(scores):
        if i == 0:
            continue
        if s >= cut:
            out.append({"t": round(t, 2), "score": round(s, 3), "kind": "cut"})
        elif s >= abrupt:
            nb = sorted(vals[max(0, i - 7):i] + vals[i + 1:i + 8])
            med = nb[len(nb) // 2] if nb else 0.0
            if s >= 5 * max(med, 0.004):
                out.append({"t": round(t, 2), "score": round(s, 3), "kind": "abrupt change (possible jump cut)"})
    return out


def audio_events(levels: list, silence_db: float = -50.0, jump_db: float = 6.0) -> list:
    if len(levels) < 4:
        return []
    win = (levels[-1][0] - levels[0][0]) / max(1, len(levels) - 1) or 0.05
    db = [max(v, -120.0) for _, v in levels]
    ev, i, n = [], 0, len(levels)
    mean = lambda xs: sum(xs) / len(xs)  # noqa: E731
    while i < n:
        if db[i] < silence_db:
            j = i
            while j < n and db[j] < silence_db:
                j += 1
            dur = (j - i) * win
            if i > 0 and j < n and 0.1 <= dur <= 2.0:
                before, after = db[max(0, i - 4):i], db[j:j + 4]
                diff = mean(after) - mean(before)
                note = f"{dur:.2f} s of silence inside sound"
                if abs(diff) >= jump_db:
                    note += f"; the level changes by {diff:+.1f} dB across the gap"
                ev.append({"t": round(levels[i][0], 2), "end": round(levels[j][0], 2), "kind": "audio gap", "note": note})
            i = j
        else:
            i += 1
    for k in range(3, n - 3):
        a, b = db[k - 3:k], db[k:k + 3]
        if min(a + b) < silence_db:
            continue
        if max(a) - min(a) <= 2 and max(b) - min(b) <= 2 and abs(mean(b) - mean(a)) >= jump_db:
            if not any(e["kind"] == "audio level jump" and abs(e["t"] - levels[k][0]) < 0.3 for e in ev):
                ev.append({"t": round(levels[k][0], 2), "kind": "audio level jump", "note": f"{mean(b) - mean(a):+.1f} dB"})
    return sorted(ev, key=lambda e: e["t"])


# ---- OCR and transcript (child processes) --------------------------------------------------

WORKER = Path(__file__).with_name("fnbf_media_worker.py")


def run_worker(mode: str, args: list, out_json: Path, run, timeout: int) -> tuple[dict | None, str]:
    try:
        out_json.unlink(missing_ok=True)
    except OSError:
        pass
    r = run([sys.executable, "-B", str(WORKER), mode, str(out_json), *map(str, args)], timeout=timeout)
    if r["ok"] and out_json.is_file():
        try:
            return json.loads(out_json.read_text(encoding="utf-8")), ""
        except (ValueError, OSError):
            pass
    return None, _short(r["err"]) or "the worker gave no result"


# OCR time budget. Measured on the development machine (CPU only, Windows, worker at below-normal priority, 4 keyframes of
# the synthetic fixture): about 75 s per frame when the machine is otherwise idle, and more than 375 s per frame when
# two busy processes per core compete with it (the same 4 frames did not finish in 1500 s). The budget is 150 s per
# frame (twice the idle figure), never below 600 s, never above 3 hours; FNBF_OCR_SECONDS_PER_FRAME overrides the 150.
# A budget cannot make a starved run finish, so running out of it is reported as a failed stage, not as 'no text'.
OCR_SECONDS_PER_FRAME = 150
OCR_BUDGET_MIN, OCR_BUDGET_MAX = 600, 10800


def ocr_budget(n_frames: int, env=None) -> int:
    per = OCR_SECONDS_PER_FRAME
    try:
        per = max(10, min(int((env or {}).get("FNBF_OCR_SECONDS_PER_FRAME") or per), 3600))
    except (TypeError, ValueError):
        pass
    return max(OCR_BUDGET_MIN, min(OCR_BUDGET_MAX, per * max(1, n_frames)))


def ocr_stage(res: dict, n_frames: int, budget: int) -> dict:
    """What the OCR stage did, from the worker's own report. 'no-text' is only said when the engine ran on every frame, raised
    nothing and logged no warning; a frame that failed or came back empty with an engine warning makes the stage 'failed'
    (some frames) or 'failed' (all frames) and is named, so a silent empty result is never presented as a finding."""
    frames = res.get("frames") or {}
    failed = res.get("failed") or {}
    warnings = res.get("warnings") or []
    read = sum(1 for rows in frames.values() if rows)
    missing = max(0, n_frames - len(frames) - len(failed))
    st = {"frames": n_frames, "frames_with_text": read, "budget_seconds": budget, "seconds": res.get("seconds"),
          "frames_failed": len(failed) + missing, "warnings": warnings[:5]}
    if failed or missing:
        st["status"] = "failed"
        st["detail"] = "; ".join(f"{k}: {v}" for k, v in list(failed.items())[:3]) or f"{missing} keyframe(s) were not read"
    elif read == 0 and warnings:
        st["status"] = "failed"
        st["frames_failed"] = n_frames
        st["detail"] = "engine warning and no text: " + "; ".join(str(w) for w in warnings[:3])
    elif read == 0:
        st["status"] = "no-text"
        st["detail"] = "the engine ran on every keyframe without an error and found no text"
    else:
        st["status"] = "ok"
    return st


def ocr_notice(st: dict) -> str:
    if st["status"] == "failed":
        return (f"STAGE FAILED: OCR did not complete ({st.get('detail', '')}; {st.get('frames_failed', st.get('frames'))} of "
                f"{st['frames']} keyframes; time budget {st.get('budget_seconds')} s). On-screen text is NOT checked: this is a failure of the "
                "stage, not a finding that the video has no text. Run it again when the machine is idle.")
    if st["status"] == "no-text":
        return (f"OCR ran on {st['frames']} keyframes without an error and found no on-screen text. That is a result only for these "
                "keyframes: text that appears between them is not seen.")
    return ""


def zone(yc: float, h: float) -> str:
    rel = yc / h if h else 0
    if rel < 0.12:
        return "top"
    if rel >= 0.86:
        return "ticker"
    if rel >= 0.66:
        return "subtitle"
    return "frame"


def ocr_lines(frames: list, ocr: dict, boxes: list) -> list:
    """Per keyframe: OCR boxes -> lines by zone; then the same text across frames merged (first and last seen)."""
    tracks: dict = {}
    for f in frames:
        items = []
        for it in ocr.get(f["file"], []):
            pts = it.get("box") or []
            if not pts or not str(it.get("text", "")).strip():
                continue
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            items.append({"x0": min(xs), "x1": max(xs), "y0": min(ys), "y1": max(ys), "text": str(it["text"]).strip(),
                          "score": float(it.get("score") or 0)})
        items.sort(key=lambda b: ((b["y0"] + b["y1"]) / 2, b["x0"]))
        lines: list = []
        for b in items:
            hgt = max(1, b["y1"] - b["y0"])
            yc = (b["y0"] + b["y1"]) / 2
            ln = next((ln for ln in lines if abs(ln["yc"] - yc) < 0.5 * hgt and 0 <= b["x0"] - ln["x1"] < hgt), None)
            if ln:
                ln.update(text=ln["text"] + " " + b["text"], x1=b["x1"], score=min(ln["score"], b["score"]))
            else:
                lines.append(dict(b, yc=yc))
        tz = []
        for ln in lines:
            z = zone(ln["yc"], f["h"])
            inside = next((o for o in boxes if f["file"] in o["frames"] and o["box"][0] <= ln["x0"] <= o["box"][0] + o["box"][2]
                           and o["box"][1] <= ln["yc"] <= o["box"][1] + o["box"][3]), None)
            if inside:
                z = "overlay"
            tz.append((z, ln))
        subs = [ln for z, ln in tz if z == "subtitle"]
        merged = [("subtitle", {"text": " ".join(ln["text"] for ln in subs), "score": min(ln["score"] for ln in subs)})] if subs else []
        for z, ln in merged + [(z, ln) for z, ln in tz if z != "subtitle"]:
            key = (z, re.sub(r"[\W_]+", "", ln["text"].lower()))
            if not key[1]:
                continue
            tr = tracks.setdefault(key, {"text": ln["text"], "zone": z, "first": f["t"], "last": f["t"], "frames": [], "score": ln["score"]})
            tr["last"] = f["t"]
            tr["frames"].append(f["file"])
            tr["score"] = max(tr["score"], ln["score"])
    return sorted(tracks.values(), key=lambda t: (t["first"] or 0, t["zone"]))


def _span(first, last, times: list, edits: list) -> tuple[float, float]:
    """Estimated on-screen span: from the first frame that shows the text (or a cut just before it) to the next
    keyframe or cut after the last one."""
    prev = max([t for t in times if t < first] or [first])
    nxt = min([t for t in times if t > last] or [last + 2.0])
    cut_in = [e["t"] for e in edits if prev < e["t"] <= first]
    cut_out = [e["t"] for e in edits if last < e["t"] <= nxt]
    return (min(cut_in) if cut_in else first), (min(cut_out) if cut_out else nxt)


# ---- claims and hints ----------------------------------------------------------------------

def _tok(s: str) -> list:
    return re.findall(r"[\w'’]+", (s or "").lower().replace("’", "'"))


def removed_words(longer: list, shorter: list):
    """The words dropped from the longer text to get the shorter one (an in-order subsequence), or None."""
    i, removed = 0, []
    for w in longer:
        if i < len(shorter) and w == shorter[i]:
            i += 1
        else:
            removed.append(w)
    return removed if i == len(shorter) else None


def _norm(s: str) -> str:
    return re.sub(r"[\W_]+", "", (s or "").lower())


def _merge_spans(apps: list) -> list:
    out: list = []
    for a in sorted(apps, key=lambda a: (a["source"], a["start"] or 0)):
        if out and out[-1]["source"] == a["source"] and (a["start"] or 0) <= (out[-1]["end"] or 0) + 0.05:
            out[-1]["end"] = max(out[-1]["end"] or 0, a["end"] or 0)
        else:
            out.append(dict(a))
    return sorted(out, key=lambda a: a["start"] or 0)


def _ts(t) -> str:
    if t is None:
        return "?"
    m, s = divmod(float(t), 60)
    return f"{int(m)}:{s:04.1f}"


def split_speaker(text: str):
    t = NEWS_PREFIX.sub("", text.strip())
    m = SPEAKER_LINE.match(t)
    if not m or len(m.group(2).split()) < 3 or m.group(1).lower().startswith("http"):
        return None
    words = m.group(1).split()
    if len(words) > 5 or not all(w[:1].isupper() or w.lower() in NAME_PARTICLES for w in words):
        return None  # "FNBF test video: ..." is a caption, not a speaker
    return m.group(1).strip(), m.group(2).strip()


def build_claims(items: list, max_claims: int, edits: list) -> list:
    import fnbf_check  # late import: fnbf_check imports this module lazily too
    quotes, rest = {}, []
    labels = {_norm(it["text"]) for it in items if it.get("zone") == "top"}
    for it in items:
        sp = split_speaker(it["text"]) if it["source"] != "transcript" else None
        if sp:
            key = (sp[0].lower(), " ".join(_tok(sp[1])))
            if key in quotes:
                quotes[key]["also"].append(it)
            else:
                quotes[key] = {"item": it, "speaker": sp[0], "words": sp[1], "also": []}
        elif it.get("zone") != "top" and _norm(it["text"]) not in labels:
            rest.append(it)
    claims = []
    for q in quotes.values():
        it, kind = q["item"], fnbf_claims.speaker_kind(q["speaker"], q["words"])
        c = fnbf_schema.new_claim("C0", f'{q["speaker"]}: "{q["words"]}"', "QUOTE")
        c["quote"] = q["words"]
        c["location"] = f"{it['source']} {_ts(it['start'])}-{_ts(it['end'])}"
        c["attribution"] = {"speaker": q["speaker"], "verb": "on screen", "resolved": True, "status": "", "speaker_kind": kind}
        c["centrality"] = 3 if it.get("zone") == "subtitle" else 2
        c["media"] = media_ref(it, q["also"])
        if kind == "private":
            fnbf_schema.make_context_only(c, "a private person's words (witness, relative, resident): context for the story, not a claim to judge")
        claims.append(c)
    room = max(0, max_claims - len(claims))
    if rest and room:
        sel, _ = fnbf_check.select_claims("", [it["text"] for it in rest], room)
        for c in sel:
            m = re.match(r"paragraph (\d+)", c.get("location", ""))
            it = rest[int(m.group(1)) - 1] if m else None
            if it is None:
                continue
            c["location"] = f"{it['source']} {_ts(it['start'])}-{_ts(it['end'])}"
            c["media"] = media_ref(it, [])
            claims.append(c)
    claims.sort(key=lambda c: (c["media"]["start"] or 0))
    claims = claims[:max_claims]
    for n, c in enumerate(claims, 1):
        c["id"] = f"C{n}"
        c["media"]["context"] = context_window(c, items)
    return claims


def media_ref(it: dict, also: list) -> dict:
    return {"start": it["start"], "end": it["end"], "source": it["source"], "zone": it.get("zone", ""),
            "frame": (it.get("frames") or [None])[0],
            "also": _merge_spans([{"start": a["start"], "end": a["end"], "source": a["source"], "zone": a.get("zone", "")} for a in also])}


def context_window(claim: dict, items: list, window: float = CONTEXT_WINDOW) -> dict:
    s, e = claim["media"]["start"] or 0, claim["media"]["end"] or 0
    norm = " ".join(_tok(claim.get("quote") or claim["text"]))

    def pick(cond):
        out = []
        for it in items:
            if it.get("zone") == "top" or " ".join(_tok(it["text"])).endswith(norm):
                continue
            if cond(it):
                out.append({"start": it["start"], "end": it["end"], "source": it["source"], "text": it["text"][:240]})
        return out
    return {"window_s": window,
            "before": sorted(pick(lambda it: it["end"] <= s + 0.01 and it["end"] >= s - window), key=lambda x: -(x["end"] or 0)),
            "after": pick(lambda it: it["start"] >= e - 0.01 and it["start"] <= e + window)}


def edits_between(edits: list, a: float, b: float) -> list:
    return [e for e in edits if a <= e["t"] <= b]


def quote_hints(claims: list, items: list, edits: list, boxes: list) -> list:
    hints = []
    for c in claims:
        if c.get("claim_type") != "QUOTE":
            continue
        m = c["media"]
        words = _tok(c.get("quote"))
        hs = []
        for it in items:
            if it["start"] is None or m["start"] is None or it["start"] >= m["start"]:
                continue
            sp = split_speaker(it["text"])
            longer = _tok(sp[1] if sp else it["text"])
            if len(words) < 3 or len(longer) < len(words) + 2:
                continue
            removed = removed_words(longer, words)
            if removed is None:
                continue
            neg = [w for w in removed if w in NEG]
            hs.append({"kind": "SHORTER_VERSION_OF_EARLIER_WORDS", "suggests": "OUT_OF_CONTEXT_QUOTE",
                       "earlier": {"text": it["text"][:300], "start": it["start"], "end": it["end"], "source": it["source"]},
                       "removed": removed, "negation_removed": bool(neg),
                       "note": (f"The same words appear earlier ({_ts(it['start'])}) in a longer form; {len(removed)} word(s) are missing here"
                                + (f", including {', '.join(repr(w) for w in neg)}, which can reverse the meaning" if neg else "") + ".")})
        inside = [e for e in edits if (m["start"] or 0) + 0.25 < e["t"] < (m["end"] or 0) - 0.25]
        if inside:
            hs.append({"kind": "EDIT_INSIDE_QUOTE", "suggests": "EDITED_MEDIA", "edits": inside,
                       "note": "A cut or an audio discontinuity falls inside the quoted words: they may be joined from separate takes."})
        near = [e for e in edits_between(edits, (m["start"] or 0) - 1.5, (m["start"] or 0) + 0.25) +
                edits_between(edits, (m["end"] or 0) - 0.25, (m["end"] or 0) + 1.5) if e not in inside]
        if near and hs:
            hs.append({"kind": "EDIT_AT_QUOTE_BOUNDARY", "suggests": "MISSING_CONTEXT", "edits": near,
                       "note": "The quote starts or ends at a cut: check what was said just before and after in the full recording."})
        for o in boxes:
            for app in [m] + m.get("also", []):
                if app.get("zone") in ("ticker", "overlay") and o["first"] is not None and app["start"] is not None and \
                        o["first"] - 2.5 <= app["start"] <= (o["last"] or o["first"]) + 0.5:
                    hs.append({"kind": "QUOTE_IN_NEWS_OVERLAY", "suggests": "MISSING_CONTEXT",
                               "note": f"The words are repeated in a {app['zone']} next to an inset box ({_ts(o['first'])}-{_ts(o['last'])}): "
                                       "a news graphic can present a shortened quote as the full statement."})
                    break
        if hs:
            c["hints"] = hs
            c["checks"]["context"] = {"status": "NOT_RUN", "note": f"{len(hs)} automatic media hint(s); a human must compare the full recording"}
            hints += [{"claim": c["id"], **h} for h in hs]
    return hints


def reverse_image_plan(frames: list, cuts: list, thumbnail: str | None = None, limit: int = 6) -> dict:
    cut_t = [c["t"] for c in cuts]
    pref = sorted(frames, key=lambda f: (0 if any(abs((f["t"] or 0) - t) < 0.2 for t in cut_t) else 1, f["t"] or 0))
    chosen = []
    for f in pref:
        if f.get("dhash") and all(hamming(f["dhash"], c["dhash"]) >= 10 for c in chosen):
            chosen.append(f)
        if len(chosen) >= limit:
            break
    plan = {"note": "Manual lookups only: FNBF does not query or scrape these engines. Open the links, or upload the frames yourself, "
                    "and look for copies older than the claimed date or from another place.",
            "frames": [{"file": f["file"], "t": f["t"], "dhash": f["dhash"]} for f in sorted(chosen, key=lambda f: f["t"] or 0)],
            "upload_at": REVERSE_UPLOAD}
    if thumbnail and fnbf_schema._is_http(thumbnail):
        q = urllib.parse.quote(thumbnail, safe="")
        plan["thumbnail"] = {"url": thumbnail, "lookups": {k: v.format(u=q) for k, v in REVERSE_BY_URL.items()}}
    return plan


def earliest_plan(url: str | None, published: str, quotes: list) -> list:
    steps = []
    if url:
        steps.append({"what": "Wayback Machine captures of the video page", "url": f"https://web.archive.org/web/*/{url}"})
        steps.append({"what": "archive.today captures of the video page", "url": f"https://archive.ph/{url}"})
    for q in quotes[:2]:
        query = f'"{q}"' + (f" before:{published}" if published else "")
        steps.append({"what": "news search for the quoted words" + (f" before {published}" if published else ""),
                      "url": "https://www.google.com/search?tbm=nws&q=" + urllib.parse.quote(query)})
        steps.append({"what": "video search for the quoted words", "url": "https://www.youtube.com/results?search_query=" + urllib.parse.quote(f'"{q}"')})
    steps.append({"what": "reverse image search of the keyframes (see the plan above): the oldest copy is the best lead to the original", "url": ""})
    return steps


def provenance(path: Path, tools: dict, run) -> tuple[dict, list, list]:
    info, notices, ai = {}, [], []
    ex = tools.get("exiftool") or {}
    if ex.get("found") and ex.get("path"):
        r = run([ex["path"], "-config", "", "-j", "-G1", "-a", "-s", str(path)], timeout=120)
        try:
            meta = (json.loads(r["out"]) or [{}])[0]
            info["exiftool"] = {k: str(v)[:160] for k, v in meta.items()
                                if re.search(r"date|software|encoder|make|model|creator|history|producer|handler|comment|title", k, re.I)
                                and not re.search(r"gps|location", k, re.I)}
        except (ValueError, IndexError):
            info["exiftool"] = {"error": _short(r["err"]) or "no output"}
    else:
        notices.append(NOTICE["exiftool"])
    c2 = tools.get("c2patool") or {}
    if c2.get("found") and c2.get("path"):
        r = run([c2["path"], str(path)], timeout=120)
        text = (r["out"] or "") + (r["err"] or "")
        if not r["ok"] or "no claim" in text.lower() or "not found" in text.lower():
            info["c2pa"] = "no C2PA manifest found (that proves nothing either way)"
        else:
            gen = re.findall(r'"claim_generator"\s*:\s*"([^"]{1,120})"', text)
            dst = sorted(set(re.findall(r"digitalsourcetype/(\w+)", text, re.I)))
            info["c2pa"] = {"claim_generator": gen[:3], "digital_source_types": dst}
            for d in dst:
                if "algorithmic" in d.lower():
                    ai.append({"signal": f"C2PA digitalSourceType {d}", "tool": "c2patool",
                               "note": "content credentials say the media was made or edited with AI: evidence only, never a verdict"})
    else:
        notices.append(NOTICE["c2patool"])
    return info, notices, ai


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- the whole pass ------------------------------------------------------------------------

def _default_url_guard(url: str) -> str | None:
    """Resolve the host and refuse unless every address is globally routable (DNS: runs before yt-dlp is started)."""
    return fnbf_netguard.url_problem(url, dns=True)


def looks_like_playlist(path: Path) -> bool:
    """A text playlist or manifest saved under a media name (HLS, concat, DASH, ...): ffmpeg would demux it by
    content and follow its entries, so it is refused before ffprobe or ffmpeg see it."""
    try:
        head = Path(path).read_bytes()[:4096]
    except OSError:
        return False
    return head.lstrip(PLAYLIST_SKIP).startswith(PLAYLIST_MARKS)


def run_media(*, folder: Path, url: str | None = None, file: str | None = None, title: str = "", ignore_robots: bool = False,
              http_get=fnbf_fetch.default_get, runner=subprocess.run, tools: dict | None = None, cfg=None, env=None,
              transcribe: bool = True, ocr: bool = True, max_seconds: int = MAX_SECONDS, whisper_model: str | None = None,
              max_claims: int = 20, keep_media: bool = True, url_guard=None) -> dict:
    """Returns {status, report, media, hint}. A downloaded video is kept as evidence (with its sha256) unless
    keep_media is False; a file the user gave is never deleted. Writes frames/, transcript.json and ocr.json into the check folder."""
    env_ = os.environ if env is None else env
    folder = Path(folder).resolve()  # ffmpeg runs inside the frames folder: every path must be absolute
    tools = tools if tools is not None else tool_paths(cfg, env)
    plog: list = []
    run = Runner(runner, env, plog)
    have = lambda n: bool((tools.get(n) or {}).get("found"))  # noqa: E731
    path_of = lambda n: (tools.get(n) or {}).get("path") or n  # noqa: E731
    notices, notes, meta = [], [], {}
    media: dict = {"source": url or (Path(file).name if file else ""), "tools": {n: ("found" if have(n) else "absent") for n in MEDIA_TOOLS},
                   "processes": plog, "notices": notices}

    def stop(status, why, hint=""):
        rep = fnbf_schema.new_report(title or meta.get("title", ""), url or "", "video")
        rep["subject"]["retrieved"] = dt.date.today().isoformat()
        rep["scope_note"] = f"The media could not be analysed: {status} ({why}). No claims were extracted and nothing was guessed."
        rep["limitations"] = [x for x in [hint, *notes, *notices] if x]
        rep["needs_human"] = True
        rep["media"] = dict(media, meta=meta)
        return {"status": status, "report": rep, "media": rep["media"], "hint": hint, "error": why}

    if url:
        bad = fnbf_fetch.url_problem(url) or (url_guard or _default_url_guard)(url)
        if bad:
            return stop(fnbf_fetch.REFUSED, bad)
        if not ignore_robots:
            try:
                ok, note = fnbf_fetch.robots_check(url, http_get)
            except fnbf_fetch.Refusal as exc:   # the guard refused the destination: refuse the whole fetch
                return stop(fnbf_fetch.REFUSED, f"address guard: {exc}")
            if not ok:
                st = fnbf_fetch.robots_status(note)
                what = ("The site's robots.txt disallows automated reading of this page. " if st == fnbf_fetch.ROBOTS else
                        "robots.txt of the site could not be read, so the page was not fetched (this is not the site saying no). ")
                return stop(st, note, what + "Download the video yourself if you may, and run fnbf.py check --file video.mp4; "
                            "or rerun with --ignore-robots (opt-in).")
            if note:
                notes.append(note)
        if not have("yt-dlp"):
            notices.append(NOTICE["yt-dlp"])
            return stop(MISSING, "yt-dlp is not available", NOTICE["yt-dlp"])
        with fnbf_netguard.GuardProxy() as guard:   # yt-dlp resolves and follows redirects itself: its traffic is checked here
            status, info, why = ytdlp_info(url, path_of("yt-dlp"), run, guard.url)
            if guard.refused:
                return stop(fnbf_fetch.REFUSED, f"address guard: {guard.refused[0]}")
            if status != fnbf_fetch.OK:
                return stop(status, why, "The video needs a login, a subscription or an age check, or the site refused the request. "
                            "FNBF does not bypass any of them; give a file you may use, or a public copy." if status == fnbf_fetch.BLOCKED else "")
            meta = video_meta(info)
            status, why, gate_notes = public_gate(info, max_seconds)
            notes += gate_notes
            if status != fnbf_fetch.OK:
                return stop(status, why)
            path, why = ytdlp_download(url, path_of("yt-dlp"), folder / "media", info.get("duration"), max_seconds, run, guard.url)
            if guard.refused:
                return stop(fnbf_fetch.REFUSED, f"address guard: {guard.refused[0]}")
        if path is None:
            return stop(fnbf_fetch.BLOCKED if why.startswith("blocked") else fnbf_fetch.UNREACHABLE, why)
    else:
        path = Path(file or "")
        if not path.is_file():
            return stop(fnbf_fetch.REFUSED, "the media file does not exist")
        path = path.resolve()
        if not path.is_file():
            return stop(fnbf_fetch.REFUSED, "the media file does not exist")
        meta = {"title": path.stem}
    for n in ("ffmpeg", "ffprobe"):
        if not have(n):
            notices.append(NOTICE[n])
    if not have("ffmpeg") or not have("ffprobe"):
        return stop(MISSING, "ffmpeg and ffprobe are needed for any media analysis", " ".join(notices))
    if looks_like_playlist(path):
        return stop(fnbf_fetch.NOT_TEXT, "the file is a text playlist or manifest, not an audio or video file; it is not opened")
    downloaded = bool(url)
    media["file"] = {"name": path.name, "sha256": sha256(path), "bytes": path.stat().st_size, "downloaded": downloaded, "kept": True}
    pr = probe(path, path_of("ffprobe"), run)
    media["probe"] = pr
    if pr.get("error") or not (pr.get("video") or pr.get("audio")):
        return stop(fnbf_fetch.NOT_TEXT, "not a readable audio or video file: " + str(pr.get("error", "no streams")))
    duration = pr.get("duration") or meta.get("duration")
    work = folder / "frames"
    stages: dict = {}
    if pr.get("video"):
        stages["scene"] = {}
        scores = scene_scores(path, path_of("ffmpeg"), work, run, max_seconds, stage=stages["scene"])
        if stages["scene"].get("status") == "failed":
            notices.append(f"STAGE FAILED: scene-cut detection did not complete ({stages['scene'].get('detail', '')}). Picture cuts are NOT checked.")
    else:
        scores = []
    cuts = detect_cuts(scores)
    if pr.get("audio"):
        stages["audio"] = {}
        levels = audio_levels(path, path_of("ffmpeg"), work, run, max_seconds, stage=stages["audio"])
        if stages["audio"].get("status") == "failed":
            notices.append(f"STAGE FAILED: audio-level analysis did not complete ({stages['audio'].get('detail', '')}). Audio gaps and jumps are NOT checked.")
    else:
        levels = []
    aud = audio_events(levels)
    if pr.get("video"):
        stages["keyframes"] = {}
        frames = keyframes(path, path_of("ffmpeg"), work, run, max_seconds, duration,
                           (pr.get("video") or {}).get("width"), (pr.get("video") or {}).get("height"), stage=stages["keyframes"])
        if stages["keyframes"].get("status") == "failed":
            notices.append(f"STAGE FAILED: keyframe extraction did not complete ({stages['keyframes'].get('detail', '')}). No OCR and no inset detection.")
        elif not frames:
            notices.append("ffmpeg produced no keyframes, so no OCR and no inset detection (see media.processes).")
    else:
        frames = []
    for f in frames:
        f["dhash"] = dhash(f["gray"])
    boxes = overlays(frames)
    edits = sorted(cuts + aud, key=lambda e: e["t"])
    times = [f["t"] for f in frames if f["t"] is not None]
    for o in boxes:
        if o["first"] is not None:
            o["first"], o["last"] = (round(x, 2) for x in _span(o["first"], o["last"], times, cuts))
    raw = work / "gray.raw"
    if raw.is_file():
        raw.unlink()  # an intermediate file written by this run; the hashes are in the report
    items: list = []
    if frames and ocr and have("rapidocr"):
        budget = ocr_budget(len(frames), env_)
        res, why = run_worker("ocr", [work], folder / "ocr.json", run, timeout=budget)
        if res is None:
            stages["ocr"] = {"status": "failed", "frames": len(frames), "budget_seconds": budget, "detail": why}
        else:
            for ln in ocr_lines(frames, res.get("frames", {}), boxes):
                s, e = _span(ln["first"], ln["last"], times, cuts)
                items.append({"text": ln["text"], "start": round(s, 2), "end": round(e, 2), "source": f"ocr {ln['zone']}",
                              "zone": ln["zone"], "frames": ln["frames"], "score": round(ln["score"], 3)})
            stages["ocr"] = ocr_stage(res, len(frames), budget)
        if stages["ocr"]["status"] != "ok":
            notices.append(ocr_notice(stages["ocr"]))
    elif frames and ocr:
        notices.append(NOTICE["rapidocr"])
        stages["ocr"] = {"status": "skipped", "frames": len(frames), "detail": "rapidocr not installed"}
    transcript = None
    if pr.get("audio") and transcribe and have("faster-whisper"):
        model = whisper_model or env_.get("FNBF_WHISPER_MODEL") or "small"
        transcript, why = run_worker("asr", [path, model], folder / "transcript.json", run, timeout=3600)
        if transcript is None:
            notices.append("Transcription failed (the model must be in the local cache; FNBF never downloads it silently): " + why)
        else:
            dropped = 0
            for sg in transcript.get("segments", []):
                ws = sg.get("words") or []
                if sg.get("no_speech_prob", 0) >= 0.6 or (ws and max(w.get("probability", 0) for w in ws) < 0.3):
                    dropped += 1  # typical speech-recognition hallucination on music, tones or silence
                    continue
                if sg.get("text", "").strip() and sg.get("start", 0) <= max_seconds:
                    items.append({"text": sg["text"].strip(), "start": round(sg["start"], 2), "end": round(sg["end"], 2),
                                  "source": "transcript", "zone": "speech"})
                ws = sg.get("words") or []
                for w0, w1 in zip(ws, ws[1:]):
                    if w1["start"] - w0["end"] >= 0.7:
                        edits.append({"t": round(w0["end"], 2), "kind": "pause inside a spoken sentence",
                                      "note": f"{w1['start'] - w0['end']:.1f} s between words"})
            edits.sort(key=lambda e: e["t"])
            if dropped:
                notes.append(f"{dropped} transcript segment(s) dropped as likely hallucinations (no speech detected or very low word confidence).")
            transcript["kept_segments"] = len(transcript.get("segments", [])) - dropped
    elif pr.get("audio") and transcribe:
        notices.append(NOTICE["faster-whisper"])
    items.sort(key=lambda it: (it["start"], it["source"]))
    claims = build_claims(items, max_claims, edits) if items else []
    hints = quote_hints(claims, items, edits, boxes)
    ticker = [it for it in items if it.get("zone") == "ticker" and len(it.get("frames", [])) >= 2]
    for o in boxes:
        txt = [it["text"] for it in items if it.get("zone") == "overlay" and o["first"] is not None and it["start"] <= (o["last"] or 0) + 0.5
               and it["end"] >= o["first"] - 0.5]
        o["text"] = txt[:4]
        hints.append({"kind": "PICTURE_IN_PICTURE", "suggests": "MISSING_CONTEXT / RECYCLED_MEDIA",
                      "box": o["box"], "start": o["first"], "end": o["last"],
                      "detector": o["kind"], "motion": o.get("motion"),
                      "note": f"An {o['kind']} ({o['box'][2]}x{o['box'][3]} px at {o['box'][0]},{o['box'][1]}) is on screen {_ts(o['first'])}-{_ts(o['last'])}"
                              + (f" with the text {', '.join(repr(t) for t in o['text'])}" if o["text"] else "")
                              + ": the inset and the main picture may come from different times or places. Check both separately."})
    if ticker:
        hints.append({"kind": "NEWS_TICKER", "suggests": "check the ticker text as a separate claim",
                      "lines": [{"text": t["text"], "start": t["start"], "end": t["end"]} for t in ticker],
                      "note": "A news ticker or lower-third repeats text on screen; tickers often shorten quotes."})
    prov, pnotes, ai = provenance(path, tools, run)
    notices += pnotes
    tags = " ".join(str(v) for v in (pr.get("tags") or {}).values()).lower()
    ai += [{"signal": f"metadata mentions '{t}'", "tool": "ffprobe", "note": "a tag can be added or removed by anyone: evidence only, never a verdict"}
           for t in AI_TAGS if t in tags]
    for f in frames:
        f.pop("gray", None)
    quotes = [c["quote"] for c in sorted(claims, key=lambda c: -len(c.get("hints") or [])) if c.get("claim_type") == "QUOTE" and c.get("quote")]
    media.update(stages=stages, meta=meta, duration=duration, cuts=cuts, audio_events=aud, edits=len(edits), keyframes=frames,
                 overlays=boxes, ocr_lines=len([i for i in items if i["source"].startswith("ocr")]),
                 transcript=({"language": transcript.get("language"), "segments": len(transcript.get("segments", [])),
                              "model": transcript.get("model")} if transcript else None),
                 hints=hints, reverse_image_plan=reverse_image_plan(frames, cuts, meta.get("thumbnail")),
                 earliest_appearance_plan=earliest_plan(url, meta.get("published", ""), quotes),
                 provenance=prov, ai_signals=ai)
    rep = fnbf_schema.new_report(title or meta.get("title") or path.stem, url or "", "video" if pr.get("video") else "audio")
    rep["subject"].update({"author": str(meta.get("uploader") or meta.get("channel") or ""), "published": meta.get("published", ""),
                           "language": (transcript or {}).get("language") or "", "retrieved": dt.date.today().isoformat()})
    rep["scope_note"] = (f"Media analysed by fnbf check: {path.name} ({_ts(duration)}; "
                         f"{len(frames)} keyframes, {len(cuts)} picture cuts, {len(aud)} audio events, "
                         f"{media['ocr_lines']} on-screen text lines, {transcript.get('kept_segments', 0) if transcript else 0} transcript segments).")
    rep["claims"] = claims
    rep["limitations"] = [
        "Draft from fnbf check: claims come from the transcript and on-screen text and none is researched yet (verdicts are UNCHECKED).",
        "Media hints (cuts, audio gaps, shorter versions of earlier words, inset boxes, tickers) are aids for a human reviewer, not findings: "
        "they suggest manipulation codes but never set one. Compare the full original recording before any verdict.",
        "AI-generation signals, when present, are evidence only, never a verdict.",
        "OCR and speech recognition make mistakes; quote the original recording, not the machine text.",
        *notes, *notices]
    rep["needs_human"] = True
    if downloaded and not keep_media:
        try:
            path.unlink()
            media["file"]["kept"] = False
            rep["limitations"].append("The downloaded video was deleted after the analysis (--no-keep-media); its sha256 is in the report.")
        except OSError:
            pass
    elif downloaded:
        rep["limitations"].append("The downloaded video is kept in the check folder as evidence (media/); --no-keep-media deletes it after the analysis.")
    rep["media"] = media
    return {"status": fnbf_fetch.OK, "report": rep, "media": media, "hint": "", "error": ""}
