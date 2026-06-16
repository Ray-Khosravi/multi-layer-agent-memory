"""
LangGraph workflow nodes (Instructions section 11, Phase 10).

Nodes are methods on WorkflowNodes so they can hold dependencies (repositories,
assembler, policy, LLM) while LangGraph still calls them with just the state.
Each node returns ONLY the state keys it owns; LangGraph merges them (messages
are appended via the reducer, everything else replaced).

This is the wiring that makes one user message flow through all memory layers:
load profile -> retrieve long-term -> assemble context -> classify -> extract ->
generate (FakeChatModel) -> evaluate memory candidates -> persist -> summarize ->
validate.
"""

import re
from typing import Any

from agent.graph.prompts import SYSTEM_PROMPT
from agent.graph.state import ConversationGraphState
from agent.schemas.agent import WorkflowStatus
from agent.services.context_assembler import ContextAssembler
from agent.services.summarization_service import SummarizationService
from core.exceptions import ConcurrencyConflictError, DependencyError
from llm.protocols import ChatModel
from llm.schemas import ChatMessage
from memory.long_term.repository import LongTermMemoryRepository
from memory.long_term.reranking import ScoredMemory
from memory.long_term.schema import LongTermMemory, MemoryType
from memory.policy.confirmation import (
    ConfirmationOutcome,
    ConfirmationService,
    PendingConfirmation,
)
from memory.policy.decision_engine import DecisionEngine
from memory.policy.schemas import DecisionOutcome, MemoryDecision
from memory.short_term.schemas import ROLE_ASSISTANT, ROLE_USER, make_message
from memory.structured.repository import StructuredProfileRepository
from memory.structured.schemas import UserProfile

_TRAVEL_KEYWORDS = ("trip", "flight", "hotel", "travel", "plan", "fly", "book", "visit")
_FROM_TO_RE = re.compile(r"from ([A-Za-z][A-Za-z ]+?) to ([A-Za-z][A-Za-z ]+)", re.IGNORECASE)


def _last_user_message(state: ConversationGraphState) -> str:
    for message in reversed(state.get("messages", [])):
        if message.get("role") == ROLE_USER:
            return str(message.get("content", ""))
    return ""


