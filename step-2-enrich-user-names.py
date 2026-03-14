#!/usr/bin/env python3
"""
Enrich JSONL records with username from Slack user ID.
Calls users.info for each unique user, caches results, adds 'username' field.
"""
import json
import os
import sys
import time
from typing import Any, Dict, Iterable, Optional, Tuple

import requests
from tqdm import tqdm


DEFAULT_SLACK_API_BASE = "https://slack.com/api"


def _get_api_base() -> str:
    return os.environ.get("SLACK_API_URL", DEFAULT_SLACK_API_BASE).rstrip("/")


def _get_tokens() -> Tuple[str, str]:
    xoxc = os.environ.get("SLACK_XOXC_TOKEN")
    xoxd = os.environ.get("SLACK_XOXD_TOKEN")
    if not xoxc:
        print("Error: SLACK_XOXC_TOKEN environment variable is not set.", file=sys.stderr)
        sys.exit(1)
    if not xoxd:
        print("Error: SLACK_XOXD_TOKEN environment variable is not set.", file=sys.stderr)
        sys.exit(1)
    return xoxc, xoxd


def fetch_username(
    user_id: str,
    xoxc_token: str,
    xoxd_token: str,
) -> Optional[str]:
    """Call Slack users.info and return real_name or name. Returns None on error."""
    url = f"{_get_api_base()}/users.info"
    headers = {
        "Cookie": f"d={xoxd_token}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    params = {"token": xoxc_token, "user": user_id}
    try:
        resp = requests.get(url, headers=headers, params=params, timeout=15)
    except Exception:
        return None
    if resp.status_code == 429:
        retry_after = int(resp.headers.get("Retry-After", "1"))
        time.sleep(retry_after)
        return fetch_username(user_id, xoxc_token, xoxd_token)
    if resp.status_code != 200:
        return None
    data = resp.json()
    if not data.get("ok"):
        return None
    user = data.get("user") or {}
    return user.get("real_name") or user.get("name") or None


def iter_input() -> Iterable[Dict[str, Any]]:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            print(f"Skipping invalid JSON line: {line!r}", file=sys.stderr)


def main() -> None:
    xoxc_token, xoxd_token = _get_tokens()
    cache: Dict[str, Optional[str]] = {}
    count_in = 0
    count_out = 0

    for record in tqdm(
        iter_input(),
        desc="Enriching usernames",
        unit="record",
        dynamic_ncols=True,
        file=sys.stderr,
    ):
        count_in += 1
        user_id = record.get("user")
        if user_id and user_id not in cache:
            cache[user_id] = fetch_username(user_id, xoxc_token, xoxd_token)
        username = cache.get(user_id) if user_id else None
        out = dict(record)
        out["username"] = username
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        count_out += 1

    print(
        f"Done. Enriched {count_out} records with usernames ({len(cache)} unique users).",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
