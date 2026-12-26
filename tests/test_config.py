import pytest
from pydantic import ValidationError

from app.config import Settings

REQUIRED = {"GROQ_API_KEY": "test-key", "MCP_INTERNAL_TOKEN": "test-token"}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (*REQUIRED, "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_missing_groq_key_is_named_in_the_error(monkeypatch):
    monkeypatch.setenv("MCP_INTERNAL_TOKEN", "test-token")

    with pytest.raises(ValidationError, match="GROQ_API_KEY"):
        Settings(_env_file=None)


def test_blank_groq_key_is_rejected(monkeypatch):
    monkeypatch.setenv("MCP_INTERNAL_TOKEN", "test-token")
    monkeypatch.setenv("GROQ_API_KEY", "")

    with pytest.raises(ValidationError, match="GROQ_API_KEY"):
        Settings(_env_file=None)


def test_langfuse_is_optional(monkeypatch):
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)

    assert Settings(_env_file=None).langfuse_enabled is False


def test_langfuse_is_enabled_with_both_keys(monkeypatch):
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk")

    assert Settings(_env_file=None).langfuse_enabled is True


def test_secrets_are_hidden_when_printed(monkeypatch):
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)

    assert "test-key" not in repr(Settings(_env_file=None))
