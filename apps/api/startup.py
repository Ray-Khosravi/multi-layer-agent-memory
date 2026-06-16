"""
Startup validation (Instructions section 20, Phase 16).

Fail fast at boot if a required dependency is unreachable or the vector index
dimension does not match the configured embedding dimension. Better to refuse to
start than to serve traffic that will silently write unusable vectors.
"""

from apps.api.context import AppContext
from memory.long_term.index import validate_index_dimension


async def validate_startup(context: AppContext) -> None:
    await context.redis_client.ping()
    await context.db.ping()
    # Confirms the index exists AND its dimension matches the embeddings.
    await validate_index_dimension(context.redis_bytes_client, context.index_config)
