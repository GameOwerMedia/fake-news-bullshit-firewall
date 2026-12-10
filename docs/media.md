# Media pipeline (Phase 3)

`fnbf.py check <video-url>` or `fnbf.py check --file clip.mp4` turns a public video, or a media file the user may use, into a DRAFT
report: claims from the transcript and on-screen text, each with timestamps, the words before and after it, and media hints for
a human reviewer. Code: `scripts/fnbf_media.py` (orchestration, pure-Python picture and audio checks) and
`scripts/fnbf_media_worker.py` (OCR and speech-to-text in a child process).

## Steps

| Step | Tool (optional, external process) | What it gives |
|---|---|---|
| metadata | yt-dlp `--dump-single-json --skip-download` | title, uploader, upload date, duration, availability, thumbnail |
| gate | - | private, members-only, subscriber-only, needs-auth or age-restricted (18+) -> BLOCKED_BY_SITE; live or upcoming -> REFUSED; unlisted -> a note |
| download | yt-dlp, at most 480p, 200 MB, the first 30 min | `media/media.<ext>` in the check folder, with its sha256; kept as evidence by default, `--no-keep-media` deletes it after the analysis (a file the user gave is never deleted) |
| probe | ffprobe | duration, streams, codecs, container tags (no GPS or location tags) |
| cuts | ffmpeg scene scores (160x90) | cuts (score >= 0.30) and abrupt changes (possible jump cuts: a spike far above the local median) |
| audio | ffmpeg astats, 50 ms windows | gaps of silence inside sound (0.1-2 s), level jumps between steady stretches |
| keyframes | ffmpeg | `frames/kf_NNNN.jpg` at the start, at every cut and at least every 2 s (at most 90 frames), dHash per frame |
| OCR | rapidocr (child process) | on-screen lines by zone: top band, frame, subtitle (66-86 % of the height), ticker (below 86 %), overlay (inside an inset box) |
| transcript | faster-whisper `small`, CPU, int8, VAD, word timestamps (child process) | segments; likely hallucinations (no-speech probability >= 0.6, or every word below 0.3) are dropped and counted |
| provenance | exiftool, c2patool | embedded dates and software (GPS dropped); C2PA claim generator and digital source type |

A missing tool is a notice in the report, never a crash. Without ffmpeg and ffprobe the status is TOOLS_MISSING (exit 3). Without yt-dlp a
video address cannot be read; give a file instead. Without rapidocr or faster-whisper the report says what was not read.

## Claims

A line of the form `Name: words` (after a news prefix such as "BREAKING:" is removed) becomes a QUOTE claim when the name looks like a
name (every word capitalised, at most five words). The speaker kind decides as in text: a private person's words are context only. Other lines
and transcript segments go through the text selection. The same quote seen again (a ticker repeating a subtitle) is one claim with
`media.also`. Each claim carries `media`: start, end, source (`ocr subtitle`, `ocr ticker`, `transcript`, ...), the first frame, and
`context.before` / `context.after`: what was on screen or said in the 15 seconds around it.

## Hints (aids for a human, not findings)

| Hint | Suggests | When |
|---|---|---|
| SHORTER_VERSION_OF_EARLIER_WORDS | OUT_OF_CONTEXT_QUOTE | a quote is an in-order subset of longer earlier words; `negation_removed` when the dropped words include a negation or condition (not, unless, without, nie, bez, ...) |
| EDIT_INSIDE_QUOTE | EDITED_MEDIA | a cut, abrupt change, audio gap or level jump falls inside the quoted span |
| EDIT_AT_QUOTE_BOUNDARY | MISSING_CONTEXT | the quote starts or ends at a cut (reported only together with another hint) |
| QUOTE_IN_NEWS_OVERLAY | MISSING_CONTEXT | the quote is repeated in a ticker or an inset box |
| PICTURE_IN_PICTURE | MISSING_CONTEXT / RECYCLED_MEDIA | an inset in at least two keyframes: a bordered box, or a borderless region closed by step edges whose inside has its own texture and differs from the picture around it; the hint carries the detector and the change inside vs outside the region between keyframes (separate motion) |
| NEWS_TICKER | check the ticker as its own claim | text in the bottom band in at least two keyframes |

