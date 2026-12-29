import pytest

from app.agent import PolicyAgent
from app.config import Settings
from app.llm import OfflineEmbedder
from app.seed import seed
from app.store import MemoryStore


@pytest.fixture
def embedder():
    return OfflineEmbedder()


@pytest.fixture
def store(embedder):
    s = MemoryStore()
    seed(s, embedder)
    return s


@pytest.fixture
def settings():
    return Settings(model_provider="offline")


@pytest.fixture
def agent(store, embedder, settings):
    return PolicyAgent(store, embedder, settings)
