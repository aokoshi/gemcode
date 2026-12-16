<div align="center">

```text
.------------------------------------------------------------------------------------.
|  (o) (o) (o)                      gemcode v1.1.0                       [gemini-4]  |
|------------------------------------------------------------------------------------|
|                                                                                    |
|     +     *                                                                        |
|          .|.     +     _____   _____   __  __    ____    ___    ____    _____      |
|        .::|::.        / ____| | ____| |  \/  |  / ___|  / _ \  |  _ \  | ____|     |
|    *---+--*--+---*   | |  __  |  __|  | \  / | | |     | | | | | | | | |  __|      |
|        '::|::'       | | |_ | | |___  | |\/| | | |___  | |_| | | |_| | | |___      |
|    .     '|'          \_____| |_____| |_|  |_|  \____|  \___/  |____/  |_____|     |
|           *     .      > Token-Efficient AI Coding Agent for Google Gemini         |
|                                                                                    |
|------------------------------------------------------------------------------------|
|  > gemini-4-hydrogen   |   < 1,500 tool tokens   |   Textual TUI   |   MIT License |
'------------------------------------------------------------------------------------'
```

### Native Terminal AI Coding Agent for Google Gemini

**Claude-Code-style terminal autonomy engineered around strict token efficiency for Gemini 4.**

