"""Multi-provider LLM factory used by every example.

Supported providers (pick one — auto-detected from env, or pass `--provider`):

    DeepSeek          DEEPSEEK_API_KEY        model: deepseek-chat
    Gemini 2.0 Flash  GOOGLE_API_KEY          model: gemini-2.0-flash
    OpenAI            OPENAI_API_KEY          model: gpt-4o-mini
    Anthropic         ANTHROPIC_API_KEY       model: claude-haiku-4-5-20251001

Returns a LangChain `BaseChatModel` so it works directly with LangGraph,
LangChain, and CrewAI's `ChatOpenAI`-compatible LLM slot.
"""

from __future__ import annotations

import os
from typing import Any


_DEFAULT_MODEL: dict[str, str] = {
    "deepseek": "deepseek-chat",
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-4-5-20251001",
}


def detect_provider() -> str | None:
    if os.environ.get("DEEPSEEK_API_KEY"):
        return "deepseek"
    if os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None


def default_model(provider: str) -> str:
    return _DEFAULT_MODEL.get(provider, "deepseek-chat")


def build_llm(
    provider: str | None = None,
    model: str | None = None,
    temperature: float = 0.4,
) -> Any:
    """Return a LangChain chat model for the chosen provider."""
    provider = provider or detect_provider()
    if not provider:
        raise SystemExit(
            "No LLM API key found. Set ONE of:\n"
            "  DEEPSEEK_API_KEY   (model: deepseek-chat — recommended)\n"
            "  GOOGLE_API_KEY     (model: gemini-2.0-flash)\n"
            "  OPENAI_API_KEY     (model: gpt-4o-mini)\n"
            "  ANTHROPIC_API_KEY  (model: claude-haiku-4-5-20251001)\n"
        )

    model = model or default_model(provider)

    if provider == "deepseek":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as e:
            raise SystemExit(
                "Install:  pip install langchain-openai"
            ) from e
        return ChatOpenAI(
            model=model,
            temperature=temperature,
            api_key=os.environ["DEEPSEEK_API_KEY"],
            base_url="https://api.deepseek.com/v1",
        )

    if provider == "gemini":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as e:
            raise SystemExit(
                "Install:  pip install langchain-google-genai"
            ) from e
        api_key = os.environ.get("GOOGLE_API_KEY") or os.environ["GEMINI_API_KEY"]
        return ChatGoogleGenerativeAI(
            model=model,
            temperature=temperature,
            google_api_key=api_key,
        )

    if provider == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as e:
            raise SystemExit(
                "Install:  pip install langchain-openai"
            ) from e
        return ChatOpenAI(model=model, temperature=temperature)

    if provider == "anthropic":
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError as e:
            raise SystemExit(
                "Install:  pip install langchain-anthropic"
            ) from e
        return ChatAnthropic(model=model, temperature=temperature, max_tokens=1024)

    raise ValueError(f"Unknown provider: {provider}")
