"""Textual + Rich TUI for gemcode v1.1.0 with alternate-screen takeover & Gemini animations."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from rich.console import Group, RenderableType
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Button, Static, TextArea

from gemcode import __version__
from gemcode.agent import GemcodeAgent
from gemcode.tools import MutationPreview

VALID_THINK_LEVELS: tuple[str, ...] = ("auto", "low", "medium", "high", "xhigh")

GEMINI_STARS: tuple[str, ...] = ("✦", "✧", "✶", "✧")
GEMINI_COLORS: tuple[str, ...] = ("#4285F4", "#9B72CB", "#24C1E0", "#D96570")
SPINNER_VERBS: tuple[str, ...] = (
    "Synthesizing...",
    "Untangling...",
    "Crystallizing...",
    "Mapping context...",
    "Weaving patch...",
    "Calibrating...",
    "Reasoning...",
    "Distilling...",
)


def _detect_git_branch(workspace: Path) -> str:
    """Return active git branch name or 'no-git' without raising."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "no-git"


def _count_workspace_files(workspace: Path, limit: int = 500) -> int:
    """Fast local count of non-ignored workspace files for the welcome card."""
    ignored = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build"}
    count = 0
    try:
        for _, dirs, files in os.walk(workspace):
            dirs[:] = [d for d in dirs if d not in ignored]
            count += len(files)
            if count >= limit:
                return limit
    except OSError:
        return 0
    return count


def _build_mascot_art() -> Text:
    """Render a minimalist Gemini 4-pointed star mascot using Gemini brand colors."""
    art = Text()
    lines = [
        ("          ✦          ", "#24C1E0"),
        ("       ✦  █  ✦       ", "#4285F4"),
        ("    ✦   █████   ✦    ", "#9B72CB"),
        ("  ✦ █████████████ ✦  ", "#D96570"),
        ("    ✦   █████   ✦    ", "#9B72CB"),
        ("       ✦  █  ✦       ", "#4285F4"),
        ("          ✦          ", "#24C1E0"),
    ]
    for idx, (row, color) in enumerate(lines):
        art.append(row, style=f"bold {color}")
        if idx < len(lines) - 1:
            art.append("\n")
    return art


def _build_welcome_renderable(
    model: str,
    thinking_mode: str,
    workspace: Path,
) -> RenderableType:
    """Compose the Gemini-styled welcome banner with mascot and quick commands."""
    grid = Table.grid(expand=True, padding=(0, 2))
    grid.add_column(justify="center", width=24)
    grid.add_column(ratio=1)

    info = Text()
    info.append("✦ ", style="bold #24C1E0")
    info.append(f"gemcode v{__version__}", style="bold #9B72CB")
    info.append(" ✦\n\n", style="bold #D96570")
    info.append("Native Terminal Agent for Google Gemini\n", style="bold white")
    info.append(
        "Token-efficient architecture (< 1,500 tool schema tokens)\n\n",
        style="dim",
    )
    info.append("Model: ", style="dim")
    info.append(f"{model}", style="bold #24C1E0")
    info.append("  |  Thinking: ", style="dim")
    info.append(f"{thinking_mode}\n", style="bold #9B72CB")

    file_count = _count_workspace_files(workspace)
    suffix = "+" if file_count >= 500 else ""
    info.append("Workspace: ", style="dim")
    info.append(f"{workspace} ({file_count}{suffix} files)", style="#4285F4")

    grid.add_row(_build_mascot_art(), info)

    cmds = Table.grid(expand=True, padding=(0, 3))
    cmds.add_column(style="bold #24C1E0", width=26)
    cmds.add_column(style="dim", ratio=1)
    cmds.add_column(style="bold #24C1E0", width=26)
    cmds.add_column(style="dim", ratio=1)
    cmds.add_row(
        "/help",
        "Show slash commands",
        "/think [auto|low|med|high|xhigh]",
        "Adjust thinking depth",
    )
    cmds.add_row(
        "/tokens",
        "View token telemetry",
        "/undo",
        "Revert tracked git edits",
    )
    cmds.add_row(
        "/clear",
        "Reset chat history",
        "/exit",
        "Restore terminal & quit",
    )

    body = Group(
        grid,
        Text(""),
        Panel(
            cmds,
            title="[bold #9B72CB]Quick Commands[/]",
            border_style="#3b4261",
            padding=(0, 1),
        ),
    )
    return Panel(body, border_style="#4285F4", padding=(1, 2))


