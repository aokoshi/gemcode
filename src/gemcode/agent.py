"""Agent loop, adaptive thinking router for gemini-4-hydrogen, and 429/503 retry handler."""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from google import genai
from google.genai import errors, types

from gemcode.config import GemcodeConfig, ThinkingLevel
from gemcode.context import ContextManager, TokenUsage, TurnRecord
from gemcode.prompts import build_system_instruction
from gemcode.tools import (
    READ_ONLY_TOOLS,
    MutationPreview,
    ToolSandbox,
    get_gemini_tools,
)

PermissionCallback = Callable[[str, dict[str, Any], MutationPreview], str]
ToolLogCallback = Callable[[str, dict[str, Any], str], None]
ThinkingCallback = Callable[[bool, str, str], None]
UsageCallback = Callable[[TokenUsage], None]
RetryCallback = Callable[[str], None]

COMPLEX_KEYWORDS: tuple[str, ...] = (
    "architect",
    "refactor",
    "design",
    "debug",
    "race",
    "deadlock",
    "security",
    "vulnerability",
    "migrate",
    "implement",
    "optimize",
    "fix",
)

AUDIT_KEYWORDS: tuple[str, ...] = (
    "deep",
    "audit",
    "xhigh",
    "architecture",
    "concurrency",
    "distributed",
    "rewrite",
)


@dataclass
class TurnResult:
    """Output produced by a single user prompt turn."""

    text: str
    thinking_level_used: str
    model_used: str
    steps: int
    interrupted: bool = False


class ThinkingRouter:
    """Dynamically selects thinking_level based on task complexity and step phase."""

    def __init__(self, override: ThinkingLevel = "auto", lite_mode: bool = False) -> None:
        self.override: ThinkingLevel = override
        self.lite_mode = lite_mode

    def select_level(
        self,
        *,
        user_prompt: str,
        step_index: int,
        last_tools: list[str],
        had_error: bool,
    ) -> str:
        if self.override != "auto":
            if self.lite_mode and self.override == "xhigh":
                return "high"
            return self.override

        if self.lite_mode:
            return "low"

        lowered = user_prompt.lower()

        if had_error:
            return "high"

        if step_index == 0:
            if any(k in lowered for k in AUDIT_KEYWORDS):
                return "xhigh"
            if any(k in lowered for k in COMPLEX_KEYWORDS) or len(user_prompt) > 220:
                return "high"
            return "low"

        if last_tools and all(t in READ_ONLY_TOOLS for t in last_tools):
            if "read_lines" in last_tools and any(k in lowered for k in COMPLEX_KEYWORDS):
                return "high"
            return "low"

        return "high"


