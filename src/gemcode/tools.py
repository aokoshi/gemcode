"""Six minimalist, workspace-sandboxed computer/file/shell tools (< 1,500 schema tokens)."""

from __future__ import annotations

import difflib
import os
import platform
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from google.genai import types
from pydantic import BaseModel, Field

from gemcode.context import IgnoreFilter

MAX_READ_LINES = 200
MAX_SEARCH_MATCHES = 30
SHELL_HEAD_LINES = 50
SHELL_TAIL_LINES = 100


# --- Strict Pydantic Tool Input Schemas ---


class RepoMapInput(BaseModel):
    path: str = Field(default=".", description="Relative or absolute directory path.")
    max_depth: int = Field(default=3, ge=1, le=3, description="Tree depth (1-3).")


class SearchCodeInput(BaseModel):
    pattern: str = Field(description="Regex pattern to search for.")
    path: str = Field(default=".", description="Directory or file path.")
    glob: str | None = Field(default=None, description="Optional file glob, e.g. '*.py'.")


class ReadLinesInput(BaseModel):
    path: str = Field(description="File path.")
    start_line: int = Field(default=1, ge=1, description="1-based start line.")
    end_line: int = Field(default=200, ge=1, description="1-based end line (max 200 lines).")


class SearchReplaceBlock(BaseModel):
    search: str = Field(description="Exact existing snippet to replace.")
    replace: str = Field(description="Replacement code snippet.")


class PatchFileInput(BaseModel):
    path: str = Field(description="File path to patch.")
    edits: list[SearchReplaceBlock] = Field(
        min_length=1,
        description="Ordered SEARCH/REPLACE blocks.",
    )


class CreateOrDeleteFileInput(BaseModel):
    path: str = Field(description="File path.")
    action: Literal["create", "delete"] = Field(description="Operation: create or delete.")
    content: str | None = Field(default=None, description="File content when action='create'.")


class RunShellInput(BaseModel):
    command: str = Field(description="Shell command to execute.")
    cwd: str | None = Field(default=None, description="Optional working directory.")


READ_ONLY_TOOLS: frozenset[str] = frozenset({"repo_map", "search_code", "read_lines"})
MUTATING_TOOLS: frozenset[str] = frozenset({"patch_file", "create_or_delete_file", "run_shell"})


def get_gemini_tools() -> list[types.Tool]:
    """Build compact Gemini FunctionDeclarations (< 1,500 tokens total)."""
    declarations = [
        types.FunctionDeclaration(
            name="repo_map",
            description="List directory tree up to depth 3, honoring .gitignore/.geminiignore.",
            parameters_json_schema=RepoMapInput.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="search_code",
            description="Regex search returning up to 30 'file:line:snippet' matches.",
            parameters_json_schema=SearchCodeInput.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="read_lines",
            description="Read 1-based line range from a file (capped at 200 lines).",
            parameters_json_schema=ReadLinesInput.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="patch_file",
            description="Apply surgical SEARCH/REPLACE blocks to an existing file.",
            parameters_json_schema=PatchFileInput.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="create_or_delete_file",
            description="Create/overwrite a file or delete an obsolete file.",
            parameters_json_schema=CreateOrDeleteFileInput.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="run_shell",
            description=(
                "Run a terminal command; "
                "output capped (first 50 + last 100 lines)."
            ),
            parameters_json_schema=RunShellInput.model_json_schema(),
        ),
    ]
    return [types.Tool(function_declarations=declarations)]


def truncate_shell_output(text: str) -> str:
    """Keep only the first 50 and last 100 lines of command output."""
    lines = text.splitlines()
    if len(lines) <= SHELL_HEAD_LINES + SHELL_TAIL_LINES:
        return text
    omitted = len(lines) - (SHELL_HEAD_LINES + SHELL_TAIL_LINES)
    head = lines[:SHELL_HEAD_LINES]
    tail = lines[-SHELL_TAIL_LINES:]
    return "\n".join([*head, f"... [{omitted} lines truncated] ...", *tail])


@dataclass
class MutationPreview:
    """Human-in-the-loop preview rendered before executing a mutating tool."""

    summary: str
    diff_text: str | None = None
    command: str | None = None


