"""Application settings, read from the environment or a local .env file."""

from functools import lru_cache
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        frozen=True,
        populate_by_name=True,
        hide_input_in_errors=True,  # a startup error must not print the keys
    )

    groq_api_key: SecretStr = Field(alias="GROQ_API_KEY", min_length=1)
    agent_model: str = Field("openai/gpt-oss-120b", alias="AGENT_MODEL")
    azure_openai_endpoint: str = Field("", alias="AZURE_OPENAI_ENDPOINT")
    azure_openai_api_key: SecretStr = Field(SecretStr(""), alias="AZURE_OPENAI_API_KEY")
    azure_openai_deployment: str = Field("gpt-4.1-mini", alias="AZURE_OPENAI_DEPLOYMENT")
    guard_model: str = Field("openai/gpt-oss-20b", alias="GUARD_MODEL")
    stt_model: str = Field("whisper-large-v3-turbo", alias="STT_MODEL")
    tts_model: str = Field("canopylabs/orpheus-v1-english", alias="TTS_MODEL")
    tts_voice: str = Field("hannah", alias="TTS_VOICE")

    mcp_url: str = Field("http://localhost:8001/mcp", alias="MCP_URL")
    mcp_internal_token: SecretStr = Field(alias="MCP_INTERNAL_TOKEN", min_length=1)

    qdrant_url: str = Field("http://localhost:6333", alias="QDRANT_URL")
    qdrant_collection: str = Field("policies", alias="QDRANT_COLLECTION")
    embedding_model: str = Field("BAAI/bge-small-en-v1.5", alias="EMBEDDING_MODEL")

    langfuse_public_key: SecretStr | None = Field(None, alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: SecretStr | None = Field(None, alias="LANGFUSE_SECRET_KEY")
    langfuse_base_url: str = Field("https://cloud.langfuse.com", alias="LANGFUSE_BASE_URL")

    @model_validator(mode="after")
    def _check_azure(self) -> Self:
        if bool(self.azure_openai_endpoint) != bool(self.azure_openai_api_key.get_secret_value()):
            raise ValueError("Set both AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY, or neither")
        url = urlsplit(self.azure_openai_endpoint)
        if self.azure_enabled and not (url.scheme == "https" and url.netloc):
            raise ValueError("AZURE_OPENAI_ENDPOINT must start with https://")
        return self

    @property
    def azure_enabled(self) -> bool:
        return bool(self.azure_openai_endpoint)

    @property
    def azure_base_url(self) -> str:
        """The v1 address, whichever form of the endpoint was copied from the Azure portal."""
        return f"https://{urlsplit(self.azure_openai_endpoint).netloc}/openai/v1/"

    @property
    def langfuse_enabled(self) -> bool:
        keys = (self.langfuse_public_key, self.langfuse_secret_key)
        return all(key is not None and key.get_secret_value() for key in keys)


@lru_cache
def get_settings() -> Settings:
    return Settings()
