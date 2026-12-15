"""Interactive Rich + Typer terminal UI, slash commands, and HITL diff approval."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Annotated, Any

import typer
from google import genai
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.syntax import Syntax
from rich.table import Table

from gemcode import __version__
from gemcode.agent import GemcodeAgent
from gemcode.config import ThinkingLevel, load_config, resolve_api_key
from gemcode.tools import MutationPreview, ToolSandbox

app = typer.Typer(
    name="gemcode",
    help="Token-efficient AI coding agent built natively for Google Gemini.",
    add_completion=False,
)
console = Console()

VALID_THINK_LEVELS: tuple[str, ...] = ("auto", "low", "medium", "high", "xhigh")


def _prompt_permission(
    tool_name: str,
    _args: dict[str, Any],
    preview: MutationPreview,
) -> str:
    """Display colorized diff or command preview and request [y/n/all] approval."""
    console.print()
    if preview.diff_text:
        syntax = Syntax(preview.diff_text, "diff", theme="monokai", word_wrap=False)
        console.print(Panel(syntax, title=f"[bold yellow]Approve {preview.summary}?[/]"))
    elif preview.command:
        syntax = Syntax(preview.command, "bash", theme="monokai", word_wrap=True)
        console.print(Panel(syntax, title="[bold yellow]Approve shell command?[/]"))
    else:
        console.print(Panel(preview.summary, title=f"[bold yellow]Approve {tool_name}?[/]"))

    choice = Prompt.ask(
        "[bold cyan]Allow action?[/]",
        choices=["y", "n", "all"],
        default="n",
    )
    return choice


def _log_tool_step(name: str, args: dict[str, Any], status: str) -> None:
    target = args.get("path") or args.get("pattern") or args.get("command") or ""
    short = str(target).replace("\n", " ")[:60]
    console.print(f"  [dim]• {name}({short}) -> {status}[/]")


def _print_tokens(
    agent: GemcodeAgent,
    model: str | None = None,
    think_level: str | None = None,
) -> None:
    u = agent.usage
    meta = ""
    if model and think_level:
        meta = f" [dim][{model} | think={think_level}][/]"
    console.print(
        f"[dim]Tokens — turn in: {u.last_input:,} (cached: {u.last_cached:,}) | "
        f"out: {u.last_output:,} | think: {u.last_thinking:,} | "
        f"session total: {u.total_input + u.total_output + u.total_thinking:,}[/]{meta}"
    )


def _show_token_table(agent: GemcodeAgent) -> None:
    u = agent.usage
    table = Table(title="Session Token Telemetry")
    table.add_column("Metric", style="cyan")
    table.add_column("Last Turn", justify="right")
    table.add_column("Session Total", justify="right", style="green")

    table.add_row("Input (incl. cached)", f"{u.last_input:,}", f"{u.total_input:,}")
    table.add_row("Cached Input", f"{u.last_cached:,}", f"{u.total_cached:,}")
    table.add_row("Output", f"{u.last_output:,}", f"{u.total_output:,}")
    table.add_row("Thinking", f"{u.last_thinking:,}", f"{u.total_thinking:,}")
    table.add_row("Active Window Turns", "-", str(len(agent.context.completed_turns)))
    table.add_row("Compacted Notes", "-", str(len(agent.context.compressed_notes)))
    console.print(table)


def _handle_undo(workspace: Path) -> None:
    """Safely revert uncommitted workspace changes via git after confirmation."""
    git_dir = workspace / ".git"
    if not git_dir.exists():
        console.print("[red]No .git repository found in workspace; /undo unavailable.[/]")
        return

    status = subprocess.run(
        ["git", "status", "--short"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    if status.returncode != 0:
        console.print(f"[red]git status failed: {status.stderr.strip()}[/]")
        return

    changes = status.stdout.strip()
    if not changes:
        console.print("[yellow]Working tree is clean; nothing to undo.[/]")
        return

    console.print(Panel(changes, title="[bold yellow]Uncommitted git changes to revert[/]"))
    confirm = Prompt.ask(
        "Revert tracked changes (`git checkout -- .`)?",
        choices=["y", "n"],
        default="n",
    )
    if confirm != "y":
        console.print("[dim]Undo cancelled.[/]")
        return

    res = subprocess.run(
        ["git", "checkout", "--", "."],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0:
        console.print("[green]Tracked working-tree changes reverted.[/]")
    else:
        console.print(f"[red]git checkout failed: {res.stderr.strip()}[/]")


def _print_help() -> None:
    console.print(
        Panel(
            "/clear                       Clear conversation history\n"
            "/tokens                      Show detailed token telemetry\n"
            "/think [auto|low|medium|high|xhigh]  View or override thinking level\n"
            "/undo                        Revert uncommitted git tracked changes\n"
            "/help                        Show this help message\n"
            "/exit                        Quit gemcode",
            title="Slash Commands",
            border_style="blue",
        )
    )


def _handle_slash_command(raw: str, agent: GemcodeAgent, workspace: Path) -> bool:
    """Handle slash commands. Returns False if REPL should exit."""
    parts = raw.strip().split()
    cmd = parts[0].lower()

    if cmd in ("/exit", "/quit"):
        return False
    if cmd == "/help":
        _print_help()
        return True
    if cmd == "/clear":
        agent.clear_history()
        console.print("[green]Conversation history cleared.[/]")
        return True
    if cmd == "/tokens":
        _show_token_table(agent)
        return True
    if cmd == "/undo":
        _handle_undo(workspace)
        return True
    if cmd == "/think":
        if len(parts) == 1:
            console.print(f"[cyan]Current thinking router mode:[/] {agent.router.override}")
            return True
        lvl = parts[1].lower()
        if lvl not in VALID_THINK_LEVELS:
            console.print(f"[red]Invalid level '{lvl}'. Choose: {', '.join(VALID_THINK_LEVELS)}[/]")
            return True
        agent.set_thinking_level(lvl)  # type: ignore[arg-type]
        console.print(f"[green]Thinking level set to:[/] {lvl}")
        return True

    console.print(f"[red]Unknown command: {cmd}. Type /help for options.[/]")
    return True


@app.command()
def main(
    prompt: Annotated[
        str | None,
        typer.Option(
            "--prompt",
            "-p",
            help="Run a single non-interactive prompt and exit.",
        ),
    ] = None,
    lite: Annotated[
        bool,
        typer.Option(
            "--lite",
            help="Use gemini-3.5-flash-lite for lower latency and Free Tier quota.",
        ),
    ] = False,
    think: Annotated[
        str | None,
        typer.Option(
            "--think",
            help="Thinking level override: auto, low, medium, high, or xhigh.",
        ),
    ] = None,
    workspace: Annotated[
        Path | None,
        typer.Option(
            "--workspace",
            "-w",
            help="Workspace root directory.",
        ),
    ] = None,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes",
            "-y",
            help="Auto-approve mutating tool calls (use with caution).",
        ),
    ] = False,
    anywhere: Annotated[
        bool,
        typer.Option(
            "--anywhere",
            "-a",
            help="Allow file and shell tools to access any directory on disk.",
        ),
    ] = False,
) -> None:
    """Launch gemcode interactive coding agent (or run single-shot with --prompt)."""
    api_key = resolve_api_key()
    if not api_key:
        console.print(
            "[bold red]Missing API key.[/] Set GEMINI_API_KEY (or GOOGLE_API_KEY) and retry."
        )
        raise typer.Exit(code=1)

    config = load_config()
    resolved_think: ThinkingLevel = config.default_thinking
    if think is not None:
        if think.lower() not in VALID_THINK_LEVELS:
            console.print(
                f"[red]Invalid --think '{think}'. Choose: {', '.join(VALID_THINK_LEVELS)}[/]"
            )
            raise typer.Exit(code=2)
        resolved_think = think.lower()  # type: ignore[assignment]

    ws_root = (workspace or Path(".")).resolve()
    if not ws_root.is_dir():
        console.print(f"[red]Workspace path is not a directory: {ws_root}[/]")
        raise typer.Exit(code=2)

    client = genai.Client(api_key=api_key)
    unrestricted = anywhere or config.allow_outside_workspace
    sandbox = ToolSandbox(
        ws_root,
        shell_timeout=config.shell_timeout,
        allow_outside_workspace=unrestricted,
    )
    agent = GemcodeAgent(
        client=client,
        config=config,
        sandbox=sandbox,
        lite_mode=lite,
        thinking_override=resolved_think,
        auto_approve_all=yes,
        permission_callback=_prompt_permission,
        tool_log_callback=_log_tool_step,
    )

    if prompt is not None:
        result = agent.run_turn(prompt)
        console.print()
        console.print(Markdown(result.text))
        _print_tokens(agent, result.model_used, result.thinking_level_used)
        return

    console.print(
        Panel(
            f"[bold cyan]gemcode v{__version__}[/]  |  "
            f"model: [green]{agent.model}[/]  |  "
            f"think: [yellow]{agent.router.override}[/]\n"
            f"workspace: [dim]{ws_root}[/]\n"
            "Type a coding task or [bold]/help[/] for commands.",
            border_style="cyan",
        )
    )

    while True:
        try:
            user_input = console.input("\n[bold green]gemcode>[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Goodbye.[/]")
            break

        if not user_input:
            continue

        if user_input.startswith("/"):
            if not _handle_slash_command(user_input, agent, ws_root):
                console.print("[dim]Goodbye.[/]")
                break
            continue

        try:
            result = agent.run_turn(user_input)
        except Exception as exc:
            console.print(f"[bold red]API/Agent Error:[/] {exc}")
            continue

        console.print()
        console.print(Markdown(result.text))
        _print_tokens(agent, result.model_used, result.thinking_level_used)

if __name__ == "__main__":
    app()