class HeaderBar(Static):
    """Pinned top bar displaying model, active thinking level, workspace, and git branch."""

    def update_state(
        self,
        *,
        model: str,
        thinking: str,
        workspace: str,
        branch: str,
    ) -> None:
        bar = Text()
        bar.append(" ✦ ", style="bold #24C1E0")
        bar.append(f"gemcode v{__version__}", style="bold white")
        bar.append("  |  ", style="dim")
        bar.append("model: ", style="dim")
        bar.append(model, style="bold #24C1E0")
        bar.append("  |  ", style="dim")
        bar.append("thinking: ", style="dim")
        bar.append(thinking, style="bold #9B72CB")
        bar.append("  |  ", style="dim")
        bar.append("workspace: ", style="dim")
        bar.append(workspace, style="#4285F4")
        bar.append("  |  ", style="dim")
        bar.append("branch: ", style="dim")
        bar.append(branch, style="bold #D96570")
        self.update(bar)


class FooterBar(Static):
    """Pinned bottom bar displaying live In / Out / Cached tokens, thinking mode, and branch."""

    def update_telemetry(
        self,
        *,
        in_tokens: int,
        out_tokens: int,
        cached_tokens: int,
        thinking: str,
        branch: str,
    ) -> None:
        cache_pct = int((cached_tokens / in_tokens) * 100) if in_tokens > 0 else 0
        bar = Text()
        bar.append(" ✦ ", style="bold #9B72CB")
        bar.append("Tokens: ", style="dim")
        bar.append("In ", style="dim")
        bar.append(f"{in_tokens:,}", style="bold #4285F4")
        bar.append(" | Out ", style="dim")
        bar.append(f"{out_tokens:,}", style="bold #24C1E0")
        bar.append(" | Cached ", style="dim")
        bar.append(f"{cached_tokens:,} ({cache_pct}%)", style="bold #9B72CB")
        bar.append("  |  ", style="dim")
        bar.append("Thinking: ", style="dim")
        bar.append(thinking, style="bold white")
        bar.append("  |  ", style="dim")
        bar.append("Branch: ", style="dim")
        bar.append(branch, style="bold #D96570")
        bar.append("  |  ", style="dim")
        bar.append("Esc: interrupt", style="dim")
        self.update(bar)


