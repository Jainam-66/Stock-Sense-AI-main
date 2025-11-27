# api_clients.py
"""
Initialize and expose external API clients used by the app:
- newsapi (NewsApiClient from newsapi-python)
- cohere (Cohere client)

This module will:
- load .env (if present)
- validate required env vars
- provide helpful error messages if imports/envs are missing
"""

from dotenv import load_dotenv
load_dotenv()

import os
import logging
from typing import Tuple

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class ConfigError(Exception):
    pass


def get_required_env_var(var_name: str) -> str:
    """Return environment variable or raise ConfigError with clear message."""
    val = os.getenv(var_name)
    if not val:
        raise ConfigError(f"Missing required environment variable: {var_name}")
    return val


def _import_newsapi_client():
    """
    Import NewsApiClient from the correct package (newsapi-python).
    If the wrong package 'newsapi' is installed, provide a clear hint.
    """
    try:
        # this import is from the newsapi-python package
        from newsapi import NewsApiClient  # type: ignore
        return NewsApiClient
    except Exception as exc:
        # Provide a helpful diagnostic message if import fails
        msg = (
            "Failed to import NewsApiClient. Ensure you installed the correct package:\n"
            "    pip uninstall -y newsapi && pip install newsapi-python\n"
            "Common cause: the package 'newsapi' (wrong) was installed instead of 'newsapi-python'."
        )
        logger.exception(msg)
        raise ImportError(msg) from exc


def _import_cohere_client():
    """Import cohere and return cohere.Client constructor (with helpful error if missing)."""
    try:
        import cohere as _cohere  # type: ignore
        return _cohere.Client
    except Exception as exc:
        msg = "Cohere SDK not found. Install with: pip install cohere"
        logger.exception(msg)
        raise ImportError(msg) from exc


def initialize_apis() -> Tuple[object, object]:
    """
    Initialize and return (newsapi_client_instance, cohere_client_instance).

    Raises ConfigError if required env vars are missing or clients cannot be initialized.
    """
    # Read required env vars (will raise ConfigError if missing)
    news_api_key = get_required_env_var("NEWS_API_KEY")
    co_api_key = get_required_env_var("CO_API_KEY")

    # Create NewsAPI client
    NewsApiClient = _import_newsapi_client()
    try:
        newsapi_client = NewsApiClient(api_key=news_api_key)
    except Exception as exc:
        msg = f"Failed to initialize NewsApiClient: {exc}"
        logger.exception(msg)
        raise ConfigError(msg) from exc

    # Create Cohere client
    CohereClientCtor = _import_cohere_client()
    try:
        cohere_client = CohereClientCtor(co_api_key)
    except Exception as exc:
        msg = f"Failed to initialize Cohere client: {exc}"
        logger.exception(msg)
        raise ConfigError(msg) from exc

    logger.info("External API clients initialized successfully")
    return newsapi_client, cohere_client


# Initialize at import time (existing app code expects newsapi, co variables)
newsapi, co = initialize_apis()