class GemcodeAgent:
    """Core Gemini function-calling agent with context pruning and backoff."""

    def __init__(
        self,
        *,
        client: genai.Client,
        config: GemcodeConfig,
        sandbox: ToolSandbox,
        context: ContextManager | None = None,
        lite_mode: bool = False,
        thinking_override: ThinkingLevel | None = None,
        auto_approve_all: bool = False,
        permission_callback: PermissionCallback | None = None,
        tool_log_callback: ToolLogCallback | None = None,
        thinking_callback: ThinkingCallback | None = None,
        usage_callback: UsageCallback | None = None,
        retry_callback: RetryCallback | None = None,
    ) -> None:
        self.client = client
        self.config = config
        self.sandbox = sandbox
        self.context = context or ContextManager(
            window_turns=config.window_turns,
            summarizer_model=config.summarizer_model,
            use_llm_summarizer=config.use_llm_summarizer,
        )
        self.lite_mode = lite_mode
        self.model = config.lite_model if lite_mode else config.primary_model
        self.router = ThinkingRouter(
            override=thinking_override or config.default_thinking,
            lite_mode=lite_mode,
        )
        self.auto_approve_all = auto_approve_all or config.auto_approve_writes
        self.permission_callback = permission_callback
        self.tool_log_callback = tool_log_callback
        self.thinking_callback = thinking_callback
        self.usage_callback = usage_callback
        self.retry_callback = retry_callback
        self.usage = TokenUsage()
        self.tools = get_gemini_tools()
        self.system_instruction = build_system_instruction(
            self.sandbox.workspace_root.name,
            allow_outside_workspace=self.sandbox.allow_outside_workspace,
        )

    def set_thinking_level(self, level: ThinkingLevel) -> None:
        self.router.override = level

    def clear_history(self) -> None:
        self.context.clear()

    def _notify_retry(self, message: str) -> None:
        if self.retry_callback is not None:
            self.retry_callback(message)
        else:
            print(message)

    @staticmethod
    def _sleep_interruptible(
        seconds: float,
        cancel_event: threading.Event | None,
    ) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("Interrupted by user.")
            time.sleep(min(0.15, max(0.0, deadline - time.monotonic())))

    def _call_with_backoff(
        self,
        contents: list[types.Content],
        thinking_level: str,
        cancel_event: threading.Event | None = None,
    ) -> types.GenerateContentResponse:
        """Call Gemini with exponential backoff + jitter, falling back to lite on 503."""
        models_to_try = [self.model]
        if self.model != self.config.lite_model:
            models_to_try.append(self.config.lite_model)

        last_exc: Exception | None = None
        for model_name in models_to_try:
            effective_level = (
                "high"
                if model_name == self.config.lite_model and thinking_level == "xhigh"
                else thinking_level
            )
            gen_config = types.GenerateContentConfig(
                system_instruction=self.system_instruction,
                tools=self.tools,
                thinking_config=types.ThinkingConfig(thinking_level=effective_level),
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            )

            for attempt in range(self.config.max_retries):
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Interrupted by user.")
                try:
                    return self.client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=gen_config,
                    )
                except errors.APIError as exc:
                    last_exc = exc
                    code = getattr(exc, "code", None)
                    msg = str(exc)
                    is_transient = code in (429, 500, 502, 503, 504) or (
                        "429" in msg or "RESOURCE_EXHAUSTED" in msg or "UNAVAILABLE" in msg
                    )
                    if not is_transient:
                        raise
                    if attempt == self.config.max_retries - 1:
                        if model_name != models_to_try[-1]:
                            self._notify_retry(
                                f"{model_name} unavailable ({code}); "
                                f"trying {models_to_try[-1]}..."
                            )
                            break
                        raise
                    raw_delay = min(60.0, self.config.base_backoff_seconds * (2**attempt))
                    jittered = raw_delay * random.uniform(0.5, 1.0)
                    self._notify_retry(
                        f"[retry {attempt + 1}] {code} from {model_name}, wait {jittered:.1f}s"
                    )
                    self._sleep_interruptible(jittered, cancel_event)

        assert last_exc is not None
        raise last_exc

    def run_turn(
        self,
        user_prompt: str,
        cancel_event: threading.Event | None = None,
    ) -> TurnResult:
        """Execute a complete user turn across sequential/parallel tool calls."""
        current_turn_contents: list[types.Content] = [
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_prompt)],
            )
        ]
        tool_events: list[str] = []
        last_tools: list[str] = []
        had_error = False
        last_thinking_level = "low"
        final_text = ""
        steps = 0
        interrupted = False

        try:
            for step in range(self.config.max_tool_steps):
                if cancel_event is not None and cancel_event.is_set():
                    interrupted = True
                    final_text = "Interrupted by user."
                    break

                steps = step + 1
                last_thinking_level = self.router.select_level(
                    user_prompt=user_prompt,
                    step_index=step,
                    last_tools=last_tools,
                    had_error=had_error,
                )

                if self.thinking_callback is not None:
                    phase = "Reasoning" if step == 0 else "Synthesizing"
                    self.thinking_callback(True, last_thinking_level, phase)

                full_contents = self.context.build_contents(current_turn_contents)
                try:
                    response = self._call_with_backoff(
                        full_contents,
                        last_thinking_level,
                        cancel_event=cancel_event,
                    )
                except InterruptedError:
                    interrupted = True
                    final_text = "Interrupted by user."
                    break
                finally:
                    if self.thinking_callback is not None:
                        self.thinking_callback(False, last_thinking_level, "")

                self.usage.record(response.usage_metadata)
                if self.usage_callback is not None:
                    self.usage_callback(self.usage)

                if not response.candidates or response.candidates[0].content is None:
                    final_text = response.text or "(No response returned by model.)"
                    break

                model_content = response.candidates[0].content
                current_turn_contents.append(model_content)

                fn_calls = [
                    part.function_call
                    for part in (model_content.parts or [])
                    if part.function_call is not None
                ]

                if not fn_calls:
                    final_text = response.text or ""
                    break

                response_parts: list[types.Part] = []
                last_tools = []
                had_error = False

                for fc in fn_calls:
                    if cancel_event is not None and cancel_event.is_set():
                        interrupted = True
                        final_text = "Interrupted by user."
                        break

                    tool_name = fc.name or ""
                    tool_args = dict(fc.args) if fc.args else {}
                    last_tools.append(tool_name)

                    result_dict = self._execute_gated_tool(tool_name, tool_args)
                    if "error" in result_dict or (
                        tool_name == "run_shell" and result_dict.get("exit_code", 0) != 0
                    ):
                        had_error = True

                    summary_target = tool_args.get("path") or tool_args.get("command") or ""
                    status = result_dict.get("status") or (
                        "err" if "error" in result_dict else "ok"
                    )
                    event_note = f"{tool_name}({str(summary_target)[:40]})->{status}"
                    tool_events.append(event_note)

                    if (
                        tool_name in ("patch_file", "create_or_delete_file")
                        and "error" not in result_dict
                        and "path" in result_dict
                    ):
                        self.context.record_modified_file(str(result_dict["path"]))

                    if self.tool_log_callback is not None:
                        self.tool_log_callback(tool_name, tool_args, str(status))

                    response_parts.append(
                        types.Part.from_function_response(
                            name=tool_name,
                            response=result_dict,
                        )
                    )

                if interrupted:
                    break

                current_turn_contents.append(
                    types.Content(role="user", parts=response_parts)
                )
            else:
                final_text = (
                    f"Stopped after reaching max_tool_steps={self.config.max_tool_steps}."
                )
        finally:
            if self.thinking_callback is not None:
                self.thinking_callback(False, last_thinking_level, "")

        if not interrupted:
            self.context.finalize_turn(
                TurnRecord(
                    user_text=user_prompt,
                    contents=current_turn_contents,
                    tool_events=tool_events,
                    final_answer=final_text,
                ),
                client=self.client,
            )

        return TurnResult(
            text=final_text,
            thinking_level_used=last_thinking_level,
            model_used=self.model,
            steps=steps,
            interrupted=interrupted,
        )

    def _execute_gated_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Auto-approve read-only tools; gate mutating tools via HITL preview."""
        if name in READ_ONLY_TOOLS or self.auto_approve_all:
            return self.sandbox.execute(name, args)

        try:
            preview = self.sandbox.preview_mutation(name, args)
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

        if self.permission_callback is None:
            return {"status": "denied", "error": "No interactive permission handler available."}

        decision = self.permission_callback(name, args, preview).strip().lower()
        if decision == "all":
            self.auto_approve_all = True
            return self.sandbox.execute(name, args)
        if decision in ("y", "yes"):
            return self.sandbox.execute(name, args)

        return {
            "status": "denied_by_user",
            "message": f"User declined to execute {name}. Do not retry without adjusting approach.",
        }