Hints never set a manipulation code or a verdict: the analyst compares the full original recording and decides. AI-generation signals
(C2PA "trainedAlgorithmicMedia", a generator named in the container tags) are recorded as evidence only, never as a verdict.

## Plans (manual, nothing is queried)

- **Reverse image search**: up to six distinct keyframes (cut frames first, dHash at least 10 bits apart) to upload by hand to TinEye,
  Google Lens, Bing Visual Search or Yandex Images; for a public thumbnail, ready lookup links. FNBF does not query or scrape these engines.
- **Earliest appearance**: Wayback Machine and archive.today captures of the page, news and video searches for the quoted words (before the
  upload date when known), and the keyframe searches above.

## Safety

No cookies, no login, no browser profile: yt-dlp runs with `--ignore-config --no-cookies`, and an error that mentions a sign-in, a
subscription or an age check is BLOCKED_BY_SITE. The video address is resolved and refused unless every address is globally routable
before yt-dlp starts, and yt-dlp runs behind a loopback proxy (`--proxy`, address guard in `fnbf_netguard.py`) that applies the same rule to
its own lookups and redirects; a refusal ends the check as REFUSED. ffmpeg and ffprobe read the local file only (`-protocol_whitelist file`),
and a text playlist or manifest saved under a media name is refused instead of being opened. robots.txt of the page is respected unless `--ignore-robots`, with the policy of `check` (4xx no rules; a robots.txt that cannot be read stops the run with the status `ROBOTS_UNCHECKED`, and the hint says it could not be read, not that the site disallows). Every tool runs as an external
process with a timeout, below-normal priority on Windows, one at a time, and a clean environment (no tokens or keys; HF_HUB_OFFLINE=1 so
a speech model is never downloaded silently). GPL tools are called, never bundled. The downloaded file, frames and transcripts stay in
the local check folder (`~/.fnbf/checks/...`).

## By hand with ffmpeg

`check` needs no extra skill. To cut, extract or inspect something yourself, plain `ffmpeg` and `ffprobe` do it (FNBF itself uses the same tools):

```bash
ffprobe -v error -print_format json -show_format -show_streams clip.mp4          # duration, streams, tags
ffmpeg -ss 00:01:05 -t 20 -i clip.mp4 -c copy part.mp4                           # cut 20 s from 1:05 without re-encoding
ffmpeg -i clip.mp4 -an -c:v copy video-only.mp4                                  # picture without sound, lossless
ffmpeg -i clip.mp4 -vn -c:a copy audio-only.m4a                                  # the audio track, lossless (use a container that fits its codec)
ffmpeg -i clip.mp4 -vn -ac 1 -ar 16000 audio.wav                                 # 16 kHz mono WAV for a speech-to-text tool
ffmpeg -ss 12.5 -i clip.mp4 -frames:v 1 frame.jpg                                # one frame, for a reverse-image search
```

Then run `fnbf.py check --file part.mp4` on the result. Install ffmpeg from your package manager (`apt install ffmpeg`, `brew install ffmpeg`,
`winget install ffmpeg`) or set `FNBF_FFMPEG` and `FNBF_FFPROBE`.

## Options

```
fnbf.py check <video-url> [--media] [--no-transcribe] [--no-ocr] [--whisper-model small] [--max-seconds 1800] [--no-keep-media] [--ignore-robots]
fnbf.py check --file clip.mp4 [--title T] [same options]
```

`--media` forces the media path for an address that is not a known video site. `FNBF_WHISPER_MODEL` picks the model from the local cache.

## Limits

The checks are heuristics. Scene scores miss soft cuts; the inset detector needs a drawn border; OCR and speech recognition make
mistakes; a splice is only found when the longer original is in the same video. A borderless inset needs clear edges and
textured content; a television screen or a window in the scene can look like one. Picture-in-picture is normal in news: the hint asks a
human to check where the inset comes from, nothing more.
