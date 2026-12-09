# Contributing

Keep changes small and focused.

1. Open an issue first for anything larger than a fix, so the approach can be agreed.
2. Run the tests: `python -m unittest discover -s tests` (or `python -m pytest`). If you change the renderer or the sample data,
   regenerate the sample with `python examples/demo.py`.
3. Tests stay offline: no network, no model, no optional media tools. Mock them.
4. Examples and fixtures use fictional people and organisations and reserved domains (`example.com`, `example.org`, `example.net`).
   Do not name real people or outlets as liars or as fabricating anything in this repository.
5. The engine keeps no required third-party dependencies and runs on Windows, macOS and Linux.
6. Never add code that logs in, uses cookies or sessions, bypasses a paywall, or solves CAPTCHAs. Stealth fetching, if added, is
   opt-in per run and never covers those.
7. Never add code or data that identifies or locates private individuals.

By contributing you agree that your work is released under the Apache License 2.0 and that you follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
