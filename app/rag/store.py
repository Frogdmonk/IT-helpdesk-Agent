"""Policy storage and search in Qdrant, using a local embedding model."""

import uuid
from pathlib import Path

from fastembed import TextEmbedding
from qdrant_client import QdrantClient, models

from app.rag.chunking import Chunk, chunk_policy

MAX_RESULTS = 4
# Drops clearly unrelated text (which scores about 0.5). Near misses overlap with real matches,
# so the agent is also told to answer only from what a section states.
MIN_SCORE = 0.6


class PolicyStore:
    def __init__(self, client: QdrantClient, embedder: TextEmbedding, collection: str) -> None:
        self._client = client
        self._embedder = embedder
        self._collection = collection

    def ingest(self, folder: Path) -> int:
        """Load every policy, replacing old text and dropping sections that no longer exist."""
        chunks = [
            chunk
            for file in sorted(folder.glob("*.md"))
            for chunk in chunk_policy(file.stem, file.read_text(encoding="utf-8"))
        ]
        if not chunks:
            raise ValueError(f"No policy documents found in {folder}")

        texts = [f"{chunk.document}: {chunk.section}\n{chunk.text}" for chunk in chunks]
        points = [
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.id)),
                vector=vector.tolist(),
                payload=vars(chunk),
            )
            for chunk, vector in zip(chunks, self._embedder.embed(texts), strict=True)
        ]
        if not self._client.collection_exists(self._collection):
            self._client.create_collection(
                self._collection,
                vectors_config=models.VectorParams(
                    size=len(points[0].vector), distance=models.Distance.COSINE
                ),
            )
        self._client.upsert(self._collection, points=points, wait=True)
        current = models.HasIdCondition(has_id=[point.id for point in points])
        self._client.delete(
            self._collection,
            points_selector=models.FilterSelector(filter=models.Filter(must_not=[current])),
            wait=True,
        )
        return len(points)

    def search(
        self, query: str, limit: int = MAX_RESULTS, min_score: float = MIN_SCORE
    ) -> list[Chunk]:
        vector = next(iter(self._embedder.query_embed(query))).tolist()
        response = self._client.query_points(
            self._collection,
            query=vector,
            limit=min(limit, MAX_RESULTS),
            score_threshold=min_score,
        )
        return [Chunk(**point.payload) for point in response.points]