class WorkflowNodes:
    def __init__(
        self,
        *,
        profile_repo: StructuredProfileRepository,
        memory_repo: LongTermMemoryRepository,
        assembler: ContextAssembler,
        policy: DecisionEngine,
        llm: ChatModel,
        summarizer: SummarizationService,
        confirmation: ConfirmationService,
        max_retrieved: int = 10,
        summarization_threshold: int = 20,
    ) -> None:
        self._profile_repo = profile_repo
        self._memory_repo = memory_repo
        self._assembler = assembler
        self._policy = policy
        self._llm = llm
        self._summarizer = summarizer
        self._confirmation = confirmation
        self._max_retrieved = max_retrieved
        self._summarization_threshold = summarization_threshold

    async def apply_pending_confirmation(self, state: ConversationGraphState) -> dict[str, Any]:
        """If a confirmation is pending, interpret this turn's reply to it.

        Runs before the normal flow. When it handles the reply, the graph routes
        straight to validation, skipping classification/generation.
        """
        pending_list = state.get("pending_confirmations") or []
        if not pending_list:
            return {"confirmation_handled": False}

        pending = PendingConfirmation.model_validate(pending_list[0])
        reply = _last_user_message(state)

        if self._confirmation.is_abandoned(pending):
            return {
                "pending_confirmations": [],
                "confirmation_handled": False,
            }

        outcome = self._confirmation.interpret_reply(reply, pending=pending)
        if outcome == ConfirmationOutcome.CONFIRM:
            await self._confirmation.apply(pending, self._profile_repo, user_id=state["user_id"])
            text = f"Saved {pending.content} to your profile."
            return self._handled(text, clear=True)
        if outcome == ConfirmationOutcome.REJECT:
            return self._handled("Understood, I won't save that.", clear=True)
        if outcome == ConfirmationOutcome.CHANGED:
            new_pending = self._confirmation.repending_from_reply(reply, pending)
            return {
                "pending_confirmations": [new_pending.model_dump(mode="json")],
                "messages": [make_message(ROLE_ASSISTANT, new_pending.prompt)],
                "response_text": new_pending.prompt,
                "confirmation_handled": True,
            }
        # UNCLEAR: keep the pending and re-ask.
        return {
            "messages": [make_message(ROLE_ASSISTANT, pending.prompt)],
            "response_text": pending.prompt,
            "confirmation_handled": True,
        }

    def _handled(self, text: str, *, clear: bool) -> dict[str, Any]:
        result: dict[str, Any] = {
            "messages": [make_message(ROLE_ASSISTANT, text)],
            "response_text": text,
            "confirmation_handled": True,
        }
        if clear:
            result["pending_confirmations"] = []
        return result

    async def load_structured_profile(self, state: ConversationGraphState) -> dict[str, Any]:
        profile = await self._profile_repo.get_or_create(state["user_id"])
        return {"structured_profile": profile.model_dump(mode="json")}

    async def retrieve_long_term_memories(self, state: ConversationGraphState) -> dict[str, Any]:
        query = _last_user_message(state)
        if not query:
            return {"retrieved_memories": [], "degraded_mode": False}
        try:
            ranked = await self._memory_repo.retrieve_ranked(
                query=query, user_id=state["user_id"], k=self._max_retrieved
            )
        except DependencyError:
            # Long-term retrieval is down: proceed with structured + short-term
            # memory only, and signal degraded mode (Instructions section 20.7).
            return {"retrieved_memories": [], "degraded_mode": True}
        return {
            "degraded_mode": False,
            "retrieved_memories": [
                {
                    "memory": sm.memory.model_dump(mode="json"),
                    "similarity": sm.similarity,
                    "score": sm.score,
                }
                for sm in ranked
            ],
        }

    def assemble_context(self, state: ConversationGraphState) -> dict[str, Any]:
        profile_data = state.get("structured_profile")
        profile = UserProfile.model_validate(profile_data) if profile_data else None
        scored = [
            ScoredMemory(
                memory=LongTermMemory.model_validate(item["memory"]),
                similarity=item["similarity"],
                score=item["score"],
            )
            for item in state.get("retrieved_memories", [])
        ]
        context = self._assembler.assemble(
            profile=profile,
            memories=scored,
            recent_messages=state.get("messages"),
            current_task=state.get("current_task"),
        )
        return {"assembled_memory_context": context.text}

    def classify_request(self, state: ConversationGraphState) -> dict[str, Any]:
        text = _last_user_message(state).lower()
        is_travel = any(keyword in text for keyword in _TRAVEL_KEYWORDS)
        intent = "travel_planning" if is_travel else "general"
        return {
            "current_intent": intent,
            "current_task": "Plan a trip" if is_travel else None,
            "workflow_status": WorkflowStatus.GATHERING_INFO,
        }

    def extract_trip_requirements(self, state: ConversationGraphState) -> dict[str, Any]:
        match = _FROM_TO_RE.search(_last_user_message(state))
        if not match:
            return {}
        return {"origin": match.group(1).strip(), "destination": match.group(2).strip()}

    def evaluate_memory_candidates(self, state: ConversationGraphState) -> dict[str, Any]:
        query = _last_user_message(state)
        decisions = self._policy.decide(message=query) if query else []
        return {"candidate_memories": [d.model_dump(mode="json") for d in decisions]}

    def request_confirmation(self, state: ConversationGraphState) -> dict[str, Any]:
        """If a candidate needs confirmation, queue a pending confirmation and a
        prompt. generate_response will ask the prompt instead of inventing a
        reply, so the structured write waits for the user's explicit answer."""
        decisions = [MemoryDecision.model_validate(d) for d in state.get("candidate_memories", [])]
        for decision in decisions:
            if (
                decision.outcome == DecisionOutcome.REQUEST_CONFIRMATION
                and decision.requires_confirmation
                and decision.candidate is not None
                and decision.candidate.structured_path is not None
            ):
                pending = self._confirmation.create_pending(
                    user_id=state["user_id"],
                    thread_id=state.get("thread_id"),
                    decision=decision,
                )
                return {
                    "pending_confirmations": [pending.model_dump(mode="json")],
                    "pending_prompt": pending.prompt,
                }
        return {"pending_prompt": None}

    async def generate_response(self, state: ConversationGraphState) -> dict[str, Any]:
        # If a confirmation prompt is queued, ask it instead of generating.
        pending_prompt = state.get("pending_prompt")
        if pending_prompt:
            reply = pending_prompt
        else:
            chat_messages = [
                ChatMessage(role=m["role"], content=m["content"])
                for m in state.get("messages", [])
                if m.get("role") in (ROLE_USER, ROLE_ASSISTANT)
            ]
            result = await self._llm.complete(
                system=SYSTEM_PROMPT,
                messages=chat_messages,
                context=state.get("assembled_memory_context") or "",
            )
            reply = result.content
        return {
            "messages": [make_message(ROLE_ASSISTANT, reply)],
            "response_text": reply,
            "workflow_status": WorkflowStatus.RESPONDING,
        }

    async def _apply_structured(self, user_id: str, path: str, value: Any) -> None:
        """Patch one structured-profile path; ignore a lost concurrency race."""
        profile = await self._profile_repo.get_or_create(user_id)
        try:
            await self._profile_repo.patch(
                user_id,
                updates={path: value},
                expected_version=profile.version,
                reason="Applied structured update from conversation",
            )
        except ConcurrencyConflictError:
            return

    async def persist_memory_updates(self, state: ConversationGraphState) -> dict[str, Any]:
        query = _last_user_message(state)
        user_id = state["user_id"]
        decisions = [MemoryDecision.model_validate(d) for d in state.get("candidate_memories", [])]
        for decision in decisions:
            path = decision.candidate.structured_path if decision.candidate else None

            # CLEAN SEPARATION (Phase 13 refinement):
            #   * A fact WITH a structured field lives ONLY in the structured
            #     profile — it is never duplicated into long-term/embedding memory.
            #   * A free-form preference (no structured field) lives ONLY in
            #     long-term memory.
            if path:
                # Awaiting confirmation: nothing is written until the user says yes
                # (handled by the confirmation flow, not here).
                if decision.outcome == DecisionOutcome.REQUEST_CONFIRMATION:
                    continue
                # Explicit deletion of a structured loyalty entry.
                if decision.outcome == DecisionOutcome.DELETE_EXISTING and path.startswith(
                    "loyalty_programs"
                ):
                    await self._apply_structured(user_id, "loyalty_programs", {})
                # Directive / corrected structured writes apply immediately.
                elif decision.writes_structured and decision.candidate is not None:
                    await self._apply_structured(user_id, path, decision.candidate.structured_value)
                continue

            # Free-form preference → inferred long-term (embedding) memory only.
            if decision.writes_long_term and query:
                await self._memory_repo.add(
                    LongTermMemory(
                        user_id=user_id,
                        content=query,
                        memory_type=MemoryType.PREFERENCE,
                        source_thread_id=state.get("thread_id"),
                    )
                )
        return {}

    def summarize_conversation(self, state: ConversationGraphState) -> dict[str, Any]:
        messages = state.get("messages", [])
        if not self._summarizer.needs_summary(messages, threshold=self._summarization_threshold):
            return {}
        return {"conversation_summary": self._summarizer.summarize(messages)}

    def validate_response(self, state: ConversationGraphState) -> dict[str, Any]:
        response = state.get("response_text") or ""
        status = WorkflowStatus.COMPLETED if response.strip() else WorkflowStatus.ERROR
        return {"workflow_status": status}
