"""Errors shared by the model providers."""

import groq
import openai

RATE_LIMIT_ERRORS = (groq.RateLimitError, openai.RateLimitError)
