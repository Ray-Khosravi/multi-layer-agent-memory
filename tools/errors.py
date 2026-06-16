"""
Tool-layer errors (Instructions section 12, Phase 11).

Builds on the domain tool errors in core.exceptions. ToolTimeoutError is added
here because timeouts are a tool-execution concern. ToolExecutionStatus labels
every execution for the audit record.
"""

from enum import StrEnum

from core.exceptions import ToolError


class ToolTimeoutError(ToolError):
    """A tool exceeded its configured timeout. Potentially retryable."""

    http_status = 504
    error_code = "tool_timeout"


class ToolExecutionStatus(StrEnum):
    SUCCEEDED = "succeeded"
    VALIDATION_FAILED = "validation_failed"
    TIMED_OUT = "timed_out"
    FAILED = "failed"
