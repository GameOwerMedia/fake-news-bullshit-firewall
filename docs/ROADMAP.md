# Roadmap

Phases are in build order. Phases 0 to 2 and the Phase 4 protocol are in version 0.3.0; the Phase 3 media pipeline is built and listed under "Unreleased" in CHANGELOG.md. Each phase ends with tests that run
offline and a note in CHANGELOG.md. See docs/ethics-and-limits.md for the limits that every phase keeps.

## Phase 0: skeleton (built)
SKILL.md workflow and hard rules; report schema and validator; verdict scale with confidence rules; BULLSHIT LEVEL;
markdown renderer (en, pl); claim candidates; origin clustering, citation and quote checks (adapted from the sibling,
see NOTICE); stdio MCP tools; sample report; tests.

## Phase 1: link ingestion with fallbacks (text only: built, see docs/check-pipeline.md)
`fnbf.py check <url>`: public HTTP fetch, readable-text extraction, metadata (author, dates, canonical URL), language
detection, archive snapshot lookup, then fallbacks in a fixed order, with status BLOCKED_BY_SITE when a login, paywall
or CAPTCHA is met (no bypass; ask for pasted text). Local-file and pasted-text intake. `--stealth` only as an opt-in
for bot checks, never for logins, paywalls or CAPTCHA. Offline fixtures for every extractor.

## Phase 2: evidence tooling (text only: built, see docs/evidence.md and docs/cross-exam.md)
Search provider configuration through environment variables; helpers for open primary-source indexes (OpenAlex,
Crossref, Europe PMC, ClinicalTrials.gov, Eurostat, national legislation and statistics portals); Fact Check Explorer
and ClaimReview lookup; a dated snapshot of the IFCN signatories list so `ifcn_signatory` can be checked, not guessed;
numbers and dates comparison against a primary table.

## Phase 3: media provenance (built, see docs/media.md)
Public clip download, scene-change frames, OCR, local transcript when a model is installed; reverse-image search
helpers that return links for the agent to open; EXIF and C2PA reading; first-seen date from public archives;
`ai_signals` plug-ins (detectors are evidence only, never a verdict).
Built: yt-dlp (public videos only), ffprobe, ffmpeg cuts, audio and keyframes, rapidocr, faster-whisper, quote context windows,
splice, inset and ticker hints, manual reverse-image and earliest-appearance plans, exiftool and c2patool when present. Still open:
images from posts (gallery-dl, registered, not wired), detector plug-ins for `ai_signals`, speaker diarisation.

### Added in 0.4.0, and what is still later
Built in 0.4.0: `quote find` (docs/quotes.md), the offline screenshot mode and `checks.screenshot` (docs/media.md), the spread check `trend` (docs/trend.md), the `guru` module and the `deepfake` skeleton
(docs/modules.md), the family block `bf.verdict/1` and the 0-999 scale note (docs/verdict-scale.md), shared code with the sibling tools (docs/shared-rules.md).
Planned, not built:
- Pixel, frame and audio deepfake detectors, lip-sync and voice-clone checks (the full video module of the family); they will be added to the shared source and copied here.
- A data file of famous misattributed quotes (`misattributed-quotes.json`) for `quote find`; today the plan only tells you where to look.
- A data file of user-interface eras (`ui-eras.json`) for the screenshot mode, so that a layout can be compared with the platform of the claimed date.
- OCR of video thumbnails, and the reuse of photos as a check in the account-name field (not for private persons).
- The review-ring engine, which belongs to the sibling tool for profiles.

## Phase 4: cross-examination (protocol built in Phase 2: docs/cross-exam.md; automatic judge runs stay with the host agent)
Optional second opinion from two judges of different model families (pattern from the sibling's cross-examination:
refuse the same family, show disagreements, never average, hard facts beat a judge, evidence in an untrusted-data block).

## Phase 5: evaluation
A labelled claim set (neutral, fictional and licensed public data), a protocol and a script that reports verdict
agreement and confidence calibration. Only measured numbers go into the README.

## Phase 6: packaging
`claude plugin validate .`, CI on three operating systems, completed MCP tools, Polish documentation, a short demo with neutral
data, privacy and secret scans, README with architecture diagram. Publishing a release is a separate step.
