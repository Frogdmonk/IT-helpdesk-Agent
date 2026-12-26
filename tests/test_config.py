import pytest
from pydantic import ValidationError

from app.config import Settings
from app.llm import agent_model

REQUIRED = {"GROQ_API_KEY": "test-key", "MCP_INTERNAL_TOKEN": "test-token"}
AZURE = {
    "AZURE_OPENAI_ENDPOINT": "https://demo.openai.azure.com",
    "AZURE_OPENAI_API_KEY": "azure-test-key",
    "AZURE_OPENAI_DEPLOYMENT": "my-mini",
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (*REQUIRED, *AZURE, "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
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


def azure_settings(monkeypatch, **changes) -> Settings:
    for name, value in {**REQUIRED, **AZURE, **changes}.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://demo.openai.azure.com",
        "https://demo.openai.azure.com/openai/v1/",
        "https://demo.openai.azure.com/openai/deployments/my-mini/chat/completions?api-version=x",
    ],
)
def test_azure_answers_when_configured(monkeypatch, endpoint):
    settings = azure_settings(monkeypatch, AZURE_OPENAI_ENDPOINT=endpoint)

    model = agent_model(settings)

    assert model.openai_api_base == "https://demo.openai.azure.com/openai/v1/"
    assert model.model_name == "my-mini"


def test_groq_answers_when_azure_is_blank(monkeypatch):
    settings = azure_settings(monkeypatch, AZURE_OPENAI_ENDPOINT="", AZURE_OPENAI_API_KEY="")

    assert settings.azure_enabled is False
    assert type(agent_model(settings)).__name__ == "ChatGroq"


@pytest.mark.parametrize(
    "changes",
    [
        {"AZURE_OPENAI_ENDPOINT": ""},
        {"AZURE_OPENAI_API_KEY": ""},
        {"AZURE_OPENAI_ENDPOINT": "http://demo.openai.azure.com"},
        {"AZURE_OPENAI_ENDPOINT": "demo"},
    ],
)
def test_incomplete_azure_settings_are_explained_without_leaking_keys(monkeypatch, changes):
    with pytest.raises(ValidationError, match="AZURE_OPENAI") as error:
        azure_settings(monkeypatch, **changes)

    assert "test-key" not in str(error.value)
