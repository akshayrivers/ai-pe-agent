"""Apply a replacement to sandbox source without exact snippet matching."""

from __future__ import annotations

import ast


class PatchApplyError(LookupError):
    pass


def replace_function(source: str, function_name: str, new_function: str) -> str:
    """Replace a top-level or class-level function by its AST line range."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise PatchApplyError(f"source is not valid Python: {exc}") from exc
    target = _find_function(tree, function_name)
    if target is None:
        raise PatchApplyError(f"function {function_name} not found")
    start = target.lineno
    if target.decorator_list:
        start = target.decorator_list[0].lineno
    end = target.end_lineno or target.lineno
    lines = source.splitlines(keepends=True)
    replacement = new_function.strip() + "\n"
    return "".join(lines[: start - 1]) + replacement + "".join(lines[end:])


def apply_patch(
    source: str,
    *,
    function_name: str = "",
    new_function: str = "",
    new_source: str = "",
) -> str:
    """Replace one function, or the whole file when it is shorter than 150 lines."""
    name = (function_name or "").strip()
    body = new_function or ""
    whole = new_source or ""
    if name and name != "__file__":
        try:
            return replace_function(source, name, body)
        except PatchApplyError:
            if _line_count(source) < 150 and whole.strip():
                return _ensure_newline(whole)
            if _line_count(source) < 150 and _usable_whole_file(body):
                return _ensure_newline(body)
            raise
    if _line_count(source) < 150 and (whole.strip() or _usable_whole_file(body)):
        return _ensure_newline(whole or body)
    raise PatchApplyError("provide function_name plus new_function, or new_source for a file under 150 lines")


def _find_function(tree: ast.AST, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    for node in getattr(tree, "body", []):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == name:
                    return child
    return None


def _line_count(source: str) -> int:
    return len(source.splitlines())


def _usable_whole_file(text: str) -> bool:
    stripped = text.strip()
    return bool(stripped) and ("def " in stripped or "import " in stripped)


def _ensure_newline(text: str) -> str:
    text = text.strip() + "\n"
    return text
