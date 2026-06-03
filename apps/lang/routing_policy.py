from __future__ import annotations

from apps.lang.routing.intent import RouteDecision


HIGH_CONFIDENCE_THRESHOLD = 0.85
MEDIUM_CONFIDENCE_THRESHOLD = 0.60


def confidence_band(confidence: float) -> str:
    value = max(0.0, min(float(confidence or 0.0), 1.0))
    if value >= HIGH_CONFIDENCE_THRESHOLD:
        return "high"
    if value >= MEDIUM_CONFIDENCE_THRESHOLD:
        return "medium"
    return "low"


def should_use_model_router(
    decision: RouteDecision,
    *,
    use_model_router: bool = True,
    force_model_router: bool = False,
) -> bool:
    if not use_model_router:
        return False
    if force_model_router:
        return True
    return confidence_band(decision.confidence) != "high"
