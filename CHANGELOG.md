# Changelog

All notable changes to **gemcode** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.1.0] - 2026-12-16

### Added
- **Full-Screen Alternate-Buffer TUI (`Textual` + `Rich`):** Clears prior terminal output on interactive launch and cleanly restores the user's original terminal buffer on exit.
- **Pinned Chrome & Scrollable Viewport:** Static header bar (`model`, `thinking`, `workspace`, `git branch`), scrollable conversation pane with smart auto-scroll, and live telemetry footer (`In / Out / Cached` tokens).
- **Gemini Mascot Welcome Card:** Custom 4-pointed Gemini gradient ASCII mascot and quick-command grid on startup.
- **Animated Thinking Indicator & Spinner Verbs:** ~9 FPS rotating Gemini star (`✦ → ✧ → ✶ → ✧`) in Gemini brand colors (`#4285F4`, `#9B72CB`, `#24C1E0`, `#D96570`) paired with rotating status verbs (`Synthesizing...`, `Untangling...`, `Crystallizing...`, etc.) and a live elapsed timer.
- **Multi-Line `ChatInput` & Inline HITL Approvals:** `Enter` submits prompts, `Ctrl+J` / `Shift+Enter` inserts newlines, and mutating tools / `/undo` render inline colorized diff cards with `[y/n/all]` buttons and keyboard shortcuts (`y` / `n` / `a`).
- **Instant Interruption (`Esc`):** Thread-safe `cancel_event` stops in-flight generation and backoff sleeps immediately.
- **Automated TUI Smoke Test:** Added headless `Textual` test coverage in `tests/test_gemcode.py`.

### Changed
- Preserved single-shot headless CLI output when `--prompt` (`-p`) is passed.
- Routed retry notifications through thread-safe callbacks so background retries never corrupt the alternate-screen UI.

---

## [1.0.0] - 2026-12-15

### Added
- **Native Gemini 4 Coding Engine:** Built on the official `google-genai` SDK targeting `gemini-4-hydrogen` with `--lite` support for `gemini-3.5-flash-lite`.
- **Minimalist 6-Tool Sandbox (`< 1,500` schema tokens):** `repo_map`, `search_code`, `read_lines` (200-line cap), `patch_file` (`SEARCH / REPLACE`), `create_or_delete_file`, and `run_shell` (first 50 + last 100 lines output cap).
- **Sliding-Window Context Pruner:** Keeps the latest 4 turns intact (preserving `thought_signature` payloads) and compacts older tool turns into 1-line state notes while pinning the active goal and modified files.
- **Adaptive Thinking Router:** Dynamically adjusts `thinking_level` (`low` for fast search/read turns, `high`/`xhigh` for complex debugging and code patching).
- **`.gitignore` & `.geminiignore` Filtering:** Suppresses build artifacts, lockfiles, virtual environments, and custom ignored paths.
- **Resilient Backoff & Fallback:** Exponential backoff with jitter on HTTP `429` / `503` errors and automatic fallback to `lite_model` when `primary_model` remains unavailable.
- **Cross-Platform & Unrestricted Mode:** OS-aware system instructions (`Windows PowerShell` / `POSIX sh`), `~/.gemcode/config.toml` configuration, and opt-in `--anywhere` (`-a`) cross-directory support.
- **CI & Release Automation:** Added cross-platform GitHub Actions workflows (`ci.yml` and `release.yml`), unit test suite, and MIT License.