class ThinkingBanner(Static):
    """Animated Gemini 4-pointed star + rotating engineering verb spinner."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._active = False
        self._frame = 0
        self._verb_idx = 0
        self._started_at = 0.0
        self._last_verb_switch = 0.0
        self._thinking_level = "auto"
        self._timer = None

    def start(self, thinking_level: str) -> None:
        now = time.monotonic()
        self._thinking_level = thinking_level
        if not self._active:
            self._active = True
            self._frame = 0
            self._started_at = now
            self._last_verb_switch = now
            self.remove_class("hidden")
            if self._timer is None:
                self._timer = self.set_interval(0.11, self._tick)
        self._render_frame()

    def stop(self) -> None:
        self._active = False
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self.add_class("hidden")

    def _tick(self) -> None:
        if not self._active:
            return
        now = time.monotonic()
        self._frame = (self._frame + 1) % len(GEMINI_STARS)
        if now - self._last_verb_switch >= 2.5:
            self._verb_idx = (self._verb_idx + 1) % len(SPINNER_VERBS)
            self._last_verb_switch = now
        self._render_frame()

    def _render_frame(self) -> None:
        elapsed = time.monotonic() - self._started_at
        star = GEMINI_STARS[self._frame]
        color = GEMINI_COLORS[self._frame]
        verb = SPINNER_VERBS[self._verb_idx]

        line = Text()
        line.append(f" {star} ", style=f"bold {color}")
        line.append(verb, style=f"bold {color}")
        line.append(
            f" ({elapsed:.1f}s · thinking: {self._thinking_level} · Esc to interrupt)",
            style="dim",
        )
        self.update(line)


class ChatInput(TextArea):
    """Multi-line prompt input: Enter submits, Ctrl+J or Shift+Enter inserts a newline."""

    class Submitted(Message):
        """Posted when the user presses Enter with non-empty text."""

        def __init__(self, text: str) -> None:
            self.text = text
            super().__init__()

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.prevent_default()
            event.stop()
            value = self.text.strip()
            if value:
                self.clear()
                self.post_message(self.Submitted(value))
            return
        if event.key in ("shift+enter", "ctrl+j"):
            event.prevent_default()
            event.stop()
            self.insert("\n")
            return
        await super()._on_key(event)


class ApprovalCard(Vertical):
    """Inline HITL diff / command preview widget with [y/n/all] approval buttons."""

    def __init__(
        self,
        title: str,
        renderable: RenderableType,
        *,
        allow_all: bool = True,
    ) -> None:
        super().__init__(classes="approval-card")
        self._title = title
        self._renderable = renderable
        self._allow_all = allow_all
        self._event = threading.Event()
        self.decision = "n"
        self._resolved = False

    def compose(self) -> ComposeResult:
        yield Static(
            Panel(
                self._renderable,
                title=f"[bold yellow]{self._title}[/]",
                border_style="yellow",
            )
        )
        with Horizontal(classes="approval-actions"):
            yield Button("Approve [y]", name="y", variant="success")
            yield Button("Deny [n]", name="n", variant="error")
            if self._allow_all:
                yield Button("Approve All [a]", name="all", variant="warning")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        choice = event.button.name or "n"
        self.resolve(choice)

    def resolve(self, choice: str) -> None:
        if self._resolved:
            return
        self._resolved = True
        self.decision = choice
        actions = self.query_one(".approval-actions", Horizontal)
        actions.remove()
        badge = Text()
        if choice in ("y", "all"):
            label = "Approved (All for session)" if choice == "all" else "Approved"
            badge.append(f" ✔ {label}", style="bold green")
        else:
            badge.append(" ✖ Denied by user", style="bold red")
        self.mount(Static(badge))
        self._event.set()

    def wait_for_decision(self) -> str:
        self._event.wait()
        return self.decision


class GemcodeTUI(App[None]):
    """Full-screen Textual application for gemcode v1.1.0."""

    TITLE = "gemcode"
    CSS = """
    Screen {
        background: #0f1320;
        color: #e2e8f0;
        layout: vertical;
    }

    #header-bar {
        dock: top;
        height: 1;
        background: #1a2138;
        color: #e2e8f0;
    }

    #chat-scroll {
        height: 1fr;
        padding: 1 2;
        background: #0f1320;
        scrollbar-gutter: stable;
    }

    .chat-entry {
        margin-bottom: 1;
    }

    .user-msg {
        border-left: thick #4285F4;
        background: #161c30;
        padding: 0 1;
    }

    .assistant-msg {
        border-left: thick #9B72CB;
        background: #121728;
        padding: 1 1;
    }

    .tool-msg {
        padding: 0 1;
        color: #94a3b8;
    }

    .error-msg {
        border-left: thick #D96570;
        background: #23141c;
        padding: 0 1;
    }

    .approval-card {
        margin-bottom: 1;
        height: auto;
    }

    .approval-actions {
        height: auto;
        padding-top: 1;
    }

    .approval-actions Button {
        margin-right: 1;
        min-width: 16;
    }

    #thinking-banner {
        height: 1;
        background: #14192b;
        padding: 0 2;
    }

    .hidden {
        display: none;
    }

    #input-dock {
        height: auto;
        max-height: 8;
        margin: 0 2;
        border: round #4285F4;
        background: #14192b;
    }

    #prompt-input {
        height: 3;
        border: none;
        background: #14192b;
        color: #f8fafc;
    }

    #footer-bar {
        dock: bottom;
        height: 1;
        background: #1a2138;
        color: #cbd5e1;
    }
    """

    def __init__(self, agent: GemcodeAgent, workspace: Path) -> None:
        super().__init__()
        self.agent = agent
        self.workspace = workspace.resolve()
        self.branch = _detect_git_branch(self.workspace)
        self._busy = False
        self._cancel_event: threading.Event | None = None
        self._pending_approval: ApprovalCard | None = None

        # Wire thread-safe agent hooks into the TUI
        self.agent.permission_callback = self._handle_permission_from_worker
        self.agent.tool_log_callback = self._handle_tool_log_from_worker
        self.agent.thinking_callback = self._handle_thinking_from_worker
        self.agent.usage_callback = self._handle_usage_from_worker
        self.agent.retry_callback = self._handle_retry_from_worker

    def compose(self) -> ComposeResult:
        yield HeaderBar(id="header-bar")
        yield VerticalScroll(id="chat-scroll")
        yield ThinkingBanner(id="thinking-banner", classes="hidden")
        dock = Vertical(id="input-dock")
        dock.border_title = "Ask gemcode or type /help... (Enter=send · Ctrl+J=newline)"
        with dock:
            yield ChatInput(id="prompt-input", soft_wrap=True, show_line_numbers=False)
        yield FooterBar(id="footer-bar")

    def on_mount(self) -> None:
        self._refresh_bars()
        self._append_welcome()
        self.query_one("#prompt-input", ChatInput).focus()

    def _current_thinking_display(self) -> str:
        return str(self.agent.router.override)

    def _refresh_bars(self, active_thinking: str | None = None) -> None:
        thinking = active_thinking or self._current_thinking_display()
        self.query_one("#header-bar", HeaderBar).update_state(
            model=self.agent.model,
            thinking=thinking,
            workspace=str(self.workspace),
            branch=self.branch,
        )
        u = self.agent.usage
        self.query_one("#footer-bar", FooterBar).update_telemetry(
            in_tokens=u.total_input,
            out_tokens=u.total_output,
            cached_tokens=u.total_cached,
            thinking=thinking,
            branch=self.branch,
        )

    def _append_welcome(self) -> None:
        renderable = _build_welcome_renderable(
            model=self.agent.model,
            thinking_mode=self._current_thinking_display(),
            workspace=self.workspace,
        )
        self._mount_chat_widget(Static(renderable, classes="chat-entry"))

    def _mount_chat_widget(self, widget: Static | Vertical) -> None:
        scroll = self.query_one("#chat-scroll", VerticalScroll)
        pinned_to_bottom = scroll.scroll_y >= max(0.0, scroll.max_scroll_y - 3.0)
        scroll.mount(widget)
        if pinned_to_bottom:
            scroll.scroll_end(animate=False)

    def _append_user_message(self, text: str) -> None:
        msg = Text()
        msg.append("User › ", style="bold #4285F4")
        msg.append(text, style="white")
        scroll = self.query_one("#chat-scroll", VerticalScroll)
        scroll.mount(Static(msg, classes="chat-entry user-msg"))
        scroll.scroll_end(animate=False)

    def _append_assistant_message(self, text: str, meta: str = "") -> None:
        renderables: list[RenderableType] = [Markdown(text or "(Empty response)")]
        if meta:
            renderables.append(Text(f"\n{meta}", style="dim"))
        self._mount_chat_widget(Static(Group(*renderables), classes="chat-entry assistant-msg"))

    def _append_info(
        self,
        renderable: RenderableType,
        classes: str = "chat-entry tool-msg",
    ) -> None:
        self._mount_chat_widget(Static(renderable, classes=classes))

    # --- Thread-safe callbacks invoked from GemcodeAgent worker thread ---

    def _handle_thinking_from_worker(
        self,
        active: bool,
        thinking_level: str,
        _phase: str,
    ) -> None:
        def _apply() -> None:
            banner = self.query_one("#thinking-banner", ThinkingBanner)
            if active:
                banner.start(thinking_level)
                self._refresh_bars(active_thinking=thinking_level)
            else:
                banner.stop()
                self._refresh_bars()

        self.call_from_thread(_apply)

    def _handle_usage_from_worker(self, _usage: Any) -> None:
        self.call_from_thread(self._refresh_bars)

    def _handle_tool_log_from_worker(
        self,
        name: str,
        args: dict[str, Any],
        status: str,
    ) -> None:
        target = args.get("path") or args.get("pattern") or args.get("command") or ""
        short = str(target).replace("\n", " ")[:64]
        line = Text()
        icon = "✔" if status not in ("err", "denied_by_user") else "✖"
        color = "#24C1E0" if icon == "✔" else "#D96570"
        line.append(f"{icon} ", style=f"bold {color}")
        line.append(f"{name}", style="bold white")
        line.append(f"({short}) ", style="dim")
        line.append(f"→ {status}", style=color)
        self.call_from_thread(self._append_info, line)

    def _handle_retry_from_worker(self, message: str) -> None:
        line = Text(f"⟳ {message}", style="yellow")
        self.call_from_thread(self._append_info, line)

    def _handle_permission_from_worker(
        self,
        tool_name: str,
        _args: dict[str, Any],
        preview: MutationPreview,
    ) -> str:
        if preview.diff_text:
            body: RenderableType = Syntax(preview.diff_text, "diff", theme="monokai")
            title = f"Approve {preview.summary}?"
        elif preview.command:
            body = Syntax(preview.command, "bash", theme="monokai", word_wrap=True)
            title = f"Approve {preview.summary}?"
        else:
            body = Text(preview.summary)
            title = f"Approve {tool_name}?"

        card = ApprovalCard(title=title, renderable=body, allow_all=True)

        def _mount_card() -> None:
            self._pending_approval = card
            self._mount_chat_widget(card)
            scroll = self.query_one("#chat-scroll", VerticalScroll)
            scroll.scroll_end(animate=False)

        self.call_from_thread(_mount_card)
        decision = card.wait_for_decision()

        def _cleanup_card() -> None:
            self._pending_approval = None
            self.query_one("#prompt-input", ChatInput).focus()

        self.call_from_thread(_cleanup_card)
        return decision

    # --- Input & Key Handlers ---

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape" and self._busy and self._cancel_event is not None:
            event.stop()
            self._cancel_event.set()
            self._append_info(Text("⏹ Interrupt requested...", style="bold yellow"))
            return

        if self._pending_approval is not None:
            key = event.key.lower()
            if key in ("y", "n", "a"):
                event.stop()
                choice = "all" if key == "a" else key
                self._pending_approval.resolve(choice)

    def on_chat_input_submitted(self, event: ChatInput.Submitted) -> None:
        raw = event.text.strip()
        if not raw:
            return

        if raw.startswith("/"):
            self._handle_slash_command(raw)
            return

        if self._busy:
            self._append_info(
                Text(
                    "Wait for the current turn to finish (or press Esc to interrupt).",
                    style="dim",
                )
            )
            return

        self._append_user_message(raw)
        self._busy = True
        self._cancel_event = threading.Event()
        self._run_agent_turn(raw, self._cancel_event)

    @work(thread=True)
    def _run_agent_turn(self, prompt: str, cancel_event: threading.Event) -> None:
        started = time.monotonic()
        try:
            result = self.agent.run_turn(prompt, cancel_event=cancel_event)
            elapsed = time.monotonic() - started
            meta = (
                f"Model: {result.model_used} · Thinking: {result.thinking_level_used} · "
                f"Steps: {result.steps} · {elapsed:.1f}s"
            )
            self.call_from_thread(self._append_assistant_message, result.text, meta)
        except Exception as exc:
            err = Text(f"API/Agent Error: {exc}", style="bold #D96570")
            self.call_from_thread(self._append_info, err, "chat-entry error-msg")
        finally:
            def _finish() -> None:
                self._busy = False
                self._cancel_event = None
                self.query_one("#thinking-banner", ThinkingBanner).stop()
                self._refresh_bars()

            self.call_from_thread(_finish)

    # --- Slash Commands ---

    def _handle_slash_command(self, raw: str) -> None:
        parts = raw.split()
        cmd = parts[0].lower()

        if cmd in ("/exit", "/quit"):
            self.exit()
            return

        if cmd == "/help":
            self._append_welcome()
            return

        if cmd == "/clear":
            self.agent.clear_history()
            scroll = self.query_one("#chat-scroll", VerticalScroll)
            scroll.remove_children()
            self._append_welcome()
            self._append_info(Text("✔ Conversation history cleared.", style="green"))
            return

        if cmd == "/tokens":
            self._show_token_table()
            return

        if cmd == "/think":
            if len(parts) == 1:
                self._append_info(
                    Text(
                        f"Current thinking router mode: {self.agent.router.override}",
                        style="cyan",
                    )
                )
                return
            lvl = parts[1].lower()
            if lvl not in VALID_THINK_LEVELS:
                self._append_info(
                    Text(
                        f"Invalid level '{lvl}'. Choose: {', '.join(VALID_THINK_LEVELS)}",
                        style="bold #D96570",
                    ),
                    "chat-entry error-msg",
                )
                return
            self.agent.set_thinking_level(lvl)  # type: ignore[arg-type]
            self._refresh_bars()
            self._append_info(Text(f"✔ Thinking level set to: {lvl}", style="green"))
            return

        if cmd == "/undo":
            self._run_git_undo()
            return

        self._append_info(
            Text(f"Unknown command: {cmd}. Type /help for options.", style="bold #D96570"),
            "chat-entry error-msg",
        )

    def _show_token_table(self) -> None:
        u = self.agent.usage
        table = Table(title="Session Token Telemetry", border_style="#4285F4")
        table.add_column("Metric", style="#24C1E0")
        table.add_column("Last Turn", justify="right")
        table.add_column("Session Total", justify="right", style="bold green")

        table.add_row("Input (incl. cached)", f"{u.last_input:,}", f"{u.total_input:,}")
        table.add_row("Cached Input", f"{u.last_cached:,}", f"{u.total_cached:,}")
        table.add_row("Output", f"{u.last_output:,}", f"{u.total_output:,}")
        table.add_row("Thinking", f"{u.last_thinking:,}", f"{u.total_thinking:,}")
        table.add_row("Active Window Turns", "-", str(len(self.agent.context.completed_turns)))
        table.add_row("Compacted Notes", "-", str(len(self.agent.context.compressed_notes)))
        self._append_info(table)

    @work(thread=True)
    def _run_git_undo(self) -> None:
        if not (self.workspace / ".git").exists():
            self.call_from_thread(
                self._append_info,
                Text("No .git repository found in workspace; /undo unavailable.", style="yellow"),
            )
            return

        status = subprocess.run(
            ["git", "status", "--short"],
            cwd=self.workspace,
            capture_output=True,
            text=True,
            check=False,
        )
        if status.returncode != 0:
            self.call_from_thread(
                self._append_info,
                Text(f"git status failed: {status.stderr.strip()}", style="red"),
            )
            return

        changes = status.stdout.strip()
        if not changes:
            self.call_from_thread(
                self._append_info,
                Text("Working tree is clean; nothing to undo.", style="yellow"),
            )
            return

        card = ApprovalCard(
            title="Revert tracked git changes (`git checkout -- .`)?",
            renderable=Text(changes),
            allow_all=False,
        )

        def _mount_undo() -> None:
            self._pending_approval = card
            self._mount_chat_widget(card)
            self.query_one("#chat-scroll", VerticalScroll).scroll_end(animate=False)

        self.call_from_thread(_mount_undo)
        choice = card.wait_for_decision()

        def _clear_pending() -> None:
            self._pending_approval = None
            self.query_one("#prompt-input", ChatInput).focus()

        self.call_from_thread(_clear_pending)

        if choice != "y":
            self.call_from_thread(self._append_info, Text("Undo cancelled.", style="dim"))
            return

        res = subprocess.run(
            ["git", "checkout", "--", "."],
            cwd=self.workspace,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            self.call_from_thread(
                self._append_info,
                Text("✔ Tracked working-tree changes reverted.", style="green"),
            )
        else:
            self.call_from_thread(
                self._append_info,
                Text(f"git checkout failed: {res.stderr.strip()}", style="red"),
            )