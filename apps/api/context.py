"""
Application context (Phase 15).

Holds every long-lived dependency the API routes need, wired once at startup.
Routes read it from request.app.state.context. A `namespace` lets tests build an
isolated context (unique index and key prefixes) without touching production
data.
"""

from dataclasses import dataclass

from redis.asyncio import Redis

from agent.graph.builder import build_conversation_graph
from agent.graph.nodes import WorkflowNodes
from agent.services.context_assembler import ContextAssembler
from agent.services.conversation_service import ConversationService
from agent.services.summarization_service import SummarizationService
from apps.api.authentication import (
    Authenticator,
    ChainAuthenticator,
    DevHeaderAuthenticator,
)
from core.config import Settings
from core.rate_limit import RedisRateLimiter
from llm.factory import build_chat_model, build_embedding_provider
from memory.long_term.index import VectorIndexConfig, drop_index, ensure_index
from memory.long_term.repository import LongTermMemoryRepository
from memory.policy.confirmation import ConfirmationService
from memory.policy.decision_engine import DecisionEngine
from memory.short_term.redis_checkpointer import (
    ThreadOwnershipRegistry,
    build_checkpointer,
)
from memory.structured.repository import StructuredProfileRepository
from persistence.audit_sinks import PostgresStructuredAudit, PostgresToolAudit
from persistence.database import Database
from tools.travel.service import TravelToolService


@dataclass
class AppContext:
    settings: Settings
    namespace: str
    redis_client: Redis
    redis_bytes_client: Redis
    db: Database
    index_config: VectorIndexConfig
    profile_repo: StructuredProfileRepository
    memory_repo: LongTermMemoryRepository
    conversation_service: ConversationService
    tool_service: TravelToolService
    ownership: ThreadOwnershipRegistry
    authenticator: Authenticator
    rate_limiter: RedisRateLimiter

    async def aclose(self, *, drop_data: bool = False) -> None:
        if drop_data:
            await drop_index(
                self.redis_bytes_client, self.index_config.index_name, delete_documents=True
            )
        await self.redis_client.aclose()  # type: ignore[attr-defined]
        await self.redis_bytes_client.aclose()  # type: ignore[attr-defined]
        await self.db.dispose()


async def build_app_context(settings: Settings, *, namespace: str = "") -> AppContext:
    redis_client: Redis = Redis.from_url(settings.redis.redis_url, decode_responses=True)
    redis_bytes_client: Redis = Redis.from_url(settings.redis.redis_url, decode_responses=False)

    db = Database(
        settings.postgres.postgres_url,
        pool_size=settings.postgres.postgres_pool_size,
        max_overflow=settings.postgres.postgres_max_overflow,
        command_timeout_seconds=settings.postgres.postgres_command_timeout_seconds,
    )
    await db.create_all()  # dev/test convenience; production uses Alembic

    embedding = build_embedding_provider(settings)
    chat = build_chat_model(settings)

    index_config = VectorIndexConfig(
        index_name=f"{namespace}{settings.long_term.memory_index_name}",
        key_prefix=f"{namespace}{settings.long_term.memory_key_prefix}",
        dimension=embedding.dimension,
    )
    await ensure_index(redis_bytes_client, index_config)

    profile_repo = StructuredProfileRepository(
        redis_client,
        audit=PostgresStructuredAudit(db.sessionmaker),
        key_template=f"{namespace}profile:{{user_id}}",
    )
    memory_repo = LongTermMemoryRepository(
        redis_bytes_client,
        index_config,
        embedding,
        dedup_threshold=settings.long_term.memory_deduplication_threshold,
    )
    nodes = WorkflowNodes(
        profile_repo=profile_repo,
        memory_repo=memory_repo,
        assembler=ContextAssembler(
            max_tokens=settings.long_term.max_memory_context_tokens,
            max_memories=settings.long_term.max_retrieved_memories,
        ),
        policy=DecisionEngine(),
        llm=chat,
        summarizer=SummarizationService(),
        confirmation=ConfirmationService(),
        max_retrieved=settings.long_term.max_retrieved_memories,
        summarization_threshold=settings.short_term.message_summarization_threshold,
    )
    checkpointer = await build_checkpointer(
        redis_url=settings.redis.redis_url,
        ttl_seconds=settings.short_term.short_term_memory_ttl_seconds,
    )
    ownership = ThreadOwnershipRegistry(
        redis_client,
        ttl_seconds=settings.short_term.short_term_memory_ttl_seconds,
        key_template=f"{namespace}thread_owner:{{thread_id}}",
    )
    conversation_service = ConversationService(
        build_conversation_graph(nodes, checkpointer), ownership
    )
    tool_service = TravelToolService(
        audit=PostgresToolAudit(db.sessionmaker),
        timeout_seconds=settings.llm.llm_timeout_seconds,
    )

    # Dev header auth by default; disabled in production so a real provider must
    # be configured. A generous rate limit protects the message endpoint.
    is_production = settings.app.app_env == "production"
    authenticator = ChainAuthenticator([DevHeaderAuthenticator(enabled=not is_production)])
    rate_limiter = RedisRateLimiter(
        redis_client, limit=120, window_seconds=60, prefix=f"{namespace}ratelimit:"
    )

    return AppContext(
        settings=settings,
        namespace=namespace,
        redis_client=redis_client,
        redis_bytes_client=redis_bytes_client,
        db=db,
        index_config=index_config,
        profile_repo=profile_repo,
        memory_repo=memory_repo,
        conversation_service=conversation_service,
        tool_service=tool_service,
        ownership=ownership,
        authenticator=authenticator,
        rate_limiter=rate_limiter,
    )
