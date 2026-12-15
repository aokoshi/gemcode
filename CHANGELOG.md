# Changelog

All notable changes to **gemcode** will be documented in this file.

## [1.0.0] - 2026-12-15

### Added
- Native Google Gemini (`gemini-4-hydrogen` & `gemini-3.5-flash-lite`) terminal coding agent via `google-genai`.
- Minimalist 6-tool sandbox (< 1,500 schema tokens): `repo_map`, `search_code`, `read_lines`, `patch_file`, `create_or_delete_file`, and `run_shell`.
- Sliding-window context pruner compressing turns older than 4 turns into 1-line state notes while pinning active goal and modified files.
- Adaptive `thinking_level` router (`low`, `medium`, `high`, `xhigh`) plus `--lite` mode.
- Human-in-the-Loop `[y/n/all]` approval gate with colorized unified diff and shell previews.
- `--anywhere` (`-a`) / `allow_outside_workspace` mode for cross-directory file and shell workflows.
- OS-aware system prompt (`Windows PowerShell` / `POSIX sh`).
- Exponential backoff with jitter on HTTP `429` / `503` and automatic `lite_model` fallback.
- Interactive REPL commands (`/clear`, `/tokens`, `/think`, `/undo`, `/help`, `/exit`).

## [1.1.0] - 2026-12-15

### Added
- **Full-Screen Alternate-Buffer TUI (`textual` + `rich`):** Clears prior terminal output on interactive launch and cleanly restores the original terminal buffer on exit.
- **Pinned Chrome & Scrollable Conversation Viewport:** Static header (model, thinking mode, workspace, git branch), scrollable message history with smart auto-scroll, and pinned telemetry footer (`In / Out / Cached` tokens).
- **Gemini Mascot Welcome Card:** Custom 4-pointed Gemini gradient ASCII mascot and quick-command grid on startup.
- **Animated Thinking Indicator:** ~9 FPS rotating Gemini 4-pointed star (`✦ → ✧ → ✶ → ✴`) in Gemini brand colors paired with cycling spinner verbs every 2.5s, live elapsed timer, and `Esc` interrupt support.
- **Multi-line `ChatInput` & Inline HITL Approvals:** Enter sends prompts, `Ctrl+J` / `Shift+Enter` inserts newlines, and mutating tools / `/undo` render inline colorized diff cards with `[y/n/all]` buttons and keyboard shortcuts.
- **Headless `--prompt` Compatibility:** Preserves non-interactive CLI mode when `-p/--prompt` is supplied.