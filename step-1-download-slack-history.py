#!/usr/bin/env python3
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional, Tuple

import requests
from tqdm import tqdm


DEFAULT_SLACK_API_BASE = "https://slack.com/api"


def _get_api_base() -> str:
    return os.environ.get("SLACK_API_URL", DEFAULT_SLACK_API_BASE).rstrip("/")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Download Slack channel history as JSONL using conversations.history.\n"
            "Reads nothing from stdin and writes one JSON object per message to stdout."
        )
    )
    parser.add_argument(
        "--oldest",
        help=(
            "Oldest message timestamp to include (Slack ts or UNIX seconds). "
            "If omitted, Slack default is used (start of history)."
        ),
    )
    parser.add_argument(
        "--latest",
        help=(
            "Latest message timestamp to include (Slack ts or UNIX seconds). "
            "If omitted, Slack default is used (now)."
        ),
    )
    parser.add_argument(
        "--oldest-days",
        type=int,
        help=(
            "Optional convenience flag: fetch messages from the last N days. "
            "Conflicts with --oldest if both are set."
        ),
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=200,
        help="Number of messages per page (max 999, default 200).",
    )
    return parser.parse_args()


def _get_tokens() -> Tuple[str, str]:
    xoxc = os.environ.get("SLACK_XOXC_TOKEN")
    xoxd = os.environ.get("SLACK_XOXD_TOKEN")
    if not xoxc:
        print(
            "Error: SLACK_XOXC_TOKEN environment variable is not set.",
            file=sys.stderr,
        )
        sys.exit(1)
    if not xoxd:
        print(
            "Error: SLACK_XOXD_TOKEN environment variable is not set.",
            file=sys.stderr,
        )
        sys.exit(1)
    return xoxc, xoxd


def _get_channel() -> str:
    channel = os.environ.get("SLACK_CHANNEL")
    if not channel:
        print(
            "Error: SLACK_CHANNEL environment variable is not set.",
            file=sys.stderr,
        )
        sys.exit(1)
    return channel


def _compute_oldest_from_days(days: int) -> str:
    seconds_ago = days * 86400
    ts = time.time() - seconds_ago
    # Slack expects a string representation of seconds with optional decimals
    return f"{ts:.6f}"


def fetch_messages(
    xoxc_token: str,
    xoxd_token: str,
    channel: str,
    oldest: Optional[str],
    latest: Optional[str],
    page_size: int = 200,
) -> Iterable[Dict[str, Any]]:
    """
    Generator yielding Slack message dicts from conversations.history.
    Uses XOXC token in request params and XOXD token as Cookie for browser-session auth.
    """
    url = f"{_get_api_base()}/conversations.history"
    cursor: Optional[str] = None

    headers = {
        "Cookie": f"d={xoxd_token}",
        "Content-Type": "application/x-www-form-urlencoded",
    }

    while True:
        params: Dict[str, Any] = {
            "token": xoxc_token,
            "channel": channel,
            "limit": page_size,
        }
        if oldest:
            params["oldest"] = oldest
        if latest:
            params["latest"] = latest
        if cursor:
            params["cursor"] = cursor

        resp = requests.get(url, headers=headers, params=params, timeout=30)
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "1"))
            print(
                f"Rate limited by Slack API, sleeping for {retry_after} seconds...",
                file=sys.stderr,
            )
            time.sleep(retry_after)
            continue

        if resp.status_code != 200:
            print(
                f"Error: Slack API returned HTTP {resp.status_code}: {resp.text}",
                file=sys.stderr,
            )
            sys.exit(1)

        data = resp.json()
        if not data.get("ok"):
            print(
                f"Error: Slack API error: {data.get('error')!r}",
                file=sys.stderr,
            )
            sys.exit(1)

        messages = data.get("messages", [])
        for msg in messages:
            yield msg

        response_metadata = data.get("response_metadata") or {}
        cursor = response_metadata.get("next_cursor") or None
        if not cursor:
            break


def _ts_to_iso_utc(ts: Optional[str]) -> Optional[str]:
    """Convert Slack ts (e.g. '1234567890.123456') to ISO format in UTC."""
    if not ts:
        return None
    try:
        secs = float(ts)
        return datetime.fromtimestamp(secs, tz=timezone.utc).isoformat()
    except (ValueError, OSError):
        return None


def _normalize_message(raw: Dict[str, Any], channel: str) -> Dict[str, Any]:
    """
    Keep only the minimal fields we care about, matching the plan.
    """
    ts = raw.get("ts")
    return {
        "ts": ts,
        "human_ts": _ts_to_iso_utc(ts),
        "user": raw.get("user"),
        "text": raw.get("text", ""),
        "channel": channel,
    }


def main() -> None:
    args = _parse_args()

    if args.oldest and args.oldest_days is not None:
        print(
            "Error: Please specify either --oldest or --oldest-days, not both.",
            file=sys.stderr,
        )
        sys.exit(1)

    oldest: Optional[str] = args.oldest
    if args.oldest_days is not None:
        oldest = _compute_oldest_from_days(args.oldest_days)

    latest: Optional[str] = args.latest

    xoxc_token, xoxd_token = _get_tokens()
    channel = _get_channel()

    count = 0
    message_iter = fetch_messages(
        xoxc_token=xoxc_token,
        xoxd_token=xoxd_token,
        channel=channel,
        oldest=oldest,
        latest=latest,
        page_size=args.page_size,
    )
    for msg in tqdm(
        message_iter,
        desc="Downloading Slack messages",
        unit="msg",
        dynamic_ncols=True,
        file=sys.stderr,
    ):
        normalized = _normalize_message(msg, channel=channel)
        sys.stdout.write(json.dumps(normalized, ensure_ascii=False) + "\n")
        count += 1

    print(f"Done. Total messages written: {count}", file=sys.stderr)


if __name__ == "__main__":
    main()

