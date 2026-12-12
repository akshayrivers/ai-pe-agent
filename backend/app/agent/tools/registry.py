from dataclasses import dataclass

from app.agent.tools import impl


@dataclass
class ToolResult:
    output: str
    user_message: str | None = None
    pause: bool = False
    terminal: bool = False
    ok: bool = True


def execute(name: str, args: dict, ctx) -> ToolResult:
    fn = impl.TOOLS.get(name)
    if fn is None:
        return ToolResult(output=f"unknown tool {name}", ok=False)
    try:
        return fn(ctx, args or {})
    except Exception as exc:
        return ToolResult(output=f"{type(exc).__name__}: {exc}", ok=False)
