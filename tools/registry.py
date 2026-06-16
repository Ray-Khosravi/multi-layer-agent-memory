"""
Tool registry / allowlist (Instructions section 21, Phase 11).

This is the security boundary between the model and tool execution. The model
can only name a tool and supply arguments; it can NOT execute arbitrary code.
The registry:

  * rejects any tool name that is not explicitly registered (allowlist),
  * validates raw input against the tool's Pydantic input schema before the
    handler ever runs (so malformed model output is caught, not executed).

The handler receives a validated request object, never the raw model output.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from core.exceptions import ToolValidationError, UnknownToolError

ToolHandler = Callable[[BaseModel], Awaitable[Any]]


class ToolSpec:
    """A registered tool: its input schema and async handler."""

    def __init__(self, name: str, input_model: type[BaseModel], handler: ToolHandler) -> None:
        self.name = name
        self.input_model = input_model
        self.handler = handler


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, name: str, input_model: type[BaseModel], handler: ToolHandler) -> None:
        self._tools[name] = ToolSpec(name, input_model, handler)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def get(self, name: str) -> ToolSpec:
        spec = self._tools.get(name)
        if spec is None:
            raise UnknownToolError("Tool is not in the allowlist", details={"tool": name})
        return spec

    async def execute(self, name: str, raw_input: dict[str, Any]) -> Any:
        """Validate raw input against the tool schema, then run the handler."""
        spec = self.get(name)
        try:
            request = spec.input_model.model_validate(raw_input)
        except PydanticValidationError as exc:
            raise ToolValidationError(
                "Invalid tool input",
                details={"tool": name, "errors": exc.errors(include_url=False)},
            ) from exc
        return await spec.handler(request)
