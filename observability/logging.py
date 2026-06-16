"""
Structured logging (Instructions section 22, Phase 18).

structlog with a redaction processor so secrets never reach the logs: loyalty
numbers, emails, and bearer tokens are masked, and a raw `user_id` is replaced
with a non-reversible `user_id_hash`. Output is JSON in production, pretty in dev.
"""

import logging
from typing import Any

import structlog

from core.security import hash_user_id, redact_text


def redact_processor(
    logger: object, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Mask sensitive values and hash raw user ids in every log event."""
    for key, value in list(event_dict.items()):
        if isinstance(value, str):
            event_dict[key] = redact_text(value)
    if "user_id" in event_dict and isinstance(event_dict["user_id"], str):
        event_dict["user_id_hash"] = hash_user_id(event_dict.pop("user_id"))
    return event_dict


def configure_logging(*, level: str = "INFO", json_output: bool = True) -> None:
    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        redact_processor,
    ]
    processors.append(
        structlog.processors.JSONRenderer() if json_output else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> Any:
    return structlog.get_logger(name)
