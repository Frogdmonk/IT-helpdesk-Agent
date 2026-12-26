"""Groq chat models."""

from langchain_core.runnables import Runnable
from langchain_groq import ChatGroq

from app.config import Settings
from app.guardrails.input_guard import Classification


def agent_model(settings: Settings) -> ChatGroq:
    return ChatGroq(
        model=settings.agent_model,
        api_key=settings.groq_api_key,
        temperature=0,
        reasoning_effort="low",
        max_tokens=1024,
        timeout=30,
        max_retries=2,
    )


def guard_classifier(settings: Settings) -> Runnable:
    model = ChatGroq(
        model=settings.guard_model,
        api_key=settings.groq_api_key,
        temperature=0,
        reasoning_effort="low",
        max_tokens=512,
        timeout=15,
        max_retries=1,
    )
    return model.with_structured_output(Classification, method="json_schema", strict=True)
