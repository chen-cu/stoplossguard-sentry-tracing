"""Sentry Agent Tracing configuration for StopLossGuard."""

from __future__ import annotations

import os
import sentry_sdk
from sentry_sdk.integrations.google_genai import GoogleGenAIIntegration


def init_sentry(version: str = "1.0.0", environment: str = "dev-challenge") -> bool:
    """Initialize Sentry SDK with GoogleGenAIIntegration and AI data collection.

    Returns True if a Sentry DSN was configured and initialized.
    """
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        return False

    sentry_sdk.init(
        dsn=dsn,
        release=f"stoplossguard@{version}",
        environment=environment,
        traces_sample_rate=1.0,
        # Capture LLM prompts, tool calls, and responses for Sentry AI Agents & Conversations
        data_collection={
            "gen_ai": {
                "inputs": True,
                "outputs": True,
            }
        },
        integrations=[
            GoogleGenAIIntegration(),
        ],
    )
    return True
