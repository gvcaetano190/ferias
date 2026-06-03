from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RouteDecision:
    route: str
    should_use_tool: bool
    tool_name: str = ""
    tool_arguments: dict | None = None
    reason: str = ""
    confidence: float = 1.0  # 1.0=certeza, 0.0=chute


__all__ = ["RouteDecision"]
