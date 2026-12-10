"""fnbf_integrations: optional links from FNBF to AIBF, local OSINT tools and the user's skills.

Everything here is optional and fails softly: a missing tool or a missing config is a line in
"fnbf.py doctor", never a crash. Nothing is imported from AIBF (it is called as an external CLI),
no tool is run just to detect it, and no disk is scanned: a tool counts as present only when it is
at an explicitly configured place (env var, integrations.json, the OSINT root, or PATH).

Configuration order: environment variable, then $FNBF_HOME/integrations.json (outside the repo, so
machine paths never enter it), then the built-in default.

Policy (docs/integrations.md, docs/ethics-and-limits.md): the people-search tools (maigret,
OsintHunter) are opt-in per call, only to verify public accounts of public figures or organisations
that a claim is about, never for private persons, never automatic and never in batch.
GPL tools are never bundled: they are external processes only.
Pattern note: the subprocess adapter follows the "external CLI" idea of the sibling AIBF; no AIBF code is used.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

MAX_OUT = 200_000
MAX_ERR = 4_000
AIBF_ALLOWED = ("signals", "fetch", "repo", "doctor")  # read-only evidence commands
SAFE_ENV_KEYS = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA",
                 "LOCALAPPDATA", "COMSPEC", "PATHEXT", "LANG", "LC_ALL")

MAIGRET_BLOCKED = ("--ai", "--web", "--cookies-jar-file", "--force-update", "--db", "--cloudflare-bypass", "--neo4j")
MAIGRET_ALLOWED_VALUE = ("--json", "--site", "--top-sites", "--timeout")
MAIGRET_ALLOWED_FLAG = ("--html",)

# kind: external (a program), module (a Python module), builtin. phase: 1 text, 2 research, 3 video/media.
# wired: the pipeline calls it (Phase 3 media tools, as external processes, all optional). Not wired: registry only.
TOOLS = (
    dict(name="maigret", kind="external", env="FNBF_MAIGRET", rel=("maigret", "maigret.cmd"), path_names=("maigret",),
         phase=2, optin=True, license="MIT",
         steps=("social attribution: does this public account exist and belong to the public figure or organisation a claim names",),
         note="opt-in only; one username per call; queries hundreds of sites from the user's IP"),
    dict(name="osinthunter", kind="external", env="FNBF_OSINTHUNTER", rel=("osinthunter", "osinthunter.cmd"), path_names=("osinthunter",),
         phase=2, optin=True, license="MIT",
         steps=("social and entity attribution for public figures or organisations (local web UI)",),
         note="opt-in only; never the email_accounts module; local UI on 127.0.0.1"),
    dict(name="yt-dlp", kind="external", wired=True, env="FNBF_YTDLP", rel=(), path_names=("yt-dlp",), phase=3, optin=False,
         license="Unlicense", steps=("video intake: public video, captions and metadata",), note="Phase 3, wired: called by fnbf_media as an external process"),
    dict(name="gallery-dl", kind="external", env="FNBF_GALLERYDL", rel=(), path_names=("gallery-dl",), phase=3, optin=False,
         license="GPL-2.0-only", steps=("image and gallery intake from public posts",),
         note="Phase 3, registered not wired; GPL: external process only, never bundled"),
    dict(name="ffmpeg", kind="external", wired=True, env="FNBF_FFMPEG", rel=(), path_names=("ffmpeg",), phase=3, optin=False,
         license="LGPL/GPL build", steps=("video frames and audio extraction",), note="Phase 3, wired: called by fnbf_media as an external process"),
    dict(name="ffprobe", kind="external", wired=True, env="FNBF_FFPROBE", rel=(), path_names=("ffprobe",), phase=3, optin=False,
         license="LGPL/GPL build", steps=("media metadata (duration, streams, creation time)",), note="Phase 3, wired: called by fnbf_media as an external process"),
    dict(name="exiftool", kind="external", wired=True, env="FNBF_EXIFTOOL", rel=(), path_names=("exiftool",), phase=3, optin=False,
         license="Perl/GPL", steps=("image provenance: embedded metadata",), note="Phase 3, wired: called by fnbf_media as an external process"),
    dict(name="c2patool", kind="external", wired=True, env="FNBF_C2PATOOL", rel=(), path_names=("c2patool",), phase=3, optin=False,
         license="MIT/Apache-2.0", steps=("image and video provenance: C2PA content credentials",), note="Phase 3, wired: called by fnbf_media as an external process"),
    dict(name="rapidocr", kind="module", wired=True, module="rapidocr", phase=3, optin=False, license="Apache-2.0",
         steps=("OCR of frames and screenshots",), note="Python module, run in a child process by fnbf_media_worker; Phase 3, wired"),
    dict(name="faster-whisper", kind="module", wired=True, module="faster_whisper", phase=3, optin=False, license="MIT",
         steps=("speech to text for video and audio",), note="Python module, run in a child process by fnbf_media_worker; Phase 3, wired"),
    dict(name="gitleaks", kind="external", env="FNBF_GITLEAKS", rel=(), path_names=("gitleaks",), phase=1, optin=False,
         license="MIT", steps=("repo hygiene only (secret scan before a commit); not a fact-checking step",), note="development tool"),
)

# Skills the analyst may hand a sub-task to. Names and descriptions are read from each SKILL.md; nothing is executed.
# Cutting a clip or extracting audio needs no skill: plain ffmpeg and ffprobe commands are in docs/media.md.
SKILL_HANDOFFS = (
    dict(skill="ai-influencer-bullshit-firewall", fnbf_step="claims about a tool, repo or hack that an AI influencer hypes",
         when="the claim is 'this repo/tool does X' behind a social post: AIBF inspects the repo offline and rates the hype"),
    dict(skill="pdf", fnbf_step="source reading (check returns NOT_TEXT for a PDF)",
         when="a primary source is a PDF: extract its text and tables, then quote from it"),
    dict(skill="playwright-cli", fnbf_step="reading a public page that needs scripts to render",
         when="check returns NO_TEXT on a public page; never to log in, pass a paywall or solve a CAPTCHA"),
)


def home(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("FNBF_HOME") or (Path.home() / ".fnbf"))


def config_path(env=None) -> Path:
    return home(env) / "integrations.json"


def load_config(env=None, path=None) -> dict:
    """Read integrations.json (optional). A broken file is reported, never raised."""
    p = Path(path) if path else config_path(env)
    cfg: dict = {"tools": {}, "handoffs": []}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return cfg
    except (OSError, ValueError) as exc:
        cfg["config_error"] = f"{p.name}: {type(exc).__name__}"
        return cfg
    if not isinstance(raw, dict):
        cfg["config_error"] = f"{p.name}: not a JSON object"
        return cfg
    for key in ("aibf", "osint_root", "skills_dir"):
        if isinstance(raw.get(key), str) and raw[key].strip():
            cfg[key] = raw[key].strip()
    if isinstance(raw.get("tools"), dict):
        cfg["tools"] = {str(k): v for k, v in raw["tools"].items() if isinstance(v, str) and v.strip()}
    if isinstance(raw.get("handoffs"), list):
        cfg["handoffs"] = [h for h in raw["handoffs"] if isinstance(h, dict) and isinstance(h.get("skill"), str)]
    return cfg


def osint_root(cfg=None, env=None):
    """(Path or None, source). Only from FNBF_OSINT_ROOT or integrations.json; no built-in default.
    The root is only ever read: one level of names, existence checks."""
    env = os.environ if env is None else env
    cfg = cfg or {}
    if env.get("FNBF_OSINT_ROOT"):
        return Path(env["FNBF_OSINT_ROOT"]), "env"
    if cfg.get("osint_root"):
        return Path(cfg["osint_root"]), "config"
    return None, "none"


def osint_listing(root, limit=60) -> list:
    """Top-level names of the OSINT root, nothing deeper."""
    try:
        return sorted(e.name for e in os.scandir(root))[:limit]
    except OSError:
        return []


def _is_file(p) -> bool:
    try:
        return Path(p).is_file()
    except OSError:
        return False


def _is_windows() -> bool:
    return os.name == "nt"


def detect(tool, cfg=None, env=None, which=shutil.which, find_spec=importlib.util.find_spec) -> dict:
    """Is this tool present at an explicit place? Never runs it."""
    env = os.environ if env is None else env
    cfg = cfg or {}
    out = dict(name=tool["name"], kind=tool["kind"], found=False, path=None, via=None, phase=tool["phase"],
               optin=tool["optin"], steps=list(tool["steps"]), license=tool["license"], wired=bool(tool.get("wired")), note=tool.get("note", ""))
    if tool["kind"] == "module":
        try:
            spec = find_spec(tool["module"])
        except (ImportError, ValueError):
            spec = None
        if spec is not None:
            out.update(found=True, via="python", path=None)
        return out
    candidates = []
    if env.get(tool["env"]):
        candidates.append((env[tool["env"]], "env"))
    if cfg.get("tools", {}).get(tool["name"]):
        candidates.append((cfg["tools"][tool["name"]], "config"))
    root, _src = osint_root(cfg, env)
    if root is not None and tool["rel"]:
        if tool["rel"][-1].endswith(".cmd"):   # the launcher is a plain executable outside Windows
            plain = str(Path(root).joinpath(*tool["rel"][:-1], tool["rel"][-1][:-4]))
            cmd = str(Path(root).joinpath(*tool["rel"]))
            for cand in ((cmd, plain) if _is_windows() else (plain, cmd)):
                candidates.append((cand, "osint-root"))
        else:
            candidates.append((str(Path(root).joinpath(*tool["rel"])), "osint-root"))
    for value, via in candidates:
        if _is_file(value):
            out.update(found=True, path=str(value), via=via)
            return out
    for n in tool["path_names"]:
        hit = which(n)
        if hit:
            out.update(found=True, path=hit, via="path")
            return out
    return out


def registry(cfg=None, env=None, **kw) -> list:
    return [detect(t, cfg, env, **kw) for t in TOOLS]


def _frontmatter(text: str) -> dict:
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    meta, key = {}, None
    for ln in lines[1:]:
        if ln.strip() == "---":
            break
        if ln[:1] in (" ", "\t") and key:
            meta[key] = (meta[key] + " " + ln.strip()).strip()
            continue
        if ":" in ln:
            k, _, v = ln.partition(":")
            key = k.strip()
            v = v.strip()
            meta[key] = "" if v in (">", ">-", "|", "|-") else v.strip("'\"")
    return meta


def skills_dir(cfg=None, env=None) -> Path:
    env = os.environ if env is None else env
    cfg = cfg or {}
    return Path(env.get("FNBF_SKILLS_DIR") or cfg.get("skills_dir") or (Path.home() / ".claude" / "skills"))


def skills_report(cfg=None, env=None) -> list:
    """Name and short description per handoff skill. SKILL.md is read, never executed."""
    cfg = cfg or {}
    base = skills_dir(cfg, env)
    rows = []
    for h in list(SKILL_HANDOFFS) + list(cfg.get("handoffs", [])):
        name = str(h["skill"])
        if "/" in name or "\\" in name or name.startswith("."):
            continue
        f = base / name / "SKILL.md"
        desc, found = "", False
        try:
            meta = _frontmatter(f.read_text(encoding="utf-8", errors="replace"))
            found, desc = True, meta.get("description", "")
        except OSError:
            pass
        rows.append(dict(skill=name, found=found, description=desc[:160], when=str(h.get("when", "")),
                         fnbf_step=str(h.get("fnbf_step", ""))))
    return rows


# ---- AIBF as an external CLI -------------------------------------------------------------

def aibf_script(cfg=None, env=None):
    env = os.environ if env is None else env
    cfg = cfg or {}
    value, via = (env.get("FNBF_AIBF"), "env") if env.get("FNBF_AIBF") else (cfg.get("aibf"), "config")
    if not value:
        return None, None
    p = Path(value)
    if p.is_dir():
        for rel in (("skills", "ai-influencer-bullshit-firewall", "scripts", "aibf.py"), ("scripts", "aibf.py"), ("aibf.py",)):
            if _is_file(p.joinpath(*rel)):
                return p.joinpath(*rel), via
        return None, via
    return (p, via) if _is_file(p) else (None, via)


def _child_env(env, aibf_home: Path) -> dict:
    child = {k: env[k] for k in SAFE_ENV_KEYS if k in env}  # no tokens, no keys: only what Python needs
    child.update(AIBF_HOME=str(aibf_home), PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return child


def run_aibf(args, cfg=None, env=None, timeout=120, runner=subprocess.run) -> dict:
    """Run one allowed AIBF command and return its output as UNTRUSTED evidence (never a verdict)."""
    env = os.environ if env is None else env
    cfg = cfg if cfg is not None else load_config(env)
    args = [str(a) for a in args]
    if not args or args[0] not in AIBF_ALLOWED:
        return dict(ok=False, status="NOT_ALLOWED", hint="allowed: " + ", ".join(AIBF_ALLOWED), untrusted=True)
    script, via = aibf_script(cfg, env)
    if script is None:
        return dict(ok=False, status="NOT_CONFIGURED", untrusted=True,
                    hint="set FNBF_AIBF (or 'aibf' in integrations.json) to the AIBF skill folder or aibf.py; AIBF is optional")
    state = home(env) / "aibf"
    try:
        state.mkdir(parents=True, exist_ok=True)
        proc = runner([sys.executable, "-B", str(script), *args], cwd=str(state), env=_child_env(env, state),
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, shell=False)
    except subprocess.TimeoutExpired:
        return dict(ok=False, status="TIMEOUT", untrusted=True, hint=f"AIBF took longer than {timeout}s")
    except OSError as exc:
        return dict(ok=False, status="FAILED", untrusted=True, hint=type(exc).__name__)
    out = (proc.stdout or "")[:MAX_OUT]
    parsed = None
    try:
        parsed = json.loads(out)
    except ValueError:
        pass
    return dict(ok=proc.returncode == 0, status="OK" if proc.returncode == 0 else "FAILED", exit=proc.returncode, via=via,
                stdout=out, stderr=(proc.stderr or "")[:MAX_ERR], json=parsed, untrusted=True)


def aibf_evidence(result: dict) -> dict:
    """Shape an AIBF result as a note the analyst may cite. It is a lead, not a FNBF verdict."""
    text = (result.get("stdout") or "").strip().replace("\n", " ")
    return dict(source="AIBF (external CLI)", kind="tool-output", untrusted=True, status=result.get("status"),
                summary=text[:300], rule="evidence only: re-check against the page itself before citing")


# ---- opt-in OSINT: a launch plan, never an execution ----------------------------------------

def launch_plan(name, args, cfg=None, env=None, allow_optin=False) -> dict:
    """Build the argv for a registered tool, or say why not. Nothing is executed here."""
    env = os.environ if env is None else env
    cfg = cfg or {}
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if tool is None:
        return dict(ok=False, reason="unknown tool", argv=None)
    if tool["phase"] == 3 and not tool.get("wired"):
        return dict(ok=False, reason="registered for Phase 3, not wired", argv=None)
    if tool["optin"] and not allow_optin:
        return dict(ok=False, reason="opt-in tool: needs an explicit flag for this single call; never automatic, never in batch", argv=None)
    found = detect(tool, cfg, env)
    if not found["found"] or not found["path"]:
        return dict(ok=False, reason="not available at a configured place", argv=None)
    args = [str(a) for a in args]
    extra_env: dict = {}
    if name == "maigret":
        positional, i = [], 0
        while i < len(args):
            a = args[i]
            if a.startswith("--"):
                base = a.split("=")[0]
                if base in MAIGRET_BLOCKED or (base not in MAIGRET_ALLOWED_VALUE and base not in MAIGRET_ALLOWED_FLAG):
                    return dict(ok=False, reason=f"flag {base} is not allowed", argv=None)
                if base in MAIGRET_ALLOWED_VALUE and "=" not in a:
                    i += 1
            elif a.startswith("-"):
                return dict(ok=False, reason=f"flag {a} is not allowed", argv=None)
            else:
                positional.append(a)
            i += 1
        if len(positional) != 1 or any(c in positional[0] for c in " ,;@/\\"):
            return dict(ok=False, reason="exactly one username per call (no lists, no email addresses)", argv=None)
    elif name == "osinthunter":
        if any(a != "--no-browser" for a in args):
            return dict(ok=False, reason="only --no-browser is allowed; the email_accounts module is never used", argv=None)
        extra_env = dict(OSINT_DISABLE_KEYRING="1", OTEL_SDK_DISABLED="true", OSINT_DATA_DIR=str(home(env) / "osint-data"))
    return dict(ok=True, reason="", argv=[found["path"], *args], env=extra_env)


# ---- opt-in attribution run -----------------------------------------------------------------

BELOW_NORMAL = 0x00004000  # Windows priority class; ignored elsewhere


def run_attribution(name, args, *, opt_in=False, subject="", cfg=None, env=None, timeout=300, runner=subprocess.run) -> dict:
    """One opt-in run of maigret for ONE public account of a public figure or organisation. Output is a lead."""
    env = os.environ if env is None else env
    cfg = cfg if cfg is not None else load_config(env)
    if not opt_in:
        return dict(ok=False, status="NOT_OPTED_IN", hint="add --opt-in for this single call; never automatic, never in batch")
    if not subject.strip():
        return dict(ok=False, status="NO_SUBJECT", hint="--subject must name the public figure or organisation the claim is about")
    if name == "osinthunter":
        plan = launch_plan(name, ["--no-browser"], cfg, env, allow_optin=True)
        return dict(ok=False, status="MANUAL", plan=plan,
                    hint="OsintHunter is a local web UI: start it yourself with --no-browser, use only public-account modules, never email_accounts")
    plan = launch_plan(name, args, cfg, env, allow_optin=True)
    if not plan["ok"]:
        return dict(ok=False, status="REFUSED", hint=plan["reason"])
    out_dir = home(env) / "osint"
    out_dir.mkdir(parents=True, exist_ok=True)
    child = {k: env[k] for k in SAFE_ENV_KEYS if k in env}
    child.update(plan.get("env") or {})
    kw = dict(capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, shell=False, env=child, cwd=str(out_dir))
    if os.name == "nt":
        kw["creationflags"] = BELOW_NORMAL
    try:
        proc = runner(plan["argv"], **kw)
    except subprocess.TimeoutExpired:
        return dict(ok=False, status="TIMEOUT", hint=f"{name} took longer than {timeout}s")
    except OSError as exc:
        return dict(ok=False, status="FAILED", hint=type(exc).__name__)
    import datetime as _dt
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = out_dir / f"{stamp}_{name}.txt"
    path.write_text((proc.stdout or "")[:MAX_OUT], encoding="utf-8")
    return dict(ok=proc.returncode == 0, status="OK" if proc.returncode == 0 else "FAILED", output=str(path), untrusted=True,
                subject=subject, note="a lead about a public account; verify on the account page itself before citing")


# ---- doctor ---------------------------------------------------------------------------------

def report_lines(cfg=None, env=None, **kw) -> list:
    env = os.environ if env is None else env
    cfg = cfg if cfg is not None else load_config(env)
    L = ["integrations (all optional):"]
    if cfg.get("config_error"):
        L.append(f"  config      ignored ({cfg['config_error']})")
    elif config_path(env).is_file():
        L.append("  config      integrations.json read")
    else:
        L.append("  config      no integrations.json (defaults only)")
    script, via = aibf_script(cfg, env)
    if script:
        L.append(f"  aibf        found via {via} (called as an external CLI, read-only)")
    else:
        L.append("  aibf        not configured (optional: FNBF_AIBF)")
    root, src = osint_root(cfg, env)
    if root is None:
        L.append("  osint root  not configured (optional: FNBF_OSINT_ROOT or osint_root in integrations.json)")
    else:
        names = osint_listing(root)
        L.append(f"  osint root  {root} ({src}); " + (f"{len(names)} top-level entries: {', '.join(names[:12])}" if names else "not readable or empty"))
    for r in registry(cfg, env, **kw):
        flag = "found" if r["found"] else "absent"
        extra = []
        if r["optin"]:
            extra.append("opt-in only")
        if r["phase"] == 3:
            extra.append("Phase 3, wired" if r["wired"] else "Phase 3, not wired")
        L.append(f"  {r['name']:14} {flag:7} {'via ' + r['via'] if r['via'] else '':14} {', '.join(extra)}")
    base = skills_dir(cfg, env)
    L.append(f"skills ({base.name} folder; names only):")
    for s in skills_report(cfg, env):
        L.append(f"  {s['skill']:34} {'found' if s['found'] else 'absent'}")
    return L
