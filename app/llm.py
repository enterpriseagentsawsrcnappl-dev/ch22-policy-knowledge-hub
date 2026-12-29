"""Embedding adapter. OfflineEmbedder is deterministic (hashed bag of words) and runs in tests and the demo.
BedrockEmbedder calls Amazon Bedrock (Titan Text Embeddings V2) when POLICY_MODEL_PROVIDER=bedrock.
The BedrockEmbedder branch is not exercised by the tests (no AWS credentials in CI)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Protocol

from app.config import Settings

EMBEDDING_DIM = 256
STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "what", "are", "is", "of", "to", "in", "on", "a", "an",
    "be", "by", "how", "do", "does", "can", "my", "your", "from", "at", "or", "it", "as", "why", "when",
})
TOKEN_RE = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    name: str

    def embed(self, text: str) -> list[float]: ...


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if len(t) > 2 and t not in STOPWORDS]


class OfflineEmbedder:
    name = "offline-hashed-bow-v1"

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * EMBEDDING_DIM
        for tok in tokens(text):
            vec[int(hashlib.sha256(tok.encode()).hexdigest(), 16) % EMBEDDING_DIM] += 1.0
        norm = sum(v * v for v in vec) ** 0.5
        return [v / norm for v in vec] if norm else vec


class BedrockEmbedder:  # pragma: no cover (exercised by compose check)
    name = "bedrock-titan-v2"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_embed_model_id

    def embed(self, text: str) -> list[float]:
        resp = self._client.invoke_model(
            modelId=self._model_id,
            body=json.dumps({"inputText": text, "dimensions": EMBEDDING_DIM, "normalize": True}),
        )
        return json.loads(resp["body"].read())["embedding"]


def build_embedder(settings: Settings) -> Embedder:
    return BedrockEmbedder(settings) if settings.model_provider == "bedrock" else OfflineEmbedder()
