"""Unit tests for gemcode sandbox security, token/schema budgets, and context pruning."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from gemcode.agent import ThinkingRouter
from gemcode.context import ContextManager, TurnRecord
from gemcode.prompts import SYSTEM_PROMPT
from gemcode.tools import ToolSandbox, get_gemini_tools, truncate_shell_output


def test_tool_schema_and_prompt_token_budgets() -> None:
    tools = get_gemini_tools()
    declarations = tools[0].function_declarations or []
    assert len(declarations) == 6

    schema_json = json.dumps([d.model_dump(mode="json", exclude_none=True) for d in declarations])
    approx_schema_tokens = len(schema_json) // 4
    approx_prompt_tokens = len(SYSTEM_PROMPT) // 4

    assert approx_schema_tokens < 1500
    assert approx_prompt_tokens < 600


def test_path_traversal_blocked(tmp_path: Path) -> None:
    sandbox = ToolSandbox(tmp_path)
    with pytest.raises(PermissionError):
        sandbox.resolve_safe_path("../outside.txt")
    with pytest.raises(PermissionError):
        sandbox.resolve_safe_path("/etc/passwd")
    with pytest.raises(PermissionError):
        sandbox.resolve_safe_path(".git/config")


def test_repo_map_and_geminiignore(tmp_path: Path) -> None:
    (tmp_path / ".geminiignore").write_text("secrets/\n*.secret\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "pkg.js").write_text("x=1\n", encoding="utf-8")
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "key.txt").write_text("abc\n", encoding="utf-8")
    (tmp_path / "api.secret").write_text("xyz\n", encoding="utf-8")

    sandbox = ToolSandbox(tmp_path)
    res = sandbox.execute("repo_map", {"path": ".", "max_depth": 3})
    tree = res["tree"]
    assert "main.py" in tree
    assert "node_modules" not in tree
    assert "secrets" not in tree
    assert "api.secret" not in tree


def test_read_lines_cap_and_patch_file(tmp_path: Path) -> None:
    target = tmp_path / "sample.py"
    target.write_text("\n".join(f"line_{i} = {i}" for i in range(1, 260)), encoding="utf-8")

    sandbox = ToolSandbox(tmp_path)
    read_res = sandbox.execute(
        "read_lines",
        {"path": "sample.py", "start_line": 1, "end_line": 250},
    )
    assert read_res["end_line"] == 200
    assert read_res["capped_at_200"] is True

    patch_res = sandbox.execute(
        "patch_file",
        {
            "path": "sample.py",
            "edits": [{"search": "line_2 = 2", "replace": "line_2 = 999"}],
        },
    )
    assert patch_res["status"] == "patched"
    assert "line_2 = 999" in target.read_text(encoding="utf-8")


def test_shell_output_truncation() -> None:
    lines = [f"L{i}" for i in range(1, 301)]
    out = truncate_shell_output("\n".join(lines))
    out_lines = out.splitlines()
    assert out_lines[0] == "L1"
    assert out_lines[49] == "L50"
    assert "150 lines truncated" in out_lines[50]
    assert out_lines[-1] == "L300"


def test_sliding_window_compaction() -> None:
    ctx = ContextManager(window_turns=4, use_llm_summarizer=False)
    for i in range(6):
        ctx.finalize_turn(
            TurnRecord(
                user_text=f"Task {i}",
                contents=[],
                tool_events=[f"read_lines(file_{i}.py)->ok"],
                final_answer=f"Done {i}",
            )
        )
    assert len(ctx.completed_turns) == 4
    assert len(ctx.compressed_notes) == 2
    assert "Task 0" in ctx.compressed_notes[0]


def test_adaptive_thinking_router() -> None:
    router = ThinkingRouter(override="auto", lite_mode=False)
    assert router.select_level(
        user_prompt="Find where User is defined",
        step_index=0,
        last_tools=[],
        had_error=False,
    ) == "low"
    assert router.select_level(
        user_prompt="Refactor the payment retry queue for race conditions",
        step_index=0,
        last_tools=[],
        had_error=False,
    ) == "high"
    assert router.select_level(
        user_prompt="Deep architecture audit of distributed lock",
        step_index=0,
        last_tools=[],
        had_error=False,
    ) == "xhigh"

def test_tui_mounts_and_handles_slash_commands(tmp_path: Path) -> None:
    import asyncio
    from unittest.mock import MagicMock

    from gemcode.agent import GemcodeAgent
    from gemcode.config import GemcodeConfig
    from gemcode.tui import ChatInput, GemcodeTUI, ThinkingBanner

    async def _run() -> None:
        agent = GemcodeAgent(
            client=MagicMock(),
            config=GemcodeConfig(),
            sandbox=ToolSandbox(tmp_path),
        )
        app = GemcodeTUI(agent=agent, workspace=tmp_path)
        async with app.run_test() as pilot:
            banner = app.query_one("#thinking-banner", ThinkingBanner)
            assert banner.has_class("hidden")

            banner.start("high")
            assert not banner.has_class("hidden")
            banner.stop()
            assert banner.has_class("hidden")

            inp = app.query_one("#prompt-input", ChatInput)
            inp.insert("/think high")
            await pilot.press("enter")
            assert agent.router.override == "high"

    asyncio.run(_run())