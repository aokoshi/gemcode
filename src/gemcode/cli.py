"""CLI entrypoint launching the Textual TUI (or headless single-shot --prompt mode)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer
from google import genai
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.syntax import Syntax

from gemcode import __version__
from gemcode.agent import GemcodeAgent
from gemcode.config import ThinkingLevel, load_config, resolve_api_key
from gemcode.tools import MutationPreview, ToolSandbox
from gemcode.tui import VALID_THINK_LEVELS, GemcodeTUI

app = typer.Typer(
    name="gemcode",
    help="Token-efficient AI coding agent built natively for Google Gemini.",
    add_completion=False,
)
console = Console()


def _prompt_permission_cli(
    tool_name: str,
    _args: dict[str, Any],
    preview: MutationPreview,
) -> str:
    """Headless CLI fallback approval prompt used with --prompt."""
    console.print()
    if preview.diff_text:
        syntax = Syntax(preview.diff_text, "diff", theme="monokai", word_wrap=False)
        console.print(Panel(syntax, title=f"[bold yellow]Approve {preview.summary}?[/]"))
    elif preview.command:
        syntax = Syntax(preview.command, "bash", theme="monokai", word_wrap=True)
        console.print(Panel(syntax, title="[bold yellow]Approve shell command?[/]"))
    else:
        console.print(Panel(preview.summary, title=f"[bold yellow]Approve {tool_name}?[/]"))

    return Prompt.ask("[bold cyan]Allow action?[/]", choices=["y", "n", "all"], default="n")


def _log_tool_step_cli(name: str, args: dict[str, Any], status: str) -> None:
    target = args.get("path") or args.get("pattern") or args.get("command") or ""
    short = str(target).replace("\n", " ")[:60]
    console.print(f"  [dim]• {name}({short}) -> {status}[/]")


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
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            help="Show gemcode version and exit.",
        ),
    ] = False,
) -> None:
    """Launch gemcode TUI (or run single-shot with --prompt)."""
    if version:
        console.print(f"gemcode v{__version__}")
        raise typer.Exit(code=0)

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
    sandbox = ToolSandbox(
        ws_root,
        shell_timeout=config.shell_timeout,
        allow_outside_workspace=anywhere or config.allow_outside_workspace,
    )

    if prompt is not None:
        agent = GemcodeAgent(
            client=client,
            config=config,
            sandbox=sandbox,
            lite_mode=lite,
            thinking_override=resolved_think,
            auto_approve_all=yes,
            permission_callback=_prompt_permission_cli,
            tool_log_callback=_log_tool_step_cli,
        )
        try:
            result = agent.run_turn(prompt)
        except Exception as exc:
            console.print(f"[bold red]API/Agent Error:[/] {exc}")
            raise typer.Exit(code=1) from exc

        console.print()
        console.print(Markdown(result.text))
        u = agent.usage
        console.print(
            f"[dim]Tokens — turn in: {u.last_input:,} (cached: {u.last_cached:,}) | "
            f"out: {u.last_output:,} | think: {u.last_thinking:,}[/] "
            f"[dim][{result.model_used} | think={result.thinking_level_used}][/]"
        )
        return

    agent = GemcodeAgent(
        client=client,
        config=config,
        sandbox=sandbox,
        lite_mode=lite,
        thinking_override=resolved_think,
        auto_approve_all=yes,
    )
    tui = GemcodeTUI(agent=agent, workspace=ws_root)
    tui.run()


if __name__ == "__main__":
    app()