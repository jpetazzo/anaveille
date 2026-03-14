#!/usr/bin/env python3
import json
import re
import sys
from typing import Any, Dict, Iterable, List

from tqdm import tqdm


# Matches either Slack-style <https://example.com|label>
# or bare https://example.com URLs.
URL_PATTERN = re.compile(
    r"<(https?://[^>|]+)(?:\|[^>]+)?>"
    r"|"
    r"(https?://\S+)",
    re.IGNORECASE,
)


def extract_urls(text: str) -> List[str]:
    urls: List[str] = []
    for match in URL_PATTERN.finditer(text):
        url = match.group(1) or match.group(2)
        if not url:
            continue
        url = normalize_url(url)
        if url:
            urls.append(url)
    return urls


def normalize_url(url: str) -> str:
    # Strip common trailing punctuation that is unlikely to be part of the URL.
    url = url.strip()
    # In case some Slack formatting slipped through.
    if url.startswith("<") and url.endswith(">"):
        url = url[1:-1]
    while url and url[-1] in ".,);":
        url = url[:-1]
    return url


def iter_input() -> Iterable[Dict[str, Any]]:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            # Skip malformed lines but report on stderr.
            print(f"Skipping invalid JSON line: {line!r}", file=sys.stderr)


def main() -> None:
    """
    Read Slack messages (one JSON object per line) from stdin,
    emit one JSON object per URL to stdout.
    """
    count_in = 0
    count_out = 0
    for msg in tqdm(
        iter_input(),
        desc="Filtering URL messages",
        unit="msg",
        dynamic_ncols=True,
        file=sys.stderr,
    ):
        count_in += 1
        text = msg.get("text") or ""
        urls = extract_urls(text)
        if not urls:
            continue

        base = {
            "ts": msg.get("ts"),
            "human_ts": msg.get("human_ts"),
            "user": msg.get("user"),
            "username": msg.get("username"),
            "channel": msg.get("channel"),
            "message_text": text,
        }

        for url in urls:
            record = dict(base)
            record["url"] = url
            sys.stdout.write(json.dumps(record, ensure_ascii=False) + "\n")
            count_out += 1

    print(
        f"Done. Processed {count_in} messages, emitted {count_out} URL records.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
