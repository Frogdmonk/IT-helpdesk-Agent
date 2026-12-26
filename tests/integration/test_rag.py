import os
import uuid
from pathlib import Path

import pytest
from fastembed import TextEmbedding
from qdrant_client import QdrantClient

from app.rag.store import PolicyStore

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client():
    return QdrantClient(url=os.environ.get("QDRANT_URL", "http://127.0.0.1:6333"))


@pytest.fixture(scope="module")
def embedder():
    return TextEmbedding("BAAI/bge-small-en-v1.5")


@pytest.fixture(scope="module")
def store(client, embedder):
    name = f"test_{uuid.uuid4().hex}"
    store = PolicyStore(client, embedder, name)
    store.ingest(Path("policies"))
    yield store
    client.delete_collection(name)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("How many days of annual leave can I carry over?", "leave#carrying-over-annual-leave"),
        ("What is the hotel limit for business travel?", "expenses#hotel-limits"),
        ("reset my password if I lost my MFA device", "passwords-and-mfa#lost-mfa-device"),
        ("how much notice must I give for leave", "leave#notice-for-annual-leave"),
        ("How do I report a phishing email?", "access-and-vpn#reporting-a-phishing-email"),
        ("my laptop was stolen", "devices#lost-or-stolen-devices"),
    ],
)
def test_question_finds_the_right_section(store, query, expected):
    assert store.search(query)[0].id == expected


@pytest.mark.parametrize("query", ["chocolate cake recipe", "who won the cricket world cup"])
def test_unrelated_question_finds_nothing(store, query):
    assert store.search(query) == []


def test_ingesting_again_replaces_and_removes(client, embedder, tmp_path):
    name = f"test_{uuid.uuid4().hex}"
    store = PolicyStore(client, embedder, name)
    policy = tmp_path / "leave.md"
    try:
        policy.write_text("# Leave\n## One\nOld text\n## Two\nMore", encoding="utf-8")
        assert store.ingest(tmp_path) == store.ingest(tmp_path) == 2
        assert client.count(name).count == 2

        policy.write_text("# Leave\n## One\nNew text", encoding="utf-8")
        store.ingest(tmp_path)
        assert [c.text for c in store.search("One", min_score=0)] == ["New text"]
    finally:
        client.delete_collection(name)
