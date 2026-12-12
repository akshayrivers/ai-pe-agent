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
    from app.audit import record
    from app.faults import tool_error_message
    from app.notify import add_message

    fn = impl.TOOLS.get(name)
    if fn is None:
        return ToolResult(output=f"unknown tool {name}", ok=False)
    fault = tool_error_message(name)
    if fault:
        record(
            ctx.session,
            case_id=ctx.case.id,
            kind="fault",
            actor="fault",
            tool_name=name,
            input_obj={"mode": "tool_error", "tool": name},
            output_obj={"message": fault},
        )
        add_message(ctx.session, ctx.case, "system", fault)
        ctx.session.commit()
        try:
            raise RuntimeError(fault)
        except Exception as exc:
            return ToolResult(output=f"{type(exc).__name__}: {exc}", ok=False)
    try:
        return fn(ctx, args or {})
    except Exception as exc:
        return ToolResult(output=f"{type(exc).__name__}: {exc}", ok=False)
