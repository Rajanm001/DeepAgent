from __future__ import annotations

import hashlib
import logging
from typing import Any
from urllib.parse import urlparse

import weaviate
from openai import AsyncOpenAI
from weaviate.classes.config import Configure, DataType, Property
from weaviate.classes.query import Filter

log = logging.getLogger(__name__)


class SemanticMemoryStore:
    """Thread-scoped semantic memory backed by Weaviate.

    If Weaviate is unreachable on startup the store transparently disables itself
    (search returns [], put is a no-op) so the rest of the runtime keeps working.
    This is intentional: semantic memory is an enhancement, not a hard dependency.
    """

    CLASS_NAME = "ResearchMemory"

    def __init__(self, weaviate_url: str, weaviate_api_key: str, openai_client: AsyncOpenAI):
        self._openai = openai_client
        self._disabled = False
        parsed = urlparse(weaviate_url)
        host = parsed.hostname or "localhost"
        secure = parsed.scheme == "https"
        http_port = parsed.port or (443 if secure else 80)
        auth = weaviate.auth.AuthApiKey(weaviate_api_key) if weaviate_api_key else None
        self._client = weaviate.use_async_with_custom(
            http_host=host,
            http_port=http_port,
            http_secure=secure,
            grpc_host=host,
            grpc_port=50051,
            grpc_secure=secure,
            auth_credentials=auth,
        )

    async def init(self) -> None:
        try:
            await self._client.connect()
            if not await self._client.collections.exists(self.CLASS_NAME):
                await self._client.collections.create(
                    name=self.CLASS_NAME,
                    properties=[
                        Property(name="thread_id", data_type=DataType.TEXT),
                        Property(name="content", data_type=DataType.TEXT),
                        Property(name="kind", data_type=DataType.TEXT),
                    ],
                    vectorizer_config=Configure.Vectorizer.none(),
                )
        except Exception as exc:  # noqa: BLE001 - degrade gracefully on any client error
            log.warning("semantic_store_disabled", extra={"reason": str(exc)})
            self._disabled = True

    async def close(self) -> None:
        if self._disabled:
            return
        try:
            await self._client.close()
        except Exception:  # noqa: BLE001
            pass

    @property
    def disabled(self) -> bool:
        return self._disabled

    async def _embed(self, text: str) -> list[float]:
        resp = await self._openai.embeddings.create(model="text-embedding-3-small", input=text)
        return resp.data[0].embedding

    async def put(self, thread_id: str, content: str, kind: str = "finding") -> str | None:
        if self._disabled or not content.strip():
            return None
        try:
            collection = self._client.collections.get(self.CLASS_NAME)
            vector = await self._embed(content)
            identifier = hashlib.sha1(f"{thread_id}:{content}".encode()).hexdigest()
            await collection.data.insert(
                uuid=identifier,
                properties={"thread_id": thread_id, "content": content, "kind": kind},
                vector=vector,
            )
            return identifier
        except Exception as exc:  # noqa: BLE001
            log.warning("semantic_put_failed", extra={"error": str(exc)})
            return None

    async def search(self, thread_id: str, query: str, limit: int = 8) -> list[dict[str, Any]]:
        if self._disabled or not query.strip():
            return []
        try:
            collection = self._client.collections.get(self.CLASS_NAME)
            vector = await self._embed(query)
            response = await collection.query.near_vector(
                near_vector=vector,
                limit=limit,
                filters=Filter.by_property("thread_id").equal(thread_id),
            )
            return [
                {
                    "id": str(obj.uuid),
                    "content": obj.properties.get("content", ""),
                    "kind": obj.properties.get("kind", ""),
                }
                for obj in response.objects
            ]
        except Exception as exc:  # noqa: BLE001
            log.warning("semantic_search_failed", extra={"error": str(exc)})
            return []
