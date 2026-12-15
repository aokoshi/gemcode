"""Sliding-window context pruner, token telemetry, and .gitignore/.geminiignore parser."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from google.genai import types

if TYPE_CHECKING:
    from google import genai

DEFAULT_IGNORE_PATTERNS: tuple[str, ...] = (
    ".git",
    ".git/",
    "node_modules",
    "node_modules/",
    "__pycache__",
    "__pycache__/",
    ".venv",
    ".venv/",
    "venv",
    "venv/",
    "dist",
    "dist/",
    "build",
    "build/",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "*.pyc",
    "*.pyo",
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "poetry.lock",
    "Cargo.lock",
)


class IgnoreFilter:
    """Lightweight matcher honoring built-in ignores, .gitignore, and .geminiignore."""

    def __init__(self, workspace_root: Path) -> None:
        self.workspace_root = workspace_root.resolve()
        self.patterns: list[str] = list(DEFAULT_IGNORE_PATTERNS)
        for filename in (".gitignore", ".geminiignore"):
            ignore_file = self.workspace_root / filename
            if ignore_file.is_file():
                self._load_file(ignore_file)

    def _load_file(self, path: Path) -> None:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            self.patterns.append(line)

    def is_ignored(self, rel_path: Path | str, is_dir: bool = False) -> bool:
        """Return True if a workspace-relative path matches any ignore rule."""
        posix = PurePosixPath(str(rel_path).replace("\\", "/")).as_posix().lstrip("./")
        if not posix or posix == ".":
            return False

        parts = posix.split("/")
        name = parts[-1]

        for raw_pat in self.patterns:
            pat = raw_pat.lstrip("/")
            dir_only = pat.endswith("/")
            clean = pat.rstrip("/")
            if not clean:
                continue

            if dir_only and not is_dir:
                # Ignore any file whose ancestor directory matches dir_only rule
                if any(fnmatch.fnmatch(seg, clean) for seg in parts[:-1]):
                    return True
                continue

            if "/" not in clean:
                if fnmatch.fnmatch(name, clean) or any(
                    fnmatch.fnmatch(seg, clean) for seg in parts[:-1]
                ):
                    return True
            else:
                if fnmatch.fnmatch(posix, clean) or posix.startswith(f"{clean}/"):
                    return True

        return False


@dataclass
class TokenUsage:
    """Tracks per-turn and cumulative session token usage."""

    last_input: int = 0
    last_output: int = 0
    last_cached: int = 0
    last_thinking: int = 0

    total_input: int = 0
    total_output: int = 0
    total_cached: int = 0
    total_thinking: int = 0

    def record(self, usage_metadata: types.UsageMetadata | None) -> None:
        """Update last-turn and cumulative totals from Gemini response usage_metadata."""
        if usage_metadata is None:
            return
        in_tok = int(getattr(usage_metadata, "prompt_token_count", 0) or 0)
        out_tok = int(getattr(usage_metadata, "candidates_token_count", 0) or 0)
        cached_tok = int(getattr(usage_metadata, "cached_content_token_count", 0) or 0)
        think_tok = int(getattr(usage_metadata, "thoughts_token_count", 0) or 0)

        self.last_input = in_tok
        self.last_output = out_tok
        self.last_cached = cached_tok
        self.last_thinking = think_tok

        self.total_input += in_tok
        self.total_output += out_tok
        self.total_cached += cached_tok
        self.total_thinking += think_tok


@dataclass
class TurnRecord:
    """A completed user <-> assistant interaction turn (including its tool calls)."""

    user_text: str
    contents: list[types.Content]
    tool_events: list[str] = field(default_factory=list)
    final_answer: str = ""
    summary_note: str | None = None


class ContextManager:
    """Maintains a sliding window of recent turns and compacts older tool outputs."""

    def __init__(
        self,
        window_turns: int = 4,
        summarizer_model: str = "gemini-3.5-flash-lite",
        use_llm_summarizer: bool = True,
    ) -> None:
        self.window_turns = window_turns
        self.summarizer_model = summarizer_model
        self.use_llm_summarizer = use_llm_summarizer

        self.active_goal: str = ""
        self.modified_files: list[str] = []
        self.completed_turns: list[TurnRecord] = []
        self.compressed_notes: list[str] = []

    def clear(self) -> None:
        """Reset conversation state while keeping configuration."""
        self.active_goal = ""
        self.modified_files.clear()
        self.completed_turns.clear()
        self.compressed_notes.clear()

    def record_modified_file(self, path: str) -> None:
        """Track modified or created/deleted files without duplicates."""
        if path not in self.modified_files:
            self.modified_files.append(path)

    def finalize_turn(
        self,
        turn: TurnRecord,
        client: genai.Client | None = None,
    ) -> None:
        """Append a completed turn and prune turns older than the sliding window."""
        if not self.active_goal:
            self.active_goal = turn.user_text.strip().splitlines()[0][:200]
        else:
            # Update active goal to the newest user directive while keeping file list intact
            self.active_goal = turn.user_text.strip().splitlines()[0][:200]

        self.completed_turns.append(turn)

        while len(self.completed_turns) > self.window_turns:
            oldest = self.completed_turns.pop(0)
            note = self._summarize_turn(oldest, client=client)
            self.compressed_notes.append(note)

    def _summarize_turn(
        self,
        turn: TurnRecord,
        client: genai.Client | None = None,
    ) -> str:
        """Compress an expired turn into a 1-line state note."""
        if turn.summary_note:
            return turn.summary_note

        if self.use_llm_summarizer and client is not None and turn.tool_events:
            llm_note = self._llm_compact_note(turn, client)
            if llm_note:
                return llm_note

        return self._heuristic_compact_note(turn)

    def _llm_compact_note(self, turn: TurnRecord, client: genai.Client) -> str | None:
        """Use gemini-3.5-flash-lite to distill a turn into a single compact state line."""
        events = "; ".join(turn.tool_events[:10])
        prompt = (
            "Summarize this coding agent turn in ONE concise line (<= 25 words) preserving "
            "files touched, checks run, and outcome:\n"
            f"User: {turn.user_text[:180]}\n"
            f"Tools: {events[:600]}\n"
            f"Answer: {turn.final_answer[:250]}"
        )
        try:
            resp = client.models.generate_content(
                model=self.summarizer_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    thinking_config=types.ThinkingConfig(thinking_level="low"),
                    max_output_tokens=64,
                ),
            )
            text = (resp.text or "").strip().replace("\n", " ")
            return text[:220] if text else None
        except Exception:
            return None

    @staticmethod
    def _heuristic_compact_note(turn: TurnRecord) -> str:
        """Zero-token deterministic fallback compaction."""
        req = turn.user_text.strip().replace("\n", " ")[:70]
        if turn.tool_events:
            tools_str = "; ".join(turn.tool_events[:4])
            if len(turn.tool_events) > 4:
                tools_str += f" (+{len(turn.tool_events) - 4} more)"
            return f"Turn('{req}'): {tools_str}"
        ans = turn.final_answer.strip().replace("\n", " ")[:90]
        return f"Turn('{req}'): {ans}"

    def build_contents(self, current_turn_contents: list[types.Content]) -> list[types.Content]:
        """Construct Gemini `contents` preserving pinned state, recent turns, and active turn."""
        assembled: list[types.Content] = []

        if self.compressed_notes or self.modified_files:
            lines = ["[Pinned Session State]"]
            if self.active_goal:
                lines.append(f"Goal: {self.active_goal}")
            if self.modified_files:
                lines.append(f"Modified files: {', '.join(self.modified_files)}")
            if self.compressed_notes:
                lines.append("Earlier turns:")
                # Keep the most recent 12 compacted 1-line notes to bound growth
                for note in self.compressed_notes[-12:]:
                    lines.append(f"- {note}")

            assembled.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text="\n".join(lines))],
                )
            )
            assembled.append(
                types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Acknowledged session state.")],
                )
            )

        for turn in self.completed_turns:
            assembled.extend(turn.contents)

        assembled.extend(current_turn_contents)
        return assembled

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """Fast local token heuristic (~4 chars/token)."""
        return max(1, (len(text) + 3) // 4)