[![Version](https://img.shields.io/badge/version-v1.1.0-4285F4?style=for-the-badge)](https://github.com/aokoshi/gemcode/releases/tag/v1.1.0)
[![Python](https://img.shields.io/badge/python-3.11%2B-24C1E0?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Model](https://img.shields.io/badge/model-Gemini%204%20Hydrogen-9B72CB?style=for-the-badge&logo=googlegemini&logoColor=white)](https://ai.google.dev/)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-D96570?style=for-the-badge)](https://github.com/aokoshi/gemcode)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f?style=for-the-badge)](LICENSE)

[Installation](#installation--setup-guide) •
[User Guide](#user-guide--controls) •
[Architecture](#architecture-overview) •
[Changelog](CHANGELOG.md) •
[Disclaimer & Note to Google](#disclaimer--note-to-the-google-gemini-team)

</div>

---

> [!NOTE]
> **Unofficial Community Project:** `gemcode` is an independent, open-source developer CLI built on the public Google Gemini API. It is **not** affiliated with, endorsed by, or sponsored by Google LLC. See the full [Disclaimer & Note to the Google Gemini Team](#disclaimer--note-to-the-google-gemini-team) below.

---

## What Is `gemcode` & Why It Exists

Most AI coding agents burn through tens of thousands of tokens per turn by dumping massive tool schemas, full source files, raw directory trees, and unbounded build logs into the context window—quickly hitting **Gemini API Free Tier TPM / RPM / RPD limits** and degrading reasoning quality.

**`gemcode`** solves this from first principles while delivering a responsive, full-screen **Textual + Rich** terminal workspace:

- **Minimalist 6-Tool Surface (`< 1,500` schema tokens total):** Replaces bloated 30-tool registries with six strictly typed Pydantic tools (`repo_map`, `search_code`, `read_lines`, `patch_file`, `create_or_delete_file`, `run_shell`).
- **Surgical Reads & Patches:** `read_lines` is hard-capped at **200 lines** per call, `search_code` caps at **30 `file:line:snippet` hits**, and `patch_file` applies targeted `SEARCH / REPLACE` blocks instead of rewriting entire files.
- **Sliding-Window Context Pruner:** Keeps the most recent **4 turns** in full fidelity (preserving Gemini 4 `thought_signature` payloads inside active tool loops) and compacts older tool outputs into 1-line state notes while pinning the active task goal and modified files.
- **Adaptive `thinking_level` Router (`gemini-4-hydrogen`):** Automatically routes exploratory search/read steps to `thinking_level="low"` for speed and elevates to `"high"` or `"xhigh"` for complex debugging, architecture, and patching.
- **Noise Suppression via `.geminiignore`:** Automatically excludes `.git`, `node_modules`, `__pycache__`, `.venv`, build artifacts, lockfiles, and custom `.gitignore` / `.geminiignore` rules.
- **Resilient Rate-Limit & Outage Handling:** Retries HTTP `429` / `503` responses using exponential backoff with jitter and automatically falls back to `gemini-3.5-flash-lite` if the primary model remains temporarily unavailable.

---

## Tech Stack

| Component | Technology | Role in `gemcode` |
| --- | --- | --- |
| **Runtime** | Python `3.11+` | Modern typing, `tomllib` config parsing, cross-platform `pathlib` & `subprocess` |
| **LLM SDK** | `google-genai` (`>= 2.30.1`) | Official Google GenAI SDK with native `ThinkingConfig` & `thought_signature` support |
| **Primary Model** | `gemini-4-hydrogen` | Adaptive reasoning (`low` / `medium` / `high` / `xhigh`), tool calling, code patching |
| **Lite / Compaction Model** | `gemini-3.5-flash-lite` | Ultra-fast `--lite` mode, fallback model, and 1-line history compaction |
| **Terminal UI** | `Textual` + `Rich` | Alternate-screen TUI, pinned header/footer, scrollable Markdown, syntax diffs, animated Gemini spinner |
| **CLI Framework** | `Typer` | Clean CLI flags (`--lite`, `--think`, `--workspace`, `--anywhere`, `--prompt`) |
| **Schema Validation** | `Pydantic` (`v2`) | Strict function-calling JSON schemas and `~/.gemcode/config.toml` validation |
| **Code Search** | `ripgrep` (`rg`) + Python `re` | Fast regex search with automatic pure-Python fallback if `rg` is not installed |

---

## Architecture Overview

```text
  User Prompt (Textual TUI / --prompt CLI)
        │
        ▼
  GemcodeAgent.run_turn() ──► ThinkingRouter (low / high / xhigh)
        │                           │
        │◄── ContextManager ────────┘ (Pinned Goal & Files + 1-line notes + Last 4 Turns)
        ▼
  google-genai SDK (gemini-4-hydrogen / gemini-3.5-flash-lite, 429/503 backoff)
        │
        ├──► Text Response ──► Scrollable Markdown + Live Token Telemetry
        └──► Function Call(s)
               ├── Read-only (auto-approved): repo_map · search_code · read_lines
               └── Mutating ([y/n/all] gate): patch_file · create_or_delete_file · run_shell
```

### Core Modules (`src/gemcode/`)

| Module | Responsibility |
| --- | --- |
| `tui.py` | Full-screen Textual app, Gemini star mascot, 9-FPS rotating star + verb spinner, inline diff approval cards |
| `cli.py` | Typer CLI entrypoint launching `GemcodeTUI` or headless `--prompt` execution |
| `agent.py` | Tool-calling loop, `ThinkingRouter`, thread-safe UI hooks, `Esc` cancellation, exponential backoff |
| `context.py` | Sliding-window turn pruner, token telemetry tracker, `.gitignore` / `.geminiignore` matcher |
| `tools.py` | Workspace-sandboxed implementations of all 6 tools and unified diff previews |
| `prompts.py` | Ultra-compact (`< 600` tokens), OS-aware system prompt (`PowerShell` / `sh`) |
| `config.py` | Loader for `~/.gemcode/config.toml` and `GEMINI_API_KEY` / `GOOGLE_API_KEY` |

For deeper technical details, see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Installation & Setup Guide

### 1. Quick Install via PyPI (Recommended)

Install `gemcode` globally in an isolated environment using [`pipx`](https://pipx.pypa.io/):

```bash
pipx install gemcode-ai
```

Or install directly with `pip`:

```bash
pip install gemcode-ai
```

*(Optional: Install [`ripgrep`](https://github.com/BurntSushi/ripgrep) (`rg`) for faster regex search across large repositories; `gemcode` automatically falls back to pure Python when `rg` is absent.)*

### 2. Development / From Source

```bash
git clone https://github.com/aokoshi/gemcode.git
cd gemcode
python -m venv .venv
```

Activate the virtual environment:

- **Linux / macOS:**
  ```bash
  source .venv/bin/activate
  ```
- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
  *(If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.)*

Install in editable mode with development tools:

```bash
pip install -e ".[dev]"
```

*(You can also download `.whl` / `.tar.gz` artifacts directly from the [GitHub Releases](https://github.com/aokoshi/gemcode/releases) page.)*

---

### 3. Get a Free Gemini API Key

1. Visit [Google AI Studio](https://aistudio.google.com/).
2. Sign in and generate an API key.
3. Export `GEMINI_API_KEY` in your environment:

- **Linux / macOS (`bash` / `zsh`):**
  ```bash
  export GEMINI_API_KEY="your-api-key-here"
  ```
- **Windows (PowerShell — current session):**
  ```powershell
  $env:GEMINI_API_KEY="your-api-key-here"
  ```
- **Windows (PowerShell — permanent for your user account):**
  ```powershell
  [Environment]::SetEnvironmentVariable("GEMINI_API_KEY", "your-api-key-here", "User")
  ```
- **Windows (CMD — current session / permanent):**
  ```cmd
  set GEMINI_API_KEY=your-api-key-here
  setx GEMINI_API_KEY "your-api-key-here"
  ```
  *(Restart your terminal after running `setx` or `[Environment]::SetEnvironmentVariable`.)*

---

### 2. Get a Free Gemini API Key

1. Visit [Google AI Studio](https://aistudio.google.com/).
2. Sign in and generate an API key.
3. Export `GEMINI_API_KEY` in your environment:

- **Linux / macOS (`bash` / `zsh`):**
  ```bash
  export GEMINI_API_KEY="your-api-key-here"
  ```
- **Windows (PowerShell — current session):**
  ```powershell
  $env:GEMINI_API_KEY="your-api-key-here"
  ```
- **Windows (PowerShell — permanent for your user account):**
  ```powershell
  [Environment]::SetEnvironmentVariable("GEMINI_API_KEY", "your-api-key-here", "User")
  ```
- **Windows (CMD — current session / permanent):**
  ```cmd
  set GEMINI_API_KEY=your-api-key-here
  setx GEMINI_API_KEY "your-api-key-here"
  ```
  *(Restart your terminal after running `setx` or `[Environment]::SetEnvironmentVariable`.)*

---

## User Guide & Controls

### Launching `gemcode`

Run `gemcode` inside any project directory. It enters the terminal's alternate screen buffer on launch and restores your previous terminal screen cleanly on exit:

```bash
cd /path/to/your/project
gemcode
```

Common launch modes:

```bash
gemcode --lite                       # Use gemini-3.5-flash-lite for lower latency & Free Tier quota
gemcode --think high                 # Pin thinking_level (auto | low | medium | high | xhigh)
gemcode --workspace /path/to/repo    # Target a specific repository directory
gemcode --anywhere                   # Allow file & shell access outside the initial workspace root
gemcode -p "Explain src/app.py"      # Single-shot headless CLI mode (prints to stdout and exits)
```

### CLI Options

| Flag | Short | Description |
| --- | --- | --- |
| `--prompt` | `-p` | Run a single non-interactive prompt to stdout and exit |
| `--lite` | | Use `gemini-3.5-flash-lite` instead of `gemini-4-hydrogen` |
| `--think` | | Override adaptive thinking (`auto`, `low`, `medium`, `high`, `xhigh`) |
| `--workspace` | `-w` | Set the active workspace directory (defaults to `.`) |
| `--anywhere` | `-a` | Opt out of workspace confinement to work across any directory on disk |
| `--yes` | `-y` | Auto-approve mutating tools (intended for CI or trusted automation) |

### Interactive Slash Commands

| Command | Action |
| --- | --- |
| `/help` | Display the welcome card and slash-command reference |
| `/clear` | Clear conversation history and reset compacted session state |
| `/tokens` | Render a live table of per-turn and cumulative `In / Cached / Out / Thinking` tokens |
| `/think [level]` | View or override the thinking router (`auto`, `low`, `medium`, `high`, `xhigh`) |
| `/undo` | Preview uncommitted git changes and safely revert tracked edits (`git checkout -- .`) |
| `/exit` | Exit `gemcode` and restore your original terminal screen (alias: `/quit`) |

### Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Enter` | Submit prompt |
| `Ctrl+J` / `Shift+Enter` | Insert a newline inside the multi-line prompt box |
| `Esc` | Interrupt an in-progress generation or retry backoff loop |
| `y` / `n` / `a` | Approve, deny, or approve-all when an inline diff/command approval card is active |
| `PageUp` / `PageDown` / Mouse Wheel | Scroll conversation history (auto-scroll pauses automatically while reading history) |

---

### Security Sandbox & Configuration

#### Human-in-the-Loop (HITL) Approval Gate
- **Read-only tools** (`repo_map`, `search_code`, `read_lines`) execute automatically.
- **Mutating tools** (`patch_file`, `create_or_delete_file`, `run_shell`) render an inline colorized unified diff or shell command preview and pause for **`[y] Approve`**, **`[n] Deny`**, or **`[a] Approve All`**.
- **Path Traversal & `.git` Protection:** File tools block paths escaping the active workspace root (unless `--anywhere` or `allow_outside_workspace = true` is explicitly enabled) and always block direct tampering inside `.git/`.

#### `.geminiignore`
Place a `.geminiignore` file in any project root (gitignore-style syntax) to keep large fixtures, generated code, or sensitive directories out of `repo_map` and `search_code`:

```gitignore
dist/
coverage/
*.min.js
*.lock
secrets/
```

#### `~/.gemcode/config.toml`
Create `~/.gemcode/config.toml` (Windows: `C:\Users\<you>\.gemcode\config.toml`) to customize defaults:

```toml
primary_model = "gemini-4-hydrogen"
lite_model = "gemini-3.5-flash-lite"
summarizer_model = "gemini-3.5-flash-lite"
default_thinking = "auto"
window_turns = 4
max_tool_steps = 20
shell_timeout = 60
use_llm_summarizer = true
auto_approve_writes = false
allow_outside_workspace = false
max_retries = 5
base_backoff_seconds = 1.5
```

---

## Contributing

Contributions are welcome! Please read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request, and use our [Bug Report](.github/ISSUE_TEMPLATE/bug_report.md) or [Feature Request](.github/ISSUE_TEMPLATE/feature_request.md) templates when filing issues.

```bash
ruff check src tests
pytest -v
```

---

## Disclaimer & Note to the Google Gemini Team

### Trademark & Unofficial Project Notice

`gemcode` is an **independent, community-driven open-source project** licensed under the [MIT License](LICENSE). It is **not** officially affiliated with, endorsed by, sponsored by, or supported by **Google LLC**.

"Google", "Gemini", and "Google AI Studio" are trademarks or registered trademarks of Google LLC. Users interact with the Gemini API using their own credentials and remain subject to Google's applicable API Terms of Service and rate-limit policies.

### Note to the Google Gemini Team

This project was built out of genuine enthusiasm for the Gemini model family—specifically to explore how thoughtful systems engineering can elevate the developer terminal experience, eliminate unnecessary token bloat, and make multi-step agentic coding fast and reliable even within Free Tier rate limits.

`gemcode` is designed to **complement and enhance the Google Gemini ecosystem**, never to compete with Google's official products or developer tools. If anything in this repository sparks ideas for improving Gemini developer tooling—or if there is ever an opportunity to contribute directly alongside the Google engineering team—the author would be honored to connect and build together.

---

<div align="center">

Built with curiosity and care by [@aokoshi](https://github.com/aokoshi) • MIT License

</div>