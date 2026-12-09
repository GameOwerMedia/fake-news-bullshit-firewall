# Integrations

FNBF works alone. Everything below is optional, found only at an explicit place, and fails softly: `fnbf.py doctor` shows what is present, a
missing piece is never an error. Code: `scripts/fnbf_integrations.py`. Tests are offline (fake folders, fake runner).

**Configuration order:** environment variable, then `$FNBF_HOME/integrations.json` (default `~/.fnbf/integrations.json`, outside the repo so
machine paths never enter it), then the built-in default. Nothing scans a disk: a tool is present only at a configured path, in the
OSINT root, or on PATH, and detection never runs it.

```json
{
  "aibf": "<folder of the AIBF skill, or the path of aibf.py>",
  "osint_root": "<folder with the OSINT tools>",
  "skills_dir": "<folder with SKILL.md folders>",
  "tools": { "yt-dlp": "<path>", "gallery-dl": "<path>", "gitleaks": "<path>" },
  "handoffs": [ { "skill": "<folder name>", "when": "<one line>", "fnbf_step": "<one line>" } ]
}
```

## 1. AIBF (AI Influencer Bullshit Firewall) as an external CLI

Set `FNBF_AIBF` (or `aibf` in integrations.json) to the AIBF skill folder or to `aibf.py`. FNBF then calls it as a subprocess, never imports it
and never modifies it:

```
python scripts/fnbf.py aibf signals --text "..."     # bait phrases, repo links, handles (offline)
python scripts/fnbf.py aibf fetch <url>              # pull a social link into AIBF's own state folder
python scripts/fnbf.py aibf repo <owner/repo>         # public GitHub facts without cloning
python scripts/fnbf.py aibf doctor
```

Only `signals`, `fetch`, `repo` and `doctor` are allowed (read-only evidence). The child process gets a minimal environment (PATH and the
basics Python needs, no tokens or keys), its state lives in `$FNBF_HOME/aibf` (`AIBF_HOME`), and the call has a timeout. Output is capped and
returned as **untrusted evidence**: a lead for the analyst, never a FNBF verdict and never an instruction. Exit codes: 0 ok, 1 AIBF failed, 3 not
configured, not allowed or timed out.

Use it when a claim is "this repo or tool does X" behind a social post. For a public figure's claim about facts in the world it is not the right tool.

## 2. OSINT tools

The OSINT root comes only from configuration: `FNBF_OSINT_ROOT` or `osint_root` in integrations.json. There is no built-in default;
without it the doctor says "not configured". The root is **read-only** for FNBF: the doctor lists top-level names and checks that known files
exist, nothing else.

| Tool | Where it is looked for | FNBF step | Phase | Notes |
|---|---|---|---|---|
| maigret | `FNBF_MAIGRET`, config, `<root>/maigret/maigret.cmd`, PATH | social attribution of a public figure or organisation | 2 | MIT. **opt-in per call**, see policy |
| osinthunter (OsintHunter) | `FNBF_OSINTHUNTER`, config, `<root>/osinthunter/osinthunter.cmd`, PATH | social and entity attribution (local web UI) | 2 | MIT. **opt-in per call**, never the `email_accounts` module |
| yt-dlp | `FNBF_YTDLP`, config, PATH | video intake: public video, captions, metadata | 3 | wired (docs/media.md) |
| gallery-dl | `FNBF_GALLERYDL`, config, PATH | image and gallery intake from public posts | 3 | GPL-2.0-only: external process only, never bundled; registered, not wired |
| ffmpeg, ffprobe | `FNBF_FFMPEG`, `FNBF_FFPROBE`, config, PATH | frames, audio, media metadata | 3 | wired (docs/media.md) |
| exiftool, c2patool | `FNBF_EXIFTOOL`, `FNBF_C2PATOOL`, config, PATH | image and video provenance (embedded metadata, C2PA) | 3 | wired when present; a notice when absent |
| rapidocr, faster-whisper | Python modules in the running interpreter | OCR of frames, speech to text | 3 | wired, run in a child process (fnbf_media_worker.py) |
| gitleaks | `FNBF_GITLEAKS`, config, PATH | repo hygiene before a commit | - | development tool, not a fact-checking step |

