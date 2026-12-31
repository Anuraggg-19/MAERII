"""The two outside services used for answers: Serper (search) and Gemini (choosing evidence)."""
from __future__ import annotations

import json
import logging
from typing import Optional
from urllib.parse import urlsplit

import requests

from mfp_scraper import config

log = logging.getLogger(__name__)

# Shops and social posts are not published evidence about practice.
SKIPPED_SITES = (
    "amazon.", "flipkart.", "indiamart.", "tradeindia.", "etsy.", "ebay.", "alibaba.", "youtube.", "facebook.",
    "instagram.", "pinterest.", "quora.", "reddit.", "x.com", "twitter.", "linkedin.", "tiktok.",
)
CHOICE_SCHEMA = {
    "type": "OBJECT",
    "properties": {"choices": {"type": "ARRAY", "items": {
        "type": "OBJECT",
        "properties": {"id": {"type": "STRING"}, "topic": {"type": "STRING"}},
        "required": ["id", "topic"],
    }}},
    "required": ["choices"],
}


class Unavailable(Exception):
    """The service could not be used, which is different from finding nothing."""


def search(query: str) -> list[dict]:
    """Return title, link and excerpt of suitable pages."""
    if not config.SERPER_API_KEY:
        raise Unavailable()
    try:
        response = requests.post(
            config.SERPER_SEARCH_URL, json={"q": query, "num": 8}, timeout=15,
            headers={"X-API-KEY": config.SERPER_API_KEY},
        )
        response.raise_for_status()
        pages = response.json().get("organic") or []
    except (requests.RequestException, ValueError, AttributeError) as exc:
        log.warning("Published search failed: %s", type(exc).__name__)
        raise Unavailable() from None

    results = []
    for page in pages:
        address, text = page.get("link") or "", page.get("snippet") or ""
        link = urlsplit(address)
        site = link.netloc.lower().removeprefix("www.")
        if link.scheme in ("http", "https") and site and text \
                and not any(site.startswith(s) or f".{s}" in site for s in SKIPPED_SITES):
            results.append({
                "title": page.get("title") or site, "link": address, "site": site, "text": text, "date": page.get("date"),
            })
    return results


def choose(prompt: str) -> Optional[dict]:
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
                    temperature=0.1, max_output_tokens=4096,
                    response_mime_type="application/json", response_schema=CHOICE_SCHEMA,
                ),
            )
            result = json.loads(response.text or "")
            if isinstance(result, dict):
                return result
        except Exception as exc:
            # The message could repeat the prompt, so only the type is logged.
            log.warning("Gemini request failed: %s", type(exc).__name__)
    return None
