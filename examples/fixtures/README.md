# Synthetic test fixture (SYNTHETIC TEST FIXTURE / FIKCJA)

`fnbf-synthetic-fixture.mp4` (34 s, 640x360, about 280 KB) is made by `make_synthetic_fixture.py` with ffmpeg only. Everything in it is
fictional: no real people, footage, politicians, outlets or logos. "Minister Fictus" is a placeholder made of boxes, "FNN - Fictional News
Network" is invented, the sound is a plain tone and noise (no voice, no text-to-speech).

| Time | Scene |
|---|---|
| 0-4 s | text card: SYNTHETIC TEST FIXTURE / FIKCJA |
| 4-6 s | freeze frame with STOP |
| 6-14 s | Minister Fictus, subtitle with the full sentence: "We will not raise taxes next year unless the crisis gets much worse." |
| 14-18 s | PROTEST (placeholder), an abstract orange card |
| 18-22 s | the spliced short version: "We will raise taxes next year." with a jump cut at 19.8 s and a 0.3 s audio gap with a level jump |
| 22-30 s | WAR (placeholder), a dark-red card with an FNN picture-in-picture box and a ticker repeating the short version |
| 30-34 s | end card |

Rebuild: `python examples/fixtures/make_synthetic_fixture.py` (needs ffmpeg and a TrueType font such as Arial or DejaVu Sans).

Demo: `python skills/fake-news-bullshit-firewall/scripts/fnbf.py check --file examples/fixtures/fnbf-synthetic-fixture.mp4`.
Expected hints: SHORTER_VERSION_OF_EARLIER_WORDS with `negation_removed` (not, unless, ...), EDIT_INSIDE_QUOTE, EDIT_AT_QUOTE_BOUNDARY,
QUOTE_IN_NEWS_OVERLAY, PICTURE_IN_PICTURE (box about 360,40 240x135 from 22 s) and NEWS_TICKER. The test is tests/test_media_e2e.py; it is
skipped when ffmpeg, ffprobe or rapidocr is missing.
