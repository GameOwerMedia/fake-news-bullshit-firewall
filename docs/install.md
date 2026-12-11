# Install

FNBF is one engine (Python 3.11+, standard library) with several doors. Every door runs the same code and the same tests.

| Door | For | Where it lands |
|---|---|---|
| `skills/fake-news-bullshit-firewall/SKILL.md` (Agent Skills format) | Claude Code and agents that load skills | `~/.claude/skills/fake-news-bullshit-firewall/` |
| `AGENTS.md` (and `GEMINI.md` importing it) | Codex, Cursor, Gemini CLI, Jules, Amp, Copilot, Devin | repository root; or a marked block in `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md` |
| `.cursor/rules/fnbf.mdc` | Cursor | in this repository; `--project <dir>` writes it into yours |
| `fnbf mcp` (stdio MCP server) | any MCP client | `mcpServers.fnbf` in `~/.cursor/mcp.json`, `~/.gemini/settings.json`, Claude Desktop config; `[mcp_servers.fnbf]` in `~/.codex/config.toml`; `.mcp.json` in this repository |
| `fnbf` command and Python package | everything else | `pipx` or `uv tool` (or `pip --user`) |
| Claude Code plugin | Claude Code | `.claude-plugin/` in this repository |

## The installer

`install.sh` (Linux, macOS, WSL) and `install.ps1` (Windows) only find Python 3.11+, fetch the repository into `~/.fnbf/src` when they
are not run from a clone, and start `skills/fake-news-bullshit-firewall/scripts/fnbf_install.py`. Options:

| Option | Meaning |
|---|---|
| `--agents auto` | default: detect `.claude`, `.codex`, `.gemini`, `.cursor`, the Claude Desktop folder and the commands on PATH |
| `--agents all` or `claude,codex,gemini,cursor,mcp` | explicit list |
| `--project <dir>` | also write `<dir>/.cursor/rules/fnbf.mdc` and an AGENTS.md block |
| `--cli auto\|pipx\|uv\|pip\|skip` | how to install `fnbf` (auto: pipx, then uv, then pip --user) |
| `--no-mcp-sdk` | install the CLI without the optional MCP SDK |
| `--mcp-command "fnbf mcp"` | command line written into MCP entries |
| `--dry-run` | print the changes, make none |
| `--uninstall` | remove what the installer added (the CLI: `pipx uninstall fnbf` or `uv tool uninstall fnbf`) |

Safety: files are only changed inside `fnbf:begin` / `fnbf:end` blocks or under the key `fnbf`; an existing file is backed up once as
`<name>.fnbf-bak`; a JSON config that does not parse is left untouched; nothing is sent anywhere (the CLI install downloads the package like any pip install).

## Check

```bash
fnbf --version && fnbf doctor
fnbf crossexam judges          # two-model cross-check setup, see docs/cross-exam.md
```

The rule packs of the guru and trend modules are in `scripts/rules` (the installer copies the whole skill folder, so they come with it); after `pip install` they are at `<sys.prefix>/share/fnbf/rules`.
`fnbf doctor` lists the optional tools of the modules (rapidocr, exiftool, c2patool). None is required.

MCP: the server answers `tools/list` with `extract_claims`, `validate_report`, `render_report`, `crossexam_judges`, `crossexam_prompt`, `crossexam_merge`, `research_init`, `research_plan`, `research_results`, `research_fetch`, `research_read`, `research_evidence`, `research_gaps`, `research_status`, `research_next_round`, `gate_check`, `read_public`, `find_quote`, `check_screenshot`, `analyze_trend`, `analyze_guru`, `analyze_deepfake` (22 tools; none for the account check).
It needs the MCP SDK (`pip install "fnbf[mcp]"`, included by the installer). Tests: `tests/test_install.py` runs every target in a temporary home folder.
