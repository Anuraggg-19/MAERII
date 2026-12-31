"""The two outside services used for answers: Serper (search) and Gemini (writing)."""
from __future__ import annotations

import json
import logging
from typing import Optional
from urllib.parse import urlsplit

from mfp_scraper import config

log = logging.getLogger(__name__)

# Shops and social posts are not published evidence about practice.
SKIPPED_SITES = (
    "amazon.", "flipkart.", "indiamart.", "tradeindia.", "etsy.", "ebay.", "alibaba.", "youtube.", "facebook.",
    "instagram.", "pinterest.", "quora.", "reddit.", "x.com", "twitter.", "linkedin.", "tiktok.",
)
ANSWER_SCHEMA = {
    "type": "OBJECT",
    "properties": {"statements": {"type": "ARRAY", "items": {
        "type": "OBJECT",
        "properties": {
            "topic": {"type": "STRING"},
            "text": {"type": "STRING"},
            "evidence": {"type": "ARRAY", "items": {
                "type": "OBJECT",
                "properties": {"id": {"type": "STRING"}, "quote": {"type": "STRING"}},
                "required": ["id", "quote"],
            }},
        },
        "required": ["topic", "text", "evidence"],
    }}},
    "required": ["statements"],
}


def search(query: str) -> list[dict]:
    """Return title, link and excerpt of suitable pages; empty when search is unavailable."""
    if not config.SERPER_API_KEY:
        return []
    from mfp_scraper.search_client import SerperClient

    results = []
    for item in SerperClient().search(query, num_results=8):
        link = urlsplit(item["link"] or "")
        site = link.netloc.lower().removeprefix("www.")
        if link.scheme in ("http", "https") and site and item["snippet"] \
                and not any(site.startswith(s) or f".{s}" in site for s in SKIPPED_SITES):
            results.append({"title": item["title"], "link": item["link"], "site": site, "text": item["snippet"]})
    return results


def write(prompt: str) -> Optional[dict]:
    """Ask Gemini only. There is deliberately no fallback to another company's service."""
    if not config.GEMINI_API_KEY:
        return None
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(timeout=60_000))
    for model in config.GEMINI_MODELS:
        try:
            response = client.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1, max_output_tokens=8192,
                    response_mime_type="application/json", response_schema=ANSWER_SCHEMA,
                ),
            )
            result = json.loads(response.text or "")
            if isinstance(result, dict):
                return result
        except Exception as exc:
            # The message could repeat the prompt, so only the type is logged.
            log.warning("Gemini answer failed: %s", type(exc).__name__)
    return None
