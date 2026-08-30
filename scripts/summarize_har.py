#!/usr/bin/env python3
"""Print a secret-safe summary of LinkedIn API requests from a browser HAR file."""

import argparse
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

SENSITIVE_QUERY_KEYS = {"access_token", "auth", "authorization", "token"}


def summarize_request(entry: dict[str, Any]) -> dict[str, Any] | None:
    request = entry.get("request")
    if not isinstance(request, dict):
        return None
    url = request.get("url")
    if not isinstance(url, str):
        return None
    parsed = urlsplit(url)
    if not parsed.hostname or not parsed.hostname.endswith("linkedin.com"):
        return None
    is_voyager = "/voyager/api/" in parsed.path
    is_flagship = parsed.path.startswith("/flagship-web/")
    if not is_voyager and not is_flagship:
        return None

    query: dict[str, str] = {}
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        query[key] = "<redacted>" if key.casefold() in SENSITIVE_QUERY_KEYS else value

    headers = request.get("headers")
    header_names = sorted(
        {
            str(header.get("name", "")).lower()
            for header in headers or []
            if isinstance(header, dict) and header.get("name")
        }
    )
    post_data = request.get("postData")
    request_body_keys: list[str] = []
    if isinstance(post_data, dict) and isinstance(post_data.get("text"), str):
        try:
            body = json.loads(post_data["text"])
        except json.JSONDecodeError:
            body = None
        if isinstance(body, dict):
            request_body_keys = sorted(body)
    return {
        "transport": "voyager" if is_voyager else "flagship-rsc",
        "method": request.get("method"),
        "host": parsed.hostname,
        "path": parsed.path,
        "query": query,
        "header_names": header_names,
        "post_mime_type": post_data.get("mimeType") if isinstance(post_data, dict) else None,
        "request_body_keys": request_body_keys,
        "response_status": (entry.get("response") or {}).get("status"),
        "response_mime_type": ((entry.get("response") or {}).get("content") or {}).get("mimeType"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("har", type=Path)
    args = parser.parse_args()

    with args.har.open("r", encoding="utf-8") as stream:
        har = json.load(stream)
    entries = ((har.get("log") or {}).get("entries") or []) if isinstance(har, dict) else []
    summaries = [summary for entry in entries if (summary := summarize_request(entry))]
    print(json.dumps(summaries, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
