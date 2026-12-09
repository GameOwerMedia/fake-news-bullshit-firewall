# Contributing

Thanks for helping. Keep changes small and focused.

1. Open an issue first for anything larger than a fix, so the approach can be agreed:
   https://github.com/GameOwerMedia/fake-news-bullshit-firewall/issues
2. Run the tests: `python -m unittest discover -s tests` (or `python -m pip install -r requirements-dev.txt && python -m pytest`).
   If you change the renderer or the sample data, regenerate the sample with `python examples/demo.py`.
3. Tests must stay offline: no network, no model, no optional media tools. Mock them or use the fixtures.
4. Fixtures must be **inert**: text, HTML and synthetic media that are only read and parsed, never executed,
   and never real malware, working payloads or real credentials.
5. Examples and fixtures use fictional people and organisations and reserved domains (`example.com`,
   `example.org`, `example.net`). Do not name real people or outlets as fake news, liars or as fabricating
   anything in this repository.
6. The engine and the installer use only the Python standard library (Python 3.11 or newer) and run on
   Windows, macOS and Linux. The MCP server is an optional extra (`pip install "fnbf[mcp]"`), and the external
   media tools (`yt-dlp`, `ffmpeg`/`ffprobe`, `rapidocr`, `faster-whisper`, `exiftool`, `c2patool`) are optional.
7. Never add code that logs in, uses cookies or sessions, bypasses a paywall, or solves CAPTCHAs. Stealth
   fetching, if added, is opt-in per run and never covers those.
8. Never add code or data that identifies or locates private individuals.

By contributing you agree that your contribution is licensed under the Apache License 2.0 (inbound = outbound,
section 5 of the license), and that you follow the [Code of Conduct](CODE_OF_CONDUCT.md). The name and logo are
trademarks of the author and are not part of the license: see [TRADEMARKS.md](TRADEMARKS.md).

Contact goes through GitHub only: [Issues](https://github.com/GameOwerMedia/fake-news-bullshit-firewall/issues)
for questions and bugs, and [private vulnerability reporting](https://github.com/GameOwerMedia/fake-news-bullshit-firewall/security/advisories/new)
for security issues.

## Pull requests

- Run the tests first: `python -m unittest discover -s tests`
- Fill in the pull request template; keep the change small and say why it is needed.
- Open an issue first for anything larger than a fix, so the approach can be agreed.
- Be kind: see the [Code of Conduct](CODE_OF_CONDUCT.md).