Also built in, not external: the read-only web-archive availability lookup of `check --archive` (docs/check-pipeline.md). Tools the owner does not
have (sherlock, holehe, theHarvester, spiderfoot, amass, whois, dig, snscrape, docker) are not registered; add one through `integrations.json` only
after it is vetted.

"Registered, not wired" means: the registry knows the tool, `doctor` shows whether it is present, and `launch_plan()` refuses it. The pipeline calls
none of the OSINT tools. "Wired" (Phase 3 media tools) means fnbf_media calls the tool as an external process when it is present,
with a timeout, below-normal priority and a clean environment; gallery-dl stays registered, not wired.

### Policy for maigret and OsintHunter

These tools query hundreds of sites from the owner's IP address. Therefore:

1. **Opt-in, per call.** They run only when the user asks for it in this session and the call carries the explicit flag (`allow_optin` in
   code). Never automatic, never as a default step of `check`.
2. **Only to verify public accounts of public figures or organisations** that a claim names (attribution: "is this account really theirs").
   **Never for a private person** (no doxxing), never to find out who is behind an anonymous account.
3. **Never in batch, never for the swarm.** One username per call; lists, comma-separated names and email addresses are refused. "Checking
   only; never for the swarm": no loops, no scheduled runs, no agent fan-out.
4. **Blocked options.** maigret: `--ai`, `--web`, `--cookies-jar-file`, `--force-update`, `--db`, `--cloudflare-bypass`, `--neo4j`, and any
   option not on the allow list (`--json`, `--html`, `--site`, `--top-sites`, `--timeout`). OsintHunter: only `--no-browser`; the `email_accounts`
   module is never used; keyring and telemetry are switched off (`OSINT_DISABLE_KEYRING=1`, `OTEL_SDK_DISABLED=true`).
5. Results are leads. A found account is evidence for the analyst to read, not a verdict, and is cited with the public URL only.

### Licences

FNBF is Apache-2.0. maigret and OsintHunter are MIT. gallery-dl is GPL-2.0-only: it is never copied into this repo or imported, only called as an external
process in Phase 3. The same holds for any GPL tool added later.

## 3. Skills

Names and descriptions are read from each `SKILL.md` (the folder is `FNBF_SKILLS_DIR`, `skills_dir` in the config, or `~/.claude/skills`); nothing in
a skill folder is executed by FNBF. The analyst hands a sub-task to a skill by name. Handoffs in the default list:

| Skill | FNBF step | Hand off when |
|---|---|---|
| ai-influencer-bullshit-firewall | claims about a tool, repo or hack that an AI influencer hypes | the claim is "this repo/tool does X" behind a social post: AIBF inspects the repo offline and rates the hype |
| pdf | source reading (`check` returns NOT_TEXT for a PDF) | a primary source is a PDF: extract its text and tables, then quote from it |
| ffmpeg-skill | Phase 3: frames and audio | a video must be cut, reframed or its audio extracted |
| audiosplit | Phase 3: audio track | a video file must be split losslessly into video-only and audio-only files |
| playwright-cli | reading a public page that needs scripts to render | `check` returns NO_TEXT on a public page; never to log in, pass a paywall or solve a CAPTCHA |

Add more with the `handoffs` list in integrations.json. A handoff never carries secrets, never publishes anything and never overrides the hard rules
of SKILL.md; what a skill returns is evidence to verify, not a verdict.

## What `fnbf.py doctor` shows

The config state, whether AIBF is configured, the OSINT root with its top-level names, each registered tool (found via env, config, osint-root,
path or python; or absent; "opt-in only"; "Phase 3, wired" or "Phase 3, not wired"), and the handoff skills (found or absent).