class ToolSandbox:
    """Executes all 6 tools inside workspace root (or anywhere when unrestricted)."""

    def __init__(
        self,
        workspace_root: Path,
        shell_timeout: int = 60,
        allow_outside_workspace: bool = False,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        self.shell_timeout = shell_timeout
        self.allow_outside_workspace = allow_outside_workspace
        self.ignore = IgnoreFilter(self.workspace_root)

    def resolve_safe_path(self, rel_path: str, *, allow_git: bool = False) -> Path:
        """Resolve a path; enforce workspace confinement unless unrestricted."""
        if not rel_path or rel_path.strip() == "":
            raise ValueError("Path must not be empty.")
        raw = Path(rel_path).expanduser()
        candidate = raw.resolve() if raw.is_absolute() else (self.workspace_root / raw).resolve()

        if (
            not self.allow_outside_workspace
            and not candidate.is_relative_to(self.workspace_root)
        ):
            raise PermissionError(
                f"Blocked path traversal outside workspace root: {rel_path}"
            )

        if not allow_git and ".git" in candidate.parts:
            raise PermissionError("Direct modification or access to .git internals is blocked.")

        return candidate

    def rel_str(self, path: Path) -> str:
        """Return workspace-relative POSIX path, or full POSIX path if outside."""
        resolved = path.resolve()
        if resolved.is_relative_to(self.workspace_root):
            rel = resolved.relative_to(self.workspace_root)
            return "." if str(rel) == "." else rel.as_posix()
        return resolved.as_posix()

    # --- Preview Helpers (for Human-in-the-Loop Gate) ---

    def preview_mutation(self, name: str, args: dict[str, Any]) -> MutationPreview:
        """Validate args and produce a diff/command preview before execution."""
        if name == "patch_file":
            parsed = PatchFileInput.model_validate(args)
            target = self.resolve_safe_path(parsed.path)
            if not target.is_file():
                raise FileNotFoundError(f"File not found: {parsed.path}")
            original = target.read_text(encoding="utf-8", errors="replace")
            updated = self._compute_patched_content(original, parsed.edits, parsed.path)
            diff = self._unified_diff(original, updated, parsed.path)
            return MutationPreview(
                summary=f"Patch {parsed.path} ({len(parsed.edits)} block(s))",
                diff_text=diff,
            )

        if name == "create_or_delete_file":
            parsed = CreateOrDeleteFileInput.model_validate(args)
            target = self.resolve_safe_path(parsed.path)
            if parsed.action == "create":
                new_content = parsed.content if parsed.content is not None else ""
                old_content = (
                    target.read_text(encoding="utf-8", errors="replace")
                    if target.is_file()
                    else ""
                )
                verb = "Overwrite" if target.exists() else "Create"
                diff = self._unified_diff(old_content, new_content, parsed.path)
                return MutationPreview(summary=f"{verb} {parsed.path}", diff_text=diff)
            old_content = (
                target.read_text(encoding="utf-8", errors="replace")
                if target.is_file()
                else ""
            )
            diff = self._unified_diff(old_content, "", parsed.path)
            return MutationPreview(summary=f"Delete {parsed.path}", diff_text=diff)

        if name == "run_shell":
            parsed = RunShellInput.model_validate(args)
            label = f"Execute shell command (cwd={parsed.cwd})" if parsed.cwd else "Execute command"
            return MutationPreview(
                summary=label,
                command=parsed.command,
            )

        return MutationPreview(summary=name)

    # --- Tool Implementations ---

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Dispatch and execute a validated tool call, returning JSON-serializable dict."""
        try:
            if name == "repo_map":
                return self.repo_map(RepoMapInput.model_validate(args))
            if name == "search_code":
                return self.search_code(SearchCodeInput.model_validate(args))
            if name == "read_lines":
                return self.read_lines(ReadLinesInput.model_validate(args))
            if name == "patch_file":
                return self.patch_file(PatchFileInput.model_validate(args))
            if name == "create_or_delete_file":
                return self.create_or_delete_file(CreateOrDeleteFileInput.model_validate(args))
            if name == "run_shell":
                return self.run_shell(RunShellInput.model_validate(args))
            return {"error": f"Unknown tool: {name}"}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    def repo_map(self, params: RepoMapInput) -> dict[str, Any]:
        root = self.resolve_safe_path(params.path)
        if not root.is_dir():
            return {"error": f"Not a directory: {params.path}"}

        header = "." if root == self.workspace_root else self.rel_str(root)
        lines: list[str] = [f"{header}/"]
        max_entries = 250
        truncated = False

        def walk(current: Path, depth: int, prefix: str) -> None:
            nonlocal truncated
            if depth > params.max_depth or truncated:
                return
            try:
                entries = sorted(
                    current.iterdir(),
                    key=lambda p: (not p.is_dir(), p.name.lower()),
                )
            except OSError:
                return

            visible: list[Path] = []
            for entry in entries:
                if entry.is_symlink():
                    try:
                        resolved = entry.resolve()
                        if (
                            not self.allow_outside_workspace
                            and not resolved.is_relative_to(self.workspace_root)
                        ):
                            continue
                    except OSError:
                        continue
                base = self.workspace_root if entry.is_relative_to(self.workspace_root) else root
                rel = entry.relative_to(base)
                if self.ignore.is_ignored(rel, is_dir=entry.is_dir()):
                    continue
                visible.append(entry)

            for idx, entry in enumerate(visible):
                if len(lines) >= max_entries:
                    truncated = True
                    return
                is_last = idx == len(visible) - 1
                branch = "└── " if is_last else "├── "
                suffix = "/" if entry.is_dir() else ""
                lines.append(f"{prefix}{branch}{entry.name}{suffix}")
                if entry.is_dir() and depth < params.max_depth:
                    child_prefix = f"{prefix}{'    ' if is_last else '│   '}"
                    walk(entry, depth + 1, child_prefix)

        walk(root, 1, "")
        if truncated:
            lines.append(f"... [tree truncated at {max_entries} entries]")

        return {"tree": "\n".join(lines)}

    def search_code(self, params: SearchCodeInput) -> dict[str, Any]:
        target = self.resolve_safe_path(params.path)
        if not target.exists():
            return {"error": f"Path not found: {params.path}"}

        try:
            compiled = re.compile(params.pattern)
        except re.error as exc:
            return {"error": f"Invalid regex: {exc}"}

        rg_bin = shutil.which("rg")
        if rg_bin is not None:
            matches = self._search_with_rg(rg_bin, target, params.pattern, params.glob)
            if matches is not None:
                return {
                    "matches": matches[:MAX_SEARCH_MATCHES],
                    "count": len(matches[:MAX_SEARCH_MATCHES]),
                    "capped": len(matches) >= MAX_SEARCH_MATCHES,
                }

        matches = self._search_python(target, compiled, params.glob)
        return {
            "matches": matches[:MAX_SEARCH_MATCHES],
            "count": len(matches[:MAX_SEARCH_MATCHES]),
            "capped": len(matches) >= MAX_SEARCH_MATCHES,
        }

    def _search_with_rg(
        self,
        rg_bin: str,
        target: Path,
        pattern: str,
        glob: str | None,
    ) -> list[str] | None:
        cmd = [
            rg_bin,
            "--line-number",
            "--no-heading",
            "--color=never",
            "--max-filesize=512K",
            "-g",
            "!.git/**",
            "-g",
            "!node_modules/**",
            "-g",
            "!__pycache__/**",
            "-g",
            "!.venv/**",
        ]
        if (self.workspace_root / ".geminiignore").is_file():
            cmd.extend(["--ignore-file", str(self.workspace_root / ".geminiignore")])
        if glob:
            cmd.extend(["-g", glob])
        cmd.extend(["-e", pattern, str(target)])

        try:
            proc = subprocess.run(
                cmd,
                cwd=self.workspace_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None

        if proc.returncode not in (0, 1):
            return None

        results: list[str] = []
        for raw_line in proc.stdout.splitlines():
            parts = raw_line.split(":", 2)
            if len(parts) == 3:
                rel = self.rel_str(Path(parts[0]).resolve())
                if self.ignore.is_ignored(rel, is_dir=False):
                    continue
                snippet = parts[2].strip()[:180]
                results.append(f"{rel}:{parts[1]}:{snippet}")
                if len(results) >= MAX_SEARCH_MATCHES:
                    break
        return results

    def _search_python(
        self,
        target: Path,
        compiled: re.Pattern[str],
        glob: str | None,
    ) -> list[str]:
        results: list[str] = []
        files: list[Path] = []
        base_root = target if target.is_dir() else target.parent

        if target.is_file():
            files = [target]
        else:
            for root, dirs, filenames in os.walk(target):
                root_path = Path(root)
                rel_root = root_path.relative_to(base_root)
                dirs[:] = [
                    d
                    for d in sorted(dirs)
                    if not self.ignore.is_ignored(rel_root / d, is_dir=True)
                ]
                for fname in sorted(filenames):
                    fpath = root_path / fname
                    rel_f = fpath.relative_to(base_root)
                    if self.ignore.is_ignored(rel_f, is_dir=False):
                        continue
                    if glob and not fpath.match(glob):
                        continue
                    files.append(fpath)

        for fpath in files:
            try:
                if fpath.stat().st_size > 512_000:
                    continue
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            rel = self.rel_str(fpath)
            for lineno, line in enumerate(text.splitlines(), start=1):
                if compiled.search(line):
                    results.append(f"{rel}:{lineno}:{line.strip()[:180]}")
                    if len(results) >= MAX_SEARCH_MATCHES:
                        return results
        return results

    def read_lines(self, params: ReadLinesInput) -> dict[str, Any]:
        target = self.resolve_safe_path(params.path)
        if not target.is_file():
            return {"error": f"File not found: {params.path}"}

        start = params.start_line
        requested_end = params.end_line
        if requested_end < start:
            return {"error": "end_line must be >= start_line"}

        capped_end = min(requested_end, start + MAX_READ_LINES - 1)
        was_capped = capped_end < requested_end

        with target.open("r", encoding="utf-8", errors="replace") as fh:
            all_lines = fh.readlines()

        total_lines = len(all_lines)
        if total_lines == 0:
            return {"path": self.rel_str(target), "total_lines": 0, "content": ""}

        if start > total_lines:
            return {
                "error": f"start_line {start} exceeds file length ({total_lines} lines).",
            }

        actual_end = min(capped_end, total_lines)
        selected = all_lines[start - 1 : actual_end]
        formatted: list[str] = []
        for idx, raw in enumerate(selected, start=start):
            clean = raw.rstrip("\r\n")
            if len(clean) > 500:
                clean = clean[:500] + " ...[line truncated]"
            formatted.append(f"{idx:>4} | {clean}")

        return {
            "path": self.rel_str(target),
            "start_line": start,
            "end_line": actual_end,
            "total_lines": total_lines,
            "capped_at_200": was_capped,
            "content": "\n".join(formatted),
        }

    def patch_file(self, params: PatchFileInput) -> dict[str, Any]:
        target = self.resolve_safe_path(params.path)
        if not target.is_file():
            return {"error": f"File not found: {params.path}"}

        original = target.read_text(encoding="utf-8", errors="replace")
        updated = self._compute_patched_content(original, params.edits, params.path)
        target.write_text(updated, encoding="utf-8")
        diff = self._unified_diff(original, updated, params.path)
        return {
            "status": "patched",
            "path": self.rel_str(target),
            "blocks_applied": len(params.edits),
            "diff": diff,
        }

    @staticmethod
    def _compute_patched_content(
        original: str,
        edits: list[SearchReplaceBlock],
        path_label: str,
    ) -> str:
        content = original
        for idx, block in enumerate(edits, start=1):
            count = content.count(block.search)
            if count == 0:
                raise ValueError(
                    f"Edit block #{idx} SEARCH snippet not found in {path_label}. "
                    "Re-read the target lines and ensure exact indentation."
                )
            if count > 1:
                raise ValueError(
                    f"Edit block #{idx} SEARCH snippet matched {count} times in {path_label}. "
                    "Include more surrounding lines so the match is unique."
                )
            content = content.replace(block.search, block.replace, 1)
        return content

    def create_or_delete_file(self, params: CreateOrDeleteFileInput) -> dict[str, Any]:
        target = self.resolve_safe_path(params.path)
        if params.action == "create":
            target.parent.mkdir(parents=True, exist_ok=True)
            existed = target.exists()
            text = params.content if params.content is not None else ""
            target.write_text(text, encoding="utf-8")
            return {
                "status": "overwritten" if existed else "created",
                "path": self.rel_str(target),
                "bytes": len(text.encode("utf-8")),
            }

        if not target.exists():
            return {"error": f"Cannot delete; file does not exist: {params.path}"}
        if target.is_dir():
            return {"error": f"Refusing to delete directory via file tool: {params.path}"}
        target.unlink()
        return {"status": "deleted", "path": self.rel_str(target)}

    def run_shell(self, params: RunShellInput) -> dict[str, Any]:
        cmd = params.command.strip()
        if not cmd:
            return {"error": "Command must not be empty."}

        work_dir = self.resolve_safe_path(params.cwd) if params.cwd else self.workspace_root
        if not work_dir.is_dir():
            return {"error": f"Working directory not found: {work_dir}"}

        is_windows = platform.system() == "Windows"
        if is_windows:
            pwsh = shutil.which("pwsh") or shutil.which("powershell")
            if pwsh:
                exec_args: Any = [pwsh, "-NoProfile", "-Command", cmd]
                use_shell = False
            else:
                exec_args = cmd
                use_shell = True
        else:
            exec_args = cmd
            use_shell = True

        try:
            proc = subprocess.run(
                exec_args,
                shell=use_shell,
                cwd=work_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.shell_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "exit_code": -1,
                "error": f"Command timed out after {self.shell_timeout}s.",
            }

        combined_parts: list[str] = []
        if proc.stdout:
            combined_parts.append(proc.stdout.rstrip())
        if proc.stderr:
            combined_parts.append(f"[stderr]\n{proc.stderr.rstrip()}")
        combined = "\n".join(combined_parts)

        return {
            "exit_code": proc.returncode,
            "output": truncate_shell_output(combined),
        }

    @staticmethod
    def _unified_diff(old: str, new: str, path_label: str) -> str:
        lines = difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{path_label}",
            tofile=f"b/{path_label}",
        )
        return "".join(lines) or "(no textual changes)"