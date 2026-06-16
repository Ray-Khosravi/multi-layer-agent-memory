"""Unit test for degraded-mode handling in the retrieve node (Phase 16)."""

from typing import Any

import pytest

from agent.graph.nodes import WorkflowNodes
from agent.services.context_assembler import ContextAssembler
from agent.services.summarization_service import SummarizationService
from core.exceptions import DependencyUnavailableError
from llm.fake import FakeChatModel
from memory.policy.confirmation import ConfirmationService
from memory.policy.decision_engine import DecisionEngine

pytestmark = pytest.mark.unit


class _DownMemoryRepo:
    async def retrieve_ranked(self, **kwargs: Any) -> list:
        raise DependencyUnavailableError("long-term store is down")


def _nodes(memory_repo: Any) -> WorkflowNodes:
    return WorkflowNodes(
        profile_repo=None,  # not used by the retrieve node
        memory_repo=memory_repo,
        assembler=ContextAssembler(),
        policy=DecisionEngine(),
        llm=FakeChatModel(),
        summarizer=SummarizationService(),
        confirmation=ConfirmationService(),
    )


async def test_retrieval_failure_enters_degraded_mode() -> None:
    nodes = _nodes(_DownMemoryRepo())
    result = await nodes.retrieve_long_term_memories(
        {"user_id": "u", "messages": [{"role": "user", "content": "plan a trip"}]}
    )
    assert result["degraded_mode"] is True
    assert result["retrieved_memories"] == []
