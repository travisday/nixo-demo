import logging
import os

from openai import AsyncOpenAI

_client = AsyncOpenAI()
logger = logging.getLogger(__name__)


async def embed(text: str) -> list[float]:
    model = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    logger.debug("Embedding text", extra={"text_len": len(text), "model": model})
    resp = await _client.embeddings.create(input=text, model=model)
    embedding = resp.data[0].embedding
    logger.debug("Embedding complete", extra={"embedding_dim": len(embedding)})
    return embedding
