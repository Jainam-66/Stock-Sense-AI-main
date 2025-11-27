# sentiment_analysis.py
"""
Provides:
- fetch_news(query, page_size=10) -> list of (title, summary)
- analyze_sentiment(news_articles, per_call_delay=1.6) -> list of 'positive'|'neutral'|'negative'

This module intentionally performs no heavy work at import time so imports from callbacks succeed.
"""

import logging
import re
import time
import random
from typing import List, Tuple, Optional

from api_clients import newsapi, co  # api_clients must expose these
import cohere.errors

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

VALID_SENTIMENTS = {"positive", "neutral", "negative"}


def fetch_news(query: str, page_size: int = 8) -> List[Tuple[str, str]]:
    """
    Fetch news articles for `query` using NewsAPI.
    Returns list of (title, description/content).
    Returns empty list on error.
    """
    try:
        logger.info("Fetching news for query: %s", query)
        # Use get_everything for broad search; tune parameters as needed
        resp = newsapi.get_everything(q=query, language="en", sort_by="relevancy", page_size=page_size)
        if not isinstance(resp, dict):
            logger.warning("Unexpected response shape from newsapi.get_everything: %s", type(resp))
            return []
        articles = resp.get("articles", [])
        out: List[Tuple[str, str]] = []
        for art in articles:
            title = art.get("title") or ""
            desc = art.get("description") or art.get("content") or ""
            if title:
                out.append((title, desc))
        logger.info("Fetched %d articles for query %s", len(out), query)
        return out
    except Exception as e:
        logger.exception("Error fetching news for %s: %s", query, e)
        return []


# -------------------- sentiment helpers --------------------

def _clean_to_word(text: str) -> str:
    """Reduce model output to one of VALID_SENTIMENTS or empty string."""
    if not text:
        return ""
    s = text.lower().strip()
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for token in s.split():
        if token in VALID_SENTIMENTS:
            return token
    if "positive" in s:
        return "positive"
    if "negative" in s:
        return "negative"
    if "neutral" in s:
        return "neutral"
    parts = s.split()
    return parts[0] if parts else ""


def _call_with_retries(call_fn, max_retries: int = 5, base_delay: float = 1.0):
    """Retry wrapper to handle TooManyRequestsError with backoff + jitter."""
    attempt = 0
    while True:
        try:
            return call_fn()
        except cohere.errors.TooManyRequestsError as e:
            attempt += 1
            if attempt > max_retries:
                logger.exception("Exceeded max retries for TooManyRequestsError: %s", e)
                raise
            delay = base_delay * (2 ** (attempt - 1))
            jitter = random.uniform(0, 0.5 * delay)
            sleep_for = delay + jitter
            logger.warning("Rate-limited by Cohere (attempt %d). Sleeping %.2fs then retrying...", attempt, sleep_for)
            time.sleep(sleep_for)
        except Exception:
            # Other exceptions should propagate so caller can handle
            raise


def _batch_classify(news_articles: List[Tuple[str, str]], model_name: str = "command-a-03-2025") -> Optional[List[str]]:
    """
    Try to classify multiple articles in one call: return list of sentiments or None on parse failure.
    """
    if not news_articles:
        return []

    prompt_lines = [
        "You are an expert financial sentiment analyzer.",
        "For each numbered item below, respond with EXACTLY one word: positive, neutral, or negative.",
        "Return the answers in order, one per line, with no extra commentary.",
        ""
    ]

    for i, (title, summary) in enumerate(news_articles, start=1):
        prompt_lines.append(f"{i}) Headline: {title}")
        if summary:
            short_sum = (summary[:300] + "...") if len(summary) > 300 else summary
            prompt_lines.append(f"   Summary: {short_sum}")
        prompt_lines.append("")

    prompt = "\n".join(prompt_lines)

    def call():
        if hasattr(co, "chat"):
            resp = co.chat(model=model_name, message=prompt, max_tokens=20 + len(news_articles) * 2, temperature=0.2)
            raw = getattr(resp, "text", "") or ""
            if not raw and hasattr(resp, "generations"):
                raw = resp.generations[0].text
        else:
            resp = co.generate(model=model_name, prompt=prompt, max_tokens=20 + len(news_articles) * 2, temperature=0.2, stop_sequences=["\n\n"])
            try:
                raw = resp.generations[0].text
            except Exception:
                raw = getattr(resp, "text", "") or str(resp)
        return raw

    try:
        raw_out = _call_with_retries(call)
    except Exception as e:
        logger.warning("Batch classify failed: %s", e)
        return None

    lines = [ln.strip() for ln in raw_out.splitlines() if ln.strip()]
    parsed = []
    for ln in lines:
        ln2 = re.sub(r"^\s*\d+[\)\.:]?\s*", "", ln)
        word = _clean_to_word(ln2)
        parsed.append(word if word in VALID_SENTIMENTS else "neutral")

    if len(parsed) >= len(news_articles):
        return parsed[:len(news_articles)]
    logger.warning("Batch parse mismatch: got %d labels for %d articles", len(parsed), len(news_articles))
    return None


def analyze_sentiment(news_articles: List[Tuple[str, str]], per_call_delay: float = 1.6) -> List[str]:
    """
    Return a list of sentiments (positive|neutral|negative) matching news_articles order.
    Uses batching first, then falls back to per-article calls with retry/backoff.
    """
    if not news_articles:
        return []

    BATCH_SIZE = 8
    sentiments: List[str] = []
    i = 0

    while i < len(news_articles):
        chunk = news_articles[i:i+BATCH_SIZE]
        parsed = None
        try:
            parsed = _batch_classify(chunk)
        except Exception as e:
            logger.exception("Batch classify exception: %s", e)

        if parsed is not None:
            sentiments.extend(parsed)
            i += BATCH_SIZE
            time.sleep(max(0, per_call_delay * 0.3))
            continue

        # fallback: per-article calls
        for title, summary in chunk:
            def single_call():
                prompt = (
                    "You are an expert financial sentiment analyzer.\n\n"
                    f"Headline: {title}\n"
                    f"Summary: {summary}\n\n"
                    "Classify the overall sentiment as exactly one word: positive, neutral, or negative. Reply with ONLY that word."
                )
                if hasattr(co, "chat"):
                    resp = co.chat(model="command-a-03-2025", message=prompt, max_tokens=10, temperature=0.2)
                    raw = getattr(resp, "text", "") or ""
                    if not raw and hasattr(resp, "generations"):
                        raw = resp.generations[0].text
                else:
                    resp = co.generate(model="command-a-03-2025", prompt=prompt, max_tokens=10, temperature=0.2, stop_sequences=["\n"])
                    try:
                        raw = resp.generations[0].text
                    except Exception:
                        raw = getattr(resp, "text", "") or str(resp)
                return raw

            try:
                raw = _call_with_retries(single_call)
                word = _clean_to_word(raw)
                if word not in VALID_SENTIMENTS:
                    logger.warning("Ambiguous single-article result '%s' -> defaulting to neutral", raw)
                    word = "neutral"
                sentiments.append(word)
            except Exception as e:
                logger.exception("Failed single-article classify: %s", e)
                sentiments.append("neutral")
            time.sleep(per_call_delay)
        i += BATCH_SIZE

    # normalize length
    if len(sentiments) != len(news_articles):
        logger.warning("Sentiment length mismatch, padding/truncating")
        sentiments = (sentiments + ["neutral"] * len(news_articles))[:len(news_articles)]

    return sentiments
