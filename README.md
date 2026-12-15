<div align="center">

# gemcode

**A fast, token-efficient terminal AI coding agent built natively for Google Gemini.**

[![CI](https://github.com/aokoshi/gemcode/actions/workflows/ci.yml/badge.svg)](https://github.com/aokoshi/gemcode/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/aokoshi/gemcode)](https://github.com/aokoshi/gemcode/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

</div>

---

**gemcode** brings a Claude Code-style interactive terminal workflow directly to Google's **Gemini 4 (`gemini-4-hydrogen`)** and **Gemini 3.5 (`gemini-3.5-flash-lite`)** via the official `google-genai` SDK.

It is engineered from first principles around **strict anti-token-bloat architecture** so you can run multi-step coding, debugging, and refactoring loops comfortably within **Gemini API Free Tier** rate limits (TPM / RPM / RPD).

---

## Core Architecture & Features

- **Minimalist 6-Tool Surface (< 1,500 schema tokens total):**
  - `repo_map` — Lightweight depth-3 directory tree honoring `.gitignore` and `.geminiignore`.
  - `search_code` — Fast regex / `ripgrep` search capped at 30 `file:line:snippet` hits.
  - `read_lines` — Line-range reader hard-capped at 200 lines per call.
  - `patch_file` — Surgical `SEARCH / REPLACE` blocks instead of whole-file rewrites.
  - `create_or_delete_file` — Create/overwrite files or delete obsolete ones.
  - `run_shell` — Cross-platform terminal execution (PowerShell / Bash) capped to first 50 + last 100 lines.
- **Sliding-Window Context Pruner:** Keeps the latest 4 turns in full detail and compacts older tool turns into 1-line state notes while pinning the active task goal and modified file list.
- **Adaptive Thinking Router (`gemini-4-hydrogen`):** Dynamically uses `thinking_level="low"` for fast navigation/search turns and elevates to `"high"` / `"xhigh"` for complex debugging, architecture, and patching.
- **Resilient Backoff & Auto-Fallback:** Retries HTTP `429` / `503` responses with exponential backoff + jitter and automatically falls back to `lite_model` if the primary model stays unavailable.
- **Human-in-the-Loop Security Gate:** Read-only tools auto-approve; mutating actions (`patch_file`, `create_or_delete_file`, `run_shell`) show a colorized unified diff or command preview and ask `[y/n/all]`.
- **Workspace Sandbox or `--anywhere` Mode:** Confined to the active workspace by default, with opt-in `--anywhere` (`-a`) support for cross-directory workflows.



---

## Key Capabilities & Anti-Token-Bloat Design

1. **Minimalist Toolset (< 1,500 schema tokens total):**
   - `repo_map`: Depth-3 directory tree honoring `.gitignore` and `.geminiignore`.
   - `search_code`: Fast regex / `ripgrep` search capped at 30 `file:line:snippet` hits.
   - `read_lines`: Line-range reader hard-capped at 200 lines per call.
   - `patch_file`: Surgical `SEARCH / REPLACE` blocks instead of whole-file rewrites.
   - `create_or_delete_file`: Create/overwrite files or delete obsolete ones.
   - `run_shell`: Cross-platform command execution truncated to the first 50 and last 100 lines.
2. **Sliding-Window Context Pruner:** Keeps the most recent 4 turns in full detail and compresses older tool outputs into 1-line state notes (via `gemini-3.5-flash-lite` or deterministic heuristic fallback) while pinning the active task goal and modified files.
3. **Adaptive Thinking Router (`gemini-4-hydrogen`):** Automatically adjusts `thinking_level` (`low` for fast file search/navigation, `high`/`xhigh` for complex debugging, architectural planning, and patching)[[3](https://www.google.com/url?sa=E&q=https%3A%2F%2Fvertexaisearch.cloud.google.com%2Fgrounding-api-redirect%2FAUZIYQFs3y-S7OHdB8o3_AehXpZpqKEEJhxdxpysacY2NiXHQPgsSBLOE1yb-RAcpEpGkFfz3QqjetxiOgJvp85EXvVEI2gcju9LKD5RzHS1kgYfaK_CYDwB3UfSzM0r8vKd2tBPfRpU0YPt-DwxidTWD0kJg7I%3D)][[4](https://www.google.com/url?sa=E&q=https%3A%2F%2Fvertexaisearch.cloud.google.com%2Fgrounding-api-redirect%2FAUZIYQHegEK0WVwtJBrZmF9qCFHI1dMFkRUUHS-M7IuugRrgsutTrxc9gJd4onShU8foPXEC8KV4NkRlgvvxYi8Gk5LfVYNV5rKII4skNw_7uGOFC3AgpPg5Xd_60GkgXs49vBw%3D)].
4. **Live Token Telemetry & 429 Backoff:** Prints `in / cached / out / thinking` token counts after every turn and retries HTTP 429 / 5xx responses with exponential backoff + jitter.
5. **Human-in-the-Loop Security Gate:** Read-only tools auto-approve; mutating tools (`patch_file`, `create_or_delete_file`, `run_shell`) display a colorized diff or command preview and require `[y/n/all]` approval. Path traversal outside the workspace root is blocked.

---

## Installation

### Option A: Download from Releases (v1.0.0)
1. Download `gemcode-1.0.0-py3-none-any.whl` from the [Releases page](https://github.com/YOUR_USERNAME/gemcode/releases).
2. Install it:
   ```bash
   pip install gemcode-1.0.0-py3-none-any.whl

---

## Gemini API Free Tier Setup

1. Create an API key in [Google AI Studio](https://aistudio.google.com/).
2. Export it in your shell:

   **Linux / macOS:**
   ```bash
   export GEMINI_API_KEY="your-api-key"