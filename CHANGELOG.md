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