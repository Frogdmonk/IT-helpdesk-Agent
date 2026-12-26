"""Application settings, read from the environment or a local .env file."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", frozen=True, populate_by_name=True
    )

    groq_api_key: SecretStr = Field(alias="GROQ_API_KEY", min_length=1)
    agent_model: str = Field("openai/gpt-oss-120b", alias="AGENT_MODEL")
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

    @property
    def langfuse_enabled(self) -> bool:
        keys = (self.langfuse_public_key, self.langfuse_secret_key)
        return all(key is not None and key.get_secret_value() for key in keys)


@lru_cache
def get_settings() -> Settings:
    return Settings()
