"""Chat models: Azure or Groq for the agent, Groq with an Azure backup for the input guard."""

import logging
from typing import Any

from langchain_core.runnables import Runnable
from langchain_core.runnables.config import merge_configs
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI

from app.config import Settings
from app.graph.steps import step
from app.guardrails.input_guard import Classification, Classifier
from app.observability import record_fallback

logger = logging.getLogger(__name__)


def _azure(settings: Settings, max_tokens: int, timeout: int, max_retries: int) -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.azure_openai_deployment,
        base_url=settings.azure_base_url,
        api_key=settings.azure_openai_api_key,
        temperature=0,
        max_tokens=max_tokens,
        timeout=timeout,
        max_retries=max_retries,
    )


def agent_model(settings: Settings) -> ChatGroq | ChatOpenAI:
    if settings.azure_enabled:
        return _azure(settings, max_tokens=1024, timeout=30, max_retries=2)
    return ChatGroq(
        model=settings.agent_model,
        api_key=settings.groq_api_key,
        temperature=0,
        reasoning_effort="low",
        max_tokens=1024,
        timeout=30,
        max_retries=2,
    )


class ClassifierWithBackup:
    """Asks Azure when Groq fails. If both fail the error is raised, so the message is blocked."""

    def __init__(self, primary: Classifier, backup: Classifier) -> None:
        self._primary = primary
        self._backup = backup

    async def ainvoke(self, messages: list[Any], config: Any = None) -> Any:
        try:
            return await self._primary.ainvoke(messages, config)
        except Exception as error:
            reason = type(error).__name__
        logger.warning("Groq safety check failed (%s); using Azure", reason)
        record_fallback("safety check: Groq to Azure", reason)
        backup_config = merge_configs(
            config, {"run_name": "safety-check-backup", "metadata": {"fallback_reason": reason}}
        )
        with step("Switching to the backup model"):
            return await self._backup.ainvoke(messages, backup_config)


def _classifier(model: ChatGroq | ChatOpenAI) -> Runnable:
    return model.with_structured_output(Classification, method="json_schema", strict=True)


def guard_classifier(settings: Settings) -> Classifier:
    groq = ChatGroq(
        model=settings.guard_model,
        api_key=settings.groq_api_key,
        temperature=0,
        reasoning_effort="low",
        max_tokens=512,
        timeout=15,
        max_retries=0 if settings.azure_enabled else 1,  # with a backup, switch straight away
    )
    if not settings.azure_enabled:
        return _classifier(groq)
    azure = _azure(settings, max_tokens=512, timeout=15, max_retries=1)
    return ClassifierWithBackup(_classifier(groq), _classifier(azure))
